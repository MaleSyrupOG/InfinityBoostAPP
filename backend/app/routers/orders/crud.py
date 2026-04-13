"""CRUD operations for orders: list, get, lookup, create, update, cancel, submit-payment."""
import logging

from fastapi import APIRouter, Depends, HTTPException, Query, BackgroundTasks, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import func, select, or_, update
from sqlalchemy.orm import selectinload
from uuid import UUID
from datetime import datetime, timedelta

from app.config import get_settings
from app.middleware import rate_limit_orders, _extract_client_ip
from app.database import get_db
from app.websocket import manager

from app.models.order import Order, OrderStatus, ActorType, BoostStep
from app.models.order import OrderBooster, BoosterRole, OrderBoosterStatus, AssemblyStatus
from app.models.order import _utc_now_naive
from app.services.state_machine import execute_status_transition, execute_step_transition, record_transition, TransitionType
from app.utils.code_generation import generate_payment_code
from app.models.service import Service
from app.models.user import User, UserRole
from app.models.marketing import (
    Bundle, BundleItem, Affiliate,
    CustomerLoyaltyTierConfig, normalize_customer_tier,
)
from app.schemas.order import (
    OrderCreate, OrderUpdate, OrderResponse, OrderDetailResponse, OrderListResponse,
)
from app.services.auth import get_current_user, get_booster_or_admin, has_role
from app.services.notification_service import notify_order_status_change
from app.services.order_service import generate_order_number, calculate_order_total
from app.services.assembly_service import calculate_payout_per_booster, estimate_payout_per_booster
from app.services.marketing_service import marketing_service
from app.models.audit import AuditLog, AuditAction

from app.routers.orders._helpers import (
    _process_advertiser_tier,
    _process_customer_loyalty_tier,
    _process_customer_milestones,
    notify_bot_order_created,
)
from app.services.customer_tier_service import get_customer_completed_count

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/recent-purchases", response_model=list[dict])
async def get_recent_purchases(
    db: AsyncSession = Depends(get_db),
):
    """Public endpoint: return recent completed orders with anonymized customer names.

    Returns up to 20 recent completed orders for social proof display.
    Customer names are truncated to first 3 chars + '***' for privacy.
    """
    result = await db.execute(
        select(
            Order.id,
            Order.completed_at,
            Service.name.label("service_name"),
            User.discord_username,
        )
        .join(Service, Order.service_id == Service.id)
        .join(User, Order.customer_id == User.id)
        .where(Order.status == OrderStatus.COMPLETED)
        .where(Order.service_id.isnot(None))
        .order_by(Order.completed_at.desc().nullslast())
        .limit(20)
    )
    rows = result.all()

    purchases = []
    for row in rows:
        username = row.discord_username or "User"
        anonymized = username[:3] + "***" if len(username) > 3 else username[0] + "***"
        purchases.append({
            "name": anonymized,
            "service": row.service_name,
        })
    return purchases


@router.get("/", response_model=OrderListResponse)
async def list_orders(
    status: OrderStatus | None = None,
    my_orders: bool = Query(False, description="If true, only show orders where user is the customer"),
    booster_orders: bool = Query(False, description="If true, only show orders where user is the assigned booster"),
    game_id: UUID | None = Query(None, description="Filter orders by game"),
    date_from: datetime | None = Query(None, description="Filter orders created on or after this datetime"),
    date_to: datetime | None = Query(None, description="Filter orders created on or before this datetime"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """List orders. Customers see their own, staff see all (unless my_orders/booster_orders=true)."""
    # Build shared access + filter conditions
    def _build_access_and_filters(q):
        if booster_orders:
            q = q.where(Order.booster_id == user.id)
        elif my_orders:
            q = q.where(Order.customer_id == user.id)
        elif has_role(user, "admin"):
            pass  # Admins see all
        else:
            conditions = [Order.customer_id == user.id]
            if has_role(user, "booster"):
                conditions.append(or_(
                    Order.booster_id == user.id,
                    Order.status.in_([OrderStatus.CONFIRMED, OrderStatus.ROLLING]),
                ))
            if has_role(user, "advertiser"):
                conditions.append(Order.advertiser_id == user.id)
            q = q.where(or_(*conditions))
        if status:
            q = q.where(Order.status == status)
        if date_from:
            q = q.where(Order.created_at >= date_from)
        if date_to:
            q = q.where(Order.created_at < date_to + timedelta(days=1))
        if game_id:
            q = q.where(Order.game_id == game_id)
        return q

    query = _build_access_and_filters(
        select(Order).options(
            selectinload(Order.customer),
            selectinload(Order.service),
            selectinload(Order.booster),
        )
    )

    count_result = await db.execute(
        select(func.count()).select_from(_build_access_and_filters(select(Order)).subquery())
    )
    total = count_result.scalar() or 0

    # Paginate
    query = query.order_by(Order.created_at.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    orders = result.scalars().all()

    # Build response with customer/service/booster info
    order_responses = []
    for o in orders:
        resp = OrderResponse.model_validate(o)
        if o.customer:
            resp.customer_discord_username = o.customer.discord_username
            resp.customer_discord_avatar = o.customer.discord_avatar
        if o.service:
            resp.service_name = o.service.name
        if o.booster:
            resp.booster_discord_username = o.booster.discord_username
            resp.booster_discord_avatar = o.booster.discord_avatar
        order_responses.append(resp)

    return OrderListResponse(
        orders=order_responses,
        total=total,
        page=page,
        page_size=page_size
    )


@router.get("/{order_id}", response_model=OrderDetailResponse)
async def get_order(
    order_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get order details."""
    result = await db.execute(
        select(Order)
        .options(
            selectinload(Order.customer),
            selectinload(Order.booster),
            selectinload(Order.service).selectinload(Service.options),
            selectinload(Order.service).selectinload(Service.game),
            selectinload(Order.order_boosters).selectinload(OrderBooster.booster),
        )
        .where(Order.id == order_id)
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    # Check access - role-based IDOR prevention
    if not has_role(user, "admin"):
        is_own_customer = order.customer_id == user.id
        is_own_booster = order.booster_id == user.id
        is_own_advertiser = order.advertiser_id == user.id
        is_participant = any(ob.booster_id == user.id for ob in order.order_boosters)
        if not (is_own_customer or is_own_booster or is_own_advertiser or is_participant):
            raise HTTPException(status_code=403, detail="Access denied")

    resp = OrderDetailResponse.model_validate(order)
    if order.service:
        resp.service_name = order.service.name
    if order.customer:
        resp.customer_discord_username = order.customer.discord_username
        resp.customer_discord_avatar = order.customer.discord_avatar
    if order.booster:
        resp.booster_discord_username = order.booster.discord_username
        resp.booster_discord_avatar = order.booster.discord_avatar
    return resp


@router.get("/lookup/{order_number}", response_model=OrderResponse)
async def lookup_order(
    order_number: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Lookup order by order number (authenticated users only)."""
    result = await db.execute(
        select(Order)
        .options(selectinload(Order.order_boosters))
        .where(Order.order_number == order_number.upper())
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    # Role-based access control
    if not has_role(user, "admin"):
        is_own_customer = order.customer_id == user.id
        is_own_booster = order.booster_id == user.id
        is_own_advertiser = order.advertiser_id == user.id
        is_participant = any(ob.booster_id == user.id for ob in order.order_boosters)
        if not (is_own_customer or is_own_booster or is_own_advertiser or is_participant):
            raise HTTPException(status_code=403, detail="Access denied")

    return OrderResponse.model_validate(order)


@router.post("/", response_model=OrderResponse)
async def create_order(
    data: OrderCreate,
    request: Request,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    _rl=Depends(rate_limit_orders)
):
    """Create a new order."""
    service = None
    bundle = None
    service_name = "[Custom Order]"

    # Handle bundle orders
    if data.bundle_id:
        bundle_result = await db.execute(
            select(Bundle)
            .options(selectinload(Bundle.items).selectinload(BundleItem.service))
            .where(Bundle.id == data.bundle_id)
        )
        bundle = bundle_result.scalar_one_or_none()

        if not bundle:
            raise HTTPException(status_code=404, detail="Bundle not found")

        if not bundle.is_active:
            raise HTTPException(status_code=400, detail="Bundle is not available")

        # Get bundle price for the region
        region_prices = {
            "eu": bundle.price_eu,
            "us": bundle.price_us,
            "kr": bundle.price_kr,
            "tw": bundle.price_tw,
        }
        total_gold = region_prices.get(data.region.value, bundle.price_eu)
        service_name = f"[BUNDLE] {bundle.name}"

        # Get the first service from bundle items for service_id
        if bundle.items and not data.service_id:
            data.service_id = bundle.items[0].service_id
            service = bundle.items[0].service

        # Build bundle notes
        bundle_items_list = "\n".join([
            f"- {item.quantity}x {item.service.name}" if item.service else f"- {item.quantity}x Service"
            for item in bundle.items
        ])
        bundle_note = f"[BUNDLE ORDER: {bundle.name}]\n\nIncluded services:\n{bundle_items_list}"
        if data.notes:
            data.notes = f"{bundle_note}\n\nCustomer notes: {data.notes}"
        else:
            data.notes = bundle_note

        # Atomically increment bundle purchase count to prevent race conditions
        await db.execute(
            update(Bundle).where(Bundle.id == bundle.id).values(
                times_purchased=Bundle.times_purchased + 1
            )
        )

    # Handle regular service orders
    elif data.service_id:
        result = await db.execute(
            select(Service)
            .options(selectinload(Service.options))
            .where(Service.id == data.service_id)
        )
        service = result.scalar_one_or_none()

        if not service:
            raise HTTPException(status_code=404, detail="Service not found")

        if not service.is_active:
            raise HTTPException(status_code=400, detail="Service is not available")

        # Calculate total
        try:
            total_gold = await calculate_order_total(
                service, data.region.value, data.selected_options
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        service_name = service.name
    else:
        # Custom order -- price TBD by admin
        total_gold = 0
        service_name = "[Custom Order]"

    # Validate reorder_from_id if provided (one-click reorder)
    if data.reorder_from_id:
        original_result = await db.execute(
            select(Order).where(Order.id == data.reorder_from_id)
        )
        original_order = original_result.scalar_one_or_none()
        if not original_order:
            raise HTTPException(status_code=404, detail="Original order not found")
        if original_order.customer_id != user.id:
            raise HTTPException(status_code=403, detail="Cannot reorder another customer's order")
        if original_order.status != OrderStatus.COMPLETED:
            raise HTTPException(status_code=400, detail="Can only reorder completed orders")

    # Handle affiliate balance discount
    affiliate_balance_used = 0
    if data.use_affiliate_balance:
        # Get user's affiliate record with row lock to prevent race conditions
        affiliate_result = await db.execute(
            select(Affiliate).where(Affiliate.user_id == user.id).with_for_update()
        )
        affiliate = affiliate_result.scalar_one_or_none()

        if affiliate and affiliate.available_balance > 0:
            # Determine how much to use
            if data.affiliate_balance_amount is not None:
                # Use specific amount requested (capped at available balance and order total)
                affiliate_balance_used = min(
                    data.affiliate_balance_amount,
                    affiliate.available_balance,
                    total_gold
                )
            else:
                # Use as much as possible (up to order total)
                affiliate_balance_used = min(affiliate.available_balance, total_gold)

            if affiliate_balance_used > 0:
                # Deduct from affiliate balance
                affiliate.available_balance -= affiliate_balance_used
                # Reduce order total
                total_gold -= affiliate_balance_used

    # Handle loyalty balance discount (milestone gold bonuses)
    loyalty_balance_used = 0
    if data.use_loyalty_balance and total_gold > 0:
        # Re-read user with row lock to prevent race conditions
        user_result = await db.execute(
            select(User).where(User.id == user.id).with_for_update()
        )
        fresh_user = user_result.scalar_one()
        if fresh_user.loyalty_balance and fresh_user.loyalty_balance > 0:
            loyalty_balance_used = min(fresh_user.loyalty_balance, total_gold)
            if loyalty_balance_used > 0:
                fresh_user.loyalty_balance -= loyalty_balance_used
                total_gold -= loyalty_balance_used

    # Apply loyalty tier discount (after affiliate balance, on remaining amount)
    loyalty_discount_percentage = 0
    loyalty_tier_at_creation = None
    loyalty_discount_gold = None

    if user.customer_loyalty_tier:
        tier_enum = normalize_customer_tier(user.customer_loyalty_tier)
        tier_config_result = await db.execute(
            select(CustomerLoyaltyTierConfig)
            .where(CustomerLoyaltyTierConfig.tier_level == tier_enum)
            .where(CustomerLoyaltyTierConfig.is_active == True)  # noqa: E712
        )
        config = tier_config_result.scalar_one_or_none()
        if config and config.discount_percentage > 0:
            calculated_discount = total_gold * config.discount_percentage // 100
            if calculated_discount > 0:
                loyalty_discount_percentage = config.discount_percentage
                loyalty_tier_at_creation = tier_enum.value
                loyalty_discount_gold = calculated_discount
                total_gold -= loyalty_discount_gold
                total_gold = max(total_gold, 0)

    # Generate order number
    order_number = await generate_order_number(db)

    # Generate unique verification code (collision-safe loop, bounded)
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

    # Determine required boosters from service configuration
    required_boosters = 1
    if service and service.default_boosters_required > 1:
        required_boosters = service.default_boosters_required

    order = Order(
        order_number=order_number,
        verification_code=verification_code,
        customer_id=user.id,
        service_id=data.service_id,
        game_id=service.game_id if service else None,
        total_gold=total_gold,
        affiliate_balance_used=affiliate_balance_used,
        loyalty_balance_used=loyalty_balance_used,
        loyalty_discount_percentage=loyalty_discount_percentage if loyalty_discount_percentage > 0 else None,
        loyalty_tier_at_creation=loyalty_tier_at_creation,
        loyalty_discount_gold=loyalty_discount_gold,
        character_name=data.character_name,
        character_realm=data.character_realm,
        character_class=data.character_class,
        faction=data.faction,
        region=data.region,
        selected_options=data.selected_options,
        notes=data.notes,
        required_boosters=required_boosters,
        reorder_from_id=data.reorder_from_id,
    )

    db.add(order)
    await db.flush()  # Populate order.id before recording transition

    # Record initial state transition
    await record_transition(
        db=db,
        order_id=order.id,
        transition_type=TransitionType.STATUS,
        from_value=None,
        to_value=OrderStatus.PENDING.value,
        actor_type=ActorType.CUSTOMER,
        actor_id=user.id,
    )

    # Audit log: record order creation in same transaction
    client_ip = _extract_client_ip(request)
    audit_entry = AuditLog(
        user_id=user.id,
        user_name=user.discord_username or str(user.id),
        user_role=user.role.value,
        action=AuditAction.ORDER_CREATED,
        resource_type="order",
        resource_id=order_number,
        resource_name=f"{order_number} - {service_name}",
        details={
            "service_id": str(data.service_id) if data.service_id else None,
            "bundle_id": str(data.bundle_id) if data.bundle_id else None,
            "character_name": data.character_name,
            "region": data.region.value,
            "total_gold": total_gold,
            **({"affiliate_balance_used": affiliate_balance_used} if affiliate_balance_used > 0 else {}),
            **({"loyalty_balance_used": loyalty_balance_used} if loyalty_balance_used > 0 else {}),
            **({"loyalty_discount_percentage": loyalty_discount_percentage, "loyalty_tier": loyalty_tier_at_creation, "loyalty_discount_gold": loyalty_discount_gold} if loyalty_discount_gold else {}),
            **({"reorder_from": str(data.reorder_from_id)} if data.reorder_from_id else {}),
        },
        ip_address=client_ip,
        user_agent=request.headers.get("user-agent", "")[:500],
    )
    db.add(audit_entry)

    await db.commit()
    await db.refresh(order)

    # Track referral if code provided (links customer to affiliate)
    if data.referral_code:
        await marketing_service.track_referral(
            db=db,
            affiliate_code=data.referral_code,
            referred_user_id=user.id,
            source="order_checkout"
        )

    # Notify bot to create payment ticket (if user has discord_id)
    if user.discord_id:
        background_tasks.add_task(
            notify_bot_order_created,
            order.order_number,
            user.discord_id,
            service_name,
            total_gold,
            data.character_name,
            data.character_realm,
            data.region.value,
            order.verification_code,
        )

    return OrderResponse.model_validate(order)


@router.post("/{order_id}/submit-payment", response_model=OrderResponse)
async def submit_payment(
    order_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Mark an order's gold payment as submitted by the customer.

    The order must belong to the current user, be in PENDING status,
    and not already have payment_submitted_at set.
    Sets payment_submitted_at to current UTC time; keeps status PENDING.
    """
    result = await db.execute(select(Order).where(Order.id == order_id))
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.customer_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized")
    if order.status != OrderStatus.PENDING:
        raise HTTPException(status_code=400, detail="Order is not in pending status")
    if order.payment_submitted_at is not None:
        raise HTTPException(status_code=409, detail="Payment already marked as submitted")

    order.payment_submitted_at = _utc_now_naive()
    order.payment_rejection_reason = None  # Clear any previous rejection on resubmission
    await db.commit()
    await db.refresh(order)

    return OrderResponse.model_validate(order)


@router.post("/{order_id}/cancel", response_model=OrderResponse)
async def cancel_order(
    order_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Cancel a pending order.

    Only the order's customer can cancel, and only while the order is in PENDING status.
    Records a transition history entry, sends notifications, and returns the updated order.
    """
    result = await db.execute(select(Order).where(Order.id == order_id))
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.customer_id != current_user.id:
        raise HTTPException(status_code=403, detail="You can only cancel your own orders")
    if order.status != OrderStatus.PENDING:
        raise HTTPException(
            status_code=400,
            detail="Only pending orders can be cancelled",
        )

    # Save IDs to local vars BEFORE commit (MissingGreenlet prevention)
    ws_customer_id = str(order.customer_id)
    ws_booster_id = str(order.booster_id) if order.booster_id else None
    ws_order_id = str(order.id)
    ws_order_number = order.order_number

    await execute_status_transition(
        db, order, OrderStatus.CANCELLED, ActorType.CUSTOMER, current_user.id
    )

    # Refund affiliate balance if any was used on this order
    if order.affiliate_balance_used and order.affiliate_balance_used > 0:
        affiliate_result = await db.execute(
            select(Affiliate).where(Affiliate.user_id == order.customer_id).with_for_update()
        )
        affiliate = affiliate_result.scalar_one_or_none()
        if affiliate:
            affiliate.available_balance += order.affiliate_balance_used
            from app.services.audit_service import log_audit_event
            await log_audit_event(
                db,
                action=AuditAction.REFUND_ISSUED,
                user_id=str(current_user.id),
                user_name=current_user.discord_username,
                user_role=current_user.role.value if current_user.role else None,
                resource_type="order",
                resource_id=str(order.id),
                resource_name=order.order_number,
                details={
                    "type": "affiliate_balance_refund",
                    "refunded_gold": order.affiliate_balance_used,
                    "new_affiliate_balance": affiliate.available_balance,
                },
            )

    # Refund loyalty balance (milestone gold) if any was used on this order
    if order.loyalty_balance_used and order.loyalty_balance_used > 0:
        customer_result = await db.execute(
            select(User).where(User.id == order.customer_id).with_for_update()
        )
        customer = customer_result.scalar_one_or_none()
        if customer:
            customer.loyalty_balance += order.loyalty_balance_used
            from app.services.audit_service import log_audit_event
            await log_audit_event(
                db,
                action=AuditAction.REFUND_ISSUED,
                user_id=str(current_user.id),
                user_name=current_user.discord_username,
                user_role=current_user.role.value if current_user.role else None,
                resource_type="order",
                resource_id=str(order.id),
                resource_name=order.order_number,
                details={
                    "type": "loyalty_balance_refund",
                    "refunded_gold": order.loyalty_balance_used,
                    "new_loyalty_balance": customer.loyalty_balance,
                },
            )

    # Reverse affiliate commission if any
    await marketing_service.reverse_affiliate_commission(db, order.id)

    # Notify BEFORE commit -- creates DB notification records via flush()
    await notify_order_status_change(db, order, OrderStatus.PENDING, OrderStatus.CANCELLED)

    await db.commit()

    # WebSocket order_update for TanStack Query cache invalidation (fire-and-forget)
    try:
        order_data = {
            "id": ws_order_id,
            "order_number": ws_order_number,
            "status": "cancelled",
        }
        await manager.notify_order_update(order_data, ws_customer_id, ws_booster_id)
    except Exception:
        logger.debug("WebSocket notification failed for cancelled order %s", ws_order_id, exc_info=True)

    await db.refresh(order)
    return OrderResponse.model_validate(order)


@router.patch("/{order_id}", response_model=OrderResponse)
async def update_order(
    order_id: UUID,
    data: OrderUpdate,
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Update order status or assignment (staff only)."""
    result = await db.execute(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    # Booster can only update orders assigned to them
    if has_role(user, "booster") and not has_role(user, "admin") and order.booster_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied")

    # Update fields
    if data.status is not None:
        # Guard: prevent completing an already-completed order (would double-count gold)
        if data.status == OrderStatus.COMPLETED and order.status == OrderStatus.COMPLETED:
            raise HTTPException(status_code=400, detail="Order is already completed")

        actor_type = ActorType.ADMIN if has_role(user, "admin") else ActorType.BOOSTER
        await execute_status_transition(
            db=db,
            order=order,
            new_status=data.status,
            actor_type=actor_type,
            actor_id=user.id,
            expected_version=order.version,
        )
        # Auto-initialize tracking step when entering IN_PROGRESS
        if data.status == OrderStatus.IN_PROGRESS and order.current_step is None:
            await execute_step_transition(
                db=db,
                order=order,
                new_step=BoostStep.WAITING,
                actor_type=ActorType.SYSTEM,
                actor_id=None,
            )
        if data.status == OrderStatus.COMPLETED:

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

            # Process affiliate commission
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

        if data.status == OrderStatus.CANCELLED:
            # Refund affiliate balance
            if order.affiliate_balance_used and order.affiliate_balance_used > 0:
                aff_result = await db.execute(
                    select(Affiliate).where(Affiliate.user_id == order.customer_id).with_for_update()
                )
                aff = aff_result.scalar_one_or_none()
                if aff:
                    aff.available_balance += order.affiliate_balance_used
                    from app.services.audit_service import log_audit_event
                    await log_audit_event(
                        db,
                        action=AuditAction.REFUND_ISSUED,
                        user_id=str(user.id),
                        user_name=user.discord_username,
                        user_role=user.role.value if user.role else None,
                        resource_type="order",
                        resource_id=str(order.id),
                        resource_name=order.order_number,
                        details={
                            "type": "affiliate_balance_refund",
                            "refunded_gold": order.affiliate_balance_used,
                            "new_affiliate_balance": aff.available_balance,
                        },
                    )

            # Refund loyalty balance (milestone gold)
            if order.loyalty_balance_used and order.loyalty_balance_used > 0:
                cust_result = await db.execute(
                    select(User).where(User.id == order.customer_id).with_for_update()
                )
                cust = cust_result.scalar_one_or_none()
                if cust:
                    cust.loyalty_balance += order.loyalty_balance_used
                    from app.services.audit_service import log_audit_event
                    await log_audit_event(
                        db,
                        action=AuditAction.REFUND_ISSUED,
                        user_id=str(user.id),
                        user_name=user.discord_username,
                        user_role=user.role.value if user.role else None,
                        resource_type="order",
                        resource_id=str(order.id),
                        resource_name=order.order_number,
                        details={
                            "type": "loyalty_balance_refund",
                            "refunded_gold": order.loyalty_balance_used,
                            "new_loyalty_balance": cust.loyalty_balance,
                        },
                    )

            # Reverse affiliate commission if any
            await marketing_service.reverse_affiliate_commission(db, order.id)

    if data.booster_id is not None and has_role(user, "admin"):
        order.booster_id = data.booster_id

        # Dual-write: create OrderBooster record for lead
        order_booster = OrderBooster(
            order_id=order.id,
            booster_id=data.booster_id,
            role=BoosterRole.LEAD,
            status=OrderBoosterStatus.ACTIVE,
            invited_at=_utc_now_naive(),
            accepted_at=_utc_now_naive(),
        )
        db.add(order_booster)

        # Set assembly state for multi-booster orders
        if order.required_boosters > 1 and order.assembly_status is None:
            order.assembly_status = AssemblyStatus.ASSEMBLING

    if data.notes is not None:
        order.notes = data.notes

    if data.discord_channel_id is not None:
        order.discord_channel_id = data.discord_channel_id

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
