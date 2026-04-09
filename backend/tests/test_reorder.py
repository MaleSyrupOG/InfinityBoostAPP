"""One-click reorder tests: reorder_from_id validation and response handling.

Tests:
- Valid reorder from own completed order (AC#4)
- Ownership validation (403 for other customer's order)
- Status validation (400 for non-completed order)
- Non-existent order (404)
- Normal flow without reorder_from_id (null field)
- reorder_from_id present in OrderResponse
- Audit log includes reorder_from when provided
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.models.order import (
    Order, OrderStatus, Faction, Region, _utc_now_naive,
)
from app.models.audit import AuditLog, AuditAction
from app.models.user import User, UserRole
from app.utils.code_generation import generate_payment_code

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _create_order_in_db(
    db_session,
    customer_id: uuid.UUID,
    service_id: uuid.UUID,
    *,
    status: OrderStatus = OrderStatus.COMPLETED,
    total_gold: int = 50000,
    completed_at=None,
) -> Order:
    """Insert an order directly into the DB for test setup."""
    now = _utc_now_naive()
    order = Order(
        id=uuid.uuid4(),
        order_number=f"WOW-RO{uuid.uuid4().hex[:6].upper()}",
        customer_id=customer_id,
        service_id=service_id,
        status=status,
        total_gold=total_gold,
        gold_paid=0,
        character_name="ReorderChar",
        character_realm="Silvermoon",
        faction=Faction.HORDE,
        region=Region.EU,
        verification_code=generate_payment_code(),
        version=1,
        created_at=now,
        updated_at=now,
        completed_at=completed_at or (now if status == OrderStatus.COMPLETED else None),
    )
    db_session.add(order)
    await db_session.flush()
    return order


class TestReorderValidation:
    """Tests for reorder_from_id validation in POST /orders."""

    async def test_reorder_with_valid_completed_order_succeeds(
        self, customer_client, db_session, customer_user, test_service
    ):
        """Create order with valid reorder_from_id pointing to own completed order."""
        original = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.COMPLETED,
        )
        await db_session.commit()

        resp = await customer_client.post("/orders", json={
            "service_id": str(test_service.id),
            "character_name": "ReorderChar",
            "character_realm": "Silvermoon",
            "faction": "horde",
            "region": "eu",
            "reorder_from_id": str(original.id),
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["reorder_from_id"] == str(original.id)
        assert data["status"] == "pending"

    async def test_reorder_other_customers_order_returns_403(
        self, customer_client, db_session, booster_user, test_service
    ):
        """Reorder from another customer's order returns 403."""
        other_customer = User(
            id=uuid.uuid4(),
            discord_id=f"test_other_{uuid.uuid4().hex[:8]}",
            discord_username="OtherCustomer",
            role=UserRole.CUSTOMER,
            roles=["customer"],
            is_guild_member=True,
            created_at=_utc_now_naive(),
            updated_at=_utc_now_naive(),
        )
        db_session.add(other_customer)
        await db_session.flush()

        other_order = await _create_order_in_db(
            db_session, other_customer.id, test_service.id,
            status=OrderStatus.COMPLETED,
        )
        await db_session.commit()

        resp = await customer_client.post("/orders", json={
            "service_id": str(test_service.id),
            "character_name": "ReorderChar",
            "character_realm": "Silvermoon",
            "faction": "horde",
            "region": "eu",
            "reorder_from_id": str(other_order.id),
        })
        assert resp.status_code == 403
        assert "another customer" in resp.json()["detail"].lower()

    async def test_reorder_non_completed_order_returns_400(
        self, customer_client, db_session, customer_user, test_service
    ):
        """Reorder from non-completed (PENDING) order returns 400."""
        pending_order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.PENDING,
        )
        await db_session.commit()

        resp = await customer_client.post("/orders", json={
            "service_id": str(test_service.id),
            "character_name": "ReorderChar",
            "character_realm": "Silvermoon",
            "faction": "horde",
            "region": "eu",
            "reorder_from_id": str(pending_order.id),
        })
        assert resp.status_code == 400
        assert "completed" in resp.json()["detail"].lower()

    async def test_reorder_nonexistent_order_returns_404(
        self, customer_client, test_service
    ):
        """Reorder with non-existent order ID returns 404."""
        fake_id = str(uuid.uuid4())
        resp = await customer_client.post("/orders", json={
            "service_id": str(test_service.id),
            "character_name": "ReorderChar",
            "character_realm": "Silvermoon",
            "faction": "horde",
            "region": "eu",
            "reorder_from_id": fake_id,
        })
        assert resp.status_code == 404
        assert "not found" in resp.json()["detail"].lower()

    async def test_normal_order_without_reorder_succeeds(
        self, customer_client, test_service
    ):
        """Normal order creation without reorder_from_id succeeds with null field."""
        resp = await customer_client.post("/orders", json={
            "service_id": str(test_service.id),
            "character_name": "NormalChar",
            "character_realm": "Ragnaros",
            "faction": "alliance",
            "region": "us",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["reorder_from_id"] is None

    async def test_reorder_from_id_in_response(
        self, customer_client, db_session, customer_user, test_service
    ):
        """reorder_from_id is correctly returned in OrderResponse."""
        original = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.COMPLETED,
        )
        await db_session.commit()

        resp = await customer_client.post("/orders", json={
            "service_id": str(test_service.id),
            "character_name": "ResponseCheck",
            "character_realm": "Silvermoon",
            "faction": "horde",
            "region": "eu",
            "reorder_from_id": str(original.id),
        })
        assert resp.status_code == 200
        data = resp.json()
        assert "reorder_from_id" in data
        assert data["reorder_from_id"] == str(original.id)

    async def test_audit_log_includes_reorder_from(
        self, customer_client, db_session, customer_user, test_service
    ):
        """Audit log details include reorder_from when reorder_from_id is provided."""
        original = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.COMPLETED,
        )
        await db_session.commit()

        resp = await customer_client.post("/orders", json={
            "service_id": str(test_service.id),
            "character_name": "AuditCheck",
            "character_realm": "Silvermoon",
            "faction": "horde",
            "region": "eu",
            "reorder_from_id": str(original.id),
        })
        assert resp.status_code == 200
        order_number = resp.json()["order_number"]

        result = await db_session.execute(
            select(AuditLog).where(
                AuditLog.action == AuditAction.ORDER_CREATED,
                AuditLog.resource_id == order_number,
            )
        )
        logs = result.scalars().all()
        assert len(logs) >= 1
        assert logs[-1].details.get("reorder_from") == str(original.id)
