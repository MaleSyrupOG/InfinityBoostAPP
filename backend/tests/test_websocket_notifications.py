"""WebSocket notification integration tests.

Verifies that status transitions and step updates trigger WebSocket notifications,
and that WebSocket failures do not break the primary request.
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import pytest

from app.models.order import Order, OrderStatus, BoostStep, Faction, Region
from app.models.order import _utc_now_naive
from app.utils.code_generation import generate_payment_code

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _create_pending_order(
    db_session,
    customer_id: uuid.UUID,
    service_id: uuid.UUID,
    *,
    booster_id: uuid.UUID | None = None,
    status: OrderStatus = OrderStatus.PENDING,
    total_gold: int = 50000,
    gold_paid: int = 0,
    payment_submitted_at: datetime | None = None,
    current_step: BoostStep | None = None,
    started_at: datetime | None = None,
) -> Order:
    """Insert an order directly into the DB for test setup."""
    now = _utc_now_naive()
    order = Order(
        id=uuid.uuid4(),
        order_number=f"WOW-WS{uuid.uuid4().hex[:5].upper()}",
        customer_id=customer_id,
        service_id=service_id,
        booster_id=booster_id,
        status=status,
        total_gold=total_gold,
        gold_paid=gold_paid,
        character_name="Testchar",
        character_realm="Silvermoon",
        faction=Faction.HORDE,
        region=Region.EU,
        verification_code=generate_payment_code(),
        payment_submitted_at=payment_submitted_at,
        current_step=current_step,
        started_at=started_at,
        created_at=now,
        updated_at=now,
    )
    db_session.add(order)
    await db_session.flush()
    return order


class TestStatusTransitionWebSocketNotification:
    """Verify notify_order_update is called after status transitions."""

    async def test_confirm_payment_sends_ws_notification(
        self, admin_client, db_session, customer_user, test_service
    ):
        """Mock manager, verify notify_order_update called after confirm-payment."""
        now = _utc_now_naive()
        order = await _create_pending_order(
            db_session,
            customer_user.id,
            test_service.id,
            payment_submitted_at=now,
        )
        await db_session.commit()

        with patch("app.routers.admin.orders.manager") as mock_manager:
            mock_manager.notify_order_update = AsyncMock()
            resp = await admin_client.post(f"/admin/orders/{order.id}/confirm-payment", json={"without_code": True, "left": order.total_gold})

        assert resp.status_code == 200
        mock_manager.notify_order_update.assert_awaited_once()
        call_args = mock_manager.notify_order_update.call_args
        assert call_args[0][0]["order_id"] == str(order.id)
        assert call_args[0][1] == str(customer_user.id)


class TestStepUpdateWebSocketNotification:
    """Verify notify_step_update is called after step transitions."""

    async def test_step_update_sends_ws_step_notification(
        self, booster_client, db_session, customer_user, booster_user, test_service
    ):
        """Mock manager, verify notify_step_update called after step transition."""
        order = await _create_pending_order(
            db_session,
            customer_user.id,
            test_service.id,
            booster_id=booster_user.id,
            status=OrderStatus.IN_PROGRESS,
            current_step=BoostStep.WAITING,
            started_at=_utc_now_naive(),
        )
        await db_session.commit()

        with patch("app.routers.customer_experience.manager") as mock_manager:
            mock_manager.notify_step_update = AsyncMock()
            resp = await booster_client.patch(
                f"/orders/{order.id}/tracking",
                json={"step": "preparing"},
            )

        assert resp.status_code == 200
        mock_manager.notify_step_update.assert_awaited_once()
        call_args = mock_manager.notify_step_update.call_args
        assert call_args[0][0]["order_id"] == str(order.id)
        assert call_args[0][0]["step"] == "preparing"
        assert call_args[0][1] == str(customer_user.id)
        assert call_args[0][2] == str(booster_user.id)


class TestWebSocketFailureDoesNotFailRequest:
    """Verify that WebSocket notification failures don't break the primary request."""

    async def test_ws_notification_failure_does_not_fail_request(
        self, admin_client, db_session, customer_user, test_service
    ):
        """Mock manager to raise exception, verify endpoint still returns 200."""
        now = _utc_now_naive()
        order = await _create_pending_order(
            db_session,
            customer_user.id,
            test_service.id,
            payment_submitted_at=now,
        )
        await db_session.commit()

        with patch("app.routers.admin.orders.manager") as mock_manager:
            mock_manager.notify_order_update = AsyncMock(
                side_effect=RuntimeError("WebSocket connection dead")
            )
            resp = await admin_client.post(f"/admin/orders/{order.id}/confirm-payment", json={"without_code": True, "left": order.total_gold})

        assert resp.status_code == 200
        mock_manager.notify_order_update.assert_awaited_once()


class TestOverrideStatusWebSocketNotification:
    """Verify admin override triggers WS notification."""

    async def test_override_status_sends_ws_notification(
        self, admin_client, db_session, customer_user, test_service
    ):
        """Verify admin override triggers WS notification."""
        order = await _create_pending_order(
            db_session,
            customer_user.id,
            test_service.id,
            status=OrderStatus.CONFIRMED,
        )
        await db_session.commit()

        with patch("app.routers.admin.orders.manager") as mock_manager:
            mock_manager.notify_order_update = AsyncMock()
            resp = await admin_client.post(
                f"/admin/orders/{order.id}/override-status",
                json={"status": "cancelled", "reason": "Test cancellation"},
            )

        assert resp.status_code == 200
        mock_manager.notify_order_update.assert_awaited_once()
        call_args = mock_manager.notify_order_update.call_args
        assert call_args[0][0]["order_id"] == str(order.id)
        assert call_args[0][1] == str(customer_user.id)


class TestAssignBoosterWebSocketNotification:
    """Verify assign_booster triggers WS notification."""

    async def test_assign_booster_sends_ws_notification(
        self, admin_client, db_session, customer_user, booster_user, test_service
    ):
        """Verify assigning a booster triggers WS notification."""
        order = await _create_pending_order(
            db_session,
            customer_user.id,
            test_service.id,
            status=OrderStatus.CONFIRMED,
        )
        await db_session.commit()

        with patch("app.routers.admin.orders.manager") as mock_manager:
            mock_manager.notify_order_update = AsyncMock()
            resp = await admin_client.post(
                f"/admin/orders/{order.id}/assign?booster_id={booster_user.id}",
            )

        assert resp.status_code == 200
        mock_manager.notify_order_update.assert_awaited_once()
        call_args = mock_manager.notify_order_update.call_args
        assert call_args[0][0]["order_id"] == str(order.id)
        assert call_args[0][1] == str(customer_user.id)
        assert call_args[0][2] == str(booster_user.id)


class TestUpdateOrderWebSocketNotification:
    """Verify update_order triggers WS notification."""

    async def test_update_order_sends_ws_notification(
        self, admin_client, db_session, customer_user, booster_user, test_service
    ):
        """Verify updating order status triggers WS notification."""
        order = await _create_pending_order(
            db_session,
            customer_user.id,
            test_service.id,
            booster_id=booster_user.id,
            status=OrderStatus.CONFIRMED,
        )
        await db_session.commit()

        with patch("app.routers.orders.crud.manager") as mock_manager:
            mock_manager.notify_order_update = AsyncMock()
            resp = await admin_client.patch(
                f"/orders/{order.id}",
                json={"status": "in_progress"},
            )

        assert resp.status_code == 200
        mock_manager.notify_order_update.assert_awaited_once()
        call_args = mock_manager.notify_order_update.call_args
        assert call_args[0][0]["order_id"] == str(order.id)
        assert call_args[0][1] == str(customer_user.id)


class TestCompleteOrderWebSocketNotification:
    """Verify complete_order triggers WS notification."""

    async def test_complete_order_sends_ws_notification(
        self, booster_client, db_session, customer_user, booster_user, test_service
    ):
        """Verify completing an order triggers WS notification."""
        order = await _create_pending_order(
            db_session,
            customer_user.id,
            test_service.id,
            booster_id=booster_user.id,
            status=OrderStatus.IN_PROGRESS,
            total_gold=50000,
            gold_paid=50000,
            started_at=_utc_now_naive(),
            current_step=BoostStep.WAITING_COMPLETION,
        )
        await db_session.commit()

        with patch("app.routers.orders.completion.manager") as mock_manager:
            mock_manager.notify_order_update = AsyncMock()
            mock_manager.broadcast = AsyncMock()
            resp = await booster_client.post(f"/orders/{order.id}/complete")

        assert resp.status_code == 200
        mock_manager.notify_order_update.assert_awaited_once()
        call_args = mock_manager.notify_order_update.call_args
        assert call_args[0][0]["order_id"] == str(order.id)
        assert call_args[0][1] == str(customer_user.id)
        assert call_args[0][2] == str(booster_user.id)


class TestBotStepUpdateWebSocketNotification:
    """Verify bot step update triggers WS notification."""

    async def test_bot_step_update_sends_ws_notification(
        self, test_app, db_session, customer_user, booster_user, test_service
    ):
        """Verify bot step update endpoint triggers WS step notification."""
        import httpx

        order = await _create_pending_order(
            db_session,
            customer_user.id,
            test_service.id,
            booster_id=booster_user.id,
            status=OrderStatus.IN_PROGRESS,
            current_step=BoostStep.WAITING,
            started_at=_utc_now_naive(),
        )
        await db_session.commit()

        bot_key = os.getenv("BOT_API_KEY", "bot-secret-key")
        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as bot_client:
            with patch("app.routers.bot.manager") as mock_manager:
                mock_manager.notify_step_update = AsyncMock()
                resp = await bot_client.patch(
                    f"/bot/orders/{order.order_number}/tracking",
                    json={"step": "preparing", "discord_id": booster_user.discord_id},
                    headers={"X-Bot-Key": bot_key},
                )

        assert resp.status_code == 200
        mock_manager.notify_step_update.assert_awaited_once()
        call_args = mock_manager.notify_step_update.call_args
        assert call_args[0][0]["order_id"] == str(order.id)
        assert call_args[0][0]["step"] == "preparing"
        assert call_args[0][1] == str(customer_user.id)
        assert call_args[0][2] == str(booster_user.id)
