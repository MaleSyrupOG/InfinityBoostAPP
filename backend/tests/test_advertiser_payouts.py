"""An order is in one payout of its advertiser: started alone or with others, and at the same time or later.

Covers:
- An order whose payout was confirmed, or whose gold was sent, does not go in another one, and the refusal says its number
- One that was only prepared is replaced by the new one, started in either way
- Two payouts of the same order that start at once: only one goes on
- Advertiser Payouts offers only the orders that are not in a confirmed payout. What is left of one that was paid in part has no
  order to name, and it is not paid twice either: nobody gets more than they earned
- Only the completed orders of that advertiser go in it
- What fails in a batch stops none of the others, and the ones that started are answered and told
- Each change of a payout waits for the one that is being saved: marking it as sent does not undo a cancellation or a receipt,
  and neither does reading them
- The ones that are open have a list of their own, however old they are, and one that was sent and whose code ran out gets another code. Until
  then its advertiser, who has the gold, still sees it
"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import timedelta

import pytest
from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import delete, select, update

from app.models.advertiser_payment import AdvertiserPayment, AdvertiserPaymentStatus
from app.models.audit import AuditLog
from app.models.marketing import AdvertiserTier
from app.models.notification import Notification
from app.models.order import Order, OrderStatus
from app.models.user import User, UserRole
from app.permissions import MANAGE_ORDERS, MANAGE_PAYMENTS
from app.routers import advertiser_payments
from tests.test_friend_reward import account, bought  # noqa: F401  fixtures
from tests.test_roll_expiry import _new_order, _now
from tests.test_team_invitations import as_user, person  # noqa: F401  fixtures
from tests.test_who_hears import told  # noqa: F401  a fixture

pytestmark = pytest.mark.asyncio(loop_scope="session")

PENDING, SENT, CONFIRMED, EXPIRED, CANCELLED = (
    getattr(AdvertiserPaymentStatus, name).value
    for name in ("PENDING", "AWAITING_CONFIRMATION", "CONFIRMED", "EXPIRED", "CANCELLED")
)


@pytest.fixture
async def seller(account) -> User:  # noqa: F811
    return await account(
        "Seller", role=UserRole.ADVERTISER, roles=["customer", "advertiser"], advertiser_tier=AdvertiserTier.BRONZE,
    )


@pytest.fixture
def earned(bought, customer_user, seller):  # noqa: F811
    async def add(**values) -> Order:
        return await bought(customer_user, 100_000, **{
            "advertiser_id": seller.id, "advertiser_commission_rate_bp": 1500, "status": OrderStatus.COMPLETED, **values,
        })
    return add


@pytest.fixture
def paid(db_session, seller, admin_user):
    """A payout of these orders that is there already."""
    async def add(status: str, *orders: Order, **values) -> AdvertiserPayment:
        payment = AdvertiserPayment(**{
            "advertiser_id": seller.id, "admin_id": admin_user.id, "amount": 15_000, "status": status,
            "order_ids": json.dumps([str(order.id) for order in orders]),
            "sent_at": _now() if status in (SENT, CONFIRMED) else None, **values,
        })
        db_session.add(payment)
        await db_session.commit()
        return payment
    return add


@pytest.fixture
def start(admin_client, seller):
    """Start a payout. Returns why not, or None."""
    async def send(bulk: bool, *orders: Order, amount: int = 15_000) -> str | None:
        item = {"advertiser_id": str(seller.id), "amount": amount, "order_ids": [str(order.id) for order in orders]}
        if not bulk:
            answer = await admin_client.post("/advertiser-payments/initiate", json=item)
            assert answer.status_code in (200, 409), answer.text
            return None if answer.status_code == 200 else answer.json()["detail"]
        answer = await admin_client.post("/advertiser-payments/initiate-bulk", json={"items": [item]})
        assert answer.status_code == 200, answer.text
        result, = answer.json()["results"]
        assert result["success"] is (result["error"] is None)
        return result["error"]
    return send


async def _statuses(db_session, seller: User) -> list[str]:
    return list(await db_session.scalars(
        select(AdvertiserPayment.status).where(AdvertiserPayment.advertiser_id == seller.id).order_by(AdvertiserPayment.created_at)
    ))


@pytest.mark.parametrize("status, sent, stays", [
    (SENT, True, True), (EXPIRED, True, True), (PENDING, False, False), (EXPIRED, False, False), (CANCELLED, True, False),
], ids=["sent", "sent, and written down as expired", "not sent", "not sent, and written down as expired", "cancelled after it was sent"])
async def test_a_payout_whose_code_ran_out_stays_with_its_advertiser_if_it_was_sent(
    status, sent, stays, earned, paid, seller, as_user, admin_client, db_session,  # noqa: F811
):
    """They have the gold in the game, and the payout went out of their page: nothing told them what to do."""
    payout = await paid(status, await earned(), sent_at=_now() - timedelta(hours=30) if sent else None, expires_at=_now() - timedelta(hours=6))

    async def mine() -> list[tuple]:
        answer = await as_user(seller).get("/advertiser-payments/my-payments")
        assert answer.status_code == 200, answer.text
        assert (answer.json()["confirmed"], answer.json()["total_earned"]) == ([], 0)
        return [(one["id"], one["status"], one["is_expired"], one["amount"]) for one in answer.json()["pending"]]

    assert await mine() == ([(str(payout.id), "expired", True, 15_000)] if stays else [])
    await db_session.refresh(payout)
    assert payout.status == status  # it is only read
    if stays:  # with another code it waits for them again
        assert (await admin_client.post(f"/advertiser-payments/{payout.id}/renew-code")).status_code == 200
        assert await mine() == [(str(payout.id), "awaiting_confirmation", False, 15_000)]


@pytest.mark.parametrize("bulk", [False, True], ids=["one", "several"])
@pytest.mark.parametrize("status, says", [
    (CONFIRMED, "already paid"), (SENT, "already in a payout that was sent"), (EXPIRED, "already in a payout that was sent"),
])
async def test_an_order_is_not_paid_twice(status, says, bulk, earned, paid, start, seller, db_session):
    first, second, third = [await earned() for _ in range(3)]
    await paid(status, first, second, sent_at=_now(), **({"expires_at": _now() - timedelta(hours=1)} if status == EXPIRED else {}))

    refused = await start(bulk, first, second, third)

    numbers = " and ".join(sorted([first.order_number, second.order_number]))
    assert refused.startswith(f"{numbers} are {says}"), refused
    assert await _statuses(db_session, seller) == [status]
    assert await start(bulk, third) is None


@pytest.mark.parametrize("bulk", [False, True], ids=["one", "several"])
@pytest.mark.parametrize("status", [PENDING, CANCELLED, EXPIRED])
async def test_one_whose_gold_was_never_sent_does_not_stop_the_next_one(status, bulk, earned, paid, start, seller, db_session):
    order = await earned()
    await paid(status, order)

    assert await start(bulk, order) is None

    assert await _statuses(db_session, seller) == [CANCELLED if status == PENDING else status, PENDING]


@pytest.fixture
async def another(account, earned) -> User:  # noqa: F811
    """Another advertiser, with an order of their own."""
    who = await account("Another", role=UserRole.ADVERTISER, roles=["customer", "advertiser"], advertiser_tier=AdvertiserTier.BRONZE)
    await earned(advertiser_id=who.id)
    return who


async def test_the_other_payouts_of_a_batch_go_on(admin_client, earned, paid, seller, another):
    order = await earned()
    await paid(CONFIRMED, order)

    answer = await admin_client.post("/advertiser-payments/initiate-bulk", json={"items": [
        {"advertiser_id": str(seller.id), "amount": 15_000, "order_ids": [str(order.id)]},
        {"advertiser_id": str(another.id), "amount": 5},
    ]})

    assert [(one["success"], order.order_number in (one["error"] or "")) for one in answer.json()["results"]] == [
        (False, True), (True, False),
    ]


async def test_what_breaks_one_of_a_batch_does_not_lose_the_ones_before(session_factory, saved, admin_user, monkeypatch):
    """They are saved already: the admin needs their codes, and their advertisers have to hear of them. The session of a request,
    and not the one that the tests share: there, nothing is lost with a rollback."""
    code = advertiser_payments.generate_payment_code
    codes = iter([code])
    monkeypatch.setattr(advertiser_payments, "generate_payment_code", lambda: next(codes)())  # and then it breaks
    item = advertiser_payments.InitiatePaymentRequest(
        advertiser_id=saved.advertiser_id, amount=5_000, order_ids=json.loads(saved.order_ids),
    )
    tasks = BackgroundTasks()

    async with session_factory() as session:
        admin = await session.get(User, admin_user.id)
        answer = await advertiser_payments.initiate_bulk_payments(
            advertiser_payments.BulkInitiateRequest(items=[item, item]), tasks, admin, session, None,
        )

    first, second = answer.results
    assert (first.success, second.success, second.error) == (True, False, "Internal error")
    async with session_factory() as session:
        started = await session.get(AdvertiserPayment, first.payment_id)
        assert (started.payment_code, started.status) == (first.payment_code, PENDING)
        said = await session.scalars(select(Notification.title).where(Notification.user_id == saved.advertiser_id))
        assert said.all() == ["Payout Replaced"]
    assert len(tasks.tasks) == 1  # and in Discord


async def test_advertiser_pays_offers_only_what_is_not_paid(admin_client, earned, paid, start, seller):
    old, new = await earned(), await earned()
    await paid(CONFIRMED, old)

    offered = (await admin_client.get("/admin/advertiser-earnings")).json()["advertisers"]

    mine = next(one for one in offered if one["id"] == str(seller.id))
    assert (mine["unpaid"], mine["unpaid_order_ids"]) == (15_000, [str(new.id)])
    assert await start(True, new) is None


@pytest.mark.parametrize("bulk", [False, True], ids=["one", "several"])
async def test_what_is_left_of_a_part_is_paid_once(bulk, admin_client, earned, paid, start, seller, db_session):
    """The admin pays a part of what an order gave. The panel offers the rest without its order, which was paid already."""
    await paid(CONFIRMED, await earned(), amount=5_000)
    offered = (await admin_client.get("/admin/advertiser-earnings")).json()["advertisers"]
    mine = next(one for one in offered if one["id"] == str(seller.id))
    assert (mine["unpaid"], mine["unpaid_order_ids"]) == (10_000, [])

    assert await start(bulk, amount=10_001) == "Only 10,000g is left to pay to this advertiser"
    assert await start(bulk, amount=10_000) is None
    assert await start(bulk, amount=10_000) is None  # another admin: only prepared, so it takes its place
    assert await _statuses(db_session, seller) == [CONFIRMED, CANCELLED, PENDING]

    rest = await db_session.scalar(select(AdvertiserPayment).where(
        AdvertiserPayment.advertiser_id == seller.id, AdvertiserPayment.status == PENDING,
    ))
    assert (await admin_client.post(f"/advertiser-payments/{rest.id}/mark-sent")).status_code == 200
    why = "left to pay to this advertiser: 10,000g is in payouts that are not confirmed yet. If that gold never arrived, cancel them first"
    assert await start(bulk, amount=10_000) == f"Nothing is {why}"
    rest.expires_at = _now() - timedelta(minutes=1)  # its code ran out: the gold can have arrived all the same
    await db_session.commit()
    assert await start(bulk, amount=1) == f"Nothing is {why}"

    # With a new order, the panel offers all that is left with that order: a part of it is on its way.
    new = await earned()
    assert await start(bulk, new, amount=25_000) == f"Only 15,000g is {why}"
    assert await start(bulk, new, amount=15_000) is None
    assert (await admin_client.post(f"/advertiser-payments/{rest.id}/cancel", json={"never_arrived": True})).status_code == 200
    assert await start(bulk, new, amount=25_000) is None
    assert await _statuses(db_session, seller) == [CONFIRMED, CANCELLED, CANCELLED, CANCELLED, PENDING]


async def test_one_prepared_for_other_orders_counts_too(earned, paid, start):
    """Nothing says that it will not be sent."""
    first, second = await earned(), await earned()
    await paid(PENDING, first)

    assert (await start(False, second, amount=16_000)).startswith("Only 15,000g is left to pay")
    assert await start(False, second) is None


@pytest.mark.parametrize("bulk", [False, True], ids=["one", "several"])
async def test_only_their_completed_orders_go_in_it(bulk, earned, start, another, seller, db_session):
    theirs, playing, of_another = await earned(), await earned(status=OrderStatus.IN_PROGRESS), await earned(advertiser_id=another.id)

    refused = await start(bulk, theirs, playing, of_another)

    numbers = " and ".join(sorted([playing.order_number, of_another.order_number]))
    assert refused == f"{numbers} are not among the completed orders of this advertiser"
    assert await _statuses(db_session, seller) == []


async def test_an_order_is_the_same_however_its_id_is_written(admin_client, earned, paid, seller):
    order = await earned()
    await paid(CONFIRMED, order)

    for written in (str(order.id).upper(), order.id.hex):
        refused = await admin_client.post("/advertiser-payments/initiate", json={
            "advertiser_id": str(seller.id), "amount": 15_000, "order_ids": [written],
        })
        assert (refused.status_code, refused.json()["detail"]) == (409, f"{order.order_number} is already paid to this advertiser")


# ---------------------------------------------------------------------------------------- at the same time


@pytest.fixture
async def saved(session_factory, customer_user, admin_user, test_service):
    """An order of an advertiser and what is made about it, saved for every session."""
    seller_id = uuid.uuid4()
    order = _new_order(customer_user.id, test_service.id, ends_in_seconds=None)
    order.status, order.advertiser_id, order.gold_paid = OrderStatus.COMPLETED, seller_id, 100_000
    payment = AdvertiserPayment(
        advertiser_id=seller_id, admin_id=admin_user.id, amount=15_000, payment_code=f"T{uuid.uuid4().hex[:8].upper()}",
        order_ids=json.dumps([str(order.id)]), expires_at=_now() + timedelta(hours=1),
    )
    async with session_factory() as session:
        session.add(User(
            id=seller_id, discord_id=f"9{uuid.uuid4().int % 10**17:017d}", discord_username="Seller", role=UserRole.ADVERTISER,
            roles=["customer", "advertiser"], is_guild_member=True,
        ))
        await session.flush()
        session.add_all([order, payment])
        await session.commit()
    yield payment
    async with session_factory() as session:
        for table, owner in ((AdvertiserPayment, "advertiser_id"), (Notification, "user_id"), (Order, "advertiser_id"), (User, "id")):
            await session.execute(delete(table).where(getattr(table, owner) == seller_id))
        await session.commit()


def _start(session, payment: AdvertiserPayment, admin: User):
    return advertiser_payments.initiate_payment(advertiser_payments.InitiatePaymentRequest(
        advertiser_id=payment.advertiser_id, amount=15_000, order_ids=json.loads(payment.order_ids or "[]"),
    ), BackgroundTasks(), admin, session, None)


async def _status_of(session_factory, payment: AdvertiserPayment) -> str:
    async with session_factory() as session:
        return (await session.get(AdvertiserPayment, payment.id)).status


@pytest.mark.parametrize("names_its_order", [True, False])
async def test_two_payouts_that_start_at_once_leave_one(names_its_order, session_factory, saved, admin_user):
    if not names_its_order:  # what is left of an order that was paid in part
        async with session_factory() as session:
            await session.execute(update(AdvertiserPayment).where(AdvertiserPayment.id == saved.id).values(order_ids=None))
            await session.commit()
        saved.order_ids = None
    async with session_factory() as one, session_factory() as other:
        await asyncio.gather(_start(one, saved, admin_user), _start(other, saved, admin_user))

    async with session_factory() as session:
        statuses = await session.scalars(select(AdvertiserPayment.status).where(AdvertiserPayment.advertiser_id == saved.advertiser_id))
        assert sorted(statuses) == [CANCELLED, CANCELLED, PENDING]


@pytest.mark.parametrize("change", ["is confirmed", "is cancelled"])
async def test_marking_it_as_sent_waits_for_the_other_change(change, session_factory, saved, admin_user):
    after = CONFIRMED if change == "is confirmed" else CANCELLED
    async with session_factory() as first, session_factory() as second:
        await first.execute(update(AdvertiserPayment).where(AdvertiserPayment.id == saved.id).values(status=after))
        sending = asyncio.create_task(advertiser_payments.mark_payment_sent(saved.id, BackgroundTasks(), admin_user, second, None))
        done, _ = await asyncio.wait({sending}, timeout=1)
        assert not done
        await first.commit()
        with pytest.raises(HTTPException) as refused:
            await asyncio.wait_for(sending, timeout=10)
        await second.rollback()

    assert refused.value.detail == f"This payout cannot be marked as sent: it is {after.capitalize()}"
    assert await _status_of(session_factory, saved) == after


async def test_a_new_code_waits_for_a_cancellation_and_is_refused(session_factory, saved, admin_user):
    """Another admin cancels it at that moment: its orders are in the queue again, so its gold must not be confirmed too."""
    async with session_factory() as session:
        await session.execute(update(AdvertiserPayment).where(AdvertiserPayment.id == saved.id).values(
            status=SENT, sent_at=_now(), expires_at=_now() - timedelta(hours=1)))
        await session.commit()
    async with session_factory() as first, session_factory() as second:
        await first.execute(update(AdvertiserPayment).where(AdvertiserPayment.id == saved.id).values(status=CANCELLED))
        renewed = asyncio.create_task(advertiser_payments.renew_expired_code(saved.id, BackgroundTasks(), admin_user, second, None))
        done, _ = await asyncio.wait({renewed}, timeout=1)
        assert not done
        await first.commit()

        with pytest.raises(HTTPException) as refused:
            await asyncio.wait_for(renewed, timeout=10)
        assert refused.value.status_code == 409
        await second.rollback()


async def test_reading_the_payouts_changes_none(session_factory, saved, db_session):
    """An old code was written as expired by whoever looked at the page, over a receipt of that moment."""
    async with session_factory() as session:
        await session.execute(update(AdvertiserPayment).where(AdvertiserPayment.id == saved.id).values(
            expires_at=_now() - timedelta(minutes=1), status=SENT,
        ))
        await session.commit()

    async with session_factory() as confirming, session_factory() as reading:
        await confirming.execute(update(AdvertiserPayment).where(AdvertiserPayment.id == saved.id).values(status=CONFIRMED))
        seller = await reading.get(User, saved.advertiser_id)
        shown = await asyncio.wait_for(advertiser_payments.get_my_payments(seller, reading), timeout=10)
        await confirming.commit()

    assert ([one.status for one in shown.pending], shown.confirmed) == ([EXPIRED], [])  # as it was read
    assert await _status_of(session_factory, saved) == CONFIRMED


# -------------------------------------------------------------------------------------- what is open, and a new code


async def test_what_is_open_has_its_own_list_however_old_it_is(admin_client, earned, paid, seller):
    """The history has the last 50. One that was sent and whose code ran out waits until they confirm it or somebody cancels it."""
    hour, orders = timedelta(hours=1), [await earned() for _ in range(6)]
    prepared, sent, ran_out, marked = [await paid(status, order, created_at=_now() - 9 * hour, **more) for order, (status, more) in zip(orders, (
        (PENDING, {}), (SENT, {}), (SENT, {"expires_at": _now() - hour}), (EXPIRED, {"sent_at": _now(), "expires_at": _now() - hour}),
    ))]
    await paid(PENDING, orders[4], expires_at=_now() - hour)  # nobody sent it: its order is in the queue again
    for status in (CONFIRMED, CANCELLED):
        await paid(status, orders[5])

    listed = (await admin_client.get("/advertiser-payments/open")).json()["payments"]

    theirs = {one["id"]: (one["status"], bool(one["sent_at"])) for one in listed if one["advertiser_id"] == str(seller.id)}
    assert theirs == {str(prepared.id): (PENDING, False), str(sent.id): (SENT, True), str(ran_out.id): (EXPIRED, True), str(marked.id): (EXPIRED, True)}
    started = (await admin_client.get("/admin/owed")).json()["advertisers"]["started"]
    assert started["payouts"] == len(listed) and started["gold"] == sum(one["amount"] for one in listed)
    assert all("payment_code" not in one for one in listed)


@pytest.mark.parametrize("status", [SENT, EXPIRED])
async def test_a_code_that_ran_out_is_made_again_and_the_old_one_does_not_work(status, admin_client, as_user, earned, paid, seller, told, db_session):  # noqa: F811
    order = await earned()
    payment = await paid(status, order, sent_at=_now(), expires_at=_now() - timedelta(hours=1))
    old = payment.payment_code

    renewed = await admin_client.post(f"/advertiser-payments/{payment.id}/renew-code")

    assert renewed.status_code == 200, renewed.text
    code = renewed.json()["payment_code"]
    await db_session.refresh(payment)
    assert code != old and (payment.payment_code, payment.status, payment.amount) == (code, SENT, 15_000) and not payment.is_expired
    # They hear that the old one does not work. The new one is only in Discord: it says that the gold arrived
    note, = await db_session.scalars(select(Notification).where(Notification.user_id == seller.id))
    assert note.title == "New Payout Code" and code not in note.message and "Its code had run out" in note.message
    assert [(body["discord_id"], body["payment_code"]) for body in told.of("advertiser-payout-sent")] == [(seller.discord_id, code)]
    written = await db_session.scalar(select(AuditLog).where(AuditLog.resource_id == str(payment.id)))
    assert (written.action, written.resource_type, written.user_name) == ("override_status", "advertiser_payment", "TestAdmin")
    assert code not in str(written.details) and old not in str(written.details)

    refused = await as_user(seller).post("/advertiser-payments/confirm", json={"payment_code": old})
    assert (refused.status_code, refused.json()["detail"]) == (404, "Invalid payout code")
    assert (await as_user(seller).post("/advertiser-payments/confirm", json={"payment_code": code})).status_code == 200
    assert (await admin_client.post(f"/advertiser-payments/{payment.id}/renew-code")).status_code == 409


@pytest.mark.parametrize("status, more", [
    (PENDING, {}), (PENDING, {"expires_at": timedelta(hours=-1)}), (SENT, {}), (EXPIRED, {"expires_at": timedelta(hours=-1)}), (CANCELLED, {"sent_at": timedelta()}),
    (CONFIRMED, {}),
], ids=["started", "nobody sent it", "sent", "ran out without being sent", "cancelled", "confirmed"])
async def test_only_one_that_was_sent_and_ran_out_gets_another_code(status, more, admin_client, earned, paid, db_session):
    payment = await paid(status, await earned(), **{name: _now() + ago for name, ago in more.items()})
    before = payment.payment_code

    refused = await admin_client.post(f"/advertiser-payments/{payment.id}/renew-code")

    assert (refused.status_code, refused.json()["detail"]) == (409, "Only expired codes on sent payouts can be renewed")
    await db_session.refresh(payment)
    assert payment.payment_code == before


async def test_only_who_started_it_makes_the_code_again(as_user, person, earned, paid):  # noqa: F811
    """As for the boosters: it is who gives it to them."""
    payment = await paid(SENT, await earned(), expires_at=_now() - timedelta(hours=1))
    other = await person("Goldie", "admin", role=UserRole.ADMIN, admin_permissions=[MANAGE_PAYMENTS])
    planner = await person("Planner", "admin", role=UserRole.ADMIN, admin_permissions=[MANAGE_ORDERS])

    refused = await as_user(other).post(f"/advertiser-payments/{payment.id}/renew-code")

    assert (refused.status_code, refused.json()["detail"]) == (403, "Only the initiating admin can renew this code")
    for path in (f"/advertiser-payments/{payment.id}/renew-code", "/advertiser-payments/open"):
        assert (await (as_user(planner).post(path) if "renew" in path else as_user(planner).get(path))).status_code == 403
    assert (await as_user(other).post(f"/advertiser-payments/{uuid.uuid4()}/renew-code")).status_code == 404
