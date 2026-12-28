"""A price that comes down to what the customer has paid already completes the payment, as the last part of the gold does.

The same change of status, with the admin who did it, and the same notice.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.models.order import Order, OrderStatus, OrderTransitionHistory
from tests.test_roll_expiry import _new_order
from tests.test_who_hears import (  # noqa: F401  most of them are fixtures
    PAID, PENDING, _do, _in_discord, _ok, as_user, emails, heard, people, person, pushes, told, world,
)

pytestmark = pytest.mark.asyncio(loop_scope="session")
MONEY = {"character_received": "Bank", "realm_received": "Draenor"}


@pytest.fixture
def owed(db_session, customer_user, test_service):
    async def add(paid: int, **values) -> Order:
        order = _new_order(customer_user.id, test_service.id, ends_in_seconds=None)
        order.status, order.gold_paid = OrderStatus.PENDING, paid
        for name, value in values.items():
            setattr(order, name, value)
        db_session.add(order)
        await db_session.commit()
        return order
    return add


async def _changes(db_session, order: Order) -> list[tuple]:
    rows = await db_session.scalars(select(OrderTransitionHistory).where(OrderTransitionHistory.order_id == order.id))
    return [(row.from_value, row.to_value, row.actor_type.value, row.actor_id) for row in rows]


async def test_the_price_of_what_was_paid_confirms_the_order(owed, bot_client, admin_user, db_session):
    order = await owed(60_000)

    changed = await _ok(bot_client.patch(f"/bot/orders/{order.order_number}", json={"total_gold": 60_000}))

    assert changed["status"] == "confirmed"
    await db_session.refresh(order)
    assert (order.status, order.total_gold, order.gold_paid) == (OrderStatus.CONFIRMED, 60_000, 60_000)
    assert await _changes(db_session, order) == [("pending", "confirmed", "admin", admin_user.id)]


@pytest.mark.parametrize("where", ["web", "discord"])
async def test_so_does_a_movement_that_brings_another_price(where, owed, bot_client, admin_client, admin_user, db_session):
    """A movement that is no payment can bring a price too."""
    order = await owed(60_000)
    sent = {**MONEY, "type": "payout", "gold_amount": 5, "total_gold": 60_000}

    await _ok(
        admin_client.post("/transactions", json={**sent, "order_id": str(order.id)}) if where == "web" else
        bot_client.post("/bot/transactions", json={
            **sent, "order_number": order.order_number, "confirmed_by_discord_id": admin_user.discord_id,
        })
    )

    await db_session.refresh(order)
    assert (order.status, order.total_gold, order.gold_paid) == (OrderStatus.CONFIRMED, 60_000, 60_000)
    assert await _changes(db_session, order) == [("pending", "confirmed", "admin", admin_user.id)]


@pytest.mark.parametrize("paid, price", [(60_000, 70_000), (0, 70_000)], ids=["a part is left", "nothing was paid"])
async def test_any_other_price_leaves_it_waiting(paid, price, owed, bot_client, db_session):
    order = await owed(paid)

    await _ok(bot_client.patch(f"/bot/orders/{order.order_number}", json={"total_gold": price}))

    await db_session.refresh(order)
    assert (order.status, await _changes(db_session, order)) == (OrderStatus.PENDING, [])


async def test_the_first_price_of_a_request_confirms_nothing(owed, bot_client, db_session):
    order = await owed(0, service_id=None, total_gold=0)

    await _ok(bot_client.patch(f"/bot/orders/{order.order_number}", json={"total_gold": 5}))

    await db_session.refresh(order)
    assert order.status == OrderStatus.PENDING


async def test_an_order_that_plays_goes_on(owed, bot_client, booster_user, db_session):
    order = await owed(60_000, status=OrderStatus.IN_PROGRESS, booster_id=booster_user.id)

    await _ok(bot_client.patch(f"/bot/orders/{order.order_number}", json={"total_gold": 60_000}))

    await db_session.refresh(order)
    assert order.status == OrderStatus.IN_PROGRESS


async def test_the_customer_hears_that_it_is_paid(world, people, heard, told):  # noqa: F811
    """The one of a payment that completes it, once: that it is paid in full is the same thing."""
    w = await world(**PENDING, gold_paid=60_000)

    await _do(_in_discord(total_gold=60_000), w)

    assert await heard(people.customer) == PAID


async def test_a_refund_with_another_price_says_it_too(world, people, heard, told):  # noqa: F811
    w = await world(**PENDING, gold_paid=60_000)

    await _do(lambda w: w.admin.post("/transactions", json={
        **MONEY, "order_id": w.id, "type": "refund", "gold_amount": 10_000, "total_gold": 50_000,
    }), w)

    assert await heard(people.customer) == PAID
