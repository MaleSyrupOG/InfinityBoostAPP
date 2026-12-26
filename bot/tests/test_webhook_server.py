"""The door of the bot's webhook server: every request comes from the backend, or from nobody we know."""
import json
from types import SimpleNamespace

import pytest
from aiohttp import web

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
