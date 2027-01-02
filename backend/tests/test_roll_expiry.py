"""The backend closes the rolls whose deadline has passed, and tells both sides (decision D2)."""

from __future__ import annotations

import asyncio
import inspect
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import delete, select, update

from app import main
from app.config import get_settings
from app.models.order import (
    AssemblyStatus, BoosterRole, Faction, Order, OrderBooster, OrderBoosterStatus, OrderRoll, OrderStatus,
    OrderTransitionHistory, Region,
)
from app.routers.orders import _helpers
from app.services import bot_webhook as bot_webhook_service
from app.services import roll_service
from app.utils.code_generation import generate_payment_code
from app.websocket import manager

pytestmark = pytest.mark.asyncio(loop_scope="session")

STATE_KEYS = {
    "order_id", "order_number", "status", "closed", "required_boosters", "roll_ends_at",
    "rolls", "winner", "booster", "pending_acceptance", "invitation_expires_at",
}


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _new_order(customer_id, service_id, *, ends_in_seconds: int | None, required_boosters: int = 1) -> Order:
    now = _now()
    return Order(
        id=uuid.uuid4(),
        order_number=f"WOW-X{uuid.uuid4().hex[:6].upper()}",
        customer_id=customer_id,
        service_id=service_id,
        booster_id=None,
        status=OrderStatus.ROLLING,
        total_gold=100000,
        gold_paid=0,
        character_name="ExpiryTest",
        character_realm="Silvermoon",
        faction=Faction.HORDE,
        region=Region.EU,
        verification_code=generate_payment_code(),
        created_at=now,
        updated_at=now,
        required_boosters=required_boosters,
        roll_ends_at=None if ends_in_seconds is None else now + timedelta(seconds=ends_in_seconds),
    )


async def _rolling_order(db_session, customer_id, service_id, **options) -> Order:
    order = _new_order(customer_id, service_id, **options)
    db_session.add(order)
    await db_session.commit()
    return order


async def _roll(db_session, order: Order, user, value: int) -> None:
    db_session.add(OrderRoll(order_id=order.id, booster_id=user.id, roll_value=value))
    await db_session.commit()


async def _slots(db_session, order: Order) -> list[OrderBooster]:
    return list(await db_session.scalars(
        select(OrderBooster)
        .where(OrderBooster.order_id == order.id)
        .execution_options(populate_existing=True)
    ))


def _state_of(states: list[dict], number: str) -> dict | None:
    return next((s for s in states if s["order_number"] == number), None)


def _public(user) -> dict:
    return {"discord_id": user.discord_id, "username": user.discord_username}


# ------------------------------------------------------------------- the state


async def test_roll_state_of_an_open_round(db_session, customer_user, booster_user, test_service):
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=60)
    await _roll(db_session, order, booster_user, 42)

    state = await roll_service.roll_state(db_session, order)

    assert state == {
        "order_id": str(order.id),
        "order_number": order.order_number,
        "status": "rolling",
        "closed": False,
        "required_boosters": 1,
        "roll_ends_at": order.roll_ends_at.isoformat(),
        "rolls": [{**_public(booster_user), "role": None, "roll_value": 42}],
        "winner": None,
        "booster": None,
        "pending_acceptance": False,
        "invitation_expires_at": None,
    }


async def test_a_winner_replaced_by_hand_is_not_the_winner_any_more(
    db_session, customer_user, booster_user, booster2_user, test_service
):
    """/admin assign over a pending winner changes the booster and leaves roll_winner_id behind."""
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=60)
    await _roll(db_session, order, booster_user, 90)
    await _roll(db_session, order, booster2_user, 20)  # the one who has it now rolled too, and lost
    order.status = OrderStatus.IN_PROGRESS
    order.roll_winner_id = booster_user.id
    order.booster_id = booster2_user.id
    await db_session.commit()

    state = await roll_service.roll_state(db_session, order)

    assert state["closed"] is True
    assert state["winner"] is None
    assert state["booster"] == _public(booster2_user)


async def test_the_bot_reads_the_whole_state_of_a_round(
    bot_client, db_session, customer_user, booster_user, test_service
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=60)
    await _roll(db_session, order, booster_user, 64)
    path = f"/bot/orders/{order.order_number}/rolls"

    is_open = (await bot_client.get(path)).json()
    listed = (await bot_client.get("/bot/orders", params={"status": "rolling", "limit": 200})).json()["orders"]
    assert (await bot_client.post(f"/bot/orders/{order.order_number}/end-roll")).status_code == 200
    closed = (await bot_client.get(path)).json()

    # What the bot already read stays, and the state is added to it.
    assert set(is_open) == STATE_KEYS | {"roll_count"}
    assert is_open["closed"] is False and is_open["roll_count"] == 1
    assert is_open["rolls"][0]["roll_value"] == 64 and is_open["rolls"][0]["rolled_at"]
    # The bot compares the two to know that a round changed.
    assert [o["roll_ends_at"] for o in listed if o["order_number"] == order.order_number] == [is_open["roll_ends_at"]]
    assert closed["closed"] is True and closed["pending_acceptance"] is True
    assert closed["winner"] == {**_public(booster_user), "role": None, "roll_value": 64}
    assert closed["booster"] == _public(booster_user)
    assert (await bot_client.get("/bot/orders/WOW-404/rolls")).status_code == 404


# ------------------------------------------------------------- closing on time


async def test_expired_solo_roll_invites_the_winner(
    db_session, customer_user, booster_user, booster2_user, test_service
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=-5)
    await _roll(db_session, order, booster_user, 90)
    await _roll(db_session, order, booster2_user, 20)

    state = _state_of(await main.close_expired_rolls(db_session), order.order_number)

    assert state is not None
    assert state["closed"] is True and state["status"] == "confirmed"
    assert state["winner"] == {**_public(booster_user), "role": None, "roll_value": 90}
    assert state["pending_acceptance"] is True
    assert [r["roll_value"] for r in state["rolls"]] == [90, 20]

    await db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED
    assert order.booster_id == booster_user.id and order.roll_ends_at is None
    slot, = await _slots(db_session, order)
    assert slot.status == OrderBoosterStatus.INVITED
    assert state["invitation_expires_at"] == slot.invitation_expires_at.isoformat()


async def test_expired_round_without_rolls_returns_to_confirmed(db_session, customer_user, test_service):
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=-5)

    state = _state_of(await main.close_expired_rolls(db_session), order.order_number)

    assert state is not None
    assert state["closed"] is True and state["winner"] is None and state["rolls"] == []
    assert state["pending_acceptance"] is False
    await db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED and order.booster_id is None and order.roll_ends_at is None


async def test_round_still_open_is_left_alone(db_session, customer_user, booster_user, test_service):
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=60)
    await _roll(db_session, order, booster_user, 50)

    assert _state_of(await main.close_expired_rolls(db_session), order.order_number) is None
    await db_session.refresh(order)
    assert order.status == OrderStatus.ROLLING and order.booster_id is None


async def test_expired_team_roll_enters_assembly(db_session, customer_user, booster_user, test_service):
    order = await _rolling_order(
        db_session, customer_user.id, test_service.id, ends_in_seconds=-5, required_boosters=4
    )
    await _roll(db_session, order, booster_user, 77)

    state = _state_of(await main.close_expired_rolls(db_session), order.order_number)

    assert state is not None
    assert state["closed"] is True and state["required_boosters"] == 4
    assert state["winner"]["discord_id"] == booster_user.discord_id
    assert state["pending_acceptance"] is False and state["invitation_expires_at"] is None
    await db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED
    assert order.assembly_status == AssemblyStatus.ASSEMBLING
    assert [slot.status for slot in await _slots(db_session, order)] == [OrderBoosterStatus.ACTIVE]


async def test_one_failing_order_does_not_block_the_rest(
    db_session, customer_user, booster_user, test_service, monkeypatch
):
    broken = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=-10)
    broken_id, broken_number = broken.id, broken.order_number
    healthy = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=-5)
    healthy_number = healthy.order_number
    real_close = roll_service.close_roll

    async def flaky(db, order, actor_type, actor_id):
        if order.order_number == broken_number:
            raise RuntimeError("boom")
        return await real_close(db, order, actor_type, actor_id)

    monkeypatch.setattr(roll_service, "close_roll", flaky)
    logged = []
    monkeypatch.setattr(main.audit_logger, "error", lambda message, *args, **kwargs: logged.append(args[0]))

    numbers = [s["order_number"] for s in await main.close_expired_rolls(db_session)]

    assert healthy_number in numbers
    assert broken_number not in numbers

    # It is tried again on every pass, two seconds apart. The reason is only written once.
    await main.close_expired_rolls(db_session)
    assert logged == [broken_id]
    monkeypatch.setattr(roll_service, "close_roll", real_close)
    assert _state_of(await main.close_expired_rolls(db_session), broken_number)["closed"] is True


@pytest.mark.parametrize("rolled", [False, True])
async def test_a_round_without_a_deadline_gets_the_default_one(
    rolled, db_session, customer_user, booster_user, test_service
):
    """A status change opens a round with no deadline: it must not stay open for ever, nor close at once."""
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=None)
    if rolled:
        await _roll(db_session, order, booster_user, 50)

    assert _state_of(await main.close_expired_rolls(db_session), order.order_number) is None

    await db_session.refresh(order)
    assert order.status == OrderStatus.ROLLING
    minutes = roll_service.ROLL_MINUTES
    assert timedelta(minutes=minutes - 1) < order.roll_ends_at - _now() <= timedelta(minutes=minutes)

    # It is not put off on every pass: the round ends.
    deadline = order.roll_ends_at
    await main.close_expired_rolls(db_session)
    await db_session.refresh(order)
    assert order.roll_ends_at == deadline
    order.roll_ends_at = _now() - timedelta(seconds=1)
    await db_session.commit()
    state = _state_of(await main.close_expired_rolls(db_session), order.order_number)
    assert state["closed"] is True and bool(state["winner"]) is rolled


@pytest.mark.parametrize("closer", ["deadline", "web", "bot"])
async def test_a_booster_already_on_the_order_is_never_replaced_by_the_roll(
    closer, admin_client, bot_client, db_session, customer_user, booster_user, booster2_user, test_service
):
    """Orders assigned by hand before that ended the round are still ROLLING, with rolls."""
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=-5)
    order.booster_id = booster_user.id
    db_session.add(OrderBooster(
        order_id=order.id, booster_id=booster_user.id, role=BoosterRole.LEAD, status=OrderBoosterStatus.ACTIVE,
    ))
    await _roll(db_session, order, booster2_user, 100)

    if closer == "deadline":
        await main.close_expired_rolls(db_session)
    elif closer == "web":
        assert (await admin_client.post(f"/orders/{order.id}/end-roll")).status_code == 200
    else:
        assert (await bot_client.post(f"/bot/orders/{order.order_number}/end-roll")).status_code == 200

    await db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED
    assert order.booster_id == booster_user.id and order.roll_winner_id is None
    assert [(s.booster_id, s.status) for s in await _slots(db_session, order)] == [
        (booster_user.id, OrderBoosterStatus.ACTIVE)
    ]


@asynccontextmanager
async def _saved(session_factory, order: Order):
    """An order that several real connections can see. db_session shares one and never commits for real."""
    order_id = order.id
    async with session_factory() as session:
        session.add(order)
        await session.commit()
    try:
        yield
    finally:
        async with session_factory() as session:
            await session.execute(delete(OrderTransitionHistory).where(OrderTransitionHistory.order_id == order_id))
            await session.execute(delete(Order).where(Order.id == order_id))
            await session.commit()


async def test_a_round_somebody_else_is_closing_waits_for_the_next_pass(
    session_factory, customer_user, test_service
):
    """On a single connection SKIP LOCKED never has anything to skip."""
    order = _new_order(customer_user.id, test_service.id, ends_in_seconds=-5)
    order_id, number = order.id, order.order_number
    async with _saved(session_factory, order), session_factory() as holder, session_factory() as closer:
        await holder.execute(select(Order.id).where(Order.id == order_id).with_for_update())

        skipped = await asyncio.wait_for(main.close_expired_rolls(closer), timeout=10)
        assert _state_of(skipped, number) is None

        await holder.rollback()
        assert _state_of(await main.close_expired_rolls(closer), number)["status"] == "confirmed"


@pytest.mark.parametrize("change", ["first roll", "assigned by hand"])
async def test_a_round_that_changed_after_it_was_listed_is_left_alone(
    change, session_factory, customer_user, booster_user, test_service, monkeypatch
):
    """The pass lists the rounds first and locks them one by one: in between, somebody can roll or assign."""
    if change == "first roll":
        order = _new_order(customer_user.id, test_service.id, ends_in_seconds=None)
        now_is = {"status": OrderStatus.ROLLING, "booster_id": None, "roll_ends_at": _now() + timedelta(seconds=60)}
    else:
        order = _new_order(customer_user.id, test_service.id, ends_in_seconds=-5)
        now_is = {"status": OrderStatus.IN_PROGRESS, "booster_id": booster_user.id, "roll_ends_at": None}
    order_id, number = order.id, order.order_number
    logged = []
    monkeypatch.setattr(main.audit_logger, "error", lambda message, *args, **kwargs: logged.append(args))

    async with _saved(session_factory, order), session_factory() as closer:
        listing = closer.scalars

        async def list_and_change(statement):
            listed = await listing(statement)
            monkeypatch.setattr(closer, "scalars", listing)
            async with session_factory() as somebody:
                await somebody.execute(update(Order).where(Order.id == order_id).values(**now_is))
                await somebody.commit()
            return listed

        monkeypatch.setattr(closer, "scalars", list_and_change)
        assert _state_of(await main.close_expired_rolls(closer), number) is None

        async with session_factory() as reader:
            saved = await reader.get(Order, order_id)
        assert {name: getattr(saved, name) for name in now_is} == now_is
        assert logged == []


# ----------------------------------------------------------- telling both sides


@pytest.fixture
def told(monkeypatch):
    """What one pass tells the web (all, one user, the parties of an order) and the bot."""
    sent = {"all": [], "personal": [], "parties": [], "lists": [], "bot": []}

    async def broadcast(message, *args, **kwargs):
        sent["all"].append(message)

    async def send_personal(message, user_id):
        sent["personal"].append((message, str(user_id)))
        return set()

    async def notify_order_update(data, customer_id=None, booster_id=None, *, lists=None, people=()):
        sent["parties"].append((data, customer_id, booster_id))
        sent["lists"].append((lists, sorted(people)))

    async def notify_bot_roll_state(state):
        sent["bot"].append(state)

    monkeypatch.setattr(manager, "broadcast", broadcast)
    monkeypatch.setattr(manager, "send_personal", send_personal)
    monkeypatch.setattr(manager, "notify_order_update", notify_order_update)
    monkeypatch.setattr(_helpers, "notify_bot_roll_state", notify_bot_roll_state)
    return sent


async def _run_pass(db_session) -> None:
    await main.run_roll_expiry(db_session)
    await asyncio.gather(*main._roll_notices)


async def test_a_closure_on_time_is_told_like_one_by_route(
    told, db_session, customer_user, booster_user, test_service
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=-5)
    await _roll(db_session, order, booster_user, 77)

    await _run_pass(db_session)

    slot, = await _slots(db_session, order)
    ids = {"order_id": str(order.id), "order_number": order.order_number}
    assert told["all"] == [{"type": "rolling_update", "data": {**ids, "lists": ["queue", "rolls"]}}]
    assert told["personal"] == [({
        "type": "booster_assigned",
        "data": {
            **ids,
            "booster_id": str(booster_user.id),
            "service_name": test_service.name,
            "total_gold": 100000,
            "payout_amount": 65000,
            "invitation_expires_at": slot.invitation_expires_at.isoformat(),
        },
    }, str(booster_user.id))]
    assert told["parties"] == [(
        {"id": str(order.id), "order_number": order.order_number, "status": "confirmed"},
        str(customer_user.id), str(booster_user.id),
    )]
    assert told["lists"] == [(["queue", "rolls"], sorted([customer_user.discord_id, booster_user.discord_id]))]
    assert [set(state) for state in told["bot"]] == [STATE_KEYS]
    assert told["bot"][0]["winner"]["roll_value"] == 77


async def test_a_round_nobody_rolled_on_is_told_without_a_winner(told, db_session, customer_user, test_service):
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=-5)

    await _run_pass(db_session)

    assert [message["type"] for message in told["all"]] == ["rolling_update"]
    assert told["personal"] == []
    # The customer was told that the roll opened: they also hear that it is over.
    assert told["parties"] == [(
        {"id": str(order.id), "order_number": order.order_number, "status": "confirmed"}, str(customer_user.id), None,
    )]
    assert [(s["order_number"], s["winner"]) for s in told["bot"]] == [(order.order_number, None)]


async def test_a_slow_bot_does_not_hold_up_the_next_rolls(
    told, monkeypatch, db_session, customer_user, test_service
):
    """The bot answers after it opened tickets and wrote messages: that can take seconds."""
    answered, asked = asyncio.Event(), []

    async def slow(state):
        asked.append(state["order_number"])
        await answered.wait()

    monkeypatch.setattr(_helpers, "notify_bot_roll_state", slow)
    first = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=-10)
    await asyncio.wait_for(main.run_roll_expiry(db_session), timeout=10)
    second = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=-5)
    await asyncio.wait_for(main.run_roll_expiry(db_session), timeout=10)
    waiting = list(main._roll_notices)

    await db_session.refresh(second)
    assert second.status == OrderStatus.CONFIRMED
    answered.set()
    await asyncio.gather(*waiting)
    assert asked == [first.order_number, second.order_number]


async def test_a_failed_web_message_does_not_silence_the_rest(
    told, monkeypatch, db_session, customer_user, test_service
):
    first = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=-10)
    second = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=-5)
    first_number, second_number = first.order_number, second.order_number

    async def broadcast(message, *args, **kwargs):
        if message["data"]["order_number"] == first_number:
            raise RuntimeError("socket")
        told["all"].append(message)

    monkeypatch.setattr(manager, "broadcast", broadcast)

    await _run_pass(db_session)

    assert [message["data"]["order_number"] for message in told["all"]] == [second_number]
    assert [state["order_number"] for state in told["bot"]] == [first_number, second_number]


async def test_the_expiry_task_runs_the_pass_until_the_app_stops(monkeypatch):
    passes = []

    async def run(db):
        passes.append(db)
        if len(passes) == 1:
            raise RuntimeError("database is away")  # one bad pass does not end the task
        raise asyncio.CancelledError

    async def no_wait(seconds):
        assert seconds <= 2

    monkeypatch.setattr(main, "run_roll_expiry", run)
    monkeypatch.setattr(main.asyncio, "sleep", no_wait)

    with pytest.raises(asyncio.CancelledError):
        await main.expired_roll_task()

    assert len(passes) == 2


async def test_the_app_starts_and_stops_the_expiry_task():
    # The tests never run the lifespan: without this, nobody would miss the task.
    source = inspect.getsource(main.lifespan)

    assert "roll_expiry_task = asyncio.create_task(expired_roll_task())" in source
    assert "roll_expiry_task.cancel()" in source


# ------------------------------------------------------------ the bot's address


@pytest.fixture
def bot_webhook(monkeypatch):
    """The bot's address, answering with the given status or error."""
    posts, answers = [], []

    async def post(self, url, **kwargs):
        posts.append((url, kwargs["json"], kwargs["headers"]))
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(answer, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    monkeypatch.setattr(get_settings(), "bot_webhook_url", "http://bot.test")
    return posts, answers


async def test_the_state_is_sent_to_the_bot(bot_webhook):
    posts, answers = bot_webhook
    answers.append(200)
    state = {"order_number": "WOW-0001", "closed": True}

    await _helpers.notify_bot_roll_state(state)

    assert posts == [("http://bot.test/webhook/roll-state", state, {"X-Bot-Key": "test-bot-api-key-12345"})]


@pytest.mark.parametrize("failure", [httpx.ConnectError("down"), 503], ids=["down", "not ready"])
async def test_a_state_the_bot_missed_is_not_repeated(failure, bot_webhook):
    """The bot reads the state by itself in its order check (C1)."""
    posts, answers = bot_webhook
    answers.extend([failure] * 3)

    await _helpers.notify_bot_roll_state({"order_number": "WOW-0001", "closed": True})

    assert len(posts) == 1


async def test_no_state_is_sent_without_a_bot(bot_webhook, monkeypatch):
    posts, _ = bot_webhook
    monkeypatch.setattr(get_settings(), "bot_webhook_url", "")

    await _helpers.notify_bot_roll_state({"order_number": "WOW-0001", "closed": True})

    assert posts == []


@pytest.mark.parametrize("status, logged", [(200, "info"), (503, "warning")])
async def test_a_refused_state_is_not_logged_as_told(status, logged, bot_webhook, monkeypatch):
    _, answers = bot_webhook
    answers.append(status)
    lines = []

    class Recorder:
        def info(self, *args):
            lines.append("info")

        def warning(self, *args):
            lines.append("warning")

    monkeypatch.setattr(bot_webhook_service, "logger", Recorder())

    await _helpers.notify_bot_roll_state({"order_number": "WOW-0001", "closed": True})

    assert lines == [logged]
