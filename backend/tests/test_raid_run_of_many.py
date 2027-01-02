"""Many customers want the seats of one raid run at the same moment.

Each payment that somebody said, or that an admin confirmed, looked at every seat that waited, one by one and twice, each with its lock and its questions.

Covers:
- A payment locks and asks about the seats that have something to do, and not about each one that waits
- Who has something to do is still found: they wait, they can pay again, the seat is of somebody else, the sales moved, and each hears it once
- What was read of all of them is from a moment before: each one is looked at again once it is locked
- The page of a run asks the same questions however many people are in it
- A payment that an admin confirms for a seat that is gone cancels it, and the pages hear what a cancellation changes
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi import BackgroundTasks
from sqlalchemy import event, func, select, update

from app.models.notification import Notification
from app.models.order import Order, OrderStatus
from app.models.raid import RaidRun, RaidSeat
from app.services import raid_seats
from tests.test_friend_reward import account, web  # noqa: F401  fixtures
from tests.test_payment_deadline import _now
from tests.test_raid_prices import buy, new_raid, raid  # noqa: F401  fixtures
from tests.test_raid_runs import _row, apart, form, schedule  # noqa: F401  fixtures
from tests.test_raid_seats import _order, confirm, rush  # noqa: F401  the last two are fixtures
from tests.test_rates_and_rewards import saved  # noqa: F401  the tiers of a new database
from tests.test_team_invitations import _messages, pages  # noqa: F401  the last one is a fixture

pytestmark = pytest.mark.asyncio(loop_scope="session")

WAITS, FREE, GONE = "Wait, Do Not Send the Gold Yet", "You Can Send the Gold Now", "Do Not Send the Gold"


@pytest.fixture
def asked(db_engine):
    """What the database is asked from now on. `locks`: of which table a row was locked."""
    class Asked(list):
        def locks(self, table: str) -> int:
            return sum("FOR UPDATE" in one and f"FROM {table} " in " ".join(one.split()) for one in self)
    seen = Asked()

    def record(_conn, _cursor, statement, *_):
        if not statement.startswith(("SAVEPOINT", "RELEASE", "ROLLBACK")):
            seen.append(statement)
    event.listen(db_engine.sync_engine, "before_cursor_execute", record)
    yield seen
    event.remove(db_engine.sync_engine, "before_cursor_execute", record)


@pytest.fixture
def run_of(schedule, form, account, buy, db_session, web):  # noqa: F811
    """A run with so many seats, and so many customers who ordered one and have not paid it."""
    async def make(seats: int, customers: int):
        run = await schedule(seats=seats, boosters=10, roles=None, armor=None, sells=[{**form()["sells"][1], "max_sold": None}])
        people = []

        async def more(many: int) -> None:
            row = await _row(db_session, run)
            for _ in range(many):
                who = await account(f"Rush{len(people)}")
                people.append((who, await buy(row, "Shared loot", customer_id=who.id, status=OrderStatus.PENDING, character_class="mage")))

        async def pays(number: int) -> None:
            who, order = people[number]
            answer = await web(who, "POST", f"/orders/{order.id}/submit-payment")
            assert answer.status_code == 200, answer.text
        await more(customers)
        return run, people, more, pays
    return make


async def _heard(db_session, people) -> list[list[str]]:
    """The titles in the bell of each one, the first one first."""
    return [list(await db_session.scalars(
        select(Notification.title).where(Notification.user_id == who.id).order_by(Notification.created_at))) for who, _ in people]


async def test_a_payment_does_not_look_at_each_seat_that_waits(run_of, confirm, asked, db_session):
    _, people, more, pays = await run_of(20, 4)
    await pays(0)  # the first one reads what the next ones find

    asked.clear()
    await pays(1)
    with_four = len(asked)
    locked = asked.locks("orders")

    await more(8)
    asked.clear()
    await pays(2)

    assert len(asked) <= with_four + 1, f"{with_four} questions with 4 customers, and {len(asked)} with 12"
    assert asked.locks("orders") == locked == 1  # the seat of whoever says it, and no other

    asked.clear()
    assert (await confirm(await _order(db_session, people[0][1].order_number))).status_code == 200
    assert asked.locks("orders") == 1


async def test_who_has_to_wait_hears_it_once_and_again_when_it_is_free(run_of, admin_client, confirm, db_session):
    """Two seats and five people. The others of the app are told by the same pass."""
    _, people, _, pays = await run_of(2, 5)

    await pays(0)
    assert await _heard(db_session, people) == [[]] * 5
    await pays(1)
    assert await _heard(db_session, people) == [[], [], [WAITS], [WAITS], [WAITS]]
    await pays(2)  # they had traded it already, and they do not wait for anybody now
    assert await _heard(db_session, people) == [[], [], [WAITS], [WAITS], [WAITS]]

    for number in (1, 2):
        refused = await admin_client.post(f"/admin/orders/{people[number][1].id}/reject-payment", json={"reason": "It is not in the mail"})
        assert refused.status_code == 200, refused.text
    assert [[title for title in theirs if title != "Payment Not Confirmed"] for theirs in await _heard(db_session, people)] == [
        [], *[[WAITS, FREE]] * 4]  # the second one waited too, for the one that had to be looked for

    for number in (0, 3):
        await pays(number) if number else None
        assert (await confirm(await _order(db_session, people[number][1].order_number))).status_code == 200
    states = [(await _order(db_session, order.order_number)).status.value for _, order in people]
    assert states == ["confirmed", "cancelled", "cancelled", "confirmed", "cancelled"]
    for number in (1, 2, 4):
        assert (await _heard(db_session, people))[number].count(GONE) == 1


async def test_the_time_to_pay_ends_with_the_sales_when_the_run_is_sooner(run_of, db_session):
    """Of who has not paid, and of who says that they did: the payment of that one can be refused."""
    run, people, _, pays = await run_of(5, 3)
    await pays(0)
    row = await _row(db_session, run)
    sooner = row.cancel_until = row.sales_close_at = _now() + timedelta(hours=5)
    later, before = sooner + timedelta(hours=1), sooner - timedelta(hours=1)
    for (_, order), due in zip(people, (later, later, before)):
        await db_session.execute(update(Order).where(Order.id == order.id).values(payment_due_at=due))
    await db_session.commit()

    await raid_seats.follow_run(db_session, row.id, BackgroundTasks())

    assert [(await _order(db_session, order.order_number)).payment_due_at for _, order in people] == [sooner, sooner, before]


async def test_a_seat_is_looked_at_again_once_it_is_locked(rush, session_factory, monkeypatch):  # noqa: F811
    """All of them are read at once and without a lock. Before the second one is told to wait, the payment that it waited for is refused: nobody hears
    what is not true any more, and nothing is left half way."""
    first, second = await rush.orders(*rush.customers[:2])
    async with session_factory() as db:
        await db.execute(update(Order).where(Order.id == second).values(payment_submitted_at=None))
        await db.commit()
    tells, told = raid_seats._tell_if_they_wait, []

    async def refused_meanwhile(db, order_id, tasks):
        async with session_factory() as other:
            await other.execute(update(Order).where(Order.id == first).values(payment_submitted_at=None))
            await other.commit()
        told.append((order_id, await tells(db, order_id, tasks)))
        return told[-1][1]
    monkeypatch.setattr(raid_seats, "_tell_if_they_wait", refused_meanwhile)

    async with session_factory() as db:
        await raid_seats.follow_run(db, rush.run_id, BackgroundTasks())

    assert (second, False) in told
    async with session_factory() as db:
        assert list(await db.scalars(select(RaidSeat.told_to_wait).where(RaidSeat.order_id.in_([first, second])))) == [False, False]
        assert await db.scalar(select(func.count(Notification.id)).where(Notification.order_id == second)) == 0


async def test_a_seat_that_is_taken_meanwhile_is_not_cancelled_for_what_was_read(rush, session_factory, monkeypatch):  # noqa: F811
    """The run had no seat left for it when all of them were read, and it has one when this one is locked."""
    first, second = await rush.orders(*rush.customers[:2])
    async with session_factory() as db:
        await db.execute(update(Order).where(Order.id == first).values(status=OrderStatus.CONFIRMED))
        await db.execute(update(Order).where(Order.id == second).values(payment_submitted_at=None))
        await db.commit()
    follows = raid_seats._follow

    async def room_meanwhile(db, order_id):
        async with session_factory() as other:
            await other.execute(update(RaidRun).where(RaidRun.id == rush.run_id).values(seats=2))
            await other.commit()
        return await follows(db, order_id)
    monkeypatch.setattr(raid_seats, "_follow", room_meanwhile)

    async with session_factory() as db:
        await raid_seats.follow_run(db, rush.run_id, BackgroundTasks())

    assert await rush.status(first, second) == ["confirmed", "pending"]


async def test_the_page_of_a_run_does_not_ask_more_for_more_people(run_of, asked, web):  # noqa: F811
    """Each one of them has it open, and reads it again each time that somebody orders or pays."""
    run, people, more, pays = await run_of(20, 2)
    page = f"/raids/{run['number']}/seat"
    await web(people[0][0], "GET", page)

    asked.clear()
    seen = await web(people[0][0], "GET", page)
    with_two = len(asked)
    await more(6)
    await pays(3)
    asked.clear()
    again = await web(people[0][0], "GET", page)

    assert len(asked) == with_two <= 12, "\n".join(asked)
    assert (seen.json()["run"]["seats_left"], again.json()["run"]["seats_left"]) == (20, 19)
    assert (seen.json()["seat"]["can_pay"], again.json()["seat"]["can_pay"]) == (True, True)
    assert seen.json()["cannot_buy"] == again.json()["cannot_buy"] != None  # noqa: E711  they have a seat in it already


async def test_a_payment_without_a_seat_says_what_a_cancellation_changes(run_of, confirm, pages, admin_user, db_session):  # noqa: F811
    """The same button confirms it or gives the gold back: one puts an order in the queue, and the other takes one off and leaves gold to send."""
    _, people, _, pays = await run_of(1, 2)
    for number in range(2):
        await pays(number)
    staff = await pages(admin_user)
    for (who, order), said, lists in zip(people, ({}, {"give_back": True}), (["queue"], ["queue", "rolls", "owed"])):
        theirs = await pages(who)
        assert (await confirm(await _order(db_session, order.order_number), **said)).status_code == 200
        for page, yours in ((theirs, True), (staff, None)):
            heard = [one for one in _messages(page, "order_update") if one.get("order_id") == str(order.id) and "lists" in one]
            assert [(one["lists"], one.get("yours")) for one in heard] == [(lists, yours)]
