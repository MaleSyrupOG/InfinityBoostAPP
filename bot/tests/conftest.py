"""Fixtures for the bot tests: a real cog and a real roll view over fake Discord objects."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

BOT_DIR = Path(__file__).resolve().parents[1]
if str(BOT_DIR) not in sys.path:
    sys.path.insert(0, str(BOT_DIR))

from discord.ext import tasks  # noqa: E402

from cogs import tickets  # noqa: E402
from config import Config  # noqa: E402
from tests.fakes import (  # noqa: E402
    FakeAPI, FakeBot, FakeChannel, FakeGuild, FakeMember, FakeMessage, FakeRole, iso_in,
)

REAL_SLEEP = asyncio.sleep

CONFIG_VALUES = {
    "GUILD_ID": 1,
    "ORDER_CHANNEL_ID": 10,
    "TICKET_CATEGORY_ID": 20,
    "WFPAYMENT_CATEGORY_ID": 30,
    "ADMIN_ROLE_ID": 40,
    "BOOSTER_ROLE_ID": 50,
    "FRONTEND_URL": "https://app.test",
}


@pytest.fixture(autouse=True)
def bot_config(monkeypatch):
    """Config values are class attributes read at import: pin them for every test."""
    for name, value in CONFIG_VALUES.items():
        monkeypatch.setattr(Config, name, value)
    return CONFIG_VALUES


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    """The bot pauses 20-60 s in several paths. Return at once and record what was asked.

    This also replaces asyncio.sleep inside the tests, where it only yields one
    loop turn: to let a background task finish, await the task itself (or use
    REAL_SLEEP).
    """
    delays: list[float] = []

    async def instant(delay, *args, **kwargs):
        delays.append(delay)
        await REAL_SLEEP(0)

    monkeypatch.setattr(asyncio, "sleep", instant)
    return delays


@pytest.fixture
def fake_api() -> FakeAPI:
    return FakeAPI()


@pytest.fixture
def orders_channel() -> FakeChannel:
    return FakeChannel(id=CONFIG_VALUES["ORDER_CHANNEL_ID"], name="orders")


@pytest.fixture
def booster_member() -> FakeMember:
    return FakeMember(111, "Ana", role_ids=(CONFIG_VALUES["BOOSTER_ROLE_ID"],))


@pytest.fixture
def customer_member() -> FakeMember:
    return FakeMember(222, "Customer")


@pytest.fixture
def fake_guild(orders_channel, booster_member, customer_member) -> FakeGuild:
    return FakeGuild(
        channels=(orders_channel, FakeChannel(id=CONFIG_VALUES["TICKET_CATEGORY_ID"], name="Tickets")),
        members=(booster_member, customer_member),
        roles=(
            FakeRole(CONFIG_VALUES["ADMIN_ROLE_ID"], "Admin"),
            FakeRole(CONFIG_VALUES["BOOSTER_ROLE_ID"], "Booster"),
        ),
        id=CONFIG_VALUES["GUILD_ID"],
    )


@pytest.fixture
def fake_bot(fake_api, fake_guild) -> FakeBot:
    return FakeBot(fake_api, fake_guild)


@pytest.fixture
def make_order():
    """A solo order as the bot API lists it (GET /bot/orders), open for rolling by default."""
    def build(**overrides) -> dict:
        order = {
            "id": "00000000-0000-0000-0000-000000000001",
            "order_number": "WOW-0001",
            "status": "rolling",
            "service_name": "Mythic+ 10",
            "public_name": "Mythic+ 10",
            "region": "eu",
            "faction": "horde",
            "total_gold": 100000,
            "gold_paid": 100000,
            "character_name": "Thrall",
            "character_realm": "Draenor",
            "customer_discord_id": "222",
            "booster_id": None,
            "booster_discord_id": None,
            "discord_channel_id": None,
            "required_boosters": 1,
            "booster_earnings": 65000,
            "roll_ends_at": None,
            "pending_acceptance": False,
            "invitation_expires_at": None,
            "created_at": iso_in(-3600),
        }
        order.update(overrides)
        return order
    return build


@pytest.fixture
def booster_cog(fake_bot, monkeypatch):
    """A real BoosterCog. Its __init__ starts three tasks.loop (tickets.py:861-863):
    Loop.start is neutralised so nothing polls in the background; a test runs one
    pass with ``await cog.check_orders_task.coro(cog)``."""
    monkeypatch.setattr(tasks.Loop, "start", lambda self, *args, **kwargs: None)
    cog = tickets.BoosterCog(fake_bot)
    fake_bot.cogs["BoosterCog"] = cog
    return cog


@pytest.fixture
def make_roll_view(fake_bot, booster_cog):
    """A real OrderRollView. discord.ui.View needs a running loop, so call this
    inside an async test, never at import or in a sync test."""
    def build(order: dict):
        view = tickets.OrderRollView(fake_bot, order)
        view.message = FakeMessage(author=fake_bot.user)
        booster_cog._active_roll_views[order["order_number"]] = view
        return view
    return build
