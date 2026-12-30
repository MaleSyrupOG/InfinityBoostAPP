"""Advertiser endpoints for order management and earnings."""
import json
from uuid import UUID, uuid4
from datetime import datetime
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from sqlalchemy.orm import selectinload
from pydantic import BaseModel, ConfigDict, Field

from app.database import get_db
from app.middleware import rate_limit_advertiser_orders
from app.routers.orders._helpers import announce_new_order
from app.services.audit_service import log_audit_event
from app.services.auth import get_advertiser_or_admin, refuse_outside_the_server
from app.services.order_notices import open_payment_ticket
from app.services.order_service import (
    bundle_contents, find_or_create_customer, generate_order_number, given_before, refuse_booking_for_oneself, sell_bundle,
    team_for, who_earns,
)
from app.services.raid_prices import refuse_raids
from app.services.state_machine import record_transition
from app.models.audit import AuditAction
from app.models.user import User
from app.schemas.order import HandOverSummary, PayTo
from app.models.order import CUSTOM_REQUEST, ActorType, Order, OrderStatus, Faction, Region, TransitionType
from app.models.service import Service
from app.utils.code_generation import generate_payment_code
from app.models.advertiser_payment import AdvertiserPayment, AdvertiserPaymentStatus
from app.models.marketing import AdvertiserTier, Bundle, BundleItem, TierHistory, TierChangeTrigger
from app.services.tier_service import (
    get_active_configs, get_advertiser_metrics, get_tier_config, how_to_reach, is_a_change, next_by_orders,
)
from app.services.collected_orders import collects_in, collects_with, pay_back_to, summaries, to_hand_over
from app.services.commission_service import (
    advertiser_totals, format_rate_display, kept_of, order_commission, order_rate_bp, tier_rate,
)
from app.validation import (
    MAX_NUMBER, CharacterName, ClassName, DiscordId, OrderNotes, RealmName, as_written, refuse_bundle_mark,
)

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
    hand_over: HandOverSummary | None = None  # they collect it, or did


class AdvertiserOrderListResponse(BaseModel):
    orders: list[AdvertiserOrderResponse]
    total: int
    page: int
    page_size: int


class ToHandOver(BaseModel):
    gold: int
    orders: int


class AdvertiserEarningsResponse(BaseModel):
    total_orders: int
    completed_orders: int
    total_gold_generated: int
    total_earnings: int
    pending_earnings: int
    paid_out: int
    unpaid: int
    owes: int  # more gold than they earned. Then nothing is unpaid
    pay_back_to: PayTo | None
    to_hand_over: ToHandOver
    collects_in: list[PayTo]  # their characters, one for each place where they may collect
    current_tier: str
    current_rate: float
    current_rate_display: str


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
    # They collect the gold of the customer, and hand it over less their commission. An admin has to allow it.
    advertiser_collects: bool = False
    notes: OrderNotes | None = None
    # The page names the order before it asks for it. Asking again with the same one gives the order that was made.
    order_id: UUID | None = None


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
    how_to_reach: str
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

    # Paginate. First the ones whose gold they have
    query = query.order_by(Order.gold_with_advertiser.desc(), Order.created_at.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    orders = result.scalars().all()
    hand_overs = await summaries(db, orders)

    current_rate_bp = await tier_rate(db, user.advertiser_tier)

    order_responses = []
    for o in orders:
        rate_bp = order_rate_bp(o, current_rate_bp)
        order_responses.append(AdvertiserOrderResponse(
            id=o.id,
            order_number=o.order_number,
            service_name=o.sold_as(o.service) or "[Custom]",
            customer_name=o.customer.discord_username if o.customer else "Unknown",
            booster_name=o.booster.discord_username if o.booster else None,
            status=o.status.value,
            total_gold=o.total_gold,
            gold_paid=o.gold_paid,
            advertiser_cut=order_commission(o, current_rate_bp),
            commission_rate=rate_bp / 10000,
            commission_rate_display=format_rate_display(rate_bp),
            character_name=o.character_name,
            character_realm=o.character_realm,
            region=o.region.value,
            faction=o.faction.value,
            created_at=o.created_at,
            completed_at=o.completed_at,
            hand_over=hand_overs.get(o.id),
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
    tier = await get_tier_config(db, user.advertiser_tier)
    current_rate_bp = tier.commission_rate_bp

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

    ENTRIES_CAP = 50

    # Helper to build commission entry from an Order. `gold`: what of its commission is in that section
    def _build_entry(o: Order, gold: int) -> CommissionEntry:
        rate_bp = order_rate_bp(o, current_rate_bp)
        return CommissionEntry(
            order_id=str(o.id),
            order_number=o.order_number,
            service_name=o.sold_as(o.service),
            order_gold=o.gold_paid if o.status == OrderStatus.COMPLETED else o.total_gold,
            commission_rate_bp=rate_bp,
            commission_rate_display=format_rate_display(rate_bp),
            commission_gold=gold,
            status=o.status.value,
            created_at=o.created_at,
            completed_at=o.completed_at,
        )

    orders = (await db.scalars(
        select(Order).options(selectinload(Order.service))
        .where(Order.advertiser_id == user.id, Order.status.in_([*pending_statuses, *confirmed_statuses]))
        .order_by(Order.created_at.desc())
    )).all()
    kept = await kept_of(db, *(o.id for o in orders))

    pending_entries: list[CommissionEntry] = []
    confirmed_entries: list[CommissionEntry] = []
    paid_entries: list[CommissionEntry] = []

    for o in orders:
        waits = pending_entries if o.status in pending_statuses else confirmed_entries
        commission = order_commission(o, current_rate_bp)
        # Of an order that they collected they have already what they kept: the rest waits, and it can be in two sections
        is_paid = o.id in kept or (waits is confirmed_entries and str(o.id) in paid_order_ids)
        paid = min(kept.get(o.id, commission), commission) if is_paid else 0
        if is_paid:  # also with nothing: all of its gold went back, and nobody waits for it
            paid_entries.append(_build_entry(o, paid))
        if commission > paid or not is_paid:
            waits.append(_build_entry(o, commission - paid))

    def _section(entries: list[CommissionEntry]) -> PipelineSection:
        return PipelineSection(
            count=len(entries), total_commission_gold=sum(entry.commission_gold for entry in entries), entries=entries[:ENTRIES_CAP],
        )

    return CommissionPipelineResponse(
        pending=_section(pending_entries),
        confirmed=_section(confirmed_entries),
        paid=_section(paid_entries),
        current_tier=tier.display_name,
        current_rate_display=format_rate_display(current_rate_bp),
    )


@router.get("/earnings", response_model=AdvertiserEarningsResponse)
async def get_my_earnings(
    user: User = Depends(get_advertiser_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Get earnings summary for this advertiser with tier info."""
    tier = await get_tier_config(db, user.advertiser_tier)
    totals = await advertiser_totals(db, user)
    return AdvertiserEarningsResponse(
        **totals,
        pay_back_to=await pay_back_to(db, user.id) if totals["owes"] else None,
        to_hand_over=await to_hand_over(db, user.id),
        collects_in=await collects_in(db, user),
        current_tier=tier.display_name,
        current_rate=tier.commission_rate_bp / 10000,
        current_rate_display=tier.commission_rate_display,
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

    next_config = next_by_orders(configs, current_config)

    orders_30d = metrics["completed_orders_30d"]
    completion_rate = metrics["completion_rate"]

    # Progress percentages
    if next_config:
        orders_progress_pct = min(100.0, (orders_30d / next_config.min_orders_30d * 100)) if next_config.min_orders_30d > 0 else 100.0
        completion_progress_pct = min(100.0, (completion_rate / next_config.min_completion_rate * 100)) if next_config.min_completion_rate > 0 else 100.0
    else:
        orders_progress_pct = 0.0
        completion_progress_pct = 0.0

    # Build tier benefits list
    tier_benefits = [
        TierBenefitInfo(
            tier=c.tier_level.value,
            display_name=c.display_name,
            commission_rate_display=c.commission_rate_display,
            how_to_reach=how_to_reach(c),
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
        .where(TierHistory.user_id == user.id, is_a_change())
    )
    total_count = count_result.scalar() or 0

    # Fetch page
    result = await db.execute(
        select(TierHistory)
        .where(TierHistory.user_id == user.id, is_a_change())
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


def _booked(order: Order) -> CreateOrderResponse:
    return CreateOrderResponse(
        id=order.id,
        order_number=order.order_number,
        status=order.status.value,
        total_gold=order.total_gold,
        message=f"Order {order.order_number} created successfully. Awaiting payment from customer."
    )


@router.post("/orders", response_model=CreateOrderResponse)
async def create_order_for_customer(
    data: CreateOrderRequest,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_advertiser_or_admin),
    db: AsyncSession = Depends(get_db),
    _rl=Depends(rate_limit_advertiser_orders)  # each one opens a payment ticket for the customer
):
    """Create an order on behalf of a customer (advertiser booking)."""
    refuse_booking_for_oneself(user.discord_id, data.customer_discord_id)
    advertiser = who_earns(user)
    booked_by = f"[Booked by advertiser: {user.discord_username}]" if advertiser else "[Booked by an admin]"
    asked = " ".join((data.service_name or "").split())

    def is_this(order: Order) -> bool:
        if order.advertiser_id != (advertiser.id if advertiser else None):
            raise HTTPException(409, "This order was made by somebody else")
        same = (
            "service_id", "bundle_id", "total_gold", "character_name", "character_realm", "character_class", "faction", "region",
        )
        sold = "" if data.service_id or data.bundle_id or not asked else f"{CUSTOM_REQUEST}{asked}\n"
        return (
            all((getattr(order, field) or None) == (getattr(data, field) or None) for field in same)
            and data.advertiser_collects == order.was_collected  # an admin can have taken it from them since
            and order.notes.startswith(as_written(sold)) and order.notes.endswith(as_written(f"{booked_by}\n{data.notes or ''}"))
        )

    if data.order_id and (
        made := await given_before(db, data.order_id, data.customer_discord_id, is_this, booked=True)
    ):
        return _booked(made)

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
    refuse_raids(*(item.service for item in bundle.sorted_items) if bundle else [service])
    if not bundle:  # the web names the bundle too, and that name is not read
        try:
            refuse_bundle_mark(asked, "name of the service")
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))

    # The character that the customer pays. The platform gives its own when the order is saved
    theirs = await collects_with(db, advertiser, data.region, data.faction) if data.advertiser_collects else (None, None)
    await refuse_outside_the_server(data.customer_discord_id)
    customer = await find_or_create_customer(db, data.customer_discord_id)
    team = team_for(service)
    if bundle:
        try:
            # The price is the one that they agreed. The rest is as in the catalogue.
            await sell_bundle(db, bundle, data.region.value, customer_id=customer.id, by_advertiser=True)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        team = team_for(*(item.service for item in bundle.sorted_items))
    notes = f"{booked_by}\n{data.notes or ''}"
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

    # Create order with advertiser_id and commission rate snapshot
    order = Order(
        id=data.order_id or uuid4(),
        order_number=order_number,
        verification_code=generate_payment_code(),
        customer_id=customer.id,
        advertiser_id=advertiser.id if advertiser else None,
        service_id=data.service_id,
        game_id=service.game_id if service else None,
        bundle_id=bundle.id if bundle else None,
        status=OrderStatus.PENDING,
        total_gold=data.total_gold,
        gold_paid=0,
        advertiser_collects=data.advertiser_collects,
        pay_to_character=theirs[0],
        pay_to_realm=theirs[1],
        character_name=data.character_name,
        character_realm=data.character_realm,
        character_class=data.character_class,
        faction=data.faction,
        region=data.region,
        notes=notes,
        required_boosters=team.boosters,
        role_template_override=team.roles,
        # A later change does not touch it
        advertiser_commission_rate_bp=await tier_rate(db, advertiser.advertiser_tier) if advertiser else None,
    )

    db.add(order)
    await db.flush()
    await record_transition(
        db=db, order_id=order.id, transition_type=TransitionType.STATUS, from_value=None, to_value=OrderStatus.PENDING.value,
        actor_type=ActorType.ADVERTISER if advertiser else ActorType.ADMIN, actor_id=user.id,
    )
    await log_audit_event(
        db, AuditAction.ORDER_CREATED, user, resource_type="order", resource_id=order_number,
        resource_name=f"{order_number} - {service_name}",
        details={
            "source": "web", "service_id": str(service.id) if service else None, "character_name": data.character_name,
            "region": data.region.value, "total_gold": data.total_gold,
            **({"advertiser_collects": True} if data.advertiser_collects else {}),
        },
    )
    await db.commit()
    await db.refresh(order)
    await announce_new_order(order)

    background_tasks.add_task(open_payment_ticket, db, order, service_name)

    return _booked(order)
