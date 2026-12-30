"""Operations API endpoints for scheduling, disputes, capacity, and SLA."""
import logging
import uuid
import os
import aiofiles
from datetime import datetime
from typing import Optional
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, UploadFile, File
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel, Field, model_validator

logger = logging.getLogger(__name__)

from app.database import get_db
from app.middleware import rate_limit_strict, rate_limit_admin_mutations
from app.upload_validation import validate_evidence_upload
from app.models.order import Order, OrderStatus
from app.models.user import Specialty, User
from app.models.operations import (
    Dispute, ShiftStatus, DisputeStatus, DisputeCategory, DisputeResolution, SLABreachStatus
)
from app.routers.orders._helpers import announce_balance, may_open
from app.services.auth import get_current_user, has_role
from app.permissions import (
    MANAGE_ORDERS, MANAGE_USERS, has_permission, leaves_its_gold, refuse_gold_of_ones_own, refuse_unless_can, require_permission,
)
from app.services.admin_notices import Discord, tell_admins
from app.services.booster_ranking import ABOUT_UNKNOWN, FACTORS, MAX_ORDERS, MIN_RATING, asked_by, rank_boosters
from app.services.bot_webhook import has_bot, tell_bot
from app.services.operations_service import WITH_TEAM, operations_service, takes_part, team_of
from app.services.booster_stats import led_by
from app.services.dispute_refunds import give_balance, given_before, left_of
from app.services.order_notices import announce_no_dispute_ticket
from app.services.raid_notices import refresh_pages, tell_gold_to_give_back, what_comes_back
from app.services.raid_seats import BY_A_DISPUTE, decide_return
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
    """Create a new shift. Each one creates their own, and the admins of the orders can create one for anybody."""
    if not (has_role(current_user, "booster") or has_role(current_user, "admin")):
        raise HTTPException(status_code=403, detail="Only boosters and admins can create shifts")
    target_booster = booster_id or current_user.id
    if target_booster != current_user.id:
        refuse_unless_can(current_user, MANAGE_ORDERS)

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
    if shift.booster_id != current_user.id:
        refuse_unless_can(current_user, MANAGE_ORDERS, "Access denied")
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
    if shift.booster_id != current_user.id:
        refuse_unless_can(current_user, MANAGE_ORDERS, "Access denied")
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


# ==================== WHICH BOOSTER TO ASSIGN ====================

@router.get("/booster-recommendations")
async def explain_booster_recommendations(
    category: Specialty = "mythic_plus",
    limit: int = Query(10, ge=1, le=20),
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """How the boosters are ranked, and who would be first for an order of this kind (admin only)."""
    return {
        "factors": [{"key": key, "name": one.name, "points": one.points, "about": one.about} for key, one in FACTORS.items()],
        "about_unknown": ABOUT_UNKNOWN,
        "min_rating": MIN_RATING,
        "max_orders": MAX_ORDERS,
        "recommendations": (await rank_boosters(db, {category}))[:limit],
    }


@router.get("/booster-recommendations/{order_id}")
async def get_booster_recommendations(
    order_id: uuid.UUID,
    limit: int = Query(10, ge=1, le=20),
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Get ranked booster recommendations for an order (admin only)."""
    from app.models.marketing import Bundle, BundleItem
    from app.models.order import Order
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    result = await db.execute(
        select(Order).options(
            selectinload(Order.service), selectinload(Order.bundle).selectinload(Bundle.items).selectinload(BundleItem.service),
        ).where(Order.id == order_id)
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    ranked = await rank_boosters(db, asked_by(order), order)

    return {
        "order_id": str(order_id),
        "order_number": order.order_number,
        "service_name": order.sold_as(order.service),
        "service_category": order.service.category.value if order.service and order.service.category else None,
        "recommendations": ranked[:limit],
        "total_available": len([one for one in ranked if one["is_eligible"]])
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
    if not await db.scalar(select(Dispute.id).where(Dispute.id == dispute.id, takes_part(user.id))):
        refuse_unless_can(user, MANAGE_ORDERS, "Access denied")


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
    about_its_gold = await _about_its_gold(db, current_user, *disputes)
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
                **about_its_gold[d.id],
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
        selectinload(Dispute.order).selectinload(Order.order_boosters),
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
                "can_open": may_open(d.order, current_user),
                "category": d.category.value,
                "subject": d.subject,
                "description": d.description,
                "status": d.status.value,
                "priority": d.priority,
                "resolution_type": d.resolution_type.value if d.resolution_type else None,
                "resolution_notes": d.resolution_notes if d.status == DisputeStatus.RESOLVED else None,
                "refund_amount": d.refund_amount if _reads_the_gold(d, current_user) else None,
                "refund_balance": d.refund_balance if _reads_the_balance(d, current_user) else None,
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
    is_admin = has_permission(current_user, MANAGE_ORDERS)
    reads_the_gold = _reads_the_gold(dispute, current_user)

    return {
        "id": str(dispute.id),
        "order_id": str(dispute.order_id),
        "order_number": dispute.order.order_number if dispute.order else None,
        "can_open": may_open(dispute.order, current_user),  # who boosted in a run reads the dispute, and not the page of the order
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
            "refund_amount": dispute.refund_amount if reads_the_gold else None,
            "refund_balance": dispute.refund_balance if _reads_the_balance(dispute, current_user) else None,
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
        "context": _filter_context(dispute.context_snapshot, is_admin, reads_the_gold),
        "discord_channel_id": dispute.discord_channel_id,
        **((await _about_its_gold(db, current_user, dispute))[dispute.id] if is_admin else {}),
        "created_at": dispute.created_at.isoformat(),
        "updated_at": (dispute.updated_at or dispute.created_at).isoformat()
    }


async def _about_its_gold(db: AsyncSession, admin: User, *disputes: Dispute) -> dict[uuid.UUID, dict]:
    """What an admin knows before they settle each of these disputes, by its id. The raid run of its order, whose close gives the gold back. What
    a full refund gives back, while it is not solved. And if the order is theirs, because another admin decides what gold that one gives back."""
    left = await left_of(db, *(one for one in disputes if one.status not in (DisputeStatus.RESOLVED, DisputeStatus.CLOSED)))
    about = {}
    for dispute in disputes:
        order, goes_back = dispute.order, left.get(dispute.id)
        about[dispute.id] = {
            "run": {
                "name": order.raid_run.name, "is_closed": order.status == OrderStatus.COMPLETED, "price": order.booster_pay_base,
            } if order.raid_run else None,
            "gives_back": goes_back and {
                "gold": goes_back.gold, "balance": goes_back.loyalty + goes_back.affiliate,
                "is_cancelled": order.status == OrderStatus.CANCELLED,  # then its gold goes back with a receipt
            },
            "is_own": leaves_its_gold(admin, order),
        }
    return about


def _reads_the_gold(dispute: Dispute, user: User) -> bool:
    """Who reads what an order cost in its dispute. The boosters of a raid run do not read what each of its customers paid. The dispute comes
    with its order."""
    return not (dispute.order and dispute.order.raid_run_id) or dispute.order.customer_id == user.id or has_permission(user, MANAGE_ORDERS)


def _reads_the_balance(dispute: Dispute, user: User) -> bool:
    """What a customer used of their balance is between them and the admins (schemas/order.py): who does the order only reads the whole amount."""
    return bool(dispute.order and dispute.order.customer_id == user.id) or has_permission(user, MANAGE_ORDERS)


def _filter_context(context: dict | None, is_admin: bool, reads_the_gold: bool = True) -> dict | None:
    """Filter context snapshot for non-admin users.

    Admins see full context. Customers/boosters see when the booster was
    changed, not who they were nor what the admin wrote about it.
    """
    if not context:
        return None

    if is_admin:
        return context

    filtered = dict(context)
    if not reads_the_gold:
        filtered["payment_status"] = {}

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
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rl=Depends(rate_limit_strict),
):
    """Create a new dispute."""
    # Verify order exists and belongs to user
    from app.models.order import Order
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    result = await db.execute(
        select(Order).options(selectinload(Order.service), selectinload(Order.booster), WITH_TEAM)
        .where(Order.id == data.order_id)
    )
    order = result.scalar_one_or_none()

    if not order or (order.customer_id != current_user.id and not has_role(current_user, "admin")):
        raise HTTPException(status_code=404, detail="Order not found")
    if order.customer_id != current_user.id:
        refuse_unless_can(current_user, MANAGE_ORDERS)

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
            booster_id=await led_by(db, order),
            priority=data.priority
        )
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))

    # Saved before anybody hears of it: Discord would keep the channel of a dispute that does not exist.
    await db.commit()

    # Who reads the channel besides the customer: the booster, or the whole team with its leader first
    boosters = [place.booster for state, place in team_of(order) if state != "former"]
    if not boosters and dispute.booster_id:
        boosters = [await db.get(User, dispute.booster_id)]
    channel = await tell_bot("dispute-created", {
        "dispute_id": str(dispute.id),
        "customer_discord_id": current_user.discord_id,
        "customer_name": current_user.discord_username,
        "booster_discord_ids": [booster.discord_id for booster in boosters],
        "order_number": order.order_number,
        "service_name": order.sold_as(order.service),
        "category": data.category,
        "subject": data.subject,
        "description": data.description,
        "priority": data.priority or 1,
    })
    if channel and channel.get("channel_id"):
        dispute.discord_channel_id = channel["channel_id"]
        await db.commit()
    elif has_bot():
        await announce_no_dispute_ticket(db, order, current_user, dispute, background_tasks)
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
    try:
        dispute = await operations_service.update_dispute_status(
            db, dispute_id, data.status, data.assigned_to
        )
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))
    if not dispute:
        raise HTTPException(status_code=404, detail="Dispute not found")

    await db.commit()
    return {"message": "Status updated", "status": dispute.status.value}


@router.post("/disputes/{dispute_id}/resolve")
async def resolve_dispute(
    dispute_id: uuid.UUID,
    data: DisputeResolve,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Resolve a dispute (admin only)."""
    if data.refund_amount or data.resolution_type in (DisputeResolution.FULL_REFUND, DisputeResolution.PARTIAL_REFUND):
        order = await db.scalar(select(Order).join(Dispute, Dispute.order_id == Order.id).where(Dispute.id == dispute_id))
        if order:
            refuse_gold_of_ones_own(current_user, order)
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

    order = await db.get(Order, dispute.order_id)
    is_seat, given_back = bool(order and order.raid_run_id), None
    if is_seat and dispute.refund_amount:  # what is decided of a seat is done, when its run is closed or now if it was
        given_back = await decide_return(db, order, dispute.refund_amount, current_user)
        dispute.refund_balance = given_back and given_back.loyalty + given_back.affiliate
    elif not is_seat:
        given_back = await give_balance(db, order, dispute, current_user)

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
                **({"refund_balance": dispute.refund_balance} if dispute.refund_balance else {}),
                "resolution_type": data.resolution_type.value,
            },
        )

    # --- In-app notifications for customer and booster ---
    from app.services.notification_service import create_notification, order_page
    from app.models.notification import NotificationType

    # Customer notification
    their_page = f"/disputes?dispute={dispute.id}"
    refund_text = f" Refund: {dispute.refund_amount:,}g." if dispute.refund_amount is not None and dispute.refund_amount > 0 else ""
    if given_back:
        # The gold of a seat, and of an order that is cancelled, has the receipt of every refund. An admin can have given the one of another
        # before they solved it
        receipt = is_seat or order.status == OrderStatus.CANCELLED
        had = 0 if receipt else await given_before(db, dispute, given_back.gold)
        refund_text = " " + what_comes_back(
            given_back.gold - had, given_back.loyalty + given_back.affiliate, BY_A_DISPUTE, had=had, receipt=receipt,
        )
    elif is_seat and refund_text:
        refund_text = f" {dispute.refund_amount:,}g goes back to you when {order.raid_run.name} is closed."
    # An admin can have opened it for them: what goes back is of the customer of the order, and they read it. The dispute is of who opened it, so
    # it is not in their list: their notice opens the order
    for user_id, says in {dispute.customer_id: "", order.customer_id: refund_text}.items():
        if user_id == dispute.customer_id or says:
            await create_notification(
                db,
                user_id=user_id,
                notification_type=NotificationType.DISPUTE_RESOLVED,
                title=f"Dispute Resolved: {data.resolution_type.value.replace('_', ' ').title()}",
                message=f"Your dispute for order #{cached_order_number} has been resolved.{says}",
                order_id=dispute.order_id,
                url=their_page if user_id == dispute.customer_id else order_page(cached_order_number),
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
            url=their_page,
        )

    # --- Booster warning tracking ---
    WARNING_THRESHOLD, warned = 3, None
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
        warned = booster_q.scalar_one_or_none()

    # Always commit — resolution + audit + notifications must persist
    await db.commit()

    customer = await db.get(User, order.customer_id if refund_text else dispute.customer_id)
    booster = await db.get(User, dispute.booster_id) if dispute.booster_id else None
    background_tasks.add_task(tell_bot, "dispute-resolved", {
        "dispute_id": str(dispute.id),
        "customer_page": order_page(cached_order_number) if customer and customer.id != dispute.customer_id else None,  # not theirs, as above
        "discord_channel_id": dispute.discord_channel_id,
        "customer_discord_id": customer.discord_id if customer else None,
        "booster_discord_id": booster.discord_id if booster else None,
        "order_number": cached_order_number,
        "resolution_type": data.resolution_type.value,
        "resolution_notes": data.resolution_notes,
        # What was decided: a full refund comes without an amount. The channel of a seat has the boosters of its run, who do not read it: it is
        # only in the private message of its customer
        "refund_amount": None if is_seat else dispute.refund_amount,
        "for_customer": refund_text.strip() or None,
    })
    if is_seat or dispute.refund_balance:
        await announce_balance(order)
    if is_seat:
        if given_back and given_back.gold and order.status == OrderStatus.COMPLETED:  # of a cancelled one they heard it then
            await tell_gold_to_give_back(db, [order.id], background_tasks)
        await refresh_pages(db, order.raid_run, [])
    # Exactly when they reach them, and not every time after. Suspending somebody is in Users.
    if warned and warned.warning_count == WARNING_THRESHOLD:
        await tell_admins(
            db, MANAGE_USERS, f"Booster Warning Threshold: {warned.discord_username}",
            f"Booster {warned.discord_username} has {warned.warning_count} warnings. Review for potential deactivation.",
            "/admin/people/users", kind=NotificationType.BOOSTER_WARNING_ISSUED, tasks=background_tasks, discord=Discord.CHANNEL, push=False,
        )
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
    if data.is_internal:
        refuse_unless_can(current_user, MANAGE_ORDERS, "Only admins can add internal notes")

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
