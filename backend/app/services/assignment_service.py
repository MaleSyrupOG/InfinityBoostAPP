"""Who may have an order, and what the winner of a solo roll answers.

One set of rules for the web routes, the bot routes and the expiry task. The
caller locks the order row and commits: nothing here does either.
"""
import uuid

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.audit import AuditAction
from app.models.order import (
    ActorType, BoostStep, Order, OrderBooster, OrderBoosterStatus, OrderStatus, _utc_now_naive,
)
from app.models.user import User
from app.services.assembly_service import assembly_service, calculate_payout_per_booster
from app.services.audit_service import log_audit_event
from app.services.auth import has_role
from app.services.state_machine import execute_status_transition, execute_step_transition


# ----------------------------------------------------- an admin names the booster


def refuse_unfit_booster(order: Order, booster: User, *, needs_role: bool = True) -> None:
    """Who cannot be named as the booster of this order. Call it before any change.

    Discord's /admin assign passes needs_role=False: it gives the role to a member who lacks it.
    """
    if needs_role and not (has_role(booster, "booster") or has_role(booster, "admin")):
        raise HTTPException(status_code=400, detail="User is not a booster or admin")

    # Self-referral prevention: booster cannot be the advertiser who sourced the order
    if order.advertiser_id == booster.id:
        raise HTTPException(
            status_code=400,
            detail="Cannot assign booster who is also the advertiser on this order (self-referral)",
        )

    # Prevent customer from boosting their own order
    if order.customer_id == booster.id:
        raise HTTPException(
            status_code=400,
            detail="Cannot assign the customer as booster on their own order",
        )

    if booster.is_banned:
        raise HTTPException(status_code=400, detail="Cannot assign a booster whose account is suspended")


async def log_assignment(db: AsyncSession, order: Order, booster: User, admin: User) -> None:
    """Audit log of a booster named on the web."""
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


async def end_invitations(db: AsyncSession, order: Order, booster_id: uuid.UUID) -> bool:
    """A solo order is given to this booster, or started with them, by hand: nobody owes an answer any more.

    If they are the winner who had to answer, this counts as their yes. An invitation
    left open would end as declined, and nobody could pay them for the order.
    It creates no slot for a booster who has none (audit S3). True if somebody still had to answer.
    """
    invited = (await db.scalars(
        select(OrderBooster)
        .where(OrderBooster.order_id == order.id, OrderBooster.status == OrderBoosterStatus.INVITED)
        .with_for_update()
    )).all()
    for slot in invited:
        if slot.booster_id == booster_id:
            slot.status = OrderBoosterStatus.ACTIVE
            slot.accepted_at = _utc_now_naive()
            slot.invitation_expires_at = None
        else:
            slot.status = OrderBoosterStatus.DECLINED
    return bool(invited)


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

    True if they answered an invitation. A reassigned booster is already active: they won nothing.
    """
    # Reassignment resets the order to CONFIRMED but gives the new lead an
    # ACTIVE slot. Only solo orders can start here without a pending invitation.
    eligible = [OrderBoosterStatus.INVITED]
    if order.status == OrderStatus.CONFIRMED and order.required_boosters == 1:
        eligible.append(OrderBoosterStatus.ACTIVE)
    slot = await _pending_slot(db, order, user, eligible)

    was_invited = slot.status == OrderBoosterStatus.INVITED
    if was_invited and slot.invitation_expires_at and slot.invitation_expires_at < _utc_now_naive():
        raise HTTPException(status_code=400, detail="Assignment has expired")

    slot.status = OrderBoosterStatus.ACTIVE
    slot.accepted_at = _utc_now_naive()
    slot.payout_amount = calculate_payout_per_booster(
        order.total_gold, order.required_boosters, get_settings().booster_earnings_rate_bp
    )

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
    """The winner declines: the order stays CONFIRMED and goes back to the queue."""
    slot = await _pending_slot(db, order, user, [OrderBoosterStatus.INVITED])
    if order.status == OrderStatus.IN_PROGRESS:
        # It would go on without a booster, and the queue does not list it.
        raise HTTPException(status_code=400, detail="This order has already started")
    slot.status = OrderBoosterStatus.DECLINED
    order.booster_id = None
    order.roll_winner_id = None
    await db.flush()


async def expire_assignment(db: AsyncSession, order: Order, slot: OrderBooster) -> bool:
    """The time to answer ran out. True if the order goes back to the queue, as after a decline.

    It does only while it still waits for that booster. If it was cancelled, started or
    given to somebody else meanwhile, or it is a team order, only the slot is freed.
    Raises ValueError if the slot is not INVITED any more.
    """
    await assembly_service.expire_invitation(db, slot)
    released = (
        order.required_boosters == 1
        and order.status == OrderStatus.CONFIRMED
        and order.booster_id == slot.booster_id
    )
    if released:
        order.booster_id = None
        order.roll_winner_id = None
    await db.flush()
    return released
