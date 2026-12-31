"""Tests for customer loyalty tier system (Stories 7.4 + 7.5).

Covers:
- Service layer: get_customer_completed_count, evaluate_customer_loyalty,
  assign_customer_tier
- Integration: GET /customer/tier, GET /customer/tier/history,
  GET /admin/loyalty-tiers, PUT /admin/loyalty-tiers/{tier},
  POST /admin/loyalty-tiers/evaluate/{user_id},
  POST /admin/loyalty-tiers/override/{user_id}
- Discount: GET /customer/discount-preview, loyalty discount on order creation
- Auth: unauthenticated access returns 401
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.marketing import (
    CustomerLoyaltyTier, CustomerLoyaltyTierConfig, CustomerTierHistory,
    TierChangeTrigger, CUSTOMER_TIER_ORDER,
)
from app.models.order import Order, OrderStatus
from app.models.user import User, UserRole
from app.models.audit import AuditLog, AuditAction
from app.services.customer_tier_service import (
    get_customer_completed_count,
    evaluate_customer_loyalty,
    assign_customer_tier,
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
        role=UserRole.CUSTOMER,
        roles=["customer"],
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
                id=uuid.uuid4(), order_number=f"WOW-{90000 + i}",
                verification_code=generate_payment_code(),
                customer_id=loyalty_customer.id, service_id=test_service.id,
                status=OrderStatus.COMPLETED, total_gold=10000,
                character_name="TestChar", character_realm="Ravencrest",
                faction="alliance", region="eu", created_at=now,
            ))
        for i in range(2):
            orders.append(Order(
                id=uuid.uuid4(), order_number=f"WOW-{91000 + i}",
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
            role=UserRole.CUSTOMER,
            roles=["customer"],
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
                id=uuid.uuid4(), order_number=f"WOW-{92000 + i}",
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
            role=UserRole.CUSTOMER,
            roles=["customer"],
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
            role=UserRole.CUSTOMER,
            roles=["customer"],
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
    async def test_a_customer_reads_why_their_tier_changed_when_they_look(
        self, db_session, customer_client, customer_user, test_service, seed_loyalty_tier_configs,
    ):
        """They have the orders of a higher tier, and the end of the last one did not give it. The reason was "Self-healing promotion on tier
        endpoint access": the ones that are saved read as the new ones, and what an admin wrote stays as it is."""
        needs = await db_session.scalar(select(CustomerLoyaltyTierConfig.min_completed_orders).where(CustomerLoyaltyTierConfig.tier_level == CustomerLoyaltyTier.SILVER))
        now = _utc_now_naive()
        db_session.add_all([Order(
            id=uuid.uuid4(), order_number=f"WOW-{uuid.uuid4().hex[:8].upper()}", verification_code=generate_payment_code(), customer_id=customer_user.id,
            service_id=test_service.id, status=OrderStatus.COMPLETED, total_gold=10_000, gold_paid=10_000, character_name="Test", character_realm="Realm",
            faction="alliance", region="eu", created_at=now, updated_at=now,
        ) for _ in range(needs)])
        db_session.add_all([CustomerTierHistory(
            user_id=customer_user.id, old_tier="bronze", new_tier="silver", trigger=trigger, reason=reason, created_at=now - timedelta(days=days),
        ) for days, trigger, reason in ((1, "admin_override", "A good customer"), (2, "order_completion", "Self-healing promotion on tier endpoint access"))])
        await db_session.commit()

        assert (await customer_client.get("/customer/tier")).json()["current_tier"] == "silver"

        items = (await customer_client.get("/customer/tier/history")).json()["items"]
        says = "Promoted for the orders completed so far"
        assert [(one["new_tier"], one["reason"]) for one in items] == [("silver", says), ("silver", "A good customer"), ("silver", says)]
        saved = await db_session.scalar(select(AuditLog.details).where(
            AuditLog.resource_id == str(customer_user.id), AuditLog.action == AuditAction.LOYALTY_TIER_PROMOTED,
        ).order_by(AuditLog.created_at.desc()).limit(1))
        assert saved["reason"] == says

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
        silver = (await admin_client.get("/admin/loyalty-tiers")).json()[1]
        resp = await admin_client.put("/admin/loyalty-tiers/silver", json={
            "updated_at": silver["updated_at"],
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
            role=UserRole.CUSTOMER,
            roles=["customer"],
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


# ---------------------------------------------------------------------------
# Story 7.5: Discount preview endpoint
# ---------------------------------------------------------------------------

class TestDiscountPreviewEndpoint:
    @pytest.mark.asyncio(loop_scope="session")
    async def test_returns_discount_info(
        self, customer_client, seed_loyalty_tier_configs,
    ):
        resp = await customer_client.get("/customer/discount-preview")
        assert resp.status_code == 200
        data = resp.json()
        assert "tier" in data
        assert "tier_display" in data
        assert "discount_percentage" in data
        assert "color" in data
        assert isinstance(data["discount_percentage"], int)

    @pytest.mark.asyncio(loop_scope="session")
    async def test_unauthenticated_returns_401(
        self, client, seed_loyalty_tier_configs,
    ):
        resp = await client.get("/customer/discount-preview")
        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Story 7.5: Loyalty discount on order creation
# ---------------------------------------------------------------------------

class TestLoyaltyDiscountOnOrderCreation:
    @pytest_asyncio.fixture(loop_scope="session")
    async def gold_customer(self, db_session: AsyncSession, seed_loyalty_tier_configs):
        """A customer at GOLD tier (5% discount)."""
        user = User(
            id=uuid.uuid4(),
            discord_id=f"gold_cust_{uuid.uuid4().hex[:8]}",
            discord_username="GoldCustomer",
            role=UserRole.CUSTOMER,
            roles=["customer"],
            is_guild_member=True,
            customer_loyalty_tier=CustomerLoyaltyTier.GOLD,
            created_at=_utc_now_naive(),
            updated_at=_utc_now_naive(),
        )
        db_session.add(user)
        await db_session.commit()
        return user

    @pytest_asyncio.fixture(loop_scope="session")
    async def diamond_customer(self, db_session: AsyncSession, seed_loyalty_tier_configs):
        """A customer at DIAMOND tier (12% discount)."""
        user = User(
            id=uuid.uuid4(),
            discord_id=f"diamond_cust_{uuid.uuid4().hex[:8]}",
            discord_username="DiamondCustomer",
            role=UserRole.CUSTOMER,
            roles=["customer"],
            is_guild_member=True,
            customer_loyalty_tier=CustomerLoyaltyTier.DIAMOND,
            created_at=_utc_now_naive(),
            updated_at=_utc_now_naive(),
        )
        db_session.add(user)
        await db_session.commit()
        return user

    @pytest_asyncio.fixture(loop_scope="session")
    async def bronze_customer(self, db_session: AsyncSession, seed_loyalty_tier_configs):
        """A customer at BRONZE tier (0% discount)."""
        user = User(
            id=uuid.uuid4(),
            discord_id=f"bronze_cust_{uuid.uuid4().hex[:8]}",
            discord_username="BronzeCustomer",
            role=UserRole.CUSTOMER,
            roles=["customer"],
            is_guild_member=True,
            customer_loyalty_tier=CustomerLoyaltyTier.BRONZE,
            created_at=_utc_now_naive(),
            updated_at=_utc_now_naive(),
        )
        db_session.add(user)
        await db_session.commit()
        return user

    def _make_client(self, test_app, user):
        """Build an authenticated httpx client for a specific user."""
        import httpx
        from tests.conftest import make_token
        token = make_token(user.discord_id)
        transport = httpx.ASGITransport(app=test_app)
        return httpx.AsyncClient(
            transport=transport,
            base_url="http://localhost",
            headers={"Authorization": f"Bearer {token}"},
        )

    @pytest.mark.asyncio(loop_scope="session")
    async def test_gold_tier_5_percent_discount(
        self, test_app, gold_customer, test_service, seed_loyalty_tier_configs,
    ):
        """GOLD tier (5%) on 100,000g order → discount 5,000g → total 95,000g."""
        async with self._make_client(test_app, gold_customer) as client:
            resp = await client.post("/orders", json={
                "service_id": str(test_service.id),
                "character_name": "GoldChar",
                "character_realm": "Ravencrest",
                "faction": "alliance",
                "region": "eu",
            })
            assert resp.status_code == 200, resp.text
            data = resp.json()
            # Service price is whatever the test_service gives; verify discount was applied
            assert data["loyalty_discount_percentage"] == 5
            assert data["loyalty_tier_at_creation"] == "gold"
            assert data["loyalty_discount_gold"] is not None
            assert data["loyalty_discount_gold"] > 0
            # Verify total_gold = original - discount
            original = data["total_gold"] + data["loyalty_discount_gold"]
            expected_discount = original * 5 // 100
            assert data["loyalty_discount_gold"] == expected_discount
            assert data["loyalty_discount_display"] is not None
            assert "Gold" in data["loyalty_discount_display"]

    @pytest.mark.asyncio(loop_scope="session")
    async def test_diamond_tier_12_percent_discount(
        self, test_app, diamond_customer, test_service, seed_loyalty_tier_configs,
    ):
        """DIAMOND tier (12%) — verify max discount tier works."""
        async with self._make_client(test_app, diamond_customer) as client:
            resp = await client.post("/orders", json={
                "service_id": str(test_service.id),
                "character_name": "DiamondChar",
                "character_realm": "Ravencrest",
                "faction": "alliance",
                "region": "eu",
            })
            assert resp.status_code == 200, resp.text
            data = resp.json()
            assert data["loyalty_discount_percentage"] == 12
            assert data["loyalty_tier_at_creation"] == "diamond"
            assert data["loyalty_discount_gold"] is not None

    @pytest.mark.asyncio(loop_scope="session")
    async def test_bronze_tier_no_discount(
        self, test_app, bronze_customer, test_service, seed_loyalty_tier_configs,
    ):
        """BRONZE tier (0%) — no discount applied, snapshot fields are None."""
        async with self._make_client(test_app, bronze_customer) as client:
            resp = await client.post("/orders", json={
                "service_id": str(test_service.id),
                "character_name": "BronzeChar",
                "character_realm": "Ravencrest",
                "faction": "alliance",
                "region": "eu",
            })
            assert resp.status_code == 200, resp.text
            data = resp.json()
            assert data["loyalty_discount_percentage"] is None
            assert data["loyalty_tier_at_creation"] is None
            assert data["loyalty_discount_gold"] is None
            assert data["loyalty_discount_display"] is None

    @pytest.mark.asyncio(loop_scope="session")
    async def test_discount_snapshot_on_order_record(
        self, test_app, gold_customer, test_service, db_session,
        seed_loyalty_tier_configs,
    ):
        """Verify discount fields are persisted on the Order row in the database."""
        async with self._make_client(test_app, gold_customer) as client:
            resp = await client.post("/orders", json={
                "service_id": str(test_service.id),
                "character_name": "SnapshotChar",
                "character_realm": "Ravencrest",
                "faction": "alliance",
                "region": "eu",
            })
            assert resp.status_code == 200, resp.text
            order_id = resp.json()["id"]

        # Verify directly in DB
        result = await db_session.execute(
            select(Order).where(Order.id == uuid.UUID(order_id))
        )
        order = result.scalar_one()
        assert order.loyalty_discount_percentage == 5
        assert order.loyalty_tier_at_creation == "gold"
        assert order.loyalty_discount_gold is not None
        assert order.loyalty_discount_gold > 0

    @pytest_asyncio.fixture(loop_scope="session")
    async def silver_customer(self, db_session: AsyncSession, seed_loyalty_tier_configs):
        """A customer at SILVER tier (3% discount)."""
        user = User(
            id=uuid.uuid4(),
            discord_id=f"silver_cust_{uuid.uuid4().hex[:8]}",
            discord_username="SilverCustomer",
            role=UserRole.CUSTOMER,
            roles=["customer"],
            is_guild_member=True,
            customer_loyalty_tier=CustomerLoyaltyTier.SILVER,
            created_at=_utc_now_naive(),
            updated_at=_utc_now_naive(),
        )
        db_session.add(user)
        await db_session.commit()
        return user

    @pytest.mark.asyncio(loop_scope="session")
    async def test_silver_tier_3_percent_discount(
        self, test_app, silver_customer, test_service, seed_loyalty_tier_configs,
    ):
        """SILVER tier (3%) on 50,000g order → discount 1,500g → total 48,500g."""
        async with self._make_client(test_app, silver_customer) as client:
            resp = await client.post("/orders", json={
                "service_id": str(test_service.id),
                "character_name": "SilverChar",
                "character_realm": "Ravencrest",
                "faction": "alliance",
                "region": "eu",
            })
            assert resp.status_code == 200, resp.text
            data = resp.json()
            assert data["loyalty_discount_percentage"] == 3
            assert data["loyalty_tier_at_creation"] == "silver"
            assert data["loyalty_discount_gold"] is not None
            assert data["loyalty_discount_gold"] > 0
            # Verify correct calculation
            original = data["total_gold"] + data["loyalty_discount_gold"]
            expected_discount = original * 3 // 100
            assert data["loyalty_discount_gold"] == expected_discount

    @pytest.mark.asyncio(loop_scope="session")
    async def test_discount_plus_affiliate_balance_stacking(
        self, test_app, gold_customer, test_service, db_session,
        seed_loyalty_tier_configs,
    ):
        """Loyalty discount on the whole price, then the affiliate balance pays part of the rest.

        GOLD tier (5%), affiliate balance 10,000g, service 50,000g (EU):
        1. Loyalty discount: 50,000 * 5 // 100 = 2,500g
        2. After the discount: 50,000 - 2,500 = 47,500g
        3. Final: 47,500 - 10,000 = 37,500g
        """
        from app.models.marketing import Affiliate

        # Create affiliate record with 10,000g balance for the gold customer
        affiliate = Affiliate(
            id=uuid.uuid4(),
            user_id=gold_customer.id,
            referral_code=f"STACK{uuid.uuid4().hex[:6].upper()}",
            available_balance=10000,
            is_active=True,
        )
        db_session.add(affiliate)
        await db_session.commit()

        async with self._make_client(test_app, gold_customer) as client:
            resp = await client.post("/orders", json={
                "service_id": str(test_service.id),
                "character_name": "StackChar",
                "character_realm": "Ravencrest",
                "faction": "alliance",
                "region": "eu",
                "use_affiliate_balance": True,
            })
            assert resp.status_code == 200, resp.text
            data = resp.json()

            assert data["affiliate_balance_used"] == 10000
            # Loyalty discount applied on the whole price, not on what the balance leaves
            assert data["loyalty_discount_percentage"] == 5
            assert data["loyalty_tier_at_creation"] == "gold"
            assert data["loyalty_discount_gold"] == 2500
            # Final total
            assert data["total_gold"] == 37500

    @pytest.mark.asyncio(loop_scope="session")
    async def test_total_gold_never_below_zero(
        self, test_app, diamond_customer, test_service, db_session,
        seed_loyalty_tier_configs,
    ):
        """The balance never takes more than what the loyalty discount leaves.

        The diamond customer has nearly the whole price in balance, which is more
        than the discounted price: the total is 0 and never negative.
        """
        from app.models.marketing import Affiliate

        # Give diamond customer a massive affiliate balance
        existing = await db_session.execute(
            select(Affiliate).where(Affiliate.user_id == diamond_customer.id)
        )
        aff = existing.scalar_one_or_none()
        if aff:
            aff.available_balance = 49990
        else:
            aff = Affiliate(
                id=uuid.uuid4(),
                user_id=diamond_customer.id,
                referral_code=f"ZERO{uuid.uuid4().hex[:6].upper()}",
                available_balance=49990,
                is_active=True,
            )
            db_session.add(aff)
        await db_session.commit()

        async with self._make_client(test_app, diamond_customer) as client:
            resp = await client.post("/orders", json={
                "service_id": str(test_service.id),
                "character_name": "ZeroChar",
                "character_realm": "Ravencrest",
                "faction": "alliance",
                "region": "eu",
                "use_affiliate_balance": True,
            })
            assert resp.status_code == 200, resp.text
            data = resp.json()
            assert (data["total_gold"], data["affiliate_balance_used"]) == (0, 44000)  # 12 % less than 50,000

    @pytest.mark.asyncio(loop_scope="session")
    async def test_existing_order_creation_still_works_without_tier(
        self, customer_client, test_service, seed_loyalty_tier_configs,
    ):
        """Orders from the default customer (who may have BRONZE) should still succeed."""
        resp = await customer_client.post("/orders", json={
            "service_id": str(test_service.id),
            "character_name": "RegularChar",
            "character_realm": "Ravencrest",
            "faction": "alliance",
            "region": "eu",
        })
        assert resp.status_code == 200
        data = resp.json()
        # Should have the discount fields in the response (even if None)
        assert "loyalty_discount_percentage" in data
        assert "loyalty_discount_gold" in data
        assert "loyalty_discount_display" in data

    @pytest.mark.asyncio(loop_scope="session")
    async def test_order_response_includes_discount_fields(
        self, customer_client, test_service, seed_loyalty_tier_configs,
    ):
        """Verify OrderResponse schema includes all loyalty discount fields."""
        resp = await customer_client.post("/orders", json={
            "service_id": str(test_service.id),
            "character_name": "SchemaChar",
            "character_realm": "Ravencrest",
            "faction": "horde",
            "region": "eu",
        })
        assert resp.status_code == 200
        data = resp.json()
        # All new fields must be present in response
        for field in ["loyalty_discount_percentage", "loyalty_tier_at_creation",
                      "loyalty_discount_gold", "loyalty_discount_display",
                      "affiliate_balance_used"]:
            assert field in data, f"Missing field: {field}"
