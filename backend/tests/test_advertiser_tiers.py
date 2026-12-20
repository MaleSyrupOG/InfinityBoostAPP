"""Tests for the Advertiser Tier System.

Covers:
- Tier definitions and helper functions (unit)
- Dynamic commission calculation on orders
- Tier upgrade on order completion
- Commission rate snapshot (commission_rate_at_completion)
- Admin tier override
- Tier progression edge cases (exact threshold, tier skip)
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
import httpx

from app.models.marketing import (
    AdvertiserTier,
    TierConfig,
    ADVERTISER_TIERS,
    get_tier_for_gold,
    get_advertiser_rate,
    get_next_tier,
)
from app.models.user import User, UserRole
from app.models.order import Order, OrderStatus, Faction, Region
from app.services.auth import create_access_token
from app.utils.code_generation import generate_payment_code


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ============================= UNIT TESTS =============================


class TestTierDefinitions:
    """Pure unit tests for tier helper functions — no DB needed."""

    def test_get_tier_for_gold_bronze(self):
        assert get_tier_for_gold(0) == AdvertiserTier.BRONZE
        assert get_tier_for_gold(499_999) == AdvertiserTier.BRONZE

    def test_get_tier_for_gold_silver(self):
        assert get_tier_for_gold(500_000) == AdvertiserTier.SILVER
        assert get_tier_for_gold(1_999_999) == AdvertiserTier.SILVER

    def test_get_tier_for_gold_gold(self):
        assert get_tier_for_gold(2_000_000) == AdvertiserTier.GOLD
        assert get_tier_for_gold(4_999_999) == AdvertiserTier.GOLD

    def test_get_tier_for_gold_platinum(self):
        assert get_tier_for_gold(5_000_000) == AdvertiserTier.PLATINUM
        assert get_tier_for_gold(14_999_999) == AdvertiserTier.PLATINUM

    def test_get_tier_for_gold_diamond(self):
        assert get_tier_for_gold(15_000_000) == AdvertiserTier.DIAMOND
        assert get_tier_for_gold(100_000_000) == AdvertiserTier.DIAMOND

    def test_get_tier_for_gold_exact_thresholds(self):
        for tier, info in ADVERTISER_TIERS.items():
            assert get_tier_for_gold(info["threshold"]) == tier

    def test_get_advertiser_rate(self):
        assert get_advertiser_rate(AdvertiserTier.BRONZE) == 0.25
        assert get_advertiser_rate(AdvertiserTier.SILVER) == 0.30
        assert get_advertiser_rate(AdvertiserTier.GOLD) == 0.35
        assert get_advertiser_rate(AdvertiserTier.PLATINUM) == 0.38
        assert get_advertiser_rate(AdvertiserTier.DIAMOND) == 0.40

    def test_get_next_tier(self):
        assert get_next_tier(AdvertiserTier.BRONZE) == AdvertiserTier.SILVER
        assert get_next_tier(AdvertiserTier.SILVER) == AdvertiserTier.GOLD
        assert get_next_tier(AdvertiserTier.GOLD) == AdvertiserTier.PLATINUM
        assert get_next_tier(AdvertiserTier.PLATINUM) == AdvertiserTier.DIAMOND
        assert get_next_tier(AdvertiserTier.DIAMOND) is None

    def test_tier_thresholds_ascending(self):
        """Thresholds must be strictly increasing from Bronze to Diamond."""
        tiers = [
            AdvertiserTier.BRONZE,
            AdvertiserTier.SILVER,
            AdvertiserTier.GOLD,
            AdvertiserTier.PLATINUM,
            AdvertiserTier.DIAMOND,
        ]
        thresholds = [ADVERTISER_TIERS[t]["threshold"] for t in tiers]
        for i in range(1, len(thresholds)):
            assert thresholds[i] > thresholds[i - 1]

    def test_tier_rates_ascending(self):
        """Rates must be strictly increasing from Bronze to Diamond."""
        tiers = [
            AdvertiserTier.BRONZE,
            AdvertiserTier.SILVER,
            AdvertiserTier.GOLD,
            AdvertiserTier.PLATINUM,
            AdvertiserTier.DIAMOND,
        ]
        rates = [ADVERTISER_TIERS[t]["rate"] for t in tiers]
        for i in range(1, len(rates)):
            assert rates[i] > rates[i - 1]


# ========================= INTEGRATION TESTS ==========================


@pytest.fixture()
def advertiser_discord_id():
    """Unique Discord ID for each test to avoid collisions."""
    return f"test_advertiser_{uuid.uuid4().hex[:8]}"


async def _create_advertiser(db_session, discord_id: str, tier=AdvertiserTier.BRONZE, total_gold=0) -> User:
    """Insert an advertiser user directly via ORM."""
    now = _utc_now_naive()
    user = User(
        id=uuid.uuid4(),
        discord_id=discord_id,
        discord_username=f"Adv_{discord_id[-6:]}",
        role=UserRole.ADVERTISER,
        roles=["customer", "advertiser"],
        advertiser_tier=tier,
        total_advertised_gold=total_gold,
        is_guild_member=True,
        created_at=now,
        updated_at=now,
    )
    db_session.add(user)
    await db_session.flush()
    return user


async def _create_order(db_session, customer_id, advertiser_id, total_gold, status=OrderStatus.PENDING, commission_rate=None) -> Order:
    """Insert an order for testing."""
    now = _utc_now_naive()
    count_base = uuid.uuid4().hex[:6]
    order = Order(
        id=uuid.uuid4(),
        order_number=f"WOW-T{count_base}",
        customer_id=customer_id,
        advertiser_id=advertiser_id,
        status=status,
        total_gold=total_gold,
        gold_paid=total_gold if status == OrderStatus.COMPLETED else 0,
        character_name="TestChar",
        character_realm="TestRealm",
        faction=Faction.HORDE,
        region=Region.EU,
        commission_rate_at_completion=commission_rate,
        verification_code=generate_payment_code(),
        created_at=now,
        updated_at=now,
        completed_at=now if status == OrderStatus.COMPLETED else None,
    )
    db_session.add(order)
    await db_session.flush()
    return order


class TestAdvertiserEarningsEndpoint:
    """Tests for GET /advertiser/earnings with dynamic tier info."""

    async def test_earnings_returns_tier_info(self, test_app, db_session, customer_user, advertiser_discord_id):
        advertiser = await _create_advertiser(db_session, advertiser_discord_id)
        await db_session.commit()

        token = create_access_token({"sub": advertiser.discord_id})
        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as c:
            resp = await c.get("/advertiser/earnings", headers={"Authorization": f"Bearer {token}"})

        assert resp.status_code == 200
        data = resp.json()
        assert data["current_tier"] == "Bronze"
        assert data["current_rate"] == 0.25
        assert data["next_tier_threshold"] == 500_000
        assert data["progress_percentage"] == 0.0

    async def test_earnings_diamond_shows_max_tier(self, test_app, db_session, customer_user, advertiser_discord_id):
        advertiser = await _create_advertiser(db_session, advertiser_discord_id, tier=AdvertiserTier.DIAMOND, total_gold=20_000_000)
        await db_session.commit()

        token = create_access_token({"sub": advertiser.discord_id})
        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as c:
            resp = await c.get("/advertiser/earnings", headers={"Authorization": f"Bearer {token}"})

        assert resp.status_code == 200
        data = resp.json()
        assert data["current_tier"] == "Diamond"
        assert data["current_rate"] == 0.40
        assert data["next_tier_threshold"] is None
        assert data["gold_to_next_tier"] is None
        assert data["progress_percentage"] == 100.0

    async def test_earnings_uses_snapshot_rate_for_completed_orders(self, test_app, db_session, customer_user, advertiser_discord_id):
        advertiser = await _create_advertiser(db_session, advertiser_discord_id, tier=AdvertiserTier.GOLD, total_gold=3_000_000)
        # Create a completed order with a lower snapshot rate (from when advertiser was Silver)
        await _create_order(db_session, customer_user.id, advertiser.id, 100_000, OrderStatus.COMPLETED, commission_rate=0.27)
        await db_session.commit()

        token = create_access_token({"sub": advertiser.discord_id})
        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as c:
            resp = await c.get("/advertiser/earnings", headers={"Authorization": f"Bearer {token}"})

        assert resp.status_code == 200
        data = resp.json()
        # Completed order uses 0.27 (snapshot), not 0.30 (current)
        assert data["total_earnings"] == int(100_000 * 0.27)


class TestAdvertiserOrdersEndpoint:
    """Tests for GET /advertiser/orders with dynamic commission rate."""

    async def test_orders_show_commission_rate(self, test_app, db_session, customer_user, advertiser_discord_id):
        advertiser = await _create_advertiser(db_session, advertiser_discord_id, tier=AdvertiserTier.SILVER)
        await _create_order(db_session, customer_user.id, advertiser.id, 200_000)
        await db_session.commit()

        token = create_access_token({"sub": advertiser.discord_id})
        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as c:
            resp = await c.get("/advertiser/orders", headers={"Authorization": f"Bearer {token}"})

        assert resp.status_code == 200
        data = resp.json()
        assert len(data["orders"]) >= 1
        order = data["orders"][0]
        assert order["commission_rate"] == 0.30
        assert order["advertiser_cut"] == int(200_000 * 0.30)


class TestTierUpgradeOnCompletion:
    """Tests that completing an order triggers tier upgrades and rate snapshots."""

    async def test_completion_snapshots_commission_rate(self, test_app, db_session, customer_user, booster_user, admin_token, advertiser_discord_id):
        advertiser = await _create_advertiser(db_session, advertiser_discord_id, tier=AdvertiserTier.BRONZE, total_gold=0)
        order = await _create_order(db_session, customer_user.id, advertiser.id, 50_000, OrderStatus.IN_PROGRESS)
        order.booster_id = booster_user.id
        await db_session.commit()
        order_id = str(order.id)

        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost", headers={"Authorization": f"Bearer {admin_token}"}) as c:
            resp = await c.patch(f"/orders/{order_id}", json={"status": "completed"})

        assert resp.status_code == 200
        # Verify the commission rate was snapshotted
        await db_session.refresh(order)
        assert order.commission_rate_at_completion == 0.25

    async def test_completion_accumulates_gold_and_upgrades_tier(self, test_app, db_session, customer_user, booster_user, admin_token, advertiser_discord_id):
        # The 30-day configuration determines promotion, independent of lifetime gold.
        db_session.add(TierConfig(
            tier_level=AdvertiserTier.SILVER, display_name="Silver",
            min_orders_30d=1, min_completion_rate=1.0, commission_rate_bp=3000,
            color="#C0C0C0", sort_order=2,
        ))
        advertiser = await _create_advertiser(db_session, advertiser_discord_id, tier=AdvertiserTier.BRONZE, total_gold=490_000)
        order = await _create_order(db_session, customer_user.id, advertiser.id, 20_000, OrderStatus.IN_PROGRESS)
        order.booster_id = booster_user.id
        await db_session.commit()
        order_id = str(order.id)

        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost", headers={"Authorization": f"Bearer {admin_token}"}) as c:
            resp = await c.patch(f"/orders/{order_id}", json={"status": "completed"})

        assert resp.status_code == 200
        await db_session.refresh(advertiser)
        assert advertiser.total_advertised_gold == 510_000
        assert advertiser.advertiser_tier == AdvertiserTier.SILVER

    async def test_massive_order_alone_does_not_skip_tiers(self, test_app, db_session, customer_user, booster_user, admin_token, advertiser_discord_id):
        # Historical gold alone cannot promote an advertiser.
        advertiser = await _create_advertiser(db_session, advertiser_discord_id, tier=AdvertiserTier.BRONZE, total_gold=0)
        order = await _create_order(db_session, customer_user.id, advertiser.id, 5_500_000, OrderStatus.IN_PROGRESS)
        order.booster_id = booster_user.id
        await db_session.commit()
        order_id = str(order.id)

        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost", headers={"Authorization": f"Bearer {admin_token}"}) as c:
            resp = await c.patch(f"/orders/{order_id}", json={"status": "completed"})

        assert resp.status_code == 200
        await db_session.refresh(advertiser)
        assert advertiser.total_advertised_gold == 5_500_000
        assert advertiser.advertiser_tier == AdvertiserTier.BRONZE

    async def test_no_upgrade_when_below_threshold(self, test_app, db_session, customer_user, booster_user, admin_token, advertiser_discord_id):
        advertiser = await _create_advertiser(db_session, advertiser_discord_id, tier=AdvertiserTier.BRONZE, total_gold=100_000)
        order = await _create_order(db_session, customer_user.id, advertiser.id, 10_000, OrderStatus.IN_PROGRESS)
        order.booster_id = booster_user.id
        await db_session.commit()
        order_id = str(order.id)

        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost", headers={"Authorization": f"Bearer {admin_token}"}) as c:
            resp = await c.patch(f"/orders/{order_id}", json={"status": "completed"})

        assert resp.status_code == 200
        await db_session.refresh(advertiser)
        assert advertiser.total_advertised_gold == 110_000
        assert advertiser.advertiser_tier == AdvertiserTier.BRONZE


    async def test_double_completion_rejected(self, test_app, db_session, customer_user, booster_user, admin_token, advertiser_discord_id):
        """Completing an already-completed order via PATCH returns 400."""
        advertiser = await _create_advertiser(db_session, advertiser_discord_id, tier=AdvertiserTier.BRONZE, total_gold=0)
        order = await _create_order(db_session, customer_user.id, advertiser.id, 50_000, OrderStatus.IN_PROGRESS)
        order.booster_id = booster_user.id
        await db_session.commit()
        order_id = str(order.id)

        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost", headers={"Authorization": f"Bearer {admin_token}"}) as c:
            resp1 = await c.patch(f"/orders/{order_id}", json={"status": "completed"})
            assert resp1.status_code == 200

            resp2 = await c.patch(f"/orders/{order_id}", json={"status": "completed"})
            assert resp2.status_code == 400

        # Gold should only be counted once
        await db_session.refresh(advertiser)
        assert advertiser.total_advertised_gold == 50_000


class TestAdminTierOverride:
    """Tests for admin manually setting an advertiser's tier."""

    async def test_admin_can_override_tier(self, test_app, db_session, admin_token, advertiser_discord_id):
        advertiser = await _create_advertiser(db_session, advertiser_discord_id, tier=AdvertiserTier.BRONZE)
        await db_session.commit()

        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost", headers={"Authorization": f"Bearer {admin_token}"}) as c:
            resp = await c.post(f"/admin/tiers/override/{advertiser.id}", json={"new_tier": "diamond", "reason": "Manual review"})

        assert resp.status_code == 200
        data = resp.json()
        assert data["changed"] is True
        assert data["new_tier"] == "diamond"

    async def test_admin_override_persists(self, test_app, db_session, admin_token, advertiser_discord_id):
        advertiser = await _create_advertiser(db_session, advertiser_discord_id, tier=AdvertiserTier.BRONZE, total_gold=0)
        await db_session.commit()

        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost", headers={"Authorization": f"Bearer {admin_token}"}) as c:
            resp = await c.post(f"/admin/tiers/override/{advertiser.id}", json={"new_tier": "platinum", "reason": "Manual review"})
        assert resp.status_code == 200

        await db_session.refresh(advertiser)
        assert advertiser.advertiser_tier == AdvertiserTier.PLATINUM

    async def test_admin_override_not_reverted_on_completion(self, test_app, db_session, customer_user, booster_user, admin_token, advertiser_discord_id):
        """Admin sets tier to Diamond with low gold — completing a small order should NOT downgrade."""
        advertiser = await _create_advertiser(db_session, advertiser_discord_id, tier=AdvertiserTier.DIAMOND, total_gold=0)
        order = await _create_order(db_session, customer_user.id, advertiser.id, 10_000, OrderStatus.IN_PROGRESS)
        order.booster_id = booster_user.id
        await db_session.commit()
        order_id = str(order.id)

        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost", headers={"Authorization": f"Bearer {admin_token}"}) as c:
            resp = await c.patch(f"/orders/{order_id}", json={"status": "completed"})

        assert resp.status_code == 200
        await db_session.refresh(advertiser)
        assert advertiser.total_advertised_gold == 10_000
        # Tier should remain Diamond (admin override preserved)
        assert advertiser.advertiser_tier == AdvertiserTier.DIAMOND
