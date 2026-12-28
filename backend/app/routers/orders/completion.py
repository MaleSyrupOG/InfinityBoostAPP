"""Order completion flow: marking orders as completed with payout, tier, and milestone processing."""
import logging

from fastapi import BackgroundTasks, APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from uuid import UUID

from app.database import get_db
from app.routers.orders._settlement import announce_end, finish_order
from app.websocket import manager

from app.models.order import Order, OrderStatus, ActorType, BoostStep
from app.services.state_machine import execute_status_transition
from app.models.user import User
from app.schemas.order import OrderResponse
from app.services.auth import get_booster_or_admin, has_role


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
    order = await db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    return OrderResponse.model_validate(await complete(db, order, user, tasks))


async def complete(db: AsyncSession, order: Order | None, user: User, tasks: BackgroundTasks) -> Order:
    """Its booster, or an admin, says that an order is done: on the web and in Discord by the same rules.

    The caller has looked at who they are (refuse_unless_booster) and locked the order row. Returns the order as it was saved.
    """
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
            detail="Move the order to its last stage first: Waiting for Completion",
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

    earned = await finish_order(db, order, actor_type, user.id)

    # Save IDs before commit to avoid MissingGreenlet on lazy-load
    ws_order_id = str(order.id)
    ws_order_number = order.order_number
    ws_customer_id = str(order.customer_id)
    ws_booster_id = str(order.booster_id) if order.booster_id else None

    await db.commit()
    await db.refresh(order)
    await announce_end(db, order, tasks, earned)

    # Fire-and-forget WebSocket notification
    try:
        await manager.notify_order_update(
            {"order_id": ws_order_id, "order_number": ws_order_number},
            ws_customer_id,
            ws_booster_id,
        )
    except Exception:
        logger.warning("WebSocket notification failed for order %s", ws_order_id, exc_info=True)

    return order
