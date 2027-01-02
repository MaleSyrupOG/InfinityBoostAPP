"""Dispute creation, duplicate prevention, evidence upload, and access control tests.

Story 8.4: Customer Dispute Creation with Evidence.
"""

from __future__ import annotations

import io
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import selectinload

from app.models.notification import Notification, NotificationType
from app.models.operations import Dispute, DisputeStatus, DisputeCategory, DisputeEvidence
from app.models.order import Order, OrderStatus, Faction, Region
from app.models.user import User, UserRole
from app.services.operations_service import OperationsService
from app.utils.code_generation import generate_payment_code

pytestmark = pytest.mark.asyncio(loop_scope="session")


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def _create_order_in_db(
    db_session,
    customer_id: uuid.UUID,
    service_id: uuid.UUID,
    *,
    status: OrderStatus = OrderStatus.IN_PROGRESS,
    booster_id: uuid.UUID | None = None,
) -> Order:
    """Insert an order for dispute test setup."""
    now = _utc_now_naive()
    order = Order(
        id=uuid.uuid4(),
        order_number=f"WOW-D{uuid.uuid4().hex[:6].upper()}",
        customer_id=customer_id,
        service_id=service_id,
        booster_id=booster_id,
        status=status,
        total_gold=50000,
        gold_paid=0,
        character_name="DisputeChar",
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


# Minimal valid PNG: 1x1 pixel
VALID_PNG = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02"
    b"\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDAT"
    b"x\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\xc9\xfe\x92\xef"
    b"\x00\x00\x00\x00IEND\xaeB`\x82"
)


# ---------------------------------------------------------------------------
# Dispute Creation Tests
# ---------------------------------------------------------------------------


class TestDisputeCreation:
    """Tests for dispute creation and duplicate prevention."""

    async def test_create_dispute_via_api(
        self, customer_client, db_session, customer_user, test_service
    ):
        """Customer can create a dispute for their order."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
        )
        await db_session.commit()

        resp = await customer_client.post("/operations/disputes", json={
            "order_id": str(order.id),
            "category": "service_quality",
            "subject": "Boost was incomplete",
            "description": "The booster only completed half the dungeon runs.",
        })
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "open"
        assert "id" in body

    async def test_duplicate_dispute_returns_409(
        self, customer_client, db_session, customer_user, test_service
    ):
        """Second dispute on the same order with an open dispute returns 409."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
        )
        await db_session.commit()

        # First dispute succeeds
        resp1 = await customer_client.post("/operations/disputes", json={
            "order_id": str(order.id),
            "category": "timing",
            "subject": "Too slow",
            "description": "Took way too long.",
        })
        assert resp1.status_code == 200

        # Second dispute on same order fails
        resp2 = await customer_client.post("/operations/disputes", json={
            "order_id": str(order.id),
            "category": "communication",
            "subject": "No response",
            "description": "Booster ghosted me.",
        })
        assert resp2.status_code == 409
        assert resp2.json()["detail"] == "You have a dispute open about this order already. Add to it in My Disputes."

    async def test_an_admin_who_opens_another_one_reads_where_it_is(
        self, admin_client, customer_client, db_session, customer_user, test_service
    ):
        """My Disputes is the page of the customer."""
        order = await _create_order_in_db(db_session, customer_user.id, test_service.id)
        await db_session.commit()
        sent = {"order_id": str(order.id), "category": "timing", "subject": "Too slow", "description": "Took way too long."}
        assert (await customer_client.post("/operations/disputes", json=sent)).status_code == 200

        refused = await admin_client.post("/operations/disputes", json=sent)

        assert (refused.status_code, refused.json()["detail"]) == (409, "This order has a dispute open already. Add to it in Disputes.")

    async def test_dispute_on_nonexistent_order_returns_404(
        self, customer_client,
    ):
        """Dispute on nonexistent order returns 404."""
        resp = await customer_client.post("/operations/disputes", json={
            "order_id": str(uuid.uuid4()),
            "category": "other",
            "subject": "Test",
            "description": "Test description.",
        })
        assert resp.status_code == 404

    async def test_booster_cannot_create_dispute_on_others_order(
        self, booster_client, db_session, customer_user, test_service
    ):
        """Booster cannot create dispute on a customer's order (not their own).
        May return 403 (access denied) or 422 (role validation)."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
        )
        await db_session.commit()

        resp = await booster_client.post("/operations/disputes", json={
            "order_id": str(order.id),
            "category": "other",
            "subject": "Test",
            "description": "Test.",
        })
        assert resp.status_code in (403, 422)


# ---------------------------------------------------------------------------
# Evidence Upload Tests
# ---------------------------------------------------------------------------


class TestEvidenceUpload:
    """Tests for dispute evidence file upload."""

    async def test_upload_valid_image(
        self, customer_client, db_session, customer_user, test_service
    ):
        """Customer can upload a valid PNG image as evidence."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
        )
        await db_session.commit()

        # Create dispute first
        resp = await customer_client.post("/operations/disputes", json={
            "order_id": str(order.id),
            "category": "service_quality",
            "subject": "Evidence test",
            "description": "Testing evidence upload.",
        })
        assert resp.status_code == 200
        dispute_id = resp.json()["id"]

        # Upload evidence
        resp2 = await customer_client.post(
            f"/operations/disputes/{dispute_id}/evidence",
            files={"file": ("screenshot.png", VALID_PNG, "image/png")},
        )
        assert resp2.status_code == 200
        body = resp2.json()
        assert body["file_url"].startswith("/uploads/disputes/")
        assert body["file_url"].partition("?")[0].endswith(".png")

    async def test_upload_oversized_file_returns_413(
        self, customer_client, db_session, customer_user, test_service
    ):
        """Files exceeding 10 MB are rejected with 413."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
        )
        await db_session.commit()

        resp = await customer_client.post("/operations/disputes", json={
            "order_id": str(order.id),
            "category": "other",
            "subject": "Large file test",
            "description": "Testing oversized file.",
        })
        dispute_id = resp.json()["id"]

        # Create a file > 10 MB (just headers + padding)
        big_file = VALID_PNG + b"\x00" * (10 * 1024 * 1024 + 1)
        resp2 = await customer_client.post(
            f"/operations/disputes/{dispute_id}/evidence",
            files={"file": ("big.png", big_file, "image/png")},
        )
        assert resp2.status_code == 413

    async def test_upload_invalid_type_returns_400(
        self, customer_client, db_session, customer_user, test_service
    ):
        """Files with invalid magic bytes are rejected."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
        )
        await db_session.commit()

        resp = await customer_client.post("/operations/disputes", json={
            "order_id": str(order.id),
            "category": "other",
            "subject": "Invalid type test",
            "description": "Testing invalid file type.",
        })
        dispute_id = resp.json()["id"]

        # Send a text file pretending to be an image
        resp2 = await customer_client.post(
            f"/operations/disputes/{dispute_id}/evidence",
            files={"file": ("malicious.exe", b"MZ\x90\x00" + b"\x00" * 100, "application/octet-stream")},
        )
        assert resp2.status_code == 400

    async def test_non_participant_cannot_upload_evidence(
        self, booster_client, customer_client, db_session, customer_user, booster_user, test_service
    ):
        """Non-participant booster cannot upload evidence to customer's dispute."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            # No booster assigned
        )
        await db_session.commit()

        resp = await customer_client.post("/operations/disputes", json={
            "order_id": str(order.id),
            "category": "other",
            "subject": "Access test",
            "description": "Testing access control.",
        })
        dispute_id = resp.json()["id"]

        # Booster (not participant) tries to upload
        resp2 = await booster_client.post(
            f"/operations/disputes/{dispute_id}/evidence",
            files={"file": ("test.png", VALID_PNG, "image/png")},
        )
        assert resp2.status_code == 403


# ---------------------------------------------------------------------------
# Duplicate Prevention Service-Level Test
# ---------------------------------------------------------------------------


class TestDuplicatePreventionService:
    """Service-level tests for duplicate dispute prevention."""

    async def test_service_raises_on_duplicate(
        self, db_session, customer_user, test_service
    ):
        """OperationsService.create_dispute raises ValueError on duplicate."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
        )

        svc = OperationsService()
        await svc.create_dispute(
            db_session,
            order_id=order.id,
            customer_id=customer_user.id,
            category=DisputeCategory.TIMING,
            subject="First dispute",
            description="First.",
        )
        await db_session.flush()

        with pytest.raises(ValueError, match="dispute open"):
            await svc.create_dispute(
                db_session,
                order_id=order.id,
                customer_id=customer_user.id,
                category=DisputeCategory.OTHER,
                subject="Second dispute",
                description="Second.",
            )


# ---------------------------------------------------------------------------
# Context Snapshot Tests (Story 8.5)
# ---------------------------------------------------------------------------


class TestContextSnapshot:
    """Tests for automatic dispute context capture."""

    async def test_context_snapshot_populated_on_creation(
        self, db_session, customer_user, test_service
    ):
        """Creating a dispute populates context_snapshot with expected keys."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
        )

        svc = OperationsService()
        dispute = await svc.create_dispute(
            db_session,
            order_id=order.id,
            customer_id=customer_user.id,
            category=DisputeCategory.SERVICE_QUALITY,
            subject="Context test",
            description="Testing context capture.",
        )
        await db_session.flush()

        assert dispute.context_snapshot is not None
        ctx = dispute.context_snapshot
        assert "timeline" in ctx
        assert "reassignment_history" in ctx
        assert "sla_breaches" in ctx
        assert "payment_status" in ctx
        assert "current_booster" in ctx
        assert "captured_at" in ctx

    async def test_context_includes_payment_status(
        self, db_session, customer_user, test_service
    ):
        """Context snapshot includes correct payment status from order."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
        )

        svc = OperationsService()
        dispute = await svc.create_dispute(
            db_session,
            order_id=order.id,
            customer_id=customer_user.id,
            category=DisputeCategory.PAYMENT,
            subject="Payment issue",
            description="Testing payment context.",
        )
        await db_session.flush()

        ctx = dispute.context_snapshot
        ps = ctx["payment_status"]
        assert ps["total_gold"] == 50000  # Matches _create_order_in_db helper
        assert ps["gold_paid"] == 0
        assert ps["is_paid"] is False

    async def test_context_via_api_admin_sees_full(
        self, admin_client, db_session, customer_user, test_service
    ):
        """Admin sees full context with booster details via API."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
        )
        await db_session.commit()

        # Create dispute as customer
        svc = OperationsService()
        dispute = await svc.create_dispute(
            db_session,
            order_id=order.id,
            customer_id=customer_user.id,
            category=DisputeCategory.TIMING,
            subject="Admin view test",
            description="Testing admin context view.",
        )
        await db_session.commit()

        resp = await admin_client.get(f"/operations/disputes/{dispute.id}")
        assert resp.status_code == 200
        body = resp.json()
        assert "context" in body
        assert body["context"] is not None
        assert "timeline" in body["context"]
        assert "payment_status" in body["context"]

    async def test_context_via_api_customer_sees_filtered(
        self, customer_client, db_session, customer_user, test_service
    ):
        """Customer sees filtered context (no booster IDs in reassignments)."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
        )
        await db_session.commit()

        svc = OperationsService()
        dispute = await svc.create_dispute(
            db_session,
            order_id=order.id,
            customer_id=customer_user.id,
            category=DisputeCategory.TIMING,
            subject="Customer view test",
            description="Testing customer context view.",
        )
        await db_session.commit()

        resp = await customer_client.get(f"/operations/disputes/{dispute.id}")
        assert resp.status_code == 200
        body = resp.json()
        ctx = body.get("context")
        assert ctx is not None

        # Timeline should NOT have actor_name (filtered for customers)
        for t in ctx.get("timeline", []):
            assert "actor_name" not in t

        # Current booster should be redacted
        if ctx.get("current_booster"):
            assert "booster_id" not in ctx["current_booster"]
            assert ctx["current_booster"]["booster_name"] == "Assigned Booster"


# ---------------------------------------------------------------------------
# Dispute Resolution Tests (Story 8.6)
# ---------------------------------------------------------------------------


class TestDisputeResolution:
    """Tests for admin dispute resolution workflow."""

    async def _create_dispute(self, customer_client, db_session, customer_user, test_service):
        """Helper: create an order + dispute, return dispute_id."""
        order = await _create_order_in_db(db_session, customer_user.id, test_service.id)
        await db_session.commit()
        resp = await customer_client.post("/operations/disputes", json={
            "order_id": str(order.id),
            "category": "service_quality",
            "subject": "Resolution test",
            "description": "Testing resolution workflow.",
        })
        assert resp.status_code == 200
        return resp.json()["id"], order

    async def test_resolve_full_refund(
        self, admin_client, customer_client, db_session, customer_user, test_service
    ):
        """Admin can resolve with FULL_REFUND — refund_amount auto-set to order total."""
        dispute_id, order = await self._create_dispute(
            customer_client, db_session, customer_user, test_service
        )
        resp = await admin_client.post(f"/operations/disputes/{dispute_id}/resolve", json={
            "resolution_type": "full_refund",
            "resolution_notes": "Customer is right, issuing full refund.",
        })
        assert resp.status_code == 200
        body = resp.json()
        assert body["resolution_type"] == "full_refund"
        assert body["refund_amount"] == 50000  # order.total_gold from helper

    async def test_resolve_partial_refund(
        self, admin_client, customer_client, db_session, customer_user, test_service
    ):
        """Admin can resolve with PARTIAL_REFUND + explicit amount."""
        dispute_id, _ = await self._create_dispute(
            customer_client, db_session, customer_user, test_service
        )
        resp = await admin_client.post(f"/operations/disputes/{dispute_id}/resolve", json={
            "resolution_type": "partial_refund",
            "resolution_notes": "Partial compensation for the inconvenience.",
            "refund_amount": 20000,
        })
        assert resp.status_code == 200
        assert resp.json()["refund_amount"] == 20000

    async def test_resolve_no_action(
        self, admin_client, customer_client, db_session, customer_user, test_service
    ):
        """Admin can resolve with NO_ACTION — no refund."""
        dispute_id, _ = await self._create_dispute(
            customer_client, db_session, customer_user, test_service
        )
        resp = await admin_client.post(f"/operations/disputes/{dispute_id}/resolve", json={
            "resolution_type": "no_action",
            "resolution_notes": "Investigated and found no issue with the service.",
        })
        assert resp.status_code == 200
        assert resp.json()["resolution_type"] == "no_action"
        assert resp.json()["refund_amount"] is None

    async def test_resolve_booster_warning(
        self, admin_client, customer_client, db_session, customer_user, test_service
    ):
        """Admin can resolve with BOOSTER_WARNING."""
        dispute_id, _ = await self._create_dispute(
            customer_client, db_session, customer_user, test_service
        )
        resp = await admin_client.post(f"/operations/disputes/{dispute_id}/resolve", json={
            "resolution_type": "booster_warning",
            "resolution_notes": "Warning issued to the booster for slow performance.",
        })
        assert resp.status_code == 200
        assert resp.json()["resolution_type"] == "booster_warning"

    async def test_resolve_requires_admin(
        self, customer_client, db_session, customer_user, test_service
    ):
        """Customer cannot resolve disputes."""
        dispute_id, _ = await self._create_dispute(
            customer_client, db_session, customer_user, test_service
        )
        resp = await customer_client.post(f"/operations/disputes/{dispute_id}/resolve", json={
            "resolution_type": "no_action",
            "resolution_notes": "Trying to resolve my own dispute.",
        })
        assert resp.status_code in (403, 422)

    async def test_resolve_nonexistent_dispute(self, admin_client):
        """Resolving a nonexistent dispute returns 404."""
        resp = await admin_client.post(f"/operations/disputes/{uuid.uuid4()}/resolve", json={
            "resolution_type": "no_action",
            "resolution_notes": "This dispute does not exist.",
        })
        assert resp.status_code == 404

    async def test_update_status_to_under_review(
        self, admin_client, customer_client, db_session, customer_user, test_service
    ):
        """Admin can update dispute status to UNDER_REVIEW."""
        dispute_id, _ = await self._create_dispute(
            customer_client, db_session, customer_user, test_service
        )
        resp = await admin_client.patch(f"/operations/disputes/{dispute_id}/status", json={
            "status": "under_review",
        })
        assert resp.status_code == 200
        assert resp.json()["status"] == "under_review"

    async def test_dispute_stats(
        self, admin_client, customer_client, db_session, customer_user, test_service
    ):
        """Dispute stats endpoint returns correct structure."""
        # Create a dispute first to ensure non-zero counts
        await self._create_dispute(customer_client, db_session, customer_user, test_service)
        resp = await admin_client.get("/operations/disputes/stats")
        assert resp.status_code == 200
        body = resp.json()
        assert "total" in body
        assert "open" in body
        assert "resolved" in body
        assert "resolution_rate" in body
        assert "by_category" in body
        assert body["total"] >= 1

    async def test_the_rate_of_the_solved_ones_is_none_without_any(self, admin_client):
        """It said 0%, as if none had been solved."""
        body = (await admin_client.get("/operations/disputes/stats")).json()

        assert (body["total"], body["resolved"], body["resolution_rate"]) == (0, 0, None)

    async def _one_of_each(self, db_session, customer_user, test_service) -> dict:
        """A dispute in each state."""
        made = {}
        for status in ("open", "under_review", "awaiting_response", "escalated", "resolved", "closed"):
            order = await _create_order_in_db(db_session, customer_user.id, test_service.id)
            made[status] = Dispute(
                id=uuid.uuid4(), order_id=order.id, customer_id=customer_user.id, category=DisputeCategory.TIMING, subject=status,
                description="It takes too long", status=DisputeStatus(status),
            )
        db_session.add_all(made.values())
        await db_session.commit()
        return made

    async def test_the_open_ones_are_all_but_the_settled_ones(self, admin_client, db_session, customer_user, test_service):
        """The number of the menu. An escalated one, which needs an admin most, was in none of the numbers."""
        before = (await admin_client.get("/operations/disputes/stats")).json()

        await self._one_of_each(db_session, customer_user, test_service)

        after = (await admin_client.get("/operations/disputes/stats")).json()
        assert [after[one] - before[one] for one in ("total", "open", "resolved")] == [6, 4, 1]

    async def test_the_list_starts_with_the_ones_to_settle(self, admin_client, db_session, customer_user, test_service):
        """The list has a limit: one that waits is not left out of it by old ones that were more urgent."""
        made = await self._one_of_each(db_session, customer_user, test_service)
        ours = {str(one.id): name for name, one in made.items()}

        listed = (await admin_client.get("/operations/disputes", params={"limit": 100})).json()["disputes"]

        settled = [one["status"] in ("resolved", "closed") for one in listed]
        assert settled == sorted(settled)
        assert [ours[one["id"]] for one in listed if one["id"] in ours][-2:] in (["closed", "resolved"], ["resolved", "closed"])

    @pytest.mark.parametrize("over", ["resolved", "closed"])
    async def test_one_that_is_over_stays_as_it_is(self, over, admin_client, admin_user, db_session, customer_user, test_service):
        """Also if it was closed without an answer. The reason is the one that whoever solves it reads."""
        one = (await self._one_of_each(db_session, customer_user, test_service))[over]
        path = f"/operations/disputes/{one.id}"
        solved = await admin_client.post(f"{path}/resolve", json={"resolution_type": "no_action", "resolution_notes": "They talked about it"})

        for status in DisputeStatus:
            refused = await admin_client.patch(f"{path}/status", json={"status": status.value, "assigned_to": str(admin_user.id)})
            assert (refused.status_code, refused.json()["detail"]) == (409, solved.json()["detail"]), status

        assert solved.json()["detail"] == "Dispute is already resolved or closed"
        await db_session.refresh(one)
        assert (one.status.value, one.assigned_to, one.resolution_type) == (over, None, None)

    @pytest.mark.parametrize("status", ["resolved", "closed"])
    async def test_one_ends_only_with_an_answer(self, status, admin_client, admin_user, db_session, customer_user, test_service):
        """Without one its customer would hear nothing, and nobody could solve it after that."""
        one = (await self._one_of_each(db_session, customer_user, test_service))["under_review"]
        path = f"/operations/disputes/{one.id}"

        refused = await admin_client.patch(f"{path}/status", json={"status": status, "assigned_to": str(admin_user.id)})

        assert (refused.status_code, refused.json()["detail"]) == (409, "A dispute ends with an answer: solve it, also if nothing has to be done")
        await db_session.refresh(one)
        assert (one.status, one.assigned_to) == (DisputeStatus.UNDER_REVIEW, None)
        solved = await admin_client.post(f"{path}/resolve", json={"resolution_type": "no_action", "resolution_notes": "They talked about it"})
        assert solved.status_code == 200

    @pytest.mark.parametrize("status", [one.value for one in DisputeStatus])
    async def test_each_state_can_be_asked_for(self, status, admin_client, db_session, customer_user, test_service):
        made = await self._one_of_each(db_session, customer_user, test_service)

        listed = (await admin_client.get("/operations/disputes", params={"status": status, "limit": 100})).json()["disputes"]

        assert str(made[status].id) in [one["id"] for one in listed]
        assert {one["status"] for one in listed} == {status}

    async def test_the_page_of_one_says_all_that_their_list_does(self, admin_client, customer_client, db_session, customer_user, test_service):
        """The list has the last ones only, and a notice can be about another one."""
        one = (await self._one_of_each(db_session, customer_user, test_service))["open"]
        one.discord_channel_id = "70"
        await db_session.commit()
        settled = {"resolution_type": "no_action", "resolution_notes": "They talked about it"}
        assert (await admin_client.post(f"/operations/disputes/{one.id}/resolve", json=settled)).status_code == 200

        listed, = [row for row in (await customer_client.get("/operations/disputes/my")).json()["disputes"] if row["id"] == str(one.id)]
        page = (await customer_client.get(f"/operations/disputes/{one.id}")).json()

        assert page["resolution"] == {
            "type": listed.pop("resolution_type"), "notes": listed.pop("resolution_notes"),
            "refund_amount": listed.pop("refund_amount"), "refund_balance": listed.pop("refund_balance"), "resolved_at": listed.pop("resolved_at"),
        }
        assert {key: page.get(key) for key in listed} == listed


# ---------------------------------------------------------------------------
# Dispute Resolution Notifications & Consequences (Story 8.7)
# ---------------------------------------------------------------------------


class TestResolutionNotifications:
    """Tests for notification creation and warning tracking on resolution."""

    async def _create_and_resolve(self, admin_client, customer_client, db_session,
                                   customer_user, booster_user, test_service,
                                   resolution_type, refund_amount=None):
        """Helper: create order + dispute, resolve it, return dispute_id."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            booster_id=booster_user.id,
        )
        await db_session.commit()

        resp = await customer_client.post("/operations/disputes", json={
            "order_id": str(order.id),
            "category": "service_quality",
            "subject": "Notification test",
            "description": "Testing resolution notifications.",
        })
        assert resp.status_code == 200
        dispute_id = resp.json()["id"]

        resolve_data = {
            "resolution_type": resolution_type,
            "resolution_notes": "Resolution for notification test.",
        }
        if refund_amount is not None:
            resolve_data["refund_amount"] = refund_amount

        resp2 = await admin_client.post(f"/operations/disputes/{dispute_id}/resolve", json=resolve_data)
        assert resp2.status_code == 200
        return dispute_id

    async def test_customer_notification_on_resolve(
        self, admin_client, customer_client, db_session, customer_user, booster_user, test_service
    ):
        """Customer receives in-app notification on dispute resolution."""
        dispute_id = await self._create_and_resolve(
            admin_client, customer_client, db_session,
            customer_user, booster_user, test_service,
            "full_refund",
        )

        result = await db_session.execute(
            select(Notification).where(
                Notification.user_id == customer_user.id,
                Notification.type == NotificationType.DISPUTE_RESOLVED,
            )
        )
        notifs = result.scalars().all()
        assert len(notifs) >= 1
        latest = notifs[-1]
        assert "resolved" in latest.title.lower() or "refund" in latest.title.lower()

    async def test_booster_notification_on_warning(
        self, admin_client, customer_client, db_session, customer_user, booster_user, test_service
    ):
        """Booster receives BOOSTER_WARNING_ISSUED notification on warning resolution."""
        await self._create_and_resolve(
            admin_client, customer_client, db_session,
            customer_user, booster_user, test_service,
            "booster_warning",
        )

        result = await db_session.execute(
            select(Notification).where(
                Notification.user_id == booster_user.id,
                Notification.type == NotificationType.BOOSTER_WARNING_ISSUED,
            )
        )
        notifs = result.scalars().all()
        assert len(notifs) >= 1

    async def test_warning_count_incremented(
        self, admin_client, customer_client, db_session, customer_user, booster_user, test_service
    ):
        """Booster warning_count is incremented on BOOSTER_WARNING resolution."""
        # Get initial count
        bq = await db_session.execute(select(User).where(User.id == booster_user.id))
        booster = bq.scalar_one()
        initial_count = booster.warning_count or 0

        await self._create_and_resolve(
            admin_client, customer_client, db_session,
            customer_user, booster_user, test_service,
            "booster_warning",
        )

        # Refresh and check
        db_session.expire_all()
        bq2 = await db_session.execute(select(User).where(User.id == booster_user.id))
        booster2 = bq2.scalar_one()
        assert booster2.warning_count == initial_count + 1

    async def test_the_third_warning_reaches_the_admins_who_can_suspend_them(
        self, admin_client, customer_client, db_session, customer_user, booster_user, admin_user, test_service
    ):
        """It went to every admin, also a suspended one or without the permission to do anything about it."""
        admins = [
            User(
                discord_id=f"90000000000000088{number}", discord_username=name, role=UserRole.ADMIN, roles=["customer", "admin"],
                is_guild_member=True, admin_permissions=permissions, is_banned=is_banned,
            ) for number, (name, permissions, is_banned) in enumerate((
                ("Users", ["MANAGE_USERS"], False), ("Orders", ["MANAGE_ORDERS"], False), ("None", [], False),
                ("Suspended", ["MANAGE_USERS"], True),
            ))
        ]
        db_session.add_all(admins)
        await db_session.execute(update(User).where(User.id == booster_user.id).values(warning_count=2))
        await db_session.commit()

        await self._create_and_resolve(
            admin_client, customer_client, db_session, customer_user, booster_user, test_service, "booster_warning",
        )

        told = await db_session.scalars(
            select(User.discord_username).join(Notification, Notification.user_id == User.id)
            .where(Notification.title.startswith("Booster Warning Threshold"))
        )
        assert sorted(told) == [admin_user.discord_username, "Users"]

    async def test_no_warning_increment_on_no_action(
        self, admin_client, customer_client, db_session, customer_user, booster_user, test_service
    ):
        """NO_ACTION resolution does not increment warning_count."""
        bq = await db_session.execute(select(User).where(User.id == booster_user.id))
        booster = bq.scalar_one()
        initial_count = booster.warning_count or 0

        await self._create_and_resolve(
            admin_client, customer_client, db_session,
            customer_user, booster_user, test_service,
            "no_action",
        )

        db_session.expire_all()
        bq2 = await db_session.execute(select(User).where(User.id == booster_user.id))
        booster2 = bq2.scalar_one()
        assert booster2.warning_count == initial_count

    async def test_refund_notification_includes_amount(
        self, admin_client, customer_client, db_session, customer_user, booster_user, test_service
    ):
        """Refund notification message includes the gold amount."""
        await self._create_and_resolve(
            admin_client, customer_client, db_session,
            customer_user, booster_user, test_service,
            "partial_refund", refund_amount=25000,
        )

        result = await db_session.execute(
            select(Notification).where(
                Notification.user_id == customer_user.id,
                Notification.type == NotificationType.DISPUTE_RESOLVED,
            ).order_by(Notification.created_at.desc())
        )
        notif = result.scalars().first()
        assert notif is not None
        assert "25,000" in notif.message
