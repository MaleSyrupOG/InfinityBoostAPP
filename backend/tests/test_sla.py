"""SLA monitoring tests: configuration, breach detection, stats, Discord notifications.

Tests the SLA monitoring logic at both the API endpoint level and
the service function level.  Breach detection tests use orders with
``created_at`` set in the past to simulate elapsed time without
patching ``datetime.now``.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import selectinload

from app.models.audit import AuditLog, AuditAction
from app.models.notification import Notification, NotificationType
from app.models.operations import SLAConfig, SLABreach, SLABreachStatus
from app.models.order import Order, OrderStatus, Faction, Region
from app.models.service import Service, ServiceCategory
from app.services.operations_service import OperationsService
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
    created_at: datetime | None = None,
    updated_at: datetime | None = None,
    started_at: datetime | None = None,
) -> Order:
    """Insert an order directly for SLA test setup."""
    now = _utc_now_naive()
    order = Order(
        id=uuid.uuid4(),
        order_number=f"WOW-S{uuid.uuid4().hex[:6].upper()}",
        customer_id=customer_id,
        service_id=service_id,
        booster_id=booster_id,
        status=status,
        total_gold=50000,
        gold_paid=0,
        character_name="SLAChar",
        character_realm="Silvermoon",
        faction=Faction.HORDE,
        region=Region.EU,
        verification_code=generate_payment_code(),
        created_at=created_at or now,
        updated_at=updated_at or created_at or now,
        started_at=started_at,
    )
    db_session.add(order)
    await db_session.flush()
    return order


async def _deactivate_all_sla_configs(db_session) -> None:
    """Deactivate every active SLA config to prevent MultipleResultsFound."""
    result = await db_session.execute(
        select(SLAConfig).where(SLAConfig.is_active == True)
    )
    for cfg in result.scalars().all():
        cfg.is_active = False
    await db_session.flush()


async def _ensure_single_global_sla_config(
    db_session,
    *,
    max_assignment_time: int = 60,
    max_start_time: int = 120,
    max_completion_time: int | None = 180,
    warning_threshold: int = 75,
    critical_threshold: int = 90,
) -> SLAConfig:
    """Deactivate all existing configs, then insert exactly one global config.

    This avoids ``MultipleResultsFound`` from ``get_sla_config`` which calls
    ``scalar_one_or_none()`` on the global fallback query.
    """
    await _deactivate_all_sla_configs(db_session)

    config = SLAConfig(
        id=uuid.uuid4(),
        service_id=None,
        category=None,
        max_assignment_time=max_assignment_time,
        max_start_time=max_start_time,
        max_completion_time=max_completion_time,
        warning_threshold=warning_threshold,
        critical_threshold=critical_threshold,
        is_active=True,
    )
    db_session.add(config)
    await db_session.flush()
    return config


# ---------------------------------------------------------------------------
# SLA Configuration CRUD (API endpoints)
# ---------------------------------------------------------------------------


class TestSLAConfigCRUD:
    """Verify SLA configuration endpoints require admin and work correctly."""

    async def test_create_sla_config_via_api(self, admin_client):
        """Admin can create a global SLA config."""
        resp = await admin_client.post(
            "/operations/sla/config",
            json={
                "max_assignment_time": 30,
                "max_start_time": 60,
                "max_completion_time": 240,
                "warning_threshold": 70,
                "critical_threshold": 85,
            },
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["message"] == "Time limits saved"
        assert "id" in body

    async def test_list_sla_configs(self, admin_client):
        """Admin can list SLA configs after creating one."""
        # Create a config first (SAVEPOINT rollback means prior test data is gone)
        await admin_client.post(
            "/operations/sla/config",
            json={
                "max_assignment_time": 30,
                "max_start_time": 60,
                "max_completion_time": 240,
                "warning_threshold": 70,
                "critical_threshold": 85,
            },
        )
        resp = await admin_client.get("/operations/sla/config")
        assert resp.status_code == 200
        body = resp.json()
        assert "configs" in body
        assert len(body["configs"]) >= 1

    async def test_a_rule_can_go_back_to_the_expected_duration_of_the_service(self, admin_client, db_session):
        """The form says that this is what an empty field means, and emptying it kept the old limit."""
        rule = await _ensure_single_global_sla_config(db_session, max_completion_time=240)

        async def saved(**sent):
            resp = await admin_client.put(f"/operations/sla/config/{rule.id}", json=sent)
            assert resp.status_code == 200, resp.text
            config, = (await admin_client.get("/operations/sla/config")).json()["configs"]
            return config["max_start_time"], config["max_completion_time"]

        assert await saved(max_start_time=90) == (90, 240)  # what is not sent stays
        assert await saved(max_completion_time=None) == (90, None)

    async def test_a_rule_of_a_category_leaves_the_global_one_as_it_is(self, admin_client, db_session):
        """With a global rule in place, the one of a category wrote its numbers on it, and the page said that it was created."""
        everything = await _ensure_single_global_sla_config(db_session, max_assignment_time=60, max_completion_time=240)

        async def add(**rule) -> dict:
            """The rules after it, by what they are of."""
            saved = await admin_client.post("/operations/sla/config", json={"max_start_time": 90, **rule})
            assert saved.status_code == 200, saved.text
            rules = (await admin_client.get("/operations/sla/config")).json()["configs"]
            return {one["category"]: (one["id"], one["max_assignment_time"], one["max_completion_time"]) for one in rules}

        before = (str(everything.id), 60, 240)
        rules = await add(category="RAID", max_assignment_time=30)
        assert rules == {None: before, "RAID": (rules["RAID"][0], 30, None)}
        # The same category again, and another one: each has its own, once
        again = await add(category="RAID", max_assignment_time=25)
        assert again == {None: before, "RAID": (rules["RAID"][0], 25, None)}
        assert set(await add(category="PVP", max_assignment_time=20)) == {None, "RAID", "PVP"}
        assert (await add(max_assignment_time=45))[None] == (str(everything.id), 45, 240)

    async def test_a_rule_of_a_service_is_not_the_one_of_its_category(self, admin_client, db_session, test_service):
        """And the orders still go by the closest one."""
        await _ensure_single_global_sla_config(db_session)
        for rule in ({"category": test_service.category.value}, {"service_id": str(test_service.id)}):
            assert (await admin_client.post("/operations/sla/config", json={"max_assignment_time": 15, "max_start_time": 90, **rule})).status_code == 200

        assert len((await admin_client.get("/operations/sla/config")).json()["configs"]) == 3
        for asked, of in (
            ((test_service.id, test_service.category.value), "service_id"), ((None, test_service.category.value), "category"), ((None, "LEVELING"), None),
        ):
            found = await OperationsService().get_sla_config(db_session, *asked)
            assert [name for name in ("service_id", "category") if getattr(found, name)] == ([of] if of else [])

    async def test_a_rule_says_the_name_of_its_service(self, admin_client, db_session, test_service):
        """The page only had its id, and said nothing of what the rule was about."""
        await _ensure_single_global_sla_config(db_session)
        for rule in ({"category": "RAID"}, {"service_id": str(test_service.id)}):
            assert (await admin_client.post("/operations/sla/config", json={"max_assignment_time": 15, "max_start_time": 90, **rule})).status_code == 200

        rules = (await admin_client.get("/operations/sla/config")).json()["configs"]

        assert {(one["service_id"], one["category"]): one["service_name"] for one in rules} == {
            (None, None): None, (None, "RAID"): None, (str(test_service.id), None): test_service.name}

    async def test_a_rule_that_is_gone_is_a_time_limit_and_no_config(self, admin_client):
        gone = f"/operations/sla/config/{uuid.uuid4()}"
        for answer in (await admin_client.put(gone, json={"max_start_time": 90}), await admin_client.delete(gone)):
            assert (answer.status_code, answer.json()["detail"]) == (404, "Time limits not found")

    async def test_a_service_has_one_rule_also_after_it_was_deleted(self, admin_client, db_session, test_service):
        """The table keeps the one that was deleted, and takes no other of the same service."""
        await _deactivate_all_sla_configs(db_session)

        async def add(**rule) -> list[tuple]:
            saved = await admin_client.post("/operations/sla/config", json={
                "service_id": str(test_service.id), "max_assignment_time": 15, "max_start_time": 90, **rule})
            assert saved.status_code == 200, saved.text
            rules = (await admin_client.get("/operations/sla/config")).json()["configs"]
            return [(one["id"], one["category"], one["max_assignment_time"], one["max_completion_time"]) for one in rules]

        (first, *says), = await add(max_completion_time=240)
        assert says == [None, 15, 240]
        assert await add(category="RAID", max_assignment_time=20) == [(first, "RAID", 20, 240)]
        assert (await admin_client.delete(f"/operations/sla/config/{first}")).status_code == 200
        assert await add() == [(first, None, 15, None)]  # as a new one: what the deleted one said does not come back

    async def test_two_admins_who_add_the_same_rule_at_once_leave_one(self, session_factory):
        """With two of a category, no order of it finds its rule."""
        async def add(minutes: int) -> None:
            async with session_factory() as session:
                await OperationsService().create_or_update_sla_config(session, category="AT_ONCE", max_assignment_time=minutes, max_start_time=90)
                await session.commit()
        try:
            await asyncio.wait_for(asyncio.gather(*(add(minutes) for minutes in (10, 20, 30))), timeout=20)
            async with session_factory() as session:
                assert len((await session.scalars(select(SLAConfig).where(SLAConfig.category == "AT_ONCE"))).all()) == 1
        finally:
            async with session_factory() as session:
                await session.execute(delete(SLAConfig).where(SLAConfig.category == "AT_ONCE"))
                await session.commit()

    async def test_customer_cannot_access_sla_config(self, customer_client):
        """Customer is denied access to SLA config endpoints."""
        resp = await customer_client.get("/operations/sla/config")
        assert resp.status_code == 403

    async def test_booster_cannot_create_sla_config(self, booster_client):
        """Booster is denied access to create SLA config."""
        resp = await booster_client.post(
            "/operations/sla/config",
            json={"max_assignment_time": 30, "max_start_time": 60},
        )
        assert resp.status_code == 403


# ---------------------------------------------------------------------------
# SLA Breach Detection (service-level)
# ---------------------------------------------------------------------------


async def _check(db_session, order) -> dict:
    """What the alerts, Command Center and its list say of this order."""
    await db_session.refresh(order, ["service"])
    return await OperationsService().check_order_sla(db_session, order)


class TestSLABreachDetection:
    """Verify SLA breach detection logic for assignment, start, and completion."""

    async def test_order_within_sla_returns_ok(
        self, admin_client, db_session, customer_user, test_service
    ):
        """A recently paid order is within SLA (no breaches)."""
        # Create a global SLA config with generous times
        await _ensure_single_global_sla_config(db_session, max_assignment_time=9999)

        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id, status=OrderStatus.CONFIRMED
        )
        body = await _check(db_session, order)
        assert body["status"] == "ok"
        assert body["breaches"] == []

    async def test_assignment_breach_detected(
        self, admin_client, db_session, customer_user, test_service
    ):
        """A paid order without a booster well past the assignment SLA is flagged as breached."""
        # Insert a tight SLA config: assignment must happen within 10 minutes
        config = await _ensure_single_global_sla_config(
            db_session, max_assignment_time=10, max_start_time=120
        )

        # Create order as if it was placed 60 minutes ago
        past = _utc_now_naive() - timedelta(minutes=60)
        order = await _create_order_in_db(
            db_session,
            customer_user.id,
            test_service.id,
            status=OrderStatus.CONFIRMED,
            created_at=past,
        )

        body = await _check(db_session, order)
        assert body["status"] == "breached"
        assert len(body["breaches"]) >= 1
        breach = body["breaches"][0]
        assert breach["type"] == "assignment"
        assert breach["status"] == "breached"
        assert breach["minutes_over"] >= 49  # 60 - 10 = 50, allowing small timing variance
        assert breach["percentage"] == pytest.approx(600, abs=10)  # the list of the admins says it of a late one too

        listed = (await admin_client.get("/operations/sla/active", params={"status_filter": "breached"})).json()["orders"]
        shown, = [one["breaches"][0] for one in listed if one["order_id"] == str(order.id)]
        assert shown["percentage"] == pytest.approx(600, abs=10)

        # Clean up the tight config so it does not affect other tests
        config.is_active = False
        await db_session.flush()

    async def test_assignment_warning_detected(
        self, admin_client, db_session, customer_user, test_service
    ):
        """A paid order past the warning threshold but not yet breached shows warning."""
        # SLA: 100 min assignment, warning at 75% (75 min), critical at 90% (90 min)
        config = await _ensure_single_global_sla_config(
            db_session,
            max_assignment_time=100,
            max_start_time=120,
            warning_threshold=75,
            critical_threshold=90,
        )

        # Created 80 minutes ago: 80% of 100 = above warning (75%) but below critical (90%)
        past = _utc_now_naive() - timedelta(minutes=80)
        order = await _create_order_in_db(
            db_session,
            customer_user.id,
            test_service.id,
            status=OrderStatus.CONFIRMED,
            created_at=past,
        )

        body = await _check(db_session, order)
        assert body["status"] == "warning"
        assert len(body["breaches"]) >= 1
        breach = body["breaches"][0]
        assert breach["type"] == "assignment"
        assert breach["status"] == "warning"

        config.is_active = False
        await db_session.flush()

    async def test_start_breach_detected(
        self, admin_client, db_session, customer_user, booster_user, test_service
    ):
        """A confirmed order with booster assigned but not started past SLA is breached."""
        config = await _ensure_single_global_sla_config(
            db_session, max_assignment_time=60, max_start_time=10
        )

        # Booster was assigned 60 minutes ago (updated_at) but never started
        past = _utc_now_naive() - timedelta(minutes=60)
        order = await _create_order_in_db(
            db_session,
            customer_user.id,
            test_service.id,
            status=OrderStatus.CONFIRMED,
            booster_id=booster_user.id,
            created_at=past,
            updated_at=past,
        )

        body = await _check(db_session, order)
        assert body["status"] == "breached"
        start_breach = next(
            (b for b in body["breaches"] if b["type"] == "start"), None
        )
        assert start_breach is not None
        assert start_breach["status"] == "breached"
        assert start_breach["minutes_over"] >= 49
        assert start_breach["percentage"] == pytest.approx(600, abs=10)

        config.is_active = False
        await db_session.flush()

    async def test_completion_breach_detected(
        self, admin_client, db_session, customer_user, booster_user, test_service
    ):
        """An in-progress order past the completion SLA is flagged as breached."""
        config = await _ensure_single_global_sla_config(
            db_session,
            max_assignment_time=60,
            max_start_time=120,
            max_completion_time=30,
        )

        # Started 120 minutes ago, max_completion_time is 30 min
        past = _utc_now_naive() - timedelta(minutes=120)
        order = await _create_order_in_db(
            db_session,
            customer_user.id,
            test_service.id,
            status=OrderStatus.IN_PROGRESS,
            booster_id=booster_user.id,
            created_at=past,
            updated_at=past,
            started_at=past,
        )

        body = await _check(db_session, order)
        assert body["status"] == "breached"
        comp_breach = next(
            (b for b in body["breaches"] if b["type"] == "completion"), None
        )
        assert comp_breach is not None
        assert comp_breach["status"] == "breached"
        assert comp_breach["minutes_over"] >= 89
        assert comp_breach["percentage"] == pytest.approx(400, abs=10)

        config.is_active = False
        await db_session.flush()

    async def test_no_sla_config_returns_ok_with_estimated_minutes(
        self, admin_client, db_session, customer_user, test_service
    ):
        """When no SLA config but service has estimated_minutes, PENDING returns 'ok'."""
        # Deactivate all existing configs
        result = await db_session.execute(
            select(SLAConfig).where(SLAConfig.is_active == True)
        )
        for cfg in result.scalars().all():
            cfg.is_active = False
        await db_session.flush()

        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id
        )

        body = await _check(db_session, order)
        # Service has estimated_minutes so SLA monitoring is available, but
        # a PENDING order doesn't trigger completion checks → ok
        assert body["status"] == "ok"
        assert body["completion_source"] == "service_estimate"

    async def test_completed_order_has_no_active_breaches(
        self, admin_client, db_session, customer_user, booster_user, test_service
    ):
        """A completed order does not trigger any SLA breach (no applicable check)."""
        config = await _ensure_single_global_sla_config(
            db_session, max_assignment_time=10, max_start_time=10, max_completion_time=10
        )

        past = _utc_now_naive() - timedelta(minutes=120)
        order = await _create_order_in_db(
            db_session,
            customer_user.id,
            test_service.id,
            status=OrderStatus.COMPLETED,
            booster_id=booster_user.id,
            created_at=past,
            updated_at=past,
            started_at=past,
        )

        body = await _check(db_session, order)
        # Completed orders don't match any active SLA check conditions
        assert body["breaches"] == [] or body["status"] in ("ok", "no_sla")

        config.is_active = False
        await db_session.flush()


# ---------------------------------------------------------------------------
# SLA Breach Recording (service-level)
# ---------------------------------------------------------------------------


class TestSLABreachRecording:
    """Verify SLA breach recording and deduplication."""

    async def test_record_sla_breach(
        self, db_session, customer_user, test_service
    ):
        """OperationsService.record_sla_breach persists a breach record."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id
        )

        svc = OperationsService()
        expected_by = _utc_now_naive() - timedelta(minutes=30)
        breach = await svc.record_sla_breach(
            db_session,
            order_id=order.id,
            breach_type="assignment",
            expected_by=expected_by,
            status=SLABreachStatus.BREACHED,
        )
        assert breach.order_id == order.id
        assert breach.breach_type == "assignment"
        assert breach.status == SLABreachStatus.BREACHED
        assert breach.time_over_minutes is not None


# ---------------------------------------------------------------------------
# SLA Stats (API endpoint)
# ---------------------------------------------------------------------------


class TestSLAStats:
    """Verify SLA statistics endpoint."""

    async def test_sla_stats_returns_structure(self, admin_client):
        """Admin can retrieve SLA stats with expected structure."""
        resp = await admin_client.get("/operations/sla/stats?days=30")
        assert resp.status_code == 200
        body = resp.json()
        assert "total_orders" in body
        assert "total_breaches" in body
        assert "breach_rate" in body
        assert "by_type" in body
        assert "assignment" in body["by_type"]
        assert "start" in body["by_type"]
        assert "completion" in body["by_type"]

    async def test_sla_stats_requires_admin(self, customer_client):
        """Customer cannot access SLA stats."""
        resp = await customer_client.get("/operations/sla/stats")
        assert resp.status_code == 403

    async def test_sla_breaches_list_requires_admin(self, customer_client):
        """Customer cannot access SLA breaches list."""
        resp = await customer_client.get("/operations/sla/breaches")
        assert resp.status_code == 403

    async def test_sla_breaches_list_returns_data(self, admin_client):
        """Admin can list SLA breaches (may include breach from earlier test)."""
        resp = await admin_client.get("/operations/sla/breaches")
        assert resp.status_code == 200
        body = resp.json()
        assert "breaches" in body
        assert isinstance(body["breaches"], list)


# ---------------------------------------------------------------------------
# Story 8.1: Service.estimated_minutes fallback for completion SLA
# ---------------------------------------------------------------------------


class TestCompletionFallback:
    """Verify completion SLA falls back to Service.estimated_minutes."""

    async def test_fallback_to_estimated_minutes_when_no_config(
        self, db_session, customer_user, booster_user, test_service
    ):
        """When no SLAConfig exists, completion SLA uses Service.estimated_minutes."""
        await _deactivate_all_sla_configs(db_session)

        # test_service has estimated_minutes=30; started 60 min ago → breached
        past = _utc_now_naive() - timedelta(minutes=60)
        order = await _create_order_in_db(
            db_session,
            customer_user.id,
            test_service.id,
            status=OrderStatus.IN_PROGRESS,
            booster_id=booster_user.id,
            created_at=past,
            updated_at=past,
            started_at=past,
        )

        # Eagerly load the service relationship
        result = await db_session.execute(
            select(Order)
            .options(selectinload(Order.service))
            .where(Order.id == order.id)
        )
        order = result.scalar_one()

        svc = OperationsService()
        result = await svc.check_order_sla(db_session, order)

        assert result["completion_source"] == "service_estimate"
        assert result["status"] == "breached"
        comp = next(b for b in result["breaches"] if b["type"] == "completion")
        assert comp["status"] == "breached"
        assert comp["minutes_over"] >= 29  # 60 - 30 = 30, with timing variance

    async def test_config_max_completion_time_preferred_over_estimated(
        self, db_session, customer_user, booster_user, test_service
    ):
        """SLAConfig.max_completion_time takes precedence over Service.estimated_minutes."""
        config = await _ensure_single_global_sla_config(
            db_session, max_completion_time=120
        )

        # Started 90 min ago. Config says 120 min → 75% = warning
        past = _utc_now_naive() - timedelta(minutes=90)
        order = await _create_order_in_db(
            db_session,
            customer_user.id,
            test_service.id,
            status=OrderStatus.IN_PROGRESS,
            booster_id=booster_user.id,
            created_at=past,
            updated_at=past,
            started_at=past,
        )

        result_q = await db_session.execute(
            select(Order)
            .options(selectinload(Order.service))
            .where(Order.id == order.id)
        )
        order = result_q.scalar_one()

        svc = OperationsService()
        result = await svc.check_order_sla(db_session, order)

        assert result["completion_source"] == "sla_config"
        # 90/120 = 75% — exactly at warning threshold
        assert result["status"] in ("warning", "ok")

        config.is_active = False
        await db_session.flush()

    async def test_completion_source_none_when_neither_exists(
        self, db_session, customer_user, booster_user
    ):
        """When no config and no estimated_minutes, completion check is skipped."""
        await _deactivate_all_sla_configs(db_session)

        # Create a service WITHOUT estimated_minutes
        now = _utc_now_naive()
        bare_service = Service(
            id=uuid.uuid4(),
            name="SLA-Test-NoEstimate",
            category=ServiceCategory.MYTHIC_PLUS,
            description="Test service with no estimated_minutes",
            price_eu=1000,
            price_us=1000,
            is_active=True,
            sort_order=99,
            estimated_minutes=None,
            created_at=now,
        )
        db_session.add(bare_service)
        await db_session.flush()

        past = _utc_now_naive() - timedelta(minutes=200)
        order = await _create_order_in_db(
            db_session,
            customer_user.id,
            bare_service.id,
            status=OrderStatus.IN_PROGRESS,
            booster_id=booster_user.id,
            created_at=past,
            updated_at=past,
            started_at=past,
        )

        result_q = await db_session.execute(
            select(Order)
            .options(selectinload(Order.service))
            .where(Order.id == order.id)
        )
        order = result_q.scalar_one()

        svc = OperationsService()
        result = await svc.check_order_sla(db_session, order)

        assert result["status"] == "no_sla"
        assert result["completion_source"] is None
        assert result["breaches"] == []

    async def test_config_null_completion_time_falls_back_to_estimated(
        self, db_session, customer_user, booster_user, test_service
    ):
        """Config exists but max_completion_time is NULL → falls back to estimated_minutes."""
        config = await _ensure_single_global_sla_config(
            db_session, max_completion_time=None
        )

        # test_service has estimated_minutes=30; started 60 min ago → breached
        past = _utc_now_naive() - timedelta(minutes=60)
        order = await _create_order_in_db(
            db_session,
            customer_user.id,
            test_service.id,
            status=OrderStatus.IN_PROGRESS,
            booster_id=booster_user.id,
            created_at=past,
            updated_at=past,
            started_at=past,
        )

        result_q = await db_session.execute(
            select(Order)
            .options(selectinload(Order.service))
            .where(Order.id == order.id)
        )
        order = result_q.scalar_one()

        svc = OperationsService()
        result = await svc.check_order_sla(db_session, order)

        assert result["completion_source"] == "service_estimate"
        assert result["status"] == "breached"

        config.is_active = False
        await db_session.flush()


# ---------------------------------------------------------------------------
# Story 8.1: Batch SLA dashboard endpoint
# ---------------------------------------------------------------------------


class TestBatchSLAEndpoint:
    """Verify GET /operations/sla/active batch endpoint."""

    async def test_returns_active_orders_with_sla(
        self, admin_client, db_session, customer_user, booster_user, test_service
    ):
        """Batch endpoint returns SLA status for active orders."""
        await _ensure_single_global_sla_config(db_session, max_assignment_time=9999)

        await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
        )

        resp = await admin_client.get("/operations/sla/active")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert "total" in body
        assert "orders" in body
        assert isinstance(body["orders"], list)
        assert body["total"] >= 1

    async def test_status_filter_narrows_results(
        self, admin_client, db_session, customer_user, booster_user, test_service
    ):
        """Filtering by status_filter=breached returns only breached orders."""
        config = await _ensure_single_global_sla_config(
            db_session, max_assignment_time=10
        )

        past = _utc_now_naive() - timedelta(minutes=60)
        await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            created_at=past,
        )

        resp = await admin_client.get("/operations/sla/active?status_filter=breached")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        for order in body["orders"]:
            assert order["sla_status"] == "breached"

        config.is_active = False
        await db_session.flush()

    async def test_pagination(
        self, admin_client, db_session, customer_user, test_service
    ):
        """Pagination params limit and offset work correctly."""
        await _ensure_single_global_sla_config(db_session, max_assignment_time=9999)

        resp = await admin_client.get("/operations/sla/active?limit=1&offset=0")
        assert resp.status_code == 200
        body = resp.json()
        assert body["limit"] == 1
        assert body["offset"] == 0
        assert len(body["orders"]) <= 1

    async def test_requires_admin(self, customer_client):
        """Customer cannot access batch SLA endpoint."""
        resp = await customer_client.get("/operations/sla/active")
        assert resp.status_code == 403

    async def test_booster_denied(self, booster_client):
        """Booster cannot access batch SLA endpoint."""
        resp = await booster_client.get("/operations/sla/active")
        assert resp.status_code == 403


# ---------------------------------------------------------------------------
# Story 8.2: Threshold warning tests
# ---------------------------------------------------------------------------


class TestThresholdWarnings:
    """Verify threshold-based warning and critical detection with custom configs."""

    async def test_order_at_76_pct_returns_warning(
        self, db_session, customer_user, test_service
    ):
        """Order at 76% of assignment time with default 75% warning → warning status."""
        config = await _ensure_single_global_sla_config(
            db_session, max_assignment_time=100, warning_threshold=75, critical_threshold=90
        )

        # 76 minutes of 100 = 76% → above 75% warning, below 90% critical
        past = _utc_now_naive() - timedelta(minutes=76)
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED, created_at=past,
        )

        result_q = await db_session.execute(
            select(Order).options(selectinload(Order.service)).where(Order.id == order.id)
        )
        order = result_q.scalar_one()

        svc = OperationsService()
        result = await svc.check_order_sla(db_session, order)
        assert result["status"] == "warning"
        assignment_breach = next(b for b in result["breaches"] if b["type"] == "assignment")
        assert assignment_breach["status"] == "warning"

        config.is_active = False
        await db_session.flush()

    async def test_order_at_91_pct_returns_critical(
        self, db_session, customer_user, test_service
    ):
        """Order at 91% of assignment time with default 90% critical → critical status."""
        config = await _ensure_single_global_sla_config(
            db_session, max_assignment_time=100, warning_threshold=75, critical_threshold=90
        )

        # 91 minutes of 100 = 91% → above 90% critical, below 100% breach
        past = _utc_now_naive() - timedelta(minutes=91)
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED, created_at=past,
        )

        result_q = await db_session.execute(
            select(Order).options(selectinload(Order.service)).where(Order.id == order.id)
        )
        order = result_q.scalar_one()

        svc = OperationsService()
        result = await svc.check_order_sla(db_session, order)
        assert result["status"] == "critical"
        assignment_breach = next(b for b in result["breaches"] if b["type"] == "assignment")
        assert assignment_breach["status"] == "critical"

        config.is_active = False
        await db_session.flush()

    async def test_order_at_60_pct_returns_ok(
        self, db_session, customer_user, test_service
    ):
        """Order at 60% of assignment time is below the warning threshold → ok."""
        config = await _ensure_single_global_sla_config(
            db_session, max_assignment_time=100, warning_threshold=75, critical_threshold=90
        )

        # 60 minutes of 100 = 60% → below 75% warning threshold
        past = _utc_now_naive() - timedelta(minutes=60)
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED, created_at=past,
        )

        result_q = await db_session.execute(
            select(Order).options(selectinload(Order.service)).where(Order.id == order.id)
        )
        order = result_q.scalar_one()

        svc = OperationsService()
        result = await svc.check_order_sla(db_session, order)
        assert result["status"] == "ok"

        config.is_active = False
        await db_session.flush()

    async def test_custom_thresholds_60_80(
        self, db_session, customer_user, test_service
    ):
        """Custom thresholds (60%, 80%) — warning at 61%, critical at 81%."""
        config = await _ensure_single_global_sla_config(
            db_session, max_assignment_time=100, warning_threshold=60, critical_threshold=80
        )

        # 61 minutes → 61% → above 60% warning, below 80% critical
        past_warn = _utc_now_naive() - timedelta(minutes=61)
        order_warn = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED, created_at=past_warn,
        )
        result_q = await db_session.execute(
            select(Order).options(selectinload(Order.service)).where(Order.id == order_warn.id)
        )
        order_warn = result_q.scalar_one()

        svc = OperationsService()
        result_warn = await svc.check_order_sla(db_session, order_warn)
        assert result_warn["status"] == "warning"

        # 81 minutes → 81% → above 80% critical
        past_crit = _utc_now_naive() - timedelta(minutes=81)
        order_crit = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED, created_at=past_crit,
        )
        result_q2 = await db_session.execute(
            select(Order).options(selectinload(Order.service)).where(Order.id == order_crit.id)
        )
        order_crit = result_q2.scalar_one()
        result_crit = await svc.check_order_sla(db_session, order_crit)
        assert result_crit["status"] == "critical"

        config.is_active = False
        await db_session.flush()

    async def test_warning_gte_critical_rejected_on_create(self, admin_client):
        """Creating SLA config with warning >= critical returns 422."""
        resp = await admin_client.post(
            "/operations/sla/config",
            json={
                "max_assignment_time": 60,
                "max_start_time": 120,
                "warning_threshold": 90,
                "critical_threshold": 85,
            },
        )
        assert resp.status_code == 422

    async def test_warning_equal_critical_rejected_on_create(self, admin_client):
        """Creating SLA config with warning == critical returns 422."""
        resp = await admin_client.post(
            "/operations/sla/config",
            json={
                "max_assignment_time": 60,
                "max_start_time": 120,
                "warning_threshold": 80,
                "critical_threshold": 80,
            },
        )
        assert resp.status_code == 422

    async def test_warning_gte_critical_rejected_on_update(
        self, admin_client, db_session
    ):
        """Updating SLA config with warning >= critical returns 422."""
        # Create a valid config first
        config = await _ensure_single_global_sla_config(
            db_session, warning_threshold=70, critical_threshold=90
        )

        resp = await admin_client.put(
            f"/operations/sla/config/{config.id}",
            json={
                "max_assignment_time": 60,
                "max_start_time": 120,
                "warning_threshold": 95,
                "critical_threshold": 90,
            },
        )
        assert resp.status_code == 422

        config.is_active = False
        await db_session.flush()

    async def test_batch_endpoint_filters_warning_only(
        self, admin_client, db_session, customer_user, test_service
    ):
        """Batch endpoint with status_filter=warning returns only warning-level orders."""
        config = await _ensure_single_global_sla_config(
            db_session, max_assignment_time=100, warning_threshold=75, critical_threshold=90
        )

        # Create order at 76% → warning
        past = _utc_now_naive() - timedelta(minutes=76)
        await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED, created_at=past,
        )

        resp = await admin_client.get("/operations/sla/active?status_filter=warning")
        assert resp.status_code == 200
        body = resp.json()
        for order in body["orders"]:
            assert order["sla_status"] == "warning"

        config.is_active = False
        await db_session.flush()


# ---------------------------------------------------------------------------
# Discord Notification Tests (Story 8.3)
# ---------------------------------------------------------------------------


class TestDiscordNotifications:
    """Tests for SLA alert webhook dispatch, graceful degradation,
    and delivery tracking (Story 8.3).
    """

    async def test_breach_dict_includes_elapsed_expected(
        self, db_session, customer_user, booster_user, test_service
    ):
        """check_order_sla() breach dicts include elapsed_minutes and
        expected_minutes so the webhook can forward them to the bot.
        """
        await _deactivate_all_sla_configs(db_session)
        config = await _ensure_single_global_sla_config(
            db_session, max_completion_time=100, warning_threshold=75, critical_threshold=90
        )

        past = _utc_now_naive() - timedelta(minutes=80)
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.IN_PROGRESS,
            booster_id=booster_user.id,
            started_at=past,
        )
        result = await db_session.execute(
            select(Order).options(selectinload(Order.service)).where(Order.id == order.id)
        )
        order = result.scalar_one()

        svc = OperationsService()
        sla = await svc.check_order_sla(db_session, order)

        assert sla["status"] == "warning"
        assert len(sla["breaches"]) == 1
        breach = sla["breaches"][0]
        assert "elapsed_minutes" in breach
        assert "expected_minutes" in breach
        assert breach["expected_minutes"] == 100
        assert breach["elapsed_minutes"] >= 79  # ~80 min elapsed

        config.is_active = False
        await db_session.flush()

    async def test_breach_dict_elapsed_expected_on_assignment(
        self, db_session, customer_user, test_service
    ):
        """Assignment breaches also include elapsed/expected minutes."""
        await _deactivate_all_sla_configs(db_session)
        config = await _ensure_single_global_sla_config(
            db_session, max_assignment_time=10, warning_threshold=75, critical_threshold=90
        )

        past = _utc_now_naive() - timedelta(minutes=60)
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED, created_at=past,
        )
        result = await db_session.execute(
            select(Order).options(selectinload(Order.service)).where(Order.id == order.id)
        )
        order = result.scalar_one()

        svc = OperationsService()
        sla = await svc.check_order_sla(db_session, order)

        assert sla["status"] == "breached"
        breach = sla["breaches"][0]
        assert breach["type"] == "assignment"
        assert breach["elapsed_minutes"] >= 59
        assert breach["expected_minutes"] == 10

        config.is_active = False
        await db_session.flush()

    async def test_audit_log_pending_retry_status(
        self, db_session, customer_user, test_service
    ):
        """AuditLog entry with delivery_status='pending_retry' is queryable
        for the retry background task.
        """
        await _deactivate_all_sla_configs(db_session)
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
        )
        from app.services.audit_service import log_audit_event

        order_id_str = str(order.id)
        await log_audit_event(
            db_session,
            action=AuditAction.SLA_ALERT_SENT,
            resource_type="order",
            resource_id=order_id_str,
            resource_name=order.order_number,
            details={
                "breach_type": "completion",
                "alert_status": "warning",
                "percentage": 76.0,
                "delivery_status": "pending_retry",
            },
        )
        await db_session.flush()

        # Query pending_retry entries and filter in Python (avoids
        # JSON operator compatibility issues across SQLAlchemy JSON types)
        cutoff = _utc_now_naive() - timedelta(hours=4)
        result = await db_session.execute(
            select(AuditLog).where(
                AuditLog.action == AuditAction.SLA_ALERT_SENT,
                AuditLog.resource_id == order_id_str,
                AuditLog.created_at > cutoff,
            )
        )
        entries = result.scalars().all()
        pending = [e for e in entries if (e.details or {}).get("delivery_status") == "pending_retry"]
        assert len(pending) == 1
        assert pending[0].details["breach_type"] == "completion"

    async def test_audit_log_delivered_not_in_retry_query(
        self, db_session, customer_user, test_service
    ):
        """AuditLog entries with delivery_status='delivered' are not picked up
        by the retry query.
        """
        await _deactivate_all_sla_configs(db_session)
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
        )
        from app.services.audit_service import log_audit_event

        order_id_str = str(order.id)
        await log_audit_event(
            db_session,
            action=AuditAction.SLA_ALERT_SENT,
            resource_type="order",
            resource_id=order_id_str,
            resource_name=order.order_number,
            details={
                "breach_type": "completion",
                "alert_status": "critical",
                "delivery_status": "delivered",
            },
        )
        await db_session.flush()

        cutoff = _utc_now_naive() - timedelta(hours=4)
        result = await db_session.execute(
            select(AuditLog).where(
                AuditLog.action == AuditAction.SLA_ALERT_SENT,
                AuditLog.resource_id == order_id_str,
                AuditLog.created_at > cutoff,
            )
        )
        entries = result.scalars().all()
        pending = [e for e in entries if (e.details or {}).get("delivery_status") == "pending_retry"]
        assert len(pending) == 0

    async def test_deep_link_url_format(self, db_session, customer_user, test_service):
        """Verify frontend_url deep link construction."""
        from app.config import get_settings
        settings = get_settings()

        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
        )
        order_id_str = str(order.id)
        frontend_url = settings.frontend_url.rstrip("/")
        deep_link = f"{frontend_url}/admin/orders/{order_id_str}"

        assert deep_link.startswith("http")
        assert f"/admin/orders/{order_id_str}" in deep_link
        assert order_id_str in deep_link
