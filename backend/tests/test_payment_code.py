"""Whoever confirms a payment says the code that came with the gold, on the web and in Discord.

Covers:
- The code of another order is refused and nothing is saved. Spaces and capitals do not matter
- Gold without a code is confirmed only if the admin says so, and it stays in the history of the order, in the ledger and in
  the Audit Log, for the admins and nobody else
- Where no gold arrives nobody asks for a code
- Before that, the admin reads whose the gold is: only with the permission of the payments
- The customer says in Discord that they sent it, by the rules of the web, and again when they send the rest
- An order that an admin creates as paid has its payment in the ledger, as any other gold
"""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models.audit import AuditLog
from app.models.order import Order, OrderStatus, OrderTransitionHistory
from app.models.transaction import Transaction, TransactionType
from app.permissions import MANAGE_ORDERS
from app.models.user import UserRole
from tests.test_payment_deadline import _new_order
from tests.test_roll_expiry import _now
from tests.test_suspended_accounts import _suspend
from tests.test_team_invitations import _messages, _ok, _refusal, as_user, pages, person, pushes  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

WITHOUT = "The gold came without the payment code"
PAYING = {"character_received": "Bank", "realm_received": "Draenor"}


@pytest.fixture
async def order(db_session, customer_user, test_service) -> Order:
    """Its customer says that they sent the gold."""
    order = _new_order(
        customer_user.id, test_service.id, payment_due_at=_now() + timedelta(hours=20), payment_submitted_at=_now(),
        verification_code=f"PAY-{uuid.uuid4().hex[:8].upper()}",
    )
    db_session.add(order)
    await db_session.commit()
    return order


@pytest.fixture
def confirm(admin_client, bot_client, admin_user, order):
    """Every way of saying that the gold of a customer arrived."""
    def by(way: str, gold: int = 100_000, **code):
        if way == "Confirm Payment":
            return admin_client.post(f"/admin/orders/{order.id}/confirm-payment", json=code)
        if way == "Record Payment":
            return admin_client.post("/transactions", json={
                **PAYING, "order_id": str(order.id), "gold_amount": gold, "type": "payment", **code,
            })
        return bot_client.post("/bot/transactions", json={
            **PAYING, "order_number": order.order_number, "gold_amount": gold, "confirmed_by_discord_id": admin_user.discord_id,
            **code,
        })
    return by


WAYS = ("Confirm Payment", "Record Payment", "/admin confirm")


async def _confirmations(db_session, order: Order) -> list[str | None]:
    """The reason of each time that the order was confirmed, as its history says it."""
    return list(await db_session.scalars(select(OrderTransitionHistory.reason).where(
        OrderTransitionHistory.order_id == order.id, OrderTransitionHistory.to_value == "confirmed",
    )))


async def _payments(db_session, order: Order) -> list[tuple]:
    return [tuple(row) for row in await db_session.execute(
        select(Transaction.type, Transaction.gold_amount).where(Transaction.order_id == order.id).order_by(Transaction.created_at)
    )]


@pytest.mark.parametrize("sent, says", [
    ({"payment_code": "PAY-0THER000"}, "This is not the code of order {number}: the gold is of another one."),
    # It says that there was none, and writes one that is not right: one of the two is a mistake
    ({"payment_code": "PAY-0THER000", "without_code": True}, "This is not the code of order {number}: the gold is of another one."),
    ({}, "Write the code that came with the gold, or say that it came without one."),
    ({"payment_code": "   "}, "Write the code that came with the gold, or say that it came without one."),
], ids=["of another order", "both", "nothing", "only spaces"])
@pytest.mark.parametrize("way", WAYS)
async def test_the_gold_of_another_order_confirms_nothing(way, sent, says, confirm, order, db_session):
    assert _refusal(await confirm(way, **sent)) == (400, says.format(number=order.order_number))

    await db_session.refresh(order)
    assert (order.status, order.gold_paid) == (OrderStatus.PENDING, 0)
    assert await _payments(db_session, order) == []


@pytest.mark.parametrize("written", [str, str.lower, lambda code: f"  {code[:6]} {code[6:]}\t"], ids=["same", "small", "spaces"])
@pytest.mark.parametrize("way", WAYS)
async def test_the_code_of_the_order_confirms_it(way, written, confirm, order, db_session):
    await _ok(confirm(way, payment_code=written(order.verification_code)))

    await db_session.refresh(order)
    assert (order.status, order.gold_paid) == (OrderStatus.CONFIRMED, 100_000)
    reason, = await _confirmations(db_session, order)
    assert WITHOUT not in (reason or "")
    assert await _payments(db_session, order) == [(TransactionType.PAYMENT, 100_000)]


@pytest.mark.parametrize("way", WAYS)
async def test_gold_that_came_without_a_code_stays_in_the_history(way, confirm, order, db_session, admin_user):
    await _ok(confirm(way, without_code=True))

    await db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED
    assert await _confirmations(db_session, order) == [WITHOUT]
    payment = await db_session.scalar(select(Transaction).where(Transaction.order_id == order.id))
    assert WITHOUT in payment.notes
    entries = await db_session.scalars(select(AuditLog).where(
        AuditLog.resource_id.in_([order.order_number, str(payment.id)]), AuditLog.user_id == admin_user.id,
    ))
    assert [entry.details.get("without_code") for entry in entries] == [True]


async def test_a_part_that_came_without_a_code_is_in_the_history_when_the_order_is_paid(confirm, order, db_session):
    await _ok(confirm("Record Payment", 30_000, without_code=True))
    assert await _confirmations(db_session, order) == []

    await _ok(confirm("/admin confirm", 70_000, payment_code=order.verification_code))

    assert await _confirmations(db_session, order) == [WITHOUT]


@pytest.mark.parametrize("returned, reasons", [(30_000, [None]), (10_000, [WITHOUT])], ids=["all of it", "a part"])
async def test_gold_that_was_given_back_says_nothing_of_the_one_that_pays(returned, reasons, confirm, order, db_session):
    """The history said that the gold had no code, and all the gold of the order had it."""
    await _ok(confirm("Record Payment", 30_000, without_code=True))
    await _ok(confirm("Record Payment", returned, type="refund"))

    await _ok(confirm("Record Payment", 70_000 + returned, payment_code=order.verification_code))

    assert await _confirmations(db_session, order) == reasons


async def test_only_the_admins_read_that_gold_had_no_code(confirm, order, admin_client, customer_client):
    await _ok(confirm("Record Payment", 30_000, without_code=True))

    for_admins, for_the_customer = [
        await _ok(client.get(f"/transactions/order/{order.order_number}")) for client in (admin_client, customer_client)
    ]

    assert [one["notes"] for one in for_admins] == [WITHOUT] and [one["notes"] for one in for_the_customer] == [None]


@pytest.mark.parametrize("values", [
    {"total_gold": 0, "loyalty_balance_used": 100_000}, {"gold_paid": 100_000},
], ids=["the balance pays it", "its gold was written down before"])
async def test_nobody_asks_for_a_code_where_no_gold_arrives(values, confirm, order, db_session):
    """An order of before, and one that an admin sent back with all of its gold."""
    for name, value in values.items():
        setattr(order, name, value)
    await db_session.commit()

    await _ok(confirm("Confirm Payment"))

    await db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED and await _payments(db_session, order) == []


@pytest.mark.parametrize("kind", ["payout", "refund"])
async def test_a_payout_and_a_refund_have_no_code(kind, confirm, order, db_session):
    order.status, order.gold_paid = OrderStatus.COMPLETED, 100_000
    await db_session.commit()

    await _ok(confirm("Record Payment", 1_000, type=kind))


async def test_before_confirming_the_admin_reads_whose_the_gold_is(bot_client, order, person):  # noqa: F811
    read = await _ok(bot_client.get(f"/bot/orders/{order.order_number.lower()}/gold"))

    assert {name: read[name] for name in ("service_name", "character_name", "character_realm", "left", "code")} == {
        "service_name": "Mythic+ 10 Carry", "character_name": "DeadlineTest", "character_realm": "Silvermoon", "left": 100_000,
        "code": order.verification_code,
    }
    # The code is not for whoever only manages the orders in Discord: the ticket and the page of the order have it
    boss = await person("Boss", "admin", role=UserRole.ADMIN, admin_permissions=[MANAGE_ORDERS])
    refused = await bot_client.get(f"/bot/orders/{order.order_number}/gold", params={"admin_discord_id": boss.discord_id})
    assert refused.status_code == 403 and order.verification_code not in refused.text


# ------------------------------------------------------------------------------------------ "I sent the gold" in Discord


@pytest.fixture
def says_sent(bot_client, order, customer_user):
    def by(discord_id: str | None = None):
        return bot_client.post(
            f"/bot/orders/{order.order_number}/submit-payment", json={"discord_id": discord_id or customer_user.discord_id},
        )
    return by


async def _not_sent(db_session, order: Order, **values) -> None:
    order.payment_submitted_at = None
    for name, value in values.items():
        setattr(order, name, value)
    await db_session.commit()


async def test_the_customer_says_in_discord_that_they_sent_it(says_sent, order, db_session, pages, customer_user, customer_client):  # noqa: F811
    await _not_sent(db_session, order, payment_rejection_reason="No trade arrived")
    page = await pages(customer_user)

    assert await _ok(says_sent()) == {"success": True, "order_number": order.order_number}

    await db_session.refresh(order)
    assert order.payment_submitted_at and order.payment_rejection_reason is None and order.status == OrderStatus.PENDING
    assert str(order.id) in [change.get("order_id") for change in _messages(page, "order_update")]  # an open page reads it again
    shown = await _ok(customer_client.get(f"/orders/lookup/{order.order_number}"))
    assert shown["payment_submitted_at"]


async def test_only_the_customer_of_the_order_says_it(says_sent, order, db_session, booster_user, admin_user):
    await _not_sent(db_session, order)

    for somebody in (booster_user.discord_id, admin_user.discord_id, "900000000000999999"):
        assert (await says_sent(somebody)).status_code == 403

    await db_session.refresh(order)
    assert order.payment_submitted_at is None


async def test_a_suspended_customer_cannot_say_it(says_sent, order, db_session, customer_user):
    """Their session stops them on the web, and nothing does in Discord."""
    await _not_sent(db_session, order)
    await _suspend(db_session, customer_user)
    await db_session.refresh(order)

    assert _refusal(await says_sent()) == (403, "Your account has been suspended")

    await db_session.refresh(order)
    assert order.payment_submitted_at is None


@pytest.mark.parametrize("way", ["Record Payment", "/admin confirm"])
async def test_who_pays_in_two_parts_says_it_of_each_one(way, confirm, says_sent, order, db_session, bot_client):
    """The second time they read that it was marked as sent already, and nobody looked for that gold."""
    await _ok(confirm(way, 30_000, payment_code=order.verification_code))

    payment = await _ok(bot_client.get(f"/bot/orders/{order.order_number}/payment"))
    assert (payment["left"], payment["is_sent"]) == (70_000, False)
    await _ok(says_sent())
    await _ok(confirm(way, 70_000, payment_code=order.verification_code))

    await db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED and order.payment_submitted_at  # when they said that they sent the last part


@pytest.mark.parametrize("values, status, says", [
    ({"payment_submitted_at": _now()}, 409, "Payment already marked as submitted"),
    ({"status": OrderStatus.CANCELLED}, 400, "Order is not in pending status"),
    ({"service_id": None, "total_gold": 0}, 400, "This order has no price yet. It needs one before it can be paid or confirmed."),
], ids=["twice", "cancelled", "without a price"])
async def test_it_follows_the_rules_of_the_web(values, status, says, says_sent, order, db_session, customer_client):
    await _not_sent(db_session, order, **values)

    in_discord, on_the_web = await says_sent(), await customer_client.post(f"/orders/{order.id}/submit-payment")

    assert _refusal(in_discord) == _refusal(on_the_web) == (status, says)


@pytest.mark.parametrize("values, asks", [
    ({}, True), ({"gold_paid": 30_000}, True),
    ({"gold_paid": 30_000, "pay_to_character": None}, True),  # they sent some, so an admin told them whom to pay
    ({"pay_to_character": None}, False), ({"payment_submitted_at": _now()}, False), ({"total_gold": 0}, False),
    ({"service_id": None, "total_gold": 0}, False), ({"gold_paid": 100_000}, False), ({"status": OrderStatus.CONFIRMED}, False),
], ids=["to pay", "a part is left", "told by hand", "nobody receives it", "sent", "costs nothing", "no price", "paid", "confirmed"])
async def test_the_bot_knows_which_orders_ask_for_gold(values, asks, bot_client, order, db_session):
    """Only their ticket has the button."""
    await _not_sent(db_session, order, **values)

    listed = (await _ok(bot_client.get("/bot/orders", params={"status": order.status.value, "limit": 200})))["orders"]

    assert next(one for one in listed if one["order_number"] == order.order_number)["asks_for_gold"] is asks


# ------------------------------------------------------------------------------------------------- the ledger


async def test_an_order_that_is_created_as_paid_has_its_payment(admin_client, db_session, customer_user, test_service, admin_user):
    made = await _ok(admin_client.post("/admin/orders", json={
        "service_id": str(test_service.id), "total_gold": 70_000, "customer_discord_id": customer_user.discord_id,
        "character_name": "Thrall", "character_realm": "Draenor", "faction": "horde", "region": "eu",
    }))

    ledger = (await db_session.scalars(select(Transaction).where(Transaction.order_id == uuid.UUID(made["id"])))).all()
    assert [(one.type, one.gold_amount, one.confirmed_by) for one in ledger] == [(TransactionType.PAYMENT, 70_000, admin_user.id)]
    assert made["gold_paid"] == 70_000


async def test_the_bot_cannot_say_how_much_is_paid(bot_client, order, db_session):
    """Only what is in the ledger changes it."""
    await bot_client.patch(f"/bot/orders/{order.order_number}", json={"gold_paid": 100_000})

    await db_session.refresh(order)
    assert (order.gold_paid, order.status) == (0, OrderStatus.PENDING)
