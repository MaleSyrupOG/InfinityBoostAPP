"""Advertiser payment models for secure payment verification."""
import uuid
from datetime import datetime, timedelta, timezone
from enum import Enum
from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, String, Text, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.utils.code_generation import generate_payment_code


def _utc_now_naive() -> datetime:
    """Return current UTC as naive datetime (asyncpg rejects tz-aware for TIMESTAMP WITHOUT TIME ZONE)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class AdvertiserPaymentStatus(str, Enum):
    """Status of an advertiser payment."""
    PENDING = "pending"  # Payment initiated, code generated
    AWAITING_CONFIRMATION = "awaiting_confirmation"  # Admin marked as sent, waiting for advertiser
    CONFIRMED = "confirmed"  # Advertiser confirmed receipt
    EXPIRED = "expired"  # Code expired without confirmation
    CANCELLED = "cancelled"  # Payment cancelled by admin


class AdvertiserPayment(Base):
    """Tracks payments from admin to advertisers with verification codes. What an advertiser kept of an order that they collected
    is one of them, and so is, with its amount below 0, what they pay back: `kind` says which."""
    __tablename__ = "advertiser_payments"
    __table_args__ = (
        CheckConstraint("kept_order_id IS NULL OR amount > 0", name="ck_advertiser_payments_kept"),
        CheckConstraint("paid_back_order_id IS NULL OR amount < 0", name="ck_advertiser_payments_paid_back"),
        # An order keeps its commission once
        Index("uq_advertiser_payments_kept", "kept_order_id", unique=True, postgresql_where=text("status = 'confirmed'")),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Who is being paid
    advertiser_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), index=True)

    # Who initiated the payment
    admin_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), index=True)

    # Payment details
    amount: Mapped[int] = mapped_column(BigInteger)  # Gold amount
    payment_code: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(50), default="pending")

    # Optional notes
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # When admin marked as sent
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # When advertiser confirmed
    expires_at: Mapped[datetime] = mapped_column(DateTime)  # When the code expires

    # Related order IDs (optional - for tracking which orders this payment covers)
    order_ids: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON array of order IDs

    # This is what its advertiser kept of that order. It is in order_ids too: its commission is paid
    kept_order_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("orders.id"), nullable=True)
    # And this is what they paid back of it before the order ended. Null: it is of none, as the gold that pays a debt
    paid_back_order_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("orders.id"), nullable=True)

    # Relationships
    advertiser: Mapped["User"] = relationship("User", foreign_keys=[advertiser_id], backref="received_ad_payments")
    admin: Mapped["User"] = relationship("User", foreign_keys=[admin_id], backref="initiated_ad_payments")

    def __init__(self, **kwargs):
        if 'payment_code' not in kwargs:
            kwargs['payment_code'] = generate_payment_code()
        if 'expires_at' not in kwargs:
            kwargs['expires_at'] = _utc_now_naive() + timedelta(hours=24)
        super().__init__(**kwargs)

    @property
    def of_order_id(self) -> uuid.UUID | None:
        """The order whose commission this is, if they kept it or paid it back."""
        return self.kept_order_id or self.paid_back_order_id

    @property
    def kind(self) -> str:
        return "kept" if self.kept_order_id else "paid_back" if self.amount < 0 else "payout"

    @property
    def is_expired(self) -> bool:
        """Check if the payment code has expired."""
        return _utc_now_naive() > self.expires_at and self.status not in [AdvertiserPaymentStatus.CONFIRMED.value, AdvertiserPaymentStatus.CANCELLED.value]

    def mark_as_sent(self):
        """Mark payment as sent by admin."""
        self.status = AdvertiserPaymentStatus.AWAITING_CONFIRMATION.value
        self.sent_at = _utc_now_naive()

    def confirm(self):
        """Confirm payment received by advertiser."""
        self.status = AdvertiserPaymentStatus.CONFIRMED.value
        self.confirmed_at = _utc_now_naive()

    def cancel(self):
        """Cancel the payment."""
        self.status = AdvertiserPaymentStatus.CANCELLED.value

    def expire(self):
        """Mark payment as expired."""
        self.status = AdvertiserPaymentStatus.EXPIRED.value


# Import at bottom to avoid circular imports
from app.models.user import User
