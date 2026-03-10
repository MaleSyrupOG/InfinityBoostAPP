"""Tests for customer loyalty tier system (Story 7.4).

Covers:
- Service layer: get_customer_completed_count, evaluate_customer_loyalty,
  assign_customer_tier, validate_loyalty_configs
- Integration: GET /customer/tier, GET /customer/tier/history,
  GET /admin/loyalty-tiers, PUT /admin/loyalty-tiers/{tier},
  POST /admin/loyalty-tiers/evaluate/{user_id},
  POST /admin/loyalty-tiers/override/{user_id}
- Auth: unauthenticated access returns 401
"""

import uuid
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.marketing import (
    CustomerLoyaltyTier, CustomerLoyaltyTierConfig, CustomerTierHistory,
    TierChangeTrigger, CUSTOMER_TIER_ORDER,
)
from app.models.order import Order, OrderStatus
from app.models.user import User
from app.models.audit import AuditLog, AuditAction
from app.services.customer_tier_service import (
    get_customer_completed_count,
    evaluate_customer_loyalty,
    assign_customer_tier,
    validate_loyalty_configs,
    get_active_loyalty_configs,
)
from app.utils.code_generation import generate_payment_code


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture(loop_scope="session")
async def seed_loyalty_tier_configs(db_session: AsyncSession):
    """Ensure default CustomerLoyaltyTierConfig rows exist."""
    result = await db_session.execute(
        select(CustomerLoyaltyTierConfig).limit(1)
    )
    if result.scalar_one_or_none() is not None:
        return  # Already seeded (e.g., by migration)

    configs = [
        CustomerLoyaltyTierConfig(
            tier_level=CustomerLoyaltyTier.BRONZE,
            display_name="Bronze", min_completed_orders=0,
            discount_percentage=0, color="#CD7F32", sort_order=1,
        ),
        CustomerLoyaltyTierConfig(
            tier_level=CustomerLoyaltyTier.SILVER,
            display_name="Silver", min_completed_orders=5,
            discount_percentage=3, color="#C0C0C0", sort_order=2,
        ),
        CustomerLoyaltyTierConfig(
            tier_level=CustomerLoyaltyTier.GOLD,
            display_name="Gold", min_completed_orders=15,
            discount_percentage=5, color="#FFD700", sort_order=3,
        ),
        CustomerLoyaltyTierConfig(
            tier_level=CustomerLoyaltyTier.PLATINUM,
            display_name="Platinum", min_completed_orders=30,
            discount_percentage=8, color="#E5E4E2", sort_order=4,
        ),
        CustomerLoyaltyTierConfig(
            tier_level=CustomerLoyaltyTier.DIAMOND,
            display_name="Diamond", min_completed_orders=50,
            discount_percentage=12, color="#B9F2FF", sort_order=5,
        ),
    ]
    db_session.add_all(configs)
    await db_session.commit()


@pytest_asyncio.fixture(loop_scope="session")
async def loyalty_customer(db_session: AsyncSession):
    """A dedicated customer for loyalty tier tests (avoids conflicts with other tests)."""
    user = User(
        id=uuid.uuid4(),
        discord_id=f"loyalty_customer_{uuid.uuid4().hex[:8]}",
        discord_username="LoyaltyTestCustomer",
        role="customer",
        is_guild_member=True,
        customer_loyalty_tier=CustomerLoyaltyTier.BRONZE,
        created_at=_utc_now_naive(),
        updated_at=_utc_now_naive(),
    )
    db_session.add(user)
    await db_session.commit()
    return user


# ---------------------------------------------------------------------------
# Unit tests: Service layer
# ---------------------------------------------------------------------------

class TestGetCustomerCompletedCount:
    @pytest.mark.asyncio(loop_scope="session")
    async def test_returns_zero_with_no_orders(
        self, db_session: AsyncSession, loyalty_customer: User,
        seed_loyalty_tier_configs,
    ):
        count = await get_customer_completed_count(db_session, loyalty_customer.id)
        assert count == 0

    @pytest.mark.asyncio(loop_scope="session")
    async def test_counts_completed_orders_only(
        self, db_session: AsyncSession, loyalty_customer: User,
        test_service, seed_loyalty_tier_configs,
    ):
        """Create 3 completed and 2 non-completed orders; count should be 3."""
        now = _utc_now_naive()
        orders = []
        for i in range(3):
            orders.append(Order(
                id=uuid.uuid4(), order_number=f"LT-C-{uuid.uuid4().hex[:6]}",
                verification_code=generate_payment_code(),
                customer_id=loyalty_customer.id, service_id=test_service.id,
                status=OrderStatus.COMPLETED, total_gold=10000,
                character_name="TestChar", character_realm="Ravencrest",
                faction="alliance", region="eu", created_at=now,
            ))
        for i in range(2):
            orders.append(Order(
                id=uuid.uuid4(), order_number=f"LT-P-{uuid.uuid4().hex[:6]}",
                verification_code=generate_payment_code(),
                customer_id=loyalty_customer.id, service_id=test_service.id,
                status=OrderStatus.PENDING, total_gold=10000,
                character_name="TestChar", character_realm="Ravencrest",
                faction="alliance", region="eu", created_at=now,
            ))
        db_session.add_all(orders)
        await db_session.flush()

        count = await get_customer_completed_count(db_session, loyalty_customer.id)
        assert count == 3
        await db_session.commit()


class TestEvaluateCustomerLoyalty:
    @pytest.mark.asyncio(loop_scope="session")
    async def test_returns_bronze_for_zero_orders(
        self, db_session: AsyncSession, seed_loyalty_tier_configs,
    ):
        # Random user with no orders
        random_id = uuid.uuid4()
        tier = await evaluate_customer_loyalty(db_session, random_id)
        assert tier == CustomerLoyaltyTier.BRONZE

    @pytest.mark.asyncio(loop_scope="session")
    async def test_promotes_at_threshold(
        self, db_session: AsyncSession, test_service,
        seed_loyalty_tier_configs,
    ):
        """Create a user with exactly 5 completed orders — should evaluate to SILVER."""
        user = User(
            id=uuid.uuid4(),
            discord_id=f"eval_test_{uuid.uuid4().hex[:8]}",
            discord_username="EvalTestUser",
            role="customer",
            is_guild_member=True,
            customer_loyalty_tier=CustomerLoyaltyTier.BRONZE,
            created_at=_utc_now_naive(),
            updated_at=_utc_now_naive(),
        )
        db_session.add(user)
        await db_session.flush()

        now = _utc_now_naive()
        for i in range(5):
            db_session.add(Order(
                id=uuid.uuid4(), order_number=f"EVAL-{uuid.uuid4().hex[:6]}",
                verification_code=generate_payment_code(),
                customer_id=user.id, service_id=test_service.id,
                status=OrderStatus.COMPLETED, total_gold=10000,
                character_name="TestChar", character_realm="Ravencrest",
                faction="alliance", region="eu", created_at=now,
            ))
        await db_session.flush()

        tier = await evaluate_customer_loyalty(db_session, user.id)
        assert tier == CustomerLoyaltyTier.SILVER
        await db_session.commit()


class TestAssignCustomerTier:
    @pytest.mark.asyncio(loop_scope="session")
    async def test_writes_history_and_audit(
        self, db_session: AsyncSession, seed_loyalty_tier_configs,
    ):
        user = User(
            id=uuid.uuid4(),
            discord_id=f"assign_test_{uuid.uuid4().hex[:8]}",
            discord_username="AssignTestUser",
            role="customer",
            is_guild_member=True,
            customer_loyalty_tier=CustomerLoyaltyTier.BRONZE,
            created_at=_utc_now_naive(),
            updated_at=_utc_now_naive(),
        )
        db_session.add(user)
        await db_session.flush()

        history = await assign_customer_tier(
            db_session, user.id, CustomerLoyaltyTier.SILVER,
            trigger=TierChangeTrigger.ORDER_COMPLETION,
            reason="Test promotion",
        )
        assert history.old_tier == CustomerLoyaltyTier.BRONZE
        assert history.new_tier == CustomerLoyaltyTier.SILVER

        # Verify user was updated
        result = await db_session.execute(select(User).where(User.id == user.id))
        refreshed_user = result.scalar_one()
        assert refreshed_user.customer_loyalty_tier == CustomerLoyaltyTier.SILVER

        # Verify audit log was written
        audit_result = await db_session.execute(
            select(AuditLog)
            .where(
                AuditLog.resource_id == str(user.id),
                AuditLog.action == AuditAction.LOYALTY_TIER_PROMOTED,
            )
            .order_by(AuditLog.created_at.desc())
            .limit(1)
        )
        audit = audit_result.scalar_one()
        assert audit.details["old_tier"] == "bronze"
        assert audit.details["new_tier"] == "silver"
        await db_session.commit()

    @pytest.mark.asyncio(loop_scope="session")
    async def test_raises_on_same_tier(
        self, db_session: AsyncSession, seed_loyalty_tier_configs,
    ):
        user = User(
            id=uuid.uuid4(),
            discord_id=f"same_tier_{uuid.uuid4().hex[:8]}",
            discord_username="SameTierUser",
            role="customer",
            is_guild_member=True,
            customer_loyalty_tier=CustomerLoyaltyTier.GOLD,
            created_at=_utc_now_naive(),
            updated_at=_utc_now_naive(),
        )
        db_session.add(user)
        await db_session.flush()

        with pytest.raises(ValueError, match="already at tier"):
            await assign_customer_tier(
                db_session, user.id, CustomerLoyaltyTier.GOLD,
                trigger=TierChangeTrigger.ORDER_COMPLETION,
            )
        await db_session.commit()


class TestValidateLoyaltyConfigs:
    def test_accepts_valid_configs(self):
        configs = [
            {"sort_order": 1, "min_completed_orders": 0},
            {"sort_order": 2, "min_completed_orders": 5},
            {"sort_order": 3, "min_completed_orders": 15},
        ]
        validate_loyalty_configs(configs)  # No exception

    def test_rejects_non_monotonic(self):
        configs = [
            {"sort_order": 1, "min_completed_orders": 0},
            {"sort_order": 2, "min_completed_orders": 10},
            {"sort_order": 3, "min_completed_orders": 10},  # Not strictly increasing
        ]
        with pytest.raises(ValueError, match="strictly increasing"):
            validate_loyalty_configs(configs)


# ---------------------------------------------------------------------------
# Integration tests: API endpoints
# ---------------------------------------------------------------------------

class TestCustomerTierEndpoint:
    @pytest.mark.asyncio(loop_scope="session")
    async def test_get_tier_progress(
        self, customer_client, seed_loyalty_tier_configs,
    ):
        resp = await customer_client.get("/customer/tier")
        assert resp.status_code == 200
        data = resp.json()
        assert "current_tier" in data
        assert "tier_benefits" in data
        assert len(data["tier_benefits"]) == 5
        assert "completed_orders" in data
        assert "orders_progress_pct" in data

    @pytest.mark.asyncio(loop_scope="session")
    async def test_get_tier_history(
        self, customer_client, seed_loyalty_tier_configs,
    ):
        resp = await customer_client.get("/customer/tier/history")
        assert resp.status_code == 200
        data = resp.json()
        assert "items" in data
        assert "total_count" in data
        assert "page" in data
        assert "page_size" in data

    @pytest.mark.asyncio(loop_scope="session")
    async def test_unauthenticated_returns_401(
        self, client, seed_loyalty_tier_configs,
    ):
        resp = await client.get("/customer/tier")
        assert resp.status_code == 401

        resp = await client.get("/customer/tier/history")
        assert resp.status_code == 401


class TestAdminLoyaltyTierEndpoints:
    @pytest.mark.asyncio(loop_scope="session")
    async def test_get_loyalty_tiers(
        self, admin_client, seed_loyalty_tier_configs,
    ):
        resp = await admin_client.get("/admin/loyalty-tiers")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 5
        assert data[0]["tier_level"] == "bronze"

    @pytest.mark.asyncio(loop_scope="session")
    async def test_update_loyalty_tier_validates_monotonicity(
        self, admin_client, seed_loyalty_tier_configs,
    ):
        # Try to set Silver's min_completed_orders to 0 (same as Bronze) — should fail
        resp = await admin_client.put("/admin/loyalty-tiers/silver", json={
            "min_completed_orders": 0,
            "discount_percentage": 3,
        })
        assert resp.status_code == 422

    @pytest.mark.asyncio(loop_scope="session")
    async def test_evaluate_customer_tier(
        self, admin_client, customer_user, seed_loyalty_tier_configs,
    ):
        resp = await admin_client.post(f"/admin/loyalty-tiers/evaluate/{customer_user.id}")
        assert resp.status_code == 200
        data = resp.json()
        assert "evaluated_tier" in data
        assert "changed" in data

    @pytest.mark.asyncio(loop_scope="session")
    async def test_override_customer_tier(
        self, admin_client, db_session, seed_loyalty_tier_configs,
    ):
        # Create a dedicated user for override test
        user = User(
            id=uuid.uuid4(),
            discord_id=f"override_test_{uuid.uuid4().hex[:8]}",
            discord_username="OverrideTestUser",
            role="customer",
            is_guild_member=True,
            customer_loyalty_tier=CustomerLoyaltyTier.BRONZE,
            created_at=_utc_now_naive(),
            updated_at=_utc_now_naive(),
        )
        db_session.add(user)
        await db_session.commit()

        resp = await admin_client.post(f"/admin/loyalty-tiers/override/{user.id}", json={
            "new_tier": "gold",
            "reason": "VIP customer override",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["changed"] is True
        assert data["new_tier"] == "gold"

    @pytest.mark.asyncio(loop_scope="session")
    async def test_unauthenticated_admin_returns_401(
        self, client, seed_loyalty_tier_configs,
    ):
        resp = await client.get("/admin/loyalty-tiers")
        assert resp.status_code == 401
