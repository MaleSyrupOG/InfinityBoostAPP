"""Order lifecycle tests: creation, status transitions, assignment, completion, cancellation.

Tests the full order state machine against the real PostgreSQL test database.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest

from app.models.order import Order, OrderStatus, Faction, Region
from app.models.user import User, UserRole
from app.models.service import Service, ServiceCategory
from app.models.audit import AuditLog, AuditAction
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
    order_number: str | None = None,
    total_gold: int = 50000,
    started_at: datetime | None = None,
    completed_at: datetime | None = None,
) -> Order:
    """Insert an order directly into the DB for test setup."""
    now = _utc_now_naive()
    order = Order(
        id=uuid.uuid4(),
        order_number=order_number or f"WOW-T{uuid.uuid4().hex[:6].upper()}",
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
        started_at=started_at,
        completed_at=completed_at,
    )
    db_session.add(order)
    await db_session.flush()
    return order


# ---------------------------------------------------------------------------
# Order Creation
# ---------------------------------------------------------------------------


class TestOrderCreation:
    """Verify order creation via the API."""

    async def test_create_order_returns_pending_status(
        self, customer_client, test_service
    ):
        """Customer creates order via API; status must be PENDING with WOW- prefix."""
        payload = {
            "service_id": str(test_service.id),
            "character_name": "Testchar",
            "character_realm": "Silvermoon",
            "faction": "horde",
            "region": "eu",
        }
        resp = await customer_client.post("/orders", json=payload)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "pending"
        assert body["order_number"].startswith("WOW-")
        assert body["customer_id"] is not None
        assert body["total_gold"] == test_service.price_eu

    async def test_create_order_requires_auth(self, client, test_service):
        """Unauthenticated request must be rejected."""
        payload = {
            "service_id": str(test_service.id),
            "character_name": "Testchar",
            "character_realm": "Silvermoon",
            "faction": "horde",
            "region": "eu",
        }
        resp = await client.post("/orders", json=payload)
        assert resp.status_code == 401

    async def test_create_order_with_invalid_service_returns_404(
        self, customer_client
    ):
        """Order with a nonexistent service_id returns 404."""
        payload = {
            "service_id": str(uuid.uuid4()),
            "character_name": "Testchar",
            "character_realm": "Silvermoon",
            "faction": "horde",
            "region": "eu",
        }
        resp = await customer_client.post("/orders", json=payload)
        assert resp.status_code == 404

    async def test_create_order_without_service_or_bundle_creates_custom_order(
        self, customer_client
    ):
        """Order with neither service_id nor bundle_id creates a custom order (price TBD by admin)."""
        payload = {
            "character_name": "Testchar",
            "character_realm": "Silvermoon",
            "faction": "horde",
            "region": "eu",
        }
        resp = await customer_client.post("/orders", json=payload)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "pending"
        assert body["total_gold"] == 0  # Custom order: price TBD by admin
        assert body["service_id"] is None

    async def test_create_order_missing_required_fields(self, customer_client, test_service):
        """Order with missing required character fields returns 422."""
        # Missing character_name and character_realm
        payload = {
            "service_id": str(test_service.id),
            "faction": "horde",
            "region": "eu",
        }
        resp = await customer_client.post("/orders", json=payload)
        assert resp.status_code == 422
        body = resp.json()
        # Pydantic v2 returns field-level errors in detail array
        error_fields = [e["loc"][-1] for e in body["detail"]]
        assert "character_name" in error_fields
        assert "character_realm" in error_fields

    async def test_create_order_invalid_character_name(self, customer_client, test_service):
        """Order with invalid character name (special chars) returns 422."""
        payload = {
            "service_id": str(test_service.id),
            "character_name": "<script>alert('xss')</script>",
            "character_realm": "Silvermoon",
            "faction": "horde",
            "region": "eu",
        }
        resp = await customer_client.post("/orders", json=payload)
        assert resp.status_code == 422

    async def test_create_order_character_name_too_long(self, customer_client, test_service):
        """Order with character name exceeding 50 chars returns 422."""
        payload = {
            "service_id": str(test_service.id),
            "character_name": "A" * 51,
            "character_realm": "Silvermoon",
            "faction": "horde",
            "region": "eu",
        }
        resp = await customer_client.post("/orders", json=payload)
        assert resp.status_code == 422

    async def test_create_order_invalid_faction(self, customer_client, test_service):
        """Order with invalid faction enum returns 422."""
        payload = {
            "service_id": str(test_service.id),
            "character_name": "Testchar",
            "character_realm": "Silvermoon",
            "faction": "neutral",
            "region": "eu",
        }
        resp = await customer_client.post("/orders", json=payload)
        assert resp.status_code == 422

    async def test_create_order_invalid_region(self, customer_client, test_service):
        """Order with invalid region enum returns 422."""
        payload = {
            "service_id": str(test_service.id),
            "character_name": "Testchar",
            "character_realm": "Silvermoon",
            "faction": "horde",
            "region": "oce",
        }
        resp = await customer_client.post("/orders", json=payload)
        assert resp.status_code == 422

    async def test_create_order_inactive_service(
        self, customer_client, db_session
    ):
        """Order with an inactive/disabled service returns 400."""
        now = _utc_now_naive()
        inactive_svc = Service(
            id=uuid.uuid4(),
            name="Inactive Test Service",
            category=ServiceCategory.MYTHIC_PLUS,
            description="Disabled service for testing.",
            price_eu=10000,
            price_us=9000,
            is_active=False,
            sort_order=999,
            created_at=now,
        )
        db_session.add(inactive_svc)
        await db_session.flush()

        payload = {
            "service_id": str(inactive_svc.id),
            "character_name": "Testchar",
            "character_realm": "Silvermoon",
            "faction": "horde",
            "region": "eu",
        }
        resp = await customer_client.post("/orders", json=payload)
        assert resp.status_code == 400
        assert "not available" in resp.json()["detail"].lower()

    async def test_create_order_generates_audit_log(
        self, customer_client, db_session, test_service
    ):
        """Order creation generates an ORDER_CREATED audit log entry."""
        from app.models.audit import AuditLog, AuditAction

        payload = {
            "service_id": str(test_service.id),
            "character_name": "AuditTestChar",
            "character_realm": "Silvermoon",
            "faction": "alliance",
            "region": "eu",
        }
        resp = await customer_client.post("/orders", json=payload)
        assert resp.status_code == 200, resp.text
        order_number = resp.json()["order_number"]

        # Query audit log for this order
        from sqlalchemy import select
        result = await db_session.execute(
            select(AuditLog).where(
                AuditLog.action == AuditAction.ORDER_CREATED,
                AuditLog.resource_id == order_number,
            )
        )
        audit_entry = result.scalar_one_or_none()
        assert audit_entry is not None
        assert audit_entry.resource_type == "order"
        assert audit_entry.details["character_name"] == "AuditTestChar"
        assert audit_entry.details["region"] == "eu"

    async def test_create_order_region_specific_price(
        self, customer_client, test_service
    ):
        """Order total_gold uses correct region-specific price."""
        # test_service has price_eu=50000, price_us=45000
        payload = {
            "service_id": str(test_service.id),
            "character_name": "PriceTest",
            "character_realm": "Proudmoore",
            "faction": "alliance",
            "region": "us",
        }
        resp = await customer_client.post("/orders", json=payload)
        assert resp.status_code == 200, resp.text
        assert resp.json()["total_gold"] == test_service.price_us


# ---------------------------------------------------------------------------
# Status Transitions (via PATCH /orders/{id})
# ---------------------------------------------------------------------------


class TestStatusTransitions:
    """Verify order status transitions through the update endpoint."""

    async def test_transition_pending_to_confirmed(
        self, admin_client, db_session, customer_user, test_service
    ):
        """Admin can move an order from pending to confirmed."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id, status=OrderStatus.PENDING
        )
        resp = await admin_client.patch(
            f"/orders/{order.id}", json={"status": "confirmed"}
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "confirmed"

    async def test_transition_confirmed_to_in_progress(
        self, admin_client, db_session, customer_user, booster_user, test_service
    ):
        """Order can move from confirmed to in_progress after booster assigned."""
        order = await _create_order_in_db(
            db_session,
            customer_user.id,
            test_service.id,
            status=OrderStatus.CONFIRMED,
            booster_id=booster_user.id,
        )
        resp = await admin_client.patch(
            f"/orders/{order.id}", json={"status": "in_progress"}
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "in_progress"

    async def test_complete_order_via_endpoint(
        self, admin_client, db_session, customer_user, booster_user, test_service
    ):
        """POST /orders/{id}/complete transitions in_progress to completed."""
        order = await _create_order_in_db(
            db_session,
            customer_user.id,
            test_service.id,
            status=OrderStatus.IN_PROGRESS,
            booster_id=booster_user.id,
            started_at=_utc_now_naive(),
        )
        resp = await admin_client.post(f"/orders/{order.id}/complete")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "completed"
        assert body["completed_at"] is not None

    async def test_complete_order_rejects_non_in_progress(
        self, admin_client, db_session, customer_user, test_service
    ):
        """POST /orders/{id}/complete rejects orders not in_progress."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id, status=OrderStatus.PENDING
        )
        resp = await admin_client.post(f"/orders/{order.id}/complete")
        assert resp.status_code == 400
        assert "not in progress" in resp.json()["detail"].lower()

    async def test_complete_order_rejects_unassigned_booster(
        self, booster_client, db_session, customer_user, booster_user, test_service
    ):
        """Booster who is not assigned to the order cannot complete it."""
        # Create order assigned to a different booster
        other_booster = User(
            id=uuid.uuid4(),
            discord_id=f"other_booster_{uuid.uuid4().hex[:8]}",
            discord_username="OtherBooster",
            role=UserRole.BOOSTER,
            roles=["customer", "booster"],
            is_guild_member=True,
            created_at=_utc_now_naive(),
            updated_at=_utc_now_naive(),
        )
        db_session.add(other_booster)
        await db_session.flush()

        order = await _create_order_in_db(
            db_session,
            customer_user.id,
            test_service.id,
            status=OrderStatus.IN_PROGRESS,
            booster_id=other_booster.id,
            started_at=_utc_now_naive(),
        )
        resp = await booster_client.post(f"/orders/{order.id}/complete")
        assert resp.status_code == 403


# ---------------------------------------------------------------------------
# Booster Assignment
# ---------------------------------------------------------------------------


class TestBoosterAssignment:
    """Verify booster assignment rules."""

    async def test_admin_assigns_booster(
        self, admin_client, db_session, customer_user, booster_user, test_service
    ):
        """Admin can assign a booster to a confirmed order."""
        order = await _create_order_in_db(
            db_session,
            customer_user.id,
            test_service.id,
            status=OrderStatus.CONFIRMED,
        )
        resp = await admin_client.patch(
            f"/orders/{order.id}", json={"booster_id": str(booster_user.id)}
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["booster_id"] == str(booster_user.id)

    async def test_customer_cannot_update_order(
        self, customer_client, db_session, customer_user, booster_user, test_service
    ):
        """Customer cannot access the update endpoint (requires booster/admin)."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id, status=OrderStatus.PENDING
        )
        resp = await customer_client.patch(
            f"/orders/{order.id}", json={"booster_id": str(booster_user.id)}
        )
        assert resp.status_code == 403

    async def test_booster_cannot_set_booster_id(
        self, booster_client, db_session, customer_user, booster_user, test_service
    ):
        """Booster role cannot change booster_id (admin-only field)."""
        # Order must be assigned to the booster so the access check passes
        order = await _create_order_in_db(
            db_session,
            customer_user.id,
            test_service.id,
            status=OrderStatus.CONFIRMED,
            booster_id=booster_user.id,
        )
        fake_booster_id = str(uuid.uuid4())
        resp = await booster_client.patch(
            f"/orders/{order.id}", json={"booster_id": fake_booster_id}
        )
        # The request succeeds (booster can PATCH their assigned order),
        # but the booster_id field is NOT changed (admin-only)
        assert resp.status_code == 200
        assert resp.json()["booster_id"] == str(booster_user.id)


# ---------------------------------------------------------------------------
# Cancellation
# ---------------------------------------------------------------------------


class TestCancellation:
    """Verify order cancellation behaviour."""

    async def test_cancel_pending_order(
        self, admin_client, db_session, customer_user, test_service
    ):
        """Admin can cancel a pending order."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id, status=OrderStatus.PENDING
        )
        resp = await admin_client.patch(
            f"/orders/{order.id}", json={"status": "cancelled"}
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "cancelled"

    async def test_cancel_confirmed_order(
        self, admin_client, db_session, customer_user, test_service
    ):
        """Admin can cancel a confirmed order."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id, status=OrderStatus.CONFIRMED
        )
        resp = await admin_client.patch(
            f"/orders/{order.id}", json={"status": "cancelled"}
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "cancelled"


# ---------------------------------------------------------------------------
# Order Listing & Access Control
# ---------------------------------------------------------------------------


class TestOrderListing:
    """Verify that listing endpoints respect role-based visibility."""

    async def test_customer_sees_own_orders_only(
        self, customer_client, db_session, customer_user, admin_user, test_service
    ):
        """Customer should only see their own orders."""
        # Create two orders: one for this customer, one for admin as customer
        own = await _create_order_in_db(
            db_session, customer_user.id, test_service.id
        )
        other = await _create_order_in_db(
            db_session, admin_user.id, test_service.id
        )
        resp = await customer_client.get("/orders")
        assert resp.status_code == 200
        body = resp.json()
        order_ids = [o["id"] for o in body["orders"]]
        assert str(own.id) in order_ids
        assert str(other.id) not in order_ids

    async def test_admin_sees_all_orders(
        self, admin_client, db_session, customer_user, test_service
    ):
        """Admin should see all orders."""
        await _create_order_in_db(db_session, customer_user.id, test_service.id)
        resp = await admin_client.get("/orders")
        assert resp.status_code == 200
        body = resp.json()
        # Admin sees at least the orders we created (may be more from other tests)
        assert body["total"] >= 1


# ---------------------------------------------------------------------------
# Order Detail Access
# ---------------------------------------------------------------------------


class TestOrderDetail:
    """Verify single-order retrieval and access control."""

    async def test_get_order_detail(
        self, customer_client, db_session, customer_user, test_service
    ):
        """Customer can retrieve their own order detail."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id
        )
        resp = await customer_client.get(f"/orders/{order.id}")
        assert resp.status_code == 200
        assert resp.json()["order_number"] == order.order_number

    async def test_customer_cannot_access_other_order(
        self, customer_client, db_session, admin_user, test_service
    ):
        """Customer cannot access another user's order."""
        order = await _create_order_in_db(
            db_session, admin_user.id, test_service.id
        )
        resp = await customer_client.get(f"/orders/{order.id}")
        assert resp.status_code == 403

    async def test_get_order_detail_with_null_service_does_not_crash(
        self, customer_client, db_session, customer_user, test_service
    ):
        """GET /orders/{id} must return 200 (not 500) for orders whose service was deleted.

        Regression: OrderDetailResponse.service was non-nullable, causing a
        Pydantic ValidationError -> 500 when an order's service had been
        removed from the catalog. Real production has orphaned orders from
        deactivated/deleted services.
        """
        # Create order pointing at a real service first, then null out service_id
        # to simulate a deleted-service scenario without violating FK constraints.
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id
        )
        order.service_id = None
        await db_session.flush()

        resp = await customer_client.get(f"/orders/{order.id}")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["order_number"] == order.order_number
        assert body.get("service") is None


# ---------------------------------------------------------------------------
# Verification Code Generation
# ---------------------------------------------------------------------------


class TestVerificationCode:
    """Verify payment verification code generation and exposure via API."""

    async def test_order_creation_generates_verification_code(
        self, customer_client, test_service
    ):
        """Order creation generates a verification_code visible via GET /orders/{id}."""
        payload = {
            "service_id": str(test_service.id),
            "character_name": "VerifyChar",
            "character_realm": "Silvermoon",
            "faction": "horde",
            "region": "eu",
        }
        resp = await customer_client.post("/orders", json=payload)
        assert resp.status_code == 200, resp.text
        order_id = resp.json()["id"]
        # Fetch order detail (OrderDetailResponse includes verification_code)
        detail_resp = await customer_client.get(f"/orders/{order_id}")
        assert detail_resp.status_code == 200
        body = detail_resp.json()
        assert "verification_code" in body
        assert body["verification_code"].startswith("PAY-")
        assert len(body["verification_code"]) == 12  # PAY- + 8 chars

    async def test_verification_code_is_unique(
        self, customer_client, test_service
    ):
        """Create multiple orders; all verification codes must be distinct."""
        codes = set()
        for _ in range(5):
            payload = {
                "service_id": str(test_service.id),
                "character_name": "UniqueTest",
                "character_realm": "Silvermoon",
                "faction": "horde",
                "region": "eu",
            }
            resp = await customer_client.post("/orders", json=payload)
            assert resp.status_code == 200, resp.text
            order_id = resp.json()["id"]
            detail_resp = await customer_client.get(f"/orders/{order_id}")
            assert detail_resp.status_code == 200
            codes.add(detail_resp.json()["verification_code"])
        assert len(codes) == 5, f"Expected 5 unique codes, got {len(codes)}"

    async def test_verification_code_format(
        self, customer_client, test_service
    ):
        """Code matches ^PAY-[A-Z2-9]{8}$ regex (no O/0/I/1/L)."""
        import re

        payload = {
            "service_id": str(test_service.id),
            "character_name": "FormatTest",
            "character_realm": "Silvermoon",
            "faction": "horde",
            "region": "eu",
        }
        resp = await customer_client.post("/orders", json=payload)
        assert resp.status_code == 200, resp.text
        order_id = resp.json()["id"]
        detail_resp = await customer_client.get(f"/orders/{order_id}")
        assert detail_resp.status_code == 200
        code = detail_resp.json()["verification_code"]
        assert re.match(r"^PAY-[A-HJ-NP-Z2-9]{8}$", code), f"Code {code} contains forbidden characters"

    async def test_order_detail_includes_verification_code(
        self, customer_client, db_session, customer_user, test_service
    ):
        """GET /orders/{id} returns verification_code."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id
        )
        resp = await customer_client.get(f"/orders/{order.id}")
        assert resp.status_code == 200
        body = resp.json()
        assert "verification_code" in body
        assert body["verification_code"] == order.verification_code

    async def test_order_lookup_returns_order(
        self, customer_client, db_session, customer_user, test_service
    ):
        """GET /orders/lookup/{order_number} returns the order (verification_code via detail endpoint)."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id
        )
        resp = await customer_client.get(f"/orders/lookup/{order.order_number}")
        assert resp.status_code == 200
        body = resp.json()
        assert body["order_number"] == order.order_number
        # verification_code is available via GET /orders/{id} (OrderDetailResponse)
        detail_resp = await customer_client.get(f"/orders/{body['id']}")
        assert detail_resp.status_code == 200
        assert detail_resp.json()["verification_code"] == order.verification_code


# ---------------------------------------------------------------------------
# Payment Submission
# ---------------------------------------------------------------------------


class TestPaymentSubmission:
    """Verify the POST /orders/{id}/submit-payment endpoint."""

    async def test_submit_payment_success(
        self, customer_client, db_session, customer_user, test_service
    ):
        """Customer can mark payment as submitted; timestamp is set, status stays PENDING."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id
        )
        resp = await customer_client.post(f"/orders/{order.id}/submit-payment")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "pending"
        assert body["payment_submitted_at"] is not None

    async def test_submit_payment_not_owner(
        self, booster_client, db_session, customer_user, test_service
    ):
        """Booster cannot submit payment for another user's order (403)."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id
        )
        resp = await booster_client.post(f"/orders/{order.id}/submit-payment")
        assert resp.status_code == 403

    async def test_submit_payment_already_submitted(
        self, customer_client, db_session, customer_user, test_service
    ):
        """Double-submission returns 409 Conflict."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id
        )
        order.payment_submitted_at = _utc_now_naive()
        await db_session.flush()

        resp = await customer_client.post(f"/orders/{order.id}/submit-payment")
        assert resp.status_code == 409

    async def test_submit_payment_non_pending(
        self, customer_client, db_session, customer_user, test_service
    ):
        """Cannot submit payment for orders not in PENDING status (400)."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
        )
        resp = await customer_client.post(f"/orders/{order.id}/submit-payment")
        assert resp.status_code == 400

    async def test_submit_payment_order_not_found(self, customer_client):
        """Submitting payment for a nonexistent order returns 404."""
        fake_id = uuid.uuid4()
        resp = await customer_client.post(f"/orders/{fake_id}/submit-payment")
        assert resp.status_code == 404

    async def test_submit_payment_clears_rejection_reason(
        self, customer_client, db_session, customer_user, test_service
    ):
        """Resubmitting payment after rejection clears payment_rejection_reason."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id
        )
        # Simulate a previous rejection: reason set, payment_submitted_at cleared
        order.payment_rejection_reason = "Gold sent to wrong character"
        await db_session.flush()

        resp = await customer_client.post(f"/orders/{order.id}/submit-payment")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["payment_submitted_at"] is not None
        assert body["payment_rejection_reason"] is None

    async def test_payment_submitted_at_in_response(
        self, customer_client, db_session, customer_user, test_service
    ):
        """GET /orders/{id} includes payment_submitted_at field."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id
        )
        # Initially null
        resp = await customer_client.get(f"/orders/{order.id}")
        assert resp.status_code == 200
        assert resp.json()["payment_submitted_at"] is None

        # After submission, should be populated
        await customer_client.post(f"/orders/{order.id}/submit-payment")
        resp = await customer_client.get(f"/orders/{order.id}")
        assert resp.status_code == 200
        assert resp.json()["payment_submitted_at"] is not None


# ---------------------------------------------------------------------------
# Admin Confirm / Reject Payment (Story 2.5)
# ---------------------------------------------------------------------------


class TestAdminConfirmPayment:
    """Verify admin confirm-payment and reject-payment endpoints."""

    async def _make_submitted_order(self, db_session, customer_user, test_service):
        """Create a PENDING order with payment_submitted_at set."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.PENDING, total_gold=50000,
        )
        order.payment_submitted_at = _utc_now_naive()
        await db_session.flush()
        return order

    async def test_confirm_payment_success(
        self, admin_client, db_session, customer_user, test_service
    ):
        """POST /admin/orders/{id}/confirm-payment sets gold_paid, status=CONFIRMED."""
        order = await self._make_submitted_order(db_session, customer_user, test_service)

        resp = await admin_client.post(f"/admin/orders/{order.id}/confirm-payment")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "confirmed"
        assert body["gold_paid"] == 50000
        assert body["payment_rejection_reason"] is None
        ledger = await admin_client.get("/transactions", params={"order_id": str(order.id)})
        assert ledger.status_code == 200
        assert [(row["type"], row["gold_amount"]) for row in ledger.json()["transactions"]] == [
            ("payment", 50000)
        ]

    async def test_confirm_payment_not_pending(
        self, admin_client, db_session, customer_user, test_service
    ):
        """Returns 400 for CONFIRMED/IN_PROGRESS orders."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED, total_gold=50000,
        )
        order.payment_submitted_at = _utc_now_naive()
        await db_session.flush()

        resp = await admin_client.post(f"/admin/orders/{order.id}/confirm-payment")
        assert resp.status_code == 400
        assert "not in pending status" in resp.json()["detail"]

    async def test_confirm_payment_no_submission(
        self, admin_client, db_session, customer_user, test_service
    ):
        """Returns 400 if payment_submitted_at is null."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.PENDING, total_gold=50000,
        )

        resp = await admin_client.post(f"/admin/orders/{order.id}/confirm-payment")
        assert resp.status_code == 400
        assert "not been submitted" in resp.json()["detail"]

    async def test_confirm_payment_not_found(self, admin_client):
        """Returns 404 for invalid order_id."""
        fake_id = uuid.uuid4()
        resp = await admin_client.post(f"/admin/orders/{fake_id}/confirm-payment")
        assert resp.status_code == 404

    async def test_confirm_payment_not_admin(
        self, customer_client, db_session, customer_user, test_service
    ):
        """Returns 403 for non-admin users."""
        order = await self._make_submitted_order(db_session, customer_user, test_service)

        resp = await customer_client.post(f"/admin/orders/{order.id}/confirm-payment")
        assert resp.status_code == 403

    async def test_confirm_payment_audit_log(
        self, admin_client, db_session, customer_user, test_service
    ):
        """Verifies AuditLog entry created with correct action and details."""
        from sqlalchemy import select

        order = await self._make_submitted_order(db_session, customer_user, test_service)

        resp = await admin_client.post(f"/admin/orders/{order.id}/confirm-payment")
        assert resp.status_code == 200

        result = await db_session.execute(
            select(AuditLog)
            .where(
                AuditLog.action == AuditAction.PAYMENT_CONFIRMED,
                AuditLog.resource_id == order.order_number,
            )
            .order_by(AuditLog.created_at.desc())
        )
        audit = result.scalar_one_or_none()
        assert audit is not None
        assert audit.details["verification_code"] == order.verification_code
        assert audit.details["gold_amount"] == 50000

    async def test_reject_payment_success(
        self, admin_client, db_session, customer_user, test_service
    ):
        """POST /admin/orders/{id}/reject-payment clears payment_submitted_at, sets rejection reason."""
        order = await self._make_submitted_order(db_session, customer_user, test_service)

        resp = await admin_client.post(
            f"/admin/orders/{order.id}/reject-payment",
            json={"reason": "Gold not received on designated character"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "pending"
        assert body["payment_submitted_at"] is None
        assert body["payment_rejection_reason"] == "Gold not received on designated character"

    async def test_reject_payment_reason_required(
        self, admin_client, db_session, customer_user, test_service
    ):
        """Returns 422 if reason is missing or empty."""
        order = await self._make_submitted_order(db_session, customer_user, test_service)

        resp = await admin_client.post(
            f"/admin/orders/{order.id}/reject-payment",
            json={"reason": ""},
        )
        assert resp.status_code == 422

    async def test_reject_payment_not_pending(
        self, admin_client, db_session, customer_user, test_service
    ):
        """Returns 400 for non-PENDING orders."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.IN_PROGRESS, total_gold=50000,
        )
        order.payment_submitted_at = _utc_now_naive()
        await db_session.flush()

        resp = await admin_client.post(
            f"/admin/orders/{order.id}/reject-payment",
            json={"reason": "Test reason"},
        )
        assert resp.status_code == 400

    async def test_reject_payment_audit_log(
        self, admin_client, db_session, customer_user, test_service
    ):
        """Verifies AuditLog entry created with rejection reason."""
        from sqlalchemy import select

        order = await self._make_submitted_order(db_session, customer_user, test_service)

        resp = await admin_client.post(
            f"/admin/orders/{order.id}/reject-payment",
            json={"reason": "Wrong character received gold"},
        )
        assert resp.status_code == 200

        result = await db_session.execute(
            select(AuditLog)
            .where(
                AuditLog.action == AuditAction.PAYMENT_REJECTED,
                AuditLog.resource_id == order.order_number,
            )
            .order_by(AuditLog.created_at.desc())
        )
        audit = result.scalar_one_or_none()
        assert audit is not None
        assert audit.details["rejection_reason"] == "Wrong character received gold"
        assert audit.details["verification_code"] == order.verification_code
