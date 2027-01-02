"""Gold that arrives for an order that is cancelled already: it is written down and given back, on the web and in Discord.

Covers:
- It never confirms the order, whoever writes it down, and the customer hears that it comes back
- It is given back with the receipt of always, sent and confirmed from any of the two sides, as many times as gold arrives
- While a return waits for its customer no other gold is mixed with it, and nothing else is written down in the order
- Two admins at once, and the return at the same time, with real connections. Two refunds of an order that goes on, too: the second one reads it
  again before it writes
- What is kept for refunds is all that is owed: the cancelled orders, and what a dispute decided and nobody has given back
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import delete, select, text, update

from app.database import get_db
from app.models.audit import AuditLog
from app.models.operations import Dispute, DisputeCategory, DisputeResolution, DisputeStatus
from app.models.order import Order, OrderStatus, OrderTransitionHistory
from app.models.transaction import Transaction, TransactionType
from tests.conftest import make_token
from tests.test_payment_deadline import _new_order
from tests.test_roll_expiry import _now
from tests.test_team_invitations import _ok, _refusal

pytestmark = pytest.mark.asyncio(loop_scope="session")

PAYING = {"character_received": "Bank", "realm_received": "Draenor"}
SIDES = ("web", "discord")


@pytest.fixture
async def order(db_session, customer_user, test_service) -> Order:
    """Its payment did not arrive in time."""
    order = _new_order(customer_user.id, test_service.id, status=OrderStatus.CANCELLED)
    db_session.add(order)
    await db_session.commit()
    return order


@pytest.fixture
def write_down(admin_client, bot_client, admin_user, order):
    def by(side: str, gold: int = 40_000, **more):
        sent = {**PAYING, "gold_amount": gold, "type": "payment", "arrived_before": order.gold_paid or 0, **more}
        if sent["type"] == "payment":
            sent = {"payment_code": order.verification_code, **sent}
        if side == "web":
            return admin_client.post("/transactions", json={**sent, "order_id": str(order.id)})
        return bot_client.post("/bot/transactions", json={
            **sent, "order_number": order.order_number, "confirmed_by_discord_id": admin_user.discord_id,
        })
    return by


@pytest.fixture
def give_back(admin_client, bot_client, order):
    def by(side: str, amount: int = 40_000, reissue: bool = False):
        body = {"amount": amount, "reissue": reissue}
        if side == "web":
            return admin_client.post(f"/orders/{order.id}/refund/send", json=body)
        return bot_client.post(f"/bot/orders/{order.order_number}/refund/send", json=body)
    return by


@pytest.fixture
def receive(customer_client, bot_client, customer_user, order):
    def by(side: str, code: str):
        if side == "web":
            return customer_client.post(f"/orders/{order.id}/refund/confirm", json={"code": code})
        return bot_client.post(
            f"/bot/orders/{order.order_number}/refund/confirm", json={"code": code, "discord_id": customer_user.discord_id},
        )
    return by


@pytest.fixture
def ledger(db_session, order):
    async def read() -> list[tuple]:
        return [tuple(row) for row in await db_session.execute(
            select(Transaction.type, Transaction.gold_amount).where(Transaction.order_id == order.id)
            .order_by(Transaction.created_at)
        )]
    return read


@pytest.mark.parametrize("side", SIDES)
async def test_it_is_written_down_and_the_order_stays_cancelled(side, write_down, order, ledger, db_session):
    answer = await _ok(write_down(side, 150_000))  # more than it cost, too

    await db_session.refresh(order)
    assert (order.status, order.gold_paid) == (OrderStatus.CANCELLED, 150_000)
    assert await ledger() == [(TransactionType.PAYMENT, 150_000)]
    assert await db_session.scalar(select(OrderTransitionHistory.id).where(OrderTransitionHistory.order_id == order.id)) is None
    assert (order.refund["status"], order.refund["amount"]) == ("pending", 150_000)
    if side == "discord":  # the command says what to do with it
        assert (answer["order_status"], answer["fully_paid"]) == ("cancelled", False)


@pytest.mark.parametrize("sends, confirms", [("web", "discord"), ("discord", "web"), ("discord", "discord")])
async def test_it_is_given_back_with_its_receipt(sends, confirms, write_down, give_back, receive, ledger, order, db_session):
    await _ok(write_down(sends))

    code = (await _ok(give_back(sends)))["code"]
    assert (await _ok(receive(confirms, code)))["status"] == "refunded"

    await db_session.refresh(order)
    assert (order.status, order.gold_paid) == (OrderStatus.CANCELLED, 0)
    assert await ledger() == [(TransactionType.PAYMENT, 40_000), (TransactionType.REFUND, 40_000)]
    said = [entry.details["channel"] for entry in await db_session.scalars(
        select(AuditLog).where(AuditLog.resource_id == str(order.id), AuditLog.action.like("refund_%")).order_by(AuditLog.created_at)
    )]
    assert said == [sends, confirms]


async def test_a_code_that_was_lost_is_replaced_in_discord_too(write_down, give_back, receive):
    await _ok(write_down("discord"))
    lost = (await _ok(give_back("discord")))["code"]
    assert (await give_back("discord")).status_code == 409  # nobody sends the gold twice

    code = (await _ok(give_back("discord", reissue=True)))["code"]

    assert (await receive("web", lost)).status_code == 400
    await _ok(receive("web", code))


@pytest.mark.parametrize("side", SIDES)
async def test_more_gold_after_a_refund_is_another_refund(side, write_down, give_back, receive, ledger, order, db_session):
    await _ok(write_down(side, 40_000))
    await _ok(receive(side, (await _ok(give_back(side, 40_000)))["code"]))

    await _ok(write_down(side, 5_000))
    await db_session.refresh(order)
    assert (order.refund["status"], order.refund["amount"]) == ("pending", 5_000)
    await _ok(receive(side, (await _ok(give_back(side, 5_000)))["code"]))

    assert await ledger() == [
        (TransactionType.PAYMENT, 40_000), (TransactionType.REFUND, 40_000), (TransactionType.PAYMENT, 5_000), (TransactionType.REFUND, 5_000),
    ]


@pytest.mark.parametrize("side", SIDES)
async def test_gold_is_not_mixed_with_a_return_that_waits_for_its_customer(side, write_down, give_back, receive, ledger):
    await _ok(write_down(side))
    code = (await _ok(give_back(side)))["code"]

    status, says = _refusal(await write_down(side, 5_000))
    assert status == 409 and "waits for its customer to confirm it" in says

    await _ok(receive(side, code))  # and the return goes on as it was
    await _ok(write_down(side, 5_000))
    assert [gold for _, gold in await ledger()] == [40_000, 40_000, 5_000]


@pytest.mark.parametrize("sent, says", [
    ({"type": "refund"}, "Use the customer refund flow for cancelled orders."),
    ({"type": "payout"}, "Use the customer refund flow for cancelled orders."),
    ({"total_gold": 40_000}, "This order is cancelled, so its price does not change. Write down only the gold that arrived."),
])
@pytest.mark.parametrize("side", SIDES)
async def test_nothing_else_is_written_down_in_a_cancelled_order(side, sent, says, write_down, order, ledger, db_session):
    assert _refusal(await write_down(side, **sent)) == (409, says)

    await db_session.refresh(order)
    assert await ledger() == [] and (order.gold_paid, order.total_gold) == (0, 100_000)


# ------------------------------------------------------------------------------------------- at the same time


@pytest.fixture
async def apart(session_factory, test_app, customer_user, admin_user, test_service):
    """A cancelled order, and an admin whose requests have a connection each, as in production."""
    order = _new_order(customer_user.id, test_service.id, status=OrderStatus.CANCELLED)
    async with session_factory() as session:
        session.add(order)
        await session.commit()

    async def own_session():
        async with session_factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    test_app.dependency_overrides[get_db] = own_session
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=test_app), base_url="http://localhost",
        headers={"Authorization": f"Bearer {make_token(admin_user.discord_id)}"},
    ) as admin:
        yield order, admin
    async with session_factory() as session:
        ledger = [str(one) for one in await session.scalars(select(Transaction.id).where(Transaction.order_id == order.id))]
        await session.execute(delete(AuditLog).where(AuditLog.resource_id.in_([str(order.id), *ledger])))
        await session.execute(text("DELETE FROM notifications WHERE order_id = :order"), {"order": order.id})
        await session.execute(delete(Transaction).where(Transaction.order_id == order.id))
        await session.execute(delete(Order).where(Order.id == order.id))
        await session.commit()


async def test_two_admins_at_once_do_not_lose_gold(apart, session_factory):
    """Each one has another part. Who comes second reads what there is now, and writes theirs with that."""
    order, admin = apart
    sent = {**PAYING, "order_id": str(order.id), "type": "payment", "payment_code": order.verification_code}

    async def saw() -> int:
        async with session_factory() as session:
            return await session.scalar(select(Order.gold_paid).where(Order.id == order.id)) or 0

    async def write(gold: int) -> int:
        """Until it is written: how many times they had to look again."""
        for again in range(5):
            answer = await admin.post("/transactions", json={**sent, "gold_amount": gold, "arrived_before": await saw()})
            if answer.status_code == 200:
                return again
            assert _refusal(answer)[0] == 409 and "Look at it again" in _refusal(answer)[1], answer.text
        raise AssertionError(f"{gold}g was never written")

    await asyncio.gather(*(write(gold) for gold in (30_000, 12_000, 500)))

    async with session_factory() as session:
        assert await session.scalar(select(Order.gold_paid).where(Order.id == order.id)) == 42_500


async def test_two_refunds_at_once_give_back_only_what_there_is(apart, session_factory):
    """Of an order that goes on. The second one waits for the first, and reads how much it left."""
    order, admin = apart
    async with session_factory() as session:
        await session.execute(update(Order).where(Order.id == order.id).values(status=OrderStatus.CONFIRMED, gold_paid=50_000))
        await session.commit()
    sent = {**PAYING, "order_id": str(order.id), "type": "refund", "gold_amount": 30_000, "arrived_before": 50_000}

    answers = sorted(await asyncio.gather(*(admin.post("/transactions", json=sent) for _ in range(2))), key=lambda one: one.status_code)

    assert answers[0].status_code == 200, answers[0].text
    assert _refusal(answers[1]) == (409, "The gold of this order changed a moment ago. Look at it again before you write more.")
    assert _refusal(await admin.post("/transactions", json={**sent, "arrived_before": 20_000})) == (
        400, "A refund cannot be of more gold than the customer has paid: 20,000g")
    async with session_factory() as session:
        assert await session.scalar(select(Order.gold_paid).where(Order.id == order.id)) == 20_000


async def test_gold_that_arrives_while_it_is_given_back_is_in_one_of_the_two(apart, session_factory):
    """Either the return is of all of it, or it was sent first and this gold is written down later: never lost, nor in between."""
    order, admin = apart
    sent = {**PAYING, "order_id": str(order.id), "type": "payment", "payment_code": order.verification_code}
    await _ok(admin.post("/transactions", json={**sent, "gold_amount": 30_000, "arrived_before": 0}))

    more, back = await asyncio.gather(
        admin.post("/transactions", json={**sent, "gold_amount": 7_000, "arrived_before": 30_000}),
        admin.post(f"/orders/{order.id}/refund/send", json={"amount": 30_000}),
    )

    assert sorted((more.status_code, back.status_code)) == [200, 409], (more.text, back.text)
    async with session_factory() as session:
        saved = await session.get(Order, order.id)
        assert (saved.gold_paid, saved.refund_amount) == ((37_000, None) if more.status_code == 200 else (30_000, 30_000))


# ------------------------------------------------------------------------------------------- what is kept for refunds


@pytest.fixture
def owed(admin_client):
    async def read() -> tuple[int, int]:
        summary = await _ok(admin_client.get("/transactions/stats/summary"))
        return summary["pending_refunds"], summary["net_gold"] - summary["pending_refunds"]
    return read


@pytest.fixture
def decided(db_session, customer_user, test_service):
    """An order with a dispute that an admin resolved."""
    async def make(
        refund: int | None, how: DisputeResolution, paid: int = 100_000, *, now: DisputeStatus = DisputeStatus.RESOLVED,
        given_back: timedelta | None = None, **values,
    ) -> Order:
        order = _new_order(customer_user.id, test_service.id, **{
            "status": OrderStatus.COMPLETED, "gold_paid": paid, "completed_at": _now(), **values,
        })
        db_session.add(order)
        await db_session.flush()
        db_session.add_all([
            Transaction(order_id=order.id, type=TransactionType.PAYMENT, gold_amount=paid, **PAYING),
            Dispute(
                order_id=order.id, customer_id=customer_user.id, category=DisputeCategory.OTHER, subject="Late", description="Late",
                status=now, resolution_type=how, refund_amount=refund, created_at=_now() - timedelta(hours=1),
                resolved_at=_now() - timedelta(minutes=1),
            ),
        ])
        if given_back:
            db_session.add(Transaction(
                order_id=order.id, type=TransactionType.REFUND, gold_amount=30_000, created_at=_now() - given_back, **PAYING,
            ))
            order.gold_paid -= 30_000
        await db_session.commit()
        return order
    return make


PART, ALL, NONE = DisputeResolution.PARTIAL_REFUND, DisputeResolution.FULL_REFUND, DisputeResolution.NO_ACTION


@pytest.mark.parametrize("refund, how, paid, values, kept", [
    (30_000, PART, 100_000, {}, 30_000), (100_000, ALL, 100_000, {}, 100_000),
    (100_000, ALL, 60_000, {}, 60_000),  # nobody is owed what they did not send
    (None, NONE, 100_000, {}, 0),
    (30_000, PART, 100_000, {"status": OrderStatus.CANCELLED}, 100_000),  # all of it is owed already, and only once
], ids=["a part", "everything", "not all was paid", "no refund", "it is cancelled too"])
async def test_what_a_dispute_decided_is_not_gold_of_the_platform(refund, how, paid, values, kept, decided, owed):
    before, free = await owed()

    await decided(refund, how, paid, **values)

    now, left = await owed()
    assert (now - before, left - free) == (kept, paid - kept)


async def test_it_goes_down_as_it_is_given_back(decided, owed, admin_client):
    before, _ = await owed()
    order = await decided(30_000, PART)

    for given, left in ((10_000, 20_000), (20_000, 0)):
        await _ok(admin_client.post("/transactions", json={
            **PAYING, "order_id": str(order.id), "gold_amount": given, "type": "refund", "arrived_before": order.gold_paid,
        }))
        assert (await owed())[0] - before == left


@pytest.mark.parametrize("ago, kept", [(timedelta(minutes=30), 0), (timedelta(hours=2), 30_000)], ids=["during it", "before it"])
async def test_what_was_given_back_before_the_dispute_was_resolved(ago, kept, decided, owed):
    """An admin gives the gold back and closes the dispute after that: nothing is owed. What was given back before anybody complained
    was for something else."""
    before, _ = await owed()

    await decided(30_000, PART, given_back=ago)

    assert (await owed())[0] - before == kept


async def test_a_dispute_that_was_closed_later_still_owes_its_gold(decided, owed):
    before, _ = await owed()

    await decided(30_000, PART, now=DisputeStatus.CLOSED)

    assert (await owed())[0] - before == 30_000
