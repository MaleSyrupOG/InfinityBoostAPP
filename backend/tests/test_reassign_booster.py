"""Reassign booster tests: admin reassignment endpoint, authorization, status validation.

Tests the POST /admin/orders/{order_id}/reassign endpoint against the real
PostgreSQL test database.
"""

from __future__ import annotations

import uuid
from unittest.mock import patch, AsyncMock

import pytest
from sqlalchemy import select

from app.models.order import (
    Order, OrderStatus, OrderBooster, OrderBoosterStatus,
    BoosterRole, Faction, Region, _utc_now_naive,
)
from app.models.order import OrderTransitionHistory
from app.models.audit import AuditLog, AuditAction
from app.models.user import User, UserRole
from app.utils.code_generation import generate_payment_code

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _create_order_in_db(
    db_session,
    customer_id: uuid.UUID,
    service_id: uuid.UUID,
    *,
    status: OrderStatus = OrderStatus.CONFIRMED,
    booster_id: uuid.UUID | None = None,
    total_gold: int = 50000,
) -> Order:
    """Insert an order directly into the DB for test setup."""
    now = _utc_now_naive()
    order = Order(
        id=uuid.uuid4(),
        order_number=f"WOW-RA{uuid.uuid4().hex[:6].upper()}",
        customer_id=customer_id,
        service_id=service_id,
        booster_id=booster_id,
        status=status,
        total_gold=total_gold,
        gold_paid=0,
        character_name="Testchar",
        character_realm="Silvermoon",
        faction=Faction.HORDE,
        region=Region.EU,
        verification_code=generate_payment_code(),
        created_at=now,
        updated_at=now,
        started_at=now if status == OrderStatus.IN_PROGRESS else None,
    )
    db_session.add(order)
    await db_session.flush()
    return order


async def _create_order_booster(
    db_session,
    order_id: uuid.UUID,
    booster_id: uuid.UUID,
    *,
    role: BoosterRole = BoosterRole.LEAD,
    status: OrderBoosterStatus = OrderBoosterStatus.ACTIVE,
) -> OrderBooster:
    """Insert an OrderBooster record for dual-write consistency."""
    now = _utc_now_naive()
    ob = OrderBooster(
        id=uuid.uuid4(),
        order_id=order_id,
        booster_id=booster_id,
        role=role,
        status=status,
        invited_at=now,
        accepted_at=now,
    )
    db_session.add(ob)
    await db_session.flush()
    return ob


async def _create_booster_user(db_session, suffix: str) -> User:
    """Create an additional booster user for reassignment targets."""
    user = User(
        id=uuid.uuid4(),
        discord_id=f"reassign_booster_{suffix}_{uuid.uuid4().hex[:6]}",
        discord_username=f"ReassignTarget{suffix}",
        role=UserRole.BOOSTER,
        roles=["customer", "booster"],
        is_guild_member=True,
        is_available=True,
        created_at=_utc_now_naive(),
        updated_at=_utc_now_naive(),
    )
    db_session.add(user)
    await db_session.flush()
    return user


def _mock_admin_endpoint():
    """Context manager to mock WebSocket and notification dependencies."""
    return (
        patch("app.routers.admin.orders.notify_order_status_change", new_callable=AsyncMock),
        patch("app.routers.admin.orders.notify_booster_assigned", new_callable=AsyncMock),
        patch("app.routers.admin.orders.manager"),
    )


class TestReassignBooster:
    """Tests for POST /admin/orders/{order_id}/reassign endpoint."""

    @pytest.mark.parametrize("view", ["detail", "lookup", "transactions", "list"])
    async def test_reassigned_booster_loses_access(
        self, db_session, customer_user, booster_user, booster2_user, test_service,
        booster_client, booster2_client, view,
    ):
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id, booster_id=booster2_user.id,
        )
        await _create_order_booster(
            db_session, order.id, booster_user.id, status=OrderBoosterStatus.REASSIGNED,
        )
        await _create_order_booster(db_session, order.id, booster2_user.id)
        paths = {
            "detail": f"/orders/{order.id}",
            "lookup": f"/orders/lookup/{order.order_number}",
            "transactions": f"/transactions/order/{order.order_number}",
            "list": "/orders/?status=confirmed",
        }
        order_id = str(order.id)
        await db_session.commit()
        current = await booster2_client.get(paths[view])
        previous = await booster_client.get(paths[view])
        assert current.status_code == 200
        if view == "list":
            assert previous.status_code == 200
            assert order_id in {o["id"] for o in current.json()["orders"]}
            assert order_id not in {o["id"] for o in previous.json()["orders"]}
        else:
            assert previous.status_code == 403

    async def test_new_booster_can_start_reassigned_solo_order_once(
        self, db_session, customer_user, booster_user, booster2_user, test_service,
        admin_client, booster_client, booster2_client,
    ):
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id, status=OrderStatus.IN_PROGRESS,
            booster_id=booster_user.id,
        )
        order.gold_paid = order.total_gold
        await _create_order_booster(db_session, order.id, booster_user.id)
        path, target, version = f"/orders/{order.id}", str(booster2_user.id), order.version
        await db_session.commit()
        resp = await admin_client.post(
            f"/admin{path}/reassign",
            json={"new_booster_id": target, "version": version, "reason": "Shift change"},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "confirmed"
        assert (await booster_client.post(f"{path}/accept-assignment")).status_code == 403
        start = await booster2_client.post(f"{path}/accept-assignment")
        assert start.status_code == 200, start.text
        assert start.json()["current_step"] == "waiting"
        assert start.json()["gold_paid"] == 50000
        assert (await booster2_client.post(f"{path}/accept-assignment")).status_code == 400
        stale = await booster_client.patch(f"{path}/tracking", json={"step": "preparing"})
        assert stale.status_code == 409
        assert (await booster2_client.patch(f"{path}/tracking", json={"step": "preparing"})).status_code == 200

    @pytest.mark.parametrize("method", ["assign", "patch"])
    async def test_cannot_bypass_reassignment_with_initial_assignment(
        self, db_session, customer_user, booster_user, booster2_user, test_service, admin_client, method,
    ):
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id, booster_id=booster_user.id,
        )
        await _create_order_booster(db_session, order.id, booster_user.id)
        path, target = f"/orders/{order.id}", str(booster2_user.id)
        await db_session.commit()
        if method == "assign":
            response = await admin_client.post(f"/admin{path}/assign", params={"booster_id": target})
        else:
            response = await admin_client.patch(path, json={"booster_id": target})
        assert response.status_code == 409
        assert "reassign" in response.json()["detail"].lower()

    async def test_reassign_confirmed_order_succeeds(
        self, db_session, customer_user, booster_user, test_service, admin_client
    ):
        """Admin reassigns CONFIRMED order -> 200, booster_id updated, old OB REASSIGNED, new OB ACTIVE."""
        new_booster = await _create_booster_user(db_session, "conf")
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED, booster_id=booster_user.id,
        )
        await _create_order_booster(db_session, order.id, booster_user.id)
        order_id = order.id
        await db_session.commit()

        p1, p2, p3 = _mock_admin_endpoint()
        with p1, p2, p3 as mock_manager:
            mock_manager.notify_order_update = AsyncMock()
            mock_manager.send_personal = AsyncMock()
            resp = await admin_client.post(
                f"/admin/orders/{order_id}/reassign",
                json={"new_booster_id": str(new_booster.id), "reason": "Testing reassignment"},
            )

        assert resp.status_code == 200
        data = resp.json()
        assert data["booster_id"] == str(new_booster.id)
        assert data["status"] == "confirmed"

        # Verify OrderBooster records
        obs = [ob for ob in data["order_boosters"] if ob["role"] == "lead"]
        old_obs = [ob for ob in obs if ob["booster_id"] == str(booster_user.id)]
        new_obs = [ob for ob in obs if ob["booster_id"] == str(new_booster.id)]
        assert len(old_obs) == 1
        assert old_obs[0]["status"] == "reassigned"
        assert len(new_obs) == 1
        assert new_obs[0]["status"] == "active"

    async def test_reassign_in_progress_order_resets_to_confirmed(
        self, db_session, customer_user, booster_user, test_service, admin_client
    ):
        """Admin reassigns IN_PROGRESS order -> 200, status reset to CONFIRMED, progress cleared."""
        new_booster = await _create_booster_user(db_session, "ip")
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.IN_PROGRESS, booster_id=booster_user.id,
        )
        await _create_order_booster(db_session, order.id, booster_user.id)
        order_id = order.id
        await db_session.commit()

        p1, p2, p3 = _mock_admin_endpoint()
        with p1, p2, p3 as mock_manager:
            mock_manager.notify_order_update = AsyncMock()
            mock_manager.send_personal = AsyncMock()
            resp = await admin_client.post(
                f"/admin/orders/{order_id}/reassign",
                json={"new_booster_id": str(new_booster.id), "reason": "Booster unavailable"},
            )

        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "confirmed"
        assert data["current_step"] is None
        assert data["booster_id"] == str(new_booster.id)

    async def test_reassign_rolling_order_resets_to_confirmed(
        self, db_session, customer_user, booster_user, test_service, admin_client
    ):
        """Admin reassigns ROLLING order -> 200, status reset to CONFIRMED, roll state cleared."""
        new_booster = await _create_booster_user(db_session, "roll")
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.ROLLING, booster_id=booster_user.id,
        )
        order.roll_ends_at = _utc_now_naive()
        await _create_order_booster(db_session, order.id, booster_user.id)
        order_id = order.id
        await db_session.commit()

        p1, p2, p3 = _mock_admin_endpoint()
        with p1, p2, p3 as mock_manager:
            mock_manager.notify_order_update = AsyncMock()
            mock_manager.send_personal = AsyncMock()
            resp = await admin_client.post(
                f"/admin/orders/{order_id}/reassign",
                json={"new_booster_id": str(new_booster.id), "reason": "Roll expired"},
            )

        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "confirmed"
        assert data["booster_id"] == str(new_booster.id)
        assert data["roll_ends_at"] is None

    async def test_reassign_completed_order_rejected(
        self, db_session, customer_user, booster_user, test_service, admin_client
    ):
        """Admin reassigns COMPLETED order -> 400."""
        new_booster = await _create_booster_user(db_session, "comp")
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.COMPLETED, booster_id=booster_user.id,
        )
        await _create_order_booster(db_session, order.id, booster_user.id)
        order_id = order.id
        await db_session.commit()

        resp = await admin_client.post(
            f"/admin/orders/{order_id}/reassign",
            json={"new_booster_id": str(new_booster.id), "reason": "Test"},
        )
        assert resp.status_code == 400
        assert "completed" in resp.json()["detail"].lower()

    async def test_reassign_cancelled_order_rejected(
        self, db_session, customer_user, booster_user, test_service, admin_client
    ):
        """Admin reassigns CANCELLED order -> 400."""
        new_booster = await _create_booster_user(db_session, "canc")
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CANCELLED, booster_id=booster_user.id,
        )
        await _create_order_booster(db_session, order.id, booster_user.id)
        order_id = order.id
        await db_session.commit()

        resp = await admin_client.post(
            f"/admin/orders/{order_id}/reassign",
            json={"new_booster_id": str(new_booster.id), "reason": "Test"},
        )
        assert resp.status_code == 400
        assert "cancelled" in resp.json()["detail"].lower()

    async def test_reassign_pending_order_rejected(
        self, db_session, customer_user, test_service, admin_client
    ):
        """Admin reassigns PENDING order (no booster) -> 400."""
        new_booster = await _create_booster_user(db_session, "pend")
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.PENDING, booster_id=None,
        )
        order_id = order.id
        await db_session.commit()

        resp = await admin_client.post(
            f"/admin/orders/{order_id}/reassign",
            json={"new_booster_id": str(new_booster.id), "reason": "Test"},
        )
        assert resp.status_code == 400

    async def test_non_admin_cannot_reassign(
        self, db_session, customer_user, booster_user, test_service, customer_client
    ):
        """Non-admin (customer) tries to reassign -> 403."""
        new_booster = await _create_booster_user(db_session, "nonadmin")
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED, booster_id=booster_user.id,
        )
        await _create_order_booster(db_session, order.id, booster_user.id)
        order_id = order.id
        await db_session.commit()

        resp = await customer_client.post(
            f"/admin/orders/{order_id}/reassign",
            json={"new_booster_id": str(new_booster.id), "reason": "Test"},
        )
        assert resp.status_code == 403

    async def test_reassign_to_same_booster_rejected(
        self, db_session, customer_user, booster_user, test_service, admin_client
    ):
        """Reassigning to the same booster -> 400."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED, booster_id=booster_user.id,
        )
        await _create_order_booster(db_session, order.id, booster_user.id)
        order_id = order.id
        await db_session.commit()

        resp = await admin_client.post(
            f"/admin/orders/{order_id}/reassign",
            json={"new_booster_id": str(booster_user.id), "reason": "Same booster"},
        )
        assert resp.status_code == 400
        assert "same booster" in resp.json()["detail"].lower()

    async def test_reassign_to_nonexistent_booster_rejected(
        self, db_session, customer_user, booster_user, test_service, admin_client
    ):
        """Reassigning to a non-existent user -> 404."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED, booster_id=booster_user.id,
        )
        await _create_order_booster(db_session, order.id, booster_user.id)
        order_id = order.id
        await db_session.commit()

        fake_id = uuid.uuid4()
        resp = await admin_client.post(
            f"/admin/orders/{order_id}/reassign",
            json={"new_booster_id": str(fake_id), "reason": "Test"},
        )
        assert resp.status_code == 404
        assert "booster not found" in resp.json()["detail"].lower()

    async def test_reassign_to_non_booster_user_rejected(
        self, db_session, customer_user, booster_user, test_service, admin_client
    ):
        """Reassigning to a customer (non-booster) user -> 400."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED, booster_id=booster_user.id,
        )
        await _create_order_booster(db_session, order.id, booster_user.id)
        order_id = order.id
        await db_session.commit()

        resp = await admin_client.post(
            f"/admin/orders/{order_id}/reassign",
            json={"new_booster_id": str(customer_user.id), "reason": "Test"},
        )
        assert resp.status_code == 400
        assert "not a booster" in resp.json()["detail"].lower()

    async def test_audit_log_records_reassignment(
        self, db_session, customer_user, booster_user, test_service, admin_client, admin_user
    ):
        """Audit log records ORDER_REASSIGNED with old/new booster IDs and reason."""
        new_booster = await _create_booster_user(db_session, "audit")
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED, booster_id=booster_user.id,
        )
        await _create_order_booster(db_session, order.id, booster_user.id)
        order_id = order.id
        await db_session.commit()

        p1, p2, p3 = _mock_admin_endpoint()
        with p1, p2, p3 as mock_manager:
            mock_manager.notify_order_update = AsyncMock()
            mock_manager.send_personal = AsyncMock()
            resp = await admin_client.post(
                f"/admin/orders/{order_id}/reassign",
                json={"new_booster_id": str(new_booster.id), "reason": "Performance issue"},
            )

        assert resp.status_code == 200

        # Verify audit log
        result = await db_session.execute(
            select(AuditLog).where(
                AuditLog.resource_id == str(order_id),
                AuditLog.action == AuditAction.ORDER_REASSIGNED,
            )
        )
        audit = result.scalar_one_or_none()
        assert audit is not None
        assert audit.details["old_booster_id"] == str(booster_user.id)
        assert audit.details["new_booster_id"] == str(new_booster.id)
        assert audit.details["reason"] == "Performance issue"

    async def test_transition_history_records_reassignment(
        self, db_session, customer_user, booster_user, test_service, admin_client
    ):
        """OrderTransitionHistory records the reassignment."""
        new_booster = await _create_booster_user(db_session, "hist")
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.IN_PROGRESS, booster_id=booster_user.id,
        )
        await _create_order_booster(db_session, order.id, booster_user.id)
        order_id = order.id
        await db_session.commit()

        p1, p2, p3 = _mock_admin_endpoint()
        with p1, p2, p3 as mock_manager:
            mock_manager.notify_order_update = AsyncMock()
            mock_manager.send_personal = AsyncMock()
            resp = await admin_client.post(
                f"/admin/orders/{order_id}/reassign",
                json={"new_booster_id": str(new_booster.id), "reason": "Testing history"},
            )

        assert resp.status_code == 200

        # Verify transition history (IN_PROGRESS -> CONFIRMED override)
        result = await db_session.execute(
            select(OrderTransitionHistory).where(
                OrderTransitionHistory.order_id == order_id,
                OrderTransitionHistory.to_value == "confirmed",
                OrderTransitionHistory.from_value == "in_progress",
            )
        )
        transition = result.scalar_one_or_none()
        assert transition is not None
        assert transition.is_override is True
        assert transition.actor_type.value == "admin"

    async def test_websocket_notification_sent(
        self, db_session, customer_user, booster_user, test_service, admin_client
    ):
        """WebSocket notification sent to old booster, new booster, and customer."""
        new_booster = await _create_booster_user(db_session, "ws")
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED, booster_id=booster_user.id,
        )
        await _create_order_booster(db_session, order.id, booster_user.id)
        order_id = order.id
        old_booster_discord_id = booster_user.discord_id
        customer_id_str = str(customer_user.id)
        await db_session.commit()

        p1, p2, p3 = _mock_admin_endpoint()
        with p1, p2, p3 as mock_manager:
            mock_manager.notify_order_update = AsyncMock()
            mock_manager.send_personal = AsyncMock()
            resp = await admin_client.post(
                f"/admin/orders/{order_id}/reassign",
                json={"new_booster_id": str(new_booster.id), "reason": "WS test"},
            )

        assert resp.status_code == 200

        # notify_order_update called for customer + new booster + admin broadcast
        mock_manager.notify_order_update.assert_called_once()
        ws_args = mock_manager.notify_order_update.call_args[0]
        assert ws_args[0]["status"] == "confirmed"
        assert ws_args[1] == customer_id_str
        assert ws_args[2] == str(new_booster.id)

        # send_personal called for old booster with reassigned flag
        mock_manager.send_personal.assert_called_once()
        personal_args = mock_manager.send_personal.call_args[0]
        assert personal_args[0]["data"]["reassigned"] is True
        assert personal_args[1] == old_booster_discord_id

    async def test_reassign_to_previously_reassigned_booster_reactivates(
        self, db_session, customer_user, booster_user, test_service, admin_client
    ):
        """Re-assigning a booster who was previously reassigned reactivates their OrderBooster record."""
        booster_b = await _create_booster_user(db_session, "prev_b")
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED, booster_id=booster_user.id,
        )
        await _create_order_booster(db_session, order.id, booster_user.id)
        order_id = order.id
        await db_session.commit()

        p1, p2, p3 = _mock_admin_endpoint()

        # First reassignment: booster_user -> booster_b
        with p1, p2, p3 as mock_manager:
            mock_manager.notify_order_update = AsyncMock()
            mock_manager.send_personal = AsyncMock()
            resp = await admin_client.post(
                f"/admin/orders/{order_id}/reassign",
                json={"new_booster_id": str(booster_b.id), "reason": "First swap"},
            )
        assert resp.status_code == 200
        data = resp.json()
        assert data["booster_id"] == str(booster_b.id)

        p1, p2, p3 = _mock_admin_endpoint()

        # Second reassignment: booster_b -> booster_user (re-assign original)
        with p1, p2, p3 as mock_manager:
            mock_manager.notify_order_update = AsyncMock()
            mock_manager.send_personal = AsyncMock()
            resp2 = await admin_client.post(
                f"/admin/orders/{order_id}/reassign",
                json={"new_booster_id": str(booster_user.id), "reason": "Re-assign original"},
            )
        assert resp2.status_code == 200
        data2 = resp2.json()
        assert data2["booster_id"] == str(booster_user.id)

        # Verify the original booster's OrderBooster was reactivated (not duplicated)
        original_obs = [ob for ob in data2["order_boosters"] if ob["booster_id"] == str(booster_user.id)]
        assert len(original_obs) == 1, "Should reactivate existing record, not create duplicate"
        assert original_obs[0]["status"] == "active"
        assert original_obs[0]["role"] == "lead"

    async def test_reassign_order_with_no_booster_rejected(
        self, db_session, customer_user, test_service, admin_client
    ):
        """Reassigning an order with no booster assigned -> 400."""
        new_booster = await _create_booster_user(db_session, "noboost")
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED, booster_id=None,
        )
        order_id = order.id
        await db_session.commit()

        resp = await admin_client.post(
            f"/admin/orders/{order_id}/reassign",
            json={"new_booster_id": str(new_booster.id), "reason": "Test"},
        )
        assert resp.status_code == 400
        assert "no booster assigned" in resp.json()["detail"].lower()
