"""Admin payment endpoints."""

import logging
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload
from uuid import UUID

from app.database import get_db
from app.middleware import rate_limit_payment_mutations
from app.services.audit_service import log_user_event
from app.services.booster_payouts import job_name, most_by_hand, open_payouts, reservations
from app.models.audit import AuditAction
from app.models.marketing import Affiliate
from app.models.notification import NotificationType
from app.models.user import User
from app.models.order import (
    Order, OrderStatus,
    OrderBooster, OrderBoosterStatus, PaymentStatus,
)
from app.models.transaction import Transaction, TransactionType
from app.permissions import refuse_to_pay_oneself, require_permission, MANAGE_PAYMENTS
from app.services.auth import has_role
from app.services.commission_service import (
    calculate_commission, order_rate_bp, orders_on_their_way, paid_commissions, paid_out, settled, tier_rates, waiting_commissions,
)
from app.services.notification_service import notify_person
from app.services.owed_gold import owed_now
from app.services.assembly_service import booster_share
from app.websocket import manager

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/owed")
async def get_owed(
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db),
):
    """Who waits for gold that nobody has sent, and the payouts that are open."""
    return await owed_now(db)


def _of_a_run(unpaid: int) -> str:
    """How the row of a raid run is paid. A seat that went back whole pays nothing, so nobody confirms it: it does not count."""
    return (PaymentStatus.UNPAID if unpaid else PaymentStatus.PAID).value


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
    of_a_run: dict[tuple[UUID, UUID], dict] = {}  # its row for each booster: all of its seats are one job, which is paid at once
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
        summary, run = booster_totals[booster_id_str], of_a_run.get((order.raid_run_id, ob.booster_id))
        summary["order_count"] += run is None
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
        payout_status = ("expired" if existing.is_expired else existing.status.value) if existing else None

        if run:
            run["seats"] += 1
            run["order_number"] = job_name(order.order_number, order.raid_run.number, run["seats"])
            for name, more in (
                ("gold_paid", order.gold_paid), ("booster_earnings", booster_earnings), ("paid_out", booster_earnings - unpaid), ("unpaid", unpaid),
            ):
                run[name] += more
            run["payment_status"] = _of_a_run(run["unpaid"])
            run["payout_status"] = run["payout_status"] or payout_status
            continue
        earnings.append({
            "order_id": str(order.id),
            "order_booster_id": str(ob.id),
            "order_number": order.order_number,
            "run_number": order.raid_run.number if order.raid_run else None,
            "status": order.status.value,
            "service_name": order.sold_as(service) if order.takes_a_booster else service.name,
            "booster_id": booster_id_str,
            "booster_name": booster.discord_username,
            "booster_avatar": booster.discord_avatar,
            "gold_paid": order.gold_paid,
            "booster_earnings": booster_earnings,
            "paid_out": booster_earnings - unpaid,
            "unpaid": unpaid,
            "payment_status": ob.payment_status.value,
            "payout_status": payout_status,
            "required_boosters": order.required_boosters,
            "created_at": order.created_at.isoformat(),
            "completed_at": order.completed_at.isoformat() if order.completed_at else None,
        })
        if order.raid_run:
            of_a_run[order.raid_run_id, ob.booster_id] = earnings[-1]
            earnings[-1].update(seats=1, order_number=job_name(order.order_number, order.raid_run.number, 1), payment_status=_of_a_run(unpaid))

    # Process legacy orders (single-booster, no OrderBooster records)
    for order in legacy_orders:
        booster = order.booster
        if not booster:
            continue

        service = order.service
        # A finished one is paid by hand, so it says what can be written down of it. The settlement still has to give the others their share.
        booster_earnings = most_by_hand(order) if order.status == OrderStatus.COMPLETED else booster_share(order)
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
            "service_name": order.sold_as(service),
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


@router.get("/advertiser-earnings")
async def get_advertiser_earnings(
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db),
):
    """Get advertiser earnings for orders with advertisers assigned. An advertiser who was paid, or owes gold, is there without them."""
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

    from app.models.advertiser_payment import AdvertiserPayment, AdvertiserPaymentStatus
    is_paid, paid_map = await paid_commissions(db), await paid_out(db)
    # With what they kept of the orders that go on, which is not in paid_out yet. It is the most that they can pay back
    had_map = {one: int(gold) for one, gold in await db.execute(
        select(AdvertiserPayment.advertiser_id, func.sum(AdvertiserPayment.amount))
        .where(AdvertiserPayment.status == AdvertiserPaymentStatus.CONFIRMED.value).group_by(AdvertiserPayment.advertiser_id)
    )}

    # Build response with advertiser earnings
    rates = await tier_rates(db)
    earnings = []
    advertiser_totals = {}  # Track totals by advertiser

    def _listed(advertiser: User) -> dict:
        return advertiser_totals.setdefault(str(advertiser.id), {
            "id": str(advertiser.id),
            "discord_username": advertiser.discord_username,
            "discord_avatar": advertiser.discord_avatar,
            "advertiser_tier": advertiser.advertiser_tier.value,
            "is_advertiser": has_role(advertiser, "advertiser"),  # they can have lost it with gold in their hands
            "is_banned": advertiser.is_banned,
            "total_earnings": 0,
            "total_paid": paid_map.get(advertiser.id, 0),
            "had": had_map.get(advertiser.id, 0),
            "unpaid": 0,
            "owes": 0,
            "completed_orders": 0,
            "in_progress_orders": 0,
            "unpaid_order_ids": [],
            # What nobody has sent of it, and the orders that a payout of that gold can name
            "waiting": 0,
            "waiting_order_ids": [],
        })

    for order in orders:
        advertiser = order.advertiser  # Already loaded via selectinload
        if not advertiser:
            continue

        service = order.service  # Already loaded via selectinload

        rate_bp = order_rate_bp(order, rates[advertiser.advertiser_tier])
        rate = rate_bp / 10000
        advertiser_earnings = calculate_commission(order.gold_paid, rate_bp)

        # Track totals by advertiser
        totals = _listed(advertiser)
        if order.status == OrderStatus.COMPLETED:
            totals["total_earnings"] += advertiser_earnings
            totals["completed_orders"] += 1
            if str(order.id) not in is_paid:  # an order goes in one payout
                totals["unpaid_order_ids"].append(str(order.id))
        else:
            totals["in_progress_orders"] += 1

        earnings.append({
            "order_id": str(order.id),
            "order_number": order.order_number,
            "status": order.status.value,
            "service_name": order.sold_as(service),
            "advertiser_id": str(advertiser.id),
            "advertiser_name": advertiser.discord_username,
            "gold_paid": order.gold_paid,
            "commission_rate": rate,
            "advertiser_earnings": advertiser_earnings,
            "created_at": order.created_at.isoformat(),
            "completed_at": order.completed_at.isoformat() if order.completed_at else None,
        })

    if others := [one for one in had_map if str(one) not in advertiser_totals]:
        for advertiser in await db.scalars(select(User).where(User.id.in_(others)).order_by(User.discord_username)):
            _listed(advertiser)

    for totals in advertiser_totals.values():
        totals.update(settled(totals["total_earnings"], totals["total_paid"]))
        if totals["unpaid"]:
            advertiser = await db.get(User, UUID(totals["id"]))
            waiting, sent = await waiting_commissions(db, advertiser), await orders_on_their_way(db, advertiser)
            can_name = set(totals["unpaid_order_ids"]) - sent
            totals["waiting"] = sum(gold for _, gold in waiting)
            totals["waiting_order_ids"] = [str(order.id) for order, _ in waiting if str(order.id) in can_name]

    return {
        "orders": earnings,
        "advertisers": list(advertiser_totals.values()),
    }


class ForgiveDebt(BaseModel):
    owes: int = Field(gt=0)  # what the admin looked at
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]  # they read it, and the Audit Log keeps it


class Forgiven(BaseModel):
    forgiven: int


@router.post("/users/{user_id}/forgive-debt", response_model=Forgiven)
async def forgive_debt(
    user_id: UUID,
    data: ForgiveDebt,
    background_tasks: BackgroundTasks,
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db),
    _rl=Depends(rate_limit_payment_mutations),
):
    """All that somebody owes as an affiliate is given up. Their next commissions are theirs again."""
    user = await db.scalar(select(User).where(User.id == user_id, User.deleted_at.is_(None)))
    if not user:
        raise HTTPException(404, "User not found")
    refuse_to_pay_oneself(admin, user.id)
    # Locked until the commit, as whoever changes their balance does: a commission can pay a part of it at this moment
    affiliate = await db.scalar(
        select(Affiliate).where(Affiliate.user_id == user.id).with_for_update(key_share=True).execution_options(populate_existing=True))
    if not affiliate or not affiliate.owes:
        raise HTTPException(409, f"{user.discord_username} owes nothing now.")
    if affiliate.owes != data.owes:
        raise HTTPException(
            409, f"{user.discord_username} owes {affiliate.owes:,}g now, and not {data.owes:,}g. Look at it again before you forgive it.")
    affiliate.owes = 0
    await log_user_event(db, AuditAction.DEBT_FORGIVEN, user, admin, details={"amount": data.owes, "reason": data.reason})
    await db.commit()
    await notify_person(
        db, user, NotificationType.PAYMENT_RECEIVED, "Debt Forgiven",
        f"An admin has forgiven the {data.owes:,}g that you owed as an affiliate, so you owe nothing now. Why: {data.reason.rstrip(' .')}.",
        background_tasks, url="/affiliate", bell_opens_url=True,
    )
    try:
        await manager.send_personal({"type": "balance_update", "data": {}}, str(user.id))  # their Affiliate page says what they owe
    except Exception:
        logger.warning("Could not tell the open pages of somebody that they owe nothing", exc_info=True)
    return Forgiven(forgiven=data.owes)
