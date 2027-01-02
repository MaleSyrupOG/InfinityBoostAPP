"""Bot API endpoints for character linking and verification."""

import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime

from app.database import get_db
from app.middleware import verify_bot_key
from app.models.audit import AuditAction
from app.models.order import Faction
from app.models.user import User
from app.owner import refuse_to_touch
from app.permissions import MANAGE_USERS, discord_permission
from app.services.audit_service import log_audit_event
from app.services.character_service import (
    others_who_have,
    get_character_by_discord_id,
    same_character,
    link_character,
    verify_character,
    admin_link_character,
    unlink_character,
    set_payment_alt,
)
from app.validation import LinkedName, RealmName

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/bot/characters", tags=["Bot Character Linking"])


# --- Schemas ---

class CharacterLinkRequest(BaseModel):
    model_config = ConfigDict(strict=True)

    discord_id: str = Field(..., max_length=50)
    character_name: LinkedName
    character_realm: RealmName
    region: str = Field(..., max_length=10)
    faction: str = Field(..., max_length=10)


class CharacterVerifyRequest(BaseModel):
    model_config = ConfigDict(strict=True)

    discord_id: str = Field(..., max_length=50)
    character_name: LinkedName
    character_realm: RealmName
    region: str = Field(..., max_length=10)
    faction: str = Field(..., max_length=10)


class AdminLinkRequest(BaseModel):
    model_config = ConfigDict(strict=True)

    discord_id: str = Field(..., max_length=50)
    character_name: LinkedName
    character_realm: RealmName
    region: str = Field(..., max_length=10)
    faction: str = Field(..., max_length=10)


class PaymentAltRequest(BaseModel):
    model_config = ConfigDict(strict=True)

    discord_id: str = Field(..., max_length=50)
    character_name: LinkedName | None = None
    character_realm: RealmName | None = None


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
    in_the_game: bool  # the addon can invite it: one from before can have a name that no character has


class AdminLinkResponse(CharacterResponse):
    taken_from: list[str]  # the Discord ID of whoever had it, who has none now. The bot tells them
    payouts_taken_from: list[str]  # and of whoever was only paid with it: their payouts go to the one that they linked


# --- Endpoints ---

@router.post("/link", response_model=CharacterResponse)
async def link_character_endpoint(
    data: CharacterLinkRequest,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
):
    """Quick-link a character (unverified). Rejects if already linked, by them or by somebody else."""
    char = await link_character(
        db,
        discord_id=data.discord_id,
        character_name=data.character_name,
        character_realm=data.character_realm,
        region=data.region,
        faction=data.faction,
    )
    logger.info("Character linked (unverified): %s", char.id)
    return char


@router.post("/verify", response_model=CharacterResponse)
async def verify_character_endpoint(
    data: CharacterVerifyRequest,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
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
    logger.info("Character verified: %s", char.id)
    return char


@router.get("/{discord_id}", response_model=CharacterResponse | None)
async def get_character_endpoint(
    discord_id: str,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
):
    """Get the linked character for a Discord user."""
    char = await get_character_by_discord_id(db, discord_id)
    if not char:
        raise HTTPException(status_code=404, detail="No character linked for this user")
    return char


@router.post("/admin-link", response_model=AdminLinkResponse, dependencies=[Depends(verify_bot_key)])
async def admin_link_character_endpoint(
    data: AdminLinkRequest,
    admin: User = discord_permission(MANAGE_USERS),
    db: AsyncSession = Depends(get_db),
):
    """Admin override: link or replace a character, always verified. Whoever else had it, or was paid with it, loses it."""
    refuse_to_touch(data.discord_id, admin)
    others = await others_who_have(db, data.discord_id, data.character_name, data.character_realm, data.region)
    for other in others:
        refuse_to_touch(other.discord_id, admin, "This character is linked to")
    taken_from, payouts_taken_from = [], []
    for other in others:
        character, details = f"{other.character_name}-{other.character_realm}", {"source": "discord", "given_to": data.discord_id}
        if same_character(f"{data.character_name}-{data.character_realm}", character):
            await unlink_character(db, other.discord_id)
            taken_from.append(other.discord_id)
        else:  # only their payouts go to it: they keep the one that they linked
            character, details = f"{other.payout_name}-{other.payout_realm}", {**details, "was": "payout character"}
            await set_payment_alt(db, other.discord_id, None, None)
            payouts_taken_from.append(other.discord_id)
        await log_audit_event(
            db, AuditAction.CHARACTER_UNLINKED, admin, resource_type="character", resource_id=other.discord_id, resource_name=character,
            details=details,
        )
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
    logger.info("Admin-linked character: %s", char.id)
    return AdminLinkResponse(
        **CharacterResponse.model_validate(char).model_dump(), taken_from=taken_from, payouts_taken_from=payouts_taken_from,
    )


@router.post("/payment-alt", response_model=CharacterResponse)
async def set_payment_alt_endpoint(
    data: PaymentAltRequest,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
):
    """Set or clear payment alt character. Pass null names to clear. Rejects the one of somebody else."""
    char = await set_payment_alt(
        db,
        discord_id=data.discord_id,
        character_name=data.character_name,
        character_realm=data.character_realm,
    )
    action = "set" if data.character_name else "cleared"
    logger.info("Payment alt %s: %s", action, char.id)
    return char


@router.delete("/{discord_id}", dependencies=[Depends(verify_bot_key)])
async def unlink_character_endpoint(
    discord_id: str,
    admin: User = discord_permission(MANAGE_USERS),
    db: AsyncSession = Depends(get_db),
):
    """Remove a character link (admin use)."""
    refuse_to_touch(discord_id, admin)
    char = await unlink_character(db, discord_id)
    if not char:
        raise HTTPException(status_code=404, detail="No character linked for this user")
    await log_audit_event(
        db, AuditAction.CHARACTER_UNLINKED, admin, resource_type="character", resource_id=discord_id,
        resource_name=f"{char.character_name}-{char.character_realm}", details={"source": "discord"},
    )
    logger.info("Character unlinked: %s", char.id)
    return {"detail": "Character unlinked"}
