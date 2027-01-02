"""Operations API endpoints for disputes and SLA."""
import logging
import textwrap
import uuid
from collections import Counter
import os
import aiofiles
from typing import Literal, Optional
from fastapi import APIRouter, BackgroundTasks, Depends, Form, HTTPException, Query, UploadFile, File
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel, Field, field_validator, model_validator

logger = logging.getLogger(__name__)

from app.database import get_db
from app.middleware import rate_limit_strict, rate_limit_admin_mutations, rate_limit_evidence
from app.upload_validation import validate_evidence_upload
from app.models.order import Order, OrderStatus
from app.models.user import Specialty, User
from app.models.operations import (
    Dispute, DisputeStatus, DisputeCategory, DisputeResolution, SLABreachStatus
)
from app.routers.orders._helpers import announce_balance, may_open
from app.services.auth import get_current_user, has_role
from app.permissions import (
    MANAGE_ORDERS, MANAGE_USERS, has_permission, refuse_gold_of_ones_own, refuse_unless_can, require_permission, who_else_writes,
)
from app.services.admin_notices import Discord, tell_admins
from app.services.booster_ranking import ABOUT_UNKNOWN, FACTORS, MAX_ORDERS, MIN_RATING, asked_by, rank_boosters
from app.services.bot_webhook import has_bot, tell_bot
from app.services.operations_service import WITH_TEAM, about_them, operations_service, takes_part, team_of
from app.services.booster_stats import led_by
from app.services.collected_orders import collected_by
from app.services.dispute_refunds import all_went_back, give_balance, given_before, left_of, nobody_does_it, not_recorded, pays_with_balance_still
from app.services.order_notices import announce_dispute_for_them, announce_no_dispute_ticket
from app.services.raid_notices import refresh_pages, tell_gold_to_give_back, what_comes_back
from app.services.raid_seats import BY_A_DISPUTE, decide_return
from app.services.private_files import signed
from app.validation import MAX_NUMBER, KindOfService
from app.wording import DISPUTE_ENDS

router = APIRouter(prefix="/operations", tags=["Operations"])


# ==================== SCHEMAS ====================

class DisputeCreate(BaseModel):
    order_id: uuid.UUID
    category: DisputeCategory
    subject: str = Field(..., min_length=3, max_length=200)
    description: str = Field(..., min_length=10, max_length=5000)


class DisputeStatusUpdate(BaseModel):
    status: DisputeStatus
    assigned_to: Optional[uuid.UUID] = None


class DisputeResolve(BaseModel):
    resolution_type: DisputeResolution
    resolution_notes: str = Field(..., min_length=10, max_length=5000)
    refund_amount: Optional[int] = Field(None, ge=0, le=MAX_NUMBER)

    @field_validator("resolution_type")
    @classmethod
    def bans_nobody(cls, answer: DisputeResolution) -> DisputeResolution:
        instead = {
            DisputeResolution.BOOSTER_SUSPENDED: "Answer it with a warning, and ban the booster in Users",
            DisputeResolution.CUSTOMER_BANNED: "Answer it, and ban the customer in Users",
        }.get(answer)
        if instead:
            raise ValueError(f"A dispute bans nobody. {instead}")
        return answer


class SLAConfigCreate(BaseModel):
    service_id: Optional[uuid.UUID] = None
    category: Optional[KindOfService] = None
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
    by_status: dict[str, int]  # of all of them, and not only of the ones that come
    limit: int
    offset: int
    orders: list[SLAActiveOrderItem]
    auto_reassign_on_breach: bool = False
    notify_admin_on_warning: bool = True
    notify_admin_on_breach: bool = True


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


def _whose(dispute: Dispute) -> User:
    """The customer of its order, whoever opened it. The dispute comes with its order, and that with its customer."""
    return dispute.order.customer


def _opened_by(dispute: Dispute) -> dict | None:
    """For the admins: which one of them opened it for the customer. None: it was the customer."""
    who = dispute.customer
    return {"id": str(who.id), "name": who.discord_username} if who and who.id != dispute.order.customer_id else None


async def _refuse_unless_takes_part(db: AsyncSession, dispute: Dispute, user: User) -> None:
    if not await db.scalar(select(Dispute.id).where(Dispute.id == dispute.id, takes_part(user.id))):
        refuse_unless_can(user, MANAGE_ORDERS, "Access denied")


@router.get("/disputes")
async def list_disputes(
    status: DisputeStatus | Literal["unresolved"] | None = Query(None, description='"unresolved": neither resolved nor closed'),
    category: Optional[DisputeCategory] = None,
    assigned_to: Optional[uuid.UUID] = None,
    limit: int = Query(50, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """List disputes (admin only)."""
    disputes, total = await operations_service.get_disputes(
        db, status=status, category=category, assigned_to=assigned_to, limit=limit
    )
    about_its_gold = await _about_its_gold(db, current_user, *disputes)
    return {
        "disputes": [
            {
                "id": str(d.id),
                "order_id": str(d.order_id),
                "order_number": d.order.order_number if d.order else None,
                "customer_id": str(d.order.customer_id),
                "customer_name": _whose(d).discord_username,
                "opened_by": _opened_by(d),
                "booster_id": str(d.booster_id) if d.booster_id else None,
                "booster_name": d.booster.discord_username if d.booster else None,
                "team": _team(d.order),
                **about_its_gold[d.id],
                "category": d.category.value,
                "subject": d.subject,
                "status": d.status.value,
                "assigned_to": str(d.assigned_to) if d.assigned_to else None,
                "assigned_name": d.assigned_admin.discord_username if d.assigned_admin else None,
                "resolution_type": d.resolution_type.value if d.resolution_type else None,
                "created_at": d.created_at.isoformat(),
                "resolved_at": d.resolved_at.isoformat() if d.resolved_at else None,
                "evidence_count": len(d.evidence),
            }
            for d in disputes
        ],
        "total": total,
    }


@router.get("/disputes/my")
async def get_my_disputes(
    status: Optional[DisputeStatus] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Get current user's disputes (as customer, as booster or as a member of the team)."""
    from sqlalchemy.orm import selectinload

    wanted = [takes_part(current_user.id), *([Dispute.status == status] if status else [])]
    result = await db.execute(
        select(Dispute).options(
            selectinload(Dispute.order).selectinload(Order.order_boosters), selectinload(Dispute.order).selectinload(Order.service),
        ).where(*wanted).order_by(Dispute.created_at.desc(), Dispute.id).offset((page - 1) * page_size).limit(page_size)
    )
    disputes = result.scalars().all()

    return {
        "disputes": [
            {
                "id": str(d.id),
                "order_id": str(d.order_id),
                "order_number": d.order.order_number if d.order else None,
                "service_name": d.order.sold_as(d.order.service),
                "can_open": may_open(d.order, current_user),
                "category": d.category.value,
                "subject": d.subject,
                "description": d.description,
                "status": d.status.value,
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
        ],
        "total": await db.scalar(select(func.count(Dispute.id)).where(*wanted)),
        "page": page,
        "page_size": page_size,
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
        "service_name": dispute.order.sold_as(dispute.order.service),
        "can_open": may_open(dispute.order, current_user),  # who boosted in a run reads the dispute, and not the page of the order
        "customer": {
            "id": str(dispute.order.customer_id),
            "name": _whose(dispute).discord_username,
            "avatar": _whose(dispute).discord_avatar,
        },
        "opened_by": _opened_by(dispute) if is_admin else None,
        "booster": {
            "id": str(dispute.booster_id),
            "name": dispute.booster.discord_username if dispute.booster else None
        } if dispute.booster else None,
        "team": _team(dispute.order) if is_admin else None,
        "category": dispute.category.value,
        "subject": dispute.subject,
        "description": dispute.description,
        "status": dispute.status.value,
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
        "context": _filter_context(dispute.context_snapshot, is_admin, reads_the_gold),
        "discord_channel_id": dispute.discord_channel_id,
        **((await _about_its_gold(db, current_user, dispute))[dispute.id] if is_admin else {}),
        "created_at": dispute.created_at.isoformat(),
        "updated_at": (dispute.updated_at or dispute.created_at).isoformat()
    }


async def _about_its_gold(db: AsyncSession, admin: User, *disputes: Dispute) -> dict[uuid.UUID, dict]:
    """What an admin knows before they settle each of these disputes, by its id. The raid run of its order, whose close gives the gold back. What
    a full refund gives back, while it is not solved, and who still has the gold of one that is cancelled. And why another admin decides what gold it
    gives back, or if they did the order, because another admin solves it."""
    did, others = await about_them(db, admin, *(one.order_id for one in disputes)), await who_else_writes(db, admin, *(one.order for one in disputes))
    left = await left_of(db, *(one for one in disputes if one.status not in (DisputeStatus.RESOLVED, DisputeStatus.CLOSED)))
    waiting = await nobody_does_it(db, *(one.order for one in disputes if one.id in left))
    unwritten = await not_recorded(db, *(one.order for one in disputes if one.id in left and one.order.status != OrderStatus.PENDING))
    with_them = await collected_by(db, [
        one.order for one in disputes if one.id in left and one.order.status == OrderStatus.CANCELLED and one.order.gold_with_advertiser])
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
                # Nobody does it now, or its balance pays a part of it still: all of it goes back by cancelling it, and not with the dispute
                "cancel_first": order.id in waiting or pays_with_balance_still(order) and goes_back.loyalty + goes_back.affiliate > 0,
                "is_recorded": order.id not in unwritten,  # if not, its gold goes back once somebody writes it down, and one that waits is cancelled first
                **({"waits_for_payment": True} if order.status == OrderStatus.PENDING else {}),  # also again: only what has arrived can go back
            },
            "with_advertiser": {"name": who.name, "gold": who.has} if goes_back and (who := with_them.get(order.id)) else None,
            "another_writes": others.get(order.id),
            "is_about_them": order.id in did,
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
    changed, not who they were nor what the admin wrote about it, and nothing
    of the time limits, which the admins set for themselves.
    """
    if not context:
        return None

    if is_admin:
        return context

    filtered = {name: value for name, value in context.items() if name != "sla_breaches"}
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
        )
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))

    # Saved before anybody hears of it: Discord would keep the channel of a dispute that does not exist.
    await db.commit()

    # Who reads the channel besides the customer: the booster, or the whole team with its leader first
    boosters = [place.booster for state, place in team_of(order) if state != "former"]
    if not boosters and dispute.booster_id:
        boosters = [await db.get(User, dispute.booster_id)]
    customer = await db.get(User, order.customer_id)  # an admin can open it for them
    await db.commit()  # it only read: the bot can take seconds, and needs no connection
    channel = await tell_bot("dispute-created", {
        "dispute_id": str(dispute.id),
        "customer_discord_id": customer.discord_id,
        "customer_name": customer.discord_username,
        "booster_discord_ids": [booster.discord_id for booster in boosters],
        "order_number": order.order_number,
        "service_name": order.sold_as(order.service),
        "category": data.category,
        "subject": data.subject,
        "description": data.description,
    })
    if channel and channel.get("channel_id"):
        dispute.discord_channel_id = channel["channel_id"]
        await db.commit()
    elif has_bot():
        await announce_no_dispute_ticket(db, order, current_user, dispute, background_tasks)
    if customer.id != current_user.id:
        await announce_dispute_for_them(db, order, dispute, background_tasks, has_ticket=dispute.discord_channel_id is not None)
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


# The ends of a dispute that are against its booster, and what they are called in the bell
PENALTIES = {DisputeResolution.BOOSTER_WARNING: "You Have a Warning"}


@router.post("/disputes/{dispute_id}/resolve")
async def resolve_dispute(
    dispute_id: uuid.UUID,
    data: DisputeResolve,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Resolve a dispute (admin only)."""
    order = await db.scalar(select(Order).join(Dispute, Dispute.order_id == Order.id).where(Dispute.id == dispute_id))
    if order and order.id in await about_them(db, current_user, order.id):
        raise HTTPException(403, "You did this order, or led it, so another admin solves its dispute.")
    if order and (data.refund_amount or data.resolution_type in (DisputeResolution.FULL_REFUND, DisputeResolution.PARTIAL_REFUND)):
        await refuse_gold_of_ones_own(db, current_user, order, is_locked=False)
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
    is_seat, given_back, to_give = bool(order and order.raid_run_id), None, 0  # to_give: of its gold, what no admin has given yet
    if is_seat and dispute.refund_amount:  # what is decided of a seat is done, when its run is closed or now if it was
        given_back = await decide_return(db, order, dispute.refund_amount, current_user)
        dispute.refund_balance = given_back and given_back.loyalty + given_back.affiliate
    elif not is_seat:
        given_back = await give_balance(db, order, dispute, current_user)

    # Whatever the answer is called, and also if it was given back in two
    if dispute.refund_amount and order and await all_went_back(db, order):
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
    from app.services.notification_service import create_notification
    from app.models.notification import NotificationType

    ended = DISPUTE_ENDS[data.resolution_type.value]
    # Customer notification
    their_page = f"/disputes?dispute={dispute.id}"
    refund_text = f" Refund: {dispute.refund_amount:,}g." if dispute.refund_amount is not None and dispute.refund_amount > 0 else ""
    if given_back:
        # The gold of a seat, and of an order that is cancelled, has the receipt of every refund. An admin can have given the one of another
        # before they solved it
        receipt = is_seat or order.status == OrderStatus.CANCELLED
        had = 0 if receipt else await given_before(db, dispute, given_back.gold)
        to_give = given_back.gold - had
        refund_text = " " + what_comes_back(
            to_give, given_back.loyalty + given_back.affiliate, BY_A_DISPUTE, had=had, receipt=receipt, paid=order.paid_a_debt)
    elif is_seat and refund_text:
        refund_text = f" {dispute.refund_amount:,}g goes back to you when {order.raid_run.name} is closed."
    # An admin can have opened it for them: that one hears that it is over, and what goes back is only for the customer
    hears = {dispute.customer_id: f"The dispute that you opened for order {cached_order_number} has been resolved."}
    hears[order.customer_id] = f"Your dispute for order {cached_order_number} has been resolved.{refund_text}"
    for user_id, message in hears.items():
        await create_notification(
            db,
            user_id=user_id,
            notification_type=NotificationType.DISPUTE_RESOLVED,
            title=f"Dispute Resolved: {ended}",
            message=message,
            order_id=dispute.order_id,
            url=their_page,
        )

    # Booster notification (if booster is assigned)
    if dispute.booster_id:
        penalty = PENALTIES.get(data.resolution_type)
        why = textwrap.shorten(data.resolution_notes, 300, placeholder="…").rstrip(".")  # all of it is in its page
        await create_notification(
            db,
            user_id=dispute.booster_id,
            notification_type=NotificationType.BOOSTER_WARNING_ISSUED if penalty else NotificationType.DISPUTE_RESOLVED,
            title=penalty or "Dispute Resolved",
            message=(
                f"It comes from the dispute about order {cached_order_number}: “{why}”. If you do not agree, tell us with /ticket in Discord."
                if penalty else f"The dispute about order {cached_order_number} is resolved: {ended}."
            ),
            order_id=dispute.order_id,
            url=their_page,
        )

    # --- Booster warning tracking ---
    WARNING_THRESHOLD, warned = 3, None
    if data.resolution_type in PENALTIES and dispute.booster_id:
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

    customer = await db.get(User, order.customer_id)
    booster = await db.get(User, dispute.booster_id) if dispute.booster_id else None
    background_tasks.add_task(tell_bot, "dispute-resolved", {
        "dispute_id": str(dispute.id),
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
    if to_give and order.status != OrderStatus.CANCELLED:  # all the gold of a cancelled one was to go back already
        await tell_gold_to_give_back(db, [order.id], background_tasks)
    if is_seat:
        await refresh_pages(db, order.raid_run, [])
    # Exactly when they reach them, and not every time after. Suspending somebody is in Users.
    if warned and warned.warning_count == WARNING_THRESHOLD:
        await tell_admins(
            db, MANAGE_USERS, f"Booster Warning Threshold: {warned.discord_username}",
            f"Booster {warned.discord_username} has {warned.warning_count} warnings. Review for potential deactivation.",
            f"/admin/people/users?user={warned.id}", kind=NotificationType.BOOSTER_WARNING_ISSUED, tasks=background_tasks, discord=Discord.CHANNEL, push=False,
        )
    await db.commit()

    return {
        "message": "Dispute resolved",
        "resolution_type": dispute.resolution_type.value,
        "refund_amount": dispute.refund_amount
    }


@router.post("/disputes/{dispute_id}/evidence", dependencies=[Depends(rate_limit_evidence)])
async def add_dispute_evidence(
    dispute_id: uuid.UUID,
    file: UploadFile = File(...),
    description: Optional[str] = Form(None, max_length=500),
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
    try:
        await operations_service.refuse_more_evidence(db, dispute_id, lock=False)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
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
        content, ext, file_type = validate_evidence_upload(content)
        await operations_service.refuse_more_evidence(db, dispute_id, lock=True)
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


# ==================== SLA ENDPOINTS ====================

@router.get("/sla/config")
async def list_sla_configs(
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """List all SLA configurations."""
    from app.models.operations import SLAConfig
    from app.models.service import Service
    from sqlalchemy import select

    configs = (await db.execute(
        select(SLAConfig, Service.name).outerjoin(Service, Service.id == SLAConfig.service_id).where(SLAConfig.is_active.is_(True))
    )).all()

    return {
        "configs": [
            {
                "id": str(c.id),
                "service_id": str(c.service_id) if c.service_id else None,
                "service_name": service_name,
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
            for c, service_name in configs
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

    return {"message": "Time limits saved", "id": str(config.id)}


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
        raise HTTPException(status_code=404, detail="Time limits not found")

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
    if "max_completion_time" in data.model_fields_set:  # a null is an answer too: the expected duration of the service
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
    return {"message": "Time limits saved", "id": str(config.id)}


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
        raise HTTPException(status_code=404, detail="Time limits not found")

    config.is_active = False
    await db.commit()
    return {"message": "Time limits deleted"}


@router.get("/sla/breaches")
async def list_sla_breaches(
    status: Optional[SLABreachStatus] = None,
    limit: int = Query(50, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """List SLA breaches."""
    breaches, total = await operations_service.get_sla_breaches(db, status=status, limit=limit)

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
        ],
        "total": total,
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
    status_filter: Optional[str] = Query(None, description="Which states of the time limits, with commas: warning,critical,breached"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Batch SLA status for all active orders (admin dashboard).

    Returns SLA check results for every CONFIRMED, ROLLING, or IN_PROGRESS order.
    Optionally filters to only orders whose worst SLA status matches *status_filter*.
    """
    wanted = {s.strip().lower() for s in status_filter.split(",")} if status_filter else None
    checked = await operations_service.get_sla_status(db, wanted)

    return {
        "total": len(checked),
        "by_status": Counter(sla["status"] for _, sla in checked),
        "limit": limit,
        "offset": offset,
        "orders": [
            {
                "order_id": str(order.id),
                "order_number": order.order_number,
                "service_name": order.sold_as(order.service),
                "status": order.status.value,
                "booster_name": order.booster.discord_username if order.booster else None,
                "sla_status": sla["status"],
                "completion_source": sla["completion_source"],
                "breaches": sla["breaches"],
                "config": sla.get("config"),
            }
            for order, sla in checked[offset:offset + limit]
        ],
    }
