"""The webhook that tells the bot about a roll or a team change made on the web."""
import json
from types import SimpleNamespace

import pytest

import webhook_handlers
from config import Config


@pytest.fixture
def send(monkeypatch, fake_bot):
    """Post a payload to the handler the way the backend does."""
    monkeypatch.setattr(webhook_handlers, "_bot", fake_bot)
    monkeypatch.setattr(Config, "BOT_API_KEY", "test-key")

    async def post(**payload):
        async def body():
            return {"order_number": "WOW-0001", **payload}

        response = await webhook_handlers.handle_team_update(
            SimpleNamespace(headers={"X-Bot-Key": "test-key"}, json=body)
        )
        return response.status, json.loads(response.body)

    return post


@pytest.fixture
def handled(booster_cog, fake_bot):
    """Both cogs, recording what the webhook hands over to them."""
    calls = []

    async def sync_roll(number):
        calls.append(("roll", number))

    async def apply_web_change(number, action, data):
        calls.append((action, number))

    booster_cog.sync_roll = sync_roll
    fake_bot.cogs["RecruitmentCog"] = SimpleNamespace(apply_web_change=apply_web_change)
    return calls


@pytest.mark.parametrize("action", ["roll", "invite"])
async def test_a_web_change_reaches_its_cog(send, handled, action):
    assert await send(action=action) == (200, {"success": True})
    assert handled == [(action, "WOW-0001")]


@pytest.mark.parametrize("action", ["roll", "invite"])
async def test_a_web_change_is_not_accepted_without_the_discord_server(
    send, handled, monkeypatch, fake_bot, action,
):
    monkeypatch.setattr(fake_bot, "get_guild", lambda guild_id: None)

    assert await send(action=action) == (503, {"error": "Discord is not available"})
    assert handled == []


@pytest.mark.parametrize("action, cog", [("roll", "BoosterCog"), ("invite", "RecruitmentCog")])
async def test_a_web_change_is_not_accepted_without_its_cog(send, handled, fake_bot, action, cog):
    del fake_bot.cogs[cog]

    assert await send(action=action) == (503, {"error": "Discord is not available"})
    assert handled == []
