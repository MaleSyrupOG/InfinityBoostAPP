"""State machine tests: transition validation, history recording, override, step transitions.

Tests the order state machine service and API endpoints against the real
PostgreSQL test database.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest

from app.models.order import Order, OrderStatus, BoostStep, Faction, Region
from app.utils.code_generation import generate_payment_code

pytestmark = pytest.mark.asyncio(loop_scope="session")


def _utc_now_naive() -> datetime:
    """Return current UTC time as a naive datetime (matches conftest helper)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _create_order_in_db(
    db_session,
    customer_id: uuid.UUID,
    service_id: uuid.UUID,
    *,
    status: OrderStatus = OrderStatus.PENDING,
    booster_id: uuid.UUID | None = None,
    current_step: BoostStep | None = None,
    total_gold: int = 50000,
) -> Order:
    """Insert an order directly into the DB for test setup."""
    now = _utc_now_naive()
    order = Order(
        id=uuid.uuid4(),
        order_number=f"WOW-SM{uuid.uuid4().hex[:6].upper()}",
        customer_id=customer_id,
        service_id=service_id,
        booster_id=booster_id,
        status=status,
        current_step=current_step,
        total_gold=total_gold,
        gold_paid=0,
        character_name="Testchar",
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


# ---------------------------------------------------------------------------
# Status Transition Validation
# ---------------------------------------------------------------------------


class TestStatusTransitionValidation:
    """Verify the state machine rejects invalid status transitions."""

    async def test_valid_pending_to_confirmed(
        self, db_session, customer_user, test_service
    ):
        """PENDING -> CONFIRMED is a valid transition."""
        from app.services.state_machine import execute_status_transition
        from app.models.order import ActorType

        order = await _create_order_in_db(db_session, customer_user.id, test_service.id)
        result = await execute_status_transition(
            db_session, order, OrderStatus.CONFIRMED, ActorType.ADMIN, None
        )
        assert result.status == OrderStatus.CONFIRMED

    async def test_invalid_pending_to_completed_rejected(
        self, db_session, customer_user, test_service
    ):
        """PENDING -> COMPLETED must be rejected (not in allowed transitions)."""
        from app.services.state_machine import execute_status_transition
        from app.models.order import ActorType
        from fastapi import HTTPException

        order = await _create_order_in_db(db_session, customer_user.id, test_service.id)
        with pytest.raises(HTTPException) as exc_info:
            await execute_status_transition(
                db_session, order, OrderStatus.COMPLETED, ActorType.ADMIN, None
            )
        assert exc_info.value.status_code == 400
        assert "Invalid status transition" in exc_info.value.detail

    async def test_invalid_completed_to_pending_rejected(
        self, db_session, customer_user, test_service
    ):
        """COMPLETED -> PENDING must be rejected (completed is terminal)."""
        from app.services.state_machine import execute_status_transition
        from app.models.order import ActorType
        from fastapi import HTTPException

        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.COMPLETED,
        )
        with pytest.raises(HTTPException) as exc_info:
            await execute_status_transition(
                db_session, order, OrderStatus.PENDING, ActorType.ADMIN, None
            )
        assert exc_info.value.status_code == 400

    async def test_invalid_cancelled_to_in_progress_rejected(
        self, db_session, customer_user, test_service
    ):
        """CANCELLED -> IN_PROGRESS must be rejected (cancelled is terminal)."""
        from app.services.state_machine import execute_status_transition
        from app.models.order import ActorType
        from fastapi import HTTPException

        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CANCELLED,
        )
        with pytest.raises(HTTPException) as exc_info:
            await execute_status_transition(
                db_session, order, OrderStatus.IN_PROGRESS, ActorType.ADMIN, None
            )
        assert exc_info.value.status_code == 400


# ---------------------------------------------------------------------------
# Transition History Recording
# ---------------------------------------------------------------------------


class TestTransitionHistory:
    """Verify that transitions create history records."""

    async def test_status_transition_records_history(
        self, db_session, customer_user, test_service
    ):
        """A status transition must create a history record with correct fields."""
        from app.services.state_machine import execute_status_transition, get_transition_history
        from app.models.order import ActorType, TransitionType

        order = await _create_order_in_db(db_session, customer_user.id, test_service.id)
        order_id = order.id

        await execute_status_transition(
            db_session, order, OrderStatus.CONFIRMED, ActorType.ADMIN, customer_user.id
        )
        await db_session.flush()

        history = await get_transition_history(db_session, order_id)
        assert len(history) >= 1

        record = history[-1]
        assert record.transition_type == TransitionType.STATUS
        assert record.from_value == "pending"
        assert record.to_value == "confirmed"
        assert record.actor_type == ActorType.ADMIN
        assert record.is_override is False

    async def test_step_transition_records_history(
        self, db_session, customer_user, booster_user, test_service
    ):
        """A step transition must create a history record."""
        from app.services.state_machine import execute_step_transition, get_transition_history
        from app.models.order import ActorType, TransitionType

        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.IN_PROGRESS, booster_id=booster_user.id,
        )
        order_id = order.id

        await execute_step_transition(
            db_session, order, BoostStep.WAITING, ActorType.BOOSTER, booster_user.id
        )
        await db_session.flush()

        history = await get_transition_history(db_session, order_id)
        step_records = [h for h in history if h.transition_type == TransitionType.STEP]
        assert len(step_records) >= 1

        record = step_records[-1]
        assert record.from_value is None
        assert record.to_value == "waiting"
        assert record.actor_type == ActorType.BOOSTER


# ---------------------------------------------------------------------------
# Admin Override
# ---------------------------------------------------------------------------


class TestAdminOverride:
    """Verify admin status override bypasses validation and records audit."""

    async def test_override_can_revert_confirmation(
        self, db_session, customer_user, test_service, admin_user
    ):
        """Admin override allows CONFIRMED -> PENDING."""
        from app.services.state_machine import execute_status_transition
        from app.models.order import ActorType

        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
        )

        result = await execute_status_transition(
            db_session, order, OrderStatus.PENDING, ActorType.ADMIN, admin_user.id,
            reason="Testing override", is_override=True,
        )
        assert result.status == OrderStatus.PENDING

    async def test_override_records_history_with_flag(
        self, db_session, customer_user, test_service, admin_user
    ):
        """Override transitions must set is_override=True in history."""
        from app.services.state_machine import execute_status_transition, get_transition_history
        from app.models.order import ActorType

        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.IN_PROGRESS,
        )
        order_id = order.id

        await execute_status_transition(
            db_session, order, OrderStatus.CANCELLED, ActorType.ADMIN, admin_user.id,
            reason="Customer refund", is_override=True,
        )
        await db_session.flush()

        history = await get_transition_history(db_session, order_id)
        override_records = [h for h in history if h.is_override]
        assert len(override_records) >= 1
        assert override_records[-1].reason == "Customer refund"

    async def test_override_api_requires_reason(self, admin_client, customer_user, test_service, db_session):
        """POST /admin/orders/{id}/override-status must reject missing reason."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
        )
        await db_session.commit()

        resp = await admin_client.post(
            f"/admin/orders/{order.id}/override-status",
            json={"status": "confirmed", "reason": ""},
        )
        assert resp.status_code == 422

    @pytest.mark.parametrize("target", ["pending", "cancelled"])
    async def test_cannot_reverse_completion(self, admin_client, customer_user, test_service, db_session, target):
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id, status=OrderStatus.COMPLETED,
        )
        await db_session.commit()
        response = await admin_client.post(
            f"/admin/orders/{order.id}/override-status",
            json={"status": target, "reason": "Attempt to reverse settlement"},
        )
        assert response.status_code == 400
        assert "terminal states" in response.json()["detail"].lower()
        await db_session.refresh(order)
        assert order.status == OrderStatus.COMPLETED

    async def test_override_api_success(self, admin_client, customer_user, test_service, db_session):
        """POST /admin/orders/{id}/override-status succeeds with valid payload."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
        )
        order_id = order.id  # Save before commit expires the object
        await db_session.commit()

        resp = await admin_client.post(
            f"/admin/orders/{order_id}/override-status",
            json={"status": "pending", "reason": "Customer requested revert"},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "pending"


# ---------------------------------------------------------------------------
# Step Transitions
# ---------------------------------------------------------------------------


class TestStepTransitions:
    """Verify step transition validation (strictly forward-only)."""

    async def test_valid_step_chain(
        self, db_session, customer_user, booster_user, test_service
    ):
        """Walk the full step chain: None -> WAITING -> PREPARING -> IN_PROGRESS."""
        from app.services.state_machine import execute_step_transition
        from app.models.order import ActorType

        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.IN_PROGRESS, booster_id=booster_user.id,
        )

        await execute_step_transition(db_session, order, BoostStep.WAITING, ActorType.BOOSTER, booster_user.id)
        assert order.current_step == BoostStep.WAITING

        await execute_step_transition(db_session, order, BoostStep.PREPARING, ActorType.BOOSTER, booster_user.id)
        assert order.current_step == BoostStep.PREPARING

        await execute_step_transition(db_session, order, BoostStep.IN_PROGRESS, ActorType.BOOSTER, booster_user.id)
        assert order.current_step == BoostStep.IN_PROGRESS

    async def test_invalid_step_skip_rejected(
        self, db_session, customer_user, booster_user, test_service
    ):
        """Skipping steps (None -> PREPARING) must be rejected."""
        from app.services.state_machine import execute_step_transition
        from app.models.order import ActorType
        from fastapi import HTTPException

        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.IN_PROGRESS, booster_id=booster_user.id,
        )

        with pytest.raises(HTTPException) as exc_info:
            await execute_step_transition(
                db_session, order, BoostStep.PREPARING, ActorType.BOOSTER, booster_user.id
            )
        assert exc_info.value.status_code == 400
        assert "Invalid step transition" in exc_info.value.detail


# ---------------------------------------------------------------------------
# History API Endpoint
# ---------------------------------------------------------------------------


class TestHistoryEndpoint:
    """Verify the GET /orders/{id}/history endpoint."""

    async def test_history_returns_ordered_records(
        self, customer_client, customer_user, test_service, db_session
    ):
        """History endpoint returns transition records in chronological order."""
        from app.services.state_machine import execute_status_transition, record_transition
        from app.models.order import ActorType, TransitionType

        order = await _create_order_in_db(db_session, customer_user.id, test_service.id)
        order_id = order.id

        # Record initial creation
        await record_transition(
            db_session, order_id, TransitionType.STATUS, None, "pending",
            ActorType.CUSTOMER, customer_user.id,
        )
        # Transition to confirmed
        await execute_status_transition(
            db_session, order, OrderStatus.CONFIRMED, ActorType.ADMIN, None,
        )
        await db_session.commit()

        resp = await customer_client.get(f"/orders/{order_id}/history")
        assert resp.status_code == 200, resp.text
        records = resp.json()
        assert len(records) >= 2
        # Verify chronological order
        timestamps = [r["created_at"] for r in records]
        assert timestamps == sorted(timestamps)


# ---------------------------------------------------------------------------
# Integration: Confirm-Payment creates history
# ---------------------------------------------------------------------------


class TestConfirmPaymentIntegration:
    """Verify POST /admin/orders/{id}/confirm-payment records transition history."""

    async def test_confirm_payment_creates_history_record(
        self, admin_client, customer_user, test_service, db_session
    ):
        """confirm-payment must create a PENDING->CONFIRMED history record."""
        order = await _create_order_in_db(db_session, customer_user.id, test_service.id)
        order.payment_submitted_at = _utc_now_naive()
        order_id = order.id  # Save before commit expires the object
        await db_session.commit()

        resp = await admin_client.post(f"/admin/orders/{order_id}/confirm-payment", json={"without_code": True, "left": order.total_gold})
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "confirmed"

        # Verify history was recorded
        history_resp = await admin_client.get(f"/orders/{order_id}/history")
        assert history_resp.status_code == 200
        records = history_resp.json()
        status_records = [r for r in records if r["transition_type"] == "status"]
        assert any(
            r["from_value"] == "pending" and r["to_value"] == "confirmed"
            for r in status_records
        ), f"No PENDING->CONFIRMED transition found in: {status_records}"


# ---------------------------------------------------------------------------
# Integration: Assign-Booster creates history
# ---------------------------------------------------------------------------


class TestAssignBoosterIntegration:
    """Verify POST /admin/orders/{id}/assign/{booster_id} records transition history."""

    async def test_assign_booster_creates_history_for_single_booster(
        self, admin_client, customer_user, booster_user, test_service, db_session
    ):
        """Assigning a single booster to a CONFIRMED order transitions to IN_PROGRESS with history."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
        )
        order_id = order.id  # Save before commit expires the object
        await db_session.commit()

        resp = await admin_client.post(
            f"/admin/orders/{order_id}/assign",
            params={"booster_id": str(booster_user.id)},
        )
        assert resp.status_code == 200, resp.text

        # Verify history was recorded
        history_resp = await admin_client.get(f"/orders/{order_id}/history")
        assert history_resp.status_code == 200
        records = history_resp.json()
        status_records = [r for r in records if r["transition_type"] == "status"]
        assert any(
            r["from_value"] == "confirmed" and r["to_value"] == "in_progress"
            for r in status_records
        ), f"No CONFIRMED->IN_PROGRESS transition found in: {status_records}"


# ---------------------------------------------------------------------------
# Integration: Actor types recorded correctly
# ---------------------------------------------------------------------------


class TestActorTypeRecording:
    """Verify different actor types are correctly recorded in transition history."""

    async def test_admin_actor_recorded(
        self, db_session, customer_user, test_service, admin_user
    ):
        """Admin transitions record ActorType.ADMIN with admin's user ID."""
        from app.services.state_machine import execute_status_transition, get_transition_history
        from app.models.order import ActorType

        order = await _create_order_in_db(db_session, customer_user.id, test_service.id)
        order_id = order.id

        await execute_status_transition(
            db_session, order, OrderStatus.CONFIRMED, ActorType.ADMIN, admin_user.id,
        )
        await db_session.flush()

        history = await get_transition_history(db_session, order_id)
        record = history[-1]
        assert record.actor_type == ActorType.ADMIN
        assert record.actor_id == admin_user.id

    async def test_booster_actor_recorded(
        self, db_session, customer_user, booster_user, test_service
    ):
        """Booster step transitions record ActorType.BOOSTER with booster's user ID."""
        from app.services.state_machine import execute_step_transition, get_transition_history
        from app.models.order import ActorType

        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.IN_PROGRESS, booster_id=booster_user.id,
        )
        order_id = order.id

        await execute_step_transition(
            db_session, order, BoostStep.WAITING, ActorType.BOOSTER, booster_user.id,
        )
        await db_session.flush()

        history = await get_transition_history(db_session, order_id)
        step_records = [h for h in history if h.transition_type.value == "step"]
        record = step_records[-1]
        assert record.actor_type == ActorType.BOOSTER
        assert record.actor_id == booster_user.id

    async def test_customer_actor_recorded(
        self, db_session, customer_user, test_service
    ):
        """Customer-initiated transitions record ActorType.CUSTOMER with customer's user ID."""
        from app.services.state_machine import record_transition, get_transition_history
        from app.models.order import ActorType, TransitionType

        order = await _create_order_in_db(db_session, customer_user.id, test_service.id)
        order_id = order.id

        await record_transition(
            db_session, order_id, TransitionType.STATUS, None, "pending",
            ActorType.CUSTOMER, customer_user.id,
        )
        await db_session.flush()

        history = await get_transition_history(db_session, order_id)
        customer_records = [h for h in history if h.actor_type == ActorType.CUSTOMER]
        assert len(customer_records) >= 1
        assert customer_records[-1].actor_id == customer_user.id
