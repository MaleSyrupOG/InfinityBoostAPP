"""Business & Marketing models for bundles, flash sales, affiliates, gift cards, and seasonal events."""
import uuid
import enum
import secrets
from datetime import datetime
from sqlalchemy import String, Enum, DateTime, Text, Integer, Float, ForeignKey, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID, JSONB, ARRAY
from app.database import Base


# ==================== BUNDLE DEALS ====================

class Bundle(Base):
    """Service bundles with discounted pricing."""
    __tablename__ = "bundles"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(Text)
    image_url: Mapped[str | None] = mapped_column(String(500), nullable=True)

    # Discount configuration
    discount_type: Mapped[str] = mapped_column(String(20))  # "percentage" or "flat"
    discount_value: Mapped[int] = mapped_column(Integer)  # percentage (1-100) or gold amount

    # Prices per region (already discounted)
    price_eu: Mapped[int] = mapped_column(Integer, default=0)
    price_us: Mapped[int] = mapped_column(Integer, default=0)
    price_kr: Mapped[int] = mapped_column(Integer, default=0)
    price_tw: Mapped[int] = mapped_column(Integer, default=0)

    # Validity
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Limits
    max_purchases: Mapped[int | None] = mapped_column(Integer, nullable=True)  # None = unlimited
    times_purchased: Mapped[int] = mapped_column(Integer, default=0)

    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # Relationships
    items: Mapped[list["BundleItem"]] = relationship(
        "BundleItem", back_populates="bundle", cascade="all, delete-orphan"
    )

    def get_price(self, region: str) -> int:
        prices = {"eu": self.price_eu, "us": self.price_us, "kr": self.price_kr, "tw": self.price_tw}
        return prices.get(region.lower(), self.price_eu)

    def is_available(self) -> bool:
        now = datetime.utcnow()
        if not self.is_active:
            return False
        if self.starts_at and now < self.starts_at:
            return False
        if self.ends_at and now > self.ends_at:
            return False
        if self.max_purchases and self.times_purchased >= self.max_purchases:
            return False
        return True


class BundleItem(Base):
    """Services included in a bundle."""
    __tablename__ = "bundle_items"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    bundle_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bundles.id", ondelete="CASCADE"), index=True
    )
    service_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("services.id", ondelete="CASCADE"), index=True
    )

    # Quantity of this service in the bundle
    quantity: Mapped[int] = mapped_column(Integer, default=1)

    # Optional: pre-configured options for this service in the bundle
    preset_options: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    bundle: Mapped["Bundle"] = relationship("Bundle", back_populates="items")
    service: Mapped["Service"] = relationship("Service")


# ==================== FLASH SALES ====================

class FlashSale(Base):
    """Time-limited flash sales with countdown."""
    __tablename__ = "flash_sales"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    banner_image_url: Mapped[str | None] = mapped_column(String(500), nullable=True)

    # Discount configuration
    discount_type: Mapped[str] = mapped_column(String(20))  # "percentage" or "flat"
    discount_value: Mapped[int] = mapped_column(Integer)  # percentage (1-100) or gold amount

    # What this sale applies to
    applies_to: Mapped[str] = mapped_column(String(20))  # "all", "category", "services"
    category: Mapped[str | None] = mapped_column(String(50), nullable=True)  # if applies_to="category"
    service_ids: Mapped[list | None] = mapped_column(JSONB, nullable=True)  # if applies_to="services"

    # Timing
    starts_at: Mapped[datetime] = mapped_column(DateTime)
    ends_at: Mapped[datetime] = mapped_column(DateTime)

    # Status and limits
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    max_uses: Mapped[int | None] = mapped_column(Integer, nullable=True)  # None = unlimited
    times_used: Mapped[int] = mapped_column(Integer, default=0)

    # Display on homepage
    show_on_homepage: Mapped[bool] = mapped_column(Boolean, default=True)
    homepage_priority: Mapped[int] = mapped_column(Integer, default=0)  # Higher = shown first

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )

    def is_available(self) -> bool:
        now = datetime.utcnow()
        if not self.is_active:
            return False
        if now < self.starts_at or now > self.ends_at:
            return False
        if self.max_uses and self.times_used >= self.max_uses:
            return False
        return True

    def time_remaining_seconds(self) -> int:
        now = datetime.utcnow()
        if now >= self.ends_at:
            return 0
        return int((self.ends_at - now).total_seconds())


# ==================== AFFILIATE PROGRAM ====================

class AffiliateTier(str, enum.Enum):
    """Affiliate commission tiers."""
    BRONZE = "bronze"
    SILVER = "silver"
    GOLD = "gold"
    PLATINUM = "platinum"
    DIAMOND = "diamond"


# Tier definitions with requirements and commissions
AFFILIATE_TIERS = {
    AffiliateTier.BRONZE: {
        "name": "Bronze",
        "min_referrals": 0,
        "min_total_gold": 0,
        "commission_rate": 5,  # 5%
        "color": "#CD7F32",
        "perks": ["Basic tracking dashboard", "Monthly payouts"],
    },
    AffiliateTier.SILVER: {
        "name": "Silver",
        "min_referrals": 10,
        "min_total_gold": 500000,
        "commission_rate": 7,  # 7%
        "color": "#C0C0C0",
        "perks": ["Priority support", "Weekly payouts", "Custom referral code"],
    },
    AffiliateTier.GOLD: {
        "name": "Gold",
        "min_referrals": 25,
        "min_total_gold": 2000000,
        "commission_rate": 10,  # 10%
        "color": "#FFD700",
        "perks": ["Dedicated account manager", "Custom landing page", "Bonus promotions"],
    },
    AffiliateTier.PLATINUM: {
        "name": "Platinum",
        "min_referrals": 50,
        "min_total_gold": 5000000,
        "commission_rate": 12,  # 12%
        "color": "#E5E4E2",
        "perks": ["Featured affiliate", "Early access to sales", "Exclusive discounts for referrals"],
    },
    AffiliateTier.DIAMOND: {
        "name": "Diamond",
        "min_referrals": 100,
        "min_total_gold": 15000000,
        "commission_rate": 15,  # 15%
        "color": "#B9F2FF",
        "perks": ["VIP status", "Revenue share bonuses", "Direct partnership opportunities"],
    },
}


class Affiliate(Base):
    """Affiliate program members."""
    __tablename__ = "affiliates"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), unique=True, index=True
    )

    # Referral code
    referral_code: Mapped[str] = mapped_column(
        String(20), unique=True, index=True, default=lambda: secrets.token_urlsafe(8)[:10].upper()
    )
    custom_code: Mapped[str | None] = mapped_column(String(20), unique=True, nullable=True)  # Custom vanity code

    # Current tier and stats
    tier: Mapped[AffiliateTier] = mapped_column(Enum(AffiliateTier), default=AffiliateTier.BRONZE)

    # Lifetime stats
    total_referrals: Mapped[int] = mapped_column(Integer, default=0)
    successful_referrals: Mapped[int] = mapped_column(Integer, default=0)  # Referrals that made a purchase
    total_gold_generated: Mapped[int] = mapped_column(Integer, default=0)
    total_earnings: Mapped[int] = mapped_column(Integer, default=0)  # Commission earned

    # Current balance
    available_balance: Mapped[int] = mapped_column(Integer, default=0)  # Pending payout
    lifetime_payouts: Mapped[int] = mapped_column(Integer, default=0)

    # Additional info
    website_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    social_media: Mapped[dict | None] = mapped_column(JSONB, nullable=True)  # {platform: url}

    # Status
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    tier_updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    user: Mapped["User"] = relationship("User", backref="affiliate_profile")
    referrals: Mapped[list["AffiliateReferral"]] = relationship(
        "AffiliateReferral", back_populates="affiliate", cascade="all, delete-orphan"
    )
    earnings: Mapped[list["AffiliateEarning"]] = relationship(
        "AffiliateEarning", back_populates="affiliate", cascade="all, delete-orphan"
    )

    def get_active_code(self) -> str:
        return self.custom_code or self.referral_code

    def get_commission_rate(self) -> int:
        return AFFILIATE_TIERS[self.tier]["commission_rate"]


class AffiliateReferral(Base):
    """Tracks users referred by affiliates."""
    __tablename__ = "affiliate_referrals"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    affiliate_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("affiliates.id", ondelete="CASCADE"), index=True
    )
    referred_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), unique=True, index=True
    )

    # Tracking
    referral_code_used: Mapped[str] = mapped_column(String(20))
    referral_source: Mapped[str | None] = mapped_column(String(100), nullable=True)  # URL, campaign, etc.

    # Status
    has_purchased: Mapped[bool] = mapped_column(Boolean, default=False)
    first_purchase_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    total_purchases: Mapped[int] = mapped_column(Integer, default=0)
    total_gold_spent: Mapped[int] = mapped_column(Integer, default=0)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    affiliate: Mapped["Affiliate"] = relationship("Affiliate", back_populates="referrals")
    referred_user: Mapped["User"] = relationship("User", backref="referral_info")


class AffiliateEarning(Base):
    """Commission earnings for affiliates."""
    __tablename__ = "affiliate_earnings"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    affiliate_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("affiliates.id", ondelete="CASCADE"), index=True
    )
    referral_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("affiliate_referrals.id"), index=True
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id"), index=True
    )

    # Earning details
    order_gold: Mapped[int] = mapped_column(Integer)  # Order value
    commission_rate: Mapped[int] = mapped_column(Integer)  # Rate at time of purchase
    commission_gold: Mapped[int] = mapped_column(Integer)  # Actual commission earned

    # Status
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending, approved, paid, cancelled

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    affiliate: Mapped["Affiliate"] = relationship("Affiliate", back_populates="earnings")


class AffiliatePayout(Base):
    """Payout records for affiliates."""
    __tablename__ = "affiliate_payouts"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    affiliate_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("affiliates.id", ondelete="CASCADE"), index=True
    )

    # Payout details
    amount: Mapped[int] = mapped_column(Integer)
    payout_method: Mapped[str] = mapped_column(String(50))  # "gold", "paypal", "bank", etc.
    payout_details: Mapped[dict | None] = mapped_column(JSONB, nullable=True)  # Method-specific details

    # Status
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending, processing, completed, failed

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


# ==================== GIFT CARDS / STORE CREDIT ====================

class GiftCard(Base):
    """Gift cards that can be purchased and redeemed."""
    __tablename__ = "gift_cards"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )

    # Card details
    code: Mapped[str] = mapped_column(
        String(20), unique=True, index=True, default=lambda: f"GIFT-{secrets.token_urlsafe(8)[:12].upper()}"
    )
    initial_value: Mapped[int] = mapped_column(Integer)  # Gold value
    current_balance: Mapped[int] = mapped_column(Integer)  # Remaining balance

    # Purchase info
    purchased_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True
    )
    purchase_price: Mapped[int | None] = mapped_column(Integer, nullable=True)  # If purchased with gold

    # Link to order (for gift cards purchased via order system)
    order_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id"), nullable=True, unique=True, index=True
    )

    # Recipient info (for gifting)
    recipient_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    recipient_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    gift_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Redemption
    redeemed_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True
    )
    redeemed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Admin creation fields (for promotions/giveaways)
    admin_created: Mapped[bool] = mapped_column(Boolean, default=False)
    admin_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    admin_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Status
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    purchased_by: Mapped["User"] = relationship("User", foreign_keys=[purchased_by_id], backref="purchased_gift_cards")
    redeemed_by: Mapped["User"] = relationship("User", foreign_keys=[redeemed_by_id], backref="redeemed_gift_cards")
    admin: Mapped["User"] = relationship("User", foreign_keys=[admin_id])
    transactions: Mapped[list["GiftCardTransaction"]] = relationship(
        "GiftCardTransaction", back_populates="gift_card", cascade="all, delete-orphan"
    )


class GiftCardTransaction(Base):
    """Transaction history for gift cards."""
    __tablename__ = "gift_card_transactions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    gift_card_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gift_cards.id", ondelete="CASCADE"), index=True
    )

    # Transaction details
    transaction_type: Mapped[str] = mapped_column(String(20))  # "redeem", "use", "refund"
    amount: Mapped[int] = mapped_column(Integer)  # Positive for additions, negative for uses
    balance_after: Mapped[int] = mapped_column(Integer)

    # References
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    order_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id"), nullable=True
    )

    description: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    gift_card: Mapped["GiftCard"] = relationship("GiftCard", back_populates="transactions")


# Gift card denominations available for purchase
GIFT_CARD_DENOMINATIONS = [
    {"value": 10000, "label": "10,000 Gold", "bonus": 0},
    {"value": 25000, "label": "25,000 Gold", "bonus": 1000},  # +1k bonus
    {"value": 50000, "label": "50,000 Gold", "bonus": 3000},  # +3k bonus
    {"value": 100000, "label": "100,000 Gold", "bonus": 8000},  # +8k bonus
    {"value": 250000, "label": "250,000 Gold", "bonus": 25000},  # +25k bonus
    {"value": 500000, "label": "500,000 Gold", "bonus": 60000},  # +60k bonus
]


# ==================== SEASONAL EVENTS ====================

class SeasonalEvent(Base):
    """Seasonal promotional events."""
    __tablename__ = "seasonal_events"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )

    # Event details
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(Text)
    theme: Mapped[str] = mapped_column(String(50))  # "winter", "halloween", "anniversary", "patch", etc.

    # Visual customization
    banner_image_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    theme_colors: Mapped[dict | None] = mapped_column(JSONB, nullable=True)  # {primary, secondary, accent}

    # Timing
    starts_at: Mapped[datetime] = mapped_column(DateTime)
    ends_at: Mapped[datetime] = mapped_column(DateTime)

    # Global discount during event
    global_discount_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    global_discount_value: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Status
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )

    # Relationships
    special_services: Mapped[list["EventSpecialService"]] = relationship(
        "EventSpecialService", back_populates="event", cascade="all, delete-orphan"
    )
    rewards: Mapped[list["EventReward"]] = relationship(
        "EventReward", back_populates="event", cascade="all, delete-orphan"
    )

    def is_running(self) -> bool:
        now = datetime.utcnow()
        return self.is_active and self.starts_at <= now <= self.ends_at

    def time_remaining_seconds(self) -> int:
        now = datetime.utcnow()
        if now >= self.ends_at:
            return 0
        return int((self.ends_at - now).total_seconds())


class EventSpecialService(Base):
    """Special services only available during an event."""
    __tablename__ = "event_special_services"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    event_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("seasonal_events.id", ondelete="CASCADE"), index=True
    )
    service_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("services.id", ondelete="CASCADE"), index=True
    )

    # Special pricing for this event
    special_discount: Mapped[int | None] = mapped_column(Integer, nullable=True)  # Additional discount %

    # Display order
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    event: Mapped["SeasonalEvent"] = relationship("SeasonalEvent", back_populates="special_services")
    service: Mapped["Service"] = relationship("Service")


class EventReward(Base):
    """Special rewards during seasonal events."""
    __tablename__ = "event_rewards"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    event_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("seasonal_events.id", ondelete="CASCADE"), index=True
    )

    # Reward details
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(Text)
    icon: Mapped[str | None] = mapped_column(String(10), nullable=True)  # Emoji

    # Trigger condition
    trigger_type: Mapped[str] = mapped_column(String(50))  # "order_complete", "spend_threshold", "login", etc.
    trigger_value: Mapped[int | None] = mapped_column(Integer, nullable=True)  # e.g., spend X gold

    # Reward type
    reward_type: Mapped[str] = mapped_column(String(50))  # "discount", "gold_credit", "badge", "spin_token"
    reward_value: Mapped[int] = mapped_column(Integer)  # Amount or percentage

    # Limits
    max_claims: Mapped[int | None] = mapped_column(Integer, nullable=True)  # Per user
    total_max_claims: Mapped[int | None] = mapped_column(Integer, nullable=True)  # Global
    times_claimed: Mapped[int] = mapped_column(Integer, default=0)

    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    event: Mapped["SeasonalEvent"] = relationship("SeasonalEvent", back_populates="rewards")


class EventRewardClaim(Base):
    """Tracks claimed event rewards."""
    __tablename__ = "event_reward_claims"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    event_reward_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("event_rewards.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), index=True
    )

    # Related order if applicable
    order_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id"), nullable=True
    )

    claimed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
