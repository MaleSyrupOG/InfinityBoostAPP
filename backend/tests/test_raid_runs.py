"""A run of a raid: scheduled, copied, edited, moved and cancelled by an admin, while nobody has a seat in it.

Covers:
- What a run is: its raid, its date, seats and boosters that fit together, its roles, its armour, its leader and what it sells
- The prices are copied when it is scheduled, and the list changes later without touching it
- What cannot change any more, and since when: a purchase, a sign-up, places that are taken and a seat that is reserved
- Two admins with the same run open do not write over each other
- Moving it keeps its limits at the same distance. Cancelling it is final
- What everybody reads of it, on the web and in Discord, and what they do not
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select

from app.config import get_settings
from app.models.audit import AuditLog
from app.models.booster_character import BoosterCharacter
from app.models.order import OrderStatus
from app.models.raid import RaidPrice, RaidRun, RaidRunPrice, RaidSignup
from app.models.service import Service
from app.models.user import User, UserRole
from app.permissions import MANAGE_CATALOG
from app.schemas.raid import RunEdit, RunMove, RunVersion, RunWrite
from app.services import bot_webhook, raid_runs
from tests.test_friend_reward import _waits, account, web  # noqa: F401  fixtures
from tests.test_payment_deadline import _now
from tests.test_raid_prices import SHARED, TRINKET, VIP, _by_name, buy, new_raid, raid, run_of  # noqa: F401  fixtures
from tests.test_sales_everywhere import running  # noqa: F401  a fixture

pytestmark = pytest.mark.asyncio(loop_scope="session")

ROLES = {"tank": 2, "healer": 4, "mdps": 6, "rdps": 8}


def _in(**ahead) -> str:
    return (_now().replace(microsecond=0) + timedelta(**ahead)).isoformat()


def _hours_before(run: dict, name: str) -> float:
    return (datetime.fromisoformat(run["start_at"]) - datetime.fromisoformat(run[name])).total_seconds() / 3600


@pytest.fixture
def form(raid):  # noqa: F811
    """What the form of a run sends."""
    prices = _by_name(raid)

    def filled(**changes) -> dict:
        return {
            "service_id": raid["id"], "region": "eu", "start_at": _in(days=7), "seats": 8, "boosters": 20, "roles": ROLES,
            "armor": "plate", "sells": [
                {"raid_price_id": prices["VIP"]["id"], "price": 1_200_000, "max_sold": 2},
                {"raid_price_id": prices["Shared loot"]["id"], "price": 400_000},
                {"raid_price_id": prices["Voidheart"]["id"], "price": 200_000},
            ], **changes,
        }
    return filled


@pytest.fixture
def schedule(admin_client, form):
    async def make(**changes) -> dict:
        answer = await admin_client.post("/admin/raids", json=form(**changes))
        assert answer.status_code == 200, answer.text
        return answer.json()
    return make


@pytest.fixture
def edit(admin_client, form):
    """Send the form of a run again, with some changes."""
    async def send(run: dict, **changes):
        sells = [
            {"raid_price_id": row["raid_price_id"], "price": row["price"], "max_sold": row["max_sold"] if row["kind"] == "seat" else None}
            for row in run["sells"]
        ]
        same = ("start_at", "cancel_until", "sales_close_at", "leader_extra_bp", "boosters_rate_bp", "version", "leader")
        return await admin_client.put(f"/admin/raids/{run['number']}", json={
            **form(sells=sells), **{name: run[name] for name in same}, **changes,
        })
    return send


@pytest.fixture
async def ana(account):  # noqa: F811
    return await account("Ana", role=UserRole.BOOSTER, roles=["customer", "booster"])


def _leads(who: User, character_class: str = "paladin", spec: str = "protection") -> dict:
    return {"user_id": str(who.id), "character_class": character_class, "spec": spec}


def _why(answer) -> tuple[int, str]:
    detail = answer.json()["detail"]
    return answer.status_code, detail if isinstance(detail, str) else ". ".join(error["msg"] for error in detail)


async def _signups(db_session, run: dict) -> dict[str, tuple]:
    rows = await db_session.execute(
        select(User.discord_username, RaidSignup).join(User, User.id == RaidSignup.booster_id)
        .join(RaidRun, RaidRun.id == RaidSignup.run_id).where(RaidRun.number == run["number"])
        .execution_options(populate_existing=True)
    )
    return {name: (row.status, row.character_class, row.spec) for name, row in rows}


# --------------------------------------------------------------------------------------------- scheduling


async def test_an_admin_schedules_a_run(schedule, ana, db_session):
    run = await schedule(leader=_leads(ana), leader_extra_bp=300)

    assert run["name"] == f"RUN-{run['number']}" and run["status"] == "scheduled"
    assert (run["seats"], run["boosters"], run["roles"], run["armor"], run["region"]) == (8, 20, ROLES, "plate", "eu")
    assert (_hours_before(run, "cancel_until"), _hours_before(run, "sales_close_at")) == (24, 2)  # what nobody wrote
    assert (run["leader_extra_bp"], run["boosters_rate_bp"]) == (300, get_settings().booster_earnings_rate_bp)
    assert [(row["name"], row["kind"], row["description"], row["price"], row["max_sold"]) for row in run["sells"]] == [
        ("VIP", "seat", VIP["description"], 1_200_000, 2), ("Shared loot", "seat", SHARED["description"], 400_000, None),
        ("Voidheart", "item", TRINKET["description"], 200_000, 1),  # one customer for each item
    ]
    assert run["leader"] == {
        "user_id": str(ana.id), "name": "Ana", "character_class": "paladin", "spec": "protection", "problem": None,
    }
    assert await _signups(db_session, run) == {"Ana": ("accepted", "paladin", "protection")}  # the leader has one of the places
    assert (run["seats_taken"], run["spots_taken"], run["bought"], run["signed_up"]) == (0, 1, False, False)
    written = await db_session.scalar(select(AuditLog).where(AuditLog.resource_id == run["name"]))
    assert (written.action, written.user_name) == ("raid_run_scheduled", "TestAdmin")


async def test_the_extra_of_the_leader_is_five_percent_unless_somebody_writes_another(schedule):
    assert (await schedule())["leader_extra_bp"] == 500


async def test_each_run_has_its_own_number(schedule):
    first, second = await schedule(), await schedule()

    assert second["number"] > first["number"]


async def test_a_time_with_a_zone_is_saved_as_that_moment(schedule):
    """The form sends the clock of the admin."""
    day = (_now() + timedelta(days=7)).date().isoformat()

    run = await schedule(start_at=f"{day}T20:00:00+02:00", cancel_until=f"{day}T10:00:00+02:00", sales_close_at=f"{day}T19:30:00+02:00")

    assert (run["start_at"], run["cancel_until"], run["sales_close_at"]) == (f"{day}T18:00:00", f"{day}T08:00:00", f"{day}T17:30:00")


@pytest.mark.parametrize("change, says", [
    ({"seats": 11}, "11 seats and 20 boosters are 31 people, and 30 fit in"),
    ({"seats": 0}, "greater than or equal to 1"),
    ({"boosters": 1, "roles": None}, "greater than or equal to 2"),
    ({"boosters": 41, "roles": None}, "less than or equal to 40"),
    ({"roles": {"tank": 2}}, "The roles add up to 2 and the run has 20 boosters"),
    ({"roles": {"bard": 20}}, "'tank', 'healer', 'mdps' or 'rdps'"),
    ({"armor": "silk"}, "'plate', 'mail', 'leather' or 'cloth'"),
    ({"region": "cn"}, "'eu', 'us', 'kr' or 'tw'"),
    ({"start_at": _in(minutes=-1)}, "The run has to start in the future"),
    ({"start_at": "0001-01-01T00:00:00"}, "The run has to start in the future"),  # there is no day before it for its limits
    ({"start_at": _in(hours=1)}, "The sales would have closed already"),
    ({"sales_close_at": _in(days=8)}, "The sales close before the run starts"),
    ({"cancel_until": _in(days=7, hours=-1)}, "A seat cannot be cancelled after the sales close"),
    ({"leader_extra_bp": 10_001}, "less than or equal to 10000"),
    ({"sells": []}, "A run sells one type of seat at least"),
])
async def test_what_a_run_cannot_be(admin_client, form, change, says):
    status, why = _why(await admin_client.post("/admin/raids", json=form(**change)))

    assert status in (400, 422) and says in why, why


@pytest.mark.parametrize("change, says", [
    (lambda vip, item: [item], "A run sells one type of seat at least"),
    (lambda vip, item: [vip, vip], "The same type is there twice"),
    (lambda vip, item: [{**vip, "price": 0}], "greater than or equal to 1"),
    (lambda vip, item: [{**vip, "max_sold": 9}], "“VIP” has a maximum of 9, and the run has 8 seats"),
    (lambda vip, item: [vip, {**item, "max_sold": 2}], "“Voidheart” is for one customer: an item has no maximum"),
    (lambda vip, item: [{**vip, "raid_price_id": str(uuid.uuid4())}], "is not in the price list of"),
])
async def test_what_a_run_cannot_sell(admin_client, form, change, says):
    vip, _, item = form()["sells"]

    status, why = _why(await admin_client.post("/admin/raids", json=form(sells=change(vip, item))))

    assert status in (400, 409, 422) and says in why, why


async def test_it_does_not_sell_what_is_off_in_the_list(admin_client, form, raid):  # noqa: F811
    await admin_client.put(f"/services/{raid['id']}", json={
        "raid_prices": [{**row, "is_active": row["name"] != "VIP"} for row in raid["raid_prices"]],
    })

    status, why = _why(await admin_client.post("/admin/raids", json=form()))

    assert (status, why) == (409, f"“VIP” is off in the price list of {raid['name']}")


async def test_a_type_can_be_sold_where_the_list_has_no_price(schedule, form):
    """The admin writes the price of one run: Shared loot has none in America."""
    run = await schedule(region="us")

    assert [row["price"] for row in run["sells"]] == [1_200_000, 400_000, 200_000]


@pytest.mark.parametrize("state, says", [
    ({"raid_max_players": None, "raid_prices": []}, "is not a raid"), ({"is_active": False}, "is not on sale"),
])
async def test_only_a_raid_that_is_on_gets_runs(admin_client, form, schedule, edit, raid, new_raid, state, says):  # noqa: F811
    other = await new_raid()
    run = await schedule(service_id=other["id"], sells=[{"raid_price_id": _by_name(other)["VIP"]["id"], "price": 5}])
    await admin_client.put(f"/services/{raid['id']}", json=state)

    for refused in (await admin_client.post("/admin/raids", json=form()), await edit(run, service_id=raid["id"])):
        status, why = _why(refused)
        assert status == 409 and says in why, why


async def test_a_run_whose_raid_was_turned_off_still_changes(admin_client, schedule, edit, raid):  # noqa: F811
    run = await schedule()
    await admin_client.put(f"/services/{raid['id']}", json={"is_active": False})

    answer = await edit(run, seats=9)

    assert (answer.status_code, answer.json()["seats"]) == (200, 9), answer.text


async def test_a_raid_that_is_gone(admin_client, form):
    assert (await admin_client.post("/admin/raids", json=form(service_id=str(uuid.uuid4())))).status_code == 404


# ---------------------------------------------------------------------------------------------- the leader


async def test_the_leader_comes_with_the_character_that_they_linked(schedule, ana, db_session):
    db_session.add(BoosterCharacter(
        discord_id=ana.discord_id, character_name="Anä", character_realm="Draenor", region="eu", faction="horde", linked_by="self",
        verified=True,
    ))
    await db_session.commit()

    here, away = await schedule(leader=_leads(ana)), await schedule(leader=_leads(ana), region="us")

    saved = {
        number: (name, realm) for number, name, realm in await db_session.execute(
            select(RaidRun.number, RaidSignup.character_name, RaidSignup.character_realm).join(RaidRun, RaidRun.id == RaidSignup.run_id)
        )
    }
    assert (saved[here["number"]], saved[away["number"]]) == (("Anä", "Draenor"), (None, None))  # it does not play in America


@pytest.mark.parametrize("changes, says", [
    ({"role": UserRole.CUSTOMER, "roles": ["customer"]}, "not a booster"), ({"is_banned": True}, "suspended"),
])
async def test_who_cannot_lead(admin_client, form, account, changes, says):  # noqa: F811
    who = await account("Bea", **{"role": UserRole.BOOSTER, "roles": ["customer", "booster"], **changes})

    status, why = _why(await admin_client.post("/admin/raids", json=form(leader=_leads(who))))

    assert status == 400 and says in why.lower(), why


@pytest.mark.parametrize("character_class, spec", [("mage", "protection"), ("bard", "fire"), ("warrior", "holy")])
async def test_a_leader_plays_something_of_the_game(admin_client, form, ana, character_class, spec):
    status, why = _why(await admin_client.post("/admin/raids", json=form(leader=_leads(ana, character_class, spec))))

    assert status == 422 and "class" in why, why


async def test_who_has_a_seat_does_not_lead(admin_client, schedule, edit, buy, db_session, ana):  # noqa: F811
    run = await schedule()
    await buy(await _row(db_session, run), customer_id=ana.id)

    assert _why(await edit(run, leader=_leads(ana))) == (409, f"Ana has a seat in {run['name']}: they cannot be a booster of it too")


async def test_another_leader_takes_the_place_of_the_first_one(schedule, edit, form, ana, account, db_session):  # noqa: F811
    bea, cid = [await account(name, role=UserRole.BOOSTER, roles=["customer", "booster"]) for name in ("Bea", "Cid")]
    small = {"boosters": 2, "roles": None}
    run = await schedule(leader=_leads(ana), **small)
    db_session.add(RaidSignup(
        run_id=(await _row(db_session, run)).id, booster_id=cid.id, character_class="mage", spec="fire", status="accepted",
    ))
    await db_session.commit()
    full, out = ("accepted", "mage", "fire"), ("declined", "paladin", "protection")

    changed = (await edit(run, leader=_leads(bea, "druid", "guardian"), **small)).json()  # there is no place but the one of Ana
    assert await _signups(db_session, run) == {"Ana": out, "Bea": ("accepted", "druid", "guardian"), "Cid": full}
    same = (await edit(changed, leader=_leads(bea, "druid", "restoration"), **small)).json()
    assert await _signups(db_session, run) == {"Ana": out, "Bea": ("accepted", "druid", "restoration"), "Cid": full}
    of_the_run = (await edit(same, leader=_leads(cid, "mage", "frost"), **small)).json()
    before = {"Ana": out, "Bea": ("declined", "druid", "restoration")}
    assert await _signups(db_session, run) == {**before, "Cid": ("accepted", "mage", "frost")}
    nobody = (await edit(of_the_run, leader=None, **small)).json()

    assert (changed["leader"]["name"], of_the_run["leader"]["name"], nobody["leader"]) == ("Bea", "Cid", None)
    assert await _signups(db_session, run) == {**before, "Cid": ("declined", "mage", "frost")}  # all of them can be accepted again


async def test_a_leader_who_cannot_play_any_more_is_said(schedule, admin_client, ana, db_session):
    run = await schedule(leader=_leads(ana))
    ana.is_banned = True
    await db_session.commit()

    listed = next(row for row in (await admin_client.get("/admin/raids")).json()["runs"] if row["number"] == run["number"])

    assert listed["leader"]["problem"] == "Their account is suspended"


# --------------------------------------------------------------------------------- the prices of a run


async def test_the_list_changes_and_the_run_does_not(admin_client, client, schedule, raid):  # noqa: F811
    run = await schedule()

    await admin_client.put(f"/services/{raid['id']}", json={"raid_prices": [
        {**row, "name": f"{row['name']} 2", "description": "Another text", "price_eu": 5} for row in raid["raid_prices"]
    ]})

    page = (await client.get(f"/raids/{run['number']}")).json()
    assert [(row["name"], row["description"], row["price"]) for row in page["sells"]] == [
        ("VIP", VIP["description"], 1_200_000), ("Shared loot", SHARED["description"], 400_000),
        ("Voidheart", TRINKET["description"], 200_000),
    ]


async def test_a_run_stops_selling_a_type_and_sells_it_again(schedule, edit, db_session):
    run = await schedule()
    vip, shared, _ = run["sells"]

    less = (await edit(run, sells=[{"raid_price_id": shared["raid_price_id"], "price": 450_000}])).json()
    again = (await edit(less, sells=[
        {"raid_price_id": vip["raid_price_id"], "price": 1_000_000}, {"raid_price_id": shared["raid_price_id"], "price": 450_000},
    ])).json()

    assert [(row["name"], row["price"]) for row in less["sells"]] == [("Shared loot", 450_000)]
    assert [(row["name"], row["price"]) for row in again["sells"]] == [("VIP", 1_000_000), ("Shared loot", 450_000)]


async def _its_time_came(db_session, run: dict) -> None:
    """It started a minute ago, with the same distance to its limits."""
    row = await _row(db_session, run)
    later = _now() - timedelta(minutes=1) - row.start_at
    row.start_at, row.cancel_until, row.sales_close_at = [when + later for when in (row.start_at, row.cancel_until, row.sales_close_at)]
    await db_session.commit()


# ------------------------------------------------------------------- what cannot change, and since when


async def _row(db_session, run: dict) -> RaidRun:
    row = await db_session.scalar(select(RaidRun).where(RaidRun.number == run["number"]).execution_options(populate_existing=True))
    await db_session.refresh(row, ["prices"])
    return row


async def test_while_the_run_is_empty_everything_can_change(schedule, edit, new_raid, ana):  # noqa: F811
    other = await new_raid(raid_max_players=20)
    run = await schedule(leader=_leads(ana))  # the leader that an admin named has not signed up for anything

    answer = await edit(
        run, service_id=other["id"], region="us", armor=None, seats=10, boosters=10, roles=None, start_at=_in(days=9),
        cancel_until=_in(days=8), sales_close_at=_in(days=8), leader_extra_bp=0, boosters_rate_bp=6000,
        sells=[{"raid_price_id": _by_name(other)["VIP"]["id"], "price": 7}],
    )

    assert answer.status_code == 200, answer.text
    now = answer.json()
    assert (now["service"]["id"], now["region"], now["armor"], now["seats"], now["boosters"]) == (other["id"], "us", None, 10, 10)
    assert (now["leader_extra_bp"], now["boosters_rate_bp"], [row["price"] for row in now["sells"]]) == (0, 6000, [7])


@pytest.mark.parametrize("change, what", [
    ({"region": "us"}, "region"), ({"armor": "cloth"}, "armor"), ({"armor": None}, "armor"), ({"service_id": "other"}, "raid"),
])
@pytest.mark.parametrize("status", [OrderStatus.PENDING, OrderStatus.CANCELLED], ids=lambda status: status.value)
async def test_since_somebody_buys(schedule, edit, buy, db_session, new_raid, change, what, status):  # noqa: F811
    """They read it before they paid, also whoever cancelled: their order says what it was."""
    run = await schedule()
    await buy(await _row(db_session, run), status=status)
    if "service_id" in change:
        change = {"service_id": (await new_raid())["id"]}

    assert _why(await edit(run, **change)) == (409, f"Somebody has bought a seat in {run['name']}, so its {what} cannot change")


async def test_a_purchase_leaves_the_prices_for_the_next_ones(schedule, edit, buy, db_session, admin_client, raid):  # noqa: F811
    run = await schedule()
    await buy(await _row(db_session, run), "VIP")
    vip, shared, item = [{"raid_price_id": row["raid_price_id"], "price": row["price"]} for row in run["sells"]]

    changed = await edit(run, sells=[{**vip, "price": 1_300_000}, shared])
    assert changed.status_code == 200, changed.text
    stopped = (await edit(changed.json(), sells=[shared, item])).json()

    assert [row["name"] for row in stopped["sells"]] == ["Shared loot", "Voidheart"]
    kept = {price.name: (price.is_active, price.price) for price in (await _row(db_session, run)).prices}
    assert kept["VIP"] == (False, 1_300_000)  # it was bought, so it stays written. The item nobody bought came back new
    await admin_client.put(f"/services/{raid['id']}", json={"raid_prices": [
        {**row, "name": f"{row['name']} 2"} for row in raid["raid_prices"]
    ]})
    again = (await edit(stopped, sells=[vip, shared])).json()
    assert [row["name"] for row in again["sells"]] == ["VIP", "Shared loot"]  # with the name that its customer read


@pytest.mark.parametrize("change, what", [({"leader_extra_bp": 600}, "the extra of its leader"), ({"boosters_rate_bp": 6400}, "what its boosters earn")])
@pytest.mark.parametrize("status", ["applied", "declined"])
async def test_since_a_booster_signs_up(schedule, edit, ana, account, db_session, change, what, status):  # noqa: F811
    bea = await account("Bea", role=UserRole.BOOSTER, roles=["customer", "booster"])
    run = await schedule(leader=_leads(ana))
    db_session.add(RaidSignup(
        run_id=(await _row(db_session, run)).id, booster_id=bea.id, character_class="mage", spec="fire", status=status,
    ))
    await db_session.commit()

    assert _why(await edit(run, **change)) == (
        409, f"A booster has signed up for {run['name']} and read what it pays, so {what} cannot change",
    )
    assert (await edit(run, roles=None, armor=None)).status_code == 200


async def test_a_booster_who_signed_up_and_then_leads_read_it_too(schedule, edit, ana, account, db_session):  # noqa: F811
    bea = await account("Bea", role=UserRole.BOOSTER, roles=["customer", "booster"])
    run = await schedule(leader=_leads(ana))
    db_session.add(RaidSignup(
        run_id=(await _row(db_session, run)).id, booster_id=bea.id, character_class="mage", spec="fire", status="applied",
    ))
    await db_session.commit()

    leads = (await edit(run, leader=_leads(bea, "mage", "fire"))).json()
    assert (leads["leader"]["name"], leads["signed_up"]) == ("Bea", True)
    assert _why(await edit(leads, leader_extra_bp=600))[0] == 409
    nobody = (await edit(leads, leader=None)).json()

    assert (nobody["leader"], nobody["signed_up"]) == (None, True)
    assert _why(await edit(nobody, boosters_rate_bp=6400))[0] == 409


async def test_places_that_are_taken(schedule, edit, buy, ana, account, db_session):  # noqa: F811
    run = await schedule(leader=_leads(ana), boosters=3, roles=None)
    row = await _row(db_session, run)
    for number, status in enumerate((OrderStatus.CONFIRMED, OrderStatus.CONFIRMED, OrderStatus.PENDING, OrderStatus.CANCELLED)):
        await buy(row, "VIP", customer_id=(await account(f"C{number}")).id, status=status)
    for name in ("Bea", "Cid"):
        who = await account(name, role=UserRole.BOOSTER, roles=["customer", "booster"])
        db_session.add(RaidSignup(run_id=row.id, booster_id=who.id, character_class="mage", spec="fire", status="accepted"))
    await db_session.commit()
    vip, *others = [{"raid_price_id": one["raid_price_id"], "price": one["price"]} for one in run["sells"]]
    same = {"boosters": 3, "roles": None}

    assert _why(await edit(run, **same, seats=1)) == (409, f"2 seats of {run['name']} are taken: it cannot have fewer")
    assert _why(await edit(run, boosters=2, roles=None)) == (409, f"3 boosters of {run['name']} are in: it cannot have fewer")
    assert _why(await edit(run, **same, sells=[{**vip, "max_sold": 1}, *others])) == (
        409, "2 seats of “VIP” are taken: its maximum cannot be lower",
    )
    more = await edit(run, boosters=4, roles=None, seats=2, sells=[{**vip, "max_sold": 2}, *others])
    assert more.status_code == 200, more.text
    assert (more.json()["seats_taken"], more.json()["spots_taken"], more.json()["sells"][0]["taken"]) == (2, 3, 2)


async def test_since_a_seat_is_reserved(schedule, edit, buy, db_session, account):  # noqa: F811
    run = await schedule()
    row = await _row(db_session, run)
    await buy(row, status=OrderStatus.PENDING)
    waiting = await edit(run, start_at=_in(days=8), cancel_until=_in(days=5), sales_close_at=_in(days=7))
    assert waiting.status_code == 200, waiting.text  # nobody has paid yet
    run = waiting.json()
    await buy(row, customer_id=(await account("Eva")).id)

    assert _why(await edit(run, cancel_until=_in(days=4))) == (
        409, f"Somebody has a seat in {run['name']}, so its limit to cancel cannot be earlier",
    )
    assert _why(await edit(run, start_at=_in(days=9))) == (
        409, f"Somebody has a seat in {run['name']}, so its date only changes with Move run",
    )
    ten_before = (datetime.fromisoformat(run["start_at"]) - timedelta(hours=10)).isoformat()
    longer = await edit(run, cancel_until=ten_before, sales_close_at=run["start_at"])
    assert longer.status_code == 200, longer.text  # they have more time
    # Without it, it would be 24 hours before the start
    assert _why(await edit(longer.json(), cancel_until=None)) == (
        409, f"Somebody has a seat in {run['name']}, so its limit to cancel cannot be earlier",
    )


# ------------------------------------------------------------------------------------ two admins at once


async def test_nobody_writes_over_what_another_admin_saved(schedule, edit, admin_client):
    run = await schedule()
    assert (await edit(run, seats=9)).status_code == 200

    late = [
        await edit(run, seats=7),
        await admin_client.post(f"/admin/raids/{run['number']}/move", json={"start_at": _in(days=9), "version": run["version"]}),
        await admin_client.post(f"/admin/raids/{run['number']}/cancel", json={"version": run["version"]}),
    ]

    for refused in late:
        assert _why(refused) == (409, f"Somebody has changed {run['name']} meanwhile. Load the page again to see it")


@pytest.fixture
async def apart(session_factory, admin_user):
    """A raid that other connections see, and what is needed to schedule a run of it."""
    ident = uuid.uuid4()
    async with session_factory() as session:
        session.add(Service(
            id=ident, name=f"Apart {ident.hex[:6]}", category="RAID", description="Eight bosses", is_active=True, raid_max_players=30,
            raid_prices=[RaidPrice(kind="seat", name="VIP", description="All of it", price_eu=5)],
        ))
        await session.commit()
        price = await session.scalar(select(RaidPrice.id).where(RaidPrice.service_id == ident))
    yield RunWrite(
        service_id=ident, region="eu", start_at=_in(days=7), seats=10, boosters=20, sells=[{"raid_price_id": price, "price": 5}],
    )
    async with session_factory() as session:
        # Every other test undoes what it writes. An event of the admin would stay with their account
        await session.execute(delete(AuditLog).where(AuditLog.resource_type == "raid_run"))
        await session.execute(delete(RaidRun).where(RaidRun.service_id == ident))
        await session.execute(delete(Service).where(Service.id == ident))
        await session.commit()


@pytest.mark.parametrize("change", [{}, {"key_share": True}], ids=["deleted", "changed"])
async def test_a_raid_waits_for_the_run_that_is_being_scheduled(session_factory, apart, admin_user, change):
    """delete_service and update_service lock it like this, and then look for its runs: it would be left without room for one."""
    async with session_factory() as one, session_factory() as other:
        await raid_runs.schedule_run(one, apart, admin_user)
        late = asyncio.create_task(other.scalar(select(Service).where(Service.id == apart.service_id).with_for_update(**change)))
        assert await _waits(late)
        await one.commit()
        await late
        assert await other.scalar(select(RaidRun.id).where(RaidRun.service_id == apart.service_id))


@pytest.mark.parametrize("second", ["edit_run", "move_run", "cancel_run"])
async def test_two_changes_at_the_same_moment_are_one(session_factory, apart, admin_user, second):
    """The second one waits, and then reads that the run is not the one it had."""
    async with session_factory() as session:
        number = (await raid_runs.schedule_run(session, apart, admin_user)).number
        await session.commit()
    edit = RunEdit(**{**apart.model_dump(), "seats": 5, "version": 1})
    asked = {"edit_run": edit, "move_run": RunMove(start_at=_in(days=9), version=1), "cancel_run": RunVersion(version=1)}[second]
    async with session_factory() as one, session_factory() as other:
        await other.scalar(select(RaidRun).where(RaidRun.number == number))  # what it had read
        await raid_runs.edit_run(one, number, edit, admin_user)
        late = asyncio.create_task(getattr(raid_runs, second)(other, number, asked, admin_user))
        assert await _waits(late)
        await one.commit()
        with pytest.raises(HTTPException) as refused:
            await late
        await other.rollback()

    assert (refused.value.status_code, "meanwhile" in refused.value.detail) == (409, True)


# --------------------------------------------------------------------------------- moving and cancelling


async def _move(admin_client, run: dict, start_at: str):
    return await admin_client.post(f"/admin/raids/{run['number']}/move", json={"start_at": start_at, "version": run["version"]})


async def _cancel(admin_client, run: dict):
    return await admin_client.post(f"/admin/raids/{run['number']}/cancel", json={"version": run["version"]})


async def test_moving_a_run_keeps_its_limits_at_the_same_distance(admin_client, schedule, db_session):
    run = await schedule(cancel_until=_in(days=5), sales_close_at=_in(days=6))
    before = {name: _hours_before(run, name) for name in ("cancel_until", "sales_close_at")}
    when = _in(days=3)

    moved = await _move(admin_client, run, when)

    assert moved.status_code == 200, moved.text
    now = moved.json()
    assert now["start_at"] == when and {name: _hours_before(now, name) for name in before} == before
    written = await db_session.scalar(select(AuditLog).where(AuditLog.resource_id == run["name"], AuditLog.action == "raid_run_moved"))
    assert written.details == {"from": run["start_at"], "to": when}


@pytest.mark.parametrize("start_at, says", [
    (_in(hours=-1), "The run has to start in the future"), (_in(hours=1), "The sales would have closed already"),
    ("0001-01-01T00:00:00", "The run has to start in the future"),
])
async def test_where_a_run_cannot_be_moved(admin_client, schedule, start_at, says):
    status, why = _why(await _move(admin_client, await schedule(), start_at))

    assert status == 400 and says in why, why


async def test_a_run_whose_time_came_can_still_be_moved(admin_client, schedule, db_session):
    run = await schedule()
    await _its_time_came(db_session, run)

    assert (await _move(admin_client, run, _in(days=2))).status_code == 200


async def test_cancelling_is_final(admin_client, schedule, edit, ana, account, db_session):  # noqa: F811
    bea = await account("Bea", role=UserRole.BOOSTER, roles=["customer", "booster"])
    run = await schedule(leader=_leads(ana))
    db_session.add(RaidSignup(
        run_id=(await _row(db_session, run)).id, booster_id=bea.id, character_class="mage", spec="fire", status="applied",
    ))
    await db_session.commit()

    cancelled = await _cancel(admin_client, run)

    assert (cancelled.status_code, cancelled.json()["status"]) == (200, "cancelled"), cancelled.text
    assert {name: row[0] for name, row in (await _signups(db_session, run)).items()} == {"Ana": "accepted", "Bea": "declined"}
    run = cancelled.json()
    for refused in (await edit(run), await _move(admin_client, run, _in(days=9)), await _cancel(admin_client, run)):
        assert _why(refused) == (409, f"{run['name']} is cancelled, so it cannot change")


@pytest.mark.parametrize("status, is_refused", [
    (OrderStatus.PENDING, True), (OrderStatus.CONFIRMED, True), (OrderStatus.CANCELLED, False),
])
async def test_a_run_with_customers_waits_for_what_gives_their_gold_back(
    admin_client, schedule, buy, db_session, status, is_refused,  # noqa: F811
):
    """Nothing sells a seat yet. Until there is a way to give it back, neither of the two leaves somebody without theirs."""
    run = await schedule()
    await buy(await _row(db_session, run), status=status)

    moved, cancelled = await _move(admin_client, run, _in(days=9)), None
    if is_refused:
        cancelled = await _cancel(admin_client, run)
        assert moved.status_code == cancelled.status_code == 409 and "customers" in moved.text + cancelled.text
    else:
        assert moved.status_code == 200 and (await _cancel(admin_client, moved.json())).status_code == 200


# ------------------------------------------------------------------------------------- who reads what


async def test_the_list_of_the_admins(admin_client, schedule):
    first, second = await schedule(start_at=_in(days=9)), await schedule(start_at=_in(days=8))
    await _cancel(admin_client, first)

    async def listed(**params) -> list[int]:
        answer = await admin_client.get("/admin/raids", params=params)
        assert answer.status_code == 200, answer.text
        return [row["number"] for row in answer.json()["runs"] if row["number"] in (first["number"], second["number"])]

    assert (await listed(), await listed(ended=True)) == ([second["number"]], [first["number"]])


async def test_what_the_form_needs(admin_client, raid, ana, account):  # noqa: F811
    await account("Gone", role=UserRole.BOOSTER, roles=["customer", "booster"], is_banned=True)

    needs = (await admin_client.get("/admin/raids/form")).json()

    mine = next(row for row in needs["raids"] if row["id"] == raid["id"])
    assert (mine["raid_max_players"], len(mine["raid_prices"])) == (30, 3)
    names = [row["name"] for row in needs["boosters"]]
    assert "Ana" in names and "Gone" not in names and "TestCustomer" not in names and names == sorted(names, key=str.lower)
    assert needs["boosters_rate_bp"] == get_settings().booster_earnings_rate_bp


async def test_an_admin_of_other_things_does_not_schedule(admin_client, form, schedule, web, account):  # noqa: F811
    run = await schedule()
    boss = await account("Boss", role=UserRole.ADMIN, roles=["customer", "admin"], admin_permissions=[MANAGE_CATALOG])
    path, asked = f"/admin/raids/{run['number']}", {"version": run["version"]}

    for method, where, body in (
        ("GET", "/admin/raids", None), ("GET", "/admin/raids/form", None), ("POST", "/admin/raids", form()),
        ("PUT", path, {**form(), **asked}), ("POST", f"{path}/move", {"start_at": _in(days=9), **asked}),
        ("POST", f"{path}/cancel", asked),
    ):
        answer = await web(boss, method, where, json=body)
        assert answer.status_code == 403 and "manage orders" in answer.json()["detail"], answer.text


async def _page(client, run: dict) -> dict:
    answer = await client.get(f"/raids/{run['number']}")
    assert answer.status_code == 200, answer.text
    return answer.json()


async def test_anybody_reads_the_run_without_what_is_of_the_people_who_work_in_it(client, schedule, ana, raid):  # noqa: F811
    run = await schedule(leader=_leads(ana))

    page = await _page(client, run)

    assert page == {
        "number": run["number"], "name": run["name"], "status": "scheduled", "region": "eu", "armor": "plate",
        "service": {
            "id": raid["id"], "name": raid["name"], "description": "Eight bosses", "image_url": None, "estimated_minutes": 180,
        },
        "start_at": run["start_at"], "cancel_until": run["cancel_until"], "sales_close_at": run["sales_close_at"],
        "seats": 8, "seats_left": 8, "boosters": 20, "sales": "coming_soon", "sale": None,
        "sells": [
            {"id": run["sells"][0]["id"], "kind": "seat", "name": "VIP", "description": VIP["description"], "price": 1_200_000,
             "full_price": 1_200_000, "left": 2},
            {"id": run["sells"][1]["id"], "kind": "seat", "name": "Shared loot", "description": SHARED["description"],
             "price": 400_000, "full_price": 400_000, "left": 8},
            {"id": run["sells"][2]["id"], "kind": "item", "name": "Voidheart", "description": TRINKET["description"],
             "price": 200_000, "full_price": 200_000, "left": 1},
        ],
    }


async def test_what_is_left_is_counted_and_never_saved(client, schedule, buy, account, db_session):  # noqa: F811
    run = await schedule(seats=3)
    row = await _row(db_session, run)
    for number, (status, item) in enumerate((
        (OrderStatus.CONFIRMED, "Voidheart"), (OrderStatus.IN_PROGRESS, None), (OrderStatus.PENDING, None), (OrderStatus.CANCELLED, None),
    )):
        await buy(row, "VIP", item, customer_id=(await account(f"C{number}")).id, status=status)

    page = await _page(client, run)

    assert (page["seats_left"], {one["name"]: one["left"] for one in page["sells"]}) == (1, {"VIP": 0, "Shared loot": 1, "Voidheart": 0})


async def test_a_sale_lowers_the_seats_and_not_the_items(client, schedule, raid, running):  # noqa: F811
    """As they are charged: the sale is of the raid, and an item adds its whole price."""
    run = await schedule()
    await running(name="Weekend", discount_type="percentage", discount_value=10, applies_to="services", service_ids=[raid["id"]])

    page = await _page(client, run)

    assert {one["name"]: (one["price"], one["full_price"]) for one in page["sells"]} == {
        "VIP": (1_080_000, 1_200_000), "Shared loot": (360_000, 400_000), "Voidheart": (200_000, 200_000),
    }
    assert page["sale"]["name"] == "Weekend"


async def _listed(client, **params) -> list[int]:
    answer = await client.get("/raids", params=params)
    assert answer.status_code == 200, answer.text
    return [row["number"] for row in answer.json()]


async def test_the_public_list_has_the_runs_that_come(client, admin_client, schedule, new_raid, db_session, raid):  # noqa: F811
    late, soon, gone, past = [await schedule(start_at=_in(days=days)) for days in (9, 3, 4, 5)]
    america = await schedule(region="us", start_at=_in(days=6))
    await _cancel(admin_client, gone)
    await _its_time_came(db_session, past)
    other = await new_raid()

    assert await _listed(client, service_id=raid["id"]) == [soon["number"], america["number"], late["number"]]
    assert await _listed(client, service_id=raid["id"], region="us") == [america["number"]]
    assert await _listed(client, service_id=other["id"]) == []
    await admin_client.put(f"/services/{raid['id']}", json={"is_active": False})
    assert await _listed(client, service_id=raid["id"]) == []  # it is not on sale


async def test_a_run_that_is_not_on_sale_can_still_be_read(client, admin_client, schedule, db_session, raid):  # noqa: F811
    gone, past, closed, off = [await schedule() for _ in range(4)]
    await _cancel(admin_client, gone)
    await _its_time_came(db_session, past)
    row = await _row(db_session, closed)
    row.cancel_until = row.sales_close_at = _now() - timedelta(minutes=1)
    await db_session.commit()

    assert [((await _page(client, run))["status"], (await _page(client, run))["sales"]) for run in (gone, past, closed, off)] == [
        ("cancelled", "closed"), ("scheduled", "closed"), ("scheduled", "closed"), ("scheduled", "coming_soon"),
    ]
    await admin_client.put(f"/services/{raid['id']}", json={"is_active": False})
    assert (await _page(client, off))["sales"] == "closed"


@pytest.mark.parametrize("number", ["999999", "0", "99999999999"])
async def test_a_run_that_does_not_exist(client, number):
    assert (await client.get(f"/raids/{number}")).status_code in (404, 422)


# --------------------------------------------------------------------------------------------- Discord


async def _in_discord(bot_client) -> dict[int, dict]:
    answer = await bot_client.get("/bot/raids")
    assert answer.status_code == 200, answer.text
    return {row["number"]: row for row in answer.json()}


async def test_the_bot_gets_what_the_web_shows_and_where_its_message_is(client, bot_client, admin_client, schedule):
    run = await schedule()

    mine = (await _in_discord(bot_client))[run["number"]]

    assert (mine["is_listed"], mine["is_over"], mine["message_id"]) == (True, False, None)
    of_the_bot = ("is_listed", "is_over", "message_id", "channel")
    assert {name: value for name, value in mine.items() if name not in of_the_bot} == await _page(client, run)
    path = f"/bot/raids/{run['number']}/message"
    assert (await bot_client.put(path, json={"message_id": "900000000000009001"})).status_code == 200
    assert (await _in_discord(bot_client))[run["number"]]["message_id"] == "900000000000009001"

    await _cancel(admin_client, run)  # its message has to say it, so the bot still gets it
    told = (await _in_discord(bot_client))[run["number"]]
    assert (told["is_listed"], told["is_over"], told["status"], told["sales"]) == (False, True, "cancelled", "closed")
    assert (await bot_client.put(path, json={"message_id": None})).status_code == 200
    assert run["number"] not in await _in_discord(bot_client)


async def test_the_bot_keeps_a_run_that_can_still_change(bot_client, admin_client, schedule, raid, db_session):  # noqa: F811
    """It is not in the list any more, and an admin can still move it or cancel it: its message has to say that too."""
    past, off = await schedule(), await schedule()
    for run in (past, off):
        await bot_client.put(f"/bot/raids/{run['number']}/message", json={"message_id": str(run["number"])})
    await _its_time_came(db_session, past)
    await admin_client.put(f"/services/{raid['id']}", json={"is_active": False})

    shown = await _in_discord(bot_client)
    assert [(shown[run["number"]]["is_listed"], shown[run["number"]]["is_over"]) for run in (past, off)] == [(False, False)] * 2
    await _cancel(admin_client, past)
    await _cancel(admin_client, off)

    shown = await _in_discord(bot_client)
    assert [(shown[run["number"]]["status"], shown[run["number"]]["is_over"]) for run in (past, off)] == [("cancelled", True)] * 2


async def test_a_run_that_never_had_a_message_and_is_over_is_not_for_the_bot(bot_client, admin_client, schedule):
    run = await schedule()
    await _cancel(admin_client, run)

    assert run["number"] not in await _in_discord(bot_client)


async def test_only_the_bot_reads_and_writes_there(client, schedule):
    run = await schedule()

    assert (await client.get("/bot/raids")).status_code == 401
    assert (await client.put(f"/bot/raids/{run['number']}/message", json={"message_id": "9"})).status_code == 401


async def test_the_message_of_a_run_that_does_not_exist(bot_client):
    assert (await bot_client.put("/bot/raids/999999/message", json={"message_id": "9"})).status_code == 404


async def test_discord_is_told_of_each_change_after_it_is_saved(admin_client, schedule, edit, db_session, monkeypatch):
    told = []

    async def tell(what: str, body: dict, **_) -> None:
        told.append((what, body))

    monkeypatch.setattr(raid_runs, "tell_bot", tell)
    run = await schedule()
    changed = (await edit(run, seats=9)).json()
    moved = (await _move(admin_client, changed, _in(days=9))).json()
    await _move(admin_client, run, _in(days=9))  # refused: it is not the one that is saved
    await _cancel(admin_client, moved)

    assert told == [("raid-update", {"run_number": run["number"]})] * 4
    assert bot_webhook.tell_bot is not tell
