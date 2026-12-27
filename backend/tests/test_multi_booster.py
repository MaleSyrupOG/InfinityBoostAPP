"""Multi-booster data model integration tests.

Tests cover:
- ORM model creation, defaults, and constraints (OrderBooster, Order assembly columns,
  Service multi-booster columns, User wow_roles)
- AssemblyService state machine (valid/invalid transitions, group readiness,
  booster removal, begin_assembly timeout)
- Dual-write API endpoints (admin assign, boosters list, completion cascade,
  assembly approve rejection, single vs multi-booster flow divergence)
- Assembly state tracking: role breakdown, RBAC, auto-transition, response filtering

All tests run against the real PostgreSQL test database via SSH tunnel.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models.order import (
    AssemblyStatus,
    BoosterRole,
    Order,
    OrderBooster,
    OrderBoosterStatus,
    OrderStatus,
    Faction,
    Region,
    _utc_now_naive,
)
from app.models.service import Service, ServiceCategory
from app.models.user import User, UserRole
from app.services.assembly_service import ASSEMBLY_TIMEOUT_MINUTES, AssemblyService, calculate_payout_per_booster, estimate_payout_per_booster
from app.utils.code_generation import generate_payment_code

pytestmark = pytest.mark.asyncio(loop_scope="session")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _unique_order_number() -> str:
    """Generate a unique order number for test isolation."""
    return f"WOW-MB-{uuid.uuid4().hex[:6].upper()}"


async def _create_test_booster(db_session, suffix: str) -> User:
    """Create a booster user for test isolation."""
    now = _utc_now_naive()
    user = User(
        id=uuid.uuid4(),
        discord_id=f"test_booster_{suffix}_{uuid.uuid4().hex[:6]}",
        discord_username=f"TestBooster_{suffix}",
        role=UserRole.BOOSTER,
        roles=["customer", "booster"],
        created_at=now,
    )
    db_session.add(user)
    await db_session.flush()
    return user


async def _create_test_order(
    db_session,
    customer_id: uuid.UUID,
    service_id: uuid.UUID,
    *,
    status: OrderStatus = OrderStatus.PENDING,
    booster_id: uuid.UUID | None = None,
    required_boosters: int = 1,
    assembly_status: AssemblyStatus | None = None,
    assembly_timeout_at: datetime | None = None,
) -> Order:
    """Insert a test order directly into the DB."""
    now = _utc_now_naive()
    order = Order(
        id=uuid.uuid4(),
        order_number=_unique_order_number(),
        customer_id=customer_id,
        service_id=service_id,
        booster_id=booster_id,
        status=status,
        total_gold=50000,
        gold_paid=0,
        character_name="TestChar",
        character_realm="Silvermoon",
        faction=Faction.HORDE,
        region=Region.EU,
        required_boosters=required_boosters,
        assembly_status=assembly_status,
        assembly_timeout_at=assembly_timeout_at,
        verification_code=generate_payment_code(),
        created_at=now,
        updated_at=now,
        started_at=now if status == OrderStatus.IN_PROGRESS else None,
    )
    db_session.add(order)
    await db_session.flush()
    return order


async def _create_test_order_booster(
    db_session,
    order_id: uuid.UUID,
    booster_id: uuid.UUID,
    *,
    role: BoosterRole = BoosterRole.LEAD,
    status: OrderBoosterStatus = OrderBoosterStatus.ACTIVE,
    payout_amount: int | None = None,
) -> OrderBooster:
    """Insert a test OrderBooster record."""
    now = _utc_now_naive()
    ob = OrderBooster(
        id=uuid.uuid4(),
        order_id=order_id,
        booster_id=booster_id,
        role=role,
        status=status,
        payout_amount=payout_amount,
        invited_at=now,
        accepted_at=now if status in (OrderBoosterStatus.ACCEPTED, OrderBoosterStatus.ACTIVE) else None,
    )
    db_session.add(ob)
    await db_session.flush()
    return ob


async def _create_multi_booster_service(db_session, boosters_required: int = 4) -> Service:
    """Create a Service with default_boosters_required > 1."""
    now = _utc_now_naive()
    svc = Service(
        id=uuid.uuid4(),
        name=f"Multi-Booster Test {uuid.uuid4().hex[:6]}",
        category=ServiceCategory.MYTHIC_PLUS,
        description="Test service for multi-booster tests",
        price_eu=200000,
        price_us=180000,
        is_active=True,
        sort_order=99,
        estimated_minutes=45,
        default_boosters_required=boosters_required,
        role_template={"tank": 1, "healer": 1, "dps": 2},
        created_at=now,
    )
    db_session.add(svc)
    await db_session.flush()
    return svc


async def _bot_get(test_app, path: str):
    """GET to a bot endpoint and return (status_code, json_body)."""
    import httpx
    from app.config import get_settings
    settings = get_settings()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=test_app),
        base_url="http://localhost",
        headers={"X-Bot-Key": settings.bot_api_key},
    ) as client:
        resp = await client.get(path)
        return resp.status_code, resp.json()


async def _bot_post(test_app, path: str, json: dict | None = None):
    """POST to a bot endpoint and return (status_code, json_body)."""
    import httpx
    from app.config import get_settings
    settings = get_settings()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=test_app),
        base_url="http://localhost",
        headers={"X-Bot-Key": settings.bot_api_key},
    ) as client:
        resp = await client.post(path, json=json)
        return resp.status_code, resp.json()


# ---------------------------------------------------------------------------
# Class 1: TestMultiBoosterModels
# ---------------------------------------------------------------------------


class TestMultiBoosterModels:
    """Direct ORM/DB tests for the new models and columns."""

    async def test_order_booster_creation(
        self, db_session, customer_user, booster_user, test_service
    ):
        """Create an OrderBooster with all fields populated and verify round-trip."""
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id, status=OrderStatus.CONFIRMED
        )
        now = _utc_now_naive()
        ob = OrderBooster(
            id=uuid.uuid4(),
            order_id=order.id,
            booster_id=booster_user.id,
            role=BoosterRole.LEAD,
            status=OrderBoosterStatus.ACTIVE,
            payout_amount=32500,
            invited_at=now,
            accepted_at=now,
        )
        db_session.add(ob)
        await db_session.commit()

        result = await db_session.execute(
            select(OrderBooster).where(OrderBooster.id == ob.id)
        )
        fetched = result.scalar_one()

        assert fetched.order_id == order.id
        assert fetched.booster_id == booster_user.id
        assert fetched.role == BoosterRole.LEAD
        assert fetched.status == OrderBoosterStatus.ACTIVE
        assert fetched.payout_amount == 32500
        assert fetched.invited_at is not None
        assert fetched.accepted_at is not None

    async def test_order_assembly_columns_default(
        self, db_session, customer_user, test_service
    ):
        """New Order columns should have correct defaults."""
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id
        )
        await db_session.commit()

        result = await db_session.execute(
            select(Order).where(Order.id == order.id)
        )
        fetched = result.scalar_one()

        assert fetched.required_boosters == 1
        assert fetched.assembly_status is None
        assert fetched.assembly_timeout_at is None
        assert fetched.role_template_override is None

    async def test_service_booster_columns_default(
        self, db_session, test_service
    ):
        """Seed service has default_boosters_required=1; new service can have custom values."""
        # Verify seed service defaults
        result = await db_session.execute(
            select(Service).where(Service.id == test_service.id)
        )
        svc = result.scalar_one()
        assert svc.default_boosters_required == 1
        assert svc.role_template is None

        # Create service with multi-booster config
        new_svc = await _create_multi_booster_service(db_session, boosters_required=4)
        await db_session.commit()

        result = await db_session.execute(
            select(Service).where(Service.id == new_svc.id)
        )
        fetched = result.scalar_one()
        assert fetched.default_boosters_required == 4
        assert fetched.role_template == {"tank": 1, "healer": 1, "dps": 2}

    async def test_user_wow_roles(self, db_session, booster_user):
        """wow_roles JSONB column round-trips correctly."""
        from app.models.user import User

        # Load the booster user into the per-test session so we can modify it
        result = await db_session.execute(
            select(User).where(User.id == booster_user.id)
        )
        user = result.scalar_one()
        user.wow_roles = ["tank", "mdps"]
        await db_session.commit()

        # Re-query with a fresh load to verify persistence
        db_session.expire_all()
        result = await db_session.execute(
            select(User).where(User.id == booster_user.id)
        )
        fetched = result.scalar_one()
        assert fetched.wow_roles == ["tank", "mdps"]

        # Clean up: reset to None for other tests
        fetched.wow_roles = None
        await db_session.commit()

    async def test_order_booster_unique_constraint(
        self, db_session, customer_user, booster_user, test_service
    ):
        """Duplicate (order_id, booster_id) must raise IntegrityError."""
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id, status=OrderStatus.CONFIRMED
        )
        await _create_test_order_booster(db_session, order.id, booster_user.id)
        await db_session.commit()

        # Attempt duplicate
        duplicate = OrderBooster(
            id=uuid.uuid4(),
            order_id=order.id,
            booster_id=booster_user.id,
            role=BoosterRole.TANK,
            status=OrderBoosterStatus.INVITED,
            invited_at=_utc_now_naive(),
        )
        db_session.add(duplicate)
        with pytest.raises(IntegrityError):
            await db_session.flush()
        await db_session.rollback()


# ---------------------------------------------------------------------------
# Class 2: TestAssemblyService
# ---------------------------------------------------------------------------


class TestAssemblyService:
    """Unit tests for the AssemblyService state machine (using db_session directly)."""

    async def test_valid_transition_assembling_to_ready(
        self, db_session, customer_user, test_service
    ):
        """ASSEMBLING -> READY is a valid transition."""
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            assembly_status=AssemblyStatus.ASSEMBLING,
            required_boosters=4,
        )
        await db_session.commit()

        svc = AssemblyService()
        await svc.transition_assembly(db_session, order, AssemblyStatus.READY)
        assert order.assembly_status == AssemblyStatus.READY

    async def test_invalid_transition_assembling_to_in_progress(
        self, db_session, customer_user, test_service
    ):
        """ASSEMBLING -> IN_PROGRESS is not valid; must go through READY first."""
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            assembly_status=AssemblyStatus.ASSEMBLING,
            required_boosters=4,
        )
        await db_session.commit()

        svc = AssemblyService()
        with pytest.raises(ValueError, match="Cannot transition"):
            await svc.transition_assembly(db_session, order, AssemblyStatus.IN_PROGRESS)

    async def test_invalid_transition_on_non_assembly_order(
        self, db_session, customer_user, test_service
    ):
        """Orders without assembly_status must raise ValueError."""
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            assembly_status=None,
        )
        await db_session.commit()

        svc = AssemblyService()
        with pytest.raises(ValueError, match="Order does not use group assembly"):
            await svc.transition_assembly(db_session, order, AssemblyStatus.READY)

    async def test_check_group_ready_true(
        self, db_session, customer_user, booster_user, test_service
    ):
        """check_group_ready returns True when filled slots >= required_boosters."""
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            assembly_status=AssemblyStatus.ASSEMBLING,
            required_boosters=2,
        )
        await _create_test_order_booster(
            db_session, order.id, booster_user.id,
            role=BoosterRole.LEAD, status=OrderBoosterStatus.ACTIVE
        )
        # Create a second booster user for this test
        from app.models.user import User, UserRole
        booster2 = User(
            id=uuid.uuid4(),
            discord_id=f"test_booster2_{uuid.uuid4().hex[:8]}",
            discord_username="TestBooster2",
            role=UserRole.BOOSTER,
            roles=["customer", "booster"],
            is_guild_member=True,
            created_at=_utc_now_naive(),
            updated_at=_utc_now_naive(),
        )
        db_session.add(booster2)
        await db_session.flush()

        await _create_test_order_booster(
            db_session, order.id, booster2.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.ACCEPTED
        )
        await db_session.commit()

        svc = AssemblyService()
        assert await svc.check_group_ready(db_session, order) is True

    async def test_check_group_ready_false(
        self, db_session, customer_user, booster_user, test_service
    ):
        """check_group_ready returns False when filled slots < required_boosters."""
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            assembly_status=AssemblyStatus.ASSEMBLING,
            required_boosters=4,
        )
        await _create_test_order_booster(
            db_session, order.id, booster_user.id,
            role=BoosterRole.LEAD, status=OrderBoosterStatus.ACTIVE
        )
        await db_session.commit()

        svc = AssemblyService()
        assert await svc.check_group_ready(db_session, order) is False

    async def test_remove_booster_reverts_to_assembling(
        self, db_session, customer_user, booster_user, test_service
    ):
        """Removing a member from a READY order reverts assembly_status to ASSEMBLING."""
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            assembly_status=AssemblyStatus.READY,
            required_boosters=2,
        )
        await _create_test_order_booster(
            db_session, order.id, booster_user.id,
            role=BoosterRole.LEAD, status=OrderBoosterStatus.ACTIVE
        )
        from app.models.user import User, UserRole
        member = User(
            id=uuid.uuid4(),
            discord_id=f"member_{uuid.uuid4().hex[:8]}",
            discord_username="MemberBooster",
            role=UserRole.BOOSTER,
            roles=["customer", "booster"],
            is_guild_member=True,
            created_at=_utc_now_naive(),
            updated_at=_utc_now_naive(),
        )
        db_session.add(member)
        await db_session.flush()

        await _create_test_order_booster(
            db_session, order.id, member.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.ACCEPTED
        )
        await db_session.commit()

        svc = AssemblyService()
        await svc.remove_booster(db_session, order, member.id)
        await db_session.commit()

        assert order.assembly_status == AssemblyStatus.ASSEMBLING

    async def test_remove_lead_booster_raises(
        self, db_session, customer_user, booster_user, test_service
    ):
        """Cannot remove the lead booster."""
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            assembly_status=AssemblyStatus.ASSEMBLING,
            required_boosters=4,
        )
        await _create_test_order_booster(
            db_session, order.id, booster_user.id,
            role=BoosterRole.LEAD, status=OrderBoosterStatus.ACTIVE
        )
        await db_session.commit()

        svc = AssemblyService()
        with pytest.raises(ValueError, match="Cannot remove lead booster"):
            await svc.remove_booster(db_session, order, booster_user.id)

    async def test_begin_assembly_sets_timeout(
        self, db_session, customer_user, test_service
    ):
        """begin_assembly sets ASSEMBLING status and a future timeout."""
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            required_boosters=4,
            assembly_status=None,
        )
        await db_session.commit()

        before = _utc_now_naive()
        svc = AssemblyService()
        await svc.begin_assembly(db_session, order)
        after = _utc_now_naive()

        assert order.assembly_status == AssemblyStatus.ASSEMBLING
        assert order.assembly_timeout_at is not None
        assert order.assembly_timeout_at > before

        # Timeout should be approximately ASSEMBLY_TIMEOUT_MINUTES from now
        expected = before + timedelta(minutes=ASSEMBLY_TIMEOUT_MINUTES)
        tolerance = timedelta(seconds=5)
        assert abs(order.assembly_timeout_at - expected) < tolerance


# ---------------------------------------------------------------------------
# Class 3: TestDualWriteAPI
# ---------------------------------------------------------------------------


class TestDualWriteAPI:
    """HTTP integration tests for dual-write endpoints."""

    async def test_admin_assign_creates_order_booster(
        self, admin_client, db_session, customer_user, booster_user, test_service
    ):
        """POST /admin/orders/{id}/assign creates OrderBooster record with LEAD/ACTIVE."""
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id, status=OrderStatus.CONFIRMED
        )
        await db_session.commit()

        resp = await admin_client.post(
            f"/admin/orders/{order.id}/assign",
            params={"booster_id": str(booster_user.id)}
        )
        assert resp.status_code == 200, resp.text

        # Query the OrderBooster record from DB
        result = await db_session.execute(
            select(OrderBooster).where(
                OrderBooster.order_id == order.id,
                OrderBooster.booster_id == booster_user.id,
            )
        )
        ob = result.scalar_one_or_none()
        assert ob is not None
        assert ob.role == BoosterRole.LEAD
        assert ob.status == OrderBoosterStatus.ACTIVE

        # Verify legacy booster_id was also set
        await db_session.refresh(order)
        assert order.booster_id == booster_user.id

    async def test_admin_assign_single_booster_goes_to_in_progress(
        self, admin_client, db_session, customer_user, booster_user, test_service
    ):
        """Single-booster order goes directly to IN_PROGRESS after assignment."""
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            required_boosters=1,
        )
        await db_session.commit()

        resp = await admin_client.post(
            f"/admin/orders/{order.id}/assign",
            params={"booster_id": str(booster_user.id)}
        )
        assert resp.status_code == 200, resp.text

        await db_session.refresh(order)
        assert order.status == OrderStatus.IN_PROGRESS
        assert order.assembly_status is None

    async def test_multi_booster_roll_selects_leader(
        self, admin_client, bot_client, db_session, customer_user, booster_user, test_service
    ):
        """Multi-booster order enters ASSEMBLING instead of IN_PROGRESS."""
        mb_service = await _create_multi_booster_service(db_session, boosters_required=4)
        order = await _create_test_order(
            db_session, customer_user.id, mb_service.id,
            status=OrderStatus.CONFIRMED,
            required_boosters=4,
        )
        await db_session.commit()

        resp = await admin_client.post(
            f"/admin/orders/{order.id}/assign",
            params={"booster_id": str(booster_user.id)}
        )
        assert resp.status_code == 409
        base = f"/bot/orders/{order.order_number}"
        assert (await bot_client.post(base + "/start-roll", json={})).status_code == 200
        assert (await bot_client.post(base + "/roll", json={"discord_id": booster_user.discord_id, "role": "tank"})).status_code == 200
        assert (await bot_client.post(base + "/end-roll")).status_code == 200

        await db_session.refresh(order)
        # Multi-booster stays in CONFIRMED; assembly_status -> ASSEMBLING
        assert order.status == OrderStatus.CONFIRMED
        assert order.assembly_status == AssemblyStatus.ASSEMBLING

    async def test_multi_booster_roll_sets_timeout(
        self, admin_client, bot_client, db_session, customer_user, booster_user, test_service
    ):
        """Multi-booster roll sets assembly_timeout_at in the future."""
        mb_service = await _create_multi_booster_service(db_session, boosters_required=4)
        order = await _create_test_order(
            db_session, customer_user.id, mb_service.id,
            status=OrderStatus.CONFIRMED,
            required_boosters=4,
        )
        await db_session.commit()

        before = _utc_now_naive()
        resp = await admin_client.post(
            f"/admin/orders/{order.id}/assign",
            params={"booster_id": str(booster_user.id)}
        )
        assert resp.status_code == 409
        base = f"/bot/orders/{order.order_number}"
        assert (await bot_client.post(base + "/start-roll", json={})).status_code == 200
        assert (await bot_client.post(base + "/roll", json={"discord_id": booster_user.discord_id, "role": "tank"})).status_code == 200
        assert (await bot_client.post(base + "/end-roll")).status_code == 200

        await db_session.refresh(order)
        assert order.assembly_timeout_at is not None
        assert order.assembly_timeout_at > before

    async def test_get_order_boosters(
        self, admin_client, db_session, customer_user, booster_user, test_service
    ):
        """GET /orders/{id}/boosters returns boosters with filled/remaining slots."""
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.IN_PROGRESS,
            booster_id=booster_user.id,
            required_boosters=1,
        )
        await _create_test_order_booster(
            db_session, order.id, booster_user.id,
            role=BoosterRole.LEAD, status=OrderBoosterStatus.ACTIVE
        )
        await db_session.commit()

        resp = await admin_client.get(f"/orders/{order.id}/boosters")
        assert resp.status_code == 200, resp.text
        body = resp.json()

        assert body["order_id"] == str(order.id)
        assert body["required_boosters"] == 1
        assert body["filled_slots"] == 1
        assert body["remaining_slots"] == 0
        assert len(body["boosters"]) == 1
        assert body["boosters"][0]["role"] == "lead"
        assert body["boosters"][0]["status"] == "active"

    async def test_order_completion_cascades_to_order_boosters(
        self, admin_client, db_session, customer_user, booster_user, test_service
    ):
        """Completing an order cascades status to COMPLETED on ACTIVE OrderBoosters."""
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.IN_PROGRESS,
            booster_id=booster_user.id,
        )
        ob = await _create_test_order_booster(
            db_session, order.id, booster_user.id,
            role=BoosterRole.LEAD, status=OrderBoosterStatus.ACTIVE
        )
        await db_session.commit()

        resp = await admin_client.post(f"/orders/{order.id}/complete")
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "completed"

        # Re-query to get fresh state
        result = await db_session.execute(
            select(OrderBooster).where(OrderBooster.id == ob.id)
        )
        fetched = result.scalar_one()
        assert fetched.status == OrderBoosterStatus.COMPLETED
        assert fetched.completed_at is not None

    async def test_order_completion_declines_invited_boosters(
        self, admin_client, db_session, customer_user, booster_user, test_service
    ):
        """On completion: ACTIVE/ACCEPTED -> COMPLETED, INVITED -> DECLINED."""
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.IN_PROGRESS,
            booster_id=booster_user.id,
            required_boosters=4,
        )

        # Lead booster: ACTIVE
        ob_lead = await _create_test_order_booster(
            db_session, order.id, booster_user.id,
            role=BoosterRole.LEAD, status=OrderBoosterStatus.ACTIVE
        )

        # Accepted member
        from app.models.user import User, UserRole
        member_accepted = User(
            id=uuid.uuid4(),
            discord_id=f"accepted_{uuid.uuid4().hex[:8]}",
            discord_username="AcceptedMember",
            role=UserRole.BOOSTER,
            roles=["customer", "booster"],
            is_guild_member=True,
            created_at=_utc_now_naive(),
            updated_at=_utc_now_naive(),
        )
        db_session.add(member_accepted)
        await db_session.flush()
        ob_accepted = await _create_test_order_booster(
            db_session, order.id, member_accepted.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.ACCEPTED
        )

        # Invited member (never accepted)
        member_invited = User(
            id=uuid.uuid4(),
            discord_id=f"invited_{uuid.uuid4().hex[:8]}",
            discord_username="InvitedMember",
            role=UserRole.BOOSTER,
            roles=["customer", "booster"],
            is_guild_member=True,
            created_at=_utc_now_naive(),
            updated_at=_utc_now_naive(),
        )
        db_session.add(member_invited)
        await db_session.flush()
        ob_invited = await _create_test_order_booster(
            db_session, order.id, member_invited.id,
            role=BoosterRole.HEALER, status=OrderBoosterStatus.INVITED
        )
        await db_session.commit()

        resp = await admin_client.post(f"/orders/{order.id}/complete")
        assert resp.status_code == 200, resp.text

        # Verify each OrderBooster's terminal state
        for ob_id, expected_status, should_have_completed_at in [
            (ob_lead.id, OrderBoosterStatus.COMPLETED, True),
            (ob_accepted.id, OrderBoosterStatus.COMPLETED, True),
            (ob_invited.id, OrderBoosterStatus.DECLINED, False),
        ]:
            result = await db_session.execute(
                select(OrderBooster).where(OrderBooster.id == ob_id)
            )
            fetched = result.scalar_one()
            assert fetched.status == expected_status, (
                f"OrderBooster {ob_id} expected {expected_status}, got {fetched.status}"
            )
            if should_have_completed_at:
                assert fetched.completed_at is not None
            else:
                # INVITED -> DECLINED: completed_at should NOT be set
                assert fetched.completed_at is None

    async def test_assembly_approve_rejects_when_group_not_full(
        self, admin_client, db_session, customer_user, booster_user, test_service
    ):
        """Assembly approval rejected when check_group_ready returns False."""
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            required_boosters=4,
            assembly_status=AssemblyStatus.READY,
        )
        # Only 1 booster out of 4 required
        await _create_test_order_booster(
            db_session, order.id, booster_user.id,
            role=BoosterRole.LEAD, status=OrderBoosterStatus.ACTIVE
        )
        await db_session.commit()

        resp = await admin_client.post(f"/admin/orders/{order.id}/assembly/approve")
        assert resp.status_code == 400
        assert "not all required booster slots are filled" in resp.json()["detail"]


# ---------------------------------------------------------------------------
# Class 4: TestAdminOrderCreation
# ---------------------------------------------------------------------------


class TestAdminOrderCreation:
    """HTTP integration tests for POST /admin/orders (story 4.1)."""

    # Unique Discord ID counter to avoid collisions across tests
    _discord_counter = 900000000000000000

    @classmethod
    def _next_discord_id(cls) -> str:
        cls._discord_counter += 1
        return str(cls._discord_counter)

    def _order_payload(self, service_id: uuid.UUID, **overrides) -> dict:
        """Build a valid admin order creation payload."""
        payload = {
            "service_id": str(service_id),
            "customer_discord_id": self._next_discord_id(),
            "total_gold": 100000,
            "character_name": "AdminChar",
            "character_realm": "Silvermoon",
            "faction": "horde",
            "region": "eu",
            "required_boosters": 1,
        }
        payload.update(overrides)
        return payload

    async def test_admin_create_single_booster_order(
        self, admin_client, db_session, test_service
    ):
        """POST /admin/orders with required_boosters=1 creates CONFIRMED order, assembly_status=NULL."""
        payload = self._order_payload(test_service.id)
        resp = await admin_client.post("/admin/orders", json=payload)
        assert resp.status_code == 200, resp.text

        body = resp.json()
        assert body["status"] == "confirmed"
        assert body["total_gold"] == 100000
        assert body["gold_paid"] == 100000
        assert body["required_boosters"] == 1
        assert body["assembly_status"] is None
        assert body["order_number"].startswith("WOW-")
        assert body["payout_per_booster"] == 65000  # floor(100000 * 0.65 / 1)
        # verification_code is only in OrderDetailResponse, verify via detail endpoint
        detail = await admin_client.get(f"/orders/{body['id']}")
        assert detail.status_code == 200
        assert detail.json()["verification_code"].startswith("PAY-")

    async def test_admin_create_multi_booster_order(
        self, admin_client, db_session, test_service
    ):
        """POST /admin/orders with required_boosters=5, role_template -> CONFIRMED, assembled after its roll."""
        payload = self._order_payload(
            test_service.id,
            required_boosters=5,
            role_template_override={"tank": 1, "healer": 1, "mdps": 2, "rdps": 1},
        )
        resp = await admin_client.post("/admin/orders", json=payload)
        assert resp.status_code == 200, resp.text

        body = resp.json()
        assert body["status"] == "confirmed"
        assert body["assembly_status"] is None
        assert body["assembly_timeout_at"] is None
        assert body["required_boosters"] == 5
        assert body["role_template_override"] == {"tank": 1, "healer": 1, "mdps": 2, "rdps": 1}
        assert body["payout_per_booster"] == 13000  # floor(100000 * 0.65 / 5)

    async def test_admin_create_order_role_template_validation(
        self, admin_client, test_service
    ):
        """role_template sum != required_boosters -> 422."""
        payload = self._order_payload(
            test_service.id,
            required_boosters=3,
            role_template_override={"tank": 1, "healer": 1},  # sum=2 != 3
        )
        resp = await admin_client.post("/admin/orders", json=payload)
        assert resp.status_code == 422

    async def test_admin_create_order_invalid_roles(
        self, admin_client, test_service
    ):
        """role_template with invalid role keys -> 422."""
        payload = self._order_payload(
            test_service.id,
            required_boosters=2,
            role_template_override={"warrior": 1, "mage": 1},  # invalid roles
        )
        resp = await admin_client.post("/admin/orders", json=payload)
        assert resp.status_code == 422

    async def test_admin_create_order_payout_calculation(
        self, admin_client, test_service
    ):
        """Response includes correct payout_per_booster (integer math)."""
        payload = self._order_payload(
            test_service.id,
            total_gold=77777,
            required_boosters=3,
            role_template_override={"tank": 1, "healer": 1, "mdps": 1},
        )
        resp = await admin_client.post("/admin/orders", json=payload)
        assert resp.status_code == 200, resp.text

        body = resp.json()
        import math
        expected = math.floor((77777 * 0.65) / 3)
        assert body["payout_per_booster"] == expected

    async def test_admin_create_order_non_admin_rejected(
        self, customer_client, test_service
    ):
        """Customer/booster token -> 403."""
        payload = {
            "service_id": str(test_service.id),
            "customer_discord_id": "111222333444555666",
            "total_gold": 50000,
            "character_name": "TestChar",
            "character_realm": "Silvermoon",
            "faction": "horde",
            "region": "eu",
        }
        resp = await customer_client.post("/admin/orders", json=payload)
        assert resp.status_code == 403

    async def test_admin_create_order_invalid_service(
        self, admin_client
    ):
        """Non-existent service_id -> 404."""
        payload = {
            "service_id": str(uuid.uuid4()),
            "customer_discord_id": "111222333444555667",
            "total_gold": 50000,
            "character_name": "TestChar",
            "character_realm": "Silvermoon",
            "faction": "horde",
            "region": "eu",
        }
        resp = await admin_client.post("/admin/orders", json=payload)
        assert resp.status_code == 404

    async def test_admin_create_order_generates_codes(
        self, admin_client, test_service
    ):
        """order_number and verification_code are generated."""
        payload = self._order_payload(test_service.id)
        resp = await admin_client.post("/admin/orders", json=payload)
        assert resp.status_code == 200, resp.text

        body = resp.json()
        assert body["order_number"] is not None
        assert len(body["order_number"]) > 0
        # verification_code is only in OrderDetailResponse
        detail = await admin_client.get(f"/orders/{body['id']}")
        assert detail.status_code == 200
        detail_body = detail.json()
        assert detail_body["verification_code"] is not None
        assert detail_body["verification_code"].startswith("PAY-")
        assert len(detail_body["verification_code"]) == 12  # PAY- + 8 chars

    async def test_admin_create_order_inactive_service_rejected(
        self, admin_client, db_session
    ):
        """Inactive service_id -> 400."""
        inactive_svc = await _create_multi_booster_service(db_session, boosters_required=1)
        inactive_svc.is_active = False
        await db_session.commit()

        payload = self._order_payload(inactive_svc.id)
        resp = await admin_client.post("/admin/orders", json=payload)
        assert resp.status_code == 400
        assert "not available" in resp.json()["detail"].lower()

    async def test_admin_create_order_existing_customer(
        self, admin_client, db_session, customer_user, test_service
    ):
        """Known Discord ID resolves to existing user -> customer_id matches that user."""
        persisted = await db_session.get(User, customer_user.id)
        persisted.discord_id = self._next_discord_id()
        await db_session.commit()
        payload = self._order_payload(
            test_service.id,
            customer_discord_id=persisted.discord_id,
        )
        resp = await admin_client.post("/admin/orders", json=payload)
        assert resp.status_code == 200, resp.text

        order_id = resp.json()["id"]
        result = await db_session.execute(
            select(Order).where(Order.id == uuid.UUID(order_id))
        )
        order = result.scalar_one()
        assert order.customer_id == customer_user.id

    async def test_admin_create_order_new_customer(
        self, admin_client, db_session, admin_user, test_service
    ):
        """Unknown Discord ID creates a new customer -> customer_id is NOT the admin."""
        new_discord_id = self._next_discord_id()
        payload = self._order_payload(
            test_service.id,
            customer_discord_id=new_discord_id,
        )
        resp = await admin_client.post("/admin/orders", json=payload)
        assert resp.status_code == 200, resp.text

        order_id = resp.json()["id"]
        result = await db_session.execute(
            select(Order).where(Order.id == uuid.UUID(order_id))
        )
        order = result.scalar_one()
        # customer_id must NOT be the admin
        assert order.customer_id != admin_user.id

        # Verify the new customer user was created with the right discord_id
        from app.models.user import User
        cust_result = await db_session.execute(
            select(User).where(User.id == order.customer_id)
        )
        customer = cust_result.scalar_one()
        assert customer.discord_id == new_discord_id
        assert customer.role.value == "customer"


# ---------------------------------------------------------------------------
# Class 5: TestAssemblyStateTracking (Story 4.2)
# ---------------------------------------------------------------------------


class TestAssemblyStateTracking:
    """Integration tests for enhanced assembly state tracking (story 4.2).

    Covers: role breakdown, multi-booster RBAC, response filtering,
    auto-transition ASSEMBLING→READY, and bot accept team_members.
    """

    async def _create_multi_booster_order_with_template(
        self,
        db_session,
        customer_id: uuid.UUID,
        service_id: uuid.UUID,
        *,
        required_boosters: int = 4,
        role_template: dict[str, int] | None = None,
    ) -> Order:
        """Create a CONFIRMED order with assembly in ASSEMBLING state and role template."""
        now = _utc_now_naive()
        order = Order(
            id=uuid.uuid4(),
            order_number=_unique_order_number(),
            customer_id=customer_id,
            service_id=service_id,
            status=OrderStatus.CONFIRMED,
            total_gold=100000,
            gold_paid=100000,
            character_name="AssemblyChar",
            character_realm="Silvermoon",
            faction=Faction.HORDE,
            region=Region.EU,
            required_boosters=required_boosters,
            assembly_status=AssemblyStatus.ASSEMBLING,
            role_template_override=role_template,
            verification_code=generate_payment_code(),
            created_at=now,
            updated_at=now,
        )
        db_session.add(order)
        await db_session.flush()
        return order

    async def _create_booster_user(self, db_session, suffix: str) -> "User":
        """Create a unique booster user for test isolation."""
        from app.models.user import User, UserRole
        user = User(
            id=uuid.uuid4(),
            discord_id=f"test_assembly_{suffix}_{uuid.uuid4().hex[:6]}",
            discord_username=f"AssemblyBooster_{suffix}",
            role=UserRole.BOOSTER,
            roles=["customer", "booster"],
            is_guild_member=True,
            is_available=True,
            created_at=_utc_now_naive(),
            updated_at=_utc_now_naive(),
        )
        db_session.add(user)
        await db_session.flush()
        return user

    async def test_assembly_state_includes_role_breakdown(
        self, admin_client, db_session, customer_user, booster_user, test_service
    ):
        """GET /orders/{id}/boosters returns role_breakdown with required/filled per role."""
        role_template = {"tank": 1, "healer": 1, "mdps": 2}
        order = await self._create_multi_booster_order_with_template(
            db_session, customer_user.id, test_service.id,
            required_boosters=4, role_template=role_template,
        )

        # Add a tank booster (ACCEPTED)
        tank_booster = await self._create_booster_user(db_session, "tank")
        await _create_test_order_booster(
            db_session, order.id, tank_booster.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.ACCEPTED,
        )
        await db_session.commit()

        resp = await admin_client.get(f"/orders/{order.id}/boosters")
        assert resp.status_code == 200, resp.text
        body = resp.json()

        assert body["role_breakdown"] is not None
        rb = body["role_breakdown"]

        # Tank: 1 required, 1 filled
        assert rb["tank"]["required"] == 1
        assert rb["tank"]["filled"] == 1
        assert len(rb["tank"]["boosters"]) == 1

        # Healer: 1 required, 0 filled
        assert rb["healer"]["required"] == 1
        assert rb["healer"]["filled"] == 0

        # MDPS: 2 required, 0 filled
        assert rb["mdps"]["required"] == 2
        assert rb["mdps"]["filled"] == 0

    async def test_booster_can_view_own_assembly(
        self, booster_client, db_session, customer_user, booster_user, test_service
    ):
        """Booster with OrderBooster record can access /orders/{id}/boosters."""
        order = await self._create_multi_booster_order_with_template(
            db_session, customer_user.id, test_service.id,
            required_boosters=2, role_template={"tank": 1, "healer": 1},
        )
        await _create_test_order_booster(
            db_session, order.id, booster_user.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.ACCEPTED,
        )
        await db_session.commit()

        resp = await booster_client.get(f"/orders/{order.id}/boosters")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["order_id"] == str(order.id)
        assert body["filled_slots"] == 1

    async def test_booster_cannot_view_other_assembly(
        self, db_session, customer_user, test_service, test_app
    ):
        """Booster without OrderBooster record gets 403."""
        order = await self._create_multi_booster_order_with_template(
            db_session, customer_user.id, test_service.id,
            required_boosters=2, role_template={"tank": 1, "healer": 1},
        )
        # Create a booster NOT in this order
        outsider = await self._create_booster_user(db_session, "outsider")
        await db_session.commit()

        # Create an authenticated client for the outsider
        from app.services.auth import create_access_token
        import httpx
        token = create_access_token({"sub": outsider.discord_id})
        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://localhost",
            headers={"Authorization": f"Bearer {token}"},
        ) as outsider_client:
            resp = await outsider_client.get(f"/orders/{order.id}/boosters")
            assert resp.status_code == 403

    async def test_booster_sees_filtered_response(
        self, booster_client, db_session, customer_user, booster_user, test_service
    ):
        """Booster response hides other boosters' discord_id and payout_amount."""
        order = await self._create_multi_booster_order_with_template(
            db_session, customer_user.id, test_service.id,
            required_boosters=2, role_template={"tank": 1, "healer": 1},
        )
        # Add booster_user as tank
        await _create_test_order_booster(
            db_session, order.id, booster_user.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.ACCEPTED,
            payout_amount=32500,
        )
        # Add another booster as healer
        other_booster = await self._create_booster_user(db_session, "other")
        await _create_test_order_booster(
            db_session, order.id, other_booster.id,
            role=BoosterRole.HEALER, status=OrderBoosterStatus.ACCEPTED,
            payout_amount=32500,
        )
        await db_session.commit()

        resp = await booster_client.get(f"/orders/{order.id}/boosters")
        assert resp.status_code == 200, resp.text
        body = resp.json()

        for b in body["boosters"]:
            if b["booster_id"] == str(booster_user.id):
                # Own record: can see own details
                assert b["payout_amount"] == 32500
            else:
                # Other booster: sensitive fields filtered out
                assert b["booster_discord_username"] is None
                assert b["booster_discord_avatar"] is None
                assert "payout_amount" not in b

        # Verify role_breakdown filtering matches boosters list filtering
        rb = body["role_breakdown"]
        assert rb is not None
        for role_name, role_info in rb.items():
            for sb in role_info["boosters"]:
                if sb["booster_id"] == str(booster_user.id):
                    assert sb["payout_amount"] == 32500
                else:
                    assert sb["discord_username"] is None
                    assert sb["discord_avatar"] is None
                    assert sb["payout_amount"] is None

    async def test_admin_sees_full_response(
        self, admin_client, db_session, customer_user, booster_user, test_service
    ):
        """Admin response includes all booster details including discord_id and payout."""
        order = await self._create_multi_booster_order_with_template(
            db_session, customer_user.id, test_service.id,
            required_boosters=2, role_template={"tank": 1, "healer": 1},
        )
        await _create_test_order_booster(
            db_session, order.id, booster_user.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.ACCEPTED,
            payout_amount=32500,
        )
        other_booster = await self._create_booster_user(db_session, "admin_view")
        await _create_test_order_booster(
            db_session, order.id, other_booster.id,
            role=BoosterRole.HEALER, status=OrderBoosterStatus.ACCEPTED,
            payout_amount=32500,
        )
        await db_session.commit()

        resp = await admin_client.get(f"/orders/{order.id}/boosters")
        assert resp.status_code == 200, resp.text
        body = resp.json()

        # Admin sees ALL booster details — no fields are None due to filtering
        for b in body["boosters"]:
            assert b["payout_amount"] == 32500
            # discord_username should be populated (from User relationship)
            assert b["booster_discord_username"] is not None

        # Verify role_breakdown also shows full details for admin
        rb = body["role_breakdown"]
        assert rb is not None
        for role_name, role_info in rb.items():
            for sb in role_info["boosters"]:
                assert sb["payout_amount"] == 32500
                assert sb["discord_username"] is not None

    async def test_auto_transition_assembling_to_ready(
        self, db_session, customer_user, test_service
    ):
        """Accept enough boosters → assembly_status transitions to READY."""
        order = await self._create_multi_booster_order_with_template(
            db_session, customer_user.id, test_service.id,
            required_boosters=2, role_template={"tank": 1, "healer": 1},
        )

        b1 = await self._create_booster_user(db_session, "auto1")
        ob1 = await _create_test_order_booster(
            db_session, order.id, b1.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.INVITED,
        )
        b2 = await self._create_booster_user(db_session, "auto2")
        ob2 = await _create_test_order_booster(
            db_session, order.id, b2.id,
            role=BoosterRole.HEALER, status=OrderBoosterStatus.INVITED,
        )
        await db_session.commit()

        svc = AssemblyService()

        # Accept first — should still be ASSEMBLING
        await svc.accept_invitation(db_session, ob1)
        await db_session.flush()
        await db_session.refresh(order)
        assert order.assembly_status == AssemblyStatus.ASSEMBLING

        # Accept second — should auto-transition to READY
        await svc.accept_invitation(db_session, ob2)
        await db_session.flush()
        await db_session.refresh(order)
        assert order.assembly_status == AssemblyStatus.READY

    async def test_bot_accept_returns_team_members_on_ready(
        self, db_session, customer_user, test_service, test_app
    ):
        """Bot accept returns team_members list when group_ready=true."""
        order = await self._create_multi_booster_order_with_template(
            db_session, customer_user.id, test_service.id,
            required_boosters=2, role_template={"tank": 1, "healer": 1},
        )

        b1 = await self._create_booster_user(db_session, "bot1")
        ob1 = await _create_test_order_booster(
            db_session, order.id, b1.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.ACCEPTED,
        )
        b2 = await self._create_booster_user(db_session, "bot2")
        ob2 = await _create_test_order_booster(
            db_session, order.id, b2.id,
            role=BoosterRole.HEALER, status=OrderBoosterStatus.INVITED,
        )
        await db_session.commit()

        # Call bot accept endpoint for ob2
        from app.config import get_settings
        import httpx
        settings = get_settings()
        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://localhost",
            headers={"X-Bot-Key": settings.bot_api_key},
        ) as bot_client:
            resp = await bot_client.post(f"/bot/assembly/accept/{ob2.id}")
            assert resp.status_code == 200, resp.text
            body = resp.json()

            assert body["group_ready"] is True
            assert body["assembly_status"] == "ready"
            assert "team_members" in body
            # Both boosters' discord_ids should be in team_members
            assert b1.discord_id in body["team_members"]
            assert b2.discord_id in body["team_members"]

    async def test_role_breakdown_updates_on_acceptance(
        self, admin_client, db_session, customer_user, test_service
    ):
        """Role breakdown reflects correct filled count after booster acceptance."""
        role_template = {"tank": 1, "healer": 1, "mdps": 2}
        order = await self._create_multi_booster_order_with_template(
            db_session, customer_user.id, test_service.id,
            required_boosters=4, role_template=role_template,
        )

        # Add 1 tank (ACCEPTED) and 1 mdps (ACCEPTED)
        tank = await self._create_booster_user(db_session, "rb_tank")
        await _create_test_order_booster(
            db_session, order.id, tank.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.ACCEPTED,
        )
        mdps1 = await self._create_booster_user(db_session, "rb_mdps1")
        await _create_test_order_booster(
            db_session, order.id, mdps1.id,
            role=BoosterRole.MDPS, status=OrderBoosterStatus.ACCEPTED,
        )
        # 1 healer still INVITED (not filled)
        healer = await self._create_booster_user(db_session, "rb_healer")
        await _create_test_order_booster(
            db_session, order.id, healer.id,
            role=BoosterRole.HEALER, status=OrderBoosterStatus.INVITED,
        )
        await db_session.commit()

        resp = await admin_client.get(f"/orders/{order.id}/boosters")
        assert resp.status_code == 200, resp.text
        body = resp.json()

        rb = body["role_breakdown"]
        assert rb["tank"]["required"] == 1
        assert rb["tank"]["filled"] == 1
        assert rb["healer"]["required"] == 1
        assert rb["healer"]["filled"] == 0  # INVITED doesn't count as filled
        assert rb["mdps"]["required"] == 2
        assert rb["mdps"]["filled"] == 1  # 1 of 2 filled

    async def test_no_role_template_returns_null_breakdown(
        self, admin_client, db_session, customer_user, booster_user, test_service
    ):
        """Orders without role_template_override return role_breakdown=None."""
        order = await self._create_multi_booster_order_with_template(
            db_session, customer_user.id, test_service.id,
            required_boosters=2, role_template=None,
        )
        await _create_test_order_booster(
            db_session, order.id, booster_user.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.ACCEPTED,
        )
        await db_session.commit()

        resp = await admin_client.get(f"/orders/{order.id}/boosters")
        assert resp.status_code == 200, resp.text
        body = resp.json()

        assert body["role_breakdown"] is None
        assert body["filled_slots"] == 1
        assert body["remaining_slots"] == 1
        assert len(body["boosters"]) == 1


# ---------------------------------------------------------------------------
# Class 6: TestEnrichedInviteEndpoint
# ---------------------------------------------------------------------------


class TestEnrichedInviteEndpoint:
    """Tests for the enriched POST /bot/orders/{order_number}/invite endpoint.

    Covers explicit role assignments, auto-role-assignment, payout calculation,
    order_context, invalid roles, filled roles, and skip-filled logic.
    """

    async def _create_assembling_order(
        self,
        db_session,
        customer_id: uuid.UUID,
        service_id: uuid.UUID,
        *,
        required_boosters: int = 4,
        role_template: dict[str, int] | None = None,
        total_gold: int = 100000,
    ) -> Order:
        """Create a CONFIRMED order in ASSEMBLING state with optional role template."""
        from datetime import timedelta
        now = _utc_now_naive()
        order = Order(
            id=uuid.uuid4(),
            order_number=_unique_order_number(),
            customer_id=customer_id,
            service_id=service_id,
            status=OrderStatus.CONFIRMED,
            total_gold=total_gold,
            gold_paid=total_gold,
            character_name="TestChar",
            character_realm="Silvermoon",
            faction=Faction.HORDE,
            region=Region.EU,
            required_boosters=required_boosters,
            assembly_status=AssemblyStatus.ASSEMBLING,
            assembly_timeout_at=now + timedelta(minutes=60),
            role_template_override=role_template,
            verification_code=generate_payment_code(),
            created_at=now,
            updated_at=now,
        )
        db_session.add(order)
        await db_session.flush()
        return order

    async def _create_booster(self, db_session, suffix: str) -> User:
        """Create a unique booster user for test isolation."""
        user = User(
            id=uuid.uuid4(),
            discord_id=f"enr_inv_{suffix}_{uuid.uuid4().hex[:6]}",
            discord_username=f"EnrInv_{suffix}",
            role=UserRole.BOOSTER,
            roles=["customer", "booster"],
            is_guild_member=True,
            is_available=True,
            created_at=_utc_now_naive(),
            updated_at=_utc_now_naive(),
        )
        db_session.add(user)
        await db_session.flush()
        return user

    async def _bot_invite(self, test_app, order_number, discord_ids, roles=None):
        """Send a bot invite request and return (status_code, body)."""
        import httpx
        from app.config import get_settings
        settings = get_settings()
        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://localhost",
            headers={"X-Bot-Key": settings.bot_api_key},
        ) as bot_client:
            payload = {"booster_discord_ids": discord_ids}
            if roles is not None:
                payload["roles"] = roles
            resp = await bot_client.post(
                f"/bot/orders/{order_number}/invite",
                json=payload,
            )
            return resp.status_code, resp.json()

    async def test_invite_with_explicit_roles(
        self, test_app, db_session, customer_user, test_service,
    ):
        """Invite with explicit roles dict assigns correct role per booster."""
        order = await self._create_assembling_order(
            db_session, customer_user.id, test_service.id,
            role_template={"tank": 1, "healer": 1, "mdps": 2},
        )
        b1 = await _create_test_booster(db_session, "expl_tank")
        b2 = await _create_test_booster(db_session, "expl_healer")
        await db_session.commit()

        roles = {b1.discord_id: "tank", b2.discord_id: "healer"}
        status, body = await self._bot_invite(
            test_app, order.order_number,
            [b1.discord_id, b2.discord_id], roles=roles,
        )
        assert status == 200, body
        assert len(body["invited"]) == 2
        assert len(body["errors"]) == 0

        inv_map = {inv["discord_id"]: inv for inv in body["invited"]}
        assert inv_map[b1.discord_id]["role"] == "tank"
        assert inv_map[b2.discord_id]["role"] == "healer"

    async def test_invite_auto_assigns_roles_from_template(
        self, test_app, db_session, customer_user, test_service,
    ):
        """Invite without roles auto-assigns from role_template_override unfilled slots."""
        order = await self._create_assembling_order(
            db_session, customer_user.id, test_service.id,
            role_template={"tank": 1, "healer": 1, "mdps": 2},
        )
        b1 = await _create_test_booster(db_session, "auto_1")
        b2 = await _create_test_booster(db_session, "auto_2")
        await db_session.commit()

        status, body = await self._bot_invite(
            test_app, order.order_number,
            [b1.discord_id, b2.discord_id],
        )
        assert status == 200, body
        assert len(body["invited"]) == 2

        # Should auto-assign first unfilled: tank, then healer
        assert body["invited"][0]["role"] == "tank"
        assert body["invited"][1]["role"] == "healer"

    async def test_invite_auto_assign_defaults_to_mdps_no_template(
        self, test_app, db_session, customer_user, test_service,
    ):
        """Without role_template_override, role defaults to MDPS (backward compat)."""
        order = await self._create_assembling_order(
            db_session, customer_user.id, test_service.id,
            required_boosters=3, role_template=None,
        )
        b1 = await _create_test_booster(db_session, "notempl")
        await db_session.commit()

        status, body = await self._bot_invite(
            test_app, order.order_number, [b1.discord_id],
        )
        assert status == 200, body
        assert len(body["invited"]) == 1
        assert body["invited"][0]["role"] == "mdps"

    async def test_invite_response_includes_payout(
        self, test_app, db_session, customer_user, test_service,
    ):
        """Response includes payout_per_booster with correct integer math."""
        total_gold = 100000
        required = 4
        order = await self._create_assembling_order(
            db_session, customer_user.id, test_service.id,
            required_boosters=required, total_gold=total_gold,
        )
        b1 = await _create_test_booster(db_session, "payout")
        await db_session.commit()

        status, body = await self._bot_invite(
            test_app, order.order_number, [b1.discord_id],
        )
        assert status == 200, body
        from app.config import get_settings
        rate_bp = get_settings().booster_earnings_rate_bp
        expected_payout = estimate_payout_per_booster(total_gold, required, rate_bp)
        assert body["invited"][0]["payout_per_booster"] == expected_payout
        # Verify integer math: 100000 * 6500 // 10000 // 4 = 65000 // 4 = 16250
        assert expected_payout == 16250

    async def test_invite_response_includes_order_context(
        self, test_app, db_session, customer_user, test_service,
    ):
        """Response includes order_context with service, gold, boosters, and breakdown."""
        role_template = {"tank": 1, "healer": 1, "mdps": 2}
        order = await self._create_assembling_order(
            db_session, customer_user.id, test_service.id,
            required_boosters=4, role_template=role_template,
        )
        b1 = await _create_test_booster(db_session, "ctx")
        await db_session.commit()

        status, body = await self._bot_invite(
            test_app, order.order_number, [b1.discord_id],
        )
        assert status == 200, body
        ctx = body["order_context"]
        assert ctx["total_gold"] == order.total_gold
        assert ctx["required_boosters"] == 4
        assert ctx["service_name"] is not None
        assert ctx["character_name"] == "TestChar"
        assert ctx["character_realm"] == "Silvermoon"
        assert ctx["region"] is not None

        # role_breakdown should have the template roles
        rb = ctx["role_breakdown"]
        assert rb is not None
        assert "tank" in rb
        assert rb["tank"]["required"] == 1
        assert "healer" in rb
        assert "mdps" in rb
        assert rb["mdps"]["required"] == 2

        # notes and estimated_minutes are present in order_context
        assert "notes" in ctx
        assert "estimated_minutes" in ctx

    async def test_invite_lead_role_rejected(
        self, test_app, db_session, customer_user, test_service,
    ):
        """LEAD role is a valid BoosterRole but prohibited for invitations."""
        order = await self._create_assembling_order(
            db_session, customer_user.id, test_service.id,
        )
        b1 = await _create_test_booster(db_session, "leadrole")
        await db_session.commit()

        roles = {b1.discord_id: "lead"}
        status, body = await self._bot_invite(
            test_app, order.order_number, [b1.discord_id], roles=roles,
        )
        assert status == 422
        assert "LEAD" in body["detail"] or "Cannot assign LEAD" in body["detail"]

    async def test_invite_invalid_role_rejected(
        self, test_app, db_session, customer_user, test_service,
    ):
        """Invalid role value in roles dict returns 422."""
        order = await self._create_assembling_order(
            db_session, customer_user.id, test_service.id,
        )
        b1 = await _create_test_booster(db_session, "badrole")
        await db_session.commit()

        roles = {b1.discord_id: "wizard"}
        status, body = await self._bot_invite(
            test_app, order.order_number, [b1.discord_id], roles=roles,
        )
        assert status == 422

    async def test_invite_no_unfilled_roles_returns_error(
        self, test_app, db_session, customer_user, test_service,
    ):
        """When all template roles are filled, additional invites return per-booster error."""
        order = await self._create_assembling_order(
            db_session, customer_user.id, test_service.id,
            required_boosters=2, role_template={"tank": 1, "healer": 1},
        )
        # Fill both template slots with INVITED boosters
        existing1 = await _create_test_booster(db_session, "filled1")
        ob1 = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=existing1.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.INVITED,
            invited_at=_utc_now_naive(),
        )
        db_session.add(ob1)
        existing2 = await _create_test_booster(db_session, "filled2")
        ob2 = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=existing2.id,
            role=BoosterRole.HEALER, status=OrderBoosterStatus.INVITED,
            invited_at=_utc_now_naive(),
        )
        db_session.add(ob2)
        await db_session.flush()

        # Try to invite a third booster — no unfilled roles
        extra = await _create_test_booster(db_session, "extra")
        await db_session.commit()

        status, body = await self._bot_invite(
            test_app, order.order_number, [extra.discord_id],
        )
        assert status == 200, body
        assert len(body["invited"]) == 0
        assert len(body["errors"]) == 1
        assert "No unfilled roles" in body["errors"][0]["error"]

    async def test_invite_auto_assign_skips_filled_roles(
        self, test_app, db_session, customer_user, test_service,
    ):
        """Auto-assignment skips roles already filled by INVITED/ACCEPTED boosters."""
        order = await self._create_assembling_order(
            db_session, customer_user.id, test_service.id,
            required_boosters=4, role_template={"tank": 1, "healer": 1, "mdps": 2},
        )
        # Pre-fill tank slot with an ACCEPTED booster
        tank_booster = await _create_test_booster(db_session, "prefill_tank")
        ob = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=tank_booster.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.ACCEPTED,
            invited_at=_utc_now_naive(), accepted_at=_utc_now_naive(),
        )
        db_session.add(ob)
        await db_session.flush()

        # Invite a new booster — should skip tank (filled) and assign healer
        new_booster = await _create_test_booster(db_session, "newb")
        await db_session.commit()

        status, body = await self._bot_invite(
            test_app, order.order_number, [new_booster.discord_id],
        )
        assert status == 200, body
        assert len(body["invited"]) == 1
        # Tank is filled, so should auto-assign healer (next unfilled)
        assert body["invited"][0]["role"] == "healer"


# ---------------------------------------------------------------------------
# Class: TestAcceptDeclineEnhanced (story 4.4)
# ---------------------------------------------------------------------------


class TestAcceptDeclineEnhanced:
    """Tests for enriched accept/decline endpoint responses and role capacity checks.

    Covers: enriched accept response fields, role capacity validation with 409,
    expired 400, already-processed 409, flat group capacity skip,
    decline already-declined 400, and group_ready role_breakdown.
    """

    async def _create_booster(self, db_session, suffix: str) -> "User":
        """Create a unique booster user for test isolation."""
        user = User(
            id=uuid.uuid4(),
            discord_id=f"test_ade_{suffix}_{uuid.uuid4().hex[:6]}",
            discord_username=f"ADE_Booster_{suffix}",
            role=UserRole.BOOSTER,
            roles=["customer", "booster"],
            is_guild_member=True,
            is_available=True,
            created_at=_utc_now_naive(),
            updated_at=_utc_now_naive(),
        )
        db_session.add(user)
        await db_session.flush()
        return user

    async def _create_order(
        self,
        db_session,
        customer_id: uuid.UUID,
        service_id: uuid.UUID,
        *,
        required_boosters: int = 2,
        role_template: dict[str, int] | None = None,
    ) -> Order:
        """Create a CONFIRMED order in ASSEMBLING state."""
        now = _utc_now_naive()
        order = Order(
            id=uuid.uuid4(),
            order_number=_unique_order_number(),
            customer_id=customer_id,
            service_id=service_id,
            status=OrderStatus.CONFIRMED,
            total_gold=100000,
            gold_paid=100000,
            character_name="ADEChar",
            character_realm="Silvermoon",
            faction=Faction.HORDE,
            region=Region.EU,
            required_boosters=required_boosters,
            assembly_status=AssemblyStatus.ASSEMBLING,
            role_template_override=role_template,
            verification_code=generate_payment_code(),
            created_at=now,
            updated_at=now,
        )
        db_session.add(order)
        await db_session.flush()
        return order

    async def _bot_post(self, test_app, path: str):
        """POST to a bot endpoint and return (status_code, json_body)."""
        import httpx
        from app.config import get_settings
        settings = get_settings()
        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://localhost",
            headers={"X-Bot-Key": settings.bot_api_key},
        ) as client:
            resp = await client.post(path)
            return resp.status_code, resp.json()

    async def _bot_accept(self, test_app, ob_id: uuid.UUID):
        """Call bot accept endpoint."""
        return await self._bot_post(test_app, f"/bot/assembly/accept/{ob_id}")

    async def _bot_decline(self, test_app, ob_id: uuid.UUID):
        """Call bot decline endpoint."""
        return await self._bot_post(test_app, f"/bot/assembly/decline/{ob_id}")

    async def test_accept_enriched_response(
        self, test_app, db_session, customer_user, test_service,
    ):
        """Accept returns role, filled_slots, required_boosters, payout_per_booster, role_breakdown, service_name."""
        order = await self._create_order(
            db_session, customer_user.id, test_service.id,
            required_boosters=2, role_template={"tank": 1, "healer": 1},
        )
        booster = await _create_test_booster(db_session, "enrich")
        ob = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=booster.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.INVITED,
            invited_at=_utc_now_naive(),
            invitation_expires_at=_utc_now_naive() + timedelta(hours=1),
        )
        db_session.add(ob)
        await db_session.commit()

        status_code, body = await self._bot_accept(test_app, ob.id)
        assert status_code == 200, body

        assert body["role"] == "tank"
        assert body["filled_slots"] == 1
        assert body["required_boosters"] == 2
        from app.config import get_settings
        assert body["payout_per_booster"] == estimate_payout_per_booster(100000, 2, get_settings().booster_earnings_rate_bp)
        assert body["service_name"] == test_service.name
        assert "role_breakdown" in body
        assert body["role_breakdown"]["tank"]["filled"] == 1
        assert body["role_breakdown"]["healer"]["filled"] == 0

    async def test_accept_role_filled_returns_409(
        self, test_app, db_session, customer_user, test_service,
    ):
        """When role is fully filled by other ACCEPTED boosters, returns 409 with available_slots."""
        order = await self._create_order(
            db_session, customer_user.id, test_service.id,
            required_boosters=2, role_template={"tank": 1, "healer": 1},
        )
        # Fill the tank slot
        b1 = await _create_test_booster(db_session, "fill_tank")
        ob1 = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=b1.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.ACCEPTED,
            invited_at=_utc_now_naive(), accepted_at=_utc_now_naive(),
        )
        db_session.add(ob1)

        # Invite another booster for the same tank role
        b2 = await _create_test_booster(db_session, "dup_tank")
        ob2 = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=b2.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.INVITED,
            invited_at=_utc_now_naive(),
            invitation_expires_at=_utc_now_naive() + timedelta(hours=1),
        )
        db_session.add(ob2)
        await db_session.commit()

        status_code, body = await self._bot_accept(test_app, ob2.id)
        assert status_code == 409
        assert "fully filled" in body["detail"]["message"]
        assert "available_slots" in body["detail"]
        # Healer should be available
        available_roles = [s["role"] for s in body["detail"]["available_slots"]]
        assert "healer" in available_roles

    async def test_accept_expired_returns_400(
        self, test_app, db_session, customer_user, test_service,
    ):
        """Expired invitation returns 400 with specific message."""
        order = await self._create_order(
            db_session, customer_user.id, test_service.id,
            required_boosters=2, role_template={"tank": 1, "healer": 1},
        )
        booster = await _create_test_booster(db_session, "expired")
        ob = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=booster.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.INVITED,
            invited_at=_utc_now_naive(),
            invitation_expires_at=_utc_now_naive() - timedelta(hours=1),
        )
        db_session.add(ob)
        await db_session.commit()

        status_code, body = await self._bot_accept(test_app, ob.id)
        assert status_code == 400
        assert "expired" in body["detail"]["message"].lower()
        assert body["detail"]["order_number"] == order.order_number

    async def test_accept_already_accepted_returns_409(
        self, test_app, db_session, customer_user, test_service,
    ):
        """OrderBooster already ACCEPTED returns 409 with specific message."""
        order = await self._create_order(
            db_session, customer_user.id, test_service.id,
            required_boosters=2, role_template={"tank": 1, "healer": 1},
        )
        booster = await _create_test_booster(db_session, "already_acc")
        ob = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=booster.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.ACCEPTED,
            invited_at=_utc_now_naive(), accepted_at=_utc_now_naive(),
        )
        db_session.add(ob)
        await db_session.commit()

        status_code, body = await self._bot_accept(test_app, ob.id)
        assert status_code == 409
        assert "Cannot accept" in body["detail"]["message"]

    async def test_accept_all_roles_filled_empty_available(
        self, test_app, db_session, customer_user, test_service,
    ):
        """When ALL template roles are filled, 409 has available_slots: []."""
        order = await self._create_order(
            db_session, customer_user.id, test_service.id,
            required_boosters=2, role_template={"tank": 1, "healer": 1},
        )
        # Fill both roles
        b1 = await _create_test_booster(db_session, "all_tank")
        ob1 = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=b1.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.ACCEPTED,
            invited_at=_utc_now_naive(), accepted_at=_utc_now_naive(),
        )
        b2 = await _create_test_booster(db_session, "all_healer")
        ob2 = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=b2.id,
            role=BoosterRole.HEALER, status=OrderBoosterStatus.ACCEPTED,
            invited_at=_utc_now_naive(), accepted_at=_utc_now_naive(),
        )
        db_session.add_all([ob1, ob2])

        # Third booster invited as tank (already filled)
        b3 = await _create_test_booster(db_session, "all_extra")
        ob3 = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=b3.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.INVITED,
            invited_at=_utc_now_naive(),
            invitation_expires_at=_utc_now_naive() + timedelta(hours=1),
        )
        db_session.add(ob3)
        await db_session.commit()

        status_code, body = await self._bot_accept(test_app, ob3.id)
        assert status_code == 409
        assert body["detail"]["available_slots"] == []

    async def test_accept_flat_group_no_capacity_check(
        self, test_app, db_session, customer_user, test_service,
    ):
        """Order without role_template_override allows accept (flat group, no role capacity check)."""
        order = await self._create_order(
            db_session, customer_user.id, test_service.id,
            required_boosters=3, role_template=None,
        )
        # Accept multiple boosters for the same default role
        b1 = await _create_test_booster(db_session, "flat1")
        ob1 = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=b1.id,
            role=BoosterRole.MDPS, status=OrderBoosterStatus.ACCEPTED,
            invited_at=_utc_now_naive(), accepted_at=_utc_now_naive(),
        )
        b2 = await _create_test_booster(db_session, "flat2")
        ob2 = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=b2.id,
            role=BoosterRole.MDPS, status=OrderBoosterStatus.INVITED,
            invited_at=_utc_now_naive(),
            invitation_expires_at=_utc_now_naive() + timedelta(hours=1),
        )
        db_session.add_all([ob1, ob2])
        await db_session.commit()

        status_code, body = await self._bot_accept(test_app, ob2.id)
        assert status_code == 200
        assert body["role"] == "mdps"
        assert body["role_breakdown"] is None  # No template → None

    async def test_decline_already_declined_returns_400(
        self, test_app, db_session, customer_user, test_service,
    ):
        """Declining an already-declined invitation returns 400 with specific message."""
        order = await self._create_order(
            db_session, customer_user.id, test_service.id,
            required_boosters=2, role_template={"tank": 1, "healer": 1},
        )
        booster = await _create_test_booster(db_session, "decl_twice")
        ob = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=booster.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.DECLINED,
            invited_at=_utc_now_naive(),
        )
        db_session.add(ob)
        await db_session.commit()

        status_code, body = await self._bot_decline(test_app, ob.id)
        assert status_code == 400
        assert "Cannot decline" in body["detail"]["message"]

    async def test_accept_group_ready_includes_role_breakdown(
        self, test_app, db_session, customer_user, test_service,
    ):
        """When accept triggers group_ready=true, response includes team_members, role_breakdown."""
        order = await self._create_order(
            db_session, customer_user.id, test_service.id,
            required_boosters=2, role_template={"tank": 1, "healer": 1},
        )
        # Fill one slot already
        b1 = await _create_test_booster(db_session, "ready_tank")
        ob1 = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=b1.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.ACCEPTED,
            invited_at=_utc_now_naive(), accepted_at=_utc_now_naive(),
        )
        db_session.add(ob1)

        # Invite healer — accepting this should complete the group
        b2 = await _create_test_booster(db_session, "ready_healer")
        ob2 = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=b2.id,
            role=BoosterRole.HEALER, status=OrderBoosterStatus.INVITED,
            invited_at=_utc_now_naive(),
            invitation_expires_at=_utc_now_naive() + timedelta(hours=1),
        )
        db_session.add(ob2)
        await db_session.commit()

        status_code, body = await self._bot_accept(test_app, ob2.id)
        assert status_code == 200
        assert body["group_ready"] is True
        assert body["filled_slots"] == body["required_boosters"]
        assert len(body["team_members"]) == 2
        assert body["role_breakdown"]["tank"]["filled"] == 1
        assert body["role_breakdown"]["healer"]["filled"] == 1


# ---------------------------------------------------------------------------
# Class: TestWebSocketBroadcasts
# ---------------------------------------------------------------------------


class TestWebSocketBroadcasts:
    """Verify assembly mutation endpoints fire WebSocket broadcasts."""

    async def _create_order(
        self, db_session, customer_id, service_id,
        *, required_boosters=2, role_template=None,
    ) -> Order:
        now = _utc_now_naive()
        order = Order(
            id=uuid.uuid4(),
            order_number=_unique_order_number(),
            customer_id=customer_id,
            service_id=service_id,
            status=OrderStatus.CONFIRMED,
            total_gold=100000,
            gold_paid=0,
            character_name="WSTestChar",
            character_realm="Silvermoon",
            faction=Faction.HORDE,
            region=Region.EU,
            required_boosters=required_boosters,
            assembly_status=AssemblyStatus.ASSEMBLING,
            role_template_override=role_template,
            verification_code=generate_payment_code(),
            created_at=now,
            updated_at=now,
        )
        db_session.add(order)
        await db_session.flush()
        return order

    async def _bot_post(self, test_app, path: str):
        import httpx
        from app.config import get_settings
        settings = get_settings()
        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://localhost",
            headers={"X-Bot-Key": settings.bot_api_key},
        ) as client:
            resp = await client.post(path)
            return resp.status_code, resp.json()

    async def test_accept_broadcasts_order_update(
        self, test_app, db_session, customer_user, test_service,
    ):
        """Accept endpoint triggers WebSocket notification with correct IDs."""
        from unittest.mock import AsyncMock, patch

        order = await self._create_order(
            db_session, customer_user.id, test_service.id,
            required_boosters=2, role_template={"tank": 1, "healer": 1},
        )
        booster = await _create_test_booster(db_session, "ws_accept")
        ob = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=booster.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.INVITED,
            invited_at=_utc_now_naive(),
            invitation_expires_at=_utc_now_naive() + timedelta(hours=1),
        )
        db_session.add(ob)
        await db_session.commit()

        mock_manager = AsyncMock()
        with patch("app.routers.bot.manager", mock_manager):
            status_code, body = await self._bot_post(
                test_app, f"/bot/assembly/accept/{ob.id}",
            )

        assert status_code == 200, body
        mock_manager.notify_order_update.assert_called_once()
        call_args = mock_manager.notify_order_update.call_args
        assert call_args[0][0]["order_id"] == str(order.id)
        assert call_args[0][1] == str(customer_user.id)

    async def test_decline_broadcasts_order_update(
        self, test_app, db_session, customer_user, test_service,
    ):
        """Decline endpoint triggers WebSocket notification."""
        from unittest.mock import AsyncMock, patch

        order = await self._create_order(
            db_session, customer_user.id, test_service.id,
            required_boosters=2, role_template={"tank": 1, "healer": 1},
        )
        booster = await _create_test_booster(db_session, "ws_decline")
        ob = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=booster.id,
            role=BoosterRole.HEALER, status=OrderBoosterStatus.INVITED,
            invited_at=_utc_now_naive(),
            invitation_expires_at=_utc_now_naive() + timedelta(hours=1),
        )
        db_session.add(ob)
        await db_session.commit()

        mock_manager = AsyncMock()
        with patch("app.routers.bot.manager", mock_manager):
            status_code, body = await self._bot_post(
                test_app, f"/bot/assembly/decline/{ob.id}",
            )

        assert status_code == 200, body
        mock_manager.notify_order_update.assert_called_once()
        call_args = mock_manager.notify_order_update.call_args
        assert call_args[0][0]["order_id"] == str(order.id)
        assert call_args[0][1] == str(customer_user.id)

    async def test_leave_broadcasts_order_update(
        self, test_app, db_session, customer_user, test_service,
    ):
        """Leave endpoint triggers WebSocket notification."""
        from unittest.mock import AsyncMock, patch

        order = await self._create_order(
            db_session, customer_user.id, test_service.id,
            required_boosters=2, role_template={"tank": 1, "healer": 1},
        )
        booster = await _create_test_booster(db_session, "ws_leave")
        ob = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=booster.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.ACCEPTED,
            invited_at=_utc_now_naive(), accepted_at=_utc_now_naive(),
        )
        db_session.add(ob)
        await db_session.commit()

        mock_manager = AsyncMock()
        with patch("app.routers.bot.manager", mock_manager):
            status_code, body = await self._bot_post(
                test_app, f"/bot/assembly/leave/{ob.id}",
            )

        assert status_code == 200, body
        mock_manager.notify_order_update.assert_called_once()
        call_args = mock_manager.notify_order_update.call_args
        assert call_args[0][0]["order_id"] == str(order.id)
        assert call_args[0][1] == str(customer_user.id)

    async def test_expire_broadcasts_order_update(
        self, test_app, db_session, customer_user, test_service,
    ):
        """Expire endpoint triggers WebSocket notification."""
        from unittest.mock import AsyncMock, patch

        order = await self._create_order(
            db_session, customer_user.id, test_service.id,
            required_boosters=2, role_template={"tank": 1, "healer": 1},
        )
        booster = await _create_test_booster(db_session, "ws_expire")
        ob = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=booster.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.INVITED,
            invited_at=_utc_now_naive(),
            invitation_expires_at=_utc_now_naive() + timedelta(hours=1),
        )
        db_session.add(ob)
        await db_session.commit()

        mock_manager = AsyncMock()
        with patch("app.routers.bot.manager", mock_manager):
            status_code, body = await self._bot_post(
                test_app, f"/bot/assembly/expire/{ob.id}",
            )

        assert status_code == 200, body
        mock_manager.notify_order_update.assert_called_once()
        call_args = mock_manager.notify_order_update.call_args
        assert call_args[0][0]["order_id"] == str(order.id)
        assert call_args[0][1] == str(customer_user.id)

    async def test_start_broadcasts_order_update(
        self, test_app, db_session, customer_user, test_service,
    ):
        """Start endpoint triggers WebSocket notification."""
        from unittest.mock import AsyncMock, patch

        order = await self._create_order(
            db_session, customer_user.id, test_service.id,
            required_boosters=2, role_template={"lead": 1, "tank": 1},
        )
        # Set order to READY (required by start_order)
        order.assembly_status = AssemblyStatus.READY

        lead = await _create_test_booster(db_session, "ws_start_lead")
        ob_lead = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=lead.id,
            role=BoosterRole.LEAD, status=OrderBoosterStatus.ACCEPTED,
            invited_at=_utc_now_naive(), accepted_at=_utc_now_naive(),
        )
        db_session.add(ob_lead)

        tank = await _create_test_booster(db_session, "ws_start_tank")
        ob_tank = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=tank.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.ACCEPTED,
            invited_at=_utc_now_naive(), accepted_at=_utc_now_naive(),
        )
        db_session.add(ob_tank)
        await db_session.commit()

        mock_manager = AsyncMock()
        with patch("app.routers.bot.manager", mock_manager):
            import httpx
            from app.config import get_settings
            settings = get_settings()
            transport = httpx.ASGITransport(app=test_app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://localhost",
                headers={"X-Bot-Key": settings.bot_api_key},
            ) as client:
                resp = await client.post(
                    f"/bot/orders/{order.order_number}/start",
                    json={"lead_discord_id": lead.discord_id},
                )
                status_code = resp.status_code
                body = resp.json()

        assert status_code == 200, body
        mock_manager.notify_order_update.assert_called_once()
        call_args = mock_manager.notify_order_update.call_args
        assert call_args[0][0]["order_id"] == str(order.id)
        assert call_args[0][1] == str(customer_user.id)


# ---------------------------------------------------------------------------
# Class: TestAdminRemoveBooster
# ---------------------------------------------------------------------------


class TestAdminRemoveBooster:
    """Tests for DELETE /admin/orders/{order_id}/boosters/{booster_id}."""

    async def test_remove_booster_success(
        self, admin_client, db_session, customer_user, test_service,
    ):
        """Successfully remove a non-lead booster, reverting READY to ASSEMBLING."""
        from unittest.mock import AsyncMock, patch

        now = _utc_now_naive()
        order = Order(
            id=uuid.uuid4(),
            order_number=_unique_order_number(),
            customer_id=customer_user.id,
            service_id=test_service.id,
            status=OrderStatus.CONFIRMED,
            total_gold=100000,
            gold_paid=0,
            character_name="RmTestChar",
            character_realm="Silvermoon",
            faction=Faction.HORDE,
            region=Region.EU,
            required_boosters=2,
            assembly_status=AssemblyStatus.READY,
            verification_code=generate_payment_code(),
            created_at=now,
            updated_at=now,
        )
        db_session.add(order)

        lead = await _create_test_booster(db_session, "rm_lead")
        ob_lead = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=lead.id,
            role=BoosterRole.LEAD, status=OrderBoosterStatus.ACCEPTED,
            invited_at=now, accepted_at=now,
        )
        db_session.add(ob_lead)

        tank = await _create_test_booster(db_session, "rm_tank")
        ob_tank = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=tank.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.ACCEPTED,
            invited_at=now, accepted_at=now,
        )
        db_session.add(ob_tank)
        await db_session.commit()

        mock_manager = AsyncMock()
        with patch("app.routers.admin.orders.manager", mock_manager):
            resp = await admin_client.delete(
                f"/admin/orders/{order.id}/boosters/{tank.id}"
            )

        assert resp.status_code == 200
        body = resp.json()
        assert body["message"] == "Booster removed"
        assert body["assembly_status"] == "assembling"

        mock_manager.notify_order_update.assert_called_once()

    async def test_remove_lead_returns_400(
        self, admin_client, db_session, customer_user, test_service,
    ):
        """Removing the lead booster returns 400."""
        now = _utc_now_naive()
        order = Order(
            id=uuid.uuid4(),
            order_number=_unique_order_number(),
            customer_id=customer_user.id,
            service_id=test_service.id,
            status=OrderStatus.CONFIRMED,
            total_gold=100000,
            gold_paid=0,
            character_name="RmLeadChar",
            character_realm="Silvermoon",
            faction=Faction.HORDE,
            region=Region.EU,
            required_boosters=2,
            assembly_status=AssemblyStatus.ASSEMBLING,
            verification_code=generate_payment_code(),
            created_at=now,
            updated_at=now,
        )
        db_session.add(order)

        lead = await _create_test_booster(db_session, "rm_lead_err")
        ob_lead = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=lead.id,
            role=BoosterRole.LEAD, status=OrderBoosterStatus.ACCEPTED,
            invited_at=now, accepted_at=now,
        )
        db_session.add(ob_lead)
        await db_session.commit()

        resp = await admin_client.delete(
            f"/admin/orders/{order.id}/boosters/{lead.id}"
        )
        assert resp.status_code == 400

    async def test_remove_missing_booster_returns_400(
        self, admin_client, db_session, customer_user, test_service,
    ):
        """Removing a booster not in the order returns 400."""
        now = _utc_now_naive()
        order = Order(
            id=uuid.uuid4(),
            order_number=_unique_order_number(),
            customer_id=customer_user.id,
            service_id=test_service.id,
            status=OrderStatus.CONFIRMED,
            total_gold=100000,
            gold_paid=0,
            character_name="RmMissChar",
            character_realm="Silvermoon",
            faction=Faction.HORDE,
            region=Region.EU,
            required_boosters=2,
            assembly_status=AssemblyStatus.ASSEMBLING,
            verification_code=generate_payment_code(),
            created_at=now,
            updated_at=now,
        )
        db_session.add(order)
        await db_session.commit()

        fake_booster_id = uuid.uuid4()
        resp = await admin_client.delete(
            f"/admin/orders/{order.id}/boosters/{fake_booster_id}"
        )
        assert resp.status_code == 400

    async def test_remove_during_in_progress_returns_400(
        self, admin_client, db_session, customer_user, test_service,
    ):
        """Removing a booster from an IN_PROGRESS order returns 400."""
        now = _utc_now_naive()
        order = Order(
            id=uuid.uuid4(),
            order_number=_unique_order_number(),
            customer_id=customer_user.id,
            service_id=test_service.id,
            status=OrderStatus.IN_PROGRESS,
            total_gold=100000,
            gold_paid=0,
            character_name="RmIPChar",
            character_realm="Silvermoon",
            faction=Faction.HORDE,
            region=Region.EU,
            required_boosters=2,
            assembly_status=AssemblyStatus.IN_PROGRESS,
            verification_code=generate_payment_code(),
            created_at=now,
            updated_at=now,
            started_at=now,
        )
        db_session.add(order)

        booster = await _create_test_booster(db_session, "rm_ip")
        ob = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=booster.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.ACTIVE,
            invited_at=now, accepted_at=now,
        )
        db_session.add(ob)
        await db_session.commit()

        resp = await admin_client.delete(
            f"/admin/orders/{order.id}/boosters/{booster.id}"
        )
        assert resp.status_code == 400
        assert "Cannot remove boosters after order has started" in resp.json()["detail"]


# ---------------------------------------------------------------------------
# Class: TestAssemblyTimeout (AC 1)
# ---------------------------------------------------------------------------


class TestAssemblyTimeout:
    """Tests for assembly timeout detection and notification endpoints."""

    async def test_timed_out_endpoint_returns_expired_orders(
        self, test_app, db_session, customer_user, test_service,
    ):
        """Timed-out endpoint returns orders with expired assembly timeout."""
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            required_boosters=4,
            assembly_status=AssemblyStatus.ASSEMBLING,
            assembly_timeout_at=_utc_now_naive() - timedelta(hours=1),
        )
        booster = await _create_test_booster(db_session, "timeout_a")
        await _create_test_order_booster(
            db_session, order.id, booster.id,
            role=BoosterRole.LEAD, status=OrderBoosterStatus.ACCEPTED,
        )
        await db_session.commit()

        status_code, body = await _bot_get(test_app, "/bot/assembly/timed-out")
        assert status_code == 200
        order_ids = [item["order_id"] for item in body["timed_out"]]
        assert str(order.id) in order_ids

        item = next(i for i in body["timed_out"] if i["order_id"] == str(order.id))
        assert item["filled_slots"] == 1
        assert item["required_boosters"] == 4

    async def test_timed_out_excludes_already_notified(
        self, test_app, db_session, customer_user, test_service,
    ):
        """Orders with timeout_notified_at set are excluded from timed-out results."""
        now = _utc_now_naive()
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            required_boosters=4,
            assembly_status=AssemblyStatus.ASSEMBLING,
            assembly_timeout_at=now - timedelta(hours=1),
        )
        order.timeout_notified_at = now
        await db_session.commit()

        status_code, body = await _bot_get(test_app, "/bot/assembly/timed-out")
        assert status_code == 200
        order_ids = [item["order_id"] for item in body["timed_out"]]
        assert str(order.id) not in order_ids

    async def test_timed_out_excludes_non_assembling(
        self, test_app, db_session, customer_user, test_service,
    ):
        """Orders with READY status are not returned even if timeout expired."""
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            required_boosters=1,
            assembly_status=AssemblyStatus.READY,
            assembly_timeout_at=_utc_now_naive() - timedelta(hours=1),
        )
        await db_session.commit()

        status_code, body = await _bot_get(test_app, "/bot/assembly/timed-out")
        assert status_code == 200
        order_ids = [item["order_id"] for item in body["timed_out"]]
        assert str(order.id) not in order_ids

    async def test_mark_timeout_notified(
        self, test_app, db_session, customer_user, test_service,
    ):
        """POST timeout-notify sets timeout_notified_at on the order."""
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            required_boosters=4,
            assembly_status=AssemblyStatus.ASSEMBLING,
            assembly_timeout_at=_utc_now_naive() - timedelta(hours=1),
        )
        await db_session.commit()

        status_code, body = await _bot_post(
            test_app, f"/bot/assembly/timeout-notify/{order.id}",
        )
        assert status_code == 200
        assert body["success"] is True
        assert body["order_number"] == order.order_number

        # Verify the column was set
        order_id = order.id  # save before expire_all
        db_session.expire_all()
        result = await db_session.execute(select(Order).where(Order.id == order_id))
        refreshed = result.scalar_one()
        assert refreshed.timeout_notified_at is not None

    async def test_extend_timeout_updates_deadline(
        self, test_app, db_session, customer_user, test_service, admin_client,
    ):
        """POST extend-timeout updates assembly_timeout_at and clears timeout_notified_at."""
        now = _utc_now_naive()
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            required_boosters=4,
            assembly_status=AssemblyStatus.ASSEMBLING,
            assembly_timeout_at=now - timedelta(hours=1),
        )
        order.timeout_notified_at = now
        await db_session.commit()

        resp = await admin_client.post(
            f"/admin/orders/{order.id}/assembly/extend-timeout",
            json={"minutes": 60},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["message"] == "Timeout extended"

        # Verify the DB state
        order_id = order.id  # save before expire_all
        db_session.expire_all()
        result = await db_session.execute(select(Order).where(Order.id == order_id))
        refreshed = result.scalar_one()
        assert refreshed.timeout_notified_at is None
        assert refreshed.assembly_timeout_at > now

    async def test_extend_timeout_rejects_below_minimum(
        self, test_app, db_session, customer_user, test_service, admin_client,
    ):
        """POST extend-timeout with minutes < 15 returns 422."""
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            required_boosters=4,
            assembly_status=AssemblyStatus.ASSEMBLING,
            assembly_timeout_at=_utc_now_naive() - timedelta(hours=1),
        )
        await db_session.commit()

        resp = await admin_client.post(
            f"/admin/orders/{order.id}/assembly/extend-timeout",
            json={"minutes": 14},
        )
        assert resp.status_code == 422

    async def test_extend_timeout_rejects_above_maximum(
        self, test_app, db_session, customer_user, test_service, admin_client,
    ):
        """POST extend-timeout with minutes > 1440 returns 422."""
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            required_boosters=4,
            assembly_status=AssemblyStatus.ASSEMBLING,
            assembly_timeout_at=_utc_now_naive() - timedelta(hours=1),
        )
        await db_session.commit()

        resp = await admin_client.post(
            f"/admin/orders/{order.id}/assembly/extend-timeout",
            json={"minutes": 1441},
        )
        assert resp.status_code == 422


# ---------------------------------------------------------------------------
# Class: TestPartialApprove (AC 1 — partial-approve)
# ---------------------------------------------------------------------------


class TestPartialApprove:
    """Tests for partial assembly approval endpoint."""

    async def test_partial_approve_transitions_to_ready(
        self, test_app, db_session, customer_user, test_service, admin_client,
    ):
        """Partial approve with 2/4 filled sets required_boosters=2 and assembly_status=READY."""
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            required_boosters=4,
            assembly_status=AssemblyStatus.ASSEMBLING,
            assembly_timeout_at=_utc_now_naive() - timedelta(hours=1),
        )
        order.role_template_override = {"tank": 1, "healer": 1, "mdps": 1, "rdps": 1}
        b1 = await _create_test_booster(db_session, "pa_b1")
        b2 = await _create_test_booster(db_session, "pa_b2")
        await _create_test_order_booster(
            db_session, order.id, b1.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.ACCEPTED,
        )
        await _create_test_order_booster(
            db_session, order.id, b2.id,
            role=BoosterRole.HEALER, status=OrderBoosterStatus.ACCEPTED,
        )
        await db_session.commit()

        resp = await admin_client.post(
            f"/admin/orders/{order.id}/assembly/partial-approve",
        )
        assert resp.status_code == 200

        order_id = order.id  # save before expire_all
        db_session.expire_all()
        result = await db_session.execute(select(Order).where(Order.id == order_id))
        refreshed = result.scalar_one()
        assert refreshed.required_boosters == 2
        assert refreshed.assembly_status == AssemblyStatus.READY

    async def test_partial_approve_declines_pending_invitations(
        self, test_app, db_session, customer_user, test_service, admin_client,
    ):
        """All INVITED OrderBoosters are declined after partial approve."""
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            required_boosters=3,
            assembly_status=AssemblyStatus.ASSEMBLING,
            assembly_timeout_at=_utc_now_naive() - timedelta(hours=1),
        )
        b1 = await _create_test_booster(db_session, "pad_b1")
        b2 = await _create_test_booster(db_session, "pad_b2")
        b3 = await _create_test_booster(db_session, "pad_b3")
        await _create_test_order_booster(
            db_session, order.id, b1.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.ACCEPTED,
        )
        invited_ob = await _create_test_order_booster(
            db_session, order.id, b2.id,
            role=BoosterRole.HEALER, status=OrderBoosterStatus.INVITED,
        )
        invited_ob2 = await _create_test_order_booster(
            db_session, order.id, b3.id,
            role=BoosterRole.MDPS, status=OrderBoosterStatus.INVITED,
        )
        await db_session.commit()

        resp = await admin_client.post(
            f"/admin/orders/{order.id}/assembly/partial-approve",
        )
        assert resp.status_code == 200

        # Verify invited OBs are now DECLINED
        ob2_id = invited_ob.id  # save before expire_all
        ob3_id = invited_ob2.id
        db_session.expire_all()
        r1 = await db_session.execute(select(OrderBooster).where(OrderBooster.id == ob2_id))
        r2 = await db_session.execute(select(OrderBooster).where(OrderBooster.id == ob3_id))
        assert r1.scalar_one().status == OrderBoosterStatus.DECLINED
        assert r2.scalar_one().status == OrderBoosterStatus.DECLINED

    async def test_partial_approve_rejects_zero_filled(
        self, test_app, db_session, customer_user, test_service, admin_client,
    ):
        """Returns 400 when no boosters have accepted."""
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            required_boosters=4,
            assembly_status=AssemblyStatus.ASSEMBLING,
            assembly_timeout_at=_utc_now_naive() - timedelta(hours=1),
        )
        await db_session.commit()

        resp = await admin_client.post(
            f"/admin/orders/{order.id}/assembly/partial-approve",
        )
        assert resp.status_code == 400
        assert "no accepted boosters" in resp.json()["detail"].lower()

    async def test_partial_approve_rejects_non_assembling(
        self, test_app, db_session, customer_user, test_service, admin_client,
    ):
        """Returns 400 when order is not in ASSEMBLING state."""
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            required_boosters=2,
            assembly_status=AssemblyStatus.READY,
        )
        await db_session.commit()

        resp = await admin_client.post(
            f"/admin/orders/{order.id}/assembly/partial-approve",
        )
        assert resp.status_code == 400
        assert "not assembling" in resp.json()["detail"].lower()


# ---------------------------------------------------------------------------
# Class: TestConcurrentAcceptance (AC 2)
# ---------------------------------------------------------------------------


class TestConcurrentAcceptance:
    """Tests verifying concurrent acceptance is handled correctly."""

    async def test_sequential_same_role_second_gets_409(
        self, test_app, db_session, customer_user, test_service,
    ):
        """Two accepts for the same role with capacity=1 — second gets 409."""
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            required_boosters=2,
            assembly_status=AssemblyStatus.ASSEMBLING,
            assembly_timeout_at=_utc_now_naive() + timedelta(hours=1),
        )
        order.role_template_override = {"tank": 1, "healer": 1}

        b1 = await _create_test_booster(db_session, "ca_b1")
        b2 = await _create_test_booster(db_session, "ca_b2")
        now = _utc_now_naive()
        expires = now + timedelta(hours=1)

        ob1 = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=b1.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.INVITED,
            invited_at=now, invitation_expires_at=expires,
        )
        ob2 = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=b2.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.INVITED,
            invited_at=now, invitation_expires_at=expires,
        )
        db_session.add_all([ob1, ob2])
        await db_session.commit()

        # First accept succeeds
        s1, b1_body = await _bot_post(test_app, f"/bot/assembly/accept/{ob1.id}")
        assert s1 == 200

        # Second accept for same role gets 409
        s2, b2_body = await _bot_post(test_app, f"/bot/assembly/accept/{ob2.id}")
        assert s2 == 409
        assert "available_slots" in (b2_body.get("detail") or b2_body)

    async def test_different_roles_both_succeed(
        self, test_app, db_session, customer_user, test_service,
    ):
        """Two accepts for different roles both succeed."""
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            required_boosters=2,
            assembly_status=AssemblyStatus.ASSEMBLING,
            assembly_timeout_at=_utc_now_naive() + timedelta(hours=1),
        )
        order.role_template_override = {"tank": 1, "healer": 1}

        b1 = await _create_test_booster(db_session, "dr_b1")
        b2 = await _create_test_booster(db_session, "dr_b2")
        now = _utc_now_naive()
        expires = now + timedelta(hours=1)

        ob1 = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=b1.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.INVITED,
            invited_at=now, invitation_expires_at=expires,
        )
        ob2 = OrderBooster(
            id=uuid.uuid4(), order_id=order.id, booster_id=b2.id,
            role=BoosterRole.HEALER, status=OrderBoosterStatus.INVITED,
            invited_at=now, invitation_expires_at=expires,
        )
        db_session.add_all([ob1, ob2])
        await db_session.commit()

        s1, _ = await _bot_post(test_app, f"/bot/assembly/accept/{ob1.id}")
        assert s1 == 200

        s2, _ = await _bot_post(test_app, f"/bot/assembly/accept/{ob2.id}")
        assert s2 == 200


# ---------------------------------------------------------------------------
# Class: TestBoosterDropReinvite (AC 3)
# ---------------------------------------------------------------------------


class TestBoosterDropReinvite:
    """Tests for remove booster and reinvite flow."""

    async def test_remove_and_reinvite_succeeds(
        self, test_app, db_session, customer_user, test_service, admin_client,
    ):
        """Remove a booster via admin endpoint, then invite a new booster for the same role."""
        order = await _create_test_order(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            required_boosters=2,
            assembly_status=AssemblyStatus.READY,
            assembly_timeout_at=_utc_now_naive() + timedelta(hours=1),
        )
        order.role_template_override = {"tank": 1, "healer": 1}

        lead = await _create_test_booster(db_session, "dri_lead")
        b1 = await _create_test_booster(db_session, "dri_b1")
        b2 = await _create_test_booster(db_session, "dri_b2")

        await _create_test_order_booster(
            db_session, order.id, lead.id,
            role=BoosterRole.TANK, status=OrderBoosterStatus.ACCEPTED,
        )
        await _create_test_order_booster(
            db_session, order.id, b1.id,
            role=BoosterRole.HEALER, status=OrderBoosterStatus.ACCEPTED,
        )
        await db_session.commit()

        # Remove b1 (healer)
        resp = await admin_client.delete(
            f"/admin/orders/{order.id}/boosters/{b1.id}"
        )
        assert resp.status_code == 200

        # Order should revert to ASSEMBLING since it's now below required_boosters
        order_id = order.id  # save before expire_all
        b2_discord_id = b2.discord_id  # save before expire_all
        db_session.expire_all()
        result = await db_session.execute(select(Order).where(Order.id == order_id))
        refreshed = result.scalar_one()
        assert refreshed.assembly_status == AssemblyStatus.ASSEMBLING

        # Now invite a new booster for the healer role
        import httpx
        from app.config import get_settings
        settings = get_settings()
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=test_app),
            base_url="http://localhost",
            headers={"X-Bot-Key": settings.bot_api_key},
        ) as bot_client:
            resp = await bot_client.post(
                f"/bot/orders/{refreshed.order_number}/invite",
                json={"booster_discord_ids": [b2_discord_id]},
            )
            assert resp.status_code == 200
            invite_body = resp.json()
            assert len(invite_body["invited"]) == 1
