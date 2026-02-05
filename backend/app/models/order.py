import uuid
import enum
from datetime import datetime, timezone
from sqlalchemy import String, Text, Enum, DateTime, BigInteger, ForeignKey, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID, JSONB
from app.database import Base


def _utc_now_naive() -> datetime:
    """Return current UTC time as a naive datetime.

    asyncpg 0.31+ rejects timezone-aware datetimes for TIMESTAMP WITHOUT
    TIME ZONE columns.  All model defaults must use naive UTC values.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)


class OrderStatus(str, enum.Enum):
    PENDING = "pending"          # Waiting for payment
    CONFIRMED = "confirmed"      # Payment received, waiting for booster
    ROLLING = "rolling"          # Open for booster rolls
    IN_PROGRESS = "in_progress"  # Booster working on it
    COMPLETED = "completed"      # Service delivered
    CANCELLED = "cancelled"      # Order cancelled


class Faction(str, enum.Enum):
    ALLIANCE = "alliance"
    HORDE = "horde"


class Region(str, enum.Enum):
    EU = "eu"
    US = "us"
    KR = "kr"
    TW = "tw"


class BoostStep(str, enum.Enum):
    """Standard boost steps for live tracking."""
    WAITING = "waiting"
    PREPARING = "preparing"
    IN_PROGRESS = "in_progress"
    FINAL_STAGE = "final_stage"
    WRAPPING_UP = "wrapping_up"
    WAITING_COMPLETION = "waiting_completion"
    COMPLETED = "completed"


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    order_number: Mapped[str] = mapped_column(
        String(20), unique=True, index=True
    )  # e.g., WOW-0001

    # Relations (with indexes for faster queries)
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), index=True
    )
    booster_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True
    )
    advertiser_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True
    )
    service_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("services.id", ondelete="SET NULL"), nullable=True, index=True
    )

    # Order details (status indexed for filtering)
    status: Mapped[OrderStatus] = mapped_column(
        Enum(OrderStatus), default=OrderStatus.PENDING, index=True
    )
    total_gold: Mapped[int] = mapped_column(BigInteger)
    gold_paid: Mapped[int] = mapped_column(BigInteger, default=0)

    # Selected options stored as JSON
    # e.g., {"key_level": "15", "timed": true, "armor_stack": 2}
    selected_options: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    # Character info
    character_name: Mapped[str] = mapped_column(String(50))
    character_realm: Mapped[str] = mapped_column(String(100))
    character_class: Mapped[str | None] = mapped_column(String(50), nullable=True)
    faction: Mapped[Faction] = mapped_column(Enum(Faction))
    region: Mapped[Region] = mapped_column(Enum(Region))

    # Additional info
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    discord_channel_id: Mapped[str | None] = mapped_column(String(50), nullable=True)

    # Scheduled boost
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Live tracking
    current_step: Mapped[BoostStep | None] = mapped_column(
        Enum(BoostStep), nullable=True, default=None
    )
    step_updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Roll system
    roll_ends_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    roll_winner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )

    # Timestamps (created_at indexed for sorting)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utc_now_naive, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utc_now_naive, onupdate=_utc_now_naive
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Cancellation tracking
    cancellation_dm_sent: Mapped[bool] = mapped_column(Boolean, default=False)

    # Affiliate balance discount
    affiliate_balance_used: Mapped[int] = mapped_column(BigInteger, default=0)  # Gold discount from affiliate balance

    # Relationships
    customer: Mapped["User"] = relationship(
        "User", back_populates="customer_orders", foreign_keys=[customer_id]
    )
    booster: Mapped["User | None"] = relationship(
        "User", back_populates="booster_orders", foreign_keys=[booster_id]
    )
    advertiser: Mapped["User | None"] = relationship(
        "User", back_populates="advertiser_orders", foreign_keys=[advertiser_id]
    )
    service: Mapped["Service | None"] = relationship("Service", back_populates="orders")
    transactions: Mapped[list["Transaction"]] = relationship(
        "Transaction", back_populates="order", cascade="all, delete-orphan"
    )
    review: Mapped["Review | None"] = relationship(
        "Review", back_populates="order", uselist=False
    )
    progress_updates: Mapped[list["OrderProgress"]] = relationship(
        "OrderProgress", back_populates="order", cascade="all, delete-orphan"
    )
    screenshots: Mapped[list["OrderScreenshot"]] = relationship(
        "OrderScreenshot", back_populates="order", cascade="all, delete-orphan"
    )
    rolls: Mapped[list["OrderRoll"]] = relationship(
        "OrderRoll", back_populates="order", cascade="all, delete-orphan"
    )
    roll_winner: Mapped["User | None"] = relationship(
        "User", foreign_keys=[roll_winner_id]
    )

    @property
    def is_paid(self) -> bool:
        return self.gold_paid >= self.total_gold

    def __repr__(self):
        return f"<Order {self.order_number} ({self.status.value})>"


class OrderRoll(Base):
    """Tracks booster rolls on orders."""
    __tablename__ = "order_rolls"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), index=True
    )
    booster_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), index=True
    )
    roll_value: Mapped[int] = mapped_column(BigInteger)  # Random roll value 1-100
    rolled_at: Mapped[datetime] = mapped_column(DateTime, default=_utc_now_naive)

    # Relationships
    order: Mapped["Order"] = relationship("Order", back_populates="rolls")
    booster: Mapped["User"] = relationship("User")

    def __repr__(self):
        return f"<OrderRoll order={self.order_id} booster={self.booster_id} roll={self.roll_value}>"


# Import at bottom to avoid circular imports
from app.models.user import User
from app.models.service import Service
from app.models.transaction import Transaction
from app.models.customer import Review, OrderProgress
from app.models.customer_experience import OrderScreenshot
