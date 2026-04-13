"""Order completion flow: marking orders as completed with payout, tier, and milestone processing."""
import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
from uuid import UUID

from app.config import get_settings
from app.database import get_db
from app.websocket import manager

from app.models.order import Order, OrderStatus, ActorType, BoostStep
from app.models.order import OrderBooster, OrderBoosterStatus
from app.models.order import _utc_now_naive
from app.services.state_machine import execute_status_transition, execute_step_transition
from app.models.service import Service
from app.models.user import User
from app.schemas.order import OrderResponse
from app.services.auth import get_booster_or_admin, has_role
from app.services.notification_service import notify_order_status_change
from app.services.assembly_service import calculate_payout_per_booster
from app.services.marketing_service import marketing_service
from app.services.customer_tier_service import get_customer_completed_count

from app.routers.orders._helpers import (
    _process_advertiser_tier,
    _process_customer_loyalty_tier,
    _process_customer_milestones,
)

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/{order_id}/complete", response_model=OrderResponse)
async def complete_order(
    order_id: UUID,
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

    # Complete all active/accepted OrderBooster records
    await db.execute(
        update(OrderBooster)
        .where(
            OrderBooster.order_id == order.id,
            OrderBooster.status.in_([OrderBoosterStatus.ACCEPTED, OrderBoosterStatus.ACTIVE])
        )
        .values(status=OrderBoosterStatus.COMPLETED, completed_at=_utc_now_naive())
    )

    # Decline any boosters still in INVITED state (they never participated)
    await db.execute(
        update(OrderBooster)
        .where(
            OrderBooster.order_id == order.id,
            OrderBooster.status == OrderBoosterStatus.INVITED
        )
        .values(status=OrderBoosterStatus.DECLINED)
    )

    # Populate payout_amount for single-booster orders (no assembly flow)
    if order.required_boosters == 1:
        payout_amount = calculate_payout_per_booster(order.total_gold, 1, get_settings().booster_earnings_rate_bp)
        await db.execute(
            update(OrderBooster)
            .where(
                OrderBooster.order_id == order.id,
                OrderBooster.status == OrderBoosterStatus.COMPLETED,
                OrderBooster.payout_amount.is_(None),
            )
            .values(payout_amount=payout_amount)
        )

    # Process affiliate commission if customer was referred
    if order.total_gold and order.total_gold > 0:
        await marketing_service.process_affiliate_commission(
            db, order.id, order.customer_id, order.total_gold
        )

    # Pre-load users once to avoid redundant queries in tier/milestone processing
    _advertiser = None
    if order.advertiser_id:
        _adv_result = await db.execute(select(User).where(User.id == order.advertiser_id))
        _advertiser = _adv_result.scalar_one_or_none()
    _customer = None
    if order.customer_id:
        _cust_result = await db.execute(select(User).where(User.id == order.customer_id))
        _customer = _cust_result.scalar_one_or_none()

    # Process advertiser tier: snapshot rate, accumulate gold, upgrade if threshold crossed
    await _process_advertiser_tier(db, order, advertiser=_advertiser)

    # Process customer loyalty tier: promote if lifetime order count crosses threshold
    await _process_customer_loyalty_tier(db, order, customer=_customer)

    # Process customer milestones: reuse completed count to avoid duplicate query
    _completed_count = await get_customer_completed_count(db, order.customer_id) if order.customer_id else None
    await _process_customer_milestones(db, order, completed_count=_completed_count, customer=_customer)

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
