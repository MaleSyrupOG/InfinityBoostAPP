"""What only the admins are told, on the web and in Discord: what each notice says, who hears it and when it is not repeated.

Covers:
- The hour of a scheduled order comes and no character receives its gold: once each hour, whatever restarts or runs twice
- Who has to be paid when an order is completed, with the gold that is saved for each one
- The reminder of the ones who have waited for more than a day: once a day, the oldest first, and only of what nobody has sent
- A booster with three warnings, and the notices that Discord has already, which are not said there again
- The bell opens the page that the notice is about, as Discord and the phone do

Which events there are, and who hears each one, is the table of test_who_hears.py.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime, timedelta

import pytest
from fastapi import BackgroundTasks
from sqlalchemy import delete, func, select, update

from app import main
from app.models.advertiser_payment import AdvertiserPayment, AdvertiserPaymentStatus
from app.models.audit import AuditAction, AuditLog
from app.models.booster_payment import BoosterPayment, PaymentStatus
from app.models.notification import Notification
from app.models.order import BoosterRole, Faction, Order, OrderBooster, OrderBoosterStatus, OrderStatus, Region
from app.models.user import User, UserRole
from app.services import gold_receivers, owed_gold
from app.wording import time_mark
from tests.test_roll_expiry import _new_order, _now
from tests.test_team_invitations import _ok, _pushed, as_user, build, invite, invited, pages, person, pushes  # noqa: F401  fixtures
from tests.test_team_recovery import _late, team  # noqa: F401
from tests.test_who_hears import (  # noqa: F401  most of them are fixtures
    PENDING, PLAYING, _dispute, _do, _messages_of, _resolve, channel, emails, heard, hears, people, told, world,
)

pytestmark = pytest.mark.asyncio(loop_scope="session")

NOBODY = {"pay_to_character": None, "pay_to_realm": None}


def _past(minutes: int = 1) -> datetime:
    return (_now() - timedelta(minutes=minutes)).replace(microsecond=0)


async def _pass(db_session) -> None:
    await main.run_payment_deadlines(db_session)


@pytest.fixture
async def clerk(person):  # noqa: F811
    """An admin of the payments, who cannot open an order."""
    return await person("Clerk", "admin", role=UserRole.ADMIN, admin_permissions=["MANAGE_PAYMENTS"], discord_id="812300000000000001")


# ------------------------------------------------------------------------ a scheduled order that nobody can be paid for

MISSED = "No Gold Receiver for a Scheduled Order"


async def test_the_hour_of_an_order_that_cannot_be_paid_is_told(world, people, clerk, told, db_session, pushes):  # noqa: F811
    at = _past()
    w = await world(**PENDING, **NOBODY, scheduled_for=at, faction=Faction.ALLIANCE, region=Region.US)

    await _pass(db_session)

    message = (
        f"Order {w.number} of Carla was for {time_mark(at)}, and no character receives the gold of US Alliance, so it cannot be "
        "paid. Write one in Gold Receivers: its time to pay starts then."
    )
    note, = told.of("admin-notice")
    page = "/admin/payments/receivers"
    assert note == {
        "title": MISSED, "message": message, "url": page, "order_number": w.number, "call_admins": True, "ticket": None,
    }
    for admin in (people.admin, clerk):
        assert await _messages_of(db_session, admin) == [message]
    await _pushed()
    assert sorted((who, url) for who, _, _, url in pushes) == sorted([(people.admin.id, page), (clerk.id, page)])
    # It goes on waiting, and its customer reads nothing new
    order = await db_session.get(Order, w.order.id, populate_existing=True)
    assert order.status == OrderStatus.PENDING and await _messages_of(db_session, people.customer) == []


async def test_only_who_can_write_a_character_hears_it(world, person, told, db_session):  # noqa: F811
    seller = await person("Seller", "admin", role=UserRole.ADMIN, admin_permissions=["MANAGE_ORDERS"])
    await world(**PENDING, **NOBODY, scheduled_for=_past())

    await _pass(db_session)

    assert len(told.of("admin-notice")) == 1 and await _messages_of(db_session, seller) == []


@pytest.mark.parametrize("order", [
    {**NOBODY, "scheduled_for": None}, {**NOBODY, "scheduled_for": "later"}, {"scheduled_for": "past"},
    {**NOBODY, "scheduled_for": "past", "gold_paid": 30_000}, {**NOBODY, "scheduled_for": "past", "payment_submitted_at": _now()},
    {**NOBODY, "scheduled_for": "past", "status": OrderStatus.CANCELLED},
], ids=["it has no hour", "its hour has not come", "it has its character", "a part is paid", "the customer says that they paid", "cancelled"])
async def test_an_order_that_does_not_wait_for_a_character_is_not_told(order, world, told, db_session):  # noqa: F811
    hour = {"later": _now() + timedelta(hours=1), "past": _past(), None: None}[order["scheduled_for"]]
    await world(**{**PENDING, "payment_due_at": None, **order, "scheduled_for": hour})

    await _pass(db_session)

    assert told.of("admin-notice") == []


async def test_it_is_told_once_for_each_hour(world, told, db_session):  # noqa: F811
    w = await world(**PENDING, **NOBODY, scheduled_for=_past(90))
    for _ in range(3):  # what it told is in the order, so a restart changes nothing
        await _pass(db_session)
    assert len(told.of("admin-notice")) == 1

    async def give(hour: datetime) -> None:
        await db_session.execute(update(Order).where(Order.id == w.order.id).values(scheduled_for=hour))
        await db_session.commit()
        await _pass(db_session)

    await give(_now() + timedelta(hours=1))
    assert len(told.of("admin-notice")) == 1
    later = _past(5)
    await give(later)
    await _pass(db_session)

    first, second = told.of("admin-notice")
    assert time_mark(later) in second["message"] and first["message"] != second["message"]


async def test_an_order_that_gets_its_character_in_that_pass_is_not_told(world, told, db_session):  # noqa: F811
    from app.models.gold_receiver import GoldReceiver

    w = await world(**PENDING, **NOBODY, scheduled_for=_past())
    db_session.add(GoldReceiver(region=w.order.region, faction=w.order.faction, character_name="Bank", character_realm="Draenor"))
    await db_session.commit()

    await _pass(db_session)

    assert told.of("admin-notice") == [] and len(told.of("payment-details")) == 1


async def test_two_passes_at_once_tell_it_once(session_factory, customer_user, test_service, told, monkeypatch):  # noqa: F811
    """Two processes of the API go through the same orders."""
    async with session_factory() as session:
        order = _new_order(customer_user.id, test_service.id, ends_in_seconds=None)
        order.status, order.scheduled_for = OrderStatus.PENDING, _past()
        session.add(order)
        await session.commit()

    async def one() -> None:
        tasks = BackgroundTasks()
        async with session_factory() as session:
            await gold_receivers.tell_missed_hours(session, tasks)
        await tasks()
    try:
        await asyncio.wait_for(asyncio.gather(one(), one(), one()), timeout=20)
        assert [note["order_number"] for note in told.of("admin-notice")] == [order.order_number]
    finally:
        async with session_factory() as session:
            await session.execute(delete(Notification).where(Notification.order_id == order.id))
            await session.execute(delete(Order).where(Order.id == order.id))
            await session.commit()


async def test_an_order_that_cannot_be_told_does_not_stop_the_others(world, told, db_session, monkeypatch):  # noqa: F811
    first, second = [await world(**PENDING, **NOBODY, scheduled_for=_past(minutes)) for minutes in (9, 5)]
    tell = gold_receivers.tell_admins

    async def fail_one(db, *args, order, **more):
        if order.order_number == first.number:
            raise RuntimeError("The bell is broken")
        await tell(db, *args, order=order, **more)

    monkeypatch.setattr(gold_receivers, "tell_admins", fail_one)

    await _pass(db_session)

    assert [note["order_number"] for note in told.of("admin-notice")] == [second.number]


# ---------------------------------------------------------------------------------- who has to be paid for an order

OWED = "Payouts to Start"


async def _complete(w) -> None:
    await _ok(w.admin.post(f"/orders/{w.id}/complete"))


async def test_the_end_of_an_order_says_who_has_to_be_paid(world, people, clerk, told, db_session):  # noqa: F811
    """Its booster and the advertiser who booked it, with the gold that is saved for each one, and no code."""
    w = await world(**PLAYING, has="booster")

    await _complete(w)

    message = f"Order {w.number} is completed. To pay: Bruno 65,000g, and Ada 15,000g as its advertiser."
    assert told.of("admin-notice") == [{
        "title": OWED, "message": message, "url": "/admin/payments/booster", "order_number": w.number, "call_admins": False,
        "ticket": None,
    }]
    assert await _messages_of(db_session, people.admin) == await _messages_of(db_session, clerk) == [message]


async def test_each_booster_of_a_team_is_there_with_their_share(team, admin_client, told):  # noqa: F811
    """One notice for the order, and not one for each of them."""
    order, *_ = await team()
    told.clear()

    await _ok(admin_client.post(f"/orders/{order.id}/complete"))

    note, = told.of("admin-notice")
    share = order.total_gold * 65 // 100 // 3
    said = note["message"].removeprefix(f"Order {order.order_number} is completed. To pay: ").rstrip(".")
    *others, last = said.split(" and ")
    each = [*", ".join(others).split(", "), last]
    assert len(each) == 3 and all(one.endswith(f" {share:,}g") for one in each), note["message"]


async def test_an_order_that_only_owes_its_advertiser_opens_their_page(world, told):  # noqa: F811
    w = await world(**PLAYING, has="booster")
    await w.db.execute(update(OrderBooster).where(OrderBooster.order_id == w.order.id).values(payout_amount=0))
    await w.db.commit()

    await _complete(w)

    note, = told.of("admin-notice")
    assert note["message"] == f"Order {w.number} is completed. To pay: Ada 15,000g as its advertiser."
    assert note["url"] == "/admin/payments/advertiser"


async def test_an_order_that_owes_nothing_says_nothing(world, told, people, heard):  # noqa: F811
    w = await world(**PLAYING, has="booster", advertiser_id=None)
    await w.db.execute(update(OrderBooster).where(OrderBooster.order_id == w.order.id).values(payout_amount=0))
    await w.db.commit()

    await _complete(w)

    assert told.of("admin-notice") == [] and await heard(people.admin) == {}


async def test_a_run_can_say_it_with_the_same_function(db_session, told, admin_user):  # noqa: F811
    tasks = BackgroundTasks()

    await owed_gold.tell_owed(db_session, "RUN-12", [("Ana", 50_000), ("Bea", 40_000)], [], tasks)
    await tasks()

    note, = told.of("admin-notice")
    assert (note["message"], note["order_number"]) == ("RUN-12 is completed. To pay: Ana 50,000g and Bea 40,000g.", None)


# ------------------------------------------------------------------------------ who has waited for more than a day

WAIT = "Payouts Are Waiting"
NOON = (_now() + timedelta(days=1)).replace(hour=12, minute=0, second=0, microsecond=0)


@pytest.fixture
def owes(db_session, people, test_service):  # noqa: F811
    """An order that was completed some hours before NOON, and what is owed for it."""
    async def make(hours: float, booster: User | None = None, share: int = 65_000, advertiser: User | None = None, **values) -> Order:
        order = _new_order(people.customer.id, test_service.id, ends_in_seconds=None)
        order.status, order.gold_paid, order.completed_at = OrderStatus.COMPLETED, 100_000, NOON - timedelta(hours=hours)
        order.advertiser_id = advertiser.id if advertiser else None
        order.advertiser_commission_rate_bp = 1500 if advertiser else None
        for name, value in values.items():
            setattr(order, name, value)
        db_session.add(order)
        await db_session.flush()
        if booster:
            db_session.add(OrderBooster(
                order_id=order.id, booster_id=booster.id, role=BoosterRole.LEAD, status=OrderBoosterStatus.COMPLETED,
                payout_amount=share, completed_at=order.completed_at,
            ))
        await db_session.commit()
        return order
    return make


async def _remind(db_session, now: datetime = NOON) -> None:
    tasks = BackgroundTasks()
    await owed_gold.remind_owed(db_session, tasks, now)
    await tasks()


def _since(hours: float) -> str:
    return time_mark(NOON - timedelta(hours=hours))


async def test_whoever_waits_for_more_than_a_day_is_in_the_reminder(owes, people, clerk, told, db_session):  # noqa: F811
    await owes(23, people.former)
    late = await owes(30, people.booster)
    oldest = await owes(70, None, advertiser=people.advertiser)

    await _remind(db_session)

    message = (
        "2 people have waited for their gold for more than 24 hours: 80,000g in all.\n"
        f"Ada (advertiser) · 15,000g of {oldest.order_number} · since {_since(70)}\n"
        f"Bruno · 65,000g of {late.order_number} · since {_since(30)}"
    )
    assert told.of("admin-notice") == [{
        "title": WAIT, "message": message, "url": "/admin/payments/booster", "order_number": None, "call_admins": True, "ticket": None,
    }]
    assert await _messages_of(db_session, people.admin) == await _messages_of(db_session, clerk) == [message]


async def test_the_orders_of_one_person_are_one_line(owes, people, told, db_session):  # noqa: F811
    for hours in (30, 50, 20):
        await owes(hours, people.booster)

    await _remind(db_session)

    note, = told.of("admin-notice")
    assert note["message"] == (
        "1 person has waited for their gold for more than 24 hours: 130,000g in all.\n"
        f"Bruno · 130,000g of 2 orders · since {_since(50)}"
    )


async def test_nobody_who_waits_is_no_reminder(owes, people, told, db_session):  # noqa: F811
    await owes(20, people.booster, advertiser=people.advertiser)

    await _remind(db_session)

    assert told.of("admin-notice") == [] and await _messages_of(db_session, people.admin) == []
    assert await db_session.scalar(select(func.count()).where(AuditLog.action == AuditAction.PAYOUT_REMINDER_SENT)) == 0


async def test_it_is_said_once_a_day(owes, people, told, db_session):  # noqa: F811
    """And a restart does not repeat the one of today: it is in the audit log."""
    await owes(30, people.booster)

    await _remind(db_session, NOON.replace(hour=owed_gold.REMIND_AT) - timedelta(seconds=1))
    assert told.of("admin-notice") == []
    for now in (NOON, NOON + timedelta(minutes=15), NOON.replace(hour=23, minute=59)):
        await _remind(db_session, now)
    assert len(told.of("admin-notice")) == 1
    await _remind(db_session, NOON + timedelta(days=1))
    assert len(told.of("admin-notice")) == 2


async def test_two_reminders_at_once_are_one(session_factory, customer_user, booster_user, test_service, told):  # noqa: F811
    async with session_factory() as session:
        order = _new_order(customer_user.id, test_service.id, ends_in_seconds=None)
        order.status, order.completed_at = OrderStatus.COMPLETED, NOON - timedelta(hours=30)
        session.add(order)
        await session.flush()
        session.add(OrderBooster(
            order_id=order.id, booster_id=booster_user.id, role=BoosterRole.LEAD, status=OrderBoosterStatus.COMPLETED,
            payout_amount=65_000, completed_at=order.completed_at,
        ))
        await session.commit()

    async def one() -> None:
        async with session_factory() as session:
            await _remind(session)
    try:
        await asyncio.wait_for(asyncio.gather(one(), one(), one()), timeout=20)
        assert len(told.of("admin-notice")) == 1
    finally:
        async with session_factory() as session:
            await session.execute(delete(Notification).where(Notification.title == WAIT))
            await session.execute(delete(AuditLog).where(AuditLog.action == AuditAction.PAYOUT_REMINDER_SENT))
            await session.execute(delete(Order).where(Order.id == order.id))
            await session.commit()


@pytest.mark.parametrize("status, sent, waits", [
    (PaymentStatus.PENDING, False, True), (PaymentStatus.AWAITING_CONFIRMATION, True, False), (PaymentStatus.EXPIRED, True, False),
    (PaymentStatus.EXPIRED, False, True), (PaymentStatus.CANCELLED, True, True),
], ids=["prepared", "sent", "sent, and its code ran out", "it ran out before it was sent", "cancelled"])
async def test_a_booster_waits_until_the_gold_is_sent(status, sent, waits, owes, people, told, db_session):  # noqa: F811
    """What was sent only needs its receipt. What an admin has only prepared is still to be sent."""
    order = await owes(30, people.booster)
    db_session.add(BoosterPayment(
        booster_id=people.booster.id, admin_id=people.admin.id, amount=65_000, status=status, sent_at=_now() if sent else None,
        order_ids=json.dumps([str(order.id)]), payment_code=f"PAY-{uuid.uuid4().hex[:8].upper()}",
    ))
    await db_session.commit()

    await _remind(db_session)

    assert bool(told.of("admin-notice")) is waits
    assert "PAY-" not in str(told)


@pytest.mark.parametrize("status, sent, named, line", [
    ("pending", False, True, "30,000g of 2 orders · since {oldest}"), ("awaiting_confirmation", True, True, "15,000g of {last} · since {newest}"),
    ("expired", True, True, "15,000g of {last} · since {newest}"), ("confirmed", True, True, "15,000g of {last} · since {newest}"),
    # It names no order: that gold is of the oldest ones
    ("confirmed", True, False, "15,000g of {last} · since {newest}"), ("cancelled", True, True, "30,000g of 2 orders · since {oldest}"),
], ids=["prepared", "sent", "sent, and its code ran out", "confirmed", "confirmed, without its orders", "cancelled"])
async def test_an_advertiser_waits_until_the_gold_is_sent(status, sent, named, line, owes, people, told, db_session):  # noqa: F811
    first = await owes(70, advertiser=people.advertiser)
    last = await owes(30, advertiser=people.advertiser)
    await owes(5, advertiser=people.advertiser)  # this one has not waited for a day
    db_session.add(AdvertiserPayment(
        advertiser_id=people.advertiser.id, admin_id=people.admin.id, amount=15_000, status=AdvertiserPaymentStatus(status).value,
        sent_at=_now() if sent else None, order_ids=json.dumps([str(first.id)]) if named else None,
    ))
    await db_session.commit()

    await _remind(db_session)

    note, = told.of("admin-notice")
    text = line.format(oldest=_since(70), newest=_since(30), last=last.order_number)
    assert note["message"].splitlines()[1:] == [f"Ada (advertiser) · {text}"] and note["url"] == "/admin/payments/advertiser"


@pytest.mark.parametrize("hours, payouts, left, orders, since", [
    ((70,), [(5_000, "confirmed", (70,))], "10,000g", "the oldest", 70),
    ((70,), [(5_000, "awaiting_confirmation", (70,))], "10,000g", "the oldest", 70),
    # Advertiser Payouts names every order that is not paid, whatever its gold is: it is of the oldest ones
    ((70, 60, 50, 40), [(20_000, "confirmed", (70, 60, 50, 40))], "40,000g", "3 orders", 60),
    ((70, 60), [(5_000, "confirmed", (60,))], "25,000g", "2 orders", 70),
    # What is left of an order that was paid in part has no order to name, alone or with the next one
    ((70, 60), [(5_000, "confirmed", (70,)), (4_000, "confirmed", ())], "21,000g", "2 orders", 70),
    ((70, 60, 50), [(5_000, "confirmed", (70,)), (25_000, "confirmed", (60,))], "15,000g", "the newest", 50),
    ((70, 60), [(5_000, "confirmed", (70,)), (25_000, "awaiting_confirmation", (60,))], None, None, None),
], ids=[
    "a part of one order", "the same, only sent", "a part of all of them", "a part of the newest", "and a part of the rest",
    "and the rest with the next one", "nothing is left",
])
async def test_an_advertiser_who_was_paid_a_part_waits_for_the_rest(  # noqa: F811
    hours, payouts, left, orders, since, owes, people, told, db_session,
):
    made = {hour: await owes(hour, advertiser=people.advertiser) for hour in hours}
    for gold, status, named in payouts:
        db_session.add(AdvertiserPayment(
            advertiser_id=people.advertiser.id, admin_id=people.admin.id, amount=gold, status=status, sent_at=_now(),
            order_ids=json.dumps([str(made[hour].id) for hour in named]) if named else None,
        ))
    await db_session.commit()

    await _remind(db_session)

    orders = {"the oldest": made[hours[0]].order_number, "the newest": made[hours[-1]].order_number}.get(orders, orders)
    said = [note["message"].splitlines()[1:] for note in told.of("admin-notice")]
    assert said == ([[f"Ada (advertiser) · {left} of {orders} · since {_since(since)}"]] if left else [])


async def test_an_advertiser_who_was_paid_everything_is_not_there(owes, people, told, db_session):  # noqa: F811
    await owes(70, advertiser=people.advertiser)
    db_session.add(AdvertiserPayment(
        advertiser_id=people.advertiser.id, admin_id=people.admin.id, amount=15_000, status="confirmed", sent_at=_now(),
    ))
    await db_session.commit()

    await _remind(db_session)

    assert told.of("admin-notice") == []


async def test_a_list_that_does_not_fit_says_how_many_more_there_are(owes, person, told, db_session):  # noqa: F811
    """Discord takes 4096 characters."""
    for number in range(60):
        await owes(30 + number, await person(f"Booster with a long name {number:02d}"))

    await _remind(db_session)

    note, = told.of("admin-notice")
    first, *lines, last = note["message"].splitlines()
    assert first == f"60 people have waited for their gold for more than 24 hours: {60 * 65_000:,}g in all."
    assert lines[0].startswith("Booster with a long name 59 · ") and len(note["message"]) < 3900
    assert last == f"And {60 - len(lines)} more." and 20 < len(lines) < 60


async def test_the_list_is_not_in_the_pop_up_nor_in_the_phone(owes, people, pages, pushes, db_session):  # noqa: F811
    """A push takes 4 KB, and a pop-up with a list of a hundred people covers the page. Both open the page that has it."""
    await owes(30, people.booster)
    page = await pages(people.admin)

    await _remind(db_session)
    await _pushed()

    first = "1 person has waited for their gold for more than 24 hours: 65,000g in all."
    assert [message["data"]["message"] for message in page.sent if message["type"] == "notification"] == [first]
    assert [body for who, title, body, _ in pushes if who == people.admin.id] == [first]
    saved, = await _messages_of(db_session, people.admin)
    assert len(saved.splitlines()) == 2


async def test_the_reminder_runs_in_the_background(owes, people, told, db_session, monkeypatch):  # noqa: F811
    from contextlib import asynccontextmanager

    order = await owes(0, people.booster)
    await db_session.execute(update(OrderBooster).where(OrderBooster.order_id == order.id).values(completed_at=_now() - timedelta(hours=30)))
    await db_session.commit()
    monkeypatch.setattr(owed_gold, "REMIND_AT", 0)
    rounds = [None, None]

    @asynccontextmanager
    async def session():
        yield db_session

    async def wait(_seconds):
        if not rounds:
            raise asyncio.CancelledError
        rounds.pop()

    with monkeypatch.context() as patch:
        patch.setattr("app.database.async_session", session)
        patch.setattr(main.asyncio, "sleep", wait)
        with pytest.raises(asyncio.CancelledError):
            await main.payout_reminder_task()

    assert len(told.of("admin-notice")) == 1


# ------------------------------------------------------------------------------------------ the other notices


async def test_three_warnings_are_said_in_discord_without_calling_anybody(world, people, told, db_session):  # noqa: F811
    w = await world(**PLAYING, has="booster")
    await db_session.execute(update(User).where(User.id == people.booster.id).values(warning_count=2))
    await db_session.commit()

    await _do(_resolve(await _dispute(w), "booster_warning"), w)

    title = "Booster Warning Threshold: Bruno"
    message = "Booster Bruno has 3 warnings. Review for potential deactivation."
    assert told.of("admin-notice") == [{
        "title": title, "message": message, "url": f"/admin/people/users?user={people.booster.id}", "order_number": None, "call_admins": False, "ticket": None,
    }]
    assert await _messages_of(db_session, people.admin) == [message]
    assert told.early == ["dispute-created"]  # whoever opens it waits for its channel, and for nothing else


async def test_a_change_of_a_gold_receiver_stays_private(as_user, people, clerk, told, heard):  # noqa: F811
    """It is about where the gold goes: more people read the channel."""
    await _ok(as_user(people.admin).post("/admin/gold-receivers", json={
        "region": "eu", "faction": "horde", "character_name": "Bankalt", "character_realm": "Draenor",
    }))

    assert channel(told) == []
    assert await heard(clerk) == await heard(people.admin) == hears("Gold Receivers Changed")


async def test_a_team_that_is_late_is_not_said_twice(team, told, db_session, admin_user):  # noqa: F811
    """The bot says it by itself, in its ticket or in the channel: /assembly/timed-out."""
    order, *_ = await team(playing=False, mates=("healer",))
    await _late(db_session, order)
    told.clear()

    await main.run_team_times(db_session)

    assert channel(told) == []
    titles = await db_session.scalars(select(Notification.title).where(Notification.user_id == admin_user.id, Notification.order_id == order.id))
    assert "Team Not Complete" in list(titles)


async def test_an_admin_who_leads_the_late_team_hears_it_once(build, person, pushes, db_session):  # noqa: F811
    """As its leader, with the page where they invite."""
    both = await person("Both", "booster", "admin", admin_permissions=["MANAGE_ORDERS"])
    order = await build(boosters=3, leader=both)
    await _late(db_session, order)
    pushes.clear()

    await main.run_team_times(db_session)

    await _pushed()
    titles = list(await db_session.scalars(select(Notification.title).where(Notification.user_id == both.id)))
    assert titles.count("Team Not Complete") == 1
    assert [url for who, title, _, url in pushes if who == both.id and title == "Team Not Complete"] == ["/booster/orders"]


async def test_the_bell_opens_the_page_of_the_notice(world, people, clerk, as_user, db_session):  # noqa: F811
    """An admin of the payments cannot open an order, and the one of the orders wants the page where it is confirmed."""
    w = await world(**PENDING, **NOBODY, scheduled_for=_past())
    await _pass(db_session)
    await _ok(w.as_user(people.customer).post(f"/orders/{w.id}/submit-payment"))

    async def links(who: User) -> dict:
        listed = (await _ok(as_user(who).get("/notifications")))["notifications"]
        return {entry["title"]: (entry["order_number"], entry["url"]) for entry in listed}

    receivers = "/admin/payments/receivers"
    assert await links(clerk) == {MISSED: (None, receivers)}
    assert await links(people.admin) == {
        MISSED: (w.number, receivers), "Payment Marked as Sent": (w.number, f"/admin/orders/{w.id}"),
    }


async def test_a_bot_that_is_off_loses_only_its_part(world, people, told, db_session):  # noqa: F811
    told.refuses["admin-notice"] = None
    w = await world(**PENDING, **NOBODY, scheduled_for=_past())

    await _pass(db_session)
    await _pass(db_session)

    assert len(told.of("admin-notice")) == 1  # it is not asked again
    message, = await _messages_of(db_session, people.admin)
    assert w.number in message
