"""Discord's /admin assign leaves what the web leaves: one booster on the order, and only they can be paid (audit S3)."""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app import main
from app.config import get_settings
from app.models.order import (
    BoosterRole, BoostStep, Order, OrderBooster, OrderBoosterStatus, OrderStatus, OrderTransitionHistory,
    PaymentStatus,
)
from app.models.transaction import Transaction, TransactionType
from app.models.user import User
from app.routers.bot import BotTrackingUpdate, update_bot_order_tracking
from app.services.assembly_service import calculate_payout_per_booster
from app.websocket import manager
from tests.test_assignment_checks import _member
from tests.test_roll_close import _pending_order, _slot
from tests.test_roll_expiry import _new_order, _now, _roll, _rolling_order, _saved, _slots

pytestmark = pytest.mark.asyncio(loop_scope="session")

ACTIVE, COMPLETED = OrderBoosterStatus.ACTIVE, OrderBoosterStatus.COMPLETED
DECLINED, REASSIGNED = OrderBoosterStatus.DECLINED, OrderBoosterStatus.REASSIGNED
FINISHERS = ("discord", "web", "override", "partial")


async def _name(bot_client, order: Order, booster, status: str | None = None):
    """What /admin assign sends: a confirmed order starts, and any other status goes back as it was read."""
    read = order.status.value
    return await bot_client.patch(f"/bot/orders/{order.order_number}", json={
        "booster_discord_id": booster.discord_id,
        "status": status or ("in_progress" if read == "confirmed" else read),
    })


async def _finish(by: str, order: Order, admin_client, bot_client) -> dict:
    """Every route that completes an order."""
    if by == "discord":
        resp = await bot_client.patch(f"/bot/orders/{order.order_number}", json={"status": "completed"})
    elif by == "web":
        resp = await admin_client.post(f"/orders/{order.id}/complete")
    elif by == "override":
        resp = await admin_client.post(
            f"/admin/orders/{order.id}/override-status", json={"status": "completed", "reason": "by hand"},
        )
    else:
        resp = await admin_client.post(
            f"/admin/orders/{order.id}/review-partial-completion",
            json={"decision": "complete", "reason": "it is enough"},
        )
    assert resp.status_code == 200, (by, resp.text)
    return resp.json()


async def _order(db_session, customer, service, status: OrderStatus, booster=None) -> Order:
    """An order in that status. With a booster, as Discord left it before: without a slot."""
    order = await _rolling_order(db_session, customer.id, service.id, ends_in_seconds=None)
    order.status = status
    if booster:
        order.booster_id = booster.id
    if status in (OrderStatus.IN_PROGRESS, OrderStatus.COMPLETED):
        order.started_at = _now() - timedelta(hours=2)
    if status == OrderStatus.COMPLETED:
        order.completed_at = _now()
    await db_session.commit()
    return order


async def _add_slot(db_session, order: Order, booster, status: OrderBoosterStatus) -> OrderBooster:
    slot = OrderBooster(order_id=order.id, booster_id=booster.id, role=BoosterRole.LEAD, status=status)
    db_session.add(slot)
    await db_session.commit()
    return slot


async def _pay_by_hand(bot_client, order: Order, admin, gold: int = 65000):
    """What /admin payout sends."""
    return await bot_client.post("/bot/transactions", json={
        "order_number": order.order_number, "gold_amount": gold, "type": "payout",
        "character_received": "Alt", "realm_received": "Silvermoon", "confirmed_by_discord_id": admin.discord_id,
    })


async def _exported(bot_client, order: Order) -> list[str]:
    """Who /payout-export shares the gold between, and /order-export and /roster-export invite."""
    resp = await bot_client.get(f"/bot/orders/{order.order_number}/boosters")
    assert resp.status_code == 200, resp.text
    return [booster["discord_id"] for booster in resp.json()["boosters"]]


async def _who(db_session, order: Order) -> dict:
    """Who has a slot on the order, and in which status."""
    return {slot.booster_id: slot.status for slot in await _slots(db_session, order)}


async def _picture(db_session, order: Order) -> tuple:
    """Everything that naming somebody can change on the order."""
    await db_session.refresh(order)
    moves = await db_session.scalar(
        select(func.count()).select_from(OrderTransitionHistory).where(OrderTransitionHistory.order_id == order.id)
    )
    slots = sorted(
        (str(s.id), s.booster_id, s.status, s.invited_at, s.accepted_at, s.completed_at, s.payout_amount, s.payment_status)
        for s in await _slots(db_session, order)
    )
    return (
        order.status, order.booster_id, order.version, order.current_step, order.step_updated_at,
        order.started_at, order.completed_at, moves, slots,
    )


async def _total_completed(db_session, user) -> int:
    return await db_session.scalar(select(User.total_completed).where(User.id == user.id))


async def _assert_only_payable(db_session, order: Order, booster, admin_client, client_of_booster) -> None:
    """The finished order is paid once, to this booster, wherever somebody looks."""
    amount = calculate_payout_per_booster(order.total_gold, 1, get_settings().booster_earnings_rate_bp)
    done = [slot for slot in await _slots(db_session, order) if slot.status == COMPLETED]
    assert [(s.booster_id, s.role, s.payout_amount, s.payment_status) for s in done] == [
        (booster.id, BoosterRole.LEAD, amount, PaymentStatus.UNPAID)
    ]

    queue = (await admin_client.get("/booster-payments/queue")).json()["queue"]
    assert [
        (item["booster_id"], unpaid["payout_amount"])
        for item in queue for unpaid in item["unpaid_orders"] if unpaid["order_number"] == order.order_number
    ] == [(str(booster.id), amount)]
    listed = (await admin_client.get("/admin/booster-earnings")).json()["orders"]
    assert [
        (o["booster_id"], o["booster_earnings"], o["unpaid"], o["order_booster_id"])
        for o in listed if o["order_number"] == order.order_number
    ] == [(str(booster.id), amount, amount, str(done[0].id))]

    earnings = (await client_of_booster.get("/orders/my-earnings")).json()
    assert [
        (e["gold_amount"], e["status"]) for e in earnings["recent_entries"] if e["order_number"] == order.order_number
    ] == [(amount, "pending")]
    performance = (await client_of_booster.get("/orders/my-performance")).json()
    assert [c["order_number"] for c in performance["recent_completions"]].count(order.order_number) == 1
    assert performance["total_completions"] == await _total_completed(db_session, booster) == 1


# --------------------------------------------------------------- naming a booster


async def _confirmed(db_session, bot_client, customer, chosen, other, service) -> Order:
    return await _order(db_session, customer, service, OrderStatus.CONFIRMED)


async def _rolling(db_session, bot_client, customer, chosen, other, service) -> Order:
    order = await _rolling_order(db_session, customer.id, service.id, ends_in_seconds=60)
    await _roll(db_session, order, other, 90)
    await _roll(db_session, order, chosen, 20)
    return order


async def _won_by_them(db_session, bot_client, customer, chosen, other, service) -> Order:
    return await _pending_order(db_session, bot_client, customer, chosen, service)


async def _won_by_another(db_session, bot_client, customer, chosen, other, service) -> Order:
    return await _pending_order(db_session, bot_client, customer, other, service)


async def _declined_by_them(db_session, bot_client, customer, chosen, other, service) -> Order:
    return await _declined_by(db_session, bot_client, customer, chosen, service)


async def _declined_by_another(db_session, bot_client, customer, chosen, other, service) -> Order:
    return await _declined_by(db_session, bot_client, customer, other, service)


async def _declined_by(db_session, bot_client, customer, who, service) -> Order:
    order = await _pending_order(db_session, bot_client, customer, who, service)
    resp = await bot_client.post(
        f"/bot/orders/{order.order_number}/assignment/decline", json={"discord_id": who.discord_id},
    )
    assert resp.status_code == 200, resp.text
    await db_session.refresh(order)
    return order


async def _in_progress_with_another(db_session, bot_client, customer, chosen, other, service) -> Order:
    order = await _confirmed(db_session, bot_client, customer, chosen, other, service)
    assert (await _name(bot_client, order, other)).status_code == 200
    await db_session.refresh(order)
    return order


# How the order is when the admin names a booster, and what is left of anybody else's slot.
BEFORE = [
    (_confirmed, None),
    (_rolling, None),
    (_won_by_them, None),
    (_won_by_another, REASSIGNED),
    (_declined_by_them, None),
    (_declined_by_another, DECLINED),
    (_in_progress_with_another, REASSIGNED),
]


@pytest.mark.parametrize("before, others", BEFORE, ids=[before.__name__.strip("_") for before, _ in BEFORE])
async def test_the_named_booster_does_the_order_and_is_paid_once(
    before, others, admin_client, booster_client, booster2_client, bot_client, db_session,
    customer_user, booster_user, booster2_user, admin_user, test_service,
):
    order = await before(db_session, bot_client, customer_user, booster_user, booster2_user, test_service)

    resp = await _name(bot_client, order, booster_user)

    assert resp.status_code == 200, resp.text
    await db_session.refresh(order)
    assert order.status == OrderStatus.IN_PROGRESS and order.started_at is not None
    assert order.booster_id == booster_user.id
    assert order.current_step == BoostStep.WAITING and order.step_updated_at is not None
    slot = await _slot(db_session, order, booster_user)
    assert (slot.role, slot.status) == (BoosterRole.LEAD, ACTIVE)
    assert slot.accepted_at is not None and slot.invitation_expires_at is None
    left = {booster2_user.id: others} if others else {}
    assert await _who(db_session, order) == {booster_user.id: ACTIVE, **left}
    assert await _exported(bot_client, order) == [booster_user.discord_id]
    # Booster Pays is where they get paid, so nobody pays them by hand too.
    assert (await _pay_by_hand(bot_client, order, admin_user)).status_code == 409

    await _finish("discord", order, admin_client, bot_client)

    assert await _who(db_session, order) == {booster_user.id: COMPLETED, **left}
    assert await _exported(bot_client, order) == [booster_user.discord_id]
    await _assert_only_payable(db_session, order, booster_user, admin_client, booster_client)
    assert (await _pay_by_hand(bot_client, order, admin_user)).status_code == 409
    assert (await booster2_client.get("/orders/my-earnings")).json()["lifetime_earnings"] == 0
    assert await _total_completed(db_session, booster2_user) == 0


@pytest.mark.parametrize("was", ["pending", "confirmed", "rolling"])
async def test_discord_leaves_the_same_as_the_web(
    was, admin_client, bot_client, db_session, customer_user, booster_user, test_service,
):
    left = []
    for side in ("web", "discord"):
        order = await _order(db_session, customer_user, test_service, OrderStatus(was))
        version = order.version
        if side == "web":
            resp = await admin_client.post(
                f"/admin/orders/{order.id}/assign", params={"booster_id": str(booster_user.id)},
            )
        else:
            resp = await _name(bot_client, order, booster_user)
        assert resp.status_code == 200, resp.text
        await db_session.refresh(order)
        slot, = await _slots(db_session, order)
        moves = (await db_session.execute(
            select(OrderTransitionHistory.from_value, OrderTransitionHistory.to_value)
            .where(OrderTransitionHistory.order_id == order.id)
            .order_by(OrderTransitionHistory.to_value)
        )).all()
        left.append((
            order.status, order.booster_id, order.current_step, order.started_at is None, order.version > version,
            slot.role, slot.status, slot.payout_amount, slot.payment_status, slot.invited_at == slot.accepted_at,
            slot.invitation_expires_at, slot.completed_at, [tuple(move) for move in moves],
        ))

    assert left[0] == left[1]


async def test_a_booster_named_before_the_payment_starts_with_the_order_check(
    admin_client, booster_client, bot_client, db_session, customer_user, booster_user, test_service,
):
    order = await _order(db_session, customer_user, test_service, OrderStatus.PENDING)
    assert (await _name(bot_client, order, booster_user)).status_code == 200
    await db_session.refresh(order)
    assert order.status == OrderStatus.PENDING and order.current_step is None
    assert await _who(db_session, order) == {booster_user.id: ACTIVE}

    # The payment arrives, and the bot starts the order without naming anybody.
    for status in ("confirmed", "in_progress"):
        resp = await bot_client.patch(f"/bot/orders/{order.order_number}", json={"status": status})
        assert resp.status_code == 200, resp.text

    await db_session.refresh(order)
    assert order.current_step == BoostStep.WAITING
    await _finish("discord", order, admin_client, bot_client)
    await _assert_only_payable(db_session, order, booster_user, admin_client, booster_client)


async def test_a_member_nobody_knew_gets_the_order_and_the_slot(
    bot_client, db_session, customer_user, booster2_user, test_service,
):
    order = await _in_progress_with_another(db_session, bot_client, customer_user, None, booster2_user, test_service)

    resp = await bot_client.patch(f"/bot/orders/{order.order_number}", json={
        "status": "in_progress", "booster_discord_id": "555000111222333444", "booster_discord_username": "Newcomer",
    })

    assert resp.status_code == 200, resp.text
    newcomer = await db_session.scalar(select(User).where(User.discord_id == "555000111222333444"))
    assert await _who(db_session, order) == {newcomer.id: ACTIVE, booster2_user.id: REASSIGNED}


# ------------------------------------------------- replacing, or naming the same one


async def test_the_new_booster_of_an_order_in_progress_starts_over(
    bot_client, db_session, customer_user, booster_user, booster2_user, test_service,
):
    """On the web the order goes back to confirmed, and they start it. Discord starts it at once."""
    order = await _in_progress_with_another(
        db_session, bot_client, customer_user, booster_user, booster2_user, test_service,
    )
    for step in ("preparing", "in_progress"):
        resp = await bot_client.patch(f"/bot/orders/{order.order_number}/tracking", json={
            "step": step, "discord_id": booster2_user.discord_id,
        })
        assert resp.status_code == 200, resp.text
    await db_session.refresh(order)
    long_ago = order.started_at = _now() - timedelta(hours=5)
    version = order.version
    await db_session.commit()

    assert (await _name(bot_client, order, booster_user)).status_code == 200

    await db_session.refresh(order)
    assert order.status == OrderStatus.IN_PROGRESS and order.booster_id == booster_user.id
    assert order.current_step == BoostStep.WAITING and order.version > version
    # Or they would be late from the first minute.
    assert order.started_at > long_ago + timedelta(hours=4)


async def test_a_step_of_the_replaced_booster_does_not_move_the_new_one(
    session_factory, customer_user, booster_user, booster2_user, test_service,
):
    """Their /booster track arrives while the order is changing hands: it has to wait, and read it again."""
    order = _new_order(customer_user.id, test_service.id, ends_in_seconds=None)
    order.status, order.booster_id = OrderStatus.IN_PROGRESS, booster_user.id
    order.current_step, order.started_at = BoostStep.PREPARING, _now()
    order_id, number = order.id, order.order_number
    async with _saved(session_factory, order), session_factory() as naming, session_factory() as tracking:
        held = await naming.scalar(select(Order).where(Order.id == order_id).with_for_update())
        held.booster_id, held.current_step = booster2_user.id, BoostStep.WAITING
        naming.add(OrderBooster(
            order_id=order_id, booster_id=booster_user.id, role=BoosterRole.LEAD, status=REASSIGNED,
        ))
        await naming.flush()

        moved = BotTrackingUpdate(step="in_progress", discord_id=booster_user.discord_id)
        step = asyncio.create_task(update_bot_order_tracking(number, moved, tracking, True))
        done, _ = await asyncio.wait({step}, timeout=1)
        assert not done
        await naming.commit()

        with pytest.raises(HTTPException) as refused:
            await asyncio.wait_for(step, timeout=10)
        assert refused.value.detail.startswith("This order has been reassigned to another booster")
        assert await naming.scalar(select(Order.current_step).where(Order.id == order_id)) == BoostStep.WAITING


async def test_whoever_was_replaced_can_have_the_order_again(
    admin_client, booster_client, bot_client, db_session, customer_user, booster_user, booster2_user, test_service,
):
    order = await _in_progress_with_another(
        db_session, bot_client, customer_user, booster2_user, booster_user, test_service,
    )
    for booster in (booster2_user, booster_user):
        assert (await _name(bot_client, order, booster)).status_code == 200

    assert await _who(db_session, order) == {booster_user.id: ACTIVE, booster2_user.id: REASSIGNED}
    await _finish("discord", order, admin_client, bot_client)
    await _assert_only_payable(db_session, order, booster_user, admin_client, booster_client)


async def test_a_booster_named_while_an_older_one_was_on_an_open_roll_replaces_them(
    bot_client, db_session, customer_user, booster_user, booster2_user, test_service,
):
    """Orders assigned by hand before that ended the round are still ROLLING, with a booster."""
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=60)
    order.booster_id = booster2_user.id
    await _add_slot(db_session, order, booster2_user, ACTIVE)

    assert (await _name(bot_client, order, booster_user)).status_code == 200

    assert await _who(db_session, order) == {booster_user.id: ACTIVE, booster2_user.id: REASSIGNED}


@pytest.mark.parametrize("was", ["in_progress", "completed", "completed without a slot"])
async def test_naming_the_booster_who_has_the_order_changes_nothing(
    was, admin_client, bot_client, db_session, customer_user, booster_user, admin_user, test_service,
):
    if was == "completed without a slot":
        # Finished before this change: it is still paid by hand.
        order = await _order(db_session, customer_user, test_service, OrderStatus.COMPLETED, booster_user)
    else:
        order = await _order(db_session, customer_user, test_service, OrderStatus.CONFIRMED)
        assert (await _name(bot_client, order, booster_user)).status_code == 200
        resp = await bot_client.patch(f"/bot/orders/{order.order_number}/tracking", json={
            "step": "preparing", "discord_id": booster_user.discord_id,
        })
        assert resp.status_code == 200, resp.text
        if was == "completed":
            await _finish("discord", order, admin_client, bot_client)
    before = await _picture(db_session, order)

    assert (await _name(bot_client, order, booster_user)).status_code == 200

    assert await _picture(db_session, order) == before
    by_hand = await _pay_by_hand(bot_client, order, admin_user)
    assert by_hand.status_code == (200 if was == "completed without a slot" else 409)


@pytest.mark.parametrize("payout", ["unpaid", "reserved", "paid"])
async def test_a_finished_order_keeps_its_booster(
    payout, admin_client, booster2_client, bot_client, db_session,
    customer_user, booster_user, booster2_user, test_service,
):
    """The web's reassign refuses it too. Booster Pays only reserves and pays finished orders."""
    order = await _in_progress_with_another(
        db_session, bot_client, customer_user, booster_user, booster2_user, test_service,
    )
    await _finish("discord", order, admin_client, bot_client)
    if payout != "unpaid":
        payment = (await admin_client.post("/booster-payments/initiate", json={
            "booster_id": str(booster2_user.id), "order_ids": [str(order.id)], "amount": 65000,
        })).json()
        if payout == "paid":
            assert (await admin_client.post(f"/booster-payments/{payment['id']}/mark-sent")).status_code == 200
            receipt = await booster2_client.post(
                "/booster-payments/confirm", json={"payment_code": payment["payment_code"]},
            )
            assert receipt.status_code == 200, receipt.text
    before = await _picture(db_session, order)

    from_discord = await _name(bot_client, order, booster_user)
    from_the_web = await admin_client.post(
        f"/admin/orders/{order.id}/reassign", json={"new_booster_id": str(booster_user.id), "reason": "swap them"},
    )

    assert (from_discord.status_code, from_discord.json()["detail"]) == (
        400, "Cannot change the booster of a completed order.",
    )
    assert from_the_web.status_code == 400
    assert await _picture(db_session, order) == before


@pytest.mark.parametrize("status", [OrderStatus.COMPLETED, OrderStatus.CANCELLED])
async def test_an_order_that_ended_without_a_booster_gets_none(
    status, bot_client, db_session, customer_user, booster_user, test_service,
):
    """Their slot would never be completed, and it would block the payment by hand."""
    order = await _order(db_session, customer_user, test_service, status)
    before = await _picture(db_session, order)

    resp = await _name(bot_client, order, booster_user)

    assert (resp.status_code, resp.json()["detail"]) == (
        400, f"Cannot change the booster of a {status.value} order.",
    )
    assert await _picture(db_session, order) == before


@pytest.mark.parametrize("side", ["discord", "web"])
async def test_an_order_paid_by_hand_keeps_its_booster(
    side, admin_client, bot_client, db_session, customer_user, booster_user, booster2_user, admin_user, test_service,
):
    """The payout went to the booster of that moment. A new one would be paid for the same order."""
    order = await _order(db_session, customer_user, test_service, OrderStatus.IN_PROGRESS, booster2_user)
    assert (await _pay_by_hand(bot_client, order, admin_user)).status_code == 200
    before = await _picture(db_session, order)

    if side == "discord":
        resp = await _name(bot_client, order, booster_user)
    else:
        resp = await admin_client.post(
            f"/admin/orders/{order.id}/reassign", json={"new_booster_id": str(booster_user.id), "reason": "swap them"},
        )

    assert (resp.status_code, resp.json()["detail"]) == (
        409, "This order already has a payout recorded. Its booster cannot change.",
    )
    assert await _picture(db_session, order) == before


@pytest.mark.parametrize("by", ["assign", "patch"])
@pytest.mark.parametrize("was", [OrderStatus.CONFIRMED, OrderStatus.ROLLING])
async def test_the_web_names_nobody_on_an_order_paid_by_hand(
    was, by, admin_client, bot_client, db_session, customer_user, booster_user, admin_user, test_service,
):
    """The payout can be recorded before the order has a booster. They would be paid on top of it."""
    order = await _order(db_session, customer_user, test_service, was)
    assert (await _pay_by_hand(bot_client, order, admin_user)).status_code == 200
    before = await _picture(db_session, order)

    if by == "assign":
        resp = await admin_client.post(f"/admin/orders/{order.id}/assign", params={"booster_id": str(booster_user.id)})
    else:
        resp = await admin_client.patch(f"/orders/{order.id}", json={"booster_id": str(booster_user.id)})

    assert (resp.status_code, resp.json()["detail"]) == (
        409, "This order already has a payout recorded. Its booster cannot change.",
    )
    assert await _picture(db_session, order) == before


async def test_the_web_does_not_hand_an_order_to_a_suspended_booster(
    admin_client, bot_client, db_session, customer_user, booster_user, booster2_user, test_service,
):
    order = await _in_progress_with_another(
        db_session, bot_client, customer_user, booster_user, booster2_user, test_service,
    )
    suspended = await _member(db_session, "booster", is_banned=True)
    before = await _picture(db_session, order)

    resp = await admin_client.post(
        f"/admin/orders/{order.id}/reassign", json={"new_booster_id": str(suspended.id), "reason": "swap them"},
    )

    assert (resp.status_code, resp.json()["detail"]) == (400, "Cannot assign a booster whose account is suspended")
    assert await _picture(db_session, order) == before


# --------------------------------------- orders that Discord assigned before this change


@pytest.mark.parametrize("by", FINISHERS)
@pytest.mark.parametrize("rows", ["none", "they declined", "another declined"])
async def test_an_order_without_a_slot_is_payable_when_it_ends(
    rows, by, admin_client, booster_client, bot_client, db_session,
    customer_user, booster_user, booster2_user, admin_user, test_service,
):
    order = await _order(db_session, customer_user, test_service, OrderStatus.IN_PROGRESS, booster_user)
    if rows != "none":
        await _add_slot(db_session, order, booster_user if rows == "they declined" else booster2_user, DECLINED)

    answer = await _finish(by, order, admin_client, bot_client)

    await _assert_only_payable(db_session, order, booster_user, admin_client, booster_client)
    assert (await _pay_by_hand(bot_client, order, admin_user)).status_code == 409
    if by == "partial":
        # The only one of these routes that answers with the slots.
        assert [
            slot["booster_id"] for slot in answer["order_boosters"] if slot["status"] == "completed"
        ] == [str(booster_user.id)]


@pytest.mark.parametrize("named", [True, False])
async def test_the_exports_leave_out_whoever_declined(
    named, bot_client, db_session, customer_user, booster_user, booster2_user, test_service,
):
    """Also on an order that Discord assigned before this change: its booster has no slot."""
    order = await _order(
        db_session, customer_user, test_service, OrderStatus.CONFIRMED, booster_user if named else None,
    )
    await _add_slot(db_session, order, booster2_user, DECLINED)

    assert await _exported(bot_client, order) == ([booster_user.discord_id] if named else [])


@pytest.mark.parametrize("by", ["override", "patch"])
async def test_an_order_without_a_slot_gets_it_when_the_web_starts_it(
    by, admin_client, db_session, customer_user, booster_user, test_service,
):
    order = await _order(db_session, customer_user, test_service, OrderStatus.CONFIRMED, booster_user)

    if by == "override":
        resp = await admin_client.post(
            f"/admin/orders/{order.id}/override-status", json={"status": "in_progress", "reason": "by hand"},
        )
    else:
        resp = await admin_client.patch(f"/orders/{order.id}", json={"status": "in_progress"})

    assert resp.status_code == 200, resp.text
    assert await _who(db_session, order) == {booster_user.id: ACTIVE}


@pytest.mark.parametrize("gold", [65000, 20000])
@pytest.mark.parametrize("again", [False, True])
async def test_an_order_paid_by_hand_is_not_paid_again(
    again, gold, admin_client, booster_client, bot_client, db_session,
    customer_user, booster_user, admin_user, test_service,
):
    order = await _order(db_session, customer_user, test_service, OrderStatus.IN_PROGRESS, booster_user)
    order.gold_paid = order.total_gold
    await db_session.commit()
    assert (await _pay_by_hand(bot_client, order, admin_user, gold)).status_code == 200
    if again:
        # The admin repeats /admin assign, to have a ticket.
        assert (await _name(bot_client, order, booster_user)).status_code == 200

    await _finish("discord", order, admin_client, bot_client)

    assert await _slots(db_session, order) == []
    queue = (await admin_client.get("/booster-payments/queue")).json()["queue"]
    assert [u for item in queue for u in item["unpaid_orders"] if u["order_number"] == order.order_number] == []
    # What is left of a payout made in parts is still paid by hand, as before.
    entry, = [
        o for o in (await admin_client.get("/admin/booster-earnings")).json()["orders"]
        if o["order_number"] == order.order_number
    ]
    assert (entry["paid_out"], entry["unpaid"]) == (gold, 65000 - gold)
    assert await db_session.scalar(
        select(func.count()).select_from(Transaction)
        .where(Transaction.order_id == order.id, Transaction.type == TransactionType.PAYOUT)
    ) == 1
    assert await _total_completed(db_session, booster_user) == 1


@pytest.mark.parametrize("repaired", ["when it ends", "by naming them again"])
async def test_the_one_who_did_the_order_is_paid_and_not_whoever_they_replaced(
    repaired, admin_client, booster_client, booster2_client, bot_client, db_session,
    customer_user, booster_user, booster2_user, test_service,
):
    """Discord used to leave the slot of the booster it replaced, and that one was paid."""
    order = await _order(db_session, customer_user, test_service, OrderStatus.IN_PROGRESS, booster_user)
    await _add_slot(db_session, order, booster2_user, ACTIVE)
    if repaired == "by naming them again":
        assert (await _name(bot_client, order, booster_user)).status_code == 200
        assert await _who(db_session, order) == {booster_user.id: ACTIVE, booster2_user.id: REASSIGNED}

    await _finish("discord", order, admin_client, bot_client)

    assert await _who(db_session, order) == {booster_user.id: COMPLETED, booster2_user.id: REASSIGNED}
    await _assert_only_payable(db_session, order, booster_user, admin_client, booster_client)
    assert (await booster2_client.get("/orders/my-earnings")).json()["lifetime_earnings"] == 0
    assert await _total_completed(db_session, booster2_user) == 0


async def test_an_order_that_ends_without_a_booster_gets_no_slot(
    admin_client, bot_client, db_session, customer_user, test_service,
):
    order = await _order(db_session, customer_user, test_service, OrderStatus.IN_PROGRESS)

    await _finish("discord", order, admin_client, bot_client)

    assert await _slots(db_session, order) == []


# --------------------------------------------- a pending winner on an unpaid order


@pytest.mark.parametrize("end", ["task", "declined"])
async def test_a_winner_who_does_not_answer_leaves_an_order_that_went_back_to_pending(
    end, monkeypatch, admin_client, bot_client, db_session, customer_user, booster_user, test_service,
):
    """Confirmed again, the bot would take them for an assigned booster and start the order."""
    order = await _pending_order(db_session, bot_client, customer_user, booster_user, test_service)
    override = f"/admin/orders/{order.id}/override-status"
    resp = await admin_client.post(override, json={"status": "pending", "reason": "the payment bounced"})
    assert resp.status_code == 200, resp.text
    slot = await _slot(db_session, order, booster_user)
    told = []

    async def broadcast(message, *args, **kwargs):
        told.append(message)

    monkeypatch.setattr(manager, "broadcast", broadcast)

    if end == "declined":
        resp = await bot_client.post(
            f"/bot/orders/{order.order_number}/assignment/decline", json={"discord_id": booster_user.discord_id},
        )
        assert resp.status_code == 200, resp.text
    else:
        slot.invitation_expires_at = _now() - timedelta(minutes=1)
        await db_session.commit()
        expired = await main.expire_assignments(db_session)
        assert expired == [(order.order_number, booster_user.discord_id)]

    await db_session.refresh(order)
    assert order.status == OrderStatus.PENDING
    assert order.booster_id is None and order.roll_winner_id is None
    assert await _who(db_session, order) == {booster_user.id: DECLINED}
    # The web is not told that the order is in the queue: nobody has paid it.
    assert [m["data"]["status"] for m in told if m["type"] == "order_update"] == ["pending"]

    resp = await admin_client.post(override, json={"status": "confirmed", "reason": "paid now"})
    assert resp.status_code == 200, resp.text
    listed = (await bot_client.get("/bot/orders", params={"status": "confirmed", "limit": 200})).json()["orders"]
    seen, = [o for o in listed if o["order_number"] == order.order_number]
    assert seen["booster_id"] is None and seen["pending_acceptance"] is False
