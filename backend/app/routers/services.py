import logging

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import selectinload
from pydantic import BaseModel, ValidationError
from uuid import UUID
from typing import Any
import uuid as uuid_lib
import json
from pathlib import Path
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

from app.database import get_db
from app.list_pages import Search
from app.redis import redis_client
from app.upload_validation import validate_image_upload

# Ensure uploads directory exists
UPLOAD_DIR = Path("/app/uploads/services")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
from app.models.service import MAX_BOOSTERS, MAX_RAID_PLAYERS, MIN_RAID_PLAYERS, Service, ServiceOption, ServiceCategory, OptionType
from app.models.audit import AuditLog, AuditAction
from app.models.game import Game
from app.models.marketing import Bundle, BundleItem
from app.models.order import Order, Region
from app.services.marketing_service import marketing_service
from app.services.order_service import calculate_order_total
from app.services.raid_prices import (
    as_logged, named, new_list, price_from_list, refuse_new_size, refuse_raids, runs_of, save_price_list,
)
from app.schemas.service import (
    CatalogueService, CategoryResponse, DeleteCheck, PriceRequest, PriceResponse,
    ServiceCreate, ServiceUpdate,
    ServiceOptionCreate, ServiceOptionResponse
)
from app.schemas.raid import check_raid
from app.schemas.team import check_roles
from app.permissions import require_permission, MANAGE_CATALOG
from app.models.user import User
from app.wording import category_name

router = APIRouter(prefix="/services", tags=["Services"])

# What an answer with a service reads of it.
WHOLE = (selectinload(Service.options), selectinload(Service.raid_prices), selectinload(Service.game))


async def invalidate_services_cache():
    """Delete all service list and categories cache keys.

    Uses SCAN instead of KEYS to avoid blocking Redis on large key spaces.
    """
    try:
        all_keys: list[str] = []
        async for key in redis_client.scan_iter(match="services:list:*", count=100):
            all_keys.append(key)
        async for key in redis_client.scan_iter(match="categories:*", count=100):
            all_keys.append(key)
        if all_keys:
            await redis_client.delete(*all_keys)
    except Exception as e:
        logger.error("Failed to invalidate services cache: %s", e, exc_info=True)


@router.get("", response_model=list[CatalogueService])
async def list_services(
    category: ServiceCategory | None = None,
    game_id: UUID | None = None,
    search: Search = None,
    price_min: int | None = Query(None, ge=0, le=999_999_999),
    price_max: int | None = Query(None, ge=0, le=999_999_999),
    region: str | None = None,
    db: AsyncSession = Depends(get_db)
):
    """List the services that are for sale, optionally filtered by category, game, search text, and price range."""
    # Normalize empty search to None
    if search is not None:
        search = search.strip() or None

    # Validate region — only allow known values, default to "eu"
    valid_regions = {"eu", "us", "kr", "tw"}
    if region not in valid_regions:
        region = "eu"

    # What everybody asks for in the same few ways is kept. A search or a price is of who writes it, and there is no end of them.
    is_kept = search is None and price_min is None and price_max is None
    cache_key = f"services:list:{category}:{game_id}:{region}"

    # Try cache first (gracefully degrade if Redis unavailable)
    try:
        cached = await redis_client.get(cache_key) if is_kept else None
        if cached:
            return json.loads(cached)
    except Exception as e:
        logger.error("Redis cache read failed for services: %s", e, exc_info=True)

    query = select(Service).options(*WHOLE).where(Service.is_active == True)

    if category:
        query = query.where(Service.category == category)
    if game_id:
        query = query.where(Service.game_id == game_id)

    # Text search across name, description, plain_description
    if search:
        # Escape LIKE wildcards to prevent injection of % and _
        escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        search_term = f"%{escaped}%"
        query = query.where(
            or_(
                Service.name.ilike(search_term),
                Service.description.ilike(search_term),
                Service.plain_description.ilike(search_term),
            )
        )

    # Price range filtering by region
    if price_min is not None or price_max is not None:
        price_column_map = {
            "eu": Service.price_eu,
            "us": Service.price_us,
            "kr": Service.price_kr,
            "tw": Service.price_tw,
        }
        price_col = price_column_map.get(region or "eu", Service.price_eu)
        if price_min is not None:
            query = query.where(price_col >= price_min)
        if price_max is not None:
            query = query.where(price_col <= price_max)

    query = query.order_by(Service.sort_order, Service.name)
    result = await db.execute(query)
    services = result.scalars().all()

    response_data = [CatalogueService.model_validate(s).model_dump(mode="json") for s in services]

    # Cache for 1 hour. The id of a game that does not exist can be any one
    if is_kept and (services or not game_id):
        try:
            await redis_client.setex(cache_key, 3600, json.dumps(response_data))
        except Exception as e:
            logger.error("Failed to cache services: %s", e, exc_info=True)

    return response_data


@router.get("/all", response_model=list[CatalogueService], dependencies=[require_permission(MANAGE_CATALOG)])
async def list_every_service(category: ServiceCategory | None = None, game_id: UUID | None = None, db: AsyncSession = Depends(get_db)):
    """List all of them, also the ones that are off, as an admin of the catalogue left them a moment ago."""
    query = select(Service).options(*WHOLE).order_by(Service.sort_order, Service.name)
    if category:
        query = query.where(Service.category == category)
    if game_id:
        query = query.where(Service.game_id == game_id)
    return (await db.scalars(query)).all()


# The ones that are sold, in the order of the web
CATEGORY_ICONS = {
    ServiceCategory.MYTHIC_PLUS: "\U0001f511",
    ServiceCategory.RAID: "\u2694\ufe0f",
    ServiceCategory.PVP: "\U0001f3c6",
    ServiceCategory.LEVELING: "\U0001f4c8",
    ServiceCategory.ACHIEVEMENT: "\U0001f396\ufe0f",
}


@router.get("/categories", response_model=list[CategoryResponse])
async def list_categories(
    game_id: UUID | None = None,
    region: Region | None = None,
    db: AsyncSession = Depends(get_db),
):
    """List all service categories with how many active services each one has: with a region, only the ones that it sells."""
    cache_key = f"categories:{game_id or 'all'}" + (f":{region.value}" if region else "")

    try:
        cached = await redis_client.get(cache_key)
        if cached:
            return json.loads(cached)
    except Exception as e:
        logger.error("Redis cache read failed for categories: %s", e, exc_info=True)

    count_query = (
        select(Service.category, func.count(Service.id))
        .where(Service.is_active == True)
        .group_by(Service.category)
    )
    if game_id:
        count_query = count_query.where(Service.game_id == game_id)
    if region:  # without a price there it is not sold there
        count_query = count_query.where(getattr(Service, f"price_{region.value}") > 0)

    result = await db.execute(count_query)
    counts = dict(result.all())

    categories = []
    for cat, icon in CATEGORY_ICONS.items():
        categories.append(CategoryResponse(
            name=category_name(cat),
            slug=cat.value,
            icon=icon,
            service_count=counts.get(cat, 0),
        ))

    response_data = [c.model_dump() for c in categories]

    if counts or not game_id:  # as above
        try:
            await redis_client.setex(cache_key, 300, json.dumps(response_data))
        except Exception as e:
            logger.error("Failed to cache categories: %s", e, exc_info=True)

    return response_data


@router.get("/{service_id}", response_model=CatalogueService)
async def get_service(service_id: UUID, db: AsyncSession = Depends(get_db)):
    """Get a specific service by ID."""
    result = await db.execute(
        select(Service)
        .options(*WHOLE)
        .where(Service.id == service_id)
    )
    service = result.scalar_one_or_none()

    if not service:
        raise HTTPException(status_code=404, detail="Service not found")

    return CatalogueService.model_validate(service)


@router.post("/{service_id}/price", response_model=PriceResponse)
async def get_service_price(service_id: UUID, data: PriceRequest, db: AsyncSession = Depends(get_db)):
    """What an order of this service would cost now. The order window shows this price."""
    service = await db.scalar(
        select(Service).options(selectinload(Service.options)).where(Service.id == service_id)
    )
    if not service:
        raise HTTPException(status_code=404, detail="Service not found")
    if not service.is_active:
        raise HTTPException(status_code=400, detail="Service is not available")
    refuse_raids(service)
    try:
        price = await calculate_order_total(db, service, data.region.value, data.selected_options)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return PriceResponse(
        total_gold=price.total, full_price=price.full, sale_name=price.sale.name if price.sale else None
    )


async def _refuse_without_game(db: AsyncSession, game_id: UUID | None) -> None:
    """Somebody can delete the game of a service while its form is open."""
    if game_id and not await db.get(Game, game_id):
        raise HTTPException(400, "The game of this service no longer exists. Load the page again to see the ones that do")


@router.post("", response_model=CatalogueService)
async def create_service(
    data: ServiceCreate,
    admin: User = require_permission(MANAGE_CATALOG),
    db: AsyncSession = Depends(get_db)
):
    """Create a new service (admin only)."""
    await _refuse_without_game(db, data.game_id)
    service = Service(
        name=data.name,
        category=data.category,
        description=data.description,
        plain_description=data.plain_description,
        price_eu=data.price_eu,
        price_us=data.price_us,
        price_kr=data.price_kr,
        price_tw=data.price_tw,
        is_active=data.is_active,
        image_url=data.image_url,
        sort_order=data.sort_order,
        estimated_minutes=data.estimated_minutes,
        default_boosters_required=data.default_boosters_required,
        role_template=data.role_template,
        invitation_timeout_minutes=data.invitation_timeout_minutes,
        raid_max_players=data.raid_max_players,
        raid_prices=new_list(data.raid_prices or ()),
        game_id=data.game_id,
    )
    if service.raid_max_players:
        price_from_list(service)
    db.add(service)
    await db.flush()

    # Add options if provided
    if data.options:
        for opt_data in data.options:
            option = ServiceOption(
                service_id=service.id,
                name=opt_data.name,
                option_type=opt_data.option_type,
                choices=opt_data.choices,
                min_value=opt_data.min_value,
                max_value=opt_data.max_value,
                price_per_unit=opt_data.price_per_unit,
                boolean_price=opt_data.boolean_price,
                is_required=opt_data.is_required,
                sort_order=opt_data.sort_order
            )
            db.add(option)

    # Audit log: service created
    db.add(AuditLog(
        user_id=admin.id,
        user_name=admin.discord_username,
        user_role=admin.role.value,
        action=AuditAction.SERVICE_CREATED,
        resource_type="service",
        resource_id=str(service.id),
        resource_name=service.name,
        details={
            "category": service.category.value,
            "is_active": service.is_active,
            "price_eu": service.price_eu,
            "price_us": service.price_us,
            **({"raid_max_players": service.raid_max_players, "raid_prices": as_logged(service.raid_prices)}
               if service.raid_max_players else {}),
        },
    ))

    await db.commit()
    await db.refresh(service)
    await invalidate_services_cache()

    # Reload with options and game
    result = await db.execute(
        select(Service)
        .options(*WHOLE)
        .where(Service.id == service.id)
    )
    service = result.scalar_one()

    return CatalogueService.model_validate(service)


@router.put("/{service_id}")
async def update_service(
    service_id: UUID,
    data: ServiceUpdate,
    admin: User = require_permission(MANAGE_CATALOG),
    db: AsyncSession = Depends(get_db)
):
    """Update a service (admin only)."""
    # Locked: the roles and the number are checked together, and another edit could change one of them meanwhile.
    result = await db.execute(
        select(Service)
        .options(*WHOLE)
        .where(Service.id == service_id)
        .with_for_update(key_share=True)
    )
    service = result.scalar_one_or_none()

    if not service:
        raise HTTPException(status_code=404, detail="Service not found")
    await _refuse_without_game(db, data.game_id)

    # Capture changes for audit log before applying updates
    update_data = data.model_dump(exclude_unset=True, exclude={"raid_prices"})
    players = update_data.get("raid_max_players", service.raid_max_players)
    try:
        check_raid(
            players, data.raid_prices, update_data.get("default_boosters_required", service.default_boosters_required),
            bool(service.options),
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    await refuse_new_size(db, service, players)
    if players is not None:  # its list says them
        update_data = {field: value for field, value in update_data.items() if not field.startswith("price_")}
    # Only if one of them changes: a service with roles from before the rule can still be edited or retired.
    if {"default_boosters_required", "role_template"} & update_data.keys():
        try:
            check_roles(
                update_data.get("default_boosters_required", service.default_boosters_required),
                update_data.get("role_template", service.role_template),
            )
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
    changes: dict[str, dict] = {}
    for field, new_value in update_data.items():
        old_value = getattr(service, field)
        if old_value != new_value:
            old_ser = old_value.value if hasattr(old_value, 'value') else old_value
            new_ser = new_value.value if hasattr(new_value, 'value') else new_value
            if isinstance(old_ser, UUID):
                old_ser = str(old_ser)
            if isinstance(new_ser, UUID):
                new_ser = str(new_ser)
            changes[field] = {"old": old_ser, "new": new_ser}

    # Determine audit action: disable/enable vs general update
    is_disable = "is_active" in update_data and not update_data["is_active"] and service.is_active
    is_enable = "is_active" in update_data and update_data["is_active"] and not service.is_active
    if is_disable:
        audit_action = AuditAction.SERVICE_DISABLED
    elif is_enable:
        audit_action = AuditAction.SERVICE_ENABLED
    else:
        audit_action = AuditAction.SERVICE_UPDATED

    if is_enable and update_data.get("category", service.category) == ServiceCategory.GIFT_CARD:
        raise HTTPException(409, "Gift cards are not sold any more, so this service stays off")

    _SERVICE_ALLOWED_FIELDS = {
        "name", "category", "description", "plain_description",
        "price_eu", "price_us", "price_kr", "price_tw",
        "is_active", "image_url", "sort_order", "estimated_minutes",
        "default_boosters_required", "role_template",
        "invitation_timeout_minutes", "raid_max_players", "game_id",
    }
    # The list first: it can be refused
    listed = as_logged(service.raid_prices)
    if players is None:
        service.raid_prices = []
    elif data.raid_prices is not None:
        await save_price_list(db, service, data.raid_prices)
    else:
        price_from_list(service)  # it can have become a raid just now
    if listed != (now := as_logged(service.raid_prices)):
        changes["raid_prices"] = {"old": listed, "new": now}
    for field, value in update_data.items():
        if field in _SERVICE_ALLOWED_FIELDS:
            setattr(service, field, value)

    # Audit log: service updated/disabled/enabled
    if changes:
        db.add(AuditLog(
            user_id=admin.id,
            user_name=admin.discord_username,
            user_role=admin.role.value,
            action=audit_action,
            resource_type="service",
            resource_id=str(service.id),
            resource_name=service.name,
            details={"changes": changes},
        ))

    await db.commit()
    await invalidate_services_cache()

    # Check for bundles affected by service disable
    affected_bundles: list[dict] = []
    if is_disable:
        rows = await marketing_service.get_bundles_affected_by_service(db, service_id)
        if rows:
            affected_bundles = [{"id": str(r[0]), "name": r[1]} for r in rows]
            logger.warning(
                "Disabling service %s affects %d active bundle(s): %s",
                service_id,
                len(affected_bundles),
                [b["name"] for b in affected_bundles],
            )

    # Reload to pick up game relationship changes
    result = await db.execute(
        select(Service)
        .options(*WHOLE)
        .where(Service.id == service_id)
    )
    service = result.scalar_one()

    response = CatalogueService.model_validate(service).model_dump(mode="json")
    if affected_bundles:
        response["affected_bundles"] = affected_bundles
    return response


async def _why_not_deleted(db: AsyncSession, service_id: UUID) -> str | None:
    """What would be left without this service. None if it can be deleted: what customers and admins saved for it, such
    as a favourite or its SLA rule, goes with it. All of it stays when the service is disabled."""
    bundles = (await db.execute(
        select(Bundle.id, Bundle.name).where(Bundle.id.in_(
            select(BundleItem.bundle_id).where(BundleItem.service_id == service_id)
        )).order_by(Bundle.name)
    )).all()
    # The order of a bundle only keeps the first of its services.
    sold = or_(Order.service_id == service_id, Order.bundle_id.in_([bundle.id for bundle in bundles]))
    if await db.scalar(select(Order.id).where(sold).limit(1)):
        return "This service was sold, and its orders take their name from it. Disable the service instead"
    if runs := await runs_of(db, service_id):
        return f"This raid has runs ({named(runs)}). Disable the service instead"
    if bundles:
        # They would go on sale with less inside, at the same price.
        names = ", ".join(bundle.name for bundle in bundles)
        return f"These bundles include this service: {names}. Take it out of them first, or disable the service instead"
    return None


@router.get("/{service_id}/delete-check", response_model=DeleteCheck)
async def check_service_deletion(
    service_id: UUID,
    admin: User = require_permission(MANAGE_CATALOG),
    db: AsyncSession = Depends(get_db)
):
    """Whether a service can be deleted, for the panel to say it before the admin confirms."""
    if not await db.scalar(select(Service.id).where(Service.id == service_id)):
        raise HTTPException(status_code=404, detail="Service not found")
    return DeleteCheck(refusal=await _why_not_deleted(db, service_id))


@router.delete("/{service_id}")
async def delete_service(
    service_id: UUID,
    admin: User = require_permission(MANAGE_CATALOG),
    db: AsyncSession = Depends(get_db)
):
    """Delete a service that nobody bought (admin only). One that was sold is disabled."""
    # Locked: an order that is being saved with this service holds it, so it is seen here.
    service = await db.scalar(select(Service).where(Service.id == service_id).with_for_update())
    if not service:
        raise HTTPException(status_code=404, detail="Service not found")
    if why := await _why_not_deleted(db, service_id):
        raise HTTPException(status_code=409, detail=why)

    # Audit log: service deleted (add before delete so name is still accessible)
    db.add(AuditLog(
        user_id=admin.id,
        user_name=admin.discord_username,
        user_role=admin.role.value,
        action=AuditAction.SERVICE_DELETED,
        resource_type="service",
        resource_id=str(service.id),
        resource_name=service.name,
        details={"category": service.category.value},
    ))

    await db.delete(service)
    await db.commit()
    await invalidate_services_cache()

    return {"message": "Service deleted successfully"}


@router.post("/{service_id}/options", response_model=ServiceOptionResponse)
async def add_service_option(
    service_id: UUID,
    data: ServiceOptionCreate,
    admin: User = require_permission(MANAGE_CATALOG),
    db: AsyncSession = Depends(get_db)
):
    """Add an option to a service (admin only)."""
    result = await db.execute(select(Service).where(Service.id == service_id))
    service = result.scalar_one_or_none()

    if not service:
        raise HTTPException(status_code=404, detail="Service not found")
    try:
        check_raid(service.raid_max_players, None, 1, has_options=True)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

    option = ServiceOption(
        service_id=service_id,
        name=data.name,
        option_type=data.option_type,
        choices=data.choices,
        min_value=data.min_value,
        max_value=data.max_value,
        price_per_unit=data.price_per_unit,
        boolean_price=data.boolean_price,
        is_required=data.is_required,
        sort_order=data.sort_order
    )
    db.add(option)
    await db.commit()
    await db.refresh(option)
    await invalidate_services_cache()

    return ServiceOptionResponse.model_validate(option)


@router.post("/{service_id}/image")
async def upload_service_image(
    service_id: UUID,
    file: UploadFile = File(...),
    admin: User = require_permission(MANAGE_CATALOG),
    db: AsyncSession = Depends(get_db)
):
    """Upload an image for a service (admin only)."""
    result = await db.execute(select(Service).where(Service.id == service_id))
    service = result.scalar_one_or_none()

    if not service:
        raise HTTPException(status_code=404, detail="Service not found")

    # Read file content in chunks with a 5 MB hard limit
    max_size = 5 * 1024 * 1024  # 5 MB
    chunk_size = 1024 * 1024    # 1 MB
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

    # Validate via magic bytes
    try:
        content, ext = validate_image_upload(content)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid image format")

    # Generate unique filename using validated extension
    filename = f"{uuid_lib.uuid4()}.{ext}"
    filepath = UPLOAD_DIR / filename

    # Save file
    with open(filepath, "wb") as f:
        f.write(content)

    # Update service with image URL
    service.image_url = f"/uploads/services/{filename}"
    await db.commit()
    await invalidate_services_cache()

    return {"image_url": service.image_url}


@router.delete("/{service_id}/image")
async def delete_service_image(
    service_id: UUID,
    admin: User = require_permission(MANAGE_CATALOG),
    db: AsyncSession = Depends(get_db)
):
    """Delete the image for a service (admin only)."""
    result = await db.execute(select(Service).where(Service.id == service_id))
    service = result.scalar_one_or_none()

    if not service:
        raise HTTPException(status_code=404, detail="Service not found")

    if service.image_url:
        # Try to delete the file — validate path stays within UPLOAD_DIR
        filename = service.image_url.split("/")[-1]
        filepath = UPLOAD_DIR / filename
        if filepath.resolve().is_relative_to(UPLOAD_DIR.resolve()) and filepath.exists():
            filepath.unlink()

        service.image_url = None
        await db.commit()
        await invalidate_services_cache()

    return {"message": "Image deleted"}


# ==================== Export/Import Endpoints ====================

class ServiceExportData(BaseModel):
    """Schema for a single service in export format."""
    name: str
    category: str
    description: str
    price_eu: int
    price_us: int
    price_kr: int
    price_tw: int
    is_active: bool
    image_url: str | None
    sort_order: int
    estimated_minutes: int | None
    default_boosters_required: int
    options: list[dict[str, Any]]


class ServiceImportRequest(BaseModel):
    """Schema for importing services."""
    services: list[dict[str, Any]]
    update_existing: bool = False  # If true, updates services with matching names


class ServiceImportResult(BaseModel):
    """Result of service import operation."""
    total: int
    created: int
    updated: int
    skipped: int
    errors: list[dict[str, Any]]


@router.get("/export/json")
async def export_services(
    category: ServiceCategory | None = None,
    include_inactive: bool = True,
    admin: User = require_permission(MANAGE_CATALOG),
    db: AsyncSession = Depends(get_db)
):
    """
    Export all services as JSON (admin only).

    Returns a JSON file with all services and their options.
    Can be filtered by category.
    """
    query = select(Service).options(*WHOLE)

    if category:
        query = query.where(Service.category == category)
    if not include_inactive:
        query = query.where(Service.is_active == True)

    query = query.order_by(Service.category, Service.sort_order, Service.name)
    result = await db.execute(query)
    services = result.scalars().all()

    export_data = {
        "export_date": datetime.now(timezone.utc).isoformat(),
        "total_services": len(services),
        "services": []
    }

    for service in services:
        service_data = {
            "name": service.name,
            "category": service.category.value,
            "description": service.description,
            "plain_description": service.plain_description,
            "price_eu": service.price_eu,
            "price_us": service.price_us,
            "price_kr": service.price_kr,
            "price_tw": service.price_tw,
            "is_active": service.is_active,
            "image_url": service.image_url,
            "sort_order": service.sort_order,
            "estimated_minutes": service.estimated_minutes,
            "default_boosters_required": service.default_boosters_required,
            "role_template": service.role_template,
            "invitation_timeout_minutes": service.invitation_timeout_minutes,
            "raid_max_players": service.raid_max_players,
            "game": service.game.slug if service.game else None,
            "options": [],
            "raid_prices": as_logged(service.raid_prices),
        }

        for option in sorted(service.options, key=lambda o: o.sort_order):
            option_data = {
                "name": option.name,
                "option_type": option.option_type.value,
                "choices": option.choices,
                "min_value": option.min_value,
                "max_value": option.max_value,
                "price_per_unit": option.price_per_unit,
                "boolean_price": option.boolean_price,
                "is_required": option.is_required,
                "sort_order": option.sort_order
            }
            service_data["options"].append(option_data)

        export_data["services"].append(service_data)

    return JSONResponse(
        content=export_data,
        headers={
            "Content-Disposition": f"attachment; filename=services_export_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.json"
        }
    )


# What the import takes from the file, besides the game and the options.
_IMPORTED_FIELDS = (
    "name", "category", "description", "plain_description", "price_eu", "price_us", "price_kr", "price_tw",
    "is_active", "sort_order", "estimated_minutes", "default_boosters_required", "role_template",
    "invitation_timeout_minutes", "raid_max_players",
)


def _imported_service(row: dict, games: dict[str, UUID], saved: Service | None = None) -> ServiceCreate:
    """An imported service with the rules of the API: one that breaks them would take the catalogue down.

    What the file does not say stays as it was saved. Raises ValueError with what to correct.
    """
    values = {field: getattr(saved, field) for field in (*_IMPORTED_FIELDS, "game_id")} if saved else {}
    values.update({field: row[field] for field in _IMPORTED_FIELDS if field in row})
    if "game" in row:
        # By its short name: its id is another one in each installation.
        if row["game"] is not None and str(row["game"]) not in games:
            raise ValueError(f"game: No game is called '{str(row['game'])[:50]}'")
        values["game_id"] = None if row["game"] is None else games[str(row["game"])]
    if "options" in row:
        if not isinstance(row["options"], list) or not all(isinstance(option, dict) for option in row["options"]):
            raise ValueError("options: It has to be a list of options")
        values["options"] = [{"option_type": OptionType.SELECT.value, **option} for option in row["options"]]
        if saved is None:
            for option in values["options"]:
                if option["option_type"] not in [known.value for known in OptionType]:
                    option["option_type"] = OptionType.SELECT.value
    elif saved:
        check_raid(values["raid_max_players"], None, 1, has_options=bool(saved.options))
    if row.get("raid_prices") is not None:
        values["raid_prices"] = row["raid_prices"]
    return ServiceCreate.model_validate(values)


def _why_refused(error: ValueError, row: dict) -> str:
    """The first rule an imported service breaks, for whoever corrects the file."""
    if not isinstance(error, ValidationError):
        return str(error)
    first = error.errors()[0]
    where, reason = [part for part in first["loc"] if part != "[key]"], first["msg"].removeprefix("Value error, ")
    for field, what in (("options", "Option"), ("raid_prices", "Price")):
        if where and where[0] == field and len(where) > 1:
            number, line = where[1], row[field][where[1]]
            name = line.get("name") if isinstance(line, dict) else None
            where = [f"{what} '{name}'" if name else f"{what} {number + 1}", *where[2:]]
    return f"{', '.join(map(str, where))}: {reason}" if where else reason


@router.post("/import/json", response_model=ServiceImportResult)
async def import_services(
    file: UploadFile = File(...),
    update_existing: bool = Query(False, description="Update existing services with matching names"),
    admin: User = require_permission(MANAGE_CATALOG),
    db: AsyncSession = Depends(get_db)
):
    """
    Import services from a JSON file (admin only).

    Expected JSON format:
    {
        "services": [
            {
                "name": "Service Name",
                "category": "MYTHIC_PLUS",
                "description": "Description",
                "price_eu": 100000,
                "price_us": 100000,
                "price_kr": 100000,
                "price_tw": 100000,
                "is_active": true,
                "sort_order": 0,
                "estimated_minutes": 60,
                "default_boosters_required": 5,
                "role_template": {"tank": 1, "healer": 1, "mdps": 2, "rdps": 1},
                "options": [
                    {
                        "name": "Option Name",
                        "option_type": "select",
                        "choices": [...],
                        "is_required": true
                    }
                ]
            }
        ]
    }
    """
    # Read and parse JSON file (10 MB limit to prevent memory exhaustion)
    MAX_IMPORT_SIZE = 10 * 1024 * 1024
    try:
        content = await file.read()
        if len(content) > MAX_IMPORT_SIZE:
            raise HTTPException(status_code=400, detail="File too large (max 10 MB)")
        data = json.loads(content.decode('utf-8'))
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid data format")
    except (UnicodeDecodeError, ValueError):
        raise HTTPException(status_code=400, detail="Invalid data format")

    # Validate structure
    if not isinstance(data, dict) or "services" not in data:
        raise HTTPException(status_code=400, detail="JSON must contain a 'services' array")

    services_data = data["services"]
    if not isinstance(services_data, list):
        raise HTTPException(status_code=400, detail="'services' must be an array")

    results = {
        "total": len(services_data),
        "created": 0,
        "updated": 0,
        "skipped": 0,
        "errors": []
    }

    # Get existing services by name for duplicate checking
    known = {name.lower(): service_id for service_id, name in await db.execute(select(Service.id, Service.name))}
    games = {slug: game_id for game_id, slug in await db.execute(select(Game.id, Game.slug))}

    for idx, row in enumerate(services_data):
        name = str(row["name"]) if isinstance(row, dict) and row.get("name") is not None else "Unknown"
        # Only what the row says: a service can be called as this report calls a row without a name.
        known_id = known.get(name.lower()) if isinstance(row, dict) and isinstance(row.get("name"), str) else None
        problem = None
        try:
            if not isinstance(row, dict):
                raise ValueError("Each service has to be an object with its fields")
            if known_id and not update_existing:
                results["skipped"] += 1
                problem = "Service already exists (use update_existing=true to update)"
            else:
                # On its own: whatever happens to this row, the others go on and nothing of it is saved with them.
                async with db.begin_nested():
                    saved = None
                    if known_id:
                        # Read again: another row of the file can have changed it. Locked as in update_service.
                        saved = await db.scalar(
                            select(Service).where(Service.id == known_id).with_for_update(key_share=True)
                            .options(selectinload(Service.options), selectinload(Service.raid_prices))
                            .execution_options(populate_existing=True)
                        )
                    imported = _imported_service(row, games, saved)
                    values = imported.model_dump(include={*_IMPORTED_FIELDS, "game_id"})
                    service = saved or Service(raid_prices=[])
                    if saved:
                        await refuse_new_size(db, saved, imported.raid_max_players)
                    for field, value in values.items():
                        if not (saved and field == "name"):  # it can only differ in capital letters
                            setattr(service, field, value)
                    if imported.options is not None:
                        service.options = [ServiceOption(**option.model_dump()) for option in imported.options]
                    if service.raid_max_players is None:
                        service.raid_prices = []
                    elif imported.raid_prices is not None:
                        await save_price_list(db, service, imported.raid_prices)
                    else:
                        price_from_list(service)
                    db.add(service)
                known[name.lower()] = service.id
                results["updated" if saved else "created"] += 1
        except ValueError as e:
            problem = _why_refused(e, row)
        except HTTPException as refusal:
            problem = refusal.detail
        except SQLAlchemyError as e:
            # Without its text: an error of the database carries the values of the row.
            logger.warning("Row %d of an import of services could not be saved: %s", idx, type(e).__name__)
            problem = "It could not be saved. Check its texts, or create this service by hand"
        if problem:
            results["errors"].append({"index": idx, "name": name, "error": problem})

    # Commit all changes
    if results["created"] > 0 or results["updated"] > 0:
        await db.commit()
        await invalidate_services_cache()

    return ServiceImportResult(**results)


@router.get("/import/template")
async def get_import_template(
    admin: User = require_permission(MANAGE_CATALOG)
):
    """Get JSON template for service import."""
    template = {
        "services": [
            {
                "name": "Example Service",
                "category": "MYTHIC_PLUS",
                "description": "Service description here",
                "price_eu": 100000,
                "price_us": 100000,
                "price_kr": 100000,
                "price_tw": 100000,
                "is_active": True,
                "sort_order": 0,
                "estimated_minutes": 60,
                "options": [
                    {
                        "name": "Key Level",
                        "option_type": "select",
                        "choices": [
                            {"value": "10", "label": "+10", "price_modifier": 1.0},
                            {"value": "11", "label": "+11", "price_modifier": 1.2},
                            {"value": "12", "label": "+12", "price_modifier": 1.5}
                        ],
                        "is_required": True,
                        "sort_order": 0
                    },
                    {
                        "name": "Armor Stack",
                        "option_type": "boolean",
                        "boolean_price": 50000,
                        "is_required": False,
                        "sort_order": 1
                    }
                ]
            },
            {
                "name": "Example Team Service",
                "category": "RAID",
                "description": "A service that five boosters do together",
                "price_eu": 500000,
                "price_us": 500000,
                "price_kr": 500000,
                "price_tw": 500000,
                "is_active": True,
                "sort_order": 1,
                "estimated_minutes": 90,
                "default_boosters_required": 5,
                "role_template": {"tank": 1, "healer": 1, "mdps": 2, "rdps": 1},
                "invitation_timeout_minutes": None,
                "game": None,
                "options": []
            },
            {
                "name": "Example Raid",
                "category": "RAID",
                "description": "A raid with several customers in each run",
                "is_active": True,
                "sort_order": 2,
                "estimated_minutes": 180,
                "raid_max_players": 30,
                "raid_prices": [
                    {
                        "kind": "seat", "name": "VIP", "description": "All the loot of your armor that drops",
                        "price_eu": 1200000, "price_us": 1200000, "price_kr": 0, "price_tw": 0, "is_active": True
                    },
                    {
                        "kind": "item", "name": "Trinket of the last boss", "description": "On top of a seat. If it does not drop, its gold comes back",
                        "price_eu": 200000, "price_us": 200000, "price_kr": 0, "price_tw": 0, "is_active": True
                    }
                ]
            }
        ],
        "_documentation": {
            "categories": [category.value for category in CATEGORY_ICONS],
            "option_types": ["select", "number", "boolean"],
            "prices": "All prices are in gold (integer values)",
            "default_boosters_required": f"How many boosters do it, from 1 to {MAX_BOOSTERS}, the leader included (1 if missing)",
            "role_template": "Optional: how many of each role (tank, healer, mdps, rdps). They have to add up to "
                             "default_boosters_required. Without it any combination is valid",
            "invitation_timeout_minutes": "Optional: minutes that an invited booster has to answer (30 if missing)",
            "raid_max_players": f"Only for a raid: how many players fit in it, from {MIN_RAID_PLAYERS} to {MAX_RAID_PLAYERS}. It is only "
                                "sold in its runs, by its raid_prices: it takes no options, no team and no prices of its own",
            "raid_prices": "Only for a raid: its types of 'seat' and its 'item's, each with a name, a description and a price in each "
                           "region (0 where it is not sold). They replace the ones that it has",
            "game": "Optional: slug of a game of this installation",
            "select_options": "For 'select' type, provide a 'choices' array with value, label, and price_modifier",
            "number_options": "For 'number' type, provide min_value, max_value, and price_per_unit",
            "boolean_options": "For 'boolean' type, provide boolean_price (additional gold if true)"
        }
    }
    return template
