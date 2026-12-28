"""Public configuration endpoint for the frontend and the Discord bot."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.services.referral_service import current_reward
from app.services.tier_service import get_active_configs, how_to_reach

router = APIRouter(prefix="/config", tags=["Config"])


class AdvertiserRate(BaseModel):
    """What an advertiser earns in a tier, for who thinks about becoming one."""

    tier: str
    name: str
    rate_display: str
    how_to_reach: str


class PublicConfigResponse(BaseModel):
    """Public configuration values served to the frontend and the Discord bot."""

    booster_earnings_rate: float
    schedule_max_days: int
    advertiser_rates: list[AdvertiserRate]
    friend_reward: str | None  # what the code of a friend gives now. None while it is off


@router.get("", response_model=PublicConfigResponse)
async def get_public_config(db: AsyncSession = Depends(get_db)) -> PublicConfigResponse:
    """Return public configuration values. No authentication required."""
    settings = get_settings()
    return PublicConfigResponse(
        booster_earnings_rate=settings.booster_earnings_rate_bp / 10000,
        schedule_max_days=settings.schedule_max_days,
        advertiser_rates=[
            AdvertiserRate(
                tier=config.tier_level.value, name=config.display_name, rate_display=f"{config.commission_rate_bp / 100:g}%",
                how_to_reach=how_to_reach(config),
            ) for config in await get_active_configs(db)
        ],
        friend_reward=await current_reward(db),
    )
