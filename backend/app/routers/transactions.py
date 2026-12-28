from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from sqlalchemy.orm import selectinload
from uuid import UUID
from datetime import datetime, timezone
import httpx
import logging

logger = logging.getLogger(__name__)

from app.config import get_settings
from app.database import get_db
from app.services.booster_payouts import guard_manual_payout
from app.models.user import User, UserRole
from app.models.order import Order, OrderStatus, OrderBooster, ActorType, FORMER_BOOSTER_STATUSES
from app.services.payment_deadline import restart_period, set_price
from app.services.referral_service import announce_reward, pay_reward
from app.services.state_machine import execute_status_transition
from app.services.team_sync import announce_status
from app.models.transaction import Transaction, TransactionType
from app.models.service import Service
from app.schemas.transaction import (
    TransactionCreate,
    TransactionResponse,
    TransactionWithOrderResponse,
    TransactionListResponse
)
from app.services.auth import get_current_user, get_admin_user, has_role
from app.permissions import require_permission, MANAGE_PAYMENTS

_settings = get_settings()
BOT_WEBHOOK_URL = _settings.bot_webhook_url

router = APIRouter(prefix="/transactions", tags=["Transactions"])


@router.get("", response_model=TransactionListResponse)
async def list_transactions(
    order_id: UUID | None = None,
    type: TransactionType | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db)
):
    """List all transactions (admin only)."""
    query = select(Transaction).options(
        selectinload(Transaction.order).selectinload(Order.service),
        selectinload(Transaction.order).selectinload(Order.customer),
    )

    if order_id:
        query = query.where(Transaction.order_id == order_id)
    if type:
        query = query.where(Transaction.type == type)

    # Count total
    count_result = await db.execute(select(func.count()).select_from(query.subquery()))
    total = count_result.scalar() or 0

    # Paginate
    query = query.order_by(Transaction.created_at.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    transactions = result.scalars().all()

    # Batch-load confirmers to avoid N+1
    confirmer_ids = {t.confirmed_by for t in transactions if t.confirmed_by}
    confirmers_map = {}
    if confirmer_ids:
        confirmer_result = await db.execute(
            select(User).where(User.id.in_(confirmer_ids))
        )
        confirmers_map = {u.id: u for u in confirmer_result.scalars().all()}

    # Build response with order info
    response_list = []
    for t in transactions:
        t_dict = {
            "id": t.id,
            "order_id": t.order_id,
            "type": t.type,
            "gold_amount": t.gold_amount,
            "paid_by_discord_id": t.paid_by_discord_id,
            "paid_by_character": t.paid_by_character,
            "paid_by_realm": t.paid_by_realm,
            "character_received": t.character_received,
            "realm_received": t.realm_received,
            "payment_method": t.payment_method,
            "screenshot_url": t.screenshot_url,
            "confirmed_by": t.confirmed_by,
            "confirmed_by_discord_id": t.confirmed_by_discord_id,
            "confirmed_at": t.confirmed_at,
            "notes": t.notes,
            "created_at": t.created_at,
            "order_number": t.order.order_number if t.order else None,
            "service_name": None,
            "customer_discord_id": None,
            "confirmed_by_discord_username": None
        }

        # Get confirmer's Discord username (batch loaded below)
        if t.confirmed_by:
            confirmer = confirmers_map.get(t.confirmed_by)
            if confirmer:
                t_dict["confirmed_by_discord_username"] = confirmer.discord_username

        # Get order details from eagerly loaded relations
        if t.order:
            t_dict["service_name"] = t.order.sold_as(t.order.service)
            if t.order.customer:
                t_dict["customer_discord_id"] = t.order.customer.discord_id

        response_list.append(TransactionWithOrderResponse(**t_dict))

    return TransactionListResponse(
        transactions=response_list,
        total=total,
        page=page,
        page_size=page_size
    )


@router.get("/{transaction_id}", response_model=TransactionWithOrderResponse)
async def get_transaction(
    transaction_id: UUID,
    user: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db)
):
    """Get a specific transaction."""
    result = await db.execute(
        select(Transaction)
        .options(selectinload(Transaction.order))
        .where(Transaction.id == transaction_id)
    )
    transaction = result.scalar_one_or_none()

    if not transaction:
        raise HTTPException(status_code=404, detail="Transaction not found")

    t_dict = {
        "id": transaction.id,
        "order_id": transaction.order_id,
        "type": transaction.type,
        "gold_amount": transaction.gold_amount,
        "paid_by_discord_id": transaction.paid_by_discord_id,
        "paid_by_character": transaction.paid_by_character,
        "paid_by_realm": transaction.paid_by_realm,
        "character_received": transaction.character_received,
        "realm_received": transaction.realm_received,
        "payment_method": transaction.payment_method,
        "screenshot_url": transaction.screenshot_url,
        "confirmed_by": transaction.confirmed_by,
        "confirmed_by_discord_id": transaction.confirmed_by_discord_id,
        "confirmed_at": transaction.confirmed_at,
        "notes": transaction.notes,
        "created_at": transaction.created_at,
        "order_number": transaction.order.order_number if transaction.order else None,
        "service_name": None,
        "customer_discord_id": None
    }

    return TransactionWithOrderResponse(**t_dict)


@router.post("", response_model=TransactionResponse)
async def create_transaction(
    data: TransactionCreate,
    background_tasks: BackgroundTasks,
    user: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db)
):
    """Create a new transaction (admin only)."""
    # Get order by ID or order_number
    order = None
    if data.order_id:
        result = await db.execute(select(Order).where(Order.id == data.order_id).with_for_update())
        order = result.scalar_one_or_none()
    elif data.order_number:
        result = await db.execute(
            select(Order).where(Order.order_number == data.order_number.upper()).with_for_update()
        )
        order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.status == OrderStatus.CANCELLED:
        raise HTTPException(409, "Use the customer refund flow for cancelled orders.")

    if data.type == TransactionType.PAYOUT:
        await guard_manual_payout(db, order.id)

    # Create transaction
    transaction = Transaction(
        order_id=order.id,
        type=data.type,
        gold_amount=data.gold_amount,
        paid_by_discord_id=data.paid_by_discord_id,
        paid_by_character=data.paid_by_character,
        paid_by_realm=data.paid_by_realm,
        character_received=data.character_received,
        realm_received=data.realm_received,
        payment_method=data.payment_method,
        screenshot_url=data.screenshot_url,
        confirmed_by=user.id,
        confirmed_by_discord_id=user.discord_id,
        confirmed_at=datetime.now(timezone.utc).replace(tzinfo=None),
        notes=data.notes
    )

    db.add(transaction)

    # Update total_gold if provided (price negotiation)
    if data.total_gold is not None:
        set_price(order, data.total_gold)

    # Handle different transaction types
    old_status = order.status
    given = 0
    if data.type == TransactionType.PAYMENT:
        order.gold_paid = (order.gold_paid or 0) + data.gold_amount
        given = await pay_reward(db, order)  # the order can be completed already
        # If fully paid and order is pending, confirm it
        if order.gold_paid >= order.total_gold and order.status == OrderStatus.PENDING:
            await execute_status_transition(db, order, OrderStatus.CONFIRMED, ActorType.ADMIN, user.id)
    elif data.type == TransactionType.REFUND:
        order.gold_paid = max(0, (order.gold_paid or 0) - data.gold_amount)
        restart_period(order)  # what was given back has to be paid again
    # PAYOUT doesn't modify order.gold_paid

    await db.commit()
    await db.refresh(transaction)
    await announce_status(db, order, old_status, background_tasks)
    await announce_reward(db, order, background_tasks, given)

    # For payout transactions, notify booster via Discord webhook
    logger.info("Transaction type: %s, Order booster_id: %s", data.type, order.booster_id)
    if data.type == TransactionType.PAYOUT and order.booster_id:
        logger.info("Payout detected for order %s, sending webhook", order.order_number)
        try:
            # Get booster info
            booster_result = await db.execute(select(User).where(User.id == order.booster_id))
            booster = booster_result.scalar_one_or_none()

            # Get service name
            service_result = await db.execute(select(Service).where(Service.id == order.service_id))
            service = service_result.scalar_one_or_none()

            logger.info("Booster: %s, Discord ID: %s", booster.discord_username if booster else "None", booster.discord_id if booster else "None")

            if booster and booster.discord_id:
                async with httpx.AsyncClient() as client:
                    response = await client.post(
                        f"{BOT_WEBHOOK_URL}/webhook/booster-payout",
                        json={
                            "booster_discord_id": booster.discord_id,
                            "order_number": order.order_number,
                            "gold_amount": data.gold_amount,
                            "character_received": data.character_received,
                            "realm_received": data.realm_received,
                            "service_name": order.sold_as(service)
                        },
                        headers={"X-Bot-Key": get_settings().bot_api_key},
                        timeout=10.0
                    )
                    logger.info("Webhook response: %s - %s", response.status_code, response.text)
        except httpx.HTTPError as e:
            # Don't fail the transaction if webhook fails
            logger.warning("Failed to send payout notification: %s", e)

    return TransactionResponse.model_validate(transaction)


@router.get("/order/{order_number}", response_model=list[TransactionResponse])
async def get_order_transactions(
    order_number: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get all transactions for an order."""
    # Get order
    result = await db.execute(
        select(Order).where(Order.order_number == order_number.upper())
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    query = select(Transaction).where(Transaction.order_id == order.id)

    # Check access - combined ownership guard
    if not has_role(user, "admin"):
        is_customer = order.customer_id == user.id
        is_advertiser = order.advertiser_id == user.id
        is_lead = order.booster_id == user.id
        ob_result = await db.execute(
            select(OrderBooster.id).where(
                OrderBooster.order_id == order.id,
                OrderBooster.booster_id == user.id,
                OrderBooster.status.notin_(FORMER_BOOSTER_STATUSES),
            ).limit(1)
        )
        is_participant = ob_result.scalar_one_or_none() is not None
        has_access = is_customer or is_advertiser or is_lead or is_participant
        if not has_access:
            raise HTTPException(status_code=403, detail="Access denied")
        # A payout does not say whose it is. Each booster has their own in the order and in their earnings.
        query = query.where(Transaction.type != TransactionType.PAYOUT)

    # Get transactions
    result = await db.execute(query.order_by(Transaction.created_at.desc()))
    transactions = result.scalars().all()

    return [TransactionResponse.model_validate(t) for t in transactions]


@router.get("/stats/summary")
async def get_transaction_stats(
    user: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db)
):
    """Get transaction statistics."""
    # Total payments received
    payments_result = await db.execute(
        select(func.sum(Transaction.gold_amount))
        .where(Transaction.type == TransactionType.PAYMENT)
    )
    total_payments = payments_result.scalar() or 0

    # Reserve cancelled in-game payments until the customer receipt is recorded.
    pending_refunds = await db.scalar(
        select(func.sum(Order.gold_paid)).where(
            Order.status == OrderStatus.CANCELLED, Order.gold_paid > 0
        )
    ) or 0

    # Total refunds
    refunds_result = await db.execute(
        select(func.sum(Transaction.gold_amount))
        .where(Transaction.type == TransactionType.REFUND)
    )
    total_refunds = refunds_result.scalar() or 0

    # Total payouts to boosters
    payouts_result = await db.execute(
        select(func.sum(Transaction.gold_amount))
        .where(Transaction.type == TransactionType.PAYOUT)
    )
    total_payouts = payouts_result.scalar() or 0

    # Transaction count
    count_result = await db.execute(select(func.count(Transaction.id)))
    total_count = count_result.scalar() or 0

    # Payments by receiving character
    by_character = await db.execute(
        select(
            Transaction.character_received,
            Transaction.realm_received,
            func.sum(Transaction.gold_amount).label("total"),
            func.count(Transaction.id).label("count")
        )
        .where(Transaction.type == TransactionType.PAYMENT)
        .group_by(Transaction.character_received, Transaction.realm_received)
        .order_by(func.sum(Transaction.gold_amount).desc())
        .limit(10)
    )
    top_receivers = [
        {
            "character": row.character_received,
            "realm": row.realm_received,
            "total_gold": row.total,
            "transaction_count": row.count
        }
        for row in by_character
    ]

    return {
        "total_payments_received": total_payments,
        "total_refunds": total_refunds,
        "pending_refunds": pending_refunds,
        "available_gold": total_payments - total_refunds - total_payouts - pending_refunds,
        "total_payouts": total_payouts,
        "net_gold": total_payments - total_refunds - total_payouts,
        "total_transactions": total_count,
        "top_receiving_characters": top_receivers
    }
