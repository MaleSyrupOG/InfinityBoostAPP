"""An id of something that does not exist is refused with a reason, in every route that takes one.

The database is who knows it for most of them. Its error becomes an answer in one place (errors.py), without its text. The
routes come from the API itself: a new one that takes an id in its body has to be here.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import IntegrityError

from app.config import get_settings
from app.main import app
from app.models.marketing import Bundle, BundleItem
from app.models.operations import Dispute, DisputeCategory, ServiceCapacity
from app.models.order import OrderStatus
from app.models.partner import ApiPartner
from app.models.raid import RaidSignup
from app.models.service import Service, ServiceCategory
from app.models.user import User
from tests.test_friend_reward import bought  # noqa: F401  fixture
from tests.test_raid_prices import new_raid, raid, run_of  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

MISSING = str(uuid.uuid4())
CHARACTER = {"character_name": "Thrall", "character_realm": "Draenor", "region": "eu", "faction": "horde"}
BUNDLE = {
    "name": "Pack", "description": "Two", "discount_type": "percentage", "discount_value": 10,
    "service_items": [{"service_id": "{service}", "quantity": 1}],
}
SERVICE = {"name": "A key", "category": "MYTHIC_PLUS", "description": "In time", "price_eu": 5, "price_us": 5}
SEAT = {"kind": "seat", "name": "VIP", "price_eu": 5}
A_RAID = {"raid_max_players": 30, "raid_prices": [SEAT]}
RUN = {
    "service_id": "{raid}", "region": "eu", "start_at": "2099-01-02T20:00:00", "seats": 8, "boosters": 20,
    "sells": [{"raid_price_id": "{seat}", "price": 5}], "leader": {"user_id": "{admin}", "character_class": "mage", "spec": "fire"},
}
PAYOUT = {"amount": 5}
AD_PAYOUT = {**PAYOUT, "advertiser_id": "{seller}"}

# What each route needs besides the ids. {order}, {team}... are things that exist.
BODIES = {
    "POST /services": {**SERVICE, **A_RAID},
    "PUT /services/{raid}": A_RAID,
    "POST /admin/raids": RUN,
    "PUT /admin/raids/{run}": {**RUN, "version": 1},
    **{f"POST /{side}/raids/{{run}}/{what}": {} for side in ("booster", "bot") for what in ("boosters/{seller}/accept", "leader")},
    **{f"POST {side}/raids/{{run}}/seat": {
        "price_id": "{line}", "character_name": "Thrall", "character_realm": "Draenor", "character_class": "shaman", "faction": "horde",
        "expected_price": 1_200_000, "expected_to_pay": 1_200_000,
    } for side in ("", "/bot")},
    **{f"POST {side}/raids/{{run}}/seat/price": {"price_id": "{line}"} for side in ("", "/bot")},
    # A run of another day has not started: its night refuses them before it looks at any of them, and test_raid_night.py asks for each one
    **{f"POST /{side}/raids/{{run}}/{what}": body for side in ("booster", "bot") for what, body in (
        ("start", {}), ("closing", {"returns": [{"gold": 5}]}), ("close", {"version": 1, "returns": [{"gold": 5}]}),
    )},
    **{f"PUT /{side}/raids/{{run}}/report": {
        "version": 1, "bosses_killed": 8, "bosses_total": 8, "finished": [], "seats": [{"seat_id": "{order}", "came": True}],
    } for side in ("booster", "bot")},
    "POST /orders/": CHARACTER,
    "PATCH /orders/{order}": {},
    "POST /orders/{team}/team/invite": {"role": "healer"},
    "POST /orders/{team}/team/leader": {},
    "POST /admin/orders": {**CHARACTER, "service_id": "{service}", "customer_discord_id": "900000000000100001", "total_gold": 5},
    "POST /admin/orders/{played}/reassign": {"reason": "Shift", "version": 1},
    "POST /customer/reviews": {"rating": 5},
    "POST /transactions": {"gold_amount": 5, "character_received": "Bank", "realm_received": "Draenor"},
    "POST /customer/favorites": {**CHARACTER, "name": "Mine"},
    "POST /marketing/bundles": BUNDLE,
    "PUT /marketing/bundles/{bundle}": BUNDLE,
    "POST /operations/disputes": {"category": "timing", "subject": "Late", "description": "It never started"},
    "PATCH /operations/disputes/{dispute}/status": {"status": "under_review"},
    "POST /operations/sla/config": {},
    "POST /booster-payments/initiate": PAYOUT,
    "POST /booster-payments/initiate-bulk": {"items": [PAYOUT]},
    "POST /booster-payments/bot/open": {"items": [PAYOUT], "open_already": []},
    "POST /advertiser-payments/initiate": AD_PAYOUT,
    "POST /advertiser-payments/initiate-bulk": {"items": [AD_PAYOUT]},
    "POST /advertiser-payments/paid-back": PAYOUT,
    "POST /admin/gold-receivers": {**CHARACTER, "character_name": "Bank"},
    "POST /advertiser/orders": {**CHARACTER, "customer_discord_id": "900000000000100001", "total_gold": 5},
    "POST /partner/orders": {**CHARACTER, "service_id": "{service}", "customer_discord_id": "900000000000100001"},
}
# These name nothing that has to exist: the page gives a new order its id, and nobody reads the others.
NO_REFERENCE = {
    ("POST /orders/", "order_id"), ("POST /admin/orders", "order_id"), ("POST /advertiser/orders", "order_id"),
    ("POST /partner/orders", "order_id"), ("POST /raids/{run}/seat", "order_id"), ("POST /bot/raids/{run}/seat", "order_id"),
    ("POST /admin/orders", "bundle_id"), ("PATCH /orders/{order}", "advertiser_id"), ("POST /services", "id"),
    ("POST /booster-payments/bot/open", "open_already"),  # one that is not open any more is not in the list
}
# Where a body has an id that is not at its beginning: in the first one of a list, or in something of it.
INSIDE = {"id": ("raid_prices", "sells"), "raid_price_id": ("sells",), "user_id": ("leader",), "seat_id": ("seats", "returns")}
IN_THE_PATH = {
    "PUT /operations/capacity/service/{missing}": {"max_daily_orders": 5},
    "PUT /operations/capacity/booster/{missing}": {"max_concurrent_orders": 5},
}


def _ids_of(schema: dict, name: str = "", inside: tuple = ()) -> set[str]:
    """The fields of a body that are an id, also the ones of what is inside it."""
    if "$ref" in schema:
        model = schema["$ref"].rpartition("/")[2]
        return set() if model in inside else _ids_of(app.openapi()["components"]["schemas"][model], name, (*inside, model))
    found = {name} if schema.get("format") == "uuid" else set()
    for part in (*schema.get("anyOf", ()), *schema.get("allOf", ()), *([schema["items"]] if "items" in schema else ())):
        found |= _ids_of(part, name, inside)
    for field, value in schema.get("properties", {}).items():
        found |= _ids_of(value, field, inside)
    return found


def _with_ids() -> set[tuple[str, str]]:
    return {
        (f"{method.upper()} {path}", field)
        for path, methods in app.openapi()["paths"].items() for method, route in methods.items() if "requestBody" in route
        for content in route["requestBody"]["content"].values() for field in _ids_of(content["schema"])
    }


def _shape(route: str) -> str:
    return re.sub(r"\{\w+\}", "{}", route)


FIELDS = sorted((route, field) for route in BODIES for asked, field in _with_ids() if _shape(asked) == _shape(route))


def test_every_route_that_takes_an_id_in_its_body_is_here():
    assert {_shape(route) for route, _ in _with_ids()} == {_shape(route) for route in BODIES}


@pytest.fixture
async def things(db_session, bought, customer_user, admin_user, advertiser_user, test_service, raid, run_of):  # noqa: F811
    """One of each thing that the paths name, and a partner."""
    order = await bought(customer_user, status=OrderStatus.CONFIRMED, booster_id=None)
    played, team = await bought(customer_user), await bought(customer_user, required_boosters=5)
    bundle = Bundle(
        name="Pack", description="Two", discount_type="percentage", discount_value=10, price_eu=5, is_active=True, times_purchased=0,
        items=[BundleItem(service_id=test_service.id, quantity=1)],
    )
    dispute = Dispute(
        order_id=played.id, customer_id=customer_user.id, category=DisputeCategory.TIMING, subject="Late", description="Never started",
    )
    db_session.add_all([bundle, dispute, ApiPartner(
        name="Guild", api_key_hash=hashlib.sha256(b"missing-ids").hexdigest(), permissions=["orders:create"],
    )])
    run = await run_of(raid)
    db_session.add(RaidSignup(run_id=run.id, booster_id=advertiser_user.id, character_class="mage", spec="fire", status="applied"))
    await db_session.commit()
    return {
        "order": order, "played": played, "team": team, "bundle": bundle, "dispute": dispute, "service": test_service,
        "seller": advertiser_user, "admin": admin_user, "raid": SimpleNamespace(id=raid["id"]),
        "seat": SimpleNamespace(id=raid["raid_prices"][0]["id"]), "run": SimpleNamespace(id=run.number),
        "line": next(line for line in run.prices if line.name == "VIP"),
    }


def _filled(value, things: dict):
    if isinstance(value, dict):
        return {name: _filled(inside, things) for name, inside in value.items()}
    if isinstance(value, list):
        return [_filled(inside, things) for inside in value]
    return re.sub(r"\{(\w+)\}", lambda name: str(things[name[1]].id), value) if isinstance(value, str) else value


def _with(body, field: str):
    """The same body, with an id of nothing where the route takes it."""
    for inside in INSIDE.get(field, ()):
        if inside in body:
            one = body[inside][0] if isinstance(body[inside], list) else body[inside]
            # A line of a run is named by one of its two ids
            changed = {**({name: value for name, value in one.items() if name != "raid_price_id"} if field == "id" else one), field: MISSING}
            return {**body, inside: [changed] if isinstance(body[inside], list) else changed}
    if field == "open_already":
        return {**body, "items": [], field: [MISSING]}
    if "items" in body or "service_items" in body and field == "service_id":
        inside = "items" if "items" in body else "service_items"
        return {**body, inside: [_with(body[inside][0], field)]}
    return {**body, field: [MISSING] if field in ("order_ids", "absent", "finished") else MISSING}


def _is_refused(answer) -> None:
    assert answer.status_code in (400, 404, 409, 422), answer.text
    assert "fields" not in answer.json().get("error", {}), answer.text  # what was wrong is the id, and not the test
    _says_nothing_of_the_database(answer)


def _says_nothing_of_the_database(answer) -> None:
    assert not re.search(r"foreign|constraint|violat|\bkey \(|asyncpg|_fkey|INSERT|Internal server error|" + MISSING, answer.text, re.I), answer.text


@pytest.mark.parametrize("route, field", FIELDS, ids=[" ".join(one) for one in FIELDS])
async def test_an_id_of_nothing_is_refused_with_its_reason(route, field, things, admin_client, customer_client, db_session):
    method, path = _filled(route, things).split(" ")
    send = customer_client if route in ("POST /orders/", "POST /customer/reviews", "POST /customer/favorites") else admin_client

    answer = await send.request(
        method, path, json=_filled(_with(BODIES[route], field), things),
        **({"headers": {"X-Bot-Key": get_settings().bot_api_key}, "params": dict.fromkeys(("admin_discord_id", "discord_id"), things["admin"].discord_id)}
           if "/bot/" in route else {"headers": {"X-Partner-Key": "missing-ids"}}),
    )

    if (route, field) in NO_REFERENCE:
        assert answer.status_code < 400, answer.text
    elif route.endswith("bot/open"):
        assert "not found" in answer.json()["left_out"][0]["why"], answer.text
    elif route.endswith("initiate-bulk"):
        assert [one["success"] for one in answer.json()["results"]] == [False], answer.text
        assert "not found" in answer.json()["results"][0]["error"]
    else:
        _is_refused(answer)
    await db_session.rollback()


@pytest.mark.parametrize("route", IN_THE_PATH)
async def test_so_is_one_in_the_path(route, admin_client, db_session):
    method, path = route.replace("{missing}", MISSING).split(" ")

    answer = await admin_client.request(method, path, json=IN_THE_PATH[route])

    _is_refused(answer)
    await db_session.rollback()


@pytest.mark.parametrize("path, params, body", [
    ("/admin/orders/{order}/assign", {"booster_id": MISSING}, None),
    ("/operations/shifts", {"booster_id": MISSING}, {"start_time": "2027-01-01T10:00:00", "end_time": "2027-01-01T12:00:00"}),
], ids=["assign", "a shift"])
async def test_so_is_one_in_the_address(path, params, body, things, admin_client, db_session):
    answer = await admin_client.post(_filled(path, things), params=params, json=body)

    _is_refused(answer)
    await db_session.rollback()


async def test_it_says_which_one(admin_client, db_session):
    refused = await admin_client.post("/operations/sla/config", json={"service_id": MISSING})

    assert (refused.status_code, refused.json()["detail"], refused.json()["error"]["type"]) == (404, "Service not found", "not_found")
    await db_session.rollback()


async def test_what_something_else_needs_is_not_deleted_and_it_says_so(admin_client, db_session, customer_user, monkeypatch):
    """What points at an account is read from the models. The database is the last one that knows it, whatever they say."""
    from app.services import accounts

    monkeypatch.setattr(accounts, "ONLY_THEIRS", tuple(name for name in accounts.ONLY_THEIRS if name != "booster_capacities.booster_id"))
    monkeypatch.setattr(accounts, "_pointing", lambda: [accounts._column("orders.customer_id"), accounts._column("audit_logs.user_id")])
    db_session.add(service := Service(
        id=uuid.uuid4(), name="Kept", category=ServiceCategory.RAID, description="One", price_eu=5, price_us=5,
    ))
    await db_session.flush()
    guest = User(id=uuid.uuid4(), discord_id="900000000000000772", discord_username="Guest", roles=["customer"])
    db_session.add(guest)
    await db_session.commit()
    from app.models.operations import BoosterCapacity
    db_session.add(BoosterCapacity(booster_id=guest.id))
    await db_session.commit()
    db_session.expunge_all()

    refused = await admin_client.delete(f"/admin/users/{guest.id}")

    assert (refused.status_code, refused.json()["detail"]) == (409, "It cannot be deleted: something else still uses it (booster capacities)")
    await db_session.rollback()


async def test_any_other_rule_of_the_database_is_still_an_error(admin_client, db_session, test_service, monkeypatch):
    """Only what does not exist is an answer. The rest is a fault of ours, and the log has it."""
    from app.services.operations_service import operations_service

    async def twice(db, service_id, **_):
        db.add_all([ServiceCapacity(service_id=service_id), ServiceCapacity(service_id=service_id)])
        await db.flush()

    monkeypatch.setattr(operations_service, "set_service_capacity", twice)
    with pytest.raises(IntegrityError):
        await admin_client.put(f"/operations/capacity/service/{test_service.id}", json={})
    await db_session.rollback()
