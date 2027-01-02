"""Booster-facing order endpoints: queue, recommendations, earnings, performance, assignment."""
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import Float, String, and_, case, cast, exists, func, select
from sqlalchemy.orm import selectinload
from uuid import UUID
from datetime import timedelta

from app.database import get_db
from app.own_days import FirstDay, LastDay, days_of, so_long_before
from app.websocket import OWED, QUEUE, manager

from app.models.order import Order, OrderStatus
from app.models.order import OrderBooster, OrderBoosterStatus, PaymentStatus
from app.models.booster_payment import BoosterPayment
from app.models.customer import Review
from app.models.service import Service
from app.models.user import User
from app.schemas.order import (
    OrderResponse,
    QueueOrderResponse, AssignedOrderResponse,
    BoosterEarningsResponse, CompletedJobResponse, CompletedJobsResponse,
    BoosterPerformanceResponse,
    PerformanceTrendPoint, PeriodComparison, PerformanceTrendsResponse,
    BoosterPlacesResponse, PlaceResponse,
    RecommendedOrderResponse,
)
from app.services import assignment_service
from app.services.auth import get_booster_or_admin
from app.services.bot_webhook import tell_ticket
from app.services.notification_service import notify_booster_assigned, notify_order_status_change
from app.services.order_notices import everybody_in
from app.services.team_sync import tell_customer
from app.services.assembly_service import booster_share, estimated_share
from app.services.booster_payouts import open_payout_filter, paid_orders
from app.services.booster_stats import (
    CREDITED_SEATS, completed_by, completed_jobs, counts_for_acceptance, job, jobs, minutes_to_answer, review_credits, review_of_place,
    was_accepted,
)

from app.routers.orders._helpers import (
    _fetch_queue_orders,
    _build_queue_fields,
    _compute_delta,
    for_a_booster,
    notify_bot_assignment,
    what_it_takes,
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
                scheduled_for=order.scheduled_for,
                required_boosters=order.required_boosters,
                selected_options=order.selected_options,
                payout_amount=payout,
                my_role=ob.plays if ob else None,
                invitation_expires_at=ob.invitation_expires_at if ob else None,
                **what_it_takes(order),
            )
        )

    return responses


@router.get("/my-earnings", response_model=BoosterEarningsResponse)
async def get_my_earnings(
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """Get aggregated earnings for the current booster: pending (UNPAID), confirmed (PAID), and lifetime totals."""
    return await booster_earnings(db, user.id)


@router.get("/my-completed", response_model=CompletedJobsResponse)
async def get_my_completed(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=1000),  # My Orders asks for all the ones that it shows at once, each time that something changes
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """The completed orders of the current booster, each with its gold, if it was paid and its stars."""
    return await completed_list(db, user.id, page, page_size)


async def _jobs_of(db: AsyncSession, order_ids: list[str]) -> dict[str, dict]:
    """How a booster reads each job that they finished, by one of its orders: the order, or the raid run that it is a seat of. They open the
    run, and not the orders of its customers."""
    return {str(order.id): {
        "order_id": str(order.id), "order_number": order.raid_run.name if order.raid_run else order.order_number,
        "run_number": order.raid_run.number if order.raid_run else None,
        "service_name": service.name if order.raid_run and service else order.sold_as(service),
        "character_name": None if order.raid_run else order.character_name, "character_realm": None if order.raid_run else order.character_realm,
    } for order, service in await db.execute(
        select(Order, Service).join(Service, Order.service_id == Service.id, isouter=True).where(Order.id.in_([UUID(one) for one in order_ids]))
    )}


def _their_completed(user_id: UUID, *columns):
    """A query on the orders that a booster completed, each with the place that they have in it: one from before the places has none."""
    return select(*columns).select_from(Order).outerjoin(OrderBooster, and_(
        OrderBooster.order_id == Order.id, OrderBooster.booster_id == user_id, OrderBooster.status.in_(CREDITED_SEATS),
    )).where(completed_by(user_id))


async def _paid_by_hand(db: AsyncSession, order_ids: list[UUID]) -> set[UUID]:
    """Which of these orders, where a booster has no place, an admin wrote down as paid. Not one with the place of somebody else: what they
    were paid is not theirs."""
    if not order_ids:
        return set()
    alone = list(await db.scalars(select(Order.id).where(Order.id.in_(order_ids), ~exists().where(OrderBooster.order_id == Order.id))))
    return await paid_orders(db, alone) if alone else set()


async def completed_list(db: AsyncSession, user_id: UUID, page: int, page_size: int) -> CompletedJobsResponse:
    """Shared by the web and Discord. A raid run is one of them, with all of its seats: they are paid at once."""
    credits = review_credits()
    gold = func.coalesce(OrderBooster.payout_amount, estimated_share())
    ended = func.max(func.coalesce(OrderBooster.completed_at, Order.completed_at))
    first = func.min(cast(Order.id, String))
    # Nobody confirms a share of 0, as the one of a seat that went back whole: what has nothing to be paid waits for nothing
    paid = func.coalesce(func.bool_and(OrderBooster.payment_status.is_not_distinct_from(PaymentStatus.PAID)).filter(gold > 0), True)
    rows = (await db.execute(
        _their_completed(user_id, first, func.sum(gold), paid, func.count(OrderBooster.id), ended, func.avg(credits.c.rating))
        .outerjoin(Review, Review.order_id == Order.id)
        .outerjoin(credits, and_(credits.c.review_id == Review.id, credits.c.booster_id == user_id))
        .group_by(job()).order_by(ended.desc().nulls_last(), first).offset((page - 1) * page_size).limit(page_size)
    )).all()
    named = await _jobs_of(db, [order_id for order_id, *_ in rows])
    by_hand = await _paid_by_hand(db, [UUID(order_id) for order_id, _, is_paid, places, *_ in rows if not places and not is_paid])
    return CompletedJobsResponse(
        jobs=[CompletedJobResponse(
            **named[order_id], gold_amount=int(gold), completed_at=completed_at, rating=None if rating is None else round(rating),
            status="confirmed" if is_paid or UUID(order_id) in by_hand else "pending",
        ) for order_id, gold, is_paid, _, completed_at, rating in rows],
        total=await db.scalar(completed_jobs(user_id)), page=page, page_size=page_size,
    )


async def booster_earnings(db: AsyncSession, user_id: UUID) -> BoosterEarningsResponse:
    """Shared by the web and Discord. Of the same orders as completed_list: what is not paid here is not paid there."""
    gold = func.coalesce(OrderBooster.payout_amount, estimated_share())
    lifetime_earnings, confirmed_earnings = (await db.execute(_their_completed(
        user_id, func.coalesce(func.sum(gold), 0), func.coalesce(func.sum(gold).filter(OrderBooster.payment_status == PaymentStatus.PAID), 0),
    ))).one()
    without_a_place = dict((await db.execute(_their_completed(user_id, Order.id, gold).where(OrderBooster.id.is_(None)))).tuples().all())
    confirmed_earnings += sum(without_a_place[order_id] for order_id in await _paid_by_hand(db, list(without_a_place)))

    on_its_way = await db.scalar(
        select(func.coalesce(func.sum(BoosterPayment.amount), 0)).where(BoosterPayment.booster_id == user_id, open_payout_filter())
    )

    return BoosterEarningsResponse(
        pending_earnings=int(lifetime_earnings - confirmed_earnings),
        on_its_way=int(on_its_way),
        confirmed_earnings=int(confirmed_earnings),
        lifetime_earnings=int(lifetime_earnings),
    )


@router.get("/my-performance", response_model=BoosterPerformanceResponse)
async def get_my_performance(
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """Get performance metrics for the current booster.

    Returns total completions, average rating, average response time
    and acceptance rate.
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

    return BoosterPerformanceResponse(
        total_completions=total_completions,
        average_rating=average_rating,
        review_count=review_count,
        avg_response_time_minutes=avg_response_minutes,
        acceptance_rate=acceptance_rate,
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


@router.get("/my-performance/places", response_model=BoosterPlacesResponse)
async def get_performance_places(
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """Get the place of the current booster among the ones who have each figure, and how many those are.

    Counts all the boosters with at least 1 completed order. Whoever ties for
    a place has the best of them. No individual booster data is exposed -- only
    the requesting booster's own places. Each figure is the one of
    /my-performance, which is on the same page.
    """
    # CTE: per-booster rating averages
    credits = review_credits()
    booster_ratings = (
        select(credits.c.booster_id, func.avg(credits.c.rating).label("avg_rating"))
        .group_by(credits.c.booster_id)
        .cte("booster_ratings")
    )

    # CTE: per-booster response times and acceptance rates
    booster_answers = (
        select(
            OrderBooster.booster_id,
            minutes_to_answer().label("avg_response_minutes"),
            (
                func.count().filter(
                    was_accepted()
                ).cast(Float)
                / func.nullif(func.count().filter(
                    counts_for_acceptance()
                ), 0)
            ).label("acceptance_rate"),
        )
        .group_by(OrderBooster.booster_id)
        .cte("booster_answers")
    )

    figures = {  # each with the best first
        "completions": (User.total_completed, User.total_completed.desc()),
        "rating": (booster_ratings.c.avg_rating, booster_ratings.c.avg_rating.desc()),
        "response_time": (booster_answers.c.avg_response_minutes, booster_answers.c.avg_response_minutes.asc()),
        "acceptance_rate": (booster_answers.c.acceptance_rate, booster_answers.c.acceptance_rate.desc()),
    }

    # Main query: the place of every booster. Without the figure (nobody reviewed them, or ever asked them) there is none, and it
    # is not that they are worse than somebody
    ranked = (
        select(User.id, *(column for name, (figure, best_first) in figures.items() for column in (
            case((figure.isnot(None), func.rank().over(order_by=best_first.nulls_last()))).label(name),
            func.count(figure).over().label(f"{name}_of"),
        )))
        .select_from(User)
        .outerjoin(booster_ratings, User.id == booster_ratings.c.booster_id)
        .outerjoin(booster_answers, User.id == booster_answers.c.booster_id)
        .where(User.total_completed > 0)
    ).subquery("ranked")

    # Only the requesting booster's row
    row = (await db.execute(select(ranked).where(ranked.c.id == user.id))).mappings().one_or_none()
    if row is None:
        return BoosterPlacesResponse()
    return BoosterPlacesResponse(**{
        name: row[name] and PlaceResponse(place=row[name], of=row[f"{name}_of"]) for name in figures
    })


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
    people = await everybody_in(db, order.id)
    # Background tasks run before get_db commits, and the bot writes the ticket on
    # this order before it answers: with the notification still open, both would wait.
    await db.commit()

    # Broadcast order update via WebSocket. After a decline the queue refreshes with it, and one that starts is in what its booster and its
    # advertiser earn. It is saved: a notice that fails is only logged
    try:
        await manager.notify_order_update(
            {"order_id": str(order.id), "order_number": order.order_number, "status": order.status.value}, str(order.customer_id), booster_discord_id,
            lists=[OWED] if answer == "accepted" else [QUEUE], people=people,
        )
    except Exception:
        logger.warning("WebSocket notification failed for order %s", order.id, exc_info=True)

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
    order = await answer_assignment(db, order, user, "accepted", background_tasks)
    return for_a_booster(OrderResponse.model_validate(order), order, user, taken=True)


@router.post("/{order_id}/decline-assignment", response_model=OrderResponse)
async def decline_assignment(
    order_id: UUID,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Decline an assigned order (booster only). Returns order to queue."""
    order = await db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    order = await answer_assignment(db, order, user, "declined", background_tasks)
    return for_a_booster(OrderResponse.model_validate(order), order, user, taken=False)
