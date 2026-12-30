"""The service decides how many boosters an order needs and which roles they play.

Covers:
- Every route that creates an order gives it the team of its service, and a new route cannot forget it
- One rule for the number and the roles, in the API, the import and the database
- The import says which services are wrong, its template can be imported, and an export keeps the team
- An admin corrects the team of an order that nobody leads yet
"""

from __future__ import annotations

import ast
import asyncio
import hashlib
import json
import re
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import event, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

import app
from app.models.audit import AuditAction, AuditLog
from app.models.customer_experience import OrderFavorite
from app.models.game import Game
from app.models.marketing import Bundle, BundleItem
from app.models.order import (
    AssemblyStatus, BoosterRole, Order, OrderBooster, OrderBoosterStatus, OrderStatus,
)
from app.models.partner import ApiPartner
from app.models.service import MAX_BOOSTERS, Service, ServiceCategory
from app.routers import customer_experience
from app.routers.admin.orders import set_order_team
from app.routers.orders._helpers import _fetch_queue_orders
from app.schemas.team import OrderTeam
from app.services import recommendation_service
from app.services.assembly_service import assembly_service
from app.services.order_service import Team, team_for
from app.websocket import manager
from tests.test_new_order_notice import ROUTES
from tests.test_payment_deadline import (  # noqa: F401  `clients` is a fixture
    CHARACTER, MIGRATIONS, _custom_from_web, _from_advertiser, _from_favorite, _new_order, _now, clients,
)
from tests.test_roll_expiry import _saved
from tests.test_websocket_manager import FakeSocket

pytestmark = pytest.mark.asyncio(loop_scope="session")

ROLES = {"tank": 1, "healer": 1, "mdps": 1, "rdps": 1}
FIVE = {"tank": 1, "healer": 1, "mdps": 2, "rdps": 1}


@pytest.fixture
def add_service(db_session):
    async def add(**values) -> Service:
        service = Service(**{
            "id": uuid.uuid4(), "name": f"Team run {uuid.uuid4().hex[:6]}", "category": ServiceCategory.RAID,
            "description": "A run", "price_eu": 100000, "price_us": 90000, "is_active": True, **values,
        })
        db_session.add(service)
        await db_session.commit()
        return service
    return add


@pytest.fixture
def make_order(db_session, customer_user, test_service):
    async def make(*, service_id=test_service.id, **values) -> Order:
        order = _new_order(customer_user.id, service_id, **values)
        db_session.add(order)
        await db_session.commit()
        return order
    return make


async def _order(db_session, response) -> Order:
    assert response.status_code in (200, 201), response.text
    return await db_session.scalar(
        select(Order).where(Order.order_number == response.json()["order_number"])
        .execution_options(populate_existing=True)
    )


def _team(order: Order) -> tuple:
    return order.required_boosters, order.role_template_override


# ------------------------------------------------------------------- every way to create an order

with_a_service = pytest.mark.parametrize(
    "create", [route for route in ROUTES if route is not _custom_from_web], ids=lambda create: create.__name__
)


@with_a_service
@pytest.mark.parametrize("service, team", [
    ({"default_boosters_required": 4, "role_template": ROLES}, (4, ROLES)),
    ({"default_boosters_required": 3}, (3, None)),  # any combination
    ({"role_template": {"tank": 1}}, (1, None)),  # one booster plays what they want
], ids=["with roles", "without roles", "one booster"])
async def test_every_route_gives_the_team_of_its_service(
    create, service, team, clients, db_session, customer_user, add_service  # noqa: F811
):
    order = await _order(db_session, await create(clients, db_session, customer_user, await add_service(**service)))

    assert _team(order) == team
    # The hour to build the team starts when there is somebody to build it.
    assert order.assembly_status is None and order.assembly_timeout_at is None


async def test_an_order_without_a_service_is_for_one(clients, db_session, customer_user, test_service):  # noqa: F811
    order = await _order(db_session, await _custom_from_web(clients, db_session, customer_user, test_service))

    assert _team(order) == (1, None)


async def test_a_new_route_cannot_forget_the_team():
    creators = {}
    root = Path(app.__file__).parent
    for path in root.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                calls = {
                    call.func.id for call in ast.walk(node)
                    if isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                }
                if "Order" in calls:
                    creators[path.relative_to(root).as_posix(), node.name] = "team_for" in calls

    assert creators.pop(("services/raid_seats.py", "buy_seat")) is False  # the boosters of a seat are the ones of its run
    assert len(creators) == 7 and all(creators.values()), creators


async def test_a_favourite_opens_its_payment_ticket_and_keeps_its_game(
    clients, db_session, customer_user, add_service, monkeypatch  # noqa: F811
):
    """As in the order window. Without the notice nobody tells the customer where to pay."""
    told = []

    async def created(_db, order, service_name):
        told.append((order.order_number, service_name))

    monkeypatch.setattr(customer_experience, "open_payment_ticket", created)
    game = Game(name="Another game", slug="another-game")
    service = await add_service(game=game)

    order = await _order(db_session, await _from_favorite(clients, db_session, customer_user, service))

    assert order.game_id == game.id
    assert told == [(order.order_number, service.name)]


# ----------------------------------------------------------------------- an order made by an admin


async def _make(clients, service, **values):  # noqa: F811
    return await clients.admin.post("/admin/orders", json={
        **CHARACTER, "customer_discord_id": "900000000000000555", "service_id": str(service.id),
        "total_gold": 100000, **values,
    })


@pytest.mark.parametrize("sent, team", [
    ({}, (4, ROLES)),
    ({"required_boosters": None, "role_template_override": None}, (4, ROLES)),
    ({"required_boosters": 5, "role_template_override": FIVE}, (5, FIVE)),
    ({"required_boosters": 4}, (4, None)),
    ({"required_boosters": 1}, (1, None)),
], ids=["nothing", "nulls", "another team", "without roles", "one booster"])
async def test_an_admin_keeps_the_team_of_the_service_or_writes_another(clients, db_session, add_service, sent, team):  # noqa: F811
    service = await add_service(default_boosters_required=4, role_template=ROLES)

    response = await _make(clients, service, **sent)

    order = await _order(db_session, response)
    assert _team(order) == team
    assert response.json()["payout_per_booster"] == 65000 // team[0]
    saved = await db_session.scalar(select(AuditLog.details).where(AuditLog.resource_id == order.order_number))
    assert saved["required_boosters"] == team[0]


async def test_roles_need_their_number(clients, add_service):  # noqa: F811
    refused = await _make(clients, await add_service(), role_template_override=ROLES)

    assert refused.status_code == 422 and "how many boosters" in refused.text


async def test_the_clock_starts_with_the_leader(clients, booster_client, db_session, add_service):  # noqa: F811
    """An order made by an admin can wait for its roll for hours. A warning of before must not hide the real one."""
    service = await add_service(default_boosters_required=4, role_template=ROLES)
    order = await _order(db_session, await _make(clients, service))
    order.timeout_notified_at = _now() - timedelta(hours=2)
    await db_session.commit()

    assert (await clients.admin.post(f"/orders/{order.id}/start-roll", json={})).status_code == 200
    await db_session.refresh(order)
    assert order.assembly_timeout_at is None
    assert (await booster_client.post(f"/orders/{order.id}/roll", json={"role": "tank"})).status_code == 200
    assert (await clients.admin.post(f"/orders/{order.id}/end-roll")).status_code == 200

    await db_session.refresh(order)
    assert order.assembly_status == AssemblyStatus.ASSEMBLING and order.timeout_notified_at is None
    assert timedelta(minutes=59) < order.assembly_timeout_at - _now() <= timedelta(minutes=60)


# ------------------------------------------------------------------------------- one rule for all


BAD_TEAMS = [
    (0, None), (41, None), (-1, None),
    (4, {"tank": 1, "healer": 1}),  # nobody could take the other two places
    (4, {"tank": 1, "healer": 1, "mdps": 2, "rdps": 1}),
    (4, {"tank": 1, "healer": 1, "dps": 2}),
    (4, {"lead": 1, "tank": 1, "healer": 1, "mdps": 1}),
    (4, {"tank": 1, "healer": 1, "mdps": 2.0}),
    (4, {"tank": 1, "healer": 1, "mdps": "2"}),
    (4, {"tank": True, "healer": 1, "mdps": 2}),
    (4, {"tank": 0, "healer": 2, "mdps": 2}),
    (4, {"tank": -1, "healer": 1, "mdps": 4}),
    (4, {}),
    (1, {"tank": 1}),  # one booster plays what they want
    ("4", ROLES), (4.0, ROLES), (True, None),
]
GOOD_TEAMS = [(4, ROLES), (4, None), (1, None), (40, None), (40, {"tank": 2, "healer": 8, "mdps": 15, "rdps": 15})]


def _payload(boosters=1, roles=None, **values) -> dict:
    return {
        "name": f"Saved {uuid.uuid4().hex[:6]}", "category": "RAID", "description": "A run",
        "price_eu": 1000, "price_us": 1000, "default_boosters_required": boosters, "role_template": roles, **values,
    }


@pytest.mark.parametrize("boosters, roles", BAD_TEAMS, ids=str)
async def test_a_team_that_cannot_be_filled_is_refused(clients, db_session, add_service, boosters, roles):  # noqa: F811
    service = await add_service(default_boosters_required=4, role_template=ROLES)
    team = {"default_boosters_required": boosters, "role_template": roles}
    services, orders = await _count(db_session, Service), await _count(db_session, Order)

    answers = [
        await clients.admin.post("/services", json=_payload(boosters, roles)),
        await clients.admin.put(f"/services/{service.id}", json=team),
        await _make(clients, service, required_boosters=boosters, role_template_override=roles),
    ]
    imported = await _import(clients.admin, _payload(boosters, roles))

    assert [answer.status_code for answer in answers] == [422] * 3
    assert (imported["created"], len(imported["errors"])) == (0, 1)
    assert (await _count(db_session, Service), await _count(db_session, Order)) == (services, orders)
    await db_session.refresh(service)
    assert (service.default_boosters_required, service.role_template) == (4, ROLES)


@pytest.mark.parametrize("boosters, roles", GOOD_TEAMS, ids=str)
async def test_a_team_is_saved_as_it_is_written(clients, db_session, add_service, boosters, roles):  # noqa: F811
    service = await add_service()
    team = {"default_boosters_required": boosters, "role_template": roles}

    created = await clients.admin.post("/services", json=_payload(boosters, roles, invitation_timeout_minutes=45))
    edited = await clients.admin.put(f"/services/{service.id}", json=team)
    ordered = await _make(clients, service, required_boosters=boosters, role_template_override=roles)
    row = _payload(boosters, roles, invitation_timeout_minutes=45)
    imported = await _import(clients.admin, row)

    for answer in (created, edited):
        assert answer.status_code == 200, answer.text
        assert {field: answer.json()[field] for field in team} == team
    assert created.json()["invitation_timeout_minutes"] == 45
    assert _team(await _order(db_session, ordered)) == (boosters, roles)
    assert (imported["created"], imported["errors"]) == (1, [])
    saved = await db_session.scalar(select(Service).where(Service.name == row["name"]))
    assert (saved.default_boosters_required, saved.role_template, saved.invitation_timeout_minutes) == (
        boosters, roles, 45,
    )


@pytest.mark.parametrize("change, team", [
    ({"default_boosters_required": 5}, None),  # its roles are for 4
    ({"role_template": FIVE}, None),
    ({"default_boosters_required": 1}, None),
    ({"default_boosters_required": 1, "role_template": {"tank": 1}}, None),
    ({"default_boosters_required": None}, None),
    ({"default_boosters_required": 5, "role_template": FIVE}, (5, FIVE)),
    ({"default_boosters_required": 1, "role_template": None}, (1, None)),
    ({"role_template": None}, (4, None)),
    ({"role_template": {"mdps": 4}}, (4, {"mdps": 4})),
    ({"is_active": False}, (4, ROLES)),
], ids=str)
async def test_a_partial_edit_is_checked_with_what_was_saved(admin_client, db_session, add_service, change, team):
    service = await add_service(default_boosters_required=4, role_template=ROLES)

    answer = await admin_client.put(f"/services/{service.id}", json=change)

    assert answer.status_code == (200 if team else 422), answer.text
    await db_session.refresh(service)
    assert (service.default_boosters_required, service.role_template) == (team or (4, ROLES))


async def test_a_refused_edit_says_why(admin_client, add_service):
    service = await add_service(default_boosters_required=4, role_template=ROLES)

    refused = await admin_client.put(f"/services/{service.id}", json={"default_boosters_required": 5})

    assert refused.json()["detail"] == "The roles add up to 4 and the team has 5 boosters, the leader included"
    refused = await admin_client.put(f"/services/{service.id}", json={"default_boosters_required": 1})
    assert refused.json()["detail"] == "One booster can play any role: only a team can ask for roles"


async def test_roles_from_before_the_rule_do_not_take_the_catalogue_down(clients, client, add_service):  # noqa: F811
    old = await add_service(default_boosters_required=5, role_template={"tank": 1, "dps": 3})

    listed = await client.get("/services", params={"search": old.name})

    assert listed.status_code == 200 and listed.json()[0]["role_template"] == {"tank": 1, "dps": 3}
    assert (await clients.admin.put(f"/services/{old.id}", json={"is_active": False})).status_code == 200


@pytest.mark.parametrize("change", ["edit", "import"])
async def test_the_team_of_a_service_is_locked_while_it_is_checked(admin_client, db_engine, add_service, change):
    """The number and the roles are checked together: another edit could save one of them in between."""
    service = await add_service(default_boosters_required=4)
    locked = []

    def record(conn, cursor, statement, parameters, context, executemany):
        if "FOR NO KEY UPDATE" in statement:
            locked.append(statement.split("FROM ")[1].split()[0])

    event.listen(db_engine.sync_engine, "before_cursor_execute", record)
    try:
        if change == "edit":
            answer = await admin_client.put(f"/services/{service.id}", json={"role_template": ROLES})
            assert answer.status_code == 200, answer.text
        else:
            row = {"name": service.name, "role_template": ROLES}
            assert (await _import(admin_client, row, update_existing=True))["updated"] == 1
    finally:
        event.remove(db_engine.sync_engine, "before_cursor_execute", record)

    assert locked == ["services"]


async def _count(db_session, model) -> int:
    return await db_session.scalar(select(func.count()).select_from(model))


# ---------------------------------------------------------------------------------- the database


@pytest.mark.parametrize("boosters", [0, 41])
async def test_the_database_refuses_a_number_out_of_range(db_session, make_order, add_service, boosters):
    service, order = await add_service(), await make_order()
    for row, column in ((service, Service.default_boosters_required), (order, Order.required_boosters)):
        with pytest.raises(IntegrityError, match="boosters"):
            async with db_session.begin_nested():
                await db_session.execute(
                    update(type(row)).where(type(row).id == row.id).values({column: boosters})
                    .execution_options(synchronize_session=False)
                )


def _migration(name: str) -> list[str]:
    """The statements of a migration, in order. It is not imported: its module name starts with a digit."""
    source = (MIGRATIONS / f"{name}.py").read_text(encoding="utf-8")
    values = {
        node.targets[0].id: ast.literal_eval(node.value)
        for node in ast.parse(source).body
        if isinstance(node, ast.Assign) and isinstance(node.value, (ast.Constant, ast.Tuple, ast.List))
    }
    return list(values["UPGRADE"])


async def test_the_migration_corrects_what_the_database_would_refuse(db_session, make_order, add_service):
    """An import could save any number, and roles that nobody could fill."""
    for table in ("services", "orders"):
        await db_session.execute(text(f"ALTER TABLE {table} DROP CONSTRAINT ck_{table}_boosters_range"))
    teams = {
        "none": (0, None, (1, None)),
        "too many": (50, {"mdps": 50}, (40, None)),
        "good": (5, FIVE, (5, FIVE)),
        "without roles": (5, None, (5, None)),
        "another key": (5, {"tank": 1, "healer": 1, "dps": 3}, (5, None)),
        "another sum": (5, {"tank": 1, "healer": 1}, (5, None)),
        "a list": (5, ["tank"], (5, None)),
        "a text": (2, {"tank": "1", "healer": 1}, (2, None)),
        "a part": (2, {"tank": 0.5, "healer": 1.5}, (2, None)),
        "a negative": (2, {"tank": -1, "healer": 3}, (2, None)),
        "for one": (1, {"tank": 1}, (1, None)),
    }
    services = {
        name: await add_service(default_boosters_required=boosters, role_template=roles)
        for name, (boosters, roles, _) in teams.items()
    }
    orders = {boosters: await make_order(required_boosters=boosters) for boosters in (0, 4, 50)}

    for statement in _migration("056_team_size_limits"):
        await db_session.execute(text(statement))

    for name, service in services.items():
        await db_session.refresh(service)
        assert (service.default_boosters_required, service.role_template) == teams[name][2], name
    for order in orders.values():
        await db_session.refresh(order)
    assert [order.required_boosters for order in orders.values()] == [1, 4, 40]
    rules = dict((await db_session.execute(text(
        "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint WHERE conname LIKE 'ck_%_boosters_range'"
    ))).all())
    assert set(rules) == {"ck_services_boosters_range", "ck_orders_boosters_range"}
    assert all(re.findall(r"\d+", rule) == ["1", str(MAX_BOOSTERS)] for rule in rules.values()), rules


# ------------------------------------------------------------------------------------- a bundle


async def _bundle(db_session, *services) -> uuid.UUID:
    """The first service is saved the last: the database gives no order on its own."""
    items = [BundleItem(service_id=service.id, quantity=1, sort_order=n) for n, service in enumerate(services)]
    bundle_id = uuid.uuid4()
    db_session.add(Bundle(
        id=bundle_id, name="Weekly pack", description="Runs", discount_type="percentage", discount_value=10,
        is_active=True, price_eu=500, price_us=400, price_kr=0, price_tw=0, items=items[::-1],
    ))
    await db_session.commit()
    db_session.expire_all()
    return bundle_id


async def test_a_bundle_has_the_largest_team_of_its_services(clients, client, db_session, add_service):  # noqa: F811
    solo = await add_service()
    party = await add_service(default_boosters_required=4, role_template=ROLES)
    raid = await add_service(default_boosters_required=5, role_template=FIVE)
    other_raid = await add_service(default_boosters_required=5)
    ids = [service.id for service in (solo, party, raid, other_raid)]
    bundle_id = await _bundle(db_session, solo, party, raid, other_raid)

    for chosen in (None, ids[0]):  # naming one of its services changes nothing
        order = await _order(db_session, await clients.customer.post("/orders/", json={
            **CHARACTER, "bundle_id": str(bundle_id), **({"service_id": str(chosen)} if chosen else {}),
        }))
        assert _team(order) == (5, FIVE)
        assert order.service_id == ids[0]  # the first of the bundle, not any of them

    pages = [
        (await client.get("/marketing/bundles")).json()["bundles"],
        (await clients.admin.get("/marketing/bundles/all")).json()["bundles"],
        [(await client.get(f"/marketing/bundles/{bundle_id}")).json()],
    ]
    for page in pages:
        shown = next(row for row in page if row["id"] == str(bundle_id))
        assert (shown["required_boosters"], shown["role_template"]) == (5, FIVE)


async def test_a_bundle_for_one_says_so(client, db_session, add_service):
    bundle_id = await _bundle(db_session, await add_service(), await add_service())

    shown = (await client.get(f"/marketing/bundles/{bundle_id}")).json()

    assert (shown["required_boosters"], shown["role_template"]) == (1, None)


async def test_the_team_of_no_service_is_one_booster():
    assert team_for() == team_for(None) == Team(1, None)


# ---------------------------------------------------------------------- what the advertiser sells


async def _book(clients, **values):  # noqa: F811
    return await clients.advertiser.post("/advertiser/orders", json={
        **CHARACTER, "customer_discord_id": "900000000000000555", "total_gold": 70000, **values,
    })


async def test_an_advertiser_sells_a_bundle_with_its_team(clients, db_session, add_service):  # noqa: F811
    solo, raid = await add_service(), await add_service(default_boosters_required=5, role_template=FIVE)
    bundle_id = str(await _bundle(db_session, solo, raid))

    named = await _order(db_session, await _book(clients, bundle_id=bundle_id, service_name="[BUNDLE] Weekly pack"))
    unnamed = await _order(db_session, await _book(clients, bundle_id=bundle_id))

    for order in (named, unnamed):
        assert _team(order) == (5, FIVE)
        assert (order.custom_name, order.total_gold) == ("[Custom] [BUNDLE] Weekly pack", 70000)


async def test_an_advertiser_cannot_sell_a_bundle_that_does_not_exist(clients, db_session):  # noqa: F811
    orders = await _count(db_session, Order)

    assert (await _book(clients, bundle_id=str(uuid.uuid4()))).status_code == 404
    assert await _count(db_session, Order) == orders


async def test_what_an_advertiser_writes_is_read_on_both_sides(clients, booster_client, db_session):  # noqa: F811
    order = await _order(db_session, await _book(clients, service_name=" Heroic Raid\nClear ", notes="After 20:00"))

    assert order.notes.startswith("Custom Request: Heroic Raid Clear\n\n[Booked by advertiser: ")
    assert order.notes.endswith("\nAfter 20:00")
    name = "[Custom] Heroic Raid Clear"
    assert (await clients.bot.get(f"/bot/orders/{order.order_number}")).json()["service_name"] == name
    assert (await clients.admin.get(f"/orders/{order.id}")).json()["service_name"] == name
    listed = (await clients.admin.get("/orders/")).json()["orders"]
    assert next(row for row in listed if row["id"] == str(order.id))["service_name"] == name
    order.status = OrderStatus.CONFIRMED
    await db_session.commit()
    queue = (await booster_client.get("/orders/queue")).json()
    assert next(row for row in queue if row["id"] == str(order.id))["service_name"] == name
    sold = (await clients.advertiser.get("/advertiser/orders")).json()["orders"]
    assert next(row for row in sold if row["id"] == str(order.id))["service_name"] == name
    pipeline = (await clients.advertiser.get("/advertiser/commission-pipeline")).json()["pending"]["entries"]
    assert next(row for row in pipeline if row["order_id"] == str(order.id))["service_name"] == name


async def test_a_booster_reads_it_where_they_roll_and_where_they_accept(
    clients, booster_client, db_session  # noqa: F811
):
    """An order leaves the queue a few seconds after its payment: these are the pages they really use."""
    name = "[Custom] Heroic Raid Clear"
    order = await _order(db_session, await _book(clients, service_name="Heroic Raid Clear"))
    order.status = OrderStatus.CONFIRMED
    await db_session.commit()

    assert (await clients.admin.post(f"/orders/{order.id}/start-roll", json={})).status_code == 200
    rolling = (await booster_client.get("/orders/rolling/active")).json()
    assert next(row for row in rolling if row["id"] == str(order.id))["service_name"] == name

    assert (await booster_client.post(f"/orders/{order.id}/roll", json={"role": "tank"})).status_code == 200
    assert (await clients.admin.post(f"/orders/{order.id}/end-roll")).status_code == 200
    assigned = (await booster_client.get("/orders/assigned")).json()
    assert next(row for row in assigned if row["id"] == str(order.id))["service_name"] == name


@pytest.mark.parametrize("name", [None, "", "  "])
async def test_an_advertiser_can_write_no_name(clients, db_session, name):  # noqa: F811
    order = await _order(db_session, await _book(clients, service_name=name))

    assert order.notes.startswith("[Booked by advertiser: ")


async def test_the_name_of_a_service_is_not_written_twice(clients, db_session, customer_user, test_service):  # noqa: F811
    order = await _order(db_session, await _from_advertiser(clients, db_session, customer_user, test_service))

    assert order.notes.startswith("[Booked by advertiser: ") and order.service_id == test_service.id


async def test_a_name_that_is_too_long_is_refused(clients):  # noqa: F811
    assert (await _book(clients, service_name="x" * 201)).status_code == 422


# --------------------------------------------------------------------- an admin corrects the team


async def _set_team(clients, order, boosters, roles=None):  # noqa: F811
    return await clients.admin.put(
        f"/admin/orders/{order.id}/team", json={"required_boosters": boosters, "role_template_override": roles},
    )


@pytest.mark.parametrize("status", [OrderStatus.PENDING, OrderStatus.CONFIRMED])
@pytest.mark.parametrize("before, after", [
    ((1, None), (5, FIVE)), ((1, None), (3, None)), ((4, ROLES), (5, FIVE)), ((4, ROLES), (1, None)),
], ids=str)
async def test_an_admin_corrects_the_team(clients, db_session, make_order, admin_user, status, before, after):  # noqa: F811
    order = await make_order(
        service_id=None, status=status, required_boosters=before[0], role_template_override=before[1],
    )
    page = FakeSocket()
    await manager.connect(page, "page-admin", roles=["admin"])
    try:
        answer = await _set_team(clients, order, *after)
    finally:
        manager.disconnect(page, "page-admin")

    assert answer.status_code == 200, answer.text
    assert (answer.json()["required_boosters"], answer.json()["role_template_override"]) == after
    await db_session.refresh(order)
    assert _team(order) == after and order.status == status
    saved = (await db_session.scalars(select(AuditLog).where(AuditLog.resource_id == str(order.id)))).all()
    assert [(row.action, row.user_id) for row in saved] == [(AuditAction.ORDER_TEAM_CHANGED, admin_user.id)]
    assert saved[0].details == {
        "old": {"required_boosters": before[0], "roles": before[1]},
        "new": {"required_boosters": after[0], "roles": after[1]},
        "admin_username": admin_user.discord_username,
    }
    assert [message["type"] for message in page.sent] == ["order_update"]


async def test_the_corrected_team_is_the_one_that_is_built(
    clients, booster_client, booster_user, db_session, make_order  # noqa: F811
):
    order = await make_order(service_id=None, status=OrderStatus.CONFIRMED, gold_paid=100000)
    assert (await _set_team(clients, order, 4, ROLES)).status_code == 200

    await clients.admin.post(f"/orders/{order.id}/start-roll", json={})
    await booster_client.post(f"/orders/{order.id}/roll", json={"role": "tank"})
    await clients.admin.post(f"/orders/{order.id}/end-roll")

    await db_session.refresh(order)
    assert (order.booster_id, order.status) == (booster_user.id, OrderStatus.CONFIRMED)
    assert order.assembly_status == AssemblyStatus.ASSEMBLING
    refused = await _set_team(clients, order, 1)  # there is a leader now
    assert refused.status_code == 409
    await db_session.refresh(order)
    assert _team(order) == (4, ROLES)


@pytest.mark.parametrize("status", [
    OrderStatus.ROLLING, OrderStatus.IN_PROGRESS, OrderStatus.COMPLETED, OrderStatus.CANCELLED,
])
async def test_the_team_of_an_order_that_went_on_does_not_change(clients, db_session, make_order, status):  # noqa: F811
    order = await make_order(status=status)

    assert (await _set_team(clients, order, 5)).status_code == 409
    await db_session.refresh(order)
    assert order.required_boosters == 1


@pytest.mark.parametrize("booster_status, changes", [
    (OrderBoosterStatus.INVITED, False), (OrderBoosterStatus.ACCEPTED, False),
    (OrderBoosterStatus.DECLINED, True), (OrderBoosterStatus.REASSIGNED, True),
])
async def test_somebody_who_is_in_the_order_keeps_it_as_it_is(
    clients, db_session, make_order, booster_user, booster_status, changes  # noqa: F811
):
    order = await make_order(status=OrderStatus.CONFIRMED)
    db_session.add(OrderBooster(
        order_id=order.id, booster_id=booster_user.id, role=BoosterRole.TANK, status=booster_status,
    ))
    await db_session.commit()

    assert (await _set_team(clients, order, 5)).status_code == (200 if changes else 409)


@pytest.mark.parametrize("boosters, roles", BAD_TEAMS, ids=str)
async def test_the_correction_follows_the_same_rule(clients, db_session, make_order, boosters, roles):  # noqa: F811
    order = await make_order()

    assert (await _set_team(clients, order, boosters, roles)).status_code == 422
    await db_session.refresh(order)
    assert _team(order) == (1, None)


async def test_a_correction_waits_for_the_roll_that_is_opening(
    session_factory, customer_user, admin_user, test_service,
):
    """Without the lock it would read the order still confirmed, and change it in the middle of its roll."""
    order = _new_order(customer_user.id, test_service.id, status=OrderStatus.CONFIRMED)
    order_id = order.id
    async with _saved(session_factory, order), session_factory() as opening, session_factory() as correcting:
        held = await opening.scalar(select(Order).where(Order.id == order_id).with_for_update())
        held.status = OrderStatus.ROLLING
        await opening.flush()

        change = asyncio.create_task(
            set_order_team(order_id, OrderTeam(required_boosters=5), None, admin_user, correcting)
        )
        done, _ = await asyncio.wait({change}, timeout=1)
        assert not done
        await opening.commit()

        with pytest.raises(HTTPException) as refused:
            await asyncio.wait_for(change, timeout=10)
        assert refused.value.status_code == 409
        await correcting.rollback()
        assert await opening.scalar(select(Order.required_boosters).where(Order.id == order_id)) == 1


async def test_opening_a_roll_tells_discord_the_team_of_now(clients, make_order):  # noqa: F811
    """The bot read the order some time before: an admin may have corrected it since."""
    order = await make_order(service_id=None, status=OrderStatus.CONFIRMED)
    assert (await _set_team(clients, order, 5, FIVE)).status_code == 200

    opened = await clients.bot.post(f"/bot/orders/{order.order_number}/start-roll", json={})

    assert (opened.status_code, opened.json()["required_boosters"]) == (200, 5)


async def test_only_an_admin_corrects_the_team(clients, booster_client, client, make_order):  # noqa: F811
    order = await make_order()
    path, body = f"/admin/orders/{order.id}/team", {"required_boosters": 5}

    answers = [await who.put(path, json=body) for who in (clients.customer, clients.advertiser, booster_client, client)]

    assert [answer.status_code for answer in answers] == [403, 403, 403, 401]
    assert (await clients.admin.put(f"/admin/orders/{uuid.uuid4()}/team", json=body)).status_code == 404


async def test_a_clock_that_ran_without_a_leader_stops(clients, db_session, make_order):  # noqa: F811
    """The orders that an admin made before have one."""
    order = await make_order(
        status=OrderStatus.CONFIRMED, required_boosters=4, assembly_status=AssemblyStatus.ASSEMBLING,
        assembly_timeout_at=_now(), timeout_notified_at=_now(),
    )

    assert (await _set_team(clients, order, 1)).status_code == 200

    await db_session.refresh(order)
    assert (order.assembly_status, order.assembly_timeout_at, order.timeout_notified_at) == (None, None, None)


# ------------------------------------------------------------- the order is the only one that says it


async def test_the_roles_of_an_open_order_do_not_change_with_the_service(
    clients, booster_client, db_session, make_order, add_service  # noqa: F811
):
    """Whoever invites only looks at the order, so the queue cannot say anything else."""
    service = await add_service(default_boosters_required=5, role_template=FIVE)
    plain = await make_order(service_id=service.id, status=OrderStatus.CONFIRMED, required_boosters=4)
    fixed = await make_order(
        service_id=service.id, status=OrderStatus.CONFIRMED, required_boosters=4, role_template_override=ROLES,
    )

    queue = {row["id"]: row for row in (await booster_client.get("/orders/queue")).json()}

    assert queue[str(plain.id)]["required_roles"] is None
    assert queue[str(fixed.id)]["required_roles"] == ROLES


async def test_a_role_of_the_service_does_not_lower_a_recommendation(
    db_session, make_order, add_service, booster_user, monkeypatch
):
    asked = []
    monkeypatch.setattr(
        recommendation_service, "_role_match_score", lambda roles, template, filled: asked.append(template) or 1.0
    )
    monkeypatch.setattr(booster_user, "total_completed", 5)
    service = await add_service(default_boosters_required=5, role_template=FIVE)
    order = await make_order(service_id=service.id, status=OrderStatus.CONFIRMED, required_boosters=4)
    queue = [row for row in await _fetch_queue_orders(db_session) if row.id == order.id]

    await recommendation_service.get_recommended_orders(db_session, booster_user, queue_orders=queue, limit=5)

    assert asked == [None]


# --------------------------------------------------------------------------- where the team is told


async def test_discord_and_the_partners_are_told_the_team(clients, db_session, add_service):  # noqa: F811
    db_session.add(ApiPartner(
        name="Guild", api_key_hash=hashlib.sha256(b"team-key").hexdigest(), permissions=["catalog:read"],
    ))
    service = await add_service(default_boosters_required=4, role_template=ROLES)
    key = {"X-Partner-Key": "team-key"}

    pages = [
        (await clients.bot.get("/bot/services")).json(),
        (await clients.bot.get("/partner/catalog", headers=key)).json(),
        [(await clients.bot.get(f"/partner/catalog/{service.id}", headers=key)).json()],
    ]

    assert [
        next(row for row in page if row["id"] == str(service.id))["required_boosters"] for page in pages
    ] == [4, 4, 4]


async def test_a_favourite_says_its_team_before_it_is_ordered_again(clients, db_session, customer_user, add_service):  # noqa: F811
    for boosters in (4, 1):
        service = await add_service(default_boosters_required=boosters)
        db_session.add(OrderFavorite(user_id=customer_user.id, service_id=service.id, name=f"For {boosters}", **CHARACTER))
    await db_session.commit()

    listed = (await clients.customer.get("/customer/favorites")).json()

    assert {row["name"]: row["required_boosters"] for row in listed} == {"For 4": 4, "For 1": 1}


# --------------------------------------------------------------------------- deleting a service


async def test_a_service_is_not_deleted_while_its_order_is_rolled(admin_client, db_session, make_order, add_service):
    service = await add_service()
    order = await make_order(service_id=service.id, status=OrderStatus.ROLLING)

    refused = await admin_client.delete(f"/services/{service.id}")

    assert refused.status_code == 409 and "Disable the service instead" in refused.json()["detail"]
    await db_session.refresh(order)
    assert order.service_id == service.id


# ------------------------------------------------------------------------------ import and export


async def _import(client, *services, update_existing: bool = False) -> dict:
    file = {"file": ("services.json", json.dumps({"services": services}).encode(), "application/json")}
    answer = await client.post("/services/import/json", params={"update_existing": update_existing}, files=file)
    assert answer.status_code == 200, answer.text
    return answer.json()


async def test_the_template_is_imported_without_errors_and_shows_a_team(admin_client, client):
    template = (await admin_client.get("/services/import/template")).json()

    result = await _import(admin_client, *template["services"])

    assert (result["created"], result["errors"]) == (len(template["services"]), [])
    listed = (await client.get("/services", params={"search": "Example"})).json()
    assert max(service["default_boosters_required"] for service in listed) > 1
    assert any(service["role_template"] for service in listed)
    assert {"default_boosters_required", "role_template", "invitation_timeout_minutes", "game"} <= set(
        template["_documentation"]
    )


async def test_an_export_brings_the_team_and_the_game_to_another_installation(admin_client, db_session, add_service):
    game = Game(name="Another game", slug="another-game")
    team = {"default_boosters_required": 5, "role_template": FIVE, "invitation_timeout_minutes": 45}
    service = await add_service(game=game, **team)
    name = service.name
    exported = (await admin_client.get("/services/export/json")).json()["services"]
    [row] = [row for row in exported if row["name"] == name]
    await db_session.delete(service)
    await db_session.commit()

    result = await _import(admin_client, row)

    assert (result["created"], result["errors"]) == (1, [])
    saved = await db_session.scalar(select(Service).where(Service.name == name))
    assert {field: getattr(saved, field) for field in team} == team and saved.game_id == game.id


async def test_an_update_keeps_the_team_and_the_game_that_the_file_does_not_say(admin_client, db_session, add_service):
    game = Game(name="Another game", slug="another-game")
    service = await add_service(
        game=game, default_boosters_required=4, role_template=ROLES, invitation_timeout_minutes=45,
    )
    row = {"name": service.name, "category": "RAID", "description": "New"}

    kept = await _import(admin_client, row, update_existing=True)
    await db_session.refresh(service)
    before = (service.description, service.default_boosters_required, service.role_template,
              service.invitation_timeout_minutes, service.game_id)
    # Its roles are for 4: the number alone would leave a place that nobody can take.
    refused = await _import(admin_client, {**row, "default_boosters_required": 5}, update_existing=True)
    changed = await _import(
        admin_client, {**row, "default_boosters_required": 1, "role_template": None, "game": None}, update_existing=True,
    )
    await db_session.refresh(service)

    assert before == ("New", 4, ROLES, 45, game.id)
    assert (kept["updated"], refused["updated"], changed["updated"]) == (1, 0, 1)
    assert refused["errors"][0]["error"] == (
        "The roles add up to 4 and the team has 5 boosters, the leader included"
    )
    assert (service.default_boosters_required, service.role_template, service.game_id) == (1, None, None)


@pytest.mark.parametrize("row, name, reason", [
    ("Heroic Raid", "Unknown", "Each service has to be an object with its fields"),
    (None, "Unknown", "Each service has to be an object with its fields"),
    (["name"], "Unknown", "Each service has to be an object with its fields"),
    ({}, "Unknown", "name: Field required"),
    ({"name": 5, "category": "RAID", "description": "A run"}, "5", "name: Input should be a valid string"),
    ({"name": "x" * 101, "category": "RAID", "description": "A run"}, "x" * 101, "name: String should have at most 100"),
    ({"name": "No category", "description": "A run"}, "No category", "category: Field required"),
    ({"name": "Bad category", "category": "FISHING", "description": "A run"}, "Bad category", "category: Input should be "),
    ({"name": "Team", "category": "RAID", "description": "A run", "default_boosters_required": 41}, "Team",
     "default_boosters_required: Input should be less than or equal to 40"),
    ({"name": "Team", "category": "RAID", "description": "A run", "default_boosters_required": "many"}, "Team",
     "default_boosters_required: Input should be a valid integer"),
    ({"name": "Team", "category": "RAID", "description": "A run", "default_boosters_required": 2,
      "role_template": {"tank": 1, "dps": 1}}, "Team", "role_template, dps"),
    ({"name": "Lost", "category": "RAID", "description": "A run", "game": "no-such-game"}, "Lost",
     "game: No game is called 'no-such-game'"),
    ({"name": "Lost", "category": "RAID", "description": "A run", "game": 5}, "Lost", "game: No game is called '5'"),
    ({"name": "Odd", "category": "RAID", "description": "A run", "options": "Key"}, "Odd",
     "options: It has to be a list of options"),
    ({"name": "Odd", "category": "RAID", "description": "A run", "options": ["Key"]}, "Odd",
     "options: It has to be a list of options"),
    *(({"name": "Odd", "category": "RAID", "description": "A run", "options": [
        {"name": "Key", "option_type": "select", "choices": choices},
    ]}, "Odd", "Option 'Key', choices: Each choice needs a value") for choices in (
        ["10", "11"], [{"label": "+10"}], {"items": "10"}, [{"value": "10", "price_modifier": 0}],
        [{"value": "10", "price_modifier": "1.2"}],
    )),
    # PostgreSQL cannot save this character: the whole import would be lost.
    ({"name": "Null", "category": "RAID", "description": "A \x00 run"}, "Null", "It could not be saved"),
], ids=lambda value: str(value)[:40])
async def test_the_import_says_which_service_is_wrong_and_goes_on(
    admin_client, client, db_session, row, name, reason
):
    good, last = _payload(4, ROLES), _payload()

    result = await _import(admin_client, good, row, last)

    assert (result["created"], result["total"]) == (2, 3)
    [error] = result["errors"]
    assert (error["index"], error["name"]) == (1, name)
    assert error["error"].startswith(reason), error["error"]
    saved = (await db_session.scalars(select(Service.name).where(Service.name.in_([good["name"], last["name"], name])))).all()
    assert set(saved) == {good["name"], last["name"]}
    assert (await client.get("/services")).status_code == 200


@pytest.mark.parametrize("update_existing", [True, False])
@pytest.mark.parametrize("name", [{}, {"name": None}, {"name": 5}], ids=["none", "null", "a number"])
async def test_a_row_without_a_name_is_not_the_service_that_the_report_would_call_so(
    admin_client, db_session, add_service, name, update_existing
):
    services = [await add_service(name=called) for called in ("Unknown", "5")]

    result = await _import(
        admin_client, {**name, "category": "RAID", "price_eu": 1}, update_existing=update_existing,
    )

    assert (result["updated"], result["skipped"], len(result["errors"])) == (0, 0, 1)
    assert result["errors"][0]["error"].startswith("name: ")
    for service in services:
        await db_session.refresh(service)
        assert service.price_eu == 100000


@pytest.mark.parametrize("content", [b"[]", b"null", b"5", b'{"services": {}}', b"{", b"\xff"])
async def test_a_file_without_a_list_of_services_is_refused(admin_client, content):
    file = {"file": ("services.json", content, "application/json")}

    assert (await admin_client.post("/services/import/json", files=file)).status_code == 400


async def test_a_file_can_name_the_same_service_twice(admin_client, db_session):
    """The second row corrects the first, with its options, whether the service was there or not."""
    first = _payload(4, ROLES, options=[{"name": "Runs", "option_type": "number"}])
    second = {**first, "description": "Again", "options": [{"name": "Loot", "option_type": "boolean"}]}

    created = await _import(admin_client, first, second, update_existing=True)
    updated = await _import(admin_client, first, second, update_existing=True)

    assert (created["created"], created["updated"], created["errors"]) == (1, 1, [])
    assert (updated["created"], updated["updated"], updated["errors"]) == (0, 2, [])
    db_session.expire_all()
    saved = await db_session.scalar(
        select(Service).where(Service.name == first["name"]).options(selectinload(Service.options))
    )
    assert (saved.description, [option.name for option in saved.options]) == ("Again", ["Loot"])


async def test_a_service_that_cannot_be_updated_stays_as_it_was(admin_client, db_session, add_service):
    service = await add_service(default_boosters_required=4, role_template=ROLES)
    row = {"name": service.name, "category": "RAID", "description": "A \x00 run", "price_eu": 7}

    result = await _import(
        admin_client, row, {**row, "description": "Good", "price_eu": 8}, update_existing=True,
    )

    assert (result["updated"], len(result["errors"])) == (1, 1)
    await db_session.refresh(service)
    assert (service.description, service.price_eu, service.role_template) == ("Good", 8, ROLES)


async def test_the_clock_of_the_assembly_clears_an_old_warning(db_session, make_order):
    order = await make_order(required_boosters=4, timeout_notified_at=_now())

    await assembly_service.begin_assembly(db_session, order)

    assert order.timeout_notified_at is None
