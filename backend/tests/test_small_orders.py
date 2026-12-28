"""An order that is worth so little that its boosters get nothing is played like any other one.

A share of 0g used to be an error when somebody accepted, started or completed it. What a service costs is a rule of the
catalogue: an order that exists can be played.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.models.order import BoosterRole, Order, OrderBooster, OrderBoosterStatus, OrderStatus
from tests.conftest import channel_id
from tests.test_roll_expiry import _new_order, _slots
from tests.test_team_invitations import _ok, as_user, build, fresh_places, invite, invited, person  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.fixture
def won(db_session, customer_user, booster_user, test_service):
    """A paid order whose winner has to answer."""
    async def add(gold: int) -> Order:
        order = _new_order(customer_user.id, test_service.id, ends_in_seconds=None)
        order.status, order.total_gold, order.gold_paid, order.booster_id = OrderStatus.CONFIRMED, gold, gold, booster_user.id
        db_session.add(order)
        await db_session.flush()
        db_session.add(OrderBooster(
            order_id=order.id, booster_id=booster_user.id, role=BoosterRole.LEAD, status=OrderBoosterStatus.INVITED,
        ))
        await db_session.commit()
        return order
    return add


@pytest.mark.parametrize("gold", [0, 1])
@pytest.mark.parametrize("side", ["web", "discord"])
async def test_it_is_accepted_and_completed(
    side, gold, won, booster_client, bot_client, admin_client, booster_user, db_session,
):
    order = await won(gold)

    accepted = await (
        booster_client.post(f"/orders/{order.id}/accept-assignment") if side == "web" else bot_client.post(
            f"/bot/orders/{order.order_number}/assignment/accept", json={"discord_id": booster_user.discord_id},
        )
    )
    assert accepted.status_code == 200, accepted.text
    assert (await admin_client.post(f"/orders/{order.id}/complete")).status_code == 200

    place, = await _slots(db_session, order)
    assert (place.status, place.payout_amount) == (OrderBoosterStatus.COMPLETED, 0)
    owed = (await _ok(admin_client.get("/booster-payments/queue")))["queue"]
    assert order.order_number not in str(owed)


@pytest.mark.parametrize("gold", [0, 1])
async def test_its_ticket_closes_because_nobody_is_owed_anything(gold, won, booster_client, bot_client, admin_client, db_session):
    order, ticket = await won(gold), channel_id()
    order.discord_channel_id = ticket
    await db_session.commit()
    await _ok(booster_client.post(f"/orders/{order.id}/accept-assignment"))
    await _ok(admin_client.post(f"/orders/{order.id}/complete"))

    ended = await _ok(bot_client.post("/bot/tickets/ended", json={"tickets": [{"channel_id": ticket}]}))

    assert [one["order_number"] for one in ended["tickets"]] == [order.order_number]


async def test_a_team_starts_and_ends_it_too(build, invited, person, as_user, booster_user, admin_client, db_session):  # noqa: F811
    order, mate = await build(2, total_gold=2, gold_paid=2), await person("Mate")
    place = await invited(order, mate)
    await _ok(as_user(mate).post(f"/orders/{order.id}/team/{place.id}/accept"))

    await _ok(as_user(booster_user).post(f"/orders/{order.id}/team/start"))
    await _ok(admin_client.post(f"/orders/{order.id}/complete"))

    assert {slot.payout_amount for slot in await _slots(db_session, order)} == {0}
    assert await db_session.scalar(select(Order.status).where(Order.id == order.id)) == OrderStatus.COMPLETED


async def test_one_that_costs_gold_and_that_nobody_was_paid_for_keeps_its_ticket(won, booster_client, bot_client, admin_client, db_session):
    order, ticket = await won(100_000), channel_id()
    order.discord_channel_id = ticket
    await db_session.commit()
    await _ok(booster_client.post(f"/orders/{order.id}/accept-assignment"))
    await _ok(admin_client.post(f"/orders/{order.id}/complete"))

    assert (await _ok(bot_client.post("/bot/tickets/ended", json={"tickets": [{"channel_id": ticket}]})))["tickets"] == []
