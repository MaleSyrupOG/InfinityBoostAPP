"""Order edge case tests: optimistic concurrency, stuck detection, partial completion, recovery.

Tests the following acceptance criteria:
- AC#2: Optimistic concurrency control (version column)
- AC#1: Stuck order detection
- AC#4: Partial completion review
- AC#5: Recovery scan
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from unittest.mock import patch, AsyncMock

import pytest
from sqlalchemy import select, update

from app.models.order import (
    Order, OrderStatus, OrderBooster, OrderBoosterStatus,
    BoosterRole, BoostStep, Faction, Region, _utc_now_naive,
)
from app.models.audit import AuditLog, AuditAction
from app.models.customer import OrderProgress
from app.models.customer_experience import OrderScreenshot
from app.models.user import User, UserRole
from app.services.recovery_service import scan_transitional_orders
from app.services.stuck_order_service import check_stuck_orders
from app.utils.code_generation import generate_payment_code

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _create_order_in_db(
    db_session,
    customer_id: uuid.UUID,
    service_id: uuid.UUID,
    *,
    status: OrderStatus = OrderStatus.CONFIRMED,
    booster_id: uuid.UUID | None = None,
    total_gold: int = 50000,
    version: int = 1,
    updated_at=None,
    step_updated_at=None,
    roll_ends_at=None,
    current_step=None,
    started_at=None,
) -> Order:
    """Insert an order directly into the DB for test setup."""
    now = _utc_now_naive()
    order = Order(
        id=uuid.uuid4(),
        order_number=f"WOW-EC{uuid.uuid4().hex[:6].upper()}",
        customer_id=customer_id,
        service_id=service_id,
        booster_id=booster_id,
        status=status,
        total_gold=total_gold,
        gold_paid=0,
        character_name="Testchar",
        character_realm="Silvermoon",
        faction=Faction.HORDE,
        region=Region.EU,
        verification_code=generate_payment_code(),
        version=version,
        created_at=now,
        updated_at=updated_at or now,
        started_at=started_at if started_at is not None else (now if status == OrderStatus.IN_PROGRESS else None),
        step_updated_at=step_updated_at,
        roll_ends_at=roll_ends_at,
        current_step=current_step,
    )
    db_session.add(order)
    await db_session.flush()
    return order


# ============================================================================
# Task 15: Optimistic Concurrency Tests
# ============================================================================


class TestOptimisticConcurrency:
    """Tests for version-based optimistic concurrency control."""

    @patch("app.routers.admin.orders.manager", new_callable=AsyncMock)
    async def test_override_with_correct_version_succeeds(
        self, mock_manager, admin_client, db_session, customer_user, test_service
    ):
        """Override with matching version succeeds and increments version."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.IN_PROGRESS, version=1,
        )
        await db_session.commit()

        resp = await admin_client.post(
            f"/admin/orders/{order.id}/override-status",
            json={"status": "completed", "reason": "Test override", "version": 1},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "completed"
        assert data["version"] == 3  # the status and its last stage

    @patch("app.routers.admin.orders.manager", new_callable=AsyncMock)
    async def test_override_with_stale_version_returns_409(
        self, mock_manager, admin_client, db_session, customer_user, test_service
    ):
        """Override with stale version returns 409 Conflict."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.IN_PROGRESS, version=3,
        )
        await db_session.commit()

        resp = await admin_client.post(
            f"/admin/orders/{order.id}/override-status",
            json={"status": "completed", "reason": "Test override", "version": 1},
        )
        assert resp.status_code == 409
        assert "concurrently" in resp.json()["detail"].lower()

    @patch("app.routers.admin.orders.manager", new_callable=AsyncMock)
    async def test_override_without_version_succeeds(
        self, mock_manager, admin_client, db_session, customer_user, test_service
    ):
        """Override without version (backward compat) succeeds, version incremented."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.IN_PROGRESS, version=1,
        )
        await db_session.commit()

        resp = await admin_client.post(
            f"/admin/orders/{order.id}/override-status",
            json={"status": "completed", "reason": "No version check"},
        )
        assert resp.status_code == 200
        assert resp.json()["version"] == 3

    async def test_reassign_with_stale_version_returns_409(
        self, admin_client, db_session, customer_user, booster_user, test_service
    ):
        """Reassign with stale version returns 409."""
        # Create second booster for reassignment target
        booster2 = User(
            id=uuid.uuid4(),
            discord_id=f"test_b2_{uuid.uuid4().hex[:8]}",
            discord_username="Booster2",
            role=UserRole.BOOSTER,
            roles=["customer", "booster"],
            is_guild_member=True,
            is_available=True,
            created_at=_utc_now_naive(),
            updated_at=_utc_now_naive(),
        )
        db_session.add(booster2)
        await db_session.flush()

        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.IN_PROGRESS, booster_id=booster_user.id, version=5,
        )
        ob = OrderBooster(
            order_id=order.id, booster_id=booster_user.id,
            role=BoosterRole.LEAD, status=OrderBoosterStatus.ACTIVE,
            invited_at=_utc_now_naive(), accepted_at=_utc_now_naive(),
        )
        db_session.add(ob)
        await db_session.commit()

        resp = await admin_client.post(
            f"/admin/orders/{order.id}/reassign",
            json={"new_booster_id": str(booster2.id), "reason": "Stale test", "version": 1},
        )
        assert resp.status_code == 409

    @patch("app.routers.customer_experience.manager", new_callable=AsyncMock)
    async def test_step_update_by_reassigned_booster_returns_409(
        self, mock_manager, booster_client, db_session, customer_user, booster_user, test_service
    ):
        """Step update from a booster who was reassigned returns 409."""
        # Create order assigned to a different booster
        other_booster = User(
            id=uuid.uuid4(),
            discord_id=f"test_ob_{uuid.uuid4().hex[:8]}",
            discord_username="OtherBooster",
            role=UserRole.BOOSTER,
            roles=["customer", "booster"],
            is_guild_member=True,
            created_at=_utc_now_naive(),
            updated_at=_utc_now_naive(),
        )
        db_session.add(other_booster)
        await db_session.flush()

        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.IN_PROGRESS,
            booster_id=other_booster.id,  # Assigned to other booster, not test booster
            current_step=BoostStep.WAITING,
        )
        db_session.add(OrderBooster(
            order_id=order.id, booster_id=booster_user.id, role=BoosterRole.LEAD, status=OrderBoosterStatus.REASSIGNED,
        ))
        await db_session.commit()

        # booster_client is authenticated as booster_user (not other_booster)
        resp = await booster_client.patch(
            f"/orders/{order.id}/tracking",
            json={"step": "preparing"},
        )
        assert resp.status_code == 409
        assert "reassigned" in resp.json()["detail"].lower()

    async def test_version_field_in_order_response(
        self, admin_client, db_session, customer_user, test_service
    ):
        """Version field is present in order response."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            version=7,
        )
        await db_session.commit()

        resp = await admin_client.get("/orders")
        assert resp.status_code == 200
        orders = resp.json().get("orders", [])
        matching = [o for o in orders if o["id"] == str(order.id)]
        assert len(matching) == 1
        assert matching[0]["version"] == 7


# ============================================================================
# Task 16: Stuck Order Detection Tests
# ============================================================================


class TestStuckOrderDetection:
    """Tests for stuck order detection service."""

    async def test_confirmed_with_booster_stuck(
        self, db_session, customer_user, booster_user, test_service
    ):
        """Order stuck in CONFIRMED with booster assigned for 2x SLA is flagged."""
        from app.services.stuck_order_service import check_stuck_orders

        old_time = _utc_now_naive() - timedelta(hours=5)
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            booster_id=booster_user.id,
            updated_at=old_time,
        )
        await db_session.commit()

        flagged = await check_stuck_orders(db_session)
        flagged_ids = [f["order_id"] for f in flagged]
        assert str(order.id) in flagged_ids

    async def test_in_progress_no_step_update_stuck(
        self, db_session, customer_user, booster_user, test_service
    ):
        """Order stuck in IN_PROGRESS with no step update for 2x SLA is flagged."""
        from app.services.stuck_order_service import check_stuck_orders

        old_time = _utc_now_naive() - timedelta(hours=7)
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.IN_PROGRESS,
            booster_id=booster_user.id,
            step_updated_at=old_time,
            started_at=old_time,
        )
        await db_session.commit()

        flagged = await check_stuck_orders(db_session)
        flagged_ids = [f["order_id"] for f in flagged]
        assert str(order.id) in flagged_ids

    async def test_expired_rolling_detected(
        self, db_session, customer_user, test_service
    ):
        """Expired ROLLING order detected."""
        from app.services.stuck_order_service import check_stuck_orders

        expired_time = _utc_now_naive() - timedelta(minutes=30)
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.ROLLING,
            roll_ends_at=expired_time,
        )
        await db_session.commit()

        flagged = await check_stuck_orders(db_session)
        flagged_ids = [f["order_id"] for f in flagged]
        assert str(order.id) in flagged_ids

    async def test_healthy_order_not_flagged(
        self, db_session, customer_user, booster_user, test_service
    ):
        """Healthy active order is NOT flagged."""
        from app.services.stuck_order_service import check_stuck_orders

        recent_time = _utc_now_naive() - timedelta(minutes=5)
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.IN_PROGRESS,
            booster_id=booster_user.id,
            step_updated_at=recent_time,
            started_at=recent_time,
        )
        await db_session.commit()

        flagged = await check_stuck_orders(db_session)
        flagged_ids = [f["order_id"] for f in flagged]
        assert str(order.id) not in flagged_ids

    async def test_already_flagged_not_reflagged(
        self, db_session, customer_user, booster_user, test_service
    ):
        """Already-flagged order within 24h is not re-flagged (dedup)."""
        from app.services.stuck_order_service import check_stuck_orders

        old_time = _utc_now_naive() - timedelta(hours=5)
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            booster_id=booster_user.id,
            updated_at=old_time,
        )
        await db_session.commit()

        # First call should flag it
        flagged1 = await check_stuck_orders(db_session)
        assert any(f["order_id"] == str(order.id) for f in flagged1)

        # Second call should NOT re-flag (dedup within 24h)
        flagged2 = await check_stuck_orders(db_session)
        assert not any(f["order_id"] == str(order.id) for f in flagged2)

    async def test_audit_log_created_for_flagged_order(
        self, db_session, customer_user, booster_user, test_service
    ):
        """Audit log entry is created for each flagged order."""
        from app.services.stuck_order_service import check_stuck_orders

        old_time = _utc_now_naive() - timedelta(hours=5)
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            booster_id=booster_user.id,
            updated_at=old_time,
        )
        await db_session.commit()

        await check_stuck_orders(db_session)

        result = await db_session.execute(
            select(AuditLog).where(
                AuditLog.action == AuditAction.ORDER_FLAGGED_STUCK,
                AuditLog.resource_id == str(order.id),
            )
        )
        logs = result.scalars().all()
        assert [one.user_name for one in logs] == ["System"]


# What a booster posts of their order: the text of /booster progress, or a picture on the web
POSTS = {
    "an update": lambda order, who, when: OrderProgress(order_id=order.id, booster_id=who.id, message="The second boss is down", created_at=when),
    "a picture": lambda order, who, when: OrderScreenshot(order_id=order.id, booster_id=who.id, image_url="/uploads/a.png", created_at=when),
}
# Each look for the orders that do not move, with how long it waits
LOOKS = pytest.mark.parametrize("look, waits", [(check_stuck_orders, timedelta(hours=6)), (scan_transitional_orders, timedelta(hours=24))], ids=[
    "every five minutes", "after a restart"])


@LOOKS
@pytest.mark.parametrize("post", POSTS.values(), ids=POSTS)
async def test_an_order_that_its_booster_tells_about_is_not_stuck(post, look, waits, db_session, customer_user, booster_user, test_service):
    now = _utc_now_naive()
    quiet, told, told_before = [await _create_order_in_db(
        db_session, customer_user.id, test_service.id, status=OrderStatus.IN_PROGRESS, booster_id=booster_user.id,
        **dict.fromkeys(("updated_at", "step_updated_at", "started_at"), now - timedelta(days=9)),
    ) for _ in range(3)]
    last = now - waits - timedelta(hours=1)
    db_session.add_all([
        post(told, booster_user, now - timedelta(days=8)), post(told, booster_user, now - timedelta(hours=1)), post(told_before, booster_user, last),
    ])
    await db_session.commit()

    stuck = {one["order_number"]: one for one in await look(db_session)}

    assert stuck.keys() == {quiet.order_number, told_before.order_number}
    # The time runs from the last thing that somebody said of it
    assert stuck[told_before.order_number]["last_update"] == last.isoformat()
    if look is check_stuck_orders:
        assert (stuck[told_before.order_number]["hours_stuck"], stuck[quiet.order_number]["hours_stuck"]) == (7.0, 216.0)


@LOOKS
@pytest.mark.parametrize("post", POSTS.values(), ids=POSTS)
async def test_what_is_said_of_an_order_does_not_start_it(post, look, waits, db_session, customer_user, booster_user, test_service):
    now = _utc_now_naive()
    order = await _create_order_in_db(
        db_session, customer_user.id, test_service.id, status=OrderStatus.CONFIRMED, booster_id=booster_user.id, updated_at=now - timedelta(days=2),
    )
    db_session.add(post(order, booster_user, now - timedelta(hours=1)))
    await db_session.commit()

    assert [one["order_number"] for one in await look(db_session)] == [order.order_number]


@LOOKS
async def test_the_audit_log_says_why_an_order_is_stuck_in_the_words_of_the_alert(
    look, waits, db_session, customer_user, booster_user, test_service, admin_client,
):
    now = _utc_now_naive()
    old = {"updated_at": now - timedelta(days=2), "roll_ends_at": now - timedelta(days=2)}
    says = {
        OrderStatus.CONFIRMED: "Its booster has not started it",
        OrderStatus.IN_PROGRESS: "Its stage has not changed, and nobody has posted a new update",
        OrderStatus.ROLLING: "Its roll is over, and nobody has it",
    }
    for status in says:
        await _create_order_in_db(db_session, customer_user.id, test_service.id, status=status, booster_id=booster_user.id, **old)
    await db_session.commit()

    alert = {one["order_number"]: one["reason"] for one in await look(db_session)}  # the bot writes it as it comes

    lines = (await admin_client.get("/admin/audit-logs")).json()["logs"]
    assert {one["resource_name"]: one["details"]["reason"] for one in lines if one["resource_name"] in alert} == alert
    assert sorted(alert.values()) == sorted(says.values())


async def test_so_does_the_one_that_nobody_has_touched_for_three_days(db_session, customer_user, booster_user, test_service):
    order = await _create_order_in_db(
        db_session, customer_user.id, test_service.id, status=OrderStatus.CONFIRMED, updated_at=_utc_now_naive() - timedelta(days=4),
    )
    await db_session.commit()

    assert [(one["order_number"], one["reason"]) for one in await scan_transitional_orders(db_session)] == [
        (order.order_number, "Nothing in it has changed for three days")]


# ============================================================================
# Task 17: Partial Completion Review Tests
# ============================================================================


class TestPartialCompletionReview:
    """Tests for the admin partial completion review endpoint."""

    @patch("app.routers.admin.orders.manager", new_callable=AsyncMock)
    async def test_complete_decision_sets_completed(
        self, mock_manager, admin_client, db_session, customer_user, booster_user, test_service
    ):
        """Admin marks IN_PROGRESS order as complete via partial review."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.IN_PROGRESS,
            booster_id=booster_user.id,
        )
        await db_session.commit()

        resp = await admin_client.post(
            f"/admin/orders/{order.id}/review-partial-completion",
            json={"decision": "complete", "reason": "All objectives met"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "completed"
        assert data["completed_at"] is not None

    @patch("app.routers.admin.orders.manager", new_callable=AsyncMock)
    async def test_continue_decision_no_status_change(
        self, mock_manager, admin_client, db_session, customer_user, booster_user, test_service
    ):
        """Admin approves continuation — status unchanged, audit log recorded."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.IN_PROGRESS,
            booster_id=booster_user.id,
        )
        await db_session.commit()

        resp = await admin_client.post(
            f"/admin/orders/{order.id}/review-partial-completion",
            json={"decision": "continue", "reason": "Booster needs more time"},
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "in_progress"

    @patch("app.routers.admin.orders.manager", new_callable=AsyncMock)
    async def test_reassign_decision_returns_success(
        self, mock_manager, admin_client, db_session, customer_user, booster_user, test_service
    ):
        """Decision 'reassign' returns success (no status change, audit recorded)."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.IN_PROGRESS,
            booster_id=booster_user.id,
        )
        await db_session.commit()

        resp = await admin_client.post(
            f"/admin/orders/{order.id}/review-partial-completion",
            json={"decision": "reassign", "reason": "Needs specialist"},
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "in_progress"

    async def test_non_admin_cannot_access(
        self, customer_client, db_session, customer_user, test_service
    ):
        """Non-admin cannot access the partial completion review endpoint."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.IN_PROGRESS,
        )
        await db_session.commit()

        resp = await customer_client.post(
            f"/admin/orders/{order.id}/review-partial-completion",
            json={"decision": "complete", "reason": "Test"},
        )
        assert resp.status_code == 403

    @patch("app.routers.admin.orders.manager", new_callable=AsyncMock)
    async def test_cannot_review_non_in_progress(
        self, mock_manager, admin_client, db_session, customer_user, test_service
    ):
        """Cannot review order not in IN_PROGRESS status."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
        )
        await db_session.commit()

        resp = await admin_client.post(
            f"/admin/orders/{order.id}/review-partial-completion",
            json={"decision": "complete", "reason": "Test"},
        )
        assert resp.status_code == 400
        assert "IN_PROGRESS" in resp.json()["detail"]

    @patch("app.routers.admin.orders.manager", new_callable=AsyncMock)
    async def test_audit_log_records_decision(
        self, mock_manager, admin_client, db_session, customer_user, booster_user, test_service
    ):
        """Audit log records the decision and reason."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.IN_PROGRESS,
            booster_id=booster_user.id,
        )
        await db_session.commit()

        await admin_client.post(
            f"/admin/orders/{order.id}/review-partial-completion",
            json={"decision": "continue", "reason": "Audit test"},
        )

        result = await db_session.execute(
            select(AuditLog).where(
                AuditLog.action == AuditAction.ORDER_PARTIAL_COMPLETION_REVIEWED,
                AuditLog.resource_id == str(order.id),
            )
        )
        logs = result.scalars().all()
        assert len(logs) >= 1
        assert logs[-1].details["decision"] == "continue"
        assert logs[-1].details["reason"] == "Audit test"


# ============================================================================
# Task 18: Recovery Scan Tests
# ============================================================================


class TestRecoveryScan:
    """Tests for the startup recovery scan service."""

    async def test_expired_rolling_flagged(
        self, db_session, customer_user, test_service
    ):
        """Expired rolling order flagged during scan."""
        from app.services.recovery_service import scan_transitional_orders

        expired_time = _utc_now_naive() - timedelta(hours=1)
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.ROLLING,
            roll_ends_at=expired_time,
        )
        await db_session.commit()

        flagged = await scan_transitional_orders(db_session)
        flagged_ids = [f["order_id"] for f in flagged]
        assert str(order.id) in flagged_ids

    async def test_stale_confirmed_flagged(
        self, db_session, customer_user, booster_user, test_service
    ):
        """Stale confirmed order flagged during scan."""
        from app.services.recovery_service import scan_transitional_orders

        old_time = _utc_now_naive() - timedelta(hours=25)
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            booster_id=booster_user.id,
            updated_at=old_time,
        )
        await db_session.commit()

        flagged = await scan_transitional_orders(db_session)
        flagged_ids = [f["order_id"] for f in flagged]
        assert str(order.id) in flagged_ids

    async def test_stale_in_progress_flagged(
        self, db_session, customer_user, booster_user, test_service
    ):
        """Stale in_progress order flagged during scan."""
        from app.services.recovery_service import scan_transitional_orders

        old_time = _utc_now_naive() - timedelta(hours=25)
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.IN_PROGRESS,
            booster_id=booster_user.id,
            step_updated_at=old_time,
            started_at=old_time,
        )
        await db_session.commit()

        flagged = await scan_transitional_orders(db_session)
        flagged_ids = [f["order_id"] for f in flagged]
        assert str(order.id) in flagged_ids

    async def test_healthy_orders_not_flagged(
        self, db_session, customer_user, test_service
    ):
        """Healthy recently-updated orders are not flagged."""
        from app.services.recovery_service import scan_transitional_orders

        recent_time = _utc_now_naive() - timedelta(minutes=10)
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            updated_at=recent_time,
        )
        await db_session.commit()

        flagged = await scan_transitional_orders(db_session)
        flagged_ids = [f["order_id"] for f in flagged]
        assert str(order.id) not in flagged_ids

    async def test_terminal_orders_never_flagged(
        self, db_session, customer_user, test_service
    ):
        """Terminal orders (COMPLETED, CANCELLED) never flagged."""
        from app.services.recovery_service import scan_transitional_orders

        old_time = _utc_now_naive() - timedelta(hours=100)
        order1 = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.COMPLETED,
            updated_at=old_time,
        )
        order2 = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CANCELLED,
            updated_at=old_time,
        )
        await db_session.commit()

        flagged = await scan_transitional_orders(db_session)
        flagged_ids = [f["order_id"] for f in flagged]
        assert str(order1.id) not in flagged_ids
        assert str(order2.id) not in flagged_ids

    async def test_recovery_scan_does_not_modify_status(
        self, db_session, customer_user, booster_user, test_service
    ):
        """Recovery scan does NOT modify order status."""
        from app.services.recovery_service import scan_transitional_orders

        old_time = _utc_now_naive() - timedelta(hours=25)
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            booster_id=booster_user.id,
            updated_at=old_time,
        )
        await db_session.commit()

        await scan_transitional_orders(db_session)

        # Reload the order and verify status is unchanged
        result = await db_session.execute(
            select(Order).where(Order.id == order.id)
        )
        refreshed = result.scalar_one()
        assert refreshed.status == OrderStatus.CONFIRMED

    async def test_recovery_scan_deduplicates_within_one_hour(
        self, db_session, customer_user, booster_user, test_service
    ):
        """Recovery scan deduplicates within 1-hour window (rapid restarts)."""
        from app.services.recovery_service import scan_transitional_orders

        old_time = _utc_now_naive() - timedelta(hours=25)
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED,
            booster_id=booster_user.id,
            updated_at=old_time,
        )
        await db_session.commit()

        # First scan should flag the order
        flagged_first = await scan_transitional_orders(db_session)
        assert any(f["order_id"] == str(order.id) for f in flagged_first)

        # Second scan within 1 hour should NOT re-flag
        flagged_second = await scan_transitional_orders(db_session)
        assert not any(f["order_id"] == str(order.id) for f in flagged_second)
