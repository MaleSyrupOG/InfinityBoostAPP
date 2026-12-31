"""Advertiser payment endpoints with secure code verification."""
import json
from typing import Sequence
from uuid import UUID
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, Query, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import Row, and_, func, or_, select
from sqlalchemy.orm import selectinload
import logging
from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger(__name__)

from app.database import get_db
from app.middleware import rate_limit_payment_mutations
from app.services.auth import get_advertiser_or_admin, has_role
from app.permissions import pays_themselves, refuse_to_pay_oneself, require_permission, MANAGE_PAYMENTS
from app.models.audit import AuditAction
from app.models.user import User
from app.models.advertiser_payment import AdvertiserPayment, AdvertiserPaymentStatus, _utc_now_naive, generate_payment_code
from app.models.order import Order, OrderStatus
from app.models.notification import NotificationType
from app.services.audit_service import log_audit_event
from app.services.collected_notices import announce_paid_back, tell_not_to_send
from app.services.commission_service import ENDED, advertiser_totals, kept_while_they_go_on, open_commission_filter, paid_commissions
from app.services.gold_by_mail import MOST_OPENED
from app.services.notification_service import notify_person, send_discord_notification
from app.services.payment_confirmation import nobody_looked
from app.services.payout_notices import tell_payout_sent
from app.wording import PAYOUT_STATES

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
    order_ids: list[UUID] | None = Field(None, max_length=5000)  # as many as fit in a request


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
    kind: str  # AdvertiserPayment.kind
    kept_order_number: str | None  # what was kept of that order, or paid back of it
    kept_order_id: UUID | None


class AdvertiserPaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    kind: str
    kept_order_number: str | None  # what they kept of that order, or paid back of it, and if it was cancelled since
    kept_order_cancelled: bool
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
    items: list[InitiatePaymentRequest] = Field(max_length=MOST_OPENED)


class BulkInitiateResponse(BaseModel):
    results: list[BulkInitiateResult]


class CancelPayoutRequest(BaseModel):
    never_arrived: bool = False  # of one that was sent: they looked for its gold, and it can be paid again


class PaidBackRequest(BaseModel):
    advertiser_id: UUID
    amount: int = Field(..., gt=0, le=999_999_999)
    had: int | None = None  # what they had had in all when the admin looked at them (/admin/advertiser-earnings)
    notes: str | None = Field(None, max_length=2000)


class PaidBackResponse(BaseModel):
    amount: int
    owes: int  # what is left
    unpaid: int


# === Admin Endpoints ===

# What an advertiser was told of. One that ran out does not have to be cancelled for them.
STARTED = (AdvertiserPaymentStatus.PENDING.value, AdvertiserPaymentStatus.AWAITING_CONFIRMATION.value)


def _in_place_of(replaced: Sequence[int]) -> str:
    others = " and ".join(f"{gold:,}g" for gold in replaced)
    return f", in place of {'the ones' if len(replaced) > 1 else 'the one'} of {others}" if replaced else ""


async def _tell_started(
    db: AsyncSession, payment: AdvertiserPayment, advertiser: User, tasks: BackgroundTasks,
    replaced: Sequence[tuple[AdvertiserPayment, User]],
) -> None:
    """After the commit. Without the code: it proves that the gold arrived, so it comes when that is sent (tell_sent).

    `replaced` are the payouts that this one takes the place of, each with who opened it: they had been told of them. That admin hears
    that they do not send it, unless they are who starts this one.
    """
    await notify_person(
        db, advertiser, NotificationType.PAYMENT_RECEIVED, "Payout Replaced" if replaced else "Payout Started",
        f"An admin has started a payout of {payment.amount:,}g for you{_in_place_of([one.amount for one, _ in replaced])}. "
        "You are told when its gold is sent, with the code to confirm it.",
        tasks, status="payout_started", url="/advertiser/earnings",
    )
    for one, opener in replaced:
        if opener.id != payment.admin_id:
            await tell_not_to_send(
                db, opener, advertiser.discord_username, one, "advertiser", tasks,
                f"another admin has started one of {payment.amount:,}g in its place",
            )


async def _new_code(db: AsyncSession) -> str:
    code = generate_payment_code()
    while await db.scalar(select(AdvertiserPayment.id).where(AdvertiserPayment.payment_code == code)):
        code = generate_payment_code()
    return code


def _orders_of(payment: AdvertiserPayment) -> set[str]:
    return set(json.loads(payment.order_ids)) if payment.order_ids else set()


async def _start_payout(
    db: AsyncSession, data: InitiatePaymentRequest, admin: User,
) -> tuple[AdvertiserPayment, User, list[tuple[AdvertiserPayment, User]]]:
    """A new payout, started alone or with others: the payout, who gets it, and the ones that it takes the place of and had not run out,
    each with who opened it.

    An order is paid once. If it is in a payout that its advertiser confirmed, or whose gold was sent, this one is refused with
    its number. What is left of an order that was paid in part has no order to name, so the gold is counted too: nobody gets
    more than they earned. One that was only prepared, with any of these orders or with none, is cancelled: this takes its
    place. The caller commits.
    """
    # Locked until the commit: of two payouts of the same advertiser that start at once, the second one sees the first.
    # key_share: see settle_cancellation.
    advertiser = await db.scalar(select(User).where(User.id == data.advertiser_id).with_for_update(key_share=True))
    if not advertiser:
        raise HTTPException(status_code=404, detail="Advertiser not found")
    refuse_to_pay_oneself(admin, advertiser.id)

    # Check if user has advertiser role OR has orders as advertiser (allowing boosters who also advertise)
    if not (has_role(advertiser, "advertiser") or has_role(advertiser, "admin") or has_role(advertiser, "booster")):
        if not await db.scalar(select(Order.id).where(Order.advertiser_id == advertiser.id).limit(1)):
            raise HTTPException(status_code=400, detail="User has no advertiser earnings")

    asked = {str(one) for one in data.order_ids or ()}
    replaced = await _make_room(db, advertiser, data.amount, asked)
    # Who opened them is read now: after the commit, a database that fails would leave whoever started this one without its code
    told = [(payment, await db.get(User, payment.admin_id)) for payment in replaced if not payment.is_expired]
    for payment in replaced:
        if payment.is_expired:  # its gold can be on its way, and the code of the addon says so later: see mark_sent_late
            payment.expire()
        else:
            payment.cancel()
        logger.info("Advertiser payment %s is replaced by another one", payment.id)

    payment = AdvertiserPayment(
        advertiser_id=advertiser.id,
        admin_id=admin.id,
        amount=data.amount,
        payment_code=await _new_code(db),
        notes=data.notes,
        order_ids=json.dumps(sorted(asked)) if asked else None,
        status=AdvertiserPaymentStatus.PENDING.value,
    )
    db.add(payment)
    await db.flush()
    return payment, advertiser, told


async def _make_room(
    db: AsyncSession, advertiser: User, amount: int, asked: set[str], but: AdvertiserPayment | None = None,
) -> list[AdvertiserPayment]:
    """Can this gold be paid for these orders? Refused if not. If it can, the payouts that were only prepared and that it takes the place
    of. The caller has locked the advertiser. `but`: the payout itself, if it is there already."""
    orders = {str(order.id): order for order in await db.execute(
        select(Order.id, Order.order_number, Order.advertiser_id, Order.status).where(Order.id.in_(asked))
    )}
    if asked - orders.keys():
        raise HTTPException(404, "Order not found")

    def which(some: set[str]) -> str:
        """How the admin knows these orders, in one text."""
        *others, last = sorted(orders[one].order_number for one in some)
        return f"{', '.join(others)} and {last} are" if others else f"{last} is"

    # Locked, as in cancel_payment: one that they confirm at this moment is not replaced.
    others = (await db.scalars(
        select(AdvertiserPayment).where(
            AdvertiserPayment.advertiser_id == advertiser.id, AdvertiserPayment.status != AdvertiserPaymentStatus.CANCELLED.value,
            AdvertiserPayment.id != (but and but.id),
        ).order_by(AdvertiserPayment.created_at).with_for_update().execution_options(populate_existing=True)
    )).all()
    confirmed = [payment for payment in others if payment.status == AdvertiserPaymentStatus.CONFIRMED.value]
    sent = [payment for payment in others if payment.sent_at and payment not in confirmed]  # also if its code ran out
    if paid := await paid_commissions(db, AdvertiserPayment.advertiser_id == advertiser.id) & asked:
        raise HTTPException(409, f"{which(paid)} already paid to this advertiser")
    if on_its_way := {one for payment in sent for one in _orders_of(payment) & asked}:
        raise HTTPException(
            409, f"{which(on_its_way)} already in a payout that was sent. If its gold never arrived, cancel that payout first",
        )
    if strange := {
        one for one in asked if orders[one].advertiser_id != advertiser.id or orders[one].status != OrderStatus.COMPLETED
    }:
        raise HTTPException(409, f"{which(strange)} not among the completed orders of this advertiser")

    prepared = [payment for payment in others if payment.status == AdvertiserPaymentStatus.PENDING.value]
    replaced = [payment for payment in prepared if not payment.order_ids or _orders_of(payment) & asked]
    waiting = sum(payment.amount for payment in others if payment in sent or (
        payment in prepared and payment not in replaced and not payment.is_expired
    ))
    left = (await advertiser_totals(db, advertiser))["unpaid"] - waiting
    if amount > left:
        most = f"Only {left:,}g is" if left > 0 else "Nothing is"
        why = f": {waiting:,}g is in payouts that are not confirmed yet. If that gold never arrived, cancel them first"
        raise HTTPException(409, f"{most} left to pay to this advertiser{why if waiting else ''}")
    return replaced


async def mark_sent_late(db: AsyncSession, payment: AdvertiserPayment) -> list[AdvertiserPayment]:
    """The gold of a payout went out, and its code has run out meanwhile: it gets another code, and it is not paid again. What somebody
    has only opened for the same gold since then is cancelled, and returned. The caller has locked it, and its advertiser first."""
    replaced = await _make_room(db, payment.advertiser, payment.amount, _orders_of(payment), payment)
    for one in replaced:
        one.cancel()
        logger.info("Advertiser payment %s is replaced by %s, whose gold went out already", one.id, payment.id)
    payment.payment_code, payment.expires_at = await _new_code(db), _utc_now_naive() + timedelta(hours=24)
    payment.mark_as_sent()
    return replaced


async def tell_sent(
    db: AsyncSession, payment: AdvertiserPayment, tasks: BackgroundTasks, replaced: Sequence[AdvertiserPayment] = (), *, has_new_code: bool = False,
    went_out: datetime | None = None,
) -> None:
    """After the commit: the gold was sent, or its receipt has another code (has_new_code). The one of before does not work any more, nor the one
    of what was opened again (mark_sent_late). Of one that had run out too there is nothing to say. `went_out`: see who_has_the_gold."""
    known = [one.amount for one in replaced if one.expires_at >= _utc_now_naive()]
    await tell_payout_sent(
        db, payment, payment.advertiser, tasks, webhook="advertiser-payout-sent", page=("/advertiser/earnings", "Payouts"),
        has_new_code=has_new_code, went_out=went_out, instead=_in_place_of(known), discord_id=payment.advertiser.discord_id,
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
    payment, advertiser, replaced = await _start_payout(db, data, admin)
    await db.commit()
    await db.refresh(payment)
    await _tell_started(db, payment, advertiser, background_tasks, replaced)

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


@router.post("/paid-back", response_model=PaidBackResponse)
async def write_down_paid_back(
    data: PaidBackRequest,
    background_tasks: BackgroundTasks,
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db),
    _rl=Depends(rate_limit_payment_mutations),
):
    """An advertiser gave gold back to the platform. First it pays what they owe, which comes from all of their orders.

    It can be more than they owe: they prefer to be paid at the end, or another order has paid the debt while the gold was in the mail.
    What is over is what they had kept of the orders that go on, as long as there is some, and it is their commission again when each
    one is completed. The rest is commission that they are owed already. It is never more than what they have had.
    """
    # What is paid back can be of any of their orders that go on. They are locked before their advertiser, as whoever completes one
    # does (_lock_accounts), and with them the ones that are being handed over now.
    await db.execute(select(Order.id).where(
        Order.advertiser_id == data.advertiser_id, or_(Order.advertiser_collects, Order.stopped_collecting_at.is_not(None)),
        Order.status.not_in(ENDED),
    ).order_by(Order.id).with_for_update(read=True, key_share=True))
    # Locked until the commit, as in _start_payout: of two that are written at once, the second one sees the first.
    advertiser = await db.scalar(select(User).where(User.id == data.advertiser_id).with_for_update(key_share=True))
    if not advertiser:
        raise HTTPException(404, "Advertiser not found")
    if pays_themselves(admin, advertiser.id):
        raise HTTPException(403, "Another admin writes down the gold that you pay back.")
    had = int(await db.scalar(select(func.sum(AdvertiserPayment.amount)).where(
        AdvertiserPayment.advertiser_id == advertiser.id, AdvertiserPayment.status == AdvertiserPaymentStatus.CONFIRMED.value,
    )) or 0)
    if data.had is None:
        raise nobody_looked("advertiser")
    if data.had != had:  # the same gold would be written twice, by another admin or by one whose answer was lost
        raise HTTPException(
            409, f"{advertiser.discord_username} has had {max(0, had):,}g in all now, and not {data.had:,}g. Look at it again before you write more.",
        )
    if data.amount > had:
        raise HTTPException(409, f"{advertiser.discord_username} has had {max(0, had):,}g in all, so they cannot pay back more.")
    left, later = max(0, data.amount - (await advertiser_totals(db, advertiser))["owes"]), []
    for order, kept in await kept_while_they_go_on(db, advertiser.id):
        if part := min(left, kept):
            later.append((order, part))
            left -= part
    of_no_order = data.amount - sum(part for _, part in later)
    now, rows = _utc_now_naive(), []
    for order_id, gold in [*([(None, of_no_order)] if of_no_order else []), *((order.id, part) for order, part in later)]:
        rows.append(AdvertiserPayment(
            advertiser_id=advertiser.id, admin_id=admin.id, amount=-gold, payment_code=await _new_code(db), notes=data.notes,
            status=AdvertiserPaymentStatus.CONFIRMED.value, sent_at=now, confirmed_at=now, paid_back_order_id=order_id,
        ))
        db.add(rows[-1])
        await db.flush()
    await log_audit_event(
        db, AuditAction.GOLD_PAID_BACK, admin, resource_type="advertiser_payment", resource_id=str(rows[0].id),
        resource_name=advertiser.discord_username, details={"amount": data.amount},
    )
    await db.commit()
    totals = await advertiser_totals(db, advertiser)
    await announce_paid_back(
        db, advertiser, data.amount, background_tasks, sum(part for _, part in later), [order.order_number for order, _ in later],
    )
    return PaidBackResponse(amount=data.amount, owes=totals["owes"], unpaid=totals["unpaid"])


@router.post("/{payment_id}/mark-sent")
async def mark_payment_sent(
    payment_id: UUID,
    background_tasks: BackgroundTasks,
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db),
    _rl=Depends(rate_limit_payment_mutations),
):
    """Mark a payment as sent. Its advertiser hears it, with the code to confirm it."""
    # Locked, as every other change of a payout: another admin can be cancelling it, or its advertiser confirming it.
    result = await db.execute(
        select(AdvertiserPayment)
        .options(selectinload(AdvertiserPayment.advertiser))
        .where(AdvertiserPayment.id == payment_id).with_for_update()
    )
    payment = result.scalar_one_or_none()

    if not payment:
        raise HTTPException(status_code=404, detail="Payout not found")
    refuse_to_pay_oneself(admin, payment.advertiser_id)

    if payment.status != AdvertiserPaymentStatus.PENDING.value:
        raise HTTPException(status_code=400, detail=f"This payout cannot be marked as sent: it is {PAYOUT_STATES[payment.status]}")

    if payment.is_expired:
        payment.expire()
        await db.commit()
        raise HTTPException(status_code=400, detail="Payout code has expired")

    payment.mark_as_sent()
    await db.commit()
    await tell_sent(db, payment, background_tasks)

    return {
        "message": "Payout marked as sent",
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
        raise HTTPException(status_code=404, detail="Payout not found")

    if payment.admin_id != admin.id:
        raise HTTPException(status_code=403, detail="Only the initiating admin can view this code")

    if payment.is_expired:
        raise HTTPException(status_code=400, detail="Payout code has expired")

    return {
        "payment_code": payment.payment_code,
        "expires_at": payment.expires_at
    }


@router.post("/{payment_id}/renew-code")
async def renew_expired_code(
    payment_id: UUID,
    background_tasks: BackgroundTasks,
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db),
    _rl=Depends(rate_limit_payment_mutations),
):
    """Another code for a payout that was sent and whose code ran out, by the rules of the boosters. No gold is sent again: nobody else could
    start one of its orders meanwhile, and its gold counts as on its way (_make_room)."""
    payment = await db.scalar(
        select(AdvertiserPayment).options(selectinload(AdvertiserPayment.advertiser)).where(AdvertiserPayment.id == payment_id)
        .with_for_update(of=AdvertiserPayment).execution_options(populate_existing=True)
    )
    if not payment:
        raise HTTPException(404, "Payout not found")
    if payment.admin_id != admin.id:
        raise HTTPException(403, "Only the initiating admin can renew this code")
    refuse_to_pay_oneself(admin, payment.advertiser_id)
    ran_out = payment.status in STARTED and payment.is_expired or payment.status == AdvertiserPaymentStatus.EXPIRED.value
    if not payment.sent_at or not ran_out:
        raise HTTPException(409, "Only expired codes on sent payouts can be renewed")
    previous, payment.status = payment.status, AdvertiserPaymentStatus.AWAITING_CONFIRMATION.value
    payment.payment_code, payment.expires_at = await _new_code(db), _utc_now_naive() + timedelta(hours=24)
    await log_audit_event(
        db, AuditAction.OVERRIDE_STATUS, admin, resource_type="advertiser_payment", resource_id=str(payment.id),
        resource_name=payment.advertiser.discord_username,
        details={"reason": "expired_receipt_code_renewed", "previous_status": previous, "new_status": payment.status, "amount": payment.amount},
    )
    await db.commit()
    await tell_sent(db, payment, background_tasks, has_new_code=True)
    return {"payment_code": payment.payment_code, "expires_at": payment.expires_at}


@router.post("/{payment_id}/cancel")
async def cancel_payment(
    payment_id: UUID,
    background_tasks: BackgroundTasks,
    data: CancelPayoutRequest | None = None,
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db),
    _rl=Depends(rate_limit_payment_mutations),
):
    """Cancel a payout that nobody confirmed: its orders wait in the queue again. One that was sent only if the admin says that its gold never
    arrived. If the advertiser knew of it, they hear it, and so does whoever opened it if it was not them."""
    # Locked: two admins can cancel it at once, and the advertiser hears it once. Or they confirm it at that moment.
    result = await db.execute(
        select(AdvertiserPayment).options(selectinload(AdvertiserPayment.advertiser))
        .where(AdvertiserPayment.id == payment_id).with_for_update()
    )
    payment = result.scalar_one_or_none()

    if not payment:
        raise HTTPException(status_code=404, detail="Payout not found")

    refuse_to_pay_oneself(admin, payment.advertiser_id)  # it would be owed to them again
    if payment.status == AdvertiserPaymentStatus.CONFIRMED.value:
        raise HTTPException(status_code=400, detail="Cannot cancel a confirmed payout")
    if payment.status == AdvertiserPaymentStatus.CANCELLED.value:  # somebody did it a moment before
        return {"message": "Payout cancelled", "status": payment.status}
    was_sent = payment.sent_at is not None
    if was_sent and not (data and data.never_arrived):
        raise HTTPException(409, "Its gold is marked as sent. Say that it never arrived to cancel it, or it could be paid twice.")

    was_started = payment.status in STARTED and not payment.is_expired
    payment.cancel()
    await log_audit_event(
        db, AuditAction.PAYOUT_CANCELLED, admin, resource_type="advertiser_payment", resource_id=str(payment.id),
        resource_name=payment.advertiser.discord_username, details={
            "advertiser_name": payment.advertiser.discord_username, "amount": payment.amount, "was_sent": was_sent,
            "reason": "never_arrived" if was_sent else "admin_cancelled",
        },
    )
    opener = await db.get(User, payment.admin_id) if payment.admin_id != admin.id else None
    await db.commit()
    if opener:
        await tell_not_to_send(
            db, opener, payment.advertiser.discord_username, payment, "advertiser", background_tasks,
            f"{admin.discord_username} says that its gold never arrived" if was_sent else f"{admin.discord_username} cancelled it",
        )
    if was_started:
        await notify_person(
            db, payment.advertiser, NotificationType.PAYMENT_RECEIVED, "Payout Cancelled",
            f"The payout of {payment.amount:,}g that an admin had started for you was cancelled. Its code does not work any more.",
            background_tasks, status="payout_cancelled", url="/advertiser/earnings",
        )

    return {"message": "Payout cancelled", "status": payment.status}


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
    # Nobody writes that a code ran out until somebody uses it: its time says it.
    ran_out = and_(AdvertiserPayment.status.in_(STARTED), AdvertiserPayment.expires_at < _utc_now_naive())
    wanted = []
    if status == AdvertiserPaymentStatus.EXPIRED:
        wanted.append(or_(AdvertiserPayment.status == status, ran_out))
    elif status:
        wanted += [AdvertiserPayment.status == status, ~ran_out]
    if advertiser_id:
        wanted.append(AdvertiserPayment.advertiser_id == advertiser_id)
    query = select(AdvertiserPayment).options(
        selectinload(AdvertiserPayment.advertiser),
        selectinload(AdvertiserPayment.admin)
    ).where(*wanted)
    count_query = select(func.count()).select_from(AdvertiserPayment).where(*wanted)

    count_result = await db.execute(count_query)
    total = count_result.scalar() or 0

    query = query.order_by(AdvertiserPayment.created_at.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    return PaymentListResponse(payments=await _public_payments(db, result.scalars().all()), total=total)


@router.get("/open", response_model=PaymentListResponse)
async def list_open_payments(admin: User = require_permission(MANAGE_PAYMENTS), db: AsyncSession = Depends(get_db)):
    """The payouts that somebody has started and that are not over, all of them: the history is cut."""
    payments = (await db.scalars(
        select(AdvertiserPayment).options(selectinload(AdvertiserPayment.advertiser), selectinload(AdvertiserPayment.admin))
        .where(open_commission_filter()).order_by(AdvertiserPayment.created_at.desc())
    )).all()
    return PaymentListResponse(payments=await _public_payments(db, payments), total=len(payments))


async def _public_payments(db: AsyncSession, payments: Sequence[AdvertiserPayment]) -> list[PaymentResponse]:
    """Without their codes. Each one comes with its advertiser and with who started it."""
    numbers = await _kept_orders(db, payments)
    return [
        PaymentResponse(
            id=p.id,
            advertiser_id=p.advertiser_id,
            advertiser_name=p.advertiser.discord_username if p.advertiser else "Unknown",
            admin_id=p.admin_id,
            admin_name=p.admin.discord_username if p.admin else "Unknown",
            amount=p.amount,
            status=AdvertiserPaymentStatus.EXPIRED.value if p.is_expired else p.status,
            created_at=p.created_at,
            sent_at=p.sent_at,
            confirmed_at=p.confirmed_at,
            expires_at=p.expires_at,
            notes=p.notes,
            kind=p.kind,
            kept_order_number=numbers[p.of_order_id].order_number if p.of_order_id else None,
            kept_order_id=p.of_order_id,
        )
        for p in payments
    ]


async def _kept_orders(db: AsyncSession, payments: Sequence[AdvertiserPayment]) -> dict[UUID, Row]:
    """The orders whose commission was kept, or paid back, for what is said of these payouts."""
    ids = [payment.of_order_id for payment in payments if payment.of_order_id]
    rows = await db.execute(select(Order.id, Order.order_number, Order.status).where(Order.id.in_(ids))) if ids else ()
    return {row.id: row for row in rows}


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
    there = set(await db.scalars(select(User.id).where(User.id.in_([item.advertiser_id for item in data.items]))))

    for item in data.items:
        if item.advertiser_id not in there:
            results.append(BulkInitiateResult(advertiser_id=item.advertiser_id, success=False, error="Advertiser not found"))
            continue
        try:
            async with db.begin_nested():
                payment, advertiser, replaced = await _start_payout(db, item, admin)
            # One by one: a lock that is kept would have two batches in another order wait for each other.
            await db.commit()
        except HTTPException as error:
            results.append(BulkInitiateResult(advertiser_id=item.advertiser_id, success=False, error=error.detail))
        except Exception as e:
            await db.rollback()
            await db.refresh(admin)
            logger.error("Bulk initiation error for advertiser %s: %s", item.advertiser_id, e, exc_info=True)
            results.append(BulkInitiateResult(advertiser_id=item.advertiser_id, success=False, error="Internal error"))
        else:
            results.append(BulkInitiateResult(
                advertiser_id=item.advertiser_id,
                advertiser_name=advertiser.discord_username,
                success=True,
                payment_id=payment.id,
                payment_code=payment.payment_code,
            ))
            # Now, and not after the last one: if one of those fails, what was read before is no longer there.
            await _tell_started(db, payment, advertiser, background_tasks, replaced)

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
    kept = await _kept_orders(db, payments)

    def _shown(p: AdvertiserPayment) -> AdvertiserPaymentResponse:
        order = kept.get(p.of_order_id)
        return AdvertiserPaymentResponse(
            id=p.id,
            kind=p.kind,
            kept_order_number=order and order.order_number,
            kept_order_cancelled=order is not None and order.status == OrderStatus.CANCELLED,
            amount=p.amount,
            status=AdvertiserPaymentStatus.EXPIRED.value if p.is_expired else p.status,
            admin_name=p.admin.discord_username if p.admin else "Unknown",
            created_at=p.created_at,
            sent_at=p.sent_at,
            confirmed_at=p.confirmed_at,
            expires_at=p.expires_at,
            is_expired=p.is_expired or p.status == AdvertiserPaymentStatus.EXPIRED.value,
        )

    # Only read: written here, an old code would go over a receipt that is being saved. One that was sent stays when its code runs out
    # (open_commission_filter): they have the gold, and need another code to confirm it
    pending = [
        _shown(p) for p in payments
        if p.status == AdvertiserPaymentStatus.AWAITING_CONFIRMATION.value
        or p.status == AdvertiserPaymentStatus.PENDING.value and not p.is_expired
        or p.status == AdvertiserPaymentStatus.EXPIRED.value and p.sent_at
    ]
    confirmed = [_shown(p) for p in payments if p.status == AdvertiserPaymentStatus.CONFIRMED.value]

    # What an admin gave them. What they kept, or paid back, is in the list
    total_earned = sum(p.amount for p in confirmed if p.kind == "payout")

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
        raise HTTPException(status_code=404, detail="Invalid payout code")

    if payment.advertiser_id != user.id:
        raise HTTPException(status_code=403, detail="This payout code is not for you")

    if payment.status == AdvertiserPaymentStatus.CONFIRMED.value:
        raise HTTPException(status_code=400, detail="Payout already confirmed")

    if payment.status == AdvertiserPaymentStatus.CANCELLED.value:
        raise HTTPException(status_code=400, detail="Payout was cancelled")

    if payment.status == AdvertiserPaymentStatus.EXPIRED.value or payment.is_expired:
        payment.expire()
        await db.commit()
        raise HTTPException(status_code=400, detail="Payout code has expired")

    payment.confirm()
    await db.commit()
    background_tasks.add_task(  # the page where they confirm it says it already
        send_discord_notification, discord_id=user.discord_id, title="Payout Confirmed", order_number=None,
        message=f"You confirmed your payout of {payment.amount:,}g. Thank you for advertising with Infinity Boost.",
        status="payout_confirmed", url="/advertiser/earnings",
    )

    return {
        "message": "Payout confirmed",
        "amount": payment.amount,
        "confirmed_at": payment.confirmed_at.isoformat()
    }
