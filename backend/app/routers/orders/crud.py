"""CRUD operations for orders: list, get, lookup, create, update, cancel, submit-payment."""
import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, BackgroundTasks, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import and_, func, select, or_, update
from sqlalchemy.orm import selectinload
from uuid import UUID, uuid4

from app.middleware import rate_limit_orders, _extract_client_ip
from app.database import get_db
from app.list_pages import Direction, Search, has_text, in_order
from app.own_days import FirstDay, LastDay
from app.routers.orders._settlement import announce_end, finish_order, settle_cancellation
from app.websocket import OWED, QUEUE, ROLLS, manager

from app.models.customer_experience import OrderFavorite
from app.models.order import Order, OrderStatus, ActorType, BoostStep
from app.models.order import OrderBooster
from app.models.order import _utc_now_naive
from app.services.assembly_service import booster_order_filter, filled_team_slots, who_does_it
from app.services.state_machine import execute_status_transition, execute_step_transition, record_transition, TransitionType
from app.utils.code_generation import generate_payment_code
from app.models.service import Service
from app.models.user import User
from app.models.marketing import Bundle, BundleItem
from app.schemas.order import (
    CustomerMoney, OrderCreate, OrderUpdate, OrderResponse, OrderDetailResponse, OrderListResponse, OrderListEntry, OrderBoosterResponse,
    OrderOwnerResponse, SaidPaid,
    CheckoutOrderResponse, OrderCustomerDetail, OrderLookupResponse, OrderMemberDetail,
)
from app.permissions import MANAGE_ORDERS, has_permission, refuse_unless_can, require_permission, who_else_writes
from app.services.auth import get_current_user, has_role
from app.services.notification_service import STATUS_MESSAGES, order_page, send_discord_notification
from app.services.order_notices import announce_booster, announce_submitted_payment, everybody_in, open_payment_ticket
from app.services.order_service import (
    bundle_contents, charge_order_total, generate_order_number, given_before, pay_with_balance, refuse_another_price,
    refuse_more_requests, refuse_more_unpaid, sell_bundle, sold_as_column, team_for,
)
from app.services.assignment_service import log_assignment, refuse_if_finished, refuse_unfit_booster
from app.services.audit_service import log_order_event
from app.services.booster_payouts import refuse_if_paid
from app.services.collected_notices import announce_handed_over, announce_paid_to_advertiser
from app.services.collected_orders import say_it_was_handed_over, say_it_was_paid, say_who_collects
from app.services.dispute_refunds import given_back, gold_to_give
from app.services.operations_service import LATE, open_disputes_of, operations_service
from app.services.payment_confirmation import confirm_payment, refuse_to_cancel_ones_own, refuse_to_confirm_ones_own
from app.services.payment_deadline import refuse_without_price
from app.services.raid_prices import refuse_raids
from app.services.raid_seats import refuse_to_cancel, say_which_seat
from app.services.roll_service import (
    give_order, hand_over, lead_slot, refuse_if_assigned, refuse_without_booster, reset_round,
)
from app.services.marketing_service import marketing_service
from app.services.referral_service import bring_code, keep_code, read_code
from app.services.screenshots import count_screenshots
from app.services.team_sync import announce_status
from app.models.audit import AuditLog, AuditAction
from app.validation import as_written

from app.routers.orders._helpers import (
    ORDER_DETAIL,
    announce_assigned_over_roll,
    announce_balance,
    announce_new_order,
    for_a_booster,
    has_taken,
    my_role,
    my_share,
    reads_who_bought_it,
    refuse_unless_opens,
    tell_paid_with_balance,
    waits_for_answer,
)

logger = logging.getLogger(__name__)

router = APIRouter()


# The columns that put the list in order, by the name that each one has in it
_ORDER_OF = {
    "order_number": Order.order_number, "service_name": func.lower(sold_as_column()), "status": Order.status, "created_at": Order.created_at,
    "customer_discord_username": select(func.lower(User.discord_username)).where(User.id == Order.customer_id).correlate(Order).scalar_subquery(),
}


@router.get("/", response_model=OrderListResponse)
async def list_orders(
    status: OrderStatus | None = None,
    my_orders: bool = Query(False, description="If true, only show orders where user is the customer"),
    booster_orders: bool = Query(False, description="If true, only show orders where user is the assigned booster"),
    game_id: UUID | None = Query(None, description="Filter orders by game"),
    date_from: FirstDay | None = Query(None, description="Orders created since this day, or since this moment"),
    date_to: LastDay | None = Query(None, description="Orders created until the end of this day, or before this moment"),
    sla: Literal["late"] | None = Query(None, description="Only for the admins: the orders that are late, or about to be"),
    search: Search = None,
    sort: Literal[tuple(_ORDER_OF)] | None = None,
    direction: Direction = "asc",
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """List orders. The admins of the orders see all (unless my_orders/booster_orders=true), and anybody else their own."""
    manages = has_permission(user, MANAGE_ORDERS)
    my_orders = my_orders and not booster_orders  # of the two, it is the list of a booster: what is only for its customer is not in it
    late = []
    if sla:
        refuse_unless_can(user, MANAGE_ORDERS)
        late = [order.id for order, _ in await operations_service.get_sla_status(db, LATE)]

    # Build shared access + filter conditions
    def _build_access_and_filters(q):
        if booster_orders:
            q = q.where(booster_order_filter(user.id))
        elif my_orders:
            q = q.where(Order.customer_id == user.id)
        elif manages:
            pass
        else:
            conditions = [Order.customer_id == user.id]
            if has_role(user, "booster"):
                conditions.append(or_(
                    Order.booster_id == user.id,
                    and_(
                        Order.booster_id.is_(None),
                        Order.status.in_([OrderStatus.CONFIRMED, OrderStatus.ROLLING]),
                        Order.takes_a_booster,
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
            q = q.where(Order.created_at < date_to)
        if game_id:
            q = q.where(Order.game_id == game_id)
        if sla:
            q = q.where(Order.id.in_(late))
        if search:
            found = has_text(search, Order.order_number, sold_as_column())
            if not my_orders:  # in the orders of one customer, their name would find all of them
                by_name = has_text(search, _ORDER_OF["customer_discord_username"])
                found = or_(found, by_name if manages else and_(reads_who_bought_it(user), by_name))
            q = q.where(found)
        return q

    include_roster = manages and not (my_orders or booster_orders)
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
    if sort == "customer_discord_username" and not manages:  # that order would say it of the ones whose customer they do not read
        sort = None
    query = in_order(query, _ORDER_OF, sort, direction, Order.created_at, Order.id)
    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    orders = result.scalars().all()

    # Whoever bought a bundle is only offered it again while they can buy it.
    bundles = [o.bundle for o in orders if o.bundle]
    for_sale = await marketing_service.bundles_for_sale(db, bundles) if bundles else set()

    # The customer opens them from the list of their orders.
    pictures = await count_screenshots(db, [o.id for o in orders]) if my_orders and orders else {}
    went_back = await given_back(db, *orders) if my_orders else {}
    disputed = await open_disputes_of(db, user.id, *(o.id for o in orders)) if my_orders else {}

    # Build response with customer/service/booster info
    order_responses = []
    for o in orders:
        view = OrderOwnerResponse if manages or o.customer_id == user.id else OrderResponse
        resp = OrderListEntry(**view.model_validate(o).model_dump())
        if include_roster and o.required_boosters > 1:
            resp.order_boosters = [OrderBoosterResponse.model_validate(ob) for ob in o.order_boosters]
        if booster_orders:
            resp.my_payout, resp.my_role = my_share(o, user.id), my_role(o, user.id)
            resp.waits_for_answer = waits_for_answer(o, user.id)
            if o.service:
                resp.service_category, resp.estimated_minutes = o.service.category.value, o.service.estimated_minutes
        if o.customer:
            resp.customer_discord_username = o.customer.discord_username
            resp.customer_discord_avatar = o.customer.discord_avatar
        resp.service_name = o.sold_as(o.service)
        resp.bundle_on_sale = _is_sold_again(o, for_sale)
        resp.screenshot_count = pictures.get(o.id, 0)
        if my_orders:
            resp.given_back = went_back.get(o.id, 0)
            resp.open_dispute_id = disputed.get(o.id)
        if o.booster:
            resp.booster_discord_username = o.booster.discord_username
            resp.booster_discord_avatar = o.booster.discord_avatar
        order_responses.append(for_a_booster(resp, o, user, taken=has_taken(o, user)))
    if not booster_orders:
        await say_who_collects(db, user, *zip(orders, order_responses), brief=True)
    await say_which_seat(db, *zip(orders, order_responses))
    if my_orders:  # as the page of each one
        names = await who_does_it(db, orders)
        for resp in order_responses:
            name = next(iter(names[resp.id]), None)
            if name != resp.booster_discord_username:
                resp.booster_discord_username, resp.booster_discord_avatar = name, None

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
        .options(*ORDER_DETAIL)
        .where(Order.id == order_id)
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    refuse_unless_opens(order, user)
    view = OrderDetailResponse
    if not has_permission(user, MANAGE_ORDERS):
        view = OrderCustomerDetail if order.customer_id == user.id else OrderMemberDetail

    resp = view.model_validate(order)
    resp.my_payout, resp.my_role = my_share(order, user.id), my_role(order, user.id)
    if view is OrderDetailResponse:
        resp.gold_to_give = (await gold_to_give(db, order)).get(order.id, 0)
        resp.open_dispute_id = (await open_disputes_of(db, None, order.id)).get(order.id)
        resp.customer_is_deleted = order.customer.deleted_at is not None
        resp.another_writes = (await who_else_writes(db, user, order)).get(order.id)
    await say_who_collects(db, user, (order, resp))
    await say_which_seat(db, (order, resp))
    resp.service_name = order.sold_as(order.service)
    if order.customer:
        resp.customer_discord_username = order.customer.discord_username
        resp.customer_discord_avatar = order.customer.discord_avatar
    if order.booster:
        resp.booster_discord_username = order.booster.discord_username
        resp.booster_discord_avatar = order.booster.discord_avatar
    return for_a_booster(resp, order, user, taken=has_taken(order, user))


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

    refuse_unless_opens(order, user)
    return await _as_looked_up(db, order, user)


def _is_sold_again(order: Order, for_sale: set[UUID]) -> bool:
    """Can its bundle be bought now, in the region of the order? `for_sale`: marketing_service.bundles_for_sale."""
    return order.bundle_id in for_sale and order.bundle.get_price(order.region.value) > 0


async def _as_looked_up(db: AsyncSession, order: Order, user: User) -> CheckoutOrderResponse | OrderLookupResponse:
    """The page of an order for whoever may open it. The order comes with its places."""
    sees_code = order.customer_id == user.id or has_permission(user, MANAGE_ORDERS)
    view = CheckoutOrderResponse if sees_code else OrderLookupResponse
    response = view.model_validate(order)
    if order.required_boosters > 1:
        response.filled_slots = filled_team_slots(order.order_boosters)
    await _say_what_it_is(db, order, response)
    if order.customer_id == user.id:
        response.open_dispute_id = (await open_disputes_of(db, user.id, order.id)).get(order.id)
        if order.bundle:
            response.bundle_on_sale = _is_sold_again(order, await marketing_service.bundles_for_sale(db, [order.bundle]))
    response.booster_names = (await who_does_it(db, [order]))[order.id]
    await say_who_collects(db, user, (order, response))
    await say_which_seat(db, (order, response))
    return for_a_booster(response, order, user, taken=has_taken(order, user))


async def _say_what_it_is(db: AsyncSession, order: Order, response: OrderResponse) -> None:
    """The name of what was bought, as in the list, and for its customer and the admins the gold of it that went back."""
    response.service_name = order.sold_as(await db.get(Service, order.service_id) if order.service_id else None)
    if isinstance(response, CustomerMoney):
        response.given_back = (await given_back(db, order)).get(order.id, 0)


# The notes of a bundle say what it includes, and after this what the customer wrote.
_CUSTOMER_NOTES = "\n\nCustomer notes: "


def _asks_for(data: OrderCreate, order: Order) -> bool:
    """Is this the same order? Not the price nor the balances: the page reads them again once the order took some."""
    same = ("bundle_id", "character_name", "character_realm", "character_class", "faction", "region")
    notes = order.notes or ""
    if order.bundle_id:
        notes = notes.partition(_CUSTOMER_NOTES)[2]
    # A bundle saves the first of its services.
    return (
        all(getattr(data, field) == getattr(order, field) for field in same)
        and (data.service_id == order.service_id or (data.bundle_id is not None and data.service_id is None))
        and (data.selected_options or {}) == (order.selected_options or {})
        and notes == as_written(data.notes or "")
    )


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
    if data.order_id and (
        made := await given_before(db, data.order_id, user.discord_id, lambda order: _asks_for(data, order))
    ):
        return CheckoutOrderResponse.model_validate(made)

    service = None
    bundle = None
    sale = None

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
        refuse_raids(*(item.service for item in bundle.sorted_items))

        total_gold = bundle.get_price(data.region.value)

        # A bundle is sold as it is: the booster would read anything else in the order, which nobody paid.
        if data.selected_options:
            raise HTTPException(status_code=400, detail="A bundle has no options to choose")
        item = next((item for item in bundle.sorted_items if data.service_id in (None, item.service_id)), None)
        if data.service_id and not item:
            raise HTTPException(status_code=400, detail="This bundle does not include that service")
        if item:
            data.service_id, service = item.service_id, item.service
        team = team_for(*(item.service for item in bundle.sorted_items))

        bundle_note = f"[BUNDLE ORDER: {bundle.name}]\n\n{bundle_contents(bundle)}"
        if data.notes:
            data.notes = f"{bundle_note}{_CUSTOMER_NOTES}{data.notes}"
        else:
            data.notes = bundle_note

        try:
            await sell_bundle(db, bundle, data.region.value, customer_id=user.id)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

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
        refuse_raids(service)

        # Calculate total, with the sale and the options
        try:
            price = await charge_order_total(
                db, service, data.region.value, data.selected_options, customer_id=user.id
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        total_gold, sale = price.total, price.sale
        team = team_for(service)
    else:
        # Custom order -- price TBD by admin
        if data.selected_options:
            raise HTTPException(
                status_code=400, detail="A custom order has no options to choose. Write what you need in the notes."
            )
        await refuse_more_requests(db, user)
        total_gold = 0
        team = team_for()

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

    if data.expected_price is not None:
        refuse_another_price(data.expected_price, total_gold)

    # Refused before anything is taken: ignored, the customer would think that it counts.
    code = await read_code(db, user, data.referral_code) if data.referral_code else None
    code = await bring_code(db, user, code, "order_checkout")

    # Without an amount, as much of each balance as the price takes
    def most(used: bool, amount: int | None) -> int:
        return (total_gold if amount is None else amount) if used else 0

    payment = await pay_with_balance(
        db, user, total_gold,
        affiliate=most(data.use_affiliate_balance, data.affiliate_balance_amount),
        milestones=most(data.use_loyalty_balance, data.loyalty_balance_amount),
        expected_to_pay=data.expected_to_pay,
    )
    total_gold, loyalty = payment.to_pay, payment.loyalty
    await refuse_more_unpaid(db, user)

    await keep_code(db, user, code)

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

    order = Order(
        id=data.order_id or uuid4(),
        order_number=order_number,
        verification_code=verification_code,
        customer_id=user.id,
        service_id=data.service_id,
        game_id=service.game_id if service else None,
        total_gold=total_gold,
        affiliate_balance_used=payment.affiliate,
        loyalty_balance_used=payment.milestones,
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
        required_boosters=team.boosters,
        role_template_override=team.roles,
        reorder_from_id=data.reorder_from_id,
        flash_sale_id=sale.id if sale else None,
        bundle_id=bundle.id if bundle else None,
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

    if data.favorite_id:  # it can have been deleted meanwhile, and that stops no order
        await db.execute(
            update(OrderFavorite).where(OrderFavorite.id == data.favorite_id, OrderFavorite.user_id == user.id)
            .values(times_used=OrderFavorite.times_used + 1, last_used_at=_utc_now_naive())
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
        resource_name=f"{order_number} - {order.sold_as(service)}",
        details={
            "service_id": str(data.service_id) if data.service_id else None,
            "bundle_id": str(data.bundle_id) if data.bundle_id else None,
            "character_name": data.character_name,
            "region": data.region.value,
            "total_gold": total_gold,
            **({"flash_sale": sale.name} if sale else {}),
            **({"affiliate_balance_used": payment.affiliate} if payment.affiliate else {}),
            **({"loyalty_balance_used": payment.milestones} if payment.milestones else {}),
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
    await announce_balance(order)
    if order.paid_with_balance:
        await tell_paid_with_balance(db, order)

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
            url=order_page(order.order_number),
        )
    elif user.discord_id:
        background_tasks.add_task(open_payment_ticket, db, order, order.sold_as(service))

    return CheckoutOrderResponse.model_validate(order)


@router.post("/{order_id}/submit-payment", response_model=OrderOwnerResponse | OrderLookupResponse)
async def submit_payment(
    order_id: UUID,
    background_tasks: BackgroundTasks,
    data: SaidPaid | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Mark an order's gold payment as submitted by the customer.

    The order must belong to the current user, be in PENDING status,
    and not already have payment_submitted_at set.
    Sets payment_submitted_at to current UTC time; keeps status PENDING. The admins and the payment ticket hear it.

    In an order that its advertiser collects, or did, the advertiser says it too, and it means that the gold is with them.
    """
    paid_advertiser = bool(data and data.paid_advertiser)
    order = await mark_payment_sent(db, Order.id == order_id, current_user, background_tasks, paid_advertiser=paid_advertiser)
    if order.advertiser_id == current_user.id:
        await db.refresh(order, ["order_boosters"])
        return await _as_looked_up(db, order, current_user)
    response = OrderOwnerResponse.model_validate(order)
    await _say_what_it_is(db, order, response)
    await say_who_collects(db, current_user, (order, response))
    await say_which_seat(db, (order, response))
    return response


async def mark_payment_sent(
    db: AsyncSession, which, person: User, background_tasks: BackgroundTasks, *, paid_advertiser: bool = False,
) -> Order:
    """The customer says that they sent the gold, on the web or with the button of its ticket. `which`: a condition on Order.

    `paid_advertiser`: they sent it to the advertiser of the order, also if an admin collects it since then or it was cancelled. The
    advertiser says it too, that they have the gold. It asks for no role: it is their order, and they can have lost it.
    """
    # Locked: at the last second, either this counts or the deadline cancels the order, never both.
    order = await db.scalar(select(Order).where(which).with_for_update())

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    its_advertiser = order.was_collected and order.advertiser_id == person.id
    if order.customer_id != person.id and not its_advertiser:
        raise HTTPException(status_code=403, detail="Not authorized")
    if its_advertiser or order.advertiser_collects or (paid_advertiser and order.was_collected):
        await say_it_was_paid(db, order, person)
        await db.commit()
        await db.refresh(order)
        await announce_paid_to_advertiser(db, order, person, background_tasks)
        return order
    if order.status != OrderStatus.PENDING:
        raise HTTPException(status_code=400, detail="Order is not in pending status")
    if order.payment_submitted_at is not None:
        raise HTTPException(status_code=409, detail="You said it already. An admin is checking it.")
    refuse_without_price(order)
    if order.raid_run and order.raid_run.sales_close_at <= _utc_now_naive():
        raise HTTPException(
            409, f"The sales of {order.raid_run.name} are closed, so do not send the gold. If you sent it already, tell an admin in your "
                 "ticket: it goes back to you",
        )

    order.payment_submitted_at = _utc_now_naive()
    order.payment_rejection_reason = None  # Clear any previous rejection on resubmission
    people = await everybody_in(db, order.id)
    await db.commit()
    await db.refresh(order)
    await announce_submitted_payment(db, order, background_tasks)
    try:
        await manager.notify_order_update(
            {"order_id": str(order.id), "order_number": order.order_number, "status": order.status.value},
            str(order.customer_id), str(order.booster_id) if order.booster_id else None, lists=[], people=people,
        )
    except Exception:
        logger.warning("WebSocket notification failed for order %s", order.id, exc_info=True)
    return order


@router.post("/{order_id}/handed-over", response_model=CheckoutOrderResponse | OrderLookupResponse, response_model_exclude_none=True)
async def hand_over_gold(
    order_id: UUID, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user),
):
    """The advertiser of a collected order says that they handed the gold over to an admin."""
    order = await mark_handed_over(db, Order.id == order_id, current_user, background_tasks)
    await db.refresh(order, ["order_boosters"])
    return await _as_looked_up(db, order, current_user)


async def mark_handed_over(db: AsyncSession, which, advertiser: User, background_tasks: BackgroundTasks) -> Order:
    """The same, on the web and in Discord: an admin of the payments looks for it."""
    order = await db.scalar(select(Order).where(which).with_for_update())
    if not order:
        raise HTTPException(404, "Order not found")
    if order.advertiser_id != advertiser.id:
        raise HTTPException(403, "Not authorized")
    first = await say_it_was_handed_over(db, order, advertiser)
    await db.commit()
    await db.refresh(order)
    await announce_handed_over(db, [(order, first)], background_tasks)
    return order


@router.post("/{order_id}/cancel", response_model=OrderOwnerResponse)
async def cancel_order(
    order_id: UUID,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Cancel a pending order, or a seat of a raid run until the limit of its run.

    Only the order's customer can cancel, and only while the order is in PENDING status. A seat that is paid gives everything back.
    Records a transition history entry, tells it after saving, and returns the updated order.
    """
    order = await cancel_own_order(db, order_id, current_user, background_tasks)
    response = OrderOwnerResponse.model_validate(order)
    await _say_what_it_is(db, order, response)
    await say_who_collects(db, current_user, (order, response))
    await say_which_seat(db, (order, response))
    return response


async def cancel_own_order(db: AsyncSession, order_id: UUID, current_user: User, background_tasks: BackgroundTasks) -> Order:
    """The same, on the web and with the button of a seat in Discord."""
    order = await db.scalar(select(Order).where(Order.id == order_id).with_for_update().execution_options(populate_existing=True))

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.customer_id != current_user.id:
        raise HTTPException(status_code=403, detail="You can only cancel your own orders")
    if order.raid_run_id and order.status != OrderStatus.CANCELLED:
        await refuse_to_cancel(db, order)
    elif order.status != OrderStatus.PENDING:
        raise HTTPException(
            status_code=400,
            detail="Only pending orders can be cancelled",
        )
    await refuse_to_cancel_ones_own(db, order, OrderStatus.CANCELLED, current_user)  # an admin can have taken it back to pending

    # Save IDs to local vars BEFORE commit (MissingGreenlet prevention)
    ws_customer_id = str(order.customer_id)
    ws_booster_id = str(order.booster_id) if order.booster_id else None
    ws_order_id = str(order.id)
    ws_order_number = order.order_number

    await execute_status_transition(
        db, order, OrderStatus.CANCELLED, ActorType.CUSTOMER, current_user.id
    )

    await settle_cancellation(db, order, current_user)
    people = await everybody_in(db, order_id)

    await db.commit()
    await announce_end(db, order, background_tasks)

    # WebSocket order_update for TanStack Query cache invalidation (fire-and-forget)
    try:
        order_data = {
            "id": ws_order_id,
            "order_number": ws_order_number,
            "status": "cancelled",
        }
        await manager.notify_order_update(order_data, ws_customer_id, ws_booster_id, lists=[QUEUE, ROLLS, OWED], people=people)
    except Exception:
        logger.debug("WebSocket notification failed for cancelled order %s", ws_order_id, exc_info=True)

    await db.refresh(order)
    return order


@router.patch("/{order_id}", response_model=OrderOwnerResponse)
async def update_order(
    order_id: UUID,
    data: OrderUpdate,
    background_tasks: BackgroundTasks,
    user: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db)
):
    """Edit an order: the admins of the orders.

    Boosters have a route for each thing they do: it checks when it can be done, and tells whoever has to know.
    """
    result = await db.execute(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if data.booster_id is not None and order.booster_id is not None:
        raise HTTPException(status_code=409, detail="A booster is already assigned. Use reassign instead.")

    if order.required_boosters > 1 and (data.booster_id or data.status == OrderStatus.IN_PROGRESS):
        raise HTTPException(409, "The orders of a team must use the roll and team start flow.")

    names_booster = data.booster_id is not None
    if names_booster:
        booster = await db.get(User, data.booster_id)
        if not booster:
            raise HTTPException(status_code=404, detail="Booster not found")
        await refuse_unfit_booster(db, order, booster, user)
        refuse_if_finished(order)
        await refuse_if_paid(db, order.id)
    ended = data.status in (OrderStatus.COMPLETED, OrderStatus.CANCELLED)
    if names_booster and ended:
        # It ends with them, so they have their place before it does.
        order.booster_id = data.booster_id
        await lead_slot(db, order, data.booster_id, invited=False)
    # Whoever has a booster and is paid starts, from any of these, and over an open roll too. "Confirmed" is the payment.
    gives = names_booster and not ended and data.status != OrderStatus.ROLLING
    starts = gives and data.status in (None, OrderStatus.CONFIRMED, OrderStatus.IN_PROGRESS) and order.status in (
        OrderStatus.CONFIRMED, OrderStatus.ROLLING, OrderStatus.IN_PROGRESS,
    )

    # Update fields
    old_status, earned, ended_round = order.status, None, None
    if data.status is not None and not starts:
        # Guard: prevent completing an already-completed order (would double-count gold)
        if data.status == OrderStatus.COMPLETED and order.status == OrderStatus.COMPLETED:
            raise HTTPException(status_code=400, detail="Order is already completed")
        if data.status == OrderStatus.ROLLING:
            refuse_if_assigned(order, data.booster_id)
        elif data.status == OrderStatus.IN_PROGRESS and not names_booster:
            refuse_without_booster(order)
        await refuse_to_confirm_ones_own(db, order, data.status, user, booster if names_booster else None)
        await refuse_to_cancel_ones_own(db, order, data.status, user)
        await execute_status_transition(
            db=db,
            order=order,
            new_status=data.status,
            actor_type=ActorType.ADMIN,
            actor_id=user.id,
            reason=data.reason,
            expected_version=order.version,
        )
        if data.status == OrderStatus.ROLLING:
            await reset_round(db, order)
        if data.status == OrderStatus.IN_PROGRESS:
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
            earned = await finish_order(db, order, ActorType.ADMIN, user.id)
        elif data.status == OrderStatus.CANCELLED:
            await settle_cancellation(db, order, user)
            await log_order_event(
                db, AuditAction.ORDER_CANCELLED, order, user, details={"source": "web", "reason": data.reason},
            )

    if gives:
        ended_round = await give_order(db, order, data.booster_id, ActorType.ADMIN, user.id)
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
    if names_booster and order.status != OrderStatus.CANCELLED:
        # It says that they have the order, and how it is now: the start is not told apart.
        await announce_booster(db, order, background_tasks, booster)
    if ended:
        await announce_end(db, order, background_tasks, earned)
    elif not names_booster:
        await announce_status(db, order, old_status, background_tasks)
    elif data.status == OrderStatus.CONFIRMED:  # it is paid too, and that is told apart
        await announce_status(db, order, old_status, background_tasks, now=OrderStatus.CONFIRMED)

    # Fire-and-forget WebSocket notification
    try:
        await manager.notify_order_update(
            {"order_id": ws_order_id, "order_number": ws_order_number},
            ws_customer_id,
            ws_booster_id,
        )
    except Exception:
        logger.warning("WebSocket notification failed for order %s", ws_order_id, exc_info=True)

    return OrderOwnerResponse.model_validate(order)
