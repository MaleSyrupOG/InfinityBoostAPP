from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.orm import selectinload
from uuid import UUID

from app.database import get_db
from app.list_pages import Direction, Search, has_text, in_order
from app.services.collected_orders import may_undo, never_arrived
from app.models.advertiser_payment import AdvertiserPayment, AdvertiserPaymentStatus
from app.models.user import User, UserRole
from app.models.order import Order, OrderBooster, FORMER_BOOSTER_STATUSES
from app.services.ledger import announce_written, write_down
from app.services.order_service import owed_refunds
from app.models.transaction import Transaction, TransactionType
from app.schemas.transaction import (
    TransactionCreate,
    TransactionResponse,
    TransactionWithOrderResponse,
    TransactionListResponse
)
from app.services.auth import get_current_user
from app.permissions import MANAGE_PAYMENTS, has_permission, leaves_its_gold, refuse_unless_can, require_permission

router = APIRouter(prefix="/transactions", tags=["Transactions"])

_number = select(Order.order_number).where(Order.id == Transaction.order_id).correlate(Transaction).scalar_subquery()
_who_confirmed = select(User.discord_username).where(User.id == Transaction.confirmed_by).correlate(Transaction).scalar_subquery()
# The columns that put the list in order, by the name that each one has in it
_ORDER_OF = {"created_at": Transaction.created_at, "order_number": _number, "type": Transaction.type, "gold_amount": Transaction.gold_amount}


@router.get("", response_model=TransactionListResponse)
async def list_transactions(
    order_id: UUID | None = None,
    type: TransactionType | None = None,
    search: Search = None,
    sort: Literal[tuple(_ORDER_OF)] | None = None,
    direction: Direction = "asc",
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db)
):
    """List all transactions (admin only)."""
    query = select(Transaction).options(
        selectinload(Transaction.order).selectinload(Order.service),
        selectinload(Transaction.order).selectinload(Order.customer),
        selectinload(Transaction.booster),
    )

    if order_id:
        query = query.where(Transaction.order_id == order_id)
    if type:
        query = query.where(Transaction.type == type)
    if search:
        query = query.where(has_text(search, _number, cast(Transaction.type, String), _who_confirmed))

    # Count total
    count_result = await db.execute(select(func.count()).select_from(query.subquery()))
    total = count_result.scalar() or 0

    # Paginate
    query = in_order(query, _ORDER_OF, sort, direction, Transaction.created_at, Transaction.id)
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
            "confirmed_by_discord_username": None,
            "booster_discord_username": t.booster and t.booster.discord_username,
        }

        # Get confirmer's Discord username (batch loaded below)
        if t.confirmed_by:
            confirmer = confirmers_map.get(t.confirmed_by)
            if confirmer:
                t_dict["confirmed_by_discord_username"] = confirmer.discord_username

        # Get order details from eagerly loaded relations
        if t.order:
            t_dict["service_name"] = t.order.sold_as(t.order.service)
            undone, is_own = t.type == TransactionType.PAYMENT and may_undo(t.order), leaves_its_gold(user, t.order)
            t_dict["can_undo"], t_dict["another_undoes"] = undone and not is_own, undone and is_own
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
        .options(selectinload(Transaction.order), selectinload(Transaction.booster))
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
        "customer_discord_id": None,
        "booster_discord_username": transaction.booster and transaction.booster.discord_username,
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

    written = await write_down(db, order, data, user, "web")
    await db.commit()
    await db.refresh(written.transaction)
    await announce_written(db, order, written, background_tasks)

    return TransactionResponse.model_validate(written.transaction)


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
    manages_payments = has_permission(user, MANAGE_PAYMENTS)

    # Check access - combined ownership guard
    if not manages_payments:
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
        is_participant = ob_result.scalar_one_or_none() is not None and order.takes_a_booster
        has_access = is_customer or is_advertiser or is_lead or is_participant
        if not has_access:
            refuse_unless_can(user, MANAGE_PAYMENTS, "Access denied")
        # A payout does not say whose it is. Each booster has their own in the order and in their earnings. A refund is
        # between the customer and the admins.
        query = query.where(Transaction.type != TransactionType.PAYOUT)
        if not is_customer:
            query = query.where(Transaction.type != TransactionType.REFUND)
        if order.was_collected:  # what its advertiser kept is one of them, and it is their commission
            query = query.where(Transaction.type != TransactionType.PAYMENT)

    # Get transactions
    result = await db.execute(query.order_by(Transaction.created_at.desc()))
    transactions = result.scalars().all()

    # The notes are of the admins: who looked at it, or that its gold came without a code
    return [
        TransactionResponse.model_validate(t).model_copy(update={} if manages_payments else {"notes": None}) for t in transactions
    ]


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

    # It is still in the hands of the platform, and it is not its own.
    pending_refunds = await owed_refunds(db)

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

    # And to the advertisers, with what they kept of the orders that they collected
    advertisers = int(await db.scalar(
        select(func.sum(AdvertiserPayment.amount)).where(AdvertiserPayment.status == AdvertiserPaymentStatus.CONFIRMED.value)
    ) or 0)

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
        .where(Transaction.type == TransactionType.PAYMENT, or_(Transaction.notes.is_(None), ~never_arrived()))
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
        "available_gold": total_payments - total_refunds - total_payouts - advertisers - pending_refunds,
        "total_payouts": total_payouts,
        "total_advertiser_payouts": advertisers,
        "net_gold": total_payments - total_refunds - total_payouts - advertisers,
        "total_transactions": total_count,
        "top_receiving_characters": top_receivers
    }
