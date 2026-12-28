"""Admin payment and transaction endpoints."""

import logging

from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from uuid import UUID

import httpx

from app.config import get_settings
from app.database import get_db
from app.services.booster_payouts import guard_manual_payout, open_payouts, reservations
from app.models.user import User
from app.models.order import (
    Order, OrderStatus,
    OrderBooster, OrderBoosterStatus, PaymentStatus,
    _utc_now_naive,
)
from app.models.transaction import Transaction, TransactionType
from app.models.order import ActorType
from app.services.state_machine import execute_status_transition
from app.models.service import Service, ServiceCategory
from app.schemas.transaction import TransactionCreate, TransactionResponse
from app.permissions import require_permission, MANAGE_PAYMENTS
from app.services.marketing_service import marketing_service
from app.services.notification_service import notify_gift_card_delivered
from app.services.commission_service import calculate_commission, order_rate_bp, tier_rates
from app.services.payment_deadline import restart_period
from app.services.referral_service import announce_reward, pay_reward
from app.services.assembly_service import booster_share, estimate_payout_per_booster
from app.services.team_sync import announce_status
from app.routers.admin._helpers import BOT_WEBHOOK_URL

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/transactions", response_model=TransactionResponse)
async def record_transaction(
    data: TransactionCreate,
    background_tasks: BackgroundTasks,
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db),
):
    """Record a gold payment/transaction."""
    # Get order with service info
    result = await db.execute(
        select(Order)
        .options(selectinload(Order.service))
        .where(Order.id == data.order_id)
        .with_for_update()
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
        order_id=data.order_id,
        type=data.type,
        gold_amount=data.gold_amount,
        character_received=data.character_received,
        realm_received=data.realm_received,
        confirmed_by=admin.id,
        confirmed_at=_utc_now_naive(),
        notes=data.notes,
    )
    db.add(transaction)

    # Update order gold_paid
    old_status = order.status
    gift_card_created = None
    given = 0
    if data.type == TransactionType.PAYMENT:
        order.gold_paid += data.gold_amount
        given = await pay_reward(db, order)  # the order can be completed already
        # Auto-confirm if fully paid
        if order.gold_paid >= order.total_gold and order.status == OrderStatus.PENDING:
            await execute_status_transition(db, order, OrderStatus.CONFIRMED, ActorType.ADMIN, admin.id)

            # Check if this is a gift card order - auto-fulfill it
            if order.service and order.service.category == ServiceCategory.GIFT_CARD:
                gift_card, error = await marketing_service.fulfill_gift_card_order(db, order.id)
                if gift_card:
                    gift_card_created = gift_card
                    # The fulfill function already marks order as completed
                else:
                    logger.warning("Failed to fulfill gift card order %s: %s", order.order_number, error)

    elif data.type == TransactionType.REFUND:
        order.gold_paid -= data.gold_amount
        restart_period(order)  # what was given back has to be paid again

    await db.commit()
    await db.refresh(transaction)
    await announce_status(db, order, old_status, background_tasks)
    await announce_reward(db, order, background_tasks, given)

    # Send gift card notification if one was created
    if gift_card_created:
        recipient_name = None
        if order.selected_options:
            recipient_name = order.selected_options.get("recipient_name")
        await notify_gift_card_delivered(
            db=db,
            user_id=order.customer_id,
            gift_card_code=gift_card_created.code,
            gift_card_value=gift_card_created.initial_value,
            order_id=order.id,
            recipient_name=recipient_name,
        )

    # For payout transactions, notify booster via Discord webhook
    if data.type == TransactionType.PAYOUT and order.booster_id:
        try:
            # Get booster info
            booster_result = await db.execute(select(User).where(User.id == order.booster_id))
            booster = booster_result.scalar_one_or_none()

            # Get service name
            service_result = await db.execute(select(Service).where(Service.id == order.service_id))
            service = service_result.scalar_one_or_none()

            if booster and booster.discord_id:
                async with httpx.AsyncClient() as client:
                    await client.post(
                        f"{BOT_WEBHOOK_URL}/webhook/booster-payout",
                        json={
                            "booster_discord_id": booster.discord_id,
                            "order_number": order.order_number,
                            "gold_amount": data.gold_amount,
                            "character_received": data.character_received,
                            "realm_received": data.realm_received,
                            "service_name": order.sold_as(service),
                        },
                        headers={"X-Bot-Key": get_settings().bot_api_key},
                        timeout=10.0,
                    )
        except httpx.HTTPError as e:
            # Don't fail the transaction if webhook fails
            logger.warning("Failed to send payout webhook: %s", e)

    return TransactionResponse.model_validate(transaction)


@router.get("/transactions", response_model=list[TransactionResponse])
async def list_transactions(
    order_id: UUID | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db),
):
    """List transactions."""
    query = select(Transaction).order_by(Transaction.created_at.desc())
    if order_id:
        query = query.where(Transaction.order_id == order_id)

    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    transactions = result.scalars().all()

    return [TransactionResponse.model_validate(t) for t in transactions]


@router.get("/booster-earnings")
async def get_booster_earnings(
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db),
):
    """Get booster earnings for in_progress and completed orders.

    Aggregates earnings from OrderBooster records (multi-booster support).
    Falls back to legacy order.booster_id calculation for historical orders
    that predate the OrderBooster table.
    """
    # Query OrderBooster records for multi-booster support
    ob_query = (
        select(OrderBooster)
        .options(
            selectinload(OrderBooster.booster),
            selectinload(OrderBooster.order).selectinload(Order.service),
        )
        .where(
            OrderBooster.status.in_([
                OrderBoosterStatus.ACTIVE,
                OrderBoosterStatus.COMPLETED,
            ])
        )
        .join(Order, OrderBooster.order_id == Order.id)
        .where(
            Order.status.in_([OrderStatus.IN_PROGRESS, OrderStatus.COMPLETED])
        )
    )
    ob_result = await db.execute(ob_query)
    order_boosters = ob_result.scalars().all()

    # Collect order IDs covered by OrderBooster records so we can find
    # legacy orders that have no OrderBooster rows
    covered_order_ids = {ob.order_id for ob in order_boosters}

    # Legacy fallback: orders with booster_id but no OrderBooster records
    legacy_query = (
        select(Order)
        .options(selectinload(Order.booster), selectinload(Order.service))
        .where(
            Order.booster_id.isnot(None),
            Order.status.in_([OrderStatus.IN_PROGRESS, OrderStatus.COMPLETED]),
            Order.id.notin_(covered_order_ids) if covered_order_ids else Order.id.isnot(None),
        )
        .order_by(Order.created_at.desc())
    )
    legacy_result = await db.execute(legacy_query)
    legacy_orders = legacy_result.scalars().all()

    # Only legacy orders lack per-recipient payment records.
    payout_map: dict[UUID, int] = {}
    if legacy_orders:
        result = await db.execute(
            select(Transaction).where(
                Transaction.type == TransactionType.PAYOUT,
                Transaction.order_id.in_([order.id for order in legacy_orders]),
            )
        )
        for payout in result.scalars():
            payout_map[payout.order_id] = payout_map.get(payout.order_id, 0) + payout.gold_amount

    earnings = []
    booster_totals: dict[str, dict] = {}

    reserved = reservations(await open_payouts(db))
    # Process OrderBooster records (multi-booster path)
    for ob in order_boosters:
        booster = ob.booster
        order = ob.order
        if not booster or not order:
            continue

        service = order.service
        # In-progress amounts are estimates. Only completed, allocated rows are payable.
        booster_earnings = ob.payout_amount or 0
        if not booster_earnings and order.status == OrderStatus.IN_PROGRESS:
            booster_earnings = booster_share(order)
        paid_out = booster_earnings if ob.payment_status == PaymentStatus.PAID else 0
        unpaid = max(0, booster_earnings - paid_out)

        booster_id_str = str(booster.id)
        if booster_id_str not in booster_totals:
            booster_totals[booster_id_str] = {
                "booster_id": booster_id_str,
                "booster_name": booster.discord_username,
                "booster_avatar": booster.discord_avatar,
                "total_earnings": 0,
                "total_paid": 0,
                "total_unpaid": 0,
                "pending_payout": 0,
                "legacy_unpaid": 0,
                "in_progress": 0,
                "order_count": 0,
                "unpaid_order_ids": [],
            }
        summary = booster_totals[booster_id_str]
        summary["order_count"] += 1
        existing = reserved.get((ob.booster_id, order.id)) if unpaid else None
        if order.status == OrderStatus.COMPLETED and ob.status == OrderBoosterStatus.COMPLETED:
            summary["total_earnings"] += booster_earnings
            summary["total_paid"] += paid_out
            if existing:
                summary["pending_payout"] += unpaid
            elif unpaid > 0:
                summary["total_unpaid"] += unpaid
                summary["unpaid_order_ids"].append(str(order.id))
        else:
            summary["in_progress"] += booster_earnings

        earnings.append({
            "order_id": str(order.id),
            "order_booster_id": str(ob.id),
            "order_number": order.order_number,
            "status": order.status.value,
            "service_name": order.sold_as(service) or "Unknown",
            "booster_id": booster_id_str,
            "booster_name": booster.discord_username,
            "booster_avatar": booster.discord_avatar,
            "gold_paid": order.gold_paid,
            "booster_earnings": booster_earnings,
            "paid_out": booster_earnings - unpaid,
            "unpaid": unpaid,
            "payment_status": ob.payment_status.value,
            "payout_status": ("expired" if existing.is_expired else existing.status.value) if existing else None,
            "required_boosters": order.required_boosters,
            "created_at": order.created_at.isoformat(),
            "completed_at": order.completed_at.isoformat() if order.completed_at else None,
        })

    # Process legacy orders (single-booster, no OrderBooster records)
    for order in legacy_orders:
        booster = order.booster
        if not booster:
            continue

        service = order.service
        # A finished one keeps its figure. The settlement still has to give the others their share.
        if order.status == OrderStatus.COMPLETED:
            booster_earnings = estimate_payout_per_booster(
                order.gold_paid, 1, get_settings().booster_earnings_rate_bp
            )
        else:
            booster_earnings = booster_share(order)
        paid_out = payout_map.get(order.id, 0)
        unpaid = max(0, booster_earnings - paid_out)

        booster_id_str = str(booster.id)
        if booster_id_str not in booster_totals:
            booster_totals[booster_id_str] = {
                "booster_id": booster_id_str,
                "booster_name": booster.discord_username,
                "booster_avatar": booster.discord_avatar,
                "total_earnings": 0,
                "total_paid": 0,
                "total_unpaid": 0,
                "pending_payout": 0,
                "legacy_unpaid": 0,
                "in_progress": 0,
                "order_count": 0,
                "unpaid_order_ids": [],
            }
        summary = booster_totals[booster_id_str]
        summary["order_count"] += 1
        if order.status == OrderStatus.COMPLETED:
            summary["total_earnings"] += booster_earnings
            summary["total_paid"] += paid_out
            # Manual reconciliation only. There is no participation to lock.
            summary["legacy_unpaid"] += unpaid
        else:
            summary["in_progress"] += booster_earnings

        earnings.append({
            "order_id": str(order.id),
            "order_booster_id": None,
            "order_number": order.order_number,
            "status": order.status.value,
            "service_name": order.sold_as(service) or "Unknown",
            "booster_id": booster_id_str,
            "booster_name": booster.discord_username,
            "booster_avatar": booster.discord_avatar,
            "gold_paid": order.gold_paid,
            "booster_earnings": booster_earnings,
            "paid_out": paid_out,
            "unpaid": unpaid,
            "payment_status": "unpaid" if unpaid else "paid",
            "required_boosters": 1,
            "created_at": order.created_at.isoformat(),
            "completed_at": order.completed_at.isoformat() if order.completed_at else None,
        })

    return {
        "orders": earnings,
        "booster_totals": list(booster_totals.values()),
    }


@router.patch("/order-boosters/{order_booster_id}/payment-status")
async def update_booster_payment_status(
    order_booster_id: UUID,
    payment_status: str = Body(..., embed=True, max_length=20),
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db),
):
    # Keep a clear conflict response for stale clients with the former shortcuts.
    raise HTTPException(409, "Use Booster Pays. Payment status follows the booster receipt.")


@router.post("/orders/{order_id}/pay-all")
async def pay_all_boosters(
    order_id: UUID,
    admin: User = require_permission(MANAGE_PAYMENTS),
):
    raise HTTPException(409, "Use the payout queue to generate a receipt for each booster.")


@router.get("/advertiser-earnings")
async def get_advertiser_earnings(
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db),
):
    """Get advertiser earnings for orders with advertisers assigned."""
    # Get all orders with advertisers assigned - EAGER LOAD advertiser and service
    query = select(Order).options(
        selectinload(Order.advertiser),
        selectinload(Order.service),
    ).where(
        Order.advertiser_id.isnot(None),
        Order.status.in_([OrderStatus.IN_PROGRESS, OrderStatus.COMPLETED]),
    ).order_by(Order.created_at.desc())

    result = await db.execute(query)
    orders = result.scalars().all()

    # Get all advertiser payments to calculate paid amounts
    from app.models.advertiser_payment import AdvertiserPayment, AdvertiserPaymentStatus
    payment_query = select(AdvertiserPayment).where(
        AdvertiserPayment.status == AdvertiserPaymentStatus.CONFIRMED.value
    )
    payment_result = await db.execute(payment_query)
    payments = payment_result.scalars().all()

    # Create a map of advertiser_id -> total paid
    paid_map = {}
    for payment in payments:
        if payment.advertiser_id not in paid_map:
            paid_map[payment.advertiser_id] = 0
        paid_map[payment.advertiser_id] += payment.amount

    # Build response with advertiser earnings
    rates = await tier_rates(db)
    earnings = []
    advertiser_totals = {}  # Track totals by advertiser

    for order in orders:
        advertiser = order.advertiser  # Already loaded via selectinload
        if not advertiser:
            continue

        service = order.service  # Already loaded via selectinload

        rate_bp = order_rate_bp(order, rates[advertiser.advertiser_tier])
        rate = rate_bp / 10000
        advertiser_earnings = calculate_commission(order.gold_paid, rate_bp)

        # Track totals by advertiser
        if str(advertiser.id) not in advertiser_totals:
            advertiser_totals[str(advertiser.id)] = {
                "id": str(advertiser.id),
                "discord_username": advertiser.discord_username,
                "discord_avatar": advertiser.discord_avatar,
                "advertiser_tier": advertiser.advertiser_tier.value,
                "total_earnings": 0,
                "total_paid": paid_map.get(advertiser.id, 0),
                "unpaid": 0,
                "completed_orders": 0,
                "in_progress_orders": 0,
                "unpaid_order_ids": [],
            }

        if order.status == OrderStatus.COMPLETED:
            advertiser_totals[str(advertiser.id)]["total_earnings"] += advertiser_earnings
            advertiser_totals[str(advertiser.id)]["completed_orders"] += 1
            advertiser_totals[str(advertiser.id)]["unpaid_order_ids"].append(str(order.id))
        else:
            advertiser_totals[str(advertiser.id)]["in_progress_orders"] += 1

        earnings.append({
            "order_id": str(order.id),
            "order_number": order.order_number,
            "status": order.status.value,
            "service_name": order.sold_as(service) or "[Custom]",
            "advertiser_id": str(advertiser.id),
            "advertiser_name": advertiser.discord_username,
            "gold_paid": order.gold_paid,
            "commission_rate": rate,
            "advertiser_earnings": advertiser_earnings,
            "created_at": order.created_at.isoformat(),
            "completed_at": order.completed_at.isoformat() if order.completed_at else None,
        })

    # Calculate unpaid for each advertiser
    for adv_id, totals in advertiser_totals.items():
        totals["unpaid"] = max(0, totals["total_earnings"] - totals["total_paid"])

    return {
        "orders": earnings,
        "advertisers": list(advertiser_totals.values()),
    }
