"""Whoever writes gold down says what they saw of it before, and nothing is written if it changed since.

Covers:
- A payment, a refund and a payout by hand of any order, on the web and in Discord, one after the other and with two connections at once
- Without saying it nothing is written, and what they read says how much there is now, or that they load the page again
- The gold that a dispute gave back is not more than what is left to give, and any other return is written apart
- Confirm Payment says how much gold the admin saw that was left
- What an advertiser pays back says how much they had had

The orders that an advertiser collects have the same rule (test_advertiser_collects.py), and so have the mails of the addon (test_arrived_mail.py).
"""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import func, select, update

from app.models.advertiser_payment import AdvertiserPayment, AdvertiserPaymentStatus
from app.models.order import Order, OrderStatus
from app.models.transaction import Transaction, TransactionType
from tests.test_friend_reward import bought  # noqa: F401  a fixture
from tests.test_late_gold import apart, decided  # noqa: F401  fixtures
from tests.test_payment_deadline import _new_order
from tests.test_roll_expiry import _now
from tests.test_team_invitations import _ok, _refusal, as_user, person  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

BOTH = pytest.mark.parametrize("side", ["web", "discord"])
CHANGED = "{}g of this order was written down a moment ago. Look at it again before you write more."
LESS = "The gold of this order changed a moment ago. Look at it again before you write more."
LOAD_AGAIN = "Nothing says how much was written down when you looked at this order. Load the page again."


@pytest.fixture
def order_of(db_session, customer_user, test_service):
    async def make(**values) -> Order:
        order = _new_order(customer_user.id, test_service.id, **{"status": OrderStatus.PENDING, **values})
        db_session.add(order)
        await db_session.commit()
        return order
    return make


@pytest.fixture
def writes(admin_client, bot_client, admin_user):
    def send(side: str, order: Order, kind: str, gold: int, before: int | None, **more):
        body = {
            "order_number": order.order_number, "gold_amount": gold, "type": kind, "character_received": "Bank", "realm_received": "Draenor",
            **({"without_code": True} if kind == "payment" else {}), **({} if before is None else {"arrived_before": before}), **more,
        }
        if side == "web":
            return admin_client.post("/transactions", json=body)
        return bot_client.post("/bot/transactions", json={**body, "confirmed_by_discord_id": admin_user.discord_id})
    return send


@pytest.fixture
def ledger(db_session):
    async def read(order: Order) -> list[tuple[str, int]]:
        await db_session.refresh(order)
        return [(kind.value, gold) for kind, gold in await db_session.execute(
            select(Transaction.type, Transaction.gold_amount).where(Transaction.order_id == order.id).order_by(Transaction.created_at))]
    return read


# -------------------------------------------------------------------------------------------------- of any order


@BOTH
async def test_the_same_payment_is_not_written_twice(side, order_of, writes, ledger):
    order = await order_of()

    await _ok(writes(side, order, "payment", 100_000, 0))

    assert _refusal(await writes(side, order, "payment", 100_000, 0)) == (409, CHANGED.format("100,000"))
    assert (await ledger(order), order.gold_paid) == ([("payment", 100_000)], 100_000)


@BOTH
async def test_the_next_part_is_written_by_who_saw_the_first(side, order_of, writes, ledger):
    order = await order_of()
    await _ok(writes(side, order, "payment", 60_000, 0))

    await _ok(writes(side, order, "payment", 40_000, 60_000))

    assert (await ledger(order), order.status) == ([("payment", 60_000), ("payment", 40_000)], OrderStatus.CONFIRMED)


@BOTH
async def test_the_same_refund_is_not_written_twice(side, order_of, writes, ledger):
    order = await order_of(status=OrderStatus.CONFIRMED, gold_paid=100_000)

    await _ok(writes(side, order, "refund", 30_000, 100_000))

    assert _refusal(await writes(side, order, "refund", 30_000, 100_000)) == (409, LESS)
    assert (await ledger(order), order.gold_paid) == ([("refund", 30_000)], 70_000)


@BOTH
async def test_the_same_payout_by_hand_is_not_written_twice(side, bought, customer_user, writes, ledger):  # noqa: F811
    """What was paid by hand is what counts: the gold of the customer does not change with it."""
    order = await bought(customer_user, 100_000, status=OrderStatus.COMPLETED)

    await _ok(writes(side, order, "payout", 30_000, 0))

    assert _refusal(await writes(side, order, "payout", 30_000, 0)) == (409, CHANGED.format("30,000"))
    await _ok(writes(side, order, "payout", 35_000, 30_000))
    assert await ledger(order) == [("payout", 30_000), ("payout", 35_000)]


@BOTH
@pytest.mark.parametrize("kind", ["payment", "refund", "payout"])
async def test_nothing_is_written_without_saying_what_they_saw(side, kind, bought, customer_user, writes, ledger):  # noqa: F811
    order = await bought(customer_user, 100_000, status=OrderStatus.COMPLETED)

    assert _refusal(await writes(side, order, kind, 5_000, None)) == (409, LOAD_AGAIN)
    assert await ledger(order) == []


@pytest.mark.parametrize("kind, paid, left", [("payment", 0, 30_000), ("refund", 100_000, 70_000)])
async def test_of_two_admins_at_once_one_writes_it(kind, paid, left, apart, session_factory):  # noqa: F811
    order, admin = apart
    async with session_factory() as session:
        await session.execute(update(Order).where(Order.id == order.id).values(
            status=OrderStatus.CONFIRMED if paid else OrderStatus.CANCELLED, gold_paid=paid))
        await session.commit()
    sent = {
        "order_id": str(order.id), "type": kind, "gold_amount": 30_000, "character_received": "Bank", "realm_received": "Draenor",
        "without_code": True, "arrived_before": paid,
    }

    answers = await asyncio.gather(*(admin.post("/transactions", json=sent) for _ in range(2)))

    assert sorted(one.status_code for one in answers) == [200, 409], [one.text for one in answers]
    async with session_factory() as session:
        assert await session.scalar(select(Order.gold_paid).where(Order.id == order.id)) == left


# ------------------------------------------------------------------------------------------------ of a dispute


@BOTH
async def test_no_more_goes_back_than_what_is_left_of_a_dispute(side, decided, writes, ledger):  # noqa: F811
    from app.models.operations import DisputeResolution

    order = await decided(30_000, DisputeResolution.PARTIAL_REFUND)
    await _ok(writes(side, order, "refund", 10_000, 100_000))

    assert _refusal(await writes(side, order, "refund", 20_001, 90_000)) == (
        409, "A dispute gave back gold of this order, and 20,000g of it is left to give. Write that down first, and any other gold apart.")
    await _ok(writes(side, order, "refund", 20_000, 90_000))
    # Nothing is left of the dispute: this is another return, as of any other order
    await _ok(writes(side, order, "refund", 5_000, 70_000))
    assert (await ledger(order))[1:] == [("refund", 10_000), ("refund", 20_000), ("refund", 5_000)]


# --------------------------------------------------------------------------------------------- Confirm Payment


async def test_confirm_payment_says_how_much_was_left(order_of, admin_client, bot_client, admin_user, db_session):
    order = await order_of(payment_submitted_at=_now())
    path = f"/admin/orders/{order.id}/confirm-payment"
    priced = await bot_client.patch(
        f"/bot/orders/{order.order_number}", json={"total_gold": 150_000}, params={"admin_discord_id": admin_user.discord_id})
    assert priced.status_code == 200, priced.text

    refused = await admin_client.post(path, json={"without_code": True, "left": 100_000})

    assert _refusal(refused) == (409, "150,000g is left to pay of this order now, and not 100,000g. Look at it again before you confirm it.")
    assert _refusal(await admin_client.post(path, json={"without_code": True})) == (409, LOAD_AGAIN)
    await db_session.refresh(order)
    assert (order.status, order.gold_paid) == (OrderStatus.PENDING, 0)
    assert await db_session.scalar(select(func.count(Transaction.id)).where(Transaction.order_id == order.id)) == 0
    await _ok(admin_client.post(path, json={"without_code": True, "left": 150_000}))
    await db_session.refresh(order)
    assert (order.status, order.gold_paid) == (OrderStatus.CONFIRMED, 150_000)


# ------------------------------------------------------------------------------------- what an advertiser pays back


async def test_what_an_advertiser_pays_back_is_not_written_twice(advertiser_user, admin_client, admin_user, db_session):
    db_session.add(AdvertiserPayment(
        advertiser_id=advertiser_user.id, admin_id=admin_user.id, amount=50_000, status=AdvertiserPaymentStatus.CONFIRMED.value,
        sent_at=_now(), confirmed_at=_now(),
    ))
    await db_session.commit()

    def pays_back(**had):
        return admin_client.post("/advertiser-payments/paid-back", json={"advertiser_id": str(advertiser_user.id), "amount": 15_000, **had})

    async def rows() -> list[int]:
        return list(await db_session.scalars(select(AdvertiserPayment.amount).where(
            AdvertiserPayment.advertiser_id == advertiser_user.id, AdvertiserPayment.amount < 0)))

    earnings = await _ok(admin_client.get("/admin/advertiser-earnings"))
    shown = next(one for one in earnings["advertisers"] if one["id"] == str(advertiser_user.id))
    assert shown["had"] == 50_000  # what the page says of them is what it sends

    assert _refusal(await pays_back()) == (409, LOAD_AGAIN.replace("this order", "this advertiser"))
    await _ok(pays_back(had=50_000))
    assert _refusal(await pays_back(had=50_000)) == (
        409, "TestAdvertiser has had 35,000g in all now, and not 50,000g. Look at it again before you write more.")
    assert await rows() == [-15_000]
    await _ok(pays_back(had=35_000))
    assert await rows() == [-15_000, -15_000]
