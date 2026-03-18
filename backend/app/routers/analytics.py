"""Analytics API endpoints for admin dashboard."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.user import User
from app.services.auth import get_admin_user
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
