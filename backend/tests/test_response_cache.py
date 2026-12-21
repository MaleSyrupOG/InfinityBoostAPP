"""Verify HTTP cache policy through the full middleware stack."""

import pytest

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
