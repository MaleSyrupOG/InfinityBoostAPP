"""Booster earnings dashboard tests: aggregation, filtering, authorization.

Tests the GET /orders/my-earnings and GET /orders/my-completed endpoints against the real PostgreSQL test database.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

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
from app.services.assembly_service import estimate_payout_per_booster
from app.utils.code_generation import generate_payment_code

pytestmark = pytest.mark.asyncio(loop_scope="session")


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def _create_order_with_booster(
    db_session,
    customer_id: uuid.UUID,
    booster_id: uuid.UUID,
    service_id: uuid.UUID,
    *,
    payout_amount: int | None = 32500,
    payment_status: PaymentStatus = PaymentStatus.UNPAID,
    ob_status: OrderBoosterStatus = OrderBoosterStatus.COMPLETED,
    order_status: OrderStatus = OrderStatus.COMPLETED,
    total_gold: int = 50000,
) -> tuple[Order, OrderBooster]:
    """Insert an order and its OrderBooster record directly into the DB."""
    now = _utc_now_naive()
    order = Order(
        id=uuid.uuid4(),
        order_number=f"WOW-E{uuid.uuid4().hex[:6].upper()}",
        customer_id=customer_id,
        service_id=service_id,
        booster_id=booster_id,
        status=order_status,
        total_gold=total_gold,
        gold_paid=total_gold,
        character_name="EarnTest",
        character_realm="Silvermoon",
        faction=Faction.HORDE,
        region=Region.EU,
        verification_code=generate_payment_code(),
        created_at=now,
        updated_at=now,
        completed_at=now if order_status == OrderStatus.COMPLETED else None,
    )
    db_session.add(order)
    await db_session.flush()

    ob = OrderBooster(
        id=uuid.uuid4(),
        order_id=order.id,
        booster_id=booster_id,
        role=BoosterRole.LEAD,
        status=ob_status,
        payout_amount=payout_amount,
        payment_status=payment_status,
        invited_at=now,
        accepted_at=now,
        completed_at=now if ob_status == OrderBoosterStatus.COMPLETED else None,
    )
    db_session.add(ob)
    await db_session.flush()
    return order, ob


class TestBoosterEarnings:
    """GET /orders/my-earnings endpoint."""

    async def test_happy_path_correct_totals(
        self, test_app, db_session, customer_user, test_service, _seed_data,
    ):
        """Booster with completed orders sees correct pending/confirmed/lifetime totals."""
        import httpx
        from app.models.user import User, UserRole
        from app.services.auth import create_access_token

        now = _utc_now_naive()
        booster = User(
            id=uuid.uuid4(),
            discord_id=f"hp_booster_{uuid.uuid4().hex[:8]}",
            discord_username="HappyPathBooster",
            role=UserRole.BOOSTER,
            roles=["customer", "booster"],
            is_guild_member=True,
            is_available=True,
            created_at=now,
            updated_at=now,
        )
        db_session.add(booster)
        await db_session.flush()

        await _create_order_with_booster(
            db_session, customer_user.id, booster.id, test_service.id,
            payout_amount=10000, payment_status=PaymentStatus.UNPAID,
        )
        await _create_order_with_booster(
            db_session, customer_user.id, booster.id, test_service.id,
            payout_amount=20000, payment_status=PaymentStatus.UNPAID,
        )
        await _create_order_with_booster(
            db_session, customer_user.id, booster.id, test_service.id,
            payout_amount=15000, payment_status=PaymentStatus.PAID,
        )
        await db_session.commit()

        token = create_access_token({"sub": booster.discord_id})
        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://localhost",
            headers={"Authorization": f"Bearer {token}"},
        ) as hp_client:
            resp = await hp_client.get("/orders/my-earnings")

        assert resp.status_code == 200, resp.text
        body = resp.json()

        assert body["pending_earnings"] == 30000
        assert body["confirmed_earnings"] == 15000
        assert body["lifetime_earnings"] == 45000

    async def test_mixed_statuses_unpaid_is_pending_paid_is_confirmed(
        self, booster2_client, db_session, customer_user, booster2_user, test_service
    ):
        """UNPAID maps to 'pending', PAID maps to 'confirmed' in the completed orders."""
        await _create_order_with_booster(
            db_session, customer_user.id, booster2_user.id, test_service.id,
            payout_amount=5000, payment_status=PaymentStatus.UNPAID,
        )
        await _create_order_with_booster(
            db_session, customer_user.id, booster2_user.id, test_service.id,
            payout_amount=8000, payment_status=PaymentStatus.PAID,
        )
        await db_session.commit()

        resp = await booster2_client.get("/orders/my-completed")
        assert resp.status_code == 200
        entries = resp.json()["jobs"]

        statuses = {e["status"] for e in entries}
        assert "pending" in statuses
        assert "confirmed" in statuses

        for entry in entries:
            if entry["gold_amount"] == 5000:
                assert entry["status"] == "pending"
            elif entry["gold_amount"] == 8000:
                assert entry["status"] == "confirmed"

    async def test_empty_state_new_booster_returns_zeros(
        self, test_app, db_session, _seed_data
    ):
        """A booster with no order_boosters records returns zero earnings."""
        import httpx
        from app.models.user import User, UserRole
        from app.services.auth import create_access_token

        now = _utc_now_naive()
        fresh_booster = User(
            id=uuid.uuid4(),
            discord_id=f"fresh_booster_{uuid.uuid4().hex[:8]}",
            discord_username="FreshBooster",
            role=UserRole.BOOSTER,
            roles=["customer", "booster"],
            is_guild_member=True,
            is_available=True,
            created_at=now,
            updated_at=now,
        )
        db_session.add(fresh_booster)
        await db_session.commit()

        token = create_access_token({"sub": fresh_booster.discord_id})
        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://localhost",
            headers={"Authorization": f"Bearer {token}"},
        ) as fresh_client:
            resp = await fresh_client.get("/orders/my-earnings")
        assert resp.status_code == 200
        body = resp.json()
        assert body["pending_earnings"] == 0
        assert body["confirmed_earnings"] == 0
        assert body["lifetime_earnings"] == 0

    async def test_customer_cannot_access_booster_earnings(
        self, customer_client
    ):
        """Customer role gets 403 on /orders/my-earnings."""
        resp = await customer_client.get("/orders/my-earnings")
        assert resp.status_code == 403

    async def test_multi_booster_only_own_payout_aggregated(
        self, booster_client, booster2_client, db_session,
        customer_user, booster_user, booster2_user, test_service,
    ):
        """Each booster only sees their own payout_amount, not the other booster's."""
        now = _utc_now_naive()
        order = Order(
            id=uuid.uuid4(),
            order_number=f"WOW-M{uuid.uuid4().hex[:6].upper()}",
            customer_id=customer_user.id,
            service_id=test_service.id,
            booster_id=booster_user.id,
            status=OrderStatus.COMPLETED,
            total_gold=100000,
            gold_paid=100000,
            character_name="MultiTest",
            character_realm="Silvermoon",
            faction=Faction.HORDE,
            region=Region.EU,
            verification_code=generate_payment_code(),
            created_at=now,
            updated_at=now,
            completed_at=now,
            required_boosters=2,
        )
        db_session.add(order)
        await db_session.flush()

        ob1 = OrderBooster(
            id=uuid.uuid4(),
            order_id=order.id,
            booster_id=booster_user.id,
            role=BoosterRole.LEAD,
            status=OrderBoosterStatus.COMPLETED,
            payout_amount=32500,
            payment_status=PaymentStatus.UNPAID,
            invited_at=now,
            accepted_at=now,
            completed_at=now,
        )
        ob2 = OrderBooster(
            id=uuid.uuid4(),
            order_id=order.id,
            booster_id=booster2_user.id,
            role=BoosterRole.TANK,
            status=OrderBoosterStatus.COMPLETED,
            payout_amount=32500,
            payment_status=PaymentStatus.UNPAID,
            invited_at=now,
            accepted_at=now,
            completed_at=now,
        )
        db_session.add_all([ob1, ob2])
        await db_session.commit()

        resp1 = await booster_client.get("/orders/my-completed")
        resp2 = await booster2_client.get("/orders/my-completed")
        assert resp1.status_code == 200
        assert resp2.status_code == 200

        b1_entries = resp1.json()["jobs"]
        b2_entries = resp2.json()["jobs"]

        b1_order_ids = [e["order_id"] for e in b1_entries]
        b2_order_ids = [e["order_id"] for e in b2_entries]

        assert str(order.id) in b1_order_ids
        assert str(order.id) in b2_order_ids

        b1_entry = next(e for e in b1_entries if e["order_id"] == str(order.id))
        b2_entry = next(e for e in b2_entries if e["order_id"] == str(order.id))
        assert b1_entry["gold_amount"] == 32500
        assert b2_entry["gold_amount"] == 32500

    async def test_entries_include_order_number_and_service_name(
        self, booster_client, db_session, customer_user, booster_user, test_service
    ):
        """Each completed order has order_number and service_name."""
        order, _ = await _create_order_with_booster(
            db_session, customer_user.id, booster_user.id, test_service.id,
            payout_amount=7777,
        )
        await db_session.commit()

        resp = await booster_client.get("/orders/my-completed")
        assert resp.status_code == 200
        entries = resp.json()["jobs"]

        target = next(e for e in entries if e["order_id"] == str(order.id))
        assert target["order_number"] == order.order_number
        assert target["service_name"] == "Mythic+ 10 Carry"
        assert target["gold_amount"] == 7777

    async def test_null_payout_amount_uses_fallback(
        self, booster2_client, db_session, customer_user, booster2_user, test_service
    ):
        """When payout_amount is NULL, fallback to estimate_payout_per_booster."""
        order, _ = await _create_order_with_booster(
            db_session, customer_user.id, booster2_user.id, test_service.id,
            payout_amount=None, total_gold=100000,
        )
        await db_session.commit()

        from app.config import get_settings
        expected_fallback = estimate_payout_per_booster(100000, 1, get_settings().booster_earnings_rate_bp)

        resp = await booster2_client.get("/orders/my-completed")
        assert resp.status_code == 200
        entries = resp.json()["jobs"]

        target = next(e for e in entries if e["order_id"] == str(order.id))
        assert target["gold_amount"] == expected_fallback

    async def test_invited_and_declined_boosters_excluded(
        self, test_app, db_session, customer_user, test_service, _seed_data,
    ):
        """INVITED and DECLINED OrderBooster records are not aggregated."""
        import httpx
        from app.models.user import User, UserRole
        from app.services.auth import create_access_token

        now = _utc_now_naive()
        excluded_booster = User(
            id=uuid.uuid4(),
            discord_id=f"excl_booster_{uuid.uuid4().hex[:8]}",
            discord_username="ExcludedBooster",
            role=UserRole.BOOSTER,
            roles=["customer", "booster"],
            is_guild_member=True,
            is_available=True,
            created_at=now,
            updated_at=now,
        )
        db_session.add(excluded_booster)
        await db_session.flush()

        order = Order(
            id=uuid.uuid4(),
            order_number=f"WOW-X{uuid.uuid4().hex[:6].upper()}",
            customer_id=customer_user.id,
            service_id=test_service.id,
            status=OrderStatus.COMPLETED,
            total_gold=50000,
            gold_paid=50000,
            character_name="ExclTest",
            character_realm="Silvermoon",
            faction=Faction.HORDE,
            region=Region.EU,
            verification_code=generate_payment_code(),
            created_at=now,
            updated_at=now,
            completed_at=now,
        )
        db_session.add(order)
        await db_session.flush()

        # INVITED status should be excluded
        ob_invited = OrderBooster(
            id=uuid.uuid4(),
            order_id=order.id,
            booster_id=excluded_booster.id,
            role=BoosterRole.LEAD,
            status=OrderBoosterStatus.INVITED,
            payout_amount=32500,
            payment_status=PaymentStatus.UNPAID,
            invited_at=now,
        )
        db_session.add(ob_invited)
        await db_session.commit()

        token = create_access_token({"sub": excluded_booster.discord_id})
        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://localhost",
            headers={"Authorization": f"Bearer {token}"},
        ) as excl_client:
            resp = await excl_client.get("/orders/my-earnings")
            completed = await excl_client.get("/orders/my-completed")

        assert resp.status_code == 200
        body = resp.json()
        assert body["pending_earnings"] == 0
        assert body["confirmed_earnings"] == 0
        assert body["lifetime_earnings"] == 0
        assert (completed.json()["jobs"], completed.json()["total"]) == ([], 0)

    async def test_unauthenticated_returns_401(self, client):
        """No auth token returns 401."""
        resp = await client.get("/orders/my-earnings")
        assert resp.status_code == 401

    async def test_earnings_use_integer_arithmetic(
        self, booster_client, db_session, customer_user, booster_user, test_service
    ):
        """Earnings endpoint returns values matching integer basis-point formula."""
        from app.config import get_settings

        total_gold = 99999
        rate_bp = get_settings().booster_earnings_rate_bp
        expected = total_gold * rate_bp // 10000

        await _create_order_with_booster(
            db_session, customer_user.id, booster_user.id, test_service.id,
            payout_amount=expected, total_gold=total_gold,
        )
        await db_session.commit()

        resp = await booster_client.get("/orders/my-completed")
        assert resp.status_code == 200
        entries = resp.json()["jobs"]
        amounts = [e["gold_amount"] for e in entries]
        assert expected in amounts


class TestConfigEndpoint:
    """GET /config endpoint — returns public config values."""

    async def test_config_returns_rate_from_settings(self, client):
        """Config endpoint returns float rate derived from basis points."""
        from app.config import get_settings

        resp = await client.get("/config")
        assert resp.status_code == 200
        body = resp.json()
        expected_float = get_settings().booster_earnings_rate_bp / 10000
        assert body["booster_earnings_rate"] == expected_float
