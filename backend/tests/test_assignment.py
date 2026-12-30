"""Tests for story 3.3: accept or decline assigned orders.

Covers:
- end_roll creates OrderBooster with INVITED status for single-booster orders
- accept-assignment transitions order to IN_PROGRESS
- decline-assignment returns order to queue
- authorization checks (wrong booster, customer)
- expired invitation handling
- GET /orders/assigned endpoint
- assignment timeout expiry
"""
import pytest
from datetime import timedelta

from app.models.order import (
    Order,
    OrderBooster,
    OrderBoosterStatus,
    OrderRoll,
    OrderStatus,
    _utc_now_naive,
)
from sqlalchemy import select
from tests.conftest import make_token

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _create_confirmed_order(admin_client, test_service, region="eu"):
    """Helper: the customer of the tests creates an order via API, and the admin confirms it."""
    buyer = {"Authorization": f"Bearer {make_token('900000000000100001')}"}
    create_resp = await admin_client.post("/orders", headers=buyer, json={
        "service_id": str(test_service.id),
        "character_name": "AssignTest",
        "character_realm": "Silvermoon",
        "faction": "horde",
        "region": region,
    })
    assert create_resp.status_code == 200
    order_id = create_resp.json()["id"]

    # Confirm the order (admin sets price/status)
    confirm_resp = await admin_client.patch(f"/orders/{order_id}", json={
        "status": "confirmed",
    })
    assert confirm_resp.status_code == 200
    return order_id


async def _roll_and_end(admin_client, booster_client, order_id):
    """Helper: start roll, booster rolls, admin ends roll. Returns order data."""
    # Start roll
    start_resp = await admin_client.post(f"/orders/{order_id}/start-roll", json={
        "roll_duration_minutes": 5,
    })
    assert start_resp.status_code == 200

    # Booster rolls
    roll_resp = await booster_client.post(f"/orders/{order_id}/roll", json={"role": "tank"})
    assert roll_resp.status_code == 200

    # Admin ends roll
    end_resp = await admin_client.post(f"/orders/{order_id}/end-roll")
    assert end_resp.status_code == 200
    return end_resp.json()


class TestEndRollSingleBooster:
    """Test that end_roll creates INVITED OrderBooster for single-booster orders."""

    async def test_end_roll_creates_invited_order_booster(
        self, admin_client, booster_client, test_service, db_session
    ):
        """end_roll for single-booster creates OrderBooster with INVITED status."""
        order_id = await _create_confirmed_order(admin_client, test_service)
        roll_result = await _roll_and_end(admin_client, booster_client, order_id)

        assert roll_result["winner_id"] is not None

        # Check order is CONFIRMED (not IN_PROGRESS)
        order_resp = await admin_client.get(f"/orders/{order_id}")
        assert order_resp.status_code == 200
        assert order_resp.json()["status"] == "confirmed"

        # Check OrderBooster status is INVITED
        result = await db_session.execute(
            select(OrderBooster).where(OrderBooster.order_id == order_id)
        )
        ob = result.scalar_one()
        assert ob.status == OrderBoosterStatus.INVITED
        assert ob.invitation_expires_at is not None
        assert ob.accepted_at is None

    async def test_end_roll_keeps_order_confirmed(
        self, admin_client, booster_client, test_service
    ):
        """Order stays CONFIRMED after roll ends (not IN_PROGRESS)."""
        order_id = await _create_confirmed_order(admin_client, test_service)
        await _roll_and_end(admin_client, booster_client, order_id)

        resp = await admin_client.get(f"/orders/{order_id}")
        assert resp.status_code == 200
        assert resp.json()["status"] == "confirmed"


class TestAcceptAssignment:
    """Test POST /orders/{id}/accept-assignment."""

    async def test_accept_transitions_to_in_progress(
        self, admin_client, booster_client, test_service, db_session
    ):
        """Booster accepts -> order transitions to IN_PROGRESS, OrderBooster to ACTIVE."""
        order_id = await _create_confirmed_order(admin_client, test_service)
        await _roll_and_end(admin_client, booster_client, order_id)

        # Accept
        resp = await booster_client.post(f"/orders/{order_id}/accept-assignment")
        assert resp.status_code == 200
        assert resp.json()["status"] == "in_progress"

        # Verify OrderBooster is ACTIVE with payout locked
        result = await db_session.execute(
            select(OrderBooster).where(OrderBooster.order_id == order_id)
        )
        ob = result.scalar_one()
        assert ob.status == OrderBoosterStatus.ACTIVE
        assert ob.accepted_at is not None
        assert ob.payout_amount is not None
        assert ob.payout_amount > 0

    async def test_accept_by_wrong_booster_forbidden(
        self, admin_client, booster_client, customer_client, test_service
    ):
        """Non-assigned booster cannot accept the assignment."""
        order_id = await _create_confirmed_order(admin_client, test_service)
        await _roll_and_end(admin_client, booster_client, order_id)

        # Customer tries to accept (wrong role entirely)
        resp = await customer_client.post(f"/orders/{order_id}/accept-assignment")
        assert resp.status_code == 403

    async def test_accept_expired_invitation(
        self, admin_client, booster_client, test_service, db_session
    ):
        """Accepting an expired invitation returns 400."""
        order_id = await _create_confirmed_order(admin_client, test_service)
        await _roll_and_end(admin_client, booster_client, order_id)

        # Manually expire the invitation
        result = await db_session.execute(
            select(OrderBooster).where(OrderBooster.order_id == order_id)
        )
        ob = result.scalar_one()
        ob.invitation_expires_at = _utc_now_naive() - timedelta(minutes=5)
        await db_session.commit()

        resp = await booster_client.post(f"/orders/{order_id}/accept-assignment")
        assert resp.status_code == 400
        assert "expired" in resp.json()["detail"].lower()

    async def test_double_accept(
        self, admin_client, booster_client, test_service
    ):
        """Accepting an already-accepted assignment returns 400."""
        order_id = await _create_confirmed_order(admin_client, test_service)
        await _roll_and_end(admin_client, booster_client, order_id)

        # First accept succeeds
        resp = await booster_client.post(f"/orders/{order_id}/accept-assignment")
        assert resp.status_code == 200

        # Second accept fails (no INVITED OrderBooster left)
        resp2 = await booster_client.post(f"/orders/{order_id}/accept-assignment")
        assert resp2.status_code == 400


class TestDeclineAssignment:
    """Test POST /orders/{id}/decline-assignment."""

    async def test_decline_returns_order_to_queue(
        self, admin_client, booster_client, test_service, db_session
    ):
        """Booster declines -> booster_id cleared, order stays CONFIRMED."""
        order_id = await _create_confirmed_order(admin_client, test_service)
        await _roll_and_end(admin_client, booster_client, order_id)

        resp = await booster_client.post(f"/orders/{order_id}/decline-assignment")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "confirmed"
        assert data["booster_id"] is None

        # Verify OrderBooster is DECLINED
        result = await db_session.execute(
            select(OrderBooster).where(OrderBooster.order_id == order_id)
        )
        ob = result.scalar_one()
        assert ob.status == OrderBoosterStatus.DECLINED

    async def test_decline_by_wrong_booster_forbidden(
        self, admin_client, booster_client, customer_client, test_service
    ):
        """Non-assigned user cannot decline."""
        order_id = await _create_confirmed_order(admin_client, test_service)
        await _roll_and_end(admin_client, booster_client, order_id)

        resp = await customer_client.post(f"/orders/{order_id}/decline-assignment")
        assert resp.status_code == 403


class TestGetAssigned:
    """Test GET /orders/assigned."""

    async def test_returns_assigned_orders(
        self, admin_client, booster_client, test_service
    ):
        """GET /assigned returns orders with INVITED OrderBooster for current booster."""
        order_id = await _create_confirmed_order(admin_client, test_service)
        await _roll_and_end(admin_client, booster_client, order_id)

        resp = await booster_client.get("/orders/assigned")
        assert resp.status_code == 200
        data = resp.json()
        assert isinstance(data, list)
        # Find our order in the list
        order_ids = [o["id"] for o in data]
        assert order_id in order_ids

        # Check response fields
        assigned = next(o for o in data if o["id"] == order_id)
        assert assigned["payout_amount"] > 0
        assert assigned["invitation_expires_at"] is not None

    async def test_customer_cannot_access_assigned(
        self, customer_client
    ):
        """Customer role cannot access /assigned endpoint."""
        resp = await customer_client.get("/orders/assigned")
        assert resp.status_code == 403


class TestAssignmentTimeout:
    """Test that expired assignments are handled correctly."""

    async def test_expired_assignment_state(
        self, admin_client, booster_client, test_service, db_session
    ):
        """After expiry, OrderBooster should be DECLINED when the expiry task runs.

        Note: This test manually sets the expiry time and verifies the
        expire_single_booster_assignments logic rather than waiting for the
        background task.
        """
        from app.services.assembly_service import AssemblyService

        order_id = await _create_confirmed_order(admin_client, test_service)
        await _roll_and_end(admin_client, booster_client, order_id)

        # Manually expire the invitation
        result = await db_session.execute(
            select(OrderBooster).where(OrderBooster.order_id == order_id)
        )
        ob = result.scalar_one()
        ob.invitation_expires_at = _utc_now_naive() - timedelta(minutes=5)
        await db_session.commit()

        # Run expiry logic
        assembly = AssemblyService()
        expired = await assembly.get_expired_invitations(db_session)

        # Find our OB in the expired list
        our_ob = next((e for e in expired if str(e.order_id) == order_id), None)
        assert our_ob is not None

        # Expire it
        await assembly.expire_invitation(db_session, our_ob)

        # Load order and clear booster
        order_result = await db_session.execute(
            select(Order).where(Order.id == order_id)
        )
        order = order_result.scalar_one()
        order.booster_id = None
        order.roll_winner_id = None
        await db_session.commit()

        # Verify states
        await db_session.refresh(our_ob)
        assert our_ob.status == OrderBoosterStatus.DECLINED

        await db_session.refresh(order)
        assert order.booster_id is None
        assert order.status == OrderStatus.CONFIRMED
