"""Sales in Discord: the price of the API is the one shown and the one sent. The bot works out none."""
import base64
import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from cogs.macro_export import MacroExportCog, _format_gold
from cogs.orders import CreateOrderView, OrdersCog
from cogs.services import BUNDLES, ServiceCategoryView, ServicesCog
from config import Config
from tests.fakes import CATEGORIES, FakeChannel, FakeMember, embed_fields, listed_service
from tests.test_schedule import (  # noqa: F401
    THRALL, asked_for, backend, interact, open_form, send_form, tickets_opened,
)

ENDS = "2099-12-28T10:00:00"
ENDS_AT = int(datetime(2099, 12, 28, 10, tzinfo=timezone.utc).timestamp())
WEEKEND = {"name": "Weekend", "ends_at": ENDS}
ON_SALE = {"price_eu": 80000, "price_us": 72000, "sale": WEEKEND}
IN_ASIA = {"price_kr": 70000, "full_price_kr": 70000, "price_tw": 60000, "full_price_tw": 60000}
RAID = {"id": "s-2", "name": "Heroic Raid", "category": "RAID"}
LONG_NAME = ("The longest weekend of the whole season, with everything in it " * 2)[:100]  # as many as the API takes


@pytest.fixture
def sells(backend):  # noqa: F811
    def put(*services: dict) -> None:
        backend.answers["/bot/services"] = (200, list(services))
    return put


@pytest.fixture
def open_menu(fake_bot, interact):  # noqa: F811
    """Run the command. Tells the menu of services that the customer sees."""
    async def run(command=OrdersCog.create_order):
        event = interact(data={"values": ["s-1"]})
        await command.callback(OrdersCog(fake_bot), event)
        return event.said[0]["view"], event
    return run


# ------------------------------------------------------------------------------------------ the menu


@pytest.mark.parametrize("service, shown", [
    ({}, "100,000g EU / 90,000g US | Mythic+"),
    (ON_SALE, "80,000g EU / 72,000g US, was 100,000g / 90,000g until Dec 28, 2099, 10:00 UTC | Mythic+"),
    # Not "0g": it is not sold there.
    ({**ON_SALE, "price_us": 0, "full_price_us": 0}, "80,000g EU, was 100,000g until Dec 28, 2099, 10:00 UTC | Mythic+"),
    ({**ON_SALE, "price_eu": 0, "price_us": 0}, "0g EU / 0g US, was 100,000g / 90,000g until Dec 28, 2099, 10:00 UTC | Mythic+"),
    # With more regions the year does not fit
    ({**ON_SALE, "price_kr": 63000, "full_price_kr": 70000}, "80,000g EU / 72,000g US / 63,000g KR, was 100,000g / 90,000g / 70,000g until Dec 28, 10:00 UTC | Myt"),
    ({"price_eu": 0, "full_price_eu": 0, "price_us": 0, "full_price_us": 0}, "Not sold in any region | Mythic+"),
    ({"price_eu": 1234567, "full_price_eu": 1234567}, "1,234,567g EU / 90,000g US | Mythic+"),  # it is what they pay
    ({"price_eu": 0, "full_price_eu": 0, "price_us": 0, "full_price_us": 0, **IN_ASIA}, "70,000g KR / 60,000g TW | Mythic+"),
    (IN_ASIA, "100,000g EU / 90,000g US / 70,000g KR / 60,000g TW | Mythic+"),
], ids=["no sale", "sale", "one region", "the whole price off", "three regions", "nowhere", "over a million", "only in Asia", "everywhere"])
@pytest.mark.parametrize("command", [OrdersCog.create_order, OrdersCog.schedule_boost])
async def test_the_menu_says_the_old_price_the_new_one_and_until_when(sells, open_menu, command, service, shown):
    sells(listed_service(**service))

    menu, _ = await open_menu(command)

    assert menu.children[0].options[0].description == shown


@pytest.mark.parametrize("regions", [("eu", "us"), ("eu", "us", "kr", "tw")], ids=["two regions", "everywhere"])
async def test_the_longest_prices_fit_in_the_menu(sells, open_menu, regions):
    """What does not fit is what it cost before the sale, never what they pay."""
    most = {f"{full}price_{region}": 999_999_999 for full in ("", "full_") for region in regions}
    sells(listed_service(**most, sale=WEEKEND))

    menu, _ = await open_menu()

    description = menu.children[0].options[0].description
    assert len(description) <= 100 and "until Dec 28, 10:00 UTC" in description
    assert description.startswith(" / ".join(f"999,999,999g {region.upper()}" for region in regions) + ", ")


async def test_somebody_in_asia_orders_what_the_web_sells_there(sells, open_form, backend, interact, tickets_opened):  # noqa: F811
    sells(listed_service(**IN_ASIA))
    form = await open_form(OrdersCog.create_order)
    backend.answers["/bot/orders"] = (200, {"order_number": "WOW-0001", "total_gold": 70000})

    await send_form(form, interact(), **{**THRALL, "place": "kr:horde"})

    order = asked_for(backend)
    assert (order["region"], order["total_gold"]) == ("kr", 70000)
    assert tickets_opened == ["WOW-0001"]


async def test_the_button_of_the_channel_shows_the_sales_too(sells, fake_bot, interact):  # noqa: F811
    sells(listed_service(**ON_SALE))
    event = interact()

    await CreateOrderView(OrdersCog(fake_bot)).create_order_button.callback(event)

    assert "80,000g EU" in event.said[0]["view"].children[0].options[0].description


@pytest.fixture
def turn():
    """Press one of the buttons of a menu with several pages."""
    async def press(menu, label):
        edited = []

        async def edit_message(**kwargs):
            edited.append(kwargs)

        button = next(item for item in menu.children[1:] if item.label == label)
        assert not button.disabled
        await button.callback(SimpleNamespace(response=SimpleNamespace(edit_message=edit_message)))
        assert edited == [{"view": menu}]  # the same message
    return press


@pytest.mark.parametrize("sold, pages", [(1, [1]), (25, [25]), (26, [25, 1]), (60, [25, 25, 10])])
@pytest.mark.parametrize("command", [OrdersCog.create_order, OrdersCog.schedule_boost])
async def test_every_service_can_be_reached_from_the_menu(sells, open_menu, turn, command, sold, pages):
    """Discord takes 25 options in a menu. The others were not there, and nothing said so."""
    sells(*(listed_service(id=f"s-{n}", name=f"Key {n}") for n in range(sold)))
    menu, _ = await open_menu(command)

    seen, first = [], 1
    for number, size in enumerate(pages):
        if number:
            await turn(menu, "Next")
        select, *buttons = menu.children
        assert len(select.options) == size
        seen += [option.value for option in select.options]
        if len(pages) == 1:
            assert (select.placeholder, buttons) == ("Choose a service...", [])
        else:
            assert select.placeholder == f"Choose a service... ({first}-{first + size - 1} of {sold})"
            assert [(button.label, button.disabled) for button in buttons] == [
                ("Previous", number == 0), ("Next", number == len(pages) - 1),
            ]
        first += size
    assert seen == [f"s-{n}" for n in range(sold)]


@pytest.mark.parametrize("command, title", [
    (OrdersCog.create_order, "Order: Key 40"), (OrdersCog.schedule_boost, "Schedule: Key 40"),
])
async def test_a_service_of_another_page_is_ordered_as_the_first_ones(sells, open_menu, turn, command, title):
    sells(*(listed_service(id=f"s-{n}", name=f"Key {n}") for n in range(60)))
    menu, event = await open_menu(command)
    for label in ("Next", "Next", "Previous"):
        await turn(menu, label)
    assert "s-40" in [option.value for option in menu.children[0].options]

    event.data = {"values": ["s-40"]}
    await menu.children[0].callback(event)

    assert event.forms[0].title == title


# ----------------------------------------------------------------------------------------- the order


@pytest.mark.parametrize("command", [OrdersCog.create_order, OrdersCog.schedule_boost])
@pytest.mark.parametrize("service, region, price", [
    ({}, "EU", 100000), (ON_SALE, "EU", 80000), (ON_SALE, "us", 72000), ({**ON_SALE, "price_eu": 0}, "EU", 0),
])
async def test_the_bot_sends_the_price_it_showed(
    sells, open_form, backend, interact, tickets_opened, command, service, region, price,  # noqa: F811
):
    sells(listed_service(**service))
    form = await open_form(command)
    backend.answers["/bot/orders"] = (200, {"order_number": "WOW-0001", "total_gold": price})
    when = {"schedule_time": "2090-01-01 20:00"} if form.schedule_time else {}

    message, _ = await send_form(form, interact(), **{**THRALL, "place": f"{region.lower()}:horde"}, **when)

    order = asked_for(backend)
    assert (order["service_id"], order["total_gold"]) == ("s-1", price)
    assert embed_fields(message["embed"])["Total"] == f"{price:,}g"
    assert tickets_opened == ["WOW-0001"]


@pytest.mark.parametrize("command", [OrdersCog.create_order, OrdersCog.schedule_boost])
async def test_a_sale_that_ended_is_told_and_the_customer_can_order_at_the_new_price(
    sells, open_form, backend, interact, tickets_opened, command,  # noqa: F811
):
    """The menu that they used keeps the old price: every order from it would be refused again."""
    sells(listed_service(**ON_SALE), listed_service(**RAID))
    form = await open_form(command)
    values = {**THRALL, "schedule_time": "2090-01-01 20:00"} if form.schedule_time else THRALL
    new_price = "The price is now 100,000g. Please check it and order again."
    sells(listed_service(), listed_service(**RAID))
    backend.answers["/bot/orders"] = (409, {"detail": new_price})
    refused = interact()

    assert await send_form(form, refused, **values) == [new_price]
    assert tickets_opened == []

    (menu,) = refused.menus
    assert [option.description for option in menu.children[0].options] == ["100,000g EU / 90,000g US | Mythic+"]
    backend.answers["/bot/orders"] = (200, {"order_number": "WOW-0001", "total_gold": 100000})
    again = interact(data={"values": ["s-1"]})
    await menu.children[0].callback(again)
    await send_form(again.forms[0], again, **values)

    order = asked_for(backend)
    assert order["total_gold"] == 100000 and ("scheduled_for" in order) == (form.schedule_time is not None)
    assert tickets_opened == ["WOW-0001"]


@pytest.mark.parametrize("services", [[listed_service(**ON_SALE)], []], ids=["the same price", "no longer sold"])
async def test_another_refusal_brings_no_menu(sells, open_form, backend, interact, services):  # noqa: F811
    sells(listed_service(**ON_SALE))
    form = await open_form(OrdersCog.create_order)
    sells(*services)
    reason = "Your order WOW-0001 already has the price of this sale and its payment is not confirmed yet."
    backend.answers["/bot/orders"] = (400, {"detail": reason})
    refused = interact()

    assert await send_form(form, refused, **THRALL) == [reason]
    assert refused.menus == []


async def test_a_region_where_it_is_not_sold(sells, open_form, backend, interact):  # noqa: F811
    sells(listed_service(**ON_SALE))
    form = await open_form(OrdersCog.create_order)

    assert await send_form(form, interact(), **{**THRALL, "place": "kr:horde"}) == [
        "This service is unavailable in your region."
    ]
    assert "/bot/orders" not in [path for path, _ in backend.asked]


@pytest.mark.parametrize("command", [OrdersCog.create_order, OrdersCog.schedule_boost])
async def test_a_service_with_options_to_choose_is_ordered_on_the_web(sells, open_menu, backend, command):  # noqa: F811
    sells(listed_service(required_options=["Runs", "Key Level"]))
    menu, event = await open_menu(command)
    told = []

    async def send_message(content, *, ephemeral):
        assert ephemeral
        told.append(content)

    event.response.send_message = send_message
    await menu.children[0].callback(event)

    assert event.forms == []  # no form: it would end in a price without them
    assert told == [
        "**Mythic+ 10** has options to choose (Runs, Key Level). Please order it on its page: "
        "https://app.test/service/s-1"
    ]


# ----------------------------------------------------------------------------------------- /services


async def test_the_catalogue_crosses_out_the_old_price(fake_bot, sells, backend):  # noqa: F811
    sells(listed_service(**ON_SALE), listed_service(name="Plain", price_us=0, full_price_us=0))
    shown = []

    async def edit_message(*, embed, view):
        shown.append(embed)

    await ServiceCategoryView(ServicesCog(fake_bot), CATEGORIES, game_id="g-1").children[0].callback(
        SimpleNamespace(data={"values": ["MYTHIC_PLUS"]}, response=AsyncMock(), edit_original_response=edit_message)
    )

    assert embed_fields(shown[0]) == {
        "Mythic+ 10": (
            "~~100,000g~~ **80,000g** EU / ~~90,000g~~ **72,000g** US\n"
            f"🔥 Weekend, until <t:{ENDS_AT}:f>\n_A key in time_"
        ),
        "Plain": "**100,000g** EU\n_A key in time_",
    }
    assert backend.params[-1] == {"category": "MYTHIC_PLUS", "game_id": "g-1"}


async def test_a_bundle_shows_no_price_where_it_is_not_sold(fake_bot, backend):  # noqa: F811
    pack = {
        "description": "Two keys", "discount_type": "percentage", "discount_value": 10, "is_active": True,
        "required_boosters": 1,
    }
    backend.answers["/marketing/bundles"] = (200, {"bundles": [
        {**pack, "name": name, "price_eu": eu, "price_us": us, "price_kr": kr, "price_tw": tw}
        for name, eu, us, kr, tw in (
            ("Both", 80000, 1200000, 0, 0), ("One", 0, 72000, 0, 0), ("Neither", 0, 0, 0, 0), ("Asia", 0, 0, 70000, 60000),
        )
    ]})
    fake_bot.api_client = SimpleNamespace(session=fake_bot.shared_api._session)
    shown = []

    async def edit_message(*, embed, view):
        shown.append(embed)

    await ServiceCategoryView(ServicesCog(fake_bot), [*CATEGORIES, BUNDLES]).children[0].callback(
        SimpleNamespace(data={"values": ["BUNDLES"]}, response=AsyncMock(), edit_original_response=edit_message)
    )

    assert embed_fields(shown[0]) == {
        "Both (-10%)": "**80,000g** EU / **1,200,000g** US\n_Two keys_",
        "One (-10%)": "**72,000g** US\n_Two keys_",
        "Neither (-10%)": "Not sold in any region\n_Two keys_",
        "Asia (-10%)": "**70,000g** KR / **60,000g** TW\n_Two keys_",
    }


@pytest.fixture
def bundles_page(fake_bot, backend):  # noqa: F811
    """What /services shows of these bundles."""
    async def show(*bundles: dict):
        plain = {
            "description": "Two keys", "discount_type": "percentage", "discount_value": 10, "is_active": True,
            "price_eu": 80000, "price_us": 72000, "required_boosters": 1,
        }
        backend.answers["/marketing/bundles"] = (200, {"bundles": [{**plain, **bundle} for bundle in bundles]})
        fake_bot.api_client = SimpleNamespace(session=fake_bot.shared_api._session)
        shown = []

        async def edit_message(*, embed, view):
            shown.append(embed)

        await ServiceCategoryView(ServicesCog(fake_bot), [*CATEGORIES, BUNDLES]).children[0].callback(
            SimpleNamespace(data={"values": ["BUNDLES"]}, response=AsyncMock(), edit_original_response=edit_message)
        )
        return shown[0]
    return show


async def test_a_bundle_says_its_discount_in_gold_or_in_percentage(bundles_page):
    page = await bundles_page(
        {"name": "Gold", "discount_type": "flat", "discount_value": 20000}, {"name": "Percentage"},
    )

    assert list(embed_fields(page)) == ["Gold (-20,000g)", "Percentage (-10%)"]
    assert page.footer.text.startswith("Order them in Bundles, on https://app.test/services")  # they are a tab of it


@pytest.mark.parametrize("sold, bundle, shown", [
    (25, {"name": "Pack"}, 25), (26, {"name": "Pack"}, 25),
    # The longest that the API lets anybody write: they are over 6,000 characters before the 25th.
    (30, {"name": "W" * 100, "description": "Long " * 30, "required_boosters": 40, "discount_type": "flat",
          "discount_value": 999_999_999, "price_eu": 999_999_999, "price_us": 999_999_999}, None),
], ids=["as many as fit", "one more", "long ones"])
async def test_the_bundles_that_do_not_fit_are_on_the_web(bundles_page, sold, bundle, shown):
    """Discord refuses a message with more than 25 fields or 6,000 characters: nobody could see any of them."""
    page = await bundles_page(*({**bundle, "name": f"{n:02} {bundle['name']}"[:100]} for n in range(sold)))

    assert len(page.fields) == (shown or len(page.fields)) <= 25 and len(page) <= 6000
    assert [field.name[:2] for field in page.fields] == [f"{n:02}" for n in range(len(page.fields))]
    assert len(page.fields) > 20
    rest = f"These are the first {len(page.fields)} of {sold}. The others are on the website."
    assert (rest in page.description) == (len(page.fields) < sold)


@pytest.fixture
def services_page(fake_bot, sells):
    """What /services shows of a category with these services."""
    async def show(*services: dict):
        sells(*services)
        shown = []

        async def edit_message(*, embed, view):
            shown.append(embed)

        await ServiceCategoryView(ServicesCog(fake_bot), [*CATEGORIES, BUNDLES]).children[0].callback(
            SimpleNamespace(data={"values": ["MYTHIC_PLUS"]}, response=AsyncMock(), edit_original_response=edit_message)
        )
        return shown[0]
    return show


async def test_a_full_page_of_the_catalogue_fits_in_its_message(services_page):
    sale = {**ON_SALE, "sale": {**WEEKEND, "name": LONG_NAME}}

    page = await services_page(*(
        listed_service(name=f"Service number {n:02} of a raid", description="Long " * 30, **sale) for n in range(25)
    ))

    assert len(page) <= 6000  # the limit of Discord for an embed
    assert "🔥 The longest weekend of the whole season…, until" in page.fields[0].value


MOST = {f"{full}price_{region}": 999_999_999 for full in ("", "full_") for region in ("eu", "us", "kr", "tw")}


@pytest.mark.parametrize("sold, service, shown", [
    (25, {}, 25), (26, {}, 25), (60, {}, 25),
    # The longest that the API lets anybody write.
    (30, {"name": "W" * 100, "description": "Long " * 30, "required_boosters": 40, **MOST,
          "sale": {"name": LONG_NAME, "ends_at": ENDS}}, None),
], ids=["as many as fit", "one more", "many", "long ones"])
async def test_the_services_that_do_not_fit_are_on_the_web(services_page, sold, service, shown):
    """As the bundles: with one more than Discord takes, nobody could see any of the category."""
    page = await services_page(*(
        listed_service(**{**service, "name": f"{n:02} {service.get('name', 'Key')}"[:100]}) for n in range(sold)
    ))

    assert len(page.fields) == (shown or len(page.fields)) <= 25 and len(page) <= 6000
    assert [field.name[:2] for field in page.fields] == [f"{n:02}" for n in range(len(page.fields))]
    assert len(page.fields) > 10
    rest = f"These are the first {len(page.fields)} of {sold}. The others are on the website."
    assert (page.description == rest) == (len(page.fields) < sold)


@pytest.mark.parametrize("games", [2, 25, 26])
async def test_the_games_are_shown_with_and_without_a_description(fake_bot, backend, interact, games):  # noqa: F811
    """The API sends null for the one that has none, and nobody could see any service."""
    backend.answers["/games"] = (200, [
        {"id": f"g-{n}", "name": f"Game {n}", "subtitle": None, "description": "Dungeons and raids" if n == 0 else None}
        for n in range(games)
    ])
    fake_bot.api_client = SimpleNamespace(session=fake_bot.shared_api._session)
    event = interact()

    await ServicesCog.services.callback(ServicesCog(fake_bot), event)

    page = event.said[-1]["embed"]
    texts = list(embed_fields(page).items())
    assert texts[:2] == [("Game 0", "Dungeons and raids"), ("Game 1", "Browse services")] and len(texts) == min(games, 25)
    assert ("These are the first 25 of 26. The others are on the website." in page.description) == (games == 26)


# ------------------------------------------------------------------ /macro-export and /announce-prices


@pytest.fixture
def staff(fake_guild):
    """An admin runs the command in a channel. Tells what only they read, and what everybody does."""
    async def run(command, fake_bot):
        private, channel = [], FakeChannel(id=77, name="advertisers")

        async def defer(**kwargs):
            return None

        async def send(content=None, **kwargs):
            assert kwargs["ephemeral"]
            private.append(content or kwargs["embed"])

        await command.callback(MacroExportCog(fake_bot), SimpleNamespace(
            guild=fake_guild, channel=channel, user=FakeMember(1, "Admin", role_ids=(Config.ADMIN_ROLE_ID,)),
            response=SimpleNamespace(defer=defer), followup=SimpleNamespace(send=send),
        ))
        return private, channel.sent
    return run


def _macros(embed) -> list[str]:
    text = embed_fields(embed)["Code"].strip("`\n").removeprefix("[IBDiscord:1]")
    return [macro["macrotext"] for macro in json.loads(base64.b64decode(text))["macros"]]


NOTICE = (
    f"**Weekend** ends <t:{ENDS_AT}:f> (<t:{ENDS_AT}:R>)\n"
    "The macros keep the price of the sale, so export them again after that."
)


async def test_the_export_says_when_its_sales_end(fake_bot, sells, staff):
    sells(listed_service(**ON_SALE), listed_service(**RAID, **ON_SALE))

    (embed,), _ = await staff(MacroExportCog.macro_export, fake_bot)

    first, _ = _macros(embed)
    assert first == (
        "WTS [Mythic+] Mythic+ 10! EU: 80k / US: 72k. Fast & Safe! discord.gg/sNNhdhGRXB Whisper ..pname.. on ..realm..!"
    )
    assert embed_fields(embed)["Sales in These Prices"] == NOTICE  # once, though two services have it


@pytest.mark.parametrize("command", [MacroExportCog.macro_export, MacroExportCog.announce_prices], ids=lambda command: command.name)
async def test_the_name_of_a_service_goes_as_it_is(command, fake_bot, sells, staff):
    """The addon does not read the codes of JSON for a letter, and everybody in the chat of the game read Sueu00f1o."""
    sells(listed_service(name="Palacio del Sueño"), listed_service(name="Дворец Снов"))

    private, public = await staff(command, fake_bot)

    embed = private[0] if command is MacroExportCog.macro_export else public[0].embed
    text = base64.b64decode(embed_fields(embed)["Code"].strip("`\n").removeprefix("[IBDiscord:1]")).decode()
    assert "Palacio del Sueño" in text and "Дворец Снов" in text and "\\u" not in text


@pytest.mark.parametrize("name, goes", [("Raid...now", "Raid…now"), ("..(1)..", "…(1)…"), ("Mythic+ 10.5", "Mythic+ 10.5")])
async def test_the_name_of_a_service_is_only_text(name, goes, fake_bot, sells, staff):
    """Two dots are what a macro has around its variables."""
    sells(listed_service(name=name, category_name=name))

    (embed,), _ = await staff(MacroExportCog.macro_export, fake_bot)

    macro, = _macros(embed)
    assert macro.startswith(f"WTS [{goes}] {goes}! EU: ") and macro.endswith("Whisper ..pname.. on ..realm..!") and macro.count("..") == 4


NOWHERE = {"price_eu": 0, "full_price_eu": 0, "price_us": 0, "full_price_us": 0}


@pytest.mark.parametrize("command", [MacroExportCog.macro_export, MacroExportCog.announce_prices], ids=lambda command: command.name)
@pytest.mark.parametrize("service, prices", [
    ({}, "EU: 100k / US: 90k"),
    ({"price_us": 0, "full_price_us": 0}, "EU: 100k"),
    ({"price_eu": 0, "full_price_eu": 0}, "US: 90k"),
    ({**NOWHERE, **IN_ASIA}, "KR: 70k / TW: 60k"),
    ({**ON_SALE, "price_eu": 0}, "EU: 0g / US: 72k"),  # it is sold there, and the sale takes the whole price off
], ids=["everywhere", "only in Europe", "only in America", "only in Asia", "free in a sale"])
async def test_a_region_where_it_is_not_sold_has_no_price(fake_bot, sells, staff, command, service, prices):
    """It said "EU: 0g", and somebody pasted it in the chat of the game."""
    sells(listed_service(**service))

    private, channel = await staff(command, fake_bot)

    (macro,) = _macros(channel[0].embed if channel else private[0])
    assert macro == (
        f"WTS [Mythic+] Mythic+ 10! {prices}. Fast & Safe! discord.gg/sNNhdhGRXB Whisper ..pname.. on ..realm..!"
    )


@pytest.mark.parametrize("command", [MacroExportCog.macro_export, MacroExportCog.announce_prices], ids=lambda command: command.name)
async def test_a_service_that_is_sold_nowhere_is_not_announced(fake_bot, sells, staff, command):
    sells(listed_service(**NOWHERE, sale={**WEEKEND, "name": "Of nothing"}), listed_service(**RAID))

    private, channel = await staff(command, fake_bot)

    embed = channel[0].embed if channel else private[0]
    assert ["Heroic Raid" in macro for macro in _macros(embed)] == [True]
    assert embed.description.startswith("1 macro, ")
    assert "Of nothing" not in str([message if isinstance(message, str) else message.to_dict() for message in private])

    sells(listed_service(**NOWHERE))
    private, channel = await staff(command, fake_bot)
    assert (private, channel) == (["Nothing is sold now."], [])


async def test_the_export_names_the_first_sales_to_end_and_counts_the_rest(fake_bot, sells, staff):
    sells(*(
        listed_service(id=f"s-{n}", **{**ON_SALE, "sale": {"name": f"{n} {LONG_NAME}"[:100], "ends_at": f"2099-12-2{n}T10:00:00"}})
        for n in range(7)
    ))

    (embed,), _ = await staff(MacroExportCog.macro_export, fake_bot)

    notice = embed_fields(embed)["Sales in These Prices"]
    assert [line[2] for line in notice.split("\n")[:5]] == ["0", "1", "2", "3", "4"]
    assert "\nAnd 2 more that end later.\n" in notice
    assert len(notice) <= 1024  # the limit of Discord for a field


@pytest.mark.parametrize("command", [MacroExportCog.macro_export, MacroExportCog.announce_prices], ids=lambda command: command.name)
@pytest.mark.parametrize("services, in_a_file", [(1, False), (2, False), (3, True), (5, True), (60, True)])
async def test_the_text_to_import_goes_in_a_file_when_it_does_not_fit(fake_bot, sells, fake_guild, command, services, in_a_file):
    """A field takes 1,024 characters. Discord refused the message, and whoever asked for it saw nothing."""
    sells(*(listed_service(id=f"s-{n}", name=f"Mythic+ {n}") for n in range(services)))
    private, channel = [], FakeChannel(id=77, name="advertisers")

    async def defer(**kwargs):
        return None

    async def send(content=None, **kwargs):
        private.append(kwargs)

    await command.callback(MacroExportCog(fake_bot), SimpleNamespace(
        guild=fake_guild, channel=channel, user=FakeMember(1, "Admin", role_ids=(Config.ADMIN_ROLE_ID,)),
        response=SimpleNamespace(defer=defer), followup=SimpleNamespace(send=send),
    ))

    message = channel.sent[0].sent_with if channel.sent else private[0]
    assert all(len(field.value) <= 1024 for field in message["embed"].fields)
    assert ("file" in message) == in_a_file
    if in_a_file:
        assert embed_fields(message["embed"])["Code"] == "It is too long for a message: it is in the file."
        text = message["file"].fp.read().decode().removeprefix("[IBDiscord:1]")
        macros = [macro["macrotext"] for macro in json.loads(base64.b64decode(text))["macros"]]
    else:
        macros = _macros(message["embed"])
    assert [macro.split("!")[0] for macro in macros] == [f"WTS [Mythic+] Mythic+ {n}" for n in range(services)]


async def test_the_announcement_says_it_only_to_who_posts_it(fake_bot, sells, staff):
    sells(listed_service(**ON_SALE))

    private, (posted,) = await staff(MacroExportCog.announce_prices, fake_bot)

    assert private == [f"The price list is posted.\n\n{NOTICE}"]
    assert "Weekend" not in str(posted.embed.to_dict())
    assert "EU: 80k" in _macros(posted.embed)[0]


async def test_without_sales_both_say_what_they_did_before(fake_bot, sells, staff):
    sells(listed_service())

    (embed,), _ = await staff(MacroExportCog.macro_export, fake_bot)
    private, _ = await staff(MacroExportCog.announce_prices, fake_bot)

    assert list(embed_fields(embed)) == ["What to Do", "Code"]
    assert private == ["The price list is posted."]


@pytest.mark.parametrize("gold, text", [
    (500, "500g"), (50000, "50k"), (46500, "46.5k"), (46555, "46.555k"), (999999, "999.999k"),
    (1000000, "1.0M"), (1200000, "1.2M"), (2115000, "2.115M"), (12000000, "12.0M"),
])
def test_the_macros_never_announce_another_price(gold, text):
    """A sale leaves amounts that are not round. 46,500 was announced as 46k."""
    assert _format_gold(gold) == text
