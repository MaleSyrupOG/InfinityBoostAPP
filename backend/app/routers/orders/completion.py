"""Order completion flow: marking orders as completed with payout, tier, and milestone processing."""
import logging

from fastapi import BackgroundTasks, APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from uuid import UUID

from app.database import get_db
from app.routers.orders._settlement import settle_completion
from app.websocket import manager
from app.services.team_sync import refresh_team, notify_team

from app.models.order import Order, OrderStatus, ActorType, BoostStep
from app.services.state_machine import execute_status_transition, execute_step_transition
from app.models.service import Service
from app.models.user import User
from app.schemas.order import OrderResponse
from app.services.auth import get_booster_or_admin, has_role
from app.services.notification_service import notify_order_status_change


logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/{order_id}/complete", response_model=OrderResponse)
async def complete_order(
    order_id: UUID,
    tasks: BackgroundTasks,
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Mark order as completed."""
    result = await db.execute(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.status != OrderStatus.IN_PROGRESS:
        raise HTTPException(status_code=400, detail="Order is not in progress")

    # Only assigned booster or admin can complete
    if has_role(user, "booster") and not has_role(user, "admin") and order.booster_id != user.id:
        raise HTTPException(status_code=403, detail="Not assigned to this order")

    # Boosters must be at WAITING_COMPLETION step; admins bypass for dispute resolution
    if not has_role(user, "admin") and order.current_step != BoostStep.WAITING_COMPLETION:
        raise HTTPException(
            status_code=400,
            detail=f"Order must be at {BoostStep.WAITING_COMPLETION.value} step to complete. Current step: {order.current_step.value if order.current_step else 'none'}"
        )

    actor_type = ActorType.ADMIN if has_role(user, "admin") else ActorType.BOOSTER
    await execute_status_transition(
        db=db,
        order=order,
        new_status=OrderStatus.COMPLETED,
        actor_type=actor_type,
        actor_id=user.id,
        expected_version=order.version,
    )

    await execute_step_transition(
        db=db,
        order=order,
        new_step=BoostStep.COMPLETED,
        actor_type=actor_type,
        actor_id=user.id,
        is_override=has_role(user, "admin"),
    )

    await settle_completion(db, order)

    # Get service name for notification
    service_name = "[Deleted Service]"
    if order.service_id:
        service_result = await db.execute(select(Service).where(Service.id == order.service_id))
        service = service_result.scalar_one_or_none()
        if service:
            service_name = service.name

    # Create notification record + send Discord DM / push / email
    await notify_order_status_change(db, order, OrderStatus.IN_PROGRESS, OrderStatus.COMPLETED, service_name)

    # Save IDs before commit to avoid MissingGreenlet on lazy-load
    ws_order_id = str(order.id)
    ws_order_number = order.order_number
    ws_customer_id = str(order.customer_id)
    ws_booster_id = str(order.booster_id) if order.booster_id else None

    await db.commit()
    await db.refresh(order)
    if order.required_boosters > 1:
        await refresh_team(db, order)
        tasks.add_task(notify_team, order.order_number, "completed")

    # Fire-and-forget WebSocket notification
    try:
        await manager.notify_order_update(
            {"order_id": ws_order_id, "order_number": ws_order_number},
            ws_customer_id,
            ws_booster_id,
        )
    except Exception:
        logger.warning("WebSocket notification failed for order %s", ws_order_id, exc_info=True)

    return OrderResponse.model_validate(order)
