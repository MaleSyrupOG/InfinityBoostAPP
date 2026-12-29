"""Tests for tier evaluation and assignment service.

Tests run against a real PostgreSQL test database via SSH tunnel.
Requires TEST_DATABASE_URL environment variable.
"""

import uuid
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from sqlalchemy import select

from app.models.marketing import AdvertiserTier, TierChangeTrigger, TierHistory
from app.models.order import Order, OrderStatus, Region, Faction
from app.models.audit import AuditLog, AuditAction
from app.models.user import User
from app.services import tier_service


def _utc_now_naive():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).replace(tzinfo=None)


@pytest_asyncio.fixture(loop_scope="session")
async def tier_configs(db_session):
    """The tiers that conftest.py saves."""
    return await tier_service.get_active_configs(db_session)


def _make_order(advertiser_id, service_id, status, created_at=None):
    """Helper to build an Order object for tier evaluation tests."""
    from app.utils.code_generation import generate_payment_code
    now = created_at or _utc_now_naive()
    return Order(
        id=uuid.uuid4(),
        order_number=f"ORD-{uuid.uuid4().hex[:8].upper()}",
        customer_id=advertiser_id,  # self-referential for simplicity
        advertiser_id=advertiser_id,
        service_id=service_id,
        status=status,
        total_gold=50000,
        gold_paid=0,
        region=Region.EU,
        faction=Faction.ALLIANCE,
        character_name="TestChar",
        character_realm="TestRealm",
        verification_code=generate_payment_code(),
        created_at=now,
        updated_at=now,
    )


@pytest.mark.asyncio(loop_scope="session")
async def test_evaluate_advertiser_bronze_default(db_session, advertiser_user, tier_configs):
    """New advertiser with no orders evaluates to Bronze."""
    # Create a fresh advertiser with no orders
    fresh_advertiser = User(
        id=uuid.uuid4(),
        discord_id=f"tier_test_fresh_{uuid.uuid4().hex[:8]}",
        discord_username="FreshAdvertiser",
        role="advertiser",
        roles=["customer", "advertiser"],
        is_guild_member=True,
        created_at=_utc_now_naive(),
        updated_at=_utc_now_naive(),
    )
    db_session.add(fresh_advertiser)
    await db_session.commit()

    result = await tier_service.evaluate_advertiser(db_session, fresh_advertiser.id)
    assert result == AdvertiserTier.BRONZE


@pytest.mark.asyncio(loop_scope="session")
async def test_evaluate_advertiser_silver_threshold(db_session, test_service, tier_configs):
    """Advertiser with 10+ completed orders and >=80% completion rate evaluates to Silver."""
    adv = User(
        id=uuid.uuid4(),
        discord_id=f"tier_silver_{uuid.uuid4().hex[:8]}",
        discord_username="SilverAdvertiser",
        role="advertiser",
        roles=["customer", "advertiser"],
        is_guild_member=True,
        created_at=_utc_now_naive(),
        updated_at=_utc_now_naive(),
    )
    db_session.add(adv)
    await db_session.flush()

    now = _utc_now_naive()
    # 10 completed, 2 cancelled = 83.3% completion rate (>80%)
    orders = []
    for _ in range(10):
        orders.append(_make_order(adv.id, test_service.id, OrderStatus.COMPLETED, now))
    for _ in range(2):
        orders.append(_make_order(adv.id, test_service.id, OrderStatus.CANCELLED, now))
    db_session.add_all(orders)
    await db_session.commit()

    result = await tier_service.evaluate_advertiser(db_session, adv.id)
    assert result == AdvertiserTier.SILVER


@pytest.mark.asyncio(loop_scope="session")
async def test_evaluate_advertiser_highest_qualifying(db_session, test_service, tier_configs):
    """Advertiser qualifying for multiple tiers gets the highest."""
    adv = User(
        id=uuid.uuid4(),
        discord_id=f"tier_gold_{uuid.uuid4().hex[:8]}",
        discord_username="GoldAdvertiser",
        role="advertiser",
        roles=["customer", "advertiser"],
        is_guild_member=True,
        created_at=_utc_now_naive(),
        updated_at=_utc_now_naive(),
    )
    db_session.add(adv)
    await db_session.flush()

    now = _utc_now_naive()
    # 28 completed, 2 cancelled = 93.3% completion rate, 28 orders >= Gold(25) threshold
    orders = []
    for _ in range(28):
        orders.append(_make_order(adv.id, test_service.id, OrderStatus.COMPLETED, now))
    for _ in range(2):
        orders.append(_make_order(adv.id, test_service.id, OrderStatus.CANCELLED, now))
    db_session.add_all(orders)
    await db_session.commit()

    result = await tier_service.evaluate_advertiser(db_session, adv.id)
    assert result == AdvertiserTier.GOLD


@pytest.mark.asyncio(loop_scope="session")
async def test_evaluate_advertiser_completion_rate_below_threshold(db_session, test_service, tier_configs):
    """High order count but low completion rate stays at lower tier."""
    adv = User(
        id=uuid.uuid4(),
        discord_id=f"tier_lowrate_{uuid.uuid4().hex[:8]}",
        discord_username="LowRateAdvertiser",
        role="advertiser",
        roles=["customer", "advertiser"],
        is_guild_member=True,
        created_at=_utc_now_naive(),
        updated_at=_utc_now_naive(),
    )
    db_session.add(adv)
    await db_session.flush()

    now = _utc_now_naive()
    # 30 completed, 20 cancelled = 60% completion rate
    # Has enough orders for Gold (25) but rate < Silver (80%)
    orders = []
    for _ in range(30):
        orders.append(_make_order(adv.id, test_service.id, OrderStatus.COMPLETED, now))
    for _ in range(20):
        orders.append(_make_order(adv.id, test_service.id, OrderStatus.CANCELLED, now))
    db_session.add_all(orders)
    await db_session.commit()

    result = await tier_service.evaluate_advertiser(db_session, adv.id)
    # Bronze has min_completion_rate=0.0, so it qualifies there
    assert result == AdvertiserTier.BRONZE


@pytest.mark.asyncio(loop_scope="session")
async def test_assign_tier_writes_history(db_session, tier_configs):
    """Assign tier creates TierHistory entry with correct fields."""
    # Use a dedicated user to avoid polluting shared fixtures
    adv = User(
        id=uuid.uuid4(),
        discord_id=f"tier_hist_{uuid.uuid4().hex[:8]}",
        discord_username="HistoryTestAdv",
        role="advertiser",
        roles=["customer", "advertiser"],
        is_guild_member=True,
        created_at=_utc_now_naive(),
        updated_at=_utc_now_naive(),
    )
    db_session.add(adv)
    await db_session.commit()

    history = await tier_service.assign_tier(
        db=db_session,
        user_id=adv.id,
        new_tier=AdvertiserTier.SILVER,
        trigger=TierChangeTrigger.ADMIN_OVERRIDE,
        triggered_by_id=None,
        reason="Test promotion",
    )
    await db_session.commit()

    assert history.user_id == adv.id
    assert history.new_tier == AdvertiserTier.SILVER
    assert history.trigger == TierChangeTrigger.ADMIN_OVERRIDE
    assert history.reason == "Test promotion"


@pytest.mark.asyncio(loop_scope="session")
async def test_assign_tier_writes_audit_log(db_session, admin_user, tier_configs):
    """Assign tier creates AuditLog entry."""
    adv = User(
        id=uuid.uuid4(),
        discord_id=f"tier_audit_{uuid.uuid4().hex[:8]}",
        discord_username="AuditTestAdv",
        role="advertiser",
        roles=["customer", "advertiser"],
        is_guild_member=True,
        created_at=_utc_now_naive(),
        updated_at=_utc_now_naive(),
    )
    db_session.add(adv)
    await db_session.commit()

    await tier_service.assign_tier(
        db=db_session,
        user_id=adv.id,
        new_tier=AdvertiserTier.GOLD,
        trigger=TierChangeTrigger.ADMIN_OVERRIDE,
        triggered_by_id=admin_user.id,
        reason="Audit log test",
    )
    await db_session.commit()

    # Check audit log
    audit_result = await db_session.execute(
        select(AuditLog)
        .where(AuditLog.resource_id == str(adv.id))
        .where(AuditLog.action == AuditAction.TIER_PROMOTED)
        .order_by(AuditLog.created_at.desc())
    )
    audit = audit_result.scalars().first()
    assert audit is not None
    assert audit.details["old_tier"] == "bronze"
    assert audit.details["new_tier"] == "gold"


@pytest.mark.asyncio(loop_scope="session")
async def test_assign_tier_updates_user(db_session, tier_configs):
    """Assign tier updates User.advertiser_tier."""
    adv = User(
        id=uuid.uuid4(),
        discord_id=f"tier_update_{uuid.uuid4().hex[:8]}",
        discord_username="UpdateTestAdv",
        role="advertiser",
        roles=["customer", "advertiser"],
        is_guild_member=True,
        created_at=_utc_now_naive(),
        updated_at=_utc_now_naive(),
    )
    db_session.add(adv)
    await db_session.commit()

    await tier_service.assign_tier(
        db=db_session,
        user_id=adv.id,
        new_tier=AdvertiserTier.PLATINUM,
        trigger=TierChangeTrigger.ADMIN_OVERRIDE,
    )
    await db_session.commit()

    result = await db_session.execute(select(User).where(User.id == adv.id))
    updated_user = result.scalar_one()
    assert updated_user.advertiser_tier == AdvertiserTier.PLATINUM


def test_validate_configs_monotonic():
    """Valid configs pass validation."""
    configs = [
        {"name": "Bronze", "sort_order": 1, "min_orders_30d": 0, "min_completion_rate": 0.0},
        {"name": "Silver", "sort_order": 2, "min_orders_30d": 10, "min_completion_rate": 0.80},
        {"name": "Gold", "sort_order": 3, "min_orders_30d": 25, "min_completion_rate": 0.85},
        {"name": "Platinum", "sort_order": 4, "min_orders_30d": 50, "min_completion_rate": 0.90},
    ]
    tier_service.validate_configs(configs)  # Should not raise


def test_validate_configs_non_monotonic_rejected():
    """Non-monotonic min_orders_30d raises ValueError."""
    configs = [
        {"name": "Bronze", "sort_order": 1, "min_orders_30d": 0, "min_completion_rate": 0.0},
        {"name": "Silver", "sort_order": 2, "min_orders_30d": 10, "min_completion_rate": 0.80},
        {"name": "Gold", "sort_order": 3, "min_orders_30d": 8, "min_completion_rate": 0.85},  # Less than Silver's 10
        {"name": "Platinum", "sort_order": 4, "min_orders_30d": 50, "min_completion_rate": 0.90},
    ]
    with pytest.raises(ValueError, match="Gold has to ask for more completed orders than Silver: 8 is not more than 10"):
        tier_service.validate_configs(configs)


def test_validate_configs_completion_rate_non_monotonic_rejected():
    """Non-monotonic min_completion_rate raises ValueError."""
    configs = [
        {"name": "Bronze", "sort_order": 1, "min_orders_30d": 0, "min_completion_rate": 0.0},
        {"name": "Silver", "sort_order": 2, "min_orders_30d": 10, "min_completion_rate": 0.80},
        {"name": "Gold", "sort_order": 3, "min_orders_30d": 25, "min_completion_rate": 0.50},  # Less than Silver's 0.80
        {"name": "Platinum", "sort_order": 4, "min_orders_30d": 50, "min_completion_rate": 0.90},
    ]
    with pytest.raises(ValueError, match="Gold cannot ask for a lower completion rate than Silver: 50% is less than 80%"):
        tier_service.validate_configs(configs)


@pytest.mark.asyncio(loop_scope="session")
async def test_assign_tier_same_tier_raises(db_session, tier_configs):
    """Assigning the same tier raises ValueError."""
    adv = User(
        id=uuid.uuid4(),
        discord_id=f"tier_same_{uuid.uuid4().hex[:8]}",
        discord_username="SameTierAdv",
        role="advertiser",
        roles=["customer", "advertiser"],
        is_guild_member=True,
        created_at=_utc_now_naive(),
        updated_at=_utc_now_naive(),
    )
    db_session.add(adv)
    await db_session.commit()

    with pytest.raises(ValueError, match="already at tier"):
        await tier_service.assign_tier(
            db=db_session,
            user_id=adv.id,
            new_tier=AdvertiserTier.BRONZE,
            trigger=TierChangeTrigger.ADMIN_OVERRIDE,
        )


# ==================== Story 6.6: Promotion ====================


def _make_advertiser(tier=AdvertiserTier.BRONZE):
    """Helper to create an advertiser user at a given tier."""
    return User(
        id=uuid.uuid4(),
        discord_id=f"tier66_{uuid.uuid4().hex[:8]}",
        discord_username=f"TestAdv_{uuid.uuid4().hex[:6]}",
        role="advertiser",
        roles=["customer", "advertiser"],
        is_guild_member=True,
        advertiser_tier=tier,
        created_at=_utc_now_naive(),
        updated_at=_utc_now_naive(),
    )


@pytest.mark.asyncio(loop_scope="session")
async def test_promotion_on_order_completion(db_session, test_service, tier_configs):
    """Order completion triggers tier promotion via evaluate_advertiser when metrics qualify."""
    adv = _make_advertiser(tier=AdvertiserTier.BRONZE)
    db_session.add(adv)
    await db_session.flush()

    now = _utc_now_naive()
    # 10 completed, 2 cancelled = 83.3% completion rate -> qualifies for Silver
    orders = []
    for _ in range(10):
        orders.append(_make_order(adv.id, test_service.id, OrderStatus.COMPLETED, now))
    for _ in range(2):
        orders.append(_make_order(adv.id, test_service.id, OrderStatus.CANCELLED, now))
    db_session.add_all(orders)
    await db_session.flush()

    # Evaluate and check promotion
    evaluated = await tier_service.evaluate_advertiser(db_session, adv.id)
    assert evaluated == AdvertiserTier.SILVER

    # Actually promote via assign_tier (same as order completion path)
    history = await tier_service.assign_tier(
        db=db_session,
        user_id=adv.id,
        new_tier=evaluated,
        trigger=TierChangeTrigger.ORDER_COMPLETION,
        reason="Promoted on order completion",
    )
    await db_session.commit()

    assert history.new_tier == AdvertiserTier.SILVER
    assert history.trigger == TierChangeTrigger.ORDER_COMPLETION

    # Verify TierHistory entry
    th_result = await db_session.execute(
        select(TierHistory).where(
            TierHistory.user_id == adv.id,
            TierHistory.trigger == TierChangeTrigger.ORDER_COMPLETION,
        )
    )
    th = th_result.scalars().first()
    assert th is not None
    assert th.old_tier == AdvertiserTier.BRONZE
    assert th.new_tier == AdvertiserTier.SILVER

    # Verify AuditLog entry
    audit_result = await db_session.execute(
        select(AuditLog).where(
            AuditLog.resource_id == str(adv.id),
            AuditLog.action == AuditAction.TIER_PROMOTED,
        )
    )
    audit = audit_result.scalars().first()
    assert audit is not None


@pytest.mark.asyncio(loop_scope="session")
async def test_no_promotion_when_same_tier(db_session, test_service, tier_configs):
    """Advertiser already at correct tier — no change, no error."""
    adv = _make_advertiser(tier=AdvertiserTier.SILVER)
    db_session.add(adv)
    await db_session.flush()

    now = _utc_now_naive()
    # 10 completed, 2 cancelled = 83.3% → qualifies for Silver (which they already are)
    orders = []
    for _ in range(10):
        orders.append(_make_order(adv.id, test_service.id, OrderStatus.COMPLETED, now))
    for _ in range(2):
        orders.append(_make_order(adv.id, test_service.id, OrderStatus.CANCELLED, now))
    db_session.add_all(orders)
    await db_session.commit()

    evaluated = await tier_service.evaluate_advertiser(db_session, adv.id)
    assert evaluated == AdvertiserTier.SILVER

    # Should NOT call assign_tier since already at Silver — same behavior as the order completion path
    # (caller checks before calling assign_tier)
    result = await db_session.execute(select(User).where(User.id == adv.id))
    user = result.scalar_one()
    assert user.advertiser_tier == AdvertiserTier.SILVER


@pytest.mark.asyncio(loop_scope="session")
async def test_promotion_error_does_not_fail_order(db_session, test_service, tier_configs):
    """Tier error during order completion → order still completes (error isolation)."""
    from app.routers.orders import _process_advertiser_tier
    from app.routers.orders._helpers import Earned

    adv = _make_advertiser(tier=AdvertiserTier.BRONZE)
    db_session.add(adv)
    await db_session.flush()

    order = _make_order(adv.id, test_service.id, OrderStatus.COMPLETED)
    order.advertiser_id = adv.id
    db_session.add(order)
    await db_session.flush()

    # Mock evaluate_advertiser to raise an exception
    with patch("app.routers.orders._helpers.evaluate_advertiser", side_effect=RuntimeError("DB exploded")):
        # Should NOT raise — error is caught internally
        await _process_advertiser_tier(db_session, order, Earned())

    # Order should still have commission rate snapshot (set before evaluation)
    assert order.commission_rate_at_completion is not None


@pytest.mark.asyncio(loop_scope="session")
async def test_nobody_goes_down_a_tier_by_itself(db_session, test_service, tier_configs):
    """What an advertiser reached stays, however few orders they have now. An admin can still change it by hand."""
    from app.routers.orders import _process_advertiser_tier
    from app.routers.orders._helpers import Earned

    adv = _make_advertiser(tier=AdvertiserTier.GOLD)
    db_session.add(adv)
    await db_session.flush()
    order = _make_order(adv.id, test_service.id, OrderStatus.COMPLETED)
    db_session.add(order)
    await db_session.flush()
    assert await tier_service.evaluate_advertiser(db_session, adv.id) == AdvertiserTier.BRONZE

    earned = Earned()
    await _process_advertiser_tier(db_session, order, earned)

    async def saved():
        await db_session.refresh(adv)
        history = await db_session.scalars(select(TierHistory.new_tier).where(TierHistory.user_id == adv.id))
        return adv.advertiser_tier, list(history)
    assert (await saved(), earned.tiers) == ((AdvertiserTier.GOLD, []), [])

    await tier_service.assign_tier(
        db=db_session, user_id=adv.id, new_tier=AdvertiserTier.SILVER, trigger=TierChangeTrigger.ADMIN_OVERRIDE,
    )
    assert await saved() == (AdvertiserTier.SILVER, [AdvertiserTier.SILVER])
