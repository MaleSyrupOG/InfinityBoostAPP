from fastapi import APIRouter, Depends, HTTPException, Query, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, or_
from sqlalchemy.orm import selectinload
from uuid import UUID
from datetime import datetime
import httpx
import os

from app.database import get_db
from app.models.order import Order, OrderStatus
from app.models.service import Service
from app.models.user import User, UserRole
from app.schemas.order import (
    OrderCreate, OrderUpdate, OrderResponse, OrderDetailResponse, OrderListResponse
)
from app.services.auth import get_current_user, get_booster_or_admin
from app.services.order_service import generate_order_number, calculate_order_total
from app.services import gamification_service

router = APIRouter(prefix="/orders", tags=["Orders"])

BOT_WEBHOOK_URL = os.getenv("BOT_WEBHOOK_URL", "http://bot:8080")
BOT_API_KEY = os.getenv("BOT_API_KEY", "bot-secret-key")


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
                    "discord_channel_id": discord_channel_id
                },
                headers={"X-Bot-Key": BOT_API_KEY},
                timeout=10.0
            )
            print(f"[Orders] Notified bot of order completion: {order_number}")
    except Exception as e:
        print(f"[Orders] Failed to notify bot: {e}")


async def notify_bot_order_created(
    order_number: str,
    customer_discord_id: str,
    service_name: str,
    total_gold: int,
    character_name: str,
    character_realm: str,
    region: str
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
                    "region": region
                },
                headers={"X-Bot-Key": BOT_API_KEY},
                timeout=10.0
            )
            print(f"[Orders] Notified bot of new order: {order_number}, status: {response.status_code}")
    except Exception as e:
        print(f"[Orders] Failed to notify bot of new order: {e}")


@router.get("", response_model=OrderListResponse)
async def list_orders(
    status: OrderStatus | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """List orders. Customers see their own, staff see all."""
    query = select(Order)

    # Filter by role
    if user.role == UserRole.CUSTOMER:
        query = query.where(Order.customer_id == user.id)
    elif user.role == UserRole.BOOSTER:
        query = query.where(
            or_(Order.booster_id == user.id, Order.status == OrderStatus.CONFIRMED)
        )
    # Admins see all

    if status:
        query = query.where(Order.status == status)

    # Count total
    count_result = await db.execute(select(func.count()).select_from(query.subquery()))
    total = count_result.scalar() or 0

    # Paginate
    query = query.order_by(Order.created_at.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    orders = result.scalars().all()

    return OrderListResponse(
        orders=[OrderResponse.model_validate(o) for o in orders],
        total=total,
        page=page,
        page_size=page_size
    )


# Need to import func for count
from sqlalchemy import func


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
            selectinload(Order.service).selectinload(Service.options)
        )
        .where(Order.id == order_id)
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    # Check access
    if user.role == UserRole.CUSTOMER and order.customer_id != user.id:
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
        select(Order).where(Order.order_number == order_number.upper())
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    # Customers can only see their own orders, admins/boosters can see any
    if user.role == UserRole.CUSTOMER and order.customer_id != user.id:
        raise HTTPException(status_code=403, detail="You can only view your own orders")

    return OrderResponse.model_validate(order)


@router.post("", response_model=OrderResponse)
async def create_order(
    data: OrderCreate,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Create a new order."""
    # Get service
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
    total_gold = await calculate_order_total(
        service, data.region.value, data.selected_options
    )

    # Generate order number
    order_number = await generate_order_number(db)

    order = Order(
        order_number=order_number,
        customer_id=user.id,
        service_id=data.service_id,
        total_gold=total_gold,
        character_name=data.character_name,
        character_realm=data.character_realm,
        character_class=data.character_class,
        faction=data.faction,
        region=data.region,
        selected_options=data.selected_options,
        notes=data.notes
    )

    db.add(order)
    await db.commit()
    await db.refresh(order)

    # Notify bot to create payment ticket (if user has discord_id)
    if user.discord_id:
        background_tasks.add_task(
            notify_bot_order_created,
            order.order_number,
            user.discord_id,
            service.name,
            total_gold,
            data.character_name,
            data.character_realm,
            data.region.value
        )

    return OrderResponse.model_validate(order)


@router.patch("/{order_id}", response_model=OrderResponse)
async def update_order(
    order_id: UUID,
    data: OrderUpdate,
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Update order status or assignment (staff only)."""
    result = await db.execute(select(Order).where(Order.id == order_id))
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    # Update fields
    if data.status is not None:
        order.status = data.status
        if data.status == OrderStatus.COMPLETED:
            order.completed_at = datetime.utcnow()

    if data.booster_id is not None and user.role == UserRole.ADMIN:
        order.booster_id = data.booster_id

    if data.notes is not None:
        order.notes = data.notes

    if data.discord_channel_id is not None:
        order.discord_channel_id = data.discord_channel_id

    await db.commit()
    await db.refresh(order)

    return OrderResponse.model_validate(order)


@router.post("/{order_id}/claim", response_model=OrderResponse)
async def claim_order(
    order_id: UUID,
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Booster claims an order."""
    result = await db.execute(select(Order).where(Order.id == order_id))
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.status != OrderStatus.CONFIRMED:
        raise HTTPException(status_code=400, detail="Order is not available for claiming")

    if order.booster_id is not None:
        raise HTTPException(status_code=400, detail="Order already claimed")

    order.booster_id = user.id
    order.status = OrderStatus.IN_PROGRESS

    await db.commit()
    await db.refresh(order)

    return OrderResponse.model_validate(order)


@router.post("/{order_id}/complete", response_model=OrderResponse)
async def complete_order(
    order_id: UUID,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Mark order as completed."""
    result = await db.execute(select(Order).where(Order.id == order_id))
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.status != OrderStatus.IN_PROGRESS:
        raise HTTPException(status_code=400, detail="Order is not in progress")

    # Only assigned booster or admin can complete
    if user.role == UserRole.BOOSTER and order.booster_id != user.id:
        raise HTTPException(status_code=403, detail="Not assigned to this order")

    order.status = OrderStatus.COMPLETED
    order.completed_at = datetime.utcnow()

    # Gamification: Check and award badges to customer
    await gamification_service.check_and_award_badges(db, order.customer_id, order)

    # Gamification: Update booster stats if assigned
    if order.booster_id:
        await gamification_service.update_booster_stats(db, order.booster_id, order)

    # Gamification: Give customer a free spin token
    customer_streak = await gamification_service.get_or_create_login_streak(db, order.customer_id)
    customer_streak.spin_tokens += 1

    await db.commit()
    await db.refresh(order)

    # Get customer and service info for bot notification
    customer_result = await db.execute(select(User).where(User.id == order.customer_id))
    customer = customer_result.scalar_one()

    service = None
    if order.service_id:
        service_result = await db.execute(select(Service).where(Service.id == order.service_id))
        service = service_result.scalar_one_or_none()

    # Notify bot in background
    background_tasks.add_task(
        notify_bot_order_complete,
        order.order_number,
        customer.discord_id,
        service.name if service else "[Deleted Service]",
        order.discord_channel_id
    )

    return OrderResponse.model_validate(order)
