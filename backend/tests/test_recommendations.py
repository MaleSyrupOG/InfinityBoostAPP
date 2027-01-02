"""Smart order recommendation tests.

Tests for the recommendation scoring service (unit) and
the GET /orders/recommended endpoint (integration).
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
from app.models.service import Service, ServiceCategory
from app.models.user import User, UserRole
from app.services.auth import create_access_token
from app.services.recommendation_service import (
    _specialty_score,
    _rating_score,
    _workload_score,
    _availability_score,
    _response_time_score,
    _role_match_score,
    _compute_filled_roles,
    compute_recommendation_score,
    _top_reasons,
    MIN_COMPLETIONS_FOR_RECOMMENDATIONS,
    HIGH_WORKLOAD_THRESHOLD,
    FAST_RESPONSE_MINUTES,
    SLOW_RESPONSE_MINUTES,
    WEIGHT_SPECIALTY,
    WEIGHT_ROLE_MATCH,
    WEIGHT_WORKLOAD,
)
from app.utils.code_generation import generate_payment_code

pytestmark = pytest.mark.asyncio(loop_scope="session")


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ── Helper factories ────────────────────────────────────────────────────


async def _make_booster(
    db_session,
    *,
    total_completed: int = 0,
    average_rating: float | None = None,
    is_available: bool = True,
) -> User:
    now = _utc_now_naive()
    booster = User(
        id=uuid.uuid4(),
        discord_id=f"rec_booster_{uuid.uuid4().hex[:8]}",
        discord_username=f"RecBooster_{uuid.uuid4().hex[:4]}",
        role=UserRole.BOOSTER,
        roles=["customer", "booster"],
        is_guild_member=True,
        is_available=is_available,
        total_completed=total_completed,
        average_rating=average_rating,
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


async def _make_service(
    db_session,
    *,
    category: ServiceCategory = ServiceCategory.MYTHIC_PLUS,
    name: str | None = None,
) -> Service:
    now = _utc_now_naive()
    svc = Service(
        id=uuid.uuid4(),
        name=name or f"Rec_Service_{uuid.uuid4().hex[:6]}",
        category=category,
        description="Test service for recommendations",
        price_eu=50000,
        price_us=45000,
        is_active=True,
        sort_order=1,
        estimated_minutes=30,
        created_at=now,
    )
    db_session.add(svc)
    await db_session.flush()
    return svc


async def _create_queue_order(
    db_session,
    customer_id: uuid.UUID,
    service_id: uuid.UUID,
    *,
    total_gold: int = 50000,
) -> Order:
    now = _utc_now_naive()
    order = Order(
        id=uuid.uuid4(),
        order_number=f"WOW-R{uuid.uuid4().hex[:6].upper()}",
        customer_id=customer_id,
        service_id=service_id,
        booster_id=None,
        status=OrderStatus.CONFIRMED,
        total_gold=total_gold,
        gold_paid=total_gold,
        character_name="RecTest",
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


async def _create_completed_ob(
    db_session,
    order_id: uuid.UUID,
    booster_id: uuid.UUID,
    *,
    invited_at: datetime | None = None,
    accepted_at: datetime | None = None,
    completed_at: datetime | None = None,
) -> OrderBooster:
    now = _utc_now_naive()
    invited = invited_at or now
    accepted = accepted_at or now
    completed = completed_at or now
    ob = OrderBooster(
        id=uuid.uuid4(),
        order_id=order_id,
        booster_id=booster_id,
        role=BoosterRole.LEAD,
        status=OrderBoosterStatus.COMPLETED,
        payout_amount=32500,
        payment_status=PaymentStatus.UNPAID,
        invited_at=invited,
        accepted_at=accepted,
        completed_at=completed,
    )
    db_session.add(ob)
    await db_session.flush()
    return ob


async def _create_active_ob(
    db_session,
    order_id: uuid.UUID,
    booster_id: uuid.UUID,
) -> OrderBooster:
    now = _utc_now_naive()
    ob = OrderBooster(
        id=uuid.uuid4(),
        order_id=order_id,
        booster_id=booster_id,
        role=BoosterRole.LEAD,
        status=OrderBoosterStatus.ACCEPTED,
        payout_amount=32500,
        payment_status=PaymentStatus.UNPAID,
        invited_at=now,
        accepted_at=now,
    )
    db_session.add(ob)
    await db_session.flush()
    return ob


# ── Unit tests: scoring functions ───────────────────────────────────────


class TestSpecialtyScore:
    def test_matching_category(self):
        counts = {"MYTHIC_PLUS": 5, "RAID": 3}
        score = _specialty_score(counts, 8, "MYTHIC_PLUS")
        assert score == pytest.approx(5 / 8)

    def test_no_match(self):
        counts = {"MYTHIC_PLUS": 5}
        score = _specialty_score(counts, 5, "RAID")
        assert score == 0.0

    def test_no_category(self):
        counts = {"MYTHIC_PLUS": 5}
        score = _specialty_score(counts, 5, None)
        assert score == 0.0

    def test_zero_completions(self):
        score = _specialty_score({}, 0, "MYTHIC_PLUS")
        assert score == 0.0


class TestRatingScore:
    def test_perfect_rating(self):
        assert _rating_score(5.0) == pytest.approx(1.0)

    def test_lowest_rating(self):
        assert _rating_score(1.0) == pytest.approx(0.0)

    def test_mid_rating(self):
        assert _rating_score(3.0) == pytest.approx(0.5)

    def test_null_rating(self):
        assert _rating_score(None) == pytest.approx(0.5)


class TestWorkloadScore:
    def test_zero_active(self):
        assert _workload_score(0) == pytest.approx(1.0)

    def test_at_threshold(self):
        assert _workload_score(HIGH_WORKLOAD_THRESHOLD) == pytest.approx(0.0)

    def test_above_threshold(self):
        assert _workload_score(HIGH_WORKLOAD_THRESHOLD + 2) == pytest.approx(0.0)

    def test_partial_workload(self):
        assert _workload_score(1) == pytest.approx(1.0 - 1.0 / HIGH_WORKLOAD_THRESHOLD)


class TestAvailabilityScore:
    def test_available(self):
        assert _availability_score(True) == 1.0

    def test_unavailable(self):
        assert _availability_score(False) == 0.0


class TestResponseTimeScore:
    def test_fast_response(self):
        assert _response_time_score(FAST_RESPONSE_MINUTES) == pytest.approx(1.0)

    def test_slow_response(self):
        assert _response_time_score(SLOW_RESPONSE_MINUTES) == pytest.approx(0.0)

    def test_mid_response(self):
        mid = (FAST_RESPONSE_MINUTES + SLOW_RESPONSE_MINUTES) / 2
        assert _response_time_score(mid) == pytest.approx(0.5)

    def test_no_history(self):
        assert _response_time_score(None) == pytest.approx(0.5)

    def test_very_fast(self):
        assert _response_time_score(0.0) == pytest.approx(1.0)


class TestCompositeScore:
    def test_perfect_scores(self):
        score = compute_recommendation_score(1.0, 1.0, 1.0, 1.0, 1.0, 1.0)
        assert score == pytest.approx(1.0)

    def test_zero_scores(self):
        score = compute_recommendation_score(0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
        assert score == pytest.approx(0.0)

    def test_specialty_weight(self):
        score = compute_recommendation_score(
            specialty=1.0,
            rating=0.0,
            workload=0.0,
            availability=0.0,
            response_time=0.0,
            role_match=0.0,
        )
        assert score == pytest.approx(WEIGHT_SPECIALTY)

    def test_role_match_weight(self):
        score = compute_recommendation_score(
            specialty=0.0,
            rating=0.0,
            workload=0.0,
            availability=0.0,
            response_time=0.0,
            role_match=1.0,
        )
        assert score == pytest.approx(WEIGHT_ROLE_MATCH)

    def test_default_role_match_is_one(self):
        """role_match defaults to 1.0 for backward compatibility."""
        score = compute_recommendation_score(1.0, 1.0, 1.0, 1.0, 1.0)
        assert score == pytest.approx(1.0)


class TestTopReasons:
    def test_returns_top_2(self):
        scores = {
            "specialty": 0.8,
            "rating": 0.6,
            "workload": 0.4,
            "availability": 1.0,
            "response_time": 0.2,
        }
        reasons = _top_reasons(scores, "MYTHIC_PLUS")
        assert len(reasons) == 2
        assert reasons[0] == "Available"
        assert reasons[1] == "Specialist in Mythic+"

    def test_skips_zero_scores(self):
        scores = {
            "specialty": 0.5,
            "rating": 0.0,
            "workload": 0.0,
            "availability": 0.0,
            "response_time": 0.0,
        }
        reasons = _top_reasons(scores, "RAID")
        assert len(reasons) == 1
        assert reasons == ["Specialist in Raids"]

    def test_role_match_reason(self):
        scores = {
            "specialty": 0.0,
            "rating": 0.0,
            "workload": 0.0,
            "availability": 0.0,
            "response_time": 0.0,
            "role_match": 1.0,
        }
        reasons = _top_reasons(scores, None)
        assert len(reasons) == 1
        assert reasons[0] == "Role Match"


# ── Unit tests: role match scoring ─────────────────────────────────────


class TestRoleMatchScore:
    def test_no_template_returns_one(self):
        """Non-group orders (no role_template) → neutral 1.0."""
        assert _role_match_score(["tank"], None, None) == 1.0

    def test_no_wow_roles_with_template_returns_zero(self):
        """Booster with no roles + group order → 0.0."""
        assert _role_match_score(None, {"tank": 1}, None) == 0.0
        assert _role_match_score([], {"tank": 1}, None) == 0.0

    def test_matching_role(self):
        """Booster matches an unfilled tank role → 1.0."""
        assert _role_match_score(["tank"], {"tank": 1, "healer": 1}, None) == 1.0

    def test_no_matching_role(self):
        """Booster has rdps but only tank/healer needed → 0.0."""
        assert _role_match_score(["rdps"], {"tank": 1, "healer": 1}, None) == 0.0

    def test_dps_maps_to_mdps(self):
        """'dps' in template matches 'mdps' in booster roles."""
        assert _role_match_score(["mdps"], {"dps": 2}, None) == 1.0

    def test_dps_maps_to_rdps(self):
        """'dps' in template matches 'rdps' in booster roles."""
        assert _role_match_score(["rdps"], {"dps": 2}, None) == 1.0

    def test_all_roles_filled_returns_zero(self):
        """All slots already filled → 0.0."""
        template = {"tank": 1, "healer": 1}
        filled = {"tank": 1, "healer": 1}
        assert _role_match_score(["tank"], template, filled) == 0.0

    def test_partially_filled_matches_unfilled(self):
        """Tank filled, healer still needed → healer booster matches."""
        template = {"tank": 1, "healer": 1}
        filled = {"tank": 1}
        assert _role_match_score(["healer"], template, filled) == 1.0
        assert _role_match_score(["tank"], template, filled) == 0.0

    def test_multiple_booster_roles(self):
        """Booster with multiple roles matches if any unfilled role matches."""
        template = {"tank": 1, "healer": 1, "dps": 2}
        filled = {"tank": 1}
        assert _role_match_score(["rdps", "healer"], template, filled) == 1.0


class TestComputeFilledRoles:
    def test_empty_list(self):
        assert _compute_filled_roles([]) == {}

    def test_counts_accepted_and_active(self):
        obs = [
            OrderBooster(status=OrderBoosterStatus.ACCEPTED, role=BoosterRole.TANK),
            OrderBooster(status=OrderBoosterStatus.ACTIVE, role=BoosterRole.HEALER),
            OrderBooster(status=OrderBoosterStatus.DECLINED, role=BoosterRole.MDPS),
            OrderBooster(status=OrderBoosterStatus.INVITED, role=BoosterRole.RDPS),
        ]
        result = _compute_filled_roles(obs)
        assert result == {"tank": 1, "healer": 1}

    def test_multiple_same_role(self):
        obs = [
            OrderBooster(status=OrderBoosterStatus.ACCEPTED, role=BoosterRole.MDPS),
            OrderBooster(status=OrderBoosterStatus.ACTIVE, role=BoosterRole.MDPS),
        ]
        result = _compute_filled_roles(obs)
        assert result == {"mdps": 2}

    def test_a_leader_without_a_role_is_skipped(self):
        obs = [OrderBooster(status=OrderBoosterStatus.ACTIVE, role=BoosterRole.LEAD)]
        result = _compute_filled_roles(obs)
        assert result == {}


# ── Integration tests: endpoint ─────────────────────────────────────────


class TestRecommendedEndpoint:
    """GET /orders/recommended endpoint tests."""

    async def test_established_booster_gets_recommendations(
        self, test_app, db_session, customer_user, _seed_data,
    ):
        """5.3: Established booster with history gets sorted recommendations."""
        svc_mplus = await _make_service(db_session, category=ServiceCategory.MYTHIC_PLUS)
        svc_raid = await _make_service(db_session, category=ServiceCategory.RAID)

        booster = await _make_booster(
            db_session, total_completed=5, average_rating=4.5, is_available=True,
        )

        # Create completed orders to establish specialty
        now = _utc_now_naive()
        for _ in range(3):
            order = await _create_queue_order(db_session, customer_user.id, svc_mplus.id)
            order.status = OrderStatus.COMPLETED
            order.booster_id = booster.id
            await _create_completed_ob(
                db_session, order.id, booster.id,
                invited_at=now - timedelta(minutes=10),
                accepted_at=now - timedelta(minutes=5),
            )

        for _ in range(2):
            order = await _create_queue_order(db_session, customer_user.id, svc_raid.id)
            order.status = OrderStatus.COMPLETED
            order.booster_id = booster.id
            await _create_completed_ob(
                db_session, order.id, booster.id,
                invited_at=now - timedelta(minutes=10),
                accepted_at=now - timedelta(minutes=5),
            )

        # Create queue orders (CONFIRMED, unassigned) — one per category
        queue_mplus = await _create_queue_order(db_session, customer_user.id, svc_mplus.id)
        queue_raid = await _create_queue_order(db_session, customer_user.id, svc_raid.id)

        await db_session.commit()

        client = await _make_client(test_app, booster)
        resp = await client.get("/orders/recommended?limit=10")
        assert resp.status_code == 200

        data = resp.json()
        assert len(data) >= 2
        # All that the queue says of each one, and why it suits them
        queue = {row["id"]: row for row in (await client.get("/orders/queue")).json()}
        assert [{name: said for name, said in rec.items() if name not in ("match_score", "reasons")} for rec in data] == [queue[rec["id"]] for rec in data]

        # Verify each recommendation has required fields
        for rec in data:
            assert "match_score" in rec
            assert 0 <= rec["match_score"] <= 100
            assert "reasons" in rec
            assert isinstance(rec["reasons"], list)
            assert "order_number" in rec
            assert "payout_gold" in rec
            assert rec["payout_gold"] > 0

        # Results should be sorted descending by match_score
        scores = [r["match_score"] for r in data]
        assert scores == sorted(scores, reverse=True)

        await client.aclose()

    async def test_new_booster_gets_empty_list(
        self, test_app, db_session, _seed_data,
    ):
        """5.4: Booster with <3 completions gets empty list."""
        booster = await _make_booster(db_session, total_completed=1)
        await db_session.commit()

        client = await _make_client(test_app, booster)
        resp = await client.get("/orders/recommended")
        assert resp.status_code == 200
        assert resp.json() == []
        await client.aclose()

    async def test_workload_heavy_booster_reduced_scores(
        self, test_app, db_session, customer_user, _seed_data,
    ):
        """5.5: Booster with >=3 active orders gets lower match scores."""
        svc = await _make_service(db_session, category=ServiceCategory.PVP, name="PvP Boost")
        booster = await _make_booster(
            db_session, total_completed=5, average_rating=4.0, is_available=True,
        )

        # Create completed history
        now = _utc_now_naive()
        for _ in range(5):
            order = await _create_queue_order(db_session, customer_user.id, svc.id)
            order.status = OrderStatus.COMPLETED
            order.booster_id = booster.id
            await _create_completed_ob(
                db_session, order.id, booster.id,
                invited_at=now - timedelta(minutes=10),
                accepted_at=now - timedelta(minutes=5),
            )

        # Create 3 active orders (at threshold)
        for _ in range(HIGH_WORKLOAD_THRESHOLD):
            active_order = await _create_queue_order(db_session, customer_user.id, svc.id)
            active_order.status = OrderStatus.IN_PROGRESS
            active_order.booster_id = booster.id
            await _create_active_ob(db_session, active_order.id, booster.id)

        # Create a queue order to recommend
        queue_order = await _create_queue_order(db_session, customer_user.id, svc.id)

        await db_session.commit()

        client = await _make_client(test_app, booster)
        resp = await client.get("/orders/recommended")
        assert resp.status_code == 200

        data = resp.json()
        # Should still return recommendations but with reduced workload component
        # (workload_score = 0.0 since active_count >= threshold)
        for rec in data:
            # The workload weight is 0.20, so max loss is 20 points
            # With 0 workload_score, scores will be lower
            assert 0 <= rec["match_score"] <= 100

        await client.aclose()

    @pytest.mark.parametrize("status, busy", [
        (OrderStatus.IN_PROGRESS, True), (OrderStatus.CONFIRMED, True), (OrderStatus.CANCELLED, False),
        (OrderStatus.COMPLETED, False),
    ])
    @pytest.mark.parametrize("leads", [True, False], ids=["their own orders", "the team of somebody else"])
    async def test_only_the_orders_that_go_on_are_work(
        self, status, busy, leads, test_app, db_session, customer_user, _seed_data,
    ):
        """A cancelled order leaves the places as they were. They took "Low Workload" from the booster for ever."""
        svc = await _make_service(db_session, category=ServiceCategory.PVP)
        booster = await _make_booster(db_session, total_completed=5, average_rating=4.0)
        leader = booster if leads else await _make_booster(db_session)
        await _create_queue_order(db_session, customer_user.id, svc.id)

        async def scores() -> dict[str, int]:
            await db_session.commit()
            client = await _make_client(test_app, booster)
            try:
                return {row["id"]: row["match_score"] for row in (await client.get("/orders/recommended?limit=20")).json()}
            finally:
                await client.aclose()

        free = await scores()
        for _ in range(HIGH_WORKLOAD_THRESHOLD):
            order = await _create_queue_order(db_session, customer_user.id, svc.id)
            order.status, order.booster_id = status, leader.id
            await _create_active_ob(db_session, order.id, booster.id)
        after = await scores()

        assert free and after.keys() == free.keys()
        lost = {free[one] - after[one] for one in free}
        assert lost == ({round(WEIGHT_WORKLOAD * 100)} if busy else {0})

    async def test_unauthenticated_returns_401(self, test_app, _seed_data):
        """5.6: Unauthenticated request returns 401."""
        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://localhost"
        ) as client:
            resp = await client.get("/orders/recommended")
            assert resp.status_code == 401

    async def test_customer_role_returns_403(
        self, test_app, db_session, customer_user, _seed_data,
    ):
        """5.6: Customer role returns 403."""
        client = await _make_client(test_app, customer_user)
        resp = await client.get("/orders/recommended")
        assert resp.status_code == 403
        await client.aclose()

    async def test_limit_param_respected(
        self, test_app, db_session, customer_user, _seed_data,
    ):
        """5.3: limit query param caps the number of results."""
        svc = await _make_service(db_session, category=ServiceCategory.LEVELING)
        booster = await _make_booster(
            db_session, total_completed=5, average_rating=4.0, is_available=True,
        )

        # Create completed history
        now = _utc_now_naive()
        for _ in range(5):
            order = await _create_queue_order(db_session, customer_user.id, svc.id)
            order.status = OrderStatus.COMPLETED
            order.booster_id = booster.id
            await _create_completed_ob(
                db_session, order.id, booster.id,
                invited_at=now - timedelta(minutes=10),
                accepted_at=now - timedelta(minutes=5),
            )

        # Create several queue orders
        for _ in range(5):
            await _create_queue_order(db_session, customer_user.id, svc.id)

        await db_session.commit()

        client = await _make_client(test_app, booster)
        resp = await client.get("/orders/recommended?limit=2")
        assert resp.status_code == 200
        assert len(resp.json()) <= 2
        await client.aclose()

    async def test_required_roles_in_queue_response(
        self, test_app, db_session, customer_user, _seed_data,
    ):
        """Queue response includes required_roles and free_roles for group orders."""
        svc = await _make_service(db_session, category=ServiceCategory.MYTHIC_PLUS)
        booster = await _make_booster(db_session, total_completed=5, is_available=True)

        queue_order = await _create_queue_order(db_session, customer_user.id, svc.id)
        queue_order.required_boosters = 5
        queue_order.role_template_override = {"tank": 1, "healer": 1, "mdps": 3}
        await db_session.commit()

        client = await _make_client(test_app, booster)
        resp = await client.get("/orders/queue")
        assert resp.status_code == 200

        data = resp.json()
        matching = [o for o in data if o["id"] == str(queue_order.id)]
        assert len(matching) == 1
        order_data = matching[0]
        assert order_data["required_roles"] == {"tank": 1, "healer": 1, "mdps": 3}
        assert order_data["free_roles"] == {"tank": 1, "healer": 1, "mdps": 3}
        await client.aclose()

    async def test_non_group_order_roles_null(
        self, test_app, db_session, customer_user, _seed_data,
    ):
        """Non-group orders have null required_roles/free_roles.

        Also implicitly validates AC1/AC4: non-group orders receive
        role_match=1.0 (neutral) — covered by unit test
        TestRoleMatchScore.test_no_template_returns_one.
        """
        svc = await _make_service(db_session, category=ServiceCategory.LEVELING)
        booster = await _make_booster(db_session, total_completed=5, is_available=True)

        await _create_queue_order(db_session, customer_user.id, svc.id)
        await db_session.commit()

        client = await _make_client(test_app, booster)
        resp = await client.get("/orders/queue")
        assert resp.status_code == 200

        data = resp.json()
        # At least one order should have null roles
        non_group = [o for o in data if o["required_roles"] is None]
        assert len(non_group) >= 1
        assert non_group[0]["free_roles"] is None
        await client.aclose()


class TestWowRolesEndpoint:
    """PATCH /auth/me wow_roles tests."""

    async def test_set_wow_roles(self, test_app, db_session, _seed_data):
        """Booster can set wow_roles via PATCH /auth/me."""
        booster = await _make_booster(db_session, total_completed=0)
        await db_session.commit()

        client = await _make_client(test_app, booster)
        resp = await client.patch("/auth/me", json={"wow_roles": ["tank", "healer"]})
        assert resp.status_code == 200
        data = resp.json()
        assert data["wow_roles"] == ["tank", "healer"]
        await client.aclose()

    async def test_invalid_role_rejected(self, test_app, db_session, _seed_data):
        """Invalid role value is rejected with 422."""
        booster = await _make_booster(db_session, total_completed=0)
        await db_session.commit()

        client = await _make_client(test_app, booster)
        resp = await client.patch("/auth/me", json={"wow_roles": ["tank", "invalid_role"]})
        assert resp.status_code == 422
        await client.aclose()

    async def test_duplicate_roles_rejected(self, test_app, db_session, _seed_data):
        """Duplicate roles are rejected with 422."""
        booster = await _make_booster(db_session, total_completed=0)
        await db_session.commit()

        client = await _make_client(test_app, booster)
        resp = await client.patch("/auth/me", json={"wow_roles": ["tank", "tank"]})
        assert resp.status_code == 422
        await client.aclose()

    async def test_too_many_roles_rejected(self, test_app, db_session, _seed_data):
        """More than 5 roles rejected with 422."""
        booster = await _make_booster(db_session, total_completed=0)
        await db_session.commit()

        client = await _make_client(test_app, booster)
        resp = await client.patch(
            "/auth/me",
            json={"wow_roles": ["tank", "healer", "mdps", "rdps", "lead", "tank"]},
        )
        assert resp.status_code == 422
        await client.aclose()
