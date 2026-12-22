"""Roll system endpoints: start, roll, get rolls, end roll, active rolls."""
import logging
import random

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from uuid import UUID
from datetime import timedelta

from app.config import get_settings
from app.database import get_db
from app.websocket import manager
from app.services.team_sync import notify_team

from app.models.order import Order, OrderStatus, OrderRoll, ActorType
from app.models.order import OrderBooster, BoosterRole, OrderBoosterStatus
from app.models.order import _utc_now_naive
from app.services.state_machine import execute_status_transition
from app.models.user import User
from app.schemas.order import (
    OrderResponse, OrderRollResponse, OrderRollResult,
    StartRollRequest, RollWinnerResponse,
)
from app.services.auth import get_booster_or_admin, has_role
from app.permissions import require_permission, MANAGE_ORDERS
from app.services.assembly_service import calculate_payout_per_booster, INVITATION_TIMEOUT_MINUTES

from app.routers.orders._helpers import (
    notify_bot_roll_started,
    notify_bot_roll_winner,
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
    service_name = order.service.name if order.service else "[Unknown Service]"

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
    background_tasks: BackgroundTasks,
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Booster rolls on an order. Only during active roll period."""
    result = await db.execute(
        select(Order)
        .options(selectinload(Order.rolls).selectinload(OrderRoll.booster))
        .where(Order.id == order_id).with_for_update()
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.status != OrderStatus.ROLLING:
        raise HTTPException(status_code=400, detail="Order is not open for rolling")

    if order.required_boosters > 1 and not has_role(user, "booster"):
        raise HTTPException(403, "A booster role is required to lead a team")
    if user.is_banned or user.id in (order.customer_id, order.advertiser_id):
        raise HTTPException(403, "Not eligible for this roll")

    # Check if roll period has ended
    if order.roll_ends_at and _utc_now_naive() > order.roll_ends_at:
        raise HTTPException(status_code=400, detail="Roll period has ended")

    # Check if user already rolled
    existing_roll = next((r for r in order.rolls if r.booster_id == user.id), None)
    if existing_roll:
        raise HTTPException(status_code=400, detail="You have already rolled on this order")

    if order.required_boosters > 1 and not order.rolls:
        order.roll_ends_at = _utc_now_naive() + timedelta(seconds=get_settings().group_roll_seconds)

    # Generate random roll value (1-100)
    roll_value = random.randint(1, 100)

    # Create roll entry
    new_roll = OrderRoll(
        order_id=order.id,
        booster_id=user.id,
        roll_value=roll_value
    )
    db.add(new_roll)

    # Save fields before commit to avoid MissingGreenlet on expired attributes
    saved_order_id = str(order.id)
    saved_order_number = order.order_number

    await db.commit()

    await manager.broadcast({
        "type": "rolling_update",
        "data": {
            "order_id": saved_order_id,
            "order_number": saved_order_number,
        }
    })

    if order.required_boosters > 1:
        background_tasks.add_task(notify_team, saved_order_number, "roll")

    # Reload order with relationships for response
    await db.refresh(order)
    result = await db.execute(
        select(Order)
        .options(selectinload(Order.rolls).selectinload(OrderRoll.booster))
        .where(Order.id == order_id)
    )
    order = result.scalar_one()

    # Build roll responses with usernames
    roll_responses = [
        OrderRollResponse(
            id=r.id,
            booster_id=r.booster_id,
            booster_username=r.booster.discord_username if r.booster else None,
            roll_value=r.roll_value,
            rolled_at=r.rolled_at
        )
        for r in sorted(order.rolls, key=lambda x: (-x.roll_value, x.rolled_at, x.id))
    ]

    return OrderRollResult(
        order_id=order.id,
        order_number=order.order_number,
        roll_value=roll_value,
        current_rolls=roll_responses,
        roll_ends_at=order.roll_ends_at
    )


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
        select(Order)
        .options(
            selectinload(Order.rolls).selectinload(OrderRoll.booster),
            selectinload(Order.service),
        )
        .where(Order.id == order_id).with_for_update()
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.status != OrderStatus.ROLLING:
        raise HTTPException(status_code=400, detail="Order is not in rolling state")

    # Find highest roll
    if not order.rolls:
        # No rolls - revert to confirmed via state machine
        await execute_status_transition(
            db=db,
            order=order,
            new_status=OrderStatus.CONFIRMED,
            actor_type=ActorType.ADMIN,
            actor_id=user.id,
        )
        order.roll_ends_at = None
        await db.commit()
        await db.refresh(order)

        await manager.broadcast({
            "type": "rolling_update",
            "data": {
                "order_id": str(order.id),
                "order_number": order.order_number,
            }
        })

        return RollWinnerResponse(
            order_id=order.id,
            order_number=order.order_number,
            winner_id=None,
            winner_username=None,
            winning_roll=None,
            all_rolls=[]
        )

    # Find winner (highest roll)
    sorted_rolls = sorted(order.rolls, key=lambda x: (-x.roll_value, x.rolled_at, x.id))
    winning_roll = sorted_rolls[0]

    # Assign order to winner
    order.booster_id = winning_roll.booster_id
    order.roll_winner_id = winning_roll.booster_id
    order.roll_ends_at = None

    # Dual-write: create OrderBooster record for lead booster
    from app.services.assembly_service import AssemblyService

    if order.required_boosters > 1:
        # Multi-booster: immediate ACTIVE, enters assembly
        order_booster = OrderBooster(
            order_id=order.id,
            booster_id=winning_roll.booster_id,
            role=BoosterRole.LEAD,
            status=OrderBoosterStatus.ACTIVE,
            invited_at=_utc_now_naive(),
            accepted_at=_utc_now_naive(),
        )
        db.add(order_booster)
        await AssemblyService().begin_assembly(db, order)
        await execute_status_transition(
            db=db,
            order=order,
            new_status=OrderStatus.CONFIRMED,
            actor_type=ActorType.ADMIN,
            actor_id=user.id,
        )
    else:
        # Single-booster: INVITED with acceptance timeout
        now = _utc_now_naive()
        order_booster = OrderBooster(
            order_id=order.id,
            booster_id=winning_roll.booster_id,
            role=BoosterRole.LEAD,
            status=OrderBoosterStatus.INVITED,
            invited_at=now,
            invitation_expires_at=now + timedelta(minutes=INVITATION_TIMEOUT_MINUTES),
        )
        db.add(order_booster)
        await execute_status_transition(
            db=db,
            order=order,
            new_status=OrderStatus.CONFIRMED,
            actor_type=ActorType.ADMIN,
            actor_id=user.id,
        )

    # Save fields before commit/refresh to avoid MissingGreenlet
    is_single_booster = order.required_boosters == 1
    booster_assigned_id = str(winning_roll.booster_id)
    ob_expires_at = order_booster.invitation_expires_at
    service_name = order.service.name if order.service else None
    order_total_gold = order.total_gold
    order_required_boosters = order.required_boosters
    saved_order_id = order.id
    saved_order_number = order.order_number

    # Build roll responses BEFORE commit (relationships are still loaded)
    roll_responses = [
        OrderRollResponse(
            id=r.id,
            booster_id=r.booster_id,
            booster_username=r.booster.discord_username if r.booster else None,
            roll_value=r.roll_value,
            rolled_at=r.rolled_at
        )
        for r in sorted_rolls
    ]
    winner_username = winning_roll.booster.discord_username if winning_roll.booster else None
    winner_discord_id = winning_roll.booster.discord_id if winning_roll.booster else None
    winner_roll_value = winning_roll.roll_value

    await db.commit()

    await manager.broadcast({
        "type": "rolling_update",
        "data": {
            "order_id": str(saved_order_id),
            "order_number": saved_order_number,
        }
    })

    # Notify the assigned booster for single-booster orders (acceptance step)
    if is_single_booster:
        await manager.send_personal({
            "type": "booster_assigned",
            "data": {
                "order_id": str(saved_order_id),
                "order_number": saved_order_number,
                "booster_id": booster_assigned_id,
                "service_name": service_name,
                "total_gold": order_total_gold,
                "payout_amount": calculate_payout_per_booster(order_total_gold, order_required_boosters, get_settings().booster_earnings_rate_bp),
                "invitation_expires_at": ob_expires_at.isoformat() if ob_expires_at else None,
            }
        }, booster_assigned_id)

    # Notify bot about winner
    if winner_discord_id:
        background_tasks.add_task(
            notify_bot_roll_winner,
            saved_order_number,
            winner_discord_id,
            winner_roll_value
        )

    return RollWinnerResponse(
        order_id=saved_order_id,
        order_number=saved_order_number,
        winner_id=winning_roll.booster_id,
        winner_username=winner_username,
        winning_roll=winner_roll_value,
        all_rolls=roll_responses
    )


@router.get("/rolling/active", response_model=list[OrderResponse])
async def get_active_rolls(
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Get all orders currently open for rolling."""
    result = await db.execute(
        select(Order)
        .options(selectinload(Order.rolls), selectinload(Order.service))
        .where(Order.status == OrderStatus.ROLLING)
        .order_by(Order.roll_ends_at.asc())
        .limit(100)
    )
    orders = result.scalars().all()

    # Add roll_count to each order response
    responses = []
    for order in orders:
        response = OrderResponse.model_validate(order)
        response.roll_count = len(order.rolls)
        response.service_name = order.service.name if order.service else None
        responses.append(response)

    return responses
