"""Advertiser endpoints for order management and earnings."""
import json
import logging
from uuid import UUID
from datetime import datetime
import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from sqlalchemy.orm import selectinload
from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger(__name__)

from app.config import get_settings
from app.database import get_db
from app.middleware import rate_limit_advertiser_orders
from app.routers.orders._helpers import announce_new_order
from app.services.auth import get_advertiser_or_admin
from app.services.order_service import (
    bundle_contents, find_or_create_customer, generate_order_number, sell_bundle, team_for,
)
from app.models.user import User
from app.models.order import CUSTOM_REQUEST, Order, OrderStatus, Faction, Region
from app.models.service import Service
from app.utils.code_generation import generate_payment_code
from app.models.advertiser_payment import AdvertiserPayment, AdvertiserPaymentStatus
from app.models.marketing import (
    AdvertiserTier, Bundle, BundleItem, ADVERTISER_TIERS, get_advertiser_rate, get_next_tier,
    TierConfig, TierHistory, TierChangeTrigger,
)
from app.services.tier_service import get_active_configs, get_advertiser_metrics
from app.services.commission_service import format_rate_display
from app.validation import MAX_NUMBER, CharacterName, ClassName, DiscordId, OrderNotes, RealmName, refuse_bundle_mark

_settings = get_settings()
BOT_WEBHOOK_URL = _settings.bot_webhook_url

router = APIRouter(prefix="/advertiser", tags=["Advertiser"])


# === Schemas ===

class AdvertiserOrderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    order_number: str
    service_name: str | None
    customer_name: str
    booster_name: str | None
    status: str
    total_gold: int
    gold_paid: int
    advertiser_cut: int
    commission_rate: float
    commission_rate_display: str  # Pre-formatted: e.g., "25.00%"
    character_name: str
    character_realm: str
    region: str
    faction: str
    created_at: datetime
    completed_at: datetime | None


class AdvertiserOrderListResponse(BaseModel):
    orders: list[AdvertiserOrderResponse]
    total: int
    page: int
    page_size: int


class AdvertiserEarningsResponse(BaseModel):
    total_orders: int
    completed_orders: int
    total_gold_generated: int
    total_earnings: int
    pending_earnings: int
    paid_out: int
    unpaid: int
    current_tier: str
    current_rate: float
    current_rate_display: str
    next_tier_threshold: int | None
    gold_to_next_tier: int | None
    progress_percentage: float


class CommissionEntry(BaseModel):
    order_id: str
    order_number: str
    service_name: str | None
    order_gold: int
    commission_rate_bp: int
    commission_rate_display: str
    commission_gold: int
    status: str
    created_at: datetime
    completed_at: datetime | None


class PipelineSection(BaseModel):
    count: int
    total_commission_gold: int
    entries: list[CommissionEntry]


class CommissionPipelineResponse(BaseModel):
    pending: PipelineSection
    confirmed: PipelineSection
    paid: PipelineSection
    current_tier: str
    current_rate_display: str


class CreateOrderRequest(BaseModel):
    model_config = ConfigDict()  # strict=True removed: FastAPI validate_python rejects string-to-UUID/enum coercion in strict mode

    customer_discord_id: DiscordId = Field(..., description="Customer's Discord ID")
    service_id: UUID | None = Field(None, description="Service ID (optional for custom orders)")
    service_name: str | None = Field(None, max_length=200, description="Custom service name if no service_id")
    bundle_id: UUID | None = Field(
        None, description="Bundle sold: its services decide the boosters needed, and it counts as a purchase"
    )
    character_name: CharacterName
    character_realm: RealmName
    character_class: ClassName | None = None
    faction: Faction
    region: Region
    total_gold: int = Field(..., gt=0, le=MAX_NUMBER)
    notes: OrderNotes | None = None


class CreateOrderResponse(BaseModel):
    id: UUID
    order_number: str
    status: str
    total_gold: int
    message: str


# === Tier Progress Schemas ===

class TierBenefitInfo(BaseModel):
    tier: str
    display_name: str
    commission_rate_display: str
    color: str
    is_current: bool
    is_next: bool


class TierProgressResponse(BaseModel):
    current_tier: str
    current_tier_display: str
    current_rate_bp: int
    current_rate_display: str
    current_color: str
    orders_30d: int
    completion_rate: float
    completion_rate_display: str
    next_tier: str | None
    next_tier_display: str | None
    next_tier_orders_required: int | None
    next_tier_completion_required: float | None
    orders_progress_pct: float
    completion_progress_pct: float
    grace_period_active: bool
    grace_period_message: str | None
    tier_benefits: list[TierBenefitInfo]


class TierHistoryItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    old_tier: str
    new_tier: str
    trigger: str
    reason: str | None
    created_at: datetime


class TierHistoryPageResponse(BaseModel):
    items: list[TierHistoryItemResponse]
    total_count: int
    page: int
    page_size: int


# === Endpoints ===

@router.get("/orders", response_model=AdvertiserOrderListResponse)
async def list_my_orders(
    status: OrderStatus | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = Depends(get_advertiser_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """List orders created by this advertiser."""
    query = select(Order).options(
        selectinload(Order.customer),
        selectinload(Order.booster),
        selectinload(Order.service)
    ).where(Order.advertiser_id == user.id)

    if status:
        query = query.where(Order.status == status)

    # Count
    count_query = select(func.count()).select_from(Order).where(Order.advertiser_id == user.id)
    if status:
        count_query = count_query.where(Order.status == status)
    count_result = await db.execute(count_query)
    total = count_result.scalar() or 0

    # Paginate
    query = query.order_by(Order.created_at.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    orders = result.scalars().all()

    from app.services.commission_service import calculate_commission, get_rate_bp, format_rate_display

    current_rate = get_advertiser_rate(user.advertiser_tier)
    current_rate_bp = get_rate_bp(user.advertiser_tier)

    order_responses = []
    for o in orders:
        # Use basis points field when available (new orders), fall back to legacy float
        if o.advertiser_commission_rate_bp is not None:
            rate_bp = o.advertiser_commission_rate_bp
            gold_base = o.gold_paid if o.status == OrderStatus.COMPLETED else o.total_gold
            cut = calculate_commission(gold_base, rate_bp)
            rate_float = rate_bp / 10000
        elif o.status == OrderStatus.COMPLETED and o.commission_rate_at_completion is not None:
            rate_float = o.commission_rate_at_completion
            rate_bp = int(rate_float * 10000)
            cut = calculate_commission(o.gold_paid, rate_bp)
        else:
            rate_float = current_rate
            rate_bp = current_rate_bp
            gold_base = o.gold_paid if o.status == OrderStatus.COMPLETED else o.total_gold
            cut = calculate_commission(gold_base, rate_bp)

        rate_display = format_rate_display(rate_bp)

        order_responses.append(AdvertiserOrderResponse(
            id=o.id,
            order_number=o.order_number,
            service_name=o.sold_as(o.service) or "[Custom]",
            customer_name=o.customer.discord_username if o.customer else "Unknown",
            booster_name=o.booster.discord_username if o.booster else None,
            status=o.status.value,
            total_gold=o.total_gold,
            gold_paid=o.gold_paid,
            advertiser_cut=cut,
            commission_rate=rate_float,
            commission_rate_display=rate_display,
            character_name=o.character_name,
            character_realm=o.character_realm,
            region=o.region.value,
            faction=o.faction.value,
            created_at=o.created_at,
            completed_at=o.completed_at,
        ))

    return AdvertiserOrderListResponse(
        orders=order_responses,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/commission-pipeline", response_model=CommissionPipelineResponse)
async def get_commission_pipeline(
    user: User = Depends(get_advertiser_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Get commission pipeline grouped by Pending, Confirmed, and Paid."""
    from app.services.commission_service import calculate_commission, get_rate_bp, format_rate_display

    current_rate_bp = get_rate_bp(user.advertiser_tier)

    # Determine which orders have been paid out via confirmed AdvertiserPayments
    # AdvertiserPayment.order_ids is a TEXT field containing JSON array of order IDs
    paid_payment_result = await db.execute(
        select(AdvertiserPayment.order_ids).where(
            AdvertiserPayment.advertiser_id == user.id,
            AdvertiserPayment.status == AdvertiserPaymentStatus.CONFIRMED.value
        )
    )
    paid_order_ids: set[str] = set()
    for row in paid_payment_result.scalars().all():
        if row:
            try:
                ids = json.loads(row)
                if isinstance(ids, list):
                    paid_order_ids.update(str(oid) for oid in ids)
            except (json.JSONDecodeError, TypeError):
                pass

    pending_statuses = [OrderStatus.PENDING, OrderStatus.CONFIRMED, OrderStatus.ROLLING]
    confirmed_statuses = [OrderStatus.IN_PROGRESS, OrderStatus.COMPLETED]

    # SQL count for pending (used when count > entries cap to decide full-load path)
    pending_count_result = await db.execute(
        select(func.count())
        .select_from(Order)
        .where(Order.advertiser_id == user.id, Order.status.in_(pending_statuses))
    )
    pending_count = pending_count_result.scalar() or 0

    ENTRIES_CAP = 50

    # Helper to build commission entry from an Order
    def _build_entry(o: Order) -> CommissionEntry:
        if o.advertiser_commission_rate_bp is not None:
            rate_bp = o.advertiser_commission_rate_bp
        elif o.status == OrderStatus.COMPLETED and o.commission_rate_at_completion is not None:
            rate_bp = int(o.commission_rate_at_completion * 10000)
        else:
            rate_bp = current_rate_bp
        gold_base = o.gold_paid if o.status == OrderStatus.COMPLETED else o.total_gold
        commission_gold = calculate_commission(gold_base, rate_bp)
        return CommissionEntry(
            order_id=str(o.id),
            order_number=o.order_number,
            service_name=o.sold_as(o.service),
            order_gold=gold_base,
            commission_rate_bp=rate_bp,
            commission_rate_display=format_rate_display(rate_bp),
            commission_gold=commission_gold,
            status=o.status.value,
            created_at=o.created_at,
            completed_at=o.completed_at,
        )

    # Pending entries
    pending_result = await db.execute(
        select(Order).options(selectinload(Order.service))
        .where(Order.advertiser_id == user.id, Order.status.in_(pending_statuses))
        .order_by(Order.created_at.desc())
        .limit(ENTRIES_CAP)
    )
    pending_orders = pending_result.scalars().all()
    pending_entries = [_build_entry(o) for o in pending_orders]
    pending_commission_total = sum(e.commission_gold for e in pending_entries)
    # For accuracy when count > cap, use SQL aggregate commission
    if pending_count > ENTRIES_CAP:
        # Fall back to summing from all entries (can't do SQL commission calc easily)
        all_pending = await db.execute(
            select(Order)
            .where(Order.advertiser_id == user.id, Order.status.in_(pending_statuses))
        )
        pending_commission_total = 0
        for o in all_pending.scalars().all():
            if o.advertiser_commission_rate_bp is not None:
                rate_bp = o.advertiser_commission_rate_bp
            else:
                rate_bp = current_rate_bp
            pending_commission_total += calculate_commission(o.total_gold, rate_bp)

    # Confirmed/Paid entries: load all confirmed-status orders, split by paid_order_ids
    confirmed_paid_result = await db.execute(
        select(Order).options(selectinload(Order.service))
        .where(Order.advertiser_id == user.id, Order.status.in_(confirmed_statuses))
        .order_by(Order.created_at.desc())
    )
    confirmed_paid_orders = confirmed_paid_result.scalars().all()

    confirmed_entries: list[CommissionEntry] = []
    paid_entries: list[CommissionEntry] = []
    confirmed_commission_total = 0
    paid_commission_total = 0

    for o in confirmed_paid_orders:
        entry = _build_entry(o)
        if str(o.id) in paid_order_ids:
            paid_entries.append(entry)
            paid_commission_total += entry.commission_gold
        else:
            confirmed_entries.append(entry)
            confirmed_commission_total += entry.commission_gold

    tier_info = ADVERTISER_TIERS[user.advertiser_tier]

    return CommissionPipelineResponse(
        pending=PipelineSection(
            count=pending_count,
            total_commission_gold=pending_commission_total,
            entries=pending_entries[:ENTRIES_CAP],
        ),
        confirmed=PipelineSection(
            count=len(confirmed_entries),
            total_commission_gold=confirmed_commission_total,
            entries=confirmed_entries[:ENTRIES_CAP],
        ),
        paid=PipelineSection(
            count=len(paid_entries),
            total_commission_gold=paid_commission_total,
            entries=paid_entries[:ENTRIES_CAP],
        ),
        current_tier=tier_info["label"],
        current_rate_display=format_rate_display(current_rate_bp),
    )


@router.get("/earnings", response_model=AdvertiserEarningsResponse)
async def get_my_earnings(
    user: User = Depends(get_advertiser_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Get earnings summary for this advertiser with tier info."""
    # Stream all rows so lifetime totals include the same period as payments.
    from app.services.commission_service import (
        calculate_commission, get_rate_bp, format_rate_display, order_rate_bp,
    )

    current_rate = get_advertiser_rate(user.advertiser_tier)
    current_rate_bp = get_rate_bp(user.advertiser_tier)
    total_orders = completed_orders = total_gold_generated = 0
    total_earnings = pending_earnings = 0
    rows = await db.stream(
        select(
            Order.status, Order.total_gold, Order.gold_paid,
            Order.advertiser_commission_rate_bp, Order.commission_rate_at_completion,
        ).where(Order.advertiser_id == user.id).execution_options(yield_per=500)
    )
    async for order in rows:
        total_orders += 1
        total_gold_generated += order.total_gold
        rate = order_rate_bp(order, user.advertiser_tier)
        if order.status == OrderStatus.COMPLETED:
            completed_orders += 1
            total_earnings += calculate_commission(order.gold_paid, rate)
        elif order.status in (OrderStatus.IN_PROGRESS, OrderStatus.ROLLING, OrderStatus.CONFIRMED):
            pending_earnings += calculate_commission(order.total_gold, rate)

    # Get confirmed payments
    payment_result = await db.execute(
        select(func.sum(AdvertiserPayment.amount))
        .where(
            AdvertiserPayment.advertiser_id == user.id,
            AdvertiserPayment.status == AdvertiserPaymentStatus.CONFIRMED.value
        )
    )
    paid_out = payment_result.scalar() or 0

    unpaid = total_earnings - paid_out

    # Tier progression info
    next_tier = get_next_tier(user.advertiser_tier)
    tier_info = ADVERTISER_TIERS[user.advertiser_tier]
    next_threshold = ADVERTISER_TIERS[next_tier]["threshold"] if next_tier else None
    gold_to_next = max(0, next_threshold - user.total_advertised_gold) if next_threshold is not None else None

    if next_threshold is not None:
        current_threshold = tier_info["threshold"]
        tier_range = next_threshold - current_threshold
        progress_in_tier = user.total_advertised_gold - current_threshold
        progress_percentage = min(100.0, (progress_in_tier / tier_range) * 100) if tier_range > 0 else 100.0
    else:
        progress_percentage = 100.0

    return AdvertiserEarningsResponse(
        total_orders=total_orders,
        completed_orders=completed_orders,
        total_gold_generated=total_gold_generated,
        total_earnings=total_earnings,
        pending_earnings=pending_earnings,
        paid_out=paid_out,
        unpaid=max(0, unpaid),
        current_tier=ADVERTISER_TIERS[user.advertiser_tier]["label"],
        current_rate=current_rate,
        current_rate_display=format_rate_display(current_rate_bp),
        next_tier_threshold=next_threshold,
        gold_to_next_tier=gold_to_next,
        progress_percentage=round(progress_percentage, 1),
    )


@router.get("/tier", response_model=TierProgressResponse)
async def get_tier_progress(
    user: User = Depends(get_advertiser_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """Get current tier, progress toward next tier, and tier benefits."""
    configs = await get_active_configs(db)
    if not configs:
        raise HTTPException(status_code=500, detail="No tier configurations found")

    metrics = await get_advertiser_metrics(db, user.id)

    # Normalize tier to enum
    raw_tier = user.advertiser_tier
    current_tier = AdvertiserTier(raw_tier) if isinstance(raw_tier, str) else raw_tier

    # Find current and next tier configs
    current_config = next((c for c in configs if c.tier_level == current_tier), None)
    if not current_config:
        raise HTTPException(status_code=500, detail="Current tier config not found")

    next_config = next(
        (c for c in configs if c.sort_order == current_config.sort_order + 1),
        None,
    )

    orders_30d = metrics["completed_orders_30d"]
    completion_rate = metrics["completion_rate"]

    # Progress percentages
    if next_config:
        orders_progress_pct = min(100.0, (orders_30d / next_config.min_orders_30d * 100)) if next_config.min_orders_30d > 0 else 100.0
        completion_progress_pct = min(100.0, (completion_rate / next_config.min_completion_rate * 100)) if next_config.min_completion_rate > 0 else 100.0
    else:
        orders_progress_pct = 0.0
        completion_progress_pct = 0.0

    # Grace period detection
    grace_period_active = False
    grace_period_message = None
    if current_tier != AdvertiserTier.BRONZE:
        below_orders = orders_30d < current_config.min_orders_30d
        below_completion = completion_rate < current_config.min_completion_rate
        if below_orders or below_completion:
            grace_period_active = True
            if below_orders and below_completion:
                needed = max(0, current_config.min_orders_30d - orders_30d)
                rate_needed = f"{current_config.min_completion_rate * 100:.0f}%"
                grace_period_message = (
                    f"Complete {needed} more order{'s' if needed != 1 else ''} "
                    f"and reach {rate_needed} completion rate "
                    f"in the next 30 days to maintain {current_config.display_name}"
                )
            elif below_orders:
                needed = max(0, current_config.min_orders_30d - orders_30d)
                grace_period_message = (
                    f"Complete {needed} more order{'s' if needed != 1 else ''} "
                    f"in the next 30 days to maintain {current_config.display_name}"
                )
            else:
                rate_needed = f"{current_config.min_completion_rate * 100:.0f}%"
                grace_period_message = (
                    f"Reach {rate_needed} completion rate "
                    f"in the next 30 days to maintain {current_config.display_name}"
                )

    # Build tier benefits list
    tier_benefits = [
        TierBenefitInfo(
            tier=c.tier_level.value,
            display_name=c.display_name,
            commission_rate_display=c.commission_rate_display,
            color=c.color,
            is_current=(c.tier_level == current_tier),
            is_next=(next_config is not None and c.tier_level == next_config.tier_level),
        )
        for c in configs
    ]

    return TierProgressResponse(
        current_tier=current_tier.value,
        current_tier_display=current_config.display_name,
        current_rate_bp=current_config.commission_rate_bp,
        current_rate_display=current_config.commission_rate_display,
        current_color=current_config.color,
        orders_30d=orders_30d,
        completion_rate=round(completion_rate, 4),
        completion_rate_display=f"{completion_rate * 100:.1f}%",
        next_tier=next_config.tier_level.value if next_config else None,
        next_tier_display=next_config.display_name if next_config else None,
        next_tier_orders_required=next_config.min_orders_30d if next_config else None,
        next_tier_completion_required=next_config.min_completion_rate if next_config else None,
        orders_progress_pct=round(orders_progress_pct, 1),
        completion_progress_pct=round(completion_progress_pct, 1),
        grace_period_active=grace_period_active,
        grace_period_message=grace_period_message,
        tier_benefits=tier_benefits,
    )


@router.get("/tier/history", response_model=TierHistoryPageResponse)
async def get_tier_history(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=50),
    user: User = Depends(get_advertiser_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """Get tier change history for the current advertiser."""
    # Count total
    count_result = await db.execute(
        select(func.count(TierHistory.id))
        .where(TierHistory.user_id == user.id)
    )
    total_count = count_result.scalar() or 0

    # Fetch page
    result = await db.execute(
        select(TierHistory)
        .where(TierHistory.user_id == user.id)
        .order_by(TierHistory.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    items = result.scalars().all()

    return TierHistoryPageResponse(
        items=[
            TierHistoryItemResponse(
                id=h.id,
                old_tier=h.old_tier.value if isinstance(h.old_tier, AdvertiserTier) else h.old_tier,
                new_tier=h.new_tier.value if isinstance(h.new_tier, AdvertiserTier) else h.new_tier,
                trigger=h.trigger.value if isinstance(h.trigger, TierChangeTrigger) else h.trigger,
                reason=h.reason,
                created_at=h.created_at,
            )
            for h in items
        ],
        total_count=total_count,
        page=page,
        page_size=page_size,
    )


@router.post("/orders", response_model=CreateOrderResponse)
async def create_order_for_customer(
    data: CreateOrderRequest,
    user: User = Depends(get_advertiser_or_admin),
    db: AsyncSession = Depends(get_db),
    _rl=Depends(rate_limit_advertiser_orders)  # each one opens a payment ticket for the customer
):
    """Create an order on behalf of a customer (advertiser booking)."""
    service = bundle = None
    # What is wrong is said before the customer gets an account.
    if data.service_id and data.bundle_id:
        raise HTTPException(status_code=400, detail="Choose a service or a bundle, not both")
    if data.service_id:
        service = await db.get(Service, data.service_id)
        if not service:
            raise HTTPException(status_code=404, detail="Service not found")
        if not service.is_active:
            raise HTTPException(status_code=400, detail="Service is not available")
    elif data.bundle_id:
        bundle = await db.scalar(
            select(Bundle).where(Bundle.id == data.bundle_id)
            .options(selectinload(Bundle.items).selectinload(BundleItem.service))
        )
        if not bundle:
            raise HTTPException(status_code=404, detail="Bundle not found")
    asked = " ".join((data.service_name or "").split())
    if not bundle:  # the web names the bundle too, and that name is not read
        try:
            refuse_bundle_mark(asked, "name of the service")
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))

    customer = await find_or_create_customer(db, data.customer_discord_id)
    team = team_for(service)
    if bundle:
        try:
            # The price is the one that they agreed. The rest is as in the catalogue.
            await sell_bundle(db, bundle, data.region.value, customer_id=customer.id, by_advertiser=True)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        team = team_for(*(item.service for item in bundle.sorted_items))
    notes = f"[Booked by advertiser: {user.discord_username}]\n{data.notes or ''}"
    if service:
        service_name = service.name
    elif bundle:
        service_name = f"[BUNDLE] {bundle.name}"
        notes = f"{CUSTOM_REQUEST}{service_name}\n\n{bundle_contents(bundle)}\n\n{notes}"
    elif asked:
        # Nothing else in the order says what was sold: whoever does it reads it here.
        service_name, notes = asked, f"{CUSTOM_REQUEST}{asked}\n\n{notes}"
    else:
        service_name = "[Custom Order]"

    # Generate order number (centralised helper, uses MAX to avoid race conditions)
    order_number = await generate_order_number(db)

    # Snapshot advertiser's current commission rate as basis points at creation time
    current_rate = get_advertiser_rate(user.advertiser_tier)
    commission_rate_bp = int(current_rate * 10000)

    # Create order with advertiser_id and commission rate snapshot
    order = Order(
        order_number=order_number,
        verification_code=generate_payment_code(),
        customer_id=customer.id,
        advertiser_id=user.id,
        service_id=data.service_id,
        bundle_id=bundle.id if bundle else None,
        status=OrderStatus.PENDING,
        total_gold=data.total_gold,
        gold_paid=0,
        character_name=data.character_name,
        character_realm=data.character_realm,
        character_class=data.character_class,
        faction=data.faction,
        region=data.region,
        notes=notes,
        required_boosters=team.boosters,
        role_template_override=team.roles,
        advertiser_commission_rate_bp=commission_rate_bp,
    )

    db.add(order)
    await db.commit()
    await db.refresh(order)
    await announce_new_order(order)

    # Trigger payment ticket creation via bot webhook
    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/order-created",
                json={
                    "order_number": order.order_number,
                    "customer_discord_id": data.customer_discord_id,
                    "service_name": service_name,
                    "total_gold": order.total_gold,
                    "character_name": order.character_name,
                    "character_realm": order.character_realm,
                    "region": order.region.value
                },
                headers={"X-Bot-Key": get_settings().bot_api_key},
                timeout=10.0
            )
            logger.info("Notified bot of advertiser order: %s, status: %s", order.order_number, response.status_code)
    except httpx.HTTPError as e:
        logger.warning("Failed to notify bot of advertiser order %s: %s", order.order_number, e)

    return CreateOrderResponse(
        id=order.id,
        order_number=order.order_number,
        status=order.status.value,
        total_gold=order.total_gold,
        message=f"Order {order.order_number} created successfully. Awaiting payment from customer."
    )
