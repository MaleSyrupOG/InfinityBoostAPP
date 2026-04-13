"""Assembly, history, and bot-specific order endpoints."""
import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from uuid import UUID

from app.database import get_db

from app.models.order import Order, OrderStatus, OrderBooster, OrderBoosterStatus
from app.models.user import User
from app.schemas.order import (
    OrderResponse,
    OrderBoosterResponse, OrderTransitionHistoryResponse,
    AssemblyStateResponse, RoleSlotInfo, SlotBoosterInfo,
)
from app.services.auth import get_current_user, has_role
from app.services.assembly_service import assembly_service as _assembly_svc
from app.services.state_machine import get_transition_history

from app.routers.orders._helpers import _verify_bot_key

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/{order_id}/boosters", response_model=AssemblyStateResponse)
async def get_order_boosters(
    order_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get all boosters assigned to this order with role breakdown."""
    result = await db.execute(select(Order).where(Order.id == order_id))
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    # Access check: admin, customer, assigned booster (legacy), or OrderBooster participant
    is_admin = has_role(user, "admin")
    is_customer = order.customer_id == user.id
    is_legacy_booster = order.booster_id == user.id
    is_participant = False
    if not (is_admin or is_customer or is_legacy_booster):
        # Check OrderBooster table for multi-booster participation
        participant_result = await db.execute(
            select(OrderBooster.id).where(
                OrderBooster.order_id == order.id,
                OrderBooster.booster_id == user.id,
                OrderBooster.status.notin_([
                    OrderBoosterStatus.DECLINED,
                    OrderBoosterStatus.REASSIGNED,
                ]),
            )
        )
        is_participant = participant_result.scalar_one_or_none() is not None
        if not is_participant:
            raise HTTPException(status_code=403, detail="Not authorized to view this order's boosters")

    boosters_result = await db.execute(
        select(OrderBooster)
        .options(selectinload(OrderBooster.booster))
        .where(OrderBooster.order_id == order.id)
        .order_by(OrderBooster.invited_at)
    )
    boosters = list(boosters_result.scalars().all())

    filled_slots = sum(
        1 for b in boosters
        if b.status in (OrderBoosterStatus.ACCEPTED, OrderBoosterStatus.ACTIVE)
    )

    # Compute role breakdown for multi-booster orders
    role_breakdown_raw = await _assembly_svc.get_role_breakdown(order, boosters)

    # Filter response based on caller role
    is_full_access = is_admin
    booster_responses = []
    for b in boosters:
        ob_resp = OrderBoosterResponse.model_validate(b)
        if not is_full_access and b.booster_id != user.id:
            # Non-admin callers cannot see other boosters' sensitive fields
            ob_resp.booster_discord_username = None
            ob_resp.booster_discord_avatar = None
            ob_resp.payout_amount = None
        booster_responses.append(ob_resp)

    # Build role breakdown with same filtering
    role_breakdown_typed: dict[str, RoleSlotInfo] | None = None
    if role_breakdown_raw is not None:
        role_breakdown_typed = {}
        for role_name, info in role_breakdown_raw.items():
            slot_boosters = []
            for sb in info["boosters"]:
                if is_full_access or sb["booster_id"] == user.id:
                    slot_boosters.append(SlotBoosterInfo(
                        booster_id=sb["booster_id"],
                        status=sb["status"],
                        discord_username=sb["discord_username"],
                        discord_avatar=sb["discord_avatar"],
                        payout_amount=sb["payout_amount"],
                    ))
                else:
                    slot_boosters.append(SlotBoosterInfo(
                        booster_id=sb["booster_id"],
                        status=sb["status"],
                        discord_username=None,
                        discord_avatar=None,
                        payout_amount=None,
                    ))
            role_breakdown_typed[role_name] = RoleSlotInfo(
                required=info["required"],
                filled=info["filled"],
                boosters=slot_boosters,
            )

    return AssemblyStateResponse(
        order_id=order.id,
        order_number=order.order_number,
        required_boosters=order.required_boosters,
        assembly_status=order.assembly_status,
        boosters=booster_responses,
        filled_slots=filled_slots,
        remaining_slots=max(0, order.required_boosters - filled_slots),
        role_breakdown=role_breakdown_typed,
    )


@router.get("/{order_id}/history", response_model=list[OrderTransitionHistoryResponse])
async def get_order_history(
    order_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return the complete transition history for an order.

    Auth: Customer can view own orders, booster can view assigned orders, admin can view all.
    Returns transitions ordered by created_at ascending.
    """
    result = await db.execute(select(Order).where(Order.id == order_id))
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    # Multi-role access control: user must have some relationship to the order
    if not has_role(user, "admin"):
        has_access = (
            order.customer_id == user.id
            or order.booster_id == user.id
            or order.advertiser_id == user.id
        )
        if not has_access:
            raise HTTPException(status_code=403, detail="Access denied")

    from app.models.order import OrderTransitionHistory
    history = await get_transition_history(db, order_id)

    return [OrderTransitionHistoryResponse.model_validate(record) for record in history]


@router.post("/{order_id}/mark-cancellation-dm-sent")
async def mark_cancellation_dm_sent(
    order_id: UUID,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(_verify_bot_key),
):
    """Mark that cancellation DM has been sent for this order (called by bot)."""
    result = await db.execute(select(Order).where(Order.id == order_id))
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    order.cancellation_dm_sent = True
    await db.commit()

    return {"success": True, "order_id": str(order_id)}
