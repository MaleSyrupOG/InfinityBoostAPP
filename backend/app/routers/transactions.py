from typing import Literal, Sequence

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import Row, String, and_, case, cast, func, select, union_all
from sqlalchemy.orm import selectinload
from uuid import UUID

from app.database import get_db
from app.list_pages import Direction, Search, has_text, in_order
from app.services.accounts import GONE
from app.services.collected_orders import may_undo, never_arrived
from app.models.advertiser_payment import AdvertiserPayment, AdvertiserPaymentStatus
from app.models.user import User
from app.models.order import Order, OrderBooster, FORMER_BOOSTER_STATUSES
from app.services.commission_service import OF_ORDER
from app.services.ledger import announce_written, write_down
from app.services.refunds_to_give import owed_refunds
from app.models.transaction import Transaction, TransactionType
from app.schemas.transaction import (
    Movement,
    TransactionCreate,
    TransactionResponse,
    TransactionWithOrderResponse,
    TransactionListResponse
)
from app.services.auth import get_current_user
from app.permissions import MANAGE_PAYMENTS, has_permission, leaves_its_gold, refuse_unless_can, require_permission

router = APIRouter(prefix="/transactions", tags=["Transactions"])

# What each kind of row is called: the web shows it, and it is searched and put in order by it
LEDGER_NAMES = {TransactionType.PAYMENT: "Payment", TransactionType.REFUND: "Refund", TransactionType.PAYOUT: "Booster Payout"}


def _name_of(who):
    return select(User.discord_username).where(User.id == who).scalar_subquery()


def _movements():
    """Every movement of gold as a row: the ledger of the orders, and what the advertisers got, kept and paid back. The figures of the page
    are the sums of these rows. It is only what puts them in order and finds them: _shown reads the rest."""
    character = Transaction.character_received + "-" + Transaction.realm_received
    booster = func.coalesce(_name_of(Transaction.booster_id), _name_of(Order.booster_id))
    with_a_code = and_(Transaction.type == TransactionType.PAYOUT, Transaction.confirmed_by.is_(None))  # its booster confirmed it
    ledger = select(
        Transaction.id.label("id"), Transaction.created_at.label("at"), Transaction.order_id.label("order_id"), Order.order_number.label("number"),
        func.lower(cast(Transaction.type, String)).label("kind"), case(*((Transaction.type == kind, name) for kind, name in LEDGER_NAMES.items())).label("name"),
        Transaction.gold_amount.label("gold"),
        case(
            (func.coalesce(never_arrived(), False), Transaction.character_received),  # its advertiser has it
            # An admin confirmed it, and nobody wrote the character
            (and_(Transaction.type == TransactionType.PAYMENT, Transaction.realm_received == "N/A"), "The platform"),
            (Transaction.type == TransactionType.PAYMENT, character), (Transaction.type == TransactionType.REFUND, _name_of(Order.customer_id)),
            else_=func.coalesce(booster, character),
        ).label("received_by"),
        case((with_a_code, booster), else_=_name_of(Transaction.confirmed_by)).label("confirmed_by"),
    ).join(Order, Order.id == Transaction.order_id)
    theirs, is_payout = _name_of(AdvertiserPayment.advertiser_id), and_(AdvertiserPayment.kept_order_id.is_(None), AdvertiserPayment.amount > 0)
    advertisers = select(
        AdvertiserPayment.id, func.coalesce(AdvertiserPayment.confirmed_at, AdvertiserPayment.created_at), OF_ORDER, Order.order_number,
        case((is_payout, "advertiser_payout"), (AdvertiserPayment.amount < 0, "paid_back"), else_="commission_kept"),
        case((is_payout, "Advertiser Payout"), (AdvertiserPayment.amount < 0, "Paid Back"), else_="Commission Kept"),
        AdvertiserPayment.amount,
        case((AdvertiserPayment.amount < 0, "The platform, from " + theirs), else_=theirs),
        case((is_payout, theirs), else_=_name_of(AdvertiserPayment.admin_id)),
    ).outerjoin(Order, Order.id == OF_ORDER).where(AdvertiserPayment.status == AdvertiserPaymentStatus.CONFIRMED.value)
    return union_all(ledger, advertisers).subquery("movements")


_ROW = _movements().c
# The columns that put the list in order, by the name that each one has in it
_ORDER_OF = {"created_at": _ROW.at, "order_number": _ROW.number, "type": _ROW.name, "gold_amount": _ROW.gold}


async def _shown(db: AsyncSession, user: User, rows: Sequence[Row]) -> list[TransactionWithOrderResponse]:
    """These rows with everything that is known of them, in the same order."""
    ids = [row.id for row in rows]
    lines = {one.id: one for one in await db.scalars(select(Transaction).options(selectinload(Transaction.booster)).where(Transaction.id.in_(ids)))}
    payouts = {one.id: one for one in await db.scalars(select(AdvertiserPayment).where(AdvertiserPayment.id.in_(ids)))}
    orders = {one.id: one for one in await db.scalars(
        select(Order).options(selectinload(Order.service), selectinload(Order.customer)).where(Order.id.in_({row.order_id for row in rows if row.order_id}))
    )}
    shown = []
    for row in rows:
        line, payout, order = lines.get(row.id), payouts.get(row.id), orders.get(row.order_id)
        if not line and not payout:  # undone since the list was read
            continue
        said = {
            "id": row.id, "order_id": row.order_id, "order_number": row.number, "type": row.kind, "type_name": row.name, "gold_amount": row.gold,
            "received_by": row.received_by, "created_at": row.at, "confirmed_by_discord_username": row.confirmed_by,
        }
        if line:
            is_with_somebody = line.type != TransactionType.PAYMENT and line.realm_received not in ("N/A", GONE)
            said |= {
                "received_with": f"{line.character_received}-{line.realm_received}" if is_with_somebody else None,
                "booster_discord_username": line.booster and line.booster.discord_username,
                **{name: getattr(line, name) for name in (
                    "paid_by_discord_id", "paid_by_character", "paid_by_realm", "character_received", "realm_received", "payment_method",
                    "screenshot_url", "confirmed_by", "confirmed_by_discord_id", "confirmed_at", "notes",
                )},
            }
            undone, is_own = line.type == TransactionType.PAYMENT and may_undo(order), leaves_its_gold(user, order)
            said |= {"can_undo": undone and not is_own, "another_undoes": undone and is_own}
        else:
            said |= {
                "confirmed_by": payout.advertiser_id if row.kind == "advertiser_payout" else payout.admin_id, "confirmed_at": payout.confirmed_at, "notes": payout.notes, "payment_method": None,
                "character_received": row.received_by, "realm_received": "N/A",
                **dict.fromkeys(("paid_by_discord_id", "paid_by_character", "paid_by_realm", "screenshot_url", "confirmed_by_discord_id")),
            }
        if order:
            said |= {"service_name": order.sold_as(order.service), "customer_discord_id": order.customer and order.customer.discord_id}
        shown.append(TransactionWithOrderResponse(**said))
    return shown


@router.get("", response_model=TransactionListResponse)
async def list_transactions(
    order_id: UUID | None = None,
    type: Movement | None = None,
    search: Search = None,
    sort: Literal[tuple(_ORDER_OF)] | None = None,
    direction: Direction = "asc",
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db)
):
    """Every movement of gold (admin only): the ledger of the orders and the payouts of the advertisers."""
    wanted = []
    if order_id:
        wanted.append(_ROW.order_id == order_id)
    if type:
        wanted.append(_ROW.kind == type)
    if search:
        wanted.append(has_text(search, _ROW.number, _ROW.name, _ROW.received_by, _ROW.confirmed_by))
    total = await db.scalar(select(func.count()).select_from(select(_ROW.id).where(*wanted).subquery()))
    query = in_order(select(*_ROW).where(*wanted), _ORDER_OF, sort, direction, _ROW.at, _ROW.id)
    rows = (await db.execute(query.offset((page - 1) * page_size).limit(page_size))).all()
    return TransactionListResponse(transactions=await _shown(db, user, rows), total=total, page=page, page_size=page_size)


@router.get("/{transaction_id}", response_model=TransactionWithOrderResponse)
async def get_transaction(
    transaction_id: UUID,
    user: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db)
):
    """Get a specific transaction."""
    rows = (await db.execute(select(*_ROW).where(_ROW.id == transaction_id))).all()
    shown = await _shown(db, user, rows)
    if not shown:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return shown[0]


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

    # Who paid, with which character and what was seen of it is for who manages the payments. So are the notes: who looked at it, or that its
    # gold came without a code
    left_out = {} if manages_payments else dict.fromkeys((
        "paid_by_discord_id", "paid_by_character", "paid_by_realm", "screenshot_url", "confirmed_by_discord_id", "notes",
    ))
    return [TransactionResponse.model_validate(t).model_copy(update=left_out) for t in transactions]


@router.get("/stats/summary")
async def get_transaction_stats(
    user: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db)
):
    """Get transaction statistics."""
    # Each figure is the sum of its rows in the list
    gold = {kind: int(total) for kind, total in (await db.execute(select(_ROW.kind, func.sum(_ROW.gold)).group_by(_ROW.kind))).all()}
    payments, refunds, payouts = (gold.get(kind, 0) for kind in ("payment", "refund", "payout"))
    advertisers = sum(gold.get(kind, 0) for kind in ("advertiser_payout", "commission_kept", "paid_back"))

    # Payments by receiving character
    by_character = await db.execute(
        select(
            Transaction.character_received,
            Transaction.realm_received,
            func.sum(Transaction.gold_amount).label("total"),
            func.count(Transaction.id).label("count")
        )
        # Without a realm it is no character: what an advertiser kept, or a payment that an admin confirmed
        .where(Transaction.type == TransactionType.PAYMENT, Transaction.realm_received != "N/A")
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
        "total_payments_received": payments,
        "total_refunds": refunds,
        "total_payouts": payouts,
        "total_advertiser_payouts": advertisers,
        "net_gold": payments - refunds - payouts - advertisers,
        "pending_refunds": await owed_refunds(db),  # of the net gold, what is of the customers
        "top_receiving_characters": top_receivers,
    }
