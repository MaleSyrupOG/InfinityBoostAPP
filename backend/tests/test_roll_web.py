"""Tests for booster roll endpoints (POST /orders/{id}/roll, GET /orders/{id}/rolls).

Covers:
- Booster rolls on ROLLING order -> success with roll_value and current_rolls
- Duplicate roll attempt -> 400
- Roll on expired roll period -> 400
- Roll on non-ROLLING order -> 400
- Multiple boosters roll -> all recorded, sorted by value descending
- GET /orders/{id}/rolls -> returns sorted list with booster_username
"""

from __future__ import annotations

import uuid
from datetime import timedelta

import httpx
import pytest
import pytest_asyncio

from app.models.order import Order, OrderStatus, Faction, Region
from app.models.user import User, UserRole
from app.services.auth import create_access_token
from app.utils.code_generation import generate_payment_code

pytestmark = pytest.mark.asyncio(loop_scope="session")


def _utc_now_naive():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def _create_rolling_order(
    db_session,
    customer_id: uuid.UUID,
    service_id: uuid.UUID,
    *,
    total_gold: int = 100000,
    roll_duration_minutes: int = 5,
    expired: bool = False,
) -> Order:
    now = _utc_now_naive()
    if expired:
        roll_ends = now - timedelta(minutes=1)
    else:
        roll_ends = now + timedelta(minutes=roll_duration_minutes)

    order = Order(
        id=uuid.uuid4(),
        order_number=f"WOW-R{uuid.uuid4().hex[:6].upper()}",
        customer_id=customer_id,
        service_id=service_id,
        booster_id=None,
        status=OrderStatus.ROLLING,
        total_gold=total_gold,
        gold_paid=0,
        character_name="RollTest",
        character_realm="Silvermoon",
        faction=Faction.HORDE,
        region=Region.EU,
        verification_code=generate_payment_code(),
        created_at=now,
        updated_at=now,
        required_boosters=1,
        roll_ends_at=roll_ends,
    )
    db_session.add(order)
    await db_session.commit()
    await db_session.refresh(order)
    return order


class TestBoosterRollOnOrder:
    """POST /orders/{id}/roll"""

    async def test_booster_rolls_on_rolling_order(
        self, booster_client, db_session, customer_user, test_service
    ):
        """Booster rolls -> 200, returns roll_value and current_rolls."""
        order = await _create_rolling_order(db_session, customer_user.id, test_service.id)

        resp = await booster_client.post(f"/orders/{order.id}/roll", json={"role": "tank"})
        assert resp.status_code == 200

        body = resp.json()
        assert body["order_id"] == str(order.id)
        assert body["order_number"] == order.order_number
        assert 1 <= body["roll_value"] <= 100
        assert len(body["current_rolls"]) == 1
        assert body["current_rolls"][0]["roll_value"] == body["roll_value"]
        assert body["current_rolls"][0]["booster_username"] == "TestBooster"
        assert body["roll_ends_at"] is not None

    async def test_duplicate_roll_rejected(
        self, booster_client, db_session, customer_user, test_service
    ):
        """Booster cannot roll twice on same order -> 400."""
        order = await _create_rolling_order(db_session, customer_user.id, test_service.id)

        resp1 = await booster_client.post(f"/orders/{order.id}/roll", json={"role": "tank"})
        assert resp1.status_code == 200

        resp2 = await booster_client.post(f"/orders/{order.id}/roll", json={"role": "tank"})
        assert resp2.status_code == 400
        assert "already rolled" in resp2.json()["detail"].lower()

    async def test_roll_on_expired_period(
        self, booster_client, db_session, customer_user, test_service
    ):
        """Roll after roll_ends_at -> 400."""
        order = await _create_rolling_order(
            db_session, customer_user.id, test_service.id, expired=True
        )

        resp = await booster_client.post(f"/orders/{order.id}/roll", json={"role": "tank"})
        assert resp.status_code == 400
        assert "ended" in resp.json()["detail"].lower()

    async def test_roll_on_non_rolling_order(
        self, booster_client, db_session, customer_user, test_service
    ):
        """Roll on CONFIRMED (non-ROLLING) order -> 400."""
        now = _utc_now_naive()
        order = Order(
            id=uuid.uuid4(),
            order_number=f"WOW-N{uuid.uuid4().hex[:6].upper()}",
            customer_id=customer_user.id,
            service_id=test_service.id,
            booster_id=None,
            status=OrderStatus.CONFIRMED,
            total_gold=50000,
            gold_paid=0,
            character_name="NonRoll",
            character_realm="Silvermoon",
            faction=Faction.HORDE,
            region=Region.EU,
            verification_code=generate_payment_code(),
            created_at=now,
            updated_at=now,
            required_boosters=1,
        )
        db_session.add(order)
        await db_session.commit()

        resp = await booster_client.post(f"/orders/{order.id}/roll", json={"role": "tank"})
        assert resp.status_code == 400
        assert "not open for rolling" in resp.json()["detail"].lower()

    async def test_multiple_boosters_roll(
        self, booster_client, test_app, db_session, customer_user, test_service, session_factory
    ):
        """Multiple boosters roll -> all recorded, sorted by value descending."""
        order = await _create_rolling_order(db_session, customer_user.id, test_service.id)

        # Create a second booster
        now = _utc_now_naive()
        booster2 = User(
            id=uuid.uuid4(),
            discord_id=f"test_booster2_{uuid.uuid4().hex[:8]}",
            discord_username="TestBooster2",
            role=UserRole.BOOSTER,
            roles=["customer", "booster"],
            is_guild_member=True,
            is_available=True,
            created_at=now,
            updated_at=now,
        )
        async with session_factory() as sess:
            sess.add(booster2)
            await sess.commit()

        token2 = create_access_token({"sub": booster2.discord_id})

        # First booster rolls
        resp1 = await booster_client.post(f"/orders/{order.id}/roll", json={"role": "tank"})
        assert resp1.status_code == 200

        # Second booster rolls
        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://localhost",
            headers={"Authorization": f"Bearer {token2}"},
        ) as client2:
            resp2 = await client2.post(f"/orders/{order.id}/roll", json={"role": "tank"})
        assert resp2.status_code == 200

        body2 = resp2.json()
        assert len(body2["current_rolls"]) == 2
        # Sorted descending by roll_value
        values = [r["roll_value"] for r in body2["current_rolls"]]
        assert values == sorted(values, reverse=True)


class TestGetOrderRolls:
    """GET /orders/{id}/rolls"""

    async def test_get_rolls_returns_sorted_list(
        self, booster_client, test_app, db_session, customer_user, test_service, session_factory
    ):
        """GET /orders/{id}/rolls returns sorted list with booster_username."""
        order = await _create_rolling_order(db_session, customer_user.id, test_service.id)

        # Create a second booster for this test
        now = _utc_now_naive()
        booster3 = User(
            id=uuid.uuid4(),
            discord_id=f"test_booster3_{uuid.uuid4().hex[:8]}",
            discord_username="TestBooster3",
            role=UserRole.BOOSTER,
            roles=["customer", "booster"],
            is_guild_member=True,
            is_available=True,
            created_at=now,
            updated_at=now,
        )
        async with session_factory() as sess:
            sess.add(booster3)
            await sess.commit()

        token3 = create_access_token({"sub": booster3.discord_id})

        # Both boosters roll
        await booster_client.post(f"/orders/{order.id}/roll", json={"role": "tank"})

        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://localhost",
            headers={"Authorization": f"Bearer {token3}"},
        ) as client3:
            await client3.post(f"/orders/{order.id}/roll", json={"role": "tank"})

        # Get rolls
        resp = await booster_client.get(f"/orders/{order.id}/rolls")
        assert resp.status_code == 200

        rolls = resp.json()
        assert len(rolls) == 2
        # Sorted by roll_value descending
        values = [r["roll_value"] for r in rolls]
        assert values == sorted(values, reverse=True)
        # All have booster_username
        for roll in rolls:
            assert roll["booster_username"] is not None
            assert roll["booster_id"] is not None
            assert roll["id"] is not None
            assert roll["rolled_at"] is not None
