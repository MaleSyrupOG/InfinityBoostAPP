"""Whoever confirms a payment says the code that came with the gold, on the web and in Discord.

Covers:
- The code of another order is refused and nothing is saved. Spaces and capitals do not matter
- Gold without a code is confirmed only if the admin says so, and it stays in the history of the order, in the ledger and in
  the Audit Log, for the admins and nobody else
- Where no gold arrives nobody asks for a code
- Before that, the admin reads whose the gold is: only with the permission of the payments
- The customer says in Discord that they sent it, by the rules of the web, and again when they send the rest
- An order that an admin creates as paid has its payment in the ledger, as any other gold, and the ones of before get theirs
- A refund is never of more gold than the customer has in the order: the ledger would say that more came back than what there was
"""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select, text, update

from app.models.audit import AuditLog
from app.models.order import ActorType, Order, OrderStatus, OrderTransitionHistory, TransitionType
from app.models.transaction import PaymentMethod, Transaction, TransactionType
from app.permissions import MANAGE_ORDERS
from app.models.user import UserRole
from tests.test_payment_deadline import _migration_sql, _new_order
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
            return admin_client.post(f"/admin/orders/{order.id}/confirm-payment", json={"left": order.total_gold - order.gold_paid, **code})
        if way == "Record Payment":
            return admin_client.post("/transactions", json={
                **PAYING, "order_id": str(order.id), "gold_amount": gold, "arrived_before": order.gold_paid, "type": "payment", **code,
            })
        return bot_client.post("/bot/transactions", json={
            **PAYING, "order_number": order.order_number, "gold_amount": gold, "confirmed_by_discord_id": admin_user.discord_id,
            "arrived_before": order.gold_paid, **code,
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
async def test_a_payout_and_a_refund_have_no_code(kind, confirm, order, booster_user, db_session):
    order.status, order.gold_paid, order.booster_id = OrderStatus.COMPLETED, 100_000, booster_user.id
    await db_session.commit()

    await _ok(confirm("Record Payment", 1_000, type=kind, **({"arrived_before": 0} if kind == "payout" else {})))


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
    ({"payment_submitted_at": _now()}, 409, "You said it already. An admin is checking it."),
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


LATER = "Paid before an admin created the order. Written down later, by an update of the app"


@pytest.fixture
def of_before(db_session, customer_user, test_service, admin_user):
    """An order from before its payment was written down, by the first step of its history."""
    async def make(first=(None, "confirmed", ActorType.ADMIN), *ledger: tuple, **values) -> Order:
        made = _new_order(
            customer_user.id, test_service.id, status=OrderStatus.CONFIRMED, created_at=_now() - timedelta(days=9),
            **{"gold_paid": 100_000, **values},
        )
        db_session.add(made)
        await db_session.flush()
        before, after, who = first
        db_session.add_all([
            OrderTransitionHistory(
                order_id=made.id, transition_type=TransitionType.STATUS, from_value=before, to_value=after, actor_type=who,
                actor_id=admin_user.id, created_at=made.created_at,
            ),
            *(Transaction(order_id=made.id, type=kind, gold_amount=gold, **PAYING) for kind, gold in ledger),
        ])
        await db_session.commit()
        return made
    return make


async def _migrate(db_session, step: str = "WRITE_THEM") -> None:
    await db_session.execute(text(_migration_sql("071_payments_of_admin_orders", step)))


async def test_the_orders_that_were_created_as_paid_get_their_payment_once(of_before, db_session, admin_user):
    order = await of_before()

    for _ in range(2):
        await _migrate(db_session)
        written = (await db_session.scalars(select(Transaction).where(Transaction.order_id == order.id))).all()
        assert [
            (one.type, one.gold_amount, one.confirmed_by, one.created_at, one.confirmed_at, one.notes, one.payment_method)
            for one in written
        ] == [(TransactionType.PAYMENT, 100_000, admin_user.id, order.created_at, order.created_at, LATER, PaymentMethod.TRADE)]
        assert (written[0].character_received, written[0].realm_received) == ("Admin confirmation", "N/A")


async def test_what_was_given_back_already_was_paid_too(of_before, db_session):
    """gold_paid is what is left of it: the payment is of all that there was, or the totals would take the refund off twice."""
    order = await of_before((None, "confirmed", ActorType.ADMIN), (TransactionType.REFUND, 30_000), gold_paid=70_000)

    await _migrate(db_session)

    assert sorted(await _payments(db_session, order)) == [(TransactionType.PAYMENT, 100_000), (TransactionType.REFUND, 30_000)]


@pytest.mark.parametrize("first, ledger, values", [
    ((None, "confirmed", ActorType.ADMIN), [(TransactionType.PAYMENT, 40_000)], {}),
    ((None, "confirmed", ActorType.ADMIN), [], {"gold_paid": 0}),
    ((None, "pending", ActorType.ADMIN), [], {}),
    (("pending", "confirmed", ActorType.ADMIN), [], {}),
    ((None, "confirmed", ActorType.SYSTEM), [], {}),
], ids=["it has a payment", "no gold", "it was imported", "its history does not begin", "nobody knows who made it"])
async def test_any_other_order_stays_as_it_is(first, ledger, values, of_before, db_session):
    order = await of_before(first, *ledger, **values)

    await _migrate(db_session)

    assert await _payments(db_session, order) == ledger


async def test_going_back_takes_out_only_what_the_update_wrote(of_before, db_session):
    """A note is not enough to know it: somebody can write the same one."""
    order = await of_before()
    other = await of_before((None, "confirmed", ActorType.ADMIN), (TransactionType.PAYMENT, 100_000))
    await db_session.execute(update(Transaction).where(Transaction.order_id == other.id).values(notes=LATER))
    await _migrate(db_session)

    await _migrate(db_session, "TAKE_THEM_OUT")

    assert (await _payments(db_session, order), await _payments(db_session, other)) == ([], [(TransactionType.PAYMENT, 100_000)])


async def test_the_totals_count_the_gold_of_the_orders_of_before(of_before, db_session, admin_client):
    async def totals() -> tuple[int, int]:
        read = await _ok(admin_client.get("/transactions/stats/summary"))
        return read["total_payments_received"], read["net_gold"]

    await _migrate(db_session)
    received, net = await totals()
    await of_before()

    await _migrate(db_session)

    assert await totals() == (received + 100_000, net + 100_000)


async def test_the_ledger_is_migrated_after_the_partners():
    names = [_migration_sql("071_payments_of_admin_orders", name) for name in ("revision", "down_revision")]
    assert names == ["071_payments_of_admin_orders", "070_unpaid_orders_of_partners"]


# --------------------------------------------------------------------------------- no more than what the customer has in it


@pytest.mark.parametrize("paid, gold", [(80_000, 80_001), (0, 1)], ids=["a bit more", "nothing was paid"])
@pytest.mark.parametrize("way", WAYS[1:])
async def test_a_refund_of_more_than_there_is_is_refused(way, paid, gold, confirm, order, db_session):
    """gold_paid stopped at 0 and the ledger kept the whole amount."""
    order.status, order.gold_paid = OrderStatus.CONFIRMED, paid
    await db_session.commit()

    refused = await confirm(way, gold, type="refund")

    assert _refusal(refused) == (400, f"A refund cannot be of more gold than the customer has paid: {paid:,}g")
    await db_session.refresh(order)
    assert (order.gold_paid, order.total_gold) == (paid, 100_000) and await _payments(db_session, order) == []
    assert await db_session.scalar(select(AuditLog.id).where(AuditLog.resource_name.startswith(order.order_number))) is None


@pytest.mark.parametrize("way", WAYS[1:])
async def test_a_refund_of_all_of_it_leaves_nothing_in_the_order(way, confirm, order, db_session):
    """Somebody is doing it: one that nobody does is cancelled for that (test_dispute_refunds.py)."""
    order.status, order.gold_paid = OrderStatus.IN_PROGRESS, 80_000
    await db_session.commit()

    await _ok(confirm(way, 80_000, type="refund"))
    again = await confirm(way, 1, type="refund")

    await db_session.refresh(order)
    assert again.status_code == 400 and order.gold_paid == 0
    assert await _payments(db_session, order) == [(TransactionType.REFUND, 80_000)]


@pytest.mark.parametrize("way", WAYS[1:])
async def test_a_payout_can_be_of_more_than_the_customer_has_in_it(way, confirm, order, booster_user, db_session):
    """It is the gold of the platform: an order paid with a balance pays its booster too."""
    order.status, order.gold_paid = OrderStatus.COMPLETED, 0
    await db_session.commit()

    await _ok(confirm(way, 1_000, type="payout", booster_discord_id=booster_user.discord_id))


async def test_the_bot_cannot_say_how_much_is_paid(bot_client, order, db_session):
    """Only what is in the ledger changes it."""
    await bot_client.patch(f"/bot/orders/{order.order_number}", json={"gold_paid": 100_000})

    await db_session.refresh(order)
    assert (order.gold_paid, order.status) == (0, OrderStatus.PENDING)
