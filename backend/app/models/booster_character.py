"""Booster character linking model for addon-Discord verification.

Each booster/advertiser links exactly one WoW character to their Discord account.
The addon generates a verification token, the bot validates it, and the addon
unlocks once the user enters the bot's unlock code.
"""

import uuid
import enum
from datetime import datetime, timezone

from sqlalchemy import String, DateTime, Boolean
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.order import Faction, Region
from app.validation import is_in_the_game


def _utc_now_naive() -> datetime:
    """Return current UTC time as a naive datetime.

    asyncpg 0.31+ rejects timezone-aware datetimes for TIMESTAMP WITHOUT
    TIME ZONE columns.  All model defaults must use naive UTC values.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)


class LinkedBy(str, enum.Enum):
    SELF = "self"
    ADMIN = "admin"


class BoosterCharacter(Base):
    __tablename__ = "booster_characters"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    discord_id: Mapped[str] = mapped_column(
        String(50), unique=True, index=True
    )
    character_name: Mapped[str] = mapped_column(String(50))
    character_realm: Mapped[str] = mapped_column(String(100))
    region: Mapped[str] = mapped_column(String(10))
    faction: Mapped[str] = mapped_column(String(10))
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    verified_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True
    )
    linked_by: Mapped[str] = mapped_column(
        String(10), default=LinkedBy.SELF.value
    )
    # Optional payment alt — if set, payouts go here instead of main character. It is in the same region
    payment_character_name: Mapped[str | None] = mapped_column(
        String(50), nullable=True
    )
    payment_character_realm: Mapped[str | None] = mapped_column(
        String(100), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utc_now_naive
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utc_now_naive, onupdate=_utc_now_naive
    )

    @property
    def known_faction(self) -> Faction | None:
        """The one that they said, or the game for them. Not the one that an admin linked: it was Horde whenever the admin left it out, and
        those cannot be told apart."""
        said = self.faction.lower() if self.faction and self.linked_by != LinkedBy.ADMIN.value else None
        return next((one for one in Faction if one.value == said), None)

    @property
    def payout_name(self) -> str:
        """Character name for payouts: payment alt if set, otherwise main."""
        return self.payment_character_name or self.character_name

    @property
    def payout_realm(self) -> str:
        """Character realm for payouts: payment alt if set, otherwise main."""
        return self.payment_character_realm or self.character_realm

    @property
    def in_the_game(self) -> bool:
        """Can the addon invite it? One from before can have a name that no character has."""
        return is_in_the_game(self.character_name, self.character_realm)

    @property
    def gets_gold(self) -> bool:
        """The same, of the one that gets the payouts."""
        return is_in_the_game(self.payout_name, self.payout_realm)

    def is_in(self, region: Region) -> bool:
        """Is it there? In another region its name is of somebody else, and no gold gets from one to another."""
        return self.region.lower() == region.value

    @property
    def names(self) -> list[str]:
        """The characters that are theirs, as the game writes them."""
        alt = [f"{self.payment_character_name}-{self.payment_character_realm}"] if self.payment_character_name else []
        return [f"{self.character_name}-{self.character_realm}", *alt]

    @property
    def has_payment_alt(self) -> bool:
        return self.payment_character_name is not None

    def __repr__(self) -> str:
        status = "verified" if self.verified else "unverified"
        return f"<BoosterCharacter {self.character_name}-{self.character_realm} ({status})>"
