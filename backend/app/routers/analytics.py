"""Analytics API endpoints for admin dashboard."""
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy import select, func, case
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.order import Order, OrderStatus, OrderBooster, OrderBoosterStatus
from app.models.customer import Review
from app.models.user import User
from app.own_days import FirstDay, LastDay, days_of
from app.permissions import require_permission, MANAGE_ORDERS
from app.services.analytics_service import analytics_service
from app.services.assembly_service import estimated_share
from app.services.booster_stats import jobs, minutes_to_answer, review_of_place

router = APIRouter(prefix="/analytics", tags=["Analytics"])

TimeZone = Annotated[str | None, Query(max_length=64, description="Whose hours, days and months these are. Without it, the ones of UTC")]


@router.get("/summary")
async def get_analytics_summary(
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Get quick summary stats for the analytics dashboard."""
    return await analytics_service.get_dashboard_summary(db)


@router.get("/orders")
async def get_order_volume(
    days: int = Query(default=30, ge=1, le=365, description="Number of days to analyze"),
    time_zone: TimeZone = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Get order volume, completion rate, and cancellation rate analytics."""
    return await analytics_service.get_order_volume_analytics(db, days, time_zone)


@router.get("/revenue")
async def get_revenue_analytics(
    days: int = Query(default=30, ge=1, le=365, description="Number of days to analyze"),
    time_zone: TimeZone = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Get revenue analytics with daily/weekly/monthly breakdowns."""
    return await analytics_service.get_revenue_analytics(db, days, time_zone)


@router.get("/services")
async def get_service_popularity(
    days: int = Query(default=30, ge=1, le=365, description="Number of days to analyze"),
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """What each service and each category brought."""
    return await analytics_service.get_service_popularity(db, days)


@router.get("/peak-hours")
async def get_peak_hours(
    days: int = Query(default=30, ge=1, le=365, description="Number of days to analyze"),
    time_zone: TimeZone = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Get peak hours and day analysis for order patterns."""
    return await analytics_service.get_peak_hours_analysis(db, days, time_zone)


@router.get("/customers")
async def get_customers(
    time_zone: TimeZone = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Who completed an order, since the first one: what they spent, their tier, and whether they come back."""
    return await analytics_service.get_customers(db, time_zone)


@router.get("/advertiser-performance")
async def get_advertiser_analytics(
    days: int = Query(default=30, ge=1, le=365, description="Number of days to analyze"),
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Get advertiser conversion analytics with tier-grouped summaries."""
    return await analytics_service.get_advertiser_analytics(db, days)


@router.get("/booster-performance")
async def get_booster_performance(
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Get performance metrics for all boosters (admin report)."""
    return await analytics_service.get_all_booster_performance(db)


@router.get("/booster-performance/{booster_id}/trends")
async def get_booster_trends(
    booster_id: UUID,
    start_date: FirstDay | None = None,
    end_date: LastDay | None = None,
    granularity: Literal["week", "month"] = Query("week"),
    time_zone: TimeZone = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS),
):
    """Get historical trend data for a specific booster (admin view). The weeks and the months are the ones of `time_zone`."""

    days = await days_of(db, start_date, end_date, time_zone)
    start_dt, end_dt = days.begin, days.end

    payout_expr = func.coalesce(OrderBooster.payout_amount, estimated_share())

    trunc_expr = func.date_trunc(granularity, days.at_theirs(OrderBooster.completed_at))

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
            OrderBooster.booster_id == booster_id,
            OrderBooster.status == OrderBoosterStatus.COMPLETED,
            OrderBooster.completed_at >= start_dt,
            OrderBooster.completed_at < end_dt,
        )
        .group_by(trunc_expr)
        .order_by(trunc_expr)
    )

    trend_points = []
    for row in data_result.all():
        trend_points.append({
            "period": row.period.date().isoformat(),
            "completions": int(row.completions),
            "avg_rating": round(float(row.avg_rating), 1) if row.avg_rating is not None else None,
            "avg_response_minutes": round(float(row.avg_response_minutes), 1) if row.avg_response_minutes is not None else None,
            "earnings": int(row.earnings) if row.earnings is not None else 0,
        })

    return {
        "data": trend_points,
        "start_date": days.first.isoformat(),
        "end_date": days.last.isoformat(),
        "granularity": granularity,
    }
