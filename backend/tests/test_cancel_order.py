"""Cancel order tests: customer cancel endpoint, authorization, status validation.

Tests the POST /orders/{order_id}/cancel endpoint against the real
PostgreSQL test database.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from unittest.mock import patch, AsyncMock

import pytest
from sqlalchemy import select

from app.models.order import Order, OrderBooster, OrderStatus, Faction, Region, _utc_now_naive
from app.models.transaction import Transaction, TransactionType
from app.utils.code_generation import generate_payment_code

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _create_order_in_db(
    db_session,
    customer_id: uuid.UUID,
    service_id: uuid.UUID,
    *,
    status: OrderStatus = OrderStatus.PENDING,
    booster_id: uuid.UUID | None = None,
    total_gold: int = 50000,
    payment_submitted_at: datetime | None = None,
) -> Order:
    """Insert an order directly into the DB for test setup."""
    now = _utc_now_naive()
    order = Order(
        id=uuid.uuid4(),
        order_number=f"WOW-CX{uuid.uuid4().hex[:6].upper()}",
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
        payment_submitted_at=payment_submitted_at,
        created_at=now,
        updated_at=now,
    )
    db_session.add(order)
    await db_session.flush()
    return order


class TestCancelOrder:
    """Tests for POST /orders/{order_id}/cancel endpoint."""

    async def test_paid_cancellation_requires_admin_and_keeps_payment_until_refund(
        self, db_session, customer_user, test_service, customer_client, admin_client
    ):
        """Cancelling a paid order and recording gold returned are distinct actions."""
        order = await _create_order_in_db(db_session, customer_user.id, test_service.id)
        order_id = order.id
        await db_session.commit()
        path = f"/orders/{order_id}"
        transfer = {
            "order_id": str(order_id), "gold_amount": 50000,
            "character_received": "Localtest", "realm_received": "Silvermoon",
        }
        payment = await admin_client.post("/transactions", json={**transfer, "type": "payment"})
        assert payment.status_code == 200, payment.text
        assert (await customer_client.get(path)).json()["status"] == "confirmed"
        assert (await customer_client.post(f"{path}/cancel")).status_code == 400
        assert (await admin_client.post(f"{path}/cancel")).status_code == 403
        cancelled = await admin_client.patch(path, json={"status": "cancelled"})
        assert cancelled.status_code == 200, cancelled.text
        assert cancelled.json()["gold_paid"] == 50000
        assert (await admin_client.patch(path, json={"status": "cancelled"})).status_code == 400
        history = (await customer_client.get(f"{path}/history")).json()
        changes = [(h["from_value"], h["actor_type"]) for h in history if h["to_value"] == "cancelled"]
        assert changes == [("confirmed", "admin")]
        assert await db_session.scalar(select(OrderBooster.id).where(OrderBooster.order_id == order_id)) is None
        movements = select(Transaction.type, Transaction.gold_amount).where(Transaction.order_id == order_id)
        assert (await db_session.execute(movements)).all() == [(TransactionType.PAYMENT, 50000)]
        refund = await admin_client.post("/transactions", json={**transfer, "type": "refund"})
        assert refund.status_code == 200, refund.text
        result = (await customer_client.get(path)).json()
        assert result["status"] == "cancelled" and result["gold_paid"] == 0
        assert (await db_session.execute(movements.order_by(Transaction.created_at))).all() == [
            (TransactionType.PAYMENT, 50000), (TransactionType.REFUND, 50000)
        ]

    async def test_cancel_pending_order_succeeds(
        self, db_session, customer_user, test_service, customer_client
    ):
        """Customer cancels a PENDING order -> 200, status is CANCELLED."""
        order = await _create_order_in_db(db_session, customer_user.id, test_service.id)
        order_id = order.id
        await db_session.commit()

        with patch("app.routers.orders.crud.notify_order_status_change", new_callable=AsyncMock) as mock_notify, \
             patch("app.routers.orders.crud.manager") as mock_manager:
            mock_manager.notify_order_update = AsyncMock()
            resp = await customer_client.post(f"/orders/{order_id}/cancel")

        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "cancelled"
        assert data["id"] == str(order_id)

    async def test_cancel_confirmed_order_rejected(
        self, db_session, customer_user, test_service, customer_client
    ):
        """Customer cancels a CONFIRMED order -> 400, rejected."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id, status=OrderStatus.CONFIRMED
        )
        order_id = order.id
        await db_session.commit()

        resp = await customer_client.post(f"/orders/{order_id}/cancel")
        assert resp.status_code == 400
        assert "pending" in resp.json()["detail"].lower()

    async def test_cancel_in_progress_order_rejected(
        self, db_session, customer_user, test_service, customer_client
    ):
        """Customer cancels an IN_PROGRESS order -> 400, rejected."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id, status=OrderStatus.IN_PROGRESS
        )
        order_id = order.id
        await db_session.commit()

        resp = await customer_client.post(f"/orders/{order_id}/cancel")
        assert resp.status_code == 400
        assert "pending" in resp.json()["detail"].lower()

    async def test_cancel_completed_order_rejected(
        self, db_session, customer_user, test_service, customer_client
    ):
        """Customer cancels a COMPLETED order -> 400, rejected."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id, status=OrderStatus.COMPLETED
        )
        order_id = order.id
        await db_session.commit()

        resp = await customer_client.post(f"/orders/{order_id}/cancel")
        assert resp.status_code == 400
        assert "pending" in resp.json()["detail"].lower()

    async def test_cancel_already_cancelled_order_rejected(
        self, db_session, customer_user, test_service, customer_client
    ):
        """Customer cancels an already-CANCELLED order -> 400, rejected."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id, status=OrderStatus.CANCELLED
        )
        order_id = order.id
        await db_session.commit()

        resp = await customer_client.post(f"/orders/{order_id}/cancel")
        assert resp.status_code == 400
        assert "pending" in resp.json()["detail"].lower()

    async def test_different_user_cannot_cancel(
        self, db_session, customer_user, test_service, booster_client
    ):
        """Different user (not the order's customer) tries to cancel -> 403."""
        order = await _create_order_in_db(db_session, customer_user.id, test_service.id)
        order_id = order.id
        await db_session.commit()

        resp = await booster_client.post(f"/orders/{order_id}/cancel")
        assert resp.status_code == 403
        assert "own orders" in resp.json()["detail"].lower()

    async def test_verification_code_not_cleared(
        self, db_session, customer_user, test_service, customer_client
    ):
        """Verification code remains on the order record after cancellation."""
        order = await _create_order_in_db(db_session, customer_user.id, test_service.id)
        order_id = order.id
        original_code = order.verification_code
        await db_session.commit()

        with patch("app.routers.orders.crud.notify_order_status_change", new_callable=AsyncMock), \
             patch("app.routers.orders.crud.manager") as mock_manager:
            mock_manager.notify_order_update = AsyncMock()
            resp = await customer_client.post(f"/orders/{order_id}/cancel")

        assert resp.status_code == 200
        # verification_code is excluded from OrderResponse for security (not
        # exposed to boosters).  Verify it persists in the DB instead.
        await db_session.refresh(order)
        assert order.verification_code == original_code

    async def test_transition_history_records_cancellation(
        self, db_session, customer_user, test_service, customer_client
    ):
        """Transition history records the cancellation with ActorType.CUSTOMER."""
        order = await _create_order_in_db(db_session, customer_user.id, test_service.id)
        order_id = order.id
        await db_session.commit()

        with patch("app.routers.orders.crud.notify_order_status_change", new_callable=AsyncMock), \
             patch("app.routers.orders.crud.manager") as mock_manager:
            mock_manager.notify_order_update = AsyncMock()
            resp = await customer_client.post(f"/orders/{order_id}/cancel")

        assert resp.status_code == 200

        history_resp = await customer_client.get(f"/orders/{order_id}/history")
        assert history_resp.status_code == 200
        history = history_resp.json()
        cancel_entries = [h for h in history if h["to_value"] == "cancelled"]
        assert len(cancel_entries) >= 1
        assert cancel_entries[-1]["actor_type"] == "customer"
        assert cancel_entries[-1]["from_value"] == "pending"

    async def test_websocket_notification_triggered(
        self, db_session, customer_user, test_service, customer_client
    ):
        """WebSocket notification is triggered on cancellation."""
        order = await _create_order_in_db(db_session, customer_user.id, test_service.id)
        order_id = order.id
        await db_session.commit()

        with patch("app.routers.orders.crud.notify_order_status_change", new_callable=AsyncMock) as mock_notify, \
             patch("app.routers.orders.crud.manager") as mock_manager:
            mock_manager.notify_order_update = AsyncMock()
            resp = await customer_client.post(f"/orders/{order_id}/cancel")

        assert resp.status_code == 200
        # Verify WebSocket order_update (TanStack cache invalidation)
        mock_manager.notify_order_update.assert_called_once()
        ws_args = mock_manager.notify_order_update.call_args
        assert ws_args[0][0]["status"] == "cancelled"
        assert ws_args[0][1] == str(customer_user.id)
        # Verify notify_order_status_change called with correct 4 args (AC #2: customer receives confirmation)
        mock_notify.assert_called_once()
        notify_args = mock_notify.call_args[0]
        assert notify_args[2] == OrderStatus.PENDING    # old_status
        assert notify_args[3] == OrderStatus.CANCELLED   # new_status

    async def test_cancel_nonexistent_order_returns_404(
        self, customer_client
    ):
        """Cancelling a nonexistent order returns 404."""
        fake_id = uuid.uuid4()
        resp = await customer_client.post(f"/orders/{fake_id}/cancel")
        assert resp.status_code == 404

    async def test_cancel_allowed_when_payment_submitted(
        self, db_session, customer_user, test_service, customer_client
    ):
        """Cancel is allowed even when payment_submitted_at is set (still PENDING)."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            payment_submitted_at=_utc_now_naive(),
        )
        order_id = order.id
        await db_session.commit()

        with patch("app.routers.orders.crud.notify_order_status_change", new_callable=AsyncMock), \
             patch("app.routers.orders.crud.manager") as mock_manager:
            mock_manager.notify_order_update = AsyncMock()
            resp = await customer_client.post(f"/orders/{order_id}/cancel")

        assert resp.status_code == 200
        assert resp.json()["status"] == "cancelled"
