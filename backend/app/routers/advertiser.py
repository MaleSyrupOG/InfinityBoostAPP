"""Advertiser endpoints for order management and earnings."""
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
from app.services.auth import get_current_user, get_advertiser_or_admin
from app.models.user import User, UserRole
from app.models.order import Order, OrderStatus, Faction, Region
from app.models.service import Service
from app.utils.code_generation import generate_payment_code
from app.models.advertiser_payment import AdvertiserPayment, AdvertiserPaymentStatus
from app.models.marketing import (
    AdvertiserTier, ADVERTISER_TIERS, get_advertiser_rate, get_next_tier,
)

_settings = get_settings()
BOT_WEBHOOK_URL = _settings.bot_webhook_url
BOT_API_KEY = _settings.bot_api_key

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


class CreateOrderRequest(BaseModel):
    model_config = ConfigDict()  # strict=True removed: FastAPI validate_python rejects string-to-UUID/enum coercion in strict mode

    customer_discord_id: str = Field(..., description="Customer's Discord ID")
    service_id: UUID | None = Field(None, description="Service ID (optional for custom orders)")
    service_name: str | None = Field(None, description="Custom service name if no service_id")
    character_name: str = Field(..., max_length=50)
    character_realm: str = Field(..., max_length=100)
    character_class: str | None = None
    faction: Faction
    region: Region
    total_gold: int = Field(..., gt=0)
    notes: str | None = None


class CreateOrderResponse(BaseModel):
    id: UUID
    order_number: str
    status: str
    total_gold: int
    message: str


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
            service_name=o.service.name if o.service else "[Custom]",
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


@router.get("/earnings", response_model=AdvertiserEarningsResponse)
async def get_my_earnings(
    user: User = Depends(get_advertiser_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Get earnings summary for this advertiser with tier info."""
    # Get all orders by this advertiser (capped for safety)
    result = await db.execute(
        select(Order).where(Order.advertiser_id == user.id).limit(1000)
    )
    orders = result.scalars().all()

    from app.services.commission_service import calculate_commission, get_rate_bp, format_rate_display

    current_rate = get_advertiser_rate(user.advertiser_tier)
    current_rate_bp = get_rate_bp(user.advertiser_tier)

    total_orders = len(orders)
    completed_orders = len([o for o in orders if o.status == OrderStatus.COMPLETED])

    # Total gold generated (all orders)
    total_gold_generated = sum(o.total_gold for o in orders)

    # Earnings from completed orders — use bp snapshot, fall back to legacy float then current rate
    total_earnings = 0
    for o in orders:
        if o.status != OrderStatus.COMPLETED:
            continue
        if o.advertiser_commission_rate_bp is not None:
            total_earnings += calculate_commission(o.gold_paid, o.advertiser_commission_rate_bp)
        elif o.commission_rate_at_completion is not None:
            total_earnings += calculate_commission(o.gold_paid, int(o.commission_rate_at_completion * 10000))
        else:
            total_earnings += calculate_commission(o.gold_paid, current_rate_bp)

    # Pending earnings from in-progress orders — use current rate bp
    in_progress_orders = [o for o in orders if o.status in [OrderStatus.IN_PROGRESS, OrderStatus.ROLLING, OrderStatus.CONFIRMED]]
    pending_earnings = sum(calculate_commission(o.total_gold, current_rate_bp) for o in in_progress_orders)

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


@router.post("/orders", response_model=CreateOrderResponse)
async def create_order_for_customer(
    data: CreateOrderRequest,
    user: User = Depends(get_advertiser_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Create an order on behalf of a customer (advertiser booking)."""
    # Find or create customer by Discord ID
    customer_result = await db.execute(
        select(User).where(User.discord_id == data.customer_discord_id)
    )
    customer = customer_result.scalar_one_or_none()

    if not customer:
        # Create a basic customer record
        customer = User(
            discord_id=data.customer_discord_id,
            discord_username=f"Customer_{data.customer_discord_id[-4:]}",
            role=UserRole.CUSTOMER,
            is_guild_member=False
        )
        db.add(customer)
        await db.flush()

    # Get service name
    service_name = data.service_name
    if data.service_id:
        service_result = await db.execute(
            select(Service).where(Service.id == data.service_id)
        )
        service = service_result.scalar_one_or_none()
        if service:
            service_name = service.name

    if not service_name:
        service_name = "[Custom Order]"

    # Generate order number
    count_result = await db.execute(select(func.count()).select_from(Order))
    count = count_result.scalar() or 0
    order_number = f"WOW-{count + 1:04d}"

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
        status=OrderStatus.PENDING,
        total_gold=data.total_gold,
        gold_paid=0,
        character_name=data.character_name,
        character_realm=data.character_realm,
        character_class=data.character_class,
        faction=data.faction,
        region=data.region,
        notes=f"[Booked by advertiser: {user.discord_username}]\n{data.notes or ''}",
        advertiser_commission_rate_bp=commission_rate_bp,
    )

    db.add(order)
    await db.commit()
    await db.refresh(order)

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
                headers={"X-Bot-Key": BOT_API_KEY},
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
