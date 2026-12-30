"""A raid is a service with room for so many players, and what is sold in its runs is its price list.

Covers:
- The list is written in the form of the service: types of seat and items, their text, their price in each region, on and off
- What the catalogue says is the cheapest seat that is on in each region, and nobody writes it by hand
- What was sold is turned off, and not deleted: an order takes from there what it bought
- A service becomes a raid, or stops being one, only when nothing is left half way
- The file of the services carries all of it
"""

from __future__ import annotations

import io
import json
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models.audit import AuditLog
from app.models.marketing import Bundle, BundleItem
from app.models.order import OrderStatus
from app.models.raid import RaidPrice, RaidRun, RaidRunPrice, RaidSeat
from app.models.service import Service, ServiceCategory, ServiceOption
from tests.test_payment_deadline import _new_order, _now

pytestmark = pytest.mark.asyncio(loop_scope="session")

VIP = {
    "kind": "seat", "name": "VIP", "description": "All the loot of your armor", "price_eu": 1_200_000, "price_us": 1_100_000,
    "price_kr": 0, "price_tw": 0, "is_active": True,
}
SHARED = {**VIP, "name": "Shared loot", "description": "The loot is shared", "price_eu": 400_000, "price_us": 0}
TRINKET = {**VIP, "kind": "item", "name": "Voidheart", "description": "The trinket of the last boss", "price_eu": 200_000}
RAID = {
    "name": "The Venomous Abyss Heroic", "category": "RAID", "description": "Eight bosses", "estimated_minutes": 180,
    "raid_max_players": 30, "raid_prices": [VIP, SHARED, TRINKET],
}
REGIONS = ("eu", "us", "kr", "tw")


@pytest.fixture
async def new_raid(admin_client):
    async def make(**changes) -> dict:
        answer = await admin_client.post("/services", json={**RAID, "name": f"Raid {uuid.uuid4().hex[:8]}", **changes})
        assert answer.status_code == 200, answer.text
        return answer.json()
    return make


@pytest.fixture
async def raid(new_raid):
    return await new_raid()


@pytest.fixture
def run_of(db_session, admin_user):
    """A run of a raid, saved as it is. Its routes are in test_raid_runs.py."""
    async def make(raid: dict, *listed: dict, **changes) -> RaidRun:
        now = _now().replace(microsecond=0)
        run = RaidRun(**{
            "service_id": uuid.UUID(raid["id"]), "region": "EU", "start_at": now + timedelta(days=7),
            "cancel_until": now + timedelta(days=6), "sales_close_at": now + timedelta(days=7, hours=-2), "seats": 8, "boosters": 20,
            "leader_extra_bp": 500, "boosters_rate_bp": 6500, "created_by_id": admin_user.id, **changes,
        })
        db_session.add(run)
        await db_session.flush()
        for row in listed or raid["raid_prices"]:
            db_session.add(RaidRunPrice(
                run_id=run.id, raid_price_id=uuid.UUID(row["id"]), kind=row["kind"], name=row["name"],
                description=row["description"], price=row["price_eu"], max_sold=1 if row["kind"] == "item" else None,
            ))
        await db_session.commit()
        await db_session.refresh(run, ["prices"])
        return run
    return make


@pytest.fixture
def buy(db_session, customer_user):
    """A seat of a run, as the purchase of part 3 leaves it."""
    async def make(run: RaidRun, name: str = "VIP", item: str | None = None, **changes):
        by_name = {price.name: price for price in run.prices}
        order = _new_order(changes.pop("customer_id", customer_user.id), run.service_id, raid_run_id=run.id, **{
            "status": OrderStatus.CONFIRMED, "payment_due_at": None, **changes,
            "gold_paid": changes.get("gold_paid", 0 if changes.get("status") == OrderStatus.PENDING else 100_000),
        })
        db_session.add(order)
        await db_session.flush()
        db_session.add(RaidSeat(order_id=order.id, run_price_id=by_name[name].id, item_id=by_name[item].id if item else None))
        await db_session.commit()
        return order
    return make


def _from(service: dict) -> dict[str, int]:
    return {region: service[f"price_{region}"] for region in REGIONS}


def _by_name(service: dict) -> dict[str, dict]:
    return {row["name"]: row for row in service["raid_prices"]}


async def _list(client, raid: dict) -> list[str]:
    return [row["name"] for row in (await client.get(f"/services/{raid['id']}")).json()["raid_prices"]]


# ------------------------------------------------------------------------------------------- the list


async def test_a_raid_is_saved_with_its_price_list(client, raid):
    page = (await client.get(f"/services/{raid['id']}")).json()

    assert page["raid_max_players"] == 30
    assert [{name: row[name] for name in VIP} for row in page["raid_prices"]] == [VIP, SHARED, TRINKET]
    assert _from(page) == {"eu": 400_000, "us": 1_100_000, "kr": 0, "tw": 0}  # an item is not a way in, whatever it costs
    listed = next(row for row in (await client.get("/services")).json() if row["id"] == raid["id"])
    assert (listed["raid_max_players"], _from(listed), len(listed["raid_prices"])) == (30, _from(page), 3)


async def test_the_price_of_the_catalogue_follows_the_list(admin_client, raid):
    vip, shared, trinket = raid["raid_prices"]

    off = (await admin_client.put(f"/services/{raid['id']}", json={
        "price_eu": 5, "raid_prices": [vip, {**shared, "is_active": False}, {**trinket, "price_eu": 1}],
    })).json()
    cheaper = (await admin_client.put(f"/services/{raid['id']}", json={
        "price_us": 5, "raid_prices": [{**vip, "price_kr": 90}, shared, trinket],
    })).json()

    assert _from(off) == {"eu": 1_200_000, "us": 1_100_000, "kr": 0, "tw": 0}
    assert _from(cheaper) == {"eu": 400_000, "us": 1_100_000, "kr": 90, "tw": 0}
    # Nobody writes it by hand
    assert _from((await admin_client.put(f"/services/{raid['id']}", json={"price_eu": 5})).json()) == _from(cheaper)


async def test_what_the_form_sends_is_the_whole_list(admin_client, client, raid, db_session):
    vip, shared, _ = raid["raid_prices"]

    answer = await admin_client.put(f"/services/{raid['id']}", json={"raid_prices": [
        {**shared, "name": "Shared", "price_eu": 450_000}, {**vip}, {**TRINKET, "name": "Another"},
    ]})

    assert answer.status_code == 200, answer.text
    saved = answer.json()["raid_prices"]
    assert [row["name"] for row in saved] == ["Shared", "VIP", "Another"] == await _list(client, raid)
    assert [row["id"] for row in saved[:2]] == [shared["id"], vip["id"]]  # the same ones, so the runs still know them
    written = await db_session.scalar(select(AuditLog).where(
        AuditLog.resource_id == raid["id"], AuditLog.action == "service_updated",
    ))
    assert "raid_prices" in written.details["changes"] and "450000" in json.dumps(written.details)


@pytest.mark.parametrize("is_new_first", [False, True])
async def test_a_new_line_can_take_the_name_that_another_one_leaves(admin_client, raid, run_of, is_new_first, db_session):
    vip, *rest = raid["raid_prices"]
    run = await run_of(raid)
    rows = [{**vip, "name": "VIP Plus"}, {**VIP, "price_eu": 900_000}]

    answer = await admin_client.put(f"/services/{raid['id']}", json={
        "raid_prices": [*(reversed(rows) if is_new_first else rows), *rest],
    })

    assert answer.status_code == 200, answer.text
    saved = _by_name(answer.json())
    assert len(saved) == 4 and saved["VIP"]["id"] != saved["VIP Plus"]["id"] == vip["id"]
    assert (saved["VIP Plus"]["price_eu"], saved["VIP"]["price_eu"]) == (1_200_000, 900_000)
    copies = {copy.name: str(copy.raid_price_id) for copy in await db_session.scalars(
        select(RaidRunPrice).where(RaidRunPrice.run_id == run.id).execution_options(populate_existing=True)
    )}
    assert copies["VIP"] == vip["id"]  # the run still sells what it sold


async def test_the_same_line_is_not_sent_twice(admin_client, client, raid):
    vip, *rest = raid["raid_prices"]

    refused = await admin_client.put(f"/services/{raid['id']}", json={"raid_prices": [vip, {**vip, "name": "VIP Plus"}, *rest]})

    assert refused.status_code == 422 and "“VIP Plus” is in the list twice" in refused.text, refused.text
    assert await _list(client, raid) == ["VIP", "Shared loot", "Voidheart"]


async def test_a_name_that_is_not_sent_keeps_the_list(admin_client, client, raid):
    await admin_client.put(f"/services/{raid['id']}", json={"sort_order": 3})
    await admin_client.put(f"/services/{raid['id']}", json={"is_active": False})

    assert await _list(client, raid) == ["VIP", "Shared loot", "Voidheart"]


@pytest.mark.parametrize("change, says", [
    ({"raid_max_players": 2}, "greater than or equal to 3"),
    ({"raid_max_players": 41}, "less than or equal to 40"),
    ({"raid_prices": [VIP, {**SHARED, "name": "vip "}]}, "“vip” is in the list twice"),
    ({"raid_prices": [{**VIP, "name": " "}]}, "It needs a name"),
    ({"raid_prices": [{**VIP, "price_eu": -1}]}, "greater than or equal to 0"),
    ({"raid_prices": [{**VIP, "kind": "mount"}]}, "'seat' or 'item'"),
    ({"default_boosters_required": 5}, "A raid has its boosters in each run"),
    ({"options": [{"name": "Runs", "option_type": "number"}]}, "A raid has no options"),
    ({"raid_max_players": None}, "Only a raid has a price list"),
])
async def test_what_a_raid_cannot_be(admin_client, raid, change, says):
    created = await admin_client.post("/services", json={**RAID, **change})

    assert created.status_code == 422 and says in created.text, created.text
    if "options" not in change and change != {"raid_max_players": None}:
        edited = await admin_client.put(f"/services/{raid['id']}", json=change)
        assert edited.status_code == 422 and says in edited.text, edited.text


async def test_an_option_cannot_be_added_later(admin_client, raid):
    refused = await admin_client.post(f"/services/{raid['id']}/options", json={"name": "Runs", "option_type": "number"})

    assert (refused.status_code, "A raid has no options" in refused.text) == (422, True)


async def test_the_list_needs_the_permission_of_the_catalogue(advertiser_client, raid):
    assert (await advertiser_client.put(f"/services/{raid['id']}", json={"raid_prices": []})).status_code == 403


# -------------------------------------------------------------------------------- what was sold stays


@pytest.mark.parametrize("sold", ["VIP", "Voidheart"])
async def test_what_was_sold_is_turned_off_and_not_deleted(admin_client, client, raid, run_of, buy, sold):
    run = await run_of(raid)
    # Cancelled and given back: its order still says what it was
    await buy(run, item="Voidheart", status=OrderStatus.CANCELLED)
    rest = [row for row in raid["raid_prices"] if row["name"] != sold]

    refused = await admin_client.put(f"/services/{raid['id']}", json={"name": "Another name", "raid_prices": rest})

    assert refused.status_code == 409
    assert refused.json()["detail"] == f"“{sold}” was sold, and its orders say what they bought. Turn it off instead"
    page = (await client.get(f"/services/{raid['id']}")).json()
    assert (page["name"], len(page["raid_prices"])) == (raid["name"], 3)  # nothing of what was sent
    off = await admin_client.put(f"/services/{raid['id']}", json={
        "raid_prices": [*rest, {**_by_name(raid)[sold], "is_active": False}],
    })
    assert off.status_code == 200 and not _by_name(off.json())[sold]["is_active"]


async def test_what_nobody_bought_is_deleted_and_its_run_keeps_its_copy(admin_client, raid, run_of, buy, db_session):
    run = await run_of(raid)
    await buy(run, "VIP")
    rest = [row for row in raid["raid_prices"] if row["name"] != "Shared loot"]

    answer = await admin_client.put(f"/services/{raid['id']}", json={"raid_prices": rest})

    assert answer.status_code == 200, answer.text
    assert await db_session.get(RaidPrice, uuid.UUID(_by_name(raid)["Shared loot"]["id"]), populate_existing=True) is None
    copies = (await db_session.scalars(
        select(RaidRunPrice).where(RaidRunPrice.run_id == run.id).execution_options(populate_existing=True)
    )).all()
    assert {copy.name: copy.raid_price_id is None for copy in copies} == {"VIP": False, "Shared loot": True, "Voidheart": False}


async def test_a_raid_with_runs_is_disabled_and_not_deleted(admin_client, raid, run_of):
    run = await run_of(raid)

    check = (await admin_client.get(f"/services/{raid['id']}/delete-check")).json()
    refused = await admin_client.delete(f"/services/{raid['id']}")

    assert check["refusal"] == refused.json()["detail"] == f"This raid has runs (RUN-{run.number}). Disable the service instead"
    assert refused.status_code == 409


async def test_a_raid_without_runs_is_deleted_with_its_list(admin_client, raid, db_session):
    assert (await admin_client.delete(f"/services/{raid['id']}")).status_code == 200

    assert not (await db_session.scalars(select(RaidPrice).where(RaidPrice.service_id == uuid.UUID(raid["id"])))).all()


# ------------------------------------------------------------------------- becoming a raid, and stopping


async def _service(db_session, **changes) -> Service:
    service = Service(**{
        "id": uuid.uuid4(), "name": f"Old raid {uuid.uuid4().hex[:6]}", "category": ServiceCategory.RAID, "description": "Eight bosses",
        "price_eu": 100_000, "is_active": True, "options": [], **changes,
    })
    db_session.add(service)
    await db_session.commit()
    return service


async def test_a_service_becomes_a_raid_and_stops_being_one(admin_client, db_session):
    service = await _service(db_session)

    raid = (await admin_client.put(f"/services/{service.id}", json={"raid_max_players": 30, "raid_prices": [VIP]})).json()
    again = (await admin_client.put(f"/services/{service.id}", json={"raid_max_players": None, "price_eu": 70_000})).json()

    assert (raid["raid_max_players"], raid["price_eu"]) == (30, 1_200_000)
    assert (again["raid_max_players"], again["raid_prices"], again["price_eu"]) == (None, [], 70_000)


async def test_a_raid_that_sells_nothing_yet_has_no_price(admin_client, db_session):
    """Not the one that it had as a service: nobody could buy it."""
    service = await _service(db_session)

    raid = (await admin_client.put(f"/services/{service.id}", json={"raid_max_players": 30})).json()

    assert (raid["raid_max_players"], raid["raid_prices"], _from(raid)) == (30, [], dict.fromkeys(REGIONS, 0))


async def test_a_service_of_a_bundle_does_not_become_a_raid(admin_client, db_session):
    """The bundle would sell it without a run."""
    service = await _service(db_session)
    db_session.add(Bundle(
        name="Weekend", description="Two", discount_type="percentage", discount_value=10, price_eu=1, is_active=True,
        items=[BundleItem(service_id=service.id, quantity=1)],
    ))
    await db_session.commit()

    refused = await admin_client.put(f"/services/{service.id}", json={"raid_max_players": 30, "raid_prices": [VIP]})

    assert (refused.status_code, refused.json()["detail"]) == (
        409, "These bundles include this service: Weekend. A raid is only sold in its runs, so take it out of them first",
    )


async def test_a_raid_with_runs_stays_one_and_keeps_room_for_them(admin_client, raid, run_of):
    run = await run_of(raid)

    stops = await admin_client.put(f"/services/{raid['id']}", json={"raid_max_players": None})
    smaller = await admin_client.put(f"/services/{raid['id']}", json={"raid_max_players": 27})
    enough = await admin_client.put(f"/services/{raid['id']}", json={"raid_max_players": 28})

    assert (stops.status_code, stops.json()["detail"]) == (409, f"This raid has runs (RUN-{run.number}), so it stays a raid")
    assert (smaller.status_code, smaller.json()["detail"]) == (
        409, f"RUN-{run.number} has 28 people, with its seats and its boosters: they would not fit in 27",
    )
    assert enough.status_code == 200


async def test_a_run_that_ended_takes_no_room(admin_client, raid, run_of):
    await run_of(raid, status="cancelled")

    assert (await admin_client.put(f"/services/{raid['id']}", json={"raid_max_players": 10})).status_code == 200


# ----------------------------------------------------------------------------- the file of the services


async def _import(admin_client, services: list[dict], update: bool = False) -> dict:
    file = {"file": ("s.json", io.BytesIO(json.dumps({"services": services}).encode()), "application/json")}
    answer = await admin_client.post(f"/services/import/json?update_existing={update}", files=file)
    assert answer.status_code == 200, answer.text
    return answer.json()


async def _exported(admin_client, name: str) -> dict:
    listed = (await admin_client.get("/services/export/json")).json()["services"]
    return next(row for row in listed if row["name"] == name)


async def test_a_raid_goes_to_another_installation_as_a_raid(admin_client, raid, client):
    """Without its price list it would be there a service that anybody can order."""
    row = await _exported(admin_client, raid["name"])
    assert (row["raid_max_players"], [price["name"] for price in row["raid_prices"]]) == (30, ["VIP", "Shared loot", "Voidheart"])

    done = await _import(admin_client, [{**row, "name": "Imported raid"}])

    assert (done["created"], done["errors"]) == (1, [])
    there = next(one for one in (await client.get("/services")).json() if one["name"] == "Imported raid")
    assert (there["raid_max_players"], _from(there)) == (30, _from(raid))
    assert [{name: price[name] for name in VIP} for price in there["raid_prices"]] == [VIP, SHARED, TRINKET]


async def test_the_file_changes_a_raid_that_is_there(admin_client, raid, run_of, buy, client):
    await buy(await run_of(raid), "VIP")
    row = await _exported(admin_client, raid["name"])

    cheaper = await _import(admin_client, [{**row, "raid_prices": [{**VIP, "price_eu": 900_000}]}], update=True)
    without_vip = await _import(admin_client, [{**row, "raid_prices": [SHARED]}], update=True)
    silent = await _import(admin_client, [{"name": raid["name"], "sort_order": 4}], update=True)

    assert (cheaper["updated"], without_vip["updated"], silent["updated"]) == (1, 0, 1), (cheaper, without_vip, silent)
    assert "“VIP” was sold" in without_vip["errors"][0]["error"]
    page = (await client.get(f"/services/{raid['id']}")).json()
    assert [(price["id"], price["price_eu"]) for price in page["raid_prices"]] == [(_by_name(raid)["VIP"]["id"], 900_000)]
    assert (page["price_eu"], page["sort_order"]) == (900_000, 4)


@pytest.mark.parametrize("players, says", [
    (None, "This raid has runs (RUN-{run.number}), so it stays a raid"),
    (27, "RUN-{run.number} has 28 people, with its seats and its boosters: they would not fit in 27"),
])
async def test_the_file_leaves_room_for_the_runs_of_a_raid(admin_client, raid, run_of, client, players, says):
    """As the form does."""
    run = await run_of(raid)
    row = {"name": raid["name"], "sort_order": 4, "raid_max_players": players, **({} if players else {"raid_prices": None})}

    done = await _import(admin_client, [row], update=True)

    assert (done["updated"], [error["error"] for error in done["errors"]]) == (0, [says.format(run=run)])
    page = (await client.get(f"/services/{raid['id']}")).json()
    assert (page["raid_max_players"], page["sort_order"], len(page["raid_prices"])) == (30, 0, 3)


async def test_the_file_does_not_make_a_raid_of_a_service_with_options(admin_client, db_session, client):
    service = await _service(db_session, options=[ServiceOption(name="Runs", option_type="number", sort_order=0)])

    done = await _import(admin_client, [{"name": service.name, "raid_max_players": 30, "raid_prices": [VIP]}], update=True)

    assert (done["updated"], len(done["errors"])) == (0, 1) and "A raid has no options" in done["errors"][0]["error"], done
    page = (await client.get(f"/services/{service.id}")).json()
    assert (page["raid_max_players"], page["price_eu"], len(page["options"])) == (None, 100_000, 1)


async def test_the_template_has_a_raid(admin_client):
    template = (await admin_client.get("/services/import/template")).json()

    done = await _import(admin_client, template["services"])

    assert (done["created"], done["errors"]) == (len(template["services"]), [])
    assert any(row.get("raid_max_players") for row in template["services"]) and "raid_prices" in template["_documentation"]
