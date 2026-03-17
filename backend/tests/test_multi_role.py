"""Tests for multi-role user support (Story 9.8).

Tests cover:
- Multi-role users accessing booster/advertiser endpoints
- Role removal keeping other roles intact
- Self-referral prevention
- has_role helper function
- roles array sync on role assignment
"""
import uuid
from datetime import datetime, timezone

import pytest
from httpx import AsyncClient

from app.models.user import User, UserRole, compute_primary_role, build_roles_from_single
from app.services.auth import has_role


# --- Unit tests for helpers ---


def test_compute_primary_role_admin():
    assert compute_primary_role(["customer", "admin"]) == UserRole.ADMIN


def test_compute_primary_role_advertiser():
    assert compute_primary_role(["customer", "booster", "advertiser"]) == UserRole.ADVERTISER


def test_compute_primary_role_booster():
    assert compute_primary_role(["customer", "booster"]) == UserRole.BOOSTER


def test_compute_primary_role_customer_only():
    assert compute_primary_role(["customer"]) == UserRole.CUSTOMER


def test_build_roles_from_single_booster():
    assert build_roles_from_single("booster") == ["customer", "booster"]


def test_build_roles_from_single_customer():
    assert build_roles_from_single("customer") == ["customer"]


def test_build_roles_from_single_admin():
    assert build_roles_from_single("admin") == ["customer", "admin"]


def test_has_role_with_roles():
    user = User(
        discord_id="test",
        discord_username="test",
        role=UserRole.BOOSTER,
        roles=["customer", "booster"],
    )
    assert has_role(user, "booster") is True
    assert has_role(user, "customer") is True
    assert has_role(user, "admin") is False
    assert has_role(user, "advertiser") is False


def test_has_role_with_none_roles():
    user = User(
        discord_id="test",
        discord_username="test",
        role=UserRole.CUSTOMER,
        roles=None,
    )
    assert has_role(user, "customer") is False
    assert has_role(user, "booster") is False


# --- Integration tests ---


async def test_multi_role_booster_advertiser_access_booster_endpoint(
    admin_client: AsyncClient,
    db_session,
):
    """User with [customer, booster, advertiser] can access booster endpoints."""
    from sqlalchemy import select

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    multi_user = User(
        id=uuid.uuid4(),
        discord_id="multi_role_user_001",
        discord_username="MultiRoleUser",
        role=UserRole.ADVERTISER,
        roles=["customer", "booster", "advertiser"],
        is_guild_member=True,
        is_available=True,
        created_at=now,
        updated_at=now,
    )
    db_session.add(multi_user)
    await db_session.commit()

    from app.services.auth import create_access_token
    token = create_access_token({"sub": multi_user.discord_id})

    from httpx import AsyncClient as AC, ASGITransport
    from app.main import app as test_app

    async with AC(
        transport=ASGITransport(app=test_app),
        base_url="http://localhost",
        headers={"Authorization": f"Bearer {token}"},
    ) as client:
        # Should be able to access booster payments (requires booster or admin role)
        resp = await client.get("/booster-payments/mine")
        assert resp.status_code in (200, 404), f"Expected 200/404, got {resp.status_code}: {resp.text}"


async def test_multi_role_booster_advertiser_access_advertiser_endpoint(
    admin_client: AsyncClient,
    db_session,
):
    """User with [customer, booster, advertiser] can access advertiser endpoints."""
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    multi_user = User(
        id=uuid.uuid4(),
        discord_id="multi_role_user_002",
        discord_username="MultiRoleUser2",
        role=UserRole.ADVERTISER,
        roles=["customer", "booster", "advertiser"],
        is_guild_member=True,
        created_at=now,
        updated_at=now,
    )
    db_session.add(multi_user)
    await db_session.commit()

    from app.services.auth import create_access_token
    token = create_access_token({"sub": multi_user.discord_id})

    from httpx import AsyncClient as AC, ASGITransport
    from app.main import app as test_app

    async with AC(
        transport=ASGITransport(app=test_app),
        base_url="http://localhost",
        headers={"Authorization": f"Bearer {token}"},
    ) as client:
        # Should be able to access advertiser orders endpoint
        resp = await client.get("/advertiser/orders")
        assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"


async def test_admin_update_user_roles_array(
    admin_client: AsyncClient,
    customer_user,
):
    """Admin can set multiple roles on a user via roles array."""
    resp = await admin_client.patch(
        f"/admin/users/{customer_user.id}",
        json={"roles": ["customer", "booster", "advertiser"]},
    )
    assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
    data = resp.json()
    assert set(data["roles"]) == {"customer", "booster", "advertiser"}
    # Primary role should be advertiser (highest priority after admin)
    assert data["role"] == "advertiser"


async def test_admin_remove_one_role_keeps_others(
    admin_client: AsyncClient,
    customer_user,
):
    """Removing one role keeps other roles intact (AC #5)."""
    # First set multiple roles
    resp = await admin_client.patch(
        f"/admin/users/{customer_user.id}",
        json={"roles": ["customer", "booster", "advertiser"]},
    )
    assert resp.status_code == 200

    # Now remove booster role
    resp = await admin_client.patch(
        f"/admin/users/{customer_user.id}",
        json={"roles": ["customer", "advertiser"]},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert set(data["roles"]) == {"customer", "advertiser"}
    assert data["role"] == "advertiser"


async def test_self_referral_prevention_on_assign(
    admin_client: AsyncClient,
    db_session,
):
    """Cannot assign a booster who is also the advertiser on that order."""
    from app.models.order import Order, OrderStatus
    from app.models.service import Service, ServiceCategory

    now = datetime.now(timezone.utc).replace(tzinfo=None)

    # Create a multi-role user (booster + advertiser)
    multi_user = User(
        id=uuid.uuid4(),
        discord_id="multi_self_ref_001",
        discord_username="SelfRefTest",
        role=UserRole.ADVERTISER,
        roles=["customer", "booster", "advertiser"],
        is_guild_member=True,
        is_available=True,
        created_at=now,
        updated_at=now,
    )
    db_session.add(multi_user)

    # Create a customer
    customer = User(
        id=uuid.uuid4(),
        discord_id="self_ref_cust_001",
        discord_username="SelfRefCustomer",
        role=UserRole.CUSTOMER,
        roles=["customer"],
        is_guild_member=True,
        created_at=now,
        updated_at=now,
    )
    db_session.add(customer)

    # Get a service
    from sqlalchemy import select
    svc_result = await db_session.execute(select(Service).limit(1))
    service = svc_result.scalar_one_or_none()
    if not service:
        service = Service(
            id=uuid.uuid4(),
            name="Test Service",
            category=ServiceCategory.MYTHIC_PLUS,
            description="Test",
            base_price_gold=10000,
            is_active=True,
        )
        db_session.add(service)

    await db_session.flush()

    # Create order with multi_user as advertiser
    order = Order(
        id=uuid.uuid4(),
        order_number="SR-001",
        verification_code="SRTEST1",
        customer_id=customer.id,
        advertiser_id=multi_user.id,
        service_id=service.id,
        status=OrderStatus.CONFIRMED,
        total_gold=50000,
        gold_paid=0,
        character_name="TestChar",
        character_realm="TestRealm",
        faction="alliance",
        region="eu",
        version=1,
        created_at=now,
        updated_at=now,
    )
    db_session.add(order)
    await db_session.commit()

    # Try to assign the same user as booster — should fail
    resp = await admin_client.post(
        f"/admin/orders/{order.id}/assign",
        params={"booster_id": str(multi_user.id)},
    )
    assert resp.status_code == 400
    assert "self-referral" in resp.json()["detail"].lower()


async def test_roles_validation_customer_always_present(
    admin_client: AsyncClient,
    customer_user,
):
    """Setting roles without customer auto-adds it."""
    resp = await admin_client.patch(
        f"/admin/users/{customer_user.id}",
        json={"roles": ["booster"]},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "customer" in data["roles"]
    assert "booster" in data["roles"]


async def test_admin_role_change_triggers_discord_sync(
    admin_client: AsyncClient,
    customer_user,
    monkeypatch,
):
    """Admin role assignment triggers Discord webhook with correct payload (AC #2)."""
    import asyncio
    captured_calls = []

    class MockResponse:
        status_code = 200
        def json(self):
            return {"success": True}
        def raise_for_status(self):
            pass

    class MockClient:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            pass
        async def post(self, url, **kwargs):
            captured_calls.append({"url": url, "json": kwargs.get("json"), "headers": kwargs.get("headers")})
            return MockResponse()

    import httpx
    monkeypatch.setattr(httpx, "AsyncClient", MockClient)

    resp = await admin_client.patch(
        f"/admin/users/{customer_user.id}",
        json={"roles": ["customer", "booster"]},
    )
    assert resp.status_code == 200

    # Give the background task a moment to run
    await asyncio.sleep(0.1)

    # Verify webhook was called with roles arrays
    role_change_calls = [c for c in captured_calls if "role-change" in c["url"]]
    assert len(role_change_calls) >= 1, f"Expected Discord role sync call, got {captured_calls}"
    payload = role_change_calls[0]["json"]
    assert "old_roles" in payload
    assert "new_roles" in payload
    assert "booster" in payload["new_roles"]


async def test_customer_cannot_boost_own_order(
    admin_client: AsyncClient,
    db_session,
):
    """Cannot assign a user as booster on their own customer order."""
    from app.models.order import Order, OrderStatus
    from app.models.service import Service, ServiceCategory
    from sqlalchemy import select

    now = datetime.now(timezone.utc).replace(tzinfo=None)

    multi_user = User(
        id=uuid.uuid4(),
        discord_id="self_boost_test_001",
        discord_username="SelfBoostTest",
        role=UserRole.BOOSTER,
        roles=["customer", "booster"],
        is_guild_member=True,
        is_available=True,
        created_at=now,
        updated_at=now,
    )
    db_session.add(multi_user)

    svc_result = await db_session.execute(select(Service).limit(1))
    service = svc_result.scalar_one()

    await db_session.flush()

    order = Order(
        id=uuid.uuid4(),
        order_number="SB-001",
        verification_code="SBTEST1",
        customer_id=multi_user.id,
        service_id=service.id,
        status=OrderStatus.CONFIRMED,
        total_gold=50000,
        gold_paid=0,
        character_name="TestChar",
        character_realm="TestRealm",
        faction="alliance",
        region="eu",
        version=1,
        created_at=now,
        updated_at=now,
    )
    db_session.add(order)
    await db_session.commit()

    resp = await admin_client.post(
        f"/admin/orders/{order.id}/assign",
        params={"booster_id": str(multi_user.id)},
    )
    assert resp.status_code == 400
    assert "customer" in resp.json()["detail"].lower()
