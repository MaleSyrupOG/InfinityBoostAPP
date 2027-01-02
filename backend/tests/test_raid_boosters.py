"""The boosters of a run: they sign up, the leader or an admin answers them, and somebody leads it. The same on the web and in Discord.

Covers:
- What a booster reads before they sign up: how long it lasts and at least how much they get, worked out with what is sold and with the rest
  of the seats at the cheapest price
- What the leader earns is only for whoever leads the run now and for the admins of the orders and of the payments
- Signing up, correcting it, withdrawing and "I can't come", and who cannot and why
- The leader and the admins accept, decline, take out, swap in one step and change a specialization, and nobody else does
- A role that is full and another armour are a warning. The number of spots is the only limit, with two accepted at once
- Another leader, who can be somebody from outside, and what happens with the one of before
- What each one reads: who waits is only for who answers, and nobody who boosts reads what a customer paid
- Only who is in the run and the admins hear at once that it changed
"""

from __future__ import annotations

import asyncio
import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select

from app.models.audit import AuditLog
from app.models.booster_character import BoosterCharacter
from app.models.order import OrderStatus
from app.models.raid import RaidRun, RaidSignup
from app.models.user import User, UserRole
from app.permissions import MANAGE_CATALOG, MANAGE_ORDERS, MANAGE_PAYMENTS
from app.schemas.raid import AcceptBooster
from app.services import raid_crew, raid_runs
from app.services.raid_pay import share_of
from app.websocket import manager
from tests.conftest import make_token
from tests.test_friend_reward import _waits, account, web  # noqa: F401  fixtures
from tests.test_raid_prices import buy, new_raid, raid, run_of  # noqa: F401  fixtures
from tests.test_raid_runs import _cancel, _in, _its_time_came, _leads, _row, _signups, _why, ana, apart, edit, form, schedule  # noqa: F401
from tests.test_sales_everywhere import running  # noqa: F401  a fixture
from tests.test_websocket_manager import FakeSocket

pytestmark = pytest.mark.asyncio(loop_scope="session")

SIDES = ("web", "discord")
BOTH = pytest.mark.parametrize("side", SIDES)
MAGE = {
    "character_name": "Áccéntúatíon", "character_realm": "Argent Dawn", "character_class": "mage", "spec": "fire", "killed_bosses": False,
    "note": "", "faction": "horde",
}
PRIEST = {**MAGE, "character_name": "Salvadora", "character_class": "priest", "spec": "holy"}
PALADIN = {**MAGE, "character_name": "Cruzada", "character_class": "paladin", "spec": "protection"}
SMALL = {"boosters": 3, "roles": {"tank": 1, "healer": 1, "rdps": 1}}


@pytest.fixture
def booster(account):  # noqa: F811
    async def add(name: str, **values) -> User:
        return await account(name, **{"role": UserRole.BOOSTER, "roles": ["customer", "booster"], **values})
    return add


@pytest.fixture
async def bea(booster) -> User:
    return await booster("Bea")


@pytest.fixture
async def cruz(booster) -> User:
    return await booster("Cruz")


@pytest.fixture
def ask(web, bot_client):  # noqa: F811
    """Somebody does something about the boosters of a run, on one of the two sides."""
    async def send(side: str, who: User, method: str, run: dict, path: str, **sent):
        where = f"/{run['number']}/{path}"
        if side == "web":
            return await web(who, method, f"/booster/raids{where}", **sent)
        return await bot_client.request(method, f"/bot/raids{where}", params={"discord_id": who.discord_id}, **sent)
    return send


@pytest.fixture
def done(ask):
    async def send(*args, **sent) -> dict:
        answer = await ask(*args, **sent)
        assert answer.status_code == 200, answer.text
        return answer.json()
    return send


@pytest.fixture
def signs_up(done):
    async def send(who: User, run: dict, side: str = "web", plays: dict = MAGE, **changes) -> dict:
        return await done(side, who, "PUT", run, "signup", json={**plays, **changes})
    return send


@pytest.fixture
def accepts(done):
    async def send(by: User, run: dict, who: User, side: str = "web", **sent) -> dict:
        return await done(side, by, "POST", run, f"boosters/{who.id}/accept", json=sent)
    return send


async def _status(db_session, run: dict) -> dict[str, str]:
    return {name: row[0] for name, row in (await _signups(db_session, run)).items()}


# ------------------------------------------------------------------------------------- before they sign up


async def test_a_share_is_the_one_of_the_design():
    """Eight seats, 20 boosters, 65% for them and 5% of that for the leader: the first column of the example."""
    seats = [1_200_000] * 2 + [400_000] * 5 + [600_000]
    shares = [share_of(price, rate_bp=6500, extra_bp=500, boosters=20) for price in seats]

    assert (sum(one.share for one in shares), sum(one.leader for one in shares)) == (154_375, 316_875)
    assert share_of(0, rate_bp=6500, extra_bp=500, boosters=20).leader == 0


@BOTH
async def test_what_a_booster_reads_before_they_sign_up(side, schedule, ana, bea, done, raid):  # noqa: F811
    run = await schedule(leader=_leads(ana))

    page = await done(side, bea, "GET", run, "crew")

    assert (page["run"]["name"], page["run"]["service"]["estimated_minutes"]) == (run["name"], 180)
    assert (page["leader"], page["spots_taken"], page["me"], page["is_leader"]) == ("Ana", 1, None, False)
    assert page["roles"] == [
        {"role": "tank", "filled": 1, "needed": 2}, {"role": "healer", "filled": 0, "needed": 4},
        {"role": "mdps", "filled": 0, "needed": 6}, {"role": "rdps", "filled": 0, "needed": 8},
    ]
    assert page["armor_filled"] == 1  # the paladin who leads
    # Nothing is sold, so all the seats count as the cheapest one: 8 x (260,000 - 13,000) // 20
    assert page["pay"] == {"sold": 0, "seats": 8, "share": 98_800, "leader": None, "is_final": False}
    assert page["cannot_sign_up"] is None
    # Who is in, who goes and who waits are not for somebody who is outside
    assert [page[what] for what in ("crew", "customers", "table", "waiting", "can_manage", "can_choose_leader")] == [None] * 4 + [False] * 2


def _of_the_leader(page: dict) -> tuple:
    return page["leader_extra_bp"], page["pay"]["leader"]


@BOTH
async def test_only_who_leads_it_and_the_admins_read_what_the_leader_earns(
    side, web, schedule, ana, bea, cruz, account, admin_user, signs_up, accepts, done,  # noqa: F811
):
    """Everybody else reads what they would get, and nothing says that it is another amount for somebody. The answer to whatever they do is
    the same page. Whoever stops leading it stops reading it."""
    def admin(name: str, *permissions: str):
        return account(name, role=UserRole.ADMIN, roles=["customer", "admin"], admin_permissions=list(permissions))

    run, hidden, all_of_it = await schedule(leader=_leads(ana)), (None, None), (500, 202_800)
    orders, payments, clerk = await admin("Orders", MANAGE_ORDERS), await admin("Payments", MANAGE_PAYMENTS), await admin("Clerk", MANAGE_CATALOG)

    async def read(who: User) -> tuple:
        page = await done(side, who, "GET", run, "crew")
        listed = next(one for one in (await web(who, "GET", "/booster/raids")).json() if one["run"]["number"] == run["number"])
        assert _of_the_leader(listed) == _of_the_leader(page) and listed["pay"]["share"] == page["pay"]["share"] == 98_800
        return _of_the_leader(page)

    assert [_of_the_leader(await signs_up(who, run, side)) for who in (bea, cruz)] == [hidden] * 2
    assert _of_the_leader(await done(side, cruz, "POST", run, "withdraw")) == hidden
    assert _of_the_leader(await accepts(ana, run, bea, side)) == all_of_it
    assert [await read(who) for who in (ana, orders, payments, admin_user)] == [all_of_it] * 4
    assert [await read(who) for who in (bea, cruz, clerk)] == [hidden] * 3

    await done(side, orders, "POST", run, "leader", json={"user_id": str(bea.id), "keep": True})

    assert (await read(bea), await read(ana), await read(orders)) == (all_of_it, hidden, all_of_it)


async def test_what_it_pays_at_least_follows_what_is_sold(schedule, edit, buy, done, ana, bea, account, db_session):  # noqa: F811
    run = await schedule(leader=_leads(ana))
    row = await _row(db_session, run)
    # Paid with balance or not, a booster is paid on the whole price
    await buy(row, "VIP", total_gold=1_000_000, affiliate_balance_used=150_000, loyalty_balance_used=50_000)
    await buy(row, "Shared loot", customer_id=(await account("Not paid")).id, status=OrderStatus.PENDING, total_gold=9_000_000)

    share = 37_050 + 7 * 12_350
    for who, leader in ((bea, None), (ana, share + 39_000 + 7 * 13_000)):
        pay = (await done("web", who, "GET", run, "crew"))["pay"]
        assert pay == {"sold": 1, "seats": 8, "share": share, "leader": leader, "is_final": False}


async def test_the_rest_of_the_seats_cost_what_can_still_be_sold(admin_client, schedule, edit, done, bea, raid, running, db_session):  # noqa: F811
    """The cheapest type has a maximum: the others are of the next one. A sale lowers them, and an item is not counted."""
    run = await schedule(seats=3)
    vip, shared, item = run["sells"]
    sells = [{"raid_price_id": one["raid_price_id"], "price": one["price"], "max_sold": most} for one, most in ((vip, None), (shared, 1), (item, None))]
    run = (await edit(run, seats=3, sells=sells)).json()
    assert (await done("web", bea, "GET", run, "crew"))["pay"]["share"] == 12_350 + 2 * 37_050
    await running(name="Weekend", discount_type="percentage", discount_value=50, applies_to="services", service_ids=[raid["id"]])
    assert (await done("web", bea, "GET", run, "crew"))["pay"]["share"] == 6_175 + 2 * 18_525

    # Nothing more is sold once the sales close
    row = await _row(db_session, run)
    row.cancel_until = row.sales_close_at = raid_runs._utc_now_naive()
    await db_session.commit()

    assert (await done("web", bea, "GET", run, "crew"))["pay"] == {"sold": 0, "seats": 3, "share": 0, "leader": None, "is_final": False}


async def test_the_form_comes_with_the_character_that_they_linked(schedule, bea, done, signs_up, db_session):
    db_session.add(BoosterCharacter(discord_id=bea.discord_id, character_name="Beasalva", character_realm="Draenor", region="eu", faction="horde"))
    await db_session.commit()
    here, away = await schedule(), await schedule(region="us")

    assert (await done("web", bea, "GET", here, "crew"))["my_character"] == {"name": "Beasalva", "realm": "Draenor", "faction": "horde"}
    assert (await done("web", bea, "GET", away, "crew"))["my_character"] is None


# --------------------------------------------------------------------------------------------- signing up


@BOTH
async def test_a_booster_signs_up_corrects_it_and_withdraws(side, schedule, bea, cruz, admin_user, done, signs_up, ask, db_session):
    run = await schedule()

    page = await signs_up(bea, run, side, note="Frost too", killed_bosses=True)
    assert page["me"] == {**MAGE, "note": "Frost too", "killed_bosses": True, "status": "applied"}
    since = (await db_session.scalars(select(RaidSignup).where(RaidSignup.booster_id == bea.id))).one().created_at

    page = await signs_up(bea, run, side, plays=PRIEST)
    assert page["me"] == {**PRIEST, "status": "applied"} and page["spots_taken"] == 0
    row = (await db_session.scalars(select(RaidSignup).where(RaidSignup.booster_id == bea.id).execution_options(populate_existing=True))).one()
    assert row.created_at == since and row.is_named is False  # they keep their place among the ones who wait

    await signs_up(cruz, run)
    assert (await done(side, bea, "POST", run, "withdraw"))["me"]["status"] == "withdrawn"
    assert _why(await ask(side, bea, "POST", run, "withdraw")) == (409, f"You are not in {run['name']}")
    assert (await signs_up(bea, run, side))["me"]["status"] == "applied"  # they can come back, at the end of the line
    assert [row["name"] for row in (await done(side, admin_user, "GET", run, "crew"))["table"]] == ["Cruz", "Bea"]


@BOTH
async def test_who_has_a_spot_can_say_that_they_cannot_come(side, schedule, ana, bea, done, signs_up, accepts, db_session):
    run = await schedule(leader=_leads(ana))
    await signs_up(bea, run)
    await accepts(ana, run, bea)

    page = await done(side, bea, "POST", run, "withdraw")

    assert (page["me"]["status"], page["spots_taken"]) == ("withdrawn", 1)
    # The leader too: the run stays without one until an admin names another
    page = await done(side, ana, "POST", run, "withdraw")
    assert (page["leader"], page["spots_taken"], page["me"]["status"]) == (None, 0, "withdrawn")
    assert (await _row(db_session, run)).leader_id is None


@BOTH
@pytest.mark.parametrize("who, says", [
    ({"roles": ["customer"], "role": UserRole.CUSTOMER}, "This is for the boosters. You can apply to be one"),
    ({"is_banned": True}, "Your account has been suspended"),
], ids=["no booster", "suspended"])
async def test_who_cannot_sign_up(side, who, says, schedule, booster, ask, db_session):
    run, somebody = await schedule(), await booster("Somebody", **who)

    status, why = _why(await ask(side, somebody, "PUT", run, "signup", json=MAGE))

    assert status == 403 and why.startswith(says)
    assert await _signups(db_session, run) == {}


@BOTH
async def test_who_has_a_seat_is_not_a_booster_of_the_run(side, schedule, bea, ask, done, buy, db_session):  # noqa: F811
    run = await schedule()
    seat = await buy(await _row(db_session, run), customer_id=bea.id, status=OrderStatus.PENDING)
    why = f"You have a seat in {run['name']}, so you cannot be a booster of it too"

    assert (await done(side, bea, "GET", run, "crew"))["cannot_sign_up"] == why  # before they write anything
    assert _why(await ask(side, bea, "PUT", run, "signup", json=MAGE)) == (409, why)

    seat.status = OrderStatus.CANCELLED
    await db_session.commit()
    assert (await done(side, bea, "PUT", run, "signup", json=MAGE))["me"]["status"] == "applied"


@BOTH
async def test_who_signs_up_is_in_the_discord_server(side, schedule, bea, ask, monkeypatch, db_session):
    """The channel of the run is there. Only Discord knows it, and it is asked before the run waits for anything."""
    async def outside(discord_id, why):
        assert discord_id == bea.discord_id
        raise HTTPException(400, why)

    run = await schedule()
    monkeypatch.setattr(raid_crew, "refuse_outside_the_server", outside)

    status, why = _why(await ask(side, bea, "PUT", run, "signup", json=MAGE))

    assert status == 400 and "Discord server" in why and await _signups(db_session, run) == {}


@BOTH
async def test_a_run_that_is_over_takes_nobody(side, admin_client, schedule, bea, cruz, ask, done, signs_up):
    run = await schedule()
    await signs_up(cruz, run)
    await _cancel(admin_client, run)
    why = f"{run['name']} is cancelled, so nobody signs up for it"

    assert (await done(side, bea, "GET", run, "crew"))["cannot_sign_up"] == why
    assert _why(await ask(side, bea, "PUT", run, "signup", json=MAGE)) == (409, why)
    assert (await ask(side, cruz, "POST", run, "withdraw")).status_code == 409
    assert (await done(side, cruz, "GET", run, "crew"))["me"]["status"] == "declined"


async def test_a_run_whose_hour_came_still_takes_boosters(schedule, bea, signs_up, db_session):
    """Nobody has started it: the leader looks for whoever is missing."""
    run = await schedule()
    await _its_time_came(db_session, run)

    assert (await signs_up(bea, run))["me"]["status"] == "applied"


@pytest.mark.parametrize("change", [
    {"spec": "frost_fire"}, {"character_class": "paladin"}, {"character_name": "x"}, {"character_realm": ""}, {"note": "x" * 301},
    {"character_class": "bard"},
])
async def test_what_cannot_be_written(change, schedule, bea, ask):
    assert (await ask("web", bea, "PUT", await schedule(), "signup", json={**MAGE, **change})).status_code == 422


async def test_a_run_that_does_not_exist(bea, ask):
    for method, path, body in (("GET", "crew", None), ("PUT", "signup", MAGE), ("POST", "withdraw", None)):
        assert _why(await ask("web", bea, method, {"number": 999_999}, path, json=body)) == (404, "This run does not exist")


async def test_the_leader_writes_what_the_admin_did_not_know(schedule, edit, ana, bea, ask, done, signs_up, accepts, db_session):
    """They were named without a character. Somebody else who is in asks the leader for a change."""
    run = await schedule(leader=_leads(ana))
    run = (await edit(run, leader_extra_bp=400)).json()  # nobody has read what it pays
    assert run["leader_extra_bp"] == 400
    assert (await done("web", ana, "GET", run, "crew"))["me"] == {
        "character_name": None, "character_realm": None, "character_class": "paladin", "spec": "protection", "killed_bosses": False, "note": "",
        "status": "accepted", "faction": None,
    }

    page = await signs_up(ana, run, plays=PALADIN)

    assert page["me"] == {**PALADIN, "status": "accepted"} and page["is_leader"]
    late = await edit({**run, "version": run["version"] + 1}, leader_extra_bp=300)  # and now they have
    assert _why(late) == (409, f"A booster has signed up for {run['name']} and read what it pays, so the extra of its leader cannot change")
    await signs_up(bea, run)
    await accepts(ana, run, bea)
    status, why = _why(await ask("web", bea, "PUT", run, "signup", json=PRIEST))
    assert (status, why) == (409, f"You have a spot in {run['name']} already. Its leader can change what you play")


# ------------------------------------------------------------------------------- the leader and the admins


@BOTH
@pytest.mark.parametrize("by", ["the leader", "an admin"])
async def test_the_leader_and_the_admins_answer(side, by, schedule, ana, bea, cruz, admin_user, done, signs_up, accepts, ask, db_session):
    run = await schedule(leader=_leads(ana))
    who = {"the leader": ana, "an admin": admin_user}[by]
    await signs_up(bea, run)
    await signs_up(cruz, run, plays=PRIEST)

    page = await accepts(who, run, bea, side)
    assert page["spots_taken"] == 2 and await _status(db_session, run) == {"Ana": "accepted", "Bea": "accepted", "Cruz": "applied"}
    assert _why(await ask(side, who, "POST", run, f"boosters/{bea.id}/accept", json={})) == (409, f"Bea is in {run['name']} already")

    await done(side, who, "POST", run, f"boosters/{cruz.id}/decline")
    await done(side, who, "POST", run, f"boosters/{bea.id}/decline")  # out of the run, before it starts
    assert await _status(db_session, run) == {"Ana": "accepted", "Bea": "declined", "Cruz": "declined"}
    assert _why(await ask(side, who, "POST", run, f"boosters/{bea.id}/decline")) == (409, f"Bea is not in {run['name']}")
    # Somebody who was declined does not ask again, and can still be accepted
    status, why = _why(await ask(side, bea, "PUT", run, "signup", json=MAGE))
    assert status == 409 and why.startswith(f"You were not chosen for {run['name']}")
    await accepts(who, run, bea, side)
    row = (await db_session.scalars(select(RaidSignup).where(RaidSignup.booster_id == bea.id).execution_options(populate_existing=True))).one()
    assert (row.status, row.decided_by_id) == ("accepted", who.id)


@BOTH
async def test_nobody_else_answers(side, schedule, ana, bea, cruz, account, ask, signs_up, accepts):  # noqa: F811
    run = await schedule(leader=_leads(ana))
    clerk = await account("Clerk", role=UserRole.ADMIN, roles=["customer", "admin"], admin_permissions=[MANAGE_CATALOG])
    await signs_up(cruz, run)
    await signs_up(bea, run)
    await accepts(ana, run, bea)

    for who, says in ((bea, f"Only the leader of {run['name']} or an admin can do this"), (clerk, "Your admin account has no permission")):
        for method, path, body in (
            ("POST", f"boosters/{cruz.id}/accept", {}), ("POST", f"boosters/{bea.id}/decline", None),
            ("PUT", f"boosters/{bea.id}/spec", {"spec": "frost"}), ("POST", "leader", {"user_id": str(bea.id)}),
        ):
            status, why = _why(await ask(side, who, method, run, path, json=body))
            assert status == 403 and (why.startswith(says) or path == "leader"), (path, why)
    # The leader of the run is not who chooses another one
    assert (await ask(side, ana, "POST", run, "leader", json={"user_id": str(bea.id)})).status_code == 403


@BOTH
async def test_only_an_admin_of_the_orders_changes_the_run(side, schedule, ana, bea, account, admin_user, ask, done):  # noqa: F811
    """Its seats, its date and its end: the leader does not, nor an admin of other things."""
    run = await schedule(leader=_leads(ana))
    clerk = await account("Clerk", role=UserRole.ADMIN, roles=["customer", "admin"], admin_permissions=[MANAGE_CATALOG])
    later = _in(days=9)

    for path, body in (("seats", {"seats": 9}), ("move", {"start_at": later}), ("cancel", {})):
        for who in (ana, bea, clerk):
            assert (await ask(side, who, "POST", run, path, json={**body, "version": run["version"]})).status_code == 403
    page = await done(side, admin_user, "POST", run, "seats", json={"seats": 9, "version": run["version"]})
    assert (page["run"]["seats"], page["version"]) == (9, run["version"] + 1)
    stale = await ask(side, admin_user, "POST", run, "move", json={"start_at": later, "version": run["version"]})
    assert stale.status_code == 409 and "Somebody has changed" in stale.json()["detail"]
    page = await done(side, admin_user, "POST", run, "move", json={"start_at": later, "version": page["version"]})
    assert page["run"]["start_at"] == later
    page = await done(side, admin_user, "POST", run, "cancel", json={"version": page["version"]})
    assert page["run"]["status"] == "cancelled"


@pytest.mark.parametrize("seats, says", [
    (11, "11 seats and 20 boosters are 31 people, and 30 fit in"), (1, "“VIP” has a maximum of 2: change it on the website first"),
])
async def test_the_seats_that_do_not_fit_are_refused(seats, says, schedule, admin_user, ask):
    run = await schedule()

    status, why = _why(await ask("web", admin_user, "POST", run, "seats", json={"seats": seats, "version": run["version"]}))

    assert status in (400, 409) and says in why


async def test_there_are_no_fewer_seats_than_customers(schedule, form, buy, account, admin_user, ask, db_session):  # noqa: F811
    run = await schedule(sells=[form()["sells"][1]])
    for number in range(2):
        await buy(await _row(db_session, run), "Shared loot", customer_id=(await account(f"C{number}")).id)

    status, why = _why(await ask("web", admin_user, "POST", run, "seats", json={"seats": 1, "version": run["version"]}))

    assert (status, why) == (409, f"2 seats of {run['name']} are taken: it cannot have fewer")


async def test_a_leader_who_cannot_play_any_more_answers_nobody(schedule, ana, bea, ask, signs_up, db_session):
    run = await schedule(leader=_leads(ana))
    await signs_up(bea, run)
    ana.roles = ["customer"]
    await db_session.commit()

    assert (await ask("web", ana, "POST", run, f"boosters/{bea.id}/accept", json={})).status_code == 403


@BOTH
async def test_the_number_of_spots_is_the_only_limit(side, schedule, ana, bea, cruz, booster, signs_up, accepts, ask, done):
    """A second tank who wears another armour is a warning."""
    run = await schedule(leader=_leads(ana), **SMALL)
    dana = await booster("Dana")
    await signs_up(bea, run, plays={**PALADIN, "character_class": "druid", "spec": "guardian"})
    await signs_up(cruz, run, plays=PRIEST)
    await signs_up(dana, run)

    rows = {row["name"]: row["warnings"] for row in (await done(side, ana, "GET", run, "crew"))["table"]}
    assert rows == {
        "Ana": [], "Bea": ["Tank is full: 1 of 1", "Wears leather, in a run of plate"],
        "Cruz": ["Wears cloth, in a run of plate"], "Dana": ["Wears cloth, in a run of plate"],
    }
    await accepts(ana, run, bea, side)
    page = await accepts(ana, run, cruz, side)
    assert (page["spots_taken"], page["roles"][0], page["armor_filled"]) == (3, {"role": "tank", "filled": 2, "needed": 1}, 1)

    full = f"{run['name']} has its 3 boosters. Take somebody out first, or swap them in one step"
    assert _why(await ask(side, ana, "POST", run, f"boosters/{dana.id}/accept", json={})) == (409, full)


@BOTH
async def test_a_swap_is_one_step(side, schedule, ana, bea, cruz, signs_up, accepts, ask, db_session):
    run = await schedule(leader=_leads(ana), boosters=2, roles=None)
    await signs_up(bea, run)
    await signs_up(cruz, run, plays=PRIEST)
    await accepts(ana, run, bea)

    page = await accepts(ana, run, cruz, side, instead_of=str(bea.id))

    assert page["spots_taken"] == 2 and await _status(db_session, run) == {"Ana": "accepted", "Bea": "declined", "Cruz": "accepted"}
    for instead_of, says in ((bea.id, f"Bea is not in {run['name']}"), (ana.id, "Ana leads"), (uuid.uuid4(), "They have not signed up")):
        status, why = _why(await ask(side, ana, "POST", run, f"boosters/{bea.id}/accept", json={"instead_of": str(instead_of)}))
        assert status in (404, 409) and why.startswith(says), why
    assert (await _status(db_session, run))["Cruz"] == "accepted"  # nothing was half done


async def test_who_cannot_be_accepted(schedule, ana, bea, cruz, account, booster, signs_up, ask, done, buy, db_session):  # noqa: F811
    run = await schedule(leader=_leads(ana))
    gone, bought, never = await booster("Gone"), await booster("Bought"), await booster("Never")
    for one in (bea, cruz, gone, bought):
        await signs_up(one, run)
    await done("web", bea, "POST", run, "withdraw")
    gone.roles = ["customer"]
    cruz.is_banned = True
    await db_session.commit()
    await buy(await _row(db_session, run), customer_id=bought.id)

    async def why(who: User) -> tuple[int, str]:
        return _why(await ask("web", ana, "POST", run, f"boosters/{who.id}/accept", json={}))

    assert await why(bea) == (409, f"Bea has withdrawn from {run['name']}: they have to sign up again")
    assert (await why(cruz))[1] == "Their account is suspended" and (await why(gone))[1].startswith("They are not a booster")
    assert (await why(bought))[1] == f"Bought has a seat in {run['name']}: they cannot be a booster of it too"
    assert await why(never) == (404, f"They have not signed up for {run['name']}")


async def test_who_cannot_play_any_more_keeps_their_spot_and_the_table_says_it(schedule, ana, bea, signs_up, accepts, done, db_session):
    run = await schedule(leader=_leads(ana))
    await signs_up(bea, run)
    await accepts(ana, run, bea)
    bea.is_banned = True
    await db_session.commit()

    row = next(one for one in (await done("web", ana, "GET", run, "crew"))["table"] if one["name"] == "Bea")

    assert (row["status"], row["problem"]) == ("accepted", "Their account is suspended")


@BOTH
async def test_somebody_plays_their_other_specialization(side, schedule, ana, bea, signs_up, accepts, ask, done, db_session):
    run = await schedule(leader=_leads(ana))
    await signs_up(bea, run, plays={**MAGE, "character_class": "druid", "spec": "balance"}, note="Or healer")
    path = f"boosters/{bea.id}/spec"
    assert _why(await ask(side, ana, "PUT", run, path, json={"spec": "restoration"})) == (409, f"Bea is not in {run['name']}")
    await accepts(ana, run, bea)

    page = await done(side, ana, "PUT", run, path, json={"spec": "restoration"})

    assert [row["filled"] for row in page["roles"]] == [1, 1, 0, 0]
    assert (await _signups(db_session, run))["Bea"] == ("accepted", "druid", "restoration")
    status, why = _why(await ask(side, ana, "PUT", run, path, json={"spec": "fire"}))
    assert status == 400 and "Balance, Feral, Guardian, Restoration" in why


async def test_nobody_takes_the_leader_out(schedule, ana, admin_user, ask):
    run = await schedule(leader=_leads(ana))

    why = _why(await ask("web", admin_user, "POST", run, f"boosters/{ana.id}/decline"))

    assert why == (409, f"Ana leads {run['name']}: an admin chooses another leader first")


async def test_a_run_that_is_over_does_not_change(admin_client, schedule, ana, bea, signs_up, ask):
    run = await schedule(leader=_leads(ana))
    await signs_up(bea, run)
    await _cancel(admin_client, run)

    assert _why(await ask("web", ana, "POST", run, f"boosters/{bea.id}/accept", json={})) == (409, f"{run['name']} is cancelled, so it cannot change")


async def test_what_an_admin_does_is_in_the_audit_log(schedule, ana, bea, admin_user, signs_up, accepts, done, db_session):
    run = await schedule(leader=_leads(ana))
    await signs_up(bea, run)
    await accepts(admin_user, run, bea)
    await done("web", admin_user, "POST", run, "leader", json={"user_id": str(bea.id)})

    rows = (await db_session.scalars(
        select(AuditLog).where(AuditLog.resource_id == run["name"], AuditLog.action != "raid_run_scheduled").order_by(AuditLog.created_at)
    )).all()

    assert [(row.action, row.user_name) for row in rows] == [("raid_booster_changed", "TestAdmin"), ("raid_run_updated", "TestAdmin")]
    assert rows[0].details == {"booster": "Bea", "from": "applied", "to": "accepted"}
    assert rows[1].details == {"changes": {"leader_id": {"old": str(ana.id), "new": str(bea.id)}}}


# ------------------------------------------------------------------------------------------ another leader


@BOTH
async def test_somebody_of_the_run_leads_it_and_the_one_of_before_can_stay(side, schedule, ana, bea, admin_user, signs_up, accepts, done, db_session):
    run = await schedule(leader=_leads(ana))
    await signs_up(bea, run)
    await accepts(ana, run, bea)

    page = await done(side, admin_user, "POST", run, "leader", json={"user_id": str(bea.id), "keep": True})

    assert (page["leader"], page["spots_taken"]) == ("Bea", 2)
    assert await _signups(db_session, run) == {"Ana": ("accepted", "paladin", "protection"), "Bea": ("accepted", "mage", "fire")}
    page = await done(side, admin_user, "POST", run, "leader", json={"user_id": str(ana.id), "keep": False})
    assert (page["leader"], page["spots_taken"], (await _status(db_session, run))["Bea"]) == ("Ana", 1, "declined")


@BOTH
async def test_a_leader_from_outside(side, schedule, ana, bea, cruz, admin_user, signs_up, accepts, ask, done, db_session):
    """If there is no free spot, the one of before leaves theirs, whatever was asked."""
    run = await schedule(leader=_leads(ana), boosters=2, roles=None)
    await signs_up(bea, run)
    await accepts(ana, run, bea)
    who = {"user_id": str(cruz.id)} if side == "web" else {"discord_id": cruz.discord_id}

    assert _why(await ask(side, admin_user, "POST", run, "leader", json={**who, "keep": True})) == (400, f"Say what Cruz plays in {run['name']}")
    page = await done(side, admin_user, "POST", run, "leader", json={**who, "keep": True, "character_class": "priest", "spec": "holy"})

    assert (page["leader"], page["spots_taken"]) == ("Cruz", 2)
    assert await _status(db_session, run) == {"Ana": "declined", "Bea": "accepted", "Cruz": "accepted"}


@BOTH
async def test_a_full_run_without_a_leader_takes_nobody_from_outside(
    side, schedule, edit, ana, bea, cruz, booster, admin_user, signs_up, accepts, ask, done,
):
    """Somebody has to leave first, or one of the ones who are in leads it."""
    run = await schedule(leader=_leads(ana), boosters=2, roles=None)
    for one in (bea, cruz):
        await signs_up(one, run)
    await accepts(ana, run, bea)
    await done("web", ana, "POST", run, "withdraw")
    await accepts(admin_user, run, cruz)
    dana = await booster("Dana")
    why = (409, f"{run['name']} has its 2 boosters, and Dana is not one of them. Take somebody out first, or choose a leader who is in it")

    assert _why(await ask(side, admin_user, "POST", run, "leader", json={"user_id": str(dana.id), "character_class": "mage", "spec": "fire"})) == why
    assert _why(await edit({**run, "version": 2}, leader=_leads(dana), boosters=2, roles=None)) == why
    assert (await done(side, admin_user, "POST", run, "leader", json={"user_id": str(bea.id)}))["leader"] == "Bea"


@BOTH
async def test_a_leader_who_was_named_and_stays_writes_their_character(side, schedule, ana, bea, admin_user, signs_up, accepts, ask, done):
    """Nobody but them knows it, and they do not lead it any more."""
    run = await schedule(leader=_leads(ana))
    await signs_up(bea, run)
    await accepts(ana, run, bea)
    await done("web", admin_user, "POST", run, "leader", json={"user_id": str(bea.id), "keep": True})
    page = await done(side, ana, "GET", run, "crew")
    assert (page["me"]["status"], page["me"]["character_name"], page["cannot_sign_up"]) == ("accepted", None, None)

    page = await signs_up(ana, run, side, plays=PALADIN)

    assert page["me"] == {**PALADIN, "status": "accepted"} and page["spots_taken"] == 2
    status, why = _why(await ask(side, ana, "PUT", run, "signup", json=PALADIN))  # once: now it is as with everybody
    assert status == 409 and why == page["cannot_sign_up"] and why.startswith("You have a spot in")


@pytest.mark.parametrize("way", ["another leader", "the form without a leader"])
async def test_a_leader_who_was_named_and_goes_out_leaves_the_channel(
    way, schedule, edit, ana, bea, cruz, admin_user, signs_up, accepts, done, bot_client, channel_of, db_session,
):
    """They never signed up. They can do it now, and they can be accepted."""
    run = await schedule(leader=_leads(ana))
    await signs_up(bea, run)
    await accepts(ana, run, bea)
    await bot_client.put(f"/bot/raids/{run['number']}/channel", json={"channel_id": "901", "pinned_id": "902"})
    assert ana.discord_id in (await channel_of(run))["inside"]

    if way == "another leader":
        await done("web", admin_user, "POST", run, "leader", json={"user_id": str(cruz.id), "character_class": "priest", "spec": "holy"})
    else:
        assert (await edit(run, leader=None)).status_code == 200

    channel = await channel_of(run)
    assert channel["outside"] == [ana.discord_id] and ana.discord_id not in channel["inside"]
    await accepts(admin_user, run, ana)
    assert ana.discord_id in (await channel_of(run))["inside"]
    await done("web", admin_user, "POST", run, f"boosters/{ana.id}/decline")
    page = await signs_up(ana, run, plays=PALADIN)
    assert page["me"]["status"] == "applied" and (await _status(db_session, run))["Ana"] == "applied"


@pytest.mark.parametrize("asked, status", [
    ({}, 422), ({"user_id": "{ana}", "discord_id": "900000000000000001"}, 422), ({"user_id": "{ana}", "spec": "fire"}, 422),
    ({"user_id": "{ana}"}, 409), ({"discord_id": "900000000000000001"}, 404), ({"user_id": "{nobody}"}, 404), ({"user_id": "{customer}"}, 400),
])
async def test_what_a_new_leader_cannot_be(asked, status, schedule, ana, customer_user, admin_user, ask):
    run = await schedule(leader=_leads(ana))
    people = {"{ana}": ana.id, "{customer}": customer_user.id, "{nobody}": uuid.uuid4()}
    body = {name: str(people.get(value, value)) for name, value in asked.items()}
    if asked == {"user_id": "{customer}"}:
        body |= {"character_class": "mage", "spec": "fire"}

    assert (await ask("web", admin_user, "POST", run, "leader", json=body)).status_code == status


async def test_the_form_of_the_run_lets_the_leader_of_before_stay_too(schedule, edit, ana, bea, db_session):
    run = await schedule(leader=_leads(ana))

    run = (await edit(run, leader=_leads(bea), keep_leader=True)).json()
    assert (run["leader"]["name"], run["spots_taken"]) == ("Bea", 2)

    await edit(run, leader=_leads(ana))
    assert await _status(db_session, run) == {"Ana": "accepted", "Bea": "declined"}


async def test_a_change_of_the_leader_reaches_who_has_the_form_open(schedule, edit, ana, bea, admin_user, signs_up, accepts, done):
    """Their form has the leader of before, and what they played: it would put it back. Whoever only signs up or gets in does not matter."""
    run = await schedule(leader=_leads(ana))
    await signs_up(bea, run)
    await accepts(ana, run, bea)
    run = (await edit(run, seats=9)).json()

    for method, path, body, who in (
        ("PUT", f"boosters/{ana.id}/spec", {"spec": "holy"}, ana), ("PUT", "signup", PALADIN, ana),
        ("POST", "leader", {"user_id": str(bea.id), "keep": True}, admin_user), ("POST", "withdraw", None, bea),
    ):
        await done("web", who, method, run, path, json=body)
        late = await edit(run, seats=10)
        assert late.status_code == 409, path
        run = {**run, "version": run["version"] + 1, "leader": None}


# ---------------------------------------------------------------------------------------- what each one reads


async def test_the_table_has_who_waits_and_who_goes(schedule, ana, bea, cruz, admin_user, signs_up, accepts, done, buy, db_session):  # noqa: F811
    run = await schedule(leader=_leads(ana))
    await signs_up(bea, run, note="Frost too", killed_bosses=True)
    await signs_up(cruz, run, plays=PRIEST)
    await accepts(ana, run, cruz)
    seat = await buy(await _row(db_session, run), "VIP", "Voidheart", character_name="Thrall", character_realm="Draenor", character_class="shaman")

    for who in (ana, admin_user):
        page = await done("web", who, "GET", run, "crew")
        assert [(row["name"], row["status"], row["is_leader"]) for row in page["table"]] == [
            ("Bea", "applied", False), ("Ana", "accepted", True), ("Cruz", "accepted", False),
        ]
        first = page["table"][0]
        assert {name: first[name] for name in ("booster_id", "role", "armor", "note", "killed_bosses", "problem")} == {
            "booster_id": str(bea.id), "role": "rdps", "armor": "cloth", "note": "Frost too", "killed_bosses": True, "problem": None,
        }
        assert (page["waiting"], page["can_manage"], page["can_choose_leader"]) == (1, True, who is admin_user)
        assert page["customers"] == [{
            "seat_id": str(seat.id), "character_name": "Thrall", "character_realm": "Draenor", "character_class": "shaman", "armor": "mail", "seat": "VIP", "item": "Voidheart",
            "is_absent": False, "item_result": None, "faction": "horde", "other_faction": None,
        }]


async def test_who_is_in_reads_who_goes_and_not_who_waits(schedule, ana, bea, cruz, signs_up, accepts, done, buy, db_session):  # noqa: F811
    run = await schedule(leader=_leads(ana))
    await signs_up(bea, run, note="For the leader only")
    await signs_up(cruz, run, plays=PRIEST, killed_bosses=True)
    await accepts(ana, run, cruz)
    await buy(await _row(db_session, run), total_gold=1_234_567)

    page = await done("web", cruz, "GET", run, "crew")

    assert [(row["name"], row["is_leader"]) for row in page["crew"]] == [("Ana", True), ("Cruz", False)]
    assert (len(page["customers"]), page["table"], page["waiting"]) == (1, None, None)
    text = str(page)
    # Neither who waits, nor what is only for the leader, nor what the customer paid
    assert "Bea" not in text and "For the leader only" not in text and "1234567" not in text and "discord_id" not in text
    assert "killed_bosses" not in page["crew"][0]
    page = await done("web", bea, "GET", run, "crew")
    assert (page["crew"], page["customers"], page["table"]) == (None, None, None)


async def test_a_customer_does_not_read_the_boosters(schedule, account, ask):  # noqa: F811
    run, leo = await schedule(), await account("Leo")

    assert (await ask("web", leo, "GET", run, "crew")).status_code == 403
    assert (await ask("discord", leo, "GET", run, "crew")).status_code == 403


async def test_the_list_of_a_booster_has_the_runs_that_come_and_the_ones_where_they_are(
    web, admin_client, schedule, ana, bea, signs_up, accepts, db_session,  # noqa: F811
):
    soon, late, past, gone = [await schedule(start_at=_in(days=days), leader=_leads(ana)) for days in (2, 9, 4, 3)]
    for run in (past, gone):
        await signs_up(bea, run)
        await accepts(ana, run, bea)
    await signs_up(bea, late)
    await _its_time_came(db_session, past)
    await _cancel(admin_client, gone)

    async def listed(who: User) -> dict[int, tuple]:
        rows = (await web(who, "GET", "/booster/raids")).json()
        ours = [run["number"] for run in (soon, late, past, gone)]
        return {
            row["run"]["number"]: (row["me"] and row["me"]["status"], row["is_leader"], row["waiting"])
            for row in rows if row["run"]["number"] in ours
        }

    assert await listed(bea) == {past["number"]: ("accepted", False, None), soon["number"]: (None, False, None), late["number"]: ("applied", False, None)}
    assert (await listed(ana))[late["number"]] == ("accepted", True, 1)
    assert (await web(await _customer(db_session), "GET", "/booster/raids")).status_code == 403


async def _customer(db_session) -> User:
    return await db_session.scalar(select(User).where(User.discord_username == "TestCustomer"))


async def test_the_bot_says_who_it_is_for(client, bot_client, schedule, bea, db_session):
    run = await schedule()
    path = f"/bot/raids/{run['number']}/crew"

    assert (await client.get(path, params={"discord_id": bea.discord_id})).status_code == 401
    assert (await bot_client.get(path)).status_code == 422
    assert (await bot_client.get(path, params={"discord_id": "900000000000000009"})).status_code == 403  # no profile on the website


# --------------------------------------------------------------------------------------------- two at once


@pytest.fixture
async def crowd(session_factory, apart, admin_user):  # noqa: F811
    """A run with one free spot and two boosters who want it, which other connections see."""
    people = [User(
        id=uuid.uuid4(), discord_id=f"9{uuid.uuid4().int % 10**17:017d}", discord_username=name, role=UserRole.BOOSTER,
        roles=["customer", "booster"], is_guild_member=True,
    ) for name in ("Lead", "One", "Two")]
    async with session_factory() as session:
        session.add_all(people)
        await session.commit()
        data = apart.model_copy(update={"boosters": 2, "leader": raid_runs.RunLeader(user_id=people[0].id, character_class="mage", spec="fire")})
        number = (await raid_runs.schedule_run(session, data, admin_user)).number
        await session.commit()
        run = await session.scalar(select(RaidRun).where(RaidRun.number == number))
        session.add_all([RaidSignup(
            run_id=run.id, booster_id=one.id, character_name="Mago", character_realm="Draenor", character_class="mage", spec="fire",
        ) for one in people[1:]])
        await session.commit()
    yield number, people
    async with session_factory() as session:
        await session.execute(delete(RaidSignup).where(RaidSignup.booster_id.in_([one.id for one in people])))
        await session.execute(delete(RaidRun).where(RaidRun.number == number))
        await session.execute(delete(AuditLog).where(AuditLog.resource_type == "raid_run"))
        await session.execute(delete(User).where(User.id.in_([one.id for one in people])))
        await session.commit()


async def test_two_accepted_at_once_for_the_last_spot(session_factory, crowd):
    """The second one waits, and reads that it is full."""
    number, (lead, first, second) = crowd
    async with session_factory() as one, session_factory() as other:
        await raid_crew.accept(one, number, first.id, AcceptBooster(), await one.get(User, lead.id))
        by = await other.get(User, lead.id)
        await other.scalars(select(RaidSignup))  # what it had read
        late = asyncio.create_task(raid_crew.accept(other, number, second.id, AcceptBooster(), by))
        assert await _waits(late)
        await one.commit()
        with pytest.raises(HTTPException) as refused:
            await late
        await other.rollback()

    assert refused.value.status_code == 409 and "has its 2 boosters" in refused.value.detail


async def test_somebody_withdraws_while_they_are_accepted(session_factory, crowd):
    """Either they are in and then out, or they had withdrawn already. Never in the run without knowing it."""
    number, (lead, first, _) = crowd
    async with session_factory() as one, session_factory() as other:
        await raid_crew.withdraw(one, number, await one.get(User, first.id))
        late = asyncio.create_task(raid_crew.accept(other, number, first.id, AcceptBooster(), await other.get(User, lead.id)))
        assert await _waits(late)
        await one.commit()
        with pytest.raises(HTTPException) as refused:
            await late
        await other.rollback()

    assert "has withdrawn" in refused.value.detail


async def test_signing_up_twice_at_once_is_one_sign_up(session_factory, crowd, monkeypatch):
    number, (_, first, _) = crowd
    async with session_factory() as session:
        await session.execute(delete(RaidSignup).where(RaidSignup.booster_id == first.id))
        await session.commit()
    async with session_factory() as one, session_factory() as other:
        data = raid_crew.SignupWrite(**MAGE)
        await raid_crew.sign_up(one, number, data, await one.get(User, first.id))
        late = asyncio.create_task(raid_crew.sign_up(other, number, data, await other.get(User, first.id)))
        assert await _waits(late)
        await one.commit()
        await late
        await other.commit()
        assert len((await other.scalars(select(RaidSignup).where(RaidSignup.booster_id == first.id))).all()) == 1


# -------------------------------------------------------------------------------------------------- live


@pytest.fixture
def pages(monkeypatch):
    """The open pages of some people, and what each one got."""
    for name in ("active_connections", "_roles", "_ip_connections", "_counted"):  # another file counts the ones that are open
        monkeypatch.setattr(manager, name, {})

    async def opened(*people: User) -> dict[str, FakeSocket]:
        sockets = {}
        for who in people:
            sockets[who.discord_username] = FakeSocket()
            await manager.connect(sockets[who.discord_username], who.discord_id, who.roles, who.id)
        return sockets
    return opened


async def test_only_who_is_in_the_run_and_the_admins_hear_that_it_changed(
    pages, schedule, ana, bea, cruz, booster, admin_user, signs_up, accepts, done, buy, account, db_session,  # noqa: F811
):
    run = await schedule(leader=_leads(ana))
    outsider, buyer, former = await booster("Outsider"), await account("Buyer"), await booster("Former")
    await buy(await _row(db_session, run), customer_id=buyer.id)
    for one in (bea, cruz, former):
        await signs_up(one, run)
    before = await pages(former)
    await done("web", ana, "POST", run, f"boosters/{former.id}/decline")
    assert [message["type"] for message in before["Former"].sent].count("raid_update") == 1  # it was about them
    sockets = await pages(ana, bea, cruz, outsider, admin_user, buyer, former)

    await accepts(ana, run, bea)

    got = {name: [message for message in socket.sent if message["type"] == "raid_update"] for name, socket in sockets.items()}
    once = [{"type": "raid_update", "data": {"run_number": run["number"]}}]
    assert got == {"Ana": once, "Bea": once, "Cruz": once, "Outsider": [], "TestAdmin": once, "Buyer": once, "Former": []}


async def test_a_token_of_the_web_does_not_open_the_routes_of_the_bot(client, schedule, bea):
    run = await schedule()
    headers = {"Authorization": f"Bearer {make_token(bea.discord_id)}"}

    answer = await client.put(f"/bot/raids/{run['number']}/signup", params={"discord_id": bea.discord_id}, json=MAGE, headers=headers)

    assert answer.status_code == 401


# ---------------------------------------------------------------------------- the channel, as the bot reads it


@pytest.fixture
def channel_of(bot_client):
    async def read(run: dict) -> dict | None:
        rows = (await bot_client.get("/bot/raids")).json()
        return next(row for row in rows if row["number"] == run["number"])["channel"]
    return read


async def test_the_channel_opens_with_the_first_one_who_gets_in(
    schedule, ana, bea, cruz, account, signs_up, accepts, done, buy, channel_of, db_session,  # noqa: F811
):
    """A leader alone has nobody to talk to."""
    run = await schedule(leader=_leads(ana))
    await signs_up(bea, run)
    await signs_up(cruz, run)
    assert await channel_of(run) is None
    await accepts(ana, run, bea)

    channel = await channel_of(run)

    assert (channel["id"], channel["pinned_id"], channel["is_over"]) == (None, None, False)
    assert channel["inside"] == sorted([ana.discord_id, bea.discord_id]) and channel["outside"] == [cruz.discord_id]
    assert [(one["name"], one["discord_id"], one["is_leader"]) for one in channel["crew"]] == [("Ana", ana.discord_id, True), ("Bea", bea.discord_id, False)]
    # A customer with a seat opens one too, and leaves it if they cancel. It says nothing of gold
    other, buyer = await schedule(), await account("Buyer")
    seat = await buy(await _row(db_session, other), customer_id=buyer.id, total_gold=1_234_567)
    channel = await channel_of(other)
    assert channel["inside"] == [buyer.discord_id] and channel["customers"][0]["seat"] == "VIP" and "1234567" not in str(channel)
    seat.status = OrderStatus.CANCELLED
    await db_session.commit()
    assert await channel_of(other) is None  # nobody opened it


async def test_a_customer_who_cancels_leaves_the_channel(schedule, account, buy, bot_client, channel_of, db_session):  # noqa: F811
    run, buyer = await schedule(), await account("Buyer")
    seat = await buy(await _row(db_session, run), customer_id=buyer.id)
    await bot_client.put(f"/bot/raids/{run['number']}/channel", json={"channel_id": "901", "pinned_id": "902"})
    assert (await channel_of(run))["inside"] == [buyer.discord_id]

    seat.status = OrderStatus.CANCELLED
    await db_session.commit()

    channel = await channel_of(run)
    assert (channel["inside"], channel["outside"]) == ([], [buyer.discord_id])


@pytest.mark.parametrize("values", [{"is_banned": True}, {"roles": ["customer"], "role": UserRole.CUSTOMER}], ids=["suspended", "no booster"])
async def test_who_cannot_play_any_more_leaves_the_channel_and_keeps_their_spot(
    values, schedule, ana, bea, signs_up, accepts, account, buy, ask, bot_client, channel_of, db_session,  # noqa: F811
):
    """They read neither the channel nor who goes, on both sides, until they can play again. The leader decides about their spot."""
    run, buyer = await schedule(leader=_leads(ana)), await account("Buyer")
    await signs_up(bea, run)
    await accepts(ana, run, bea)
    await buy(await _row(db_session, run), customer_id=buyer.id)
    await bot_client.put(f"/bot/raids/{run['number']}/channel", json={"channel_id": "901", "pinned_id": "902"})
    before = {name: getattr(bea, name) for name in values}
    everybody = sorted([ana.discord_id, bea.discord_id, buyer.discord_id])
    assert (await channel_of(run))["inside"] == everybody

    for name, value in values.items():
        setattr(bea, name, value)
    await db_session.commit()

    channel = await channel_of(run)
    assert (channel["inside"], channel["outside"]) == (sorted([ana.discord_id, buyer.discord_id]), [bea.discord_id])
    assert [one["name"] for one in channel["crew"]] == ["Ana", "Bea"] and (await _status(db_session, run))["Bea"] == "accepted"
    for side in SIDES:
        answer = await ask(side, bea, "GET", run, "crew")
        page = answer.json()
        # Who lost the role still reads the run where they are, and nobody else of it
        assert answer.status_code == (403 if bea.is_banned else 200)
        assert (page.get("crew"), page.get("customers"), page.get("table")) == (None, None, None) and "Buyer" not in str(page)

    for name, value in before.items():
        setattr(bea, name, value)
    await db_session.commit()

    channel = await channel_of(run)
    assert (channel["inside"], channel["outside"]) == (everybody, [])
    assert len((await ask("web", bea, "GET", run, "crew")).json()["customers"]) == 1


async def test_the_channel_stays_a_day_after_the_run_ends(admin_client, bot_client, schedule, ana, bea, signs_up, accepts, channel_of, db_session):
    run = await schedule(leader=_leads(ana))
    await signs_up(bea, run)
    await accepts(ana, run, bea)
    path = f"/bot/raids/{run['number']}/channel"
    assert (await bot_client.put(path, json={"channel_id": "901", "pinned_id": "902"})).status_code == 200
    await _cancel(admin_client, run)

    channel = await channel_of(run)
    assert (channel["id"], channel["pinned_id"], channel["is_over"], len(channel["inside"])) == ("901", "902", False, 2)
    row = await _row(db_session, run)
    row.ended_at -= raid_crew.CHANNEL_STAYS
    await db_session.commit()
    assert (await channel_of(run))["is_over"]

    assert (await bot_client.put(path, json={"channel_id": None, "pinned_id": None})).status_code == 200
    assert run["number"] not in [row["number"] for row in (await bot_client.get("/bot/raids")).json()]


async def test_a_run_that_is_not_in_the_list_still_gets_its_channel(schedule, ana, bea, signs_up, accepts, channel_of, db_session):
    """Its hour came and nobody has started it, or its raid was turned off."""
    run = await schedule(leader=_leads(ana))
    await _its_time_came(db_session, run)
    await signs_up(bea, run)
    await accepts(ana, run, bea)

    assert len((await channel_of(run))["inside"]) == 2


async def test_only_the_bot_says_where_the_channel_is(client, bot_client, schedule):
    run = await schedule()

    for method, path, body in (("PUT", "channel", {"channel_id": "9", "pinned_id": "9"}), ("POST", "no-channel", None)):
        assert (await client.request(method, f"/bot/raids/{run['number']}/{path}", json=body)).status_code == 401
        assert (await bot_client.request(method, f"/bot/raids/999999/{path}", json=body)).status_code == 404
