"""A sale has one price and one count wherever the customer buys: the web, a favourite, Discord or a partner."""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
import pytest_asyncio
from sqlalchemy import delete, func, select

from app import database
from app.config import get_settings
from app.models.customer_experience import OrderFavorite
from app.models.marketing import FlashSale
from app.models.order import Order, OrderStatus
from app.models.partner import ApiPartner
from app.models.service import OptionType, Service, ServiceCategory, ServiceOption
from app.models.user import User
from tests.test_order_price import CHARACTER, _now, _order, _quote, _sale, _uses

NEWCOMER = "900000000000000777"  # somebody in Discord who has no account yet
PARTNER = {"X-Partner-Key": "sales-partner"}


@pytest_asyncio.fixture(loop_scope="session")
async def clients(customer_client, bot_client, admin_client, db_session, customer_user):
    db_session.add(ApiPartner(
        name="Guild", api_key_hash=hashlib.sha256(b"sales-partner").hexdigest(),
        permissions=["catalog:read", "orders:create"],
    ))
    await db_session.commit()
    return SimpleNamespace(
        customer=customer_client, bot=bot_client, admin=admin_client, db=db_session, user=customer_user,
    )


@pytest_asyncio.fixture(loop_scope="session")
async def catalogue(db_session):
    async def add(*options: ServiceOption, **changes) -> Service:
        row = Service(**{
            "id": uuid.uuid4(), "name": f"Sold {uuid.uuid4().hex[:6]}", "category": ServiceCategory.MYTHIC_PLUS,
            "description": "A key", "price_eu": 1000, "price_us": 2000, "is_active": True, "options": list(options),
            **changes,
        })
        db_session.add(row)
        await db_session.commit()
        return row
    return add


@pytest_asyncio.fixture(loop_scope="session")
async def running(db_session):
    async def add(**changes) -> FlashSale:
        sale = _sale(**changes)
        db_session.add(sale)
        await db_session.commit()
        return sale
    return add


def _runs(**more) -> ServiceOption:
    return ServiceOption(name="Runs", option_type=OptionType.NUMBER, sort_order=1, price_per_unit=100, **more)


async def _orders_of(db_session, service) -> int:
    return await db_session.scalar(select(func.count()).select_from(Order).where(Order.service_id == service.id))


# ------------------------------------------------------ where the price is shown, and where it is charged


async def _in_the_window(clients, service) -> int:
    return (await _quote(clients.customer, service)).json()["total_gold"]


async def _listed(clients, service, **params) -> dict | None:
    answer = await clients.bot.get("/bot/services", params=params)
    assert answer.status_code == 200, answer.text
    return next((row for row in answer.json() if row["id"] == str(service.id)), None)


async def _in_the_menu(clients, service) -> int:
    return (await _listed(clients, service))["price_eu"]


async def _in_the_partner_catalogue(clients, service) -> int:
    page = (await clients.bot.get(f"/partner/catalog/{service.id}", headers=PARTNER)).json()
    listed = (await clients.bot.get("/partner/catalog", headers=PARTNER)).json()
    assert page == next(row for row in listed if row["id"] == str(service.id))
    return page["price_eu"]


async def _from_the_window(clients, service, shown):
    return await _order(clients.customer, service, expected_price=shown)


async def _from_discord(clients, service, shown, **more):
    return await clients.bot.post("/bot/orders", json={
        **CHARACTER, "discord_id": clients.user.discord_id, "discord_username": "Customer",
        "service_id": str(service.id), "service_name": service.name, "total_gold": shown, **more,
    })


async def _scheduled(clients, service, shown, **more):
    when = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    return await _from_discord(clients, service, shown, scheduled_for=when, **more)


async def _from_a_partner(clients, service, shown=None):
    return await clients.bot.post("/partner/orders", headers=PARTNER, json={
        **CHARACTER, "service_id": str(service.id), "customer_discord_id": clients.user.discord_id,
    })


async def _from_a_favourite(clients, service, shown=None):
    row = OrderFavorite(user_id=clients.user.id, service_id=service.id, name="Mine", **CHARACTER)
    clients.db.add(row)
    await clients.db.commit()
    return await clients.customer.post(f"/customer/favorites/{row.id}/reorder")


async def _saved(clients, answer) -> Order:
    return await clients.db.scalar(select(Order).where(Order.order_number == answer.json()["order_number"]))


# These send the price they showed, so they can refuse another one. A partner and a favourite show none.
ASKING = {
    "web": (_in_the_window, _from_the_window),
    "/order": (_in_the_menu, _from_discord),
    "/schedule": (_in_the_menu, _scheduled),
}
ENTRANCES = {
    **ASKING,
    "partner": (_in_the_partner_catalogue, _from_a_partner),
    "favourite": (_in_the_window, _from_a_favourite),
}
every_entrance = pytest.mark.parametrize("show, buy", ENTRANCES.values(), ids=ENTRANCES)
every_asking_entrance = pytest.mark.parametrize("show, buy", ASKING.values(), ids=ASKING)


@every_entrance
@pytest.mark.parametrize("sale, price, uses", [
    (None, 1000, 0),
    ({}, 800, 1),
    ({"discount_value": 7}, 930, 1),
    ({"max_uses": 3, "times_used": 2}, 800, 3),
    ({"max_uses": 3, "times_used": 3}, 1000, 3),  # used up
    ({"applies_to": "category", "category": "RAID"}, 1000, 0),
], ids=str)
async def test_the_price_shown_is_the_price_charged(clients, catalogue, running, show, buy, sale, price, uses):
    service = await catalogue()
    row = await running(**sale) if sale is not None else None

    shown = await show(clients, service)
    bought = await buy(clients, service, shown)

    assert bought.status_code in (200, 201), bought.text
    order = await _saved(clients, bought)
    assert shown == bought.json()["total_gold"] == order.total_gold == price
    if row:
        assert await _uses(clients.db, row) == uses
        applied = uses > sale.get("times_used", 0)
        assert order.flash_sale_id == (row.id if applied else None)


async def _ends(sale) -> None:
    sale.ends_at = _now() - timedelta(minutes=1)


async def _runs_out(sale) -> None:
    sale.max_uses = sale.times_used = 1


@every_asking_entrance
@pytest.mark.parametrize("over", [_ends, _runs_out])
async def test_the_customer_is_told_the_new_price_when_the_sale_is_over(clients, catalogue, running, show, buy, over):
    """The menu was open meanwhile. They are not charged a price that they did not see."""
    service, sale = await catalogue(), await running()
    shown = await show(clients, service)
    await over(sale)
    await clients.db.commit()
    used = await _uses(clients.db, sale)

    refused = await buy(clients, service, shown)

    assert (refused.status_code, refused.json()["detail"]) == (
        409, "The price is now 1,000g. Please check it and order again."
    )
    assert await _orders_of(clients.db, service) == 0
    assert (await buy(clients, service, await show(clients, service))).json()["total_gold"] == 1000
    assert await _uses(clients.db, sale) == used


@pytest.mark.parametrize("show, buy", [ENTRANCES["partner"], ENTRANCES["favourite"]], ids=["partner", "favourite"])
@pytest.mark.parametrize("over", [_ends, _runs_out])
async def test_who_sends_no_price_pays_the_one_of_now(clients, catalogue, running, show, buy, over):
    service, sale = await catalogue(), await running()
    assert await show(clients, service) == 800
    await over(sale)
    await clients.db.commit()
    used = await _uses(clients.db, sale)

    assert (await buy(clients, service)).json()["total_gold"] == 1000  # the answer says it
    assert await _uses(clients.db, sale) == used


async def test_a_refused_discord_order_leaves_nothing_behind(
    bot_client, test_app, session_factory, test_service, monkeypatch
):
    """The sale started with the menu open. The real get_db takes back the use that was counted."""
    monkeypatch.setattr(database, "async_session", session_factory)
    test_app.dependency_overrides.pop(database.get_db)
    sale = _sale(applies_to="services", service_ids=[str(test_service.id)], max_uses=1)
    async with session_factory() as session:
        session.add(sale)
        await session.commit()
    try:
        refused = await _from_discord(
            SimpleNamespace(bot=bot_client, user=SimpleNamespace(discord_id=NEWCOMER)), test_service, 50000,
        )

        assert refused.status_code == 409 and "40,000g" in refused.json()["detail"], refused.text
        async with session_factory() as session:
            assert await _uses(session, sale) == 0
            assert await session.scalar(select(func.count(User.id)).where(User.discord_id == NEWCOMER)) == 0
    finally:
        async with session_factory() as session:
            await session.execute(delete(FlashSale).where(FlashSale.id == sale.id))
            await session.commit()


# ------------------------------------------------------------------------- one count, whoever sells


@every_entrance
async def test_the_unpaid_order_of_a_limited_sale_counts_everywhere(clients, catalogue, running, show, buy):
    """Bought here, the next one is refused in every other place, and cancelling it frees its use."""
    service, sale = await catalogue(), await running(max_uses=50)
    order = await _saved(clients, await buy(clients, service, 800))

    for _, again in ENTRANCES.values():
        refused = await again(clients, service, 800)
        assert refused.status_code == 400 and order.order_number in refused.json()["detail"], refused.text
    assert await _orders_of(clients.db, service) == 1

    cancelled = await clients.bot.patch(f"/bot/orders/{order.order_number}", json={"status": "cancelled"})
    assert cancelled.status_code == 200, cancelled.text
    before = await _uses(clients.db, sale)
    assert (await buy(clients, service, 800)).json()["total_gold"] == 800
    assert await _uses(clients.db, sale) == before + 1


async def test_somebody_new_in_discord_buys_at_the_price_of_the_sale(clients, catalogue, running):
    service, sale = await catalogue(), await running(max_uses=1)
    newcomer = SimpleNamespace(**{**vars(clients), "user": SimpleNamespace(discord_id=NEWCOMER)})

    order = await _saved(clients, await _from_discord(newcomer, service, 800))

    assert order.total_gold == 800 and await _uses(clients.db, sale) == 1
    assert await clients.db.scalar(select(User.discord_id).where(User.id == order.customer_id)) == NEWCOMER


@pytest.mark.parametrize("order, gold", [
    ({"service_id": None, "service_name": "[CUSTOM] A raid"}, 0),
    ({"service_id": None, "service_name": "[ADVERTISER] A raid", "advertiser_discord_id": "900000000000000999"}, 700),
    ({"advertiser_discord_id": "900000000000000999"}, 1000),  # the whole price of a service of the catalogue: the sale gives it nothing
], ids=["custom", "advertiser", "advertiser at the whole price"])
async def test_an_agreed_price_is_kept(clients, catalogue, running, order, gold):
    service, sale = await catalogue(), await running()

    bought = await _from_discord(clients, service, gold, **order)

    assert bought.status_code == 200, bought.text
    saved = await _saved(clients, bought)
    assert (saved.total_gold, saved.flash_sale_id) == (gold, None)
    assert await _uses(clients.db, sale) == 0


def _an_advertiser_books(where: str, service, gold: int, advertiser_client, bot_client, customer: str, **more):
    character = {"character_name": "Friendly", "character_realm": "Silvermoon", "region": "eu", "faction": "horde", "total_gold": gold}
    if where == "web":
        return advertiser_client.post("/advertiser/orders", json={
            **character, "customer_discord_id": customer, "service_id": str(service.id), **more})
    return bot_client.post("/bot/orders", json={
        **character, "discord_id": customer, "discord_username": "Customer", "service_id": str(service.id), "service_name": service.name,
        "advertiser_discord_id": "900000000000100005"})


@pytest.mark.parametrize("gold", [800, 700], ids=["the price of the sale", "less than it"])
@pytest.mark.parametrize("where", ["web", "discord"])
async def test_what_an_advertiser_books_below_the_whole_price_uses_the_sale(where, gold, clients, catalogue, running, advertiser_client):
    service, sale = await catalogue(), await running(max_uses=5)

    order = await _saved(clients, await _an_advertiser_books(where, service, gold, advertiser_client, clients.bot, NEWCOMER))

    assert (order.total_gold, order.flash_sale_id, await _uses(clients.db, sale)) == (gold, sale.id, 1)
    # One unpaid order of each customer, as when they buy it themselves
    again = await _an_advertiser_books(where, service, gold, advertiser_client, clients.bot, NEWCOMER, character_realm="Draenor")
    assert again.status_code == 400 and again.json()["detail"] == (
        f"The order {order.order_number} of this customer already has the price of this sale and its payment is not confirmed yet. They can order "
        "again when it is, or if that order is cancelled.")
    before = await _uses(clients.db, sale)  # what is refused is not undone here, as it is out of a test
    cancelled = await clients.bot.patch(f"/bot/orders/{order.order_number}", json={"status": "cancelled"})
    assert cancelled.status_code == 200 and await _uses(clients.db, sale) == before - 1


async def test_the_page_of_an_advertiser_hears_that_the_sale_ended(clients, catalogue, running, advertiser_client):
    """It wrote the price of the sale, and somebody took the last one."""
    service, sale = await catalogue(), await running(max_uses=1)

    def books(customer: str, **more):
        return _an_advertiser_books("web", service, 800, advertiser_client, clients.bot, customer, **more)

    await _saved(clients, await books(NEWCOMER, expected_price=800))
    late = await books("900000000000000778", expected_price=800)

    assert (late.status_code, late.json()["detail"]) == (
        409, "The sale of this service has ended. The price is now 1,000g. Please check it and order again.")
    assert (await _uses(clients.db, sale), await _orders_of(clients.db, service)) == (1, 1)
    # What they agree with their customer after that is theirs to say
    agreed = await _saved(clients, await books("900000000000000778"))
    assert (agreed.total_gold, agreed.flash_sale_id, await _uses(clients.db, sale)) == (800, None, 1)


# ------------------------------------------------------------------------------ what Discord reads


async def test_the_bot_reads_the_old_price_the_new_one_and_until_when(clients, catalogue, running):
    service = await catalogue(_runs())
    other = await catalogue(price_eu=5000)
    sale = await running(applies_to="services", service_ids=[str(service.id)])

    row = await _listed(clients, service)

    assert {key: row[key] for key in ("price_eu", "price_us", "price_kr", "full_price_eu", "full_price_us")} == {
        "price_eu": 800, "price_us": 1600, "price_kr": 0, "full_price_eu": 1000, "full_price_us": 2000,
    }
    assert row["sale"] == {"name": "Weekend", "ends_at": sale.ends_at.isoformat()}
    assert (row["name"], row["category"], row["description"]) == (service.name, "MYTHIC_PLUS", "A key")
    assert row["required_options"] == []
    plain = await _listed(clients, other)
    assert (plain["price_eu"], plain["full_price_eu"], plain["sale"]) == (5000, 5000, None)


async def test_the_bot_lists_what_is_sold_now(clients, catalogue):
    hidden, raid = await catalogue(is_active=False), await catalogue(category=ServiceCategory.RAID)

    assert await _listed(clients, hidden) is None
    assert await _listed(clients, raid, category="RAID") and not await _listed(clients, raid, category="PVP")
    assert await _listed(clients, raid, game_id=str(uuid.uuid4())) is None
    assert (await clients.customer.get("/bot/services")).status_code == 401  # only the bot


async def test_a_sale_can_take_the_whole_price_off_in_discord(clients, catalogue, running):
    service, sale = await catalogue(), await running(discount_type="flat", discount_value=5000)
    assert await _in_the_menu(clients, service) == 0

    order = (await _from_discord(clients, service, 0)).json()
    assert (order["total_gold"], order["needs_price"], order["status"]) == (0, False, "pending")

    await _ends(sale)
    await clients.db.commit()
    refused = await _from_discord(clients, service, 0)
    assert refused.status_code == 409 and "1,000g" in refused.json()["detail"]


@pytest.mark.parametrize("buy", [_from_discord, _scheduled])
async def test_discord_does_not_sell_what_the_web_does_not(clients, catalogue, buy):
    hidden, service = await catalogue(is_active=False), await catalogue()

    assert (await buy(clients, hidden, 1000)).status_code == 400
    nowhere = await _from_discord(clients, service, 1000, region="kr")
    assert nowhere.status_code == 400 and "not available in KR" in nowhere.json()["detail"]
    assert await _orders_of(clients.db, hidden) == await _orders_of(clients.db, service) == 0


@every_entrance
async def test_nobody_sells_it_in_a_region_without_a_price(clients, catalogue, running, show, buy):
    """Its price there is 0, so the order would be free. The page has no button, but a reorder opens the window."""
    service, sale = await catalogue(price_eu=0), await running(max_uses=5)

    refused = await buy(clients, service, await show(clients, service))

    assert refused.status_code in (400, 422), refused.text
    assert await _orders_of(clients.db, service) == await _uses(clients.db, sale) == 0


async def test_a_partner_reads_the_same_fields_and_no_order_for_a_region_without_price(clients, catalogue, running):
    service = await catalogue(price_us=0)
    await running(discount_type="flat", discount_value=5000)

    page = (await clients.bot.get(f"/partner/catalog/{service.id}", headers=PARTNER)).json()
    assert set(page) == {
        "id", "name", "category", "description", "plain_description", "price_eu", "price_us", "image_url",
        "estimated_minutes", "game_id", "required_boosters", "is_raid",
    }
    assert (page["price_eu"], page["price_us"]) == (0, 0)
    bought = await _from_a_partner(clients, service)  # the sale takes the whole price off, as on the web
    assert (bought.status_code, bought.json()["total_gold"]) == (201, 0)
    refused = await clients.bot.post("/partner/orders", headers=PARTNER, json={
        **CHARACTER, "region": "us", "service_id": str(service.id), "customer_discord_id": clients.user.discord_id,
    })
    assert refused.status_code == 400 and "not available in US" in refused.json()["detail"]


# ------------------------------------------------------------------------------ options to choose


async def test_discord_and_the_partners_send_the_customer_to_the_page_of_a_service_with_options(clients, catalogue):
    """They have no way to ask for them, and the price without them is not the one of the service."""
    service = await catalogue(_runs(is_required=True), ServiceOption(
        name="Stream", option_type=OptionType.BOOLEAN, sort_order=2, boolean_price=50,
    ))
    assert (await _listed(clients, service))["required_options"] == ["Runs"]

    for buy in (_from_discord, _scheduled, _from_a_partner):
        refused = await buy(clients, service, 1000)
        assert refused.status_code == 400, refused.text
        assert "options to choose (Runs)" in refused.json()["detail"]
        assert f"{get_settings().frontend_url.rstrip('/')}/service/{service.id}" in refused.json()["detail"]
    assert await _orders_of(clients.db, service) == 0


@pytest.mark.parametrize("missing", [None, {}, {"Runs": 0}])
async def test_a_reorder_and_a_new_favourite_ask_for_what_is_required(clients, catalogue, missing):
    service = await catalogue(_runs())
    old = await _saved(clients, await _from_the_window(clients, service, 1000))
    old.status = OrderStatus.COMPLETED
    service.options[0].is_required = True  # since that order
    await clients.db.commit()

    async def again(options):
        return await _order(clients.customer, service, options, reorder_from_id=str(old.id))

    async def favourite(options):
        return await clients.customer.post("/customer/favorites", json={
            **CHARACTER, "service_id": str(service.id), "name": "Mine", "selected_options": options,
        })

    refused = await again(missing)
    assert refused.status_code == 400 and "'Runs' is required" in refused.json()["detail"]
    unsaved = await favourite(missing)
    assert unsaved.status_code == 400 and "'Runs' is required" in unsaved.json()["detail"]
    assert await _orders_of(clients.db, service) == 1
    assert (await again({"Runs": 2})).json()["total_gold"] == 1200
    assert (await favourite({"Runs": 2})).json()["selected_options"] == {"Runs": 2}
