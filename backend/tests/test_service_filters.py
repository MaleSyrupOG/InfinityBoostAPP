"""Tests for service listing search and price range filter params.

Covers Story 1.3 acceptance criteria:
- AC#2: Price range filtering
- AC#3: Keyword search (<500ms p95)
- AC#4: Combined filters return intersection
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from sqlalchemy import delete

from app.models.service import Service, ServiceCategory


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------------------
# Additional seed data for filter tests
# ---------------------------------------------------------------------------

FILTER_SERVICE_IDS = {
    "raid_cheap": uuid.uuid4(),
    "raid_expensive": uuid.uuid4(),
    "pvp_mid": uuid.uuid4(),
    "leveling_cheap": uuid.uuid4(),
    "inactive": uuid.uuid4(),
}


@pytest_asyncio.fixture(scope="module", loop_scope="session")
async def filter_services(session_factory, _seed_data):
    """Create additional services for filter/search tests."""
    now = _utc_now_naive()
    services = [
        Service(
            id=FILTER_SERVICE_IDS["raid_cheap"],
            name="Normal Raid Full Clear",
            category=ServiceCategory.RAID,
            description="Full normal raid clear with all bosses.",
            plain_description="Full normal raid clear",
            price_eu=30000,
            price_us=25000,
            price_kr=0,
            price_tw=0,
            is_active=True,
            sort_order=10,
            created_at=now,
        ),
        Service(
            id=FILTER_SERVICE_IDS["raid_expensive"],
            name="Heroic Raid Full Clear VIP",
            category=ServiceCategory.RAID,
            description="Full heroic raid clear with priority loot.",
            plain_description="Heroic raid full clear VIP",
            price_eu=150000,
            price_us=140000,
            price_kr=0,
            price_tw=0,
            is_active=True,
            sort_order=11,
            created_at=now,
        ),
        Service(
            id=FILTER_SERVICE_IDS["pvp_mid"],
            name="Arena 2v2 Rating Boost",
            category=ServiceCategory.PVP,
            description="Get your 2v2 arena rating boosted to your desired level.",
            plain_description="Arena 2v2 rating boost",
            price_eu=75000,
            price_us=70000,
            price_kr=0,
            price_tw=0,
            is_active=True,
            sort_order=20,
            created_at=now,
        ),
        Service(
            id=FILTER_SERVICE_IDS["leveling_cheap"],
            name="Character Leveling 1-80",
            category=ServiceCategory.LEVELING,
            description="Full character leveling from 1 to max level.",
            plain_description="Character leveling service",
            price_eu=20000,
            price_us=18000,
            price_kr=0,
            price_tw=0,
            is_active=True,
            sort_order=30,
            created_at=now,
        ),
        Service(
            id=FILTER_SERVICE_IDS["inactive"],
            name="Deprecated PvP Service",
            category=ServiceCategory.PVP,
            description="Old PvP service no longer offered.",
            price_eu=10000,
            price_us=9000,
            price_kr=0,
            price_tw=0,
            is_active=False,
            sort_order=99,
            created_at=now,
        ),
    ]

    async with session_factory() as session:
        session.add_all(services)
        await session.commit()

    yield services
    async with session_factory() as session:
        await session.execute(delete(Service).where(Service.id.in_(FILTER_SERVICE_IDS.values())))
        await session.commit()


# ---------------------------------------------------------------------------
# Search tests
# ---------------------------------------------------------------------------


class TestSearchFilter:
    """Test GET /services?search=... parameter."""

    @pytest.mark.asyncio(loop_scope="session")
    async def test_search_exact_name_match(self, client, filter_services):
        resp = await client.get("/services", params={"search": "Arena 2v2 Rating Boost"})
        assert resp.status_code == 200
        names = [s["name"] for s in resp.json()]
        assert "Arena 2v2 Rating Boost" in names

    @pytest.mark.asyncio(loop_scope="session")
    async def test_search_partial_match(self, client, filter_services):
        resp = await client.get("/services", params={"search": "raid"})
        assert resp.status_code == 200
        names = [s["name"] for s in resp.json()]
        assert "Normal Raid Full Clear" in names
        assert "Heroic Raid Full Clear VIP" in names

    @pytest.mark.asyncio(loop_scope="session")
    async def test_search_case_insensitive(self, client, filter_services):
        resp = await client.get("/services", params={"search": "LEVELING"})
        assert resp.status_code == 200
        names = [s["name"] for s in resp.json()]
        assert "Character Leveling 1-80" in names

    @pytest.mark.asyncio(loop_scope="session")
    async def test_search_in_description(self, client, filter_services):
        resp = await client.get("/services", params={"search": "priority loot"})
        assert resp.status_code == 200
        names = [s["name"] for s in resp.json()]
        assert "Heroic Raid Full Clear VIP" in names

    @pytest.mark.asyncio(loop_scope="session")
    async def test_search_in_plain_description(self, client, filter_services):
        resp = await client.get("/services", params={"search": "rating boost"})
        assert resp.status_code == 200
        names = [s["name"] for s in resp.json()]
        assert "Arena 2v2 Rating Boost" in names

    @pytest.mark.asyncio(loop_scope="session")
    async def test_search_no_match_returns_empty(self, client, filter_services):
        resp = await client.get("/services", params={"search": "xyznonexistent999"})
        assert resp.status_code == 200
        assert resp.json() == []

    @pytest.mark.asyncio(loop_scope="session")
    async def test_search_empty_string_ignored(self, client, filter_services):
        resp = await client.get("/services", params={"search": ""})
        assert resp.status_code == 200
        assert len(resp.json()) > 0

    @pytest.mark.asyncio(loop_scope="session")
    async def test_search_whitespace_only_ignored(self, client, filter_services):
        resp = await client.get("/services", params={"search": "   "})
        assert resp.status_code == 200
        assert len(resp.json()) > 0

    @pytest.mark.asyncio(loop_scope="session")
    async def test_search_excludes_inactive(self, client, filter_services):
        resp = await client.get("/services", params={"search": "Deprecated"})
        assert resp.status_code == 200
        names = [s["name"] for s in resp.json()]
        assert "Deprecated PvP Service" not in names


# ---------------------------------------------------------------------------
# Price range tests
# ---------------------------------------------------------------------------


class TestPriceRangeFilter:
    """Test GET /services?price_min=...&price_max=... parameters."""

    @pytest.mark.asyncio(loop_scope="session")
    async def test_price_min_only(self, client, filter_services):
        resp = await client.get("/services", params={"price_min": 100000})
        assert resp.status_code == 200
        names = [s["name"] for s in resp.json()]
        assert "Heroic Raid Full Clear VIP" in names
        assert "Character Leveling 1-80" not in names

    @pytest.mark.asyncio(loop_scope="session")
    async def test_price_max_only(self, client, filter_services):
        resp = await client.get("/services", params={"price_max": 30000})
        assert resp.status_code == 200
        names = [s["name"] for s in resp.json()]
        assert "Character Leveling 1-80" in names
        assert "Normal Raid Full Clear" in names
        assert "Heroic Raid Full Clear VIP" not in names

    @pytest.mark.asyncio(loop_scope="session")
    async def test_price_range_both(self, client, filter_services):
        resp = await client.get("/services", params={"price_min": 40000, "price_max": 80000})
        assert resp.status_code == 200
        names = [s["name"] for s in resp.json()]
        assert "Arena 2v2 Rating Boost" in names
        assert "Mythic+ 10 Carry" in names  # 50000 EU
        assert "Character Leveling 1-80" not in names  # 20000

    @pytest.mark.asyncio(loop_scope="session")
    async def test_price_boundary_inclusive(self, client, filter_services):
        resp = await client.get("/services", params={"price_min": 30000, "price_max": 30000})
        assert resp.status_code == 200
        names = [s["name"] for s in resp.json()]
        assert "Normal Raid Full Clear" in names

    @pytest.mark.asyncio(loop_scope="session")
    async def test_price_filter_us_region(self, client, filter_services):
        resp = await client.get("/services", params={"price_min": 130000, "region": "us"})
        assert resp.status_code == 200
        names = [s["name"] for s in resp.json()]
        assert "Heroic Raid Full Clear VIP" in names  # 140000 US

    @pytest.mark.asyncio(loop_scope="session")
    async def test_price_filter_us_region_excludes(self, client, filter_services):
        resp = await client.get("/services", params={"price_max": 20000, "region": "us"})
        assert resp.status_code == 200
        names = [s["name"] for s in resp.json()]
        assert "Character Leveling 1-80" in names  # 18000 US
        assert "Normal Raid Full Clear" not in names  # 25000 US


# ---------------------------------------------------------------------------
# Combined filter tests
# ---------------------------------------------------------------------------


class TestCombinedFilters:
    """Test combined search + category + price range filters (AC#4)."""

    @pytest.mark.asyncio(loop_scope="session")
    async def test_search_plus_category(self, client, filter_services):
        resp = await client.get("/services", params={"search": "full clear", "category": "RAID"})
        assert resp.status_code == 200
        names = [s["name"] for s in resp.json()]
        assert "Normal Raid Full Clear" in names
        assert "Heroic Raid Full Clear VIP" in names
        assert "Mythic+ 10 Carry" not in names

    @pytest.mark.asyncio(loop_scope="session")
    async def test_search_plus_price_range(self, client, filter_services):
        resp = await client.get("/services", params={"search": "raid", "price_max": 50000})
        assert resp.status_code == 200
        names = [s["name"] for s in resp.json()]
        assert "Normal Raid Full Clear" in names
        assert "Heroic Raid Full Clear VIP" not in names

    @pytest.mark.asyncio(loop_scope="session")
    async def test_category_plus_price_range(self, client, filter_services):
        resp = await client.get("/services", params={"category": "RAID", "price_min": 100000})
        assert resp.status_code == 200
        names = [s["name"] for s in resp.json()]
        assert "Heroic Raid Full Clear VIP" in names
        assert "Normal Raid Full Clear" not in names

    @pytest.mark.asyncio(loop_scope="session")
    async def test_all_three_filters(self, client, filter_services):
        resp = await client.get(
            "/services",
            params={"search": "carry", "category": "MYTHIC_PLUS", "price_min": 40000, "price_max": 60000},
        )
        assert resp.status_code == 200
        names = [s["name"] for s in resp.json()]
        assert "Mythic+ 10 Carry" in names
        assert len(names) >= 1

    @pytest.mark.asyncio(loop_scope="session")
    async def test_combined_no_results(self, client, filter_services):
        resp = await client.get(
            "/services",
            params={"search": "raid", "category": "PVP"},
        )
        assert resp.status_code == 200
        assert resp.json() == []

    @pytest.mark.asyncio(loop_scope="session")
    async def test_zero_price_min_treated_as_no_filter(self, client, filter_services):
        resp = await client.get("/services", params={"price_min": 0})
        assert resp.status_code == 200
        assert len(resp.json()) > 0
