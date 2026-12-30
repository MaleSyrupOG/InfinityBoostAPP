"""What the web needs to wait for the API when it asks for too much. It is on another domain, and a browser hides from it every
header that the API does not name."""

import pytest

from app.middleware import BoundedRateLimiter

pytestmark = pytest.mark.asyncio(loop_scope="session")

WEB = "https://infinityboost.me"


async def test_the_web_can_read_when_to_ask_again(client, monkeypatch):
    await client.get("/health")  # the first request makes the limiter
    monkeypatch.setattr(BoundedRateLimiter.get_instance(), "requests_per_minute", 1)

    answers = [await client.get("/auth/me", headers={"Origin": WEB}) for _ in range(2)]

    assert [one.status_code for one in answers] == [401, 429]
    assert answers[1].headers["Retry-After"] == "60"
    assert answers[1].headers["Access-Control-Allow-Origin"] == WEB
    assert answers[1].headers.get("Access-Control-Expose-Headers") == "Retry-After"
