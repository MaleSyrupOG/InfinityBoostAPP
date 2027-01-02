"""Admin dashboard statistics endpoint."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.user import User
from app.own_days import FirstDay
from app.permissions import require_permission, MANAGE_ORDERS
from app.services.order_service import get_order_stats

router = APIRouter()


@router.get("/stats")
async def get_stats(
    today: FirstDay | None = None,
    admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db),
):
    """Get dashboard statistics. `today`: when the day of whoever looks begins, for the orders of today. Without it, the one of UTC."""
    return await get_order_stats(db, today)
