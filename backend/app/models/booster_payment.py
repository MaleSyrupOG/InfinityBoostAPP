"""Booster payment models for secure payment verification."""
import uuid
import secrets
import string
from datetime import datetime, timedelta, timezone
from enum import Enum
from sqlalchemy import Column, String, BigInteger, DateTime, ForeignKey, Enum as SQLEnum, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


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


def generate_payment_code() -> str:
    """Generate a unique payment code like PAY-XXXXXX."""
    chars = string.ascii_uppercase + string.digits
    # Remove confusing characters
    chars = chars.replace('O', '').replace('0', '').replace('I', '').replace('1', '').replace('L', '')
    code = ''.join(secrets.choice(chars) for _ in range(6))
    return f"PAY-{code}"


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

    @property
    def is_expired(self) -> bool:
        """Check if the payment code has expired."""
        return _utc_now_naive() > self.expires_at and self.status not in [PaymentStatus.CONFIRMED, PaymentStatus.CANCELLED]

    def mark_as_sent(self):
        """Mark payment as sent by admin."""
        self.status = PaymentStatus.AWAITING_CONFIRMATION
        self.sent_at = _utc_now_naive()

    def confirm(self):
        """Confirm payment received by booster."""
        self.status = PaymentStatus.CONFIRMED
        self.confirmed_at = _utc_now_naive()

    def cancel(self):
        """Cancel the payment."""
        self.status = PaymentStatus.CANCELLED

    def expire(self):
        """Mark payment as expired."""
        self.status = PaymentStatus.EXPIRED
