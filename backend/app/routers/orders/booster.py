"""Booster-facing order endpoints: queue, recommendations, earnings, performance, assignment."""
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import Float, and_, case, func, select
from sqlalchemy.sql.expression import literal
from sqlalchemy.orm import selectinload
from uuid import UUID
from datetime import date, datetime, time, timedelta, timezone

from app.config import get_settings
from app.database import get_db
from app.websocket import manager

from app.models.order import Order, OrderStatus, ActorType, BoostStep
from app.models.order import OrderBooster, OrderBoosterStatus, PaymentStatus
from app.models.order import _utc_now_naive
from app.services.state_machine import execute_status_transition, execute_step_transition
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
from app.services.auth import get_booster_or_admin, has_role
from app.services.notification_service import notify_booster_assigned
from app.services.assembly_service import calculate_payout_per_booster, estimate_payout_per_booster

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
            selectinload(Order.order_boosters),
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
        payout = estimate_payout_per_booster(order.total_gold, order.required_boosters, get_settings().booster_earnings_rate_bp) if ob else 0

        responses.append(
            AssignedOrderResponse(
                invitation_id=ob.id if ob else None,
                invitation_role=ob.role.value if ob else None,
                id=order.id,
                order_number=order.order_number,
                status=order.status,
                total_gold=order.total_gold,
                character_name=order.character_name,
                character_realm=order.character_realm,
                character_class=order.character_class,
                faction=order.faction,
                region=order.region,
                notes=order.notes,
                created_at=order.created_at,
                required_boosters=order.required_boosters,
                selected_options=order.selected_options,
                service_name=svc.name if svc else None,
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


async def booster_earnings(db: AsyncSession, user_id: UUID) -> BoosterEarningsResponse:
    """Shared by the web and Discord. A slot only earns gold on completion."""
    base_filter = [
        OrderBooster.booster_id == user_id,
        Order.status == OrderStatus.COMPLETED,
        OrderBooster.status == OrderBoosterStatus.COMPLETED,
    ]

    # SQL expression for payout with NULL fallback
    settings = get_settings()
    payout_expr = func.coalesce(
        OrderBooster.payout_amount,
        func.floor(Order.total_gold * literal(settings.booster_earnings_rate_bp) / literal(10000) / Order.required_boosters),
    )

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

    # Recent entries with SQL-level LIMIT
    entries_result = await db.execute(
        select(OrderBooster, Order, Service)
        .join(Order, OrderBooster.order_id == Order.id)
        .join(Service, Order.service_id == Service.id, isouter=True)
        .where(*base_filter)
        .order_by(Order.created_at.desc())
        .limit(50)
    )

    entries: list[EarningsEntryResponse] = []
    for ob, order, service in entries_result.all():
        amount = ob.payout_amount
        if amount is None:
            amount = estimate_payout_per_booster(order.total_gold, order.required_boosters, get_settings().booster_earnings_rate_bp)

        if ob.payment_status == PaymentStatus.PAID:
            status_label = "confirmed"
        elif ob.payment_status == PaymentStatus.UNPAID:
            status_label = "pending"
        else:
            continue

        entries.append(
            EarningsEntryResponse(
                order_id=str(order.id),
                order_number=order.order_number,
                service_name=service.name if service else "[Deleted Service]",
                gold_amount=amount,
                status=status_label,
                completed_at=order.completed_at,
            )
        )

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
                OrderBooster.status.in_([
                    OrderBoosterStatus.ACCEPTED,
                    OrderBoosterStatus.ACTIVE,
                    OrderBoosterStatus.COMPLETED,
                ])
            ).label("accepted_count"),
            func.count().filter(
                OrderBooster.status != OrderBoosterStatus.REASSIGNED
            ).label("total_invitations"),
            func.avg(
                func.extract('epoch', OrderBooster.accepted_at - OrderBooster.invited_at) / 60.0
            ).filter(
                OrderBooster.accepted_at.isnot(None)
            ).label("avg_response_minutes"),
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

    # 2. Average rating from reviews (query Review table directly for accuracy)
    # Join to Order and filter by COMPLETED status for defense-in-depth (AC2)
    rating_result = await db.execute(
        select(
            func.avg(Review.rating).label("avg_rating"),
            func.count(Review.id).label("review_count"),
        )
        .join(Order, Review.order_id == Order.id)
        .where(Review.booster_id == user.id, Order.status == OrderStatus.COMPLETED)
    )
    rating_row = rating_result.one()
    review_count = int(rating_row.review_count)
    average_rating = round(float(rating_row.avg_rating), 1) if rating_row.avg_rating is not None else None

    # 3. Total completions from denormalized field
    total_completions = user.total_completed

    # 4. Recent completions with optional rating
    completions_result = await db.execute(
        select(OrderBooster, Order, Service, Review)
        .join(Order, OrderBooster.order_id == Order.id)
        .join(Service, Order.service_id == Service.id, isouter=True)
        .outerjoin(Review, and_(Review.order_id == Order.id, Review.booster_id == user.id))
        .where(
            OrderBooster.booster_id == user.id,
            OrderBooster.status == OrderBoosterStatus.COMPLETED,
        )
        .order_by(OrderBooster.completed_at.desc())
        .limit(20)
    )

    recent_completions: list[RecentCompletionEntry] = []
    seen_order_ids: set[str] = set()
    for ob, order, service, review in completions_result.all():
        oid = str(order.id)
        if oid in seen_order_ids:
            continue
        seen_order_ids.add(oid)
        recent_completions.append(
            RecentCompletionEntry(
                order_id=oid,
                order_number=order.order_number,
                service_name=service.name if service else "[Deleted Service]",
                completed_at=ob.completed_at,
                rating=review.rating if review else None,
            )
        )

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
    start_date: date | None = None,
    end_date: date | None = None,
    granularity: str = Query("week"),
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """Get historical trend data for the current booster's performance.

    Returns per-period aggregates (completions, avg rating, avg response time,
    earnings) bucketed by week or month, plus comparison deltas vs the previous
    equivalent period.
    """
    if granularity not in ("week", "month"):
        raise HTTPException(422, "granularity must be 'week' or 'month'")

    if end_date is None:
        end_date = datetime.now(timezone.utc).date()
    if start_date is None:
        start_date = end_date - timedelta(weeks=12)

    start_dt = datetime.combine(start_date, time.min)
    end_dt = datetime.combine(end_date + timedelta(days=1), time.min)

    # Previous equivalent period for comparison
    duration = end_date - start_date
    prev_start_dt = datetime.combine(start_date - duration, time.min)

    # Payout expression with NULL fallback (reuse /my-earnings formula)
    settings = get_settings()
    payout_expr = func.coalesce(
        OrderBooster.payout_amount,
        func.floor(Order.total_gold * literal(settings.booster_earnings_rate_bp) / literal(10000) / Order.required_boosters),
    )

    trunc_expr = func.date_trunc(granularity, OrderBooster.completed_at)

    # Query 1: Per-period trend data points
    data_result = await db.execute(
        select(
            trunc_expr.label("period"),
            func.count().label("completions"),
            func.avg(Review.rating).label("avg_rating"),
            func.avg(
                func.extract('epoch', OrderBooster.accepted_at - OrderBooster.invited_at) / 60.0
            ).filter(OrderBooster.accepted_at.isnot(None)).label("avg_response_minutes"),
            func.sum(payout_expr).label("earnings"),
        )
        .select_from(OrderBooster)
        .join(Order, OrderBooster.order_id == Order.id)
        .outerjoin(Review, and_(Review.order_id == OrderBooster.order_id, Review.booster_id == user.id))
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
            func.count().label("completions"),
            func.avg(Review.rating).label("avg_rating"),
            func.avg(
                func.extract('epoch', OrderBooster.accepted_at - OrderBooster.invited_at) / 60.0
            ).filter(OrderBooster.accepted_at.isnot(None)).label("avg_response_minutes"),
            func.sum(payout_expr).label("earnings"),
        )
        .select_from(OrderBooster)
        .join(Order, OrderBooster.order_id == Order.id)
        .outerjoin(Review, and_(Review.order_id == OrderBooster.order_id, Review.booster_id == user.id))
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
        start_date=start_date.isoformat(),
        end_date=end_date.isoformat(),
        granularity=granularity,
    )


@router.get("/my-performance/percentiles", response_model=BoosterPercentilesResponse)
async def get_performance_percentiles(
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """Get the current booster's percentile rankings relative to all active peers.

    Uses PERCENT_RANK() window functions across all boosters with at least 1
    completed order. Returns percentile values (0.0-1.0) where 1.0 = best.
    No individual booster data is exposed -- only the requesting booster's own
    percentile ranks and the total peer count.
    """
    # CTE: per-booster aggregates for boosters with >= 1 completion
    booster_agg = (
        select(
            OrderBooster.booster_id,
            func.count().label("completions"),
            func.avg(
                func.extract('epoch', OrderBooster.accepted_at - OrderBooster.invited_at) / 60.0
            ).filter(OrderBooster.accepted_at.isnot(None)).label("avg_response_minutes"),
        )
        .where(OrderBooster.status == OrderBoosterStatus.COMPLETED)
        .group_by(OrderBooster.booster_id)
        .having(func.count() >= 1)
        .cte("booster_agg")
    )

    # CTE: per-booster rating averages
    booster_ratings = (
        select(
            Review.booster_id,
            func.avg(Review.rating).label("avg_rating"),
        )
        .join(Order, Review.order_id == Order.id)
        .where(Order.status == OrderStatus.COMPLETED)
        .group_by(Review.booster_id)
        .cte("booster_ratings")
    )

    # CTE: per-booster acceptance rates
    booster_acceptance = (
        select(
            OrderBooster.booster_id,
            (
                func.count().filter(
                    OrderBooster.status.in_([
                        OrderBoosterStatus.ACCEPTED,
                        OrderBoosterStatus.ACTIVE,
                        OrderBoosterStatus.COMPLETED,
                    ])
                ).cast(Float)
                / func.count().filter(
                    OrderBooster.status != OrderBoosterStatus.REASSIGNED
                ).cast(Float)
            ).label("acceptance_rate"),
        )
        .group_by(OrderBooster.booster_id)
        .having(func.count().filter(OrderBooster.status != OrderBoosterStatus.REASSIGNED) > 0)
        .cte("booster_acceptance")
    )

    # Main query: compute PERCENT_RANK for the target booster across all peers
    ranked = (
        select(
            booster_agg.c.booster_id,
            booster_agg.c.completions,
            booster_agg.c.avg_response_minutes,
            booster_ratings.c.avg_rating,
            booster_acceptance.c.acceptance_rate,
            func.percent_rank().over(
                order_by=booster_agg.c.completions.asc()
            ).label("completions_pctile"),
            func.percent_rank().over(
                order_by=booster_ratings.c.avg_rating.asc().nulls_first()
            ).label("rating_pctile"),
            # Response time: lower is better, so ORDER BY DESC (fastest = highest rank)
            func.percent_rank().over(
                order_by=booster_agg.c.avg_response_minutes.desc().nulls_first()
            ).label("response_time_pctile"),
            func.percent_rank().over(
                order_by=booster_acceptance.c.acceptance_rate.asc().nulls_first()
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

    if peer_count == 0:
        return BoosterPercentilesResponse(peer_count=0)

    # Single booster edge case: PERCENT_RANK returns 0.0 for 1 row; override to 1.0
    if peer_count == 1:
        # Check if the single booster is the requesting user
        single_check = await db.execute(
            select(booster_agg.c.booster_id).limit(1)
        )
        single_id = single_check.scalar_one_or_none()
        if single_id == user.id:
            return BoosterPercentilesResponse(
                completions_percentile=1.0,
                rating_percentile=1.0,
                response_time_percentile=1.0,
                acceptance_rate_percentile=1.0,
                peer_count=1,
            )
        return BoosterPercentilesResponse(peer_count=1)

    # Fetch the requesting booster's percentile row
    result = await db.execute(
        select(ranked).where(ranked.c.booster_id == user.id)
    )
    row = result.one_or_none()

    if row is None:
        return BoosterPercentilesResponse(peer_count=peer_count)

    return BoosterPercentilesResponse(
        completions_percentile=round(float(row.completions_pctile), 3) if row.completions_pctile is not None else None,
        rating_percentile=round(float(row.rating_pctile), 3) if row.rating_pctile is not None else None,
        response_time_percentile=round(float(row.response_time_pctile), 3) if row.response_time_pctile is not None else None,
        acceptance_rate_percentile=round(float(row.acceptance_rate_pctile), 3) if row.acceptance_rate_pctile is not None else None,
        peer_count=peer_count,
    )


@router.post("/{order_id}/accept-assignment", response_model=OrderResponse)
async def accept_assignment(
    order_id: UUID,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Accept an assigned order (booster only)."""
    # Lock the order row
    result = await db.execute(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.status == OrderStatus.CANCELLED:
        raise HTTPException(status_code=400, detail="This order has been cancelled")
    if order.booster_id != user.id:
        raise HTTPException(status_code=403, detail="You are not the assigned booster")

    # Reassignment resets the order to CONFIRMED but gives the new lead an
    # ACTIVE slot. Only solo orders can start here without a pending invitation.
    eligible = [OrderBoosterStatus.INVITED]
    if order.status == OrderStatus.CONFIRMED and order.required_boosters == 1:
        eligible.append(OrderBoosterStatus.ACTIVE)
    ob_result = await db.execute(
        select(OrderBooster).where(
            OrderBooster.order_id == order_id,
            OrderBooster.booster_id == user.id,
            OrderBooster.status.in_(eligible),
        ).with_for_update()
    )
    order_booster = ob_result.scalar_one_or_none()
    if not order_booster:
        raise HTTPException(status_code=400, detail="No pending assignment found")

    # Check expiry
    if (order_booster.status == OrderBoosterStatus.INVITED and order_booster.invitation_expires_at
            and order_booster.invitation_expires_at < _utc_now_naive()):
        raise HTTPException(status_code=400, detail="Assignment has expired")

    # A reassigned booster is already active: only a roll winner answers an invitation.
    was_invited = order_booster.status == OrderBoosterStatus.INVITED

    # Transition OrderBooster to ACTIVE and lock payout
    order_booster.status = OrderBoosterStatus.ACTIVE
    order_booster.accepted_at = _utc_now_naive()
    order_booster.payout_amount = calculate_payout_per_booster(order.total_gold, order.required_boosters, get_settings().booster_earnings_rate_bp)

    # Transition order to IN_PROGRESS
    await execute_status_transition(
        db=db,
        order=order,
        new_status=OrderStatus.IN_PROGRESS,
        actor_type=ActorType.BOOSTER,
        actor_id=user.id,
    )

    # Auto-set initial tracking step to WAITING
    await execute_step_transition(
        db=db,
        order=order,
        new_step=BoostStep.WAITING,
        actor_type=ActorType.SYSTEM,
        actor_id=None,
    )

    await db.flush()

    # Save IDs before commit to avoid MissingGreenlet
    customer_id = str(order.customer_id)
    booster_username = user.discord_username
    booster_discord_id = user.discord_id
    order_id_str = str(order.id)

    await db.commit()

    # Eagerly reload order with service for response
    reload_result = await db.execute(
        select(Order)
        .options(selectinload(Order.service))
        .where(Order.id == order_id)
    )
    order = reload_result.scalar_one()

    # Notify customer that booster accepted
    await notify_booster_assigned(db, order, booster_username)
    # Background tasks run before get_db commits, and the bot writes the ticket on
    # this order before it answers: with the notification still open, both would wait.
    await db.commit()

    # Broadcast order update via WebSocket
    await manager.broadcast({
        "type": "order_update",
        "data": {
            "order_id": order_id_str,
            "order_number": order.order_number,
            "status": order.status.value,
        }
    })

    # Discord opens the order's ticket now, not when the roll closed.
    if was_invited:
        background_tasks.add_task(notify_bot_assignment, order.order_number, "accepted", booster_discord_id)

    return OrderResponse.model_validate(order)


@router.post("/{order_id}/decline-assignment", response_model=OrderResponse)
async def decline_assignment(
    order_id: UUID,
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Decline an assigned order (booster only). Returns order to queue."""
    # Lock the order row
    result = await db.execute(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.status == OrderStatus.CANCELLED:
        raise HTTPException(status_code=400, detail="This order has been cancelled")
    if order.booster_id != user.id:
        raise HTTPException(status_code=403, detail="You are not the assigned booster")

    # Lock the OrderBooster row
    ob_result = await db.execute(
        select(OrderBooster).where(
            OrderBooster.order_id == order_id,
            OrderBooster.booster_id == user.id,
            OrderBooster.status == OrderBoosterStatus.INVITED,
        ).with_for_update()
    )
    order_booster = ob_result.scalar_one_or_none()
    if not order_booster:
        raise HTTPException(status_code=400, detail="No pending assignment found")

    # Decline: set status, clear assignment
    order_booster.status = OrderBoosterStatus.DECLINED
    order.booster_id = None
    order.roll_winner_id = None
    # Order stays CONFIRMED -- returns to queue

    order_id_str = str(order.id)

    await db.commit()

    # Reload order for response
    reload_result = await db.execute(
        select(Order)
        .options(selectinload(Order.service))
        .where(Order.id == order_id)
    )
    order = reload_result.scalar_one()

    # Broadcast order update so queue refreshes
    await manager.broadcast({
        "type": "order_update",
        "data": {
            "order_id": order_id_str,
            "order_number": order.order_number,
            "status": order.status.value,
        }
    })

    return OrderResponse.model_validate(order)
