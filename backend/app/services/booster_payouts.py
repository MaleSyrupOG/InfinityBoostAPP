"""Reservations for order-linked booster payouts, shared by admin reads and writes."""
import json
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.booster_payment import BoosterPayment, PaymentStatus, _utc_now_naive
from app.models.order import OrderBooster
from app.models.transaction import Transaction, TransactionType


def payout_order_ids(payment: BoosterPayment) -> list[UUID]:
    if payment.order_ids is None:
        return []  # Manual payment without order allocations.
    try:
        values = json.loads(payment.order_ids)
        if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
            raise ValueError
        return [UUID(value) for value in values]
    except (ValueError, TypeError):
        raise HTTPException(409, "Invalid payment allocation. Review the payout record before continuing.")


def open_payout_filter():
    # Expiry releases an unsent draft. Gold marked sent still needs a receipt,
    # even if a background task has already expired the confirmation code.
    return or_(
        and_(BoosterPayment.status == PaymentStatus.PENDING, BoosterPayment.expires_at >= _utc_now_naive()),
        BoosterPayment.status == PaymentStatus.AWAITING_CONFIRMATION,
        and_(BoosterPayment.status == PaymentStatus.EXPIRED, BoosterPayment.sent_at.isnot(None)),
    )


async def open_payouts(db: AsyncSession, booster_id: UUID | None = None) -> list[BoosterPayment]:
    query = select(BoosterPayment).where(open_payout_filter())
    if booster_id is not None:
        query = query.where(BoosterPayment.booster_id == booster_id)
    else:
        query = query.options(selectinload(BoosterPayment.admin), selectinload(BoosterPayment.booster))
    return list((await db.scalars(query.order_by(BoosterPayment.created_at.desc()))).all())


def reservations(payments: list[BoosterPayment]) -> dict[tuple[UUID, UUID], BoosterPayment]:
    return {
        (payment.booster_id, order_id): payment
        for payment in payments for order_id in payout_order_ids(payment)
    }


async def guard_manual_payout(db: AsyncSession, order_id: UUID) -> None:
    # Preserve manual reconciliation for legacy orders without participation rows.
    if await db.scalar(select(OrderBooster.id).where(OrderBooster.order_id == order_id).limit(1)):
        raise HTTPException(409, "Use Booster Pays. Only the recipient can confirm this payout.")


async def payout_recorded(db: AsyncSession, order_id: UUID) -> bool:
    """Has a payout been recorded for this order? Before it is completed, only one made by hand can be."""
    return bool(await db.scalar(
        select(Transaction.id)
        .where(Transaction.order_id == order_id, Transaction.type == TransactionType.PAYOUT)
        .limit(1)
    ))


async def refuse_if_paid(db: AsyncSession, order_id: UUID) -> None:
    """A new booster would be paid for an order that somebody was paid for already."""
    if await payout_recorded(db, order_id):
        raise HTTPException(409, "This order already has a payout recorded. Its booster cannot change.")
