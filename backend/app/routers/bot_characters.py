"""Bot API endpoints for character linking and verification."""

import logging
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime

from app.config import get_settings
from app.database import get_db
from app.models.audit import AuditAction
from app.models.order import Faction
from app.models.user import User
from app.owner import refuse_to_touch
from app.permissions import MANAGE_USERS, discord_permission
from app.services.audit_service import log_audit_event
from app.services.character_service import (
    get_character_by_discord_id,
    link_character,
    verify_character,
    admin_link_character,
    unlink_character,
    set_payment_alt,
)

logger = logging.getLogger(__name__)

_settings = get_settings()

router = APIRouter(prefix="/bot/characters", tags=["Bot Character Linking"])


def _verify_bot_key(request: Request) -> bool:
    x_bot_key = request.headers.get("X-Bot-Key")
    if not x_bot_key:
        raise HTTPException(status_code=401, detail="Not authenticated")
    if secrets.compare_digest(x_bot_key, get_settings().bot_api_key):
        return True
    previous_key = _settings.previous_bot_api_key
    if previous_key and secrets.compare_digest(x_bot_key, previous_key):
        return True
    raise HTTPException(status_code=401, detail="Not authenticated")


# --- Schemas ---

class CharacterLinkRequest(BaseModel):
    model_config = ConfigDict(strict=True)

    discord_id: str = Field(..., max_length=50)
    character_name: str = Field(..., max_length=50)
    character_realm: str = Field(..., max_length=100)
    region: str = Field(..., max_length=10)
    faction: str = Field(..., max_length=10)


class CharacterVerifyRequest(BaseModel):
    model_config = ConfigDict(strict=True)

    discord_id: str = Field(..., max_length=50)
    character_name: str = Field(..., max_length=50)
    character_realm: str = Field(..., max_length=100)
    region: str = Field(..., max_length=10)
    faction: str = Field(..., max_length=10)


class AdminLinkRequest(BaseModel):
    model_config = ConfigDict(strict=True)

    discord_id: str = Field(..., max_length=50)
    character_name: str = Field(..., max_length=50)
    character_realm: str = Field(..., max_length=100)
    region: str = Field("eu", max_length=10)
    faction: str = Field("horde", max_length=10)


class PaymentAltRequest(BaseModel):
    model_config = ConfigDict(strict=True)

    discord_id: str = Field(..., max_length=50)
    character_name: str | None = Field(None, max_length=50)
    character_realm: str | None = Field(None, max_length=100)


class CharacterResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    discord_id: str
    character_name: str
    character_realm: str
    region: str
    faction: str
    known_faction: Faction | None  # none: nobody has said it, whatever `faction` says
    verified: bool
    verified_at: datetime | None = None
    linked_by: str
    payment_character_name: str | None = None
    payment_character_realm: str | None = None
    payout_name: str = ""
    payout_realm: str = ""
    has_payment_alt: bool = False


# --- Endpoints ---

@router.post("/link", response_model=CharacterResponse)
async def link_character_endpoint(
    data: CharacterLinkRequest,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(_verify_bot_key),
):
    """Quick-link a character (unverified). Rejects if already linked."""
    char = await link_character(
        db,
        discord_id=data.discord_id,
        character_name=data.character_name,
        character_realm=data.character_realm,
        region=data.region,
        faction=data.faction,
    )
    logger.info(
        "Character linked (unverified): %s-%s for discord_id=%s",
        char.character_name, char.character_realm, char.discord_id,
    )
    return char


@router.post("/verify", response_model=CharacterResponse)
async def verify_character_endpoint(
    data: CharacterVerifyRequest,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(_verify_bot_key),
):
    """Verify a character from an addon token. Creates or upgrades, and the same one again changes nothing."""
    char = await verify_character(
        db,
        discord_id=data.discord_id,
        character_name=data.character_name,
        character_realm=data.character_realm,
        region=data.region,
        faction=data.faction,
    )
    logger.info(
        "Character verified: %s-%s for discord_id=%s",
        char.character_name, char.character_realm, char.discord_id,
    )
    return char


@router.get("/{discord_id}", response_model=CharacterResponse | None)
async def get_character_endpoint(
    discord_id: str,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(_verify_bot_key),
):
    """Get the linked character for a Discord user."""
    char = await get_character_by_discord_id(db, discord_id)
    if not char:
        raise HTTPException(status_code=404, detail="No character linked for this user")
    return char


@router.post("/admin-link", response_model=CharacterResponse, dependencies=[Depends(_verify_bot_key)])
async def admin_link_character_endpoint(
    data: AdminLinkRequest,
    admin: User = discord_permission(MANAGE_USERS),
    db: AsyncSession = Depends(get_db),
):
    """Admin override: link or replace a character, always verified."""
    refuse_to_touch(data.discord_id, admin)
    char = await admin_link_character(
        db,
        discord_id=data.discord_id,
        character_name=data.character_name,
        character_realm=data.character_realm,
        region=data.region,
        faction=data.faction,
    )
    await log_audit_event(
        db, AuditAction.CHARACTER_LINKED, admin, resource_type="character", resource_id=char.discord_id,
        resource_name=f"{char.character_name}-{char.character_realm}", details={"source": "discord"},
    )
    logger.info(
        "Admin-linked character: %s-%s for discord_id=%s",
        char.character_name, char.character_realm, char.discord_id,
    )
    return char


@router.post("/payment-alt", response_model=CharacterResponse)
async def set_payment_alt_endpoint(
    data: PaymentAltRequest,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(_verify_bot_key),
):
    """Set or clear payment alt character. Pass null names to clear."""
    char = await set_payment_alt(
        db,
        discord_id=data.discord_id,
        character_name=data.character_name,
        character_realm=data.character_realm,
    )
    action = "set" if data.character_name else "cleared"
    logger.info(
        "Payment alt %s for discord_id=%s: %s-%s",
        action, char.discord_id,
        char.payment_character_name or "none",
        char.payment_character_realm or "none",
    )
    return char


@router.delete("/{discord_id}", dependencies=[Depends(_verify_bot_key)])
async def unlink_character_endpoint(
    discord_id: str,
    admin: User = discord_permission(MANAGE_USERS),
    db: AsyncSession = Depends(get_db),
):
    """Remove a character link (admin use)."""
    refuse_to_touch(discord_id, admin)
    char = await get_character_by_discord_id(db, discord_id)
    if not char:
        raise HTTPException(status_code=404, detail="No character linked for this user")
    await unlink_character(db, discord_id)
    await log_audit_event(
        db, AuditAction.CHARACTER_UNLINKED, admin, resource_type="character", resource_id=discord_id,
        resource_name=f"{char.character_name}-{char.character_realm}", details={"source": "discord"},
    )
    logger.info("Character unlinked for discord_id=%s", discord_id)
    return {"detail": "Character unlinked"}
