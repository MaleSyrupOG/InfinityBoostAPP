"""One set of roll rules, shared by the web routes and the bot routes."""
import random
import uuid
from datetime import timedelta
from typing import Iterable

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.models.order import (
    BoosterRole, Order, OrderBooster, OrderBoosterStatus, OrderRoll, OrderStatus, _utc_now_naive,
)
from app.models.user import User
from app.services.assembly_service import INVITATION_TIMEOUT_MINUTES
from app.services.auth import has_role


def sort_rolls(rolls: Iterable[OrderRoll]) -> list[OrderRoll]:
    """Highest value first. A tie goes to the earliest roll, then to the lowest id."""
    return sorted(rolls, key=lambda r: (-r.roll_value, r.rolled_at, r.id))


async def load_rolls(db: AsyncSession, order_id: uuid.UUID) -> list[OrderRoll]:
    """Every roll of the order, winner first, with each booster loaded."""
    result = await db.execute(
        select(OrderRoll)
        .options(selectinload(OrderRoll.booster))
        .where(OrderRoll.order_id == order_id)
    )
    return sort_rolls(result.scalars().all())


def refuse_if_assigned(order: Order) -> None:
    """A status change must not reopen the roll of an order that has a booster.

    The start-roll routes refuse it already. The winner would get a second slot
    next to the first one, and completing the order would pay both.
    """
    if order.booster_id or order.roll_winner_id:
        raise HTTPException(409, "A booster is already assigned. Use reassign instead.")


async def reset_round(db: AsyncSession, order: Order) -> None:
    """A new round starts clean: rolls of an earlier round must not block or win it.

    The old deadline goes too, or a round reopened after it would be over at once.
    """
    await db.execute(delete(OrderRoll).where(OrderRoll.order_id == order.id))
    # The collection may be loaded in this session; the next query reloads it.
    db.expire(order, ["rolls"])
    order.roll_ends_at = None


async def lead_slot(
    db: AsyncSession, order: Order, booster_id: uuid.UUID, *, invited: bool
) -> OrderBooster:
    """The winner's place on the order: invited to accept, or active at once.

    uq_order_booster allows one row per order and booster, and whoever declined
    keeps theirs: it is used again, or closing the round would fail every time.
    """
    slot = await db.scalar(
        select(OrderBooster)
        .where(OrderBooster.order_id == order.id, OrderBooster.booster_id == booster_id)
        .with_for_update()
    )
    if slot is None:
        slot = OrderBooster(order_id=order.id, booster_id=booster_id)
        db.add(slot)
    now = _utc_now_naive()
    slot.role = BoosterRole.LEAD
    slot.status = OrderBoosterStatus.INVITED if invited else OrderBoosterStatus.ACTIVE
    slot.invited_at = now
    slot.accepted_at = None if invited else now
    slot.invitation_expires_at = now + timedelta(minutes=INVITATION_TIMEOUT_MINUTES) if invited else None
    slot.completed_at = None
    slot.payout_amount = None
    return slot


async def add_roll(db: AsyncSession, order: Order, user: User) -> OrderRoll:
    """Register one roll. The caller holds the order row lock and commits."""
    if order.status != OrderStatus.ROLLING:
        raise HTTPException(status_code=400, detail="Order is not open for rolling")

    if order.required_boosters > 1 and not has_role(user, "booster"):
        raise HTTPException(403, "A booster role is required to lead a team")
    if user.is_banned or user.id in (order.customer_id, order.advertiser_id):
        raise HTTPException(403, "Not eligible for this roll")

    now = _utc_now_naive()
    if order.roll_ends_at and now > order.roll_ends_at:
        raise HTTPException(status_code=400, detail="Roll period has ended")

    rolled = (
        await db.scalars(select(OrderRoll.booster_id).where(OrderRoll.order_id == order.id))
    ).all()
    if user.id in rolled:
        raise HTTPException(status_code=400, detail="You have already rolled on this order")

    if not rolled:
        # The first roll starts the countdown, for solo orders as well as teams.
        settings = get_settings()
        seconds = settings.group_roll_seconds if order.required_boosters > 1 else settings.solo_roll_seconds
        order.roll_ends_at = now + timedelta(seconds=seconds)

    roll = OrderRoll(order_id=order.id, booster_id=user.id, roll_value=random.randint(1, 100))
    db.add(roll)
    await db.flush()
    return roll
