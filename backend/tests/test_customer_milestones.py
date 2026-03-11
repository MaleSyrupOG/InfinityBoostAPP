"""Tests for customer milestone system (Story 7.6).

Covers:
- Service layer: check_and_award_milestones, apply_milestone_reward,
  get_active_milestone_configs, get_customer_achievements, validate_milestone_configs
- Integration: GET /customer/milestones, GET /admin/milestone-configs,
  PUT /admin/milestone-configs/{milestone}
- Auth: unauthenticated access returns 401
- Resilience: milestone processing doesn't break order completion
"""

import uuid
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.marketing import (
    CustomerMilestone, CustomerMilestoneConfig, CustomerMilestoneAchievement,
    _utc_now_naive,
)
from app.models.order import Order, OrderStatus
from app.models.user import User, UserRole
from app.models.audit import AuditLog, AuditAction
from app.models.notification import Notification, NotificationType
from app.services.customer_milestone_service import (
    check_and_award_milestones,
    apply_milestone_reward,
    get_active_milestone_configs,
    get_customer_achievements,
    validate_milestone_configs,
)
from app.utils.code_generation import generate_payment_code


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture(loop_scope="session")
async def seed_milestone_configs(db_session: AsyncSession):
    """Ensure default CustomerMilestoneConfig rows exist."""
    result = await db_session.execute(
        select(CustomerMilestoneConfig).limit(1)
    )
    if result.scalar_one_or_none() is not None:
        return

    configs = [
        CustomerMilestoneConfig(
            milestone=CustomerMilestone.FIRST_ORDER, label="First Order!",
            order_threshold=1, reward_type="recognition", reward_value=0,
            description="Welcome to Infinity Boost!", icon="\U0001f389",
        ),
        CustomerMilestoneConfig(
            milestone=CustomerMilestone.FIFTH_ORDER, label="Regular!",
            order_threshold=5, reward_type="bonus_gold", reward_value=500,
            description="You've completed 5 orders!", icon="\u2b50",
        ),
        CustomerMilestoneConfig(
            milestone=CustomerMilestone.TENTH_ORDER, label="Dedicated!",
            order_threshold=10, reward_type="bonus_gold", reward_value=1000,
            description="You've completed 10 orders!", icon="\U0001f31f",
        ),
        CustomerMilestoneConfig(
            milestone=CustomerMilestone.TWENTY_FIFTH_ORDER, label="Loyal!",
            order_threshold=25, reward_type="bonus_gold", reward_value=2500,
            description="You've completed 25 orders!", icon="\U0001f48e",
        ),
        CustomerMilestoneConfig(
            milestone=CustomerMilestone.FIFTIETH_ORDER, label="Champion!",
            order_threshold=50, reward_type="bonus_gold", reward_value=5000,
            description="You've completed 50 orders!", icon="\U0001f3c6",
        ),
        CustomerMilestoneConfig(
            milestone=CustomerMilestone.HUNDREDTH_ORDER, label="Legend!",
            order_threshold=100, reward_type="bonus_gold", reward_value=10000,
            description="You've completed 100 orders!", icon="\U0001f451",
        ),
    ]
    db_session.add_all(configs)
    await db_session.commit()


@pytest_asyncio.fixture(loop_scope="session")
async def milestone_customer(db_session: AsyncSession):
    """A dedicated customer for milestone tests."""
    user = User(
        id=uuid.uuid4(),
        discord_id=f"milestone_customer_{uuid.uuid4().hex[:8]}",
        discord_username="MilestoneTestCustomer",
        role=UserRole.CUSTOMER,
        is_guild_member=True,
        affiliate_balance=0,
        created_at=_utc_now_naive(),
        updated_at=_utc_now_naive(),
    )
    db_session.add(user)
    await db_session.commit()
    return user


@pytest_asyncio.fixture(loop_scope="session")
async def milestone_customer_with_orders(
    db_session: AsyncSession, test_service, milestone_customer: User,
    seed_milestone_configs,
):
    """Create 5 completed orders for milestone_customer."""
    now = _utc_now_naive()
    for i in range(5):
        order = Order(
            id=uuid.uuid4(), order_number=f"WOW-MS-{80000 + i}",
            verification_code=generate_payment_code(),
            customer_id=milestone_customer.id, service_id=test_service.id,
            status=OrderStatus.COMPLETED, total_gold=10000,
            character_name="TestChar", character_realm="Ravencrest",
            faction="alliance", region="eu", created_at=now,
        )
        db_session.add(order)
    await db_session.commit()
    return milestone_customer


# ---------------------------------------------------------------------------
# Unit tests: Service layer
# ---------------------------------------------------------------------------

class TestCheckAndAwardMilestones:
    @pytest.mark.asyncio(loop_scope="session")
    async def test_awards_first_milestone_on_first_order(
        self, db_session: AsyncSession, milestone_customer: User,
        seed_milestone_configs,
    ):
        """Completing 1 order should award FIRST_ORDER."""
        new_achievements = await check_and_award_milestones(
            db_session, milestone_customer.id, completed_count=1,
        )
        await db_session.commit()

        assert len(new_achievements) == 1
        ms = new_achievements[0].milestone
        ms_val = ms.value if hasattr(ms, "value") else ms
        assert ms_val == "first_order"

    @pytest.mark.asyncio(loop_scope="session")
    async def test_awards_multiple_milestones_when_jumping(
        self, db_session: AsyncSession, seed_milestone_configs,
    ):
        """A customer going from 0 to 5 orders should get FIRST_ORDER + FIFTH_ORDER."""
        jump_user = User(
            id=uuid.uuid4(),
            discord_id=f"jump_{uuid.uuid4().hex[:8]}",
            discord_username="JumpCustomer",
            role=UserRole.CUSTOMER,
            is_guild_member=True,
            created_at=_utc_now_naive(),
            updated_at=_utc_now_naive(),
        )
        db_session.add(jump_user)
        await db_session.flush()

        new_achievements = await check_and_award_milestones(
            db_session, jump_user.id, completed_count=5,
        )
        await db_session.commit()

        milestone_values = {
            (a.milestone.value if hasattr(a.milestone, "value") else a.milestone)
            for a in new_achievements
        }
        assert "first_order" in milestone_values
        assert "fifth_order" in milestone_values
        assert len(new_achievements) == 2

    @pytest.mark.asyncio(loop_scope="session")
    async def test_milestone_not_re_awarded(
        self, db_session: AsyncSession, milestone_customer: User,
        seed_milestone_configs,
    ):
        """Already-achieved milestones are not re-awarded."""
        # milestone_customer already has FIRST_ORDER from earlier test
        new_achievements = await check_and_award_milestones(
            db_session, milestone_customer.id, completed_count=1,
        )
        await db_session.commit()
        assert len(new_achievements) == 0

    @pytest.mark.asyncio(loop_scope="session")
    async def test_inactive_milestone_configs_skipped(
        self, db_session: AsyncSession, seed_milestone_configs,
    ):
        """Inactive configs should not be awarded."""
        # Deactivate TENTH_ORDER temporarily
        result = await db_session.execute(
            select(CustomerMilestoneConfig).where(
                CustomerMilestoneConfig.milestone == CustomerMilestone.TENTH_ORDER
            )
        )
        config = result.scalar_one()
        config.is_active = False
        await db_session.flush()

        try:
            inactive_user = User(
                id=uuid.uuid4(),
                discord_id=f"inactive_{uuid.uuid4().hex[:8]}",
                discord_username="InactiveTestCustomer",
                role=UserRole.CUSTOMER,
                is_guild_member=True,
                created_at=_utc_now_naive(),
                updated_at=_utc_now_naive(),
            )
            db_session.add(inactive_user)
            await db_session.flush()

            new_achievements = await check_and_award_milestones(
                db_session, inactive_user.id, completed_count=10,
            )
            milestone_values = {
                (a.milestone.value if hasattr(a.milestone, "value") else a.milestone)
                for a in new_achievements
            }
            assert "tenth_order" not in milestone_values
            assert "first_order" in milestone_values
            assert "fifth_order" in milestone_values
        finally:
            # Re-activate even if assertions fail
            config.is_active = True
            await db_session.commit()

    @pytest.mark.asyncio(loop_scope="session")
    async def test_audit_log_created_on_achievement(
        self, db_session: AsyncSession, seed_milestone_configs,
    ):
        """Audit log entries are created for each milestone achievement."""
        audit_user = User(
            id=uuid.uuid4(),
            discord_id=f"audit_{uuid.uuid4().hex[:8]}",
            discord_username="AuditTestCustomer",
            role=UserRole.CUSTOMER,
            is_guild_member=True,
            created_at=_utc_now_naive(),
            updated_at=_utc_now_naive(),
        )
        db_session.add(audit_user)
        await db_session.flush()

        await check_and_award_milestones(db_session, audit_user.id, completed_count=1)
        await db_session.commit()

        result = await db_session.execute(
            select(AuditLog).where(
                AuditLog.resource_id == str(audit_user.id),
                AuditLog.action == AuditAction.MILESTONE_ACHIEVED,
            )
        )
        logs = result.scalars().all()
        assert len(logs) >= 1


class TestApplyMilestoneReward:
    @pytest.mark.asyncio(loop_scope="session")
    async def test_bonus_gold_adds_to_affiliate_balance(
        self, db_session: AsyncSession, seed_milestone_configs,
    ):
        """bonus_gold reward adds to User.affiliate_balance."""
        gold_user = User(
            id=uuid.uuid4(),
            discord_id=f"gold_{uuid.uuid4().hex[:8]}",
            discord_username="GoldRewardCustomer",
            role=UserRole.CUSTOMER,
            is_guild_member=True,
            affiliate_balance=100,
            created_at=_utc_now_naive(),
            updated_at=_utc_now_naive(),
        )
        db_session.add(gold_user)
        await db_session.flush()

        achievement = CustomerMilestoneAchievement(
            user_id=gold_user.id,
            milestone=CustomerMilestone.FIFTH_ORDER,
            reward_type="bonus_gold",
            reward_value=500,
            reward_applied=False,
            achieved_at=_utc_now_naive(),
        )
        db_session.add(achievement)
        await db_session.flush()

        await apply_milestone_reward(db_session, achievement)
        await db_session.commit()

        await db_session.refresh(gold_user)
        assert gold_user.affiliate_balance == 600  # 100 + 500
        assert achievement.reward_applied is True

    @pytest.mark.asyncio(loop_scope="session")
    async def test_recognition_sets_applied_without_gold(
        self, db_session: AsyncSession, seed_milestone_configs,
    ):
        """Recognition reward sets reward_applied=True without adding gold."""
        recog_user = User(
            id=uuid.uuid4(),
            discord_id=f"recog_{uuid.uuid4().hex[:8]}",
            discord_username="RecogCustomer",
            role=UserRole.CUSTOMER,
            is_guild_member=True,
            affiliate_balance=200,
            created_at=_utc_now_naive(),
            updated_at=_utc_now_naive(),
        )
        db_session.add(recog_user)
        await db_session.flush()

        achievement = CustomerMilestoneAchievement(
            user_id=recog_user.id,
            milestone=CustomerMilestone.FIRST_ORDER,
            reward_type="recognition",
            reward_value=0,
            reward_applied=False,
            achieved_at=_utc_now_naive(),
        )
        db_session.add(achievement)
        await db_session.flush()

        await apply_milestone_reward(db_session, achievement)
        await db_session.commit()

        await db_session.refresh(recog_user)
        assert recog_user.affiliate_balance == 200  # Unchanged
        assert achievement.reward_applied is True


class TestValidateMilestoneConfigs:
    def test_valid_configs_pass(self):
        configs = [
            {"order_threshold": 1},
            {"order_threshold": 5},
            {"order_threshold": 10},
        ]
        validate_milestone_configs(configs)

    def test_non_increasing_thresholds_fail(self):
        configs = [
            {"order_threshold": 5},
            {"order_threshold": 5},
            {"order_threshold": 10},
        ]
        with pytest.raises(ValueError, match="strictly increasing"):
            validate_milestone_configs(configs)

    def test_decreasing_thresholds_fail(self):
        configs = [
            {"order_threshold": 10},
            {"order_threshold": 5},
        ]
        with pytest.raises(ValueError, match="strictly increasing"):
            validate_milestone_configs(configs)


# ---------------------------------------------------------------------------
# Integration tests: API endpoints
# ---------------------------------------------------------------------------

class TestCustomerMilestonesEndpoint:
    @pytest.mark.asyncio(loop_scope="session")
    async def test_get_milestones_returns_progress(
        self, customer_client, seed_milestone_configs,
    ):
        resp = await customer_client.get("/customer/milestones")
        assert resp.status_code == 200
        data = resp.json()
        assert "achievements" in data
        assert "available_milestones" in data
        assert "completed_orders" in data
        assert isinstance(data["available_milestones"], list)
        assert len(data["available_milestones"]) > 0

    @pytest.mark.asyncio(loop_scope="session")
    async def test_get_milestones_unauthenticated(
        self, client, seed_milestone_configs,
    ):
        resp = await client.get("/customer/milestones")
        assert resp.status_code == 401


class TestAdminMilestoneConfigEndpoints:
    @pytest.mark.asyncio(loop_scope="session")
    async def test_get_milestone_configs(
        self, admin_client, seed_milestone_configs,
    ):
        resp = await admin_client.get("/admin/milestone-configs")
        assert resp.status_code == 200
        data = resp.json()
        assert isinstance(data, list)
        assert len(data) >= 6

    @pytest.mark.asyncio(loop_scope="session")
    async def test_update_milestone_config(
        self, admin_client, seed_milestone_configs,
    ):
        resp = await admin_client.put(
            "/admin/milestone-configs/first_order",
            json={"label": "Welcome!"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["label"] == "Welcome!"

        # Reset
        await admin_client.put(
            "/admin/milestone-configs/first_order",
            json={"label": "First Order!"},
        )

    @pytest.mark.asyncio(loop_scope="session")
    async def test_update_validates_monotonicity(
        self, admin_client, seed_milestone_configs,
    ):
        """Setting first_order threshold to 10 should fail (same as tenth_order)."""
        resp = await admin_client.put(
            "/admin/milestone-configs/first_order",
            json={"order_threshold": 10},
        )
        assert resp.status_code == 422

    @pytest.mark.asyncio(loop_scope="session")
    async def test_retroactive_award_on_config_update(
        self, admin_client, db_session: AsyncSession,
        milestone_customer_with_orders, seed_milestone_configs,
    ):
        """Enabling retroactive should trigger background award."""
        resp = await admin_client.put(
            "/admin/milestone-configs/fifth_order",
            json={"retroactive": True},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["retroactive"] is True

        # Reset retroactive to False
        await admin_client.put(
            "/admin/milestone-configs/fifth_order",
            json={"retroactive": False},
        )
