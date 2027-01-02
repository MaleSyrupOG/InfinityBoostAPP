"""Public configuration endpoint for the frontend and the Discord bot."""
from dataclasses import asdict

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.schemas.user import GameRole
from app.services.referral_service import current_reward
from app.services.tier_service import WHAT_COUNTS, get_active_configs, how_to_reach
from app.wow_classes import CLASSES, Armor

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
    what_counts: str  # for a tier and for a milestone, as every page says it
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
                tier=config.tier_level.value, name=config.display_name, rate_display=config.commission_rate_display,
                how_to_reach=how_to_reach(config),
            ) for config in await get_active_configs(db)
        ],
        what_counts=WHAT_COUNTS,
        friend_reward=await current_reward(db),
    )


class SpecResponse(BaseModel):
    key: str
    name: str
    role: GameRole


class ClassResponse(BaseModel):
    """A class of the game. Its key is what an order or a character saves."""

    key: str
    name: str
    armor: Armor
    specs: list[SpecResponse]


@router.get("/classes", response_model=list[ClassResponse])
async def get_classes():
    """The classes of the game with their specializations, for every menu of the web and of Discord. No authentication required."""
    return [asdict(one) for one in CLASSES.values()]
