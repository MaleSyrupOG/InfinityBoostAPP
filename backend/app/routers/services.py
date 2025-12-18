from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from sqlalchemy.orm import selectinload
from uuid import UUID
import os
import uuid as uuid_lib
from pathlib import Path

from app.database import get_db

# Ensure uploads directory exists
UPLOAD_DIR = Path("/app/uploads/services")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
from app.models.service import Service, ServiceOption, ServiceCategory
from app.schemas.service import (
    ServiceCreate, ServiceUpdate, ServiceResponse,
    ServiceOptionCreate, ServiceOptionResponse
)
from app.services.auth import get_admin_user
from app.models.user import User

router = APIRouter(prefix="/services", tags=["Services"])


@router.get("", response_model=list[ServiceResponse])
async def list_services(
    category: ServiceCategory | None = None,
    active_only: bool = True,
    db: AsyncSession = Depends(get_db)
):
    """List all services, optionally filtered by category."""
    query = select(Service).options(selectinload(Service.options))

    if category:
        query = query.where(Service.category == category)
    if active_only:
        query = query.where(Service.is_active == True)

    query = query.order_by(Service.sort_order, Service.name)
    result = await db.execute(query)
    services = result.scalars().all()

    return [ServiceResponse.model_validate(s) for s in services]


@router.get("/{service_id}", response_model=ServiceResponse)
async def get_service(service_id: UUID, db: AsyncSession = Depends(get_db)):
    """Get a specific service by ID."""
    result = await db.execute(
        select(Service)
        .options(selectinload(Service.options))
        .where(Service.id == service_id)
    )
    service = result.scalar_one_or_none()

    if not service:
        raise HTTPException(status_code=404, detail="Service not found")

    return ServiceResponse.model_validate(service)


@router.post("", response_model=ServiceResponse)
async def create_service(
    data: ServiceCreate,
    admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db)
):
    """Create a new service (admin only)."""
    service = Service(
        name=data.name,
        category=data.category,
        description=data.description,
        price_eu=data.price_eu,
        price_us=data.price_us,
        price_kr=data.price_kr,
        price_tw=data.price_tw,
        is_active=data.is_active,
        image_url=data.image_url,
        sort_order=data.sort_order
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

    await db.commit()
    await db.refresh(service)

    # Reload with options
    result = await db.execute(
        select(Service)
        .options(selectinload(Service.options))
        .where(Service.id == service.id)
    )
    service = result.scalar_one()

    return ServiceResponse.model_validate(service)


@router.put("/{service_id}", response_model=ServiceResponse)
async def update_service(
    service_id: UUID,
    data: ServiceUpdate,
    admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db)
):
    """Update a service (admin only)."""
    result = await db.execute(
        select(Service)
        .options(selectinload(Service.options))
        .where(Service.id == service_id)
    )
    service = result.scalar_one_or_none()

    if not service:
        raise HTTPException(status_code=404, detail="Service not found")

    # Update fields
    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(service, field, value)

    await db.commit()
    await db.refresh(service)

    return ServiceResponse.model_validate(service)


@router.delete("/{service_id}")
async def delete_service(
    service_id: UUID,
    admin: User = Depends(get_admin_user),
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

    await db.delete(service)
    await db.commit()

    return {"message": "Service deleted successfully"}


@router.post("/{service_id}/options", response_model=ServiceOptionResponse)
async def add_service_option(
    service_id: UUID,
    data: ServiceOptionCreate,
    admin: User = Depends(get_admin_user),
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

    return ServiceOptionResponse.model_validate(option)


# Maximum file size: 5MB
MAX_FILE_SIZE = 5 * 1024 * 1024


@router.post("/{service_id}/image")
async def upload_service_image(
    service_id: UUID,
    file: UploadFile = File(...),
    admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db)
):
    """Upload an image for a service (admin only)."""
    result = await db.execute(select(Service).where(Service.id == service_id))
    service = result.scalar_one_or_none()

    if not service:
        raise HTTPException(status_code=404, detail="Service not found")

    # Validate file type
    allowed_types = ["image/jpeg", "image/png", "image/webp", "image/gif"]
    if file.content_type not in allowed_types:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid file type. Allowed: {', '.join(allowed_types)}"
        )

    # Read and validate file size
    content = await file.read()
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=400,
            detail=f"File too large. Maximum size: {MAX_FILE_SIZE // (1024 * 1024)}MB"
        )

    # Validate file extension matches content type
    allowed_extensions = {"image/jpeg": ["jpg", "jpeg"], "image/png": ["png"], "image/webp": ["webp"], "image/gif": ["gif"]}
    ext = file.filename.split(".")[-1].lower() if file.filename else ""
    if ext not in allowed_extensions.get(file.content_type, []):
        raise HTTPException(
            status_code=400,
            detail="File extension does not match content type"
        )

    # Generate unique filename with sanitized extension
    safe_ext = ext if ext in ["jpg", "jpeg", "png", "webp", "gif"] else "jpg"
    filename = f"{uuid_lib.uuid4()}.{safe_ext}"
    filepath = UPLOAD_DIR / filename

    # Save file
    with open(filepath, "wb") as f:
        f.write(content)

    # Update service with image URL
    service.image_url = f"/uploads/services/{filename}"
    await db.commit()

    return {"image_url": service.image_url}


@router.delete("/{service_id}/image")
async def delete_service_image(
    service_id: UUID,
    admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db)
):
    """Delete the image for a service (admin only)."""
    result = await db.execute(select(Service).where(Service.id == service_id))
    service = result.scalar_one_or_none()

    if not service:
        raise HTTPException(status_code=404, detail="Service not found")

    if service.image_url:
        # Try to delete the file
        filename = service.image_url.split("/")[-1]
        filepath = UPLOAD_DIR / filename
        if filepath.exists():
            filepath.unlink()

        service.image_url = None
        await db.commit()

    return {"message": "Image deleted"}
