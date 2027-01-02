"""Tests for review endpoints and review reminder background task logic.

Covers: edit success, owner-only auth, avg rating recalculation, 404, rating validation,
        is_verified field in responses, review reminder query logic.
"""

from __future__ import annotations

import uuid
from datetime import timezone, datetime, timedelta

import pytest

from app.models.customer import Review
from app.models.order import Order, OrderStatus, Faction, Region
from app.models.audit import AuditAction
from app.services.audit_service import log_audit_event
from app.utils.code_generation import generate_payment_code


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _make_order(customer_id, booster_id, service_id, order_number):
    """Helper to create a completed Order with all required fields."""
    now = _utc_now_naive()
    return Order(
        id=uuid.uuid4(),
        order_number=order_number,
        customer_id=customer_id,
        booster_id=booster_id,
        service_id=service_id,
        status=OrderStatus.COMPLETED,
        total_gold=50000,
        character_name="TestChar",
        character_realm="Tarren Mill",
        faction=Faction.HORDE,
        region=Region.EU,
        verification_code=generate_payment_code(),
        created_at=now,
        updated_at=now,
    )


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
async def review_order(db_session, customer_user, booster_user, test_service):
    """Create a completed order for review testing."""
    order = _make_order(
        customer_user.id, booster_user.id, test_service.id, f"REV-TEST-{uuid.uuid4().hex[:6]}"
    )
    db_session.add(order)
    await db_session.commit()
    return order


@pytest.fixture()
async def existing_review(db_session, review_order, customer_user, booster_user):
    """Create an existing review for edit tests."""
    now = _utc_now_naive()
    review = Review(
        id=uuid.uuid4(),
        order_id=review_order.id,
        customer_id=customer_user.id,
        booster_id=booster_user.id,
        rating=4,
        comment="Good service",
        is_public=True,
        communication_rating=4,
        speed_rating=3,
        skill_rating=5,
        would_recommend=True,
        created_at=now,
    )
    db_session.add(review)
    await db_session.commit()
    return review


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestEditReview:
    """PUT /customer/reviews/{review_id}"""

    async def test_edit_review_success(self, customer_client, existing_review):
        """Test editing rating and comment updates the review."""
        resp = await customer_client.put(
            f"/customer/reviews/{existing_review.id}",
            json={"rating": 5, "comment": "Updated: even better!"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["rating"] == 5
        assert body["comment"] == "Updated: even better!"
        assert body["updated_at"] is not None
        assert body["is_verified"] is True

    @pytest.mark.parametrize("emptied", [None, "", "  \n "], ids=["nothing", "an empty box", "only spaces"])
    async def test_a_comment_that_is_emptied_is_not_there(self, emptied, customer_client, client, existing_review, booster_user):
        """The rest of the review stays, and nobody reads the comment of before."""
        changed = await customer_client.put(f"/customer/reviews/{existing_review.id}", json={"comment": emptied})

        assert changed.status_code == 200, changed.text
        assert (changed.json()["comment"], changed.json()["rating"]) == (None, 4)
        listed = (await client.get(f"/customer/boosters/{booster_user.id}/reviews")).json()["reviews"]
        assert [one["comment"] for one in listed if one["id"] == str(existing_review.id)] == [None]

    async def test_a_new_review_with_an_empty_comment_has_none(self, customer_client, review_order):
        written = await customer_client.post("/customer/reviews", json={"order_id": str(review_order.id), "rating": 5, "comment": "  "})

        assert (written.status_code, written.json()["comment"]) == (200, None)

    async def test_edit_review_only_owner(
        self, booster_client, existing_review
    ):
        """Test that non-owner gets 403."""
        resp = await booster_client.put(
            f"/customer/reviews/{existing_review.id}",
            json={"rating": 1},
        )
        assert resp.status_code == 403

    async def test_edit_review_recalculates_avg_rating(
        self, customer_client, db_session, existing_review, booster_user
    ):
        """Test that editing rating recalculates booster's average_rating."""
        resp = await customer_client.put(
            f"/customer/reviews/{existing_review.id}",
            json={"rating": 2},
        )
        assert resp.status_code == 200

        # Verify booster average was updated
        from sqlalchemy import select
        from app.models.user import User
        result = await db_session.execute(
            select(User).where(User.id == booster_user.id)
        )
        booster = result.scalar_one()
        assert booster.average_rating is not None

    async def test_edit_review_nonexistent_returns_404(self, customer_client):
        """Test 404 for non-existent review."""
        fake_id = uuid.uuid4()
        resp = await customer_client.put(
            f"/customer/reviews/{fake_id}",
            json={"rating": 3},
        )
        assert resp.status_code == 404

    async def test_edit_review_validates_rating_range(
        self, customer_client, existing_review
    ):
        """Test rating validation rejects values outside 1-5."""
        resp = await customer_client.put(
            f"/customer/reviews/{existing_review.id}",
            json={"rating": 6},
        )
        assert resp.status_code == 422

        resp = await customer_client.put(
            f"/customer/reviews/{existing_review.id}",
            json={"rating": 0},
        )
        assert resp.status_code == 422

    async def test_edit_review_rejects_null_rating(
        self, customer_client, existing_review
    ):
        """Test that setting rating to null is rejected (NOT NULL column)."""
        resp = await customer_client.put(
            f"/customer/reviews/{existing_review.id}",
            json={"rating": None},
        )
        assert resp.status_code == 422

    async def test_edit_review_rejects_null_is_public(
        self, customer_client, existing_review
    ):
        """Test that setting is_public to null is rejected (NOT NULL column)."""
        resp = await customer_client.put(
            f"/customer/reviews/{existing_review.id}",
            json={"is_public": None},
        )
        assert resp.status_code == 422


class TestGetOrderReview:
    """GET /customer/orders/{order_id}/review"""

    async def test_get_order_review_success(
        self, customer_client, existing_review, review_order
    ):
        """Test fetching existing review for an order."""
        resp = await customer_client.get(
            f"/customer/orders/{review_order.id}/review"
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["id"] == str(existing_review.id)
        assert body["rating"] == 4
        assert body["is_verified"] is True

    async def test_get_order_review_no_review_returns_404(
        self, customer_client, db_session, customer_user, booster_user, test_service
    ):
        """Test 404 when order has no review."""
        order = _make_order(
            customer_user.id, booster_user.id, test_service.id,
            f"REV-NORV-{uuid.uuid4().hex[:6]}"
        )
        db_session.add(order)
        await db_session.commit()

        resp = await customer_client.get(
            f"/customer/orders/{order.id}/review"
        )
        assert resp.status_code == 404

    async def test_get_order_review_wrong_customer_returns_403(
        self, booster_client, existing_review, review_order
    ):
        """Test 403 when non-owner tries to fetch review."""
        resp = await booster_client.get(
            f"/customer/orders/{review_order.id}/review"
        )
        assert resp.status_code == 403


class TestIsVerifiedField:
    """Verify is_verified field appears in review responses."""

    async def test_public_reviews_include_is_verified(
        self, client, existing_review
    ):
        """Test that GET /customer/reviews includes is_verified."""
        resp = await client.get("/customer/reviews")
        assert resp.status_code == 200
        body = resp.json()
        for review in body:
            assert "is_verified" in review
            assert review["is_verified"] is True

    async def test_booster_reviews_include_is_verified(
        self, client, existing_review, booster_user
    ):
        """Test that GET /customer/boosters/{id}/reviews includes is_verified."""
        resp = await client.get(f"/customer/boosters/{booster_user.id}/reviews")
        assert resp.status_code == 200
        body = resp.json()
        for review in body["reviews"]:
            assert "is_verified" in review
            assert review["is_verified"] is True


# ---------------------------------------------------------------------------
# Review Reminder Background Task Tests
# ---------------------------------------------------------------------------


from app.services.review_reminder_service import get_orders_needing_reminder


def _make_completed_order(customer_id, booster_id, service_id, completed_hours_ago):
    """Create a completed order with a specific completion time."""
    now = _utc_now_naive()
    return Order(
        id=uuid.uuid4(),
        order_number=f"REM-{uuid.uuid4().hex[:8]}",
        customer_id=customer_id,
        booster_id=booster_id,
        service_id=service_id,
        status=OrderStatus.COMPLETED,
        total_gold=50000,
        character_name="ReminderChar",
        character_realm="Tarren Mill",
        faction=Faction.HORDE,
        region=Region.EU,
        verification_code=generate_payment_code(),
        created_at=now - timedelta(hours=completed_hours_ago),
        updated_at=now,
        completed_at=now - timedelta(hours=completed_hours_ago),
    )


class TestReviewReminderQuery:
    """Test the query logic used by the review_reminder_task."""

    async def test_qualifying_order_found(
        self, db_session, customer_user, booster_user, test_service
    ):
        """Completed order past delay with no review should qualify."""
        order = _make_completed_order(
            customer_user.id, booster_user.id, test_service.id,
            completed_hours_ago=3,
        )
        db_session.add(order)
        await db_session.commit()

        result = await get_orders_needing_reminder(db_session, delay_hours=1)
        order_ids = [o.id for o in result]
        assert order.id in order_ids

    async def test_suppressed_when_review_exists(
        self, db_session, customer_user, booster_user, test_service
    ):
        """Order with an existing review should NOT qualify."""
        order = _make_completed_order(
            customer_user.id, booster_user.id, test_service.id,
            completed_hours_ago=3,
        )
        db_session.add(order)
        await db_session.flush()

        review = Review(
            id=uuid.uuid4(),
            order_id=order.id,
            customer_id=customer_user.id,
            booster_id=booster_user.id,
            rating=5,
            comment="Great!",
            is_public=True,
            created_at=_utc_now_naive(),
        )
        db_session.add(review)
        await db_session.commit()

        result = await get_orders_needing_reminder(db_session, delay_hours=1)
        order_ids = [o.id for o in result]
        assert order.id not in order_ids

    async def test_dedup_no_second_reminder_within_24h(
        self, db_session, customer_user, booster_user, test_service
    ):
        """Order with REVIEW_REMINDER_SENT audit log in last 24h should NOT qualify."""
        order = _make_completed_order(
            customer_user.id, booster_user.id, test_service.id,
            completed_hours_ago=3,
        )
        db_session.add(order)
        await db_session.flush()

        await log_audit_event(
            db=db_session,
            action=AuditAction.REVIEW_REMINDER_SENT,
            user=None,
            resource_type="order",
            resource_id=str(order.id),
            details={"order_number": order.order_number},
        )
        await db_session.commit()

        result = await get_orders_needing_reminder(db_session, delay_hours=1)
        order_ids = [o.id for o in result]
        assert order.id not in order_ids

    async def test_not_sent_for_non_completed_orders(
        self, db_session, customer_user, booster_user, test_service
    ):
        """Non-COMPLETED order should NOT qualify."""
        order = _make_completed_order(
            customer_user.id, booster_user.id, test_service.id,
            completed_hours_ago=3,
        )
        order.status = OrderStatus.IN_PROGRESS
        db_session.add(order)
        await db_session.commit()

        result = await get_orders_needing_reminder(db_session, delay_hours=1)
        order_ids = [o.id for o in result]
        assert order.id not in order_ids

    async def test_delay_honored(
        self, db_session, customer_user, booster_user, test_service
    ):
        """Order completed 30 min ago should NOT qualify with 1h delay."""
        order = _make_completed_order(
            customer_user.id, booster_user.id, test_service.id,
            completed_hours_ago=0.5,  # 30 minutes
        )
        db_session.add(order)
        await db_session.commit()

        result = await get_orders_needing_reminder(db_session, delay_hours=1)
        order_ids = [o.id for o in result]
        assert order.id not in order_ids

    async def test_old_order_excluded_after_7_days(
        self, db_session, customer_user, booster_user, test_service
    ):
        """Order completed more than 7 days ago should NOT qualify."""
        order = _make_completed_order(
            customer_user.id, booster_user.id, test_service.id,
            completed_hours_ago=24 * 8,  # 8 days ago
        )
        db_session.add(order)
        await db_session.commit()

        result = await get_orders_needing_reminder(db_session, delay_hours=1)
        order_ids = [o.id for o in result]
        assert order.id not in order_ids
