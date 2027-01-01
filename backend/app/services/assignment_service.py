"""Who may have an order, and what the winner of a solo roll answers.

One set of rules for the web routes, the bot routes and the expiry task. The
caller locks the order row and commits: nothing here does either.
"""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditAction
from app.models.order import (
    ActorType, BoostStep, FORMER_BOOSTER_STATUSES, NOT_SENT, Order, OrderBooster, OrderBoosterStatus, OrderStatus,
    _utc_now_naive,
)
from app.models.user import User
from app.owner import is_owner
from app.permissions import MANAGE_ORDERS, has_permission, refuse_unless_can, who_does_not_do_it
from app.services.assembly_service import IN_TEAM, assembly_service, share_to_lock
from app.services.audit_service import log_audit_event
from app.services.auth import NOT_A_BOOSTER, has_role, refuse_unless_booster
from app.services.state_machine import execute_status_transition, execute_step_transition


# ----------------------------------------------------- an admin names the booster


def why_unfit(order: Order, booster: User | None) -> str | None:
    """Why somebody cannot be named as the booster of this order. None: they can."""
    if order.raid_run:
        return f"This order is a seat of {order.raid_run.name}: the boosters of the run do it, and nobody else"
    if not booster or not (has_role(booster, "booster") or has_role(booster, "admin")):
        return NOT_A_BOOSTER

    # Self-referral prevention: booster cannot be the advertiser who sourced the order
    if order.advertiser_id == booster.id:
        return "Cannot assign booster who is also the advertiser on this order (self-referral)"

    # Prevent customer from boosting their own order
    if order.customer_id == booster.id:
        return "Cannot assign the customer as booster on their own order"

    return "Cannot assign a booster whose account is suspended" if booster.is_banned else None


async def refuse_unfit_booster(db: AsyncSession, order: Order, booster: User | None, admin: User | None) -> None:
    """Call it before any change. None: they have no account. `admin` is who names them: nobody gives themselves the order of somebody else,
    and nobody does one whose gold they decided. Naming whoever has it already changes nothing."""
    if reason := why_unfit(order, booster):
        raise HTTPException(status_code=400, detail=reason)
    if order.booster_id == booster.id:
        return
    is_themselves = admin is not None and admin.id == booster.id
    if order.booster_id and is_themselves and not is_owner(admin.discord_id):
        raise HTTPException(403, "This order has a booster: another admin, or the owner, gives it to you.")
    if why := (await who_does_not_do_it(db, order, booster)).get(booster.id):
        raise HTTPException(400, f"{'You' if is_themselves else booster.discord_username} {why}")


def refuse_if_finished(order: Order) -> None:
    """Who did an order does not change once it ended: whoever is paid for it is the one who did it."""
    if order.status in (OrderStatus.COMPLETED, OrderStatus.CANCELLED):
        raise HTTPException(400, f"Cannot change the booster of a {order.status.value} order.")


async def log_assignment(db: AsyncSession, order: Order, booster: User, admin: User) -> None:
    """Audit log of a booster named by an admin, on the web or in Discord."""
    await log_audit_event(
        db,
        action=AuditAction.ORDER_ASSIGNED,
        resource_type="order",
        resource_id=str(order.id),
        resource_name=order.order_number,
        user_id=admin.id,
        user_name=admin.discord_username,
        details={
            "booster_id": str(booster.id),
            "booster_name": booster.discord_username,
        },
    )


async def is_in_order(db: AsyncSession, order: Order, user: User) -> bool:
    """Its booster, or anybody who is in its team: not who was only invited, nor who left it. Nobody is in a seat of a raid run: they are
    in the run."""
    return order.takes_a_booster and (order.booster_id == user.id or bool(await db.scalar(
        select(OrderBooster.id).where(
            OrderBooster.order_id == order.id, OrderBooster.booster_id == user.id,
            OrderBooster.status.in_((*IN_TEAM, OrderBoosterStatus.COMPLETED)),
        )
    )))


async def refuse_unless_follows(db: AsyncSession, order: Order, user: User) -> None:
    """Who reads how an order goes: whoever bought it, whoever does it, and the admins of the orders."""
    if not (order.customer_id == user.id or await is_in_order(db, order, user)):
        refuse_unless_can(user, MANAGE_ORDERS, "Access denied")


async def refuse_unless_doing(db: AsyncSession, order: Order, user: User) -> None:
    """Who moves the stages of an order, on the web and in Discord: its booster, who is the leader of a team, or an admin of the
    orders."""
    if not (order.booster_id == user.id or has_permission(user, MANAGE_ORDERS)):
        place = await db.scalar(
            select(OrderBooster.status).where(OrderBooster.order_id == order.id, OrderBooster.booster_id == user.id)
        )
        if place in FORMER_BOOSTER_STATUSES:
            raise HTTPException(
                status_code=409,
                detail="This order has been reassigned to another booster. Your update cannot be applied.",
            )
        refuse_unless_can(
            user, MANAGE_ORDERS, "Only the team leader or an admin can move the stages of this order" if place in IN_TEAM
            else "You are not assigned to this order",  # it was never theirs: in Discord they type the number
        )
    refuse_unless_booster(user)
    if order.raid_run:
        raise HTTPException(409, f"This order is a seat of {order.raid_run.name}: it starts and ends with the run")


# ------------------------------------------------ the winner of a solo roll answers


async def _pending_slot(
    db: AsyncSession, order: Order, user: User, statuses: list[OrderBoosterStatus]
) -> OrderBooster:
    """The slot this user can still answer for, locked. The order row is locked before it, always."""
    if order.status == OrderStatus.CANCELLED:
        raise HTTPException(status_code=400, detail="This order has been cancelled")
    if order.booster_id != user.id:
        raise HTTPException(status_code=403, detail="You are not the assigned booster")

    slot = await db.scalar(
        select(OrderBooster).where(
            OrderBooster.order_id == order.id,
            OrderBooster.booster_id == user.id,
            OrderBooster.status.in_(statuses),
        ).with_for_update()
    )
    if not slot:
        raise HTTPException(status_code=400, detail="No pending assignment found")
    return slot


async def accept_assignment(db: AsyncSession, order: Order, user: User) -> bool:
    """The booster accepts: their slot becomes active with its payout locked, and the order starts.

    True if they answered an invitation. Whoever an admin named is already active: they won nothing.
    """
    # An order that an admin took back from in progress keeps the ACTIVE slot of its booster, who starts it again without an
    # invitation. Only solo orders can start here without one.
    eligible = [OrderBoosterStatus.INVITED]
    if order.status == OrderStatus.CONFIRMED and order.required_boosters == 1:
        eligible.append(OrderBoosterStatus.ACTIVE)
    slot = await _pending_slot(db, order, user, eligible)

    was_invited = slot.status == OrderBoosterStatus.INVITED
    if was_invited and slot.invitation_expires_at and slot.invitation_expires_at < _utc_now_naive():
        raise HTTPException(status_code=400, detail="Assignment has expired")

    slot.status = OrderBoosterStatus.ACTIVE
    if was_invited:  # whoever an admin named only starts it: it is no answer (booster_stats.minutes_to_answer)
        slot.accepted_at = _utc_now_naive()
    slot.payout_amount = share_to_lock(order)

    await execute_status_transition(
        db=db, order=order, new_status=OrderStatus.IN_PROGRESS, actor_type=ActorType.BOOSTER, actor_id=user.id,
    )
    # Auto-set initial tracking step to WAITING
    await execute_step_transition(
        db=db, order=order, new_step=BoostStep.WAITING, actor_type=ActorType.SYSTEM, actor_id=None,
    )
    await db.flush()
    return was_invited


async def decline_assignment(db: AsyncSession, order: Order, user: User) -> None:
    """The winner declines: the order keeps its status and is free again. Confirmed, it goes back to the queue."""
    slot = await _pending_slot(db, order, user, [OrderBoosterStatus.INVITED])
    if order.status == OrderStatus.IN_PROGRESS:
        # It would go on without a booster, and the queue does not list it.
        raise HTTPException(status_code=400, detail="This order has already started")
    slot.status = OrderBoosterStatus.DECLINED
    order.booster_id = None
    order.roll_winner_id = None
    await db.flush()


async def expire_assignment(db: AsyncSession, order: Order, slot: OrderBooster) -> bool:
    """The time to answer ran out. True if the order is free again, as after a decline.

    It is only while it still waits for that booster. An admin may have sent it back to
    PENDING: confirmed again, it would start with somebody who never answered. If it was
    cancelled, started or given to somebody else meanwhile, or it is a team order, only
    the slot is freed.
    Raises ValueError if the slot is not INVITED any more.
    """
    await assembly_service.expire_invitation(db, slot)
    if order.required_boosters > 1:
        if slot.delivery is None:
            slot.delivery = NOT_SENT  # Discord never said it had it: the bot was off
        slot.expiry_untold = True  # the leader looks for somebody else
    released = (
        order.required_boosters == 1
        and order.status in (OrderStatus.PENDING, OrderStatus.CONFIRMED)
        and order.booster_id == slot.booster_id
    )
    if released:
        order.booster_id = None
        order.roll_winner_id = None
    await db.flush()
    return released
