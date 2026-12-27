import logging

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_
from sqlalchemy.orm import selectinload
from pydantic import BaseModel
from uuid import UUID
from typing import Any
import os
import uuid as uuid_lib
import json
from pathlib import Path
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

from app.database import get_db
from app.redis import redis_client
from app.upload_validation import validate_image_upload

# Ensure uploads directory exists
UPLOAD_DIR = Path("/app/uploads/services")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
from app.models.service import Service, ServiceOption, ServiceCategory, OptionType
from app.models.audit import AuditLog, AuditAction
from app.services.marketing_service import marketing_service
from app.services.order_service import calculate_order_total
from app.schemas.service import (
    CategoryResponse, PriceRequest, PriceResponse,
    ServiceCreate, ServiceUpdate, ServiceResponse,
    ServiceOptionCreate, ServiceOptionResponse
)
from app.services.auth import get_admin_user
from app.permissions import require_permission, MANAGE_CATALOG
from app.models.user import User

router = APIRouter(prefix="/services", tags=["Services"])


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


@router.get("", response_model=list[ServiceResponse])
async def list_services(
    category: ServiceCategory | None = None,
    game_id: UUID | None = None,
    active_only: bool = True,
    search: str | None = None,
    price_min: int | None = Query(None, ge=0, le=999_999_999),
    price_max: int | None = Query(None, ge=0, le=999_999_999),
    region: str | None = None,
    db: AsyncSession = Depends(get_db)
):
    """List all services, optionally filtered by category, game, search text, and price range."""
    # Normalize empty search to None
    if search is not None:
        search = search.strip() or None

    # Validate region — only allow known values, default to "eu"
    valid_regions = {"eu", "us", "kr", "tw"}
    if region not in valid_regions:
        region = "eu"

    # Normalize search case for cache key (ILIKE is case-insensitive)
    cache_search = search.lower() if search else None
    cache_key = f"services:list:{category}:{game_id}:{active_only}:{cache_search}:{price_min}:{price_max}:{region}"

    # Try cache first (gracefully degrade if Redis unavailable)
    try:
        cached = await redis_client.get(cache_key)
        if cached:
            return json.loads(cached)
    except Exception as e:
        logger.error("Redis cache read failed for services: %s", e, exc_info=True)

    query = select(Service).options(
        selectinload(Service.options),
        selectinload(Service.game),
    )

    if category:
        query = query.where(Service.category == category)
    if game_id:
        query = query.where(Service.game_id == game_id)
    if active_only:
        query = query.where(Service.is_active == True)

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

    response_data = [ServiceResponse.model_validate(s).model_dump(mode="json") for s in services]

    # Cache for 1 hour
    try:
        await redis_client.setex(cache_key, 3600, json.dumps(response_data))
    except Exception as e:
        logger.error("Failed to cache services: %s", e, exc_info=True)

    return response_data


CATEGORY_DISPLAY = {
    ServiceCategory.MYTHIC_PLUS: {"name": "Mythic+", "icon": "\U0001f511"},
    ServiceCategory.RAID: {"name": "Raids", "icon": "\u2694\ufe0f"},
    ServiceCategory.PVP: {"name": "PvP", "icon": "\U0001f3c6"},
    ServiceCategory.LEVELING: {"name": "Leveling", "icon": "\U0001f4c8"},
    ServiceCategory.ACHIEVEMENT: {"name": "Achievements", "icon": "\U0001f396\ufe0f"},
    ServiceCategory.GOLD: {"name": "Gold", "icon": "\U0001f4b0"},
    ServiceCategory.GIFT_CARD: {"name": "Gift Cards", "icon": "\U0001f381"},
}


@router.get("/categories", response_model=list[CategoryResponse])
async def list_categories(
    game_id: UUID | None = None,
    db: AsyncSession = Depends(get_db),
):
    """List all service categories with active service counts."""
    cache_key = f"categories:{game_id or 'all'}"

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

    result = await db.execute(count_query)
    counts = dict(result.all())

    categories = []
    for cat in ServiceCategory:
        display = CATEGORY_DISPLAY.get(cat, {"name": cat.value, "icon": "\U0001f3ae"})
        categories.append(CategoryResponse(
            name=display["name"],
            slug=cat.value,
            icon=display["icon"],
            service_count=counts.get(cat, 0),
        ))

    response_data = [c.model_dump() for c in categories]

    try:
        await redis_client.setex(cache_key, 300, json.dumps(response_data))
    except Exception as e:
        logger.error("Failed to cache categories: %s", e, exc_info=True)

    return response_data


@router.get("/{service_id}", response_model=ServiceResponse)
async def get_service(service_id: UUID, db: AsyncSession = Depends(get_db)):
    """Get a specific service by ID."""
    result = await db.execute(
        select(Service)
        .options(selectinload(Service.options), selectinload(Service.game))
        .where(Service.id == service_id)
    )
    service = result.scalar_one_or_none()

    if not service:
        raise HTTPException(status_code=404, detail="Service not found")

    return ServiceResponse.model_validate(service)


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
    try:
        price = await calculate_order_total(db, service, data.region.value, data.selected_options)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return PriceResponse(
        total_gold=price.total, full_price=price.full, sale_name=price.sale.name if price.sale else None
    )


@router.post("", response_model=ServiceResponse)
async def create_service(
    data: ServiceCreate,
    admin: User = require_permission(MANAGE_CATALOG),
    db: AsyncSession = Depends(get_db)
):
    """Create a new service (admin only)."""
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
        game_id=data.game_id,
    )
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
        },
    ))

    await db.commit()
    await db.refresh(service)
    await invalidate_services_cache()

    # Reload with options and game
    result = await db.execute(
        select(Service)
        .options(selectinload(Service.options), selectinload(Service.game))
        .where(Service.id == service.id)
    )
    service = result.scalar_one()

    return ServiceResponse.model_validate(service)


@router.put("/{service_id}")
async def update_service(
    service_id: UUID,
    data: ServiceUpdate,
    admin: User = require_permission(MANAGE_CATALOG),
    db: AsyncSession = Depends(get_db)
):
    """Update a service (admin only)."""
    result = await db.execute(
        select(Service)
        .options(selectinload(Service.options), selectinload(Service.game))
        .where(Service.id == service_id)
    )
    service = result.scalar_one_or_none()

    if not service:
        raise HTTPException(status_code=404, detail="Service not found")

    # Capture changes for audit log before applying updates
    update_data = data.model_dump(exclude_unset=True)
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

    _SERVICE_ALLOWED_FIELDS = {
        "name", "category", "description", "plain_description",
        "price_eu", "price_us", "price_kr", "price_tw",
        "is_active", "image_url", "sort_order", "estimated_minutes",
        "default_boosters_required", "role_template",
        "invitation_timeout_minutes", "game_id",
    }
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
        .options(selectinload(Service.options), selectinload(Service.game))
        .where(Service.id == service_id)
    )
    service = result.scalar_one()

    response = ServiceResponse.model_validate(service).model_dump(mode="json")
    if affected_bundles:
        response["affected_bundles"] = affected_bundles
    return response


@router.delete("/{service_id}")
async def delete_service(
    service_id: UUID,
    admin: User = require_permission(MANAGE_CATALOG),
    db: AsyncSession = Depends(get_db)
):
    """Delete a service (admin only). Will fail only if there are active (non-completed) orders."""
    from app.models.order import Order, OrderStatus

    result = await db.execute(select(Service).where(Service.id == service_id))
    service = result.scalar_one_or_none()

    if not service:
        raise HTTPException(status_code=404, detail="Service not found")

    # Only check for ACTIVE orders (pending, confirmed, in_progress)
    # Completed and cancelled orders should NOT block deletion
    active_statuses = [OrderStatus.PENDING, OrderStatus.CONFIRMED, OrderStatus.IN_PROGRESS]
    active_order_count_result = await db.execute(
        select(func.count()).where(
            Order.service_id == service_id,
            Order.status.in_(active_statuses)
        )
    )
    active_order_count = active_order_count_result.scalar() or 0

    if active_order_count > 0:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot delete service: {active_order_count} active order(s) are in progress. Complete or cancel them first."
        )

    # Safe to delete - set service_id to NULL on completed/cancelled orders first
    await db.execute(
        Order.__table__.update()
        .where(Order.service_id == service_id)
        .values(service_id=None)
    )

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
        ext = validate_image_upload(content)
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
    query = select(Service).options(selectinload(Service.options))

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
            "options": []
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
    if "services" not in data:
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

    # Get existing services by name for duplicate checking (with options for update mode)
    existing_result = await db.execute(
        select(Service).options(selectinload(Service.options))
    )
    existing_services = {s.name.lower(): s for s in existing_result.scalars().all()}

    for idx, service_data in enumerate(services_data):
        try:
            # Validate required fields
            required_fields = ["name", "category", "description"]
            for field in required_fields:
                if field not in service_data:
                    raise ValueError(f"Missing required field: {field}")

            # Validate category
            try:
                category = ServiceCategory(service_data["category"])
            except ValueError:
                valid_categories = [c.value for c in ServiceCategory]
                raise ValueError(f"Invalid category '{service_data['category']}'. Must be one of: {valid_categories}")

            service_name_lower = service_data["name"].lower()

            # Check if service exists
            if service_name_lower in existing_services:
                if update_existing:
                    # Update existing service
                    existing = existing_services[service_name_lower]
                    existing.category = category
                    existing.description = service_data.get("description", existing.description)
                    existing.plain_description = service_data.get("plain_description", existing.plain_description)
                    existing.price_eu = service_data.get("price_eu", existing.price_eu)
                    existing.price_us = service_data.get("price_us", existing.price_us)
                    existing.price_kr = service_data.get("price_kr", existing.price_kr)
                    existing.price_tw = service_data.get("price_tw", existing.price_tw)
                    existing.is_active = service_data.get("is_active", existing.is_active)
                    existing.sort_order = service_data.get("sort_order", existing.sort_order)
                    existing.estimated_minutes = service_data.get("estimated_minutes", existing.estimated_minutes)
                    existing.default_boosters_required = service_data.get("default_boosters_required", existing.default_boosters_required)

                    # Update options if provided
                    if "options" in service_data:
                        # Delete existing options
                        for opt in list(existing.options):
                            await db.delete(opt)

                        # Add new options
                        for opt_data in service_data["options"]:
                            option = ServiceOption(
                                service_id=existing.id,
                                name=opt_data["name"],
                                option_type=OptionType(opt_data.get("option_type", "select")),
                                choices=opt_data.get("choices"),
                                min_value=opt_data.get("min_value"),
                                max_value=opt_data.get("max_value"),
                                price_per_unit=opt_data.get("price_per_unit"),
                                boolean_price=opt_data.get("boolean_price"),
                                is_required=opt_data.get("is_required", False),
                                sort_order=opt_data.get("sort_order", 0)
                            )
                            db.add(option)

                    results["updated"] += 1
                else:
                    results["skipped"] += 1
                    results["errors"].append({
                        "index": idx,
                        "name": service_data["name"],
                        "error": "Service already exists (use update_existing=true to update)"
                    })
            else:
                # Create new service
                service = Service(
                    name=service_data["name"],
                    category=category,
                    description=service_data.get("description", ""),
                    plain_description=service_data.get("plain_description"),
                    price_eu=service_data.get("price_eu", 0),
                    price_us=service_data.get("price_us", 0),
                    price_kr=service_data.get("price_kr", 0),
                    price_tw=service_data.get("price_tw", 0),
                    is_active=service_data.get("is_active", True),
                    sort_order=service_data.get("sort_order", 0),
                    estimated_minutes=service_data.get("estimated_minutes"),
                    default_boosters_required=service_data.get("default_boosters_required", 1),
                )
                db.add(service)
                await db.flush()

                # Add options
                if "options" in service_data:
                    for opt_data in service_data["options"]:
                        try:
                            option_type = OptionType(opt_data.get("option_type", "select"))
                        except ValueError:
                            option_type = OptionType.SELECT

                        option = ServiceOption(
                            service_id=service.id,
                            name=opt_data["name"],
                            option_type=option_type,
                            choices=opt_data.get("choices"),
                            min_value=opt_data.get("min_value"),
                            max_value=opt_data.get("max_value"),
                            price_per_unit=opt_data.get("price_per_unit"),
                            boolean_price=opt_data.get("boolean_price"),
                            is_required=opt_data.get("is_required", False),
                            sort_order=opt_data.get("sort_order", 0)
                        )
                        db.add(option)

                # Track the new service for duplicate detection
                existing_services[service_name_lower] = service
                results["created"] += 1

        except (ValueError, KeyError, TypeError) as e:
            logger.warning("Service import row %d failed: %s", idx, e)
            results["errors"].append({
                "index": idx,
                "name": service_data.get("name", "Unknown"),
                "error": "Invalid data format"
            })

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
            }
        ],
        "_documentation": {
            "categories": ["MYTHIC_PLUS", "RAID", "PVP", "LEVELING", "ACHIEVEMENT", "GIFT_CARD"],
            "option_types": ["select", "number", "boolean"],
            "prices": "All prices are in gold (integer values)",
            "select_options": "For 'select' type, provide a 'choices' array with value, label, and price_modifier",
            "number_options": "For 'number' type, provide min_value, max_value, and price_per_unit",
            "boolean_options": "For 'boolean' type, provide boolean_price (additional gold if true)"
        }
    }
    return template
