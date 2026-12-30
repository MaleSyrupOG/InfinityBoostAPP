"""What happens when somebody asks for too much.

Covers:
- What the web needs to wait for the API. It is on another domain, and a browser hides from it every header that the API does not name
- The bot is one address for the whole server: gold that goes back from Discord counts for whoever uses the command
"""

import pytest

from app.middleware import BoundedRateLimiter
from app.models.order import OrderStatus
from app.models.user import UserRole
from app.permissions import MANAGE_PAYMENTS
from tests.test_friend_reward import account, bought  # noqa: F401  fixtures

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
