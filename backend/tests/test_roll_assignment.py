"""Naming the booster while the roll is open ends the round without a winner, by any of the three routes."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app import main
from app.models.order import (
    BoosterRole, BoostStep, Order, OrderBooster, OrderBoosterStatus, OrderRoll, OrderStatus, OrderTransitionHistory,
)
from app.routers.orders import _helpers
from app.websocket import manager
from tests.test_roll_expiry import _now, _public, _roll, _rolling_order, _slots, _state_of

pytestmark = pytest.mark.asyncio(loop_scope="session")

# Every request that names the booster of an order being rolled. Discord's
# /admin assign sends back the status it read, "rolling".
REQUESTS = [
    ("assign", None),
    ("web_patch", None),
    ("web_patch", "in_progress"),
    ("web_patch", "confirmed"),
    ("bot_patch", None),
    ("bot_patch", "rolling"),
    ("bot_patch", "in_progress"),
    ("bot_patch", "confirmed"),
]
WEB_ROUTES = ("assign", "web_patch")


async def _assign(route: str, status: str | None, order: Order, booster, admin_client, bot_client):
    extra = {"status": status} if status else {}
    if route == "assign":
        return await admin_client.post(f"/admin/orders/{order.id}/assign", params={"booster_id": str(booster.id)})
    if route == "web_patch":
        return await admin_client.patch(f"/orders/{order.id}", json={"booster_id": str(booster.id), **extra})
    return await bot_client.patch(
        f"/bot/orders/{order.order_number}", json={"booster_discord_id": booster.discord_id, **extra}
    )


async def _roll_count(db_session, order: Order) -> int:
    return await db_session.scalar(
        select(func.count()).select_from(OrderRoll).where(OrderRoll.order_id == order.id)
    )


@pytest.fixture
def told(monkeypatch):
    """The live messages of the web and the states sent to the bot."""
    sent = {"all": [], "bot": []}

    async def broadcast(message, *args, **kwargs):
        sent["all"].append(message)

    async def notify_bot_roll_state(state):
        sent["bot"].append(state)

    monkeypatch.setattr(manager, "broadcast", broadcast)
    monkeypatch.setattr(_helpers, "notify_bot_roll_state", notify_bot_roll_state)
    return sent


@pytest.mark.parametrize("route, status", REQUESTS)
async def test_the_order_starts_with_the_chosen_booster(
    route, status, told, admin_client, booster2_client, bot_client, db_session,
    customer_user, booster_user, booster2_user, test_service,
):
    # The chosen booster is winning the roll: that used to break uq_order_booster at the close.
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=60)
    await _roll(db_session, order, booster_user, 90)
    await _roll(db_session, order, booster2_user, 20)

    resp = await _assign(route, status, order, booster_user, admin_client, bot_client)

    assert resp.status_code == 200, resp.text
    await db_session.refresh(order)
    assert order.status == OrderStatus.IN_PROGRESS and order.started_at is not None
    assert order.booster_id == booster_user.id
    assert order.roll_winner_id is None and order.roll_ends_at is None
    assert await _roll_count(db_session, order) == 0
    moves = (await db_session.execute(
        select(OrderTransitionHistory.from_value, OrderTransitionHistory.to_value)
        .where(OrderTransitionHistory.order_id == order.id, OrderTransitionHistory.to_value == "in_progress")
    )).all()
    assert [tuple(move) for move in moves] == [("rolling", "in_progress")]
    # /admin assign creates neither the slot nor the first step on a confirmed order either (audit S3).
    slots = [(s.booster_id, s.role, s.status) for s in await _slots(db_session, order)]
    if route in WEB_ROUTES:
        assert slots == [(booster_user.id, BoosterRole.LEAD, OrderBoosterStatus.ACTIVE)]
        assert order.current_step == BoostStep.WAITING
    else:
        assert slots == []

    # Nobody can bring the round back: neither its deadline nor the routes that end it.
    order.roll_ends_at = _now() - timedelta(minutes=1)
    await db_session.commit()
    assert _state_of(await main.close_expired_rolls(db_session), order.order_number) is None
    assert (await admin_client.post(f"/orders/{order.id}/end-roll")).status_code == 400
    assert (await bot_client.post(f"/bot/orders/{order.order_number}/end-roll")).status_code == 400
    late = await booster2_client.post(f"/orders/{order.id}/roll")
    assert (late.status_code, late.json()["detail"]) == (400, "Order is not open for rolling")
    await db_session.refresh(order)
    assert order.status == OrderStatus.IN_PROGRESS and order.booster_id == booster_user.id
    assert len(await _slots(db_session, order)) == len(slots)


@pytest.mark.parametrize("route, status", REQUESTS)
async def test_web_and_discord_are_told(
    route, status, told, admin_client, bot_client, db_session,
    customer_user, booster_user, booster2_user, test_service,
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=60)
    await _roll(db_session, order, booster2_user, 20)

    assert (await _assign(route, status, order, booster_user, admin_client, bot_client)).status_code == 200

    assert [m for m in told["all"] if m["type"] == "rolling_update"] == [
        {"type": "rolling_update", "data": {"order_id": str(order.id), "order_number": order.order_number}}
    ]
    assert told["bot"] == [{
        "order_id": str(order.id),
        "order_number": order.order_number,
        "status": "in_progress",
        "closed": True,
        "required_boosters": 1,
        "roll_ends_at": None,
        "rolls": [],
        "winner": None,
        "booster": _public(booster_user),
        "pending_acceptance": False,
        "invitation_expires_at": None,
    }]
    # A lost notice changes nothing: the bot reads the same when it asks.
    read = (await bot_client.get(f"/bot/orders/{order.order_number}/rolls")).json()
    assert {key: read[key] for key in told["bot"][0]} == told["bot"][0]


@pytest.mark.parametrize("route", ["assign", "bot_patch"])
async def test_discord_is_told_with_the_order_already_saved(
    route, monkeypatch, admin_client, bot_client, db_session, customer_user, booster_user, test_service,
):
    """/admin assign writes the ticket on this order next: an open transaction would make both wait."""
    open_transactions = []

    async def record(state):
        open_transactions.append(db_session.in_transaction())

    monkeypatch.setattr(_helpers, "notify_bot_roll_state", record)
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=60)

    assert (await _assign(route, None, order, booster_user, admin_client, bot_client)).status_code == 200

    assert open_transactions == [False]


@pytest.mark.parametrize("route", WEB_ROUTES)
async def test_whoever_declined_before_can_be_chosen(
    route, admin_client, bot_client, db_session, customer_user, booster_user, test_service,
):
    """Their old slot is used again: uq_order_booster allows one per booster."""
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=60)
    db_session.add(OrderBooster(
        order_id=order.id, booster_id=booster_user.id, role=BoosterRole.LEAD, status=OrderBoosterStatus.DECLINED,
        invitation_expires_at=_now(),
    ))
    await db_session.commit()

    resp = await _assign(route, None, order, booster_user, admin_client, bot_client)

    assert resp.status_code == 200, resp.text
    slot, = await _slots(db_session, order)
    assert slot.status == OrderBoosterStatus.ACTIVE
    assert slot.accepted_at is not None and slot.invitation_expires_at is None


@pytest.mark.parametrize("route, was", [
    ("web_patch", OrderStatus.CONFIRMED),
    ("web_patch", OrderStatus.ROLLING),
    ("bot_patch", OrderStatus.CONFIRMED),
])
async def test_one_request_cannot_open_the_roll_and_name_the_booster(
    route, was, told, admin_client, bot_client, db_session,
    customer_user, booster_user, booster2_user, test_service,
):
    """The round would close with a second winner next to the booster: two payable slots."""
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=60)
    order.status = was
    await _roll(db_session, order, booster2_user, 20)
    before = (order.version, order.roll_ends_at)

    resp = await _assign(route, "rolling", order, booster_user, admin_client, bot_client)

    assert (resp.status_code, resp.json()["detail"]) == (409, "Open the roll or assign a booster, not both.")
    await db_session.refresh(order)
    assert order.status == was and order.booster_id is None
    assert (order.version, order.roll_ends_at) == before
    assert await _roll_count(db_session, order) == 1
    assert await _slots(db_session, order) == []
    assert await db_session.scalar(
        select(func.count()).select_from(OrderTransitionHistory).where(OrderTransitionHistory.order_id == order.id)
    ) == 0
    assert told["bot"] == []


async def test_an_unknown_booster_does_not_end_the_roll(
    admin_client, db_session, customer_user, booster_user, test_service,
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=60)
    await _roll(db_session, order, booster_user, 20)

    resp = await admin_client.patch(f"/orders/{order.id}", json={"booster_id": str(order.id)})

    assert (resp.status_code, resp.json()["detail"]) == (404, "Booster not found")
    await db_session.refresh(order)
    assert order.status == OrderStatus.ROLLING and order.booster_id is None
    assert await _roll_count(db_session, order) == 1


@pytest.mark.parametrize("route, status", REQUESTS)
async def test_the_leader_of_a_team_still_comes_from_the_roll(
    route, status, admin_client, bot_client, db_session, customer_user, booster_user, test_service,
):
    order = await _rolling_order(
        db_session, customer_user.id, test_service.id, ends_in_seconds=60, required_boosters=4
    )
    await _roll(db_session, order, booster_user, 20)

    resp = await _assign(route, status, order, booster_user, admin_client, bot_client)

    assert resp.status_code == 409
    await db_session.refresh(order)
    assert order.status == OrderStatus.ROLLING and order.booster_id is None
    assert await _roll_count(db_session, order) == 1
