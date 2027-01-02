"""Before paying, the customer reads that a team does the service and that the price is for all of it."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from cogs.orders import OrdersCog
from cogs.services import BUNDLES, ServiceCategoryView, ServicesCog
from tests.fakes import CATEGORIES, embed_fields, listed_service
from tests.test_sales import LONG_NAME, ON_SALE, WEEKEND, open_menu, sells  # noqa: F401  fixtures
from tests.test_schedule import THRALL, backend, interact, open_form, send_form, tickets_opened  # noqa: F401  fixtures

both_commands = pytest.mark.parametrize("command", [OrdersCog.create_order, OrdersCog.schedule_boost])
FOOTER = "Use /order to order"
DISCOUNT = "If your loyalty tier has a discount, it comes off when you order"
WHOLE_TEAM = "Team prices are for the whole team"


@pytest.fixture
def catalogue(fake_bot):
    """What /services shows for a category."""
    async def show(category="RAID"):
        shown = []

        async def edit_message(*, embed, view):
            shown.append(embed)

        await ServiceCategoryView(ServicesCog(fake_bot), [*CATEGORIES, BUNDLES]).children[0].callback(
            SimpleNamespace(data={"values": [category]}, response=AsyncMock(), edit_original_response=edit_message)
        )
        return shown[0]
    return show


@both_commands
@pytest.mark.parametrize("name, boosters, label", [
    ("Heroic Raid", 10, "Heroic Raid · Team of 10"),
    ("Mythic+ 10", 1, "Mythic+ 10"),
    ("R" * 100, 40, "R" * 87 + " · Team of 40"),  # a label takes 100 characters: the name is the one that is cut
], ids=["team", "one booster", "long name"])
async def test_the_menu_says_the_team(sells, open_menu, command, name, boosters, label):  # noqa: F811
    sells(listed_service(name=name, required_boosters=boosters))

    menu, _ = await open_menu(command)

    assert menu.children[0].options[0].label == label


@both_commands
@pytest.mark.parametrize("boosters, team", [
    (5, "5 boosters · the total is for the whole team"), (1, None),
], ids=["team", "one booster"])
async def test_the_confirmation_says_the_team(
    sells, open_form, backend, interact, tickets_opened, command, boosters, team,  # noqa: F811
):
    sells(listed_service(required_boosters=boosters))
    form = await open_form(command)
    backend.answers["/bot/orders"] = (
        200, {"order_number": "WOW-0001", "total_gold": 100000, "required_boosters": boosters},
    )
    when = {"schedule_time": "2090-01-01 20:00"} if form.schedule_time else {}

    message, _ = await send_form(form, interact(), **THRALL, **when)

    assert embed_fields(message["embed"]).get("Team") == team


async def test_the_catalogue_says_the_team(sells, catalogue):  # noqa: F811
    sells(listed_service(name="Heroic Raid", required_boosters=10), listed_service(name="Plain"))

    page = await catalogue()

    assert list(embed_fields(page)) == ["Heroic Raid · Team of 10", "Plain"]
    assert page.footer.text == f"{FOOTER} · {WHOLE_TEAM} · {DISCOUNT}"


async def test_a_page_without_teams_does_not_mention_them(sells, catalogue):  # noqa: F811
    sells(listed_service())

    assert (await catalogue()).footer.text == f"{FOOTER} · {DISCOUNT}"


async def test_a_bundle_says_its_team(fake_bot, backend, catalogue):  # noqa: F811
    pack = {
        "description": "Two runs", "discount_type": "percentage", "discount_value": 10, "price_eu": 80000,
        "price_us": 80000, "is_active": True,
    }
    backend.answers["/marketing/bundles"] = (200, {"bundles": [
        {**pack, "name": "Raids", "required_boosters": 5}, {**pack, "name": "Keys", "required_boosters": 1},
    ]})
    fake_bot.api_client = SimpleNamespace(session=fake_bot.shared_api._session)

    page = await catalogue("BUNDLES")

    assert list(embed_fields(page)) == ["Raids (-10%) · Team of 5", "Keys (-10%)"]
    assert WHOLE_TEAM in page.footer.text


async def test_a_full_page_of_teams_fits_in_its_message(sells, catalogue):  # noqa: F811
    sale = {**ON_SALE, "sale": {**WEEKEND, "name": LONG_NAME}, "required_boosters": 40}
    sells(*(listed_service(name=f"Service number {n:02} of a raid", description="Long " * 30, **sale) for n in range(25)))

    page = await catalogue()

    assert len(page) <= 6000  # the limit of Discord for an embed
    assert "Team of 40" in page.fields[24].name
