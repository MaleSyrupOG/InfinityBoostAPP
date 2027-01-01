"""Customer receipts for in-game gold that goes back: all of a cancelled order, or a part of a seat of a raid run."""
from datetime import timedelta
import hmac
import logging
import secrets
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.middleware import rate_limit_payment_mutations
from app.models.audit import AuditAction
from app.models.order import Order, OrderStatus, _utc_now_naive
from app.models.transaction import PaymentMethod, Transaction, TransactionType
from app.models.user import User
from app.permissions import MANAGE_PAYMENTS, refuse_gold_of_ones_own, require_permission
from app.schemas.order import RefundSummary
from app.services.audit_service import log_audit_event
from app.services.auth import get_current_user
from app.services.collected_orders import refuse_while_they_have_it
from app.websocket import manager

router = APIRouter()
logger = logging.getLogger(__name__)


class SendRefund(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    amount: int = Field(gt=0)
    reissue: bool = False


class Receipt(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    code: str = Field(min_length=1, max_length=64, repr=False)


class BotReceipt(Receipt):
    discord_id: str = Field(min_length=1, max_length=50)


def _digest(order: Order, code: str) -> str:
    payload = f"refund:{order.id}:{order.customer_id}:{code.strip().upper()}"
    return hmac.digest(get_settings().secret_key.encode(), payload.encode(), "sha256").hex()


async def _locked_order(db, condition) -> Order:
    order = await db.scalar(select(Order).where(condition).with_for_update()
                            .execution_options(populate_existing=True))
    if order is None:
        raise HTTPException(404, "Order not found")
    return order


async def _save(db, order, actor, action, channel):
    await log_audit_event(
        db, action=action, user=actor, resource_type="order",
        resource_id=str(order.id), resource_name=order.order_number,
        details={"amount": order.refund_amount, "channel": channel},
    )
    summary = order.refund
    # Every booster and advertiser gets it: how the refund goes is only in what the customer and the admins read.
    event = {"order_id": str(order.id), "order_number": order.order_number, "status": order.status.value}
    customer_id = str(order.customer_id)
    await db.commit()
    try:
        await manager.notify_order_update(event, customer_id)
    except Exception:
        logger.warning("Refund saved, order update notification unavailable")
    return summary


@router.post("/{order_id}/refund/send", dependencies=[Depends(rate_limit_payment_mutations)])
async def send_refund(order_id: UUID, data: SendRefund, response: Response,
                      admin: User = require_permission(MANAGE_PAYMENTS),
                      db: AsyncSession = Depends(get_db)):
    """Record an in-game return, or replace its code without another transfer."""
    return await _send(db, await _locked_order(db, Order.id == order_id), data, admin, "web", response)


async def send_discord(db: AsyncSession, number: str, data: SendRefund, admin: User, response: Response) -> dict:
    """The same, with /admin refund."""
    return await _send(db, await _locked_order(db, Order.order_number == number.upper()), data, admin, "discord", response)


async def _send(db: AsyncSession, order: Order, data: SendRefund, admin: User, channel: str, response: Response) -> dict:
    await refuse_gold_of_ones_own(db, admin, order)
    await refuse_while_they_have_it(db, order)
    refund = order.refund
    if not refund or refund["status"] == "refunded" or refund["amount"] != data.amount:
        raise HTTPException(409, "Check the outstanding refund amount and refresh this order.")
    if (refund["status"] != "pending") != data.reissue:
        raise HTTPException(409, "Refund status has changed. Refresh before continuing.")
    now = _utc_now_naive()
    if not data.reissue:  # another one can have been confirmed before: it is in the ledger
        order.refund_amount, order.refund_sent_at, order.refund_confirmed_at = data.amount, now, None
    code = "REF-" + secrets.token_hex(6).upper()
    order.refund_expires_at = now + timedelta(hours=24)
    order.refund_code_digest = _digest(order, code)
    action = AuditAction.REFUND_REISSUED if data.reissue else AuditAction.REFUND_SENT
    summary = await _save(db, order, admin, action, channel)
    response.headers["Cache-Control"] = "no-store"
    return {"refund": summary, "code": code}


@router.post("/{order_id}/refund/confirm", response_model=RefundSummary,
             dependencies=[Depends(rate_limit_payment_mutations)])
async def confirm_web(order_id: UUID, data: Receipt, user: User = Depends(get_current_user),
                      db: AsyncSession = Depends(get_db)):
    order = await _locked_order(db, Order.id == order_id)
    return await _confirm(db, order, user, data.code, "web")


async def confirm_discord(db: AsyncSession, number: str, data: BotReceipt):
    order = await _locked_order(db, Order.order_number == number.upper())
    user = await db.scalar(select(User).where(User.discord_id == data.discord_id))
    return await _confirm(db, order, user, data.code, "discord")


async def _confirm(db, order, user, code, channel):
    if user is None or user.id != order.customer_id:
        raise HTTPException(403, "Only the customer on this order can confirm.")
    if order.refund_confirmed_at:
        raise HTTPException(409, "This refund has already been confirmed.")
    if not order.refund_code_digest or not order.refund_amount or order.gold_to_give_back < order.refund_amount:
        raise HTTPException(409, "No refund is awaiting confirmation.")
    now = _utc_now_naive()
    if order.refund_expires_at <= now:
        raise HTTPException(410, "This code has expired. Ask an admin for a new one with /ticket in Discord.")
    if not hmac.compare_digest(order.refund_code_digest, _digest(order, code)):
        raise HTTPException(400, "Invalid refund code.")
    db.add(Transaction(
        order_id=order.id, type=TransactionType.REFUND, gold_amount=order.refund_amount,
        character_received=order.character_name, realm_received=order.character_realm,
        confirmed_by=user.id, confirmed_at=now, payment_method=PaymentMethod.TRADE,
        notes=f"{'Cancelled order' if order.status == OrderStatus.CANCELLED else 'Part of a seat'} refund confirmed by customer via {channel}",
    ))
    order.gold_paid -= order.refund_amount
    order.refund_confirmed_at = now
    order.refund_code_digest = None
    return await _save(db, order, user, AuditAction.REFUND_CONFIRMED, channel)
