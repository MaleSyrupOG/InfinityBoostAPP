"""The discount of the loyalty tier is one: in Discord it is the same as on the web.

Covers:
- The same customer, service, region and sale cost the same, pay the boosters the same and save the same discount
- The menu of Discord says what the customer will pay, before they order
- The answer says the price, the discount and what is left to pay
- A tier is called by the name that its settings give it now, before ordering and after it, also in an order from before
- Who has no discount in Discord: somebody without an account, a custom request, an advertiser and a partner
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import delete, update

from app.models.marketing import CustomerLoyaltyTier, CustomerLoyaltyTierConfig
from app.models.order import Order
from app.models.user import User
from tests.test_sales_everywhere import (  # noqa: F401  `clients`, `catalogue` and `running` are fixtures
    NEWCOMER, _from_a_partner, _from_discord, _from_the_window, _in_the_menu, _saved, _scheduled, catalogue, clients,
    running,
)

# The orders that lead to each tier, and what it takes off, as the migrations save them.
TIERS = {
    CustomerLoyaltyTier.BRONZE: (0, 0), CustomerLoyaltyTier.SILVER: (5, 3), CustomerLoyaltyTier.GOLD: (15, 5),
    CustomerLoyaltyTier.PLATINUM: (30, 8), CustomerLoyaltyTier.DIAMOND: (50, 12),
}
NONE = (None, None, None)
every_command = pytest.mark.parametrize("order", [_from_discord, _scheduled], ids=["/order", "/schedule"])


@pytest.fixture
def with_tier(clients):  # noqa: F811
    """The tiers as they come, and the customer in this one. `percentage` changes what it takes off."""
    async def give(tier: CustomerLoyaltyTier, percentage: int | None = None) -> None:
        await clients.db.execute(delete(CustomerLoyaltyTierConfig))
        for number, (level, (orders, discount)) in enumerate(TIERS.items()):
            taken_off = percentage if level == tier and percentage is not None else discount
            clients.db.add(CustomerLoyaltyTierConfig(
                tier_level=level, display_name=level.value.capitalize(), min_completed_orders=orders,
                discount_percentage=taken_off, color="#CD7F32", sort_order=number,
            ))
        customer = await clients.db.get(User, clients.user.id)
        customer.customer_loyalty_tier = tier.value
        await clients.db.commit()
    return give


def _discount(order: Order) -> tuple:
    return order.loyalty_discount_percentage, order.loyalty_tier_at_creation, order.loyalty_discount_gold


def _facts(order: Order) -> dict:
    return {
        "to pay": order.total_gold, "pay of the boosters": order.booster_pay_base, "discount": _discount(order),
        "sale": order.flash_sale_id, "status": order.status, "needs_price": order.needs_price,
        "paid_with_balance": order.paid_with_balance, "text": order.loyalty_discount_display,
    }


async def _menu(clients, service) -> dict:  # noqa: F811
    answer = await clients.bot.get("/bot/services", params={"customer_discord_id": clients.user.discord_id})
    assert answer.status_code == 200, answer.text
    return next(row for row in answer.json() if row["id"] == str(service.id))


@pytest.mark.parametrize("sale, price", [
    (None, 100000), ({"discount_value": 20}, 80000), ({"discount_type": "flat", "discount_value": 30000}, 70000),
    (None, 99999), ({"discount_value": 7}, 92999),  # neither of these divides evenly
], ids=["no sale", "sale", "flat sale", "no sale, rounded", "sale, rounded"])
@pytest.mark.parametrize("tier", CustomerLoyaltyTier, ids=lambda tier: tier.value)
@pytest.mark.parametrize("region", ["eu", "us"])
async def test_an_order_is_the_same_on_the_web_and_in_discord(
    clients, catalogue, running, with_tier, tier, sale, price, region  # noqa: F811
):
    full = 99999 if price in (99999, 92999) else 100000
    service = await catalogue(**{"price_eu": 1, "price_us": 1, f"price_{region}": full})
    if sale:
        await running(**sale)
    await with_tier(tier)
    percentage = TIERS[tier][1]
    gold = price * percentage // 100

    menu = await _menu(clients, service)
    web = await _saved(clients, await clients.customer.post("/orders/", json=_window(service, region, price)))
    discord = await _saved(clients, await _from_discord(clients, service, price, region=region))
    later = await _saved(clients, await _scheduled(clients, service, menu["price_eu"])) if region == "eu" else discord

    assert _facts(web) == _facts(discord) == _facts(later)
    assert (web.total_gold, web.booster_pay_base) == (price - gold, price - gold)
    assert _discount(web) == ((percentage, tier.value, gold) if gold else NONE)
    # What they read before ordering, and the price without the discount, which is the one that the bot sends back.
    assert (menu[f"customer_price_{region}"], menu[f"price_{region}"]) == (web.total_gold, price)
    assert menu["loyalty"] == ({"tier": tier.value.capitalize(), "percentage": percentage} if percentage else None)


def _window(service, region, price) -> dict:
    return {
        "character_name": "Saleschar", "character_realm": "Silvermoon", "faction": "horde", "region": region,
        "service_id": str(service.id), "expected_price": price,
    }


async def test_the_answer_says_the_price_the_discount_and_what_is_left(clients, catalogue, with_tier):  # noqa: F811
    service = await catalogue(price_eu=100000)
    await with_tier(CustomerLoyaltyTier.GOLD)

    created = (await _from_discord(clients, service, 100000)).json()
    read = (await clients.bot.get(f"/bot/orders/{created['order_number']}")).json()

    for answer in (created, read):
        assert (answer["total_gold"], answer["loyalty_discount_gold"]) == (95000, 5000)
        assert answer["loyalty_discount_display"] == "Gold discount (5%)"  # the name of its line on the web
        assert answer["booster_earnings"] == 95000 * 65 // 100


async def _what_it_is_called(clients, service, *orders: str) -> set[str]:  # noqa: F811
    """The line of the discount everywhere: before ordering, in these orders, and in their list."""
    ask = {"customer_discord_id": clients.user.discord_id, "service_id": str(service.id), "region": "eu"}
    shown = {(await clients.bot.get("/bot/quote", params=ask)).json()["loyalty_discount_display"]}
    for number in orders:
        shown.add((await clients.bot.get(f"/bot/orders/{number}")).json()["loyalty_discount_display"])
        shown.add((await clients.customer.get(f"/orders/lookup/{number}")).json()["loyalty_discount_display"])
    mine = (await clients.customer.get("/orders/", params={"my_orders": True})).json()["orders"]
    assert {one["order_number"] for one in mine} == set(orders)
    return shown | {one["loyalty_discount_display"] for one in mine}


async def test_a_tier_has_the_name_of_its_settings_everywhere(clients, catalogue, with_tier):  # noqa: F811
    service = await catalogue(price_eu=100000)
    await with_tier(CustomerLoyaltyTier.GOLD)
    before = (await _from_discord(clients, service, 100000)).json()["order_number"]
    assert await _what_it_is_called(clients, service, before) == {"Gold discount (5%)"}

    await clients.db.execute(update(CustomerLoyaltyTierConfig).where(
        CustomerLoyaltyTierConfig.tier_level == CustomerLoyaltyTier.GOLD,
    ).values(display_name="VIP of the guild"))
    await clients.db.commit()

    web = (await clients.customer.post("/orders/", json=_window(service, "eu", 100000))).json()
    discord = (await _from_discord(clients, service, 100000)).json()
    assert (await _menu(clients, service))["loyalty"] == {"tier": "VIP of the guild", "percentage": 5}
    assert (await clients.customer.get("/customer/discount-preview")).json()["tier_display"] == "VIP of the guild"
    assert {web["loyalty_discount_display"], discord["loyalty_discount_display"]} == {"VIP of the guild discount (5%)"}
    numbers = (before, web["order_number"], discord["order_number"])
    assert await _what_it_is_called(clients, service, *numbers) == {"VIP of the guild discount (5%)"}


async def test_an_order_of_a_tier_without_settings_says_its_own_name(clients, catalogue, with_tier):  # noqa: F811
    service = await catalogue(price_eu=100000)
    await with_tier(CustomerLoyaltyTier.GOLD)
    number = (await _from_discord(clients, service, 100000)).json()["order_number"]
    await clients.db.execute(delete(CustomerLoyaltyTierConfig))
    await clients.db.commit()

    assert (await clients.bot.get(f"/bot/orders/{number}")).json()["loyalty_discount_display"] == "Gold discount (5%)"


@every_command
async def test_a_tier_that_changed_with_the_menu_open_is_charged_right(clients, catalogue, with_tier, order):  # noqa: F811
    """The price of the service is the same, so it is not refused: the answer says the discount of now."""
    service = await catalogue(price_eu=100000)
    await with_tier(CustomerLoyaltyTier.SILVER)
    menu = await _menu(clients, service)
    await with_tier(CustomerLoyaltyTier.DIAMOND)

    answer = await order(clients, service, menu["price_eu"])

    assert (menu["customer_price_eu"], answer.json()["total_gold"]) == (97000, 88000)
    assert answer.json()["loyalty_discount_display"] == "Diamond discount (12%)"


@every_command
async def test_the_price_that_is_refused_is_the_one_without_the_discount(clients, catalogue, with_tier, order):  # noqa: F811
    service = await catalogue(price_eu=100000)
    await with_tier(CustomerLoyaltyTier.GOLD)

    refused = await order(clients, service, 95000)

    assert (refused.status_code, refused.json()["detail"]) == (
        409, "The price is now 100,000g. Please check it and order again."
    )


async def test_a_discount_that_leaves_nothing_to_pay_is_like_the_one_of_the_web(clients, catalogue, with_tier):  # noqa: F811
    service = await catalogue(price_eu=1000)
    await with_tier(CustomerLoyaltyTier.DIAMOND, percentage=100)

    web = await _saved(clients, await _from_the_window(clients, service, 1000))
    discord = await _saved(clients, await _from_discord(clients, service, 1000))

    assert _facts(discord) == _facts(web)
    assert (discord.total_gold, discord.loyalty_discount_gold, discord.needs_price) == (0, 1000, False)


# --------------------------------------------------------------------------------- who has no discount


async def test_somebody_without_an_account_pays_the_price(clients, catalogue, with_tier):  # noqa: F811
    """Not even if the first tier has a discount: nobody has given it to them."""
    service = await catalogue(price_eu=1000)
    await with_tier(CustomerLoyaltyTier.BRONZE, percentage=10)
    newcomer = SimpleNamespace(**{**vars(clients), "user": SimpleNamespace(discord_id=NEWCOMER)})

    menu = await _menu(newcomer, service)
    order = await _saved(clients, await _from_discord(newcomer, service, 1000))

    assert (menu["customer_price_eu"], menu["loyalty"]) == (1000, None)
    assert (order.total_gold, _discount(order)) == (1000, NONE)


@pytest.mark.parametrize("order, gold", [
    ({"service_id": None, "service_name": "[CUSTOM] A raid"}, 0),
    ({"service_id": None, "service_name": "[ADVERTISER] A raid", "advertiser_discord_id": "900000000000000999"}, 700),
    ({"advertiser_discord_id": "900000000000000999"}, 700),
], ids=["custom", "advertiser", "advertiser with a service"])
async def test_an_agreed_price_has_no_discount(clients, catalogue, with_tier, order, gold):  # noqa: F811
    service = await catalogue()
    await with_tier(CustomerLoyaltyTier.DIAMOND)

    saved = await _saved(clients, await _from_discord(clients, service, gold, **order))

    assert (saved.total_gold, _discount(saved)) == (gold, NONE)


async def test_an_order_of_a_partner_has_no_discount(clients, catalogue, with_tier):  # noqa: F811
    service = await catalogue()
    await with_tier(CustomerLoyaltyTier.DIAMOND)

    saved = await _saved(clients, await _from_a_partner(clients, service))

    assert (saved.total_gold, _discount(saved)) == (1000, NONE)


async def test_the_catalogue_that_everybody_reads_has_no_personal_price(clients, catalogue, with_tier):  # noqa: F811
    service = await catalogue()
    await with_tier(CustomerLoyaltyTier.DIAMOND)

    assert await _in_the_menu(clients, service) == 1000  # it is asked without saying who reads it
    listed = next(r for r in (await clients.bot.get("/bot/services")).json() if r["id"] == str(service.id))
    assert (listed["customer_price_eu"], listed["customer_price_us"], listed["loyalty"]) == (1000, 2000, None)
