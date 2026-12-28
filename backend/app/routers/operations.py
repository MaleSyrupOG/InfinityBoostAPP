"""Operations API endpoints for scheduling, disputes, capacity, and SLA."""
import logging
import uuid
import os
import aiofiles
from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel, Field, model_validator

logger = logging.getLogger(__name__)

from app.config import get_settings
from app.database import get_db
from app.middleware import rate_limit_strict, rate_limit_admin_mutations
from app.upload_validation import validate_evidence_upload
from app.models.user import User
from app.models.operations import (
    Dispute, ShiftStatus, DisputeStatus, DisputeCategory, DisputeResolution, SLABreachStatus
)
from app.services.auth import get_admin_user, get_current_user, has_role
from app.permissions import require_permission, MANAGE_ORDERS
from app.services.operations_service import WITH_TEAM, operations_service, takes_part, team_of
from app.services.private_files import signed
from app.validation import MAX_NUMBER, UtcDateTime

router = APIRouter(prefix="/operations", tags=["Operations"])


# ==================== SCHEMAS ====================

class ShiftCreate(BaseModel):
    start_time: UtcDateTime
    end_time: UtcDateTime
    specialties: list[str] = Field(default=[], max_length=20)
    max_orders: int = Field(3, ge=1, le=50)
    notes: Optional[str] = Field(None, max_length=1000)


class ShiftUpdate(BaseModel):
    start_time: Optional[UtcDateTime] = None
    end_time: Optional[UtcDateTime] = None
    status: Optional[ShiftStatus] = None
    specialties: Optional[list[str]] = Field(None, max_length=20)
    max_orders: Optional[int] = Field(None, ge=1, le=50)
    notes: Optional[str] = Field(None, max_length=1000)


class AutoAssignConfigUpdate(BaseModel):
    is_enabled: Optional[bool] = None
    weight_specialty: Optional[int] = Field(None, ge=0, le=100)
    weight_rating: Optional[int] = Field(None, ge=0, le=100)
    weight_workload: Optional[int] = Field(None, ge=0, le=100)
    weight_availability: Optional[int] = Field(None, ge=0, le=100)
    weight_response_time: Optional[int] = Field(None, ge=0, le=100)
    min_rating: Optional[float] = Field(None, ge=1.0, le=5.0)
    max_concurrent_orders: Optional[int] = Field(None, ge=1, le=MAX_NUMBER)
    fallback_to_roll: Optional[bool] = None


class DisputeCreate(BaseModel):
    order_id: uuid.UUID
    category: DisputeCategory
    subject: str = Field(..., min_length=3, max_length=200)
    description: str = Field(..., min_length=10, max_length=5000)
    priority: int = Field(1, ge=1, le=3)


class DisputeStatusUpdate(BaseModel):
    status: DisputeStatus
    assigned_to: Optional[uuid.UUID] = None


class DisputeResolve(BaseModel):
    resolution_type: DisputeResolution
    resolution_notes: str = Field(..., min_length=10, max_length=5000)
    refund_amount: Optional[int] = Field(None, ge=0, le=MAX_NUMBER)


class DisputeMessageCreate(BaseModel):
    message: str = Field(..., min_length=1, max_length=5000)
    is_internal: bool = False


class ServiceCapacityUpdate(BaseModel):
    max_daily_orders: Optional[int] = Field(None, ge=0, le=MAX_NUMBER)
    max_weekly_orders: Optional[int] = Field(None, ge=0, le=MAX_NUMBER)
    max_concurrent_orders: Optional[int] = Field(None, ge=0, le=MAX_NUMBER)


class BoosterCapacityUpdate(BaseModel):
    max_concurrent_orders: int = Field(5, ge=1, le=20)
    max_daily_orders: Optional[int] = Field(None, ge=0, le=MAX_NUMBER)


class SLAConfigCreate(BaseModel):
    service_id: Optional[uuid.UUID] = None
    category: Optional[str] = Field(None, max_length=50)
    max_assignment_time: int = Field(60, ge=5, le=MAX_NUMBER)
    max_start_time: int = Field(120, ge=5, le=MAX_NUMBER)
    max_completion_time: Optional[int] = Field(None, ge=30, le=MAX_NUMBER)
    warning_threshold: int = Field(75, ge=50, le=95)
    critical_threshold: int = Field(90, ge=50, le=99)
    auto_reassign_on_breach: bool = False
    notify_admin_on_warning: bool = True
    notify_admin_on_breach: bool = True

    @model_validator(mode="after")
    def warning_less_than_critical(self) -> "SLAConfigCreate":
        if self.warning_threshold >= self.critical_threshold:
            raise ValueError("Warning threshold must be less than critical threshold")
        return self


class SLAConfigUpdate(BaseModel):
    max_assignment_time: Optional[int] = Field(None, ge=5, le=MAX_NUMBER)
    max_start_time: Optional[int] = Field(None, ge=5, le=MAX_NUMBER)
    max_completion_time: Optional[int] = Field(None, ge=30, le=MAX_NUMBER)
    warning_threshold: Optional[int] = Field(None, ge=50, le=95)
    critical_threshold: Optional[int] = Field(None, ge=50, le=99)
    auto_reassign_on_breach: Optional[bool] = None
    notify_admin_on_warning: Optional[bool] = None
    notify_admin_on_breach: Optional[bool] = None

    @model_validator(mode="after")
    def warning_less_than_critical(self) -> "SLAConfigUpdate":
        if self.warning_threshold is not None and self.critical_threshold is not None:
            if self.warning_threshold >= self.critical_threshold:
                raise ValueError("Warning threshold must be less than critical threshold")
        return self


class SLABreachItem(BaseModel):
    type: str
    status: str
    expected_by: str
    percentage: Optional[float] = None
    minutes_over: Optional[int] = None


class SLAConfigSummary(BaseModel):
    max_assignment_time: Optional[int] = None
    max_start_time: Optional[int] = None
    max_completion_time: Optional[int] = None


class SLAActiveOrderItem(BaseModel):
    order_id: str
    order_number: str
    service_name: Optional[str] = None
    status: str
    booster_name: Optional[str] = None
    sla_status: str
    completion_source: Optional[str] = None
    breaches: list[SLABreachItem] = []
    config: Optional[SLAConfigSummary] = None


class SLAActiveResponse(BaseModel):
    total: int
    limit: int
    offset: int
    orders: list[SLAActiveOrderItem]
    auto_reassign_on_breach: bool = False
    notify_admin_on_warning: bool = True
    notify_admin_on_breach: bool = True


# ==================== SHIFT ENDPOINTS ====================

@router.get("/shifts")
async def list_shifts(
    booster_id: Optional[uuid.UUID] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    status: Optional[ShiftStatus] = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """List shifts with optional filters (admin only)."""
    shifts = await operations_service.get_shifts(
        db, booster_id=booster_id, start_date=start_date,
        end_date=end_date, status=status
    )
    return {
        "shifts": [
            {
                "id": str(s.id),
                "booster_id": str(s.booster_id),
                "booster_name": s.booster.discord_username if s.booster else None,
                "start_time": s.start_time.isoformat(),
                "end_time": s.end_time.isoformat(),
                "status": s.status.value,
                "specialties": s.specialties,
                "max_orders": s.max_orders,
                "orders_taken": s.orders_taken,
                "notes": s.notes
            }
            for s in shifts
        ]
    }


@router.get("/shifts/my")
async def get_my_shifts(
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Get current user's shifts (for boosters)."""
    shifts = await operations_service.get_shifts(
        db, booster_id=current_user.id, start_date=start_date, end_date=end_date
    )
    return {
        "shifts": [
            {
                "id": str(s.id),
                "start_time": s.start_time.isoformat(),
                "end_time": s.end_time.isoformat(),
                "status": s.status.value,
                "specialties": s.specialties,
                "max_orders": s.max_orders,
                "orders_taken": s.orders_taken,
                "notes": s.notes
            }
            for s in shifts
        ]
    }


@router.post("/shifts")
async def create_shift(
    data: ShiftCreate,
    booster_id: Optional[uuid.UUID] = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Create a new shift. Boosters create their own, admins can create for anyone."""
    if not (has_role(current_user, "booster") or has_role(current_user, "admin")):
        raise HTTPException(status_code=403, detail="Only boosters and admins can create shifts")
    target_booster = booster_id if has_role(current_user, "admin") and booster_id else current_user.id

    shift = await operations_service.create_shift(
        db,
        booster_id=target_booster,
        start_time=data.start_time,
        end_time=data.end_time,
        specialties=data.specialties,
        max_orders=data.max_orders,
        notes=data.notes
    )
    await db.commit()

    return {
        "id": str(shift.id),
        "booster_id": str(shift.booster_id),
        "start_time": shift.start_time.isoformat(),
        "end_time": shift.end_time.isoformat(),
        "status": shift.status.value
    }


@router.patch("/shifts/{shift_id}")
async def update_shift(
    shift_id: uuid.UUID,
    data: ShiftUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Update a shift."""
    from sqlalchemy import select as sa_select
    from app.models.operations import BoosterShift
    # Fetch shift first to check ownership
    result = await db.execute(sa_select(BoosterShift).where(BoosterShift.id == shift_id))
    shift = result.scalar_one_or_none()
    if not shift:
        raise HTTPException(status_code=404, detail="Shift not found")
    if not has_role(current_user, "admin") and shift.booster_id != current_user.id:
        raise HTTPException(status_code=403, detail="Access denied")
    shift = await operations_service.update_shift(
        db, shift_id, **data.model_dump(exclude_none=True)
    )
    await db.commit()

    return {"message": "Shift updated", "id": str(shift.id)}


@router.delete("/shifts/{shift_id}")
async def delete_shift(
    shift_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Delete a shift."""
    from sqlalchemy import select as sa_select
    from app.models.operations import BoosterShift
    result = await db.execute(sa_select(BoosterShift).where(BoosterShift.id == shift_id))
    shift = result.scalar_one_or_none()
    if not shift:
        raise HTTPException(status_code=404, detail="Shift not found")
    if not has_role(current_user, "admin") and shift.booster_id != current_user.id:
        raise HTTPException(status_code=403, detail="Access denied")
    success = await operations_service.delete_shift(db, shift_id)
    if not success:
        raise HTTPException(status_code=404, detail="Shift not found")
    await db.commit()

    return {"message": "Shift deleted"}


@router.get("/shifts/available")
async def get_available_boosters(
    start_time: datetime,
    specialty: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Get boosters available at a specific time."""
    boosters = await operations_service.get_available_boosters_for_shift(
        db, start_time, specialty
    )
    return {"available_boosters": boosters}


# ==================== AUTO-ASSIGN ENDPOINTS ====================

@router.get("/auto-assign/config")
async def get_auto_assign_config(
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Get auto-assign configuration."""
    config = await operations_service.get_auto_assign_config(db)
    await db.commit()
    return {
        "is_enabled": config.is_enabled,
        "weights": {
            "specialty": config.weight_specialty,
            "rating": config.weight_rating,
            "workload": config.weight_workload,
            "availability": config.weight_availability,
            "response_time": config.weight_response_time
        },
        "min_rating": config.min_rating,
        "max_concurrent_orders": config.max_concurrent_orders,
        "fallback_to_roll": config.fallback_to_roll,
        "updated_at": config.updated_at.isoformat() if config.updated_at else None
    }


@router.patch("/auto-assign/config")
async def update_auto_assign_config(
    data: AutoAssignConfigUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Update auto-assign configuration."""
    # Validate weights sum to 100 if all provided
    weights = [
        data.weight_specialty, data.weight_rating, data.weight_workload,
        data.weight_availability, data.weight_response_time
    ]
    if all(w is not None for w in weights):
        if sum(weights) != 100:
            raise HTTPException(status_code=400, detail="Weights must sum to 100")

    config = await operations_service.update_auto_assign_config(
        db, current_user.id, **data.model_dump(exclude_none=True)
    )
    await db.commit()

    return {"message": "Configuration updated", "is_enabled": config.is_enabled}


@router.get("/booster-recommendations/{order_id}")
async def get_booster_recommendations(
    order_id: uuid.UUID,
    limit: int = Query(10, ge=1, le=20),
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Get ranked booster recommendations for an order (admin only)."""
    from app.models.order import Order
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    result = await db.execute(
        select(Order).options(selectinload(Order.service)).where(Order.id == order_id)
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    recommendations = await operations_service.get_booster_recommendations(db, order, limit)

    return {
        "order_id": str(order_id),
        "order_number": order.order_number,
        "service_name": order.sold_as(order.service),
        "service_category": order.service.category.value if order.service and order.service.category else None,
        "recommendations": recommendations,
        "total_available": len([r for r in recommendations if r["is_eligible"]])
    }


# ==================== DISPUTE ENDPOINTS ====================

def _team(order) -> list[dict] | None:
    """For the admins: who did the order of a dispute, and who left it before the end. None: one booster does it."""
    team = team_of(order) if order else []
    return [
        {
            "booster_id": str(place.booster_id), "name": place.booster.discord_username, "plays": place.plays,
            "state": state,
        }
        for state, place in team
    ] or None


async def _refuse_unless_takes_part(db: AsyncSession, dispute: Dispute, user: User) -> None:
    if has_role(user, "admin"):
        return
    if not await db.scalar(select(Dispute.id).where(Dispute.id == dispute.id, takes_part(user.id))):
        raise HTTPException(status_code=403, detail="Access denied")


@router.get("/disputes")
async def list_disputes(
    status: Optional[DisputeStatus] = None,
    category: Optional[DisputeCategory] = None,
    assigned_to: Optional[uuid.UUID] = None,
    limit: int = Query(50, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """List disputes (admin only)."""
    disputes = await operations_service.get_disputes(
        db, status=status, category=category, assigned_to=assigned_to, limit=limit
    )
    return {
        "disputes": [
            {
                "id": str(d.id),
                "order_id": str(d.order_id),
                "order_number": d.order.order_number if d.order else None,
                "customer_id": str(d.customer_id),
                "customer_name": d.customer.discord_username if d.customer else None,
                "booster_id": str(d.booster_id) if d.booster_id else None,
                "booster_name": d.booster.discord_username if d.booster else None,
                "team": _team(d.order),
                "category": d.category.value,
                "subject": d.subject,
                "status": d.status.value,
                "priority": d.priority,
                "assigned_to": str(d.assigned_to) if d.assigned_to else None,
                "assigned_name": d.assigned_admin.discord_username if d.assigned_admin else None,
                "resolution_type": d.resolution_type.value if d.resolution_type else None,
                "created_at": d.created_at.isoformat(),
                "resolved_at": d.resolved_at.isoformat() if d.resolved_at else None,
                "evidence_count": len(d.evidence),
                "message_count": len(d.messages)
            }
            for d in disputes
        ]
    }


@router.get("/disputes/my")
async def get_my_disputes(
    status: Optional[DisputeStatus] = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Get current user's disputes (as customer, as booster or as a member of the team)."""
    from sqlalchemy.orm import selectinload

    query = select(Dispute).options(
        selectinload(Dispute.order),
    )
    query = query.where(takes_part(current_user.id))
    if status:
        query = query.where(Dispute.status == status)
    query = query.order_by(Dispute.created_at.desc()).limit(20)
    result = await db.execute(query)
    disputes = result.scalars().all()

    return {
        "disputes": [
            {
                "id": str(d.id),
                "order_id": str(d.order_id),
                "order_number": d.order.order_number if d.order else None,
                "category": d.category.value,
                "subject": d.subject,
                "description": d.description,
                "status": d.status.value,
                "priority": d.priority,
                "resolution_type": d.resolution_type.value if d.resolution_type else None,
                "resolution_notes": d.resolution_notes if d.status == DisputeStatus.RESOLVED else None,
                "refund_amount": d.refund_amount,
                "discord_channel_id": d.discord_channel_id,
                "created_at": d.created_at.isoformat(),
                "updated_at": d.updated_at.isoformat() if d.updated_at else d.created_at.isoformat(),
                "resolved_at": d.resolved_at.isoformat() if d.resolved_at else None
            }
            for d in disputes
        ]
    }


@router.get("/disputes/stats")
async def get_dispute_stats(
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Get dispute statistics."""
    return await operations_service.get_dispute_stats(db)


@router.get("/disputes/{dispute_id}")
async def get_dispute(
    dispute_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Get dispute details."""
    dispute = await operations_service.get_dispute(db, dispute_id)
    if not dispute:
        raise HTTPException(status_code=404, detail="Dispute not found")

    await _refuse_unless_takes_part(db, dispute, current_user)
    is_admin = has_role(current_user, "admin")

    return {
        "id": str(dispute.id),
        "order_id": str(dispute.order_id),
        "order_number": dispute.order.order_number if dispute.order else None,
        "customer": {
            "id": str(dispute.customer_id),
            "name": dispute.customer.discord_username if dispute.customer else None,
            "avatar": dispute.customer.discord_avatar if dispute.customer else None
        },
        "booster": {
            "id": str(dispute.booster_id),
            "name": dispute.booster.discord_username if dispute.booster else None
        } if dispute.booster else None,
        "team": _team(dispute.order) if is_admin else None,
        "category": dispute.category.value,
        "subject": dispute.subject,
        "description": dispute.description,
        "status": dispute.status.value,
        "priority": dispute.priority,
        "assigned_to": {
            "id": str(dispute.assigned_to),
            "name": dispute.assigned_admin.discord_username if dispute.assigned_admin else None
        } if dispute.assigned_to else None,
        "resolution": {
            "type": dispute.resolution_type.value if dispute.resolution_type else None,
            "notes": dispute.resolution_notes,
            "refund_amount": dispute.refund_amount,
            "resolved_at": dispute.resolved_at.isoformat() if dispute.resolved_at else None
        } if dispute.resolution_type else None,
        "evidence": [
            {
                "id": str(e.id),
                "file_url": signed(e.file_url),  # it ends: the page reads it again to get another
                "file_type": e.file_type,
                "description": e.description,
                "uploaded_by": str(e.uploaded_by),
                "uploaded_at": e.uploaded_at.isoformat()
            }
            for e in dispute.evidence
        ],
        "messages": [
            {
                "id": str(m.id),
                "message": m.message,
                "is_internal": m.is_internal,
                "author_id": str(m.author_id),
                "author_name": m.author.discord_username if m.author else None,
                "created_at": m.created_at.isoformat()
            }
            for m in dispute.messages
            if is_admin or not m.is_internal  # Hide internal notes from non-admins
        ],
        "context": _filter_context(dispute.context_snapshot, is_admin),
        "created_at": dispute.created_at.isoformat()
    }


def _filter_context(context: dict | None, is_admin: bool) -> dict | None:
    """Filter context snapshot for non-admin users.

    Admins see full context. Customers/boosters see when the booster was
    changed, not who they were nor what the admin wrote about it.
    """
    if not context:
        return None

    if is_admin:
        return context

    filtered = dict(context)

    # Redact booster IDs and names from reassignment history, and the reasons, which an admin writes for the admins
    if filtered.get("reassignment_history"):
        filtered["reassignment_history"] = [
            {"created_at": r.get("created_at")} for r in filtered["reassignment_history"]
        ]

    # Redact booster details from multi-booster status
    if filtered.get("multi_booster_status"):
        filtered["multi_booster_status"] = [
            {
                "status": mb.get("status"),
                "payment_status": mb.get("payment_status"),
            }
            for mb in filtered["multi_booster_status"]
        ]

    # Redact booster info
    if filtered.get("current_booster"):
        filtered["current_booster"] = {"booster_name": "Assigned Booster"}

    # Redact actor names from timeline (keep actor_type), and the reasons, which name who left a team
    if filtered.get("timeline"):
        filtered["timeline"] = [
            {
                "type": t.get("type"),
                "from_value": t.get("from_value"),
                "to_value": t.get("to_value"),
                "actor_type": t.get("actor_type"),
                "created_at": t.get("created_at"),
            }
            for t in filtered["timeline"]
        ]

    return filtered


@router.post("/disputes")
async def create_dispute(
    data: DisputeCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rl=Depends(rate_limit_strict),
):
    """Create a new dispute."""
    # Verify order exists and belongs to user
    from app.models.order import Order
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload
    import httpx

    result = await db.execute(
        select(Order).options(selectinload(Order.service), selectinload(Order.booster), WITH_TEAM)
        .where(Order.id == data.order_id)
    )
    order = result.scalar_one_or_none()

    if not order or (order.customer_id != current_user.id and not has_role(current_user, "admin")):
        raise HTTPException(status_code=404, detail="Order not found")

    # Only allow disputes on confirmed, in-progress, or completed orders
    from app.models.order import OrderStatus
    allowed_statuses = {OrderStatus.CONFIRMED, OrderStatus.ROLLING,
                        OrderStatus.IN_PROGRESS, OrderStatus.COMPLETED}
    if order.status not in allowed_statuses:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot create dispute for an order with status '{order.status.value}'"
        )

    try:
        dispute = await operations_service.create_dispute(
            db,
            order_id=data.order_id,
            customer_id=current_user.id,
            category=data.category,
            subject=data.subject,
            description=data.description,
            booster_id=order.booster_id,
            priority=data.priority
        )
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))

    # Trigger Discord webhook to create dispute ticket
    try:
        _s = get_settings()
        BOT_WEBHOOK_URL = _s.bot_webhook_url
        BOT_API_KEY = _s.bot_api_key

        # Who reads the channel besides the customer: the booster, or the whole team with its leader first
        boosters = [place.booster for state, place in team_of(order) if state != "former"]
        if not boosters and order.booster:
            boosters = [order.booster]

        # Get service name
        service_name = order.sold_as(order.service) or "Custom Order"

        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/dispute-created",
                json={
                    "dispute_id": str(dispute.id),
                    "customer_discord_id": current_user.discord_id,
                    "customer_name": current_user.discord_username,
                    "booster_discord_ids": [booster.discord_id for booster in boosters],
                    "order_number": order.order_number,
                    "service_name": service_name,
                    "category": data.category,
                    "subject": data.subject,
                    "description": data.description,
                    "priority": data.priority or 1
                },
                headers={"X-Bot-Key": BOT_API_KEY},
                timeout=10.0
            )

            if response.status_code == 200:
                response_data = response.json()
                channel_id = response_data.get("channel_id")
                if channel_id:
                    # Update dispute with discord channel ID
                    dispute.discord_channel_id = channel_id
    except httpx.HTTPError as e:
        logger.warning("Failed to create Discord dispute ticket: %s", e)
        # Don't fail the request if Discord webhook fails

    # Always commit — dispute must persist regardless of webhook outcome
    await db.commit()
    await db.refresh(dispute)

    return {
        "message": "Dispute created",
        "id": str(dispute.id),
        "status": dispute.status.value,
        "discord_channel_id": dispute.discord_channel_id
    }


@router.patch("/disputes/{dispute_id}/status")
async def update_dispute_status(
    dispute_id: uuid.UUID,
    data: DisputeStatusUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Update dispute status (admin only)."""
    dispute = await operations_service.update_dispute_status(
        db, dispute_id, data.status, data.assigned_to
    )
    if not dispute:
        raise HTTPException(status_code=404, detail="Dispute not found")

    await db.commit()
    return {"message": "Status updated", "status": dispute.status.value}


@router.post("/disputes/{dispute_id}/resolve")
async def resolve_dispute(
    dispute_id: uuid.UUID,
    data: DisputeResolve,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Resolve a dispute (admin only)."""
    from app.models.order import Order
    from sqlalchemy import select
    import httpx

    try:
        dispute = await operations_service.resolve_dispute(
            db, dispute_id,
            resolution_type=data.resolution_type,
            resolution_notes=data.resolution_notes,
            refund_amount=data.refund_amount
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not dispute:
        raise HTTPException(status_code=404, detail="Dispute not found")

    # Audit log: dispute resolution
    # Use cached order_number to avoid MissingGreenlet after flush
    cached_order_number = getattr(dispute, "_cached_order_number", None) or str(dispute.order_id)

    from app.services.audit_service import log_audit_event
    from app.models.audit import AuditAction
    await log_audit_event(
        db,
        action=AuditAction.DISPUTE_RESOLVED,
        resource_type="dispute",
        resource_id=str(dispute.id),
        resource_name=f"Dispute for order {cached_order_number}",
        user_id=current_user.id,
        user_name=current_user.discord_username,
        details={
            "resolution_type": data.resolution_type.value,
            "resolution_notes": data.resolution_notes,
            "refund_amount": dispute.refund_amount,
            "admin_id": str(current_user.id),
        },
    )

    # Reverse affiliate commission on full refund
    if data.resolution_type.value == "full_refund":
        from app.services.marketing_service import marketing_service
        await marketing_service.reverse_affiliate_commission(db, dispute.order_id)

    # Audit log: refund if applicable
    if dispute.refund_amount is not None and dispute.refund_amount > 0:
        await log_audit_event(
            db,
            action=AuditAction.REFUND_ISSUED,
            resource_type="order",
            resource_id=str(dispute.order_id),
            resource_name=cached_order_number,
            user_id=current_user.id,
            user_name=current_user.discord_username,
            details={
                "dispute_id": str(dispute.id),
                "refund_amount": dispute.refund_amount,
                "resolution_type": data.resolution_type.value,
            },
        )

    # Get order and user information for webhook
    try:
        # Get customer discord ID
        customer_result = await db.execute(
            select(User).where(User.id == dispute.customer_id)
        )
        customer = customer_result.scalar_one_or_none()
        customer_discord_id = customer.discord_id if customer else None

        # Get booster discord ID
        booster_discord_id = None
        if dispute.booster_id:
            booster_result = await db.execute(
                select(User).where(User.id == dispute.booster_id)
            )
            booster = booster_result.scalar_one_or_none()
            if booster:
                booster_discord_id = booster.discord_id

        # Get order number
        order_result = await db.execute(
            select(Order).where(Order.id == dispute.order_id)
        )
        order = order_result.scalar_one_or_none()
        order_number = order.order_number if order else "Unknown"

        # Send webhook to bot
        _s = get_settings()
        BOT_WEBHOOK_URL = _s.bot_webhook_url
        BOT_API_KEY = _s.bot_api_key

        async with httpx.AsyncClient() as client:
            await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/dispute-resolved",
                json={
                    "discord_channel_id": dispute.discord_channel_id,
                    "customer_discord_id": customer_discord_id,
                    "booster_discord_id": booster_discord_id,
                    "order_number": order_number,
                    "resolution_type": data.resolution_type.value,
                    "resolution_notes": data.resolution_notes,
                    "refund_amount": data.refund_amount
                },
                headers={"X-Bot-Key": BOT_API_KEY},
                timeout=10.0
            )
    except httpx.HTTPError as e:
        logger.warning("Error sending dispute resolution webhook: %s", e)

    # --- In-app notifications for customer and booster ---
    from app.services.notification_service import create_notification
    from app.models.notification import NotificationType

    # Customer notification
    refund_text = f" Refund: {dispute.refund_amount:,}g." if dispute.refund_amount is not None and dispute.refund_amount > 0 else ""
    await create_notification(
        db,
        user_id=dispute.customer_id,
        notification_type=NotificationType.DISPUTE_RESOLVED,
        title=f"Dispute Resolved: {data.resolution_type.value.replace('_', ' ').title()}",
        message=f"Your dispute for order #{cached_order_number} has been resolved.{refund_text}",
        order_id=dispute.order_id,
    )

    # Booster notification (if booster is assigned)
    if dispute.booster_id:
        is_penalty = data.resolution_type in (DisputeResolution.BOOSTER_WARNING, DisputeResolution.BOOSTER_SUSPENDED)
        booster_title = "Warning Issued" if is_penalty else "Dispute Resolved"
        await create_notification(
            db,
            user_id=dispute.booster_id,
            notification_type=NotificationType.BOOSTER_WARNING_ISSUED if is_penalty else NotificationType.DISPUTE_RESOLVED,
            title=booster_title,
            message=f"Dispute for order #{cached_order_number} resolved: {data.resolution_type.value.replace('_', ' ')}.",
            order_id=dispute.order_id,
        )

    # --- Booster warning tracking ---
    if data.resolution_type in (DisputeResolution.BOOSTER_WARNING, DisputeResolution.BOOSTER_SUSPENDED) and dispute.booster_id:
        # Atomic SQL increment to prevent lost updates under concurrency
        from sqlalchemy import update as sa_update
        await db.execute(
            sa_update(User)
            .where(User.id == dispute.booster_id)
            .values(warning_count=User.warning_count + 1)
        )
        await db.flush()

        # Re-read the updated count
        booster_q = await db.execute(select(User).where(User.id == dispute.booster_id))
        booster_user = booster_q.scalar_one_or_none()

        # Threshold alert: notify admins exactly when threshold is reached (not every time after)
        WARNING_THRESHOLD = 3
        if booster_user and booster_user.warning_count == WARNING_THRESHOLD:
            from app.models.user import UserRole
            admin_q = await db.execute(select(User).where(User.roles.contains(["admin"])))
            for admin in admin_q.scalars().all():
                await create_notification(
                    db,
                    user_id=admin.id,
                    notification_type=NotificationType.BOOSTER_WARNING_ISSUED,
                    title=f"Booster Warning Threshold: {booster_user.discord_username}",
                    message=f"Booster {booster_user.discord_username} has {booster_user.warning_count} warnings. Review for potential deactivation.",
                )

    # Always commit — resolution + audit + notifications must persist
    await db.commit()

    return {
        "message": "Dispute resolved",
        "resolution_type": dispute.resolution_type.value,
        "refund_amount": dispute.refund_amount
    }


@router.post("/disputes/{dispute_id}/messages")
async def add_dispute_message(
    dispute_id: uuid.UUID,
    data: DisputeMessageCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Add a message to a dispute."""
    # Verify participant access
    dispute = await operations_service.get_dispute(db, dispute_id)
    if not dispute:
        raise HTTPException(status_code=404, detail="Dispute not found")
    await _refuse_unless_takes_part(db, dispute, current_user)
    # Internal notes only for admins
    if data.is_internal and not has_role(current_user, "admin"):
        raise HTTPException(status_code=403, detail="Only admins can add internal notes")

    message = await operations_service.add_dispute_message(
        db, dispute_id, current_user.id, data.message, data.is_internal
    )
    await db.commit()

    return {
        "message": "Message added",
        "id": str(message.id)
    }


@router.post("/disputes/{dispute_id}/evidence")
async def add_dispute_evidence(
    dispute_id: uuid.UUID,
    file: UploadFile = File(...),
    description: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Upload evidence for a dispute."""
    # Verify participant access
    dispute = await operations_service.get_dispute(db, dispute_id)
    if not dispute:
        raise HTTPException(status_code=404, detail="Dispute not found")
    await _refuse_unless_takes_part(db, dispute, current_user)
    # Block evidence uploads on resolved/closed disputes
    if dispute.status in (DisputeStatus.RESOLVED, DisputeStatus.CLOSED):
        raise HTTPException(status_code=400, detail="Cannot add evidence to a resolved or closed dispute")
    # Read file content in chunks with a 10 MB hard limit (evidence files)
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
                detail=f"File exceeds maximum allowed size of {max_size // (1024 * 1024)} MB",
            )
        chunks.append(chunk)
    content = b"".join(chunks)

    # Validate via magic bytes
    try:
        ext, file_type = validate_evidence_upload(content)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    # Save file atomically: write to temp, then rename to prevent TOCTOU
    upload_dir = "/app/uploads/disputes"
    os.makedirs(upload_dir, exist_ok=True)
    filename = f"{uuid.uuid4()}.{ext}"
    filepath = os.path.join(upload_dir, filename)
    tmp_path = filepath + ".tmp"

    async with aiofiles.open(tmp_path, "wb") as f:
        await f.write(content)
    os.rename(tmp_path, filepath)

    file_url = f"/uploads/disputes/{filename}"

    evidence = await operations_service.add_dispute_evidence(
        db, dispute_id, current_user.id, file_url, file_type, description
    )
    await db.commit()

    return {
        "message": "Evidence uploaded",
        "id": str(evidence.id),
        "file_url": signed(file_url)
    }


# ==================== CAPACITY ENDPOINTS ====================

@router.get("/capacity/service/{service_id}")
async def get_service_capacity(
    service_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Get service capacity settings."""
    capacity = await operations_service.get_service_capacity(db, service_id)
    if not capacity:
        return {"has_limits": False}

    return {
        "has_limits": True,
        "max_daily_orders": capacity.max_daily_orders,
        "max_weekly_orders": capacity.max_weekly_orders,
        "max_concurrent_orders": capacity.max_concurrent_orders,
        "current_daily": capacity.current_daily,
        "current_weekly": capacity.current_weekly,
        "current_concurrent": capacity.current_concurrent
    }


@router.put("/capacity/service/{service_id}")
async def set_service_capacity(
    service_id: uuid.UUID,
    data: ServiceCapacityUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Set service capacity limits."""
    capacity = await operations_service.set_service_capacity(
        db, service_id,
        max_daily=data.max_daily_orders,
        max_weekly=data.max_weekly_orders,
        max_concurrent=data.max_concurrent_orders
    )

    return {"message": "Capacity updated", "id": str(capacity.id)}


@router.get("/capacity/service/{service_id}/check")
async def check_service_capacity(
    service_id: uuid.UUID,
    db: AsyncSession = Depends(get_db)
):
    """Check if a service has capacity available (public).

    Returns only availability boolean and reason — internal metrics are stripped
    to prevent leaking capacity details to unauthenticated callers.
    """
    result = await operations_service.check_service_capacity(db, service_id)
    return {"available": result["available"], "reason": result.get("reason")}


@router.get("/capacity/booster/{booster_id}")
async def get_booster_capacity(
    booster_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Get booster capacity settings."""
    return await operations_service.check_booster_capacity(db, booster_id)


@router.put("/capacity/booster/{booster_id}")
async def set_booster_capacity(
    booster_id: uuid.UUID,
    data: BoosterCapacityUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Set booster capacity limits."""
    from app.models.operations import BoosterCapacity
    from sqlalchemy import select

    result = await db.execute(
        select(BoosterCapacity).where(BoosterCapacity.booster_id == booster_id)
    )
    capacity = result.scalar_one_or_none()

    if not capacity:
        capacity = BoosterCapacity(
            booster_id=booster_id,
            max_concurrent_orders=data.max_concurrent_orders,
            max_daily_orders=data.max_daily_orders
        )
        db.add(capacity)
    else:
        capacity.max_concurrent_orders = data.max_concurrent_orders
        if data.max_daily_orders is not None:
            capacity.max_daily_orders = data.max_daily_orders

    await db.commit()

    return {"message": "Capacity updated"}


# ==================== SLA ENDPOINTS ====================

@router.get("/sla/config")
async def list_sla_configs(
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """List all SLA configurations."""
    from app.models.operations import SLAConfig
    from sqlalchemy import select

    result = await db.execute(select(SLAConfig).where(SLAConfig.is_active == True))
    configs = result.scalars().all()

    return {
        "configs": [
            {
                "id": str(c.id),
                "service_id": str(c.service_id) if c.service_id else None,
                "category": c.category,
                "is_global": c.service_id is None and c.category is None,
                "max_assignment_time": c.max_assignment_time,
                "max_start_time": c.max_start_time,
                "max_completion_time": c.max_completion_time,
                "warning_threshold": c.warning_threshold,
                "critical_threshold": c.critical_threshold,
                "auto_reassign_on_breach": c.auto_reassign_on_breach,
                "notify_admin_on_warning": c.notify_admin_on_warning,
                "notify_admin_on_breach": c.notify_admin_on_breach
            }
            for c in configs
        ]
    }


@router.post("/sla/config")
async def create_sla_config(
    data: SLAConfigCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS),
    _rl=Depends(rate_limit_admin_mutations),
):
    """Create or update SLA configuration."""
    config = await operations_service.create_or_update_sla_config(
        db,
        service_id=data.service_id,
        category=data.category,
        max_assignment_time=data.max_assignment_time,
        max_start_time=data.max_start_time,
        max_completion_time=data.max_completion_time,
        warning_threshold=data.warning_threshold,
        critical_threshold=data.critical_threshold,
        auto_reassign_on_breach=data.auto_reassign_on_breach,
        notify_admin_on_warning=data.notify_admin_on_warning,
        notify_admin_on_breach=data.notify_admin_on_breach
    )
    await db.commit()

    return {"message": "SLA config saved", "id": str(config.id)}


@router.put("/sla/config/{config_id}")
async def update_sla_config(
    config_id: uuid.UUID,
    data: SLAConfigUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS),
    _rl=Depends(rate_limit_admin_mutations),
):
    """Update an existing SLA configuration."""
    from app.models.operations import SLAConfig
    from sqlalchemy import select

    result = await db.execute(select(SLAConfig).where(SLAConfig.id == config_id))
    config = result.scalar_one_or_none()

    if not config:
        raise HTTPException(status_code=404, detail="SLA config not found")

    # Cross-validate thresholds against existing values when only one is provided
    new_warning = data.warning_threshold if data.warning_threshold is not None else config.warning_threshold
    new_critical = data.critical_threshold if data.critical_threshold is not None else config.critical_threshold
    if new_warning >= new_critical:
        raise HTTPException(status_code=422, detail="Warning threshold must be less than critical threshold")

    # Update only provided fields
    if data.max_assignment_time is not None:
        config.max_assignment_time = data.max_assignment_time
    if data.max_start_time is not None:
        config.max_start_time = data.max_start_time
    if data.max_completion_time is not None:
        config.max_completion_time = data.max_completion_time
    if data.warning_threshold is not None:
        config.warning_threshold = data.warning_threshold
    if data.critical_threshold is not None:
        config.critical_threshold = data.critical_threshold
    if data.auto_reassign_on_breach is not None:
        config.auto_reassign_on_breach = data.auto_reassign_on_breach
    if data.notify_admin_on_warning is not None:
        config.notify_admin_on_warning = data.notify_admin_on_warning
    if data.notify_admin_on_breach is not None:
        config.notify_admin_on_breach = data.notify_admin_on_breach

    await db.commit()
    return {"message": "SLA config updated", "id": str(config.id)}


@router.delete("/sla/config/{config_id}")
async def delete_sla_config(
    config_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS),
    _rl=Depends(rate_limit_admin_mutations),
):
    """Delete an SLA configuration (soft delete by setting is_active=False)."""
    from app.models.operations import SLAConfig
    from sqlalchemy import select

    result = await db.execute(select(SLAConfig).where(SLAConfig.id == config_id))
    config = result.scalar_one_or_none()

    if not config:
        raise HTTPException(status_code=404, detail="SLA config not found")

    config.is_active = False
    await db.commit()
    return {"message": "SLA config deleted"}


@router.get("/sla/check/{order_id}")
async def check_order_sla(
    order_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Check SLA status for an order."""
    from app.models.order import Order
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    result = await db.execute(
        select(Order).options(selectinload(Order.service)).where(Order.id == order_id)
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    return await operations_service.check_order_sla(db, order)


@router.get("/sla/breaches")
async def list_sla_breaches(
    status: Optional[SLABreachStatus] = None,
    limit: int = Query(50, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """List SLA breaches."""
    breaches = await operations_service.get_sla_breaches(db, status=status, limit=limit)

    return {
        "breaches": [
            {
                "id": str(b.id),
                "order_id": str(b.order_id),
                "order_number": b.order.order_number if b.order else None,
                "breach_type": b.breach_type,
                "status": b.status.value,
                "expected_by": b.expected_by.isoformat(),
                "actual_time": b.actual_time.isoformat() if b.actual_time else None,
                "time_over_minutes": b.time_over_minutes,
                "admin_notified": b.admin_notified,
                "created_at": b.created_at.isoformat()
            }
            for b in breaches
        ]
    }


@router.get("/sla/stats")
async def get_sla_stats(
    days: int = Query(30, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Get SLA statistics."""
    return await operations_service.get_sla_stats(db, days)


@router.get("/sla/active", response_model=SLAActiveResponse)
async def get_active_sla_status(
    status_filter: Optional[str] = Query(None, description="Comma-separated SLA statuses: warning,critical,breached"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Batch SLA status for all active orders (admin dashboard).

    Returns SLA check results for every CONFIRMED, ROLLING, or IN_PROGRESS order.
    Optionally filters to only orders whose worst SLA status matches *status_filter*.
    """
    # Parse optional status filter
    allowed_statuses = None
    if status_filter:
        allowed_statuses = {s.strip().lower() for s in status_filter.split(",")}

    items = []
    for order, paid_at in await operations_service.get_sla_orders(db):
        try:
            sla = await operations_service.check_order_sla(db, order, paid_at)
        except Exception:
            logger.exception("SLA check failed for order %s", order.id)
            continue

        overall = sla.get("status", "ok")

        if allowed_statuses and overall not in allowed_statuses:
            continue

        items.append({
            "order_id": str(order.id),
            "order_number": order.order_number,
            "service_name": order.sold_as(order.service),
            "status": order.status.value,
            "booster_name": order.booster.discord_username if order.booster else None,
            "sla_status": overall,
            "completion_source": sla.get("completion_source"),
            "breaches": sla.get("breaches", []),
            "config": sla.get("config"),
        })

    total = len(items)
    paginated = items[offset:offset + limit]

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "orders": paginated,
    }
