"""Performance trends and percentiles tests.

Tests the GET /orders/my-performance/trends and
GET /orders/my-performance/percentiles endpoints against the real PostgreSQL test database.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import delete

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
    now = _utc_now_naive()
    booster = User(
        id=uuid.uuid4(),
        discord_id=f"trend_booster_{uuid.uuid4().hex[:8]}",
        discord_username=f"TrendBooster_{uuid.uuid4().hex[:4]}",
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


async def _make_client(test_app, user: User) -> httpx.AsyncClient:
    token = create_access_token({"sub": user.discord_id})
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
    payout_amount: int = 32500,
    total_gold: int = 50000,
    required_boosters: int = 1,
) -> tuple[Order, OrderBooster]:
    now = _utc_now_naive()
    invited = invited_at or now
    accepted = accepted_at or now
    completed = completed_at or now

    order = Order(
        id=uuid.uuid4(),
        order_number=f"WOW-T{uuid.uuid4().hex[:6].upper()}",
        customer_id=customer_id,
        service_id=service_id,
        booster_id=booster_id,
        status=OrderStatus.COMPLETED,
        total_gold=total_gold,
        gold_paid=total_gold,
        required_boosters=required_boosters,
        character_name="TrendTest",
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
        status=OrderBoosterStatus.COMPLETED,
        payout_amount=payout_amount,
        payment_status=PaymentStatus.UNPAID,
        invited_at=invited,
        accepted_at=accepted,
        completed_at=completed,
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


class TestPerformanceTrends:
    """GET /orders/my-performance/trends endpoint."""

    async def test_happy_path_multiple_weeks(
        self, test_app, db_session, customer_user, test_service, _seed_data,
    ):
        """7.1: Multiple completed orders across weeks return correct buckets."""
        booster = await _make_booster(db_session, total_completed=3)

        now = _utc_now_naive()
        week1 = now - timedelta(weeks=2)
        week2 = now - timedelta(weeks=1)
        week3 = now

        order1, _ = await _create_completed_order(
            db_session, customer_user.id, booster.id, test_service.id,
            completed_at=week1, invited_at=week1 - timedelta(minutes=5), accepted_at=week1 - timedelta(minutes=2),
        )
        order2, _ = await _create_completed_order(
            db_session, customer_user.id, booster.id, test_service.id,
            completed_at=week2, invited_at=week2 - timedelta(minutes=10), accepted_at=week2 - timedelta(minutes=3),
        )
        order3, _ = await _create_completed_order(
            db_session, customer_user.id, booster.id, test_service.id,
            completed_at=week3, invited_at=week3 - timedelta(minutes=8), accepted_at=week3 - timedelta(minutes=1),
        )

        await _create_review(db_session, order1.id, customer_user.id, booster.id, 5)
        await _create_review(db_session, order2.id, customer_user.id, booster.id, 4)
        await db_session.commit()

        start = (now - timedelta(weeks=4)).strftime("%Y-%m-%d")
        end = (now + timedelta(days=1)).strftime("%Y-%m-%d")

        async with await _make_client(test_app, booster) as client:
            resp = await client.get(
                "/orders/my-performance/trends",
                params={"start_date": start, "end_date": end, "granularity": "week"},
            )

        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert len(body["data"]) >= 2  # At least 2 distinct week buckets
        assert body["granularity"] == "week"

        # Each data point has expected fields
        for point in body["data"]:
            assert "period" in point
            assert "completions" in point
            assert "earnings" in point
            assert point["completions"] >= 1

    async def test_date_range_filtering(
        self, test_app, db_session, customer_user, test_service, _seed_data,
    ):
        """7.2: Orders outside selected date range are excluded."""
        booster = await _make_booster(db_session, total_completed=2)

        now = _utc_now_naive()
        in_range = now - timedelta(days=5)
        out_of_range = now - timedelta(days=60)

        await _create_completed_order(
            db_session, customer_user.id, booster.id, test_service.id,
            completed_at=in_range, invited_at=in_range - timedelta(minutes=5), accepted_at=in_range,
        )
        await _create_completed_order(
            db_session, customer_user.id, booster.id, test_service.id,
            completed_at=out_of_range, invited_at=out_of_range - timedelta(minutes=5), accepted_at=out_of_range,
        )
        await db_session.commit()

        start = (now - timedelta(days=10)).strftime("%Y-%m-%d")
        end = now.strftime("%Y-%m-%d")

        async with await _make_client(test_app, booster) as client:
            resp = await client.get(
                "/orders/my-performance/trends",
                params={"start_date": start, "end_date": end, "granularity": "week"},
            )

        assert resp.status_code == 200
        body = resp.json()
        total_completions = sum(p["completions"] for p in body["data"])
        assert total_completions == 1  # Only the in-range order

    async def test_monthly_granularity(
        self, test_app, db_session, customer_user, test_service, _seed_data,
    ):
        """7.3: Monthly granularity groups orders in same month together."""
        booster = await _make_booster(db_session, total_completed=2)

        now = _utc_now_naive()
        # Two orders in the same month
        day1 = now - timedelta(days=3)
        day2 = now - timedelta(days=1)

        await _create_completed_order(
            db_session, customer_user.id, booster.id, test_service.id,
            completed_at=day1, invited_at=day1 - timedelta(minutes=5), accepted_at=day1,
        )
        await _create_completed_order(
            db_session, customer_user.id, booster.id, test_service.id,
            completed_at=day2, invited_at=day2 - timedelta(minutes=5), accepted_at=day2,
        )
        await db_session.commit()

        start = (now - timedelta(days=30)).strftime("%Y-%m-%d")
        end = now.strftime("%Y-%m-%d")

        async with await _make_client(test_app, booster) as client:
            resp = await client.get(
                "/orders/my-performance/trends",
                params={"start_date": start, "end_date": end, "granularity": "month"},
            )

        assert resp.status_code == 200
        body = resp.json()
        assert body["granularity"] == "month"
        # Both orders in same month should be in one bucket
        if len(body["data"]) == 1:
            assert body["data"][0]["completions"] == 2

    async def test_empty_range_returns_empty_data(
        self, test_app, db_session, _seed_data,
    ):
        """7.4: Empty date range returns empty data list, not error."""
        booster = await _make_booster(db_session, total_completed=0)
        await db_session.commit()

        async with await _make_client(test_app, booster) as client:
            resp = await client.get(
                "/orders/my-performance/trends",
                params={"start_date": "2020-01-01", "end_date": "2020-02-01", "granularity": "week"},
            )

        assert resp.status_code == 200
        body = resp.json()
        assert body["data"] == []
        assert "comparison" in body

    async def test_comparison_deltas(
        self, test_app, db_session, customer_user, test_service, _seed_data,
    ):
        """7.5: Comparison deltas are correct (current vs previous period)."""
        booster = await _make_booster(db_session, total_completed=7)

        now = _utc_now_naive()
        # Current period: 4 completions in last 2 weeks
        for i in range(4):
            day = now - timedelta(days=i + 1)
            await _create_completed_order(
                db_session, customer_user.id, booster.id, test_service.id,
                completed_at=day, invited_at=day - timedelta(minutes=5), accepted_at=day,
                payout_amount=10000,
            )

        # Previous period: 3 completions 2-4 weeks ago
        for i in range(3):
            day = now - timedelta(days=14 + i + 1)
            await _create_completed_order(
                db_session, customer_user.id, booster.id, test_service.id,
                completed_at=day, invited_at=day - timedelta(minutes=5), accepted_at=day,
                payout_amount=10000,
            )
        await db_session.commit()

        start = (now - timedelta(days=14)).strftime("%Y-%m-%d")
        end = now.strftime("%Y-%m-%d")

        async with await _make_client(test_app, booster) as client:
            resp = await client.get(
                "/orders/my-performance/trends",
                params={"start_date": start, "end_date": end, "granularity": "week"},
            )

        assert resp.status_code == 200
        body = resp.json()
        comp = body["comparison"]
        # Current: 4 completions, Previous: 3 completions -> delta = +33.3%
        assert comp["completions_delta"] is not None
        assert comp["completions_delta"] > 0  # Positive growth

    async def test_booster_isolation(
        self, test_app, db_session, customer_user, test_service, _seed_data,
    ):
        """7.6: Booster A's trends don't include booster B's orders."""
        booster_a = await _make_booster(db_session, total_completed=1)
        booster_b = await _make_booster(db_session, total_completed=1)

        now = _utc_now_naive()
        await _create_completed_order(
            db_session, customer_user.id, booster_a.id, test_service.id,
            completed_at=now, invited_at=now - timedelta(minutes=5), accepted_at=now,
            payout_amount=20000,
        )
        await _create_completed_order(
            db_session, customer_user.id, booster_b.id, test_service.id,
            completed_at=now, invited_at=now - timedelta(minutes=5), accepted_at=now,
            payout_amount=30000,
        )
        await db_session.commit()

        start = (now - timedelta(days=7)).strftime("%Y-%m-%d")
        end = (now + timedelta(days=1)).strftime("%Y-%m-%d")

        async with await _make_client(test_app, booster_a) as client_a:
            resp_a = await client_a.get(
                "/orders/my-performance/trends",
                params={"start_date": start, "end_date": end, "granularity": "week"},
            )
        async with await _make_client(test_app, booster_b) as client_b:
            resp_b = await client_b.get(
                "/orders/my-performance/trends",
                params={"start_date": start, "end_date": end, "granularity": "week"},
            )

        assert resp_a.status_code == 200
        assert resp_b.status_code == 200

        total_a = sum(p["completions"] for p in resp_a.json()["data"])
        total_b = sum(p["completions"] for p in resp_b.json()["data"])
        assert total_a == 1
        assert total_b == 1

        # Earnings isolated
        earnings_a = sum(p["earnings"] for p in resp_a.json()["data"])
        earnings_b = sum(p["earnings"] for p in resp_b.json()["data"])
        assert earnings_a == 20000
        assert earnings_b == 30000


class TestPerformancePercentiles:
    """GET /orders/my-performance/percentiles endpoint."""

    async def test_percentile_with_multiple_boosters(
        self, test_app, db_session, customer_user, test_service, _seed_data,
    ):
        """7.7: Correct percentile ranking with multiple boosters."""
        booster_low = await _make_booster(db_session, total_completed=1)
        booster_high = await _make_booster(db_session, total_completed=5)

        now = _utc_now_naive()
        # Low booster: 1 completion
        await _create_completed_order(
            db_session, customer_user.id, booster_low.id, test_service.id,
            completed_at=now, invited_at=now - timedelta(minutes=10), accepted_at=now,
        )
        # High booster: 5 completions
        for i in range(5):
            day = now - timedelta(days=i)
            await _create_completed_order(
                db_session, customer_user.id, booster_high.id, test_service.id,
                completed_at=day, invited_at=day - timedelta(minutes=2), accepted_at=day,
            )
        await db_session.commit()

        async with await _make_client(test_app, booster_high) as client:
            resp = await client.get("/orders/my-performance/percentiles")

        assert resp.status_code == 200
        body = resp.json()
        assert body["peer_count"] >= 2
        # High booster should have high completions percentile
        assert body["completions_percentile"] is not None
        assert body["completions_percentile"] > 0.0

    async def test_single_booster_returns_valid_percentiles(
        self, test_app, db_session, customer_user, test_service, _seed_data,
    ):
        """7.8: A booster with completions gets valid percentile values."""
        booster = await _make_booster(db_session, total_completed=1)

        now = _utc_now_naive()
        await _create_completed_order(
            db_session, customer_user.id, booster.id, test_service.id,
            completed_at=now, invited_at=now - timedelta(minutes=5), accepted_at=now,
        )
        await db_session.commit()

        async with await _make_client(test_app, booster) as client:
            resp = await client.get("/orders/my-performance/percentiles")

        assert resp.status_code == 200
        body = resp.json()
        assert body["peer_count"] >= 1
        # Booster with 1 completion should get valid (non-null) percentile values
        assert body["completions_percentile"] is not None
        assert body["completions_percentile"] >= 0.0
        assert body["completions_percentile"] <= 1.0

    async def test_response_time_inverted(
        self, test_app, db_session, customer_user, test_service, _seed_data,
    ):
        """7.9: Faster response time = higher percentile."""
        fast_booster = await _make_booster(db_session, total_completed=1)
        slow_booster = await _make_booster(db_session, total_completed=1)

        now = _utc_now_naive()
        # Fast booster: 1 min response
        await _create_completed_order(
            db_session, customer_user.id, fast_booster.id, test_service.id,
            completed_at=now, invited_at=now - timedelta(minutes=1), accepted_at=now,
        )
        # Slow booster: 30 min response
        await _create_completed_order(
            db_session, customer_user.id, slow_booster.id, test_service.id,
            completed_at=now, invited_at=now - timedelta(minutes=30), accepted_at=now,
        )
        await db_session.commit()

        async with await _make_client(test_app, fast_booster) as fast_client:
            fast_resp = await fast_client.get("/orders/my-performance/percentiles")
        async with await _make_client(test_app, slow_booster) as slow_client:
            slow_resp = await slow_client.get("/orders/my-performance/percentiles")

        assert fast_resp.status_code == 200
        assert slow_resp.status_code == 200

        fast_pctile = fast_resp.json()["response_time_percentile"]
        slow_pctile = slow_resp.json()["response_time_percentile"]

        # Fast booster should have higher (or equal) response time percentile
        if fast_pctile is not None and slow_pctile is not None:
            assert fast_pctile >= slow_pctile

    @pytest.mark.parametrize("alone", [True, False], ids=["the only one", "with others"])
    @pytest.mark.parametrize("reviewed", [False, True], ids=["no reviews", "a review"])
    async def test_without_reviews_there_is_no_place_among_the_ratings(
        self, alone, reviewed, test_app, db_session, customer_user, test_service, _seed_data,
    ):
        """It said "Top 100%": the same as the worst rating of all. Alone, it said that they were the best."""
        await db_session.execute(delete(Review))
        await db_session.execute(delete(OrderBooster))
        now = _utc_now_naive()
        booster = await _make_booster(db_session, total_completed=1)
        for one in [booster] if alone else [booster, await _make_booster(db_session, total_completed=1)]:
            order, _ = await _create_completed_order(
                db_session, customer_user.id, one.id, test_service.id,
                completed_at=now, invited_at=now - timedelta(minutes=5), accepted_at=now,
            )
            if one is not booster or reviewed:
                db_session.add(Review(
                    order_id=order.id, customer_id=customer_user.id, booster_id=one.id,
                    rating=5 if one is booster else 3,
                ))
        await db_session.commit()

        async with await _make_client(test_app, booster) as client:
            body = (await client.get("/orders/my-performance/percentiles")).json()

        assert body["rating_percentile"] == (1.0 if reviewed else None)
        assert body["peer_count"] == (1 if alone else 2)
        if alone:  # what they do have is still the best one
            assert (body["completions_percentile"], body["response_time_percentile"]) == (1.0, 1.0)

    async def test_who_has_no_figure_is_not_worse_than_anybody(
        self, test_app, db_session, customer_user, test_service, _seed_data,
    ):
        """The worst rating of all said "Top 33%", above two boosters whom nobody had reviewed or invited."""
        await db_session.execute(delete(Review))
        await db_session.execute(delete(OrderBooster))
        now, boosters = _utc_now_naive(), []
        for rating, minutes in ((5, 1), (1, 30), (None, None), (None, None)):
            booster = await _make_booster(db_session, total_completed=1)
            order, place = await _create_completed_order(
                db_session, customer_user.id, booster.id, test_service.id,
                completed_at=now, invited_at=now - timedelta(minutes=minutes or 0), accepted_at=now,
            )
            if rating:
                db_session.add(Review(
                    order_id=order.id, customer_id=customer_user.id, booster_id=booster.id, rating=rating,
                ))
            else:
                place.delivery = "dm_closed"
            boosters.append(booster)
        _, refused = await _create_completed_order(db_session, customer_user.id, boosters[1].id, test_service.id)
        refused.status = OrderBoosterStatus.DECLINED  # the second one said no to one of their two invitations
        await db_session.commit()

        places = []
        for booster in boosters[:3]:
            async with await _make_client(test_app, booster) as client:
                places.append((await client.get("/orders/my-performance/percentiles")).json())

        for figure in ("rating_percentile", "response_time_percentile", "acceptance_rate_percentile"):
            assert [body[figure] for body in places] == [1.0, 0.0, None], figure
        assert {body["peer_count"] for body in places} == {4}

    async def test_an_acceptance_rate_that_does_not_exist_has_no_place(
        self, test_app, db_session, customer_user, test_service, _seed_data,
    ):
        """The message of their only invitation never arrived, so it does not count (counts_for_acceptance)."""
        booster = await _make_booster(db_session, total_completed=1)
        _, place = await _create_completed_order(db_session, customer_user.id, booster.id, test_service.id)
        place.delivery = "dm_closed"
        await db_session.commit()

        async with await _make_client(test_app, booster) as client:
            assert (await client.get("/orders/my-performance")).json()["acceptance_rate"] is None
            body = (await client.get("/orders/my-performance/percentiles")).json()

        assert body["acceptance_rate_percentile"] is None and body["completions_percentile"] is not None

    async def test_zero_completions_excluded(
        self, test_app, db_session, _seed_data,
    ):
        """7.10: Boosters with 0 completions excluded from peer group."""
        booster_zero = await _make_booster(db_session, total_completed=0)
        await db_session.commit()

        async with await _make_client(test_app, booster_zero) as client:
            resp = await client.get("/orders/my-performance/percentiles")

        assert resp.status_code == 200
        body = resp.json()
        # Booster with zero completions is not in the peer group
        # They should get null percentiles (not included in ranking)
        assert body["completions_percentile"] is None


class TestPerformanceTrendsAuth:
    """Authorization tests for both endpoints."""

    async def test_customer_gets_403_trends(self, customer_client):
        """7.11: Customer role gets 403 on trends endpoint."""
        resp = await customer_client.get("/orders/my-performance/trends")
        assert resp.status_code == 403

    async def test_customer_gets_403_percentiles(self, customer_client):
        """7.11: Customer role gets 403 on percentiles endpoint."""
        resp = await customer_client.get("/orders/my-performance/percentiles")
        assert resp.status_code == 403

    async def test_unauthenticated_gets_401_trends(self, test_app):
        """7.12: Unauthenticated gets 401 on trends endpoint."""
        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
            resp = await client.get("/orders/my-performance/trends")
        assert resp.status_code == 401

    async def test_unauthenticated_gets_401_percentiles(self, test_app):
        """7.12: Unauthenticated gets 401 on percentiles endpoint."""
        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
            resp = await client.get("/orders/my-performance/percentiles")
        assert resp.status_code == 401
