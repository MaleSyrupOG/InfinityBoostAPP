import uuid
import enum
from datetime import datetime
from sqlalchemy import String, Text, Enum, DateTime, Boolean, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID
from app.database import Base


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
    message: Mapped[str] = mapped_column(Text)

    # Status
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="notifications")
    order: Mapped["Order | None"] = relationship("Order")

    def __repr__(self):
        return f"<Notification {self.type.value} for user {self.user_id}>"


# Import at bottom to avoid circular imports
from app.models.user import User
from app.models.order import Order
