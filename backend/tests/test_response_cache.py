"""What is kept of an answer: by a browser or by whoever is in front of the server, through the full middleware stack, and in Redis.

In Redis only what everybody asks for in the same few ways: the sessions are in there too.
"""

import uuid
from datetime import datetime, timezone

import pytest

from app.models.customer import Review
from app.models.order import Order, OrderStatus
from app.redis import redis_client
from app.services.booster_stats import reviews_key
from app.utils.code_generation import generate_payment_code

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.mark.parametrize("path", [
    "/booster-payments?page_size=50",
    "/advertiser-payments?page_size=50",
    "/booster-payments/queue",
    "/admin/booster-earnings",
])
async def test_payment_views_always_fetch_current_data(admin_client, path):
    response = await admin_client.get(path)
    assert response.status_code == 200
    policy = response.headers["cache-control"].split(", ")
    assert "private" in policy and "no-store" in policy and "public" not in policy


@pytest.mark.parametrize("path", ["/booster-payments", "/uploads/screenshots/missing.png", "/missing"])
async def test_unknown_or_denied_routes_never_inherit_public_root_cache(client, path):
    response = await client.get(path)
    assert response.status_code >= 400
    assert "no-store" in response.headers["cache-control"]


async def test_only_public_root_can_use_the_root_cache(client, admin_client):
    assert "public" in (await client.get("/")).headers["cache-control"]
    assert "no-store" in (await admin_client.get("/")).headers["cache-control"]


# --------------------------------------------------------------------------------------------------- in Redis


@pytest.fixture
async def kept():
    """What was kept since the last time that somebody asked."""
    async def keys() -> set[str]:
        return {key async for key in redis_client.scan_iter(match="*", count=500)}
    async def forget():
        for pattern in ("services:list:*", "categories:*", "og:*", "booster:reviews:*"):
            for key in [key async for key in redis_client.scan_iter(match=pattern)]:
                await redis_client.delete(key)
    await forget()
    before = await keys()

    async def new() -> list[str]:
        nonlocal before
        now = await keys()
        came, before = now - before, now
        return sorted(came)
    yield new
    await forget()


async def _ok(client, *paths):
    for path in paths:
        answer = await client.get(path)
        assert answer.status_code == 200, (path, answer.text)


async def test_the_catalogue_is_kept_and_what_somebody_looks_for_in_it_is_not(client, test_service, kept):
    await _ok(client, "/services?search=key", "/services?price_min=1", "/services?price_max=999", "/services?search=key&region=us&category=RAID")
    assert await kept() == []

    await _ok(client, "/services", "/services?search=", "/services?search=%20", "/services?region=eu", "/services?region=moon")
    assert len(await kept()) == 1
    await _ok(client, "/services?region=us", "/services?category=MYTHIC_PLUS", "/services?active_only=false")
    assert len(await kept()) == 2  # nobody asks here for the ones that are off


async def test_a_search_is_as_long_as_in_any_other_list(client):
    assert (await client.get("/services", params={"search": "a" * 100})).status_code == 200
    assert (await client.get("/services", params={"search": "a" * 101})).status_code == 422


async def test_what_is_asked_of_something_that_does_not_exist_is_not_kept(client, test_service, kept):
    """An id can be any one."""
    for _ in range(3):
        one = uuid.uuid4()
        await _ok(client, f"/services?game_id={one}", f"/services/categories?game_id={one}", *(f"/og/{kind}/{one}" for kind in ("service", "bundle", "booster")))
    assert await kept() == []

    await _ok(client, "/services/categories", f"/og/service/{test_service.id}")
    assert await kept() == ["categories:all", f"og:service:{test_service.id}"]


async def test_the_pages_of_the_reviews_of_a_booster_that_the_web_asks_for_are_kept(client, booster_user, customer_user, test_service, db_session, kept):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    order = Order(
        order_number=f"WOW-K{uuid.uuid4().hex[:6].upper()}", customer_id=customer_user.id, booster_id=booster_user.id, service_id=test_service.id,
        status=OrderStatus.COMPLETED, total_gold=5, character_name="Kept", character_realm="Illidan", faction="horde", region="eu",
        verification_code=generate_payment_code(), completed_at=now,
    )
    db_session.add(order)
    await db_session.flush()
    db_session.add(Review(order_id=order.id, customer_id=customer_user.id, booster_id=booster_user.id, rating=5, comment="Kept", is_public=True))
    await db_session.commit()
    path = f"/customer/boosters/{booster_user.id}/reviews"

    await _ok(client, f"{path}?page=2", f"{path}?page=999999", f"{path}?page=1&page_size=9")
    assert await kept() == []

    await _ok(client, path, f"{path}?page=1&page_size=10")
    assert await kept() == [f"{await reviews_key(booster_user.id)}:1:10"]
