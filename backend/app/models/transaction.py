import uuid
import enum
from datetime import datetime, timezone
from sqlalchemy import String, Text, Enum, DateTime, BigInteger, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID
from app.database import Base


class TransactionType(str, enum.Enum):
    PAYMENT = "payment"
    REFUND = "refund"
    PAYOUT = "payout"  # Payment to booster


class PaymentMethod(str, enum.Enum):
    TRADE = "trade"
    MAIL = "mail"
    AUCTION = "auction"
    OTHER = "other"


class Transaction(Base):
    __tablename__ = "transactions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), index=True
    )

    type: Mapped[TransactionType] = mapped_column(Enum(TransactionType))
    gold_amount: Mapped[int] = mapped_column(BigInteger)

    # Who paid (customer info)
    paid_by_discord_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    paid_by_character: Mapped[str | None] = mapped_column(String(100), nullable=True)
    paid_by_realm: Mapped[str | None] = mapped_column(String(100), nullable=True)

    # Which character received the gold
    character_received: Mapped[str] = mapped_column(String(100))
    realm_received: Mapped[str] = mapped_column(String(100))

    # Payment details
    payment_method: Mapped[PaymentMethod | None] = mapped_column(
        Enum(PaymentMethod), nullable=True, default=PaymentMethod.TRADE
    )
    screenshot_url: Mapped[str | None] = mapped_column(String(500), nullable=True)

    # Whom a payout pays. None: one by hand of an order that names its booster (services/booster_payouts.py)
    booster_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)

    # Admin who confirmed the payment
    confirmed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    confirmed_by_discord_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Of what the addon of an admin saw in their mailbox: the same mail is not written down twice (services/arrived_mail.py)
    mail_sender: Mapped[str | None] = mapped_column(String(100), nullable=True)
    mail_arrived_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )

    # Relationships
    order: Mapped["Order"] = relationship("Order", back_populates="transactions")
    confirmed_by_user: Mapped["User | None"] = relationship(
        "User", back_populates="confirmed_transactions", foreign_keys=[confirmed_by]
    )
    booster: Mapped["User | None"] = relationship("User", foreign_keys=[booster_id])

    def __repr__(self):
        return f"<Transaction {self.type.value} {self.gold_amount}g for order {self.order_id}>"


from app.models.order import Order
from app.models.user import User
