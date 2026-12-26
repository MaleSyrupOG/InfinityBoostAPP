"""Closing a roll gives the same result from the web and from the bot: a solo winner has to accept."""

from __future__ import annotations

import uuid
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import event, select

from app.models.order import (
    AssemblyStatus,
    BoosterRole,
    Faction,
    Order,
    OrderBooster,
    OrderBoosterStatus,
    OrderRoll,
    OrderStatus,
    Region,
    _utc_now_naive,
)
from app.routers.orders import _helpers
from app.utils.code_generation import generate_payment_code
from app.websocket import manager

pytestmark = pytest.mark.asyncio(loop_scope="session")

ROUTES = ("web", "bot")


async def _rolling_order(db_session, customer_id, service_id, *, required_boosters: int = 1) -> Order:
    now = _utc_now_naive()
    order = Order(
        id=uuid.uuid4(),
        order_number=f"WOW-C{uuid.uuid4().hex[:6].upper()}",
        customer_id=customer_id,
        service_id=service_id,
        booster_id=None,
        status=OrderStatus.ROLLING,
        total_gold=100000,
        gold_paid=0,
        character_name="CloseTest",
        character_realm="Silvermoon",
        faction=Faction.HORDE,
        region=Region.EU,
        verification_code=generate_payment_code(),
        created_at=now,
        updated_at=now,
        required_boosters=required_boosters,
        roll_ends_at=now + timedelta(seconds=10),
    )
    db_session.add(order)
    await db_session.commit()
    await db_session.refresh(order)
    return order


async def _add_roll(db_session, order: Order, booster, value: int) -> None:
    db_session.add(OrderRoll(order_id=order.id, booster_id=booster.id, roll_value=value))
    await db_session.commit()


async def _close(route: str, admin_client, bot_client, order: Order):
    if route == "web":
        return await admin_client.post(f"/orders/{order.id}/end-roll")
    return await bot_client.post(f"/bot/orders/{order.order_number}/end-roll")


async def _pending_order(db_session, bot_client, customer, booster, service) -> Order:
    """A solo order whose roll was closed on Discord and whose winner has not answered."""
    order = await _rolling_order(db_session, customer.id, service.id)
    await _add_roll(db_session, order, booster, 90)
    closed = await bot_client.post(f"/bot/orders/{order.order_number}/end-roll")
    assert closed.status_code == 200, closed.text
    await db_session.refresh(order)
    return order


async def _slot(db_session, order: Order, booster) -> OrderBooster | None:
    return await db_session.scalar(
        select(OrderBooster)
        .where(OrderBooster.order_id == order.id, OrderBooster.booster_id == booster.id)
        .execution_options(populate_existing=True)
    )


@pytest.fixture
def personal_messages(monkeypatch):
    """Every WebSocket message addressed to one user, with its addressee."""
    sent = []

    async def record(message, user_id):
        sent.append((message, user_id))
        return set()

    monkeypatch.setattr(manager, "send_personal", record)
    return sent


# --------------------------------------------------------------------- closing


@pytest.mark.parametrize("route", ROUTES)
async def test_solo_winner_is_invited_whoever_closes(
    route, admin_client, bot_client, db_session, customer_user, booster_user, booster2_user, test_service,
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id)
    await _add_roll(db_session, order, booster_user, 90)
    await _add_roll(db_session, order, booster2_user, 20)

    before = _utc_now_naive()
    resp = await _close(route, admin_client, bot_client, order)
    assert resp.status_code == 200, resp.text

    await db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED
    assert order.booster_id == booster_user.id
    assert order.roll_winner_id == booster_user.id
    assert order.roll_ends_at is None
    assert order.started_at is None

    slot = await _slot(db_session, order, booster_user)
    assert slot is not None
    assert slot.role == BoosterRole.LEAD
    assert slot.status == OrderBoosterStatus.INVITED
    assert slot.accepted_at is None
    assert before + timedelta(minutes=29) < slot.invitation_expires_at <= _utc_now_naive() + timedelta(minutes=30)
    assert await _slot(db_session, order, booster2_user) is None


async def test_bot_close_answer_announces_pending_acceptance(
    bot_client, db_session, customer_user, booster_user, booster2_user, test_service,
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id)
    await _add_roll(db_session, order, booster_user, 90)
    await _add_roll(db_session, order, booster2_user, 20)

    resp = await bot_client.post(f"/bot/orders/{order.order_number}/end-roll")
    assert resp.status_code == 200, resp.text
    body = resp.json()

    assert body["order_number"] == order.order_number
    assert body["winner"] == {
        "discord_id": booster_user.discord_id, "username": booster_user.discord_username, "roll_value": 90,
    }
    assert [r["roll_value"] for r in body["all_rolls"]] == [90, 20]
    assert body["status"] == "confirmed"
    assert body["required_boosters"] == 1
    assert body["assembly_status"] is None
    assert body["pending_acceptance"] is True
    slot = await _slot(db_session, order, booster_user)
    assert body["invitation_expires_at"] == slot.invitation_expires_at.isoformat()


@pytest.mark.parametrize("route", ROUTES)
async def test_close_tells_the_winner_on_the_web(
    route, admin_client, bot_client, db_session, customer_user, booster_user, test_service, personal_messages,
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id)
    await _add_roll(db_session, order, booster_user, 90)

    resp = await _close(route, admin_client, bot_client, order)
    assert resp.status_code == 200, resp.text

    slot = await _slot(db_session, order, booster_user)
    notices = [(m, to) for m, to in personal_messages if m["type"] == "booster_assigned"]
    assert len(notices) == 1
    message, addressee = notices[0]
    # A personal message reaches the booster by either id.
    assert addressee in (str(booster_user.id), booster_user.discord_id)
    assert message["data"] == {
        "order_id": str(order.id),
        "order_number": order.order_number,
        "booster_id": str(booster_user.id),
        "service_name": test_service.name,
        "total_gold": 100000,
        "payout_amount": 65000,
        "invitation_expires_at": slot.invitation_expires_at.isoformat(),
    }


@pytest.mark.parametrize("route", ROUTES)
async def test_team_roll_still_enters_assembly(
    route, admin_client, bot_client, db_session, customer_user, booster_user, test_service, personal_messages,
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id, required_boosters=4)
    await _add_roll(db_session, order, booster_user, 77)

    resp = await _close(route, admin_client, bot_client, order)
    assert resp.status_code == 200, resp.text

    await db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED
    assert order.assembly_status == AssemblyStatus.ASSEMBLING
    assert order.booster_id == booster_user.id
    slot = await _slot(db_session, order, booster_user)
    assert slot.status == OrderBoosterStatus.ACTIVE
    assert slot.role == BoosterRole.LEAD
    assert slot.accepted_at is not None
    assert slot.invitation_expires_at is None
    # A leader has nothing to accept.
    assert [m for m, _ in personal_messages if m["type"] == "booster_assigned"] == []
    if route == "bot":
        body = resp.json()
        assert body["pending_acceptance"] is False
        assert body["invitation_expires_at"] is None
        assert body["assembly_status"] == AssemblyStatus.ASSEMBLING.value
        assert body["required_boosters"] == 4


@pytest.mark.parametrize("route", ROUTES)
async def test_roll_without_rolls_returns_to_confirmed(
    route, admin_client, bot_client, db_session, customer_user, test_service,
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id)

    resp = await _close(route, admin_client, bot_client, order)
    assert resp.status_code == 200, resp.text

    await db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED
    assert order.booster_id is None
    assert order.roll_winner_id is None
    assert order.roll_ends_at is None
    body = resp.json()
    if route == "web":
        assert body["winner_id"] is None
        assert body["all_rolls"] == []
    else:
        assert body == {
            "order_number": order.order_number,
            "winner": None,
            "message": "No boosters rolled. Order returned to confirmed status.",
            "all_rolls": [],
            "status": "confirmed",
            "pending_acceptance": False,
            "invitation_expires_at": None,
        }


@pytest.mark.parametrize("rolls", [0, 1])
@pytest.mark.parametrize("route", ROUTES)
async def test_a_close_refreshes_the_open_web_sessions(
    route, rolls, admin_client, bot_client, db_session, customer_user, booster_user, test_service, monkeypatch,
):
    sent = []

    async def record(message, *args, **kwargs):
        sent.append(message)

    monkeypatch.setattr(manager, "broadcast", record)
    order = await _rolling_order(db_session, customer_user.id, test_service.id)
    if rolls:
        await _add_roll(db_session, order, booster_user, 90)

    resp = await _close(route, admin_client, bot_client, order)

    assert resp.status_code == 200, resp.text
    assert [m for m in sent if m["type"] == "rolling_update"] == [{
        "type": "rolling_update",
        "data": {"order_id": str(order.id), "order_number": order.order_number},
    }]


async def test_close_twice_is_rejected(
    admin_client, bot_client, db_session, customer_user, booster_user, test_service,
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id)
    await _add_roll(db_session, order, booster_user, 90)
    assert (await bot_client.post(f"/bot/orders/{order.order_number}/end-roll")).status_code == 200

    for route in ROUTES:
        resp = await _close(route, admin_client, bot_client, order)
        assert resp.status_code == 400
        assert resp.json()["detail"] == "Order is not in rolling state"


# ----------------------------------------------------- what the bot reads after


async def test_bot_order_payloads_expose_pending_acceptance(
    bot_client, booster_client, db_session, customer_user, booster_user, booster2_user, test_service,
):
    pending = await _pending_order(db_session, bot_client, customer_user, booster_user, test_service)
    expires_at = (await _slot(db_session, pending, booster_user)).invitation_expires_at.isoformat()

    # Assigned by hand from Discord (/admin assign) while another winner was
    # still to answer: that invitation is not the one of the assigned booster.
    assigned = await _pending_order(db_session, bot_client, customer_user, booster_user, test_service)
    assigned.booster_id = booster2_user.id
    await db_session.commit()

    # The same, naming the winner who was still to answer: the invitation is
    # theirs and stays open, but the order has already started.
    started = await _pending_order(db_session, bot_client, customer_user, booster_user, test_service)
    resp = await bot_client.patch(
        f"/bot/orders/{started.order_number}",
        json={"status": "in_progress", "booster_discord_id": booster_user.discord_id},
    )
    assert resp.status_code == 200, resp.text
    assert (await _slot(db_session, started, booster_user)).status == OrderBoosterStatus.INVITED

    async def read(order: Order) -> list[tuple]:
        listed = (await bot_client.get("/bot/orders", params={"limit": 200})).json()["orders"]
        single = (await bot_client.get(f"/bot/orders/{order.order_number}")).json()
        return [
            (o["pending_acceptance"], o["invitation_expires_at"])
            for o in [*(o for o in listed if o["order_number"] == order.order_number), single]
        ]

    assert await read(pending) == [(True, expires_at)] * 2
    assert await read(assigned) == [(False, None)] * 2
    assert await read(started) == [(False, None)] * 2

    accepted = await booster_client.post(f"/orders/{pending.id}/accept-assignment")
    assert accepted.status_code == 200, accepted.text
    assert await read(pending) == [(False, None)] * 2


@pytest.mark.parametrize("path", ["/bot/orders", "/bot/orders/{number}"])
async def test_pending_acceptance_is_read_with_the_order(
    path, bot_client, db_engine, db_session, customer_user, booster_user, test_service,
):
    """An answer that arrives between two queries would show the winner as already assigned."""
    order = await _pending_order(db_session, bot_client, customer_user, booster_user, test_service)
    statements = []

    def record(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(db_engine.sync_engine, "before_cursor_execute", record)
    try:
        resp = await bot_client.get(path.format(number=order.order_number))
    finally:
        event.remove(db_engine.sync_engine, "before_cursor_execute", record)

    assert resp.status_code == 200, resp.text
    slots = [s for s in statements if "order_boosters" in s]
    assert len(slots) == 1
    assert "orders.order_number" in slots[0]


# ------------------------------------------------------ nobody skips the answer


@pytest.mark.parametrize("winner", [True, False])
async def test_the_bot_cannot_start_an_order_nobody_accepted(
    winner, bot_client, db_session, customer_user, booster_user, test_service,
):
    if winner:
        order = await _pending_order(db_session, bot_client, customer_user, booster_user, test_service)
    else:
        order = await _rolling_order(db_session, customer_user.id, test_service.id)
        assert (await bot_client.post(f"/bot/orders/{order.order_number}/end-roll")).status_code == 200

    resp = await bot_client.patch(f"/bot/orders/{order.order_number}", json={"status": "in_progress"})

    assert (resp.status_code, resp.json()["detail"]) == (
        409, "No booster has accepted this order yet",
    )
    await db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED
    if winner:
        assert (await _slot(db_session, order, booster_user)).status == OrderBoosterStatus.INVITED


async def test_the_bot_still_starts_an_order_assigned_by_hand(
    bot_client, db_session, customer_user, booster_user, booster2_user, test_service,
):
    # /admin assign names the booster in the same call, even over a pending winner.
    named = await _pending_order(db_session, bot_client, customer_user, booster_user, test_service)
    resp = await bot_client.patch(
        f"/bot/orders/{named.order_number}",
        json={"status": "in_progress", "booster_discord_id": booster2_user.discord_id},
    )
    assert (resp.status_code, resp.json().get("status")) == (200, "in_progress")

    # The order check starts an order that already had its booster, with no invitation.
    earlier = await _rolling_order(db_session, customer_user.id, test_service.id)
    earlier.status = OrderStatus.CONFIRMED
    earlier.roll_ends_at = None
    earlier.booster_id = booster2_user.id
    await db_session.commit()
    resp = await bot_client.patch(f"/bot/orders/{earlier.order_number}", json={"status": "in_progress"})
    assert (resp.status_code, resp.json().get("status")) == (200, "in_progress")


async def test_discord_expiry_loop_does_not_list_solo_winners(
    bot_client, db_session, customer_user, booster_user, test_service,
):
    """That loop only marks the slot: the order would keep a booster who can no longer accept."""
    order = await _pending_order(db_session, bot_client, customer_user, booster_user, test_service)
    slot = await _slot(db_session, order, booster_user)
    slot.invitation_expires_at = slot.invited_at - timedelta(minutes=1)
    await db_session.commit()

    listed = await bot_client.get("/bot/assembly/expired")

    assert listed.status_code == 200
    assert order.order_number not in {item["order_number"] for item in listed.json()["expired"]}


# ------------------------------------------------ the acceptance reaches Discord


@pytest.fixture
def announced(monkeypatch):
    sent = []

    async def record(order_number, action, booster_discord_id):
        sent.append((order_number, action, booster_discord_id))

    monkeypatch.setattr("app.routers.orders.booster.notify_bot_assignment", record)
    return sent


async def test_web_acceptance_of_a_discord_roll_is_announced_to_the_bot(
    bot_client, booster_client, db_session, customer_user, booster_user, test_service, announced,
):
    order = await _pending_order(db_session, bot_client, customer_user, booster_user, test_service)

    resp = await booster_client.post(f"/orders/{order.id}/accept-assignment")

    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "in_progress"
    assert announced == [(order.order_number, "accepted", booster_user.discord_id)]


async def test_the_acceptance_holds_no_lock_while_the_bot_is_told(
    bot_client, booster_client, db_session, customer_user, booster_user, test_service, monkeypatch,
):
    """The bot writes the ticket on this order before it answers: an open transaction would make both wait."""
    open_transactions = []

    async def record(*args):
        open_transactions.append(db_session.in_transaction())

    monkeypatch.setattr("app.routers.orders.booster.notify_bot_assignment", record)
    order = await _pending_order(db_session, bot_client, customer_user, booster_user, test_service)

    resp = await booster_client.post(f"/orders/{order.id}/accept-assignment")

    assert resp.status_code == 200, resp.text
    assert open_transactions == [False]


async def test_a_booster_reassigned_on_the_web_opens_no_ticket(
    booster_client, db_session, customer_user, booster_user, test_service, announced,
):
    # Reassignment gives an active slot, not an invitation: nothing was won.
    order = await _rolling_order(db_session, customer_user.id, test_service.id)
    order.status = OrderStatus.CONFIRMED
    order.roll_ends_at = None
    order.booster_id = booster_user.id
    db_session.add(OrderBooster(
        order_id=order.id, booster_id=booster_user.id,
        role=BoosterRole.LEAD, status=OrderBoosterStatus.ACTIVE,
    ))
    await db_session.commit()

    resp = await booster_client.post(f"/orders/{order.id}/accept-assignment")

    assert resp.status_code == 200, resp.text
    assert announced == []


@pytest.fixture
def bot_webhook(monkeypatch):
    """The bot's address, answering in turn with the given statuses or errors.

    Do not combine with the client fixtures: they are httpx.AsyncClient too.
    """
    posts, answers, delays = [], [], []

    async def post(self, url, **kwargs):
        posts.append((url, kwargs["json"], kwargs["headers"]))
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(answer, request=httpx.Request("POST", url))

    async def no_wait(seconds):
        delays.append(seconds)

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    monkeypatch.setattr(_helpers.asyncio, "sleep", no_wait)
    monkeypatch.setattr(_helpers, "BOT_WEBHOOK_URL", "http://bot.test")
    return posts, answers, delays


async def test_assignment_notice_carries_the_order_the_decision_and_the_booster(bot_webhook):
    posts, answers, delays = bot_webhook
    answers.append(200)

    await _helpers.notify_bot_assignment("WOW-0001", "accepted", "123")

    assert posts == [(
        "http://bot.test/webhook/assignment-update",
        {"order_number": "WOW-0001", "action": "accepted", "booster_discord_id": "123"},
        {"X-Bot-Key": "test-bot-api-key-12345"},
    )]
    assert delays == []


@pytest.mark.parametrize(
    "failure", [httpx.ConnectError("down"), httpx.ReadTimeout("slow"), 503], ids=["down", "slow", "not ready"],
)
async def test_an_acceptance_the_bot_missed_is_announced_again(failure, bot_webhook):
    posts, answers, delays = bot_webhook
    answers.extend([failure, failure, 200])

    await _helpers.notify_bot_assignment("WOW-0001", "accepted", "123")

    assert len(posts) == 3
    assert posts[0] == posts[1] == posts[2]
    assert len(delays) == 2 and max(delays) <= 5


@pytest.mark.parametrize(
    "action, answer, attempts",
    [
        ("accepted", httpx.ConnectError("down"), 3),  # gives up, and does not raise
        ("accepted", 400, 1),  # the bot understood and refused: asking again changes nothing
        ("declined", 503, 1),  # the bot's order check finds these by itself
    ],
)
async def test_the_notice_is_not_repeated_for_ever(action, answer, attempts, bot_webhook):
    posts, answers, _ = bot_webhook
    answers.extend([answer] * 5)

    await _helpers.notify_bot_assignment("WOW-0001", action, "123")

    assert len(posts) == attempts


async def test_no_assignment_notice_without_a_bot(bot_webhook, monkeypatch):
    posts, _, _ = bot_webhook
    monkeypatch.setattr(_helpers, "BOT_WEBHOOK_URL", "")

    await _helpers.notify_bot_assignment("WOW-0001", "accepted", "123")

    assert posts == []
