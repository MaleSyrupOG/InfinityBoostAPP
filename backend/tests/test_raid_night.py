"""The night of a run: it starts, its leader says how it went, each one reads their line, and an admin closes it. The same on the web and in
Discord.

Covers:
- Start: from an hour before, by who leads it or an admin, with who came. What is missing is said, and a payment that nobody checked asks once
- After it nobody buys, pays nor cancels, and somebody else takes the place of who is not there
- The report is of the whole run, it can be corrected until the run is closed, and each one hears their own line, once
- An admin with a seat in the run, or who was in it as a booster, leaves its report to the leader or to another admin, and does not make
  themselves its leader after it
- "This is not right": the leader and the admins hear it, and the admin reads it before they close the run
- Close: what goes back is worked out and can be changed, it is refused if the report changed or its leader did not finish, and it is done once
  and whole, also if the server stops in the middle
- A run where no boss died can be cancelled after its report, and everybody gets everything back
- With two connections at once: a customer who cancels and the start, two who start it, a report and the close, two who close it, and that
  whoever pays somebody too, or closes a seat, takes the locks in the order of everybody
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import timedelta

import pytest
from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import delete, func, select, update

from app.config import get_settings
from app.models.audit import AuditLog
from app.models.marketing import Affiliate
from app.models.notification import AdminNotice, Notification
from app.models.order import ActorType, Order, OrderBooster, OrderStatus
from app.models.raid import RaidRun, RaidSeat, RaidSignup
from app.models.user import User, UserRole
from app.permissions import MANAGE_ORDERS
from app.schemas.raid import RunClose, RunReport, RunStart
from app.services import raid_night, raid_runs, raid_seats
from app.services.state_machine import execute_status_transition
from tests.test_friend_reward import _waits, account, web  # noqa: F401  fixtures
from tests.test_payment_deadline import _now
from tests.test_raid_boosters import (  # noqa: F401  most of them are fixtures
    MAGE, PRIEST, _status, accepts, ask, bea, booster, cruz, done, signs_up,
)
from tests.test_raid_notices import NOTHING, _bell, _forget
from tests.test_raid_prices import new_raid, raid  # noqa: F401  fixtures
from tests.test_raid_runs import _cancel, _leads, _row, _why, apart, edit, form, schedule  # noqa: F401  fixtures
from tests.test_raid_seats import (  # noqa: F401  most of them are fixtures
    BOTH, _confirm, _order, _reasons, _seat, _second_waits, at, buys, confirm, eva, leo, mia, reserved, rush, seat_of, sent,
)
from tests.test_rates_and_rewards import saved  # noqa: F401  the tiers of a new database
from tests.test_team_invitations import pushes  # noqa: F401  a fixture
from tests.test_who_hears import channel as in_the_channel, emails, heard, hears, told  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.fixture
async def ana(booster) -> User:  # noqa: F811
    """Who leads."""
    return await booster("Ana")


async def its_hour(db_session, run: dict, **ahead) -> RaidRun:
    """The run starts in so much, and its sales and its limit to cancel have passed."""
    row, at_ = await _row(db_session, run), _now() + timedelta(**(ahead or {"minutes": 30}))
    row.start_at, row.sales_close_at, row.cancel_until = at_, min(at_, _now()) - timedelta(minutes=1), min(at_, _now()) - timedelta(minutes=2)
    row.agreed_start_at, row.told = at_, ["last_call", "limit", "sales", "soon"]
    await db_session.commit()
    return row


@pytest.fixture
def crew(schedule, ana, bea, cruz, signs_up, accepts):  # noqa: F811
    """A run that Ana leads, with Bea and Cruz in it."""
    async def make(**changes) -> dict:
        run = await schedule(**{"leader": _leads(ana), "boosters": 3, "roles": None, "armor": None, **changes})
        for who, plays in ((bea, MAGE), (cruz, PRIEST)):
            await signs_up(who, run, plays=plays)
            await accepts(ana, run, who)
        return run
    return make


@pytest.fixture
async def night(crew, reserved, eva, leo, told, db_session) -> dict:  # noqa: F811
    """Its hour is near. Eva has a VIP seat with the item, and Leo a shared one. What was told until here is forgotten."""
    run = await crew()
    await reserved(eva, run, "VIP", "Voidheart")
    await reserved(leo, run)
    await its_hour(db_session, run)
    await _forget(db_session, told)
    return run


@pytest.fixture
def started(night, done, ana, told, db_session):  # noqa: F811
    async def go(side: str = "web", by: User | None = None, **sent) -> dict:
        page = await done(side, by or ana, "POST", night, "start", json=sent)
        await _forget(db_session, told)
        return page
    return go


def said_of(page: dict, *, killed: int = 8, total: int = 8, gone: tuple = (), missing: tuple = (), item: str = "given", note: str = "") -> dict:
    """The report of a page of a run: by default everybody came and finished, and everything dropped."""
    return {
        "version": page["version"], "bosses_killed": killed, "bosses_total": total, "note": note,
        "finished": [one["booster_id"] for one in page["crew"] if one["name"] not in gone],
        "seats": [
            {"seat_id": one["seat_id"], "came": one["character_name"] not in missing, "item": item if one["item"] else None}
            for one in page["customers"]
        ],
    }


@pytest.fixture
def reports(night, ask, done, ana):  # noqa: F811
    async def send(side: str = "web", by: User | None = None, **said) -> dict:
        page = await done("web", by or ana, "GET", night, "crew")
        return await done(side, by or ana, "PUT", night, "report", json=said_of(page, **said))
    return send


@pytest.fixture
def closes(night, ask, admin_user):  # noqa: F811
    async def send(side: str = "web", by: User | None = None, returns: dict | None = None, **sent):
        page = (await ask("web", admin_user, "GET", night, "crew")).json()
        return await ask(side, by or admin_user, "POST", night, "close", json={
            "version": page["version"], "returns": [{"seat_id": seat, "gold": gold} for seat, gold in (returns or {}).items()], **sent,
        })
    return send


async def _orders(db_session, run: dict) -> list[Order]:
    row = await _row(db_session, run)
    return list(await db_session.scalars(
        select(Order).where(Order.raid_run_id == row.id).order_by(Order.created_at).execution_options(populate_existing=True)))


async def _shares(db_session, order: Order) -> dict[str, tuple]:
    return {name: (place.role.value, place.status.value, place.payout_amount) for place, name in await db_session.execute(
        select(OrderBooster, User.discord_username).join(User, User.id == OrderBooster.booster_id).where(OrderBooster.order_id == order.id)
        .execution_options(populate_existing=True)
    )}


# ------------------------------------------------------------------------------------------------- start


@BOTH
async def test_the_leader_starts_it_from_an_hour_before(side, night, ana, ask, done, db_session):  # noqa: F811
    await its_hour(db_session, night, hours=2)
    page = await done(side, ana, "GET", night, "crew")
    assert page["cannot_start"].startswith(f"{night['name']} can start from an hour before")
    assert _why(await ask(side, ana, "POST", night, "start", json={})) == (409, page["cannot_start"])

    await its_hour(db_session, night, minutes=59)
    assert (await done(side, ana, "GET", night, "crew"))["cannot_start"] is None
    page = await done(side, ana, "POST", night, "start", json={})

    row = await _row(db_session, night)
    assert (page["run"]["status"], row.status) == ("in_progress", "in_progress") and abs(row.started_at - _now()) < timedelta(minutes=1)
    assert [order.status for order in await _orders(db_session, night)] == [OrderStatus.IN_PROGRESS] * 2
    assert await _status(db_session, night) == {"Ana": "accepted", "Bea": "accepted", "Cruz": "accepted"}
    written = await db_session.scalar(select(AuditLog).where(AuditLog.resource_id == night["name"], AuditLog.action == "raid_run_started"))
    assert (written.user_name, written.details["absent"]) == ("Ana", [])
    assert _why(await ask(side, ana, "POST", night, "start", json={})) == (409, f"{night['name']} is in progress, so it cannot start")


@BOTH
async def test_who_starts_and_reports_it(side, night, ana, bea, eva, admin_user, ask, done, db_session):  # noqa: F811
    only = f"Only the leader of {night['name']} or an admin can do this"
    assert _why(await ask(side, bea, "POST", night, "start", json={})) == (403, only)
    assert (await done(side, bea, "GET", night, "crew"))["cannot_start"] is None  # it is not for them, and they read nothing of it
    ana.is_banned = True
    await db_session.commit()
    assert (await ask(side, ana, "POST", night, "start", json={})).status_code == 403
    ana.is_banned = False
    await db_session.commit()

    page = await done(side, admin_user, "POST", night, "start", json={})

    assert _why(await ask(side, bea, "PUT", night, "report", json=said_of(page))) == (403, only)
    assert (await done(side, admin_user, "PUT", night, "report", json=said_of(page)))["run"]["status"] == "reported"


@pytest.mark.parametrize("what, says", [
    ("no leader", "{run} has no leader: an admin chooses one first"),
    ("the leader is missing", "Ana leads {run}, so it does not start without them. An admin chooses another leader first"),
    ("one booster", "{run} needs two boosters at least"),
    ("no customer", "Nobody has a seat in {run}: it can be moved or cancelled"),
    ("one cannot play", "Bea cannot play in {run}: Their account is suspended. Take them out, or say that they have not come"),
])
async def test_what_is_missing_to_start(what, says, night, ana, bea, cruz, admin_user, ask, done, db_session):  # noqa: F811
    absent = []
    if what == "no leader":
        await done("web", ana, "POST", night, "withdraw")
    elif what == "the leader is missing":
        absent = [str(ana.id)]
    elif what == "one booster":
        absent = [str(bea.id), str(cruz.id)]
    elif what == "no customer":
        await db_session.execute(update(Order).where(Order.raid_run_id.is_not(None)).values(status=OrderStatus.CANCELLED))
    else:
        bea.is_banned = True
    await db_session.commit()

    assert _why(await ask("web", admin_user, "POST", night, "start", json={"absent": absent})) == (409, says.format(run=night["name"]))
    assert (await _row(db_session, night)).status == "scheduled"


async def test_a_booster_who_cannot_play_and_has_not_come_does_not_stop_it(night, ana, bea, done, db_session):  # noqa: F811
    bea.is_banned = True
    await db_session.commit()
    assert (await done("web", ana, "GET", night, "crew"))["cannot_start"] is None  # whoever starts it reads who they are

    await done("web", ana, "POST", night, "start", json={"absent": [str(bea.id)]})

    assert (await _status(db_session, night))["Bea"] == "absent"


@BOTH
async def test_who_has_not_come_is_out_and_hears_it(side, night, ana, cruz, done, heard, bot_client, db_session):  # noqa: F811
    await done(side, ana, "POST", night, "start", json={"absent": [str(cruz.id)]})

    assert await _status(db_session, night) == {"Ana": "accepted", "Bea": "accepted", "Cruz": "absent"}
    assert await heard(cruz) == hears(f"You Are Not in {night['name']}")
    assert "take you back" in (await _bell(db_session, cruz)).message
    channel = next(one for one in (await bot_client.get("/bot/raids")).json() if one["number"] == night["number"])["channel"]
    assert cruz.discord_id in channel["outside"] and cruz.discord_id not in channel["inside"]


@BOTH
async def test_a_payment_that_nobody_checked_asks_once(side, crew, reserved, buys, sent, eva, leo, mia, ana, ask, done, confirm, at, db_session):  # noqa: F811
    run = await crew()
    await reserved(eva, run)
    unpaid, unchecked = await buys(leo, run), await sent(mia, await buys(mia, run))
    await its_hour(db_session, run)

    page = await done(side, ana, "GET", run, "crew")
    assert page["unchecked_payments"] == 1
    asks = await ask(side, ana, "POST", run, "start", json={})
    assert asks.status_code == 409 and asks.json()["detail"].startswith(f"1 payment of {run['name']} waits for an admin to check it")
    await done(side, ana, "POST", run, "start", json={"payments_seen": 1})

    assert (await _order(db_session, unpaid.order_number)).status == OrderStatus.CANCELLED
    assert (await _order(db_session, unchecked.order_number)).status == OrderStatus.PENDING  # an admin looks for it, and gives it back
    assert _why(await confirm(unchecked)) == (409, f"No seat left: {run['name']} is in progress. Give the gold back")
    assert (await confirm(unchecked, give_back=True)).status_code == 200
    assert (await _order(db_session, unchecked.order_number)).refund["status"] == "pending"


@BOTH
async def test_once_it_started_a_seat_does_not_change(side, started, night, eva, mia, at, seat_of, admin_client, edit, db_session):  # noqa: F811
    await started()
    order = (await _orders(db_session, night))[0]

    assert _why(await at(side, eva, "POST", night, "seat/cancel")) == (409, f"{night['name']} is in progress, so its seats cannot be cancelled")
    assert (await seat_of(mia, night, side=side)).status_code == 409
    for to in ("completed", "confirmed", "cancelled"):
        forced = await admin_client.post(f"/admin/orders/{order.id}/override-status", json={"status": to, "reason": "By hand", "version": order.version})
        assert forced.status_code == 409, (to, forced.text)
    assert (await admin_client.post(f"/admin/raids/{night['number']}/move", json={"version": 3, "start_at": "2030-01-01T20:00:00"})).status_code == 409
    assert (await _orders(db_session, night))[0].status == OrderStatus.IN_PROGRESS


async def test_a_seat_has_no_stages_of_its_own(started, night, admin_client, admin_user, bot_client, db_session):  # noqa: F811
    await started()
    order = (await _orders(db_session, night))[0]

    for refused in (
        await admin_client.patch(f"/orders/{order.id}/tracking", json={"step": "preparing"}),
        await bot_client.patch(f"/bot/orders/{order.order_number}/tracking", json={"step": "preparing", "discord_id": admin_user.discord_id}),
    ):
        assert _why(refused) == (409, f"This order is a seat of {night['name']}: it starts and ends with the run")
    assert (await _orders(db_session, night))[0].current_step is None


# -------------------------------------------------------------------------------------- while they play


@BOTH
async def test_somebody_takes_the_place_of_who_left(side, started, night, ana, bea, booster, signs_up, accepts, done, heard, told, db_session):  # noqa: F811
    await started()
    dora = await booster("Dora")
    await signs_up(dora, night, side)
    assert await _status(db_session, night) == {"Ana": "accepted", "Bea": "accepted", "Cruz": "accepted", "Dora": "applied"}

    await accepts(ana, night, dora, side, instead_of=str(bea.id))

    assert await _status(db_session, night) == {"Ana": "accepted", "Bea": "left", "Cruz": "accepted", "Dora": "accepted"}
    assert (await heard(dora), await heard(bea)) == (hears(f"You Are in {night['name']}"), hears(f"You Are Not in {night['name']}"))
    assert "It has started" in (await _bell(db_session, dora)).message
    await _forget(db_session, told)

    page = await done(side, ana, "POST", night, f"boosters/{dora.id}/decline")  # they have to go too
    await accepts(ana, night, bea, side)  # and who left is there again

    assert await _status(db_session, night) == {"Ana": "accepted", "Bea": "accepted", "Cruz": "accepted", "Dora": "left"}
    assert {row["name"]: row["status"] for row in page["table"]}["Dora"] == "left"


@BOTH
async def test_when_the_leader_leaves_somebody_who_plays_leads_it(side, started, night, ana, bea, admin_user, booster, done, ask, told, db_session):  # noqa: F811
    await started()

    await done(side, ana, "POST", night, "withdraw")

    assert (await _status(db_session, night))["Ana"] == "left"
    assert [title for title, *_ in in_the_channel(told)] == [f"{night['name']} Has No Leader"]
    page = await done(side, admin_user, "POST", night, "leader", json={"user_id": str(bea.id)})
    assert (page["leader"], (await _status(db_session, night))["Bea"]) == ("Bea", "accepted")


# ------------------------------------------------------------------------------------------- the report


@BOTH
@pytest.mark.parametrize("how", ["a swap", "taken out", "cannot go on"])
async def test_a_report_of_before_a_change_of_who_plays_is_refused(how, side, started, night, ana, bea, booster, signs_up, accepts, ask, done, db_session):  # noqa: F811
    """It would pay who left it, and not who took their place."""
    seen = await started()
    dora = await booster("Dora")
    await signs_up(dora, night)
    if how == "a swap":
        await accepts(ana, night, dora, side, instead_of=str(bea.id))
    elif how == "taken out":
        await done(side, ana, "POST", night, f"boosters/{bea.id}/decline")
    else:
        await done(side, bea, "POST", night, "withdraw")

    late = await ask(side, ana, "PUT", night, "report", json=said_of(seen))

    assert _why(late) == (409, f"Somebody has changed {night['name']} meanwhile. Load the page again to see it")
    await done(side, ana, "PUT", night, "report", json=said_of(await done(side, ana, "GET", night, "crew")))
    now = await _status(db_session, night)
    assert (now["Bea"], now["Dora"]) == ("left", "finished" if how == "a swap" else "applied")


async def test_no_more_boosters_finish_it_than_it_has_spots(started, night, ana, bea, booster, signs_up, accepts, ask, done, db_session):  # noqa: F811
    """Or who left it and who took their place would both be paid."""
    await started()
    dora = await booster("Dora")
    await signs_up(dora, night)
    await accepts(ana, night, dora, instead_of=str(bea.id))
    page = await done("web", ana, "GET", night, "crew")

    refused = await ask("web", ana, "PUT", night, "report", json={**said_of(page), "finished": [row["booster_id"] for row in page["table"]]})

    assert _why(refused) == (400, f"4 boosters cannot have finished {night['name']}: it has 3 spots")
    assert (await _row(db_session, night)).status == "in_progress"


async def test_a_leader_who_did_not_finish_it_hears_nothing_of_themselves(started, night, reports, ana, heard, told):  # noqa: F811
    """Nobody looks for somebody else once it was played."""
    await started()

    await reports(gone=("Ana",))

    assert await heard(ana) == NOTHING
    assert [title for title, *_ in in_the_channel(told)] == [f"{night['name']} Is Ready to Close"]


@pytest.mark.parametrize("item, says", [
    ("given", "You got your item"), ("not_given", "Your item did not drop"), ("their_fault", "You could not receive your item"),
])
async def test_a_customer_reads_what_happened_with_their_item(item, says, started, night, reports, eva, db_session):  # noqa: F811
    await started()

    await reports(item=item)

    assert (await _bell(db_session, eva)).message == (
        f"{night['name']} ({night['service']['name']}): 8 of 8 bosses died. {says}. If this is not right, say it on its page before an admin closes it.")


@BOTH
async def test_each_one_reads_their_line(side, started, night, reports, ana, bea, cruz, eva, leo, heard, told, done, at, db_session):  # noqa: F811
    await started()

    page = await reports(side, killed=6, gone=("Cruz",), item="not_given", note="We were tired")

    assert page["run"]["status"] == "reported"
    assert page["report"] == {"bosses_killed": 6, "bosses_total": 8, "note": "We were tired", "number": 1}
    assert await _status(db_session, night) == {"Ana": "finished", "Bea": "finished", "Cruz": "left"}
    name = night["name"]
    for who, says in (
        (bea, "you finished it"), (cruz, "you did not finish it, so you are not paid for it"),
        (eva, "Your item did not drop"), (leo, "6 of 8 bosses died"),
    ):
        assert await heard(who) == hears(f"How {name} Went"), who.discord_username
        message = (await _bell(db_session, who)).message
        assert says in message and "If this is not right, say it on its page" in message, message
    assert await heard(ana) == NOTHING  # they wrote it
    assert (f"{name} Is Ready to Close", "channel", True) in in_the_channel(told)
    seat = (await at(side, eva, "GET", night)).json()["seat"]
    assert (seat["bosses_killed"], seat["bosses_total"], seat["item_result"], seat["is_absent"], seat["can_object"]) == (6, 8, "not_given", False, True)
    mine = await done(side, cruz, "GET", night, "crew")
    assert (mine["me"]["status"], mine["can_object"], mine["report"]) == ("left", True, None)  # they are out, and only read their line
    # The note is for who closes it
    assert (await done(side, bea, "GET", night, "crew"))["report"] == {"bosses_killed": 6, "bosses_total": 8, "note": None, "number": 1}


@pytest.mark.parametrize("change, says", [
    ({"bosses_killed": 9}, "The bosses that died are 9, and the raid has 8"),
    ({"seats": []}, "Say of each customer if they came: Áccéntúatíon-Argent Dawn is missing"),
    ({"finished": ["{outsider}"]}, "Somebody who is not in {run} cannot have finished it. Load the page again"),
    ({"seats": "no item"}, "Say what happened with “Voidheart”"),
    ({"seats": "another"}, "A seat of this report is not in {run}. Load the page again"),
])
async def test_what_a_report_cannot_say(change, says, started, night, ana, booster, done, ask, db_session):  # noqa: F811
    page = await started()
    report = said_of(page)
    if change.get("seats") == "no item":
        change = {"seats": [{**seat, "item": None} for seat in report["seats"]]}
    elif change.get("seats") == "another":
        change = {"seats": [*report["seats"], {"seat_id": str(uuid.uuid4()), "came": True}]}
    elif "finished" in change:
        change = {"finished": [str((await booster("Dora")).id)]}

    answer = await ask("web", ana, "PUT", night, "report", json={**report, **change})

    assert answer.status_code in (400, 409) and answer.json()["detail"] == says.format(run=night["name"]), answer.text
    assert (await _row(db_session, night)).status == "in_progress"


async def test_it_is_not_reported_before_it_starts(night, ana, ask, done):  # noqa: F811
    page = await done("web", ana, "GET", night, "crew")

    assert _why(await ask("web", ana, "PUT", night, "report", json=said_of(page))) == (409, f"{night['name']} is scheduled, so it has no report yet")


@BOTH
async def test_a_report_is_corrected_and_only_who_it_changed_for_hears_it(
    side, started, night, reports, ana, bea, cruz, eva, leo, ask, done, heard, told, db_session,  # noqa: F811
):
    await started()
    first = await reports(side, gone=("Cruz",))
    await _forget(db_session, told)

    second = await done(side, ana, "PUT", night, "report", json={
        **said_of(first, item="their_fault"), "finished": [row["booster_id"] for row in first["table"]],
    })

    assert await _status(db_session, night) == {"Ana": "finished", "Bea": "finished", "Cruz": "finished"}
    assert second["report"]["number"] == 2
    assert (await heard(cruz), await heard(eva)) == (hears(f"How {night['name']} Went"),) * 2
    assert (await heard(bea), await heard(leo)) == (NOTHING, NOTHING)
    # Whoever has the one of before on their screen writes over nobody
    late = await ask(side, ana, "PUT", night, "report", json=said_of(first))
    assert _why(late) == (409, f"Somebody has changed {night['name']} meanwhile. Load the page again to see it")


@BOTH
async def test_a_customer_who_did_not_come_reads_it(side, started, night, reports, leo, at, heard, web, db_session):  # noqa: F811
    await started()
    number = (await _orders(db_session, night))[1].order_number
    await db_session.execute(update(Order).where(Order.order_number == number).values(character_name="Ausente"))
    await db_session.commit()

    await reports(side, missing=("Ausente",), killed=4)

    seat = (await at(side, leo, "GET", night)).json()["seat"]
    assert (seat["is_absent"], seat["can_object"]) == (True, True)
    assert "you did not come, so its gold is not given back" in (await _bell(db_session, leo)).message


@BOTH
@pytest.mark.parametrize("who, why", [("eva", "You have a seat in {}"), ("bea", "You were in {}"), ("cruz", "You were in {}")], ids=["a seat", "left", "finished it"])
async def test_who_gets_gold_of_it_does_not_say_how_it_went(who, why, side, started, night, reports, eva, bea, cruz, admin_user, ask, done, db_session, monkeypatch):  # noqa: F811
    """What each one is paid and what goes back is worked out with the report."""
    theirs = {"eva": eva, "bea": bea, "cruz": cruz}[who]
    theirs.roles, theirs.role, theirs.admin_permissions = [*theirs.roles, "admin"], UserRole.ADMIN, [MANAGE_ORDERS]
    await db_session.commit()
    page = await started()
    why = f"{why.format(night['name'])}, so its leader or another admin says how it went"

    async def reads(one: User) -> str | None:
        return (await done(side, one, "GET", night, "crew"))["cannot_report"]

    assert await reads(theirs) == why
    assert _why(await ask(side, theirs, "PUT", night, "report", json=said_of(page))) == (403, why)
    first = await reports(gone=("Bea",))
    was = (await _status(db_session, night), [one["item_result"] for one in first["customers"]])

    again = await ask(side, theirs, "PUT", night, "report", json={
        **said_of(first, item="not_given"), "finished": [str(one.id) for one in (bea, cruz)]})

    assert _why(again) == (403, why)
    page = await done("web", admin_user, "GET", night, "crew")
    assert (await _status(db_session, night), [one["item_result"] for one in page["customers"]]) == was
    assert await reads(admin_user) is None
    await reports(side, by=admin_user, gone=("Bea",), item="their_fault")
    monkeypatch.setattr(get_settings(), "owner_discord_id", theirs.discord_id)
    assert await reads(theirs) is None
    await reports(side, by=theirs, gone=("Bea",))


async def test_an_admin_who_leads_it_says_how_it_went(night, account, started, reports, done, admin_user):  # noqa: F811
    boss = await account("Boss", role=UserRole.ADMIN, roles=["admin", "booster"], admin_permissions=[MANAGE_ORDERS])
    await done("web", admin_user, "POST", night, "leader", json={"user_id": str(boss.id), "character_class": "paladin", "spec": "protection"})
    await started(by=boss)

    assert (await reports(by=boss))["cannot_report"] is None


@BOTH
async def test_nobody_makes_themselves_the_leader_of_a_run_that_was_played(side, started, night, reports, bea, cruz, admin_user, ask, done, db_session, monkeypatch):  # noqa: F811
    bea.roles, bea.role, bea.admin_permissions = [*bea.roles, "admin"], UserRole.ADMIN, [MANAGE_ORDERS]
    await db_session.commit()
    await started()
    page = await reports()

    refused = await ask(side, bea, "POST", night, "leader", json={"user_id": str(bea.id)})

    assert _why(refused) == (403, f"You finished {night['name']}, so another admin makes you its leader")
    assert (await _row(db_session, night)).version == page["version"]
    assert (await done(side, bea, "POST", night, "leader", json={"user_id": str(cruz.id)}))["leader"] == "Cruz"
    assert (await done(side, admin_user, "POST", night, "leader", json={"user_id": str(bea.id)}))["leader"] == "Bea"
    await done(side, admin_user, "POST", night, "leader", json={"user_id": str(cruz.id)})
    monkeypatch.setattr(get_settings(), "owner_discord_id", bea.discord_id)
    assert (await done(side, bea, "POST", night, "leader", json={"user_id": str(bea.id)}))["leader"] == "Bea"


# ------------------------------------------------------------------------------------- this is not right


@BOTH
async def test_who_does_not_agree_says_it_once(side, started, night, reports, ana, cruz, eva, at, ask, done, heard, told, admin_user, db_session):  # noqa: F811
    await started()
    text = {"objection": "  I was there until the end  "}
    early = f"{night['name']} has no report yet"
    assert _why(await ask(side, cruz, "POST", night, "wrong", json=text)) == (409, early)
    assert _why(await at(side, eva, "POST", night, "seat/wrong", json=text)) == (409, early)
    first = await reports(side, gone=("Cruz",))
    await _forget(db_session, told)

    page = await done(side, cruz, "POST", night, "wrong", json=text)

    assert (page["objection"], page["can_object"]) == ("I was there until the end", False)
    assert await heard(ana) == hears(f"Cruz Does Not Agree in {night['name']}")
    assert (f"Cruz Does Not Agree in {night['name']}", "channel", True) in in_the_channel(told)
    assert _why(await ask(side, cruz, "POST", night, "wrong", json=text)) == (409, "You have said it already. Its leader or an admin looks at it")
    await _forget(db_session, told)
    seat = await at(side, eva, "POST", night, "seat/wrong", json={"objection": "It dropped for somebody else"})
    assert (seat.json()["seat"]["objection"], seat.json()["seat"]["can_object"]) == ("It dropped for somebody else", False), seat.text
    # The leader hears it by the character: they never read which account it is
    assert await heard(ana) == hears(f"A Customer Does Not Agree in {night['name']}")

    seen = await done(side, admin_user, "GET", night, "crew")
    assert {row["name"]: row["objection"] for row in seen["table"]} == {"Ana": None, "Bea": None, "Cruz": "I was there until the end"}
    assert [one["objection"] for one in seen["closing"]["seats"]] == ["It dropped for somebody else", None]
    # With another report they can say it again
    assert (await ask(side, ana, "PUT", night, "report", json=said_of(first))).status_code == 409  # it is said since then
    await reports(side, gone=("Cruz",))
    assert (await done(side, cruz, "GET", night, "crew"))["can_object"] is True


@BOTH
async def test_what_was_said_of_the_report_of_before_is_known(side, started, night, reports, bea, cruz, eva, at, done, admin_user):  # noqa: F811
    """It can be right already, or nobody looked at it: whoever closes the run reads it, and that it is not of this report."""
    await started()
    await reports(side, gone=("Cruz",))
    for who, says in ((cruz, "I was there"), (bea, "More of them died")):
        await done(side, who, "POST", night, "wrong", json={"objection": says})
    assert (await at(side, eva, "POST", night, "seat/wrong", json={"objection": "It dropped"})).status_code == 200

    async def is_of_before() -> dict:
        page = await done(side, admin_user, "GET", night, "crew")
        said = [*page["table"], *page["closing"]["seats"], *page["closing"]["boosters"]]
        return {(one["objection"], one["objected_before"]) for one in said if one["objection"]}

    all_of_them = "I was there", "More of them died", "It dropped"
    assert await is_of_before() == {(says, False) for says in all_of_them}
    await reports(side, killed=7, gone=("Cruz",))
    assert await is_of_before() == {(says, True) for says in all_of_them}


async def test_what_a_customer_says_can_have_any_text(started, night, reports, eva, at, ana, heard, told, admin_user, db_session):  # noqa: F811
    """Also a time that is no date: it is saved, and everybody who has to look at it hears it."""
    await started()
    await reports()
    await _forget(db_session, told)

    seat = await at("web", eva, "POST", night, "seat/wrong", json={"objection": "<t:99999999999999:f>"})

    title = f"A Customer Does Not Agree in {night['name']}"
    assert (seat.status_code, seat.json()["seat"]["objection"]) == (200, "<t:99999999999999:f>"), seat.text
    assert await heard(ana) == hears(title)
    assert (await _bell(db_session, admin_user)).title == title
    assert (title, "channel", True) in in_the_channel(told)


@BOTH
async def test_somebody_from_outside_has_nothing_to_say(side, started, night, reports, booster, mia, ask, at):  # noqa: F811
    await started()
    await reports()

    assert _why(await ask(side, await booster("Dora"), "POST", night, "wrong", json={"objection": "No"})) == (409, f"You were not in {night['name']}")
    assert _why(await at(side, mia, "POST", night, "seat/wrong", json={"objection": "No"})) == (409, f"You have no seat in {night['name']}")


# ------------------------------------------------------------------------------------------------- close


@BOTH
async def test_an_admin_reads_what_goes_back_and_what_each_one_earns(side, started, night, reports, ana, bea, admin_user, done, ask, db_session):  # noqa: F811
    """VIP with the item 1,400,000 and shared 400,000. Six of eight bosses, and the item did not drop."""
    await started()
    page = await reports(side, killed=6, item="not_given", gone=("Cruz",))
    assert page["closing"] is None  # it is not for the leader

    closing = (await done(side, admin_user, "GET", night, "crew"))["closing"]

    assert [(one["price"], one["gives_back"], one["why"]) for one in closing["seats"]] == [
        (1_400_000, 500_000, "The item did not drop, and 2 of 8 bosses were left"), (400_000, 100_000, "2 of 8 bosses were left"),
    ]
    # 900,000 and 300,000: their parts are 585,000 and 195,000, with 5% for who leads
    assert {one["name"]: (one["earns"], one["is_leader"]) for one in closing["boosters"]} == {"Ana": (409_500, True), "Bea": (370_500, False)}
    assert (closing["given_back"], closing["stays"], closing["boosters_part"], closing["cannot_close"]) == (600_000, 1_200_000, 780_000, None)
    # Another amount says at once what it changes, and nothing is saved
    seat = closing["seats"][0]["seat_id"]
    other = await done(side, admin_user, "POST", night, "closing", json={"returns": [{"seat_id": seat, "gold": 0}]})
    assert (other["given_back"], [one["earns"] for one in other["boosters"]]) == (100_000, [580_125, 524_875])
    assert (await ask(side, ana, "POST", night, "closing", json={"returns": []})).status_code == 403
    too_much = await ask(side, admin_user, "POST", night, "closing", json={"returns": [{"seat_id": seat, "gold": 1_400_001}]})
    assert _why(too_much) == (400, "Áccéntúatíon-Argent Dawn paid 1,400,000g: no more than that goes back")


@BOTH
async def test_an_admin_closes_it(side, started, night, reports, closes, ana, bea, cruz, eva, leo, booster, signs_up, heard, told, at, done, db_session):  # noqa: F811
    await started()
    dora = await booster("Dora")
    await signs_up(dora, night)
    await reports(killed=6, item="not_given", gone=("Cruz",))
    await _forget(db_session, told)

    page = await closes(side)

    assert page.status_code == 200, page.text
    first, second = await _orders(db_session, night)
    row = await _row(db_session, night)
    assert (row.status, page.json()["run"]["status"], abs(row.ended_at - _now()) < timedelta(minutes=1)) == ("completed", "completed", True)
    for order, price, share, leader in ((first, 900_000, 277_875, 307_125), (second, 300_000, 92_625, 102_375)):
        assert (order.status, order.total_gold, order.required_boosters, order.booster_id) == (OrderStatus.COMPLETED, price, 2, None)
        assert await _shares(db_session, order) == {"Ana": ("lead", "completed", leader), "Bea": ("rdps", "completed", share)}
    assert ((first.gold_paid, first.refund["status"], first.refund["amount"]), second.refund["amount"]) == ((1_400_000, "pending", 500_000), 100_000)
    assert (await _status(db_session, night))["Dora"] == "declined"
    # Each one hears it once. Who did not finish read it in the report
    over = f"{night['name']} Is Over"
    assert (await heard(bea), await heard(dora), await heard(cruz)) == (hears(over), hears(over), NOTHING)
    assert "You earn 370,500g" in (await _bell(db_session, bea)).message
    assert (await heard(eva)) == hears(over)
    said = (await _bell(db_session, eva)).message
    # How it went once, as on the page of the order: what goes back of it is because of that
    assert said.startswith(f"{night['name']} ({night['service']['name']}) is over: 6 of 8 bosses died and your item did not drop. 500,000g goes back to you. ")
    assert said.count("bosses") == 1
    seat = (await at(side, eva, "GET", night)).json()["seat"]
    assert (seat["returned"], seat["return_why"], seat["can_review"]) == (500_000, "The item did not drop, and 2 of 8 bosses were left", True)
    assert seat["is_back"] is False
    pays = [(await done(side, who, "GET", night, "crew"))["pay"] for who in (bea, ana)]
    assert [(pay["share"], pay["leader"], pay["is_final"]) for pay in pays] == [(370_500, None, True), (370_500, 409_500, True)]
    owed = [body["message"] for _, body in told if body.get("title") == "Payouts to Start"]
    assert owed == [f"{night['name']} is completed. To pay: Ana 409,500g and Bea 370,500g."]
    assert [title for title, *_ in in_the_channel(told)].count("Gold to Give Back") == 1


@BOTH
async def test_what_goes_back_is_what_the_admin_wrote(side, started, night, reports, closes, eva, told, db_session):  # noqa: F811
    await started()
    await reports(killed=6, item="not_given")
    await _forget(db_session, told)
    first, second = await _orders(db_session, night)

    page = await closes(side, returns={str(first.id): 1_400_000, str(second.id): 0})

    assert page.status_code == 200, page.text
    first, second = await _orders(db_session, night)
    assert (first.total_gold, first.refund["amount"], second.total_gold, second.refund) == (0, 1_400_000, 400_000, None)
    assert {name: gold for name, (_, _, gold) in (await _shares(db_session, first)).items()} == {"Ana": 0, "Bea": 0, "Cruz": 0}
    seat = await _seat(db_session, first)
    assert (seat.to_return, seat.return_why) == (1_400_000, "An admin decided it")
    # And its customer reads who decided it, after how it went
    said = (await _bell(db_session, eva)).message
    assert "is over: 6 of 8 bosses died and your item did not drop. 1,400,000g goes back to you. An admin decided it. " in said and said.count("bosses") == 1


@BOTH
async def test_a_report_that_changed_is_not_closed(side, started, night, reports, admin_user, done, ask, db_session):  # noqa: F811
    await started()
    await reports()
    read = await done(side, admin_user, "GET", night, "crew")
    await reports(killed=7)

    late = await ask(side, admin_user, "POST", night, "close", json={"version": read["version"], "returns": []})

    assert _why(late) == (409, f"Somebody has changed {night['name']} meanwhile. Load the page again to see it")
    assert (await _row(db_session, night)).status == "reported"


@BOTH
async def test_only_who_finished_can_have_led_it(
    side, started, night, reports, closes, ana, bea, cruz, admin_user, raid, done, ask, told, db_session,  # noqa: F811
):
    await started()
    await reports(by=admin_user, gone=("Ana", "Cruz"))
    await _forget(db_session, told)
    why = f"Ana leads {night['name']} and did not finish it: choose a leader among the ones who did"

    assert (await done(side, admin_user, "GET", night, "crew"))["closing"]["cannot_close"] == why
    assert _why(await closes(side)) == (409, why)
    other = await ask(side, admin_user, "POST", night, "leader", json={"user_id": str(cruz.id)})
    assert _why(other) == (409, f"Cruz did not finish {night['name']}: its leader is one of the ones who did")
    await done(side, admin_user, "POST", night, "leader", json={"user_id": str(bea.id)})

    assert (await _bell(db_session, ana)).message == f"Bea leads {night['name']} ({raid['name']}) now."  # and nothing of a payout: they have none
    assert (await closes(side)).status_code == 200
    assert await _status(db_session, night) == {"Ana": "left", "Bea": "finished", "Cruz": "left"}
    first = (await _orders(db_session, night))[0]
    assert await _shares(db_session, first) == {"Bea": ("lead", "completed", 910_000)}  # alone: the share and the extra are the whole part


@BOTH
async def test_nobody_is_told_that_the_leader_earns_more(side, started, night, reports, closes, ana, bea, admin_user, raid, done, told, db_session):  # noqa: F811
    """Somebody else leads it once it was played. Each one hears what they earn, and not why it is that amount."""
    async def reads(who: User) -> str:
        return (await _bell(db_session, who)).message

    await started()
    await reports(gone=("Cruz",))
    await _forget(db_session, told)
    called = f"{night['name']} ({raid['name']})"

    await done(side, admin_user, "POST", night, "leader", json={"user_id": str(bea.id)})

    assert await reads(bea) == f"You lead {called} now, so you say how it goes on its page."
    assert await reads(ana) == f"Bea leads {called} now. What you earn is on its page."
    pays = {who: (await done(side, who, "GET", night, "crew"))["pay"] for who in (bea, ana)}
    assert pays[ana]["leader"] is None and pays[bea]["leader"] > pays[ana]["share"]
    await _forget(db_session, told)

    assert (await closes(side)).status_code == 200

    for who, earns in ((bea, pays[bea]["leader"]), (ana, pays[ana]["share"])):
        assert await reads(who) == f"{called} is over. You earn {earns:,}g. An admin sends it to you, and you confirm it as always."
        page = await done(side, who, "GET", night, "crew")
        assert (page["pay"]["leader"], page["leader_extra_bp"]) == ((earns, 500) if who is bea else (None, None))


@BOTH
async def test_who_leads_it_does_not_close_it(side, night, crew, account, started, reports, closes, ana, bea, done, ask, admin_user, db_session):  # noqa: F811
    boss = await account("Boss", role=UserRole.ADMIN, roles=["admin", "booster"], admin_permissions=[MANAGE_ORDERS])
    await done("web", admin_user, "POST", night, "leader", json={
        "user_id": str(boss.id), "character_class": "paladin", "spec": "protection",
    })
    await started(by=boss)
    await reports(by=boss)

    assert _why(await closes(side, by=boss)) == (403, f"You lead {night['name']}, so another admin closes it")
    assert _why(await closes(side, by=ana))[0] == 403
    assert (await closes(side)).status_code == 200


@BOTH
@pytest.mark.parametrize("who, why", [("bea", "You are paid for {}"), ("eva", "You have a seat in {}")], ids=["finished it", "has a seat"])
async def test_who_gets_gold_of_it_does_not_close_it(who, why, side, night, started, reports, closes, bea, eva, done, db_session, monkeypatch):  # noqa: F811
    """What goes back to a customer and what a booster earns is said by somebody who gets nothing of it, or by the owner."""
    theirs = {"bea": bea, "eva": eva}[who]
    theirs.roles, theirs.role, theirs.admin_permissions = [*theirs.roles, "admin"], UserRole.ADMIN, [MANAGE_ORDERS]
    await db_session.commit()
    await started()
    await reports()
    why = f"{why.format(night['name'])}, so another admin closes it"

    assert (await done(side, theirs, "GET", night, "crew"))["closing"]["cannot_close"] == why
    assert _why(await closes(side, by=theirs)) == (403, why)
    assert (await _row(db_session, night)).status == "reported"

    monkeypatch.setattr(get_settings(), "owner_discord_id", theirs.discord_id)
    assert (await closes(side, by=theirs)).status_code == 200


async def test_an_admin_who_left_it_closes_it(night, started, reports, closes, bea, db_session):  # noqa: F811
    """They get nothing of it."""
    bea.roles, bea.role, bea.admin_permissions = [*bea.roles, "admin"], UserRole.ADMIN, [MANAGE_ORDERS]
    await db_session.commit()
    await started()
    await reports(gone=("Bea",))

    assert (await closes(by=bea)).status_code == 200


async def test_the_owner_closes_a_run_that_they_lead(night, account, started, reports, closes, done, admin_user, monkeypatch):  # noqa: F811
    """They can be the only admin."""
    boss = await account("Boss", role=UserRole.ADMIN, roles=["admin", "booster"], admin_permissions=[MANAGE_ORDERS])
    await done("web", admin_user, "POST", night, "leader", json={"user_id": str(boss.id), "character_class": "paladin", "spec": "protection"})
    monkeypatch.setattr(get_settings(), "owner_discord_id", boss.discord_id)
    await started(by=boss)
    await reports(by=boss)

    assert (await closes(by=boss)).status_code == 200


@BOTH
async def test_it_is_not_closed_without_its_report(side, started, night, closes):
    assert _why(await closes(side)) == (409, f"{night['name']} is scheduled: it is closed after its report")
    await started()
    assert _why(await closes(side)) == (409, f"{night['name']} is in progress: it is closed after its report")


async def test_a_server_that_stops_in_the_middle_closes_the_rest_once(started, night, reports, closes, bea, eva, done, heard, told, db_session, monkeypatch):  # noqa: F811
    await started()
    await reports(killed=6)
    await _forget(db_session, told)
    follow, many = raid_seats._follow, []

    async def stops(db, order_id):
        many.append(order_id)
        if len(many) > 1:
            raise RuntimeError("The server stops")
        return await follow(db, order_id)

    monkeypatch.setattr(raid_seats, "_follow", stops)
    assert (await closes()).status_code == 200
    assert [order.status.value for order in await _orders(db_session, night)] == ["completed", "in_progress"]
    assert await heard(bea) == NOTHING and "Payouts to Start" not in [title for title, *_ in in_the_channel(told)]  # nobody is paid half of it
    half = (await done("web", bea, "GET", night, "crew"))["pay"]  # nor reads it as what they are paid

    monkeypatch.setattr(raid_seats, "_follow", follow)
    for _ in range(3):
        await raid_seats.follow_runs(db_session)

    first, second = await _orders(db_session, night)
    assert [(order.status.value, order.total_gold, len(await _shares(db_session, order))) for order in (first, second)] == [
        ("completed", 1_100_000, 3), ("completed", 300_000, 3)]
    assert (await heard(bea), await heard(eva)) == (hears(f"{night['name']} Is Over"),) * 2
    assert [title for title, *_ in in_the_channel(told)].count("Payouts to Start") == 1
    assert (await db_session.get(User, bea.id, populate_existing=True)).total_completed == 1
    whole = (await done("web", bea, "GET", night, "crew"))["pay"]
    assert (whole["share"], half) == ((await _shares(db_session, first))["Bea"][2] + (await _shares(db_session, second))["Bea"][2], {**whole, "is_final": False})


async def test_a_start_that_was_left_half_way_goes_on(night, ana, done, db_session, monkeypatch):  # noqa: F811
    async def stops(db, order_id):
        raise RuntimeError("The server stops")

    with monkeypatch.context() as patch:
        patch.setattr(raid_seats, "_follow", stops)
        await done("web", ana, "POST", night, "start", json={})
    assert {order.status for order in await _orders(db_session, night)} == {OrderStatus.CONFIRMED}

    await raid_seats.follow_runs(db_session)

    assert {order.status for order in await _orders(db_session, night)} == {OrderStatus.IN_PROGRESS}


@BOTH
async def test_who_did_not_come_pays_and_does_not_review(side, started, night, reports, closes, leo, at, web, db_session):  # noqa: F811
    await started()
    order = (await _orders(db_session, night))[1]
    await db_session.execute(update(Order).where(Order.id == order.id).values(character_name="Ausente"))
    await db_session.commit()
    await reports(killed=4, missing=("Ausente",))

    assert (await closes(side)).status_code == 200

    order = (await _orders(db_session, night))[1]
    assert (order.status, order.total_gold, order.refund) == (OrderStatus.COMPLETED, 400_000, None)
    assert (await _shares(db_session, order))["Bea"][2] == 82_333  # their seat is shared too
    assert (await at(side, leo, "GET", night)).json()["seat"]["can_review"] is False
    refused = await web(leo, "POST", "/customer/reviews", json={"order_id": str(order.id), "rating": 1})
    assert _why(refused) == (400, f"You did not come to {night['name']}, so there is nothing to review")


async def test_who_did_not_come_reads_what_an_admin_gives_back(started, night, reports, closes, leo, told, db_session):  # noqa: F811
    await started()
    order = (await _orders(db_session, night))[1]
    await db_session.execute(update(Order).where(Order.id == order.id).values(character_name="Ausente"))
    await db_session.commit()
    await reports(killed=4, missing=("Ausente",))
    await _forget(db_session, told)

    assert (await closes(returns={str(order.id): 50_000})).status_code == 200

    assert (await _bell(db_session, leo)).message == (
        f"{night['name']} ({night['service']['name']}) is over: you did not come. 50,000g goes back to you. An admin decided it. "
        "An admin gives you 50,000g in the game, with a code to confirm that you have it."
    )


# --------------------------------------------------------------------------------- it did not get anywhere


@BOTH
async def test_a_run_where_no_boss_died_can_be_cancelled(side, started, night, reports, closes, ask, done, admin_user, bea, heard, db_session, told):  # noqa: F811
    await started()

    async def cancels():
        version = (await done(side, admin_user, "GET", night, "crew"))["version"]
        return await ask(side, admin_user, "POST", night, "cancel", json={"version": version})

    assert _why(await cancels()) == (409, f"{night['name']} has started: write its report first. If no boss died, it can be cancelled")
    await reports(killed=1)
    assert _why(await cancels()) == (409, f"A boss died in {night['name']}, so it is closed with what goes back, and not cancelled")
    await reports(killed=0)
    await _forget(db_session, told)

    assert (await cancels()).status_code == 200

    for order in await _orders(db_session, night):
        assert (order.status, order.refund["status"], await _shares(db_session, order)) == (OrderStatus.CANCELLED, "pending", {})
    assert await heard(bea) == hears(f"{night['name']} Is Cancelled")


async def test_nobody_has_started_it_says_who_can(night, ana, told, admin_user, heard, db_session):  # noqa: F811
    from app.services import raid_notices

    await its_hour(db_session, night, minutes=-31)
    await raid_notices.run_raid_notices(db_session)

    assert await heard(ana) == hears(f"{night['name']} Has Not Started")
    assert "Start it on its page. An admin can also move it or cancel it" in (await _bell(db_session, ana)).message


# --------------------------------------------------------------------------------- two at the same moment


@pytest.fixture
async def twice(rush, session_factory, admin_user):  # noqa: F811
    """A run that other connections see, with two boosters who go and one customer who paid. Its hour has come."""
    crew = [User(
        id=uuid.uuid4(), discord_id=f"9{uuid.uuid4().int % 10**17:017d}", discord_username=f"Goes{number}", roles=["customer", "booster"],
        role=UserRole.BOOSTER, is_guild_member=True,
    ) for number in range(2)]
    async with session_factory() as db:
        db.add_all(crew)
        await db.commit()
        run = await db.get(RaidRun, rush.run_id)
        run.leader_id = crew[0].id
        db.add_all(RaidSignup(
            run_id=run.id, booster_id=one.id, status="accepted", character_class="mage", spec="fire", character_name=one.discord_username,
            character_realm="Draenor",
        ) for one in crew)
        await db.commit()
    rush.crew, rush.admin_id = crew, admin_user.id
    rush.order, = await rush.orders(rush.customers[0])
    async with session_factory() as db:
        await _confirm(db, rush.order, admin_user)
        before = _now() - timedelta(minutes=5)
        await db.execute(update(RaidRun).where(RaidRun.id == rush.run_id).values(
            start_at=_now() + timedelta(minutes=5), sales_close_at=before, cancel_until=before,
        ))
        await db.commit()

    async def start(db):
        await raid_night.start_run(db, rush.number, RunStart(), await db.get(User, crew[0].id))

    async def report(db, killed: int = 1):
        run = await db.get(RaidRun, rush.run_id)
        await raid_night.report_run(db, rush.number, RunReport(
            version=run.version, bosses_killed=killed, bosses_total=2, finished=[one.id for one in crew],
            seats=[{"seat_id": rush.order, "came": True}],
        ), await db.get(User, crew[0].id))

    async def close(db):
        await raid_night.close_run(db, rush.number, RunClose(version=rush.read), await db.get(User, admin_user.id))

    async def follows(db):
        await raid_seats.follow_run(db, rush.run_id, BackgroundTasks())

    async def goes_on(*steps) -> None:
        """One after the other. `read`: the version that an admin has on their screen then."""
        for step in (*steps, None):
            async with session_factory() as db:
                rush.read = (await db.get(RaidRun, rush.run_id)).version
            if step:
                async with session_factory() as db:
                    await step(db)
                    await db.commit()

    rush.start, rush.report, rush.close, rush.follows, rush.goes_on = start, report, close, follows, goes_on
    yield rush
    async with session_factory() as db:
        ids = [one.id for one in crew]
        await db.execute(delete(Notification).where(
            Notification.user_id.in_([*ids, *(one.id for one in rush.customers)]) | Notification.message.contains(f"RUN-{rush.number} ")))
        await db.execute(delete(AdminNotice).where(AdminNotice.message.contains(f"RUN-{rush.number} ")))
        await db.execute(delete(OrderBooster).where(OrderBooster.booster_id.in_(ids)))
        await db.execute(delete(RaidSignup).where(RaidSignup.booster_id.in_(ids)))
        await db.execute(update(RaidRun).where(RaidRun.id == rush.run_id).values(leader_id=None))
        await db.execute(delete(AuditLog).where(AuditLog.user_id.in_(ids) | (AuditLog.resource_id == f"RUN-{rush.number}")))
        await db.execute(delete(User).where(User.id.in_(ids)))
        await db.commit()


@pytest.mark.parametrize("cancels_first", [True, False])
async def test_an_admin_cancels_a_seat_before_it_starts_or_it_goes(cancels_first, twice, session_factory, admin_user):  # noqa: F811
    async def cancel(db):
        order = await db.scalar(select(Order).where(Order.id == twice.order).with_for_update())
        await execute_status_transition(db, order, OrderStatus.CANCELLED, ActorType.ADMIN, admin_user.id)

    refused = await _second_waits(session_factory, *((cancel, twice.start) if cancels_first else (twice.start, cancel)))

    says = f"Nobody has a seat in RUN-{twice.number}: it can be moved or cancelled" if cancels_first \
        else f"RUN-{twice.number} is in progress, so its seats cannot be cancelled"
    assert (refused.status_code, refused.detail) == (409, says)


async def test_two_who_start_it_at_once_start_it_once(twice, session_factory):
    refused = await _second_waits(session_factory, twice.start, twice.start)

    assert (refused.status_code, refused.detail) == (409, f"RUN-{twice.number} is in progress, so it cannot start")


@pytest.mark.parametrize("closes_first", [True, False])
async def test_a_report_while_an_admin_closes_it(closes_first, twice, session_factory):
    await twice.goes_on(twice.start, twice.follows, twice.report)

    async def corrects(db):
        await twice.report(db, killed=2)

    refused = await _second_waits(session_factory, *((twice.close, corrects) if closes_first else (corrects, twice.close)))

    assert refused.status_code == 409
    async with session_factory() as db:
        run = await db.get(RaidRun, twice.run_id)
        assert (run.status, run.bosses_killed) == (("completed", 1) if closes_first else ("reported", 2))


async def test_two_who_close_it_at_once_close_it_once(twice, session_factory):
    await twice.goes_on(twice.start, twice.follows, twice.report)

    refused = await _second_waits(session_factory, twice.close, twice.close)
    assert refused.status_code == 409

    async def follow():
        async with session_factory() as db:
            await twice.follows(db)

    await asyncio.gather(follow(), follow())
    await follow()
    async with session_factory() as db:
        order = await db.get(Order, twice.order)
        shares = list(await db.scalars(select(OrderBooster.payout_amount).where(OrderBooster.order_id == order.id)))
        # 5 of gold, and half of the bosses: 2 go back, and 65% of 3 is 1
        assert (order.status, order.total_gold, sorted(shares)) == (OrderStatus.COMPLETED, 3, [0, 0])
        assert await db.scalar(select(func.count(Notification.id)).where(
            Notification.user_id == twice.crew[1].id, Notification.title == f"RUN-{twice.number} Is Over")) == 1


async def test_who_is_paid_too_waits_for_whoever_has_one_of_its_seats(twice, session_factory):
    """A seat is locked before its run, also by who changes all of them: nobody waits in a circle."""
    async def only_the_leader_finished_it(db):
        run = await db.get(RaidRun, twice.run_id)
        await raid_night.report_run(db, twice.number, RunReport(
            version=run.version, bosses_killed=1, bosses_total=2, finished=[twice.crew[0].id], seats=[{"seat_id": twice.order, "came": True}],
        ), await db.get(User, twice.crew[0].id))

    await twice.goes_on(twice.start, twice.follows, only_the_leader_finished_it, twice.close, twice.follows)
    async with session_factory() as one, session_factory() as other:
        order = await one.scalar(select(Order).where(Order.id == twice.order).with_for_update())
        late = asyncio.create_task(raid_night.pay_too(other, twice.number, twice.crew[1].id, await other.get(User, twice.admin_id)))
        assert await _waits(late)
        with pytest.raises(HTTPException):  # its customer cancels it, and that looks at its run
            await raid_seats.refuse_to_cancel(one, order)
        await one.rollback()
        await asyncio.wait_for(late, timeout=10)
        await other.commit()

    async with session_factory() as db:
        assert await db.scalar(select(func.count(OrderBooster.id)).where(OrderBooster.order_id == twice.order)) == 2


async def test_a_seat_that_is_closed_takes_its_run_before_an_account(twice, session_factory):
    """As every seat: whoever closes another one of the run has it, and then takes the account of who brought its customer."""
    account_of = Affiliate.user_id == twice.customers[0].id
    async with session_factory() as db:
        db.add(Affiliate(user_id=twice.customers[0].id, referral_code="TWICEATONCE", available_balance=0))
        await db.execute(update(Order).where(Order.id == twice.order).values(total_gold=3, gold_paid=3, affiliate_balance_used=2))
        await db.commit()
    try:
        await twice.goes_on(twice.start, twice.follows, twice.report, twice.close)
        async with session_factory() as one, session_factory() as other:
            await one.execute(select(RaidRun.id).where(RaidRun.id == twice.run_id).with_for_update())
            late = asyncio.create_task(raid_seats._follow(other, twice.order))
            assert await _waits(late)
            await one.execute(select(Affiliate.id).where(account_of).with_for_update(key_share=True))
            await one.rollback()
            assert (await asyncio.wait_for(late, timeout=10)).order.status == OrderStatus.COMPLETED
    finally:
        async with session_factory() as db:
            await db.execute(delete(Affiliate).where(account_of))
            await db.commit()
