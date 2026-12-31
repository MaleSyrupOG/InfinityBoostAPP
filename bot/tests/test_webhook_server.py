"""The door of the bot's webhook server: every request comes from the backend, or from nobody we know."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

import main
import webhook_handlers
import webhook_server
from config import Config


@pytest.fixture
def knock(monkeypatch):
    """Ask from one address, with two requests a minute allowed. Tells the status of the answer."""
    monkeypatch.setattr(Config, "BOT_API_KEY", "test-key")
    monkeypatch.setattr(webhook_server, "_webhook_rate_limiter", webhook_server.WebhookRateLimiter(max_requests=2))

    async def handler(request):
        return web.json_response({"success": True})

    async def ask(key=None):
        request = SimpleNamespace(remote="10.0.0.2", headers={"X-Bot-Key": key} if key else {})
        response = await webhook_server.rate_limit_middleware(request, handler)
        assert json.loads(response.body) == (
            {"success": True} if response.status == 200 else {"error": "Rate limit exceeded"}
        )
        return response.status

    return ask


async def test_the_notices_of_the_backend_are_not_rationed(knock):
    """They all come from one address, and every roll is one: over the limit the state would be lost."""
    assert [await knock(key="test-key") for _ in range(5)] == [200] * 5


@pytest.mark.parametrize("key", [None, "wrong", "clé"])
async def test_a_stranger_is_rationed(knock, key):
    assert [await knock(key=key) for _ in range(4)] == [200, 200, 429, 429]
    # The backend still gets through from the same address.
    assert await knock(key="test-key") == 200


@pytest.mark.parametrize("in_discord", [True, False])
async def test_it_says_if_it_is_in_discord(in_discord, monkeypatch):
    """It works for Docker while it answers. The monitoring reads the rest: out of Discord nobody hears it."""
    monkeypatch.setattr(webhook_handlers, "_bot", SimpleNamespace(in_discord=in_discord))

    async with TestClient(TestServer(webhook_server.create_webhook_app())) as client:
        answer = await client.get("/health")
        assert (answer.status, await answer.json()) == (200, {"status": "ok", "discord": in_discord})


async def test_it_knows_when_it_leaves_discord_and_when_it_is_back(monkeypatch):
    monkeypatch.setattr(main.bot, "in_discord", False)
    monkeypatch.setattr(main.bot, "change_presence", _nothing)
    monkeypatch.setattr(type(main.bot), "user", "the bot")

    seen = []
    for event in ("on_ready", "on_disconnect", "on_resumed", "on_disconnect"):
        await getattr(main.bot, event)()
        seen.append(main.bot.in_discord)

    assert seen == [True, False, True, False]


async def _nothing(**_):
    pass


def test_it_starts_without_a_key_of_the_database(monkeypatch):
    """It asks the API for everything, so it has neither the address of the database nor what opens it."""
    monkeypatch.setattr(Config, "BOT_TOKEN", "a token")
    monkeypatch.setattr(Config, "BOT_API_KEY", "a key")

    Config.validate()

    assert not hasattr(Config, "DATABASE_URL")
    installed = {line.partition("==")[0] for line in (Path(webhook_server.__file__).parent / "requirements.txt").read_text().splitlines()}
    assert "discord-py" in installed and not {"sqlalchemy", "asyncpg", "pytest"} & installed
