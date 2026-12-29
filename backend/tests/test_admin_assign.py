"""Admin booster assignment tests (Story 9.2)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from app.config import get_settings
from app.models.order import Order, OrderStatus, OrderBooster, Faction, Region
from app.models.audit import AuditLog, AuditAction
from app.utils.code_generation import generate_payment_code

pytestmark = pytest.mark.asyncio(loop_scope="session")


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def _create_confirmed_order(db_session, customer_id, service_id) -> Order:
    """Create a CONFIRMED order ready for assignment."""
    now = _utc_now_naive()
    order = Order(
        id=uuid.uuid4(),
        order_number=f"WOW-A{uuid.uuid4().hex[:6].upper()}",
        customer_id=customer_id,
        service_id=service_id,
        status=OrderStatus.CONFIRMED,
        total_gold=50000,
        gold_paid=50000,
        character_name="AssignChar",
        character_realm="Silvermoon",
        faction=Faction.HORDE,
        region=Region.EU,
        verification_code=generate_payment_code(),
        created_at=now,
        updated_at=now,
    )
    db_session.add(order)
    await db_session.flush()
    return order


class TestBoosterAssignment:
    """Tests for POST /admin/orders/{id}/assign."""

    async def test_assign_booster_success(
        self, admin_client, db_session, customer_user, booster_user, test_service
    ):
        """Admin can assign a booster to a CONFIRMED order."""
        order = await _create_confirmed_order(db_session, customer_user.id, test_service.id)
        await db_session.commit()

        resp = await admin_client.post(
            f"/admin/orders/{order.id}/assign",
            params={"booster_id": str(booster_user.id)},
        )
        assert resp.status_code == 200
        assert "assigned" in resp.json()["message"].lower()

    async def test_assign_creates_order_booster_record(
        self, admin_client, db_session, customer_user, booster_user, test_service
    ):
        """Assignment creates an OrderBooster dual-write record."""
        order = await _create_confirmed_order(db_session, customer_user.id, test_service.id)
        await db_session.commit()

        await admin_client.post(
            f"/admin/orders/{order.id}/assign",
            params={"booster_id": str(booster_user.id)},
        )

        result = await db_session.execute(
            select(OrderBooster).where(OrderBooster.order_id == order.id)
        )
        ob = result.scalars().first()
        assert ob is not None
        assert ob.booster_id == booster_user.id

    async def test_assign_creates_audit_log(
        self, admin_client, db_session, customer_user, booster_user, test_service
    ):
        """Assignment creates an ORDER_ASSIGNED audit log entry."""
        order = await _create_confirmed_order(db_session, customer_user.id, test_service.id)
        await db_session.commit()

        await admin_client.post(
            f"/admin/orders/{order.id}/assign",
            params={"booster_id": str(booster_user.id)},
        )

        result = await db_session.execute(
            select(AuditLog).where(
                AuditLog.action == AuditAction.ORDER_ASSIGNED,
                AuditLog.resource_id == str(order.id),
            )
        )
        entry = result.scalars().first()
        assert entry is not None
        assert entry.details["booster_id"] == str(booster_user.id)

    async def test_assign_nonexistent_order_returns_404(self, admin_client):
        """Assigning to a nonexistent order returns 404."""
        resp = await admin_client.post(
            f"/admin/orders/{uuid.uuid4()}/assign",
            params={"booster_id": str(uuid.uuid4())},
        )
        assert resp.status_code == 404

    async def test_assign_non_booster_returns_400(
        self, admin_client, db_session, customer_user, test_service
    ):
        """Assigning a customer (non-booster) role returns 400."""
        order = await _create_confirmed_order(db_session, customer_user.id, test_service.id)
        await db_session.commit()

        resp = await admin_client.post(
            f"/admin/orders/{order.id}/assign",
            params={"booster_id": str(customer_user.id)},
        )
        assert resp.status_code == 400

    async def test_customer_cannot_assign(
        self, customer_client, db_session, customer_user, booster_user, test_service
    ):
        """Non-admin users cannot access the assign endpoint."""
        order = await _create_confirmed_order(db_session, customer_user.id, test_service.id)
        await db_session.commit()

        resp = await customer_client.post(
            f"/admin/orders/{order.id}/assign",
            params={"booster_id": str(booster_user.id)},
        )
        assert resp.status_code in (403, 422)


# ---------------------------------------------------------------------------
# Permission Tests (Story 9.6)
# ---------------------------------------------------------------------------


class TestAdminPermissions:
    """Tests for granular admin permission system."""

    async def test_an_admin_with_the_permission_can_access_orders(
        self, admin_client, db_session, customer_user, booster_user, test_service
    ):
        """Admin with every permission can access order endpoints."""
        resp = await admin_client.get("/admin/stats")
        assert resp.status_code == 200

    async def test_the_owner_cannot_modify_own_permissions(
        self, admin_client, db_session, admin_user, monkeypatch
    ):
        """The owner has all of them already (safety guard). The rest cannot change any: test_owner.py."""
        monkeypatch.setattr(get_settings(), "owner_discord_id", admin_user.discord_id)
        resp = await admin_client.patch(
            f"/admin/users/{admin_user.id}/permissions",
            json={"permissions": ["MANAGE_ORDERS"]},
        )
        assert resp.status_code == 400
        assert "own permissions" in resp.json()["detail"].lower()

    async def test_customer_cannot_access_admin_endpoints(
        self, customer_client
    ):
        """Non-admin users get 403 on admin endpoints."""
        resp = await customer_client.get("/admin/stats")
        assert resp.status_code in (403, 422)
