"""Customer-related models: Reviews, Referrals, Saved Characters."""
import uuid
import secrets
from datetime import datetime, timezone
from sqlalchemy import String, Integer, DateTime, ForeignKey, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID
from app.database import Base
from app.models.written import WrittenText


class Review(Base):
    """Customer reviews for completed orders."""
    __tablename__ = "reviews"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id"), unique=True
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id")
    )
    booster_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    rating: Mapped[int] = mapped_column(Integer)  # 1-5 stars (overall)

    # Detailed feedback ratings (1-5 each, nullable for backwards compatibility)
    communication_rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    speed_rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    skill_rating: Mapped[int | None] = mapped_column(Integer, nullable=True)

    comment: Mapped[str | None] = mapped_column(WrittenText, nullable=True)
    is_public: Mapped[bool] = mapped_column(Boolean, default=True)

    # Would recommend booster?
    would_recommend: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Since when an admin keeps it out of the website, and which one. Who wrote it reads it as before
    hidden_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    hidden_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )

    # Relationships
    order: Mapped["Order"] = relationship("Order", back_populates="review")
    customer: Mapped["User"] = relationship("User", foreign_keys=[customer_id])
    booster: Mapped["User"] = relationship("User", foreign_keys=[booster_id])
    hidden_by: Mapped["User | None"] = relationship("User", foreign_keys=[hidden_by_id])


class Referral(Base):
    """Somebody who used the code of a friend, and what the two were promised that day (referral_service.py)."""
    __tablename__ = "referrals"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    referrer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id")
    )
    referred_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), unique=True
    )
    referral_code: Mapped[str] = mapped_column(String(20), index=True)
    # A part of what the friend pays for the first completed order that they make themselves, in basis points, and the most
    # gold it can be. The settings can change later: this is what they were told.
    reward_rate_bp: Mapped[int] = mapped_column(Integer)
    reward_limit: Mapped[int] = mapped_column(Integer)
    # A code that was used before migration 064 said the first completed order: one that an advertiser books counts too.
    any_order: Mapped[bool] = mapped_column(Boolean, default=False)
    reward_claimed: Mapped[bool] = mapped_column(Boolean, default=False)  # that order was completed
    reward_amount: Mapped[int] = mapped_column(Integer, default=0)  # what each of the two got for it
    # The part of it that was of an account that had been deleted, so nobody got it
    reward_not_given: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    reward_order_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("orders.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )

    # Relationships
    referrer: Mapped["User"] = relationship("User", foreign_keys=[referrer_id])
    referred: Mapped["User"] = relationship("User", foreign_keys=[referred_id])


class ReferralRewardConfig(Base):
    """What each of the two gets for the next code that somebody uses. One row: the owner changes it in Rates & Rewards."""
    __tablename__ = "referral_reward_config"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    rate_bp: Mapped[int] = mapped_column(Integer)
    max_gold: Mapped[int] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)  # off: no code of a friend can be used
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
    )


class SavedCharacter(Base):
    """Saved characters for quick ordering."""
    __tablename__ = "saved_characters"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id")
    )
    name: Mapped[str] = mapped_column(String(50))
    realm: Mapped[str] = mapped_column(String(50))
    region: Mapped[str] = mapped_column(String(5))  # EU, US, KR, TW
    faction: Mapped[str] = mapped_column(String(10))  # alliance, horde
    character_class: Mapped[str | None] = mapped_column(String(30), nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )

    # Relationships
    user: Mapped["User"] = relationship("User", backref="saved_characters")


class OrderProgress(Base):
    """Order progress updates from boosters."""
    __tablename__ = "order_progress"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id"), index=True
    )
    booster_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id")
    )
    message: Mapped[str] = mapped_column(String(500))
    progress_percent: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 0-100
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )

    # Relationships
    order: Mapped["Order"] = relationship("Order", back_populates="progress_updates")
    booster: Mapped["User"] = relationship("User")


def generate_referral_code() -> str:
    """Generate a unique referral code."""
    return secrets.token_urlsafe(6).upper()[:8]
