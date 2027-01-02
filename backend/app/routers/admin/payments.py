"""Admin payment endpoints."""

import logging
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import and_, case, distinct, func, literal, select
from uuid import UUID

from app.database import get_db
from app.middleware import rate_limit_payment_mutations
from app.services.audit_service import log_user_event
from app.services.booster_payouts import job_name, open_payouts, reservations
from app.models.advertiser_payment import AdvertiserPayment, AdvertiserPaymentStatus
from app.models.audit import AuditAction
from app.models.marketing import Affiliate, Bundle
from app.models.notification import NotificationType
from app.models.user import User
from app.models.order import (
    Order, OrderStatus,
    OrderBooster, OrderBoosterStatus, PaymentStatus, what_was_sold,
)
from app.models.raid import RaidRun
from app.models.service import Service
from app.models.transaction import Transaction, TransactionType
from app.permissions import refuse_to_pay_oneself, require_permission, MANAGE_PAYMENTS
from app.services.auth import has_role
from app.services.commission_service import (
    calculate_commission, order_rate_bp, order_rate_column, orders_on_their_way, paid_commissions, paid_out, settled, tier_rates,
    waiting_commissions_of,
)
from app.services.notification_service import notify_person
from app.services.owed_gold import owed_now
from app.services.assembly_service import estimated_share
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


# What the boosters earn: with the place that each one has in an order, and for the orders from before there were places, with who did it
_GOES_OR_IS_DONE = Order.status.in_((OrderStatus.IN_PROGRESS, OrderStatus.COMPLETED))
_HAS_DONE_IT = OrderBooster.status.in_((OrderBoosterStatus.ACTIVE, OrderBoosterStatus.COMPLETED))
_IS_PAYABLE = and_(Order.status == OrderStatus.COMPLETED, OrderBooster.status == OrderBoosterStatus.COMPLETED)
_WITHOUT_PLACES = (
    Order.booster_id.is_not(None), _GOES_OR_IS_DONE,
    ~select(OrderBooster.id).where(OrderBooster.order_id == Order.id, _HAS_DONE_IT).correlate(Order).exists(),
)


def _share_of_it():
    """booster_share of an order that goes on, as a column."""
    return estimated_share(Order.total_gold + Order.affiliate_balance_used + Order.loyalty_balance_used)


def _earns():
    """The gold of a place. Until an order that goes on has a share that is saved, what it will be: only what is saved is paid."""
    return func.coalesce(func.nullif(OrderBooster.payout_amount, 0), case((Order.status == OrderStatus.IN_PROGRESS, _share_of_it()), else_=0))


def _earns_without_places():
    """A finished one is paid by hand, so it says what can be written down of it (most_by_hand). The settlement still has to give the others their
    share."""
    return _share_of_it() * case((Order.status == OrderStatus.COMPLETED, func.greatest(Order.required_boosters, 1)), else_=1)


def _paid_by_hand():
    """Of an order without places. The others say it in each place."""
    return func.coalesce(select(func.sum(Transaction.gold_amount)).where(
        Transaction.order_id == Order.id, Transaction.type == TransactionType.PAYOUT,
    ).correlate(Order).scalar_subquery(), 0)


async def _booster_totals(db: AsyncSession) -> list[dict]:
    """What each booster has earned, was paid and waits for. The database adds it up, and only what nobody has paid is read one by one."""
    # Before what is not paid: a payout that is confirmed between the two was reserved in this one, and is paid in the other
    reserved = reservations(await open_payouts(db))
    earns, old, paid, done = _earns(), _earns_without_places(), _paid_by_hand(), Order.status == OrderStatus.COMPLETED

    def all_of(gold, *which):
        return func.coalesce(func.sum(gold).filter(*which), 0)
    by_places = select(
        OrderBooster.booster_id.label("who"), all_of(earns, _IS_PAYABLE).label("earned"),
        all_of(earns, _IS_PAYABLE, OrderBooster.payment_status == PaymentStatus.PAID).label("paid"), all_of(earns, ~_IS_PAYABLE).label("goes_on"),
        func.count(distinct(func.coalesce(Order.raid_run_id, Order.id))).label("jobs"),  # a raid run is one, with all of its seats
        literal(0).label("old_unpaid"),
    ).join(Order, Order.id == OrderBooster.order_id).where(_HAS_DONE_IT, _GOES_OR_IS_DONE).group_by(OrderBooster.booster_id)
    without_places = select(
        Order.booster_id, all_of(old, done), all_of(paid, done), all_of(old, ~done), func.count(), all_of(func.greatest(old - paid, 0), done),
    ).where(*_WITHOUT_PLACES).group_by(Order.booster_id)
    each = by_places.union_all(without_places).subquery()
    totals = {row.id: {
        "booster_id": str(row.id),
        "booster_name": row.discord_username,
        "booster_avatar": row.discord_avatar,
        "total_earnings": int(row.earned),
        "total_paid": int(row.paid),
        "total_unpaid": 0,
        "pending_payout": 0,
        "legacy_unpaid": int(row.old_unpaid),  # manual reconciliation only: there is no place to lock
        "in_progress": int(row.goes_on),
        "order_count": int(row.jobs),
        "unpaid_order_ids": [],
    } for row in await db.execute(
        select(
            User.id, User.discord_username, User.discord_avatar,
            *(func.sum(each.c[name]).label(name) for name in ("earned", "paid", "goes_on", "jobs", "old_unpaid")),
        ).join(each, each.c.who == User.id).group_by(User.id).order_by(User.discord_username)
    )}
    for who, order_id, gold in await db.execute(
        select(OrderBooster.booster_id, OrderBooster.order_id, OrderBooster.payout_amount).join(Order, Order.id == OrderBooster.order_id)
        .where(_IS_PAYABLE, OrderBooster.payment_status != PaymentStatus.PAID, OrderBooster.payout_amount > 0)
        .order_by(OrderBooster.completed_at, OrderBooster.id)
    ):
        if who not in totals:
            continue  # it was completed since the sums
        if (who, order_id) in reserved:
            totals[who]["pending_payout"] += gold
        else:
            totals[who]["total_unpaid"] += gold
            totals[who]["unpaid_order_ids"].append(str(order_id))
    return list(totals.values())


# What a line of these lists says of an order. Columns, and not orders: there are the ones of years, and each order brings all that it has
_OF_AN_ORDER = (
    Order.id, Order.order_number, Order.status, Order.gold_paid, Order.created_at, Order.completed_at, Service.name.label("service"),
    Bundle.name.label("bundle"), RaidRun.number.label("run"), case((Order.service_id.is_(None), Order.notes)).label("notes"),
)


def _with_its_names(query):
    return query.outerjoin(Service, Service.id == Order.service_id).outerjoin(Bundle, Bundle.id == Order.bundle_id).outerjoin(
        RaidRun, RaidRun.id == Order.raid_run_id)


async def _booster_orders(db: AsyncSession) -> list[dict]:
    """A line for each booster of each order, and one for each booster of a raid run: all of its seats are one job, which is paid at once."""
    reserved, lines = reservations(await open_payouts(db)), []
    of_a_run: dict[tuple[int, UUID], dict] = {}
    for row in await db.execute(_with_its_names(
        select(
            *_OF_AN_ORDER, Order.required_boosters, OrderBooster.id.label("place"), OrderBooster.booster_id, OrderBooster.payment_status,
            _earns().label("earns"), User.discord_username, User.discord_avatar,
        ).select_from(OrderBooster).join(Order, Order.id == OrderBooster.order_id).join(User, User.id == OrderBooster.booster_id)
    ).where(_HAS_DONE_IT, _GOES_OR_IS_DONE).order_by(Order.created_at.desc(), Order.id)):
        earns = int(row.earns)
        unpaid = 0 if row.payment_status == PaymentStatus.PAID else earns
        existing = reserved.get((row.booster_id, row.id)) if unpaid else None
        payout_status = ("expired" if existing.is_expired else existing.status.value) if existing else None
        if run := of_a_run.get((row.run, row.booster_id)):
            run["seats"] += 1
            run["order_number"] = job_name(row.order_number, row.run, run["seats"])
            for name, more in (("gold_paid", row.gold_paid), ("booster_earnings", earns), ("paid_out", earns - unpaid), ("unpaid", unpaid)):
                run[name] += more
            run["payment_status"] = _of_a_run(run["unpaid"])
            run["payout_status"] = run["payout_status"] or payout_status
            continue
        lines.append({
            "order_id": str(row.id),
            "order_booster_id": str(row.place),
            "order_number": row.order_number,
            "run_number": row.run,
            "status": row.status.value,
            "service_name": what_was_sold(row.bundle, row.service, None, row.notes),  # of a run, its raid: its number says the rest
            "booster_id": str(row.booster_id),
            "booster_name": row.discord_username,
            "booster_avatar": row.discord_avatar,
            "gold_paid": row.gold_paid,
            "booster_earnings": earns,
            "paid_out": earns - unpaid,
            "unpaid": unpaid,
            "payment_status": row.payment_status.value,
            "payout_status": payout_status,
            "required_boosters": row.required_boosters,
            "created_at": row.created_at.isoformat(),
            "completed_at": row.completed_at.isoformat() if row.completed_at else None,
        })
        if row.run is not None:
            of_a_run[row.run, row.booster_id] = lines[-1]
            lines[-1].update(seats=1, order_number=job_name(row.order_number, row.run, 1), payment_status=_of_a_run(unpaid))

    for row in await db.execute(_with_its_names(select(
        *_OF_AN_ORDER, Order.booster_id, _earns_without_places().label("earns"), _paid_by_hand().label("paid"), User.discord_username,
        User.discord_avatar,
    ).select_from(Order).join(User, User.id == Order.booster_id)).where(*_WITHOUT_PLACES).order_by(Order.created_at.desc(), Order.id)):
        earns, paid = int(row.earns), int(row.paid)
        unpaid = max(0, earns - paid)
        lines.append({
            "order_id": str(row.id),
            "order_booster_id": None,
            "order_number": row.order_number,
            "status": row.status.value,
            "service_name": what_was_sold(row.bundle, row.service, row.run, row.notes),
            "booster_id": str(row.booster_id),
            "booster_name": row.discord_username,
            "booster_avatar": row.discord_avatar,
            "gold_paid": row.gold_paid,
            "booster_earnings": earns,
            "paid_out": paid,
            "unpaid": unpaid,
            "payment_status": "unpaid" if unpaid else "paid",
            "required_boosters": 1,
            "created_at": row.created_at.isoformat(),
            "completed_at": row.completed_at.isoformat() if row.completed_at else None,
        })
    return lines


@router.get("/booster-earnings")
async def get_booster_earnings(
    only: Literal["totals"] | None = None,
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db),
):
    """Get booster earnings for in_progress and completed orders, and the totals of each booster.

    The orders are the ones of years. With `only=totals` they are not read, and the list is empty.
    """
    totals = await _booster_totals(db)
    return {"orders": [] if only else await _booster_orders(db), "booster_totals": totals}


async def _advertiser_totals(db: AsyncSession) -> list[dict]:
    """What each advertiser has earned, was paid, waits for and owes. An advertiser who was paid, or owes gold, is there without orders."""
    is_paid, paid_map = await paid_commissions(db), await paid_out(db)
    # With what they kept of the orders that go on, which is not in paid_out yet. It is the most that they can pay back
    had_map = {one: int(gold) for one, gold in await db.execute(
        select(AdvertiserPayment.advertiser_id, func.sum(AdvertiserPayment.amount))
        .where(AdvertiserPayment.status == AdvertiserPaymentStatus.CONFIRMED.value).group_by(AdvertiserPayment.advertiser_id)
    )}
    done = Order.status == OrderStatus.COMPLETED
    brought = {row.advertiser_id: row for row in await db.execute(
        select(
            Order.advertiser_id, func.max(Order.created_at).label("last"), func.count().filter(done).label("completed"),
            func.count().filter(~done).label("going"),
            # calculate_commission of each one
            func.coalesce(func.sum(func.floor(Order.gold_paid * order_rate_column() / 10000)).filter(done), 0).label("earned"),
        ).where(Order.advertiser_id.is_not(None), _GOES_OR_IS_DONE).group_by(Order.advertiser_id)
    )}
    not_named: dict[UUID, list[str]] = {}
    for who, order_id in await db.execute(
        select(Order.advertiser_id, Order.id).where(Order.advertiser_id.is_not(None), done).order_by(Order.created_at.desc())
    ):
        if (named := str(order_id)) not in is_paid:  # an order goes in one payout
            not_named.setdefault(who, []).append(named)
    # Whoever brought the last order goes first, and after them who has none, by their name
    people = {one.id: one for one in await db.scalars(
        select(User).where(User.id.in_({*brought, *had_map})).order_by(User.discord_username))}
    people = sorted((people[one] for one in brought), key=lambda one: brought[one.id].last, reverse=True) + [
        one for one in people.values() if one.id not in brought]
    totals = {}
    for one in people:
        row = brought.get(one.id)
        earned, paid = int(row.earned) if row else 0, paid_map.get(one.id, 0)
        totals[one.id] = {
            "id": str(one.id),
            "discord_username": one.discord_username,
            "discord_avatar": one.discord_avatar,
            "advertiser_tier": one.advertiser_tier.value,
            "is_advertiser": has_role(one, "advertiser"),  # they can have lost it with gold in their hands
            "is_banned": one.is_banned,
            "total_earnings": earned,
            "total_paid": paid,
            "had": had_map.get(one.id, 0),
            **settled(earned, paid),
            "completed_orders": row.completed if row else 0,
            "in_progress_orders": row.going if row else 0,
            "unpaid_order_ids": not_named.get(one.id, []),
            # What nobody has sent of it, and the orders that a payout of that gold can name
            "waiting": 0,
            "waiting_order_ids": [],
        }
    if wait := [one for one in people if totals[one.id]["unpaid"]]:
        left, sent = await waiting_commissions_of(db, wait), await orders_on_their_way(db)
        for one in wait:
            waiting, can_name = left[one.id], set(totals[one.id]["unpaid_order_ids"]) - sent
            totals[one.id].update(
                waiting=sum(gold for _, gold in waiting), waiting_order_ids=[str(order.id) for order, _ in waiting if str(order.id) in can_name])
    return list(totals.values())


async def _advertiser_orders(db: AsyncSession) -> list[dict]:
    rates, lines = await tier_rates(db), []
    for row in await db.execute(_with_its_names(select(
        *_OF_AN_ORDER, Order.advertiser_id, Order.advertiser_commission_rate_bp, Order.commission_rate_at_completion, User.discord_username,
        User.advertiser_tier,
    ).select_from(Order).join(User, User.id == Order.advertiser_id)).where(_GOES_OR_IS_DONE).order_by(Order.created_at.desc())):
        rate_bp = order_rate_bp(row, rates[row.advertiser_tier])
        lines.append({
            "order_id": str(row.id),
            "order_number": row.order_number,
            "status": row.status.value,
            "service_name": what_was_sold(row.bundle, row.service, row.run, row.notes),
            "advertiser_id": str(row.advertiser_id),
            "advertiser_name": row.discord_username,
            "gold_paid": row.gold_paid,
            "commission_rate": rate_bp / 10000,
            "advertiser_earnings": calculate_commission(row.gold_paid, rate_bp),
            "created_at": row.created_at.isoformat(),
            "completed_at": row.completed_at.isoformat() if row.completed_at else None,
        })
    return lines


@router.get("/advertiser-earnings")
async def get_advertiser_earnings(
    only: Literal["totals"] | None = None,
    admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db),
):
    """Get advertiser earnings for orders with advertisers assigned, and the totals of each advertiser. With `only=totals` the list of the orders,
    which are the ones of years, is not read and is empty."""
    totals = await _advertiser_totals(db)
    return {"orders": [] if only else await _advertiser_orders(db), "advertisers": totals}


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
