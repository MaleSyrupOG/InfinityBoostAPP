"""What happens when somebody asks for too much.

Covers:
- What the web needs to wait for the API. It is on another domain, and a browser hides from it every header that the API does not name
- The bot is one address for the whole server: gold that goes back from Discord counts for whoever uses the command
- Every address has the same limit in every path. Only who brings the key of the bot has none, wherever they ask
- A key is right or wrong, whatever its letters are, and that is looked at in one place
"""

from pathlib import Path

import pytest
from fastapi.routing import APIRoute

import app as package
from app.config import get_settings
from app.main import app
from app.middleware import BoundedRateLimiter, is_bot_key
from app.models.order import OrderStatus
from app.models.user import UserRole
from app.permissions import MANAGE_PAYMENTS
from tests.test_friend_reward import account, bought  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

WEB = "https://infinityboost.me"


async def test_the_web_can_read_when_to_ask_again(client, monkeypatch):
    await client.get("/no-page")  # the first request makes the limiter
    monkeypatch.setattr(BoundedRateLimiter.get_instance(), "requests_per_minute", 1)
    BoundedRateLimiter.get_instance().requests.clear()

    answers = [await client.get("/auth/me", headers={"Origin": WEB}) for _ in range(2)]

    assert [one.status_code for one in answers] == [401, 429]
    assert answers[1].headers["Retry-After"] == "60"
    assert answers[1].headers["Access-Control-Allow-Origin"] == WEB
    assert answers[1].headers.get("Access-Control-Expose-Headers") == "Retry-After"


async def test_a_raid_run_of_eight_seats_is_given_back_from_discord_without_waiting(account, bought, bot_client):  # noqa: F811
    """An admin sends eight, and eight customers say that they have theirs."""
    for number in range(8):
        customer = await account(f"Seat {number}")
        order = await bought(customer, status=OrderStatus.CANCELLED, booster_id=None, started_at=None)
        sent = await bot_client.post(f"/bot/orders/{order.order_number}/refund/send", json={"amount": order.total_gold})
        assert sent.status_code == 200, (number, sent.text)
        got = await bot_client.post(
            f"/bot/orders/{order.order_number}/refund/confirm", json={"discord_id": customer.discord_id, "code": sent.json()["code"]},
        )
        assert (got.status_code, got.json()["status"]) == (200, "refunded"), (number, got.text)


@pytest.mark.parametrize("what", ["send", "confirm"])
async def test_each_person_of_the_server_has_a_limit_of_their_own(what, account, bot_client):  # noqa: F811
    """Whoever tries codes waits, and nobody else does. No order has this number: only the limit answers something else."""
    ana, leo = [await account(name, role=UserRole.ADMIN, roles=["customer", "admin"], admin_permissions=[MANAGE_PAYMENTS]) for name in ("Ana", "Leo")]

    async def tries(who) -> int:
        body = {"amount": 5} if what == "send" else {"discord_id": who.discord_id, "code": "REF-0123456789AB"}
        answer = await bot_client.post(f"/bot/orders/WOW-NONE/refund/{what}", json=body, params={"admin_discord_id": who.discord_id})
        return answer.status_code

    assert [await tries(ana) for _ in range(12)] == [404] * 10 + [429] * 2
    assert await tries(leo) == 404


# -------------------------------------------------------------------------------------------- who has no limit


KEY = get_settings().bot_api_key
WITH_AN_ACCENT = [(b"X-Bot-Key", b"\xe9" + KEY.encode())]


@pytest.fixture
async def three_a_minute(client, monkeypatch):
    await client.get("/no-page")
    limiter = BoundedRateLimiter.get_instance()
    monkeypatch.setattr(limiter, "requests_per_minute", 3)
    limiter.requests.clear()


async def _asks(client, method: str, path: str, headers=None) -> list[int]:
    return [(await client.request(method, path, headers=headers)).status_code for _ in range(5)]


@pytest.mark.parametrize("method, path, answer", [
    ("GET", "/health", 200), ("GET", "/healthy", 404), ("GET", "/metrics", 401), ("GET", "/bot/orders/WOW-1", 401), ("POST", "/bot/nothing", 404),
    ("GET", "/webhook/nothing", 404),
])
async def test_every_path_has_the_limit_of_everybody(method, path, answer, client, three_a_minute):
    assert await _asks(client, method, path) == [answer] * 3 + [429] * 2


@pytest.mark.parametrize("headers", [{"X-Bot-Key": "wrong"}, {"X-Bot-Key": ""}, WITH_AN_ACCENT, {"Authorization": f"Bearer {KEY}"}], ids=[
    "another one", "empty", "with an accent", "where the monitoring brings it",
])
async def test_a_wrong_key_is_no_key(headers, client, three_a_minute):
    assert await _asks(client, "GET", "/bot/orders/WOW-1", headers) == [401] * 3 + [429] * 2


@pytest.mark.parametrize("path, answer", [("/bot/orders/WOW-NONE", 404), ("/booster-payments/bot/nothing", 404), ("/no-page", 404)])
async def test_the_bot_is_never_stopped(path, answer, bot_client, client, three_a_minute):
    """Nor does it use up what its address has."""
    assert await _asks(bot_client, "GET", path) == [answer] * 5
    assert await _asks(client, "GET", "/no-page") == [404] * 3 + [429] * 2


async def test_neither_is_the_monitoring(client, three_a_minute):
    """With its key where Prometheus writes it. Only there: it is no key for the rest."""
    bearer = {"Authorization": f"Bearer {KEY}"}

    assert await _asks(client, "GET", "/metrics", bearer) == [200] * 5
    assert await _asks(client, "GET", "/metrics", {"Authorization": f"Bearer {KEY}x"}) == [401] * 3 + [429] * 2


# ------------------------------------------------------------------------------------------------- what a key is


async def test_a_key_is_the_one_of_now_or_the_one_of_before(monkeypatch):
    settings = get_settings()
    assert [is_bot_key(one) for one in (KEY, KEY + "x", KEY[:-1], "", None, "\xe9", "ñandú")] == [True] + [False] * 6

    monkeypatch.setattr(settings, "previous_bot_api_key", "the-one-before")
    assert is_bot_key("the-one-before") and is_bot_key(KEY)
    monkeypatch.setattr(settings, "bot_api_key", "")
    assert not is_bot_key("")


ONLY_THE_BOT = sorted({
    (method, route.path) for route in app.routes if isinstance(route, APIRoute) and (
        "/bot/" in route.path or route.path.endswith("/mark-cancellation-dm-sent")) for method in route.methods
})


async def test_every_route_of_the_bot_reads_a_key_with_an_accent_as_a_wrong_one(client, monkeypatch):
    """What each route needs besides is not sent: one that does not look at the key first says something else."""
    monkeypatch.setattr(get_settings(), "previous_bot_api_key", "the-one-before")
    assert len(ONLY_THE_BOT) > 80
    answers = {}
    for method, path in ONLY_THE_BOT:
        asked = await client.request(method, path.replace("{", "").replace("}", ""), headers=WITH_AN_ACCENT)
        answers[method, path] = asked.status_code
    assert {route: status for route, status in answers.items() if status != 401} == {}
    assert (await client.get("/metrics", headers=[(b"Authorization", b"Bearer \xe9")])).status_code == 401


async def test_the_key_is_compared_in_one_place():
    comparing = {
        path.relative_to(Path(package.__file__).parent).as_posix(): text.count("bot_api_key")
        for path in Path(package.__file__).parent.rglob("*.py")
        if "compare_digest" in (text := path.read_text(encoding="utf-8")) and "bot_api_key" in text
    }
    assert list(comparing) == ["middleware.py"]
