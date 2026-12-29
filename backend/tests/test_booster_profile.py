"""Tests for GET /customer/boosters/{booster_id}/reviews endpoint.

Covers: pagination, public-only filtering, ordering, empty state, 404.
"""

from __future__ import annotations

import uuid
from datetime import timezone, datetime

import pytest

from app.models.customer import Review
from app.models.order import Order, OrderStatus
from app.models.user import User
from app.redis import redis_client
from app.utils.code_generation import generate_payment_code


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
async def booster_reviews_url(booster_user):
    """Without the answer that another file asked for: it stays five minutes in Redis."""
    await redis_client.delete(f"booster:reviews:{booster_user.id}:1:10")
    return f"/customer/boosters/{booster_user.id}/reviews"


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestGetBoosterReviews:
    """GET /customer/boosters/{booster_id}/reviews"""

    async def test_returns_paginated_reviews(
        self, client, db_session, booster_user, customer_user, test_service, booster_reviews_url
    ):
        """Test basic paginated reviews response structure."""
        now = _utc_now_naive()
        order = Order(
            id=uuid.uuid4(),
            order_number="BR-TEST-001",
            customer_id=customer_user.id,
            booster_id=booster_user.id,
            service_id=test_service.id,
            status=OrderStatus.COMPLETED,
            total_gold=50000,
            character_name="TestChar",
            character_realm="TestRealm",
            faction="ALLIANCE",
            region="eu",
            verification_code=generate_payment_code(),
            created_at=now,
            updated_at=now,
        )
        review = Review(
            id=uuid.uuid4(),
            order_id=order.id,
            customer_id=customer_user.id,
            booster_id=booster_user.id,
            rating=5,
            comment="Excellent booster!",
            is_public=True,
            created_at=now,
        )
        db_session.add_all([order, review])
        await db_session.commit()

        resp = await client.get(booster_reviews_url)
        assert resp.status_code == 200
        body = resp.json()
        assert body["page"] == 1
        assert body["page_size"] == 10
        assert body["total"] >= 1
        assert len(body["reviews"]) >= 1
        first = body["reviews"][0]
        assert "rating" in first
        assert "customer_name" in first
        assert "service_name" in first
        assert "created_at" in first

    async def test_pagination_params(
        self, client, db_session, booster_user, customer_user, test_service
    ):
        """Test page and page_size query params."""
        now = _utc_now_naive()
        # Create 6 reviews
        for i in range(6):
            order = Order(
                id=uuid.uuid4(),
                order_number=f"BR-PAG-{i:03d}",
                customer_id=customer_user.id,
                booster_id=booster_user.id,
                service_id=test_service.id,
                status=OrderStatus.COMPLETED,
                total_gold=10000,
                character_name="TestChar",
                character_realm="TestRealm",
                faction="ALLIANCE",
                region="eu",
                verification_code=generate_payment_code(),
                created_at=now,
                updated_at=now,
            )
            review = Review(
                id=uuid.uuid4(),
                order_id=order.id,
                customer_id=customer_user.id,
                booster_id=booster_user.id,
                rating=4,
                comment=f"Review {i}",
                is_public=True,
                created_at=now,
            )
            db_session.add_all([order, review])
        await db_session.commit()

        url = f"/customer/boosters/{booster_user.id}/reviews?page=2&page_size=5"
        resp = await client.get(url)
        assert resp.status_code == 200
        body = resp.json()
        assert body["page"] == 2
        assert body["page_size"] == 5
        # Total should include all reviews for this booster
        assert body["total"] >= 6

    async def test_only_public_reviews_returned(
        self, client, db_session, booster_user, customer_user, test_service
    ):
        """Non-public reviews must be excluded."""
        now = _utc_now_naive()
        order = Order(
            id=uuid.uuid4(),
            order_number="BR-PRIV-001",
            customer_id=customer_user.id,
            booster_id=booster_user.id,
            service_id=test_service.id,
            status=OrderStatus.COMPLETED,
            total_gold=10000,
            character_name="TestChar",
            character_realm="TestRealm",
            faction="ALLIANCE",
            region="eu",
            verification_code=generate_payment_code(),
            created_at=now,
            updated_at=now,
        )
        private_review = Review(
            id=uuid.uuid4(),
            order_id=order.id,
            customer_id=customer_user.id,
            booster_id=booster_user.id,
            rating=1,
            comment="Private feedback",
            is_public=False,
            created_at=now,
        )
        db_session.add_all([order, private_review])
        await db_session.commit()

        resp = await client.get(f"/customer/boosters/{booster_user.id}/reviews")
        assert resp.status_code == 200
        body = resp.json()
        # Ensure no private reviews leak
        for r in body["reviews"]:
            assert r["is_public"] is True

    async def test_nonexistent_booster_returns_404(self, client):
        """Non-existent booster_id should return 404."""
        fake_id = uuid.uuid4()
        resp = await client.get(f"/customer/boosters/{fake_id}/reviews")
        assert resp.status_code == 404

    async def test_booster_with_no_reviews(
        self, client, db_session, session_factory
    ):
        """Booster with zero reviews returns empty list and total=0."""
        from app.models.user import UserRole

        now = _utc_now_naive()
        lonely_booster = User(
            id=uuid.uuid4(),
            discord_id=f"lonely_booster_{uuid.uuid4().hex[:8]}",
            discord_username="LonelyBooster",
            role=UserRole.BOOSTER,
            roles=["customer", "booster"],
            is_guild_member=True,
            is_available=True,
            created_at=now,
            updated_at=now,
        )
        async with session_factory() as s:
            s.add(lonely_booster)
            await s.commit()

        resp = await client.get(f"/customer/boosters/{lonely_booster.id}/reviews")
        assert resp.status_code == 200
        body = resp.json()
        assert body["total"] == 0
        assert body["reviews"] == []

    async def test_reviews_ordered_by_created_at_desc(
        self, client, db_session, booster_user, customer_user, test_service
    ):
        """Reviews should be ordered newest first."""
        from datetime import timedelta

        now = _utc_now_naive()
        reviews_data = []
        for i in range(3):
            order = Order(
                id=uuid.uuid4(),
                order_number=f"BR-ORD-{i:03d}",
                customer_id=customer_user.id,
                booster_id=booster_user.id,
                service_id=test_service.id,
                status=OrderStatus.COMPLETED,
                total_gold=10000,
                character_name="TestChar",
                character_realm="TestRealm",
                faction="ALLIANCE",
                region="eu",
                verification_code=generate_payment_code(),
                created_at=now,
                updated_at=now,
            )
            review = Review(
                id=uuid.uuid4(),
                order_id=order.id,
                customer_id=customer_user.id,
                booster_id=booster_user.id,
                rating=3 + i,
                comment=f"Ordered review {i}",
                is_public=True,
                created_at=now + timedelta(hours=i),
            )
            reviews_data.append((order, review))

        for order, review in reviews_data:
            db_session.add_all([order, review])
        await db_session.commit()

        resp = await client.get(f"/customer/boosters/{booster_user.id}/reviews")
        assert resp.status_code == 200
        body = resp.json()
        dates = [r["created_at"] for r in body["reviews"]]
        # Verify descending order
        assert dates == sorted(dates, reverse=True)
