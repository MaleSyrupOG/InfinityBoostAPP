"""Booster character linking model for addon-Discord verification.

Each booster/advertiser links exactly one WoW character to their Discord account.
The addon generates a verification token, the bot validates it, and the addon
unlocks once the user enters the bot's unlock code.
"""

import uuid
import enum
from datetime import datetime, timezone

from sqlalchemy import String, Enum, DateTime, Boolean
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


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
    linked_by: Mapped[LinkedBy] = mapped_column(
        Enum(LinkedBy), default=LinkedBy.SELF
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utc_now_naive
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utc_now_naive, onupdate=_utc_now_naive
    )

    def __repr__(self) -> str:
        status = "verified" if self.verified else "unverified"
        return f"<BoosterCharacter {self.character_name}-{self.character_realm} ({status})>"
