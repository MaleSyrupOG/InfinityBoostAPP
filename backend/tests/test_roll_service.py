"""A roll follows the same rules through the web route and the bot route."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select, update

from app.config import Settings, get_settings
from app.models.order import (
    BoosterRole, Faction, Order, OrderBooster, OrderBoosterStatus, OrderRoll, OrderStatus, Region,
)
from app.models.user import User
from app.utils.code_generation import generate_payment_code
from app.websocket import manager

pytestmark = pytest.mark.asyncio(loop_scope="session")

ROUTES = ("web", "bot")


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def _order(
    db_session,
    customer_id: uuid.UUID,
    service_id: uuid.UUID,
    *,
    required_boosters: int = 1,
    minutes: int = 120,
    status: OrderStatus = OrderStatus.ROLLING,
    advertiser_id: uuid.UUID | None = None,
) -> Order:
    now = _now()
    order = Order(
        id=uuid.uuid4(),
        order_number=f"WOW-S{uuid.uuid4().hex[:6].upper()}",
        customer_id=customer_id,
        advertiser_id=advertiser_id,
        service_id=service_id,
        booster_id=None,
        status=status,
        total_gold=100000,
        gold_paid=0,
        character_name="RollTest",
        character_realm="Silvermoon",
        faction=Faction.HORDE,
        region=Region.EU,
        verification_code=generate_payment_code(),
        created_at=now,
        updated_at=now,
        required_boosters=required_boosters,
        roll_ends_at=now + timedelta(minutes=minutes),
    )
    db_session.add(order)
    await db_session.commit()
    await db_session.refresh(order)
    return order


async def _roll(route: str, order: Order, web_client, bot_client, discord_id: str):
    """The same booster rolls through the web session or through the bot key."""
    if route == "web":
        return await web_client.post(f"/orders/{order.id}/roll")
    return await bot_client.post(
        f"/bot/orders/{order.order_number}/roll", json={"discord_id": discord_id}
    )


async def _open(route: str, order: Order, admin_client, bot_client) -> None:
    """Open a one-hour round, the length the bot asks for."""
    if route == "web":
        client, path = admin_client, f"/orders/{order.id}/start-roll"
    else:
        client, path = bot_client, f"/bot/orders/{order.order_number}/start-roll"
    resp = await client.post(path, json={"roll_duration_minutes": 60})
    assert resp.status_code == 200, resp.text


async def _close(route: str, order: Order, admin_client, bot_client):
    if route == "web":
        return await admin_client.post(f"/orders/{order.id}/end-roll")
    return await bot_client.post(f"/bot/orders/{order.order_number}/end-roll")


async def _roll_count(db_session, order: Order) -> int:
    return await db_session.scalar(
        select(func.count()).select_from(OrderRoll).where(OrderRoll.order_id == order.id)
    )


async def _declined_round(route: str, order: Order, admin_client, booster_client, bot_client) -> None:
    """The booster wins a round and turns the order down: it returns to the queue."""
    await _open(route, order, admin_client, bot_client)
    rolled = await booster_client.post(f"/orders/{order.id}/roll")
    assert rolled.status_code == 200, rolled.text
    closed = await admin_client.post(f"/orders/{order.id}/end-roll")
    assert closed.status_code == 200, closed.text
    declined = await booster_client.post(f"/orders/{order.id}/decline-assignment")
    assert declined.status_code == 200, declined.text


def _seconds_left(order: Order) -> float:
    return (order.roll_ends_at - _now()).total_seconds()


@pytest.mark.parametrize("route", ROUTES)
async def test_first_solo_roll_sets_a_short_deadline(
    route, booster_client, bot_client, db_session, customer_user, booster_user, test_service
):
    order = await _order(db_session, customer_user.id, test_service.id)

    resp = await _roll(route, order, booster_client, bot_client, booster_user.discord_id)
    assert resp.status_code == 200, resp.text

    await db_session.refresh(order)
    assert 0 < _seconds_left(order) <= 3600
    sent_deadline = datetime.fromisoformat(resp.json()["roll_ends_at"].replace("Z", "+00:00"))
    assert sent_deadline.replace(tzinfo=None) == order.roll_ends_at


@pytest.mark.parametrize("route", ROUTES)
async def test_later_rolls_keep_the_deadline(
    route, booster_client, booster2_client, bot_client, db_session,
    customer_user, booster_user, booster2_user, test_service,
):
    order = await _order(db_session, customer_user.id, test_service.id)

    first = await _roll(route, order, booster_client, bot_client, booster_user.discord_id)
    assert first.status_code == 200, first.text
    await db_session.refresh(order)
    deadline = order.roll_ends_at
    assert 0 < _seconds_left(order) <= 3600

    second = await _roll(route, order, booster2_client, bot_client, booster2_user.discord_id)
    assert second.status_code == 200, second.text
    await db_session.refresh(order)
    assert order.roll_ends_at == deadline


async def test_solo_and_team_deadlines_come_from_their_own_setting(
    monkeypatch, booster_client, db_session, customer_user, test_service
):
    monkeypatch.setattr(get_settings(), "solo_roll_seconds", 45)
    monkeypatch.setattr(get_settings(), "group_roll_seconds", 20)
    solo = await _order(db_session, customer_user.id, test_service.id)
    team = await _order(db_session, customer_user.id, test_service.id, required_boosters=4)

    assert (await booster_client.post(f"/orders/{solo.id}/roll")).status_code == 200
    assert (await booster_client.post(f"/orders/{team.id}/roll")).status_code == 200

    await db_session.refresh(solo)
    await db_session.refresh(team)
    assert 40 < _seconds_left(solo) <= 45
    assert 15 < _seconds_left(team) <= 20


@pytest.mark.parametrize(
    "case, expected",
    [
        ("customer", (403, "Not eligible for this roll")),
        ("advertiser", (403, "Not eligible for this roll")),
        ("duplicate", (400, "You have already rolled on this order")),
        ("expired", (400, "Roll period has ended")),
        ("not_rolling", (400, "Order is not open for rolling")),
    ],
)
async def test_both_routes_refuse_the_same_rolls(
    case, expected, booster_client, bot_client, db_session, customer_user, booster_user, test_service
):
    answers = []
    for route in ROUTES:
        order = await _order(
            db_session,
            booster_user.id if case == "customer" else customer_user.id,
            test_service.id,
            advertiser_id=booster_user.id if case == "advertiser" else None,
            minutes=-1 if case == "expired" else 120,
            status=OrderStatus.CONFIRMED if case == "not_rolling" else OrderStatus.ROLLING,
        )
        if case == "duplicate":
            first = await _roll(route, order, booster_client, bot_client, booster_user.discord_id)
            assert first.status_code == 200, first.text
        resp = await _roll(route, order, booster_client, bot_client, booster_user.discord_id)
        answers.append((resp.status_code, resp.json()["detail"]))

    assert answers == [expected, expected]


async def test_a_suspended_booster_cannot_roll_from_discord(
    bot_client, db_session, customer_user, booster2_user, test_service
):
    # The web turns a suspended account away at login, with another text. The
    # bot key has no login: this check is the only one on that side.
    order = await _order(db_session, customer_user.id, test_service.id)
    await db_session.execute(update(User).where(User.id == booster2_user.id).values(is_banned=True))
    await db_session.commit()

    resp = await _roll("bot", order, None, bot_client, booster2_user.discord_id)

    assert (resp.status_code, resp.json()["detail"]) == (403, "Not eligible for this roll")
    assert await _roll_count(db_session, order) == 0


@pytest.mark.parametrize("route", ROUTES)
async def test_an_admin_without_the_booster_role_cannot_lead_a_team(
    route, admin_client, bot_client, db_session, customer_user, admin_user, test_service
):
    order = await _order(db_session, customer_user.id, test_service.id, required_boosters=4)

    resp = await _roll(route, order, admin_client, bot_client, admin_user.discord_id)

    assert (resp.status_code, resp.json()["detail"]) == (403, "A booster role is required to lead a team")
    assert await _roll_count(db_session, order) == 0


@pytest.mark.parametrize("route", ROUTES)
async def test_a_roll_refreshes_the_open_web_sessions(
    route, monkeypatch, booster_client, bot_client, db_session, customer_user, booster_user, test_service
):
    sent = []

    async def record(message, *args, **kwargs):
        sent.append(message)

    monkeypatch.setattr(manager, "broadcast", record)
    order = await _order(db_session, customer_user.id, test_service.id)

    resp = await _roll(route, order, booster_client, bot_client, booster_user.discord_id)

    assert resp.status_code == 200, resp.text
    assert sent == [{
        "type": "rolling_update",
        "data": {"order_id": str(order.id), "order_number": order.order_number},
    }]


@pytest.mark.parametrize("required_boosters", [1, 4])
async def test_web_roll_reaches_discord(
    required_boosters, monkeypatch, booster_client, db_session, customer_user, test_service
):
    sent = []

    async def fake_notify_team(number, action, **fields):
        sent.append((number, action))

    monkeypatch.setattr("app.routers.orders.rolls.notify_team", fake_notify_team)
    order = await _order(
        db_session, customer_user.id, test_service.id, required_boosters=required_boosters
    )

    resp = await booster_client.post(f"/orders/{order.id}/roll")

    assert resp.status_code == 200, resp.text
    assert sent == [(order.order_number, "roll")]


@pytest.mark.parametrize("route", ROUTES)
async def test_a_new_round_after_a_decline_starts_clean(
    route, admin_client, booster_client, bot_client, db_session,
    customer_user, booster_user, test_service,
):
    order = await _order(db_session, customer_user.id, test_service.id, status=OrderStatus.CONFIRMED)
    await _declined_round(route, order, admin_client, booster_client, bot_client)

    await _open(route, order, admin_client, bot_client)

    assert await _roll_count(db_session, order) == 0

    # Whoever rolled in the earlier round can roll again, and that roll is the
    # first one: it starts the short countdown instead of keeping the hour.
    again = await _roll(route, order, booster_client, bot_client, booster_user.discord_id)
    assert again.status_code == 200, again.text
    assert len(again.json()["current_rolls" if route == "web" else "all_rolls"]) == 1
    await db_session.refresh(order)
    assert _seconds_left(order) <= get_settings().solo_roll_seconds


@pytest.mark.parametrize("route", ROUTES)
async def test_a_roll_of_an_earlier_round_does_not_win_the_new_one(
    route, admin_client, booster_client, booster2_client, bot_client, db_session,
    customer_user, booster_user, booster2_user, test_service,
):
    order = await _order(db_session, customer_user.id, test_service.id, status=OrderStatus.CONFIRMED)
    await _declined_round(route, order, admin_client, booster_client, bot_client)
    # The best roll there is, and the earliest: it would win any tie.
    await db_session.execute(
        update(OrderRoll).where(OrderRoll.order_id == order.id).values(roll_value=100)
    )
    await db_session.commit()

    await _open(route, order, admin_client, bot_client)
    rolled = await _roll(route, order, booster2_client, bot_client, booster2_user.discord_id)
    assert rolled.status_code == 200, rolled.text
    closed = await admin_client.post(f"/orders/{order.id}/end-roll")

    assert closed.status_code == 200, closed.text
    assert closed.json()["winner_id"] == str(booster2_user.id)
    assert len(closed.json()["all_rolls"]) == 1


@pytest.mark.parametrize("route", ROUTES)
async def test_whoever_declined_can_win_the_next_round(
    route, admin_client, booster_client, bot_client, db_session,
    customer_user, booster_user, test_service,
):
    order = await _order(db_session, customer_user.id, test_service.id, status=OrderStatus.CONFIRMED)
    await _declined_round(route, order, admin_client, booster_client, bot_client)
    await _open(route, order, admin_client, bot_client)
    rolled = await _roll(route, order, booster_client, bot_client, booster_user.discord_id)
    assert rolled.status_code == 200, rolled.text

    closed = await _close(route, order, admin_client, bot_client)

    assert closed.status_code == 200, closed.text
    await db_session.refresh(order)
    assert order.booster_id == booster_user.id
    # One row per booster and order: the declined one is used again, with
    # nothing left of the earlier answer.
    slots = (await db_session.scalars(
        select(OrderBooster)
        .where(OrderBooster.order_id == order.id)
        .execution_options(populate_existing=True)
    )).all()
    assert [(s.booster_id, s.role) for s in slots] == [(booster_user.id, BoosterRole.LEAD)]
    if route == "web":
        assert slots[0].status == OrderBoosterStatus.INVITED
        assert slots[0].accepted_at is None
        assert slots[0].invitation_expires_at > _now()
    else:
        assert slots[0].status == OrderBoosterStatus.ACTIVE
        assert slots[0].accepted_at is not None
        assert slots[0].invitation_expires_at is None


async def _set_rolling(path: str, order: Order, web_client, bot_client):
    """The three ways to put an order into ROLLING without the start-roll routes."""
    if path == "override":
        return await web_client.post(
            f"/admin/orders/{order.id}/override-status",
            json={"status": "rolling", "reason": "Offer it again"},
        )
    if path == "web_patch":
        return await web_client.patch(f"/orders/{order.id}", json={"status": "rolling"})
    return await bot_client.patch(f"/bot/orders/{order.order_number}", json={"status": "rolling"})


@pytest.mark.parametrize("path", ["override", "web_patch", "bot_patch"])
async def test_a_round_opened_by_a_status_change_starts_clean(
    path, admin_client, booster_client, bot_client, db_session,
    customer_user, booster_user, test_service,
):
    # What an earlier round leaves behind: a roll and a deadline already passed.
    order = await _order(
        db_session, customer_user.id, test_service.id, status=OrderStatus.CONFIRMED, minutes=-5
    )
    db_session.add(OrderRoll(order_id=order.id, booster_id=booster_user.id, roll_value=100))
    await db_session.commit()

    resp = await _set_rolling(path, order, admin_client, bot_client)

    assert resp.status_code == 200, resp.text
    await db_session.refresh(order)
    assert order.status == OrderStatus.ROLLING
    assert await _roll_count(db_session, order) == 0
    assert order.roll_ends_at is None

    again = await _roll("web", order, booster_client, bot_client, booster_user.discord_id)
    assert again.status_code == 200, again.text
    await db_session.refresh(order)
    assert 0 < _seconds_left(order) <= get_settings().solo_roll_seconds


@pytest.mark.parametrize("path", ["override", "web_patch", "own_order", "bot_patch"])
async def test_a_status_change_cannot_reopen_the_roll_of_an_assigned_order(
    path, admin_client, booster_client, bot_client, db_session,
    customer_user, booster_user, test_service,
):
    """A second winner would leave two payable slots on an order with one place."""
    order = await _order(db_session, customer_user.id, test_service.id, status=OrderStatus.CONFIRMED)
    order.booster_id = booster_user.id
    db_session.add(OrderBooster(
        order_id=order.id, booster_id=booster_user.id,
        role=BoosterRole.LEAD, status=OrderBoosterStatus.ACTIVE,
    ))
    await db_session.commit()

    # "own_order": the assigned booster may edit the order, so the rule holds for them too.
    client = booster_client if path == "own_order" else admin_client
    resp = await _set_rolling("web_patch" if path == "own_order" else path, order, client, bot_client)

    assert (resp.status_code, resp.json()["detail"]) == (
        409, "A booster is already assigned. Use reassign instead."
    )
    await db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED
    assert order.booster_id == booster_user.id


async def test_solo_roll_seconds_has_the_bounds_of_group_roll_seconds():
    required = {"database_url": "postgresql+asyncpg://u:p@localhost/x", "bot_api_key": "k", "secret_key": "s"}

    assert Settings(**required).solo_roll_seconds == 10
    with pytest.raises(ValidationError):
        Settings(**required, solo_roll_seconds=9)
    with pytest.raises(ValidationError):
        Settings(**required, solo_roll_seconds=3601)
