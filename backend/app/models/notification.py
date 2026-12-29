import uuid
import enum
from datetime import datetime, timezone
from sqlalchemy import String, Text, Enum, DateTime, Boolean, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID
from app.database import Base
from app.models.written import WrittenText


class NotificationType(str, enum.Enum):
    ORDER_CREATED = "order_created"
    ORDER_CONFIRMED = "order_confirmed"
    ORDER_IN_PROGRESS = "order_in_progress"
    ORDER_COMPLETED = "order_completed"
    ORDER_CANCELLED = "order_cancelled"
    PRICE_SET = "price_set"
    BOOSTER_ASSIGNED = "booster_assigned"
    PROGRESS_UPDATE = "progress_update"
    PAYMENT_RECEIVED = "payment_received"
    GIFT_CARD_DELIVERED = "gift_card_delivered"  # Gift card code sent to customer
    ORDER_READY_FOR_COMPLETION = "order_ready_for_completion"  # Booster marked order ready
    MILESTONE_ACHIEVED = "milestone_achieved"
    SLA_WARNING = "sla_warning"
    SLA_BREACH = "sla_breach"
    DISPUTE_RESOLVED = "dispute_resolved"
    BOOSTER_WARNING_ISSUED = "booster_warning_issued"
    REFERRAL_REWARD = "referral_reward"  # An order gave the reward for a friend


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )

    # Who receives this notification
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id")
    )

    # Related order (optional)
    order_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id"), nullable=True
    )

    # Notification details
    type: Mapped[NotificationType] = mapped_column(Enum(NotificationType))
    title: Mapped[str] = mapped_column(String(200))
    message: Mapped[str] = mapped_column(WrittenText)  # the older ones have the name of a custom order with its codes
    # The page of the web that it opens. Null: the one of its order, if it has one
    url: Mapped[str | None] = mapped_column(String(200), nullable=True)

    # Status
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="notifications")
    order: Mapped["Order | None"] = relationship("Order")

    def __repr__(self):
        return f"<Notification {self.type.value} for user {self.user_id}>"


class PushSubscription(Base):
    """Stores web push notification subscriptions for users."""
    __tablename__ = "push_subscriptions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )

    # Who owns this subscription
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id")
    )

    # Push subscription details (from browser)
    endpoint: Mapped[str] = mapped_column(Text, unique=True)
    p256dh_key: Mapped[str] = mapped_column(String(200))  # Public key
    auth_key: Mapped[str] = mapped_column(String(50))  # Auth secret

    # Device/browser info (optional)
    user_agent: Mapped[str | None] = mapped_column(String(500), nullable=True)
    device_name: Mapped[str | None] = mapped_column(String(100), nullable=True)

    # Subscription preferences
    notify_orders: Mapped[bool] = mapped_column(Boolean, default=True)
    notify_messages: Mapped[bool] = mapped_column(Boolean, default=True)
    notify_promotions: Mapped[bool] = mapped_column(Boolean, default=False)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="push_subscriptions")

    def __repr__(self):
        return f"<PushSubscription {self.id} for user {self.user_id}>"


# Import at bottom to avoid circular imports
from app.models.user import User
from app.models.order import Order
