"""CRUD operations for booster character linking and verification."""

import re
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.booster_character import BoosterCharacter, LinkedBy


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _as_the_game_compares(name: str) -> str:
    """The game writes a realm without its spaces and hyphens where a name goes with it, and capitals do not matter."""
    character, _, realm = name.partition("-")
    letters = re.sub(r"[\W_]", "", realm)
    return f"{character.strip()}-{letters}".casefold()


def same_character(name: str, *others: str) -> bool:
    """Is this character, with its realm, one of those?"""
    return _as_the_game_compares(name) in map(_as_the_game_compares, others)


async def get_character_by_discord_id(
    db: AsyncSession,
    discord_id: str,
) -> BoosterCharacter | None:
    """Return the linked character for a Discord user, or None."""
    result = await db.execute(
        select(BoosterCharacter).where(BoosterCharacter.discord_id == discord_id)
    )
    return result.scalar_one_or_none()


def _region(said: str) -> str:
    region = said.lower()
    if region not in ("us", "eu", "kr", "tw", "cn"):
        raise HTTPException(status_code=400, detail=f"Invalid region: {region}")
    return region


async def others_who_have(
    db: AsyncSession, discord_id: str, character_name: str, character_realm: str, region: str,
) -> list[BoosterCharacter]:
    """The links of this character to other accounts. One character is of one person, so whoever asks waits for the ones who are changing
    these links. An admin can be changing the one of whoever asks too, so what they have is read after this. There can be several from
    before, and they stay until an admin says whose it is."""
    await db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended("the linked characters", 0))))
    linked = await db.scalars(select(BoosterCharacter).where(
        func.lower(BoosterCharacter.region) == _region(region), BoosterCharacter.discord_id != discord_id,
    ).order_by(BoosterCharacter.created_at))
    return [one for one in linked if same_character(f"{character_name}-{character_realm}", f"{one.character_name}-{one.character_realm}")]


def _refuse_the_one_of_another(others: list[BoosterCharacter], character_name: str, character_realm: str) -> None:
    if others:
        raise HTTPException(
            status_code=409,
            detail=(
                f"{character_name}-{character_realm} is linked to another account. "
                "If it is yours, ask an admin to change it with /admin-link"
            ),
        )


async def link_character(
    db: AsyncSession,
    discord_id: str,
    character_name: str,
    character_realm: str,
    region: str,
    faction: str,
) -> BoosterCharacter:
    """Quick-link a character (unverified). Rejects if already linked."""
    others = await others_who_have(db, discord_id, character_name, character_realm, region)
    existing = await get_character_by_discord_id(db, discord_id)
    if existing:
        raise HTTPException(
            status_code=409,
            detail=(
                f"You already have {existing.character_name}-{existing.character_realm} linked. "
                "Contact an admin to change it."
            ),
        )

    region = _region(region)
    faction = faction.lower()
    if faction not in ("alliance", "horde"):
        raise HTTPException(status_code=400, detail=f"Invalid faction: {faction}")
    _refuse_the_one_of_another(others, character_name, character_realm)

    char = BoosterCharacter(
        discord_id=discord_id,
        character_name=character_name,
        character_realm=character_realm,
        region=region,
        faction=faction,
        verified=False,
        linked_by=LinkedBy.SELF.value,
        created_at=_utc_now_naive(),
        updated_at=_utc_now_naive(),
    )
    db.add(char)
    await db.flush()
    return char


async def verify_character(
    db: AsyncSession,
    discord_id: str,
    character_name: str,
    character_realm: str,
    region: str,
    faction: str,
) -> BoosterCharacter:
    """Verify a character from an addon token. Creates or upgrades the record.

    Whoever is verified gets it as it is with a token of the same character: a new computer, or an addon that was reset, asks for the code
    again. Only the name and the realm are looked at: an admin who linked somebody could leave the region and the faction out, and what is saved
    from then can be wrong.
    """
    others = await others_who_have(db, discord_id, character_name, character_realm, region)
    existing = await get_character_by_discord_id(db, discord_id)

    region = _region(region)
    faction = faction.lower()

    if existing and existing.verified:
        theirs = f"{existing.character_name}-{existing.character_realm}"
        if same_character(f"{character_name}-{character_realm}", theirs):
            return existing
        raise HTTPException(
            status_code=409,
            detail=(
                f"You already have {theirs} verified, and this token is of another character. "
                "Contact an admin to change it with /admin-link: you get the code of the new one then."
            ),
        )

    _refuse_the_one_of_another(others, character_name, character_realm)
    now = _utc_now_naive()

    if existing:
        # Upgrade unverified link
        existing.character_name = character_name
        existing.character_realm = character_realm
        existing.region = region
        existing.faction = faction
        existing.verified = True
        existing.verified_at = now
        existing.linked_by = LinkedBy.SELF.value
        existing.updated_at = now
        await db.flush()
        return existing

    # Create new verified record
    char = BoosterCharacter(
        discord_id=discord_id,
        character_name=character_name,
        character_realm=character_realm,
        region=region,
        faction=faction,
        verified=True,
        verified_at=now,
        linked_by=LinkedBy.SELF.value,
        created_at=now,
        updated_at=now,
    )
    db.add(char)
    await db.flush()
    return char


async def admin_link_character(
    db: AsyncSession,
    discord_id: str,
    character_name: str,
    character_realm: str,
    region: str,
    faction: str,
) -> BoosterCharacter:
    """Admin override: link or replace a character, always verified. Take it from others_who_have before."""
    existing = await get_character_by_discord_id(db, discord_id)
    now = _utc_now_naive()

    region = _region(region)
    faction = faction.lower()

    if existing:
        existing.character_name = character_name
        existing.character_realm = character_realm
        existing.region = region
        existing.faction = faction
        existing.verified = True
        existing.verified_at = now
        existing.linked_by = LinkedBy.ADMIN.value
        existing.updated_at = now
        await db.flush()
        return existing

    char = BoosterCharacter(
        discord_id=discord_id,
        character_name=character_name,
        character_realm=character_realm,
        region=region,
        faction=faction,
        verified=True,
        verified_at=now,
        linked_by=LinkedBy.ADMIN.value,
        created_at=now,
        updated_at=now,
    )
    db.add(char)
    await db.flush()
    return char


async def set_payment_alt(
    db: AsyncSession,
    discord_id: str,
    character_name: str | None,
    character_realm: str | None,
) -> BoosterCharacter:
    """Set or clear the payment alt character. Pass None to clear."""
    existing = await get_character_by_discord_id(db, discord_id)
    if not existing:
        raise HTTPException(status_code=404, detail="No character linked. Use /link-character first.")

    if character_name and character_realm:
        existing.payment_character_name = character_name.strip()
        existing.payment_character_realm = character_realm.strip()
    else:
        existing.payment_character_name = None
        existing.payment_character_realm = None

    existing.updated_at = _utc_now_naive()
    await db.flush()
    return existing


async def unlink_character(
    db: AsyncSession,
    discord_id: str,
) -> bool:
    """Remove a character link. Returns True if deleted, False if not found."""
    existing = await get_character_by_discord_id(db, discord_id)
    if not existing:
        return False
    await db.delete(existing)
    await db.flush()
    return True
