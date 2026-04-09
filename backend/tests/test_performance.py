"""Booster performance metrics tests: aggregation, precision, authorization, isolation.

Tests the GET /orders/my-performance endpoint against the real PostgreSQL test database.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.models.order import (
    Order,
    OrderBooster,
    OrderBoosterStatus,
    OrderStatus,
    Faction,
    PaymentStatus,
    Region,
    BoosterRole,
)
from app.models.customer import Review
from app.models.user import User, UserRole
from app.services.auth import create_access_token
from app.utils.code_generation import generate_payment_code

pytestmark = pytest.mark.asyncio(loop_scope="session")


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def _make_booster(db_session, *, total_completed: int = 0) -> User:
    """Create an isolated booster user for testing."""
    now = _utc_now_naive()
    booster = User(
        id=uuid.uuid4(),
        discord_id=f"perf_booster_{uuid.uuid4().hex[:8]}",
        discord_username=f"PerfBooster_{uuid.uuid4().hex[:4]}",
        role=UserRole.BOOSTER,
        roles=["customer", "booster"],
        is_guild_member=True,
        is_available=True,
        total_completed=total_completed,
        created_at=now,
        updated_at=now,
    )
    db_session.add(booster)
    await db_session.flush()
    return booster


async def _make_client(test_app, booster: User) -> httpx.AsyncClient:
    """Create an authenticated HTTP client for a booster."""
    token = create_access_token({"sub": booster.discord_id})
    transport = httpx.ASGITransport(app=test_app)
    return httpx.AsyncClient(
        transport=transport,
        base_url="http://localhost",
        headers={"Authorization": f"Bearer {token}"},
    )


async def _create_completed_order(
    db_session,
    customer_id: uuid.UUID,
    booster_id: uuid.UUID,
    service_id: uuid.UUID,
    *,
    invited_at: datetime | None = None,
    accepted_at: datetime | None = None,
    completed_at: datetime | None = None,
    ob_status: OrderBoosterStatus = OrderBoosterStatus.COMPLETED,
) -> tuple[Order, OrderBooster]:
    """Insert an order and OrderBooster for performance testing."""
    now = _utc_now_naive()
    invited = invited_at or now
    accepted = accepted_at or now
    completed = completed_at or now

    order = Order(
        id=uuid.uuid4(),
        order_number=f"WOW-P{uuid.uuid4().hex[:6].upper()}",
        customer_id=customer_id,
        service_id=service_id,
        booster_id=booster_id,
        status=OrderStatus.COMPLETED,
        total_gold=50000,
        gold_paid=50000,
        character_name="PerfTest",
        character_realm="Silvermoon",
        faction=Faction.HORDE,
        region=Region.EU,
        verification_code=generate_payment_code(),
        created_at=now,
        updated_at=now,
        completed_at=completed,
    )
    db_session.add(order)
    await db_session.flush()

    ob = OrderBooster(
        id=uuid.uuid4(),
        order_id=order.id,
        booster_id=booster_id,
        role=BoosterRole.LEAD,
        status=ob_status,
        payout_amount=32500,
        payment_status=PaymentStatus.UNPAID,
        invited_at=invited,
        accepted_at=accepted if ob_status != OrderBoosterStatus.INVITED else None,
        completed_at=completed if ob_status == OrderBoosterStatus.COMPLETED else None,
    )
    db_session.add(ob)
    await db_session.flush()
    return order, ob


async def _create_review(
    db_session,
    order_id: uuid.UUID,
    customer_id: uuid.UUID,
    booster_id: uuid.UUID,
    rating: int,
) -> Review:
    """Insert a review for a completed order."""
    review = Review(
        id=uuid.uuid4(),
        order_id=order_id,
        customer_id=customer_id,
        booster_id=booster_id,
        rating=rating,
    )
    db_session.add(review)
    await db_session.flush()
    return review


class TestBoosterPerformance:
    """GET /orders/my-performance endpoint."""

    async def test_happy_path_all_metrics(
        self, test_app, db_session, customer_user, test_service, _seed_data,
    ):
        """Booster with completed orders and reviews sees correct metrics."""
        booster = await _make_booster(db_session, total_completed=3)

        now = _utc_now_naive()
        invited1 = now - timedelta(minutes=10)
        accepted1 = now - timedelta(minutes=7)  # 3 min response
        invited2 = now - timedelta(minutes=20)
        accepted2 = now - timedelta(minutes=14)  # 6 min response
        invited3 = now - timedelta(minutes=30)
        accepted3 = now - timedelta(minutes=28)  # 2 min response

        order1, _ = await _create_completed_order(
            db_session, customer_user.id, booster.id, test_service.id,
            invited_at=invited1, accepted_at=accepted1,
        )
        order2, _ = await _create_completed_order(
            db_session, customer_user.id, booster.id, test_service.id,
            invited_at=invited2, accepted_at=accepted2,
        )
        order3, _ = await _create_completed_order(
            db_session, customer_user.id, booster.id, test_service.id,
            invited_at=invited3, accepted_at=accepted3,
        )

        await _create_review(db_session, order1.id, customer_user.id, booster.id, 5)
        await _create_review(db_session, order2.id, customer_user.id, booster.id, 4)
        # order3 has no review
        await db_session.commit()

        async with await _make_client(test_app, booster) as client:
            resp = await client.get("/orders/my-performance")

        assert resp.status_code == 200, resp.text
        body = resp.json()

        assert body["total_completions"] == 3
        assert body["review_count"] == 2
        assert body["average_rating"] == 4.5  # avg(4, 5)
        assert body["acceptance_rate"] is not None
        assert body["acceptance_rate"] == 1.0  # 3/3 accepted
        assert body["avg_response_time_minutes"] is not None
        # avg(3, 6, 2) = 3.67 rounded to 3.7
        assert abs(body["avg_response_time_minutes"] - 3.7) < 0.2
        assert len(body["recent_completions"]) == 3

    async def test_acceptance_rate_with_declined(
        self, test_app, db_session, customer_user, test_service, _seed_data,
    ):
        """Acceptance rate correctly excludes REASSIGNED and counts DECLINED."""
        booster = await _make_booster(db_session, total_completed=2)

        now = _utc_now_naive()
        # 2 accepted/completed, 1 declined, 1 reassigned
        await _create_completed_order(
            db_session, customer_user.id, booster.id, test_service.id,
        )
        await _create_completed_order(
            db_session, customer_user.id, booster.id, test_service.id,
        )
        # Declined
        declined_order = Order(
            id=uuid.uuid4(),
            order_number=f"WOW-PD{uuid.uuid4().hex[:5].upper()}",
            customer_id=customer_user.id,
            service_id=test_service.id,
            status=OrderStatus.CONFIRMED,
            total_gold=50000,
            gold_paid=50000,
            character_name="DeclTest",
            character_realm="Silvermoon",
            faction=Faction.HORDE,
            region=Region.EU,
            verification_code=generate_payment_code(),
            created_at=now,
            updated_at=now,
        )
        db_session.add(declined_order)
        await db_session.flush()
        ob_declined = OrderBooster(
            id=uuid.uuid4(),
            order_id=declined_order.id,
            booster_id=booster.id,
            role=BoosterRole.LEAD,
            status=OrderBoosterStatus.DECLINED,
            invited_at=now,
        )
        db_session.add(ob_declined)

        # Reassigned (should be excluded from rate calculation)
        reassigned_order = Order(
            id=uuid.uuid4(),
            order_number=f"WOW-PR{uuid.uuid4().hex[:5].upper()}",
            customer_id=customer_user.id,
            service_id=test_service.id,
            status=OrderStatus.IN_PROGRESS,
            total_gold=50000,
            gold_paid=50000,
            character_name="ReassTest",
            character_realm="Silvermoon",
            faction=Faction.HORDE,
            region=Region.EU,
            verification_code=generate_payment_code(),
            created_at=now,
            updated_at=now,
        )
        db_session.add(reassigned_order)
        await db_session.flush()
        ob_reassigned = OrderBooster(
            id=uuid.uuid4(),
            order_id=reassigned_order.id,
            booster_id=booster.id,
            role=BoosterRole.LEAD,
            status=OrderBoosterStatus.REASSIGNED,
            invited_at=now,
        )
        db_session.add(ob_reassigned)
        await db_session.commit()

        async with await _make_client(test_app, booster) as client:
            resp = await client.get("/orders/my-performance")

        assert resp.status_code == 200
        body = resp.json()
        # 2 accepted out of 3 non-reassigned (2 completed + 1 declined) = 2/3
        assert body["acceptance_rate"] is not None
        assert abs(body["acceptance_rate"] - 0.6667) < 0.01

    async def test_response_time_calculation(
        self, test_app, db_session, customer_user, test_service, _seed_data,
    ):
        """Average response time is correctly calculated in minutes."""
        booster = await _make_booster(db_session, total_completed=2)

        now = _utc_now_naive()
        # 5 minutes response
        await _create_completed_order(
            db_session, customer_user.id, booster.id, test_service.id,
            invited_at=now - timedelta(minutes=10),
            accepted_at=now - timedelta(minutes=5),
        )
        # 15 minutes response
        await _create_completed_order(
            db_session, customer_user.id, booster.id, test_service.id,
            invited_at=now - timedelta(minutes=25),
            accepted_at=now - timedelta(minutes=10),
        )
        await db_session.commit()

        async with await _make_client(test_app, booster) as client:
            resp = await client.get("/orders/my-performance")

        assert resp.status_code == 200
        body = resp.json()
        # avg(5, 15) = 10.0
        assert body["avg_response_time_minutes"] == 10.0

    async def test_rating_precision_one_decimal(
        self, test_app, db_session, customer_user, test_service, _seed_data,
    ):
        """Average rating displays with one decimal precision."""
        booster = await _make_booster(db_session, total_completed=3)

        order1, _ = await _create_completed_order(
            db_session, customer_user.id, booster.id, test_service.id,
        )
        order2, _ = await _create_completed_order(
            db_session, customer_user.id, booster.id, test_service.id,
        )
        order3, _ = await _create_completed_order(
            db_session, customer_user.id, booster.id, test_service.id,
        )

        await _create_review(db_session, order1.id, customer_user.id, booster.id, 4)
        await _create_review(db_session, order2.id, customer_user.id, booster.id, 5)
        await _create_review(db_session, order3.id, customer_user.id, booster.id, 4)
        await db_session.commit()

        async with await _make_client(test_app, booster) as client:
            resp = await client.get("/orders/my-performance")

        assert resp.status_code == 200
        body = resp.json()
        # avg(4, 5, 4) = 4.333... -> rounded to 4.3
        assert body["average_rating"] == 4.3
        assert body["review_count"] == 3

    async def test_empty_state_returns_null_metrics(
        self, test_app, db_session, _seed_data,
    ):
        """New booster with no activity returns null metrics (not zeros)."""
        booster = await _make_booster(db_session, total_completed=0)
        await db_session.commit()

        async with await _make_client(test_app, booster) as client:
            resp = await client.get("/orders/my-performance")

        assert resp.status_code == 200
        body = resp.json()
        assert body["total_completions"] == 0
        assert body["average_rating"] is None
        assert body["review_count"] == 0
        assert body["avg_response_time_minutes"] is None
        assert body["acceptance_rate"] is None
        assert body["recent_completions"] == []

    async def test_customer_gets_403(self, customer_client):
        """Customer role gets 403 on /orders/my-performance."""
        resp = await customer_client.get("/orders/my-performance")
        assert resp.status_code == 403

    async def test_unauthenticated_gets_401(self, test_app):
        """Unauthenticated request gets 401 on /orders/my-performance."""
        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
            resp = await client.get("/orders/my-performance")
        assert resp.status_code == 401

    async def test_multi_booster_isolation(
        self, test_app, db_session, customer_user, test_service, _seed_data,
    ):
        """Each booster only sees their own performance metrics."""
        booster_a = await _make_booster(db_session, total_completed=1)
        booster_b = await _make_booster(db_session, total_completed=1)

        order_a, _ = await _create_completed_order(
            db_session, customer_user.id, booster_a.id, test_service.id,
        )
        order_b, _ = await _create_completed_order(
            db_session, customer_user.id, booster_b.id, test_service.id,
        )

        await _create_review(db_session, order_a.id, customer_user.id, booster_a.id, 5)
        await _create_review(db_session, order_b.id, customer_user.id, booster_b.id, 2)
        await db_session.commit()

        async with await _make_client(test_app, booster_a) as client_a:
            resp_a = await client_a.get("/orders/my-performance")
        async with await _make_client(test_app, booster_b) as client_b:
            resp_b = await client_b.get("/orders/my-performance")

        assert resp_a.status_code == 200
        assert resp_b.status_code == 200

        body_a = resp_a.json()
        body_b = resp_b.json()

        assert body_a["average_rating"] == 5.0
        assert body_b["average_rating"] == 2.0

        # Recent completions isolated
        a_order_ids = [c["order_id"] for c in body_a["recent_completions"]]
        b_order_ids = [c["order_id"] for c in body_b["recent_completions"]]
        assert str(order_a.id) in a_order_ids
        assert str(order_b.id) not in a_order_ids
        assert str(order_b.id) in b_order_ids
        assert str(order_a.id) not in b_order_ids

    async def test_recent_completions_include_order_and_service(
        self, test_app, db_session, customer_user, test_service, _seed_data,
    ):
        """Recent completions entries include order_number and service_name."""
        booster = await _make_booster(db_session, total_completed=1)

        order, _ = await _create_completed_order(
            db_session, customer_user.id, booster.id, test_service.id,
        )
        await db_session.commit()

        async with await _make_client(test_app, booster) as client:
            resp = await client.get("/orders/my-performance")

        assert resp.status_code == 200
        body = resp.json()
        assert len(body["recent_completions"]) >= 1

        entry = next(c for c in body["recent_completions"] if c["order_id"] == str(order.id))
        assert entry["order_number"] == order.order_number
        assert entry["service_name"] == "Mythic+ 10 Carry"
