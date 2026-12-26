"""Public configuration endpoint for the frontend and the Discord bot."""
from fastapi import APIRouter
from pydantic import BaseModel

from app.config import get_settings

router = APIRouter(prefix="/config", tags=["Config"])


class PublicConfigResponse(BaseModel):
    """Public configuration values served to the frontend and the Discord bot."""

    booster_earnings_rate: float
    schedule_max_days: int


@router.get("", response_model=PublicConfigResponse)
async def get_public_config() -> PublicConfigResponse:
    """Return public configuration values. No authentication required."""
    settings = get_settings()
    return PublicConfigResponse(
        booster_earnings_rate=settings.booster_earnings_rate_bp / 10000,
        schedule_max_days=settings.schedule_max_days,
    )
