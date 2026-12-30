"""Booster-facing order endpoints: queue, recommendations, earnings, performance, assignment."""
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import Float, String, case, cast, func, select
from sqlalchemy.orm import selectinload
from uuid import UUID
from datetime import timedelta

from app.database import get_db
from app.own_days import FirstDay, LastDay, days_of, so_long_before
from app.websocket import manager

from app.models.order import Order, OrderStatus
from app.models.order import OrderBooster, OrderBoosterStatus, PaymentStatus
from app.models.customer import Review
from app.models.service import Service
from app.models.user import User
from app.schemas.order import (
    OrderResponse,
    QueueOrderResponse, AssignedOrderResponse,
    BoosterEarningsResponse, EarningsEntryResponse,
    BoosterPerformanceResponse, RecentCompletionEntry,
    PerformanceTrendPoint, PeriodComparison, PerformanceTrendsResponse,
    BoosterPercentilesResponse,
    RecommendedOrderResponse,
)
from app.services import assignment_service
from app.services.auth import get_booster_or_admin, has_role
from app.services.bot_webhook import tell_ticket
from app.services.notification_service import notify_booster_assigned, notify_order_status_change
from app.services.team_sync import tell_customer
from app.services.assembly_service import booster_share, estimated_share
from app.services.booster_stats import (
    counts_for_acceptance, job, jobs, minutes_to_answer, review_credits, review_of_place, was_accepted,
)

from app.routers.orders._helpers import (
    _fetch_queue_orders,
    _build_queue_fields,
    _compute_delta,
    notify_bot_assignment,
)

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/queue", response_model=list[QueueOrderResponse])
async def get_queue_orders(
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """Get all CONFIRMED unassigned orders available for boosters."""
    orders = await _fetch_queue_orders(db)
    return [QueueOrderResponse(**_build_queue_fields(o)) for o in orders]


@router.get("/recommended", response_model=list[RecommendedOrderResponse])
async def get_recommended_orders(
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db),
    limit: int = Query(default=5, ge=1, le=20),
):
    """Get personalized order recommendations for the current booster.

    Returns an empty list for boosters with fewer than 3 completed orders.
    """
    from app.services.recommendation_service import (
        get_recommended_orders as _get_recommended,
    )

    queue_orders = await _fetch_queue_orders(db)
    results = await _get_recommended(db, user, queue_orders=queue_orders, limit=limit)
    return [
        RecommendedOrderResponse(
            **_build_queue_fields(rec.order),
            match_score=rec.match_score,
            reasons=rec.reasons,
        )
        for rec in results
    ]


@router.get("/assigned", response_model=list[AssignedOrderResponse])
async def get_assigned_orders(
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Get orders assigned to the current booster pending acceptance."""
    result = await db.execute(
        select(Order)
        .join(OrderBooster, OrderBooster.order_id == Order.id)
        .options(
            selectinload(Order.service),
            selectinload(Order.order_boosters).selectinload(OrderBooster.invited_by),
        )
        .where(
            OrderBooster.booster_id == user.id,
            OrderBooster.status == OrderBoosterStatus.INVITED,
            Order.status == OrderStatus.CONFIRMED,
        )
        .order_by(OrderBooster.invitation_expires_at.asc())
    )
    orders = result.scalars().unique().all()

    responses = []
    for order in orders:
        svc = order.service
        # Find the INVITED OrderBooster from eager-loaded relationship (no extra query)
        ob = next(
            (ob for ob in order.order_boosters
             if ob.booster_id == user.id and ob.status == OrderBoosterStatus.INVITED),
            None,
        )
        payout = booster_share(order) if ob else 0

        responses.append(
            AssignedOrderResponse(
                invitation_id=ob.id if ob else None,
                invitation_role=ob.role.value if ob else None,
                invited_by=ob.invited_by.discord_username if ob and ob.invited_by else None,
                id=order.id,
                order_number=order.order_number,
                status=order.status,
                total_gold=order.total_gold,
                needs_price=order.needs_price,
                paid_with_balance=order.paid_with_balance,
                character_name=order.character_name,
                character_realm=order.character_realm,
                character_class=order.character_class,
                faction=order.faction,
                region=order.region,
                notes=order.notes,
                created_at=order.created_at,
                required_boosters=order.required_boosters,
                selected_options=order.selected_options,
                service_name=order.sold_as(svc),
                service_category=svc.category.value if svc else None,
                estimated_minutes=svc.estimated_minutes if svc else None,
                payout_amount=payout,
                invitation_expires_at=ob.invitation_expires_at if ob else None,
            )
        )

    return responses


@router.get("/my-earnings", response_model=BoosterEarningsResponse)
async def get_my_earnings(
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """Get aggregated earnings for the current booster.

    Returns pending (UNPAID), confirmed (PAID), and lifetime totals
    along with the 50 most recent earnings entries.
    """
    return await booster_earnings(db, user.id)


async def _jobs_of(db: AsyncSession, order_ids: list[str]) -> dict[str, dict]:
    """How a booster reads each job that they finished, by one of its orders: the order, or the raid run that it is a seat of. They open the
    run, and not the orders of its customers."""
    return {str(order.id): {
        "order_id": str(order.id), "order_number": order.raid_run.name if order.raid_run else order.order_number,
        "run_number": order.raid_run.number if order.raid_run else None, "completed_at": order.completed_at,
        "service_name": (service.name if order.raid_run and service else order.sold_as(service)) or "[Deleted Service]",
    } for order, service in await db.execute(
        select(Order, Service).join(Service, Order.service_id == Service.id, isouter=True).where(Order.id.in_([UUID(one) for one in order_ids]))
    )}


async def booster_earnings(db: AsyncSession, user_id: UUID) -> BoosterEarningsResponse:
    """Shared by the web and Discord. A slot only earns gold on completion."""
    base_filter = [
        OrderBooster.booster_id == user_id,
        Order.status == OrderStatus.COMPLETED,
        OrderBooster.status == OrderBoosterStatus.COMPLETED,
    ]

    # SQL expression for payout with NULL fallback
    payout_expr = func.coalesce(OrderBooster.payout_amount, estimated_share())

    # SQL-level aggregation -- avoids loading all rows into Python memory
    agg_result = await db.execute(
        select(
            func.coalesce(func.sum(case(
                (OrderBooster.payment_status == PaymentStatus.UNPAID, payout_expr),
                else_=0,
            )), 0).label("pending_earnings"),
            func.coalesce(func.sum(case(
                (OrderBooster.payment_status == PaymentStatus.PAID, payout_expr),
                else_=0,
            )), 0).label("confirmed_earnings"),
        )
        .select_from(OrderBooster)
        .join(Order, OrderBooster.order_id == Order.id)
        .where(*base_filter)
    )
    agg_row = agg_result.one()
    pending_earnings = int(agg_row.pending_earnings)
    confirmed_earnings = int(agg_row.confirmed_earnings)

    # Recent entries with SQL-level LIMIT. A raid run is one of them, with all of its seats: they are paid at once
    # Nobody confirms a share of 0, as the one of a seat that went back whole: what has nothing to be paid waits for nothing
    since = func.max(Order.created_at)
    paid = func.coalesce(func.bool_and(OrderBooster.payment_status == PaymentStatus.PAID).filter(payout_expr > 0), True)
    recent = (await db.execute(
        select(func.min(cast(Order.id, String)), func.sum(payout_expr), paid)
        .select_from(OrderBooster).join(Order, OrderBooster.order_id == Order.id).where(*base_filter)
        .group_by(job()).order_by(since.desc()).limit(50)
    )).all()
    named = await _jobs_of(db, [order_id for order_id, *_ in recent])
    entries = [EarningsEntryResponse(
        **named[order_id], gold_amount=int(gold), status="confirmed" if is_paid else "pending",
    ) for order_id, gold, is_paid in recent]

    return BoosterEarningsResponse(
        pending_earnings=pending_earnings,
        confirmed_earnings=confirmed_earnings,
        lifetime_earnings=pending_earnings + confirmed_earnings,
        recent_entries=entries,
    )


@router.get("/my-performance", response_model=BoosterPerformanceResponse)
async def get_my_performance(
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """Get performance metrics for the current booster.

    Returns total completions, average rating, average response time,
    acceptance rate, and recent completions list.
    """
    # 1. Acceptance rate + response time from OrderBooster
    agg_result = await db.execute(
        select(
            func.count().filter(
                was_accepted()
            ).label("accepted_count"),
            func.count().filter(
                counts_for_acceptance()
            ).label("total_invitations"),
            minutes_to_answer().label("avg_response_minutes"),
        )
        .where(OrderBooster.booster_id == user.id)
    )
    agg_row = agg_result.one()
    accepted_count = int(agg_row.accepted_count)
    total_invitations = int(agg_row.total_invitations)
    avg_response_minutes = float(agg_row.avg_response_minutes) if agg_row.avg_response_minutes is not None else None

    if total_invitations > 0:
        acceptance_rate = round(accepted_count / total_invitations, 4)
    else:
        acceptance_rate = None

    if avg_response_minutes is not None:
        avg_response_minutes = round(avg_response_minutes, 1)

    # 2. Average rating from the reviews themselves, theirs and the ones of their teams
    credits = review_credits()
    rating_result = await db.execute(
        select(
            func.avg(credits.c.rating).label("avg_rating"),
            func.count().label("review_count"),
        )
        .where(credits.c.booster_id == user.id)
    )
    rating_row = rating_result.one()
    review_count = int(rating_row.review_count)
    average_rating = round(float(rating_row.avg_rating), 1) if rating_row.avg_rating is not None else None

    # 3. Total completions from denormalized field
    total_completions = user.total_completed

    # 4. Recent completions with optional rating
    finished_at = func.max(OrderBooster.completed_at)
    recent = (await db.execute(
        select(func.min(cast(Order.id, String)), finished_at, func.avg(Review.rating))
        .select_from(OrderBooster).join(Order, OrderBooster.order_id == Order.id).outerjoin(Review, review_of_place())
        .where(
            OrderBooster.booster_id == user.id,
            OrderBooster.status == OrderBoosterStatus.COMPLETED,
            Order.status == OrderStatus.COMPLETED,  # as the total counts them
        )
        .group_by(job()).order_by(finished_at.desc()).limit(20)
    )).all()
    named = await _jobs_of(db, [order_id for order_id, *_ in recent])
    recent_completions = [RecentCompletionEntry(**{
        **named[order_id], "completed_at": completed_at, "rating": round(rating) if rating is not None else None,
    }) for order_id, completed_at, rating in recent]

    return BoosterPerformanceResponse(
        total_completions=total_completions,
        average_rating=average_rating,
        review_count=review_count,
        avg_response_time_minutes=avg_response_minutes,
        acceptance_rate=acceptance_rate,
        recent_completions=recent_completions,
    )


@router.get("/my-performance/trends", response_model=PerformanceTrendsResponse)
async def get_performance_trends(
    start_date: FirstDay | None = None,
    end_date: LastDay | None = None,
    granularity: str = Query("week"),
    time_zone: str | None = Query(None, max_length=64),
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """Get historical trend data for the current booster's performance.

    Returns per-period aggregates (completions, avg rating, avg response time,
    earnings) bucketed by week or month, plus comparison deltas vs the previous
    equivalent period. `time_zone` is the one of whoever looks: the weeks and
    the months are theirs.
    """
    if granularity not in ("week", "month"):
        raise HTTPException(422, "granularity must be 'week' or 'month'")

    days = await days_of(db, start_date, end_date, time_zone)
    start_dt, end_dt = days.begin, days.end

    # Previous equivalent period for comparison
    prev_start_dt = so_long_before(start_dt, end_dt - start_dt - timedelta(days=1))

    # Payout expression with NULL fallback (reuse /my-earnings formula)
    payout_expr = func.coalesce(OrderBooster.payout_amount, estimated_share())

    trunc_expr = func.date_trunc(granularity, days.at_theirs(OrderBooster.completed_at))

    # Query 1: Per-period trend data points
    data_result = await db.execute(
        select(
            trunc_expr.label("period"),
            jobs().label("completions"),
            func.avg(Review.rating).label("avg_rating"),
            minutes_to_answer().label("avg_response_minutes"),
            func.sum(payout_expr).label("earnings"),
        )
        .select_from(OrderBooster)
        .join(Order, OrderBooster.order_id == Order.id)
        .outerjoin(Review, review_of_place())
        .where(
            OrderBooster.booster_id == user.id,
            OrderBooster.status == OrderBoosterStatus.COMPLETED,
            OrderBooster.completed_at >= start_dt,
            OrderBooster.completed_at < end_dt,
        )
        .group_by(trunc_expr)
        .order_by(trunc_expr)
    )

    trend_points: list[PerformanceTrendPoint] = []
    for row in data_result.all():
        trend_points.append(PerformanceTrendPoint(
            period=row.period.date().isoformat(),
            completions=int(row.completions),
            avg_rating=round(float(row.avg_rating), 1) if row.avg_rating is not None else None,
            avg_response_time_minutes=round(float(row.avg_response_minutes), 1) if row.avg_response_minutes is not None else None,
            earnings=int(row.earnings) if row.earnings is not None else 0,
        ))

    # Query 2: Aggregates for current + previous periods (comparison)
    comp_result = await db.execute(
        select(
            case(
                (OrderBooster.completed_at >= start_dt, "current"),
                else_="previous",
            ).label("period_type"),
            jobs().label("completions"),
            func.avg(Review.rating).label("avg_rating"),
            minutes_to_answer().label("avg_response_minutes"),
            func.sum(payout_expr).label("earnings"),
        )
        .select_from(OrderBooster)
        .join(Order, OrderBooster.order_id == Order.id)
        .outerjoin(Review, review_of_place())
        .where(
            OrderBooster.booster_id == user.id,
            OrderBooster.status == OrderBoosterStatus.COMPLETED,
            OrderBooster.completed_at >= prev_start_dt,
            OrderBooster.completed_at < end_dt,
        )
        .group_by("period_type")
    )

    current_agg = {"completions": 0, "avg_rating": None, "avg_response_minutes": None, "earnings": 0}
    prev_agg = {"completions": 0, "avg_rating": None, "avg_response_minutes": None, "earnings": 0}
    for row in comp_result.all():
        target = current_agg if row.period_type == "current" else prev_agg
        target["completions"] = int(row.completions)
        target["avg_rating"] = float(row.avg_rating) if row.avg_rating is not None else None
        target["avg_response_minutes"] = float(row.avg_response_minutes) if row.avg_response_minutes is not None else None
        target["earnings"] = int(row.earnings) if row.earnings is not None else 0

    comparison = PeriodComparison(
        completions_delta=_compute_delta(current_agg["completions"], prev_agg["completions"]),
        rating_delta=_compute_delta(current_agg["avg_rating"], prev_agg["avg_rating"]),
        response_time_delta=_compute_delta(current_agg["avg_response_minutes"], prev_agg["avg_response_minutes"]),
        earnings_delta=_compute_delta(current_agg["earnings"], prev_agg["earnings"]),
    )

    return PerformanceTrendsResponse(
        data=trend_points,
        comparison=comparison,
        start_date=days.first.isoformat(),
        end_date=days.last.isoformat(),
        granularity=granularity,
    )


@router.get("/my-performance/percentiles", response_model=BoosterPercentilesResponse)
async def get_performance_percentiles(
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """Get the current booster's percentile rankings relative to the active peers who have each figure.

    Uses PERCENT_RANK() window functions across all boosters with at least 1
    completed order. Returns percentile values (0.0-1.0) where 1.0 = best.
    No individual booster data is exposed -- only the requesting booster's own
    percentile ranks and the total peer count.
    """
    # CTE: per-booster aggregates for boosters with >= 1 completion
    booster_agg = (
        select(
            OrderBooster.booster_id,
            jobs().label("completions"),
            minutes_to_answer().label("avg_response_minutes"),
        )
        .join(Order, Order.id == OrderBooster.order_id)
        .where(OrderBooster.status == OrderBoosterStatus.COMPLETED)
        .group_by(OrderBooster.booster_id)
        .having(func.count() >= 1)
        .cte("booster_agg")
    )

    # CTE: per-booster rating averages
    credits = review_credits()
    booster_ratings = (
        select(credits.c.booster_id, func.avg(credits.c.rating).label("avg_rating"))
        .group_by(credits.c.booster_id)
        .cte("booster_ratings")
    )

    # CTE: per-booster acceptance rates
    booster_acceptance = (
        select(
            OrderBooster.booster_id,
            (
                func.count().filter(
                    was_accepted()
                ).cast(Float)
                / func.count().filter(
                    counts_for_acceptance()
                ).cast(Float)
            ).label("acceptance_rate"),
        )
        .group_by(OrderBooster.booster_id)
        .having(func.count().filter(counts_for_acceptance()) > 0)
        .cte("booster_acceptance")
    )

    def place(figure, worst_first):
        """The place of each booster among the ones who have the figure. Without it (nobody reviewed them, or ever asked
        them) there is no place, and it is not that they are worse than somebody."""
        return case(
            (figure.is_(None), None),
            (func.count(figure).over() == 1, 1.0),  # PERCENT_RANK says 0.0 of the only one, who is the best
            else_=func.percent_rank().over(partition_by=figure.is_(None), order_by=worst_first),
        )

    # Main query: compute PERCENT_RANK for the target booster across all peers
    ranked = (
        select(
            booster_agg.c.booster_id,
            place(booster_agg.c.completions, booster_agg.c.completions.asc()).label("completions_pctile"),
            place(booster_ratings.c.avg_rating, booster_ratings.c.avg_rating.asc()).label("rating_pctile"),
            # Response time: lower is better, so ORDER BY DESC (fastest = highest rank)
            place(
                booster_agg.c.avg_response_minutes, booster_agg.c.avg_response_minutes.desc()
            ).label("response_time_pctile"),
            place(
                booster_acceptance.c.acceptance_rate, booster_acceptance.c.acceptance_rate.asc()
            ).label("acceptance_rate_pctile"),
        )
        .select_from(booster_agg)
        .outerjoin(booster_ratings, booster_agg.c.booster_id == booster_ratings.c.booster_id)
        .outerjoin(booster_acceptance, booster_agg.c.booster_id == booster_acceptance.c.booster_id)
    ).subquery("ranked")

    # Get total peer count
    peer_count_result = await db.execute(
        select(func.count()).select_from(booster_agg)
    )
    peer_count = int(peer_count_result.scalar_one())

    # Fetch the requesting booster's percentile row
    result = await db.execute(
        select(ranked).where(ranked.c.booster_id == user.id)
    )
    row = result.one_or_none()

    if row is None:
        return BoosterPercentilesResponse(peer_count=peer_count)

    def rounded(percentile: float | None) -> float | None:
        return None if percentile is None else round(float(percentile), 3)

    return BoosterPercentilesResponse(
        completions_percentile=rounded(row.completions_pctile),
        rating_percentile=rounded(row.rating_pctile),
        response_time_percentile=rounded(row.response_time_pctile),
        acceptance_rate_percentile=rounded(row.acceptance_rate_pctile),
        peer_count=peer_count,
    )


async def answer_assignment(
    db: AsyncSession, order: Order | None, user: User, answer: str, background_tasks: BackgroundTasks,
) -> Order:
    """The booster accepts or declines an order. Shared by the web and Discord: same rules, same notices.

    `answer` is "accepted" or "declined". The caller locked the order row. Returns the order as it was saved.
    """
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    was_invited = True
    if answer == "accepted":
        was_invited = await assignment_service.accept_assignment(db, order, user)
    else:
        await assignment_service.decline_assignment(db, order, user)

    # Save fields before commit to avoid MissingGreenlet
    order_id = order.id
    booster_username = user.discord_username
    booster_discord_id = user.discord_id

    await db.commit()

    # Eagerly reload order with service for response
    reload_result = await db.execute(
        select(Order)
        .options(selectinload(Order.service))
        .where(Order.id == order_id)
    )
    order = reload_result.scalar_one()

    if answer == "accepted" and was_invited:
        await tell_customer(db, order, notify_booster_assigned(db, order, booster_username, background_tasks))
    elif answer == "accepted":  # an admin gave it to them, and the customer knows it: now it starts
        await tell_customer(db, order, notify_order_status_change(
            db, order, OrderStatus.CONFIRMED, order.status, tasks=background_tasks,
        ))
    # Background tasks run before get_db commits, and the bot writes the ticket on
    # this order before it answers: with the notification still open, both would wait.
    await db.commit()

    # Broadcast order update via WebSocket. After a decline the queue refreshes with it.
    await manager.broadcast({
        "type": "order_update",
        "data": {
            "order_id": str(order.id),
            "order_number": order.order_number,
            "status": order.status.value,
        }
    })

    # Discord opens the order's ticket, or offers the order again. Only a roll winner answers an invitation: whoever an
    # admin named had the order already, and only needs its ticket.
    if was_invited:
        background_tasks.add_task(notify_bot_assignment, order.order_number, answer, booster_discord_id)
    else:
        background_tasks.add_task(tell_ticket, order.order_number, booster_discord_id)

    return order


@router.post("/{order_id}/accept-assignment", response_model=OrderResponse)
async def accept_assignment(
    order_id: UUID,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Accept an assigned order (booster only)."""
    order = await db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    return OrderResponse.model_validate(await answer_assignment(db, order, user, "accepted", background_tasks))


@router.post("/{order_id}/decline-assignment", response_model=OrderResponse)
async def decline_assignment(
    order_id: UUID,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Decline an assigned order (booster only). Returns order to queue."""
    order = await db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    return OrderResponse.model_validate(await answer_assignment(db, order, user, "declined", background_tasks))
