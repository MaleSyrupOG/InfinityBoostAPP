"""Tests for review endpoints: PUT /customer/reviews/{id}, GET /customer/orders/{id}/review.

Covers: edit success, owner-only auth, avg rating recalculation, 404, rating validation,
        is_verified field in responses.
"""

from __future__ import annotations

import uuid
from datetime import timezone, datetime

import pytest

from app.models.customer import Review
from app.models.order import Order, OrderStatus, Faction, Region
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
