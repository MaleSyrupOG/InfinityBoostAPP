import asyncio
import logging

from pydantic import BaseModel, Field
from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, or_, func, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload
from uuid import UUID
from datetime import datetime, timedelta, timezone
import httpx

logger = logging.getLogger(__name__)

from app.config import get_settings
from app.database import get_db
from app.middleware import rate_limit_admin_mutations, _extract_client_ip
from app.models.user import User, UserRole
from app.models.order import Order, OrderStatus, ActorType, BoostStep
from app.models.order import OrderBooster, BoosterRole, OrderBoosterStatus, AssemblyStatus, PaymentStatus
from app.models.order import _utc_now_naive
from app.models.transaction import Transaction, TransactionType
from app.models.service import Service, ServiceCategory
from app.models.customer import Review
from app.models.audit import AuditLog, AuditAction
from app.schemas.user import UserResponse, AdminUserUpdate
from app.schemas.transaction import TransactionCreate, TransactionResponse
from app.schemas.order import OrderBoosterListResponse, OrderBoosterResponse, AssemblyApproveRequest, AssemblyStateResponse, RoleSlotInfo, SlotBoosterInfo, OrderResponse, OrderDetailResponse, RejectPaymentRequest, OverrideStatusRequest, ReassignBoosterRequest, PartialCompletionReviewRequest, AdminOrderCreate, AdminOrderResponse, ExtendTimeoutRequest
from app.services.auth import get_admin_user, has_role
from app.permissions import require_permission, MANAGE_ORDERS, MANAGE_PAYMENTS, MANAGE_USERS, MANAGE_TIERS, MANAGE_SYSTEM
from app.services.state_machine import execute_status_transition, execute_step_transition, record_transition
from app.models.order import TransitionType
from app.services.order_service import get_order_stats, generate_order_number
from app.utils.code_generation import generate_payment_code
from app.services.marketing_service import marketing_service
from app.services.notification_service import notify_gift_card_delivered, notify_order_status_change, notify_booster_assigned
from app.services.audit_service import log_order_event, log_audit_event
from app.services.assembly_service import AssemblyService, assembly_service as _assembly_svc, ASSEMBLY_TIMEOUT_MINUTES, estimate_payout_per_booster
from app.websocket import manager

_settings = get_settings()
BOT_WEBHOOK_URL = _settings.bot_webhook_url

router = APIRouter(
    prefix="/admin",
    tags=["Admin"],
)


@router.get("/stats")
async def get_stats(
    admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db)
):
    """Get dashboard statistics."""
    return await get_order_stats(db)


@router.get("/users", response_model=list[UserResponse])
async def list_users(
    role: UserRole | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    admin: User = require_permission(MANAGE_USERS),
    db: AsyncSession = Depends(get_db)
):
    """List all users."""
    query = select(User)
    if role:
        query = query.where(User.roles.contains([role]))
    query = query.order_by(User.created_at.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    users = result.scalars().all()

    return [UserResponse.model_validate(u) for u in users]


@router.patch("/users/{user_id}", response_model=UserResponse)
async def update_user(
    user_id: UUID,
    data: AdminUserUpdate,
    background_tasks: BackgroundTasks,
    admin: User = require_permission(MANAGE_USERS),
    db: AsyncSession = Depends(get_db)
):
    """Update user role or details (admin only)."""
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    _ADMIN_USER_ALLOWED_FIELDS = {
        "battle_tag", "email", "is_available", "is_banned",
        "ban_reason", "email_order_updates",
        "email_marketing", "wow_roles",
    }  # advertiser_tier excluded: use /admin/tiers/override/{user_id} for audited tier changes
    update_data = data.model_dump(exclude_unset=True)

    old_roles = list(user.roles or [])
    for field, value in update_data.items():
        if field in _ADMIN_USER_ALLOWED_FIELDS:
            setattr(user, field, value)

    # Handle roles update: accept `roles` array (preferred) or legacy `role` string
    from app.models.user import compute_primary_role, build_roles_from_single
    if "roles" in update_data:
        user.roles = update_data["roles"]
        user.role = compute_primary_role(user.roles)
    elif "role" in update_data:
        user.roles = build_roles_from_single(update_data["role"])
        user.role = compute_primary_role(user.roles)

    await db.commit()
    await db.refresh(user)

    # Discord role sync when roles change — extract vars before task to avoid MissingGreenlet
    new_roles = list(user.roles or [])
    _discord_id = user.discord_id
    _discord_username = user.discord_username
    _bot_url = get_settings().bot_webhook_url
    if set(new_roles) != set(old_roles) and _bot_url:
        async def _sync_discord_roles():
            try:
                _s = get_settings()
                async with httpx.AsyncClient() as client:
                    await client.post(
                        f"{_s.bot_webhook_url}/webhook/role-change",
                        json={
                            "discord_id": _discord_id,
                            "old_roles": old_roles,
                            "new_roles": new_roles,
                        },
                        headers={"X-Bot-Key": _s.bot_api_key},
                        timeout=10.0,
                    )
            except Exception:
                logger.warning("Discord role sync failed for user %s", _discord_username, exc_info=True)

        background_tasks.add_task(_sync_discord_roles)

    return UserResponse.model_validate(user)


class UpdatePermissionsRequest(BaseModel):
    permissions: list[str] = Field(..., min_length=1)


@router.patch("/users/{user_id}/permissions")
async def update_admin_permissions(
    user_id: UUID,
    data: UpdatePermissionsRequest,
    admin: User = require_permission(MANAGE_USERS),
    db: AsyncSession = Depends(get_db),
):
    """Update an admin user's granular permissions. Only superadmins can do this."""
    from app.permissions import SUPERADMIN, ALL_PERMISSIONS

    # Only superadmins can modify permissions
    admin_perms = admin.admin_permissions or []
    if SUPERADMIN not in admin_perms:
        raise HTTPException(status_code=403, detail="Only superadmins can modify permissions")

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if not has_role(user, "admin"):
        raise HTTPException(status_code=400, detail="User is not an admin")
    if user.id == admin.id:
        raise HTTPException(status_code=400, detail="Cannot modify your own permissions")

    # Validate all permissions are known
    valid = set(ALL_PERMISSIONS + [SUPERADMIN])
    for p in data.permissions:
        if p not in valid:
            raise HTTPException(status_code=400, detail=f"Unknown permission: {p}")

    old_permissions = list(user.admin_permissions or [])
    user.admin_permissions = data.permissions
    await db.commit()

    # Audit log: permission changes are security-sensitive and must be tracked
    from app.services.audit_service import log_audit_event
    from app.models.audit import AuditAction
    await log_audit_event(
        db,
        action=AuditAction.ADMIN_SETTING_CHANGED,
        user=admin,
        resource_type="admin_permissions",
        resource_id=str(user.id),
        resource_name=user.discord_username,
        details={
            "old_permissions": old_permissions,
            "new_permissions": data.permissions,
            "target_user": str(user.id),
        },
    )
    await db.commit()

    return {"message": "Permissions updated", "permissions": data.permissions}


@router.get("/boosters", response_model=list[UserResponse])
async def list_boosters(
    available_only: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db)
):
    """List all boosters and admins (who can also be assigned to orders)."""
    query = select(User).where(
        or_(
            User.roles.contains(["booster"]),
            User.roles.contains(["admin"]),
        )
    )
    if available_only:
        query = query.where(User.is_available == True)

    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    boosters = result.scalars().all()

    return [UserResponse.model_validate(b) for b in boosters]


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
        select(Order).options(selectinload(Order.service)).where(Order.id == order_id)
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
            detail="Cannot assign booster who is also the advertiser on this order (self-referral)"
        )

    # Prevent customer from boosting their own order
    if order.customer_id and order.customer_id == booster_id:
        raise HTTPException(
            status_code=400,
            detail="Cannot assign the customer as booster on their own order"
        )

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

    # Conditional status transition based on booster count
    if order.status == OrderStatus.CONFIRMED:
        if order.required_boosters > 1:
            await AssemblyService().begin_assembly(db, order)
            # Stay in CONFIRMED -- don't go to IN_PROGRESS until group ready
            order.version += 1
        else:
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
        # Non-CONFIRMED assignment (e.g., ROLLING) — still bump version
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
    from app.services.audit_service import log_audit_event
    from app.models.audit import AuditAction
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
    # 1. Load order with relationships
    result = await db.execute(
        select(Order)
        .options(
            selectinload(Order.customer),
            selectinload(Order.service),
            selectinload(Order.order_boosters),
        )
        .where(Order.id == order_id)
    )
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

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
            detail="Cannot reassign to the advertiser who sourced this order (self-referral)"
        )

    # Prevent customer from boosting their own order
    if order.customer_id and order.customer_id == data.new_booster_id:
        raise HTTPException(
            status_code=400,
            detail="Cannot reassign the customer as booster on their own order"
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
            old_booster_id,
        )
    except Exception:
        logger.warning("WebSocket notification failed for order %s", ws_order_id, exc_info=True)

    # 16. Re-query with full eager loading for response serialization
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


@router.post("/transactions", response_model=TransactionResponse)
async def record_transaction(
    data: TransactionCreate,
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db)
):
    """Record a gold payment/transaction."""
    # Get order with service info
    result = await db.execute(
        select(Order)
        .options(selectinload(Order.service))
        .where(Order.id == data.order_id)
    )
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    # Create transaction
    transaction = Transaction(
        order_id=data.order_id,
        type=data.type,
        gold_amount=data.gold_amount,
        character_received=data.character_received,
        realm_received=data.realm_received,
        confirmed_by=admin.id,
        confirmed_at=_utc_now_naive(),
        notes=data.notes
    )
    db.add(transaction)

    # Update order gold_paid
    gift_card_created = None
    if data.type == TransactionType.PAYMENT:
        order.gold_paid += data.gold_amount
        # Auto-confirm if fully paid
        if order.gold_paid >= order.total_gold and order.status == OrderStatus.PENDING:
            order.status = OrderStatus.CONFIRMED

            # Check if this is a gift card order - auto-fulfill it
            if order.service and order.service.category == ServiceCategory.GIFT_CARD:
                gift_card, error = await marketing_service.fulfill_gift_card_order(db, order.id)
                if gift_card:
                    gift_card_created = gift_card
                    # The fulfill function already marks order as completed
                else:
                    logger.warning("Failed to fulfill gift card order %s: %s", order.order_number, error)

    elif data.type == TransactionType.REFUND:
        order.gold_paid -= data.gold_amount

    await db.commit()
    await db.refresh(transaction)

    # Send gift card notification if one was created
    if gift_card_created:
        recipient_name = None
        if order.selected_options:
            recipient_name = order.selected_options.get("recipient_name")
        await notify_gift_card_delivered(
            db=db,
            user_id=order.customer_id,
            gift_card_code=gift_card_created.code,
            gift_card_value=gift_card_created.initial_value,
            order_id=order.id,
            recipient_name=recipient_name
        )

    # For payout transactions, notify booster via Discord webhook
    if data.type == TransactionType.PAYOUT and order.booster_id:
        try:
            # Get booster info
            booster_result = await db.execute(select(User).where(User.id == order.booster_id))
            booster = booster_result.scalar_one_or_none()

            # Get service name
            service_result = await db.execute(select(Service).where(Service.id == order.service_id))
            service = service_result.scalar_one_or_none()

            if booster and booster.discord_id:
                async with httpx.AsyncClient() as client:
                    await client.post(
                        f"{BOT_WEBHOOK_URL}/webhook/booster-payout",
                        json={
                            "booster_discord_id": booster.discord_id,
                            "order_number": order.order_number,
                            "gold_amount": data.gold_amount,
                            "character_received": data.character_received,
                            "realm_received": data.realm_received,
                            "service_name": service.name if service else None
                        },
                        headers={"X-Bot-Key": get_settings().bot_api_key},
                        timeout=10.0
                    )
        except httpx.HTTPError as e:
            # Don't fail the transaction if webhook fails
            logger.warning("Failed to send payout webhook: %s", e)

    return TransactionResponse.model_validate(transaction)


@router.get("/transactions", response_model=list[TransactionResponse])
async def list_transactions(
    order_id: UUID | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db)
):
    """List transactions."""
    query = select(Transaction).order_by(Transaction.created_at.desc())
    if order_id:
        query = query.where(Transaction.order_id == order_id)

    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    transactions = result.scalars().all()

    return [TransactionResponse.model_validate(t) for t in transactions]


@router.get("/booster-earnings")
async def get_booster_earnings(
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db)
):
    """Get booster earnings for in_progress and completed orders.

    Aggregates earnings from OrderBooster records (multi-booster support).
    Falls back to legacy order.booster_id calculation for historical orders
    that predate the OrderBooster table.
    """
    # Query OrderBooster records for multi-booster support
    ob_query = (
        select(OrderBooster)
        .options(
            selectinload(OrderBooster.booster),
            selectinload(OrderBooster.order).selectinload(Order.service),
        )
        .where(
            OrderBooster.status.in_([
                OrderBoosterStatus.ACTIVE,
                OrderBoosterStatus.COMPLETED,
            ])
        )
        .join(Order, OrderBooster.order_id == Order.id)
        .where(
            Order.status.in_([OrderStatus.IN_PROGRESS, OrderStatus.COMPLETED])
        )
    )
    ob_result = await db.execute(ob_query)
    order_boosters = ob_result.scalars().all()

    # Collect order IDs covered by OrderBooster records so we can find
    # legacy orders that have no OrderBooster rows
    covered_order_ids = {ob.order_id for ob in order_boosters}

    # Legacy fallback: orders with booster_id but no OrderBooster records
    legacy_query = (
        select(Order)
        .options(selectinload(Order.booster), selectinload(Order.service))
        .where(
            Order.booster_id.isnot(None),
            Order.status.in_([OrderStatus.IN_PROGRESS, OrderStatus.COMPLETED]),
            Order.id.notin_(covered_order_ids) if covered_order_ids else Order.id.isnot(None),
        )
        .order_by(Order.created_at.desc())
    )
    legacy_result = await db.execute(legacy_query)
    legacy_orders = legacy_result.scalars().all()

    # Build payout map from Transaction table
    payout_query = select(Transaction).where(Transaction.type == TransactionType.PAYOUT)
    payout_result = await db.execute(payout_query)
    payouts = payout_result.scalars().all()
    payout_map: dict[object, int] = {}
    for payout in payouts:
        if payout.order_id not in payout_map:
            payout_map[payout.order_id] = 0
        payout_map[payout.order_id] += payout.gold_amount

    earnings = []
    booster_totals: dict[str, dict] = {}

    # Process OrderBooster records (multi-booster path)
    for ob in order_boosters:
        booster = ob.booster
        order = ob.order
        if not booster or not order:
            continue

        service = order.service
        # Use stored payout_amount, fall back to estimate
        booster_earnings = ob.payout_amount or estimate_payout_per_booster(
            order.total_gold, order.required_boosters,
            get_settings().booster_earnings_rate_bp,
        )
        paid_out = payout_map.get(order.id, 0)
        # Split payout proportionally among boosters on this order
        unpaid = max(0, booster_earnings - (paid_out // max(order.required_boosters, 1)))

        booster_id_str = str(booster.id)
        if booster_id_str not in booster_totals:
            booster_totals[booster_id_str] = {
                "booster_id": booster_id_str,
                "booster_name": booster.discord_username,
                "booster_avatar": booster.discord_avatar,
                "total_earnings": 0,
                "total_paid": 0,
                "total_unpaid": 0,
                "order_count": 0,
                "unpaid_order_ids": [],
            }
        booster_totals[booster_id_str]["total_earnings"] += booster_earnings
        booster_totals[booster_id_str]["total_paid"] += booster_earnings - unpaid
        booster_totals[booster_id_str]["total_unpaid"] += unpaid
        booster_totals[booster_id_str]["order_count"] += 1
        if unpaid > 0:
            booster_totals[booster_id_str]["unpaid_order_ids"].append(str(order.id))

        earnings.append({
            "order_id": str(order.id),
            "order_booster_id": str(ob.id),
            "order_number": order.order_number,
            "status": order.status.value,
            "service_name": service.name if service else "Unknown",
            "booster_id": booster_id_str,
            "booster_name": booster.discord_username,
            "booster_avatar": booster.discord_avatar,
            "gold_paid": order.gold_paid,
            "booster_earnings": booster_earnings,
            "paid_out": booster_earnings - unpaid,
            "unpaid": unpaid,
            "payment_status": ob.payment_status.value,
            "required_boosters": order.required_boosters,
            "created_at": order.created_at.isoformat(),
            "completed_at": order.completed_at.isoformat() if order.completed_at else None,
        })

    # Process legacy orders (single-booster, no OrderBooster records)
    for order in legacy_orders:
        booster = order.booster
        if not booster:
            continue

        service = order.service
        booster_earnings = estimate_payout_per_booster(order.gold_paid, 1, get_settings().booster_earnings_rate_bp)
        paid_out = payout_map.get(order.id, 0)
        unpaid = booster_earnings - paid_out

        booster_id_str = str(booster.id)
        if booster_id_str not in booster_totals:
            booster_totals[booster_id_str] = {
                "booster_id": booster_id_str,
                "booster_name": booster.discord_username,
                "booster_avatar": booster.discord_avatar,
                "total_earnings": 0,
                "total_paid": 0,
                "total_unpaid": 0,
                "order_count": 0,
                "unpaid_order_ids": [],
            }
        booster_totals[booster_id_str]["total_earnings"] += booster_earnings
        booster_totals[booster_id_str]["total_paid"] += paid_out
        booster_totals[booster_id_str]["total_unpaid"] += unpaid
        booster_totals[booster_id_str]["order_count"] += 1
        if unpaid > 0:
            booster_totals[booster_id_str]["unpaid_order_ids"].append(str(order.id))

        earnings.append({
            "order_id": str(order.id),
            "order_booster_id": None,
            "order_number": order.order_number,
            "status": order.status.value,
            "service_name": service.name if service else "Unknown",
            "booster_id": booster_id_str,
            "booster_name": booster.discord_username,
            "booster_avatar": booster.discord_avatar,
            "gold_paid": order.gold_paid,
            "booster_earnings": booster_earnings,
            "paid_out": paid_out,
            "unpaid": unpaid,
            "payment_status": "unpaid",
            "required_boosters": 1,
            "created_at": order.created_at.isoformat(),
            "completed_at": order.completed_at.isoformat() if order.completed_at else None,
        })

    return {
        "orders": earnings,
        "booster_totals": list(booster_totals.values())
    }


@router.patch("/order-boosters/{order_booster_id}/payment-status")
async def update_booster_payment_status(
    order_booster_id: UUID,
    payment_status: str = Body(..., embed=True, max_length=20),
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db)
):
    """Mark an individual order booster as PAID or UNPAID."""
    result = await db.execute(
        select(OrderBooster).where(OrderBooster.id == order_booster_id)
    )
    ob = result.scalar_one_or_none()
    if not ob:
        raise HTTPException(status_code=404, detail="Order booster not found")

    try:
        ob.payment_status = PaymentStatus(payment_status.lower())
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid payment status. Valid values: {[s.value for s in PaymentStatus]}"
        )

    await db.commit()
    return {"id": str(ob.id), "payment_status": ob.payment_status.value}


@router.post("/orders/{order_id}/pay-all")
async def pay_all_boosters(
    order_id: UUID,
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db)
):
    """Mark all active/completed boosters in an order as PAID."""
    result = await db.execute(
        select(Order).where(Order.id == order_id)
    )
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    update_result = await db.execute(
        update(OrderBooster)
        .where(
            OrderBooster.order_id == order_id,
            OrderBooster.status.in_([
                OrderBoosterStatus.ACTIVE,
                OrderBoosterStatus.COMPLETED,
            ]),
            OrderBooster.payment_status == PaymentStatus.UNPAID,
        )
        .values(payment_status=PaymentStatus.PAID)
    )
    await db.commit()

    return {
        "order_id": str(order_id),
        "boosters_paid": update_result.rowcount,
    }


@router.get("/advertiser-earnings")
async def get_advertiser_earnings(
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db)
):
    """Get advertiser earnings for orders with advertisers assigned."""
    # Get all orders with advertisers assigned - EAGER LOAD advertiser and service
    query = select(Order).options(
        selectinload(Order.advertiser),
        selectinload(Order.service)
    ).where(
        Order.advertiser_id.isnot(None),
        Order.status.in_([OrderStatus.IN_PROGRESS, OrderStatus.COMPLETED])
    ).order_by(Order.created_at.desc())

    result = await db.execute(query)
    orders = result.scalars().all()

    # Get all advertiser payments to calculate paid amounts
    from app.models.advertiser_payment import AdvertiserPayment, AdvertiserPaymentStatus
    payment_query = select(AdvertiserPayment).where(
        AdvertiserPayment.status == AdvertiserPaymentStatus.CONFIRMED.value
    )
    payment_result = await db.execute(payment_query)
    payments = payment_result.scalars().all()

    # Create a map of advertiser_id -> total paid
    paid_map = {}
    for payment in payments:
        if payment.advertiser_id not in paid_map:
            paid_map[payment.advertiser_id] = 0
        paid_map[payment.advertiser_id] += payment.amount

    # Build response with advertiser earnings
    earnings = []
    advertiser_totals = {}  # Track totals by advertiser

    for order in orders:
        advertiser = order.advertiser  # Already loaded via selectinload
        if not advertiser:
            continue

        service = order.service  # Already loaded via selectinload

        # Calculate earnings using snapshot rate (completed) or current tier rate (pending)
        from app.models.marketing import get_advertiser_rate
        if order.status == OrderStatus.COMPLETED and order.commission_rate_at_completion is not None:
            rate = order.commission_rate_at_completion
        else:
            rate = get_advertiser_rate(advertiser.advertiser_tier)
        advertiser_earnings = int(order.gold_paid * rate)

        # Track totals by advertiser
        if str(advertiser.id) not in advertiser_totals:
            advertiser_totals[str(advertiser.id)] = {
                "id": str(advertiser.id),
                "discord_username": advertiser.discord_username,
                "discord_avatar": advertiser.discord_avatar,
                "advertiser_tier": advertiser.advertiser_tier.value,
                "total_earnings": 0,
                "total_paid": paid_map.get(advertiser.id, 0),
                "unpaid": 0,
                "completed_orders": 0,
                "in_progress_orders": 0,
                "unpaid_order_ids": [],
            }

        advertiser_totals[str(advertiser.id)]["total_earnings"] += advertiser_earnings

        if order.status == OrderStatus.COMPLETED:
            advertiser_totals[str(advertiser.id)]["completed_orders"] += 1
            advertiser_totals[str(advertiser.id)]["unpaid_order_ids"].append(str(order.id))
        else:
            advertiser_totals[str(advertiser.id)]["in_progress_orders"] += 1

        earnings.append({
            "order_id": str(order.id),
            "order_number": order.order_number,
            "status": order.status.value,
            "service_name": service.name if service else "[Custom]",
            "advertiser_id": str(advertiser.id),
            "advertiser_name": advertiser.discord_username,
            "gold_paid": order.gold_paid,
            "commission_rate": rate,
            "advertiser_earnings": advertiser_earnings,
            "created_at": order.created_at.isoformat(),
            "completed_at": order.completed_at.isoformat() if order.completed_at else None,
        })

    # Calculate unpaid for each advertiser
    for adv_id, totals in advertiser_totals.items():
        totals["unpaid"] = max(0, totals["total_earnings"] - totals["total_paid"])

    return {
        "orders": earnings,
        "advertisers": list(advertiser_totals.values())
    }


@router.get("/reviews")
async def list_all_reviews(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db)
):
    """List all customer reviews with detailed ratings (admin only)."""
    # EAGER LOAD all relationships to avoid N+1 queries
    query = select(Review).options(
        selectinload(Review.customer),
        selectinload(Review.booster),
        selectinload(Review.order).selectinload(Order.service)
    ).order_by(Review.created_at.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)
    result = await db.execute(query)
    reviews = result.scalars().all()

    review_list = []
    for review in reviews:
        # All data already loaded via selectinload - no extra queries!
        customer = review.customer
        booster = review.booster
        order = review.order
        service = order.service if order else None

        review_list.append({
            "id": str(review.id),
            "order_id": str(review.order_id),
            "order_number": order.order_number if order else None,
            "customer_id": str(review.customer_id),
            "customer_name": customer.discord_username if customer else "Unknown",
            "customer_avatar": customer.discord_avatar if customer else None,
            "booster_id": str(review.booster_id) if review.booster_id else None,
            "booster_name": booster.discord_username if booster else None,
            "booster_avatar": booster.discord_avatar if booster else None,
            "service_name": service.name if service else "Unknown",
            "rating": review.rating,
            "communication_rating": review.communication_rating,
            "speed_rating": review.speed_rating,
            "skill_rating": review.skill_rating,
            "would_recommend": review.would_recommend,
            "comment": review.comment,
            "is_public": review.is_public,
            "created_at": review.created_at.isoformat(),
            "updated_at": review.updated_at.isoformat() if review.updated_at else None,
        })

    # Calculate stats
    total_reviews = len(review_list)
    avg_rating = sum(r["rating"] for r in review_list) / total_reviews if total_reviews > 0 else 0
    avg_communication = sum(r["communication_rating"] for r in review_list if r["communication_rating"]) / len([r for r in review_list if r["communication_rating"]]) if any(r["communication_rating"] for r in review_list) else 0
    avg_speed = sum(r["speed_rating"] for r in review_list if r["speed_rating"]) / len([r for r in review_list if r["speed_rating"]]) if any(r["speed_rating"] for r in review_list) else 0
    avg_skill = sum(r["skill_rating"] for r in review_list if r["skill_rating"]) / len([r for r in review_list if r["skill_rating"]]) if any(r["skill_rating"] for r in review_list) else 0
    recommend_rate = len([r for r in review_list if r["would_recommend"]]) / len([r for r in review_list if r["would_recommend"] is not None]) * 100 if any(r["would_recommend"] is not None for r in review_list) else 0

    # Rating distribution
    rating_distribution = {1: 0, 2: 0, 3: 0, 4: 0, 5: 0}
    for r in review_list:
        rating_distribution[r["rating"]] = rating_distribution.get(r["rating"], 0) + 1

    return {
        "reviews": review_list,
        "stats": {
            "total_reviews": total_reviews,
            "average_rating": round(avg_rating, 2),
            "average_communication": round(avg_communication, 2),
            "average_speed": round(avg_speed, 2),
            "average_skill": round(avg_skill, 2),
            "recommend_rate": round(recommend_rate, 1),
            "rating_distribution": rating_distribution,
        }
    }


@router.post("/users/{user_id}/ban")
async def ban_user(
    user_id: UUID,
    ban: bool = True,
    reason: str | None = Query(None, max_length=500),
    admin: User = require_permission(MANAGE_USERS),
    db: AsyncSession = Depends(get_db)
):
    """Ban or unban a user. Also bans/unbans from Discord server."""
    if str(user_id) == str(admin.id):
        raise HTTPException(status_code=400, detail="Cannot ban yourself")

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    if has_role(user, "admin"):
        raise HTTPException(status_code=400, detail="Cannot ban an admin")

    user.is_banned = ban
    user.ban_reason = reason if ban else None

    await db.commit()

    # Send webhook to Discord bot to ban/unban from server
    try:
        async with httpx.AsyncClient() as client:
            await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/user-ban",
                json={
                    "discord_id": user.discord_id,
                    "discord_username": user.discord_username,
                    "ban": ban,
                    "reason": reason or f"{'Banned' if ban else 'Unbanned'} via web admin panel"
                },
                headers={"X-Bot-Key": get_settings().bot_api_key},
                timeout=10.0
            )
    except httpx.HTTPError as e:
        # Don't fail the operation if webhook fails
        logger.warning("Failed to send ban webhook to Discord: %s", e)

    action = "banned" if ban else "unbanned"
    return {"message": f"User {user.discord_username} has been {action} (webapp + Discord)"}


@router.delete("/users/{user_id}")
async def delete_user(
    user_id: UUID,
    admin: User = require_permission(MANAGE_USERS),
    db: AsyncSession = Depends(get_db)
):
    """Delete a user (admin only). Cannot delete admins or users with orders. Also kicks from Discord."""
    if str(user_id) == str(admin.id):
        raise HTTPException(status_code=400, detail="Cannot delete yourself")

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    if has_role(user, "admin"):
        raise HTTPException(status_code=400, detail="Cannot delete an admin")

    # Check if user has orders
    order_count = await db.execute(
        select(Order).where(
            or_(Order.customer_id == user_id, Order.booster_id == user_id)
        ).limit(1)
    )
    if order_count.scalar_one_or_none():
        raise HTTPException(
            status_code=400,
            detail="Cannot delete user with order history. Ban them instead."
        )

    # Save user info before deletion for webhook
    discord_id = user.discord_id
    discord_username = user.discord_username

    await db.delete(user)
    await db.commit()

    # Send webhook to Discord bot to kick from server
    try:
        async with httpx.AsyncClient() as client:
            await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/user-kick",
                json={
                    "discord_id": discord_id,
                    "discord_username": discord_username,
                    "reason": "User deleted via web admin panel"
                },
                headers={"X-Bot-Key": get_settings().bot_api_key},
                timeout=10.0
            )
    except httpx.HTTPError as e:
        # Don't fail the operation if webhook fails
        logger.warning("Failed to send kick webhook to Discord: %s", e)

    return {"message": f"User {discord_username} has been deleted and kicked from Discord"}


@router.post("/orders/{order_id}/assembly/approve")
async def approve_assembly(
    order_id: UUID,
    admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db)
):
    """Approve an assembled group and start the multi-booster order."""
    result = await db.execute(select(Order).where(Order.id == order_id))
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.assembly_status != AssemblyStatus.READY:
        raise HTTPException(
            status_code=400,
            detail="Order assembly_status is not READY"
        )

    service = AssemblyService()
    if not await service.check_group_ready(db, order):
        raise HTTPException(
            status_code=400,
            detail=(
                "Group is not full: not all required booster slots are filled. "
                f"Check /admin/orders/{order_id}/boosters for current status."
            )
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
    db: AsyncSession = Depends(get_db)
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


async def _notify_bot_payment_confirmed(
    customer_discord_id: str,
    order_number: str,
    gold_amount: int,
    service_name: str | None,
) -> None:
    """Fire-and-forget: notify bot that admin confirmed a payment."""
    try:
        async with httpx.AsyncClient() as client:
            await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/order-payment-confirmed",
                json={
                    "customer_discord_id": customer_discord_id,
                    "order_number": order_number,
                    "gold_amount": gold_amount,
                    "service_name": service_name,
                },
                headers={"X-Bot-Key": get_settings().bot_api_key},
                timeout=10.0,
            )
    except httpx.HTTPError as e:
        logger.warning("Failed to notify bot of payment confirmation for %s: %s", order_number, e)


async def _notify_bot_payment_rejected(
    customer_discord_id: str,
    order_number: str,
    rejection_reason: str,
    gold_amount: int,
) -> None:
    """Fire-and-forget: notify bot that admin rejected a payment."""
    try:
        async with httpx.AsyncClient() as client:
            await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/order-payment-rejected",
                json={
                    "customer_discord_id": customer_discord_id,
                    "order_number": order_number,
                    "rejection_reason": rejection_reason,
                    "gold_amount": gold_amount,
                },
                headers={"X-Bot-Key": get_settings().bot_api_key},
                timeout=10.0,
            )
    except httpx.HTTPError as e:
        logger.warning("Failed to notify bot of payment rejection for %s: %s", order_number, e)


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
            _notify_bot_payment_confirmed,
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
            _notify_bot_payment_rejected,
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
        .where(Order.id == order_id)
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.status == data.status:
        raise HTTPException(status_code=400, detail="Order is already in this status")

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
        # completed_at is set by execute_status_transition for COMPLETED transitions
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
    service = AssemblyService()
    await service.auto_transition_to_ready(db, order)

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


# ==================== TIER MANAGEMENT ====================

from pydantic import BaseModel, ConfigDict, Field
from app.models.marketing import (
    AdvertiserTier, TierChangeTrigger, TierConfig, TierHistory,
    CustomerLoyaltyTier, CustomerLoyaltyTierConfig, CustomerTierHistory, CUSTOMER_TIER_ORDER, normalize_customer_tier,
)
from app.services import tier_service
from app.services import customer_tier_service
from app.services.commission_service import format_rate_display


class TierConfigResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tier_level: AdvertiserTier
    display_name: str
    min_orders_30d: int
    min_completion_rate: float
    commission_rate_bp: int
    commission_rate_display: str
    color: str
    sort_order: int
    is_active: bool


class TierConfigUpdateRequest(BaseModel):
    min_orders_30d: int = Field(..., ge=0)
    min_completion_rate: float = Field(..., ge=0.0, le=1.0)
    commission_rate_bp: int = Field(..., gt=0)
    display_name: str | None = None
    color: str | None = None


class TierHistoryResponse(BaseModel):
    id: UUID
    user_id: UUID
    user_name: str
    old_tier: AdvertiserTier
    new_tier: AdvertiserTier
    trigger: TierChangeTrigger
    triggered_by_name: str | None
    reason: str | None
    created_at: datetime


class TierOverrideRequest(BaseModel):
    new_tier: AdvertiserTier
    reason: str = Field(..., min_length=1)


@router.get("/tiers", response_model=list[TierConfigResponse])
async def get_tier_configs(
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """Return all active tier configurations ordered by sort_order."""
    configs = await tier_service.get_active_configs(db)
    return [TierConfigResponse.model_validate(c) for c in configs]


@router.put("/tiers/{tier_level}", response_model=TierConfigResponse)
async def update_tier_config(
    tier_level: AdvertiserTier,
    data: TierConfigUpdateRequest,
    request: Request,
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """Update thresholds and rates for a specific tier."""
    result = await db.execute(
        select(TierConfig).where(TierConfig.tier_level == tier_level)
    )
    config = result.scalar_one_or_none()
    if not config:
        raise HTTPException(status_code=404, detail=f"Tier config not found: {tier_level.value}")

    # Build config list for monotonicity validation
    all_configs = await tier_service.get_active_configs(db)
    validation_list = []
    for c in all_configs:
        if c.tier_level == tier_level:
            validation_list.append({
                "sort_order": c.sort_order,
                "min_orders_30d": data.min_orders_30d,
                "min_completion_rate": data.min_completion_rate,
            })
        else:
            validation_list.append({
                "sort_order": c.sort_order,
                "min_orders_30d": c.min_orders_30d,
                "min_completion_rate": c.min_completion_rate,
            })

    try:
        tier_service.validate_configs(validation_list)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

    config.min_orders_30d = data.min_orders_30d
    config.min_completion_rate = data.min_completion_rate
    config.commission_rate_bp = data.commission_rate_bp
    if data.display_name is not None:
        config.display_name = data.display_name
    if data.color is not None:
        config.color = data.color

    await log_audit_event(
        db=db,
        action=AuditAction.ADMIN_SETTING_CHANGED,
        user=admin,
        resource_type="tier_config",
        resource_id=str(config.id),
        resource_name=config.display_name,
        details={
            "tier_level": tier_level.value,
            "min_orders_30d": data.min_orders_30d,
            "min_completion_rate": data.min_completion_rate,
            "commission_rate_bp": data.commission_rate_bp,
        },
        ip_address=request.client.host if request.client else None,
    )

    await db.commit()

    await db.refresh(config)
    return TierConfigResponse.model_validate(config)


@router.post("/tiers/evaluate/{user_id}")
async def evaluate_advertiser_tier(
    user_id: UUID,
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """Manually evaluate an advertiser's tier based on 30-day metrics."""
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if not has_role(user, "advertiser"):
        raise HTTPException(status_code=400, detail="User is not an advertiser")

    current_tier = user.advertiser_tier
    evaluated_tier = await tier_service.evaluate_advertiser(db, user_id)

    changed = False
    if evaluated_tier != current_tier:
        await tier_service.assign_tier(
            db=db,
            user_id=user_id,
            new_tier=evaluated_tier,
            trigger=TierChangeTrigger.ADMIN_OVERRIDE,
            triggered_by_id=admin.id,
            reason="Manual tier evaluation by admin",
        )
        await db.commit()
        changed = True

    return {
        "user_id": str(user_id),
        "current_tier": current_tier.value,
        "evaluated_tier": evaluated_tier.value,
        "changed": changed,
    }


@router.post("/tiers/override/{user_id}")
async def override_advertiser_tier(
    user_id: UUID,
    data: TierOverrideRequest,
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """Override an advertiser's tier to a specific value."""
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if not has_role(user, "advertiser"):
        raise HTTPException(status_code=400, detail="User is not an advertiser")

    old_tier = user.advertiser_tier
    if data.new_tier == old_tier:
        return {
            "user_id": str(user_id),
            "old_tier": old_tier.value,
            "new_tier": data.new_tier.value,
            "changed": False,
            "reason": data.reason,
        }

    await tier_service.assign_tier(
        db=db,
        user_id=user_id,
        new_tier=data.new_tier,
        trigger=TierChangeTrigger.ADMIN_OVERRIDE,
        triggered_by_id=admin.id,
        reason=data.reason,
    )
    await db.commit()

    return {
        "user_id": str(user_id),
        "old_tier": old_tier.value,
        "new_tier": data.new_tier.value,
        "changed": True,
        "reason": data.reason,
    }


class TierHistoryPageResponse(BaseModel):
    items: list[TierHistoryResponse]
    total_count: int
    page: int
    page_size: int


@router.get("/tiers/history", response_model=TierHistoryPageResponse)
async def get_tier_history(
    user_id: UUID | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """Paginated list of tier changes. Optionally filter by user_id."""
    # Count total matching rows
    count_query = select(func.count(TierHistory.id))
    if user_id is not None:
        count_query = count_query.where(TierHistory.user_id == user_id)
    total_count = (await db.execute(count_query)).scalar() or 0

    query = (
        select(TierHistory, User.discord_username.label("user_name"))
        .join(User, TierHistory.user_id == User.id)
    )

    if user_id is not None:
        query = query.where(TierHistory.user_id == user_id)

    query = (
        query
        .order_by(TierHistory.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )

    result = await db.execute(query)
    rows = result.all()

    # For triggered_by_name, we need a separate lookup
    triggered_by_ids = {r[0].triggered_by_id for r in rows if r[0].triggered_by_id}
    triggered_by_names: dict[UUID, str] = {}
    if triggered_by_ids:
        tb_result = await db.execute(
            select(User.id, User.discord_username)
            .where(User.id.in_(triggered_by_ids))
        )
        triggered_by_names = {row.id: row.discord_username for row in tb_result.all()}

    items = []
    for history, user_name in rows:
        items.append(TierHistoryResponse(
            id=history.id,
            user_id=history.user_id,
            user_name=user_name,
            old_tier=history.old_tier,
            new_tier=history.new_tier,
            trigger=history.trigger,
            triggered_by_name=triggered_by_names.get(history.triggered_by_id),
            reason=history.reason,
            created_at=history.created_at,
        ))

    return TierHistoryPageResponse(
        items=items,
        total_count=total_count,
        page=page,
        page_size=page_size,
    )


# ==================== CUSTOMER LOYALTY TIER MANAGEMENT ====================

class LoyaltyTierConfigResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tier_level: CustomerLoyaltyTier
    display_name: str
    min_completed_orders: int
    discount_percentage: int
    color: str
    sort_order: int
    is_active: bool


class LoyaltyTierConfigUpdateRequest(BaseModel):
    min_completed_orders: int = Field(..., ge=0)
    discount_percentage: int = Field(..., ge=0, le=100)
    display_name: str | None = None
    color: str | None = None


class LoyaltyTierOverrideRequest(BaseModel):
    new_tier: CustomerLoyaltyTier
    reason: str = Field(..., min_length=1)


@router.get("/loyalty-tiers", response_model=list[LoyaltyTierConfigResponse])
async def get_loyalty_tier_configs(
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """Return all active customer loyalty tier configurations ordered by sort_order."""
    configs = await customer_tier_service.get_active_loyalty_configs(db)
    return [LoyaltyTierConfigResponse.model_validate(c) for c in configs]


@router.put("/loyalty-tiers/{tier_level}", response_model=LoyaltyTierConfigResponse)
async def update_loyalty_tier_config(
    tier_level: CustomerLoyaltyTier,
    data: LoyaltyTierConfigUpdateRequest,
    request: Request,
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """Update thresholds and discounts for a specific customer loyalty tier."""
    result = await db.execute(
        select(CustomerLoyaltyTierConfig).where(CustomerLoyaltyTierConfig.tier_level == tier_level)
    )
    config = result.scalar_one_or_none()
    if not config:
        raise HTTPException(status_code=404, detail=f"Loyalty tier config not found: {tier_level.value}")

    # Build config list for monotonicity validation
    all_configs = await customer_tier_service.get_active_loyalty_configs(db)
    validation_list = []
    for c in all_configs:
        if c.tier_level == tier_level:
            validation_list.append({
                "sort_order": c.sort_order,
                "min_completed_orders": data.min_completed_orders,
            })
        else:
            validation_list.append({
                "sort_order": c.sort_order,
                "min_completed_orders": c.min_completed_orders,
            })

    try:
        customer_tier_service.validate_loyalty_configs(validation_list)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

    config.min_completed_orders = data.min_completed_orders
    config.discount_percentage = data.discount_percentage
    if data.display_name is not None:
        config.display_name = data.display_name
    if data.color is not None:
        config.color = data.color

    await log_audit_event(
        db=db,
        action=AuditAction.ADMIN_SETTING_CHANGED,
        user=admin,
        resource_type="customer_loyalty_tier_config",
        resource_id=str(config.id),
        resource_name=config.display_name,
        details={
            "tier_level": tier_level.value,
            "min_completed_orders": data.min_completed_orders,
            "discount_percentage": data.discount_percentage,
        },
        ip_address=request.client.host if request.client else None,
    )

    await db.commit()
    await db.refresh(config)
    return LoyaltyTierConfigResponse.model_validate(config)


@router.post("/loyalty-tiers/evaluate/{user_id}")
async def evaluate_customer_loyalty_tier(
    user_id: UUID,
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """Manually evaluate a customer's loyalty tier (promote only, no demotion)."""
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    current_tier = normalize_customer_tier(user.customer_loyalty_tier)
    evaluated_tier = await customer_tier_service.evaluate_customer_loyalty(db, user_id)

    changed = False
    if CUSTOMER_TIER_ORDER.index(evaluated_tier) > CUSTOMER_TIER_ORDER.index(current_tier):
        await customer_tier_service.assign_customer_tier(
            db=db,
            user_id=user_id,
            new_tier=evaluated_tier,
            trigger=TierChangeTrigger.ADMIN_OVERRIDE,
            triggered_by_id=admin.id,
            reason="Manual loyalty tier evaluation by admin",
        )
        await db.commit()
        changed = True

    return {
        "user_id": str(user_id),
        "current_tier": current_tier.value,
        "evaluated_tier": evaluated_tier.value,
        "changed": changed,
    }


@router.post("/loyalty-tiers/override/{user_id}")
async def override_customer_loyalty_tier(
    user_id: UUID,
    data: LoyaltyTierOverrideRequest,
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """Override a customer's loyalty tier to a specific value."""
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    old_tier = normalize_customer_tier(user.customer_loyalty_tier)

    if data.new_tier == old_tier:
        return {
            "user_id": str(user_id),
            "old_tier": old_tier.value,
            "new_tier": data.new_tier.value,
            "changed": False,
            "reason": data.reason,
        }

    await customer_tier_service.assign_customer_tier(
        db=db,
        user_id=user_id,
        new_tier=data.new_tier,
        trigger=TierChangeTrigger.ADMIN_OVERRIDE,
        triggered_by_id=admin.id,
        reason=data.reason,
    )
    await db.commit()

    return {
        "user_id": str(user_id),
        "old_tier": old_tier.value,
        "new_tier": data.new_tier.value,
        "changed": True,
        "reason": data.reason,
    }


# ==================== MILESTONE CONFIG MANAGEMENT ====================

from app.models.marketing import (
    CustomerMilestone, CustomerMilestoneConfig, CustomerMilestoneAchievement,
    normalize_milestone,
)
from app.services import customer_milestone_service


class MilestoneConfigResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    milestone: str
    label: str
    order_threshold: int
    reward_type: str
    reward_value: int
    description: str | None
    icon: str | None
    is_active: bool
    retroactive: bool
    created_at: datetime
    updated_at: datetime


class MilestoneConfigUpdateRequest(BaseModel):
    label: str | None = None
    order_threshold: int | None = Field(None, ge=1)
    reward_type: str | None = None
    reward_value: int | None = Field(None, ge=0)
    description: str | None = None
    icon: str | None = None
    is_active: bool | None = None
    retroactive: bool | None = None


@router.get("/milestone-configs", response_model=list[MilestoneConfigResponse])
async def get_milestone_configs(
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """Return all customer milestone configurations (active and inactive)."""
    result = await db.execute(
        select(CustomerMilestoneConfig).order_by(CustomerMilestoneConfig.order_threshold)
    )
    configs = result.scalars().all()
    return [MilestoneConfigResponse(
        id=c.id,
        milestone=normalize_milestone(c.milestone),
        label=c.label,
        order_threshold=c.order_threshold,
        reward_type=c.reward_type,
        reward_value=c.reward_value,
        description=c.description,
        icon=c.icon,
        is_active=c.is_active,
        retroactive=c.retroactive,
        created_at=c.created_at,
        updated_at=c.updated_at,
    ) for c in configs]


@router.put("/milestone-configs/{milestone}", response_model=MilestoneConfigResponse)
async def update_milestone_config(
    milestone: CustomerMilestone,
    data: MilestoneConfigUpdateRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """Update a milestone config. If retroactive=True, retroactively awards to qualifying customers."""
    result = await db.execute(
        select(CustomerMilestoneConfig).where(CustomerMilestoneConfig.milestone == milestone)
    )
    config = result.scalar_one_or_none()
    if not config:
        raise HTTPException(status_code=404, detail=f"Milestone config not found: {milestone.value}")

    # Apply updates
    if data.label is not None:
        config.label = data.label
    if data.order_threshold is not None:
        config.order_threshold = data.order_threshold
    if data.reward_type is not None:
        config.reward_type = data.reward_type
    if data.reward_value is not None:
        config.reward_value = data.reward_value
    if data.description is not None:
        config.description = data.description
    if data.icon is not None:
        config.icon = data.icon
    if data.is_active is not None:
        config.is_active = data.is_active
    if data.retroactive is not None:
        config.retroactive = data.retroactive

    # Validate monotonicity if threshold changed
    if data.order_threshold is not None:
        all_configs_result = await db.execute(
            select(CustomerMilestoneConfig).order_by(CustomerMilestoneConfig.order_threshold)
        )
        all_configs = list(all_configs_result.scalars().all())
        validation_list = []
        for c in all_configs:
            threshold = data.order_threshold if c.milestone == milestone else c.order_threshold
            validation_list.append({"order_threshold": threshold})
        try:
            customer_milestone_service.validate_milestone_configs(validation_list)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))

    await log_audit_event(
        db=db,
        action=AuditAction.ADMIN_SETTING_CHANGED,
        user=admin,
        resource_type="customer_milestone_config",
        resource_id=str(config.id),
        resource_name=config.label,
        details={
            "milestone": milestone.value,
            "updates": data.model_dump(exclude_none=True),
        },
        ip_address=request.client.host if request.client else None,
    )

    await db.commit()
    await db.refresh(config)

    # Retroactive award if configured
    if config.retroactive:
        background_tasks.add_task(
            _retroactive_milestone_award, milestone, config.order_threshold,
            config.reward_type, config.reward_value,
        )

    return MilestoneConfigResponse(
        id=config.id,
        milestone=normalize_milestone(config.milestone),
        label=config.label,
        order_threshold=config.order_threshold,
        reward_type=config.reward_type,
        reward_value=config.reward_value,
        description=config.description,
        icon=config.icon,
        is_active=config.is_active,
        retroactive=config.retroactive,
        created_at=config.created_at,
        updated_at=config.updated_at,
    )


async def _retroactive_milestone_award(
    milestone: CustomerMilestone,
    order_threshold: int,
    reward_type: str,
    reward_value: int,
) -> None:
    """Background task: award a milestone retroactively to all qualifying customers."""
    from app.database import async_session
    try:
        async with async_session() as db:
            from app.models.order import Order, OrderStatus
            subq = (
                select(Order.customer_id, func.count(Order.id).label("cnt"))
                .where(Order.status == OrderStatus.COMPLETED)
                .group_by(Order.customer_id)
                .having(func.count(Order.id) >= order_threshold)
                .subquery()
            )
            existing = select(CustomerMilestoneAchievement.user_id).where(
                CustomerMilestoneAchievement.milestone == milestone
            )
            qualifying = await db.execute(
                select(subq.c.customer_id).where(~subq.c.customer_id.in_(existing))
            )
            user_ids = [row[0] for row in qualifying.all()]

            awarded_count = 0
            for user_id in user_ids:
                try:
                    achievement = CustomerMilestoneAchievement(
                        user_id=user_id,
                        milestone=milestone,
                        order_id=None,
                        reward_type=reward_type,
                        reward_value=reward_value,
                        reward_applied=False,
                        achieved_at=_utc_now_naive(),
                    )
                    db.add(achievement)
                    await db.flush()

                    await customer_milestone_service.apply_milestone_reward(db, achievement)

                    await log_audit_event(
                        db=db,
                        action=AuditAction.MILESTONE_ACHIEVED,
                        resource_type="user",
                        resource_id=str(user_id),
                        details={
                            "milestone": milestone.value,
                            "threshold": order_threshold,
                            "reward_type": reward_type,
                            "reward_value": reward_value,
                            "trigger": "retroactive_award",
                        },
                    )
                    awarded_count += 1
                except IntegrityError:
                    await db.rollback()
                    logger.debug("Milestone %s already awarded to user %s (concurrent award)", milestone.value, user_id)

            await db.commit()
            logger.info("Retroactive milestone award complete: %s awarded to %d customers", milestone.value, awarded_count)
    except Exception:
        logger.exception("Retroactive milestone award failed for %s", milestone.value)


# ── Walkthrough self-service endpoints ──────────────────────────────


class WalkthroughResponse(BaseModel):
    status: str
    has_seen_walkthrough: bool


@router.patch("/me/walkthrough", response_model=WalkthroughResponse)
async def mark_walkthrough_seen(
    admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
):
    """Mark the admin walkthrough as seen for the current user."""
    admin.has_seen_walkthrough = True
    await db.commit()
    return WalkthroughResponse(status="ok", has_seen_walkthrough=True)


@router.post("/me/walkthrough/reset", response_model=WalkthroughResponse)
async def reset_walkthrough(
    admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
):
    """Reset the walkthrough flag so it triggers again on next dashboard load."""
    admin.has_seen_walkthrough = False
    await db.commit()
    return WalkthroughResponse(status="ok", has_seen_walkthrough=False)
