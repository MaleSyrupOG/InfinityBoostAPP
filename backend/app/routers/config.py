"""Public configuration endpoint for frontend consumption."""
from fastapi import APIRouter
from pydantic import BaseModel

from app.services.assembly_service import BOOSTER_EARNINGS_RATE

router = APIRouter(prefix="/config", tags=["Config"])


class PublicConfigResponse(BaseModel):
    """Public configuration values served to the frontend."""

    booster_earnings_rate: float


@router.get("", response_model=PublicConfigResponse)
async def get_public_config() -> PublicConfigResponse:
    """Return public configuration values. No authentication required."""
    return PublicConfigResponse(
        booster_earnings_rate=BOOSTER_EARNINGS_RATE,
    )
