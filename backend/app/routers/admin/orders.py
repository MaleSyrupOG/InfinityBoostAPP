"""Admin order management endpoints."""

import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from uuid import UUID, uuid4

from app.config import get_settings
from app.database import get_db
from app.routers.orders._settlement import announce_end, finish_order, settle_cancellation
from app.middleware import _extract_client_ip
from app.models.user import User
from app.models.order import (
    Order, OrderStatus, ActorType, BoostStep,
    OrderBooster, BoosterRole, OrderBoosterStatus, AssemblyStatus,
    FORMER_BOOSTER_STATUSES, TransitionType, _utc_now_naive,
)
from app.models.service import Service
from app.models.audit import AuditLog, AuditAction
from app.models.transaction import Transaction, TransactionType
from app.schemas.team import OrderTeam
from app.schemas.transaction import ConfirmPayment
from app.schemas.order import (
    OrderBoosterResponse, AssemblyStateResponse,
    RoleSlotInfo, SlotBoosterInfo, OrderOwnerResponse, OrderDetailResponse,
    RejectPaymentRequest, OverrideStatusRequest, ReassignBoosterRequest,
    PartialCompletionReviewRequest, AdminOrderCreate, AdminOrderResponse,
    ExtendTimeoutRequest,
)
from app.permissions import refuse_gold_of_ones_own, require_permission, MANAGE_ORDERS
from app.services.state_machine import execute_status_transition, execute_step_transition, record_transition
from app.services.order_service import (
    Team, check_choices, find_or_create_customer, generate_order_number, given_before, team_for, unique_verification_code,
)
from app.services.assignment_service import log_assignment, refuse_if_finished, refuse_unfit_booster
from app.services.booster_payouts import refuse_if_paid
from app.services.payment_confirmation import confirm_payment, refuse_to_cancel_ones_own, refuse_to_confirm_ones_own
from app.services.payment_deadline import restart_period
from app.services.raid_prices import refuse_raids
from app.services.roll_service import give_order, hand_over, refuse_if_assigned, refuse_without_booster, reset_round
from app.services.gold_receivers import announce_filled, show_one
from app.services.order_notices import announce_booster, announce_refused_payment
from app.services.audit_service import log_order_event
from app.services.assembly_service import assembly_service as _assembly_svc, estimate_payout_per_booster
from app.services.team_sync import announce_status, announce_team, notify_team
from app.validation import OrderVersion, as_written
from app.websocket import manager
from app.routers.orders._helpers import ORDER_DETAIL, announce_assigned_over_roll, announce_new_order

logger = logging.getLogger(__name__)

router = APIRouter()


def _asks_for(data: AdminOrderCreate, order: Order) -> bool:
    """Is this the order of the form? The team is only compared if the form says it."""
    same = (
        "service_id", "total_gold", "character_name", "character_realm", "character_class", "faction", "region", "selected_options",
        *(("required_boosters", "role_template_override") if data.required_boosters is not None else ()),
    )
    return all((getattr(data, field) or None) == (getattr(order, field) or None) for field in same) and (
        (order.notes or "") == as_written(data.notes or "")
    )


def _with_payout(order: Order) -> AdminOrderResponse:
    response = AdminOrderResponse.model_validate(order)
    response.payout_per_booster = estimate_payout_per_booster(
        order.total_gold, order.required_boosters, get_settings().booster_earnings_rate_bp,
    )
    return response


@router.post("/orders", response_model=AdminOrderResponse)
async def create_admin_order(
    data: AdminOrderCreate,
    request: Request,
    background_tasks: BackgroundTasks,
    admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db),
):
    """Create a new order as admin. Admin-created orders start in CONFIRMED status."""
    if data.order_id and (made := await given_before(
        db, data.order_id, data.customer_discord_id, lambda order: _asks_for(data, order), booked=True, starts_paid=True,
    )):
        return _with_payout(made)

    # Validate service exists and is active
    result = await db.execute(
        select(Service).options(selectinload(Service.options)).where(Service.id == data.service_id)
    )
    service = result.scalar_one_or_none()
    if not service:
        raise HTTPException(status_code=404, detail="Service not found")
    if not service.is_active:
        raise HTTPException(status_code=400, detail="Service is not available")
    refuse_raids(service)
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
        id=data.order_id or uuid4(),
        order_number=order_number,
        verification_code=verification_code,
        customer_id=customer.id,
        service_id=data.service_id,
        game_id=service.game_id,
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
    refuse_gold_of_ones_own(admin, order)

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
    # What an order says that was paid is always in the ledger
    db.add(Transaction(
        order_id=order.id, type=TransactionType.PAYMENT, gold_amount=order.gold_paid, character_received="Admin confirmation",
        realm_received="N/A", confirmed_by=admin.id, confirmed_at=_utc_now_naive(), notes="Paid before an admin created the order",
    ))

    await db.commit()
    await db.refresh(order)
    await announce_new_order(order)

    return _with_payout(order)


@router.put("/orders/{order_id}/team", response_model=OrderOwnerResponse)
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
    if order.raid_run:
        raise HTTPException(409, f"This order is a seat of {order.raid_run.name}: the run says how many boosters go")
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

    return OrderOwnerResponse.model_validate(order)


@router.post("/orders/{order_id}/assign", response_model=dict)
async def assign_booster(
    order_id: UUID,
    booster_id: UUID,
    background_tasks: BackgroundTasks,
    version: OrderVersion | None = Query(None, description="Order version for optimistic concurrency control"),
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
    refuse_if_finished(order)
    await refuse_if_paid(db, order.id)

    ended_round = await give_order(db, order, booster_id, ActorType.ADMIN, admin.id)

    # Save IDs before commit to avoid MissingGreenlet on lazy-load
    ws_order_id = str(order.id)
    ws_order_number = order.order_number
    ws_customer_id = str(order.customer_id)
    ws_booster_id = str(booster_id)
    booster_name = booster.discord_username

    await log_assignment(db, order, booster, admin)

    await db.commit()

    if ended_round:
        await announce_assigned_over_roll(ended_round, background_tasks)
    await announce_booster(db, order, background_tasks, booster)

    # Fire-and-forget WebSocket notification
    try:
        await manager.notify_order_update(
            {"order_id": ws_order_id, "order_number": ws_order_number},
            ws_customer_id,
            ws_booster_id,
        )
    except Exception:
        logger.warning("WebSocket notification failed for order %s", ws_order_id, exc_info=True)

    return {"message": f"Booster {booster_name} assigned to order {ws_order_number}"}


@router.post("/orders/{order_id}/reassign", response_model=OrderDetailResponse)
async def reassign_booster(
    order_id: UUID,
    data: ReassignBoosterRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    admin: User = require_permission(MANAGE_ORDERS),
):
    """Reassign an order to a different booster.

    - Validates order is in a reassignable state: not finished
    - Marks old OrderBooster as REASSIGNED, creates new one as ACTIVE
    - What is paid starts at once with the new booster, from its first stage
    - Records transition history and audit log
    - Notifies old booster, new booster, and customer, and Discord moves the ticket
    """
    # Serialize handovers with assignment, progress updates and completion.
    result = await db.execute(
        select(Order)
        .options(
            selectinload(Order.customer),
            selectinload(Order.booster),
            selectinload(Order.service),
        )
        .where(Order.id == order_id)
        .with_for_update()
    )
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.required_boosters > 1:
        raise HTTPException(409, "Use Change Leader in the team of this order")

    # 2. Validate reassignable status
    if order.status in (OrderStatus.COMPLETED, OrderStatus.CANCELLED):
        raise HTTPException(
            status_code=400,
            detail=f"Cannot reassign order in {order.status.value} status.",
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

    # 7. Optimistic concurrency check
    if data.version is not None and order.version != data.version:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Order was modified concurrently. "
                f"Expected version {data.version}, current version is {order.version}. "
                f"Please refresh and retry."
            ),
        )

    # 8. Save old IDs before mutations (MissingGreenlet prevention)
    old_booster_id, old_booster = str(order.booster_id), order.booster
    ws_customer_id = str(order.customer_id)
    ws_order_id = str(order.id)
    ws_order_number = order.order_number
    original_status = order.status

    # 9. The handover, as in every other route
    ended_round = await give_order(db, order, data.new_booster_id, ActorType.ADMIN, admin.id, data.reason)

    # 10. Create audit log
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

    # 11. Validate the complete response before committing the handover.
    await db.flush()
    result = await db.execute(
        select(Order)
        .execution_options(populate_existing=True)
        .options(*ORDER_DETAIL)
        .where(Order.id == order_id)
    )
    refreshed_order = result.scalar_one()
    response = OrderDetailResponse.model_validate(refreshed_order)
    response.booster_discord_username = new_booster.discord_username
    response.booster_discord_avatar = new_booster.discord_avatar

    # 12. Commit, and then tell it
    await db.commit()
    if ended_round:
        await announce_assigned_over_roll(ended_round, background_tasks)
    await announce_booster(db, refreshed_order, background_tasks, new_booster, old_booster)

    # 13. WebSocket fire-and-forget after commit
    try:
        order_data = {
            "id": ws_order_id,
            "order_number": ws_order_number,
            "status": response.status.value,
            "booster_id": str(data.new_booster_id),
        }
        await manager.notify_order_update(order_data, ws_customer_id, str(data.new_booster_id))
    except Exception:
        logger.warning("WebSocket notification failed for order %s", ws_order_id, exc_info=True)

    return response


def _refuse_collected(order: Order) -> None:
    """The gold of an order that its advertiser collects goes in the ledger with who gave it, and not with one button."""
    if order.advertiser_collects:
        raise HTTPException(
            409, "Its advertiser collects the gold of this order. An admin of the payments writes down what they hand over, or closes it, in "
                 "Advertiser Payouts.",
        )


@router.post("/orders/{order_id}/confirm-payment", response_model=OrderOwnerResponse)
async def confirm_order_payment(
    order_id: UUID,
    request: Request,
    background_tasks: BackgroundTasks,
    data: ConfirmPayment | None = None,
    admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db),
):
    """Admin confirms gold payment receipt, advancing PENDING -> CONFIRMED.

    - Order must exist and be in PENDING status
    - payment_submitted_at must be set (customer has claimed payment), unless a balance covers it all
    - The admin says the code that came with the gold, or that it came without one
    - Sets gold_paid = total_gold, status = CONFIRMED
    - Creates audit log entry
    - The customer hears it (announce_status)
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
    _refuse_collected(order)
    # An order that a balance covers has no payment to claim. The checkout confirms it. One created
    # before that rule is still here with a total of 0.
    if order.payment_submitted_at is None and not order.paid_with_balance:
        raise HTTPException(status_code=400, detail="Payment has not been submitted by customer")

    await confirm_payment(db, order, admin, request.client.host if request.client else None, data or ConfirmPayment())

    order_number = order.order_number
    ws_customer_id = str(order.customer_id)
    ws_order_id = str(order.id)
    ws_booster_id = str(order.booster_id) if order.booster_id else None

    await db.flush()
    await db.refresh(order)
    response = OrderOwnerResponse.model_validate(order)

    await db.commit()
    if order.status == OrderStatus.CANCELLED:  # no seat was left for it, and the admin gives the gold back
        await announce_end(db, order, background_tasks)
    else:
        await announce_status(db, order, OrderStatus.PENDING, background_tasks)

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


@router.post("/orders/{order_id}/reject-payment", response_model=OrderOwnerResponse)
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
    - The customer hears why, and until when they can pay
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
    _refuse_collected(order)
    if order.payment_submitted_at is None:
        raise HTTPException(status_code=400, detail="Payment has not been submitted by customer")
    refuse_gold_of_ones_own(admin, order)  # whoever looks for the gold says both things: that it is there, or that it is not

    # Reject payment — clear submission, record reason
    order.payment_submitted_at = None
    order.payment_rejection_reason = data.reason
    restart_period(order)
    waited = not order.pay_to_character
    await show_one(db, order)  # one can have been added while it was marked as sent, and nobody looked for it then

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

    await db.flush()
    await db.refresh(order)
    response = OrderOwnerResponse.model_validate(order)

    await db.commit()
    await announce_refused_payment(db, order, background_tasks)
    if waited and order.pay_to_character:
        await announce_filled([order], background_tasks)  # its ticket said to wait for an admin
    try:
        await manager.notify_order_update(
            {"order_id": str(order.id), "order_number": order.order_number}, str(order.customer_id),
        )
    except Exception:
        logger.warning("WebSocket notification failed for order %s", order.id, exc_info=True)

    return response


@router.post("/orders/{order_id}/override-status", response_model=OrderOwnerResponse)
async def override_order_status(
    order_id: UUID,
    data: OverrideStatusRequest,
    request: Request,
    background_tasks: BackgroundTasks,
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
        raise HTTPException(409, "This order is for a team. Roll for its leader and start the team first")
    if data.status == OrderStatus.ROLLING:
        refuse_if_assigned(order)
    elif data.status == OrderStatus.IN_PROGRESS:
        refuse_without_booster(order)
    elif data.status == OrderStatus.PENDING and order.advertiser_collects:
        raise HTTPException(409, "If its gold has to go back, cancel the order. If the hand-over was a mistake, undo it in Transactions.")

    refuse_to_confirm_ones_own(order, data.status, admin)
    await refuse_to_cancel_ones_own(db, order, data.status, admin)

    old_status, earned = order.status, None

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
    elif order.status == OrderStatus.IN_PROGRESS:
        await hand_over(db, order, order.booster_id)
        await execute_step_transition(
            db=db, order=order, new_step=BoostStep.WAITING, actor_type=ActorType.SYSTEM, actor_id=None,
        )
    elif order.status == OrderStatus.COMPLETED:
        earned = await finish_order(db, order, ActorType.ADMIN, admin.id)
    elif order.status == OrderStatus.CANCELLED:
        await settle_cancellation(db, order, admin)
    elif order.status == OrderStatus.PENDING:
        if order.total_gold > (order.gold_paid or 0):
            order.payment_submitted_at = None  # of the payment of before: they have to send it and mark it again
        restart_period(order)
        await show_one(db, order)

    await log_order_event(
        db=db,
        action=AuditAction.OVERRIDE_STATUS,
        order=order,
        user=admin,
        details={
            "from_status": old_status.value,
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
    response = OrderOwnerResponse.model_validate(order)

    await db.commit()
    if order.status in (OrderStatus.COMPLETED, OrderStatus.CANCELLED):
        await announce_end(db, order, background_tasks, earned)
    else:
        await announce_status(db, order, old_status, background_tasks)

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
    background_tasks: BackgroundTasks,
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
        .options(*ORDER_DETAIL)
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
        earned = await finish_order(db, order, ActorType.ADMIN, admin.id)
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
    if data.decision == "complete":
        await announce_end(db, order, background_tasks, earned)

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
        .options(*ORDER_DETAIL)
        .where(Order.id == order_id)
    )
    refreshed_order = result.scalar_one()
    return OrderDetailResponse.model_validate(refreshed_order)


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


def _refuse_unless_assembling(order: Order) -> None:
    if order.assembly_status != AssemblyStatus.ASSEMBLING or order.status != OrderStatus.CONFIRMED:
        raise HTTPException(status_code=400, detail="This team is not being built now")


@router.post("/orders/{order_id}/assembly/extend-timeout")
async def extend_assembly_timeout(
    order_id: UUID,
    data: ExtendTimeoutRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db),
):
    """Give a team more time to be complete, on top of what is left."""
    result = await db.execute(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    _refuse_unless_assembling(order)
    _assembly_svc.give_time(order, data.minutes)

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
    new_timeout_at = order.assembly_timeout_at.isoformat()  # now: once it is saved, somebody can cancel the order

    await db.commit()
    await announce_team(db, order, "time", minutes=data.minutes)
    background_tasks.add_task(notify_team, ws_order_number, "time")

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
        "new_timeout_at": new_timeout_at,
    }


@router.post("/orders/{order_id}/assembly/partial-approve")
async def partial_approve_assembly(
    order_id: UUID,
    request: Request,
    background_tasks: BackgroundTasks,
    admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db),
):
    """Let a team start with the boosters it has. Its leader starts it, and all the gold is shared among them."""
    # Use separate queries: FOR UPDATE on Order, then load order_boosters separately
    result = await db.execute(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    _refuse_unless_assembling(order)
    original_required = order.required_boosters
    try:
        await _assembly_svc.settle_for_fewer(db, order)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc

    # Audit log
    await log_order_event(
        db=db,
        action=AuditAction.PARTIAL_APPROVE,
        order=order,
        user=admin,
        details={
            "original_required": original_required,
            "new_required": order.required_boosters,
            "admin_username": admin.discord_username,
        },
        ip_address=request.client.host if request.client else None,
    )

    ws_order_id = str(order.id)
    ws_order_number = order.order_number
    ws_customer_id = str(order.customer_id)

    await db.commit()
    await announce_team(db, order, "fewer")
    background_tasks.add_task(notify_team, ws_order_number, "fewer")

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
        .options(*ORDER_DETAIL)
        .where(Order.id == order_id)
    )
    refreshed_order = result.scalar_one()
    return OrderDetailResponse.model_validate(refreshed_order)
