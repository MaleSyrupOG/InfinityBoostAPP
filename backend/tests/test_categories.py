"""Tests for the categories endpoint and service browsing (Story 1.1).

Covers:
- GET /services/categories returns correct category names and service counts, and with a region only counts what that region sells
- GET /services?category=X returns only matching services
- GET /services without auth returns only active services
- Disabled services are excluded from public lists
- Categories endpoint caching and invalidation
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest

from app.models.service import Service, ServiceCategory


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------------------
# GET /services/categories
# ---------------------------------------------------------------------------


async def test_categories_returns_what_is_sold(client):
    """GET /services/categories should return one entry per category, except the one that is not sold any more."""
    resp = await client.get("/services/categories")
    assert resp.status_code == 200

    data = resp.json()
    slugs = {c["slug"] for c in data}
    expected = {cat.value for cat in ServiceCategory} - {"GIFT_CARD"}
    assert slugs == expected


async def test_categories_include_service_counts(client, test_service):
    """Each category entry should have a service_count reflecting active services."""
    resp = await client.get("/services/categories")
    assert resp.status_code == 200

    data = resp.json()
    mp_cat = next(c for c in data if c["slug"] == "MYTHIC_PLUS")
    assert mp_cat["service_count"] >= 1
    assert mp_cat["name"] == "Mythic+"
    assert mp_cat["icon"] != ""


async def test_categories_filter_by_game_id(client, db_session):
    """When game_id is provided, counts should reflect services for that game only."""
    fake_game_id = uuid.uuid4()
    resp = await client.get(f"/services/categories?game_id={fake_game_id}")
    assert resp.status_code == 200

    data = resp.json()
    # No services exist for this fake game, so all counts should be 0
    for cat in data:
        assert cat["service_count"] == 0


async def test_categories_count_what_the_region_sells(client, admin_client):
    """A tab said 2 in KR, and its page had none: a service without a price in a region is not sold there. Each region is kept on its own."""
    async def counts(**asked) -> dict[str, int]:
        answer = await client.get("/services/categories", params=asked)
        assert answer.status_code == 200, answer.text
        return {one["slug"]: one["service_count"] for one in answer.json()}

    before = {region: await counts(region=region) for region in ("eu", "us", "kr", "tw")}
    everywhere = await counts()
    for prices in ({"price_eu": 50_000}, {"price_eu": 40_000, "price_us": 40_000}):
        made = await admin_client.post("/services", json={
            "name": f"Sold somewhere {uuid.uuid4().hex[:8]}", "category": "LEVELING", "description": "Up to the last level", **prices})
        assert made.status_code == 200, made.text

    for region, more in {"eu": 2, "us": 1, "kr": 0, "tw": 0}.items():
        assert await counts(region=region) == {**before[region], "LEVELING": before[region]["LEVELING"] + more}, region
    assert await counts() == {**everywhere, "LEVELING": everywhere["LEVELING"] + 2}
    assert (await client.get("/services/categories", params={"region": "moon"})).status_code == 422


async def test_categories_has_expected_fields(client):
    """Each category should have name, slug, icon, service_count."""
    resp = await client.get("/services/categories")
    assert resp.status_code == 200

    data = resp.json()
    assert len(data) > 0
    for cat in data:
        assert "name" in cat
        assert "slug" in cat
        assert "icon" in cat
        assert "service_count" in cat
        assert isinstance(cat["service_count"], int)


async def test_categories_no_auth_required(client):
    """Categories endpoint should be public (no auth headers)."""
    resp = await client.get("/services/categories")
    assert resp.status_code == 200


# ---------------------------------------------------------------------------
# GET /services (filtered by category)
# ---------------------------------------------------------------------------


async def test_services_filter_by_category(client, test_service):
    """GET /services?category=MYTHIC_PLUS should return only M+ services."""
    resp = await client.get("/services?category=MYTHIC_PLUS")
    assert resp.status_code == 200

    data = resp.json()
    for service in data:
        assert service["category"] == "MYTHIC_PLUS"


async def test_services_no_auth_returns_active_only(client, db_session):
    """GET /services without auth should return only active services."""
    now = _utc_now_naive()
    inactive_service = Service(
        id=uuid.uuid4(),
        name=f"Inactive Test Service {uuid.uuid4().hex[:8]}",
        category=ServiceCategory.PVP,
        description="This service is inactive",
        price_eu=10000,
        price_us=10000,
        is_active=False,
        sort_order=999,
        created_at=now,
    )
    db_session.add(inactive_service)
    await db_session.commit()

    resp = await client.get("/services")
    assert resp.status_code == 200

    data = resp.json()
    ids = {s["id"] for s in data}
    assert str(inactive_service.id) not in ids


async def test_services_active_only_default(client, test_service):
    """Default active_only=true should filter inactive services."""
    resp = await client.get("/services")
    assert resp.status_code == 200

    data = resp.json()
    for service in data:
        assert service["is_active"] is True


async def test_services_invalid_category_returns_422(client):
    """GET /services?category=INVALID should return 422."""
    resp = await client.get("/services?category=INVALID")
    assert resp.status_code == 422


async def test_services_no_auth_required(client):
    """Services list endpoint should be public (no auth headers)."""
    resp = await client.get("/services")
    assert resp.status_code == 200


# ---------------------------------------------------------------------------
# plain_description field
# ---------------------------------------------------------------------------


async def test_services_response_includes_plain_description(client, test_service):
    """Service responses should include the plain_description field."""
    resp = await client.get(f"/services/{test_service.id}")
    assert resp.status_code == 200

    data = resp.json()
    assert "plain_description" in data


async def test_create_service_with_plain_description(admin_client, db_session):
    """Admin can create a service with a plain_description."""
    service_data = {
        "name": f"Plain Desc Test {uuid.uuid4().hex[:8]}",
        "category": "RAID",
        "description": "Heroic raid carry with personal loot",
        "plain_description": "We complete the hardest group content for you and share the rewards",
        "price_eu": 100000,
        "price_us": 90000,
        "price_kr": 80000,
        "price_tw": 80000,
    }
    resp = await admin_client.post("/services", json=service_data)
    assert resp.status_code == 200

    data = resp.json()
    assert data["plain_description"] == service_data["plain_description"]


# ---------------------------------------------------------------------------
# Cache invalidation (integration-level: verify data changes are reflected)
# ---------------------------------------------------------------------------


async def test_categories_cache_returns_consistent_data(client):
    """Consecutive calls to /services/categories should return identical data (cache hit)."""
    resp1 = await client.get("/services/categories")
    assert resp1.status_code == 200

    resp2 = await client.get("/services/categories")
    assert resp2.status_code == 200

    assert resp1.json() == resp2.json()


async def test_categories_reflect_new_service(admin_client, client, db_session):
    """Creating a new service should update category counts (cache invalidated)."""
    # Get current count for ACHIEVEMENT category
    resp = await client.get("/services/categories")
    assert resp.status_code == 200
    initial = next(c for c in resp.json() if c["slug"] == "ACHIEVEMENT")
    initial_count = initial["service_count"]

    # Create a new ACHIEVEMENT service
    service_data = {
        "name": f"Achievement Test {uuid.uuid4().hex[:8]}",
        "category": "ACHIEVEMENT",
        "description": "Get a rare achievement",
        "price_eu": 50000,
        "price_us": 40000,
        "price_kr": 30000,
        "price_tw": 30000,
    }
    create_resp = await admin_client.post("/services", json=service_data)
    assert create_resp.status_code == 200

    # Categories should now reflect the new count (proves cache was invalidated)
    resp2 = await client.get("/services/categories")
    assert resp2.status_code == 200
    updated = next(c for c in resp2.json() if c["slug"] == "ACHIEVEMENT")
    assert updated["service_count"] == initial_count + 1
