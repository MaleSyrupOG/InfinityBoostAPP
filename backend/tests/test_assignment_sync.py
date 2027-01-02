"""The winner of a solo roll accepts, declines or runs out of time by one rule, on the web and in Discord."""

from __future__ import annotations

import re
from datetime import timedelta

import pytest
from sqlalchemy import event, update

from app import main
from app.config import get_settings
from app.models.order import (
    AssemblyStatus, BoosterRole, BoostStep, Order, OrderBooster, OrderBoosterStatus, OrderStatus,
)
from app.models.user import User
from app.services import assignment_service
from app.services.assembly_service import assembly_service, estimate_payout_per_booster
from app.services.auth import YOU_HAVE_NO_PROFILE
from app.websocket import manager
from tests.test_disputes import VALID_PNG
from tests.test_roll_close import _pending_order, _slot
from tests.test_roll_expiry import _now, _rolling_order, _slots

pytestmark = pytest.mark.asyncio(loop_scope="session")

SIDES = ("web", "discord")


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

    for module in ("orders._helpers", "orders.booster"):
        monkeypatch.setattr(f"app.routers.{module}.notify_bot_assignment", notify_bot_assignment)

    def listen():
        """From here on: how the order got to have a winner is not what is being checked."""
        monkeypatch.setattr(manager, "broadcast", broadcast)
        monkeypatch.setattr(manager, "send_personal", send_personal)

    sent["listen"] = listen
    return sent


def _order_update(order: Order, status: str, lists: list[str]) -> dict:
    """What everybody hears. Who is in the order hears it too, in a copy of their own: test_what_a_change_says.py."""
    return {
        "type": "order_update",
        "data": {"order_id": str(order.id), "order_number": order.order_number, "status": status, "lists": lists},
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
    assert slot.payout_amount == estimate_payout_per_booster(
        order.total_gold, 1, get_settings().booster_earnings_rate_bp
    )
    assert told["bot"] == [(order.order_number, "accepted", booster_user.discord_id)]
    assert told["staff"] == [_order_update(order, "in_progress", ["owed"])]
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
    assert told["staff"] == [_order_update(order, "confirmed", ["queue"])]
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


async def test_who_has_an_account_and_no_booster_role_reads_one_sentence(bot_client, customer_client, db_session, customer_user, booster_user, test_service):
    """In every command of the boosters, and on the web: what is missing, and who gives it. They had the role when they took the order."""
    order = await _pending_order(db_session, bot_client, booster_user, customer_user, test_service)
    path, who = f"/bot/orders/{order.order_number}", customer_user.discord_id
    picture = {"files": {"file": ("p.png", VALID_PNG, "image/png")}, "data": {"booster_discord_id": who, "message": "Half of it"}}

    refused = [
        await bot_client.get(f"/bot/boosters/{who}/orders"),
        await bot_client.post(f"{path}/progress", json={"booster_discord_id": who, "message": "Half of it"}),
        await bot_client.post(f"{path}/progress/picture", **picture),
        *[await bot_client.post(f"{path}/assignment/{answer}", json={"discord_id": who}) for answer in ("accept", "decline")],
        await customer_client.post(f"/orders/{order.id}/accept-assignment"),
    ]

    assert {(one.status_code, one.json()["detail"]) for one in refused} == {(403, "You are not a booster on the website. An admin gives you the role")}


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
        assert await refused(answer, "000000000000000000") == (404, YOU_HAVE_NO_PROFILE)
        assert await refused(answer, customer_user.discord_id) == (403, "You are not a booster on the website. An admin gives you the role")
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


@pytest.mark.parametrize("change", ["accept-web", "accept-discord", "decline-web", "decline-discord", "task"])
async def test_the_order_is_locked_before_the_slot(
    change, told, booster_client, bot_client, db_engine, db_session, customer_user, booster_user, test_service,
):
    """In the opposite order, an acceptance and the expiry could wait for each other for ever."""
    order = await _pending_order(db_session, bot_client, customer_user, booster_user, test_service)
    slot = await _slot(db_session, order, booster_user)
    if change == "task":
        await _run_out(db_session, slot)
    locked = []

    def record(conn, cursor, statement, parameters, context, executemany):
        if "FOR UPDATE" in statement:
            # The name of its tier comes with an order, and what is read inside of a statement is not locked by it
            locked.append(re.sub(r"\(SELECT .*?\) AS \w+", "", statement, flags=re.DOTALL).split("FROM ")[1].split()[0])

    event.listen(db_engine.sync_engine, "before_cursor_execute", record)
    try:
        if change == "task":
            await main.expire_assignments(db_session)
        else:
            answer, side = change.split("-")
            resp = await _answer(side, answer, order, booster_client, bot_client, booster_user)
            assert resp.status_code == 200, resp.text
    finally:
        event.remove(db_engine.sync_engine, "before_cursor_execute", record)

    assert locked == ["orders", "order_boosters"]


# ------------------------------------------------------------------ running out of time


async def test_an_expired_winner_releases_the_order(
    told, bot_client, db_session, customer_user, booster_user, booster2_user, test_service,
):
    # The task finds this one first: a team keeps its leader.
    guest = await _team_invitation(db_session, customer_user, test_service, booster_user, booster2_user)
    order = await _pending_order(db_session, bot_client, customer_user, booster_user, test_service)
    slot = await _slot(db_session, order, booster_user)
    await _run_out(db_session, slot)
    told["listen"]()

    await main.expire_assignments(db_session)

    await db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED
    assert order.booster_id is None and order.roll_winner_id is None
    assert (await _slot(db_session, order, booster_user)).status == OrderBoosterStatus.DECLINED
    assert told["bot"] == [(order.order_number, "expired", booster_user.discord_id)]
    assert [m for m in told["staff"] if m["type"] == "order_update"] == [_order_update(order, "confirmed", ["queue"])]
    assert told["personal"] == [("Assignment Expired", booster_user.discord_id)]
    assert await main.expire_assignments(db_session) == []
    assert len(told["bot"]) == 1
    await db_session.refresh(guest)
    assert guest.status == OrderBoosterStatus.DECLINED
    assert (await db_session.get(Order, guest.order_id, populate_existing=True)).booster_id == booster_user.id


@pytest.mark.parametrize("change", ["started", "cancelled", "given to another"])
async def test_an_expiry_does_not_touch_an_order_that_moved_on(
    change, told, bot_client, db_session, customer_user, booster_user, booster2_user, test_service,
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

    await main.expire_assignments(db_session)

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
    assert slot.payout_amount == estimate_payout_per_booster(
        order.total_gold, 1, get_settings().booster_earnings_rate_bp
    )


@pytest.mark.parametrize("in_time", [True, False])
@pytest.mark.parametrize("change", [
    {"status": "in_progress"}, {"status": "completed"}, {"status": "confirmed"}, {"status": "cancelled"},
    {"notes": "Another text"}, {"discord_channel_id": "900000000000000123"},
])
async def test_a_booster_changes_an_order_only_with_the_step_of_each_thing(
    change, in_time, booster_client, bot_client, db_session, customer_user, booster_user, test_service, told,
):
    """Editing it would skip the acceptance, the payment, the stages and what each of them checks and tells."""
    order = await _pending_order(db_session, bot_client, customer_user, booster_user, test_service)
    slot = await _slot(db_session, order, booster_user)
    if not in_time:
        # Expired, and the pass that releases the order has not run yet.
        await _run_out(db_session, slot)
    order.booster_id = booster_user.id
    await db_session.commit()
    before = (order.status, order.notes, order.discord_channel_id, order.version)

    resp = await booster_client.patch(f"/orders/{order.id}", json=change)

    assert resp.status_code == 403, resp.text
    await db_session.refresh(order)
    await db_session.refresh(slot)
    assert (order.status, order.notes, order.discord_channel_id, order.version) == before
    assert slot.status == OrderBoosterStatus.INVITED


async def test_an_admin_edits_an_order_only_with_the_permission(
    admin_client, bot_client, db_session, admin_user, customer_user, booster_user, test_service, told,
):
    order = await _pending_order(db_session, bot_client, customer_user, booster_user, test_service)
    for permissions, expected in ((["MANAGE_SERVICES"], 403), (["MANAGE_ORDERS"], 200)):
        await db_session.execute(update(User).where(User.id == admin_user.id).values(admin_permissions=permissions))
        resp = await admin_client.patch(f"/orders/{order.id}", json={"notes": "After 20:00"})
        assert resp.status_code == expected, resp.text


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
