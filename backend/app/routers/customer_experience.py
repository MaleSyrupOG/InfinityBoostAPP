"""Customer Experience API endpoints: Favorites, Live Tracking, Screenshots, Surveys."""
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy import select, func
from pydantic import BaseModel, ConfigDict, Field, field_validator
from uuid import UUID
from datetime import datetime, timedelta, timezone
import os
import uuid as uuid_mod
import aiofiles
import httpx

logger = logging.getLogger(__name__)

from app.config import get_settings
from app.middleware import rate_limit_orders, rate_limit_uploads
from app.database import get_db
from app.upload_validation import validate_image_upload
from app.models.user import User, UserRole
from app.models.order import Order, OrderStatus, BoostStep, ActorType, Faction, Region
from app.models.service import Service
from app.models.customer_experience import OrderFavorite, OrderScreenshot
from app.routers.orders._helpers import announce_new_order, notify_bot_order_created
from app.services.auth import get_current_user, has_role
from app.services.order_service import team_for
from app.services.state_machine import execute_step_transition, record_transition
from app.models.order import TransitionType
from app.services.notification_service import notify_admins_order_ready_for_completion
from app.validation import validate_dict_size, validate_wow_name
from app.websocket import manager

_settings = get_settings()
BOT_WEBHOOK_URL = _settings.bot_webhook_url

router = APIRouter(tags=["Customer Experience"])

UPLOAD_DIR = "/app/uploads/screenshots"


# ==================== SCHEMAS ====================

class OrderFavoriteCreate(BaseModel):
    """What an order takes: a favorite cannot be edited, and ordering it again uses it as it is."""
    model_config = ConfigDict()  # strict=True removed: same reason as OrderCreate

    name: str = Field(..., max_length=100)
    service_id: UUID
    character_name: str
    character_realm: str
    character_class: str | None = None
    faction: Faction
    region: Region
    selected_options: dict | None = None

    @field_validator('character_name', 'character_realm', 'character_class')
    @classmethod
    def validate_names(cls, v):
        return v if v is None else validate_wow_name(v)

    @field_validator('selected_options')
    @classmethod
    def validate_selected_options(cls, v):
        return validate_dict_size(v, max_bytes=10240)


class OrderFavoriteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    service_id: UUID
    service_name: str
    character_name: str
    character_realm: str
    character_class: str | None
    faction: str
    region: str
    selected_options: dict | None
    times_used: int
    last_used_at: datetime | None
    created_at: datetime
    required_boosters: int  # those of the next order: the price is for all of them


class ReorderFromFavoriteRequest(BaseModel):
    model_config = ConfigDict(strict=True)

    favorite_id: UUID
    notes: str | None = None


class LiveTrackingUpdate(BaseModel):
    model_config = ConfigDict(strict=True)

    step: str

    @field_validator('step')
    @classmethod
    def validate_step(cls, v):
        valid_steps = [s.value for s in BoostStep]
        if v not in valid_steps:
            raise ValueError(f"Invalid step. Must be one of: {', '.join(valid_steps)}")
        return v


class LiveTrackingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    order_id: UUID
    order_number: str
    current_step: str | None
    step_name: str
    step_description: str
    step_order: int
    total_steps: int
    step_updated_at: datetime | None
    started_at: datetime | None
    estimated_completion: datetime | None
    service_name: str


class OrderScreenshotResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    order_id: UUID
    image_url: str
    caption: str | None
    booster_name: str
    created_at: datetime


class ETAResponse(BaseModel):
    order_id: UUID
    started_at: datetime | None
    estimated_minutes: int | None
    estimated_completion: datetime | None
    elapsed_minutes: int | None
    remaining_minutes: int | None
    progress_percent: int | None


# Step information
STEP_INFO = {
    "waiting": {"name": "Waiting to Start", "description": "Your booster will begin shortly", "order": 1},
    "preparing": {"name": "Preparing", "description": "Booster is getting ready", "order": 2},
    "in_progress": {"name": "In Progress", "description": "Your boost is underway", "order": 3},
    "final_stage": {"name": "Final Stage", "description": "Almost there!", "order": 4},
    "wrapping_up": {"name": "Wrapping Up", "description": "Finishing final details", "order": 5},
    "waiting_completion": {"name": "Waiting for Completion", "description": "Ready for admin to mark complete", "order": 6},
    "completed": {"name": "Completed", "description": "Your boost is complete!", "order": 7},
}
TOTAL_STEPS = len(STEP_INFO)


# ==================== ORDER FAVORITES ====================

@router.get("/customer/favorites", response_model=list[OrderFavoriteResponse])
async def list_favorites(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get user's saved order favorites."""
    result = await db.execute(
        select(OrderFavorite)
        .where(OrderFavorite.user_id == user.id)
        .order_by(OrderFavorite.times_used.desc(), OrderFavorite.created_at.desc())
    )
    favorites = result.scalars().all()

    # Batch-load all referenced services in one query (avoids N+1)
    service_ids = {fav.service_id for fav in favorites if fav.service_id}
    service_map: dict = {}
    if service_ids:
        svc_result = await db.execute(select(Service).where(Service.id.in_(service_ids)))
        service_map = {s.id: s for s in svc_result.scalars().all()}

    response = []
    for fav in favorites:
        service = service_map.get(fav.service_id)
        service_name = service.name if service else "[Deleted Service]"

        response.append(OrderFavoriteResponse(
            id=fav.id,
            name=fav.name,
            service_id=fav.service_id,
            service_name=service_name,
            character_name=fav.character_name,
            character_realm=fav.character_realm,
            character_class=fav.character_class,
            faction=fav.faction,
            region=fav.region,
            selected_options=fav.selected_options,
            times_used=fav.times_used,
            last_used_at=fav.last_used_at,
            created_at=fav.created_at,
            required_boosters=team_for(service).boosters,
        ))

    return response


@router.post("/customer/favorites", response_model=OrderFavoriteResponse)
async def create_favorite(
    data: OrderFavoriteCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Save an order configuration as a favorite."""
    # Check limit (max 20 favorites)
    count_result = await db.execute(
        select(func.count()).where(OrderFavorite.user_id == user.id)
    )
    count = count_result.scalar()
    if count >= 20:
        raise HTTPException(status_code=400, detail="Maximum 20 favorites allowed")

    from app.services.order_service import check_options

    # Verify service exists
    service_result = await db.execute(
        select(Service).options(selectinload(Service.options)).where(Service.id == data.service_id)
    )
    service = service_result.scalar_one_or_none()
    if not service:
        raise HTTPException(status_code=404, detail="Service not found")
    try:
        check_options(service, data.selected_options)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    favorite = OrderFavorite(
        user_id=user.id,
        service_id=data.service_id,
        name=data.name,
        character_name=data.character_name,
        character_realm=data.character_realm,
        character_class=data.character_class,
        faction=data.faction.value,
        region=data.region.value,
        selected_options=data.selected_options
    )
    db.add(favorite)
    await db.commit()
    await db.refresh(favorite)

    return OrderFavoriteResponse(
        id=favorite.id,
        name=favorite.name,
        service_id=favorite.service_id,
        service_name=service.name,
        character_name=favorite.character_name,
        character_realm=favorite.character_realm,
        character_class=favorite.character_class,
        faction=favorite.faction,
        region=favorite.region,
        selected_options=favorite.selected_options,
        times_used=favorite.times_used,
        last_used_at=favorite.last_used_at,
        created_at=favorite.created_at,
        required_boosters=team_for(service).boosters,
    )


@router.delete("/customer/favorites/{favorite_id}")
async def delete_favorite(
    favorite_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Delete a saved favorite."""
    result = await db.execute(
        select(OrderFavorite).where(
            OrderFavorite.id == favorite_id,
            OrderFavorite.user_id == user.id
        )
    )
    favorite = result.scalar_one_or_none()

    if not favorite:
        raise HTTPException(status_code=404, detail="Favorite not found")

    await db.delete(favorite)
    await db.commit()

    return {"success": True}


@router.post("/customer/favorites/{favorite_id}/reorder")
async def reorder_from_favorite(
    favorite_id: UUID,
    background_tasks: BackgroundTasks,
    notes: str | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    _rl=Depends(rate_limit_orders)  # the one of the order window: both create orders
):
    """Create a new order from a saved favorite."""
    from app.services.order_service import (
        charge_order_total, check_options, generate_order_number, loyalty_tier_discount,
    )
    from app.utils.code_generation import generate_payment_code

    result = await db.execute(
        select(OrderFavorite).where(
            OrderFavorite.id == favorite_id,
            OrderFavorite.user_id == user.id
        )
    )
    favorite = result.scalar_one_or_none()

    if not favorite:
        raise HTTPException(status_code=404, detail="Favorite not found")

    # Get service to calculate price
    service_result = await db.execute(
        select(Service).options(selectinload(Service.options)).where(Service.id == favorite.service_id)
    )
    service = service_result.scalar_one_or_none()

    if not service or not service.is_active:
        raise HTTPException(status_code=400, detail="Service is no longer available")

    try:
        check_options(service, favorite.selected_options)
    except ValueError as e:
        # Not ordered without it: the price could change without a word, and a favorite cannot be edited.
        raise HTTPException(
            status_code=400,
            detail=f"{e}. The service has changed since you saved this favorite. Please order it again from its page.",
        )

    # The same price as in the order window
    try:
        price = await charge_order_total(
            db, service, favorite.region, favorite.selected_options, customer_id=user.id
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    total_gold = price.total
    loyalty = await loyalty_tier_discount(db, user, total_gold)
    if loyalty:
        total_gold -= loyalty.gold

    # Generate order number (atomic via PG sequence) and verification code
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

    # Create order
    team = team_for(service)
    order = Order(
        order_number=order_number,
        verification_code=verification_code,
        customer_id=user.id,
        service_id=favorite.service_id,
        game_id=service.game_id,
        required_boosters=team.boosters,
        role_template_override=team.roles,
        total_gold=total_gold,
        loyalty_discount_percentage=loyalty.percentage if loyalty else None,
        loyalty_tier_at_creation=loyalty.tier if loyalty else None,
        loyalty_discount_gold=loyalty.gold if loyalty else None,
        character_name=favorite.character_name,
        character_realm=favorite.character_realm,
        character_class=favorite.character_class,
        faction=Faction(favorite.faction),
        region=Region(favorite.region),
        selected_options=favorite.selected_options,
        notes=notes,
        flash_sale_id=price.sale.id if price.sale else None,
    )
    db.add(order)
    await db.flush()  # Assign order.id before recording transition

    await record_transition(
        db=db,
        order_id=order.id,
        transition_type=TransitionType.STATUS,
        from_value=None,
        to_value=OrderStatus.PENDING.value,
        actor_type=ActorType.CUSTOMER,
        actor_id=user.id,
    )

    # Update favorite usage stats
    favorite.times_used += 1
    favorite.last_used_at = datetime.now(timezone.utc).replace(tzinfo=None)

    await db.commit()
    await db.refresh(order)
    await announce_new_order(order)
    if user.discord_id:
        background_tasks.add_task(  # as in the order window: it opens the payment ticket
            notify_bot_order_created, order.order_number, user.discord_id, service.name, order.total_gold,
            order.character_name, order.character_realm, order.region.value, order.verification_code,
        )

    return {
        "success": True,
        "order_id": str(order.id),
        "order_number": order.order_number,
        "total_gold": order.total_gold
    }


# ==================== LIVE BOOSTER TRACKING ====================

@router.get("/orders/{order_id}/tracking", response_model=LiveTrackingResponse)
async def get_order_tracking(
    order_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get live tracking status for an order."""
    result = await db.execute(select(Order).where(Order.id == order_id))
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    # Allow customer, booster, or admin
    if order.customer_id != user.id and order.booster_id != user.id and not has_role(user, "admin"):
        raise HTTPException(status_code=403, detail="Access denied")

    # Get service name
    service_name = "[Deleted Service]"
    if order.service_id:
        service_result = await db.execute(select(Service).where(Service.id == order.service_id))
        service = service_result.scalar_one_or_none()
        if service:
            service_name = service.name

    # Get step info
    current_step = order.current_step.value if order.current_step else "waiting"
    step_info = STEP_INFO.get(current_step, STEP_INFO["waiting"])

    # Calculate estimated completion
    estimated_completion = None
    if order.started_at and order.service_id:
        service_result = await db.execute(select(Service).where(Service.id == order.service_id))
        service = service_result.scalar_one_or_none()
        if service and service.estimated_minutes:
            estimated_completion = order.started_at + timedelta(minutes=service.estimated_minutes)

    return LiveTrackingResponse(
        order_id=order.id,
        order_number=order.order_number,
        current_step=current_step,
        step_name=step_info["name"],
        step_description=step_info["description"],
        step_order=step_info["order"],
        total_steps=TOTAL_STEPS,
        step_updated_at=order.step_updated_at,
        started_at=order.started_at,
        estimated_completion=estimated_completion,
        service_name=service_name
    )


@router.patch("/orders/{order_id}/tracking")
async def update_order_tracking(
    order_id: UUID,
    data: LiveTrackingUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Update the current step of an order (booster/admin only)."""
    from app.models.order import OrderBooster, OrderBoosterStatus

    result = await db.execute(select(Order).where(Order.id == order_id).with_for_update())
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    # Booster authorization: admin always allowed, otherwise check assignment
    if not has_role(user, "admin"):
        is_assigned = False
        if order.booster_id == user.id:
            # Single-booster order: direct match
            is_assigned = True
        else:
            # Multi-booster order: check OrderBooster table for ACTIVE membership
            ob_result = await db.execute(
                select(OrderBooster).where(
                    OrderBooster.order_id == order_id,
                    OrderBooster.booster_id == user.id,
                    OrderBooster.status == OrderBoosterStatus.ACTIVE,
                )
            )
            is_assigned = ob_result.scalar_one_or_none() is not None

        if not is_assigned:
            raise HTTPException(
                status_code=409,
                detail="This order has been reassigned to another booster. Your update cannot be applied.",
            )

    if order.status != OrderStatus.IN_PROGRESS:
        raise HTTPException(
            status_code=400,
            detail=f"Order is no longer in progress. Current status: {order.status.value}",
        )

    # Safety net: auto-initialize step to WAITING if missing (fixes orders
    # that entered IN_PROGRESS without step initialization, e.g. admin assign)
    if order.current_step is None:
        await execute_step_transition(
            db=db,
            order=order,
            new_step=BoostStep.WAITING,
            actor_type=ActorType.SYSTEM,
            actor_id=None,
        )

    # Update step via state machine (validates + records history + timestamps)
    actor_type = ActorType.ADMIN if has_role(user, "admin") else ActorType.BOOSTER
    await execute_step_transition(
        db=db,
        order=order,
        new_step=BoostStep(data.step),
        actor_type=actor_type,
        actor_id=user.id,
    )

    # Save IDs before commit to avoid MissingGreenlet on lazy-load
    ws_customer_id = str(order.customer_id)
    ws_booster_id = str(order.booster_id) if order.booster_id else None
    ws_order_id = str(order.id)
    ws_order_number = order.order_number

    await db.commit()

    # Fire-and-forget WebSocket step notification
    try:
        await manager.notify_step_update(
            {
                "order_id": ws_order_id,
                "order_number": ws_order_number,
                "step": data.step,
                "step_name": STEP_INFO.get(data.step, {}).get("name", data.step),
            },
            ws_customer_id,
            ws_booster_id,
        )
    except Exception:
        logger.warning("WebSocket step notification failed for order %s", ws_order_id, exc_info=True)

    # Send webhook to notify customer of tracking update
    try:
        # Get customer info
        customer_result = await db.execute(select(User).where(User.id == order.customer_id))
        customer = customer_result.scalar_one_or_none()

        # Get service name
        service_name = "Unknown"
        if order.service_id:
            service_result = await db.execute(select(Service).where(Service.id == order.service_id))
            service = service_result.scalar_one_or_none()
            if service:
                service_name = service.name

        step_info = STEP_INFO.get(data.step, STEP_INFO["waiting"])

        if customer and customer.discord_id:
            async with httpx.AsyncClient() as client:
                await client.post(
                    f"{BOT_WEBHOOK_URL}/webhook/tracking-update",
                    json={
                        "customer_discord_id": customer.discord_id,
                        "order_number": order.order_number,
                        "service_name": service_name,
                        "step_name": step_info["name"],
                        "step_description": step_info["description"],
                        "step_order": step_info["order"],
                        "total_steps": TOTAL_STEPS,
                        "booster_name": user.discord_username,
                    },
                    headers={"X-Bot-Key": get_settings().bot_api_key},
                    timeout=10.0
                )
    except httpx.HTTPError as e:
        logger.warning("Failed to send tracking webhook: %s", e)

    # If step is "waiting_completion", notify all admins
    if data.step == "waiting_completion":
        try:
            await notify_admins_order_ready_for_completion(
                db=db,
                order=order,
                booster_name=user.discord_username or "Unknown",
                service_name=service_name
            )
        except Exception as e:  # Intentionally broad: notification failures must not block tracking update
            logger.warning("Failed to notify admins of order ready for completion: %s", e)

    return {"success": True, "current_step": data.step}


# ==================== ESTIMATED COMPLETION TIME ====================

@router.get("/orders/{order_id}/eta", response_model=ETAResponse)
async def get_order_eta(
    order_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get estimated completion time for an order."""
    result = await db.execute(select(Order).where(Order.id == order_id))
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    # Allow customer, booster, or admin
    if order.customer_id != user.id and order.booster_id != user.id and not has_role(user, "admin"):
        raise HTTPException(status_code=403, detail="Access denied")

    estimated_minutes = None
    estimated_completion = None
    elapsed_minutes = None
    remaining_minutes = None
    progress_percent = None

    if order.service_id:
        service_result = await db.execute(select(Service).where(Service.id == order.service_id))
        service = service_result.scalar_one_or_none()
        if service:
            estimated_minutes = service.estimated_minutes

    if order.started_at and estimated_minutes:
        estimated_completion = order.started_at + timedelta(minutes=estimated_minutes)
        elapsed = datetime.now(timezone.utc).replace(tzinfo=None) - order.started_at
        elapsed_minutes = int(elapsed.total_seconds() / 60)
        remaining_minutes = max(0, estimated_minutes - elapsed_minutes)
        progress_percent = min(100, int((elapsed_minutes / estimated_minutes) * 100))

    return ETAResponse(
        order_id=order.id,
        started_at=order.started_at,
        estimated_minutes=estimated_minutes,
        estimated_completion=estimated_completion,
        elapsed_minutes=elapsed_minutes,
        remaining_minutes=remaining_minutes,
        progress_percent=progress_percent
    )


# ==================== ORDER SCREENSHOTS ====================

@router.get("/orders/{order_id}/screenshots", response_model=list[OrderScreenshotResponse])
async def list_order_screenshots(
    order_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get screenshots for an order."""
    result = await db.execute(select(Order).where(Order.id == order_id))
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    # Allow customer, booster, or admin
    if order.customer_id != user.id and order.booster_id != user.id and not has_role(user, "admin"):
        raise HTTPException(status_code=403, detail="Access denied")

    result = await db.execute(
        select(OrderScreenshot)
        .where(OrderScreenshot.order_id == order_id)
        .order_by(OrderScreenshot.created_at.asc())
    )
    screenshots = result.scalars().all()

    # Batch-load all referenced boosters in one query (avoids N+1)
    booster_ids = {ss.booster_id for ss in screenshots if ss.booster_id}
    booster_map: dict = {}
    if booster_ids:
        booster_result = await db.execute(select(User).where(User.id.in_(booster_ids)))
        booster_map = {u.id: u for u in booster_result.scalars().all()}

    response = []
    for ss in screenshots:
        booster = booster_map.get(ss.booster_id)
        booster_name = booster.discord_username if booster else "Unknown"
        response.append(OrderScreenshotResponse(
            id=ss.id,
            order_id=ss.order_id,
            image_url=ss.image_url,
            caption=ss.caption,
            booster_name=booster_name,
            created_at=ss.created_at
        ))

    return response


@router.post("/orders/{order_id}/screenshots", response_model=OrderScreenshotResponse,
              dependencies=[Depends(rate_limit_uploads)])
async def upload_order_screenshot(
    order_id: UUID,
    file: UploadFile = File(...),
    caption: str | None = Query(None, max_length=500),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Upload a screenshot for an order (booster/admin only)."""
    result = await db.execute(select(Order).where(Order.id == order_id))
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    # Only booster or admin can upload
    if order.booster_id != user.id and not has_role(user, "admin"):
        raise HTTPException(status_code=403, detail="Only assigned booster or admin can upload screenshots")

    # Read file content in chunks with a 10 MB hard limit (screenshots)
    max_size = 10 * 1024 * 1024  # 10 MB
    chunk_size = 1024 * 1024     # 1 MB
    chunks: list[bytes] = []
    total_read = 0
    while True:
        chunk = await file.read(chunk_size)
        if not chunk:
            break
        total_read += len(chunk)
        if total_read > max_size:
            raise HTTPException(
                status_code=413,
                detail=f"Image exceeds maximum allowed size of {max_size // (1024 * 1024)} MB",
            )
        chunks.append(chunk)
    content = b"".join(chunks)

    # Validate file content via magic bytes
    try:
        ext = validate_image_upload(content)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid image format")

    # Check screenshot limit per order (max 20)
    count_result = await db.execute(
        select(func.count()).where(OrderScreenshot.order_id == order_id)
    )
    count = count_result.scalar()
    if count >= 20:
        raise HTTPException(status_code=400, detail="Maximum 20 screenshots per order")

    # Save file
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    filename = f"{uuid_mod.uuid4()}.{ext}"
    filepath = os.path.join(UPLOAD_DIR, filename)

    async with aiofiles.open(filepath, "wb") as f:
        await f.write(content)

    image_url = f"/uploads/screenshots/{filename}"

    screenshot = OrderScreenshot(
        order_id=order_id,
        booster_id=user.id,
        image_url=image_url,
        caption=caption
    )
    db.add(screenshot)
    await db.commit()
    await db.refresh(screenshot)

    # Send webhook to notify customer of screenshot upload
    try:
        # Get customer info
        customer_result = await db.execute(select(User).where(User.id == order.customer_id))
        customer = customer_result.scalar_one_or_none()

        # Get service name
        service_name = "Unknown"
        if order.service_id:
            service_result = await db.execute(select(Service).where(Service.id == order.service_id))
            service = service_result.scalar_one_or_none()
            if service:
                service_name = service.name

        # Get screenshot count
        screenshot_count = count + 1

        if customer and customer.discord_id:
            async with httpx.AsyncClient() as client:
                await client.post(
                    f"{BOT_WEBHOOK_URL}/webhook/screenshot-uploaded",
                    json={
                        "customer_discord_id": customer.discord_id,
                        "order_number": order.order_number,
                        "service_name": service_name,
                        "booster_name": user.discord_username,
                        "caption": caption,
                        "screenshot_count": screenshot_count,
                        "image_url": image_url,
                        "image_filename": filename,
                    },
                    headers={"X-Bot-Key": get_settings().bot_api_key},
                    timeout=10.0
                )
    except httpx.HTTPError as e:
        logger.warning("Failed to send screenshot webhook: %s", e)

    return OrderScreenshotResponse(
        id=screenshot.id,
        order_id=screenshot.order_id,
        image_url=screenshot.image_url,
        caption=screenshot.caption,
        booster_name=user.discord_username,
        created_at=screenshot.created_at
    )


@router.delete("/orders/{order_id}/screenshots/{screenshot_id}")
async def delete_order_screenshot(
    order_id: UUID,
    screenshot_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Delete a screenshot (uploader or admin only)."""
    result = await db.execute(
        select(OrderScreenshot).where(
            OrderScreenshot.id == screenshot_id,
            OrderScreenshot.order_id == order_id
        )
    )
    screenshot = result.scalar_one_or_none()

    if not screenshot:
        raise HTTPException(status_code=404, detail="Screenshot not found")

    # Only uploader or admin can delete
    if screenshot.booster_id != user.id and not has_role(user, "admin"):
        raise HTTPException(status_code=403, detail="Only uploader or admin can delete screenshot")

    # Delete file - validate path stays within upload directory to prevent traversal
    from pathlib import Path
    safe_base = Path(UPLOAD_DIR).resolve()
    filename_only = Path(screenshot.image_url).name
    filepath = (safe_base / filename_only).resolve()
    if str(filepath).startswith(str(safe_base)) and filepath.exists():
        filepath.unlink()

    await db.delete(screenshot)
    await db.commit()

    return {"success": True}
