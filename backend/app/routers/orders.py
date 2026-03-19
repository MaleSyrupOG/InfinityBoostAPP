import logging

from fastapi import APIRouter, Depends, Header, HTTPException, Query, BackgroundTasks, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import Float, and_, case, func, select, or_, update
from sqlalchemy.sql.expression import literal
from sqlalchemy.orm import selectinload
from uuid import UUID
from datetime import date, datetime, time, timedelta, timezone
import httpx
import random
import secrets

from app.config import get_settings
from app.middleware import rate_limit_orders
from app.database import get_db
from app.websocket import manager

logger = logging.getLogger(__name__)
from app.models.order import Order, OrderStatus, OrderRoll, ActorType, BoostStep
from app.models.order import OrderBooster, BoosterRole, OrderBoosterStatus, AssemblyStatus, PaymentStatus
from app.models.order import _utc_now_naive
from app.services.state_machine import execute_status_transition, execute_step_transition, record_transition, get_transition_history, TransitionType
from app.utils.code_generation import generate_payment_code
from app.models.customer import Review
from app.services.recommendation_service import _compute_filled_roles
from app.models.service import Service
from app.models.user import User, UserRole
from app.models.marketing import (
    Bundle, BundleItem, Affiliate,
    AdvertiserTier, TierChangeTrigger,
    ADVERTISER_TIERS, TIER_ORDER, get_advertiser_rate,
    CustomerLoyaltyTier, CustomerLoyaltyTierConfig, CUSTOMER_TIER_ORDER, normalize_customer_tier,
    CUSTOMER_MILESTONES, CustomerMilestone, normalize_milestone,
)
from app.services.tier_service import evaluate_advertiser, assign_tier
from app.services.customer_tier_service import evaluate_customer_loyalty, assign_customer_tier, get_customer_completed_count
from app.services.customer_milestone_service import check_and_award_milestones, apply_milestone_reward
from app.services.push_service import send_push_notification
from app.schemas.order import (
    OrderCreate, OrderUpdate, OrderResponse, OrderDetailResponse, OrderListResponse,
    OrderRollResponse, OrderRollResult, StartRollRequest, RollWinnerResponse,
    OrderBoosterResponse, OrderBoosterListResponse, OrderTransitionHistoryResponse,
    AssemblyStateResponse, RoleSlotInfo, SlotBoosterInfo,
    QueueOrderResponse, AssignedOrderResponse,
    BoosterEarningsResponse, EarningsEntryResponse,
    BoosterPerformanceResponse, RecentCompletionEntry,
    PerformanceTrendPoint, PeriodComparison, PerformanceTrendsResponse,
    BoosterPercentilesResponse,
    RecommendedOrderResponse,
)
from app.services.auth import get_current_user, get_booster_or_admin, get_admin_user, has_role
from app.permissions import require_permission, MANAGE_ORDERS
from app.services.notification_service import notify_order_status_change, notify_booster_assigned
from app.services.order_service import generate_order_number, calculate_order_total
from app.services.assembly_service import assembly_service as _assembly_svc, calculate_payout_per_booster, estimate_payout_per_booster, INVITATION_TIMEOUT_MINUTES
from app.services.marketing_service import marketing_service
from app.models.audit import AuditLog, AuditAction

router = APIRouter(prefix="/orders", tags=["Orders"])

_settings = get_settings()
BOT_WEBHOOK_URL = _settings.bot_webhook_url
BOT_API_KEY = _settings.bot_api_key
FRONTEND_URL = _settings.frontend_url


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


async def _process_advertiser_tier(
    db: AsyncSession, order: Order,
) -> None:
    """Evaluate and promote advertiser tier on order completion.

    Snapshots the commission rate on the order, then evaluates tier
    via tier_service (30-day metrics). Promotes if qualified for a higher tier.
    Wrapped in try/except — order completion must never fail due to tier processing.
    """
    if not order.advertiser_id:
        return

    try:
        advertiser_result = await db.execute(select(User).where(User.id == order.advertiser_id))
        advertiser = advertiser_result.scalar_one_or_none()
        if not advertiser:
            return

        # Snapshot the current commission rate on the order
        current_rate = get_advertiser_rate(advertiser.advertiser_tier)
        order.commission_rate_at_completion = current_rate

        # Evaluate tier based on 30-day metrics
        evaluated_tier = await evaluate_advertiser(db, order.advertiser_id)

        # Normalize current tier for comparison
        raw_old_tier = advertiser.advertiser_tier
        old_tier = AdvertiserTier(raw_old_tier) if isinstance(raw_old_tier, str) else raw_old_tier

        # Only promote, never demote (demotion handled by background task with grace period)
        if TIER_ORDER.index(evaluated_tier) > TIER_ORDER.index(old_tier):
            history = await assign_tier(
                db=db,
                user_id=order.advertiser_id,
                new_tier=evaluated_tier,
                trigger=TierChangeTrigger.ORDER_COMPLETION,
                reason=f"Promoted on order completion (order {order.order_number})",
            )
            logger.info(
                "Advertiser %s promoted %s -> %s on order %s",
                advertiser.discord_username, old_tier.value, evaluated_tier.value, order.order_number,
            )
            # Notify via Discord bot webhook (fire-and-forget)
            try:
                new_tier_info = ADVERTISER_TIERS.get(evaluated_tier, {})
                async with httpx.AsyncClient() as client:
                    await client.post(
                        f"{BOT_WEBHOOK_URL}/webhook/advertiser-tier-upgrade",
                        json={
                            "discord_id": advertiser.discord_id,
                            "discord_username": advertiser.discord_username,
                            "old_tier": old_tier.value,
                            "new_tier": evaluated_tier.value,
                            "new_tier_label": new_tier_info.get("label", evaluated_tier.value),
                            "new_rate": new_tier_info.get("rate", 0),
                        },
                        headers={"X-Bot-Key": BOT_API_KEY},
                        timeout=10.0,
                    )
            except Exception as e:
                logger.warning("Failed to notify bot of tier upgrade for %s: %s", advertiser.discord_username, e)
    except Exception:
        logger.exception("Tier processing failed for advertiser_id=%s", order.advertiser_id)


async def _process_customer_loyalty_tier(
    db: AsyncSession, order: Order,
) -> None:
    """Evaluate and promote customer loyalty tier on order completion.

    Based on lifetime completed order count. Only promotes, never demotes.
    Wrapped in try/except — order completion must never fail due to tier processing.
    """
    if not order.customer_id:
        return

    try:
        customer_result = await db.execute(select(User).where(User.id == order.customer_id))
        customer = customer_result.scalar_one_or_none()
        if not customer:
            return

        evaluated_tier = await evaluate_customer_loyalty(db, order.customer_id)

        current_tier = normalize_customer_tier(customer.customer_loyalty_tier)

        if CUSTOMER_TIER_ORDER.index(evaluated_tier) > CUSTOMER_TIER_ORDER.index(current_tier):
            await assign_customer_tier(
                db=db,
                user_id=order.customer_id,
                new_tier=evaluated_tier,
                trigger=TierChangeTrigger.ORDER_COMPLETION,
                reason=f"Promoted after completing order {order.order_number}",
            )
            logger.info(
                "Customer %s promoted %s -> %s on order %s",
                customer.discord_username, current_tier.value, evaluated_tier.value, order.order_number,
            )
            # Notify via Discord bot webhook (fire-and-forget)
            try:
                from app.models.marketing import CUSTOMER_LOYALTY_TIERS
                new_tier_info = CUSTOMER_LOYALTY_TIERS.get(evaluated_tier, {})
                async with httpx.AsyncClient() as client:
                    await client.post(
                        f"{BOT_WEBHOOK_URL}/webhook/customer-tier-upgrade",
                        json={
                            "discord_id": customer.discord_id,
                            "discord_username": customer.discord_username,
                            "old_tier": current_tier.value,
                            "new_tier": evaluated_tier.value,
                            "new_tier_label": new_tier_info.get("label", evaluated_tier.value),
                            "discount_percentage": new_tier_info.get("discount_percentage", 0),
                        },
                        headers={"X-Bot-Key": BOT_API_KEY},
                        timeout=10.0,
                    )
            except Exception as e:
                logger.warning("Failed to notify bot of customer tier upgrade for %s: %s", customer.discord_username, e)
    except Exception:
        logger.exception("Customer loyalty tier processing failed for customer_id=%s", order.customer_id)


async def _process_customer_milestones(
    db: AsyncSession, order: Order, completed_count: int | None = None,
) -> None:
    """Evaluate and award customer milestones on order completion.

    Checks if the customer's completed order count crosses any milestone thresholds.
    Awards milestones, applies rewards, creates notifications, and sends WebSocket/Discord messages.
    Wrapped in try/except — order completion must never fail due to milestone processing.

    Args:
        completed_count: If provided, reuses the count from the caller to avoid a duplicate query.
    """
    if not order.customer_id:
        return

    try:
        customer_result = await db.execute(select(User).where(User.id == order.customer_id))
        customer = customer_result.scalar_one_or_none()
        if not customer:
            return

        if completed_count is None:
            completed_count = await get_customer_completed_count(db, order.customer_id)
        new_achievements = await check_and_award_milestones(
            db, order.customer_id, completed_count, order_id=order.id,
        )

        milestone_data = []
        for achievement in new_achievements:
            await apply_milestone_reward(db, achievement)

            milestone_val = normalize_milestone(achievement.milestone)
            milestone_enum = CustomerMilestone(milestone_val)
            milestone_info = CUSTOMER_MILESTONES.get(milestone_enum, {})

            # In-app notification
            try:
                from app.services.notification_service import create_notification
                from app.models.notification import NotificationType
                await create_notification(
                    db=db,
                    user_id=order.customer_id,
                    notification_type=NotificationType.MILESTONE_ACHIEVED,
                    title=f"Milestone Achieved: {milestone_info.get('label', milestone_val)}",
                    message=milestone_info.get("description", f"You achieved the {milestone_val} milestone!"),
                    order_id=order.id,
                )
            except Exception as e:
                logger.warning("Failed to create milestone notification for %s: %s", customer.discord_username, e)

            # WebSocket notification
            try:
                await manager.send_personal(
                    str(order.customer_id),
                    {
                        "type": "milestone",
                        "data": {
                            "milestone": milestone_val,
                            "label": milestone_info.get("label", milestone_val),
                            "icon": milestone_info.get("icon", ""),
                            "reward_type": achievement.reward_type or "recognition",
                            "reward_value": achievement.reward_value or 0,
                            "description": milestone_info.get("description", ""),
                        },
                    },
                )
            except Exception as e:
                logger.warning("Failed to send milestone WebSocket for %s: %s", customer.discord_username, e)

            # Discord DM webhook (fire-and-forget)
            try:
                async with httpx.AsyncClient() as client:
                    await client.post(
                        f"{BOT_WEBHOOK_URL}/webhook/customer-milestone",
                        json={
                            "discord_id": customer.discord_id,
                            "discord_username": customer.discord_username,
                            "milestone_label": milestone_info.get("label", milestone_val),
                            "reward_type": achievement.reward_type or "recognition",
                            "reward_value": achievement.reward_value or 0,
                            "description": milestone_info.get("description", ""),
                            "icon": milestone_info.get("icon", ""),
                        },
                        headers={"X-Bot-Key": BOT_API_KEY},
                        timeout=10.0,
                    )
            except Exception as e:
                logger.warning("Failed to notify bot of milestone for %s: %s", customer.discord_username, e)

            logger.info(
                "Customer %s achieved milestone %s on order %s",
                customer.discord_username, milestone_val, order.order_number,
            )

            milestone_data.append({
                "val": milestone_val,
                "label": milestone_info.get("label", milestone_val),
                "icon": milestone_info.get("icon", ""),
                "description": milestone_info.get("description", f"You achieved the {milestone_val} milestone!"),
                "reward_type": achievement.reward_type or "recognition",
                "reward_value": achievement.reward_value or 0,
            })

        # Push notification — batched for multiple milestones, single for one
        if milestone_data:
            try:
                if len(milestone_data) == 1:
                    md = milestone_data[0]
                    push_title = f"{md['icon']} {md['label']}"
                    push_body = md["description"]
                    push_tag = f"milestone-{md['val']}"
                    push_data = {"type": "milestone", "milestone": md["val"]}
                else:
                    labels = [md["label"] for md in milestone_data]
                    vals = [md["val"] for md in milestone_data]
                    total_bonus = sum(
                        md["reward_value"] for md in milestone_data
                        if md["reward_type"] == "bonus_gold" and md["reward_value"]
                    )
                    push_title = f"\U0001f389 {len(milestone_data)} Milestones Achieved!"
                    body_parts = ", ".join(labels)
                    push_body = f"{body_parts} \u2014 {total_bonus} gold bonus credited!" if total_bonus > 0 else body_parts
                    push_tag = "milestone-batch"
                    push_data = {"type": "milestone_batch", "milestones": vals}

                await send_push_notification(
                    db=db,
                    user_id=order.customer_id,
                    title=push_title,
                    body=push_body,
                    url="/dashboard?section=milestones",
                    tag=push_tag,
                    data=push_data,
                    require_promotions=True,
                )
            except Exception as e:
                logger.warning("Push notification failed for milestone user %s: %s", order.customer_id, e)

    except Exception:
        logger.exception("Customer milestone processing failed for customer_id=%s", order.customer_id)


async def notify_bot_order_complete(order_number: str, customer_discord_id: str, service_name: str, discord_channel_id: str | None):
    """Notify the bot that an order has been completed."""
    try:
        async with httpx.AsyncClient() as client:
            await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/order-complete",
                json={
                    "order_number": order_number,
                    "customer_discord_id": customer_discord_id,
                    "service_name": service_name,
                    "discord_channel_id": discord_channel_id,
                    "frontend_url": FRONTEND_URL
                },
                headers={"X-Bot-Key": BOT_API_KEY},
                timeout=10.0
            )
            logger.info("Notified bot of order completion: %s", order_number)
    except httpx.HTTPError as e:
        logger.warning("Failed to notify bot of order completion %s: %s", order_number, e)


async def notify_bot_order_created(
    order_number: str,
    customer_discord_id: str,
    service_name: str,
    total_gold: int,
    character_name: str,
    character_realm: str,
    region: str,
    verification_code: str,
):
    """Notify the bot that a new order has been created (to create payment ticket)."""
    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/order-created",
                json={
                    "order_number": order_number,
                    "customer_discord_id": customer_discord_id,
                    "service_name": service_name,
                    "total_gold": total_gold,
                    "character_name": character_name,
                    "character_realm": character_realm,
                    "region": region,
                    "verification_code": verification_code,
                },
                headers={"X-Bot-Key": BOT_API_KEY},
                timeout=10.0
            )
            logger.info("Notified bot of new order: %s, status: %s", order_number, response.status_code)
    except httpx.HTTPError as e:
        logger.warning("Failed to notify bot of new order %s: %s", order_number, e)


@router.get("", response_model=OrderListResponse)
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
    query = select(Order).options(
        selectinload(Order.customer),
        selectinload(Order.service),
        selectinload(Order.booster),
    )

    # Explicit filter params take priority over role-based defaults
    if booster_orders:
        query = query.where(Order.booster_id == user.id)
    elif my_orders:
        query = query.where(Order.customer_id == user.id)
    # Otherwise, filter by role
    elif has_role(user, "admin"):
        pass  # Admins see all
    else:
        conditions = [Order.customer_id == user.id]
        if has_role(user, "booster"):
            conditions.append(or_(
                Order.booster_id == user.id,
                and_(Order.status.in_([OrderStatus.CONFIRMED, OrderStatus.ROLLING])),
            ))
        if has_role(user, "advertiser"):
            conditions.append(Order.advertiser_id == user.id)
        query = query.where(or_(*conditions))

    if status:
        query = query.where(Order.status == status)
    if date_from:
        query = query.where(Order.created_at >= date_from)
    if date_to:
        # date inputs send "YYYY-MM-DD" parsed as midnight; include the entire day
        query = query.where(Order.created_at < date_to + timedelta(days=1))
    if game_id:
        query = query.where(Order.game_id == game_id)

    # Count total (without selectinload for counting)
    count_query = select(Order)
    if booster_orders:
        count_query = count_query.where(Order.booster_id == user.id)
    elif my_orders:
        count_query = count_query.where(Order.customer_id == user.id)
    elif has_role(user, "admin"):
        pass  # Admins see all
    else:
        conditions = [Order.customer_id == user.id]
        if has_role(user, "booster"):
            conditions.append(or_(
                Order.booster_id == user.id,
                and_(Order.status.in_([OrderStatus.CONFIRMED, OrderStatus.ROLLING])),
            ))
        if has_role(user, "advertiser"):
            conditions.append(Order.advertiser_id == user.id)
        count_query = count_query.where(or_(*conditions))
    if status:
        count_query = count_query.where(Order.status == status)
    if date_from:
        count_query = count_query.where(Order.created_at >= date_from)
    if date_to:
        count_query = count_query.where(Order.created_at < date_to + timedelta(days=1))
    if game_id:
        count_query = count_query.where(Order.game_id == game_id)
    count_result = await db.execute(select(func.count()).select_from(count_query.subquery()))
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


async def _fetch_queue_orders(db: AsyncSession) -> list[Order]:
    """Fetch CONFIRMED, unassigned orders with services eagerly loaded.

    Shared by the queue listing and the recommendation engine so the
    filter criteria live in exactly one place.
    """
    result = await db.execute(
        select(Order)
        .options(selectinload(Order.service), selectinload(Order.order_boosters))
        .where(
            Order.status == OrderStatus.CONFIRMED,
            Order.booster_id.is_(None),
        )
        .order_by(Order.created_at.asc())
        .limit(100)
    )
    return list(result.scalars().all())


def _build_queue_fields(order: Order) -> dict:
    """Build the common field dict shared by QueueOrderResponse and
    RecommendedOrderResponse.  Caller can merge additional fields."""
    svc = order.service
    payout = estimate_payout_per_booster(
        order.total_gold, max(order.required_boosters, 1),
        get_settings().booster_earnings_rate_bp,
    )

    # Effective role template: override takes precedence over service default
    effective_template = order.role_template_override or (
        svc.role_template if svc else None
    )

    # Compute filled roles from eagerly loaded order_boosters
    obs = order.order_boosters or []
    filled_roles = _compute_filled_roles(obs) if effective_template else None

    return {
        "id": order.id,
        "order_number": order.order_number,
        "status": order.status,
        "total_gold": order.total_gold,
        "character_name": order.character_name,
        "character_realm": order.character_realm,
        "faction": order.faction,
        "region": order.region,
        "created_at": order.created_at,
        "required_boosters": order.required_boosters,
        "assembly_status": order.assembly_status,
        "roll_ends_at": order.roll_ends_at,
        "selected_options": order.selected_options,
        "service_name": svc.name if svc else None,
        "service_category": svc.category.value if svc else None,
        "estimated_minutes": svc.estimated_minutes if svc else None,
        "payout_gold": payout,
        "required_roles": effective_template,
        "filled_roles": filled_roles,
    }


@router.get("/queue", response_model=list[QueueOrderResponse])
async def get_queue_orders(
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """Get all CONFIRMED unassigned orders available for boosters."""
    orders = await _fetch_queue_orders(db)
    return [QueueOrderResponse(**_build_queue_fields(o)) for o in orders]


@router.get("/recommended", response_model=list[RecommendedOrderResponse])
async def get_recommended_orders(
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db),
    limit: int = Query(default=5, ge=1, le=20),
):
    """Get personalized order recommendations for the current booster.

    Returns an empty list for boosters with fewer than 3 completed orders.
    """
    from app.services.recommendation_service import (
        get_recommended_orders as _get_recommended,
    )

    queue_orders = await _fetch_queue_orders(db)
    results = await _get_recommended(db, user, queue_orders=queue_orders, limit=limit)
    return [
        RecommendedOrderResponse(
            **_build_queue_fields(rec.order),
            match_score=rec.match_score,
            reasons=rec.reasons,
        )
        for rec in results
    ]


@router.get("/assigned", response_model=list[AssignedOrderResponse])
async def get_assigned_orders(
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Get orders assigned to the current booster pending acceptance."""
    result = await db.execute(
        select(Order)
        .join(OrderBooster, OrderBooster.order_id == Order.id)
        .options(
            selectinload(Order.service),
            selectinload(Order.order_boosters),
        )
        .where(
            OrderBooster.booster_id == user.id,
            OrderBooster.status == OrderBoosterStatus.INVITED,
        )
        .order_by(OrderBooster.invitation_expires_at.asc())
    )
    orders = result.scalars().unique().all()

    responses = []
    for order in orders:
        svc = order.service
        # Find the INVITED OrderBooster from eager-loaded relationship (no extra query)
        ob = next(
            (ob for ob in order.order_boosters
             if ob.booster_id == user.id and ob.status == OrderBoosterStatus.INVITED),
            None,
        )
        payout = estimate_payout_per_booster(order.total_gold, order.required_boosters, get_settings().booster_earnings_rate_bp) if ob else 0

        responses.append(
            AssignedOrderResponse(
                id=order.id,
                order_number=order.order_number,
                status=order.status,
                total_gold=order.total_gold,
                character_name=order.character_name,
                character_realm=order.character_realm,
                character_class=order.character_class,
                faction=order.faction,
                region=order.region,
                notes=order.notes,
                created_at=order.created_at,
                required_boosters=order.required_boosters,
                selected_options=order.selected_options,
                service_name=svc.name if svc else None,
                service_category=svc.category.value if svc else None,
                estimated_minutes=svc.estimated_minutes if svc else None,
                payout_amount=payout,
                invitation_expires_at=ob.invitation_expires_at if ob else None,
            )
        )

    return responses


@router.get("/my-earnings", response_model=BoosterEarningsResponse)
async def get_my_earnings(
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """Get aggregated earnings for the current booster.

    Returns pending (UNPAID), confirmed (PAID), and lifetime totals
    along with the 50 most recent earnings entries.
    """
    base_filter = [
        OrderBooster.booster_id == user.id,
        OrderBooster.status.in_([OrderBoosterStatus.ACTIVE, OrderBoosterStatus.COMPLETED]),
    ]

    # SQL expression for payout with NULL fallback
    settings = get_settings()
    payout_expr = func.coalesce(
        OrderBooster.payout_amount,
        func.floor(Order.total_gold * literal(settings.booster_earnings_rate_bp) / literal(10000) / Order.required_boosters),
    )

    # SQL-level aggregation — avoids loading all rows into Python memory
    agg_result = await db.execute(
        select(
            func.coalesce(func.sum(case(
                (OrderBooster.payment_status == PaymentStatus.UNPAID, payout_expr),
                else_=0,
            )), 0).label("pending_earnings"),
            func.coalesce(func.sum(case(
                (OrderBooster.payment_status == PaymentStatus.PAID, payout_expr),
                else_=0,
            )), 0).label("confirmed_earnings"),
        )
        .select_from(OrderBooster)
        .join(Order, OrderBooster.order_id == Order.id)
        .where(*base_filter)
    )
    agg_row = agg_result.one()
    pending_earnings = int(agg_row.pending_earnings)
    confirmed_earnings = int(agg_row.confirmed_earnings)

    # Recent entries with SQL-level LIMIT
    entries_result = await db.execute(
        select(OrderBooster, Order, Service)
        .join(Order, OrderBooster.order_id == Order.id)
        .join(Service, Order.service_id == Service.id, isouter=True)
        .where(*base_filter)
        .order_by(Order.created_at.desc())
        .limit(50)
    )

    entries: list[EarningsEntryResponse] = []
    for ob, order, service in entries_result.all():
        amount = ob.payout_amount
        if amount is None:
            amount = estimate_payout_per_booster(order.total_gold, order.required_boosters, get_settings().booster_earnings_rate_bp)

        if ob.payment_status == PaymentStatus.PAID:
            status_label = "confirmed"
        elif ob.payment_status == PaymentStatus.UNPAID:
            status_label = "pending"
        else:
            continue

        entries.append(
            EarningsEntryResponse(
                order_id=str(order.id),
                order_number=order.order_number,
                service_name=service.name if service else "[Deleted Service]",
                gold_amount=amount,
                status=status_label,
                completed_at=order.completed_at,
            )
        )

    return BoosterEarningsResponse(
        pending_earnings=pending_earnings,
        confirmed_earnings=confirmed_earnings,
        lifetime_earnings=pending_earnings + confirmed_earnings,
        recent_entries=entries,
    )


@router.get("/my-performance", response_model=BoosterPerformanceResponse)
async def get_my_performance(
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """Get performance metrics for the current booster.

    Returns total completions, average rating, average response time,
    acceptance rate, and recent completions list.
    """
    # 1. Acceptance rate + response time from OrderBooster
    agg_result = await db.execute(
        select(
            func.count().filter(
                OrderBooster.status.in_([
                    OrderBoosterStatus.ACCEPTED,
                    OrderBoosterStatus.ACTIVE,
                    OrderBoosterStatus.COMPLETED,
                ])
            ).label("accepted_count"),
            func.count().filter(
                OrderBooster.status != OrderBoosterStatus.REASSIGNED
            ).label("total_invitations"),
            func.avg(
                func.extract('epoch', OrderBooster.accepted_at - OrderBooster.invited_at) / 60.0
            ).filter(
                OrderBooster.accepted_at.isnot(None)
            ).label("avg_response_minutes"),
        )
        .where(OrderBooster.booster_id == user.id)
    )
    agg_row = agg_result.one()
    accepted_count = int(agg_row.accepted_count)
    total_invitations = int(agg_row.total_invitations)
    avg_response_minutes = float(agg_row.avg_response_minutes) if agg_row.avg_response_minutes is not None else None

    if total_invitations > 0:
        acceptance_rate = round(accepted_count / total_invitations, 4)
    else:
        acceptance_rate = None

    if avg_response_minutes is not None:
        avg_response_minutes = round(avg_response_minutes, 1)

    # 2. Average rating from reviews (query Review table directly for accuracy)
    # Join to Order and filter by COMPLETED status for defense-in-depth (AC2)
    rating_result = await db.execute(
        select(
            func.avg(Review.rating).label("avg_rating"),
            func.count(Review.id).label("review_count"),
        )
        .join(Order, Review.order_id == Order.id)
        .where(Review.booster_id == user.id, Order.status == OrderStatus.COMPLETED)
    )
    rating_row = rating_result.one()
    review_count = int(rating_row.review_count)
    average_rating = round(float(rating_row.avg_rating), 1) if rating_row.avg_rating is not None else None

    # 3. Total completions from denormalized field
    total_completions = user.total_completed

    # 4. Recent completions with optional rating
    completions_result = await db.execute(
        select(OrderBooster, Order, Service, Review)
        .join(Order, OrderBooster.order_id == Order.id)
        .join(Service, Order.service_id == Service.id, isouter=True)
        .outerjoin(Review, and_(Review.order_id == Order.id, Review.booster_id == user.id))
        .where(
            OrderBooster.booster_id == user.id,
            OrderBooster.status == OrderBoosterStatus.COMPLETED,
        )
        .order_by(OrderBooster.completed_at.desc())
        .limit(20)
    )

    recent_completions: list[RecentCompletionEntry] = []
    seen_order_ids: set[str] = set()
    for ob, order, service, review in completions_result.all():
        oid = str(order.id)
        if oid in seen_order_ids:
            continue
        seen_order_ids.add(oid)
        recent_completions.append(
            RecentCompletionEntry(
                order_id=oid,
                order_number=order.order_number,
                service_name=service.name if service else "[Deleted Service]",
                completed_at=ob.completed_at,
                rating=review.rating if review else None,
            )
        )

    return BoosterPerformanceResponse(
        total_completions=total_completions,
        average_rating=average_rating,
        review_count=review_count,
        avg_response_time_minutes=avg_response_minutes,
        acceptance_rate=acceptance_rate,
        recent_completions=recent_completions,
    )


def _compute_delta(current: float | int | None, previous: float | int | None) -> float | None:
    """Compute percentage delta: (current - previous) / previous * 100.

    Returns None if previous is zero/None or current is None.
    """
    if current is None or previous is None or previous == 0:
        return None
    return round((current - previous) / previous * 100, 1)


@router.get("/my-performance/trends", response_model=PerformanceTrendsResponse)
async def get_performance_trends(
    start_date: date | None = None,
    end_date: date | None = None,
    granularity: str = Query("week"),
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """Get historical trend data for the current booster's performance.

    Returns per-period aggregates (completions, avg rating, avg response time,
    earnings) bucketed by week or month, plus comparison deltas vs the previous
    equivalent period.
    """
    if granularity not in ("week", "month"):
        raise HTTPException(422, "granularity must be 'week' or 'month'")

    if end_date is None:
        end_date = datetime.now(timezone.utc).date()
    if start_date is None:
        start_date = end_date - timedelta(weeks=12)

    start_dt = datetime.combine(start_date, time.min)
    end_dt = datetime.combine(end_date + timedelta(days=1), time.min)

    # Previous equivalent period for comparison
    duration = end_date - start_date
    prev_start_dt = datetime.combine(start_date - duration, time.min)

    # Payout expression with NULL fallback (reuse /my-earnings formula)
    settings = get_settings()
    payout_expr = func.coalesce(
        OrderBooster.payout_amount,
        func.floor(Order.total_gold * literal(settings.booster_earnings_rate_bp) / literal(10000) / Order.required_boosters),
    )

    trunc_expr = func.date_trunc(granularity, OrderBooster.completed_at)

    # Query 1: Per-period trend data points
    data_result = await db.execute(
        select(
            trunc_expr.label("period"),
            func.count().label("completions"),
            func.avg(Review.rating).label("avg_rating"),
            func.avg(
                func.extract('epoch', OrderBooster.accepted_at - OrderBooster.invited_at) / 60.0
            ).filter(OrderBooster.accepted_at.isnot(None)).label("avg_response_minutes"),
            func.sum(payout_expr).label("earnings"),
        )
        .select_from(OrderBooster)
        .join(Order, OrderBooster.order_id == Order.id)
        .outerjoin(Review, and_(Review.order_id == OrderBooster.order_id, Review.booster_id == user.id))
        .where(
            OrderBooster.booster_id == user.id,
            OrderBooster.status == OrderBoosterStatus.COMPLETED,
            OrderBooster.completed_at >= start_dt,
            OrderBooster.completed_at < end_dt,
        )
        .group_by(trunc_expr)
        .order_by(trunc_expr)
    )

    trend_points: list[PerformanceTrendPoint] = []
    for row in data_result.all():
        trend_points.append(PerformanceTrendPoint(
            period=row.period.date().isoformat(),
            completions=int(row.completions),
            avg_rating=round(float(row.avg_rating), 1) if row.avg_rating is not None else None,
            avg_response_time_minutes=round(float(row.avg_response_minutes), 1) if row.avg_response_minutes is not None else None,
            earnings=int(row.earnings) if row.earnings is not None else 0,
        ))

    # Query 2: Aggregates for current + previous periods (comparison)
    comp_result = await db.execute(
        select(
            case(
                (OrderBooster.completed_at >= start_dt, "current"),
                else_="previous",
            ).label("period_type"),
            func.count().label("completions"),
            func.avg(Review.rating).label("avg_rating"),
            func.avg(
                func.extract('epoch', OrderBooster.accepted_at - OrderBooster.invited_at) / 60.0
            ).filter(OrderBooster.accepted_at.isnot(None)).label("avg_response_minutes"),
            func.sum(payout_expr).label("earnings"),
        )
        .select_from(OrderBooster)
        .join(Order, OrderBooster.order_id == Order.id)
        .outerjoin(Review, and_(Review.order_id == OrderBooster.order_id, Review.booster_id == user.id))
        .where(
            OrderBooster.booster_id == user.id,
            OrderBooster.status == OrderBoosterStatus.COMPLETED,
            OrderBooster.completed_at >= prev_start_dt,
            OrderBooster.completed_at < end_dt,
        )
        .group_by("period_type")
    )

    current_agg = {"completions": 0, "avg_rating": None, "avg_response_minutes": None, "earnings": 0}
    prev_agg = {"completions": 0, "avg_rating": None, "avg_response_minutes": None, "earnings": 0}
    for row in comp_result.all():
        target = current_agg if row.period_type == "current" else prev_agg
        target["completions"] = int(row.completions)
        target["avg_rating"] = float(row.avg_rating) if row.avg_rating is not None else None
        target["avg_response_minutes"] = float(row.avg_response_minutes) if row.avg_response_minutes is not None else None
        target["earnings"] = int(row.earnings) if row.earnings is not None else 0

    comparison = PeriodComparison(
        completions_delta=_compute_delta(current_agg["completions"], prev_agg["completions"]),
        rating_delta=_compute_delta(current_agg["avg_rating"], prev_agg["avg_rating"]),
        response_time_delta=_compute_delta(current_agg["avg_response_minutes"], prev_agg["avg_response_minutes"]),
        earnings_delta=_compute_delta(current_agg["earnings"], prev_agg["earnings"]),
    )

    return PerformanceTrendsResponse(
        data=trend_points,
        comparison=comparison,
        start_date=start_date.isoformat(),
        end_date=end_date.isoformat(),
        granularity=granularity,
    )


@router.get("/my-performance/percentiles", response_model=BoosterPercentilesResponse)
async def get_performance_percentiles(
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """Get the current booster's percentile rankings relative to all active peers.

    Uses PERCENT_RANK() window functions across all boosters with at least 1
    completed order. Returns percentile values (0.0-1.0) where 1.0 = best.
    No individual booster data is exposed — only the requesting booster's own
    percentile ranks and the total peer count.
    """
    # CTE: per-booster aggregates for boosters with >= 1 completion
    booster_agg = (
        select(
            OrderBooster.booster_id,
            func.count().label("completions"),
            func.avg(
                func.extract('epoch', OrderBooster.accepted_at - OrderBooster.invited_at) / 60.0
            ).filter(OrderBooster.accepted_at.isnot(None)).label("avg_response_minutes"),
        )
        .where(OrderBooster.status == OrderBoosterStatus.COMPLETED)
        .group_by(OrderBooster.booster_id)
        .having(func.count() >= 1)
        .cte("booster_agg")
    )

    # CTE: per-booster rating averages
    booster_ratings = (
        select(
            Review.booster_id,
            func.avg(Review.rating).label("avg_rating"),
        )
        .join(Order, Review.order_id == Order.id)
        .where(Order.status == OrderStatus.COMPLETED)
        .group_by(Review.booster_id)
        .cte("booster_ratings")
    )

    # CTE: per-booster acceptance rates
    booster_acceptance = (
        select(
            OrderBooster.booster_id,
            (
                func.count().filter(
                    OrderBooster.status.in_([
                        OrderBoosterStatus.ACCEPTED,
                        OrderBoosterStatus.ACTIVE,
                        OrderBoosterStatus.COMPLETED,
                    ])
                ).cast(Float)
                / func.count().filter(
                    OrderBooster.status != OrderBoosterStatus.REASSIGNED
                ).cast(Float)
            ).label("acceptance_rate"),
        )
        .group_by(OrderBooster.booster_id)
        .having(func.count().filter(OrderBooster.status != OrderBoosterStatus.REASSIGNED) > 0)
        .cte("booster_acceptance")
    )

    # Main query: compute PERCENT_RANK for the target booster across all peers
    ranked = (
        select(
            booster_agg.c.booster_id,
            booster_agg.c.completions,
            booster_agg.c.avg_response_minutes,
            booster_ratings.c.avg_rating,
            booster_acceptance.c.acceptance_rate,
            func.percent_rank().over(
                order_by=booster_agg.c.completions.asc()
            ).label("completions_pctile"),
            func.percent_rank().over(
                order_by=booster_ratings.c.avg_rating.asc().nulls_first()
            ).label("rating_pctile"),
            # Response time: lower is better, so ORDER BY DESC (fastest = highest rank)
            func.percent_rank().over(
                order_by=booster_agg.c.avg_response_minutes.desc().nulls_first()
            ).label("response_time_pctile"),
            func.percent_rank().over(
                order_by=booster_acceptance.c.acceptance_rate.asc().nulls_first()
            ).label("acceptance_rate_pctile"),
        )
        .select_from(booster_agg)
        .outerjoin(booster_ratings, booster_agg.c.booster_id == booster_ratings.c.booster_id)
        .outerjoin(booster_acceptance, booster_agg.c.booster_id == booster_acceptance.c.booster_id)
    ).subquery("ranked")

    # Get total peer count
    peer_count_result = await db.execute(
        select(func.count()).select_from(booster_agg)
    )
    peer_count = int(peer_count_result.scalar_one())

    if peer_count == 0:
        return BoosterPercentilesResponse(peer_count=0)

    # Single booster edge case: PERCENT_RANK returns 0.0 for 1 row; override to 1.0
    if peer_count == 1:
        # Check if the single booster is the requesting user
        single_check = await db.execute(
            select(booster_agg.c.booster_id).limit(1)
        )
        single_id = single_check.scalar_one_or_none()
        if single_id == user.id:
            return BoosterPercentilesResponse(
                completions_percentile=1.0,
                rating_percentile=1.0,
                response_time_percentile=1.0,
                acceptance_rate_percentile=1.0,
                peer_count=1,
            )
        return BoosterPercentilesResponse(peer_count=1)

    # Fetch the requesting booster's percentile row
    result = await db.execute(
        select(ranked).where(ranked.c.booster_id == user.id)
    )
    row = result.one_or_none()

    if row is None:
        return BoosterPercentilesResponse(peer_count=peer_count)

    return BoosterPercentilesResponse(
        completions_percentile=round(float(row.completions_pctile), 3) if row.completions_pctile is not None else None,
        rating_percentile=round(float(row.rating_pctile), 3) if row.rating_pctile is not None else None,
        response_time_percentile=round(float(row.response_time_pctile), 3) if row.response_time_pctile is not None else None,
        acceptance_rate_percentile=round(float(row.acceptance_rate_pctile), 3) if row.acceptance_rate_pctile is not None else None,
        peer_count=peer_count,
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

    return OrderDetailResponse.model_validate(order)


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


@router.post("", response_model=OrderResponse)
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
        # Custom order — price TBD by admin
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
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    client_ip = forwarded or (request.client.host if request.client else None)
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
                user_name=current_user.username,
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
                user_name=current_user.username,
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

    # Notify BEFORE commit — creates DB notification records via flush()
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

            # Process advertiser tier: snapshot rate, accumulate gold, upgrade if threshold crossed
            await _process_advertiser_tier(db, order)

            # Process customer loyalty tier: promote if lifetime order count crosses threshold
            await _process_customer_loyalty_tier(db, order)

            # Process customer milestones: reuse completed count to avoid duplicate query
            _completed_count = await get_customer_completed_count(db, order.customer_id) if order.customer_id else None
            await _process_customer_milestones(db, order, completed_count=_completed_count)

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

    # Process advertiser tier: snapshot rate, accumulate gold, upgrade if threshold crossed
    await _process_advertiser_tier(db, order)

    # Process customer loyalty tier: promote if lifetime order count crosses threshold
    await _process_customer_loyalty_tier(db, order)

    # Process customer milestones: reuse completed count to avoid duplicate query
    _completed_count = await get_customer_completed_count(db, order.customer_id) if order.customer_id else None
    await _process_customer_milestones(db, order, completed_count=_completed_count)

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


# ==================== ROLL SYSTEM ENDPOINTS ====================

async def notify_bot_roll_started(order_number: str, roll_ends_at: datetime, total_gold: int, service_name: str):
    """Notify the bot that rolling has started for an order."""
    try:
        async with httpx.AsyncClient() as client:
            await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/roll-started",
                json={
                    "order_number": order_number,
                    "roll_ends_at": roll_ends_at.isoformat(),
                    "total_gold": total_gold,
                    "service_name": service_name
                },
                headers={"X-Bot-Key": BOT_API_KEY},
                timeout=10.0
            )
            logger.info("Notified bot of roll start: %s", order_number)
    except httpx.HTTPError as e:
        logger.warning("Failed to notify bot of roll start %s: %s", order_number, e)


async def notify_bot_roll_winner(order_number: str, winner_discord_id: str, roll_value: int):
    """Notify the bot about the roll winner."""
    try:
        async with httpx.AsyncClient() as client:
            await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/roll-winner",
                json={
                    "order_number": order_number,
                    "winner_discord_id": winner_discord_id,
                    "roll_value": roll_value
                },
                headers={"X-Bot-Key": BOT_API_KEY},
                timeout=10.0
            )
            logger.info("Notified bot of roll winner: %s", order_number)
    except httpx.HTTPError as e:
        logger.warning("Failed to notify bot of roll winner %s: %s", order_number, e)


@router.post("/{order_id}/start-roll", response_model=OrderResponse)
async def start_roll(
    order_id: UUID,
    data: StartRollRequest,
    background_tasks: BackgroundTasks,
    user: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db)
):
    """Start roll period for an order (admin only). Order must be confirmed."""
    result = await db.execute(
        select(Order)
        .options(selectinload(Order.service))
        .where(Order.id == order_id)
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.status != OrderStatus.CONFIRMED:
        raise HTTPException(status_code=400, detail="Order must be confirmed to start roll")

    # Set roll end time and change status via state machine
    await execute_status_transition(
        db=db,
        order=order,
        new_status=OrderStatus.ROLLING,
        actor_type=ActorType.ADMIN,
        actor_id=user.id,
    )
    order.roll_ends_at = _utc_now_naive() + timedelta(minutes=data.roll_duration_minutes)

    await db.commit()
    await db.refresh(order)

    await manager.broadcast({
        "type": "rolling_update",
        "data": {
            "order_id": str(order.id),
            "order_number": order.order_number,
        }
    })

    # Notify bot to announce roll in Discord
    service_name = order.service.name if order.service else "[Unknown Service]"
    background_tasks.add_task(
        notify_bot_roll_started,
        order.order_number,
        order.roll_ends_at,
        order.total_gold,
        service_name
    )

    return OrderResponse.model_validate(order)


@router.post("/{order_id}/roll", response_model=OrderRollResult)
async def roll_on_order(
    order_id: UUID,
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Booster rolls on an order. Only during active roll period."""
    result = await db.execute(
        select(Order)
        .options(selectinload(Order.rolls).selectinload(OrderRoll.booster))
        .where(Order.id == order_id)
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.status != OrderStatus.ROLLING:
        raise HTTPException(status_code=400, detail="Order is not open for rolling")

    # Check if roll period has ended
    if order.roll_ends_at and _utc_now_naive() > order.roll_ends_at:
        raise HTTPException(status_code=400, detail="Roll period has ended")

    # Check if user already rolled
    existing_roll = next((r for r in order.rolls if r.booster_id == user.id), None)
    if existing_roll:
        raise HTTPException(status_code=400, detail="You have already rolled on this order")

    # Generate random roll value (1-100)
    roll_value = random.randint(1, 100)

    # Create roll entry
    new_roll = OrderRoll(
        order_id=order.id,
        booster_id=user.id,
        roll_value=roll_value
    )
    db.add(new_roll)
    await db.commit()

    await manager.broadcast({
        "type": "rolling_update",
        "data": {
            "order_id": str(order.id),
            "order_number": order.order_number,
        }
    })

    # Refresh to get updated rolls
    await db.refresh(order)
    result = await db.execute(
        select(Order)
        .options(selectinload(Order.rolls).selectinload(OrderRoll.booster))
        .where(Order.id == order_id)
    )
    order = result.scalar_one()

    # Build roll responses with usernames
    roll_responses = [
        OrderRollResponse(
            id=r.id,
            booster_id=r.booster_id,
            booster_username=r.booster.discord_username if r.booster else None,
            roll_value=r.roll_value,
            rolled_at=r.rolled_at
        )
        for r in sorted(order.rolls, key=lambda x: x.roll_value, reverse=True)
    ]

    return OrderRollResult(
        order_id=order.id,
        order_number=order.order_number,
        roll_value=roll_value,
        current_rolls=roll_responses,
        roll_ends_at=order.roll_ends_at
    )


@router.get("/{order_id}/rolls", response_model=list[OrderRollResponse])
async def get_order_rolls(
    order_id: UUID,
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Get all rolls for an order."""
    result = await db.execute(
        select(Order)
        .options(selectinload(Order.rolls).selectinload(OrderRoll.booster))
        .where(Order.id == order_id)
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    # Build roll responses with usernames, sorted by roll value descending
    roll_responses = [
        OrderRollResponse(
            id=r.id,
            booster_id=r.booster_id,
            booster_username=r.booster.discord_username if r.booster else None,
            roll_value=r.roll_value,
            rolled_at=r.rolled_at
        )
        for r in sorted(order.rolls, key=lambda x: x.roll_value, reverse=True)
    ]

    return roll_responses


@router.post("/{order_id}/end-roll", response_model=RollWinnerResponse)
async def end_roll(
    order_id: UUID,
    background_tasks: BackgroundTasks,
    user: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db)
):
    """End roll period and determine winner (admin only). Highest roll wins."""
    result = await db.execute(
        select(Order)
        .options(
            selectinload(Order.rolls).selectinload(OrderRoll.booster),
            selectinload(Order.service),
        )
        .where(Order.id == order_id)
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.status != OrderStatus.ROLLING:
        raise HTTPException(status_code=400, detail="Order is not in rolling state")

    # Find highest roll
    if not order.rolls:
        # No rolls - revert to confirmed via state machine
        await execute_status_transition(
            db=db,
            order=order,
            new_status=OrderStatus.CONFIRMED,
            actor_type=ActorType.ADMIN,
            actor_id=user.id,
        )
        order.roll_ends_at = None
        await db.commit()
        await db.refresh(order)

        await manager.broadcast({
            "type": "rolling_update",
            "data": {
                "order_id": str(order.id),
                "order_number": order.order_number,
            }
        })

        return RollWinnerResponse(
            order_id=order.id,
            order_number=order.order_number,
            winner_id=None,
            winner_username=None,
            winning_roll=None,
            all_rolls=[]
        )

    # Find winner (highest roll)
    sorted_rolls = sorted(order.rolls, key=lambda x: x.roll_value, reverse=True)
    winning_roll = sorted_rolls[0]

    # Assign order to winner
    order.booster_id = winning_roll.booster_id
    order.roll_winner_id = winning_roll.booster_id
    order.roll_ends_at = None

    # Dual-write: create OrderBooster record for lead booster
    from app.services.assembly_service import AssemblyService

    if order.required_boosters > 1:
        # Multi-booster: immediate ACTIVE, enters assembly
        order_booster = OrderBooster(
            order_id=order.id,
            booster_id=winning_roll.booster_id,
            role=BoosterRole.LEAD,
            status=OrderBoosterStatus.ACTIVE,
            invited_at=_utc_now_naive(),
            accepted_at=_utc_now_naive(),
        )
        db.add(order_booster)
        await AssemblyService().begin_assembly(db, order)
        await execute_status_transition(
            db=db,
            order=order,
            new_status=OrderStatus.CONFIRMED,
            actor_type=ActorType.ADMIN,
            actor_id=user.id,
        )
    else:
        # Single-booster: INVITED with acceptance timeout
        now = _utc_now_naive()
        order_booster = OrderBooster(
            order_id=order.id,
            booster_id=winning_roll.booster_id,
            role=BoosterRole.LEAD,
            status=OrderBoosterStatus.INVITED,
            invited_at=now,
            invitation_expires_at=now + timedelta(minutes=INVITATION_TIMEOUT_MINUTES),
        )
        db.add(order_booster)
        await execute_status_transition(
            db=db,
            order=order,
            new_status=OrderStatus.CONFIRMED,
            actor_type=ActorType.ADMIN,
            actor_id=user.id,
        )

    # Save fields before commit/refresh to avoid MissingGreenlet
    is_single_booster = order.required_boosters == 1
    booster_assigned_id = str(winning_roll.booster_id)
    ob_expires_at = order_booster.invitation_expires_at
    service_name = order.service.name if order.service else None
    order_total_gold = order.total_gold
    order_required_boosters = order.required_boosters
    saved_order_id = order.id
    saved_order_number = order.order_number

    # Build roll responses BEFORE commit (relationships are still loaded)
    roll_responses = [
        OrderRollResponse(
            id=r.id,
            booster_id=r.booster_id,
            booster_username=r.booster.discord_username if r.booster else None,
            roll_value=r.roll_value,
            rolled_at=r.rolled_at
        )
        for r in sorted_rolls
    ]
    winner_username = winning_roll.booster.discord_username if winning_roll.booster else None
    winner_discord_id = winning_roll.booster.discord_id if winning_roll.booster else None
    winner_roll_value = winning_roll.roll_value

    await db.commit()

    await manager.broadcast({
        "type": "rolling_update",
        "data": {
            "order_id": str(saved_order_id),
            "order_number": saved_order_number,
        }
    })

    # Notify the assigned booster for single-booster orders (acceptance step)
    if is_single_booster:
        await manager.send_personal({
            "type": "booster_assigned",
            "data": {
                "order_id": str(saved_order_id),
                "order_number": saved_order_number,
                "booster_id": booster_assigned_id,
                "service_name": service_name,
                "total_gold": order_total_gold,
                "payout_amount": calculate_payout_per_booster(order_total_gold, order_required_boosters, get_settings().booster_earnings_rate_bp),
                "invitation_expires_at": ob_expires_at.isoformat() if ob_expires_at else None,
            }
        }, booster_assigned_id)

    # Notify bot about winner
    if winner_discord_id:
        background_tasks.add_task(
            notify_bot_roll_winner,
            saved_order_number,
            winner_discord_id,
            winner_roll_value
        )

    return RollWinnerResponse(
        order_id=saved_order_id,
        order_number=saved_order_number,
        winner_id=winning_roll.booster_id,
        winner_username=winner_username,
        winning_roll=winner_roll_value,
        all_rolls=roll_responses
    )


@router.post("/{order_id}/accept-assignment", response_model=OrderResponse)
async def accept_assignment(
    order_id: UUID,
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Accept an assigned order (booster only)."""
    # Lock the order row
    result = await db.execute(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.status == OrderStatus.CANCELLED:
        raise HTTPException(status_code=400, detail="This order has been cancelled")
    if order.booster_id != user.id:
        raise HTTPException(status_code=403, detail="You are not the assigned booster")

    # Lock the OrderBooster row (separate query — FOR UPDATE + joinedload incompatible)
    ob_result = await db.execute(
        select(OrderBooster).where(
            OrderBooster.order_id == order_id,
            OrderBooster.booster_id == user.id,
            OrderBooster.status == OrderBoosterStatus.INVITED,
        ).with_for_update()
    )
    order_booster = ob_result.scalar_one_or_none()
    if not order_booster:
        raise HTTPException(status_code=400, detail="No pending assignment found")

    # Check expiry
    if order_booster.invitation_expires_at and order_booster.invitation_expires_at < _utc_now_naive():
        raise HTTPException(status_code=400, detail="Assignment has expired")

    # Transition OrderBooster to ACTIVE and lock payout
    order_booster.status = OrderBoosterStatus.ACTIVE
    order_booster.accepted_at = _utc_now_naive()
    order_booster.payout_amount = calculate_payout_per_booster(order.total_gold, order.required_boosters, get_settings().booster_earnings_rate_bp)

    # Transition order to IN_PROGRESS
    await execute_status_transition(
        db=db,
        order=order,
        new_status=OrderStatus.IN_PROGRESS,
        actor_type=ActorType.BOOSTER,
        actor_id=user.id,
    )

    # Auto-set initial tracking step to WAITING
    await execute_step_transition(
        db=db,
        order=order,
        new_step=BoostStep.WAITING,
        actor_type=ActorType.SYSTEM,
        actor_id=None,
    )

    await db.flush()

    # Save IDs before commit to avoid MissingGreenlet
    customer_id = str(order.customer_id)
    booster_username = user.discord_username
    order_id_str = str(order.id)

    await db.commit()

    # Eagerly reload order with service for response
    reload_result = await db.execute(
        select(Order)
        .options(selectinload(Order.service))
        .where(Order.id == order_id)
    )
    order = reload_result.scalar_one()

    # Notify customer that booster accepted
    await notify_booster_assigned(db, order, booster_username)

    # Broadcast order update via WebSocket
    await manager.broadcast({
        "type": "order_update",
        "data": {
            "order_id": order_id_str,
            "order_number": order.order_number,
            "status": order.status.value,
        }
    })

    return OrderResponse.model_validate(order)


@router.post("/{order_id}/decline-assignment", response_model=OrderResponse)
async def decline_assignment(
    order_id: UUID,
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Decline an assigned order (booster only). Returns order to queue."""
    # Lock the order row
    result = await db.execute(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.status == OrderStatus.CANCELLED:
        raise HTTPException(status_code=400, detail="This order has been cancelled")
    if order.booster_id != user.id:
        raise HTTPException(status_code=403, detail="You are not the assigned booster")

    # Lock the OrderBooster row
    ob_result = await db.execute(
        select(OrderBooster).where(
            OrderBooster.order_id == order_id,
            OrderBooster.booster_id == user.id,
            OrderBooster.status == OrderBoosterStatus.INVITED,
        ).with_for_update()
    )
    order_booster = ob_result.scalar_one_or_none()
    if not order_booster:
        raise HTTPException(status_code=400, detail="No pending assignment found")

    # Decline: set status, clear assignment
    order_booster.status = OrderBoosterStatus.DECLINED
    order.booster_id = None
    order.roll_winner_id = None
    # Order stays CONFIRMED — returns to queue

    order_id_str = str(order.id)

    await db.commit()

    # Reload order for response
    reload_result = await db.execute(
        select(Order)
        .options(selectinload(Order.service))
        .where(Order.id == order_id)
    )
    order = reload_result.scalar_one()

    # Broadcast order update so queue refreshes
    await manager.broadcast({
        "type": "order_update",
        "data": {
            "order_id": order_id_str,
            "order_number": order.order_number,
            "status": order.status.value,
        }
    })

    return OrderResponse.model_validate(order)


def _verify_bot_key(request: Request):
    """Verify bot API key for bot-only endpoints."""
    x_bot_key = request.headers.get("X-Bot-Key")
    if not x_bot_key:
        raise HTTPException(status_code=401, detail="Not authenticated")
    if secrets.compare_digest(x_bot_key, BOT_API_KEY):
        return True
    # During key rotation, accept previous key as fallback
    previous_key = _settings.previous_bot_api_key
    if previous_key and secrets.compare_digest(x_bot_key, previous_key):
        return True
    raise HTTPException(status_code=401, detail="Not authenticated")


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


@router.get("/rolling/active", response_model=list[OrderResponse])
async def get_active_rolls(
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Get all orders currently open for rolling."""
    result = await db.execute(
        select(Order)
        .options(selectinload(Order.rolls))
        .where(Order.status == OrderStatus.ROLLING)
        .order_by(Order.roll_ends_at.asc())
        .limit(100)
    )
    orders = result.scalars().all()

    # Add roll_count to each order response
    responses = []
    for order in orders:
        response = OrderResponse.model_validate(order)
        response.roll_count = len(order.rolls)
        responses.append(response)

    return responses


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
