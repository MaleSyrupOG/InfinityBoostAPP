"""The gold that the advertisers have to hand over, for the admins of the payments: which orders, and what is decided of each one."""
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, StringConstraints
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.middleware import rate_limit_payment_mutations
from app.models.order import Faction, Order, OrderStatus, Region
from app.models.user import User
from app.permissions import MANAGE_PAYMENTS, require_permission, who_else_writes
from app.schemas.order import HandOver, RefundSummary
from app.services.auth import has_role
from app.services.collected_notices import announce_decision
from app.services.collected_orders import What, decide, hand_overs

router = APIRouter()


class HandOverPerson(BaseModel):
    id: UUID
    name: str
    is_advertiser: bool  # they can have lost the role, or be banned, with the gold in their hands
    is_banned: bool


class HandOverRow(BaseModel):
    """An order whose gold is with its advertiser, or has to go back to its customer. An admin who only manages the payments cannot
    open its page, so what they need of it is here."""
    id: UUID
    order_number: str
    status: OrderStatus
    service_name: str
    # Nobody of the catalogue said how many boosters it needs, and it has none: then the form says for how many its roll opens
    service_id: UUID | None
    bundle_id: UUID | None
    booster_id: UUID | None
    required_boosters: int
    character_name: str
    character_realm: str
    region: Region
    faction: Faction
    total_gold: int
    gold_paid: int
    created_at: datetime
    customer: str
    customer_id: UUID
    advertiser: HandOverPerson
    refund: RefundSummary | None
    hand_over: HandOver
    another_writes: str | None  # why another admin does it, for whoever asks


class HandOverList(BaseModel):
    orders: list[HandOverRow]


async def _rows(db: AsyncSession, admin: User, *which) -> list[HandOverRow]:
    orders = (await db.scalars(
        select(Order).options(selectinload(Order.customer), selectinload(Order.advertiser), selectinload(Order.service)).where(*which)
        .order_by(func.coalesce(Order.payment_submitted_at, Order.handed_over_at, Order.created_at), Order.id)
    )).all()
    views, others = await hand_overs(db, orders), await who_else_writes(db, admin, *orders)
    return [HandOverRow(
        id=order.id, order_number=order.order_number, status=order.status, service_name=order.sold_as(order.service),
        service_id=order.service_id, bundle_id=order.bundle_id, booster_id=order.booster_id,
        required_boosters=order.required_boosters or 1,
        character_name=order.character_name, character_realm=order.character_realm, region=order.region, faction=order.faction,
        total_gold=order.total_gold, gold_paid=order.gold_paid or 0, created_at=order.created_at, customer=order.customer.discord_username,
        customer_id=order.customer_id,
        advertiser=HandOverPerson(
            id=order.advertiser.id, name=order.advertiser.discord_username, is_advertiser=has_role(order.advertiser, "advertiser"),
            is_banned=order.advertiser.is_banned,
        ),
        refund=order.refund, hand_over=views[order.id], another_writes=others.get(order.id),
    ) for order in orders]


@router.get("/hand-overs", response_model=HandOverList)
async def list_hand_overs(admin: User = require_permission(MANAGE_PAYMENTS), db: AsyncSession = Depends(get_db)):
    """The gold that is with the advertisers, the oldest first, and the cancelled orders that they collected and whose customer has
    not confirmed yet that they have their gold back."""
    collected = or_(Order.advertiser_collects, Order.stopped_collecting_at.is_not(None))
    to_give_back = (Order.status == OrderStatus.CANCELLED) & (Order.gold_paid > 0) & Order.refund_confirmed_at.is_(None)
    return HandOverList(orders=await _rows(db, admin, collected, or_(Order.gold_with_advertiser, to_give_back)))


class Decision(BaseModel):
    what: What
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


@router.post("/hand-overs/{order_number}", response_model=HandOverRow)
async def decide_hand_over(
    order_number: str, data: Decision, tasks: BackgroundTasks, admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db), _rl=Depends(rate_limit_payment_mutations),
):
    """What an admin says of gold that they cannot write down: that it was paid to its advertiser, that the hand-over did not arrive,
    that nobody paid, that the platform gives it back, or that what was written down was a mistake."""
    order = await db.scalar(
        select(Order).where(Order.order_number == order_number.upper()).with_for_update().execution_options(populate_existing=True)
    )
    if not order:
        raise HTTPException(404, "Order not found")
    decided = await decide(db, order, data.what, data.reason, admin)
    await db.commit()
    await db.refresh(order)
    await announce_decision(db, order, decided, data.reason, admin, tasks)
    row, = await _rows(db, admin, Order.id == order.id)
    return row
