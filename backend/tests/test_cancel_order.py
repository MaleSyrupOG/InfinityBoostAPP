"""Cancel order tests: customer cancel endpoint, authorization, status validation.

Tests the POST /orders/{order_id}/cancel endpoint against the real
PostgreSQL test database.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch, AsyncMock

import pytest
from sqlalchemy import select

from app.models.order import Order, OrderBooster, OrderStatus, Faction, Region, _utc_now_naive
from app.models.transaction import Transaction, TransactionType
from app.models.audit import AuditLog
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

    @pytest.mark.parametrize("channel", ["web", "discord"])
    async def test_paid_cancellation_requires_admin_and_keeps_payment_until_refund(
        self, db_session, customer_user, test_service, customer_client, admin_client, bot_client,
        booster_client, channel,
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
        issue = path + "/refund/send"
        request = {"amount": 50000}
        assert (await customer_client.get(path)).json()["status"] == "confirmed"
        assert (await customer_client.post(f"{path}/cancel")).status_code == 400
        assert (await admin_client.post(f"{path}/cancel")).status_code == 403
        cancelled = await admin_client.patch(path, json={"status": "cancelled"})
        assert cancelled.status_code == 200, cancelled.text
        assert cancelled.json()["gold_paid"] == 50000
        assert (await admin_client.patch(path, json={"status": "cancelled"})).status_code == 400
        history = (await customer_client.get(f"{path}/history")).json()
        assert sum(h["to_value"] == "confirmed" for h in history) == 1
        changes = [(h["from_value"], h["actor_type"]) for h in history if h["to_value"] == "cancelled"]
        assert changes == [("confirmed", "admin")]
        assert await db_session.scalar(select(OrderBooster.id).where(OrderBooster.order_id == order_id)) is None
        movements = select(Transaction.type, Transaction.gold_amount).where(Transaction.order_id == order_id)
        assert (await db_session.execute(movements)).all() == [(TransactionType.PAYMENT, 50000)]
        assert cancelled.json()["refund"]["status"] == "pending"
        before = (await admin_client.get("/transactions/stats/summary")).json()
        assert before["pending_refunds"] == 50000 and before["available_gold"] == 0
        number = cancelled.json()["order_number"]
        confirm = path + "/refund/confirm"
        via_bot = f"/bot/orders/{number}/refund/confirm"
        assert (await customer_client.post(issue, json=request)).status_code == 403
        assert (await admin_client.post(issue, json={"amount": 49999})).status_code == 409
        sent = await admin_client.post(issue, json=request)
        assert sent.status_code == 200, sent.text
        code = sent.json()["code"]
        assert code.startswith("REF-")
        assert (await admin_client.post(issue, json=request)).status_code == 409
        for endpoint in ("/transactions", "/admin/transactions"):
            assert (await admin_client.post(endpoint, json={**transfer, "type": "refund"})).status_code == 409
        for view in (await customer_client.get(f"/orders/lookup/{number}"),
                     await bot_client.get(f"/bot/orders/{number}"), await admin_client.get(path)):
            assert view.json()["refund"]["status"] == "awaiting_confirmation"
            assert code not in view.text and "code_digest" not in view.text
            assert view.json()["gold_paid"] == 50000
        assert (await booster_client.post(confirm, json={"code": code})).status_code == 403
        assert (await bot_client.post(via_bot, json={"code": code, "discord_id": "12345"})).status_code == 403
        assert (await customer_client.post(confirm, json={"code": "REF-INVALID"})).status_code == 400
        assert (await db_session.execute(movements)).all() == [(TransactionType.PAYMENT, 50000)]
        async def web():
            return await customer_client.post(confirm, json={"code": code})

        async def bot():
            return await bot_client.post(via_bot, json={"code": code, "discord_id": customer_user.discord_id})

        first, replay = (web, bot) if channel == "web" else (bot, web)
        refund = await first()
        assert refund.status_code == 200, refund.text
        assert refund.json()["status"] == "refunded"
        assert (await replay()).status_code == 409
        assert (await admin_client.post(issue, json={**request, "reissue": True})).status_code == 409
        events = (await db_session.scalars(select(AuditLog).where(
            AuditLog.resource_id == str(order_id), AuditLog.action.like("refund_%")
        ).order_by(AuditLog.created_at))).all()
        assert [event.action for event in events] == ["refund_sent", "refund_confirmed"]
        assert events[-1].details["channel"] == channel
        assert all(code not in str(event.details) for event in events)
        result = (await customer_client.get(path)).json()
        assert result["refund"]["status"] == "refunded" and result["refund"]["amount"] == 50000
        assert result["status"] == "cancelled" and result["gold_paid"] == 0
        after = (await admin_client.get("/transactions/stats/summary")).json()
        assert after["pending_refunds"] == 0 and after["available_gold"] == 0
        assert (await db_session.execute(movements.order_by(Transaction.created_at))).all() == [
            (TransactionType.PAYMENT, 50000), (TransactionType.REFUND, 50000)
        ]

    async def test_refund_reissue_invalidates_old_code_and_rejects_unpaid_orders(
        self, db_session, customer_user, test_service, customer_client, admin_client
    ):
        order = await _create_order_in_db(db_session, customer_user.id, test_service.id)
        order.status = OrderStatus.CONFIRMED
        order.gold_paid = 12000
        await db_session.commit()
        path = f"/orders/{order.id}/refund"
        send, confirm = path + "/send", path + "/confirm"
        assert (await admin_client.post(send, json={"amount": 12000})).status_code == 409
        order.status = OrderStatus.CANCELLED
        order.gold_paid = 0
        await db_session.commit()
        assert (await admin_client.post(send, json={"amount": 50000})).status_code == 409
        order.gold_paid = 12000
        await db_session.commit()
        old = (await admin_client.post(send, json={"amount": 12000})).json()["code"]
        order.refund_expires_at = _utc_now_naive() - timedelta(seconds=1)
        await db_session.commit()
        assert (await customer_client.post(confirm, json={"code": old})).status_code == 410
        new = (await admin_client.post(send, json={"amount": 12000, "reissue": True})).json()["code"]
        assert (await customer_client.post(confirm, json={"code": old})).status_code == 400
        assert (await customer_client.post(confirm, json={"code": new.lower()})).status_code == 200
        await db_session.refresh(order)
        assert order.gold_paid == 0 and order.refund_amount == 12000 and order.refund_code_digest is None

    async def test_cancel_pending_order_succeeds(
        self, db_session, customer_user, test_service, customer_client
    ):
        """Customer cancels a PENDING order -> 200, status is CANCELLED."""
        order = await _create_order_in_db(db_session, customer_user.id, test_service.id)
        order_id = order.id
        await db_session.commit()

        with patch("app.routers.orders._settlement.notify_order_status_change", new_callable=AsyncMock) as mock_notify, \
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

        with patch("app.routers.orders._settlement.notify_order_status_change", new_callable=AsyncMock), \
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

        with patch("app.routers.orders._settlement.notify_order_status_change", new_callable=AsyncMock), \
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

        with patch("app.routers.orders._settlement.notify_order_status_change", new_callable=AsyncMock) as mock_notify, \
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

        with patch("app.routers.orders._settlement.notify_order_status_change", new_callable=AsyncMock), \
             patch("app.routers.orders.crud.manager") as mock_manager:
            mock_manager.notify_order_update = AsyncMock()
            resp = await customer_client.post(f"/orders/{order_id}/cancel")

        assert resp.status_code == 200
        assert resp.json()["status"] == "cancelled"
