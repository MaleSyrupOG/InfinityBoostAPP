"""History and bot-specific order endpoints."""
import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from uuid import UUID

from app.database import get_db

from app.models.order import Order, OrderStatus
from app.models.user import User
from app.schemas.order import (
    OrderResponse,
    OrderChange, OrderTransitionHistoryResponse,
)
from app.permissions import MANAGE_ORDERS, has_permission
from app.services.auth import get_current_user
from app.services.assignment_service import refuse_unless_follows
from app.services.state_machine import get_transition_history, why_cancelled

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/{order_id}/history", response_model=list[OrderTransitionHistoryResponse | OrderChange])
async def get_order_history(
    order_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Every change of an order, the oldest first, for whoever is in it.

    Only the admins of the orders read who made each one and what they wrote about it.
    """
    result = await db.execute(select(Order).where(Order.id == order_id))
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.advertiser_id != user.id:
        await refuse_unless_follows(db, order, user)

    history = await get_transition_history(db, order_id)
    if has_permission(user, MANAGE_ORDERS):
        return [OrderTransitionHistoryResponse.model_validate(change) for change in history]
    return [
        OrderChange.model_validate(change).model_copy(update={"reason": why_cancelled(change)}) for change in history
    ]
