"""The winner of a solo roll accepts, declines or runs out of time by one rule, on the web and in Discord."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import event

from app import main
from app.config import get_settings
from app.models.order import (
    AssemblyStatus, BoosterRole, BoostStep, Order, OrderBooster, OrderBoosterStatus, OrderStatus,
)
from app.models.user import User
from app.services import assignment_service
from app.services.assembly_service import assembly_service, calculate_payout_per_booster
from app.websocket import manager
from tests.test_roll_close import _pending_order, _slot
from tests.test_roll_expiry import _now, _rolling_order, _slots

pytestmark = pytest.mark.asyncio(loop_scope="session")

SIDES = ("web", "discord")
EXPIRERS = ("task", "route")


async def _answer(side: str, answer: str, order: Order, booster_client, bot_client, booster):
    """The booster accepts or declines on one of the two sides."""
    if side == "web":
        return await booster_client.post(f"/orders/{order.id}/{answer}-assignment")
    return await bot_client.post(
        f"/bot/orders/{order.order_number}/assignment/{answer}", json={"discord_id": booster.discord_id}
    )


async def _run_out(db_session, slot: OrderBooster) -> None:
    slot.invitation_expires_at = _now() - timedelta(minutes=1)
    await db_session.commit()


async def _expire(by: str, db_session, bot_client, slot: OrderBooster) -> None:
    """One pass of the backend's task, or the bot's route for one invitation."""
    if by == "task":
        await main.expire_assignments(db_session)
    else:
        resp = await bot_client.post(f"/bot/assembly/expire/{slot.id}")
        assert resp.status_code == 200, resp.text


async def _team_invitation(db_session, customer, service, leader, guest) -> OrderBooster:
    """A guest who did not answer the invitation to a team in time."""
    order = await _rolling_order(db_session, customer.id, service.id, ends_in_seconds=None, required_boosters=4)
    order.status, order.booster_id = OrderStatus.CONFIRMED, leader.id
    order.assembly_status = AssemblyStatus.ASSEMBLING
    slot = OrderBooster(
        order_id=order.id, booster_id=guest.id, role=BoosterRole.TANK, status=OrderBoosterStatus.INVITED,
        invitation_expires_at=_now() - timedelta(minutes=1),
    )
    db_session.add(slot)
    await db_session.commit()
    return slot


@pytest.fixture
def told(monkeypatch, db_session):
    """What the bot and the staff hear, and the notifications of each user."""
    sent = {"bot": [], "staff": [], "personal": []}

    async def notify_bot_assignment(order_number, action, booster_discord_id):
        # The bot writes on the order before it answers: an open transaction would make both wait.
        assert not db_session.in_transaction()
        sent["bot"].append((order_number, action, booster_discord_id))

    async def broadcast(message, *args, **kwargs):
        sent["staff"].append(message)

    async def send_personal(message, user_id):
        if message["type"] == "notification":
            sent["personal"].append((message["data"]["title"], str(user_id)))
        return set()

    for module in ("orders._helpers", "orders.booster", "bot"):
        monkeypatch.setattr(f"app.routers.{module}.notify_bot_assignment", notify_bot_assignment)

    def listen():
        """From here on: how the order got to have a winner is not what is being checked."""
        monkeypatch.setattr(manager, "broadcast", broadcast)
        monkeypatch.setattr(manager, "send_personal", send_personal)

    sent["listen"] = listen
    return sent


def _order_update(order: Order, status: str) -> dict:
    return {
        "type": "order_update",
        "data": {"order_id": str(order.id), "order_number": order.order_number, "status": status},
    }


# ------------------------------------------------------------- accepting, declining


@pytest.mark.parametrize("side", SIDES)
async def test_accepting_starts_the_order(
    side, told, booster_client, bot_client, db_session, customer_user, booster_user, test_service,
):
    order = await _pending_order(db_session, bot_client, customer_user, booster_user, test_service)
    told["listen"]()

    resp = await _answer(side, "accept", order, booster_client, bot_client, booster_user)

    assert resp.status_code == 200, resp.text
    assert (resp.json()["order_number"], resp.json()["status"]) == (order.order_number, "in_progress")
    await db_session.refresh(order)
    assert order.status == OrderStatus.IN_PROGRESS and order.started_at is not None
    assert order.current_step == BoostStep.WAITING
    assert order.booster_id == booster_user.id
    slot, = await _slots(db_session, order)
    assert slot.status == OrderBoosterStatus.ACTIVE and slot.accepted_at is not None
    assert slot.payout_amount == calculate_payout_per_booster(
        order.total_gold, 1, get_settings().booster_earnings_rate_bp
    )
    assert told["bot"] == [(order.order_number, "accepted", booster_user.discord_id)]
    assert told["staff"] == [_order_update(order, "in_progress")]
    assert told["personal"] == [("Booster Assigned", str(customer_user.id))]

    again = await _answer(side, "accept", order, booster_client, bot_client, booster_user)
    assert (again.status_code, again.json()["detail"]) == (400, "No pending assignment found")
    assert len(told["bot"]) == 1


@pytest.mark.parametrize("side", SIDES)
async def test_declining_returns_the_order_to_the_queue(
    side, told, booster_client, bot_client, db_session, customer_user, booster_user, test_service,
):
    order = await _pending_order(db_session, bot_client, customer_user, booster_user, test_service)
    told["listen"]()

    resp = await _answer(side, "decline", order, booster_client, bot_client, booster_user)

    assert resp.status_code == 200, resp.text
    assert (resp.json()["order_number"], resp.json()["status"]) == (order.order_number, "confirmed")
    await db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED
    assert order.booster_id is None and order.roll_winner_id is None
    assert [slot.status for slot in await _slots(db_session, order)] == [OrderBoosterStatus.DECLINED]
    assert str(order.id) in {item["id"] for item in (await booster_client.get("/orders/queue")).json()}
    assert told["bot"] == [(order.order_number, "declined", booster_user.discord_id)]
    assert told["staff"] == [_order_update(order, "confirmed")]
    assert told["personal"] == []


@pytest.mark.parametrize("side", SIDES)
async def test_an_order_that_started_cannot_be_declined(
    side, told, booster_client, bot_client, db_session, customer_user, booster_user, test_service,
):
    """It would stay in progress with nobody on it, and out of the queue."""
    order = await _pending_order(db_session, bot_client, customer_user, booster_user, test_service)
    order.status = OrderStatus.IN_PROGRESS
    await db_session.commit()

    resp = await _answer(side, "decline", order, booster_client, bot_client, booster_user)

    assert (resp.status_code, resp.json()["detail"]) == (400, "This order has already started")
    await db_session.refresh(order)
    assert order.status == OrderStatus.IN_PROGRESS and order.booster_id == booster_user.id
    assert (await _slot(db_session, order, booster_user)).status == OrderBoosterStatus.INVITED
    assert told["bot"] == []


async def test_discord_refuses_what_the_web_refuses(
    told, client, booster_client, booster2_client, bot_client, db_session,
    customer_user, booster_user, booster2_user, test_service,
):
    order = await _pending_order(db_session, bot_client, customer_user, booster_user, test_service)
    slot = await _slot(db_session, order, booster_user)
    path = f"/bot/orders/{order.order_number}/assignment"

    async def refused(answer, discord_id, base=path):
        resp = await bot_client.post(f"{base}/{answer}", json={"discord_id": discord_id})
        return resp.status_code, resp.json()["detail"]

    for answer in ("accept", "decline"):
        assert await refused(answer, booster2_user.discord_id) == (403, "You are not the assigned booster")
        assert await refused(answer, "000000000000000000") == (404, "User not found")
        assert await refused(answer, customer_user.discord_id) == (403, "Booster or admin access required")
        assert await refused(answer, booster_user.discord_id, "/bot/orders/WOW-999999/assignment") == (
            404, "Order not found",
        )
        unsigned = await client.post(f"{path}/{answer}", json={"discord_id": booster_user.discord_id})
        assert unsigned.status_code == 401
        on_the_web = await _answer("web", answer, order, booster2_client, bot_client, booster2_user)
        assert (on_the_web.status_code, on_the_web.json()["detail"]) == (403, "You are not the assigned booster")

    await _run_out(db_session, slot)
    assert await refused("accept", booster_user.discord_id) == (400, "Assignment has expired")

    winner = await db_session.get(User, booster_user.id)
    winner.is_banned = True
    await db_session.commit()
    for answer in ("accept", "decline"):
        assert await refused(answer, booster_user.discord_id) == (403, "Your account has been suspended")

    await db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED and order.booster_id == booster_user.id
    assert (await _slot(db_session, order, booster_user)).status == OrderBoosterStatus.INVITED
    assert told["bot"] == []


async def test_whoever_declined_in_discord_can_win_and_accept_the_next_round(
    told, bot_client, db_session, customer_user, booster_user, test_service,
):
    order = await _pending_order(db_session, bot_client, customer_user, booster_user, test_service)
    base = f"/bot/orders/{order.order_number}"
    who = {"discord_id": booster_user.discord_id}

    for step, body in (
        ("assignment/decline", who), ("start-roll", {}), ("roll", {**who, "role": "tank"}), ("end-roll", None), ("assignment/accept", who),
    ):
        resp = await bot_client.post(f"{base}/{step}", json=body)
        assert resp.status_code == 200, (step, resp.text)

    await db_session.refresh(order)
    assert order.status == OrderStatus.IN_PROGRESS and order.booster_id == booster_user.id
    assert [slot.status for slot in await _slots(db_session, order)] == [OrderBoosterStatus.ACTIVE]
    assert [action for _, action, _ in told["bot"]] == ["declined", "accepted"]


@pytest.mark.parametrize("change", ["accept-web", "accept-discord", "decline-web", "decline-discord", "task", "route"])
async def test_the_order_is_locked_before_the_slot(
    change, told, booster_client, bot_client, db_engine, db_session, customer_user, booster_user, test_service,
):
    """In the opposite order, an acceptance and the expiry could wait for each other for ever."""
    order = await _pending_order(db_session, bot_client, customer_user, booster_user, test_service)
    slot = await _slot(db_session, order, booster_user)
    if change in EXPIRERS:
        await _run_out(db_session, slot)
    locked = []

    def record(conn, cursor, statement, parameters, context, executemany):
        if "FOR UPDATE" in statement:
            locked.append(statement.split("FROM ")[1].split()[0])

    event.listen(db_engine.sync_engine, "before_cursor_execute", record)
    try:
        if change in EXPIRERS:
            await _expire(change, db_session, bot_client, slot)
        else:
            answer, side = change.split("-")
            resp = await _answer(side, answer, order, booster_client, bot_client, booster_user)
            assert resp.status_code == 200, resp.text
    finally:
        event.remove(db_engine.sync_engine, "before_cursor_execute", record)

    assert locked == ["orders", "order_boosters"]


# ------------------------------------------------------------------ running out of time


@pytest.mark.parametrize("by", EXPIRERS)
async def test_an_expired_winner_releases_the_order(
    by, told, bot_client, db_session, customer_user, booster_user, booster2_user, test_service,
):
    # The task finds this one first. It is not its to expire, and must not stop it.
    guest = await _team_invitation(db_session, customer_user, test_service, booster_user, booster2_user)
    order = await _pending_order(db_session, bot_client, customer_user, booster_user, test_service)
    slot = await _slot(db_session, order, booster_user)
    await _run_out(db_session, slot)
    told["listen"]()

    await _expire(by, db_session, bot_client, slot)

    await db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED
    assert order.booster_id is None and order.roll_winner_id is None
    assert (await _slot(db_session, order, booster_user)).status == OrderBoosterStatus.DECLINED
    assert told["bot"] == [(order.order_number, "expired", booster_user.discord_id)]
    if by == "task":
        assert told["staff"] == [_order_update(order, "confirmed")]
        assert told["personal"] == [("Assignment Expired", booster_user.discord_id)]
        assert await main.expire_assignments(db_session) == []
        assert len(told["bot"]) == 1
    await db_session.refresh(guest)
    assert guest.status == OrderBoosterStatus.INVITED


async def test_the_bot_still_expires_the_invitation_to_a_team(
    told, bot_client, db_session, customer_user, booster_user, booster2_user, test_service,
):
    guest = await _team_invitation(db_session, customer_user, test_service, booster_user, booster2_user)

    await _expire("route", db_session, bot_client, guest)

    await db_session.refresh(guest)
    order = await db_session.get(Order, guest.order_id)
    assert guest.status == OrderBoosterStatus.DECLINED and order.booster_id == booster_user.id
    assert told["bot"] == []


@pytest.mark.parametrize("by", EXPIRERS)
@pytest.mark.parametrize("change", ["started", "cancelled", "given to another"])
async def test_an_expiry_does_not_touch_an_order_that_moved_on(
    change, by, told, bot_client, db_session, customer_user, booster_user, booster2_user, test_service,
):
    """An invitation left open used to take the booster off an order in progress."""
    order = await _pending_order(db_session, bot_client, customer_user, booster_user, test_service)
    slot = await _slot(db_session, order, booster_user)
    if change == "given to another":
        order.booster_id = booster2_user.id
    else:
        order.status = OrderStatus.IN_PROGRESS if change == "started" else OrderStatus.CANCELLED
    await _run_out(db_session, slot)
    before = (order.status, order.booster_id, order.roll_winner_id)
    told["listen"]()

    await _expire(by, db_session, bot_client, slot)

    await db_session.refresh(order)
    assert (order.status, order.booster_id, order.roll_winner_id) == before
    # Closed all the same, or it would be found again on every pass.
    assert (await _slot(db_session, order, booster_user)).status == OrderBoosterStatus.DECLINED
    assert told["bot"] == [] and told["personal"] == []


@pytest.mark.parametrize("change", ["accepted", "declined and won again"])
async def test_an_answer_that_crosses_the_expiry_counts(
    change, told, monkeypatch, bot_client, db_session, customer_user, booster_user, test_service,
):
    """The pass lists the invitations first and locks them one by one: in between, somebody can answer."""
    order = await _pending_order(db_session, bot_client, customer_user, booster_user, test_service)
    slot = await _slot(db_session, order, booster_user)
    await _run_out(db_session, slot)
    listing = assembly_service.get_expired_invitations

    async def list_and_change(db):
        found = await listing(db)
        if change == "accepted":
            order.status, slot.status = OrderStatus.IN_PROGRESS, OrderBoosterStatus.ACTIVE
        else:
            slot.invitation_expires_at = _now() + timedelta(minutes=30)
        await db_session.commit()
        return found

    monkeypatch.setattr(assembly_service, "get_expired_invitations", list_and_change)

    assert await main.expire_assignments(db_session) == []

    await db_session.refresh(order)
    assert order.booster_id == booster_user.id
    status = OrderBoosterStatus.ACTIVE if change == "accepted" else OrderBoosterStatus.INVITED
    assert (await _slot(db_session, order, booster_user)).status == status
    assert told["bot"] == []


async def test_one_failing_expiry_does_not_stop_the_rest(
    told, monkeypatch, bot_client, db_session, customer_user, booster_user, test_service,
):
    numbers = []
    for _ in range(3):
        order = await _pending_order(db_session, bot_client, customer_user, booster_user, test_service)
        await _run_out(db_session, await _slot(db_session, order, booster_user))
        numbers.append(order.order_number)
    broken = numbers[1]
    real_expire = assignment_service.expire_assignment

    async def flaky(db, order, slot):
        if order.order_number == broken:
            raise RuntimeError("boom")
        return await real_expire(db, order, slot)

    monkeypatch.setattr(assignment_service, "expire_assignment", flaky)

    expired = await main.expire_assignments(db_session)

    assert sorted(expired) == sorted((n, booster_user.discord_id) for n in numbers if n != broken)
    assert sorted(told["bot"]) == sorted((n, "expired", booster_user.discord_id) for n in numbers if n != broken)


async def test_a_web_notice_that_fails_does_not_hide_the_expiry_from_the_bot(
    told, monkeypatch, bot_client, db_session, customer_user, booster_user, test_service,
):
    order = await _pending_order(db_session, bot_client, customer_user, booster_user, test_service)
    await _run_out(db_session, await _slot(db_session, order, booster_user))

    async def fail(*args, **kwargs):
        raise RuntimeError("socket")

    monkeypatch.setattr(manager, "send_personal", fail)

    assert await main.expire_assignments(db_session) == [(order.order_number, booster_user.discord_id)]
    assert told["bot"] == [(order.order_number, "expired", booster_user.discord_id)]


# ------------------------------------- an admin names the booster while the winner thinks


async def test_a_winner_replaced_from_discord_owes_no_answer(
    told, booster_client, bot_client, db_session, customer_user, booster_user, booster2_user, test_service,
):
    order = await _pending_order(db_session, bot_client, customer_user, booster_user, test_service)
    told["listen"]()

    # What /admin assign sends.
    resp = await bot_client.patch(
        f"/bot/orders/{order.order_number}",
        json={"status": "in_progress", "booster_discord_id": booster2_user.discord_id},
    )

    assert resp.status_code == 200, resp.text
    # Nobody had named a booster to the customer while the winner was thinking.
    assert told["personal"].count(("Booster Assigned", str(customer_user.id))) == 1
    # The winner did not decline: they were replaced, as when the web reassigns the order.
    slots = {slot.booster_id: slot.status for slot in await _slots(db_session, order)}
    assert slots == {
        booster_user.id: OrderBoosterStatus.REASSIGNED, booster2_user.id: OrderBoosterStatus.ACTIVE,
    }
    assert (await booster_client.get("/orders/assigned")).json() == []

    await _run_out(db_session, await _slot(db_session, order, booster_user))
    assert await main.expire_assignments(db_session) == []
    for side in SIDES:
        for answer in ("accept", "decline"):
            late = await _answer(side, answer, order, booster_client, bot_client, booster_user)
            assert (late.status_code, late.json()["detail"]) == (403, "You are not the assigned booster")
    await db_session.refresh(order)
    assert order.status == OrderStatus.IN_PROGRESS and order.booster_id == booster2_user.id
    assert {slot.booster_id: slot.status for slot in await _slots(db_session, order)} == slots
    assert told["bot"] == []


async def test_naming_the_winner_who_had_to_answer_counts_as_their_yes(
    told, booster_client, bot_client, db_session, customer_user, booster_user, test_service,
):
    order = await _pending_order(db_session, bot_client, customer_user, booster_user, test_service)
    told["listen"]()

    # Twice: the admin can repeat the command, and the customer hears it once.
    for _ in range(2):
        resp = await bot_client.patch(
            f"/bot/orders/{order.order_number}",
            json={"status": "in_progress", "booster_discord_id": booster_user.discord_id},
        )

        assert resp.status_code == 200, resp.text
    assert told["personal"].count(("Booster Assigned", str(customer_user.id))) == 1
    slot, = await _slots(db_session, order)
    assert slot.status == OrderBoosterStatus.ACTIVE
    assert slot.accepted_at is not None and slot.invitation_expires_at is None
    # The DM they got when they won still has its buttons.
    for answer in ("accept", "decline"):
        late = await _answer("discord", answer, order, booster_client, bot_client, booster_user)
        assert (late.status_code, late.json()["detail"]) == (400, "No pending assignment found")
    await db_session.refresh(order)
    assert order.status == OrderStatus.IN_PROGRESS and order.booster_id == booster_user.id
    assert (await _slot(db_session, order, booster_user)).status == OrderBoosterStatus.ACTIVE
    assert await main.expire_assignments(db_session) == [] and told["bot"] == []


@pytest.mark.parametrize("by", ["override", "patch"])
async def test_an_admin_who_starts_the_order_by_status_answers_for_its_winner(
    by, told, admin_client, bot_client, db_session, customer_user, booster_user, test_service,
):
    """The invitation left open would expire with the order in progress: a booster nobody could pay."""
    order = await _pending_order(db_session, bot_client, customer_user, booster_user, test_service)

    async def move_to(status):
        if by == "override":
            return await admin_client.post(
                f"/admin/orders/{order.id}/override-status", json={"status": status, "reason": "by hand"},
            )
        return await admin_client.patch(f"/orders/{order.id}", json={"status": status})

    resp = await move_to("in_progress")

    assert resp.status_code == 200, resp.text
    slot, = await _slots(db_session, order)
    assert (slot.booster_id, slot.status) == (booster_user.id, OrderBoosterStatus.ACTIVE)
    assert slot.accepted_at is not None and slot.invitation_expires_at is None
    assert await main.expire_assignments(db_session) == []

    resp = await move_to("completed")
    assert resp.status_code == 200, resp.text
    slot, = await _slots(db_session, order)
    assert slot.status == OrderBoosterStatus.COMPLETED
    assert slot.payout_amount == calculate_payout_per_booster(
        order.total_gold, 1, get_settings().booster_earnings_rate_bp
    )


@pytest.mark.parametrize("in_time", [True, False])
async def test_a_winner_starts_the_order_only_by_accepting(
    in_time, booster_client, bot_client, db_session, customer_user, booster_user, test_service, told,
):
    """Editing the status would skip the deadline, the locked payout and the notice that opens the ticket."""
    order = await _pending_order(db_session, bot_client, customer_user, booster_user, test_service)
    slot = await _slot(db_session, order, booster_user)
    if not in_time:
        # Expired, and the pass that releases the order has not run yet.
        await _run_out(db_session, slot)

    resp = await booster_client.patch(f"/orders/{order.id}", json={"status": "in_progress"})

    assert (resp.status_code, resp.json()["detail"]) == (409, "Accept the assignment to start this order")
    await db_session.refresh(order)
    await db_session.refresh(slot)
    assert order.status == OrderStatus.CONFIRMED
    assert slot.status == OrderBoosterStatus.INVITED


async def test_the_expiry_task_runs_the_pass(monkeypatch):
    passes = []

    async def run(db):
        passes.append(db)
        raise main.asyncio.CancelledError

    async def no_wait(seconds):
        assert seconds <= 60

    monkeypatch.setattr(main, "expire_assignments", run)
    monkeypatch.setattr(main.asyncio, "sleep", no_wait)

    with pytest.raises(main.asyncio.CancelledError):
        await main.expired_assignment_task()

    assert len(passes) == 1
