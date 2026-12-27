"""Customer Experience models: Order Favorites, Screenshots, Enhanced Reviews."""
import uuid
import enum
from datetime import datetime, timezone
from sqlalchemy import String, Integer, DateTime, ForeignKey, Text, Boolean, text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID, JSONB
from app.database import Base


class OrderFavorite(Base):
    """Saved order templates for quick reordering."""
    __tablename__ = "order_favorites"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id")
    )
    service_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("services.id", ondelete="CASCADE")
    )

    # Template name for easy identification
    name: Mapped[str] = mapped_column(String(100))

    # Character info snapshot
    character_name: Mapped[str] = mapped_column(String(50))
    character_realm: Mapped[str] = mapped_column(String(100))
    character_class: Mapped[str | None] = mapped_column(String(50), nullable=True)
    faction: Mapped[str] = mapped_column(String(10))  # alliance, horde
    region: Mapped[str] = mapped_column(String(5))  # EU, US, KR, TW

    # Selected options snapshot
    selected_options: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    # Usage tracking
    times_used: Mapped[int] = mapped_column(Integer, default=0)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )

    # Relationships
    user: Mapped["User"] = relationship("User", backref="order_favorites")
    service: Mapped["Service"] = relationship("Service")


class OrderScreenshot(Base):
    """Screenshots uploaded by boosters for order progress."""
    __tablename__ = "order_screenshots"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE")
    )
    booster_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id")
    )

    # Screenshot info
    image_url: Mapped[str] = mapped_column(String(500))
    caption: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Discord: whether the bot still has to show it, and where its message is
    discord_due: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    discord_channel_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    discord_message_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    # Deleted on the web. The row stays until the bot has deleted its message
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )

    # Relationships
    order: Mapped["Order"] = relationship("Order", back_populates="screenshots")
    booster: Mapped["User"] = relationship("User")


class BoostStep(str, enum.Enum):
    """Standard boost steps for live tracking."""
    WAITING = "waiting"              # Waiting for booster to start
    PREPARING = "preparing"          # Booster preparing/logging in
    IN_PROGRESS = "in_progress"      # Actively working
    FINAL_STAGE = "final_stage"      # Near completion
    WRAPPING_UP = "wrapping_up"      # Finishing touches
    WAITING_COMPLETION = "waiting_completion"  # Ready for admin to complete
    COMPLETED = "completed"          # Done


# Step display names and descriptions
BOOST_STEP_INFO = {
    BoostStep.WAITING: {
        "name": "Waiting to Start",
        "description": "Your booster will begin shortly",
        "icon": "clock",
        "order": 1
    },
    BoostStep.PREPARING: {
        "name": "Preparing",
        "description": "Booster is getting ready",
        "icon": "settings",
        "order": 2
    },
    BoostStep.IN_PROGRESS: {
        "name": "In Progress",
        "description": "Your boost is underway",
        "icon": "play",
        "order": 3
    },
    BoostStep.FINAL_STAGE: {
        "name": "Final Stage",
        "description": "Almost there!",
        "icon": "flag",
        "order": 4
    },
    BoostStep.WRAPPING_UP: {
        "name": "Wrapping Up",
        "description": "Finishing final details",
        "icon": "check-circle",
        "order": 5
    },
    BoostStep.WAITING_COMPLETION: {
        "name": "Waiting for Completion",
        "description": "Ready for admin to mark complete",
        "icon": "clipboard-check",
        "order": 6
    },
    BoostStep.COMPLETED: {
        "name": "Completed",
        "description": "Your boost is complete!",
        "icon": "trophy",
        "order": 7
    }
}


# Import at bottom to avoid circular imports
from app.models.user import User
from app.models.service import Service
from app.models.order import Order
