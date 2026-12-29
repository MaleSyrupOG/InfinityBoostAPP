import uuid
import enum
from datetime import datetime, timezone
from sqlalchemy import String, Enum, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID
from app.database import Base
from app.models.written import WrittenJSON, WrittenString, WrittenText


class AdvertiserApplicationStatus(str, enum.Enum):
    PENDING = "pending"
    REVIEWING = "reviewing"
    APPROVED = "approved"
    REJECTED = "rejected"


class AdvertiserApplication(Base):
    __tablename__ = "advertiser_applications"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )

    # Discord info (not unique - users can reapply after rejection or role removal)
    discord_id: Mapped[str] = mapped_column(String(50), index=True)
    discord_username: Mapped[str] = mapped_column(WrittenString(100))
    discord_message_id: Mapped[str | None] = mapped_column(String(50), nullable=True)

    # Character info
    character_name: Mapped[str] = mapped_column(WrittenString(100))
    character_realm: Mapped[str] = mapped_column(WrittenString(100))
    region: Mapped[str] = mapped_column(String(10))  # EU, US, KR, TW

    # Application details
    experience_level: Mapped[str] = mapped_column(String(50))  # none, some, experienced, veteran
    previous_communities: Mapped[str | None] = mapped_column(WrittenText, nullable=True)
    languages: Mapped[list] = mapped_column(WrittenJSON, default=list)
    availability: Mapped[str] = mapped_column(String(20))  # 5-10, 10-20, 20-30, 30+
    why_join: Mapped[str] = mapped_column(WrittenText)

    # Status
    status: Mapped[str] = mapped_column(
        Enum(
            AdvertiserApplicationStatus,
            values_callable=lambda x: [e.value for e in x],
            name="advertiserapplicationstatus",
            create_type=False
        ),
        default=AdvertiserApplicationStatus.PENDING.value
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
        return f"<AdvertiserApplication {self.discord_username} - {self.status.value}>"


# Import at bottom to avoid circular imports
from app.models.user import User
