"""A paid seat of a run is no work for one booster: the ones of the run do it. It is in no list of work, wherever somebody looks.

Each test puts a seat and an ordinary order that is the same in front of a list, and only the order is in it. What is general of the
bot, and what an admin reads, says which ones are there.
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models.order import (
    ActorType, BoosterRole, Order, OrderBooster, OrderBoosterStatus, OrderStatus, OrderTransitionHistory, TransitionType,
)
from app.models.user import User
from app.services.assembly_service import open_orders
from app.services.operations_service import OperationsService, current_orders_of
from app.services.recovery_service import scan_transitional_orders
from app.services.stuck_order_service import check_stuck_orders
from tests.test_friend_reward import account, web  # noqa: F401  fixtures
from tests.test_payment_deadline import _new_order, _now
from tests.test_raid_boosters import booster  # noqa: F401  a fixture
from tests.test_raid_prices import buy, new_raid, raid, run_of  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

LONG_AGO = timedelta(days=30)


@pytest.fixture
async def eva(account) -> User:  # noqa: F811
    return await account("Eva")


@pytest.fixture
def pair(raid, run_of, buy, account, db_session, test_service):  # noqa: F811
    """A seat and an order that are the same, for weeks: both would be late, stuck and without anybody."""
    async def make(**values) -> tuple[Order, Order]:
        row = await run_of(raid)
        long = {"created_at": _now() - LONG_AGO, "updated_at": _now() - LONG_AGO, **values}
        seat = await buy(row, customer_id=(await account("Seat")).id, **long)
        order = _new_order((await account("Order")).id, test_service.id, **{"status": OrderStatus.CONFIRMED, "gold_paid": 100_000, "payment_due_at": None, **long})
        db_session.add(order)
        await db_session.flush()
        for one in (seat, order):
            db_session.add(OrderTransitionHistory(
                order_id=one.id, transition_type=TransitionType.STATUS, from_value="pending", to_value="confirmed", actor_type=ActorType.ADMIN,
                created_at=_now() - LONG_AGO,
            ))
        await db_session.commit()
        return seat, order
    return make


def _has(rows, name: str = "order_number") -> set[str]:
    return {row[name] if isinstance(row, dict) else getattr(row, name) for row in rows}


def _only(seat: Order, order: Order, found: set[str]) -> None:
    assert order.order_number in found and seat.order_number not in found, found


async def test_it_says_which_ones_are_work(pair, db_session):
    seat, order = await pair()

    assert (seat.takes_a_booster, order.takes_a_booster) == (False, True)
    _only(seat, order, set(await db_session.scalars(select(Order.order_number).where(Order.takes_a_booster))))


@pytest.mark.parametrize("path", ["/orders/queue", "/orders/recommended"])
async def test_it_is_in_no_queue_and_nobody_is_recommended_it(path, pair, booster, web):  # noqa: F811
    """Who has completed some orders is recommended the ones that wait."""
    seat, order = await pair()

    _only(seat, order, _has((await web(await booster("Bea", total_completed=5), "GET", path)).json()))


async def test_a_booster_does_not_read_it_among_the_orders(pair, booster, web):  # noqa: F811
    seat, order = await pair()

    bea = await booster("Bea")
    _only(seat, order, _has((await web(bea, "GET", "/orders/", params={"page_size": 100})).json()["orders"]))
    assert (await web(bea, "GET", f"/orders/{seat.id}")).status_code == 403


@pytest.mark.parametrize("side", ["web", "discord"])
async def test_nobody_rolls_for_it(side, pair, admin_client, bot_client, db_session):
    seat, _ = await pair()

    refused = await (
        admin_client.patch(f"/orders/{seat.id}", json={"status": "rolling"}) if side == "web" else bot_client.post(f"/bot/orders/{seat.order_number}/start-roll", json={"duration_minutes": 5})
    )

    assert refused.status_code in (400, 409), refused.text
    await db_session.refresh(seat)
    assert seat.status == OrderStatus.CONFIRMED


async def test_it_is_in_no_list_of_open_rolls(pair, web, booster):  # noqa: F811
    seat, order = await pair(status=OrderStatus.ROLLING, roll_ends_at=_now() + timedelta(hours=1))

    _only(seat, order, _has((await web(await booster("Bea"), "GET", "/orders/rolling/active")).json()))


@pytest.mark.parametrize("status", [OrderStatus.CONFIRMED, OrderStatus.IN_PROGRESS])
async def test_it_is_not_in_the_workload_of_anybody(status, pair, booster, bot_client, db_session):  # noqa: F811
    """How busy they are for the recommendations, in Discord and for whoever invites them to a team."""
    bea = await booster("Bea")
    seat, order = await pair(status=status, booster_id=bea.id)
    db_session.add_all([
        OrderBooster(order_id=one.id, booster_id=bea.id, role=BoosterRole.LEAD, status=OrderBoosterStatus.ACTIVE) for one in (seat, order)])
    await db_session.commit()

    assert await current_orders_of(db_session, bea.id) == 1
    assert (await bot_client.get(f"/bot/boosters/{bea.discord_id}")).json()["in_progress_orders"] == 1
    assert await open_orders(db_session, [bea.id]) == {bea.id: 1}


async def test_a_booster_who_was_only_named_is_not_busy_with_it_either(pair, booster, db_session):  # noqa: F811
    bea = await booster("Bea")
    await pair(status=OrderStatus.IN_PROGRESS, booster_id=bea.id)

    assert await open_orders(db_session, [bea.id]) == {bea.id: 1}


@pytest.mark.parametrize("status", [OrderStatus.CONFIRMED, OrderStatus.IN_PROGRESS])
async def test_it_has_no_alert_for_being_late(status, pair, admin_client, db_session):
    seat, order = await pair(status=status, started_at=_now() - LONG_AGO)

    _only(seat, order, {one.order_number for one, _ in await OperationsService().get_sla_orders(db_session)})
    assert [one.id for one, _ in await OperationsService().get_sla_orders(db_session, order_id=seat.id)] == []


@pytest.mark.parametrize("status", [OrderStatus.CONFIRMED, OrderStatus.IN_PROGRESS, OrderStatus.ROLLING])
@pytest.mark.parametrize("look", [check_stuck_orders, scan_transitional_orders], ids=lambda look: look.__name__)
async def test_it_is_not_stuck_while_it_waits_for_its_run(look, status, pair, booster, db_session):  # noqa: F811
    seat, order = await pair(status=status, booster_id=(await booster("Bea")).id, roll_ends_at=_now() - LONG_AGO)

    _only(seat, order, _has(await look(db_session)))


@pytest.mark.parametrize("status", [OrderStatus.CONFIRMED, OrderStatus.ROLLING, OrderStatus.IN_PROGRESS, OrderStatus.COMPLETED])
async def test_the_bot_does_not_offer_it_nor_open_its_ticket(status, pair, bot_client, admin_user):
    """What the bot reads for what it does by itself, and what an admin lists there. Its customer reads it."""
    seat, order = await pair(status=status, created_at=_now())

    for more in ({}, {"admin_discord_id": admin_user.discord_id}):
        page = (await bot_client.get("/bot/orders", params={"status": status.value, "limit": 200, **more})).json()
        _only(seat, order, _has(page["orders"]))


@pytest.mark.parametrize("status", [OrderStatus.PENDING, OrderStatus.CANCELLED])
async def test_the_bot_still_reads_the_ones_with_a_payment_ticket(status, pair, bot_client):
    seat, order = await pair(status=status, created_at=_now(), gold_paid=0)

    page = (await bot_client.get("/bot/orders", params={"status": status.value, "limit": 200})).json()
    assert {seat.order_number, order.order_number} <= _has(page["orders"])
