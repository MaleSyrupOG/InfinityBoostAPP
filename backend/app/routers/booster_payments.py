"""Booster payment endpoints with secure code verification."""
import logging
import json
from uuid import UUID
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, Query, BackgroundTasks, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import case, select, func, or_, and_
from sqlalchemy.orm import selectinload
from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger(__name__)

from app.database import get_db
from app.own_days import FirstDay, LastDay
from app.websocket import manager
from app.services.booster_payouts import (
    OWED, jobs_of, names_of, open_payout_filter, open_payouts, owed_places, paid_orders, payout_order_ids, payouts_to_send, reservations,
    what_it_pays, what_opens_it,
)
from app.middleware import rate_limit_payment_mutations, verify_bot_key, whose_address
from app.services.auth import ACCOUNT_IS_SUSPENDED, get_current_user, has_role
from app.permissions import (
    discord_admin, discord_permission, refuse_to_pay_oneself, require_permission, said_the_gold_that_pays_them, MANAGE_PAYMENTS,
)
from app.services.audit_service import log_audit_event
from app.services.bot_webhook import tell_bot
from app.services.gold_by_mail import MOST_OPENED, ForTheAddon, LeftOut, payouts_by_mail
from app.services.payout_notices import tell_payout_sent, who_has_the_gold
from app.models.audit import AuditAction, AuditLog
from app.models.user import User
from app.models.advertiser_payment import AdvertiserPayment
from app.models.booster_payment import BoosterPayment, PaymentStatus, generate_payment_code, _utc_now_naive
from app.models.order import Order, OrderBooster, PaymentStatus as OrderPaymentStatus
from app.models.raid import RaidRun
from app.models.transaction import Transaction, TransactionType, PaymentMethod
from app.wording import PAYOUT_STATES

router = APIRouter(
    prefix="/booster-payments",
    tags=["Booster Payments"],
)


# === Schemas ===

class InitiatePaymentRequest(BaseModel):
    model_config = ConfigDict()  # strict=True removed: FastAPI validate_python rejects string-to-UUID coercion in strict mode

    booster_id: UUID
    amount: int = Field(..., gt=0, le=999_999_999)
    notes: str | None = None
    # The orders that it pays, as many as fit in a request. Without them it is refused, with the reason
    order_ids: list[str] | None = Field(None, max_length=5000)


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


class PaidOrder(BaseModel):
    """What a payout pays, and what opens it: an order, or the raid run of some seats."""
    order_number: str
    order_id: UUID | None
    run_number: int | None
    confirmed_its_gold: bool = False  # as in UnpaidOrderInfo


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
    order_numbers: list[str]
    orders: list[PaidOrder]
    wrong_amount: str | None = None  # why the booster says that they got another one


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


class BoosterPaymentHistoryResponse(BaseModel):
    payments: list[BoosterPaymentHistoryItem]
    total: int


class UnpaidOrderInfo(BaseModel):
    """What is paid at once: an order, or a raid run with all of its seats."""
    order_ids: list[str]
    order_number: str  # or how the run is called: "RUN-12 (8 seats)"
    run_number: int | None
    payout_amount: int
    completed_at: datetime | None
    confirmed_its_gold: bool  # whoever gets it said that the order was paid: whoever pays looks at it


class PayoutQueueItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    booster_id: UUID
    booster_name: str
    booster_discord_id: str
    total_unpaid_gold: int
    order_count: int
    unpaid_orders: list[UnpaidOrderInfo]
    problem: str | None  # why whoever pays them has to look at their account first


class PayoutQueueResponse(BaseModel):
    queue: list[PayoutQueueItem]
    active_payments: list[PaymentResponse]


class BulkInitiateRequest(BaseModel):
    items: list[InitiatePaymentRequest] = Field(max_length=MOST_OPENED)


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

async def _public_payments(db: AsyncSession, payments: list[BoosterPayment]) -> list[PaymentResponse]:
    """Resolve the order numbers in one query. Payment codes stay private."""
    ids = {p.id: payout_order_ids(p) for p in payments}
    names = await names_of(db, (oid for values in ids.values() for oid in values))
    wrong = await _wrong_amounts(db, list(ids))
    said = await said_the_gold_that_pays_them(db, {(oid, p.booster_id) for p in payments for oid in ids[p.id]})
    return [
        PaymentResponse(
            id=p.id, booster_id=p.booster_id, booster_name=p.booster.discord_username,
            admin_id=p.admin_id, admin_name=p.admin.discord_username, amount=p.amount,
            status=PaymentStatus.EXPIRED.value if p.is_expired else p.status.value,
            created_at=p.created_at, sent_at=p.sent_at, confirmed_at=p.confirmed_at,
            expires_at=p.expires_at, notes=p.notes,
            order_numbers=what_it_pays([names.get(oid, ("Unknown", None)) for oid in ids[p.id]]),
            orders=what_opens_it({oid: names[oid] for oid in ids[p.id] if oid in names}, {oid for oid, who in said if who == p.booster_id}),
            wrong_amount=wrong.get(str(p.id)),
        )
        for p in payments
    ]


async def _new_code(db: AsyncSession) -> str:
    code = generate_payment_code()
    while await db.scalar(select(BoosterPayment.id).where(BoosterPayment.payment_code == code)):
        code = generate_payment_code()
    return code


async def _prepare_payment(
    db: AsyncSession, data: InitiatePaymentRequest, admin: User, request: Request,
    *, bulk: bool = False,
) -> tuple[BoosterPayment, User]:
    """The payment and who gets it.

    It pays the share that they have in each of its orders, whole: nobody gets more than they earned. An order goes in one
    payout of theirs.
    """
    booster = await db.get(User, data.booster_id)
    if not booster:
        raise HTTPException(404, "Booster not found")
    if not (has_role(booster, "booster") or has_role(booster, "admin")):
        raise HTTPException(400, "User is not a booster")
    refuse_to_pay_oneself(admin, booster.id)

    order_ids = []
    # Both endpoints take the same participation locks before checking existing
    # reservations. A competing request sees the winner after it commits.
    await _refuse_half_a_run(db, booster.id, data.order_ids or [])
    rows = await _locked_payout_rows(db, data.booster_id, data.amount, data.order_ids or [])
    reserved = reservations(await open_payouts(db, data.booster_id))
    for ob, number, _ in rows:
        if other := reserved.get((ob.booster_id, ob.order_id)):
            who = await db.get(User, other.admin_id)
            raise HTTPException(
                409, f"{who.discord_username} opened a payout of {number}: it already has a payout in progress. Open Active Payouts.",
            )
        order_ids.append(str(ob.order_id))

    payment = BoosterPayment(
        booster_id=booster.id, admin_id=admin.id, amount=data.amount,
        payment_code=await _new_code(db), notes=data.notes,
        order_ids=json.dumps(order_ids), status=PaymentStatus.PENDING,
    )
    db.add(payment)
    await db.flush()
    await log_audit_event(
        db=db, action=AuditAction.PAYOUT_INITIATED, user=admin,
        resource_type="booster_payment", resource_id=str(payment.id), resource_name=booster.discord_username,
        details={"booster_id": str(booster.id), "booster_name": booster.discord_username,
                 "amount": payment.amount, "order_ids": order_ids, "bulk": bulk},
        ip_address=whose_address(request),
    )
    return payment, booster


async def _refresh_payout_views(*discord_ids: str | None):
    """Refresh connected sessions after commit without broadcasting payment details.

    With their IDs, and not with their accounts: it can run after the answer, and what fails meanwhile forgets what was read of them.
    """
    for account_id in filter(None, set(discord_ids)):
        try:
            await manager.send_personal({"type": "payout_update", "data": {}}, account_id)
        except Exception:
            logger.warning("Payout refresh failed. Clients will refresh on their next poll.")


# Whose ticket hears that somebody was paid. A seat of a raid run has none
OF_A_TEAM = (Order.required_boosters > 1, Order.takes_a_booster)


async def tell_sent(
    db: AsyncSession, payment: BoosterPayment, tasks: BackgroundTasks, *admins: User, has_new_code: bool = False,
    went_out: datetime | None = None,
) -> None:
    """After the commit: the gold was sent, or its receipt has another code (has_new_code). The booster reads the code in Discord with the
    button that confirms it, which works from now on. While an admin only prepares the payout, just the web shows it. `admins`: whose
    pages have changed too. `went_out`: see who_has_the_gold."""
    tasks.add_task(_refresh_payout_views, payment.booster.discord_id, *(admin.discord_id for admin in admins))
    try:
        async with db.begin_nested():
            tickets = {"team_orders": list(await db.scalars(
                select(Order.order_number).where(*OF_A_TEAM, Order.id.in_(payout_order_ids(payment))).order_by(Order.order_number)))}
    except Exception:  # a whole team would read the code in its ticket, so it is in none
        logger.warning("Could not read which orders of a payout are of a team", exc_info=True)
        tickets = {"order_numbers": []}
    await tell_payout_sent(
        db, payment, payment.booster, tasks, webhook="payment-initiated", page=("/booster/earnings", "Earnings"), has_new_code=has_new_code,
        went_out=went_out, in_a_ticket=", and in the ticket of the order if it is still open",
        booster_discord_id=payment.booster.discord_id, payment_id=str(payment.id), **tickets,
    )


# Whoever it is not for reads the same as for a code that nobody has.
NO_PAYOUT = "No payout has this code. If an admin sent you a newer one, use that one"


def _why_not(payment: BoosterPayment) -> str | None:
    """Why a booster cannot confirm their payout, or say that its amount is wrong. None: they can."""
    if payment.is_expired or payment.status == PaymentStatus.EXPIRED:
        return "The code of this payout has expired. Ask an admin for a new one"
    return {
        PaymentStatus.PENDING: "The gold of this payout has not been sent yet. You will get a message when it is on its way",
        PaymentStatus.CANCELLED: "An admin cancelled this payout",
        PaymentStatus.CONFIRMED: "You have already confirmed this payout",
    }.get(payment.status)


@router.get("/queue", response_model=PayoutQueueResponse)
async def get_payout_queue(
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db)
):
    """Get payout queue: unpaid completed OrderBoosters aggregated per booster."""
    active = await open_payouts(db)
    theirs: dict[UUID, list[OrderBooster]] = {}
    for place in await owed_places(db, active):
        theirs.setdefault(place.booster_id, []).append(place)
    said = await said_the_gold_that_pays_them(db, {(place.order_id, place.booster_id) for places in theirs.values() for place in places})
    queue = []
    for booster_id, places in theirs.items():
        booster, jobs = places[0].booster, jobs_of(places)
        queue.append(PayoutQueueItem(
            booster_id=booster_id, booster_name=booster.discord_username, booster_discord_id=booster.discord_id,
            total_unpaid_gold=sum(one.gold for one in jobs), order_count=len(jobs), problem=ACCOUNT_IS_SUSPENDED if booster.is_banned else None,
            unpaid_orders=[UnpaidOrderInfo(
                order_ids=[str(place.order_id) for place in one.places], order_number=one.name, payout_amount=one.gold,
                run_number=run.number if (run := one.places[0].order.raid_run) else None,
                completed_at=one.places[0].completed_at, confirmed_its_gold=any((place.order_id, booster_id) in said for place in one.places),
            ) for one in jobs],
        ))
    return PayoutQueueResponse(queue=queue, active_payments=await _public_payments(db, active))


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
    payment, booster = await _prepare_payment(db, data, admin, request)
    await db.commit()
    background_tasks.add_task(_refresh_payout_views, admin.discord_id, booster.discord_id)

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
    background_tasks: BackgroundTasks,
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db),
    _rl=Depends(rate_limit_payment_mutations),
):
    """Mark a payment as sent. Booster must now confirm with the code."""
    result = await db.execute(
        select(BoosterPayment)
        .options(selectinload(BoosterPayment.booster))
        .where(BoosterPayment.id == payment_id)
        .with_for_update()
    )
    payment = result.scalar_one_or_none()

    if not payment:
        raise HTTPException(status_code=404, detail="Payout not found")
    refuse_to_pay_oneself(admin, payment.booster_id)

    if payment.is_expired:
        payment.expire()
        await db.commit()
        raise HTTPException(status_code=400, detail="Payout code has expired")

    await mark_sent(db, payment, admin, request)
    await db.commit()
    await tell_sent(db, payment, background_tasks, admin)

    return {
        "message": "Payout marked as sent",
        "status": payment.status.value,
        "awaiting_confirmation_from": payment.booster.discord_username
    }


async def mark_sent(db: AsyncSession, payment: BoosterPayment, admin: User, request: Request, **details) -> None:
    """The gold of a payout went out. The caller has locked it and seen that its code has not run out, and commits and tells it."""
    if payment.status == PaymentStatus.PENDING:
        if payment.order_ids is None:  # from before a payout had to name them
            raise HTTPException(
                409, "This payout does not say which orders it pays, so it cannot be sent. Cancel it and start it again from the Payout Queue",
            )
        await _locked_payout_rows(db, payment.booster_id, payment.amount, [str(i) for i in payout_order_ids(payment)])
    try:
        payment.mark_as_sent()
    except ValueError:
        raise HTTPException(status_code=400, detail=f"This payout cannot be marked as sent: it is {PAYOUT_STATES[payment.status.value]}")

    await log_audit_event(
        db=db,
        action=AuditAction.PAYOUT_SENT,
        user=admin,
        resource_type="booster_payment",
        resource_id=str(payment.id),
        resource_name=payment.booster.discord_username if payment.booster else None,
        details={
            "booster_name": payment.booster.discord_username if payment.booster else "Unknown",
            "amount": payment.amount,
            **details,
        },
        ip_address=whose_address(request),
    )


class OpenedMeanwhile(HTTPException):
    """Somebody opened a payout of the same orders at this moment. Asked again, it is seen from the beginning."""

    def __init__(self):
        super().__init__(409, "Somebody opened a payout of its orders at this moment. Paste the code again.")


async def mark_sent_late(db: AsyncSession, payment: BoosterPayment, admin: User, request: Request) -> list[BoosterPayment]:
    """The same for one whose code ran out while its gold was on its way: it gets another code, and its orders are not paid again. What
    somebody has only opened for the same orders since then is cancelled, and returned. The caller has locked it, and its booster first."""
    asked = set(payout_order_ids(payment))
    others = [one for one in await db.scalars(
        select(BoosterPayment).options(selectinload(BoosterPayment.admin)).where(
            BoosterPayment.booster_id == payment.booster_id, BoosterPayment.id != payment.id, open_payout_filter(),
        ).order_by(BoosterPayment.id).with_for_update(of=BoosterPayment)
    ) if asked & set(payout_order_ids(one))]
    if any(one.sent_at for one in others):
        raise HTTPException(409, "Its orders are in another payout that was sent since then")
    await _locked_payout_rows(db, payment.booster_id, payment.amount, [str(one) for one in asked])
    # Whoever opens a payout locks those places first. One that came while this waited for them is not in `others`
    known = {payment.id, *(one.id for one in others)}
    if any(one.id not in known and asked & set(payout_order_ids(one)) for one in await open_payouts(db, payment.booster_id)):
        raise OpenedMeanwhile
    for one in others:
        one.cancel()
        await log_audit_event(
            db=db, action=AuditAction.PAYOUT_CANCELLED, user=admin, resource_type="booster_payment", resource_id=str(one.id),
            resource_name=payment.booster.discord_username,
            details={"booster_name": payment.booster.discord_username, "amount": one.amount, "reason": "its_orders_were_paid_already"},
        )
    payment.status, payment.payment_code = PaymentStatus.PENDING, await _new_code(db)
    payment.expires_at = _utc_now_naive() + timedelta(hours=24)
    await mark_sent(db, payment, admin, request, new_code=True)
    return others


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
        raise HTTPException(status_code=404, detail="Payout not found")

    # Only the initiating admin can see the code
    if payment.admin_id != admin.id:
        raise HTTPException(status_code=403, detail="Only the initiating admin can view this code")

    if payment.status not in (PaymentStatus.PENDING, PaymentStatus.AWAITING_CONFIRMATION) or payment.is_expired:
        raise HTTPException(status_code=400, detail="Payout code is no longer active")

    return {
        "payment_code": payment.payment_code,
        "expires_at": payment.expires_at
    }


@router.post("/{payment_id}/renew-code")
async def renew_expired_code(
    payment_id: UUID,
    request: Request,
    background_tasks: BackgroundTasks,
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db),
    _rl=Depends(rate_limit_payment_mutations),
):
    """Replace only the expired receipt code. Never initiate another gold transfer."""
    payment = await db.scalar(
        select(BoosterPayment).options(selectinload(BoosterPayment.booster))
        .where(BoosterPayment.id == payment_id).with_for_update()
    )
    if not payment:
        raise HTTPException(404, "Payout not found")
    if payment.admin_id != admin.id:
        raise HTTPException(403, "Only the initiating admin can renew this code")
    refuse_to_pay_oneself(admin, payment.booster_id)
    if not payment.sent_at or not (payment.is_expired or payment.status == PaymentStatus.EXPIRED):
        raise HTTPException(409, "Only expired codes on sent payouts can be renewed")
    if payment.order_ids is not None:
        await _locked_payout_rows(db, payment.booster_id, payment.amount, [str(i) for i in payout_order_ids(payment)])
    previous = payment.status.value
    payment.status = PaymentStatus.AWAITING_CONFIRMATION
    payment.payment_code = await _new_code(db)
    payment.expires_at = _utc_now_naive() + timedelta(hours=24)
    await log_audit_event(
        db=db, action=AuditAction.OVERRIDE_STATUS, user=admin,
        resource_type="booster_payment", resource_id=str(payment.id), resource_name=payment.booster.discord_username,
        details={"reason": "expired_receipt_code_renewed", "previous_status": previous,
                 "new_status": payment.status.value, "amount": payment.amount},
        ip_address=whose_address(request),
    )
    await db.commit()
    await tell_sent(db, payment, background_tasks, admin, has_new_code=True)
    return {"payment_code": payment.payment_code, "expires_at": payment.expires_at}


@router.post("/{payment_id}/cancel")
async def cancel_payment(
    payment_id: UUID,
    request: Request,
    background_tasks: BackgroundTasks,
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db),
    _rl=Depends(rate_limit_payment_mutations),
):
    """Cancel a pending payment."""
    result = await db.execute(
        select(BoosterPayment)
        .options(selectinload(BoosterPayment.booster))
        .where(BoosterPayment.id == payment_id)
        .with_for_update()
    )
    payment = result.scalar_one_or_none()

    if not payment:
        raise HTTPException(status_code=404, detail="Payout not found")
    refuse_to_pay_oneself(admin, payment.booster_id)  # it would be owed to them again

    if payment.sent_at and payment.status in (PaymentStatus.AWAITING_CONFIRMATION, PaymentStatus.EXPIRED):
        raise HTTPException(409, "Gold already marked sent. Confirm receipt or renew the expired code.")
    try:
        payment.cancel()
    except ValueError:
        raise HTTPException(status_code=400, detail=f"This payout cannot be cancelled: it is {PAYOUT_STATES[payment.status.value]}")

    await log_audit_event(
        db=db,
        action=AuditAction.PAYOUT_CANCELLED,
        user=admin,
        resource_type="booster_payment",
        resource_id=str(payment.id),
        resource_name=payment.booster.discord_username if payment.booster else None,
        details={
            "booster_name": payment.booster.discord_username if payment.booster else "Unknown",
            "amount": payment.amount,
            "reason": "admin_cancelled",
        },
        ip_address=whose_address(request),
    )

    await db.commit()
    background_tasks.add_task(_refresh_payout_views, payment.booster.discord_id, admin.discord_id)

    return {"message": "Payout cancelled", "status": payment.status.value}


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
        if status == PaymentStatus.EXPIRED:
            query = query.where(or_(
                BoosterPayment.status == PaymentStatus.EXPIRED,
                and_(
                    BoosterPayment.status.in_([PaymentStatus.PENDING, PaymentStatus.AWAITING_CONFIRMATION]),
                    BoosterPayment.expires_at < _utc_now_naive(),
                ),
            ))
        else:
            query = query.where(BoosterPayment.status == status)
            if status in (PaymentStatus.PENDING, PaymentStatus.AWAITING_CONFIRMATION):
                query = query.where(BoosterPayment.expires_at >= _utc_now_naive())
    if booster_id:
        query = query.where(BoosterPayment.booster_id == booster_id)

    count_query = select(func.count()).select_from(query.subquery())
    count_result = await db.execute(count_query)
    total = count_result.scalar() or 0

    # Paginate
    query = query.order_by(BoosterPayment.created_at.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    payments = result.scalars().all()

    return PaymentListResponse(payments=await _public_payments(db, payments), total=total)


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
    return BulkInitiateResponse(results=await _open_each(db, data.items, admin, request, background_tasks))


async def _open_each(
    db: AsyncSession, items: list[InitiatePaymentRequest], admin: User, request: Request, background_tasks: BackgroundTasks,
) -> list[BulkInitiateResult]:
    """One by one, each one saved before the next: what fails stops none of the others."""
    results: list[BulkInitiateResult] = []
    there = set(await db.scalars(select(User.id).where(User.id.in_([item.booster_id for item in items]))))

    for item in items:
        if item.booster_id not in there:
            results.append(BulkInitiateResult(booster_id=item.booster_id, success=False, error="Booster not found"))
            continue
        try:
            # Release locks per item, so inverse batch order cannot deadlock.
            async with db.begin_nested():
                payment, booster = await _prepare_payment(db, item, admin, request, bulk=True)
            await db.commit()
        except HTTPException as error:
            results.append(BulkInitiateResult(
                booster_id=item.booster_id, success=False, error=error.detail,
            ))
        except Exception:
            await db.rollback()
            await db.refresh(admin)
            logger.error("Bulk initiation failed for booster %s", item.booster_id)
            results.append(BulkInitiateResult(
                booster_id=item.booster_id, success=False, error="Internal error",
            ))
        else:
            results.append(BulkInitiateResult(
                booster_id=item.booster_id, booster_name=booster.discord_username, success=True,
                payment_id=payment.id, payment_code=payment.payment_code,
            ))
            # Now, and not after the last one: if one of those fails, what was read before is no longer there.
            await _refresh_payout_views(booster.discord_id)

    if any(item.success for item in results):
        background_tasks.add_task(_refresh_payout_views, admin.discord_id)
    return results


# === Booster Endpoints ===

@router.get("/my-payments", response_model=BoosterPaymentListResponse)
async def get_my_payments(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get the current booster's payments. Codes are NOT included."""
    if not (has_role(user, "booster") or has_role(user, "admin")):
        raise HTTPException(status_code=403, detail="Only boosters can view their payouts")

    result = await db.execute(
        select(BoosterPayment)
        .options(selectinload(BoosterPayment.admin))
        .where(BoosterPayment.booster_id == user.id)
        .order_by(BoosterPayment.created_at.desc())
    )
    payments = result.scalars().all()

    pending = [
        BoosterPaymentResponse(
            id=p.id,
            amount=p.amount,
            status=PaymentStatus.EXPIRED.value if p.is_expired else p.status.value,
            admin_name=p.admin.discord_username if p.admin else "Unknown",
            created_at=p.created_at,
            sent_at=p.sent_at,
            confirmed_at=p.confirmed_at,
            expires_at=p.expires_at,
            is_expired=p.is_expired or p.status == PaymentStatus.EXPIRED
        )
        for p in payments
        if (p.status == PaymentStatus.PENDING and not p.is_expired)
        or p.status == PaymentStatus.AWAITING_CONFIRMATION
        or (p.status == PaymentStatus.EXPIRED and p.sent_at)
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
    from_date: FirstDay | None = None,
    to_date: LastDay | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get paginated payout history with search and date filtering: the ones that ended. What still waits is in /my-payments."""
    if not (has_role(user, "booster") or has_role(user, "admin")):
        raise HTTPException(status_code=403, detail="Only boosters can view their payouts")

    # The date that its row shows (MyPayouts.tsx): when it was confirmed, or its code ran out. Nobody writes down when one is cancelled
    shown = case(
        (BoosterPayment.status == PaymentStatus.CONFIRMED, func.coalesce(BoosterPayment.confirmed_at, BoosterPayment.created_at)),
        (BoosterPayment.status == PaymentStatus.CANCELLED, BoosterPayment.created_at),
        else_=BoosterPayment.expires_at,
    )
    filters = [BoosterPayment.booster_id == user.id, ~open_payout_filter()]
    if search:
        filters.append(BoosterPayment.payment_code.ilike(f"{search.strip().upper()}%"))
    if from_date:
        filters.append(shown >= from_date)
    if to_date:
        filters.append(shown < to_date)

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
        .order_by(shown.desc(), BoosterPayment.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    payments = result.scalars().all()

    return BoosterPaymentHistoryResponse(
        payments=[
            BoosterPaymentHistoryItem(
                id=p.id,
                amount=p.amount,
                status=PaymentStatus.EXPIRED.value if p.is_expired else p.status.value,
                admin_name=p.admin.discord_username if p.admin else "Unknown",
                payment_code=p.payment_code if p.status == PaymentStatus.CONFIRMED else None,
                created_at=p.created_at,
                sent_at=p.sent_at,
                confirmed_at=p.confirmed_at,
                expires_at=p.expires_at,
                is_expired=p.is_expired or p.status == PaymentStatus.EXPIRED,
            )
            for p in payments
        ],
        total=total,
    )


async def notify_bot_payment_confirmed(
    booster_discord_id: str,
    amount: int,
    order_numbers: list[str],
    payment_code: str,
    team_orders: list[str],
):
    """Notify bot that a booster confirmed payment receipt."""
    await tell_bot("payment-confirmed", {
        "booster_discord_id": booster_discord_id,
        "amount": amount,
        "order_numbers": order_numbers,
        "payment_code": payment_code,
        "team_orders": team_orders,
    })


async def notify_bot_payment_confirmed_admin(
    admin_discord_id: str,
    booster_name: str,
    amount: int,
    payment_code: str,
    orders_updated: int,
):
    """Notify the initiating admin via bot DM that a booster confirmed payout receipt."""
    await tell_bot("payout-confirmed-admin", {
        "admin_discord_id": admin_discord_id,
        "booster_name": booster_name,
        "amount": amount,
        "payment_code": payment_code,
        "orders_updated": orders_updated,
    })


async def notify_bot_payment_flagged(
    admin_discord_id: str,
    booster_name: str,
    amount: int,
    payment_code: str,
    reason: str,
):
    """Notify the admin via bot DM that a booster flagged a payment amount."""
    await tell_bot("payment-flagged", {
        "admin_discord_id": admin_discord_id,
        "booster_name": booster_name,
        "amount": amount,
        "payment_code": payment_code,
        "reason": reason,
    })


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
    payment = await db.scalar(
        select(BoosterPayment).options(selectinload(BoosterPayment.admin))
        .where(BoosterPayment.id == payment_id).with_for_update(of=BoosterPayment)
    )
    if not payment:
        raise HTTPException(status_code=404, detail="Payout not found")
    if payment.booster_id != user.id:
        raise HTTPException(status_code=403, detail="This payout is not yours")
    return await _say_wrong_amount(db, payment, user, data.reason, background_tasks)


async def _say_wrong_amount(
    db: AsyncSession, payment: BoosterPayment, user: User, reason: str, background_tasks: BackgroundTasks,
) -> dict:
    """The booster got another amount: the admin who sent it hears it, and Booster Payouts shows it. The caller locked the payment."""
    # The code can have run out: that says nothing about the gold.
    if payment.status != PaymentStatus.AWAITING_CONFIRMATION:
        raise HTTPException(status_code=400, detail=_why_not(payment))
    if await _wrong_amounts(db, [payment.id]):
        raise HTTPException(status_code=400, detail="You have already said that this amount is wrong. An admin is looking at it")

    await log_audit_event(
        db=db,
        action=AuditAction.PAYOUT_AMOUNT_FLAGGED,
        user=user,
        resource_type="booster_payment",
        resource_id=str(payment.id),
        resource_name=user.discord_username,
        details={
            "amount": payment.amount,
            "reason": reason,
            "booster_name": user.discord_username or "Unknown",
        },
    )

    await db.commit()
    background_tasks.add_task(_refresh_payout_views, payment.admin.discord_id)

    if payment.admin and payment.admin.discord_id:
        background_tasks.add_task(
            notify_bot_payment_flagged,
            payment.admin.discord_id,
            user.discord_username or "Unknown Booster",
            payment.amount,
            payment.payment_code,
            reason,
        )

    return {
        "message": "The amount is marked as wrong",
        "payment_id": str(payment.id),
    }


async def _wrong_amounts(db: AsyncSession, payment_ids: list[UUID]) -> dict[str, str]:
    """What the boosters said of the payouts whose amount is wrong, by the id of the payout."""
    rows = await db.execute(select(AuditLog.resource_id, AuditLog.details).where(
        AuditLog.action == AuditAction.PAYOUT_AMOUNT_FLAGGED, AuditLog.resource_id.in_([str(one) for one in payment_ids]),
    ))
    return {payment_id: details["reason"] for payment_id, details in rows.all()}


async def _refuse_half_a_run(db: AsyncSession, booster_id: UUID, order_ids: list[str]) -> None:
    """A raid run is one amount, one code and one receipt."""
    try:
        ids = {UUID(one) for one in order_ids}
    except (ValueError, TypeError):
        return  # _locked_payout_rows says what is wrong with them
    runs = select(Order.raid_run_id).where(Order.id.in_(ids), Order.raid_run_id.is_not(None))
    owed = (await db.execute(
        select(OrderBooster.order_id, OrderBooster.payout_amount, RaidRun.number).join(Order, Order.id == OrderBooster.order_id)
        .join(RaidRun, RaidRun.id == Order.raid_run_id).where(*OWED, OrderBooster.booster_id == booster_id, Order.raid_run_id.in_(runs))
    )).all()
    if half := next((row.number for row in owed if row.order_id not in ids), None):
        gold = sum(row.payout_amount for row in owed if row.number == half)
        raise HTTPException(409, f"RUN-{half} is paid at once, with all of its seats: {gold:,}g")


async def _locked_payout_rows(
    db: AsyncSession, booster_id: UUID, amount: int, order_ids: list[str],
) -> list[tuple[OrderBooster, str, bool]]:
    """Lock the entire batch in deterministic order before changing any balances.

    Each place with the number of its order and if a team did it.
    """
    try:
        if not isinstance(order_ids, list) or not all(isinstance(v, str) for v in order_ids):
            raise ValueError
        ids = [UUID(v) for v in order_ids]
    except (ValueError, TypeError):
        raise HTTPException(422, "Invalid payout order identifiers")
    if not ids or len(ids) != len(set(ids)):
        raise HTTPException(422, "A payout has to name the orders that it pays, each one once. Start it in Booster Payouts")

    result = await db.execute(
        select(OrderBooster, Order.order_number, and_(*OF_A_TEAM))
        .join(Order, Order.id == OrderBooster.order_id)
        .where(*OWED, Order.id.in_(ids), OrderBooster.booster_id == booster_id)
        .order_by(OrderBooster.order_id)
        .with_for_update(of=OrderBooster)
        .execution_options(populate_existing=True)
    )
    rows = result.all()
    if len(rows) != len(ids) or sum(ob.payout_amount for ob, *_ in rows) != amount:
        raise HTTPException(409, "This payout no longer matches what is owed for its orders. An admin has to check it")
    return rows


async def _process_payment_confirmation(
    payment: BoosterPayment,
    user: User,
    db: AsyncSession,
    *,
    audit_extra: dict | None = None,
) -> tuple[list[str], list[str]]:
    """Shared confirmation logic: create PAYOUT transactions, update OrderBooster, audit log.

    Returns the orders it pays, and which of them are of a team: the whole team reads their tickets.
    Does NOT commit — caller owns the commit.
    """
    paid: list[UUID] = []
    team_orders: list[str] = []
    # One that was sent before each one had to name its orders has none. Never infer them.
    if payment.order_ids is not None:
        try:
            order_ids = json.loads(payment.order_ids)
        except (json.JSONDecodeError, TypeError):
            raise HTTPException(422, "Invalid payout order list")
        rows = await _locked_payout_rows(db, payment.booster_id, payment.amount, order_ids)
        for ob, number, is_team in rows:
            paid.append(ob.order_id)
            if is_team:
                team_orders.append(number)
            db.add(Transaction(
                order_id=ob.order_id,
                gold_amount=ob.payout_amount,
                type=TransactionType.PAYOUT,
                payment_method=PaymentMethod.TRADE,
                booster_id=ob.booster_id,
                character_received="Booster Payout",
                realm_received="N/A",
                notes=f"Booster payout {payment.id} / participation {ob.id}",
            ))
            ob.payment_status = OrderPaymentStatus.PAID

    order_numbers = what_it_pays(sorted((await names_of(db, paid)).values()))
    details = {
        "amount": payment.amount,
        "orders_updated": len(order_numbers),
    }
    if audit_extra:
        details.update(audit_extra)

    await log_audit_event(
        db=db,
        action=AuditAction.PAYOUT_CONFIRMED,
        user=user,
        resource_type="booster_payment",
        resource_id=str(payment.id),
        resource_name=user.discord_username,
        details=details,
    )

    return order_numbers, team_orders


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
        raise HTTPException(status_code=404, detail="Invalid payout code")

    if payment.booster_id != user.id:
        raise HTTPException(status_code=403, detail="This payout code is not for you")

    # Check expiry before model validation (expire needs special handling: commit + raise)
    if payment.is_expired:
        payment.expire()
        await db.commit()
        raise HTTPException(status_code=400, detail="Payout code has expired")

    # Model validates transition (only AWAITING_CONFIRMATION -> CONFIRMED is allowed)
    try:
        payment.confirm()
    except ValueError:
        raise HTTPException(status_code=400, detail=_why_not(payment))

    order_numbers, team_orders = await _process_payment_confirmation(payment, user, db)
    await db.commit()
    background_tasks.add_task(_refresh_payout_views, payment.admin.discord_id, user.discord_id)

    if user.discord_id:
        background_tasks.add_task(
            notify_bot_payment_confirmed,
            user.discord_id,
            payment.amount,
            order_numbers,
            payment.payment_code,
            team_orders,
        )

    if payment.admin and payment.admin.discord_id:
        background_tasks.add_task(
            notify_bot_payment_confirmed_admin,
            payment.admin.discord_id,
            user.discord_username or "Unknown Booster",
            payment.amount,
            payment.payment_code,
            len(order_numbers),
        )

    return {
        "message": "Payout confirmed",
        "amount": payment.amount,
        "confirmed_at": payment.confirmed_at.isoformat(),
        "orders_updated": len(order_numbers)
    }


# === Bot Endpoints (for Discord integration) ===

@router.post("/bot/confirm")
async def bot_confirm_payment(
    discord_id: str,
    payment_code: str,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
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
        return {"success": False, "error": NO_PAYOUT}

    code = payment_code.strip().upper()
    if await db.scalar(select(AdvertiserPayment.id).where(AdvertiserPayment.payment_code == code, AdvertiserPayment.advertiser_id == user.id)):
        return {"success": False, "error": "An advertiser confirms theirs in Payouts, on the website", "url": "/advertiser/earnings"}

    result = await db.execute(
        select(BoosterPayment)
        .options(selectinload(BoosterPayment.admin))
        .where(BoosterPayment.payment_code == code)
        .with_for_update()
    )
    payment = result.scalar_one_or_none()

    if not payment or payment.booster_id != user.id:
        return {"success": False, "error": NO_PAYOUT}

    if payment.status == PaymentStatus.CONFIRMED:
        # They ask again because the first answer never reached them. It is saved: say so, and write nothing else.
        paid = payout_order_ids(payment)
        return {
            "success": True,
            "message": "Payout already confirmed",
            "amount": payment.amount,
            "orders_updated": len(what_it_pays(list((await names_of(db, paid)).values()))),
            "all_confirmed": await _all_participations_paid(db, paid),
            "team_orders": [],
            "already_confirmed": True,
        }

    # Check expiry
    if payment.is_expired and payment.status not in [PaymentStatus.CONFIRMED, PaymentStatus.CANCELLED, PaymentStatus.EXPIRED]:
        why = _why_not(payment)
        payment.expire()
        await db.commit()
        return {"success": False, "error": why}

    # Model validates transition
    try:
        payment.confirm()
    except ValueError:
        return {"success": False, "error": _why_not(payment)}

    order_numbers, team_orders = await _process_payment_confirmation(
        payment, user, db, audit_extra={"via": "discord_bot"},
    )
    await db.commit()
    background_tasks.add_task(_refresh_payout_views, payment.admin.discord_id, user.discord_id)

    if payment.admin and payment.admin.discord_id:
        background_tasks.add_task(
            notify_bot_payment_confirmed_admin,
            payment.admin.discord_id,
            user.discord_username or "Unknown Booster",
            payment.amount,
            payment.payment_code,
            len(order_numbers),
        )

    all_confirmed = await _all_participations_paid(db, payout_order_ids(payment))

    return {
        "success": True,
        "message": "Payout confirmed",
        "amount": payment.amount,
        "orders_updated": len(order_numbers),
        "all_confirmed": all_confirmed,
        "team_orders": team_orders,
        "already_confirmed": False,
    }


class BotFlagRequest(FlagPaymentRequest):
    discord_id: str = Field(max_length=50)
    payment_code: str = Field(max_length=32)


@router.post("/bot/flag")
async def bot_flag_payment(
    data: BotFlagRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
):
    """The booster says with the button of Discord that the amount of their payout is wrong, by the rules of the web."""
    payment = await db.scalar(
        select(BoosterPayment).options(selectinload(BoosterPayment.admin))
        .where(BoosterPayment.payment_code == data.payment_code.strip().upper()).with_for_update(of=BoosterPayment)
    )
    user = await db.scalar(select(User).where(User.discord_id == data.discord_id))
    if not payment or not user or payment.booster_id != user.id:
        raise HTTPException(400, NO_PAYOUT)
    return await _say_wrong_amount(db, payment, user, data.reason, background_tasks)


@router.get("/bot/to-send")
async def bot_payouts_to_send(
    orders: list[str] = Query(..., max_length=1000),
    admin_discord_id: str = Query(..., max_length=50),
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
):
    """What /payout-export pays for these orders and raid runs: what Booster Payouts owes and nobody has paid or reserved.

    For the admins who open Booster Payouts on the web: the role of Discord says nothing about their permissions.
    """
    return await payouts_to_send(db, orders, await discord_admin(db, admin_discord_id, MANAGE_PAYMENTS))


class ExportRequest(BaseModel):
    """What /payout-export showed, and the admin said yes to."""
    items: list[InitiatePaymentRequest] = Field(max_length=200)
    open_already: list[UUID] = Field(max_length=200)


@router.post("/bot/open", response_model=ForTheAddon, dependencies=[Depends(verify_bot_key)])
async def bot_open_payouts(
    data: ExportRequest, request: Request, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db),
    admin: User = discord_permission(MANAGE_PAYMENTS),
):
    """Open them, with the rules of Booster Payouts, and give the list for the addon: opening them is what reserves their orders, so it comes
    before their gold. One that another admin has opened meanwhile is left out, with who has it."""
    results = await _open_each(db, data.items, admin, request, background_tasks)
    names = dict((await db.execute(select(User.id, User.discord_username).where(User.id.in_([one.booster_id for one in results])))).all())
    answer = await payouts_by_mail(db, admin, "booster", [*data.open_already, *(one.payment_id for one in results if one.success)])
    answer.left_out[:0] = [
        LeftOut(what=names.get(one.booster_id, "Unknown"), gold=item.amount, why=one.error)
        for item, one in zip(data.items, results) if not one.success]
    return answer


async def _all_participations_paid(db: AsyncSession, order_ids: list[UUID]) -> bool:
    """An empty queue is not proof of receipt, especially on multi-booster orders."""
    return bool(order_ids) and await paid_orders(db, order_ids) == set(order_ids)


@router.get("/bot/pending/{discord_id}")
async def bot_get_pending_payments(
    discord_id: str,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
):
    """Get pending payments for a booster (for Discord bot notifications)."""
    # Find user
    result = await db.execute(
        select(User).where(User.discord_id == discord_id)
    )
    user = result.scalar_one_or_none()

    if not user:
        return {"pending": []}

    payments = await open_payouts(db, user.id)
    # The gold of these was sent and still needs a receipt. The status only changes when somebody tries the old code.
    expired = [payment for payment in payments if payment.is_expired or payment.status == PaymentStatus.EXPIRED]
    order_ids = {payment.id: payout_order_ids(payment) for payment in payments}
    names = await names_of(db, (one for ids in order_ids.values() for one in ids))

    return {
        "pending": [
            {
                "id": str(p.id),
                "amount": p.amount,
                "status": PaymentStatus.EXPIRED.value if p in expired else p.status.value,
                "created_at": p.created_at.isoformat(),
                "expires_at": p.expires_at.isoformat(),
                # Discord shows it only to them. One that has expired is of no use: an admin renews it.
                "payment_code": None if p in expired else p.payment_code,
                "order_numbers": what_it_pays([names[one] for one in order_ids[p.id] if one in names]),
                "character": await who_has_the_gold(db, p, user) if p.sent_at else None,
            }
            for p in payments
        ]
    }
