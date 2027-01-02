"""The discount of the customer's loyalty tier in Discord: they read it before and after ordering. The API works it out."""
from types import SimpleNamespace

import discord
import pytest

from cogs.macro_export import MacroExportCog
from cogs.orders import CreateOrderView, GameSelectForOrderView, OrdersCog
from service_prices import add_total, loyalty_notice
from tests.fakes import FakeChannel, embed_fields, listed_service
from tests.test_sales import ON_SALE, _macros, sells, staff  # noqa: F401  fixtures
from tests.test_schedule import THRALL, asked_for, backend, interact, open_form, send_form  # noqa: F401  fixtures
from tests.test_team_notice import catalogue  # noqa: F401  a fixture

GOLD = {"customer_price_eu": 95000, "customer_price_us": 85500, "loyalty": {"tier": "Gold", "percentage": 5}}
ALREADY = "Your Gold tier discount (5%) is already in these prices."
both_commands = pytest.mark.parametrize("command", [OrdersCog.create_order, OrdersCog.schedule_boost])


@pytest.fixture
def tickets(monkeypatch):
    """What each payment ticket asks for."""
    asked = []

    async def create_payment_ticket(self, **order):
        asked.append((order["order_number"], order["total_gold"]))
        return FakeChannel(77, "payment-wow-0001")

    monkeypatch.setattr(OrdersCog, "create_payment_ticket", create_payment_ticket)
    return asked


def _option(message) -> str:
    return message["view"].children[0].options[0].description


# ------------------------------------------------------------------------------------------ the menu


async def _from_the_button(cog, event):
    await CreateOrderView(cog).create_order_button.callback(event)


async def _after_the_game(cog, event):
    """With more than one game, the menu of services takes the place of the one of games."""
    async def edit_message(**message):
        event.said.append(message)

    event.data, event.edit_original_response = {"values": ["g-1"]}, edit_message
    await GameSelectForOrderView(cog, [{"id": "g-1", "name": "World of Warcraft"}]).children[0].callback(event)


@pytest.mark.parametrize("open_it", [
    OrdersCog.create_order.callback, OrdersCog.schedule_boost.callback, _from_the_button, _after_the_game,
], ids=["/order", "/schedule", "the button of the channel", "after the game"])
@pytest.mark.parametrize("service, shown, said", [
    (GOLD, "95,000g EU / 85,500g US | Mythic+", ALREADY),
    ({**ON_SALE, **GOLD, "customer_price_eu": 76000, "customer_price_us": 68400},
     "76,000g EU / 68,400g US, was 100,000g / 90,000g until Dec 28, 2099, 10:00 UTC | Mythic+", ALREADY),
    ({}, "100,000g EU / 90,000g US | Mythic+", None),
], ids=["discount", "discount and sale", "no discount"])
async def test_the_menu_shows_what_this_customer_pays(
    open_it, service, shown, said, sells, fake_bot, backend, interact,  # noqa: F811
):
    sells(listed_service(**service))
    event = interact()

    await open_it(OrdersCog(fake_bot), event)

    (message,) = event.said
    assert _option(message) == shown
    assert message["embed"].description.split("\n")[1:] == ([said] if said else [])
    assert backend.params[-1] == {"game_id": "g-1", "customer_discord_id": "222"}


def test_a_tier_is_called_as_its_settings_say():
    """The API gives the name of its display, and not its key: it is said as somebody wrote it."""
    sum_ = discord.Embed()
    add_total(sum_, {"total_gold": 95000, "loyalty_discount_gold": 5000, "loyalty_discount_display": "VIP of the guild discount (5%)"})

    assert loyalty_notice([{"loyalty": {"tier": "VIP of the guild", "percentage": 5}}]) == (
        "Your VIP of the guild tier discount (5%) is already in these prices."
    )
    assert embed_fields(sum_)["VIP of the guild Discount (5%)"] == "-5,000g"


@pytest.mark.parametrize("total, name", [(91_000, "Gold Discount (5%)"), (81_000, "Gold Discount")], ids=["its first price", "another one"])
def test_a_discount_says_its_percentage_only_of_the_price_that_it_was_taken_off(total, name):
    """An admin can write another price later, and the discount stays as it was."""
    sum_ = discord.Embed()
    add_total(sum_, {"total_gold": total, "loyalty_discount_gold": 5_000, "loyalty_discount_display": "Gold discount (5%)", "loyalty_balance_used": 4_000})

    assert embed_fields(sum_) == {"Price": f"{total + 9_000:,}g", name: "-5,000g", "Milestone Balance": "-4,000g", "Total": f"{total:,}g"}


# ----------------------------------------------------------------------------------------- the order


@both_commands
@pytest.mark.parametrize("answer, fields, total", [
    ({"total_gold": 95000, "loyalty_discount_gold": 5000, "loyalty_discount_display": "Gold discount (5%)"},
     {"Price": "100,000g", "Gold Discount (5%)": "-5,000g", "Total": "95,000g"}, 95000),
    # Their tier changed while the menu was open: what the API charged is what they read.
    ({"total_gold": 88000, "loyalty_discount_gold": 12000,
      "loyalty_discount_display": "Diamond discount (12%)"},
     {"Price": "100,000g", "Diamond Discount (12%)": "-12,000g", "Total": "88,000g"}, 88000),
    ({"total_gold": 100000, "loyalty_discount_gold": None, "loyalty_discount_display": None}, {"Total": "100,000g"}, 100000),
    ({"total_gold": 0, "loyalty_discount_gold": 100000, "loyalty_discount_display": "Gold discount (100%)"},
     {"Price": "100,000g", "Gold Discount (100%)": "-100,000g", "Total": "0g"}, 0),
], ids=["as in the menu", "another tier", "no discount any more", "nothing left to pay"])
async def test_the_answer_and_the_ticket_say_what_is_left_to_pay(
    sells, open_form, backend, interact, tickets, command, answer, fields, total,  # noqa: F811
):
    sells(listed_service(**GOLD))
    form = await open_form(command)
    backend.answers["/bot/orders"] = (200, {"order_number": "WOW-0001", **answer})
    when = {"schedule_time": "2090-01-01 20:00"} if form.schedule_time else {}

    message, _ = await send_form(form, interact(), **THRALL, **when)

    # The API refuses any other price than the one of the service, and takes the discount off itself.
    assert asked_for(backend)["total_gold"] == 100000
    shown = embed_fields(message["embed"])
    assert {name: value for name, value in shown.items() if name in ("Price", "Total") or "Discount" in name} == fields
    assert tickets == [("WOW-0001", total)]


async def test_the_menu_of_a_new_price_says_the_discount_too(sells, open_form, backend, interact, tickets):  # noqa: F811
    """The reason has the price without the discount, and the menu under it the one with it."""
    sells(listed_service(**ON_SALE, **{**GOLD, "customer_price_eu": 76000}))
    form = await open_form(OrdersCog.create_order)
    new_price = "The price is now 100,000g. Please check it and order again."
    sells(listed_service(**GOLD))
    backend.answers["/bot/orders"] = (409, {"detail": new_price})
    refused = interact()

    assert await send_form(form, refused, **THRALL) == [f"{new_price}\n{ALREADY}"]

    (menu,) = refused.menus
    assert menu.children[0].options[0].description == "95,000g EU / 85,500g US | Mythic+"
    assert backend.params[-1] == {"customer_discord_id": "222"}  # without it the API gives the prices of everybody
    assert tickets == []


# ----------------------------------------------------------------- what everybody reads, and the game


@pytest.mark.parametrize("category", ["RAID", "BUNDLES"])
async def test_the_catalogue_has_the_price_of_everybody_and_says_when_the_discount_comes(
    category, sells, fake_bot, backend, catalogue,  # noqa: F811
):
    sells(listed_service(**GOLD))
    backend.answers["/marketing/bundles"] = (200, {"bundles": [{
        "name": "Raids", "description": "Two runs", "discount_type": "percentage", "discount_value": 10,
        "price_eu": 100000, "price_us": 90000, "is_active": True, "required_boosters": 1,
    }]})
    fake_bot.api_client = SimpleNamespace(session=fake_bot.shared_api._session)

    page = await catalogue(category)

    assert "95" not in str(page.to_dict()["fields"]) and "Gold tier" not in str(page.to_dict())
    assert page.footer.text.endswith("If your loyalty tier has a discount, it comes off when you order")
    assert "customer_discord_id" not in backend.params[-1]


async def test_the_exports_for_the_game_keep_the_price_of_everybody(fake_bot, sells, backend, staff):  # noqa: F811
    sells(listed_service(**GOLD))

    (embed,), _ = await staff(MacroExportCog.macro_export, fake_bot)
    _, (posted,) = await staff(MacroExportCog.announce_prices, fake_bot)

    for macros in (_macros(embed), _macros(posted.embed)):
        assert "EU: 100k / US: 90k. " in macros[0]
    asked = [params for (path, _), params in zip(backend.asked, backend.params) if path == "/bot/services"]
    assert asked == [{}, {}]
