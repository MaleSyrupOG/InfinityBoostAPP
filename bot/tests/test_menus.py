"""The menus of Discord show everything that there is, and a slow API does not break them.

Discord takes 25 options in a menu, and waits three seconds for the first answer to a click: after that, whoever clicked reads
that the interaction failed. So the answer goes first, and then the bot asks the API.
"""
from types import SimpleNamespace

import pytest

from cogs.admin import AdminCog
from cogs.applications import AdvertiserApplicationsCog, ApplicationsCog
from cogs.orders import CreateOrderView, GameSelectForOrderView, OrdersCog
from cogs.services import BUNDLES, GameSelectView, ServiceCategoryView, ServicesCog
from tests.fakes import CATEGORIES, FakeReply, listed_service

GAMES = [{"id": f"g-{n}", "name": f"Game {n}"} for n in range(30)]


@pytest.fixture
def slow(fake_bot, fake_api):
    """What happened, in order: the first answer to Discord and each question to the API. And what was shown in the end."""
    happened, shown = [], []

    def asked(answer):
        def ask(*args, **kwargs):
            happened.append("asked")
            return answer
        return ask

    fake_api.responses |= {
        "fetch_games": asked(GAMES), "fetch_services": asked([listed_service()]), "fetch_categories": asked(CATEGORIES),
        "applications_of": asked({kind: {"state": "open"} for kind in ("booster", "advertiser")}), "get_advertiser_rates": asked(""),
        "get_booster_rate": asked(""),
        "get_order": asked({"booster_discord_id": "111", "customer_discord_id": "222", "booster_earnings": 65000}),
        "get_group": asked(None), "get_transactions": asked({"boosters_earn": 65000, "transactions": []}), "create_transaction": asked({"transaction_id": "t-1", "gold_paid": 5000, "total_gold": 9000}),
        "get_gold": asked({
            "order_number": "WOW-0001", "status": "pending", "service_name": "Mythic+ 10", "character_name": "Thrall",
            "character_realm": "Draenor", "total_gold": 9000, "gold_paid": 0, "code": "PAY-ABC123", "refund": None, "customer_discord_id": "222",
        }),
    }
    fake_bot.applications_api = fake_api
    fake_bot.api_client = SimpleNamespace(session=SimpleNamespace(
        get=lambda url, **kwargs: FakeReply(200, asked(GAMES if url == "/games" else {"bundles": []})()),
    ))

    async def defer(**kwargs):
        happened.append("answered")

    async def answer(*args, **message):
        happened.append("answered")
        shown.append(message)

    async def show(*args, **message):
        shown.append(message)

    event = SimpleNamespace(
        user=SimpleNamespace(id=222, display_name="Boss"), data={}, edit_original_response=show, followup=SimpleNamespace(send=show),
        response=SimpleNamespace(defer=defer, send_message=answer, edit_message=answer),
    )
    return SimpleNamespace(event=event, happened=happened, shown=shown, bot=fake_bot, orders=OrdersCog(fake_bot))


def _choose(menu, value: str):
    async def click(slow):
        slow.event.data = {"values": [value]}
        await menu(slow).children[0].callback(slow.event)
    return click


WAYS = {
    "/order": lambda slow: OrdersCog.create_order.callback(slow.orders, slow.event),
    "/schedule": lambda slow: OrdersCog.schedule_boost.callback(slow.orders, slow.event),
    "Browse Services": lambda slow: CreateOrderView(slow.orders).create_order_button.callback(slow.event),
    "the game of an order": _choose(lambda slow: GameSelectForOrderView(slow.orders, GAMES[:2]), "g-1"),
    "/services": lambda slow: ServicesCog.services.callback(ServicesCog(slow.bot), slow.event),
    "the game of /services": _choose(lambda slow: GameSelectView(ServicesCog(slow.bot), GAMES[:2]), "g-1"),
    "a category": _choose(lambda slow: ServiceCategoryView(ServicesCog(slow.bot), CATEGORIES), "MYTHIC_PLUS"),
    "the bundles": _choose(lambda slow: ServiceCategoryView(ServicesCog(slow.bot), [*CATEGORIES, BUNDLES]), "BUNDLES"),
    "/apply-booster": lambda slow: ApplicationsCog.apply_booster.callback(ApplicationsCog(slow.bot), slow.event),
    "/apply-advertiser": lambda slow: AdvertiserApplicationsCog.apply_advertiser.callback(
        AdvertiserApplicationsCog(slow.bot), slow.event),
    # They write down gold: an admin who reads that it failed does it again
    "/admin confirm": lambda slow: AdminCog.confirm_payment.callback(AdminCog(slow.bot), slow.event, *PAID),
    "/admin payout": lambda slow: AdminCog.record_payout.callback(AdminCog(slow.bot), slow.event, *PAID),
}
PAID = ("WOW-0001", 5000, "Bank", "Draenor")


@pytest.mark.parametrize("way", WAYS)
async def test_discord_has_its_answer_before_the_api_is_asked(way, slow):
    await WAYS[way](slow)

    assert slow.happened[0] == "answered" and "asked" in slow.happened and slow.happened.count("answered") == 1
    assert len(slow.shown) == 1 and slow.shown[0]["embed"] is not None


async def test_a_game_without_services_says_so(slow, fake_api):
    fake_api.responses["fetch_services"] = []

    await WAYS["the game of an order"](slow)

    message, = slow.shown
    assert message == {"content": "Nothing is sold here now. Ask for what you need with `/ticket`.", "embed": None, "view": None}


# ------------------------------------------------------------------------------- more games than a menu takes


async def _turn(menu, label: str) -> None:
    """Press Previous or Next."""
    async def edit_message(*, view):
        assert view is menu
    button = next(one for one in menu.children if getattr(one, "label", None) == label)
    assert not button.disabled
    await button.callback(SimpleNamespace(response=SimpleNamespace(edit_message=edit_message)))


@pytest.mark.parametrize("way", ["/order", "/schedule", "Browse Services", "/services"])
async def test_every_game_can_be_chosen(way, slow):
    """The ones after the 25th were not there, and nothing said it."""
    await WAYS[way](slow)
    menu = slow.shown[0]["view"]

    pages = []
    for turn in (None, "Next", "Previous"):
        if turn:
            await _turn(menu, turn)
        pages.append(([option.value for option in menu.children[0].options], menu.children[0].placeholder))

    first, second = [game["id"] for game in GAMES[:25]], [game["id"] for game in GAMES[25:]]
    assert pages == [
        (first, "Choose a game... (1-25 of 30)"), (second, "Choose a game... (26-30 of 30)"),
        (first, "Choose a game... (1-25 of 30)"),
    ]


async def test_with_a_few_games_there_is_nothing_to_turn(slow, fake_api):
    fake_api.responses["fetch_games"] = GAMES[:25]

    await WAYS["/order"](slow)

    menu = slow.shown[0]["view"]
    assert len(menu.children) == 1 and menu.children[0].placeholder == "Choose a game..."
