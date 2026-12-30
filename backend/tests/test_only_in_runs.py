"""A raid is only sold in its runs: every other way that creates an order refuses it, and says where its runs are.

Covers:
- Each way of the web, of Discord, of an advertiser, of an admin, of a partner and of a file, one by one
- A price is not worked out for something that is not sold like that, and it is neither a favourite nor part of a bundle
- A new way that creates an order is found in the code, and has to refuse them too
- Every catalogue shows what the cheapest seat costs, with its sale, and says that it is a raid
"""

from __future__ import annotations

import ast
import hashlib
import io
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import func, select

import app
from app.models.marketing import Bundle, BundleItem
from app.models.order import Order
from app.models.partner import ApiPartner
from app.models.service import Service
from app.redis import redis_client
from app.routers.seo import SITEMAP_CACHE_KEY
from tests.test_new_order_notice import ROUTES
from tests.test_payment_deadline import CHARACTER, _custom_from_web, _from_discord, clients  # noqa: F401
from tests.test_raid_prices import SHARED, TRINKET, VIP, new_raid, raid  # noqa: F401  fixtures
from tests.test_sales_everywhere import PARTNER, running  # noqa: F401  a fixture

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _in_discord_by_an_advertiser(clients, db_session, user, service):  # noqa: F811
    return await _from_discord(clients, db_session, user, service, advertiser_discord_id="900000000000100005", total_gold=5)


async def _in_discord_by_its_name(clients, db_session, user, service):  # noqa: F811
    return await _from_discord(clients, db_session, user, service, service_id=None)


async def _scheduled_in_discord(clients, db_session, user, service):  # noqa: F811
    when = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    return await _from_discord(clients, db_session, user, service, scheduled_for=when)


async def _in_a_bundle_by_an_advertiser(clients, db_session, user, service):  # noqa: F811
    """One from before the service was a raid: none takes it since."""
    bundle = Bundle(
        name="Weekend", description="One", discount_type="percentage", discount_value=10, price_eu=1, is_active=True,
        items=[BundleItem(service_id=service.id, quantity=1)],
    )
    db_session.add(bundle)
    await db_session.commit()
    return await clients.advertiser.post("/advertiser/orders", json={
        **CHARACTER, "bundle_id": str(bundle.id), "customer_discord_id": user.discord_id, "total_gold": 5000,
    })


# A custom request names no service, so there is nothing of a raid in it
WAYS = [create for create in ROUTES if create is not _custom_from_web] + [
    _in_discord_by_an_advertiser, _in_discord_by_its_name, _scheduled_in_discord, _in_a_bundle_by_an_advertiser,
]


@pytest.fixture
async def of_the_catalogue(raid, db_session) -> Service:  # noqa: F811
    return await db_session.get(Service, uuid.UUID(raid["id"]))


def _says_where(text: str, raid: dict) -> bool:  # noqa: F811
    return f"{raid['name']} is only sold in its runs: http" in text and f"/raids?raid={raid['id']}" in text


@pytest.mark.parametrize("create", WAYS, ids=lambda create: create.__name__)
async def test_nobody_else_sells_a_raid(create, clients, db_session, customer_user, of_the_catalogue, raid):  # noqa: F811
    refused = await create(clients, db_session, customer_user, of_the_catalogue)

    assert refused.status_code == 400 and _says_where(refused.json()["detail"], raid), refused.text
    # _again_from_web saves the order of before that it repeats
    sold = select(func.count(Order.id)).where(Order.service_id == of_the_catalogue.id, Order.status != "COMPLETED")
    assert await db_session.scalar(sold) == 0


@pytest.mark.parametrize("gold", ["", "50000"])
async def test_a_file_of_orders_does_not_either(clients, db_session, raid, gold):  # noqa: F811
    text = (
        "service_name,character_name,character_realm,region,faction,customer_discord_id,total_gold\n"
        f"{raid['name']},Thrall,Draenor,eu,horde,900000000000000555,{gold}\n"
    )

    done = (await clients.admin.post(
        "/admin/bulk-import/orders", files={"file": ("o.csv", io.BytesIO(text.encode()), "text/csv")},
    )).json()

    assert _says_where(str(done), raid), done
    assert await db_session.scalar(select(func.count(Order.id)).where(Order.service_id == uuid.UUID(raid["id"]))) == 0


async def test_it_has_no_price_of_its_own(clients, raid):  # noqa: F811
    """The order window and /order work it out before anybody orders."""
    window = await clients.customer.post(f"/services/{raid['id']}/price", json={"region": "eu"})
    menu = await clients.bot.get("/bot/quote", params={
        "service_id": raid["id"], "region": "eu", "customer_discord_id": "900000000000100001",
    })

    for refused in (window, menu):
        assert refused.status_code == 400 and _says_where(refused.json()["detail"], raid), refused.text


async def test_it_is_not_a_favourite(clients, raid):  # noqa: F811
    refused = await clients.customer.post("/customer/favorites", json={**CHARACTER, "service_id": raid["id"], "name": "Weekly"})

    assert refused.status_code == 400 and _says_where(refused.json()["detail"], raid), refused.text


async def test_it_is_not_part_of_a_bundle(clients, raid, test_service, db_session):  # noqa: F811
    bundle = Bundle(
        name="Keys", description="Two", discount_type="percentage", discount_value=10, price_eu=1, is_active=True,
        items=[BundleItem(service_id=test_service.id, quantity=1)],
    )
    db_session.add(bundle)
    await db_session.commit()
    items = [{"service_id": str(test_service.id), "quantity": 1}, {"service_id": raid["id"], "quantity": 1}]

    created = await clients.admin.post("/marketing/bundles", json={
        "name": "Weekend", "description": "Two", "discount_type": "percentage", "discount_value": 10, "price_eu": 5,
        "service_items": items,
    })
    edited = await clients.admin.put(f"/marketing/bundles/{bundle.id}", json={"service_items": items})

    for refused in (created, edited):
        assert refused.status_code == 400 and _says_where(refused.json()["detail"], raid), refused.text


def _calls(node: ast.AST) -> set[str]:
    return {call.func.id for call in ast.walk(node) if isinstance(call, ast.Call) and isinstance(call.func, ast.Name)}


def test_a_new_way_to_sell_cannot_forget_it():
    """Whatever creates an order asks refuse_raids first. A row of a file is looked at before, with everything else in it."""
    root, looks_before = Path(app.__file__).parent, {("services/order_import.py", "_create_order"): "_check_row"}
    functions = {
        (path.relative_to(root).as_posix(), node.name): _calls(node)
        for path in root.rglob("*.py") for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    creators = {where for where, calls in functions.items() if "Order" in calls}
    asks = {
        where for where in creators
        if {"refuse_raids", "only_in_runs"} & functions[where[0], looks_before.get(where, where[1])]
    }

    # The one way that sells them: a seat of a run
    assert creators - asks == {("services/raid_seats.py", "buy_seat")} and len(asks) == 7, creators - asks


# ---------------------------------------------------------------------------------------------- "from"


async def _shown(clients, raid: dict) -> dict[str, dict]:  # noqa: F811
    """What each catalogue says of it, and what it costs in Europe there."""
    def mine(rows: list[dict]) -> dict:
        return next(row for row in rows if row["id"] == raid["id"])

    return {
        "web": mine((await clients.customer.get("/services")).json()),
        "Discord": mine((await clients.bot.get("/bot/services")).json()),
        "partners": mine((await clients.bot.get("/partner/catalog", headers=PARTNER)).json()),
        "partners, one": (await clients.bot.get(f"/partner/catalog/{raid['id']}", headers=PARTNER)).json(),
    }


@pytest.fixture
async def partner(db_session):
    db_session.add(ApiPartner(
        name="Guild", api_key_hash=hashlib.sha256(b"sales-partner").hexdigest(), permissions=["catalog:read", "orders:create"],
    ))
    await db_session.commit()


async def test_every_catalogue_says_that_it_is_a_raid_and_what_its_cheapest_seat_costs(clients, partner, new_raid):  # noqa: F811
    raid = await new_raid(raid_prices=[VIP, SHARED, {**TRINKET, "price_eu": 5}])  # noqa: F811

    shown = await _shown(clients, raid)

    assert {name: row["price_eu"] for name, row in shown.items()} == dict.fromkeys(shown, 400_000)
    assert shown["web"]["raid_max_players"] == 30
    assert all(shown[name]["is_raid"] for name in ("Discord", "partners", "partners, one"))
    # Its boosters are the ones of each run, so nothing calls it a team
    assert {row["required_boosters"] for name, row in shown.items() if name != "web"} == {1}


async def test_a_service_that_is_not_a_raid_says_so(clients, partner, test_service):  # noqa: F811
    shown = await _shown(clients, {"id": str(test_service.id)})

    assert (shown["web"]["raid_max_players"], shown["web"]["raid_prices"]) == (None, [])
    assert [shown[name]["is_raid"] for name in ("Discord", "partners", "partners, one")] == [False] * 3


async def test_the_sale_of_the_raid_is_in_what_it_says(clients, partner, raid, running):  # noqa: F811
    await running(name="Weekend", discount_type="percentage", discount_value=10, applies_to="services", service_ids=[raid["id"]])

    shown = await _shown(clients, raid)

    assert {name: row["price_eu"] for name, row in shown.items() if name != "web"} == {
        "Discord": 360_000, "partners": 360_000, "partners, one": 360_000,
    }
    assert (shown["Discord"]["full_price_eu"], shown["Discord"]["sale"]["name"]) == (400_000, "Weekend")


async def test_the_filter_of_prices_finds_it_by_its_cheapest_seat(client, raid):  # noqa: F811
    async def found(**params) -> bool:
        return raid["id"] in [row["id"] for row in (await client.get("/services", params={"region": "eu", **params})).json()]

    assert await found(price_max=400_000) and not await found(price_max=399_999)
    assert not await found(price_min=400_001)


async def test_a_raid_is_not_sold_where_no_seat_is(clients, partner, raid):  # noqa: F811
    listed = (await _shown(clients, raid))["Discord"]

    assert (listed["full_price_us"], listed["full_price_kr"]) == (1_100_000, 0)


async def test_the_pages_that_search_engines_read(client, raid):  # noqa: F811
    await redis_client.delete(SITEMAP_CACHE_KEY)
    assert "/raids</loc>" in (await client.get("/sitemap.xml")).text


