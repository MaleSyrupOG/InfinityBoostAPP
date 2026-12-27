"""CRUD operations for orders: list, get, lookup, create, update, cancel, submit-payment."""
import logging

from fastapi import APIRouter, Depends, HTTPException, Query, BackgroundTasks, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import and_, func, select, or_, update
from sqlalchemy.orm import selectinload
from uuid import UUID
from datetime import datetime, timedelta

from app.middleware import rate_limit_orders, _extract_client_ip
from app.database import get_db
from app.routers.orders._settlement import settle_completion, settle_cancellation
from app.websocket import manager

from app.models.order import Order, OrderStatus, ActorType, BoostStep
from app.models.order import OrderBooster
from app.models.order import FORMER_BOOSTER_STATUSES, _utc_now_naive
from app.services.assembly_service import booster_order_filter, filled_team_slots
from app.services.state_machine import execute_status_transition, execute_step_transition, record_transition, TransitionType
from app.utils.code_generation import generate_payment_code
from app.models.service import Service
from app.models.user import User
from app.models.marketing import Bundle, BundleItem, Affiliate
from app.schemas.order import (
    OrderCreate, OrderUpdate, OrderResponse, OrderDetailResponse, OrderListResponse, OrderListEntry, OrderBoosterResponse,
    CheckoutOrderResponse, OrderCustomerDetail, OrderLookupResponse, OrderMemberDetail,
)
from app.services.auth import get_current_user, get_booster_or_admin, has_role
from app.services.notification_service import (
    STATUS_MESSAGES, notify_order_status_change, send_discord_notification,
)
from app.services.order_service import charge_order_total, generate_order_number, loyalty_tier_discount
from app.services.assignment_service import log_assignment, refuse_unfit_booster
from app.services.booster_payouts import refuse_if_paid
from app.services.payment_confirmation import confirm_payment
from app.services.payment_deadline import refuse_without_price
from app.services.roll_service import (
    assign_over_roll, hand_over, lead_slot, pending_invitation, refuse_if_assigned, reset_round,
)
from app.services.marketing_service import marketing_service
from app.models.audit import AuditLog, AuditAction

from app.routers.orders._helpers import (
    announce_assigned_over_roll,
    announce_new_order,
    my_share,
    notify_bot_order_created,
    tell_paid_with_balance,
)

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
            q = q.where(booster_order_filter(user.id))
        elif my_orders:
            q = q.where(Order.customer_id == user.id)
        elif has_role(user, "admin"):
            pass  # Admins see all
        else:
            conditions = [Order.customer_id == user.id]
            if has_role(user, "booster"):
                conditions.append(or_(
                    Order.booster_id == user.id,
                    and_(
                        Order.booster_id.is_(None),
                        Order.status.in_([OrderStatus.CONFIRMED, OrderStatus.ROLLING]),
                    ),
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

    include_roster = has_role(user, "admin") and not (my_orders or booster_orders)
    roster = selectinload(Order.order_boosters)
    if include_roster:
        roster = roster.selectinload(OrderBooster.booster)
    query = _build_access_and_filters(
        select(Order).options(
            selectinload(Order.customer),
            selectinload(Order.service),
            selectinload(Order.booster),
            roster,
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
        resp = OrderListEntry(**OrderResponse.model_validate(o).model_dump())
        if include_roster and o.required_boosters > 1:
            resp.order_boosters = [OrderBoosterResponse.model_validate(ob) for ob in o.order_boosters]
        if booster_orders:
            resp.my_payout = my_share(o, user.id)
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


@router.get("/{order_id}", response_model=OrderDetailResponse | OrderCustomerDetail | OrderMemberDetail)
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
    view = OrderDetailResponse
    if not has_role(user, "admin"):
        is_own_customer = order.customer_id == user.id
        view = OrderCustomerDetail if is_own_customer else OrderMemberDetail
        is_own_booster = order.booster_id == user.id
        is_own_advertiser = order.advertiser_id == user.id
        is_participant = any(
            ob.booster_id == user.id and ob.status not in FORMER_BOOSTER_STATUSES for ob in order.order_boosters
        )
        if not (is_own_customer or is_own_booster or is_own_advertiser or is_participant):
            raise HTTPException(status_code=403, detail="Access denied")

    resp = view.model_validate(order)
    resp.my_payout = my_share(order, user.id)
    if order.service:
        resp.service_name = order.service.name
    if order.customer:
        resp.customer_discord_username = order.customer.discord_username
        resp.customer_discord_avatar = order.customer.discord_avatar
    if order.booster:
        resp.booster_discord_username = order.booster.discord_username
        resp.booster_discord_avatar = order.booster.discord_avatar
    return resp


@router.get(
    "/lookup/{order_number}", response_model=CheckoutOrderResponse | OrderLookupResponse,
    response_model_exclude_none=True,
)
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
        is_participant = any(
            ob.booster_id == user.id and ob.status not in FORMER_BOOSTER_STATUSES for ob in order.order_boosters
        )
        if not (is_own_customer or is_own_booster or is_own_advertiser or is_participant):
            raise HTTPException(status_code=403, detail="Access denied")

    sees_code = order.customer_id == user.id or has_role(user, "admin")
    view = CheckoutOrderResponse if sees_code else OrderLookupResponse
    response = view.model_validate(order)
    if order.required_boosters > 1:
        response.filled_slots = filled_team_slots(order.order_boosters)
    return response


@router.post("/", response_model=CheckoutOrderResponse)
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
    sale = None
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

        # A bundle is sold as it is: the booster would read anything else in the order, which nobody paid.
        if data.selected_options:
            raise HTTPException(status_code=400, detail="A bundle has no options to choose")
        item = next((item for item in bundle.items if data.service_id in (None, item.service_id)), None)
        if data.service_id and not item:
            raise HTTPException(status_code=400, detail="This bundle does not include that service")
        if item:
            data.service_id, service = item.service_id, item.service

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

        # Calculate total, with the sale and the options
        try:
            price = await charge_order_total(
                db, service, data.region.value, data.selected_options, customer_id=user.id
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        total_gold, sale = price.total, price.sale
        service_name = service.name
    else:
        # Custom order -- price TBD by admin
        if data.selected_options:
            raise HTTPException(
                status_code=400, detail="A custom order has no options to choose. Write what you need in the notes."
            )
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

    # A sale can end, or a price change, while the customer has the order window open
    if data.expected_price is not None and data.expected_price != total_gold:
        raise HTTPException(
            status_code=409,
            detail=f"The price is now {total_gold:,}g. Please check it and order again.",
        )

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
        # Re-read user with row lock to prevent race conditions. The session already holds this
        # user: without populate_existing it keeps the balance from before the wait. key_share: see
        # settle_cancellation, which can be waiting for the sale of this order.
        user_result = await db.execute(
            select(User).where(User.id == user.id).with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        )
        fresh_user = user_result.scalar_one()
        if fresh_user.loyalty_balance and fresh_user.loyalty_balance > 0:
            loyalty_balance_used = min(fresh_user.loyalty_balance, total_gold)
            if loyalty_balance_used > 0:
                fresh_user.loyalty_balance -= loyalty_balance_used
                total_gold -= loyalty_balance_used

    # Apply loyalty tier discount (after affiliate balance, on remaining amount)
    loyalty = await loyalty_tier_discount(db, user, total_gold)
    if loyalty:
        total_gold -= loyalty.gold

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
        loyalty_discount_percentage=loyalty.percentage if loyalty else None,
        loyalty_tier_at_creation=loyalty.tier if loyalty else None,
        loyalty_discount_gold=loyalty.gold if loyalty else None,
        character_name=data.character_name,
        character_realm=data.character_realm,
        character_class=data.character_class,
        faction=data.faction,
        region=data.region,
        selected_options=data.selected_options,
        notes=data.notes,
        required_boosters=required_boosters,
        role_template_override=service.role_template if service and required_boosters > 1 else None,
        reorder_from_id=data.reorder_from_id,
        flash_sale_id=sale.id if sale else None,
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
            **({"flash_sale": sale.name} if sale else {}),
            **({"affiliate_balance_used": affiliate_balance_used} if affiliate_balance_used > 0 else {}),
            **({"loyalty_balance_used": loyalty_balance_used} if loyalty_balance_used > 0 else {}),
            **({"loyalty_discount_percentage": loyalty.percentage, "loyalty_tier": loyalty.tier, "loyalty_discount_gold": loyalty.gold} if loyalty else {}),
            **({"reorder_from": str(data.reorder_from_id)} if data.reorder_from_id else {}),
        },
        ip_address=client_ip,
        user_agent=request.headers.get("user-agent", "")[:500],
    )
    db.add(audit_entry)

    # Nothing is left to pay: the order goes on to its roll without anybody confirming it.
    if order.paid_with_balance:
        await confirm_payment(db, order, admin=None, client_ip=client_ip)

    await db.commit()
    await db.refresh(order)
    await announce_new_order(order)
    if order.paid_with_balance:
        await tell_paid_with_balance(db, order)

    # Track referral if code provided (links customer to affiliate)
    if data.referral_code:
        await marketing_service.track_referral(
            db=db,
            affiliate_code=data.referral_code,
            referred_user_id=user.id,
            source="order_checkout"
        )

    # Discord: a covered order is confirmed already, and any other one gets its payment ticket
    if user.discord_id and order.paid_with_balance:
        notice = STATUS_MESSAGES[OrderStatus.CONFIRMED]
        background_tasks.add_task(
            send_discord_notification,
            discord_id=user.discord_id,
            title=notice["title"],
            message=notice["message"].format(order_number=order.order_number),
            order_number=order.order_number,
            status=OrderStatus.CONFIRMED.value,
        )
    elif user.discord_id:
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

    return CheckoutOrderResponse.model_validate(order)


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
    # Locked: at the last second, either this counts or the deadline cancels the order, never both.
    result = await db.execute(select(Order).where(Order.id == order_id).with_for_update())
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.customer_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized")
    if order.status != OrderStatus.PENDING:
        raise HTTPException(status_code=400, detail="Order is not in pending status")
    if order.payment_submitted_at is not None:
        raise HTTPException(status_code=409, detail="Payment already marked as submitted")
    refuse_without_price(order)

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
    result = await db.execute(select(Order).where(Order.id == order_id).with_for_update())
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

    await settle_cancellation(db, order, current_user)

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
    background_tasks: BackgroundTasks,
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

    if data.booster_id is not None and has_role(user, "admin") and order.booster_id is not None:
        raise HTTPException(status_code=409, detail="A booster is already assigned. Use reassign instead.")

    if order.required_boosters > 1 and (data.booster_id or data.status == OrderStatus.IN_PROGRESS):
        raise HTTPException(409, "Group orders must use the roll and team start flow.")

    names_booster = data.booster_id is not None and has_role(user, "admin")
    if names_booster:
        booster = await db.get(User, data.booster_id)
        if not booster:
            raise HTTPException(status_code=404, detail="Booster not found")
        refuse_unfit_booster(order, booster)
        await refuse_if_paid(db, order.id)
    ended_round = None
    # "confirmed" also ends the round: with a booster in the same request, the order starts like the rest.
    if names_booster and order.status == OrderStatus.ROLLING and data.status in (
        None, OrderStatus.CONFIRMED, OrderStatus.IN_PROGRESS,
    ):
        ended_round = await assign_over_roll(db, order, data.booster_id, ActorType.ADMIN, user.id)

    # Update fields
    if data.status is not None and not ended_round:
        # Guard: prevent completing an already-completed order (would double-count gold)
        if data.status == OrderStatus.COMPLETED and order.status == OrderStatus.COMPLETED:
            raise HTTPException(status_code=400, detail="Order is already completed")
        if data.status == OrderStatus.ROLLING:
            refuse_if_assigned(order, data.booster_id)
        if data.status == OrderStatus.IN_PROGRESS and not has_role(user, "admin"):
            # The winner of a roll starts the order by accepting it: that route checks
            # the deadline, locks the payout and tells Discord. An admin may skip it.
            if await db.scalar(select(pending_invitation()[0]).where(Order.id == order.id)):
                raise HTTPException(409, "Accept the assignment to start this order")

        actor_type = ActorType.ADMIN if has_role(user, "admin") else ActorType.BOOSTER
        await execute_status_transition(
            db=db,
            order=order,
            new_status=data.status,
            actor_type=actor_type,
            actor_id=user.id,
            expected_version=order.version,
        )
        if data.status == OrderStatus.ROLLING:
            await reset_round(db, order)
        if data.status == OrderStatus.IN_PROGRESS and order.booster_id:
            await hand_over(db, order, order.booster_id)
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

            await settle_completion(db, order)
        elif data.status == OrderStatus.CANCELLED:
            await settle_cancellation(db, order, user)

    if names_booster and not ended_round:
        order.booster_id = data.booster_id

        # Dual-write: the OrderBooster record of the lead
        await lead_slot(db, order, data.booster_id, invited=False)

    if names_booster:
        await log_assignment(db, order, booster, user)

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

    return OrderResponse.model_validate(order)
