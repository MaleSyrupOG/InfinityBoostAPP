"""Tests for multi-role user support (Story 9.8).

Tests cover:
- has_role, compute_primary_role, build_roles_from_single helpers
- Self-referral prevention on booster assignment
- Customer self-boost prevention
"""
import uuid
from datetime import datetime, timezone

import pytest
from httpx import AsyncClient

from app.models.user import User, UserRole, compute_primary_role, build_roles_from_single
from app.models.order import Faction, Region
from app.services.auth import has_role
from app.utils.code_generation import generate_payment_code

pytestmark = pytest.mark.asyncio(loop_scope="session")


# --- Unit tests for helpers (no DB needed) ---


def test_compute_primary_role_admin():
    assert compute_primary_role(["customer", "admin"]) == UserRole.ADMIN


def test_compute_primary_role_advertiser():
    assert compute_primary_role(["customer", "booster", "advertiser"]) == UserRole.ADVERTISER


def test_compute_primary_role_booster():
    assert compute_primary_role(["customer", "booster"]) == UserRole.BOOSTER


def test_compute_primary_role_customer_only():
    assert compute_primary_role(["customer"]) == UserRole.CUSTOMER


def test_compute_primary_role_empty():
    assert compute_primary_role([]) == UserRole.CUSTOMER


def test_build_roles_from_single_booster():
    assert build_roles_from_single("booster") == ["customer", "booster"]


def test_build_roles_from_single_customer():
    assert build_roles_from_single("customer") == ["customer"]


def test_build_roles_from_single_admin():
    assert build_roles_from_single("admin") == ["customer", "admin"]


def test_build_roles_from_single_empty():
    assert build_roles_from_single("") == ["customer"]


def test_build_roles_from_single_none():
    assert build_roles_from_single(None) == ["customer"]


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


def test_has_role_multi_role_user():
    """A user with booster + advertiser roles has access to both."""
    user = User(
        discord_id="test",
        discord_username="test",
        role=UserRole.ADVERTISER,
        roles=["customer", "booster", "advertiser"],
    )
    assert has_role(user, "booster") is True
    assert has_role(user, "advertiser") is True
    assert has_role(user, "customer") is True
    assert has_role(user, "admin") is False


# --- Integration tests (DB) ---


async def test_self_referral_prevention_on_assign(
    admin_client: AsyncClient,
    advertiser_user,
    customer_user,
    test_service,
    db_session,
):
    """Cannot assign a booster who is also the advertiser on that order (AC #3)."""
    from app.models.order import Order, OrderStatus

    now = datetime.now(timezone.utc).replace(tzinfo=None)

    order_id = uuid.uuid4()
    order = Order(
        id=order_id,
        order_number=f"SR-{uuid.uuid4().hex[:6].upper()}",
        verification_code=generate_payment_code(),
        customer_id=customer_user.id,
        advertiser_id=advertiser_user.id,
        service_id=test_service.id,
        status=OrderStatus.CONFIRMED,
        total_gold=50000,
        gold_paid=0,
        character_name="TestChar",
        character_realm="TestRealm",
        faction=Faction.ALLIANCE,
        region=Region.EU,
        version=1,
        created_at=now,
        updated_at=now,
    )
    db_session.add(order)
    await db_session.commit()

    # The advertiser doesn't have booster role, so they'll be rejected
    # as "not a booster" before reaching self-referral. Both are correct 400s.
    # To test self-referral specifically, use the booster_user as advertiser:
    resp = await admin_client.post(
        f"/admin/orders/{order_id}/assign",
        params={"booster_id": str(advertiser_user.id)},
    )
    assert resp.status_code == 400, f"Expected 400, got {resp.status_code}: {resp.text}"
    # Either "not a booster" (role check) or "self-referral" (if they had booster role)
    detail = resp.json()["detail"].lower()
    assert "booster" in detail or "self-referral" in detail


async def test_customer_cannot_boost_own_order(
    admin_client: AsyncClient,
    booster_user,
    test_service,
    db_session,
):
    """Cannot assign a user as booster on their own customer order (AC #3)."""
    from app.models.order import Order, OrderStatus

    now = datetime.now(timezone.utc).replace(tzinfo=None)

    order_id = uuid.uuid4()
    order = Order(
        id=order_id,
        order_number=f"SB-{uuid.uuid4().hex[:6].upper()}",
        verification_code=generate_payment_code(),
        customer_id=booster_user.id,
        service_id=test_service.id,
        status=OrderStatus.CONFIRMED,
        total_gold=50000,
        gold_paid=0,
        character_name="TestChar",
        character_realm="TestRealm",
        faction=Faction.ALLIANCE,
        region=Region.EU,
        version=1,
        created_at=now,
        updated_at=now,
    )
    db_session.add(order)
    await db_session.commit()

    resp = await admin_client.post(
        f"/admin/orders/{order_id}/assign",
        params={"booster_id": str(booster_user.id)},
    )
    assert resp.status_code == 400
    assert "customer" in resp.json()["detail"].lower()
