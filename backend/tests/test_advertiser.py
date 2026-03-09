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
        is_guild_member=True,
    )
    db_session.add(fresh_adv)
    await db_session.flush()

    from app.services.auth import create_access_token
    token = create_access_token({"sub": str(fresh_adv.id)})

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
