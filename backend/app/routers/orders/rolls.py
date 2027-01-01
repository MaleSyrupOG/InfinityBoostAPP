"""Roll system endpoints: roll, get rolls, end roll, active rolls."""
import logging

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from uuid import UUID

from app.database import get_db
from app.websocket import manager

from app.models.order import Order, OrderStatus, OrderRoll, ActorType
from app.services.assembly_service import booster_share
from app.models.user import User
from app.schemas.order import (
    OrderResponse, OrderRollCreate, OrderRollResponse, OrderRollResult,
    RollingOrderResponse, RollWinnerResponse,
)
from app.services.auth import get_booster_or_admin
from app.permissions import require_permission, said_its_gold, what_they_do_not_do, writes_gold, MANAGE_ORDERS
from app.services.roll_service import add_roll, close_roll, load_rolls, roll_state

from app.routers.orders._helpers import (
    announce_roll_closed_by_request,
    for_a_booster,
    notify_bot_roll_state,
    what_it_takes,
)

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/{order_id}/roll", response_model=OrderRollResult)
async def roll_on_order(
    order_id: UUID,
    data: OrderRollCreate,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Booster rolls on an order. Only during active roll period."""
    result = await db.execute(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    new_roll = await add_roll(db, order, user, data.role)
    rolls = await load_rolls(db, order.id)

    # Read everything before commit to avoid MissingGreenlet on expired attributes
    response = OrderRollResult(
        order_id=order.id,
        order_number=order.order_number,
        roll_value=new_roll.roll_value,
        current_rolls=[
            OrderRollResponse(
                id=r.id,
                booster_id=r.booster_id,
                booster_username=r.booster.discord_username if r.booster else None,
                role=r.role,
                roll_value=r.roll_value,
                rolled_at=r.rolled_at
            )
            for r in rolls
        ],
        roll_ends_at=order.roll_ends_at
    )
    state = await roll_state(db, order)

    await db.commit()

    await manager.broadcast({
        "type": "rolling_update",
        "data": {
            "order_id": state["order_id"],
            "order_number": state["order_number"],
        }
    })
    # Solo orders too: Discord shows the same round as the web.
    background_tasks.add_task(notify_bot_roll_state, state)

    return response


@router.get("/{order_id}/rolls", response_model=list[OrderRollResponse])
async def get_order_rolls(
    order_id: UUID,
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Get all rolls for an order."""
    result = await db.execute(
        select(Order)
        .options(selectinload(Order.rolls).selectinload(OrderRoll.booster))
        .where(Order.id == order_id)
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    # Build roll responses with usernames, sorted by roll value descending
    roll_responses = [
        OrderRollResponse(
            id=r.id,
            booster_id=r.booster_id,
            booster_username=r.booster.discord_username if r.booster else None,
            role=r.role,
            roll_value=r.roll_value,
            rolled_at=r.rolled_at
        )
        for r in sorted(order.rolls, key=lambda x: (-x.roll_value, x.rolled_at, x.id))
    ]

    return roll_responses


@router.post("/{order_id}/end-roll", response_model=RollWinnerResponse)
async def end_roll(
    order_id: UUID,
    background_tasks: BackgroundTasks,
    user: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db)
):
    """End roll period and determine winner (admin only). Highest roll wins."""
    result = await db.execute(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    closure = await close_roll(db, order, ActorType.ADMIN, user.id)

    # Read everything before commit to avoid MissingGreenlet on expired attributes
    response = RollWinnerResponse(
        order_id=closure.order_id,
        order_number=closure.order_number,
        winner_id=closure.winner.id if closure.winner else None,
        winner_username=closure.winner.discord_username if closure.winner else None,
        winning_roll=closure.winning_roll,
        all_rolls=[
            OrderRollResponse(
                id=r.id,
                booster_id=r.booster_id,
                booster_username=r.booster.discord_username if r.booster else None,
                role=r.role,
                roll_value=r.roll_value,
                rolled_at=r.rolled_at
            )
            for r in closure.rolls
        ]
    )
    state = await roll_state(db, order)

    await db.commit()

    await announce_roll_closed_by_request(db, state, background_tasks)

    return response


@router.get("/rolling/active", response_model=list[RollingOrderResponse])
async def get_active_rolls(
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Get all orders currently open for rolling."""
    result = await db.execute(
        select(Order)
        .options(selectinload(Order.rolls), selectinload(Order.service), selectinload(Order.order_boosters))
        .where(Order.status == OrderStatus.ROLLING, Order.takes_a_booster)
        .order_by(Order.roll_ends_at.asc())
        .limit(100)
    )
    orders = result.scalars().all()
    not_theirs = await what_they_do_not_do(db, user, *orders) if writes_gold(user) else set()

    # Add roll_count to each order response
    responses = []
    for order in orders:
        response = RollingOrderResponse(**OrderResponse.model_validate(order).model_dump() | what_it_takes(order))
        response.roll_count = len(order.rolls)
        response.my_payout = booster_share(order)
        if order.id in not_theirs:
            response.cannot_roll = said_its_gold("You")
        responses.append(for_a_booster(response, order, user, taken=False))

    return responses
