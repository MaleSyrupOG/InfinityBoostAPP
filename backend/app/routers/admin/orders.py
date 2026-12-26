"""Admin order management endpoints."""

import logging
from datetime import timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from uuid import UUID

import httpx

from app.config import get_settings
from app.database import get_db
from app.routers.orders._settlement import settle_completion, settle_cancellation
from app.middleware import _extract_client_ip
from app.models.user import User
from app.models.order import (
    Order, OrderStatus, ActorType, BoostStep,
    OrderBooster, BoosterRole, OrderBoosterStatus, AssemblyStatus,
    TransitionType, _utc_now_naive,
)
from app.models.service import Service
from app.models.transaction import Transaction, TransactionType
from app.models.audit import AuditLog, AuditAction
from app.schemas.order import (
    OrderBoosterResponse, AssemblyApproveRequest, AssemblyStateResponse,
    RoleSlotInfo, SlotBoosterInfo, OrderResponse, OrderDetailResponse,
    RejectPaymentRequest, OverrideStatusRequest, ReassignBoosterRequest,
    PartialCompletionReviewRequest, AdminOrderCreate, AdminOrderResponse,
    ExtendTimeoutRequest,
)
from app.services.auth import has_role
from app.permissions import require_permission, MANAGE_ORDERS
from app.services.state_machine import execute_status_transition, execute_step_transition, record_transition
from app.services.order_service import generate_order_number
from app.services.roll_service import assign_over_roll, refuse_if_assigned, reset_round
from app.utils.code_generation import generate_payment_code
from app.services.notification_service import notify_order_status_change, notify_booster_assigned
from app.services.audit_service import log_order_event, log_audit_event
from app.services.assembly_service import AssemblyService, assembly_service as _assembly_svc, ASSEMBLY_TIMEOUT_MINUTES, estimate_payout_per_booster
from app.websocket import manager
from app.routers.admin._helpers import notify_bot_payment_confirmed, notify_bot_payment_rejected
from app.routers.orders._helpers import announce_assigned_over_roll

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/orders", response_model=AdminOrderResponse)
async def create_admin_order(
    data: AdminOrderCreate,
    request: Request,
    background_tasks: BackgroundTasks,
    admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db),
):
    """Create a new order as admin. Admin-created orders start in CONFIRMED status."""
    # Validate service exists and is active
    result = await db.execute(
        select(Service).where(Service.id == data.service_id)
    )
    service = result.scalar_one_or_none()
    if not service:
        raise HTTPException(status_code=404, detail="Service not found")
    if not service.is_active:
        raise HTTPException(status_code=400, detail="Service is not available")

    # Generate order number and payment code
    order_number = await generate_order_number(db)

    verification_code = generate_payment_code()
    for _attempt in range(100):
        existing = await db.execute(
            select(Order).where(Order.verification_code == verification_code)
        )
        if not existing.scalar_one_or_none():
            break
        verification_code = generate_payment_code()
    else:
        raise HTTPException(status_code=500, detail="Failed to generate unique verification code")

    # Resolve customer by Discord ID (find existing or create new)
    from app.models.user import UserRole
    customer_result = await db.execute(
        select(User).where(User.discord_id == data.customer_discord_id)
    )
    customer = customer_result.scalar_one_or_none()
    if not customer:
        customer = User(
            discord_id=data.customer_discord_id,
            discord_username=f"Customer_{data.customer_discord_id[-4:]}",
            role=UserRole.CUSTOMER,
            is_guild_member=False,
        )
        db.add(customer)
        await db.flush()

    # Build order — admin-created orders start CONFIRMED (payment pre-confirmed)
    order = Order(
        order_number=order_number,
        verification_code=verification_code,
        customer_id=customer.id,
        service_id=data.service_id,
        status=OrderStatus.CONFIRMED,
        total_gold=data.total_gold,
        gold_paid=data.total_gold,
        character_name=data.character_name,
        character_realm=data.character_realm,
        character_class=data.character_class,
        faction=data.faction,
        region=data.region,
        selected_options=data.selected_options,
        notes=data.notes,
        required_boosters=data.required_boosters,
        role_template_override=data.role_template_override,
    )

    # Multi-booster: set assembly_status and timeout
    if data.required_boosters > 1:
        order.assembly_status = AssemblyStatus.ASSEMBLING
        order.assembly_timeout_at = _utc_now_naive() + timedelta(
            minutes=ASSEMBLY_TIMEOUT_MINUTES
        )

    db.add(order)
    await db.flush()

    # Record initial state transition (directly to CONFIRMED)
    await record_transition(
        db=db,
        order_id=order.id,
        transition_type=TransitionType.STATUS,
        from_value=None,
        to_value=OrderStatus.CONFIRMED.value,
        actor_type=ActorType.ADMIN,
        actor_id=admin.id,
    )

    # Audit log
    client_ip = _extract_client_ip(request)
    audit_entry = AuditLog(
        user_id=admin.id,
        user_name=admin.discord_username or str(admin.id),
        user_role=admin.role.value,
        action=AuditAction.ORDER_CREATED,
        resource_type="order",
        resource_id=order_number,
        resource_name=f"{order_number} - {service.name}",
        details={
            "service_id": str(data.service_id),
            "character_name": data.character_name,
            "region": data.region.value,
            "total_gold": data.total_gold,
            "required_boosters": data.required_boosters,
            "admin_created": True,
        },
        ip_address=client_ip,
        user_agent=request.headers.get("user-agent", "")[:500],
    )
    db.add(audit_entry)

    await db.commit()
    await db.refresh(order)

    # Calculate payout preview
    payout = estimate_payout_per_booster(data.total_gold, data.required_boosters, get_settings().booster_earnings_rate_bp)

    # WebSocket broadcast
    try:
        await manager.broadcast({
            "type": "order_update",
            "data": {"order_id": str(order.id), "action": "created", "order_number": order_number},
        })
    except Exception:
        logger.warning("WebSocket broadcast failed for admin order creation", exc_info=True)

    response_data = AdminOrderResponse.model_validate(order)
    response_data.payout_per_booster = payout
    return response_data


@router.post("/orders/{order_id}/assign", response_model=dict)
async def assign_booster(
    order_id: UUID,
    booster_id: UUID,
    background_tasks: BackgroundTasks,
    version: int | None = Query(None, description="Order version for optimistic concurrency control"),
    admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db),
):
    """Assign a booster to an order."""
    # Get order with service eagerly loaded
    order_result = await db.execute(
        select(Order).options(selectinload(Order.service)).where(Order.id == order_id).with_for_update()
    )
    order = order_result.scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    # Optimistic concurrency check
    if version is not None and order.version != version:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Order was modified concurrently. "
                f"Expected version {version}, current version is {order.version}. "
                f"Please refresh and retry."
            ),
        )

    if order.booster_id is not None:
        raise HTTPException(status_code=409, detail="A booster is already assigned. Use reassign instead.")

    if order.required_boosters > 1:
        raise HTTPException(409, "Use Active Orders. The highest roll becomes the team leader.")

    # Get booster (can be booster or admin role)
    booster_result = await db.execute(select(User).where(User.id == booster_id))
    booster = booster_result.scalar_one_or_none()
    if not booster:
        raise HTTPException(status_code=404, detail="Booster not found")
    if not (has_role(booster, "booster") or has_role(booster, "admin")):
        raise HTTPException(status_code=400, detail="User is not a booster or admin")

    # Self-referral prevention: booster cannot be the advertiser who sourced the order
    if order.advertiser_id and order.advertiser_id == booster_id:
        raise HTTPException(
            status_code=400,
            detail="Cannot assign booster who is also the advertiser on this order (self-referral)",
        )

    # Prevent customer from boosting their own order
    if order.customer_id and order.customer_id == booster_id:
        raise HTTPException(
            status_code=400,
            detail="Cannot assign the customer as booster on their own order",
        )

    ended_round = None
    if order.status == OrderStatus.ROLLING:
        ended_round = await assign_over_roll(db, order, booster_id, ActorType.ADMIN, admin.id)
    else:
        order.booster_id = booster_id

        # Dual-write: create OrderBooster record for lead booster
        order_booster = OrderBooster(
            order_id=order.id,
            booster_id=booster_id,
            role=BoosterRole.LEAD,
            status=OrderBoosterStatus.ACTIVE,
            invited_at=_utc_now_naive(),
            accepted_at=_utc_now_naive(),
        )
        db.add(order_booster)

        if order.status == OrderStatus.CONFIRMED:
            await execute_status_transition(
                db=db,
                order=order,
                new_status=OrderStatus.IN_PROGRESS,
                actor_type=ActorType.ADMIN,
                actor_id=admin.id,
                expected_version=version,
            )
            # Initialize tracking step to WAITING (same as accept_assignment)
            await execute_step_transition(
                db=db,
                order=order,
                new_step=BoostStep.WAITING,
                actor_type=ActorType.SYSTEM,
                actor_id=None,
            )
        else:
            # Not started yet (e.g., PENDING) — still bump version
            order.version += 1

    # Save IDs before commit to avoid MissingGreenlet on lazy-load
    ws_order_id = str(order.id)
    ws_order_number = order.order_number
    ws_customer_id = str(order.customer_id)
    ws_booster_id = str(booster_id)
    booster_discord_id = booster.discord_id
    booster_name = booster.discord_username
    service_name = order.service.name if order.service else "Custom Order"

    # Audit log: ORDER_ASSIGNED
    await log_audit_event(
        db,
        action=AuditAction.ORDER_ASSIGNED,
        resource_type="order",
        resource_id=ws_order_id,
        resource_name=ws_order_number,
        user_id=admin.id,
        user_name=admin.discord_username,
        details={
            "booster_id": ws_booster_id,
            "booster_name": booster_name,
        },
    )

    await db.commit()

    if ended_round:
        await announce_assigned_over_roll(ended_round, background_tasks)

    # Fire-and-forget WebSocket notification
    try:
        await manager.notify_order_update(
            {"order_id": ws_order_id, "order_number": ws_order_number},
            ws_customer_id,
            ws_booster_id,
        )
    except Exception:
        logger.warning("WebSocket notification failed for order %s", ws_order_id, exc_info=True)

    # Fire-and-forget Discord DM to booster (non-blocking)
    async def _send_assign_dm():
        try:
            _s = get_settings()
            async with httpx.AsyncClient() as client:
                await client.post(
                    f"{_s.bot_webhook_url}/webhook/notification",
                    json={
                        "discord_id": booster_discord_id,
                        "title": "New Order Assigned",
                        "message": f"You've been assigned to order {ws_order_number} ({service_name}). Check your orders panel.",
                        "order_number": ws_order_number,
                        "status": "assigned",
                    },
                    headers={"X-Bot-Key": _s.bot_api_key},
                    timeout=10.0,
                )
        except Exception:
            logger.warning("Discord DM notification failed for booster %s", booster_name, exc_info=True)

    background_tasks.add_task(_send_assign_dm)

    return {"message": f"Booster {booster_name} assigned to order {ws_order_number}"}


@router.post("/orders/{order_id}/reassign", response_model=OrderDetailResponse)
async def reassign_booster(
    order_id: UUID,
    data: ReassignBoosterRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: User = require_permission(MANAGE_ORDERS),
):
    """Reassign an order to a different booster.

    - Validates order is in a reassignable state (CONFIRMED, ROLLING, IN_PROGRESS)
    - Marks old OrderBooster as REASSIGNED, creates new one as ACTIVE
    - Resets order status to CONFIRMED if needed
    - Records transition history and audit log
    - Notifies old booster, new booster, and customer
    """
    # Serialize handovers with assignment, progress updates and completion.
    result = await db.execute(
        select(Order)
        .options(
            selectinload(Order.customer),
            selectinload(Order.booster),
            selectinload(Order.service),
            selectinload(Order.order_boosters),
        )
        .where(Order.id == order_id)
        .with_for_update()
    )
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.required_boosters > 1:
        raise HTTPException(409, "Team orders use a roll-selected leader")

    # 2. Validate reassignable status
    reassignable_statuses = {OrderStatus.CONFIRMED, OrderStatus.ROLLING, OrderStatus.IN_PROGRESS}
    if order.status not in reassignable_statuses:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot reassign order in {order.status.value} status. "
                   f"Only CONFIRMED, ROLLING, or IN_PROGRESS orders can be reassigned.",
        )

    # 3. Validate booster is assigned
    if order.booster_id is None:
        raise HTTPException(status_code=400, detail="No booster assigned to this order")

    # 4. Load new booster
    new_booster_result = await db.execute(select(User).where(User.id == data.new_booster_id))
    new_booster = new_booster_result.scalar_one_or_none()
    if not new_booster:
        raise HTTPException(status_code=404, detail="Booster not found")

    # 5. Validate new booster role
    if not (has_role(new_booster, "booster") or has_role(new_booster, "admin")):
        raise HTTPException(status_code=400, detail="User is not a booster")

    # 6. Validate not same booster
    if data.new_booster_id == order.booster_id:
        raise HTTPException(status_code=400, detail="Cannot reassign to the same booster")

    # Self-referral prevention: new booster cannot be the advertiser who sourced the order
    if order.advertiser_id and order.advertiser_id == data.new_booster_id:
        raise HTTPException(
            status_code=400,
            detail="Cannot reassign to the advertiser who sourced this order (self-referral)",
        )

    # Prevent customer from boosting their own order
    if order.customer_id and order.customer_id == data.new_booster_id:
        raise HTTPException(
            status_code=400,
            detail="Cannot reassign the customer as booster on their own order",
        )

    # 6.5 Optimistic concurrency check
    if data.version is not None and order.version != data.version:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Order was modified concurrently. "
                f"Expected version {data.version}, current version is {order.version}. "
                f"Please refresh and retry."
            ),
        )

    # 7. Save old IDs before mutations (MissingGreenlet prevention)
    old_booster_id = str(order.booster_id)
    old_booster_discord_id = order.booster.discord_id
    ws_customer_id = str(order.customer_id)
    ws_order_id = str(order.id)
    ws_order_number = order.order_number
    original_status = order.status

    # 8. Update Order.booster_id (dual-write: legacy field)
    # Version increment handled per-path below (state machine or manual)
    order.booster_id = data.new_booster_id

    # 9. Mark old OrderBooster as REASSIGNED
    old_ob = next(
        (ob for ob in order.order_boosters
         if str(ob.booster_id) == old_booster_id and ob.role == BoosterRole.LEAD),
        None,
    )
    if old_ob:
        old_ob.status = OrderBoosterStatus.REASSIGNED

    # 10. Create or reactivate OrderBooster for new booster
    # Check if new booster was previously assigned (unique constraint on order_id + booster_id)
    existing_ob = next(
        (ob for ob in order.order_boosters
         if ob.booster_id == data.new_booster_id),
        None,
    )
    if existing_ob:
        existing_ob.role = BoosterRole.LEAD
        existing_ob.status = OrderBoosterStatus.ACTIVE
        existing_ob.accepted_at = _utc_now_naive()
        existing_ob.invitation_expires_at = None
    else:
        new_ob = OrderBooster(
            order_id=order.id,
            booster_id=data.new_booster_id,
            role=BoosterRole.LEAD,
            status=OrderBoosterStatus.ACTIVE,
            invited_at=_utc_now_naive(),
            accepted_at=_utc_now_naive(),
        )
        order.order_boosters.append(new_ob)

    # 11. Handle status reset based on original status
    if original_status == OrderStatus.ROLLING:
        # ROLLING -> CONFIRMED is a valid transition
        await execute_status_transition(
            db=db,
            order=order,
            new_status=OrderStatus.CONFIRMED,
            actor_type=ActorType.ADMIN,
            actor_id=admin.id,
            reason=f"Reassigned booster: {data.reason}",
            expected_version=data.version,
        )
        order.roll_ends_at = None
        order.roll_winner_id = None
    elif original_status == OrderStatus.IN_PROGRESS:
        # IN_PROGRESS -> CONFIRMED requires override
        await execute_status_transition(
            db=db,
            order=order,
            new_status=OrderStatus.CONFIRMED,
            actor_type=ActorType.ADMIN,
            actor_id=admin.id,
            reason=f"Reassigned booster: {data.reason}",
            is_override=True,
            expected_version=data.version,
        )
        # current_step and started_at already cleared by execute_status_transition(is_override=True)
        order.step_updated_at = None
    elif original_status == OrderStatus.CONFIRMED:
        # No status change — manually increment version for the booster_id mutation
        order.version += 1
        # Record a manual transition so reassignment appears in history
        await record_transition(
            db=db,
            order_id=order.id,
            transition_type=TransitionType.STATUS,
            from_value="confirmed",
            to_value="confirmed",
            actor_type=ActorType.ADMIN,
            actor_id=admin.id,
            reason=f"Booster reassigned: {data.reason}",
        )

    # 12. Create audit log
    await log_order_event(
        db=db,
        action=AuditAction.ORDER_REASSIGNED,
        order=order,
        user=admin,
        details={
            "old_booster_id": old_booster_id,
            "new_booster_id": str(data.new_booster_id),
            "reason": data.reason,
            "original_status": original_status.value,
            "admin_username": admin.discord_username,
        },
        ip_address=request.client.host if request.client else None,
    )

    # 13. Notifications before commit (DB records via flush)
    if original_status != OrderStatus.CONFIRMED:
        await notify_order_status_change(db, order, original_status, OrderStatus.CONFIRMED)
    await notify_booster_assigned(db, order, new_booster.discord_username)

    # Validate the complete response before committing the handover.
    await db.flush()
    result = await db.execute(
        select(Order)
        .execution_options(populate_existing=True)
        .options(
            selectinload(Order.customer),
            selectinload(Order.booster),
            selectinload(Order.service).selectinload(Service.options),
            selectinload(Order.service).selectinload(Service.game),
            selectinload(Order.order_boosters).selectinload(OrderBooster.booster),
        )
        .where(Order.id == order_id)
    )
    refreshed_order = result.scalar_one()
    response = OrderDetailResponse.model_validate(refreshed_order)
    response.booster_discord_username = new_booster.discord_username
    response.booster_discord_avatar = new_booster.discord_avatar

    # 14. Commit
    await db.commit()

    # 15. WebSocket fire-and-forget after commit
    try:
        order_data = {
            "id": ws_order_id,
            "order_number": ws_order_number,
            "status": "confirmed",
            "booster_id": str(data.new_booster_id),
        }
        await manager.notify_order_update(order_data, ws_customer_id, str(data.new_booster_id))
        await manager.send_personal(
            {"type": "order_update", "data": {**order_data, "reassigned": True}},
            old_booster_discord_id,
        )
    except Exception:
        logger.warning("WebSocket notification failed for order %s", ws_order_id, exc_info=True)

    return response


@router.post("/orders/{order_id}/confirm-payment", response_model=OrderResponse)
async def confirm_order_payment(
    order_id: UUID,
    request: Request,
    background_tasks: BackgroundTasks,
    admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db),
):
    """Admin confirms gold payment receipt, advancing PENDING -> CONFIRMED.

    - Order must exist and be in PENDING status
    - payment_submitted_at must be set (customer has claimed payment)
    - Sets gold_paid = total_gold, status = CONFIRMED
    - Creates audit log entry
    - Notifies customer via Discord bot webhook
    """
    result = await db.execute(
        select(Order)
        .options(selectinload(Order.customer), selectinload(Order.service))
        .where(Order.id == order_id)
        .with_for_update()
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.status != OrderStatus.PENDING:
        raise HTTPException(status_code=400, detail="Order is not in pending status")
    if order.payment_submitted_at is None:
        raise HTTPException(status_code=400, detail="Payment has not been submitted by customer")

    # Advance order via state machine (validates + records history)
    await execute_status_transition(
        db=db,
        order=order,
        new_status=OrderStatus.CONFIRMED,
        actor_type=ActorType.ADMIN,
        actor_id=admin.id,
    )
    outstanding = order.total_gold - order.gold_paid
    if outstanding > 0:
        db.add(Transaction(
            order_id=order.id, type=TransactionType.PAYMENT, gold_amount=outstanding,
            character_received="Admin confirmation", realm_received="N/A",
            confirmed_by=admin.id, confirmed_at=_utc_now_naive(),
            notes="Customer payment verified by administrator",
        ))
        order.gold_paid = order.total_gold
    order.payment_rejection_reason = None

    # Audit log
    audit = AuditLog(
        user_id=admin.id,
        user_name=admin.discord_username,
        user_role=admin.role.value,
        action=AuditAction.PAYMENT_CONFIRMED,
        resource_type="order",
        resource_id=order.order_number,
        resource_name=order.order_number,
        details={
            "verification_code": order.verification_code,
            "gold_amount": order.total_gold,
            "admin_username": admin.discord_username,
        },
        ip_address=request.client.host if request.client else None,
    )
    db.add(audit)

    # Capture relationship values before flush/refresh — db.refresh()
    # expires eagerly-loaded relationships, and accessing them afterwards
    # triggers sync lazy loading which raises MissingGreenlet in async.
    customer_discord_id = order.customer.discord_id if order.customer else None
    service_name = order.service.name if order.service else None
    order_number = order.order_number
    total_gold = order.total_gold
    ws_customer_id = str(order.customer_id)
    ws_order_id = str(order.id)
    ws_booster_id = str(order.booster_id) if order.booster_id else None

    await db.flush()
    await db.refresh(order)
    response = OrderResponse.model_validate(order)

    await db.commit()

    # Fire-and-forget bot notification
    if customer_discord_id:
        background_tasks.add_task(
            notify_bot_payment_confirmed,
            customer_discord_id,
            order_number,
            total_gold,
            service_name,
        )

    # Fire-and-forget WebSocket notification
    try:
        await manager.notify_order_update(
            {"order_id": ws_order_id, "order_number": order_number},
            ws_customer_id,
            ws_booster_id,
        )
    except Exception:
        logger.warning("WebSocket notification failed for order %s", ws_order_id, exc_info=True)

    return response


@router.post("/orders/{order_id}/reject-payment", response_model=OrderResponse)
async def reject_order_payment(
    order_id: UUID,
    data: RejectPaymentRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db),
):
    """Admin rejects customer's payment claim, requiring resubmission.

    - Order must exist and be in PENDING status
    - payment_submitted_at must be set
    - Clears payment_submitted_at, sets payment_rejection_reason
    - Order stays PENDING
    - Creates audit log entry
    - Notifies customer via Discord bot webhook with rejection reason
    """
    result = await db.execute(
        select(Order)
        .options(selectinload(Order.customer))
        .where(Order.id == order_id)
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.status != OrderStatus.PENDING:
        raise HTTPException(status_code=400, detail="Order is not in pending status")
    if order.payment_submitted_at is None:
        raise HTTPException(status_code=400, detail="Payment has not been submitted by customer")

    # Reject payment — clear submission, record reason
    order.payment_submitted_at = None
    order.payment_rejection_reason = data.reason

    # Audit log
    audit = AuditLog(
        user_id=admin.id,
        user_name=admin.discord_username,
        user_role=admin.role.value,
        action=AuditAction.PAYMENT_REJECTED,
        resource_type="order",
        resource_id=order.order_number,
        resource_name=order.order_number,
        details={
            "rejection_reason": data.reason,
            "verification_code": order.verification_code,
            "admin_username": admin.discord_username,
        },
        ip_address=request.client.host if request.client else None,
    )
    db.add(audit)

    # Capture relationship values before flush/refresh — db.refresh()
    # expires eagerly-loaded relationships, and accessing them afterwards
    # triggers sync lazy loading which raises MissingGreenlet in async.
    customer_discord_id = order.customer.discord_id if order.customer else None
    order_number = order.order_number
    total_gold = order.total_gold

    await db.flush()
    await db.refresh(order)
    response = OrderResponse.model_validate(order)

    await db.commit()

    # Fire-and-forget bot notification
    if customer_discord_id:
        background_tasks.add_task(
            notify_bot_payment_rejected,
            customer_discord_id,
            order_number,
            data.reason,
            total_gold,
        )

    return response


@router.post("/orders/{order_id}/override-status", response_model=OrderResponse)
async def override_order_status(
    order_id: UUID,
    data: OverrideStatusRequest,
    request: Request,
    admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db),
):
    """Admin override: force any status transition with mandatory reason.

    - Bypasses normal transition validation
    - Records override in transition history with is_override=True
    - Creates audit log entry with OVERRIDE_STATUS action
    - Cannot set to same status (no-op prevention)
    """
    result = await db.execute(
        select(Order)
        .options(selectinload(Order.customer), selectinload(Order.service))
        .where(Order.id == order_id).with_for_update()
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.status == data.status:
        raise HTTPException(status_code=400, detail="Order is already in this status")

    if order.required_boosters > 1 and (
        data.status in (OrderStatus.ROLLING, OrderStatus.IN_PROGRESS) or
        (data.status == OrderStatus.COMPLETED and order.status != OrderStatus.IN_PROGRESS)
    ):
        raise HTTPException(409, "Use the team roll and assembly flow before completing this order")
    if data.status == OrderStatus.ROLLING:
        refuse_if_assigned(order)

    old_status_value = order.status.value

    await execute_status_transition(
        db=db,
        order=order,
        new_status=data.status,
        actor_type=ActorType.ADMIN,
        actor_id=admin.id,
        reason=data.reason,
        is_override=True,
        expected_version=data.version,
    )

    if order.status == OrderStatus.ROLLING:
        await reset_round(db, order)
    elif order.status == OrderStatus.COMPLETED:
        await settle_completion(db, order)
    elif order.status == OrderStatus.CANCELLED:
        await settle_cancellation(db, order, admin)

    await log_order_event(
        db=db,
        action=AuditAction.OVERRIDE_STATUS,
        order=order,
        user=admin,
        details={
            "from_status": old_status_value,
            "to_status": data.status.value,
            "reason": data.reason,
            "admin_username": admin.discord_username,
        },
        ip_address=request.client.host if request.client else None,
    )

    # Save IDs before flush/refresh to avoid MissingGreenlet on lazy-load
    ws_order_id = str(order.id)
    ws_order_number = order.order_number
    ws_customer_id = str(order.customer_id)
    ws_booster_id = str(order.booster_id) if order.booster_id else None

    await db.flush()
    await db.refresh(order)
    response = OrderResponse.model_validate(order)

    await db.commit()

    # Fire-and-forget WebSocket notification
    try:
        await manager.notify_order_update(
            {"order_id": ws_order_id, "order_number": ws_order_number},
            ws_customer_id,
            ws_booster_id,
        )
    except Exception:
        logger.warning("WebSocket notification failed for order %s", ws_order_id, exc_info=True)

    return response


@router.post("/orders/{order_id}/review-partial-completion", response_model=OrderDetailResponse)
async def review_partial_completion(
    order_id: UUID,
    data: PartialCompletionReviewRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: User = require_permission(MANAGE_ORDERS),
):
    """Admin reviews a partially-completed order and decides next action.

    Decisions:
    - "complete": Override status to COMPLETED, set completed_at.
    - "reassign": Return redirect hint to use /reassign endpoint (no status change).
    - "continue": No status change; record admin approval to continue.
    """
    result = await db.execute(
        select(Order)
        .with_for_update()
        .options(
            selectinload(Order.customer),
            selectinload(Order.booster),
            selectinload(Order.service).selectinload(Service.options),
            selectinload(Order.order_boosters).selectinload(OrderBooster.booster),
        )
        .where(Order.id == order_id)
    )
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.status != OrderStatus.IN_PROGRESS:
        raise HTTPException(
            status_code=400,
            detail=f"Can only review partial completion for IN_PROGRESS orders. Current status: {order.status.value}",
        )

    # Save IDs before mutations (MissingGreenlet prevention)
    ws_order_id = str(order.id)
    ws_order_number = order.order_number
    ws_customer_id = str(order.customer_id)
    ws_booster_id = str(order.booster_id) if order.booster_id else None

    # Version check for all decisions (state machine handles it for "complete")
    if data.decision == "complete":
        await execute_status_transition(
            db=db,
            order=order,
            new_status=OrderStatus.COMPLETED,
            actor_type=ActorType.ADMIN,
            actor_id=admin.id,
            reason=data.reason,
            is_override=True,
            expected_version=data.version,
        )
        await settle_completion(db, order)
    else:
        # "continue" and "reassign" — no status change, but still check + bump version
        if data.version is not None and order.version != data.version:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Order was modified concurrently. "
                    f"Expected version {data.version}, current version is {order.version}. "
                    f"Please refresh and retry."
                ),
            )
        order.version += 1

    # Audit log for all decisions
    await log_order_event(
        db=db,
        action=AuditAction.ORDER_PARTIAL_COMPLETION_REVIEWED,
        order=order,
        user=admin,
        details={
            "decision": data.decision,
            "reason": data.reason,
            "admin_username": admin.discord_username,
        },
        ip_address=request.client.host if request.client else None,
    )

    await db.commit()

    # Fire-and-forget WebSocket notification
    try:
        await manager.notify_order_update(
            {"order_id": ws_order_id, "order_number": ws_order_number},
            ws_customer_id,
            ws_booster_id,
        )
    except Exception:
        logger.warning("WebSocket notification failed for order %s", ws_order_id, exc_info=True)

    # Re-query with full eager loading for response serialization
    result = await db.execute(
        select(Order)
        .options(
            selectinload(Order.customer),
            selectinload(Order.booster),
            selectinload(Order.service).selectinload(Service.options),
            selectinload(Order.order_boosters).selectinload(OrderBooster.booster),
        )
        .where(Order.id == order_id)
    )
    refreshed_order = result.scalar_one()
    return OrderDetailResponse.model_validate(refreshed_order)


@router.post("/orders/{order_id}/assembly/approve")
async def approve_assembly(
    order_id: UUID,
    admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db),
):
    """Approve an assembled group and start the multi-booster order."""
    result = await db.execute(select(Order).where(Order.id == order_id).with_for_update())
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.roll_winner_id:
        raise HTTPException(409, "The roll winner must start the team")
    if order.assembly_status != AssemblyStatus.READY:
        raise HTTPException(
            status_code=400,
            detail="Order assembly_status is not READY",
        )

    service = AssemblyService()
    if not await service.check_group_ready(db, order):
        raise HTTPException(
            status_code=400,
            detail=(
                "Group is not full: not all required booster slots are filled. "
                f"Check /admin/orders/{order_id}/boosters for current status."
            ),
        )

    order.assembly_status = AssemblyStatus.IN_PROGRESS
    await execute_status_transition(
        db=db,
        order=order,
        new_status=OrderStatus.IN_PROGRESS,
        actor_type=ActorType.ADMIN,
        actor_id=admin.id,
    )
    # Initialize tracking step to WAITING
    if order.current_step is None:
        await execute_step_transition(
            db=db,
            order=order,
            new_step=BoostStep.WAITING,
            actor_type=ActorType.SYSTEM,
            actor_id=None,
        )

    # Save IDs before commit to avoid MissingGreenlet on lazy-load
    ws_order_id = str(order.id)
    ws_order_number = order.order_number
    ws_customer_id = str(order.customer_id)
    ws_booster_id = str(order.booster_id) if order.booster_id else None

    await db.commit()

    # Fire-and-forget WebSocket notification
    try:
        await manager.notify_order_update(
            {"order_id": ws_order_id, "order_number": ws_order_number},
            ws_customer_id,
            ws_booster_id,
        )
    except Exception:
        logger.warning("WebSocket notification failed for order %s", ws_order_id, exc_info=True)

    return {
        "message": "Order assembly approved, order now in progress",
        "order_number": order.order_number,
    }


@router.delete("/orders/{order_id}/boosters/{booster_id}")
async def admin_remove_booster(
    order_id: UUID,
    booster_id: UUID,
    admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db),
):
    """Remove a booster from a multi-booster order during assembly."""
    result = await db.execute(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.assembly_status not in (AssemblyStatus.ASSEMBLING, AssemblyStatus.READY):
        if order.assembly_status is None:
            raise HTTPException(
                status_code=400,
                detail="Order is not a multi-booster assembly order",
            )
        raise HTTPException(
            status_code=400,
            detail="Cannot remove boosters after order has started",
        )

    service = AssemblyService()
    try:
        await service.remove_booster(db, order, booster_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    ws_order_id = str(order.id)
    ws_order_number = order.order_number
    ws_customer_id = str(order.customer_id)

    await db.commit()

    # Fire-and-forget WebSocket notification
    try:
        await manager.notify_order_update(
            {"order_id": ws_order_id, "order_number": ws_order_number},
            ws_customer_id,
        )
    except Exception:
        logger.warning("WebSocket notification failed for order %s", ws_order_id, exc_info=True)

    return {
        "message": "Booster removed",
        "order_number": order.order_number,
        "assembly_status": order.assembly_status.value if order.assembly_status else None,
    }


@router.get("/orders/{order_id}/boosters", response_model=AssemblyStateResponse)
async def get_order_boosters(
    order_id: UUID,
    admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db),
):
    """Get all boosters assigned to a multi-booster order with role breakdown."""
    result = await db.execute(select(Order).where(Order.id == order_id))
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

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

    role_breakdown_raw = await _assembly_svc.get_role_breakdown(order, boosters)

    # Admin sees all — no filtering needed
    role_breakdown_typed: dict[str, RoleSlotInfo] | None = None
    if role_breakdown_raw is not None:
        role_breakdown_typed = {}
        for role_name, info in role_breakdown_raw.items():
            role_breakdown_typed[role_name] = RoleSlotInfo(
                required=info["required"],
                filled=info["filled"],
                boosters=[
                    SlotBoosterInfo(
                        booster_id=sb["booster_id"],
                        status=sb["status"],
                        discord_username=sb["discord_username"],
                        discord_avatar=sb["discord_avatar"],
                        payout_amount=sb["payout_amount"],
                    )
                    for sb in info["boosters"]
                ],
            )

    return AssemblyStateResponse(
        order_id=order.id,
        order_number=order.order_number,
        required_boosters=order.required_boosters,
        assembly_status=order.assembly_status,
        boosters=[OrderBoosterResponse.model_validate(b) for b in boosters],
        filled_slots=filled_slots,
        remaining_slots=max(0, order.required_boosters - filled_slots),
        role_breakdown=role_breakdown_typed,
    )


@router.post("/orders/{order_id}/assembly/extend-timeout")
async def extend_assembly_timeout(
    order_id: UUID,
    data: ExtendTimeoutRequest,
    request: Request,
    admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db),
):
    """Extend the assembly timeout for a multi-booster order."""
    result = await db.execute(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.assembly_status != AssemblyStatus.ASSEMBLING:
        raise HTTPException(status_code=400, detail="Order is not assembling")

    order.assembly_timeout_at = _utc_now_naive() + timedelta(minutes=data.minutes)
    order.timeout_notified_at = None

    await log_order_event(
        db=db,
        action=AuditAction.EXTEND_TIMEOUT,
        order=order,
        user=admin,
        details={
            "minutes": data.minutes,
            "new_timeout_at": order.assembly_timeout_at.isoformat(),
            "admin_username": admin.discord_username,
        },
        ip_address=request.client.host if request.client else None,
    )

    ws_order_id = str(order.id)
    ws_order_number = order.order_number
    ws_customer_id = str(order.customer_id)

    await db.commit()

    try:
        await manager.notify_order_update(
            {"order_id": ws_order_id, "order_number": ws_order_number},
            ws_customer_id,
        )
    except Exception:
        logger.warning("WebSocket notification failed for order %s", ws_order_id, exc_info=True)

    return {
        "message": "Timeout extended",
        "order_number": ws_order_number,
        "new_timeout_at": order.assembly_timeout_at.isoformat(),
    }


@router.post("/orders/{order_id}/assembly/partial-approve")
async def partial_approve_assembly(
    order_id: UUID,
    request: Request,
    admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db),
):
    """Approve assembly with fewer boosters than originally required."""
    # Use separate queries: FOR UPDATE on Order, then load order_boosters separately
    result = await db.execute(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.roll_winner_id:
        raise HTTPException(409, "Roll-selected teams must fill all required slots")
    if order.assembly_status != AssemblyStatus.ASSEMBLING:
        raise HTTPException(status_code=400, detail="Order is not assembling")

    # Load order_boosters separately (FOR UPDATE + selectinload incompatible in same query)
    ob_result = await db.execute(
        select(OrderBooster).where(OrderBooster.order_id == order.id)
    )
    order_boosters = list(ob_result.scalars().all())

    filled = sum(
        1 for ob in order_boosters
        if ob.status in (OrderBoosterStatus.ACCEPTED, OrderBoosterStatus.ACTIVE)
    )
    if filled == 0:
        raise HTTPException(status_code=400, detail="Cannot approve with no accepted boosters")

    original_required = order.required_boosters
    order.required_boosters = filled

    # Decline all pending invitations
    for ob in order_boosters:
        if ob.status == OrderBoosterStatus.INVITED:
            ob.status = OrderBoosterStatus.DECLINED

    # Transition to READY (filled_slots now >= required_boosters)
    assembly_svc = AssemblyService()
    await assembly_svc.auto_transition_to_ready(db, order)

    # Audit log
    await log_order_event(
        db=db,
        action=AuditAction.PARTIAL_APPROVE,
        order=order,
        user=admin,
        details={
            "original_required": original_required,
            "new_required": filled,
            "admin_username": admin.discord_username,
        },
        ip_address=request.client.host if request.client else None,
    )

    ws_order_id = str(order.id)
    ws_order_number = order.order_number
    ws_customer_id = str(order.customer_id)

    await db.commit()

    try:
        await manager.notify_order_update(
            {"order_id": ws_order_id, "order_number": ws_order_number},
            ws_customer_id,
        )
    except Exception:
        logger.warning("WebSocket notification failed for order %s", ws_order_id, exc_info=True)

    # Re-query with full eager loading for response
    result = await db.execute(
        select(Order)
        .options(
            selectinload(Order.customer),
            selectinload(Order.service).selectinload(Service.options),
            selectinload(Order.order_boosters).selectinload(OrderBooster.booster),
        )
        .where(Order.id == order_id)
    )
    refreshed_order = result.scalar_one()
    return OrderDetailResponse.model_validate(refreshed_order)
