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
    FORMER_BOOSTER_STATUSES, TransitionType, _utc_now_naive,
)
from app.models.service import Service
from app.models.audit import AuditLog, AuditAction
from app.schemas.team import OrderTeam
from app.schemas.order import (
    OrderBoosterResponse, AssemblyApproveRequest, AssemblyStateResponse,
    RoleSlotInfo, SlotBoosterInfo, OrderResponse, OrderDetailResponse,
    RejectPaymentRequest, OverrideStatusRequest, ReassignBoosterRequest,
    PartialCompletionReviewRequest, AdminOrderCreate, AdminOrderResponse,
    ExtendTimeoutRequest,
)
from app.permissions import require_permission, MANAGE_ORDERS
from app.services.state_machine import execute_status_transition, execute_step_transition, record_transition
from app.services.order_service import (
    Team, check_choices, find_or_create_customer, generate_order_number, team_for, unique_verification_code,
)
from app.services.assignment_service import log_assignment, refuse_unfit_booster
from app.services.booster_payouts import refuse_if_paid
from app.services.payment_confirmation import confirm_payment
from app.services.payment_deadline import restart_period
from app.services.roll_service import assign_over_roll, hand_over, lead_slot, refuse_if_assigned, reset_round
from app.services.notification_service import notify_order_status_change, notify_booster_assigned
from app.services.audit_service import log_order_event
from app.services.assembly_service import AssemblyService, assembly_service as _assembly_svc, estimate_payout_per_booster
from app.websocket import manager
from app.routers.admin._helpers import notify_bot_payment_confirmed, notify_bot_payment_rejected
from app.routers.orders._helpers import announce_assigned_over_roll, announce_new_order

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
        select(Service).options(selectinload(Service.options)).where(Service.id == data.service_id)
    )
    service = result.scalar_one_or_none()
    if not service:
        raise HTTPException(status_code=404, detail="Service not found")
    if not service.is_active:
        raise HTTPException(status_code=400, detail="Service is not available")
    try:
        check_choices(service, data.selected_options)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    order_number = await generate_order_number(db)
    verification_code = await unique_verification_code(db)
    customer = await find_or_create_customer(db, data.customer_discord_id)
    team = team_for(service)
    if data.required_boosters is not None:
        team = Team(data.required_boosters, data.role_template_override)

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
        required_boosters=team.boosters,
        role_template_override=team.roles,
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
            "required_boosters": team.boosters,
            "admin_created": True,
        },
        ip_address=client_ip,
        user_agent=request.headers.get("user-agent", "")[:500],
    )
    db.add(audit_entry)

    await db.commit()
    await db.refresh(order)
    await announce_new_order(order)

    # Calculate payout preview
    payout = estimate_payout_per_booster(data.total_gold, team.boosters, get_settings().booster_earnings_rate_bp)

    response_data = AdminOrderResponse.model_validate(order)
    response_data.payout_per_booster = payout
    return response_data


@router.put("/orders/{order_id}/team", response_model=OrderResponse)
async def set_order_team(
    order_id: UUID,
    data: OrderTeam,
    request: Request,
    admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db),
):
    """Correct how many boosters an order needs, and which roles, while nobody has it.

    An order without a service of the catalogue starts with one booster: only a person knows what it needs.
    """
    # Locked: the roll that opens at the same time waits for the new team, or this one finds it open.
    order = await db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.status not in (OrderStatus.PENDING, OrderStatus.CONFIRMED):
        raise HTTPException(409, "The boosters needed can only change before the roll")
    in_the_order = await db.scalar(select(OrderBooster.id).where(
        OrderBooster.order_id == order.id, OrderBooster.status.notin_(FORMER_BOOSTER_STATUSES),
    ).limit(1))
    if order.booster_id or order.roll_winner_id or in_the_order:
        raise HTTPException(409, "This order already has a booster, so the boosters needed cannot change")

    old = {"required_boosters": order.required_boosters, "roles": order.role_template_override}
    order.required_boosters = data.required_boosters
    order.role_template_override = data.role_template_override
    # The hour to build the team starts with its leader. An order from before this rule can have one running.
    order.assembly_status = order.assembly_timeout_at = order.timeout_notified_at = None

    await log_order_event(
        db=db,
        action=AuditAction.ORDER_TEAM_CHANGED,
        order=order,
        user=admin,
        details={
            "old": old,
            "new": {"required_boosters": data.required_boosters, "roles": data.role_template_override},
            "admin_username": admin.discord_username,
        },
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    await db.refresh(order)

    try:
        await manager.notify_order_update(
            {"order_id": str(order.id), "order_number": order.order_number}, str(order.customer_id),
        )
    except Exception:
        logger.warning("WebSocket notification failed for order %s", order.id, exc_info=True)

    return OrderResponse.model_validate(order)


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
    refuse_unfit_booster(order, booster)
    await refuse_if_paid(db, order.id)

    ended_round = None
    if order.status == OrderStatus.ROLLING:
        ended_round = await assign_over_roll(db, order, booster_id, ActorType.ADMIN, admin.id)
    else:
        order.booster_id = booster_id

        # Dual-write: the OrderBooster record of the lead booster
        await lead_slot(db, order, booster_id, invited=False)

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

    await log_assignment(db, order, booster, admin)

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

    # 5. Validate not same booster
    if data.new_booster_id == order.booster_id:
        raise HTTPException(status_code=400, detail="Cannot reassign to the same booster")

    # 6. The same people as in the other routes that name a booster, and nobody on a paid order
    refuse_unfit_booster(order, new_booster)
    await refuse_if_paid(db, order.id)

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
    - payment_submitted_at must be set (customer has claimed payment), unless a balance covers it all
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
    # An order that a balance covers has no payment to claim. The checkout confirms it. One created
    # before that rule is still here with a total of 0.
    if order.payment_submitted_at is None and not order.paid_with_balance:
        raise HTTPException(status_code=400, detail="Payment has not been submitted by customer")

    await confirm_payment(db, order, admin, request.client.host if request.client else None)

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
        .with_for_update()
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
    restart_period(order)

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
    elif order.status == OrderStatus.IN_PROGRESS and order.booster_id:
        await hand_over(db, order, order.booster_id)
    elif order.status == OrderStatus.COMPLETED:
        await settle_completion(db, order)
    elif order.status == OrderStatus.CANCELLED:
        await settle_cancellation(db, order, admin)
    elif order.status == OrderStatus.PENDING:
        restart_period(order)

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

    # Re-query with full eager loading for response serialization. The settlement may have
    # added a slot, and the collection read above does not have it.
    result = await db.execute(
        select(Order)
        .execution_options(populate_existing=True)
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
