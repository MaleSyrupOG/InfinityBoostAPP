"""Booster payment models for secure payment verification."""
import uuid
from datetime import datetime, timedelta, timezone
from enum import Enum
from sqlalchemy import String, BigInteger, DateTime, ForeignKey, Enum as SQLEnum, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.utils.code_generation import generate_payment_code


def _utc_now_naive() -> datetime:
    """Return current UTC as naive datetime (asyncpg rejects tz-aware for TIMESTAMP WITHOUT TIME ZONE)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class PaymentStatus(str, Enum):
    """Status of a booster payment."""
    PENDING = "pending"  # Payment initiated, code generated
    AWAITING_CONFIRMATION = "awaiting_confirmation"  # Admin marked as sent, waiting for booster
    CONFIRMED = "confirmed"  # Booster confirmed receipt
    EXPIRED = "expired"  # Code expired without confirmation
    CANCELLED = "cancelled"  # Payment cancelled by admin


class BoosterPayment(Base):
    """Tracks payments from admin to boosters with verification codes."""
    __tablename__ = "booster_payments"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Who is being paid
    booster_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), index=True)

    # Who initiated the payment
    admin_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), index=True)

    # Payment details
    amount: Mapped[int] = mapped_column(BigInteger)  # Gold amount
    payment_code: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    status: Mapped[PaymentStatus] = mapped_column(SQLEnum(PaymentStatus), default=PaymentStatus.PENDING)

    # Optional notes
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # When admin marked as sent
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # When booster confirmed
    expires_at: Mapped[datetime] = mapped_column(DateTime)  # When the code expires

    # Related order IDs (optional - for tracking which orders this payment covers)
    order_ids: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON array of order IDs

    # Relationships
    booster: Mapped["User"] = relationship("User", foreign_keys=[booster_id], backref="received_payments")
    admin: Mapped["User"] = relationship("User", foreign_keys=[admin_id], backref="initiated_payments")

    def __init__(self, **kwargs):
        if 'payment_code' not in kwargs:
            kwargs['payment_code'] = generate_payment_code()
        if 'expires_at' not in kwargs:
            kwargs['expires_at'] = _utc_now_naive() + timedelta(hours=24)
        super().__init__(**kwargs)

    # Valid status transitions — terminal states (CONFIRMED, CANCELLED, EXPIRED) have no outbound edges
    _TRANSITIONS: dict[PaymentStatus, list[PaymentStatus]] = {
        PaymentStatus.PENDING: [PaymentStatus.AWAITING_CONFIRMATION, PaymentStatus.CANCELLED, PaymentStatus.EXPIRED],
        PaymentStatus.AWAITING_CONFIRMATION: [PaymentStatus.CONFIRMED, PaymentStatus.CANCELLED, PaymentStatus.EXPIRED],
    }

    @property
    def is_expired(self) -> bool:
        """Check if the payment code has expired."""
        return _utc_now_naive() > self.expires_at and self.status not in [PaymentStatus.CONFIRMED, PaymentStatus.CANCELLED, PaymentStatus.EXPIRED]

    def _validate_transition(self, target: PaymentStatus) -> None:
        """Raise ValueError if the transition from current status to target is not allowed."""
        allowed = self._TRANSITIONS.get(self.status, [])
        if target not in allowed:
            raise ValueError(
                f"Cannot transition from {self.status.value} to {target.value}"
            )

    def mark_as_sent(self):
        """Mark payment as sent by admin. Only valid from PENDING."""
        self._validate_transition(PaymentStatus.AWAITING_CONFIRMATION)
        self.status = PaymentStatus.AWAITING_CONFIRMATION
        self.sent_at = _utc_now_naive()

    def confirm(self):
        """Confirm payment received by booster. Only valid from AWAITING_CONFIRMATION."""
        self._validate_transition(PaymentStatus.CONFIRMED)
        self.status = PaymentStatus.CONFIRMED
        self.confirmed_at = _utc_now_naive()

    def cancel(self):
        """Cancel the payment. Only valid from PENDING or AWAITING_CONFIRMATION."""
        self._validate_transition(PaymentStatus.CANCELLED)
        self.status = PaymentStatus.CANCELLED

    def expire(self):
        """Mark payment as expired. Only valid from PENDING or AWAITING_CONFIRMATION."""
        self._validate_transition(PaymentStatus.EXPIRED)
        self.status = PaymentStatus.EXPIRED
