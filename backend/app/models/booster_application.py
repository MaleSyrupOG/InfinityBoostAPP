import uuid
import enum
from datetime import datetime, timezone
from sqlalchemy import String, Enum, DateTime, Integer, ForeignKey, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID
from app.database import Base
from app.models.written import WrittenString, WrittenText


class BoosterApplicationStatus(str, enum.Enum):
    PENDING = "pending"
    REVIEWING = "reviewing"
    APPROVED = "approved"
    REJECTED = "rejected"


class PaymentPreference(str, enum.Enum):
    TRADE = "trade"
    MAIL = "mail"
    AUCTION = "auction"


class BoosterApplication(Base):
    __tablename__ = "booster_applications"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )

    # Discord info (not unique - users can reapply after rejection or role removal)
    discord_id: Mapped[str] = mapped_column(String(50), index=True)
    discord_username: Mapped[str] = mapped_column(WrittenString(100))
    discord_message_id: Mapped[str | None] = mapped_column(String(50), nullable=True)  # Message ID in applications channel

    # Character info
    character_name: Mapped[str] = mapped_column(WrittenString(100))
    character_realm: Mapped[str] = mapped_column(WrittenString(100))
    region: Mapped[str] = mapped_column(String(10))  # EU, US, KR, TW

    # Application details
    experience_description: Mapped[str] = mapped_column(WrittenText)
    specialties: Mapped[list] = mapped_column(JSON, default=list)  # ["mythic_plus", "raid", "pvp", etc.]
    hours_per_week: Mapped[int] = mapped_column(Integer)

    # Optional profile links
    raiderio_url: Mapped[str | None] = mapped_column(WrittenString(500), nullable=True)
    warcraftlogs_url: Mapped[str | None] = mapped_column(WrittenString(500), nullable=True)

    # Payment preference
    payment_preference: Mapped[PaymentPreference] = mapped_column(
        Enum(PaymentPreference), default=PaymentPreference.TRADE
    )

    # Status
    status: Mapped[BoosterApplicationStatus] = mapped_column(
        Enum(BoosterApplicationStatus), default=BoosterApplicationStatus.PENDING
    )

    # Admin review
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    admin_notes: Mapped[str | None] = mapped_column(WrittenText, nullable=True)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )

    # Relationships
    reviewer: Mapped["User | None"] = relationship("User", foreign_keys=[reviewed_by])

    def __repr__(self):
        return f"<BoosterApplication {self.discord_username} - {self.status.value}>"


# Import at bottom to avoid circular imports
from app.models.user import User
