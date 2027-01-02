"""Queue endpoint tests: GET /orders/queue returns CONFIRMED unassigned orders.

Tests the queue endpoint against the real PostgreSQL test database.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest

from app.config import get_settings
from app.models.order import BoosterRole, Faction, Order, OrderBooster, OrderBoosterStatus, OrderStatus, Region
from app.models.user import User
from app.services.assembly_service import estimate_payout_per_booster
from app.utils.code_generation import generate_payment_code

pytestmark = pytest.mark.asyncio(loop_scope="session")


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def _create_order_in_db(
    db_session,
    customer_id: uuid.UUID,
    service_id: uuid.UUID,
    *,
    status: OrderStatus = OrderStatus.PENDING,
    booster_id: uuid.UUID | None = None,
    total_gold: int = 50000,
    required_boosters: int = 1,
    order_number: str | None = None,
    created_at: datetime | None = None,
) -> Order:
    now = created_at or _utc_now_naive()
    order = Order(
        id=uuid.uuid4(),
        order_number=order_number or f"WOW-Q{uuid.uuid4().hex[:6].upper()}",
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
        created_at=now,
        updated_at=now,
        required_boosters=required_boosters,
    )
    db_session.add(order)
    await db_session.flush()
    return order


class TestQueueEndpoint:
    """Verify GET /orders/queue returns only CONFIRMED unassigned orders."""

    async def test_returns_only_confirmed_unassigned(
        self, booster_client, db_session, customer_user, test_service, booster_user
    ):
        """Only CONFIRMED orders with booster_id IS NULL appear in queue."""
        # Create orders in various states
        await _create_order_in_db(db_session, customer_user.id, test_service.id, status=OrderStatus.PENDING)
        confirmed_unassigned = await _create_order_in_db(
            db_session, customer_user.id, test_service.id, status=OrderStatus.CONFIRMED
        )
        await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED, booster_id=booster_user.id
        )
        await _create_order_in_db(db_session, customer_user.id, test_service.id, status=OrderStatus.ROLLING)
        await _create_order_in_db(db_session, customer_user.id, test_service.id, status=OrderStatus.IN_PROGRESS, booster_id=booster_user.id)
        await db_session.commit()

        resp = await booster_client.get("/orders/queue")
        assert resp.status_code == 200

        data = resp.json()
        queue_ids = {o["id"] for o in data}
        # The confirmed unassigned order MUST be in the queue
        assert str(confirmed_unassigned.id) in queue_ids
        # All returned orders must be confirmed and unassigned
        for o in data:
            assert o["status"] == "confirmed"

    async def test_response_includes_service_and_payout_fields(
        self, booster_client, db_session, customer_user, test_service
    ):
        """Response includes service_name, estimated_minutes, and payout_gold."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED, total_gold=100000,
        )
        await db_session.commit()

        resp = await booster_client.get("/orders/queue")
        assert resp.status_code == 200

        match = next((o for o in resp.json() if o["id"] == str(order.id)), None)
        assert match is not None
        assert match["service_name"] == test_service.name
        assert match["estimated_minutes"] == test_service.estimated_minutes
        rate_bp = get_settings().booster_earnings_rate_bp
        expected_payout = estimate_payout_per_booster(100000, 1, rate_bp)
        assert match["payout_gold"] == expected_payout

    async def test_payout_gold_multi_booster(
        self, booster_client, db_session, customer_user, test_service
    ):
        """Payout is divided by required_boosters for multi-booster orders."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED, total_gold=100000, required_boosters=4,
        )
        await db_session.commit()

        resp = await booster_client.get("/orders/queue")
        assert resp.status_code == 200

        match = next((o for o in resp.json() if o["id"] == str(order.id)), None)
        assert match is not None
        rate_bp = get_settings().booster_earnings_rate_bp
        expected_payout = estimate_payout_per_booster(100000, 4, rate_bp)
        assert match["payout_gold"] == expected_payout

    async def test_rolling_orders_excluded(
        self, booster_client, db_session, customer_user, test_service
    ):
        """ROLLING orders are NOT in the queue — they use /rolling/active."""
        rolling = await _create_order_in_db(
            db_session, customer_user.id, test_service.id, status=OrderStatus.ROLLING,
        )
        await db_session.commit()

        resp = await booster_client.get("/orders/queue")
        assert resp.status_code == 200

        queue_ids = {o["id"] for o in resp.json()}
        assert str(rolling.id) not in queue_ids

    async def test_assigned_orders_excluded(
        self, booster_client, db_session, customer_user, test_service, booster_user
    ):
        """Orders assigned to a booster (booster_id IS NOT NULL) are excluded."""
        assigned = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED, booster_id=booster_user.id,
        )
        await db_session.commit()

        resp = await booster_client.get("/orders/queue")
        assert resp.status_code == 200

        queue_ids = {o["id"] for o in resp.json()}
        assert str(assigned.id) not in queue_ids

    async def test_customer_cannot_access_queue(self, customer_client):
        """Customers must not access the queue endpoint — 403."""
        resp = await customer_client.get("/orders/queue")
        assert resp.status_code == 403

    async def test_admin_can_access_queue(
        self, admin_client, db_session, customer_user, test_service
    ):
        """Admins can access the queue for monitoring purposes."""
        await _create_order_in_db(
            db_session, customer_user.id, test_service.id, status=OrderStatus.CONFIRMED,
        )
        await db_session.commit()

        resp = await admin_client.get("/orders/queue")
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)

    async def test_queue_ordered_by_created_at_asc(
        self, booster_client, db_session, customer_user, test_service
    ):
        """Queue returns oldest orders first (FIFO)."""
        from datetime import timedelta

        now = _utc_now_naive()
        older = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED, created_at=now - timedelta(hours=2),
        )
        newer = await _create_order_in_db(
            db_session, customer_user.id, test_service.id,
            status=OrderStatus.CONFIRMED, created_at=now,
        )
        await db_session.commit()

        resp = await booster_client.get("/orders/queue")
        assert resp.status_code == 200

        ids = [o["id"] for o in resp.json()]
        older_idx = ids.index(str(older.id))
        newer_idx = ids.index(str(newer.id))
        assert older_idx < newer_idx

    async def test_an_order_says_the_same_before_during_and_after_its_roll(
        self, booster_client, db_session, customer_user, booster_user, test_service
    ):
        """What a booster decides with: how long it lasts, its kind, the roles that are left, for when it is and what its customer asks for. Some of
        it went away when the roll opened, or once they had won it."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id, status=OrderStatus.CONFIRMED, total_gold=100000, required_boosters=3,
        )
        order.role_template_override = {"tank": 1, "healer": 1, "mdps": 1}
        order.character_class, order.notes, order.scheduled_for = "mage", "Any evening", datetime(2126, 12, 30, 20)
        theirs = OrderBooster(
            order_id=order.id, booster_id=booster_user.id, role=BoosterRole.HEALER, status=OrderBoosterStatus.ACCEPTED,
        )
        db_session.add(theirs)
        await db_session.commit()
        facts = {
            "service_name": test_service.name, "service_category": test_service.category.value, "estimated_minutes": test_service.estimated_minutes,
            "required_boosters": 3, "character_class": "mage", "notes": "Any evening", "scheduled_for": "2126-12-30T20:00:00",
        }
        places = {"required_roles": {"tank": 1, "healer": 1, "mdps": 1}, "free_roles": {"tank": 1, "mdps": 1}, "places_taken": 1}

        async def says(path: str, names: dict, inside: str | None = None) -> dict:
            read = (await booster_client.get(path)).json()
            one, = [one for one in (read[inside] if inside else read) if one["id"] == str(order.id)]
            return {name: one[name] for name in names}

        assert await says("/orders/queue", facts | places) == facts | places
        order.status = OrderStatus.ROLLING
        await db_session.commit()
        assert await says("/orders/rolling/active", facts | places) == facts | places
        order.status, order.booster_id, theirs.status = OrderStatus.CONFIRMED, booster_user.id, OrderBoosterStatus.INVITED
        await db_session.commit()
        # Nobody has said yes, and the place that is kept for them is not free: the leader reads the same in the panel of the team
        kept = places | {"places_taken": 0, "my_role": "healer"}
        assert await says("/orders/assigned", facts | kept) == facts | kept
        order.status, theirs.status = OrderStatus.IN_PROGRESS, OrderBoosterStatus.ACTIVE
        await db_session.commit()
        facts["my_role"] = "healer"  # the places are in the panel of the team
        assert await says("/orders/?booster_orders=true", facts, "orders") == facts
        page = (await booster_client.get(f"/orders/{order.id}")).json()
        assert (page["my_role"], page["service"]["estimated_minutes"]) == ("healer", test_service.estimated_minutes)

    @pytest.mark.parametrize("boosters", [1, 3])
    async def test_the_orders_of_a_booster_say_which_one_waits_for_their_answer(
        self, boosters, booster_client, admin_client, db_session, customer_user, booster_user, test_service
    ):
        """Whoever wins a roll has the order already, and it is not theirs until they accept it: their page cannot offer to start it."""
        order = await _create_order_in_db(
            db_session, customer_user.id, test_service.id, status=OrderStatus.CONFIRMED, booster_id=booster_user.id, required_boosters=boosters,
        )
        place = OrderBooster(order_id=order.id, booster_id=booster_user.id, role=BoosterRole.LEAD, status=OrderBoosterStatus.INVITED)
        db_session.add(place)
        await db_session.commit()

        async def waits(client, **asked) -> bool:
            listed = (await client.get("/orders/", params={"status": "confirmed", "page_size": 100, **asked})).json()["orders"]
            return next(one["waits_for_answer"] for one in listed if one["id"] == str(order.id))

        assert await waits(booster_client, booster_orders=True) is True
        assert await waits(admin_client) is False  # it is not their answer
        place.status = OrderBoosterStatus.ACCEPTED
        await db_session.commit()
        assert await waits(booster_client, booster_orders=True) is False
