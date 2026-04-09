"""Advertiser order creation and commission snapshot tests.

Covers story 6.1: Advertisers create orders on behalf of customers.
Tests: commission rate basis-point snapshot at creation time,
non-advertiser orders, listing with commission calculation, display format.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.models.order import Order

pytestmark = pytest.mark.asyncio(loop_scope="session")


# ---------------------------------------------------------------------------
# Story 6.1: Advertisers Create Orders on Behalf of Customers
# ---------------------------------------------------------------------------


async def test_advertiser_order_snapshots_bp(
    advertiser_client, advertiser_user, test_service
):
    """Order creation snapshots advertiser_commission_rate_bp from current tier."""
    resp = await advertiser_client.post(
        "/advertiser/orders",
        json={
            "customer_discord_id": "test_customer_ad_200001",
            "service_id": str(test_service.id),
            "character_name": "TestChar",
            "character_realm": "Silvermoon",
            "faction": "alliance",
            "region": "eu",
            "total_gold": 50000,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert "order_number" in body

    # Verify the bp field was set (default tier is BRONZE = 2500 bp = 25%)
    order_id = body["id"]
    # Check via the order listing endpoint
    list_resp = await advertiser_client.get("/advertiser/orders")
    assert list_resp.status_code == 200
    orders = list_resp.json()["orders"]
    our_order = next((o for o in orders if o["id"] == order_id), None)
    assert our_order is not None
    # Bronze rate = 25%, commission on 50000g = 50000 * 2500 // 10000 = 12500g
    assert our_order["advertiser_cut"] == 12500
    assert our_order["commission_rate_display"] == "25.00%"


async def test_non_advertiser_order_no_bp(
    customer_client, test_service, db_session
):
    """Customer orders have advertiser_commission_rate_bp = None."""
    # Create a customer order via the standard endpoint
    resp = await customer_client.post(
        "/orders",
        json={
            "service_id": str(test_service.id),
            "character_name": "CustChar",
            "character_realm": "Draenor",
            "faction": "horde",
            "region": "eu",
            "total_gold": 30000,
        },
    )
    # Verify non-advertiser orders have no commission rate snapshot
    result = await db_session.execute(
        select(Order).where(Order.advertiser_id.is_(None)).limit(1)
    )
    order = result.scalar_one_or_none()
    assert order is not None, "Expected at least one non-advertiser order in test DB"
    assert order.advertiser_commission_rate_bp is None


async def test_order_listing_commission_bp(
    advertiser_client, test_service
):
    """Commission calculation in listing uses gold * bp // 10000."""
    resp = await advertiser_client.post(
        "/advertiser/orders",
        json={
            "customer_discord_id": "test_customer_ad_200002",
            "service_id": str(test_service.id),
            "character_name": "BPTestChar",
            "character_realm": "Ravencrest",
            "faction": "horde",
            "region": "eu",
            "total_gold": 10000,
        },
    )
    assert resp.status_code == 200
    order_id = resp.json()["id"]

    list_resp = await advertiser_client.get("/advertiser/orders")
    assert list_resp.status_code == 200
    our_order = next((o for o in list_resp.json()["orders"] if o["id"] == order_id), None)
    assert our_order is not None
    # 10000 * 2500 // 10000 = 2500 (integer division, no float)
    assert our_order["advertiser_cut"] == 2500


async def test_commission_rate_display(
    advertiser_client, test_service
):
    """Response includes pre-formatted commission_rate_display string."""
    resp = await advertiser_client.post(
        "/advertiser/orders",
        json={
            "customer_discord_id": "test_customer_ad_200003",
            "service_id": str(test_service.id),
            "character_name": "DisplayChar",
            "character_realm": "Silvermoon",
            "faction": "alliance",
            "region": "eu",
            "total_gold": 20000,
        },
    )
    assert resp.status_code == 200
    order_id = resp.json()["id"]

    list_resp = await advertiser_client.get("/advertiser/orders")
    assert list_resp.status_code == 200
    our_order = next((o for o in list_resp.json()["orders"] if o["id"] == order_id), None)
    assert our_order is not None
    assert "commission_rate_display" in our_order
    assert "%" in our_order["commission_rate_display"]
    # Bronze = 25.00%
    assert our_order["commission_rate_display"] == "25.00%"


# ---------------------------------------------------------------------------
# Story 6.3: View Commission Pipeline in Real-Time
# ---------------------------------------------------------------------------


async def test_commission_pipeline_structure(advertiser_client):
    """Pipeline response has correct structure with tier info and all three sections."""
    resp = await advertiser_client.get("/advertiser/commission-pipeline")
    assert resp.status_code == 200
    body = resp.json()
    assert "pending" in body
    assert "confirmed" in body
    assert "paid" in body
    assert body["current_tier"] == "Bronze"
    assert body["current_rate_display"] == "25.00%"
    for section_key in ("pending", "confirmed", "paid"):
        section = body[section_key]
        assert "count" in section
        assert "total_commission_gold" in section
        assert "entries" in section
        assert isinstance(section["entries"], list)
        assert section["count"] >= 0
        assert section["total_commission_gold"] >= 0


async def test_commission_pipeline_empty(db_session, test_app):
    """Advertiser with no orders gets empty pipeline (0 counts, 0 gold, empty entries)."""
    from app.models.user import User, UserRole
    from httpx import AsyncClient, ASGITransport

    # Create a fresh advertiser with no orders
    fresh_adv = User(
        discord_id="fresh_adv_empty_pipeline",
        discord_username="FreshAdvEmpty",
        role=UserRole.ADVERTISER,
        roles=["customer", "advertiser"],
        is_guild_member=True,
    )
    db_session.add(fresh_adv)
    await db_session.flush()

    from app.services.auth import create_access_token
    token = create_access_token({"sub": fresh_adv.discord_id})

    async with AsyncClient(
        transport=ASGITransport(app=test_app),
        base_url="http://localhost",
        headers={"Authorization": f"Bearer {token}"},
    ) as client:
        resp = await client.get("/advertiser/commission-pipeline")
    assert resp.status_code == 200
    body = resp.json()
    for section_key in ("pending", "confirmed", "paid"):
        section = body[section_key]
        assert section["count"] == 0
        assert section["total_commission_gold"] == 0
        assert section["entries"] == []


async def test_commission_pipeline_pending(advertiser_client, test_service):
    """Create advertiser order -> appears in pending section with correct commission."""
    # Create a new order
    resp = await advertiser_client.post(
        "/advertiser/orders",
        json={
            "customer_discord_id": "test_customer_pipe_400001",
            "service_id": str(test_service.id),
            "character_name": "PipeChar",
            "character_realm": "Silvermoon",
            "faction": "alliance",
            "region": "eu",
            "total_gold": 100000,
        },
    )
    assert resp.status_code == 200
    order_id = resp.json()["id"]

    # Fetch pipeline
    pipe_resp = await advertiser_client.get("/advertiser/commission-pipeline")
    assert pipe_resp.status_code == 200
    body = pipe_resp.json()

    # Order should be in pending (status = PENDING)
    pending_entries = body["pending"]["entries"]
    our_entry = next((e for e in pending_entries if e["order_id"] == order_id), None)
    assert our_entry is not None, "New order should appear in pending pipeline"
    # Bronze = 25%, commission on 100000g = 100000 * 2500 // 10000 = 25000g
    assert our_entry["commission_gold"] == 25000
    assert our_entry["commission_rate_display"] == "25.00%"
    assert our_entry["order_gold"] == 100000
    assert our_entry["status"] == "pending"


async def test_commission_pipeline_completed(
    advertiser_client, test_service, db_session
):
    """Completed order appears in confirmed section."""
    from app.models.order import Order, OrderStatus

    # Create an order
    resp = await advertiser_client.post(
        "/advertiser/orders",
        json={
            "customer_discord_id": "test_customer_pipe_400002",
            "service_id": str(test_service.id),
            "character_name": "CompChar",
            "character_realm": "Silvermoon",
            "faction": "alliance",
            "region": "eu",
            "total_gold": 80000,
        },
    )
    assert resp.status_code == 200
    order_id = resp.json()["id"]

    # Manually mark order as completed
    from sqlalchemy import select
    import uuid
    result = await db_session.execute(
        select(Order).where(Order.id == uuid.UUID(order_id))
    )
    order = result.scalar_one()
    order.status = OrderStatus.COMPLETED
    order.gold_paid = 80000
    await db_session.commit()

    # Fetch pipeline
    pipe_resp = await advertiser_client.get("/advertiser/commission-pipeline")
    assert pipe_resp.status_code == 200
    body = pipe_resp.json()

    # Order should be in confirmed (completed but not paid out)
    confirmed_entries = body["confirmed"]["entries"]
    our_entry = next((e for e in confirmed_entries if e["order_id"] == order_id), None)
    assert our_entry is not None, "Completed order should appear in confirmed pipeline"
    assert our_entry["status"] == "completed"
    # 80000 * 2500 // 10000 = 20000g
    assert our_entry["commission_gold"] == 20000


async def test_commission_pipeline_display_fields(advertiser_client, test_service):
    """Verify commission_rate_display uses pre-formatted string."""
    # Create an order for pipeline
    resp = await advertiser_client.post(
        "/advertiser/orders",
        json={
            "customer_discord_id": "test_customer_pipe_400003",
            "service_id": str(test_service.id),
            "character_name": "DispChar",
            "character_realm": "Silvermoon",
            "faction": "alliance",
            "region": "eu",
            "total_gold": 50000,
        },
    )
    assert resp.status_code == 200
    order_id = resp.json()["id"]

    pipe_resp = await advertiser_client.get("/advertiser/commission-pipeline")
    assert pipe_resp.status_code == 200
    body = pipe_resp.json()

    # Check the display field on an entry
    pending_entries = body["pending"]["entries"]
    our_entry = next((e for e in pending_entries if e["order_id"] == order_id), None)
    assert our_entry is not None
    assert our_entry["commission_rate_display"] == "25.00%"
    assert "%" in our_entry["commission_rate_display"]

    # Also check top-level display field
    assert body["current_rate_display"] == "25.00%"


async def test_commission_pipeline_non_advertiser_rejected(customer_client):
    """Non-advertiser user gets 403."""
    resp = await customer_client.get("/advertiser/commission-pipeline")
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# Story 6.2: Auto-Calculate Commissions Based on Tier Rate
# ---------------------------------------------------------------------------


async def test_earnings_uses_bp_math(
    advertiser_client, test_service
):
    """Earnings endpoint uses basis-point math with current_rate_display."""
    # Create an order (Bronze tier = 25%)
    resp = await advertiser_client.post(
        "/advertiser/orders",
        json={
            "customer_discord_id": "test_customer_earn_300001",
            "service_id": str(test_service.id),
            "character_name": "EarnChar",
            "character_realm": "Silvermoon",
            "faction": "alliance",
            "region": "eu",
            "total_gold": 40000,
        },
    )
    assert resp.status_code == 200

    earn_resp = await advertiser_client.get("/advertiser/earnings")
    assert earn_resp.status_code == 200
    body = earn_resp.json()
    assert body["current_rate_display"] == "25.00%"
    assert body["current_rate"] == 0.25


# ---------------------------------------------------------------------------
# Story 6.4: Admin Tier Management Endpoints
# ---------------------------------------------------------------------------

import uuid
from app.models.marketing import TierConfig, AdvertiserTier


async def _seed_tier_configs_if_needed(db_session):
    """Ensure tier configs exist in DB for admin endpoint tests."""
    from datetime import datetime, timezone
    result = await db_session.execute(select(TierConfig))
    existing = result.scalars().all()
    if existing:
        return
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    configs = [
        TierConfig(id=uuid.uuid4(), tier_level=AdvertiserTier.BRONZE, display_name="Bronze",
                   min_orders_30d=0, min_completion_rate=0.0, commission_rate_bp=2500,
                   color="#CD7F32", sort_order=1, created_at=now, updated_at=now),
        TierConfig(id=uuid.uuid4(), tier_level=AdvertiserTier.SILVER, display_name="Silver",
                   min_orders_30d=10, min_completion_rate=0.80, commission_rate_bp=3000,
                   color="#C0C0C0", sort_order=2, created_at=now, updated_at=now),
        TierConfig(id=uuid.uuid4(), tier_level=AdvertiserTier.GOLD, display_name="Gold",
                   min_orders_30d=25, min_completion_rate=0.85, commission_rate_bp=3500,
                   color="#FFD700", sort_order=3, created_at=now, updated_at=now),
        TierConfig(id=uuid.uuid4(), tier_level=AdvertiserTier.PLATINUM, display_name="Platinum",
                   min_orders_30d=50, min_completion_rate=0.90, commission_rate_bp=3800,
                   color="#E5E4E2", sort_order=4, created_at=now, updated_at=now),
    ]
    db_session.add_all(configs)
    await db_session.commit()


async def test_admin_get_tier_configs(admin_client, db_session):
    """GET /admin/tiers returns seeded tier configs with correct rates."""
    await _seed_tier_configs_if_needed(db_session)
    resp = await admin_client.get("/admin/tiers")
    assert resp.status_code == 200
    configs = resp.json()
    assert len(configs) >= 4
    # Check Bronze config
    bronze = next(c for c in configs if c["tier_level"] == "bronze")
    assert bronze["commission_rate_bp"] == 2500
    assert bronze["commission_rate_display"] == "25.00%"
    assert bronze["min_orders_30d"] == 0
    # Check ordering
    sort_orders = [c["sort_order"] for c in configs]
    assert sort_orders == sorted(sort_orders)


async def test_admin_update_tier_config(admin_client, db_session):
    """PUT /admin/tiers/{tier_level} updates threshold and rate, persists correctly."""
    await _seed_tier_configs_if_needed(db_session)
    resp = await admin_client.put(
        "/admin/tiers/silver",
        json={
            "min_orders_30d": 15,
            "min_completion_rate": 0.85,
            "commission_rate_bp": 3200,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["min_orders_30d"] == 15
    assert data["min_completion_rate"] == 0.85
    assert data["commission_rate_bp"] == 3200
    assert data["commission_rate_display"] == "32.00%"

    # Revert to original values for other tests
    await admin_client.put(
        "/admin/tiers/silver",
        json={
            "min_orders_30d": 10,
            "min_completion_rate": 0.80,
            "commission_rate_bp": 3000,
        },
    )


async def test_admin_update_tier_config_monotonicity_rejected(admin_client, db_session):
    """Non-monotonic update returns 422."""
    await _seed_tier_configs_if_needed(db_session)
    # Try to set Gold's min_orders_30d below Silver's (10)
    resp = await admin_client.put(
        "/admin/tiers/gold",
        json={
            "min_orders_30d": 5,  # Less than Silver's 10
            "min_completion_rate": 0.85,
            "commission_rate_bp": 3500,
        },
    )
    assert resp.status_code == 422
    assert "strictly increasing" in resp.json()["detail"]


async def test_admin_update_tier_config_completion_rate_rejected(admin_client, db_session):
    """Non-monotonic completion rate update returns 422."""
    await _seed_tier_configs_if_needed(db_session)
    # Try to set Gold's min_completion_rate below Silver's (0.80)
    resp = await admin_client.put(
        "/admin/tiers/gold",
        json={
            "min_orders_30d": 25,
            "min_completion_rate": 0.50,  # Less than Silver's 0.80
            "commission_rate_bp": 3500,
        },
    )
    assert resp.status_code == 422
    assert "non-decreasing" in resp.json()["detail"]


async def test_admin_evaluate_advertiser(admin_client, advertiser_user, db_session):
    """Manual evaluation returns correct result."""
    await _seed_tier_configs_if_needed(db_session)
    resp = await admin_client.post(f"/admin/tiers/evaluate/{advertiser_user.id}")
    assert resp.status_code == 200
    data = resp.json()
    assert "current_tier" in data
    assert "evaluated_tier" in data
    assert "changed" in data


async def test_admin_tier_history_paginated(admin_client, advertiser_user, db_session):
    """History endpoint returns tier changes with pagination metadata."""
    await _seed_tier_configs_if_needed(db_session)

    # Create a tier change so there's at least one entry
    from app.models.user import User
    result = await db_session.execute(select(User).where(User.id == advertiser_user.id))
    user = result.scalar_one()
    user.advertiser_tier = AdvertiserTier.BRONZE
    await db_session.commit()

    override_resp = await admin_client.post(
        f"/admin/tiers/override/{advertiser_user.id}",
        json={"new_tier": "silver", "reason": "Pagination test"},
    )
    assert override_resp.status_code == 200

    # Fetch history (all users)
    resp = await admin_client.get("/admin/tiers/history")
    assert resp.status_code == 200
    data = resp.json()
    assert "items" in data
    assert "total_count" in data
    assert "page" in data
    assert "page_size" in data
    assert data["total_count"] >= 1
    assert len(data["items"]) >= 1

    # Verify entry structure
    entry = data["items"][0]
    assert "user_id" in entry
    assert "user_name" in entry
    assert "old_tier" in entry
    assert "new_tier" in entry
    assert "trigger" in entry
    assert "created_at" in entry

    # Filter by user_id
    filtered_resp = await admin_client.get(
        f"/admin/tiers/history?user_id={advertiser_user.id}"
    )
    assert filtered_resp.status_code == 200
    filtered_data = filtered_resp.json()
    for item in filtered_data["items"]:
        assert item["user_id"] == str(advertiser_user.id)


async def test_admin_tier_override(admin_client, advertiser_user, db_session):
    """Override sets tier + writes history with ADMIN_OVERRIDE trigger."""
    await _seed_tier_configs_if_needed(db_session)

    # Reset advertiser to Bronze first
    from app.models.user import User
    result = await db_session.execute(select(User).where(User.id == advertiser_user.id))
    user = result.scalar_one()
    user.advertiser_tier = AdvertiserTier.BRONZE
    await db_session.commit()

    resp = await admin_client.post(
        f"/admin/tiers/override/{advertiser_user.id}",
        json={
            "new_tier": "gold",
            "reason": "Test override from admin",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["changed"] is True
    assert data["old_tier"] == "bronze"
    assert data["new_tier"] == "gold"
    assert data["reason"] == "Test override from admin"

    # Verify history was written
    history_resp = await admin_client.get(
        f"/admin/tiers/history?user_id={advertiser_user.id}"
    )
    assert history_resp.status_code == 200
    history_data = history_resp.json()
    assert history_data["total_count"] >= 1
    latest = history_data["items"][0]
    assert latest["old_tier"] == "bronze"
    assert latest["new_tier"] == "gold"
    assert latest["trigger"] == "admin_override"


# ---------------------------------------------------------------------------
# Story 6.5: View Tier Progress and Benefits
# ---------------------------------------------------------------------------


async def test_get_tier_progress_bronze_default(
    db_session, test_app, advertiser_user
):
    """New advertiser returns Bronze tier, 0 orders, next tier = Silver."""
    await _seed_tier_configs_if_needed(db_session)

    # Reset advertiser to Bronze for a clean test
    from app.models.user import User
    result = await db_session.execute(select(User).where(User.id == advertiser_user.id))
    user = result.scalar_one()
    user.advertiser_tier = AdvertiserTier.BRONZE
    await db_session.commit()

    from app.services.auth import create_access_token
    token = create_access_token({"sub": advertiser_user.discord_id})

    from httpx import AsyncClient, ASGITransport
    async with AsyncClient(
        transport=ASGITransport(app=test_app),
        base_url="http://localhost",
        headers={"Authorization": f"Bearer {token}"},
    ) as client:
        resp = await client.get("/advertiser/tier")
    assert resp.status_code == 200
    body = resp.json()
    assert body["current_tier"] == "bronze"
    assert body["current_tier_display"] == "Bronze"
    assert body["current_rate_bp"] == 2500
    assert body["current_rate_display"] == "25.00%"
    assert body["next_tier"] == "silver"
    assert body["next_tier_display"] == "Silver"
    assert body["grace_period_active"] is False
    assert isinstance(body["tier_benefits"], list)
    assert len(body["tier_benefits"]) >= 4


async def test_get_tier_progress_with_orders(
    advertiser_client, test_service, db_session
):
    """Advertiser with completed orders returns correct 30-day metrics and progress."""
    await _seed_tier_configs_if_needed(db_session)
    from app.models.order import Order, OrderStatus

    # Create orders and mark them as completed so they count in completed_orders_30d
    order_ids = []
    for i in range(3):
        resp = await advertiser_client.post(
            "/advertiser/orders",
            json={
                "customer_discord_id": f"test_tier_progress_{i}",
                "service_id": str(test_service.id),
                "character_name": f"TierChar{i}",
                "character_realm": "Silvermoon",
                "faction": "alliance",
                "region": "eu",
                "total_gold": 10000,
            },
        )
        assert resp.status_code == 200
        order_ids.append(resp.json()["id"])

    # Mark the 3 orders as completed
    import uuid
    for oid in order_ids:
        result = await db_session.execute(
            select(Order).where(Order.id == uuid.UUID(oid))
        )
        order = result.scalar_one()
        order.status = OrderStatus.COMPLETED
        order.gold_paid = 10000
    await db_session.commit()

    resp = await advertiser_client.get("/advertiser/tier")
    assert resp.status_code == 200
    body = resp.json()
    # The 3 completed orders should appear in 30-day metrics
    assert body["orders_30d"] >= 3
    assert body["completion_rate"] > 0.0
    assert 0.0 <= body["orders_progress_pct"] <= 100.0
    assert 0.0 <= body["completion_progress_pct"] <= 100.0
    assert "completion_rate_display" in body


async def test_get_tier_progress_max_tier(
    db_session, test_app
):
    """Platinum advertiser (max active tier) returns null next_tier, full benefits list."""
    await _seed_tier_configs_if_needed(db_session)

    from app.models.user import User, UserRole
    max_adv = User(
        discord_id="max_tier_adv_65",
        discord_username="MaxTierAdv",
        role=UserRole.ADVERTISER,
        roles=["customer", "advertiser"],
        is_guild_member=True,
        advertiser_tier=AdvertiserTier.PLATINUM,
    )
    db_session.add(max_adv)
    await db_session.flush()

    from app.services.auth import create_access_token
    token = create_access_token({"sub": max_adv.discord_id})

    from httpx import AsyncClient, ASGITransport
    async with AsyncClient(
        transport=ASGITransport(app=test_app),
        base_url="http://localhost",
        headers={"Authorization": f"Bearer {token}"},
    ) as client:
        resp = await client.get("/advertiser/tier")
    assert resp.status_code == 200
    body = resp.json()
    assert body["current_tier"] == "platinum"
    assert body["next_tier"] is None
    assert body["next_tier_display"] is None
    assert body["next_tier_orders_required"] is None
    assert body["orders_progress_pct"] == 0.0
    assert body["completion_progress_pct"] == 0.0
    assert len(body["tier_benefits"]) >= 4


async def test_get_tier_progress_grace_period(
    db_session, test_app
):
    """Advertiser below current tier threshold returns grace warning active."""
    await _seed_tier_configs_if_needed(db_session)

    from app.models.user import User, UserRole
    # Create a Silver-tier advertiser with 0 orders (below Silver threshold)
    grace_adv = User(
        discord_id="grace_adv_65",
        discord_username="GraceAdv",
        role=UserRole.ADVERTISER,
        roles=["customer", "advertiser"],
        is_guild_member=True,
        advertiser_tier=AdvertiserTier.SILVER,
    )
    db_session.add(grace_adv)
    await db_session.flush()

    from app.services.auth import create_access_token
    token = create_access_token({"sub": grace_adv.discord_id})

    from httpx import AsyncClient, ASGITransport
    async with AsyncClient(
        transport=ASGITransport(app=test_app),
        base_url="http://localhost",
        headers={"Authorization": f"Bearer {token}"},
    ) as client:
        resp = await client.get("/advertiser/tier")
    assert resp.status_code == 200
    body = resp.json()
    assert body["current_tier"] == "silver"
    assert body["grace_period_active"] is True
    assert body["grace_period_message"] is not None
    assert "maintain Silver" in body["grace_period_message"]


async def test_get_tier_history_empty(
    db_session, test_app
):
    """New advertiser returns empty tier history."""
    await _seed_tier_configs_if_needed(db_session)

    from app.models.user import User, UserRole
    fresh_adv = User(
        discord_id="fresh_history_adv_65",
        discord_username="FreshHistAdv",
        role=UserRole.ADVERTISER,
        roles=["customer", "advertiser"],
        is_guild_member=True,
    )
    db_session.add(fresh_adv)
    await db_session.flush()

    from app.services.auth import create_access_token
    token = create_access_token({"sub": fresh_adv.discord_id})

    from httpx import AsyncClient, ASGITransport
    async with AsyncClient(
        transport=ASGITransport(app=test_app),
        base_url="http://localhost",
        headers={"Authorization": f"Bearer {token}"},
    ) as client:
        resp = await client.get("/advertiser/tier/history")
    assert resp.status_code == 200
    body = resp.json()
    assert body["items"] == []
    assert body["total_count"] == 0
    assert body["page"] == 1


async def test_get_tier_history_with_entries(
    admin_client, advertiser_client, advertiser_user, db_session
):
    """Advertiser with tier changes returns chronological entries."""
    await _seed_tier_configs_if_needed(db_session)

    # Reset to Bronze then override to Silver to create a history entry
    from app.models.user import User
    result = await db_session.execute(select(User).where(User.id == advertiser_user.id))
    user = result.scalar_one()
    user.advertiser_tier = AdvertiserTier.BRONZE
    await db_session.commit()

    override_resp = await admin_client.post(
        f"/admin/tiers/override/{advertiser_user.id}",
        json={"new_tier": "silver", "reason": "History test 6.5"},
    )
    assert override_resp.status_code == 200

    resp = await advertiser_client.get("/advertiser/tier/history")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total_count"] >= 1
    entry = body["items"][0]
    assert "id" in entry
    assert "old_tier" in entry
    assert "new_tier" in entry
    assert "trigger" in entry
    assert "created_at" in entry


async def test_get_tier_history_pagination(
    advertiser_client, admin_client, advertiser_user, db_session
):
    """Pagination params work correctly."""
    await _seed_tier_configs_if_needed(db_session)

    resp = await advertiser_client.get("/advertiser/tier/history?page=1&page_size=1")
    assert resp.status_code == 200
    body = resp.json()
    assert body["page"] == 1
    assert body["page_size"] == 1
    assert len(body["items"]) <= 1


async def test_get_tier_progress_unauthenticated(client):
    """Unauthenticated request returns 401."""
    resp = await client.get("/advertiser/tier")
    assert resp.status_code == 401
