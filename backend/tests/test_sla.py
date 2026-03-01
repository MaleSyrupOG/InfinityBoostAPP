"""SLA monitoring tests: configuration, breach detection, stats.

Tests the SLA monitoring logic at both the API endpoint level and
the service function level.  Breach detection tests use orders with
``created_at`` set in the past to simulate elapsed time without
patching ``datetime.now``.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.models.operations import SLAConfig, SLABreach, SLABreachStatus
from app.models.order import Order, OrderStatus, Faction, Region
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
        assert body["message"] == "SLA config saved"
        assert "id" in body

    async def test_list_sla_configs(self, admin_client):
        """Admin can list SLA configs; at least one exists from prior test."""
        resp = await admin_client.get("/operations/sla/config")
        assert resp.status_code == 200
        body = resp.json()
        assert "configs" in body
        assert len(body["configs"]) >= 1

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
# SLA Breach Detection (service-level via API check endpoint)
# ---------------------------------------------------------------------------


class TestSLABreachDetection:
    """Verify SLA breach detection logic for assignment, start, and completion."""

    async def test_order_within_sla_returns_ok(
        self, admin_client, db_session, customer_user, test_service
    ):
        """A recently created pending order is within SLA (no breaches)."""
        # Create a global SLA config with generous times
        await _ensure_single_global_sla_config(db_session, max_assignment_time=9999)

        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id
        )
        resp = await admin_client.get(f"/operations/sla/check/{order.id}")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "ok"
        assert body["breaches"] == []

    async def test_assignment_breach_detected(
        self, admin_client, db_session, customer_user, test_service
    ):
        """A pending order created well past the assignment SLA is flagged as breached."""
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
            status=OrderStatus.PENDING,
            created_at=past,
        )

        resp = await admin_client.get(f"/operations/sla/check/{order.id}")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "breached"
        assert len(body["breaches"]) >= 1
        breach = body["breaches"][0]
        assert breach["type"] == "assignment"
        assert breach["status"] == "breached"
        assert breach["minutes_over"] >= 49  # 60 - 10 = 50, allowing small timing variance

        # Clean up the tight config so it does not affect other tests
        config.is_active = False
        await db_session.flush()

    async def test_assignment_warning_detected(
        self, admin_client, db_session, customer_user, test_service
    ):
        """A pending order past the warning threshold but not yet breached shows warning."""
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
            status=OrderStatus.PENDING,
            created_at=past,
        )

        resp = await admin_client.get(f"/operations/sla/check/{order.id}")
        assert resp.status_code == 200, resp.text
        body = resp.json()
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

        resp = await admin_client.get(f"/operations/sla/check/{order.id}")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "breached"
        start_breach = next(
            (b for b in body["breaches"] if b["type"] == "start"), None
        )
        assert start_breach is not None
        assert start_breach["status"] == "breached"
        assert start_breach["minutes_over"] >= 49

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

        resp = await admin_client.get(f"/operations/sla/check/{order.id}")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "breached"
        comp_breach = next(
            (b for b in body["breaches"] if b["type"] == "completion"), None
        )
        assert comp_breach is not None
        assert comp_breach["status"] == "breached"
        assert comp_breach["minutes_over"] >= 89

        config.is_active = False
        await db_session.flush()

    async def test_no_sla_config_returns_no_sla(
        self, admin_client, db_session, customer_user, test_service
    ):
        """When no SLA config exists, check returns status 'no_sla'."""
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

        resp = await admin_client.get(f"/operations/sla/check/{order.id}")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "no_sla"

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

        resp = await admin_client.get(f"/operations/sla/check/{order.id}")
        assert resp.status_code == 200, resp.text
        body = resp.json()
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
