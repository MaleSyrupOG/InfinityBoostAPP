"""The webhook that tells the bot about a team change made on the web."""
import json
from types import SimpleNamespace

import pytest
from aiohttp import web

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
def handled(fake_bot):
    """The cog of the groups, recording what the webhook hands over to it."""
    calls = []

    async def apply_web_change(number, action, data):
        calls.append((action, number))

    fake_bot.cogs["RecruitmentCog"] = SimpleNamespace(apply_web_change=apply_web_change)
    return calls


async def test_a_web_change_reaches_the_group(send, handled):
    assert await send(action="invite") == (200, {"success": True})
    assert handled == [("invite", "WOW-0001")]


@pytest.mark.parametrize("missing", ["guild", "cog"])
async def test_a_web_change_is_not_accepted_when_discord_is_not_there(
    missing, send, handled, monkeypatch, fake_bot,
):
    if missing == "guild":
        monkeypatch.setattr(fake_bot, "get_guild", lambda guild_id: None)
    else:
        del fake_bot.cogs["RecruitmentCog"]

    assert await send(action="invite") == (503, {"error": "Discord is not available"})
    assert handled == []


@pytest.mark.parametrize("payload", [{}, {"action": "invite", "order_number": None}])
async def test_a_change_without_its_action_or_its_order_is_refused(payload, send, handled):
    # Without an action this used to mean a roll. Rolls have their own webhook, with the whole round.
    with pytest.raises(web.HTTPBadRequest):
        await send(**payload)
    assert handled == []
