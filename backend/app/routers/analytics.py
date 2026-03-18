"""Analytics API endpoints for admin dashboard."""
from datetime import date, datetime, timedelta, time, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy import select, func, and_, case
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.expression import literal

from app.config import get_settings
from app.database import get_db
from app.models.order import Order, OrderStatus, OrderBooster, OrderBoosterStatus
from app.models.customer import Review
from app.models.user import User
from app.permissions import require_permission, MANAGE_ORDERS
from app.services.analytics_service import analytics_service

router = APIRouter(prefix="/analytics", tags=["Analytics"])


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
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Get order volume, completion rate, and cancellation rate analytics."""
    return await analytics_service.get_order_volume_analytics(db, days)


@router.get("/revenue")
async def get_revenue_analytics(
    days: int = Query(default=30, ge=1, le=365, description="Number of days to analyze"),
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Get revenue analytics with daily/weekly/monthly breakdowns."""
    return await analytics_service.get_revenue_analytics(db, days)


@router.get("/services")
async def get_service_popularity(
    days: int = Query(default=30, ge=1, le=365, description="Number of days to analyze"),
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Get service popularity and conversion rate analytics."""
    return await analytics_service.get_service_popularity(db, days)


@router.get("/peak-hours")
async def get_peak_hours(
    days: int = Query(default=30, ge=1, le=365, description="Number of days to analyze"),
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Get peak hours and day analysis for order patterns."""
    return await analytics_service.get_peak_hours_analysis(db, days)


@router.get("/retention")
async def get_customer_retention(
    days: int = Query(default=90, ge=1, le=365, description="Number of days to analyze"),
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Get customer retention and lifetime value metrics."""
    return await analytics_service.get_customer_retention(db, days)


@router.get("/customer-ltv")
async def get_customer_ltv(
    days: int = Query(default=90, ge=1, le=365, description="Number of days to analyze"),
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS)
):
    """Get customer lifetime value report with retention curve and top customers."""
    return await analytics_service.get_customer_ltv_report(db, days)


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
    start_date: date | None = None,
    end_date: date | None = None,
    granularity: Literal["week", "month"] = Query("week"),
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_ORDERS),
):
    """Get historical trend data for a specific booster (admin view)."""

    if end_date is None:
        end_date = datetime.now(timezone.utc).date()
    if start_date is None:
        start_date = end_date - timedelta(weeks=12)

    start_dt = datetime.combine(start_date, time.min)
    end_dt = datetime.combine(end_date + timedelta(days=1), time.min)

    settings = get_settings()
    payout_expr = func.coalesce(
        OrderBooster.payout_amount,
        func.floor(Order.total_gold * literal(settings.booster_earnings_rate_bp) / literal(10000) / func.nullif(Order.required_boosters, 0)),
    )

    trunc_expr = func.date_trunc(granularity, OrderBooster.completed_at)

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
        .outerjoin(Review, and_(Review.order_id == OrderBooster.order_id, Review.booster_id == booster_id))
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
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "granularity": granularity,
    }
