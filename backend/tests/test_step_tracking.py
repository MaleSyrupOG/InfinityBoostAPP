"""Tests for stories 3.4 and 3.5: step tracking and order completion.

Covers:
- accept_assignment auto-sets initial step to WAITING
- Sequential step advancement WAITING -> PREPARING -> ... -> WAITING_COMPLETION
- Skip attempts return 400 with clear message
- Wrong booster / customer cannot update tracking
- Tracking update on non-IN_PROGRESS order returns 400
- step_updated_at is set after each transition
- OrderTransitionHistory records created for each step change
- Booster completes order at WAITING_COMPLETION step
- Step guard rejects completion at wrong steps
- Admin bypass for completion at any step
- OrderBooster status, payout, and payment_status after completion
- Authorization: wrong booster / customer cannot complete
- Double-complete rejected
"""
import pytest
from sqlalchemy import select, func

from app.models.order import (
    Order,
    OrderBooster,
    OrderTransitionHistory,
    TransitionType,
    _utc_now_naive,
)
from tests.conftest import make_token

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _create_confirmed_order(admin_client, test_service, region="eu"):
    """Helper: the customer of the tests creates an order via API, and the admin confirms it."""
    buyer = {"Authorization": f"Bearer {make_token('900000000000100001')}"}
    create_resp = await admin_client.post("/orders", headers=buyer, json={
        "service_id": str(test_service.id),
        "character_name": "StepTest",
        "character_realm": "Silvermoon",
        "faction": "horde",
        "region": region,
    })
    assert create_resp.status_code == 200
    order_id = create_resp.json()["id"]

    confirm_resp = await admin_client.patch(f"/orders/{order_id}", json={
        "status": "confirmed",
    })
    assert confirm_resp.status_code == 200
    return order_id


async def _roll_and_end(admin_client, booster_client, order_id):
    """Helper: start roll, booster rolls, admin ends roll."""
    start_resp = await admin_client.post(f"/orders/{order_id}/start-roll", json={
        "roll_duration_minutes": 5,
    })
    assert start_resp.status_code == 200

    roll_resp = await booster_client.post(f"/orders/{order_id}/roll", json={"role": "tank"})
    assert roll_resp.status_code == 200

    end_resp = await admin_client.post(f"/orders/{order_id}/end-roll")
    assert end_resp.status_code == 200
    return end_resp.json()


async def _accept_assignment(booster_client, order_id):
    """Helper: booster accepts assignment."""
    resp = await booster_client.post(f"/orders/{order_id}/accept-assignment")
    assert resp.status_code == 200
    return resp.json()


async def _create_in_progress_order(admin_client, booster_client, test_service):
    """Helper: create order, roll, end roll, accept -> IN_PROGRESS with WAITING step."""
    order_id = await _create_confirmed_order(admin_client, test_service)
    await _roll_and_end(admin_client, booster_client, order_id)
    await _accept_assignment(booster_client, order_id)
    return order_id


class TestAcceptAssignmentAutoStep:
    """Task 1: accept_assignment auto-sets initial step to WAITING."""

    async def test_accept_sets_current_step_to_waiting(
        self, admin_client, booster_client, test_service, db_session
    ):
        """After accepting, order.current_step should be WAITING."""
        order_id = await _create_in_progress_order(admin_client, booster_client, test_service)

        result = await db_session.execute(select(Order).where(Order.id == order_id))
        order = result.scalar_one()
        assert order.current_step is not None
        assert order.current_step.value == "waiting"

    async def test_accept_sets_step_updated_at(
        self, admin_client, booster_client, test_service, db_session
    ):
        """After accepting, order.step_updated_at should be set."""
        order_id = await _create_in_progress_order(admin_client, booster_client, test_service)

        result = await db_session.execute(select(Order).where(Order.id == order_id))
        order = result.scalar_one()
        assert order.step_updated_at is not None

    async def test_accept_records_step_transition_history(
        self, admin_client, booster_client, test_service, db_session
    ):
        """Auto-set WAITING should create OrderTransitionHistory record."""
        order_id = await _create_in_progress_order(admin_client, booster_client, test_service)

        result = await db_session.execute(
            select(OrderTransitionHistory).where(
                OrderTransitionHistory.order_id == order_id,
                OrderTransitionHistory.transition_type == TransitionType.STEP,
                OrderTransitionHistory.to_value == "waiting",
            )
        )
        history = result.scalar_one_or_none()
        assert history is not None
        assert history.from_value is None


class TestSequentialStepAdvancement:
    """Task 2 backend validation: WAITING -> PREPARING -> ... -> WAITING_COMPLETION."""

    async def test_full_step_sequence(
        self, admin_client, booster_client, bot_client, test_service
    ):
        """Booster advances through all steps sequentially via PATCH /orders/{id}/tracking."""
        order_id = await _create_in_progress_order(admin_client, booster_client, test_service)

        details = (await admin_client.get(f"/orders/{order_id}")).json()
        number = details["order_number"]
        steps = ["preparing", "in_progress", "final_stage", "wrapping_up", "waiting_completion"]
        for step in steps:
            resp = await booster_client.patch(
                f"/orders/{order_id}/tracking",
                json={"step": step},
            )
            assert resp.status_code == 200, f"Failed to advance to {step}: {resp.text}"
            assert resp.json()["current_step"] == step
            info = (await bot_client.get(f"/bot/orders/{number}")).json()
            listing = (await bot_client.get("/bot/orders", params={
                "customer_discord_id": info["customer_discord_id"],
            })).json()["orders"]
            matching = next(row for row in listing if row["id"] == order_id)
            admin = (await admin_client.get(f"/orders/{order_id}")).json()
            for record in (info, matching, admin):
                assert record["status"] == "in_progress"
                assert record["current_step"] == step


class TestSkipStepRejection:
    """AC #4: Skip attempts return 400 with clear message."""

    async def test_skip_waiting_to_final_stage(
        self, admin_client, booster_client, test_service
    ):
        """WAITING -> FINAL_STAGE should be rejected."""
        order_id = await _create_in_progress_order(admin_client, booster_client, test_service)

        resp = await booster_client.patch(
            f"/orders/{order_id}/tracking",
            json={"step": "final_stage"},
        )
        assert resp.status_code == 400
        assert "Invalid step transition" in resp.json()["detail"]

    async def test_skip_preparing_to_wrapping_up(
        self, admin_client, booster_client, test_service
    ):
        """PREPARING -> WRAPPING_UP should be rejected."""
        order_id = await _create_in_progress_order(admin_client, booster_client, test_service)

        # Advance to PREPARING first
        resp1 = await booster_client.patch(
            f"/orders/{order_id}/tracking",
            json={"step": "preparing"},
        )
        assert resp1.status_code == 200

        # Try to skip to WRAPPING_UP
        resp2 = await booster_client.patch(
            f"/orders/{order_id}/tracking",
            json={"step": "wrapping_up"},
        )
        assert resp2.status_code == 400
        assert "Invalid step transition" in resp2.json()["detail"]

    async def test_backward_step_in_progress_to_waiting(
        self, admin_client, booster_client, test_service
    ):
        """IN_PROGRESS -> WAITING (backward) should be rejected."""
        order_id = await _create_in_progress_order(admin_client, booster_client, test_service)

        # Advance to PREPARING, then IN_PROGRESS
        for step in ["preparing", "in_progress"]:
            resp = await booster_client.patch(
                f"/orders/{order_id}/tracking",
                json={"step": step},
            )
            assert resp.status_code == 200

        # Try to go backward to WAITING
        resp = await booster_client.patch(
            f"/orders/{order_id}/tracking",
            json={"step": "waiting"},
        )
        assert resp.status_code == 400
        assert "Invalid step transition" in resp.json()["detail"]


class TestTrackingAuthorization:
    """Wrong booster / customer cannot update tracking."""

    async def test_wrong_booster_cannot_update_tracking(
        self, admin_client, booster_client, booster2_client, test_service
    ):
        """A different booster gets 403: the order was never theirs."""
        order_id = await _create_in_progress_order(admin_client, booster_client, test_service)

        resp = await booster2_client.patch(
            f"/orders/{order_id}/tracking",
            json={"step": "preparing"},
        )
        assert resp.status_code == 403
        assert resp.json()["detail"] == "You are not assigned to this order"

    async def test_customer_cannot_update_tracking(
        self, admin_client, booster_client, customer_client, test_service
    ):
        """The customer gets 403: they are not the assigned booster."""
        order_id = await _create_in_progress_order(admin_client, booster_client, test_service)

        resp = await customer_client.patch(
            f"/orders/{order_id}/tracking",
            json={"step": "preparing"},
        )
        assert resp.status_code == 403
        assert resp.json()["detail"] == "You are not assigned to this order"


class TestTrackingOrderStatusGuard:
    """Tracking update on non-IN_PROGRESS order returns 400."""

    async def test_tracking_on_confirmed_order(
        self, admin_client, booster_client, test_service
    ):
        """Tracking update on CONFIRMED order returns 400."""
        order_id = await _create_confirmed_order(admin_client, test_service)
        await _roll_and_end(admin_client, booster_client, order_id)

        # Order is CONFIRMED (not yet accepted), tracking update should fail
        resp = await booster_client.patch(
            f"/orders/{order_id}/tracking",
            json={"step": "preparing"},
        )
        assert resp.status_code == 400
        assert "not in progress" in resp.json()["detail"].lower() or "no longer in progress" in resp.json()["detail"].lower()


class TestStepTimestamps:
    """step_updated_at is set after each transition."""

    async def test_step_updated_at_advances(
        self, admin_client, booster_client, test_service, db_session
    ):
        """step_updated_at should update after each step change."""
        order_id = await _create_in_progress_order(admin_client, booster_client, test_service)

        # Get initial step_updated_at
        result = await db_session.execute(select(Order).where(Order.id == order_id))
        order = result.scalar_one()
        initial_ts = order.step_updated_at
        assert initial_ts is not None

        # Advance to PREPARING
        resp = await booster_client.patch(
            f"/orders/{order_id}/tracking",
            json={"step": "preparing"},
        )
        assert resp.status_code == 200

        # Verify step_updated_at changed
        await db_session.refresh(order)
        assert order.step_updated_at >= initial_ts


class TestStepTransitionHistory:
    """OrderTransitionHistory records created for each step change."""

    async def test_history_records_for_full_sequence(
        self, admin_client, booster_client, test_service, db_session
    ):
        """Each step advance should create a transition history record."""
        order_id = await _create_in_progress_order(admin_client, booster_client, test_service)

        steps = ["preparing", "in_progress", "final_stage"]
        for step in steps:
            resp = await booster_client.patch(
                f"/orders/{order_id}/tracking",
                json={"step": step},
            )
            assert resp.status_code == 200

        # Count step transition history records (including the auto-set WAITING)
        result = await db_session.execute(
            select(func.count()).select_from(OrderTransitionHistory).where(
                OrderTransitionHistory.order_id == order_id,
                OrderTransitionHistory.transition_type == TransitionType.STEP,
            )
        )
        count = result.scalar_one()
        # 1 (WAITING auto-set) + 3 (preparing, in_progress, final_stage) = 4
        assert count == 4


# ---------------------------------------------------------------------------
# Story 3.5: Mark orders as completed
# ---------------------------------------------------------------------------

async def _advance_to_waiting_completion(booster_client, order_id):
    """Helper: advance order through all steps to WAITING_COMPLETION."""
    steps = ["preparing", "in_progress", "final_stage", "wrapping_up", "waiting_completion"]
    for step in steps:
        resp = await booster_client.patch(
            f"/orders/{order_id}/tracking",
            json={"step": step},
        )
        assert resp.status_code == 200, f"Failed to advance to {step}: {resp.text}"


class TestOrderCompletion:
    """Story 3.5: Booster marks order as completed at WAITING_COMPLETION step."""

    async def test_booster_completes_at_waiting_completion(
        self, admin_client, booster_client, test_service
    ):
        """AC1: Booster at WAITING_COMPLETION -> complete -> COMPLETED status, step, and completed_at."""
        order_id = await _create_in_progress_order(admin_client, booster_client, test_service)
        await _advance_to_waiting_completion(booster_client, order_id)

        resp = await booster_client.post(f"/orders/{order_id}/complete")
        assert resp.status_code == 200

        data = resp.json()
        assert data["status"] == "completed"
        assert data["current_step"] == "completed"
        assert data["completed_at"] is not None

    async def test_complete_at_in_progress_step_rejected(
        self, admin_client, booster_client, test_service
    ):
        """AC3: Booster at IN_PROGRESS step -> complete -> 400."""
        order_id = await _create_in_progress_order(admin_client, booster_client, test_service)

        for step in ["preparing", "in_progress"]:
            resp = await booster_client.patch(
                f"/orders/{order_id}/tracking",
                json={"step": step},
            )
            assert resp.status_code == 200

        resp = await booster_client.post(f"/orders/{order_id}/complete")
        assert resp.status_code == 400
        assert resp.json()["detail"] == "Move the order to its last stage first: Waiting for Completion"

    async def test_complete_at_preparing_step_rejected(
        self, admin_client, booster_client, test_service
    ):
        """AC3: Booster at PREPARING step -> complete -> 400."""
        order_id = await _create_in_progress_order(admin_client, booster_client, test_service)

        resp = await booster_client.patch(
            f"/orders/{order_id}/tracking",
            json={"step": "preparing"},
        )
        assert resp.status_code == 200

        resp = await booster_client.post(f"/orders/{order_id}/complete")
        assert resp.status_code == 400
        assert resp.json()["detail"] == "Move the order to its last stage first: Waiting for Completion"

    async def test_admin_completes_at_any_step(
        self, admin_client, booster_client, test_service
    ):
        """Admin bypasses step check and can complete at any step."""
        order_id = await _create_in_progress_order(admin_client, booster_client, test_service)

        resp = await admin_client.post(f"/orders/{order_id}/complete")
        assert resp.status_code == 200
        assert resp.json()["status"] == "completed"

    async def test_order_booster_status_completed(
        self, admin_client, booster_client, test_service, db_session
    ):
        """AC1: OrderBooster.status set to COMPLETED after order completion."""
        order_id = await _create_in_progress_order(admin_client, booster_client, test_service)
        await _advance_to_waiting_completion(booster_client, order_id)

        resp = await booster_client.post(f"/orders/{order_id}/complete")
        assert resp.status_code == 200

        result = await db_session.execute(
            select(OrderBooster).where(OrderBooster.order_id == order_id)
        )
        ob = result.scalar_one()
        assert ob.status.value == "completed"

    async def test_payout_amount_populated(
        self, admin_client, booster_client, test_service, db_session
    ):
        """AC2: OrderBooster.payout_amount is populated after completion."""
        order_id = await _create_in_progress_order(admin_client, booster_client, test_service)
        await _advance_to_waiting_completion(booster_client, order_id)

        resp = await booster_client.post(f"/orders/{order_id}/complete")
        assert resp.status_code == 200

        result = await db_session.execute(
            select(OrderBooster).where(OrderBooster.order_id == order_id)
        )
        ob = result.scalar_one()
        assert ob.payout_amount is not None
        assert ob.payout_amount > 0

    async def test_payment_status_remains_unpaid(
        self, admin_client, booster_client, test_service, db_session
    ):
        """AC2: OrderBooster.payment_status remains UNPAID after completion."""
        order_id = await _create_in_progress_order(admin_client, booster_client, test_service)
        await _advance_to_waiting_completion(booster_client, order_id)

        resp = await booster_client.post(f"/orders/{order_id}/complete")
        assert resp.status_code == 200

        result = await db_session.execute(
            select(OrderBooster).where(OrderBooster.order_id == order_id)
        )
        ob = result.scalar_one()
        assert ob.payment_status.value == "unpaid"

    async def test_wrong_booster_cannot_complete(
        self, admin_client, booster_client, booster2_client, test_service
    ):
        """Wrong booster gets 403."""
        order_id = await _create_in_progress_order(admin_client, booster_client, test_service)
        await _advance_to_waiting_completion(booster_client, order_id)

        resp = await booster2_client.post(f"/orders/{order_id}/complete")
        assert resp.status_code == 403

    async def test_customer_cannot_complete(
        self, admin_client, booster_client, customer_client, test_service
    ):
        """Customer role gets 403 from dependency check."""
        order_id = await _create_in_progress_order(admin_client, booster_client, test_service)
        await _advance_to_waiting_completion(booster_client, order_id)

        resp = await customer_client.post(f"/orders/{order_id}/complete")
        assert resp.status_code == 403

    async def test_double_complete_rejected(
        self, admin_client, booster_client, test_service
    ):
        """Already COMPLETED order -> 400 (status no longer IN_PROGRESS)."""
        order_id = await _create_in_progress_order(admin_client, booster_client, test_service)
        await _advance_to_waiting_completion(booster_client, order_id)

        resp1 = await booster_client.post(f"/orders/{order_id}/complete")
        assert resp1.status_code == 200

        resp2 = await booster_client.post(f"/orders/{order_id}/complete")
        assert resp2.status_code == 400
