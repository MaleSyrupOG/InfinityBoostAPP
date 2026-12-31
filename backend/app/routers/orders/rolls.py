"""Roll system endpoints: start, roll, get rolls, end roll, active rolls."""
import logging

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from uuid import UUID
from datetime import timedelta

from app.database import get_db
from app.websocket import manager

from app.models.order import Order, OrderStatus, OrderRoll, ActorType
from app.models.order import _utc_now_naive
from app.services.assembly_service import booster_share
from app.services.state_machine import execute_status_transition
from app.models.user import User
from app.schemas.order import (
    OrderResponse, OrderRollCreate, OrderRollResponse, OrderRollResult,
    StartRollRequest, RollWinnerResponse,
)
from app.services.auth import get_booster_or_admin
from app.permissions import require_permission, MANAGE_ORDERS
from app.services.roll_service import add_roll, close_roll, load_rolls, reset_round, roll_state

from app.routers.orders._helpers import (
    announce_roll_closed_by_request,
    for_a_booster,
    notify_bot_roll_started,
    notify_bot_roll_state,
)

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/{order_id}/start-roll", response_model=OrderResponse)
async def start_roll(
    order_id: UUID,
    data: StartRollRequest,
    background_tasks: BackgroundTasks,
    user: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db)
):
    """Start roll period for an order (admin only). Order must be confirmed."""
    result = await db.execute(
        select(Order)
        .options(selectinload(Order.service))
        .where(Order.id == order_id).with_for_update()
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.status != OrderStatus.CONFIRMED:
        raise HTTPException(status_code=400, detail="Order must be confirmed to start roll")

    if order.booster_id or order.roll_winner_id:
        raise HTTPException(409, "A leader was already selected")

    await reset_round(db, order)

    # Set roll end time and change status via state machine
    await execute_status_transition(
        db=db,
        order=order,
        new_status=OrderStatus.ROLLING,
        actor_type=ActorType.ADMIN,
        actor_id=user.id,
    )
    order.roll_ends_at = _utc_now_naive() + timedelta(minutes=data.roll_duration_minutes)

    # Save fields before commit to avoid MissingGreenlet on lazy-load
    saved_order_id = str(order.id)
    saved_order_number = order.order_number
    saved_roll_ends_at = order.roll_ends_at
    saved_total_gold = order.total_gold
    service_name = order.sold_as(order.service)

    await db.commit()
    await db.refresh(order)

    await manager.broadcast({
        "type": "rolling_update",
        "data": {
            "order_id": saved_order_id,
            "order_number": saved_order_number,
        }
    })

    # Notify bot to announce roll in Discord
    background_tasks.add_task(
        notify_bot_roll_started,
        saved_order_number,
        saved_roll_ends_at,
        saved_total_gold,
        service_name
    )

    return OrderResponse.model_validate(order)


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


@router.get("/rolling/active", response_model=list[OrderResponse])
async def get_active_rolls(
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Get all orders currently open for rolling."""
    result = await db.execute(
        select(Order)
        .options(selectinload(Order.rolls), selectinload(Order.service))
        .where(Order.status == OrderStatus.ROLLING, Order.takes_a_booster)
        .order_by(Order.roll_ends_at.asc())
        .limit(100)
    )
    orders = result.scalars().all()

    # Add roll_count to each order response
    responses = []
    for order in orders:
        response = OrderResponse.model_validate(order)
        response.roll_count = len(order.rolls)
        response.my_payout = booster_share(order)
        response.service_name = order.sold_as(order.service)
        responses.append(for_a_booster(response, order, user, taken=False))

    return responses
