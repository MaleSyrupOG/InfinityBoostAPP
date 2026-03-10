"""Tests for customer stats endpoint and list_orders date range / service+booster info."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from app.models.order import Order, OrderStatus
from app.models.customer import Review


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


@pytest.fixture
def _customer_orders_for_stats(db_session, customer_user, booster_user, test_service):
    """Lazily creates test orders; actual creation happens in the test via await."""

    async def _create():
        now = _utc_now_naive()
        orders = []

        # 2 completed orders
        for i in range(2):
            order = Order(
                id=uuid.uuid4(),
                order_number=f"STATS-C-{uuid.uuid4().hex[:6]}",
                verification_code=f"VC{i}",
                customer_id=customer_user.id,
                booster_id=booster_user.id,
                service_id=test_service.id,
                status=OrderStatus.COMPLETED,
                total_gold=100000 * (i + 1),
                gold_paid=100000 * (i + 1),
                character_name="TestChar",
                character_realm="TestRealm",
                faction="alliance",
                region="eu",
                created_at=now - timedelta(days=10 - i),
                updated_at=now,
                completed_at=now,
            )
            db_session.add(order)
            orders.append(order)

        # 1 pending order (should count in total but not completed/gold_spent)
        pending_order = Order(
            id=uuid.uuid4(),
            order_number=f"STATS-P-{uuid.uuid4().hex[:6]}",
            verification_code="VCP",
            customer_id=customer_user.id,
            service_id=test_service.id,
            status=OrderStatus.PENDING,
            total_gold=50000,
            gold_paid=0,
            character_name="TestChar",
            character_realm="TestRealm",
            faction="alliance",
            region="eu",
            created_at=now - timedelta(days=5),
            updated_at=now,
        )
        db_session.add(pending_order)
        orders.append(pending_order)

        # A review for the first completed order
        review = Review(
            id=uuid.uuid4(),
            order_id=orders[0].id,
            customer_id=customer_user.id,
            booster_id=booster_user.id,
            rating=4,
            is_public=True,
            created_at=now,
        )
        db_session.add(review)

        # A second review
        review2 = Review(
            id=uuid.uuid4(),
            order_id=orders[1].id,
            customer_id=customer_user.id,
            booster_id=booster_user.id,
            rating=5,
            is_public=True,
            created_at=now,
        )
        db_session.add(review2)

        await db_session.flush()
        return orders

    return _create


async def test_customer_stats_with_orders(customer_client, _customer_orders_for_stats):
    """GET /customer/stats returns correct aggregated values."""
    await _customer_orders_for_stats()

    resp = await customer_client.get("/customer/stats")
    assert resp.status_code == 200

    data = resp.json()
    assert data["total_orders"] >= 3
    assert data["completed_orders"] >= 2
    assert data["total_gold_spent"] >= 300000  # 100k + 200k
    assert data["average_rating_given"] is not None
    assert 4.0 <= data["average_rating_given"] <= 5.0
    assert data["member_since"] is not None


async def test_customer_stats_unauthenticated(client):
    """GET /customer/stats without auth returns 401."""
    resp = await client.get("/customer/stats")
    assert resp.status_code == 401


async def test_list_orders_date_range(customer_client, db_session, customer_user, test_service):
    """GET /orders with date_from and date_to filters returns only orders in range."""
    now = _utc_now_naive()
    old_date = now - timedelta(days=60)
    recent_date = now - timedelta(days=1)

    old_order = Order(
        id=uuid.uuid4(),
        order_number=f"DR-OLD-{uuid.uuid4().hex[:6]}",
        verification_code="VCO",
        customer_id=customer_user.id,
        service_id=test_service.id,
        status=OrderStatus.COMPLETED,
        total_gold=10000,
        gold_paid=10000,
        character_name="TestChar",
        character_realm="TestRealm",
        faction="alliance",
        region="eu",
        created_at=old_date,
        updated_at=old_date,
        completed_at=old_date,
    )
    recent_order = Order(
        id=uuid.uuid4(),
        order_number=f"DR-NEW-{uuid.uuid4().hex[:6]}",
        verification_code="VCR",
        customer_id=customer_user.id,
        service_id=test_service.id,
        status=OrderStatus.PENDING,
        total_gold=20000,
        gold_paid=0,
        character_name="TestChar",
        character_realm="TestRealm",
        faction="alliance",
        region="eu",
        created_at=recent_date,
        updated_at=recent_date,
    )
    db_session.add_all([old_order, recent_order])
    await db_session.flush()

    # Filter to last 7 days — should exclude old_order
    date_from = (now - timedelta(days=7)).isoformat()
    resp = await customer_client.get("/orders", params={
        "my_orders": True,
        "date_from": date_from,
    })
    assert resp.status_code == 200
    data = resp.json()
    order_numbers = [o["order_number"] for o in data["orders"]]
    assert recent_order.order_number in order_numbers
    assert old_order.order_number not in order_numbers

    # Verify total count is at least 1 (accounts for cross-test fixture orders)
    assert data["total"] >= 1


async def test_list_orders_includes_service_and_booster(customer_client, db_session, customer_user, booster_user, test_service):
    """GET /orders response includes service_name and booster_discord_username."""
    now = _utc_now_naive()
    order = Order(
        id=uuid.uuid4(),
        order_number=f"SB-{uuid.uuid4().hex[:6]}",
        verification_code="VCSB",
        customer_id=customer_user.id,
        booster_id=booster_user.id,
        service_id=test_service.id,
        status=OrderStatus.IN_PROGRESS,
        total_gold=75000,
        gold_paid=75000,
        character_name="TestChar",
        character_realm="TestRealm",
        faction="alliance",
        region="eu",
        created_at=now,
        updated_at=now,
    )
    db_session.add(order)
    await db_session.flush()

    resp = await customer_client.get("/orders", params={"my_orders": True})
    assert resp.status_code == 200

    data = resp.json()
    matched = [o for o in data["orders"] if o["order_number"] == order.order_number]
    assert len(matched) == 1
    assert matched[0]["service_name"] == test_service.name
    assert matched[0]["booster_discord_username"] == booster_user.discord_username


async def test_list_orders_combined_filters(customer_client, db_session, customer_user, test_service):
    """GET /orders with my_orders + status + date range — combined filtering."""
    now = _utc_now_naive()
    completed_recent = Order(
        id=uuid.uuid4(),
        order_number=f"CF-CR-{uuid.uuid4().hex[:6]}",
        verification_code="VCCR",
        customer_id=customer_user.id,
        service_id=test_service.id,
        status=OrderStatus.COMPLETED,
        total_gold=30000,
        gold_paid=30000,
        character_name="TestChar",
        character_realm="TestRealm",
        faction="alliance",
        region="eu",
        created_at=now - timedelta(days=2),
        updated_at=now,
        completed_at=now,
    )
    pending_recent = Order(
        id=uuid.uuid4(),
        order_number=f"CF-PR-{uuid.uuid4().hex[:6]}",
        verification_code="VCPR",
        customer_id=customer_user.id,
        service_id=test_service.id,
        status=OrderStatus.PENDING,
        total_gold=20000,
        gold_paid=0,
        character_name="TestChar",
        character_realm="TestRealm",
        faction="alliance",
        region="eu",
        created_at=now - timedelta(days=1),
        updated_at=now,
    )
    db_session.add_all([completed_recent, pending_recent])
    await db_session.flush()

    date_from = (now - timedelta(days=7)).isoformat()
    resp = await customer_client.get("/orders", params={
        "my_orders": True,
        "status": "completed",
        "date_from": date_from,
    })
    assert resp.status_code == 200
    data = resp.json()
    order_numbers = [o["order_number"] for o in data["orders"]]
    assert completed_recent.order_number in order_numbers
    assert pending_recent.order_number not in order_numbers
