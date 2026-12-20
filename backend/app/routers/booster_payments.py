"""Booster payment endpoints with secure code verification."""
import logging
import json
import secrets
import httpx
from uuid import UUID
from datetime import datetime
from fastapi import APIRouter, Depends, Header, HTTPException, Query, BackgroundTasks, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_, and_
from sqlalchemy.orm import selectinload
from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger(__name__)

from app.config import get_settings
from app.database import get_db
from app.middleware import rate_limit_payment_mutations
from app.services.auth import get_current_user, get_admin_user, has_role
from app.permissions import require_permission, MANAGE_PAYMENTS
from app.services.audit_service import log_audit_event
from app.models.audit import AuditAction, AuditLog
from app.models.user import User, UserRole
from app.models.booster_payment import BoosterPayment, PaymentStatus, generate_payment_code
from app.models.order import Order, OrderStatus, OrderBooster, OrderBoosterStatus, PaymentStatus as OrderPaymentStatus
from app.models.transaction import Transaction, TransactionType, PaymentMethod

_settings = get_settings()
BOT_WEBHOOK_URL = _settings.bot_webhook_url

router = APIRouter(
    prefix="/booster-payments",
    tags=["Booster Payments"],
)


def _verify_bot_key(request: Request):
    """Verify bot API key for bot-only endpoints."""
    x_bot_key = request.headers.get("X-Bot-Key")
    if not x_bot_key:
        raise HTTPException(status_code=401, detail="Not authenticated")
    if secrets.compare_digest(x_bot_key, get_settings().bot_api_key):
        return True
    # During key rotation, accept previous key as fallback
    previous_key = _settings.previous_bot_api_key
    if previous_key and secrets.compare_digest(x_bot_key, previous_key):
        return True
    raise HTTPException(status_code=401, detail="Not authenticated")


# === Schemas ===

class InitiatePaymentRequest(BaseModel):
    model_config = ConfigDict()  # strict=True removed: FastAPI validate_python rejects string-to-UUID coercion in strict mode

    booster_id: UUID
    amount: int = Field(..., gt=0, le=999_999_999)
    notes: str | None = None
    order_ids: list[str] | None = None  # Optional list of order IDs this covers


class InitiatePaymentResponse(BaseModel):
    """Response when admin initiates a payment - includes the secret code."""
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    booster_id: UUID
    booster_name: str
    amount: int
    payment_code: str  # Only shown to initiating admin
    status: str
    expires_at: datetime
    created_at: datetime


class PaymentResponse(BaseModel):
    """Public payment response - code is hidden."""
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    booster_id: UUID
    booster_name: str
    admin_id: UUID
    admin_name: str
    amount: int
    status: str
    created_at: datetime
    sent_at: datetime | None
    confirmed_at: datetime | None
    expires_at: datetime
    notes: str | None


class BoosterPaymentResponse(BaseModel):
    """Payment response for boosters - no code, shows their payments."""
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    amount: int
    status: str
    admin_name: str
    created_at: datetime
    sent_at: datetime | None
    confirmed_at: datetime | None
    expires_at: datetime
    is_expired: bool


class ConfirmPaymentRequest(BaseModel):
    model_config = ConfigDict(strict=True)

    payment_code: str = Field(..., min_length=6, max_length=32)


class FlagPaymentRequest(BaseModel):
    model_config = ConfigDict(strict=True)

    reason: str = Field(min_length=1, max_length=500)


class PaymentListResponse(BaseModel):
    payments: list[PaymentResponse]
    total: int


class BoosterPaymentListResponse(BaseModel):
    pending: list[BoosterPaymentResponse]
    confirmed: list[BoosterPaymentResponse]
    total_earned: int


class BoosterPaymentHistoryItem(BaseModel):
    """Payment history item — includes payment_code for CONFIRMED payments only."""
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    amount: int
    status: str
    admin_name: str
    payment_code: str | None  # Only populated for CONFIRMED payments
    created_at: datetime
    sent_at: datetime | None
    confirmed_at: datetime | None
    expires_at: datetime
    is_expired: bool


class PaymentSummary(BaseModel):
    total_confirmed_gold: int
    total_pending_gold: int
    confirmed_count: int
    pending_count: int


class BoosterPaymentHistoryResponse(BaseModel):
    payments: list[BoosterPaymentHistoryItem]
    total: int
    summary: PaymentSummary


class UnpaidOrderInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    order_id: str
    order_number: str
    payout_amount: int
    completed_at: datetime | None


class PayoutQueueItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    booster_id: UUID
    booster_name: str
    booster_discord_id: str
    total_unpaid_gold: int
    order_count: int
    unpaid_orders: list[UnpaidOrderInfo]


class PayoutQueueResponse(BaseModel):
    queue: list[PayoutQueueItem]


class BulkInitiateRequest(BaseModel):
    items: list[InitiatePaymentRequest] = Field(max_length=20)


class BulkInitiateResult(BaseModel):
    booster_id: UUID
    booster_name: str | None = None
    success: bool
    payment_id: UUID | None = None
    payment_code: str | None = None
    error: str | None = None


class BulkInitiateResponse(BaseModel):
    results: list[BulkInitiateResult]


# === Admin Endpoints ===

@router.get("/queue", response_model=PayoutQueueResponse)
async def get_payout_queue(
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db)
):
    """Get payout queue: unpaid completed OrderBoosters aggregated per booster."""
    result = await db.execute(
        select(OrderBooster)
        .join(Order, OrderBooster.order_id == Order.id)
        .join(User, OrderBooster.booster_id == User.id)
        .options(selectinload(OrderBooster.booster), selectinload(OrderBooster.order))
        .where(
            and_(
                OrderBooster.payment_status == OrderPaymentStatus.UNPAID,
                OrderBooster.status == OrderBoosterStatus.COMPLETED,
                Order.status == OrderStatus.COMPLETED,
                OrderBooster.payout_amount > 0,
            )
        )
    )
    order_boosters = result.scalars().all()

    # Aggregate per booster
    booster_map: dict[str, PayoutQueueItem] = {}
    for ob in order_boosters:
        booster_id_str = str(ob.booster_id)
        if booster_id_str not in booster_map:
            booster_map[booster_id_str] = PayoutQueueItem(
                booster_id=ob.booster_id,
                booster_name=ob.booster.discord_username if ob.booster else "Unknown",
                booster_discord_id=ob.booster.discord_id if ob.booster else "",
                total_unpaid_gold=0,
                order_count=0,
                unpaid_orders=[],
            )
        item = booster_map[booster_id_str]
        payout = ob.payout_amount or 0
        item.total_unpaid_gold += payout
        item.order_count += 1
        item.unpaid_orders.append(UnpaidOrderInfo(
            order_id=str(ob.order_id),
            order_number=ob.order.order_number if ob.order else "N/A",
            payout_amount=payout,
            completed_at=ob.completed_at,
        ))

    return PayoutQueueResponse(queue=list(booster_map.values()))


@router.post("/initiate", response_model=InitiatePaymentResponse)
async def initiate_payment(
    data: InitiatePaymentRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db),
    _rl=Depends(rate_limit_payment_mutations),
):
    """
    Initiate a payment to a booster. Generates a secure payment code.
    Only the initiating admin sees the code in the response.
    """
    # Verify booster exists and is a booster
    result = await db.execute(select(User).where(User.id == data.booster_id))
    booster = result.scalar_one_or_none()

    if not booster:
        raise HTTPException(status_code=404, detail="Booster not found")

    if not (has_role(booster, "booster") or has_role(booster, "admin")):
        raise HTTPException(status_code=400, detail="User is not a booster")

    if data.order_ids is not None:
        await _locked_payout_rows(db, data.booster_id, data.amount, data.order_ids)

    # Auto-cancel stale PENDING/AWAITING_CONFIRMATION payments for the same
    # booster that overlap any of the same order IDs, preventing duplicates.
    if data.order_ids:
        active_statuses = [PaymentStatus.PENDING, PaymentStatus.AWAITING_CONFIRMATION]
        stale_result = await db.execute(
            select(BoosterPayment).where(
                BoosterPayment.booster_id == data.booster_id,
                BoosterPayment.status.in_(active_statuses),
            )
        )
        stale_payments = stale_result.scalars().all()
        requested_ids = set(data.order_ids)
        for sp in stale_payments:
            if sp.order_ids:
                existing_ids = set(json.loads(sp.order_ids))
                if existing_ids & requested_ids:
                    sp.status = PaymentStatus.CANCELLED
                    logger.info(
                        "Auto-cancelled stale payment %s (code=%s) for booster %s — "
                        "superseded by new payment for overlapping orders",
                        sp.id, sp.payment_code, data.booster_id,
                    )

    # Generate unique payment code
    code = generate_payment_code()

    # Ensure code is unique (extremely unlikely to collide, but be safe)
    while True:
        existing = await db.execute(
            select(BoosterPayment).where(BoosterPayment.payment_code == code)
        )
        if not existing.scalar_one_or_none():
            break
        code = generate_payment_code()

    # Create payment record
    payment = BoosterPayment(
        booster_id=data.booster_id,
        admin_id=admin.id,
        amount=data.amount,
        payment_code=code,
        notes=data.notes,
        order_ids=json.dumps(data.order_ids) if data.order_ids else None,
        status=PaymentStatus.PENDING
    )

    db.add(payment)
    await db.flush()  # Populate payment.id before audit log references it

    # Audit log (flush, not commit — router commits)
    await log_audit_event(
        db=db,
        action=AuditAction.PAYOUT_INITIATED,
        user=admin,
        resource_type="booster_payment",
        resource_id=str(payment.id),
        details={
            "booster_id": str(booster.id),
            "booster_name": booster.discord_username,
            "amount": payment.amount,
            "order_ids": data.order_ids or [],
        },
        ip_address=request.client.host if request.client else None,
    )

    await db.commit()
    await db.refresh(payment)

    # Notify booster via Discord DM
    if booster.discord_id:
        order_numbers = []
        if data.order_ids:
            for oid in data.order_ids:
                try:
                    order_result = await db.execute(
                        select(Order.order_number).where(Order.id == UUID(oid))
                    )
                    on = order_result.scalar_one_or_none()
                    if on:
                        order_numbers.append(on)
                except ValueError:
                    pass
        background_tasks.add_task(
            notify_bot_payment_initiated,
            booster.discord_id,
            payment.amount,
            payment.payment_code,
            order_numbers,
            admin.discord_username,
        )

    return InitiatePaymentResponse(
        id=payment.id,
        booster_id=payment.booster_id,
        booster_name=booster.discord_username,
        amount=payment.amount,
        payment_code=payment.payment_code,
        status=payment.status.value,
        expires_at=payment.expires_at,
        created_at=payment.created_at
    )


@router.post("/{payment_id}/mark-sent")
async def mark_payment_sent(
    payment_id: UUID,
    request: Request,
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db),
    _rl=Depends(rate_limit_payment_mutations),
):
    """Mark a payment as sent. Booster must now confirm with the code."""
    result = await db.execute(
        select(BoosterPayment)
        .options(selectinload(BoosterPayment.booster))
        .where(BoosterPayment.id == payment_id)
    )
    payment = result.scalar_one_or_none()

    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")

    if payment.is_expired:
        payment.expire()
        await db.commit()
        raise HTTPException(status_code=400, detail="Payment code has expired")

    try:
        payment.mark_as_sent()
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Payment cannot be marked sent from {payment.status.value} status")

    await log_audit_event(
        db=db,
        action=AuditAction.PAYOUT_SENT,
        user=admin,
        resource_type="booster_payment",
        resource_id=str(payment.id),
        details={
            "booster_name": payment.booster.discord_username if payment.booster else "Unknown",
            "amount": payment.amount,
        },
        ip_address=request.client.host if request.client else None,
    )

    await db.commit()

    return {
        "message": "Payment marked as sent",
        "status": payment.status.value,
        "awaiting_confirmation_from": payment.booster.discord_username
    }


@router.get("/{payment_id}/code")
async def get_payment_code(
    payment_id: UUID,
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db)
):
    """
    Get the payment code for a specific payment.
    Only the admin who initiated it can view the code.
    """
    result = await db.execute(
        select(BoosterPayment).where(BoosterPayment.id == payment_id)
    )
    payment = result.scalar_one_or_none()

    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")

    # Only the initiating admin can see the code
    if payment.admin_id != admin.id:
        raise HTTPException(status_code=403, detail="Only the initiating admin can view this code")

    if payment.is_expired:
        raise HTTPException(status_code=400, detail="Payment code has expired")

    return {
        "payment_code": payment.payment_code,
        "expires_at": payment.expires_at
    }


@router.post("/{payment_id}/cancel")
async def cancel_payment(
    payment_id: UUID,
    request: Request,
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db),
    _rl=Depends(rate_limit_payment_mutations),
):
    """Cancel a pending payment."""
    result = await db.execute(
        select(BoosterPayment)
        .options(selectinload(BoosterPayment.booster))
        .where(BoosterPayment.id == payment_id)
    )
    payment = result.scalar_one_or_none()

    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")

    try:
        payment.cancel()
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Cannot cancel a {payment.status.value} payment")

    await log_audit_event(
        db=db,
        action=AuditAction.PAYOUT_CANCELLED,
        user=admin,
        resource_type="booster_payment",
        resource_id=str(payment.id),
        details={
            "booster_name": payment.booster.discord_username if payment.booster else "Unknown",
            "amount": payment.amount,
            "reason": "admin_cancelled",
        },
        ip_address=request.client.host if request.client else None,
    )

    await db.commit()

    return {"message": "Payment cancelled", "status": payment.status.value}


@router.get("", response_model=PaymentListResponse)
async def list_payments(
    status: PaymentStatus | None = None,
    booster_id: UUID | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db)
):
    """List all payments (admin only). Codes are NOT included."""
    query = select(BoosterPayment).options(
        selectinload(BoosterPayment.booster),
        selectinload(BoosterPayment.admin)
    )

    if status:
        query = query.where(BoosterPayment.status == status)
    if booster_id:
        query = query.where(BoosterPayment.booster_id == booster_id)

    # Count
    count_query = select(func.count()).select_from(BoosterPayment)
    if status:
        count_query = count_query.where(BoosterPayment.status == status)
    if booster_id:
        count_query = count_query.where(BoosterPayment.booster_id == booster_id)

    count_result = await db.execute(count_query)
    total = count_result.scalar() or 0

    # Paginate
    query = query.order_by(BoosterPayment.created_at.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    payments = result.scalars().all()

    return PaymentListResponse(
        payments=[
            PaymentResponse(
                id=p.id,
                booster_id=p.booster_id,
                booster_name=p.booster.discord_username if p.booster else "Unknown",
                admin_id=p.admin_id,
                admin_name=p.admin.discord_username if p.admin else "Unknown",
                amount=p.amount,
                status=p.status.value,
                created_at=p.created_at,
                sent_at=p.sent_at,
                confirmed_at=p.confirmed_at,
                expires_at=p.expires_at,
                notes=p.notes
            )
            for p in payments
        ],
        total=total
    )


@router.post("/initiate-bulk", response_model=BulkInitiateResponse)
async def initiate_bulk_payments(
    data: BulkInitiateRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db),
    _rl=Depends(rate_limit_payment_mutations),
):
    """Initiate multiple booster payments at once. Each item succeeds or fails independently."""
    results: list[BulkInitiateResult] = []

    for item in data.items:
        try:
            # Verify booster
            booster_result = await db.execute(select(User).where(User.id == item.booster_id))
            booster = booster_result.scalar_one_or_none()

            if not booster:
                results.append(BulkInitiateResult(
                    booster_id=item.booster_id, success=False, error="Booster not found"
                ))
                continue

            if not (has_role(booster, "booster") or has_role(booster, "admin")):
                results.append(BulkInitiateResult(
                    booster_id=item.booster_id, booster_name=booster.discord_username,
                    success=False, error="User is not a booster"
                ))
                continue

            if item.order_ids is not None:
                try:
                    await _locked_payout_rows(db, item.booster_id, item.amount, item.order_ids)
                except HTTPException as error:
                    results.append(BulkInitiateResult(
                        booster_id=item.booster_id, success=False, error=error.detail
                    ))
                    continue

            # Auto-cancel stale PENDING/AWAITING_CONFIRMATION payments for the
            # same booster that overlap any of the same order IDs (same as single initiate).
            if item.order_ids:
                active_statuses = [PaymentStatus.PENDING, PaymentStatus.AWAITING_CONFIRMATION]
                stale_result = await db.execute(
                    select(BoosterPayment).where(
                        BoosterPayment.booster_id == item.booster_id,
                        BoosterPayment.status.in_(active_statuses),
                    )
                )
                stale_payments = stale_result.scalars().all()
                requested_ids = set(item.order_ids)
                for sp in stale_payments:
                    if sp.order_ids:
                        existing_ids = set(json.loads(sp.order_ids))
                        if existing_ids & requested_ids:
                            sp.status = PaymentStatus.CANCELLED
                            logger.info(
                                "Auto-cancelled stale payment %s (code=%s) for booster %s — "
                                "superseded by bulk payment for overlapping orders",
                                sp.id, sp.payment_code, item.booster_id,
                            )

            # Generate unique code
            code = generate_payment_code()
            while True:
                existing = await db.execute(
                    select(BoosterPayment).where(BoosterPayment.payment_code == code)
                )
                if not existing.scalar_one_or_none():
                    break
                code = generate_payment_code()

            payment = BoosterPayment(
                booster_id=item.booster_id,
                admin_id=admin.id,
                amount=item.amount,
                payment_code=code,
                notes=item.notes,
                order_ids=json.dumps(item.order_ids) if item.order_ids else None,
                status=PaymentStatus.PENDING,
            )
            db.add(payment)
            await db.flush()  # Populate payment.id before audit log references it

            await log_audit_event(
                db=db,
                action=AuditAction.PAYOUT_INITIATED,
                user=admin,
                resource_type="booster_payment",
                resource_id=str(payment.id),
                details={
                    "booster_id": str(booster.id),
                    "booster_name": booster.discord_username,
                    "amount": payment.amount,
                    "order_ids": item.order_ids or [],
                    "bulk": True,
                },
                ip_address=request.client.host if request.client else None,
            )

            # Discord DM for this booster
            if booster.discord_id:
                order_numbers = []
                if item.order_ids:
                    for oid in item.order_ids:
                        try:
                            order_result = await db.execute(
                                select(Order.order_number).where(Order.id == UUID(oid))
                            )
                            on = order_result.scalar_one_or_none()
                            if on:
                                order_numbers.append(on)
                        except ValueError:
                            pass
                background_tasks.add_task(
                    notify_bot_payment_initiated,
                    booster.discord_id,
                    payment.amount,
                    payment.payment_code,
                    order_numbers,
                    admin.discord_username,
                )

            results.append(BulkInitiateResult(
                booster_id=item.booster_id,
                booster_name=booster.discord_username,
                success=True,
                payment_id=payment.id,
                payment_code=payment.payment_code,
            ))
        except Exception as e:
            logger.error("Bulk initiation error for booster %s: %s", item.booster_id, e, exc_info=True)
            results.append(BulkInitiateResult(
                booster_id=item.booster_id, success=False, error="Internal error"
            ))

    await db.commit()

    return BulkInitiateResponse(results=results)


# === Booster Endpoints ===

@router.get("/my-payments", response_model=BoosterPaymentListResponse)
async def get_my_payments(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get the current booster's payments. Codes are NOT included."""
    if not (has_role(user, "booster") or has_role(user, "admin")):
        raise HTTPException(status_code=403, detail="Only boosters can view their payments")

    result = await db.execute(
        select(BoosterPayment)
        .options(selectinload(BoosterPayment.admin))
        .where(BoosterPayment.booster_id == user.id)
        .order_by(BoosterPayment.created_at.desc())
    )
    payments = result.scalars().all()

    # Update expired payments
    for p in payments:
        if p.is_expired and p.status not in [PaymentStatus.CONFIRMED, PaymentStatus.CANCELLED, PaymentStatus.EXPIRED]:
            p.expire()
    await db.commit()

    pending = [
        BoosterPaymentResponse(
            id=p.id,
            amount=p.amount,
            status=p.status.value,
            admin_name=p.admin.discord_username if p.admin else "Unknown",
            created_at=p.created_at,
            sent_at=p.sent_at,
            confirmed_at=p.confirmed_at,
            expires_at=p.expires_at,
            is_expired=p.is_expired
        )
        for p in payments
        if p.status in [PaymentStatus.PENDING, PaymentStatus.AWAITING_CONFIRMATION]
    ]

    confirmed = [
        BoosterPaymentResponse(
            id=p.id,
            amount=p.amount,
            status=p.status.value,
            admin_name=p.admin.discord_username if p.admin else "Unknown",
            created_at=p.created_at,
            sent_at=p.sent_at,
            confirmed_at=p.confirmed_at,
            expires_at=p.expires_at,
            is_expired=False
        )
        for p in payments
        if p.status == PaymentStatus.CONFIRMED
    ]

    total_earned = sum(p.amount for p in payments if p.status == PaymentStatus.CONFIRMED)

    return BoosterPaymentListResponse(
        pending=pending,
        confirmed=confirmed,
        total_earned=total_earned
    )


@router.get("/my-history", response_model=BoosterPaymentHistoryResponse)
async def get_my_history(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get paginated payout history with search, date filtering, and summary stats."""
    if not (has_role(user, "booster") or has_role(user, "admin")):
        raise HTTPException(status_code=403, detail="Only boosters can view their payments")

    base_filter = [BoosterPayment.booster_id == user.id]

    # Auto-expire stale codes
    expire_result = await db.execute(
        select(BoosterPayment).where(
            BoosterPayment.booster_id == user.id,
            BoosterPayment.status.in_([PaymentStatus.PENDING, PaymentStatus.AWAITING_CONFIRMATION]),
        )
    )
    for p in expire_result.scalars().all():
        if p.is_expired:
            p.expire()
    await db.flush()

    # Summary stats via SQL aggregation (always unfiltered)
    pending_statuses = [PaymentStatus.PENDING, PaymentStatus.AWAITING_CONFIRMATION]

    confirmed_agg = await db.execute(
        select(
            func.coalesce(func.sum(BoosterPayment.amount), 0),
            func.count(),
        ).where(
            BoosterPayment.booster_id == user.id,
            BoosterPayment.status == PaymentStatus.CONFIRMED,
        )
    )
    confirmed_gold, confirmed_count = confirmed_agg.one()

    pending_agg = await db.execute(
        select(
            func.coalesce(func.sum(BoosterPayment.amount), 0),
            func.count(),
        ).where(
            BoosterPayment.booster_id == user.id,
            BoosterPayment.status.in_(pending_statuses),
        )
    )
    pending_gold, pending_count = pending_agg.one()

    summary = PaymentSummary(
        total_confirmed_gold=int(confirmed_gold),
        total_pending_gold=int(pending_gold),
        confirmed_count=confirmed_count,
        pending_count=pending_count,
    )

    # Build filtered query
    filters = list(base_filter)
    if search:
        filters.append(BoosterPayment.payment_code.ilike(f"{search.strip().upper()}%"))
    if from_date:
        try:
            from_dt = datetime.fromisoformat(from_date)
            filters.append(BoosterPayment.created_at >= from_dt)
        except ValueError:
            pass
    if to_date:
        try:
            to_dt = datetime.fromisoformat(to_date)
            # Include the entire end date
            to_dt = to_dt.replace(hour=23, minute=59, second=59)
            filters.append(BoosterPayment.created_at <= to_dt)
        except ValueError:
            pass

    # Count
    count_result = await db.execute(
        select(func.count()).select_from(BoosterPayment).where(*filters)
    )
    total = count_result.scalar() or 0

    # Paginated query
    result = await db.execute(
        select(BoosterPayment)
        .options(selectinload(BoosterPayment.admin))
        .where(*filters)
        .order_by(BoosterPayment.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    payments = result.scalars().all()

    await db.commit()

    return BoosterPaymentHistoryResponse(
        payments=[
            BoosterPaymentHistoryItem(
                id=p.id,
                amount=p.amount,
                status=p.status.value,
                admin_name=p.admin.discord_username if p.admin else "Unknown",
                payment_code=p.payment_code if p.status == PaymentStatus.CONFIRMED else None,
                created_at=p.created_at,
                sent_at=p.sent_at,
                confirmed_at=p.confirmed_at,
                expires_at=p.expires_at,
                is_expired=p.is_expired,
            )
            for p in payments
        ],
        total=total,
        summary=summary,
    )


async def notify_bot_payment_initiated(
    booster_discord_id: str,
    amount: int,
    payment_code: str,
    order_numbers: list[str],
    admin_name: str,
):
    """Notify bot that an admin initiated a payout for a booster."""
    try:
        async with httpx.AsyncClient() as client:
            await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/payment-initiated",
                json={
                    "booster_discord_id": booster_discord_id,
                    "amount": amount,
                    "payment_code": payment_code,
                    "order_numbers": order_numbers,
                    "admin_name": admin_name,
                },
                headers={"X-Bot-Key": get_settings().bot_api_key},
                timeout=10.0,
            )
            logger.info("Notified bot of payment initiation: %s", payment_code)
    except httpx.HTTPError as e:
        logger.warning("Failed to notify bot of payment initiation %s: %s", payment_code, e)


async def notify_bot_payment_confirmed(
    booster_discord_id: str,
    amount: int,
    order_numbers: list[str],
    payment_code: str
):
    """Notify bot that a booster confirmed payment receipt."""
    try:
        async with httpx.AsyncClient() as client:
            await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/payment-confirmed",
                json={
                    "booster_discord_id": booster_discord_id,
                    "amount": amount,
                    "order_numbers": order_numbers,
                    "payment_code": payment_code
                },
                headers={"X-Bot-Key": get_settings().bot_api_key},
                timeout=10.0
            )
            logger.info("Notified bot of payment confirmation: %s", payment_code)
    except httpx.HTTPError as e:
        logger.warning("Failed to notify bot of payment confirmation %s: %s", payment_code, e)


async def notify_bot_payment_confirmed_admin(
    admin_discord_id: str,
    booster_name: str,
    amount: int,
    payment_code: str,
    orders_updated: int,
):
    """Notify the initiating admin via bot DM that a booster confirmed payout receipt."""
    try:
        async with httpx.AsyncClient() as client:
            await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/payout-confirmed-admin",
                json={
                    "admin_discord_id": admin_discord_id,
                    "booster_name": booster_name,
                    "amount": amount,
                    "payment_code": payment_code,
                    "orders_updated": orders_updated,
                },
                headers={"X-Bot-Key": get_settings().bot_api_key},
                timeout=10.0,
            )
            logger.info("Notified admin of payment confirmation: %s", payment_code)
    except httpx.HTTPError as e:
        logger.warning("Failed to notify admin of payment confirmation %s: %s", payment_code, e)


async def notify_bot_payment_flagged(
    admin_discord_id: str,
    booster_name: str,
    amount: int,
    payment_code: str,
    reason: str,
):
    """Notify the admin via bot DM that a booster flagged a payment amount."""
    try:
        async with httpx.AsyncClient() as client:
            await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/payment-flagged",
                json={
                    "admin_discord_id": admin_discord_id,
                    "booster_name": booster_name,
                    "amount": amount,
                    "payment_code": payment_code,
                    "reason": reason,
                },
                headers={"X-Bot-Key": get_settings().bot_api_key},
                timeout=10.0,
            )
            logger.info("Notified admin of flagged payment: %s", payment_code)
    except httpx.HTTPError as e:
        logger.warning("Failed to notify admin of flagged payment %s: %s", payment_code, e)


@router.post("/{payment_id}/flag-amount")
async def flag_payment_amount(
    payment_id: UUID,
    data: FlagPaymentRequest,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    _rl=Depends(rate_limit_payment_mutations),
):
    """Flag a payment amount as incorrect. Only the booster can flag their own sent payment."""
    result = await db.execute(
        select(BoosterPayment)
        .options(selectinload(BoosterPayment.admin))
        .where(BoosterPayment.id == payment_id)
    )
    payment = result.scalar_one_or_none()

    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")

    if payment.booster_id != user.id:
        raise HTTPException(status_code=403, detail="This payment is not yours")

    if payment.status != PaymentStatus.AWAITING_CONFIRMATION:
        raise HTTPException(
            status_code=400,
            detail=f"Can only flag payments in awaiting_confirmation status, current: {payment.status.value}"
        )

    # Prevent double-flagging: check if already flagged
    existing_flag = await db.execute(
        select(func.count()).select_from(
            select(AuditLog).where(
                AuditLog.action == AuditAction.PAYOUT_AMOUNT_FLAGGED,
                AuditLog.resource_id == str(payment.id),
            ).subquery()
        )
    )
    if (existing_flag.scalar() or 0) > 0:
        raise HTTPException(status_code=400, detail="Payment has already been flagged")

    await log_audit_event(
        db=db,
        action=AuditAction.PAYOUT_AMOUNT_FLAGGED,
        user=user,
        resource_type="booster_payment",
        resource_id=str(payment.id),
        details={
            "amount": payment.amount,
            "reason": data.reason,
            "booster_name": user.discord_username or "Unknown",
        },
    )

    await db.commit()

    if payment.admin and payment.admin.discord_id:
        background_tasks.add_task(
            notify_bot_payment_flagged,
            payment.admin.discord_id,
            user.discord_username or "Unknown Booster",
            payment.amount,
            payment.payment_code,
            data.reason,
        )

    return {
        "message": "Payment flagged for review",
        "payment_id": str(payment.id),
    }


async def _locked_payout_rows(
    db: AsyncSession, booster_id: UUID, amount: int, order_ids: list[str],
) -> list[tuple[OrderBooster, str]]:
    """Lock the entire batch in deterministic order before changing any balances."""
    try:
        if not isinstance(order_ids, list) or not all(isinstance(v, str) for v in order_ids):
            raise ValueError
        ids = [UUID(v) for v in order_ids]
    except (ValueError, TypeError):
        raise HTTPException(422, "Invalid payment order identifiers")
    if not ids or len(ids) != len(set(ids)):
        raise HTTPException(422, "Payment must cover distinct orders")

    result = await db.execute(
        select(OrderBooster, Order.order_number)
        .join(Order, Order.id == OrderBooster.order_id)
        .where(
            Order.id.in_(ids),
            Order.status == OrderStatus.COMPLETED,
            OrderBooster.booster_id == booster_id,
            OrderBooster.status == OrderBoosterStatus.COMPLETED,
            OrderBooster.payment_status == OrderPaymentStatus.UNPAID,
            OrderBooster.payout_amount > 0,
        )
        .order_by(OrderBooster.order_id)
        .with_for_update(of=OrderBooster)
        .execution_options(populate_existing=True)
    )
    rows = result.all()
    if len(rows) != len(ids) or sum(ob.payout_amount for ob, _ in rows) != amount:
        raise HTTPException(409, "Payment no longer matches unpaid completed participations")
    return rows


async def _process_payment_confirmation(
    payment: BoosterPayment,
    user: User,
    db: AsyncSession,
    *,
    audit_extra: dict | None = None,
) -> tuple[list[str], int]:
    """Shared confirmation logic: create PAYOUT transactions, update OrderBooster, audit log.

    Returns (order_numbers, orders_updated). Does NOT commit — caller owns the commit.
    """
    order_numbers: list[str] = []
    # Unallocated (manual) payments have no order IDs. Never infer allocations.
    if payment.order_ids is not None:
        try:
            order_ids = json.loads(payment.order_ids)
        except (json.JSONDecodeError, TypeError):
            raise HTTPException(422, "Invalid payment order list")
        rows = await _locked_payout_rows(db, payment.booster_id, payment.amount, order_ids)
        for ob, number in rows:
            order_numbers.append(number)
            db.add(Transaction(
                order_id=ob.order_id,
                gold_amount=ob.payout_amount,
                type=TransactionType.PAYOUT,
                payment_method=PaymentMethod.TRADE,
                character_received="Booster Payout",
                realm_received="N/A",
                notes=f"Booster payment {payment.id} / participation {ob.id}",
            ))
            ob.payment_status = OrderPaymentStatus.PAID

    details = {
        "amount": payment.amount,
        "orders_updated": len(order_numbers),
        "payment_code": payment.payment_code,
    }
    if audit_extra:
        details.update(audit_extra)

    await log_audit_event(
        db=db,
        action=AuditAction.PAYOUT_CONFIRMED,
        user=user,
        resource_type="booster_payment",
        resource_id=str(payment.id),
        details=details,
    )

    return order_numbers, len(order_numbers)


@router.post("/confirm", response_model=dict)
async def confirm_payment(
    data: ConfirmPaymentRequest,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    _rl=Depends(rate_limit_payment_mutations),
):
    """
    Confirm payment receipt using the payment code.
    Only the booster the payment is for can confirm it.
    """
    code = data.payment_code.strip().upper()

    result = await db.execute(
        select(BoosterPayment)
        .options(selectinload(BoosterPayment.admin), selectinload(BoosterPayment.booster))
        .where(BoosterPayment.payment_code == code)
        .with_for_update()
    )
    payment = result.scalar_one_or_none()

    if not payment:
        raise HTTPException(status_code=404, detail="Invalid payment code")

    if payment.booster_id != user.id:
        raise HTTPException(status_code=403, detail="This payment code is not for you")

    # Check expiry before model validation (expire needs special handling: commit + raise)
    if payment.is_expired:
        payment.expire()
        await db.commit()
        raise HTTPException(status_code=400, detail="Payment code has expired")

    # Model validates transition (only AWAITING_CONFIRMATION -> CONFIRMED is allowed)
    try:
        payment.confirm()
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Payment cannot be confirmed from {payment.status.value} status")

    order_numbers, orders_updated = await _process_payment_confirmation(payment, user, db)
    await db.commit()

    if user.discord_id:
        background_tasks.add_task(
            notify_bot_payment_confirmed,
            user.discord_id,
            payment.amount,
            order_numbers,
            payment.payment_code
        )

    if payment.admin and payment.admin.discord_id:
        background_tasks.add_task(
            notify_bot_payment_confirmed_admin,
            payment.admin.discord_id,
            user.discord_username or "Unknown Booster",
            payment.amount,
            payment.payment_code,
            orders_updated,
        )

    return {
        "message": "Payment confirmed successfully",
        "amount": payment.amount,
        "confirmed_at": payment.confirmed_at.isoformat(),
        "orders_updated": orders_updated
    }


# === Bot Endpoints (for Discord integration) ===

@router.post("/bot/confirm")
async def bot_confirm_payment(
    discord_id: str,
    payment_code: str,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(_verify_bot_key),
):
    """
    Confirm payment via Discord bot.
    Bot sends user's Discord ID and the code they provided.
    """
    result = await db.execute(
        select(User).where(User.discord_id == discord_id)
    )
    user = result.scalar_one_or_none()

    if not user:
        return {"success": False, "error": "Invalid request"}

    code = payment_code.strip().upper()

    result = await db.execute(
        select(BoosterPayment)
        .options(selectinload(BoosterPayment.admin))
        .where(BoosterPayment.payment_code == code)
        .with_for_update()
    )
    payment = result.scalar_one_or_none()

    if not payment:
        return {"success": False, "error": "Invalid request"}

    if payment.booster_id != user.id:
        return {"success": False, "error": "Invalid request"}

    # Check expiry
    if payment.is_expired and payment.status not in [PaymentStatus.CONFIRMED, PaymentStatus.CANCELLED, PaymentStatus.EXPIRED]:
        payment.expire()
        await db.commit()
        return {"success": False, "error": "Invalid request"}

    # Model validates transition
    try:
        payment.confirm()
    except ValueError:
        return {"success": False, "error": "Invalid request"}

    order_numbers, orders_updated = await _process_payment_confirmation(
        payment, user, db, audit_extra={"via": "discord_bot"},
    )
    await db.commit()

    if payment.admin and payment.admin.discord_id:
        background_tasks.add_task(
            notify_bot_payment_confirmed_admin,
            payment.admin.discord_id,
            user.discord_username or "Unknown Booster",
            payment.amount,
            payment.payment_code,
            orders_updated,
        )

    # Check if all payments for the related orders are confirmed
    # order_ids is text (JSON array string), so use LIKE matching
    all_confirmed = False
    if payment.order_ids:
        # Parse order IDs from the JSON text
        import json as _json
        try:
            oid_list = _json.loads(payment.order_ids) if isinstance(payment.order_ids, str) else payment.order_ids
        except Exception:
            oid_list = []
        if oid_list:
            conditions = [BoosterPayment.order_ids.like(f"%{oid}%") for oid in oid_list]
            pending_result = await db.execute(
                select(func.count(BoosterPayment.id))
                .where(or_(*conditions))
                .where(BoosterPayment.status.notin_([PaymentStatus.CONFIRMED, PaymentStatus.CANCELLED, PaymentStatus.EXPIRED]))
            )
            remaining = pending_result.scalar() or 0
            all_confirmed = remaining == 0

    return {
        "success": True,
        "message": "Payment confirmed!",
        "amount": payment.amount,
        "orders_updated": orders_updated,
        "all_confirmed": all_confirmed,
    }


@router.get("/bot/all-paid/{order_number}")
async def bot_check_all_paid(
    order_number: str,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(_verify_bot_key),
):
    """Check if all payouts for an order are confirmed. Used by bot to auto-delete stale tickets."""
    from app.models.order import Order
    result = await db.execute(
        select(Order).where(Order.order_number == order_number.upper())
    )
    order = result.scalar_one_or_none()
    if not order:
        return {"all_paid": False}

    # order_ids is stored as text (JSON array string), use LIKE for matching
    order_id_str = str(order.id)
    pending = await db.execute(
        select(func.count(BoosterPayment.id))
        .where(BoosterPayment.order_ids.like(f"%{order_id_str}%"))
        .where(BoosterPayment.status.notin_([PaymentStatus.CONFIRMED, PaymentStatus.CANCELLED, PaymentStatus.EXPIRED]))
    )
    remaining = pending.scalar() or 0

    # Also check: has at least one payment been confirmed for this order?
    confirmed = await db.execute(
        select(func.count(BoosterPayment.id))
        .where(BoosterPayment.order_ids.like(f"%{order_id_str}%"))
        .where(BoosterPayment.status == PaymentStatus.CONFIRMED)
    )
    has_confirmed = (confirmed.scalar() or 0) > 0

    return {"all_paid": remaining == 0 and has_confirmed}


@router.get("/bot/pending/{discord_id}")
async def bot_get_pending_payments(
    discord_id: str,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(_verify_bot_key),
):
    """Get pending payments for a booster (for Discord bot notifications)."""
    # Find user
    result = await db.execute(
        select(User).where(User.discord_id == discord_id)
    )
    user = result.scalar_one_or_none()

    if not user:
        return {"pending": []}

    # Get pending payments
    result = await db.execute(
        select(BoosterPayment)
        .where(
            BoosterPayment.booster_id == user.id,
            BoosterPayment.status.in_([PaymentStatus.PENDING, PaymentStatus.AWAITING_CONFIRMATION])
        )
        .order_by(BoosterPayment.created_at.desc())
    )
    payments = result.scalars().all()

    return {
        "pending": [
            {
                "id": str(p.id),
                "amount": p.amount,
                "status": p.status.value,
                "created_at": p.created_at.isoformat(),
                "expires_at": p.expires_at.isoformat()
            }
            for p in payments
            if not p.is_expired
        ]
    }
