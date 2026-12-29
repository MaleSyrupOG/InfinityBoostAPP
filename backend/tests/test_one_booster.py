"""An order for one booster gets them in one way, from every page and every command.

Covers:
- Naming the first booster and changing them leave the same order, wherever it is done: paid, it starts at once
- The whole time and the first stage are for whoever has it now, and the history says who changed it and why
- Discord hears once who has it, and who had it, to have one ticket with the right people
- Nobody starts an order that no booster has, and a start by hand has its first stage
- An order that an admin took back waits for its booster: the bot does not start it again by itself
- The bot reads when it started the first time, which is when its ticket opened
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app.models.order import (
    ActorType, BoosterRole, BoostStep, Order, OrderBooster, OrderBoosterStatus, OrderStatus, OrderTransitionHistory,
    TransitionType,
)
from app.routers.orders import booster
from app.services import order_notices, team_sync
from tests.test_roll_expiry import _now, _rolling_order, _slots

pytestmark = pytest.mark.asyncio(loop_scope="session")

ACTIVE, REASSIGNED = OrderBoosterStatus.ACTIVE, OrderBoosterStatus.REASSIGNED
NOBODY = "No booster has accepted this order yet"


@pytest.fixture
def tickets(monkeypatch):
    """What Discord is told of who has an order, and if the change was already saved."""
    sent = []

    async def record(order_number, booster_discord_id, former_discord_id=None):
        sent.append((order_number, booster_discord_id, former_discord_id))

    for place in (order_notices, team_sync, booster):
        monkeypatch.setattr(place, "tell_ticket", record)
    return sent


@pytest.fixture
def order_of(db_session, customer_user, test_service):
    """An order in that status, and whoever has it."""
    async def make(status: str, who=None, **changes) -> Order:
        order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=None)
        order.status = OrderStatus(status)
        if who:
            order.booster_id = who.id
            db_session.add(OrderBooster(
                order_id=order.id, booster_id=who.id, role=BoosterRole.LEAD, status=ACTIVE, invited_at=_now(), accepted_at=_now(),
            ))
        if order.status == OrderStatus.IN_PROGRESS:
            order.current_step, order.started_at = BoostStep.FINAL_STAGE, _now() - timedelta(hours=5)
        for name, value in changes.items():
            setattr(order, name, value)
        await db_session.commit()
        return order
    return make


@pytest.fixture
def ways(admin_client, bot_client):
    """Every way of naming the booster of an order."""
    def on_the_page(**more):
        return lambda order, who: admin_client.patch(f"/orders/{order.id}", json={"booster_id": str(who.id), **more})

    return {
        "Assign Booster": lambda order, who: admin_client.post(
            f"/admin/orders/{order.id}/assign", params={"booster_id": str(who.id)},
        ),
        "the order": on_the_page(), "the order and its status": on_the_page(status="in_progress"),
        "Reassign": lambda order, who: admin_client.post(
            f"/admin/orders/{order.id}/reassign", json={"new_booster_id": str(who.id), "reason": "Shift change"},
        ),
        "/admin assign": lambda order, who: bot_client.patch(f"/bot/orders/{order.order_number}", json={
            "booster_discord_id": who.discord_id,
            "status": "in_progress" if order.status == OrderStatus.CONFIRMED else order.status.value,
        }),
    }


async def _after(db_session, order: Order) -> dict:
    await db_session.refresh(order)
    return {
        "status": order.status.value, "stage": order.current_step and order.current_step.value, "booster": order.booster_id,
        "places": {slot.booster_id: slot.status for slot in await _slots(db_session, order)},
    }


FIRST = [
    (way, was, *left)
    for way in ("Assign Booster", "the order", "the order and its status", "/admin assign")
    for was, left in {
        "pending": ("pending", None), "confirmed": ("in_progress", "waiting"), "rolling": ("in_progress", "waiting"),
    }.items()
    if (way, was) != ("the order and its status", "pending")  # nobody starts what is not paid
]


@pytest.mark.parametrize("way, was, now, stage", FIRST)
async def test_the_first_booster_of_an_order(
    way, was, now, stage, ways, tickets, order_of, db_session, booster_user,
):
    order = await order_of(was)

    answer = await ways[way](order, booster_user)

    assert answer.status_code == 200, answer.text
    assert await _after(db_session, order) == {
        "status": now, "stage": stage, "booster": booster_user.id, "places": {booster_user.id: ACTIVE},
    }
    assert tickets == [(order.order_number, booster_user.discord_id, None)]


@pytest.mark.parametrize("was, now, stage", [
    ("pending", "pending", None), ("confirmed", "in_progress", "waiting"), ("rolling", "in_progress", "waiting"),
    ("in_progress", "in_progress", "waiting"),
])
@pytest.mark.parametrize("way", ["Reassign", "/admin assign"])
async def test_changing_the_booster_starts_the_order_with_the_new_one(
    way, was, now, stage, ways, tickets, order_of, db_session, booster_user, booster2_user,
):
    order = await order_of(was, booster2_user)
    version = order.version

    answer = await ways[way](order, booster_user)

    assert answer.status_code == 200, answer.text
    assert await _after(db_session, order) == {
        "status": now, "stage": stage, "booster": booster_user.id,
        "places": {booster_user.id: ACTIVE, booster2_user.id: REASSIGNED},
    }
    assert order.version > version
    if now == "in_progress":  # or they would be late from the first minute
        assert order.started_at > _now() - timedelta(minutes=5)
    assert tickets == [(order.order_number, booster_user.discord_id, booster2_user.discord_id)]


@pytest.mark.parametrize("was", ["confirmed", "in_progress"])
async def test_the_answer_of_the_page_says_how_the_order_is_now(was, ways, order_of, booster_user, booster2_user):
    answer = (await ways["Reassign"](await order_of(was, booster2_user), booster_user)).json()

    assert (answer["status"], answer["current_step"]) == ("in_progress", "waiting")
    assert {place["booster_id"]: place["status"] for place in answer["order_boosters"]} == {
        str(booster_user.id): "active", str(booster2_user.id): "reassigned",
    }


@pytest.mark.parametrize("was", ["pending", "confirmed", "rolling", "in_progress"])
@pytest.mark.parametrize("way, reason", [("Reassign", "Shift change"), ("/admin assign", None)])
async def test_the_history_says_that_the_booster_changed_and_the_page_why(
    way, reason, was, ways, order_of, db_session, admin_client, admin_user, booster_user, booster2_user,
):
    order = await order_of(was, booster2_user)

    await ways[way](order, booster_user)

    change = (await db_session.scalars(select(OrderTransitionHistory).where(
        OrderTransitionHistory.order_id == order.id, OrderTransitionHistory.transition_type == TransitionType.STATUS,
    ))).one()
    assert (change.from_value, change.to_value) == (was, "pending" if was == "pending" else "in_progress")
    assert (change.actor_type, change.actor_id) == (ActorType.ADMIN, admin_user.id)
    assert change.reason == f"Booster changed{f': {reason}' if reason else ''}"


async def test_an_admin_who_names_the_winner_answers_for_them_and_the_ticket_opens(
    ways, tickets, order_of, db_session, booster_user,
):
    order = await order_of("confirmed", booster_user)
    slot, = await _slots(db_session, order)
    slot.status, slot.accepted_at, slot.invitation_expires_at = OrderBoosterStatus.INVITED, None, _now() + timedelta(minutes=9)
    await db_session.commit()

    assert (await ways["/admin assign"](order, booster_user)).status_code == 200

    assert (await _after(db_session, order))["places"] == {booster_user.id: ACTIVE}
    assert tickets == [(order.order_number, booster_user.discord_id, None)]


# ------------------------------------------------------------------------------------- starting it by hand


@pytest.fixture
def starts(admin_client, bot_client, booster_client):
    return {
        "Override": lambda order: admin_client.post(
            f"/admin/orders/{order.id}/override-status", json={"status": "in_progress", "reason": "By hand"},
        ),
        "the status": lambda order: admin_client.patch(f"/orders/{order.id}", json={"status": "in_progress"}),
        "the bot": lambda order: bot_client.patch(f"/bot/orders/{order.order_number}", json={"status": "in_progress"}),
        "Start Order": lambda order: booster_client.post(f"/orders/{order.id}/accept-assignment"),
    }


@pytest.mark.parametrize("was", ["confirmed", "rolling"])
@pytest.mark.parametrize("way", ["Override", "the status", "the bot"])
async def test_nobody_starts_an_order_without_a_booster(way, was, starts, tickets, order_of, db_session):
    order = await order_of(was)
    before = await _after(db_session, order)

    answer = await starts[way](order)

    assert (answer.status_code, answer.json()["detail"]) == (409, NOBODY)
    assert await _after(db_session, order) == before
    assert tickets == []


@pytest.mark.parametrize("way", ["Override", "the status", "the bot", "Start Order"])
async def test_an_order_starts_with_its_first_stage_and_its_ticket(way, starts, tickets, order_of, db_session, booster_user):
    order = await order_of("confirmed", booster_user)

    answer = await starts[way](order)

    assert answer.status_code == 200, answer.text
    after = await _after(db_session, order)
    assert (after["status"], after["stage"]) == ("in_progress", "waiting")
    # The bot opens the ticket itself of what it starts.
    assert tickets == ([] if way == "the bot" else [(order.order_number, booster_user.discord_id, None)])


async def test_what_an_admin_took_back_waits_for_its_booster(
    starts, order_of, admin_client, bot_client, db_session, booster_user,
):
    """The bot starts by itself what is paid and has a booster. After a restart it started this too, and undid the admin."""
    order = await order_of("in_progress", booster_user)

    async def listed() -> dict:
        orders = (await bot_client.get("/bot/orders", params={"status": "confirmed"})).json()["orders"]
        return next(one for one in orders if one["order_number"] == order.order_number)

    async def move(status: str) -> None:
        answer = await admin_client.post(
            f"/admin/orders/{order.id}/override-status", json={"status": status, "reason": "By hand"},
        )
        assert answer.status_code == 200, answer.text

    await move("confirmed")
    assert (await listed())["sent_back"] is True
    refused = await starts["the bot"](order)
    assert (refused.status_code, refused.json()["detail"]) == (409, "An admin took this order back: its booster starts it")

    # Waiting for its payment is another thing: paid again, it starts as any other.
    await move("pending")
    order.gold_paid = order.total_gold
    await move("confirmed")
    assert (await listed())["sent_back"] is False
    assert (await starts["the bot"](order)).status_code == 200


# ----------------------------------------------------------------------------- what the bot reads of who had it


async def test_the_bot_reads_who_had_the_order_and_since_when_it_plays(
    ways, order_of, bot_client, db_session, booster_user, booster2_user,
):
    order = await order_of("in_progress", booster2_user)
    await ways["Reassign"](order, booster_user)
    await db_session.refresh(order)

    listed = next(
        one for one in (await bot_client.get("/bot/orders", params={"status": "in_progress"})).json()["orders"]
        if one["order_number"] == order.order_number
    )
    read = (await bot_client.get(f"/bot/orders/{order.order_number}")).json()

    for answer in (listed, read):
        assert answer["booster_discord_id"] == booster_user.discord_id
        assert answer["former_boosters"] == [booster2_user.discord_id]
        assert answer["started_at"] == order.started_at.isoformat()


async def test_the_bot_reads_when_an_order_started_the_first_time(
    ways, starts, order_of, admin_client, bot_client, db_session, booster_user, booster2_user,
):
    """Its ticket is from then, whoever has the order now: `started_at` begins again with each booster and each start."""
    order = await order_of("confirmed", booster2_user)

    async def read(status: str = "in_progress") -> list[str]:
        listed = (await bot_client.get("/bot/orders", params={"status": status})).json()["orders"]
        return [
            next(one for one in listed if one["order_number"] == order.order_number)["first_started_at"],
            (await bot_client.get(f"/bot/orders/{order.order_number}")).json()["first_started_at"],
        ]

    assert await read("confirmed") == [None, None]
    assert (await starts["Override"](order)).status_code == 200
    first, = set(await read())
    started = order.started_at
    assert abs(datetime.fromisoformat(first) - started) < timedelta(seconds=5)

    await ways["Reassign"](order, booster_user)
    await db_session.refresh(order)
    assert order.started_at > started and await read() == [first] * 2

    back = await admin_client.post(f"/admin/orders/{order.id}/override-status", json={"status": "confirmed", "reason": "By hand"})
    assert back.status_code == 200 and await read("confirmed") == [first] * 2
    assert (await starts["Override"](order)).status_code == 200
    assert await read() == [first] * 2


async def test_an_order_without_its_history_started_when_it_says(order_of, bot_client, booster_user):
    """One that was in progress before the history was written, or that came from a file."""
    order = await order_of("in_progress", booster_user)

    read = (await bot_client.get(f"/bot/orders/{order.order_number}")).json()

    assert read["first_started_at"] == read["started_at"] == order.started_at.isoformat()


@pytest.mark.parametrize("status", ["completed", "cancelled"])
@pytest.mark.parametrize("way", ["Assign Booster", "the order", "/admin assign"])
async def test_an_order_that_ended_gets_no_booster(way, status, ways, tickets, order_of, db_session, booster_user):
    """Their place would never be completed, and it would block the payment by hand. Only Discord refused it."""
    order = await order_of(status)
    before = await _after(db_session, order)

    answer = await ways[way](order, booster_user)

    assert (answer.status_code, answer.json()["detail"]) == (400, f"Cannot change the booster of a {status} order.")
    assert (await _after(db_session, order), tickets) == (before, [])


async def test_an_order_that_nobody_left_has_no_former_booster(order_of, bot_client, booster_user):
    order = await order_of("in_progress", booster_user)

    assert (await bot_client.get(f"/bot/orders/{order.order_number}")).json()["former_boosters"] == []
