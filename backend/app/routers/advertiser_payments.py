"""Advertiser payment endpoints with secure code verification."""
import json
from typing import Sequence
from uuid import UUID
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from sqlalchemy.orm import selectinload
import logging
import secrets
from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger(__name__)

from app.database import get_db
from app.middleware import rate_limit_payment_mutations
from app.services.auth import get_current_user, get_admin_user, get_advertiser_or_admin, has_role
from app.permissions import require_permission, MANAGE_PAYMENTS
from app.models.user import User, UserRole
from app.models.advertiser_payment import AdvertiserPayment, AdvertiserPaymentStatus, generate_payment_code
from app.models.order import Order
from app.models.notification import NotificationType
from app.models.transaction import Transaction, TransactionType, PaymentMethod
from app.services.notification_service import notify_person, send_discord_notification

router = APIRouter(
    prefix="/advertiser-payments",
    tags=["Advertiser Payments"],
)


# === Schemas ===

class InitiatePaymentRequest(BaseModel):
    model_config = ConfigDict()  # strict=True removed: FastAPI validate_python rejects string-to-UUID coercion in strict mode

    advertiser_id: UUID
    amount: int = Field(..., gt=0, le=999_999_999)
    notes: str | None = None
    order_ids: list[str] | None = None


class InitiatePaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    advertiser_id: UUID
    advertiser_name: str
    amount: int
    payment_code: str
    status: str
    expires_at: datetime
    created_at: datetime


class PaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    advertiser_id: UUID
    advertiser_name: str
    admin_id: UUID
    admin_name: str
    amount: int
    status: str
    created_at: datetime
    sent_at: datetime | None
    confirmed_at: datetime | None
    expires_at: datetime
    notes: str | None


class AdvertiserPaymentResponse(BaseModel):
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


class PaymentListResponse(BaseModel):
    payments: list[PaymentResponse]
    total: int


class AdvertiserPaymentListResponse(BaseModel):
    pending: list[AdvertiserPaymentResponse]
    confirmed: list[AdvertiserPaymentResponse]
    total_earned: int


class BulkInitiateResult(BaseModel):
    advertiser_id: UUID
    advertiser_name: str | None = None
    success: bool
    payment_id: UUID | None = None
    payment_code: str | None = None
    error: str | None = None


class BulkInitiateRequest(BaseModel):
    items: list[InitiatePaymentRequest] = Field(max_length=20)


class BulkInitiateResponse(BaseModel):
    results: list[BulkInitiateResult]


# === Admin Endpoints ===

# What an advertiser was told of. One that ran out does not have to be cancelled for them.
STARTED = (AdvertiserPaymentStatus.PENDING.value, AdvertiserPaymentStatus.AWAITING_CONFIRMATION.value)


async def _tell_started(
    db: AsyncSession, advertiser: User, amount: int, tasks: BackgroundTasks, replaced: Sequence[int] = (),
) -> None:
    """After the commit. Without the code: it proves that the gold arrived, and only the admin who sends it gives it.

    `replaced` are the payouts that this one takes the place of: they had been told of them.
    """
    others = " and ".join(f"{gold:,}g" for gold in replaced)
    instead = f", in place of the one{'s' if len(replaced) > 1 else ''} of {others}" if replaced else ""
    await notify_person(
        db, advertiser, NotificationType.PAYMENT_RECEIVED, "Payout Replaced" if replaced else "Payout Started",
        f"An admin has started a payout of {amount:,}g for you{instead}. "
        "They give you its code: write it in Payments once you have the gold.",
        tasks, status="payout_started", url="/advertiser/earnings",
    )


@router.post("/initiate", response_model=InitiatePaymentResponse)
async def initiate_payment(
    data: InitiatePaymentRequest,
    background_tasks: BackgroundTasks,
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db),
    _rl=Depends(rate_limit_payment_mutations),
):
    """Initiate a payment to an advertiser. Generates a secure payment code."""
    result = await db.execute(select(User).where(User.id == data.advertiser_id))
    advertiser = result.scalar_one_or_none()

    if not advertiser:
        raise HTTPException(status_code=404, detail="Advertiser not found")

    # Check if user has advertiser role OR has orders as advertiser (allowing boosters who also advertise)
    if not (has_role(advertiser, "advertiser") or has_role(advertiser, "admin") or has_role(advertiser, "booster")):
        # Check if they have any orders as advertiser
        order_check = await db.execute(
            select(Order.id).where(Order.advertiser_id == advertiser.id).limit(1)
        )
        if not order_check.scalar_one_or_none():
            raise HTTPException(status_code=400, detail="User has no advertiser earnings")

    code = generate_payment_code()
    while True:
        existing = await db.execute(
            select(AdvertiserPayment).where(AdvertiserPayment.payment_code == code)
        )
        if not existing.scalar_one_or_none():
            break
        code = generate_payment_code()

    payment = AdvertiserPayment(
        advertiser_id=data.advertiser_id,
        admin_id=admin.id,
        amount=data.amount,
        payment_code=code,
        notes=data.notes,
        order_ids=json.dumps(data.order_ids) if data.order_ids else None,
        status=AdvertiserPaymentStatus.PENDING.value
    )

    db.add(payment)
    await db.commit()
    await db.refresh(payment)
    await _tell_started(db, advertiser, payment.amount, background_tasks)

    return InitiatePaymentResponse(
        id=payment.id,
        advertiser_id=payment.advertiser_id,
        advertiser_name=advertiser.discord_username,
        amount=payment.amount,
        payment_code=payment.payment_code,
        status=payment.status,
        expires_at=payment.expires_at,
        created_at=payment.created_at
    )


@router.post("/{payment_id}/mark-sent")
async def mark_payment_sent(
    payment_id: UUID,
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db),
    _rl=Depends(rate_limit_payment_mutations),
):
    """Mark a payment as sent."""
    result = await db.execute(
        select(AdvertiserPayment)
        .options(selectinload(AdvertiserPayment.advertiser))
        .where(AdvertiserPayment.id == payment_id)
    )
    payment = result.scalar_one_or_none()

    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")

    if payment.status != AdvertiserPaymentStatus.PENDING.value:
        raise HTTPException(status_code=400, detail=f"Payment is already {payment.status}")

    if payment.is_expired:
        payment.expire()
        await db.commit()
        raise HTTPException(status_code=400, detail="Payment code has expired")

    payment.mark_as_sent()
    await db.commit()

    return {
        "message": "Payment marked as sent",
        "status": payment.status,
        "awaiting_confirmation_from": payment.advertiser.discord_username
    }


@router.get("/{payment_id}/code")
async def get_payment_code(
    payment_id: UUID,
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db)
):
    """Get the payment code. Only the initiating admin can view it."""
    result = await db.execute(
        select(AdvertiserPayment).where(AdvertiserPayment.id == payment_id)
    )
    payment = result.scalar_one_or_none()

    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")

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
    background_tasks: BackgroundTasks,
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db),
    _rl=Depends(rate_limit_payment_mutations),
):
    """Cancel a pending payment. If the advertiser knew of it, they hear it."""
    # Locked: two admins can cancel it at once, and the advertiser hears it once. Or they confirm it at that moment.
    result = await db.execute(
        select(AdvertiserPayment).options(selectinload(AdvertiserPayment.advertiser))
        .where(AdvertiserPayment.id == payment_id).with_for_update()
    )
    payment = result.scalar_one_or_none()

    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")

    if payment.status == AdvertiserPaymentStatus.CONFIRMED.value:
        raise HTTPException(status_code=400, detail="Cannot cancel a confirmed payment")

    was_started = payment.status in STARTED and not payment.is_expired
    payment.cancel()
    await db.commit()
    if was_started:
        await notify_person(
            db, payment.advertiser, NotificationType.PAYMENT_RECEIVED, "Payout Cancelled",
            f"The payout of {payment.amount:,}g that an admin had started for you was cancelled. Its code does not work any more.",
            background_tasks, status="payout_cancelled", url="/advertiser/earnings",
        )

    return {"message": "Payment cancelled", "status": payment.status}


@router.get("", response_model=PaymentListResponse)
async def list_payments(
    status: AdvertiserPaymentStatus | None = None,
    advertiser_id: UUID | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db)
):
    """List all advertiser payments (admin only)."""
    query = select(AdvertiserPayment).options(
        selectinload(AdvertiserPayment.advertiser),
        selectinload(AdvertiserPayment.admin)
    )

    if status:
        query = query.where(AdvertiserPayment.status == status)
    if advertiser_id:
        query = query.where(AdvertiserPayment.advertiser_id == advertiser_id)

    count_query = select(func.count()).select_from(AdvertiserPayment)
    if status:
        count_query = count_query.where(AdvertiserPayment.status == status)
    if advertiser_id:
        count_query = count_query.where(AdvertiserPayment.advertiser_id == advertiser_id)

    count_result = await db.execute(count_query)
    total = count_result.scalar() or 0

    query = query.order_by(AdvertiserPayment.created_at.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    payments = result.scalars().all()

    return PaymentListResponse(
        payments=[
            PaymentResponse(
                id=p.id,
                advertiser_id=p.advertiser_id,
                advertiser_name=p.advertiser.discord_username if p.advertiser else "Unknown",
                admin_id=p.admin_id,
                admin_name=p.admin.discord_username if p.admin else "Unknown",
                amount=p.amount,
                status=p.status,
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
    background_tasks: BackgroundTasks,
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db),
    _rl=Depends(rate_limit_payment_mutations),
):
    """Initiate multiple advertiser payments at once. Each item succeeds or fails independently."""
    results: list[BulkInitiateResult] = []
    started: list[tuple[User, int, list[int]]] = []

    for item in data.items:
        try:
            # Verify advertiser
            adv_result = await db.execute(select(User).where(User.id == item.advertiser_id))
            advertiser = adv_result.scalar_one_or_none()

            if not advertiser:
                results.append(BulkInitiateResult(
                    advertiser_id=item.advertiser_id, success=False, error="Advertiser not found"
                ))
                continue

            # Auto-cancel stale overlapping payments
            replaced = []
            if item.order_ids:
                # Locked, as in cancel_payment: one that they confirm at this moment is not replaced.
                stale_result = await db.execute(
                    select(AdvertiserPayment).where(
                        AdvertiserPayment.advertiser_id == item.advertiser_id,
                        AdvertiserPayment.status.in_(STARTED),
                    ).order_by(AdvertiserPayment.created_at).with_for_update().execution_options(populate_existing=True)
                )
                stale_payments = stale_result.scalars().all()
                requested_ids = set(item.order_ids)
                for sp in stale_payments:
                    if sp.order_ids:
                        existing_ids = set(json.loads(sp.order_ids))
                        if existing_ids & requested_ids:
                            if not sp.is_expired:
                                replaced.append(sp.amount)
                            sp.cancel()
                            logger.info(
                                "Auto-cancelled stale advertiser payment %s (code=%s) — "
                                "superseded by bulk payment for overlapping orders",
                                sp.id, sp.payment_code,
                            )

            # Generate unique code
            code = generate_payment_code()
            while True:
                existing = await db.execute(
                    select(AdvertiserPayment).where(AdvertiserPayment.payment_code == code)
                )
                if not existing.scalar_one_or_none():
                    break
                code = generate_payment_code()

            payment = AdvertiserPayment(
                advertiser_id=item.advertiser_id,
                admin_id=admin.id,
                amount=item.amount,
                payment_code=code,
                notes=item.notes,
                order_ids=json.dumps(item.order_ids) if item.order_ids else None,
                status=AdvertiserPaymentStatus.PENDING.value,
            )
            db.add(payment)
            await db.flush()

            results.append(BulkInitiateResult(
                advertiser_id=item.advertiser_id,
                advertiser_name=advertiser.discord_username,
                success=True,
                payment_id=payment.id,
                payment_code=payment.payment_code,
            ))
            started.append((advertiser, payment.amount, replaced))
        except Exception as e:
            logger.error("Bulk initiation error for advertiser %s: %s", item.advertiser_id, e, exc_info=True)
            results.append(BulkInitiateResult(
                advertiser_id=item.advertiser_id, success=False, error="Internal error"
            ))

    await db.commit()
    for advertiser, amount, replaced in started:
        await _tell_started(db, advertiser, amount, background_tasks, replaced)

    return BulkInitiateResponse(results=results)


# === Advertiser Endpoints ===

@router.get("/my-payments", response_model=AdvertiserPaymentListResponse)
async def get_my_payments(
    user: User = Depends(get_advertiser_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Get the current advertiser's payments."""
    result = await db.execute(
        select(AdvertiserPayment)
        .options(selectinload(AdvertiserPayment.admin))
        .where(AdvertiserPayment.advertiser_id == user.id)
        .order_by(AdvertiserPayment.created_at.desc())
    )
    payments = result.scalars().all()

    for p in payments:
        if p.is_expired and p.status not in [AdvertiserPaymentStatus.CONFIRMED.value, AdvertiserPaymentStatus.CANCELLED.value, AdvertiserPaymentStatus.EXPIRED.value]:
            p.expire()
    await db.commit()

    pending = [
        AdvertiserPaymentResponse(
            id=p.id,
            amount=p.amount,
            status=p.status,
            admin_name=p.admin.discord_username if p.admin else "Unknown",
            created_at=p.created_at,
            sent_at=p.sent_at,
            confirmed_at=p.confirmed_at,
            expires_at=p.expires_at,
            is_expired=p.is_expired
        )
        for p in payments
        if p.status in [AdvertiserPaymentStatus.PENDING.value, AdvertiserPaymentStatus.AWAITING_CONFIRMATION.value]
    ]

    confirmed = [
        AdvertiserPaymentResponse(
            id=p.id,
            amount=p.amount,
            status=p.status,
            admin_name=p.admin.discord_username if p.admin else "Unknown",
            created_at=p.created_at,
            sent_at=p.sent_at,
            confirmed_at=p.confirmed_at,
            expires_at=p.expires_at,
            is_expired=False
        )
        for p in payments
        if p.status == AdvertiserPaymentStatus.CONFIRMED.value
    ]

    total_earned = sum(p.amount for p in payments if p.status == AdvertiserPaymentStatus.CONFIRMED.value)

    return AdvertiserPaymentListResponse(
        pending=pending,
        confirmed=confirmed,
        total_earned=total_earned
    )


@router.post("/confirm", response_model=dict)
async def confirm_payment(
    data: ConfirmPaymentRequest,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_advertiser_or_admin),
    db: AsyncSession = Depends(get_db),
    _rl=Depends(rate_limit_payment_mutations),
):
    """Confirm payment receipt using the payment code."""
    code = data.payment_code.strip().upper()

    result = await db.execute(
        select(AdvertiserPayment)
        .options(selectinload(AdvertiserPayment.admin), selectinload(AdvertiserPayment.advertiser))
        .where(AdvertiserPayment.payment_code == code)
        .with_for_update()
    )
    payment = result.scalar_one_or_none()

    if not payment:
        raise HTTPException(status_code=404, detail="Invalid payment code")

    if payment.advertiser_id != user.id:
        raise HTTPException(status_code=403, detail="This payment code is not for you")

    if payment.status == AdvertiserPaymentStatus.CONFIRMED.value:
        raise HTTPException(status_code=400, detail="Payment already confirmed")

    if payment.status == AdvertiserPaymentStatus.CANCELLED.value:
        raise HTTPException(status_code=400, detail="Payment was cancelled")

    if payment.status == AdvertiserPaymentStatus.EXPIRED.value or payment.is_expired:
        payment.expire()
        await db.commit()
        raise HTTPException(status_code=400, detail="Payment code has expired")

    payment.confirm()
    await db.commit()
    background_tasks.add_task(  # the page where they confirm it says it already
        send_discord_notification, discord_id=user.discord_id, title="Payout Confirmed", order_number=None,
        message=f"You confirmed your payout of {payment.amount:,}g. Thank you for advertising with Infinity Boost!",
        status="payout_confirmed", url="/advertiser/earnings",
    )

    return {
        "message": "Payment confirmed successfully",
        "amount": payment.amount,
        "confirmed_at": payment.confirmed_at.isoformat()
    }
