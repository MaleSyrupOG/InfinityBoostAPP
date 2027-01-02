"""What the boosters, the leader and the admins of a run are told: once on the web and once in Discord, also if the bot was off.

Covers:
- Each change of a run, whoever made it and on either side: who hears it, and who does not because they did it
- The notices with an hour are told once, to who they are for, and not when they are of no use any more
- Another date starts them again, but not the ones whose hour has passed in it too
- One that fails does not lose the others
- What Discord did not say waits for the bot, which asks for it, says it and marks it: a private message, or a notice for the admins
- A time is written so that each side shows it on the clock of whoever reads it, and a phone gets it in UTC
"""

from __future__ import annotations

import asyncio
import re
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import BackgroundTasks
from sqlalchemy import delete, select, update

from app.models.notification import AdminNotice, Notification
from app.models.order import OrderStatus
from app.models.raid import RaidSignup
from app.models.user import User, UserRole
from app.permissions import MANAGE_ORDERS
from app.services import raid_notices, raid_runs
from tests.test_payment_deadline import _now
from tests.test_raid_boosters import (  # noqa: F401  most of them are fixtures
    PRIEST, accepts, ask, bea, booster, cruz, done, signs_up,
)
from tests.test_raid_prices import buy, new_raid, raid, run_of  # noqa: F401  fixtures
from tests.test_raid_runs import _cancel, _in, _leads, _move, _row, account, ana, apart, edit, form, schedule, web  # noqa: F401  fixtures
from tests.test_team_invitations import _pushed, pushes  # noqa: F401  a fixture
from tests.test_who_hears import channel, emails, heard, hears, told  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

SIDES = ("web", "discord")
NOTHING: dict = {}


def mark(when: str | datetime) -> str:
    """How a notice says when: Discord shows it on the clock of whoever reads it, and so does the web."""
    at = datetime.fromisoformat(when) if isinstance(when, str) else when
    return f"<t:{int(at.replace(tzinfo=timezone.utc).timestamp())}:f>"


@pytest.fixture
async def night(schedule, ana, bea, cruz, signs_up, accepts, told, db_session):  # noqa: F811
    """A run that Ana leads, with Bea in it and Cruz waiting. What was told until here is forgotten."""
    run = await schedule(leader=_leads(ana), boosters=3, roles=None)
    await signs_up(bea, run)
    await signs_up(cruz, run, plays=PRIEST)
    await accepts(ana, run, bea)
    await _forget(db_session, told)
    return run


async def _forget(db_session, told) -> None:  # noqa: F811
    await _pushed()
    await db_session.execute(delete(Notification))
    await db_session.commit()
    told.clear()


async def _bell(db_session, who: User) -> Notification:
    return (await db_session.scalars(
        select(Notification).where(Notification.user_id == who.id).execution_options(populate_existing=True)
    )).one()


# ------------------------------------------------------------------------------------- what each change says


async def test_the_leader_and_who_gets_in_hear_it(schedule, ana, bea, admin_user, signs_up, accepts, heard, db_session, raid):  # noqa: F811
    run = await schedule(leader=_leads(ana))
    await signs_up(bea, run)
    assert await heard(bea) == NOTHING  # they know that they signed up
    name = run["name"]
    assert await heard(ana) == hears(f"You Lead {name}")

    await accepts(ana, run, bea)

    assert await heard(bea) == hears(f"You Are in {name}")
    said = await _bell(db_session, bea)
    assert said.message == f"You have a spot in {name} ({raid['name']}) as Fire Mage. It starts {mark(run['start_at'])}."
    assert said.url == f"/booster/raids/{run['number']}"


@pytest.mark.parametrize("side", SIDES)
async def test_each_answer_of_the_leader(side, night, ana, bea, cruz, done, accepts, ask, heard, told, db_session):  # noqa: F811
    name = night["name"]
    await done(side, ana, "POST", night, f"boosters/{cruz.id}/decline")
    assert (await heard(cruz), await heard(bea), await heard(ana)) == (hears(f"Not Chosen for {name}"), NOTHING, NOTHING)
    await _forget(db_session, told)

    await done(side, ana, "PUT", night, f"boosters/{bea.id}/spec", json={"spec": "arcane"})
    assert await heard(bea) == hears(f"You Play Arcane Mage in {name}")
    await done(side, ana, "PUT", night, f"boosters/{bea.id}/spec", json={"spec": "arcane"})  # nothing changed
    assert await heard(bea) == hears(f"You Play Arcane Mage in {name}")
    await _forget(db_session, told)

    await accepts(ana, night, cruz, side, instead_of=str(bea.id))
    assert (await heard(cruz), await heard(bea)) == (hears(f"You Are in {name}"), hears(f"Out of {name}"))


@pytest.mark.parametrize("side", SIDES)
async def test_the_leader_hears_that_somebody_cannot_come(side, night, ana, bea, cruz, done, heard, told, db_session):  # noqa: F811
    await done(side, cruz, "POST", night, "withdraw")
    assert await heard(ana) == NOTHING  # they only waited

    await done(side, bea, "POST", night, "withdraw")

    assert (await heard(ana), await heard(bea), channel(told)) == (hears(f"Bea Cannot Come to {night['name']}"), NOTHING, [])
    said = (await _bell(db_session, ana)).message
    assert "1 of 3 boosters" in said and "nobody waits for an answer" in said


@pytest.mark.parametrize("side", SIDES)
async def test_the_admins_hear_that_a_run_has_no_leader(side, night, ana, bea, admin_user, done, heard, told, db_session):  # noqa: F811
    await done(side, ana, "POST", night, "withdraw")

    title = f"{night['name']} Has No Leader"
    assert channel(told) == [(title, "channel", True)] and await heard(admin_user) == hears(title, discord=False)
    assert (await _bell(db_session, admin_user)).url == f"/admin/raids/{night['number']}"
    await _forget(db_session, told)

    await done(side, bea, "POST", night, "withdraw")  # there is no leader to tell
    assert channel(told) == [(f"Bea Cannot Come to {night['name']}", "channel", True)]


async def test_the_other_admins_hear_that_one_of_them_left_it_without_a_leader(
    night, edit, ana, admin_user, account, heard, told, db_session,  # noqa: F811
):
    other = await account("Other", role=UserRole.ADMIN, roles=["customer", "admin"], admin_permissions=[MANAGE_ORDERS])

    answer = await edit({**night, "version": 1}, leader=None, boosters=3, roles=None)
    assert answer.status_code == 200, answer.text

    title = f"{night['name']} Has No Leader"
    assert channel(told) == [(title, "channel", False)]  # nobody is called: one of them did it
    assert (await heard(other), await heard(admin_user)) == (hears(title, discord=False), NOTHING)
    assert "TestAdmin left" in (await _bell(db_session, other)).message and "Ana led it" in (await _bell(db_session, other)).message
    assert await heard(ana) == hears(f"Out of {night['name']}")


@pytest.mark.parametrize("changes", [{"is_banned": True}, {"roles": ["customer"]}], ids=["suspended", "no booster"])
async def test_a_leader_who_cannot_answer_is_no_leader_to_tell(changes, night, ana, bea, done, heard, told, admin_user, db_session):  # noqa: F811
    for name, value in changes.items():
        setattr(ana, name, value)
    await db_session.commit()

    await done("web", bea, "POST", night, "withdraw")

    title = f"Bea Cannot Come to {night['name']}"
    assert channel(told) == [(title, "channel", True)] and await heard(ana) == NOTHING
    assert await heard(admin_user) == hears(title, discord=False)
    assert "Its leader, Ana, cannot answer" in (await _bell(db_session, admin_user)).message


@pytest.mark.parametrize("keep, before", [(True, "Another Leader in {}"), (False, "Out of {}")])
async def test_another_leader(keep, before, night, ana, bea, cruz, admin_user, done, heard):  # noqa: F811
    await done("web", admin_user, "POST", night, "leader", json={"user_id": str(bea.id), "keep": keep})

    name = night["name"]
    assert (await heard(bea), await heard(ana), await heard(cruz)) == (hears(f"You Lead {name}"), hears(before.format(name)), NOTHING)


async def test_the_form_of_the_run_tells_the_same(night, edit, ana, bea, cruz, heard):  # noqa: F811
    """The leader and the date, in one step: each one reads what is theirs, once."""
    later = _in(days=9)
    answer = await edit({**night, "version": 1}, leader=_leads(bea), keep_leader=True, start_at=later, cancel_until=None, sales_close_at=None,
                        boosters=3, roles=None)
    assert answer.status_code == 200, answer.text

    name = night["name"]
    assert await heard(bea) == hears(f"You Lead {name}")
    assert await heard(cruz) == hears(f"{name} Has Another Date")
    both = [f"Another Leader in {name}", f"{name} Has Another Date"]
    assert {side: sorted(titles) for side, titles in (await heard(ana)).items()} == {"bell": both, "discord": both}


async def test_a_run_that_moves_and_one_that_is_cancelled(night, admin_client, ana, bea, cruz, heard, told, db_session, raid):  # noqa: F811
    name, later = night["name"], _in(days=9)

    moved = (await _move(admin_client, night, later)).json()

    for who in (ana, bea, cruz):  # also who waits: they may not be able to go that day
        assert await heard(who) == hears(f"{name} Has Another Date")
    said = (await _bell(db_session, bea)).message
    assert mark(later) in said and mark(night["start_at"]) in said
    await _forget(db_session, told)

    await _cancel(admin_client, moved)
    for who in (ana, bea, cruz):
        assert await heard(who) == hears(f"{name} Is Cancelled")
    assert (await _bell(db_session, bea)).message == f"{name} ({raid['name']}), of {mark(later)}, is cancelled, so nobody is paid for it."
    assert "sign-up is over" in (await _bell(db_session, cruz)).message


async def test_an_admin_who_plays_does_not_hear_what_they_did(schedule, admin_user, admin_client, ana, signs_up, accepts, heard):  # noqa: F811
    run = await schedule(leader=_leads(ana))
    await signs_up(admin_user, run)
    await accepts(admin_user, run, admin_user)
    await _move(admin_client, run, _in(days=9))

    assert await heard(admin_user) == NOTHING


async def test_the_admins_hear_that_discord_does_not_open_the_channel(night, bot_client, told, heard, admin_user):  # noqa: F811
    assert (await bot_client.post(f"/bot/raids/{night['number']}/no-channel")).status_code == 200

    title = f"{night['name']} Has No Channel"
    assert channel(told) == [(title, "channel", True)] and await heard(admin_user) == hears(title, discord=False)


async def test_the_admins_hear_once_that_there_is_no_channel(night, admin_client, bot_client, told):  # noqa: F811
    """The bot asks again after a restart, and another date does not change it. It is said again if it had opened in between."""
    async def no_channel() -> int:
        told.clear()
        assert (await bot_client.post(f"/bot/raids/{night['number']}/no-channel")).status_code == 200
        return len(channel(told))

    async def opens(where: str | None) -> None:
        await bot_client.put(f"/bot/raids/{night['number']}/channel", json={"channel_id": where, "pinned_id": where})

    assert (await no_channel(), await no_channel()) == (1, 0)
    assert (await _move(admin_client, night, _in(days=9))).status_code == 200
    assert await no_channel() == 0

    await opens("901")
    await opens(None)

    assert await no_channel() == 1


# ---------------------------------------------------------------------------------------- with an hour


async def _at(db_session, run: dict, **start) -> None:
    """The run starts so long from now, with its limits at the same distance from it."""
    row = await _row(db_session, run)
    later = _now().replace(microsecond=0) + timedelta(**start) - row.start_at
    row.start_at, row.cancel_until, row.sales_close_at = [when + later for when in (row.start_at, row.cancel_until, row.sales_close_at)]
    row.agreed_start_at = row.start_at
    await db_session.commit()


@pytest.fixture
def passes(db_session, told):  # noqa: F811
    async def go(times: int = 2) -> None:
        told.answered = True  # nobody waits for an answer
        for _ in range(times):
            await raid_notices.run_raid_notices(db_session)
    return go


async def test_nothing_is_told_before_its_hour(night, passes, ana, bea, admin_user, heard):  # noqa: F811
    await passes()

    assert [await heard(who) for who in (ana, bea, admin_user)] == [NOTHING] * 3


async def test_the_admins_decide_at_the_limit_to_cancel(night, passes, ana, bea, admin_user, heard, told, db_session, buy):  # noqa: F811
    await buy(await _row(db_session, night), "VIP", total_gold=1_200_000)
    await _at(db_session, night, hours=23)

    await passes()

    title = f"{night['name']} Is at Its Limit to Cancel"
    assert channel(told) == [(title, "channel", False)] and await heard(admin_user) == hears(title, discord=False)
    said = (await _bell(db_session, admin_user)).message
    # 780,000 of the seat that is sold and 7 of the cheapest, for three boosters
    share = (780_000 - 39_000) // 3 + 7 * (247_000 // 3)
    assert "1 of 8 seats" in said and "2 of 3 boosters" in said and f"about {share:,}g" in said and "move it or cancel it" in said
    assert [await heard(who) for who in (ana, bea)] == [NOTHING] * 2


async def test_the_admins_look_at_the_payments_when_the_sales_close(night, passes, admin_user, heard, told, buy, db_session):  # noqa: F811
    row = await _row(db_session, night)
    await buy(row, status=OrderStatus.PENDING, gold_paid=0, payment_submitted_at=_now())
    await _at(db_session, night, minutes=90)

    await passes()

    title = f"{night['name']} Has Payments to Check"
    assert [note for note in channel(told) if note[0] == title] == [(title, "channel", True)]


async def test_no_payments_to_check_is_not_said(night, passes, told, buy, db_session):  # noqa: F811
    await buy(await _row(db_session, night), status=OrderStatus.PENDING, gold_paid=0)
    await _at(db_session, night, minutes=90)

    await passes()

    assert [title for title, *_ in channel(told)] == [f"{night['name']} Is at Its Limit to Cancel"]


async def test_who_goes_is_reminded_an_hour_before(night, passes, ana, bea, cruz, heard, told, db_session):  # noqa: F811
    await _at(db_session, night, minutes=59)

    await passes()

    title = f"{night['name']} Starts Soon"
    assert (await heard(ana), await heard(bea), await heard(cruz)) == (hears(title), hears(title), NOTHING)
    said = (await _bell(db_session, bea)).message
    assert "as Fire Mage" in said and "Ana leads it" in said and "Áccéntúatíon-Argent Dawn" in said
    note = next(body for body in told.of("notification") if body["discord_id"] == bea.discord_id)
    assert note["status"] == "run_soon" and note["url"] == f"/booster/raids/{night['number']}"  # the bot puts the button under it


async def test_nobody_has_started_it(night, passes, ana, bea, admin_user, heard, told, db_session):  # noqa: F811
    await _at(db_session, night, minutes=-31)

    await passes()

    title = f"{night['name']} Has Not Started"
    # Its limits are of no use any more, nor is the reminder
    assert channel(told) == [(title, "channel", True)]
    assert (await heard(admin_user), await heard(ana), await heard(bea)) == (hears(title, discord=False), hears(title), NOTHING)


async def test_a_run_that_is_over_reminds_nobody(night, passes, admin_client, ana, heard, told, db_session):  # noqa: F811
    await _cancel(admin_client, night)
    await _at(db_session, night, minutes=-31)
    await _forget(db_session, told)

    await passes()

    assert channel(told) == [] and await heard(ana) == NOTHING


async def test_another_date_starts_them_again(night, passes, admin_client, ana, bea, heard, told, db_session):  # noqa: F811
    await _at(db_session, night, minutes=59)
    await passes()
    version = (await _row(db_session, night)).version
    await _forget(db_session, told)

    late = await _move(admin_client, {**night, "version": version}, _in(hours=3))  # its limit has passed there too
    assert late.status_code == 200, late.text
    await _forget(db_session, told)
    await passes()
    assert channel(told) == [] and await heard(bea) == NOTHING

    later = await _move(admin_client, {**night, "version": version + 1}, _in(days=3))
    assert later.status_code == 200, later.text
    await _forget(db_session, told)
    await passes()
    assert await heard(bea) == NOTHING
    await _at(db_session, night, minutes=40)
    await passes()

    title = f"{night['name']} Starts Soon"
    assert (await heard(bea), await heard(ana)) == (hears(title), hears(title))
    assert [note[0] for note in channel(told)] == [f"{night['name']} Is at Its Limit to Cancel"]


async def test_a_run_for_today_does_not_begin_with_what_has_passed(schedule, passes, told, ana, heard):  # noqa: F811
    run = await schedule(start_at=_in(hours=3), leader=_leads(ana))
    told.clear()

    await passes()

    assert channel(told) == [] and await heard(ana) == {"bell": [f"You Lead {run['name']}"]}


async def test_one_that_fails_does_not_lose_the_others(night, passes, ana, bea, heard, told, db_session, monkeypatch):  # noqa: F811
    async def fails(*_):
        raise RuntimeError("Something else")

    monkeypatch.setitem(raid_notices.TELL, "limit", fails)
    await _at(db_session, night, minutes=59)

    await passes()

    for who in (ana, bea):  # what fails is undone, and the session reads everybody again
        await db_session.refresh(who)
        assert await heard(who) == hears(f"{night['name']} Starts Soon")
    assert channel(told) == [] and "limit" in (await _row(db_session, night)).told  # it is lost, and not tried in every pass


async def test_the_reminder_is_of_who_was_in_when_it_was_written_down(night, passes, ana, bea, heard, db_session, monkeypatch):  # noqa: F811
    """Somebody can sign up, or go, between that and the message."""
    read = raid_notices.as_it_is

    async def then_somebody_goes(db, run):
        now = await read(db, run)
        if "soon" in run.told:
            await db.execute(delete(RaidSignup).where(RaidSignup.run_id == run.id, RaidSignup.booster_id == bea.id))
        return now

    monkeypatch.setattr(raid_notices, "as_it_is", then_somebody_goes)
    await _at(db_session, night, minutes=59)

    await passes()

    assert await heard(ana) == await heard(bea) == hears(f"{night['name']} Starts Soon")


async def test_two_passes_at_once_tell_it_once(session_factory, apart, admin_user, monkeypatch):  # noqa: F811
    """Two copies of the API: one of them has the run, and the other one goes on."""
    said = []

    async def tell_admins(db, permission, title, *_, **__):
        said.append(title)

    monkeypatch.setattr(raid_notices, "tell_admins", tell_admins)
    async with session_factory() as session:
        run = await raid_runs.schedule_run(session, apart, admin_user)
        now = _now()
        run.start_at, run.cancel_until, run.sales_close_at = now + timedelta(hours=5), now - timedelta(minutes=1), now + timedelta(hours=3)
        await session.commit()
    async with session_factory() as one, session_factory() as other:
        await asyncio.gather(raid_notices.run_raid_notices(one), raid_notices.run_raid_notices(other))

    assert said == [f"{run.name} Is at Its Limit to Cancel"]


# --------------------------------------------------------------------------- Discord, also after the bot was off


async def _waiting(bot_client) -> list[dict]:
    answer = await bot_client.get("/bot/notices")
    assert answer.status_code == 200, answer.text
    return answer.json()


async def _said(bot_client, notice_id: str):
    return await bot_client.post(f"/bot/notices/{notice_id}/said")


async def test_what_the_bot_did_not_hear_waits_for_it(night, bot_client, bea, cruz, ana, accepts, done, told):  # noqa: F811
    told.refuses = {"notification": None}  # it is off
    await done("web", ana, "POST", night, f"boosters/{bea.id}/decline")
    await done("web", ana, "POST", night, f"boosters/{cruz.id}/decline")

    first, second = await _waiting(bot_client)

    sent = told.of("notification")
    assert [first, second] == sent  # the same text, whoever brings it
    assert (first["discord_id"], first["title"], first["status"]) == (bea.discord_id, f"Out of {night['name']}", "run_out")
    assert (await _said(bot_client, first["notice_id"])).status_code == 200
    assert await _waiting(bot_client) == [second]
    assert (await _said(bot_client, first["notice_id"])).status_code == 200  # it says it again if it did not hear the answer


async def test_what_the_channel_of_the_admins_did_not_say_waits_too(night, bot_client, ana, admin_user, done, heard, told):  # noqa: F811
    """Once, and not once for each admin."""
    told.refuses = {"admin-notice": None}
    await done("web", ana, "POST", night, "withdraw")

    kept, = await _waiting(bot_client)

    assert [kept] == told.of("admin-notice") and (kept["title"], kept["call_admins"]) == (f"{night['name']} Has No Leader", True)
    assert await heard(admin_user) == hears(kept["title"], discord=False)
    for _ in range(2):  # it says it again if it did not hear the answer
        assert (await _said(bot_client, kept["notice_id"])).status_code == 200
        assert await _waiting(bot_client) == []


async def test_a_decision_that_nobody_can_take_any_more_does_not_wait(night, bot_client, passes, told, db_session):  # noqa: F811
    """The limit to cancel is of use until the run starts."""
    told.refuses = {"admin-notice": None}
    await _at(db_session, night, hours=2)
    await passes()
    kept = await db_session.scalar(select(AdminNotice).where(AdminNotice.title == f"{night['name']} Is at Its Limit to Cancel"))

    assert kept.discord_until == (await _row(db_session, night)).start_at
    assert [note["title"] for note in await _waiting(bot_client)] == [kept.title]
    kept.discord_until = _now()
    await db_session.commit()
    assert await _waiting(bot_client) == []


async def test_what_is_of_no_use_any_more_is_not_said(night, bot_client, bea, passes, told, db_session):  # noqa: F811
    told.refuses = {"notification": 503}
    await _at(db_session, night, minutes=59)
    await passes()
    assert {note["status"] for note in await _waiting(bot_client) if "discord_id" in note} == {"run_soon"}

    await db_session.execute(update(Notification).where(Notification.user_id == bea.id).values(discord_until=_now()))
    await db_session.commit()

    assert bea.discord_id not in {note.get("discord_id") for note in await _waiting(bot_client)}
    reminder = await db_session.scalar(select(Notification.discord_until).where(Notification.discord_until.is_not(None), Notification.look == "run_soon")
                                       .order_by(Notification.discord_until.desc()).limit(1))
    assert reminder == (await _row(db_session, night)).start_at  # nobody is reminded of a run that has started


async def test_the_other_notices_are_as_before(bot_client, customer_user, admin_client, told, db_session):  # noqa: F811
    """An order tells its customer in the moment. Those are not kept for later."""
    from app.models.notification import NotificationType
    from app.services.notification_service import notify_person

    tasks = BackgroundTasks()
    await notify_person(db_session, customer_user, NotificationType.PROGRESS_UPDATE, "Title", "Text", tasks)
    await tasks()

    assert await _waiting(bot_client) == [] and "notice_id" not in told.of("notification")[0]


async def test_only_the_bot_reads_them(client, bot_client):
    assert (await client.get("/bot/notices")).status_code == 401
    assert (await client.post(f"/bot/notices/{uuid.uuid4()}/said")).status_code == 401
    assert (await _said(bot_client, str(uuid.uuid4()))).status_code == 404


# ------------------------------------------------------------------------------------------------ the times


async def test_a_phone_reads_the_time_in_utc(night, admin_client, bea, pushes):  # noqa: F811
    await _move(admin_client, night, "2099-01-02T20:00:00")
    await _pushed()

    body, link = next((body, link) for user_id, _, body, link in pushes if user_id == bea.id)
    assert "Jan 2, 2099, 20:00 UTC" in body and "<t:" not in body and link == f"/booster/raids/{night['number']}"
    assert not re.search(r"<t:", str([body for *_, body, _ in pushes]))
