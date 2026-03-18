"""Business & Marketing models for bundles, flash sales, affiliates, and seasonal events."""
import uuid
import enum
import secrets
from datetime import datetime, timezone
import sqlalchemy as sa
from sqlalchemy import String, Enum, DateTime, Text, Integer, BigInteger, Float, ForeignKey, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID, JSONB, ARRAY
from app.database import Base
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.models.game import Game


def _utc_now_naive() -> datetime:
    """Return current UTC time as a naive datetime for TIMESTAMP WITHOUT TIME ZONE columns."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ==================== ADVERTISER TIERS ====================

class AdvertiserTier(str, enum.Enum):
    """Advertiser commission tiers based on total gold generated."""
    BRONZE = "bronze"
    SILVER = "silver"
    GOLD = "gold"
    PLATINUM = "platinum"
    DIAMOND = "diamond"


class TierChangeTrigger(str, enum.Enum):
    """What triggered a tier change."""
    ORDER_COMPLETION = "order_completion"
    SCHEDULED_EVALUATION = "scheduled_evaluation"
    ADMIN_OVERRIDE = "admin_override"
    SYSTEM_MIGRATION = "system_migration"


ADVERTISER_TIERS = {
    AdvertiserTier.BRONZE: {
        "rate": 0.25,
        "threshold": 0,
        "label": "Bronze",
        "color": "#CD7F32",
    },
    AdvertiserTier.SILVER: {
        "rate": 0.30,
        "threshold": 500_000,
        "label": "Silver",
        "color": "#C0C0C0",
    },
    AdvertiserTier.GOLD: {
        "rate": 0.35,
        "threshold": 2_000_000,
        "label": "Gold",
        "color": "#FFD700",
    },
    AdvertiserTier.PLATINUM: {
        "rate": 0.38,
        "threshold": 5_000_000,
        "label": "Platinum",
        "color": "#E5E4E2",
    },
    AdvertiserTier.DIAMOND: {
        "rate": 0.40,
        "threshold": 15_000_000,
        "label": "Diamond",
        "color": "#B9F2FF",
    },
}

# Canonical tier ordering (lowest to highest) — use this instead of inline lists
TIER_ORDER = [
    AdvertiserTier.BRONZE,
    AdvertiserTier.SILVER,
    AdvertiserTier.GOLD,
    AdvertiserTier.PLATINUM,
    AdvertiserTier.DIAMOND,
]

# Ordered list for threshold lookups (highest first)
_TIER_ORDER_DESC = list(reversed(TIER_ORDER))


def get_tier_for_gold(total_gold: int) -> AdvertiserTier:
    """Return the appropriate tier for the given total advertised gold."""
    for tier in _TIER_ORDER_DESC:
        if total_gold >= ADVERTISER_TIERS[tier]["threshold"]:
            return tier
    return AdvertiserTier.BRONZE


def get_advertiser_rate(tier: AdvertiserTier) -> float:
    """Return the commission rate for a given tier."""
    return ADVERTISER_TIERS[tier]["rate"]


def get_next_tier(current_tier: AdvertiserTier) -> AdvertiserTier | None:
    """Return the next tier above the current one, or None if at max."""
    order = list(reversed(_TIER_ORDER_DESC))  # BRONZE -> DIAMOND
    idx = order.index(current_tier)
    if idx + 1 < len(order):
        return order[idx + 1]
    return None


# ==================== CUSTOMER LOYALTY TIERS ====================

class CustomerLoyaltyTier(str, enum.Enum):
    """Customer loyalty tiers based on lifetime completed order count."""
    BRONZE = "bronze"
    SILVER = "silver"
    GOLD = "gold"
    PLATINUM = "platinum"
    DIAMOND = "diamond"


CUSTOMER_LOYALTY_TIERS = {
    CustomerLoyaltyTier.BRONZE: {
        "label": "Bronze",
        "min_completed_orders": 0,
        "discount_percentage": 0,
        "color": "#CD7F32",
    },
    CustomerLoyaltyTier.SILVER: {
        "label": "Silver",
        "min_completed_orders": 5,
        "discount_percentage": 3,
        "color": "#C0C0C0",
    },
    CustomerLoyaltyTier.GOLD: {
        "label": "Gold",
        "min_completed_orders": 15,
        "discount_percentage": 5,
        "color": "#FFD700",
    },
    CustomerLoyaltyTier.PLATINUM: {
        "label": "Platinum",
        "min_completed_orders": 30,
        "discount_percentage": 8,
        "color": "#E5E4E2",
    },
    CustomerLoyaltyTier.DIAMOND: {
        "label": "Diamond",
        "min_completed_orders": 50,
        "discount_percentage": 12,
        "color": "#B9F2FF",
    },
}

CUSTOMER_TIER_ORDER = [
    CustomerLoyaltyTier.BRONZE,
    CustomerLoyaltyTier.SILVER,
    CustomerLoyaltyTier.GOLD,
    CustomerLoyaltyTier.PLATINUM,
    CustomerLoyaltyTier.DIAMOND,
]


def normalize_customer_tier(raw: object) -> CustomerLoyaltyTier:
    """Normalize a raw customer tier value to the CustomerLoyaltyTier enum.

    Handles both string values from PostgreSQL and enum instances from SQLAlchemy.
    """
    return CustomerLoyaltyTier(raw) if isinstance(raw, str) else raw  # type: ignore[return-value]


# ==================== TIER CONFIGURATION (ADVERTISER) ====================

class TierConfig(Base):
    """Dynamic tier configuration stored in database."""
    __tablename__ = "tier_configs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tier_level: Mapped[AdvertiserTier] = mapped_column(
        Enum(
            AdvertiserTier,
            values_callable=lambda x: [e.value for e in x],
            name="advertisertier",
            create_type=False,
        ),
        unique=True,
        nullable=False,
    )
    display_name: Mapped[str] = mapped_column(String(50), nullable=False)
    min_orders_30d: Mapped[int] = mapped_column(Integer, nullable=False)
    min_completion_rate: Mapped[float] = mapped_column(Float, nullable=False)
    commission_rate_bp: Mapped[int] = mapped_column(Integer, nullable=False)
    color: Mapped[str] = mapped_column(String(10), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utc_now_naive)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utc_now_naive, onupdate=_utc_now_naive)

    @property
    def commission_rate_display(self) -> str:
        """Format basis points as percentage string."""
        return f"{self.commission_rate_bp / 100:.2f}%"


class TierHistory(Base):
    """Records tier changes for advertisers."""
    __tablename__ = "tier_histories"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )
    old_tier: Mapped[AdvertiserTier] = mapped_column(
        Enum(
            AdvertiserTier,
            values_callable=lambda x: [e.value for e in x],
            name="advertisertier",
            create_type=False,
        ),
        nullable=False,
    )
    new_tier: Mapped[AdvertiserTier] = mapped_column(
        Enum(
            AdvertiserTier,
            values_callable=lambda x: [e.value for e in x],
            name="advertisertier",
            create_type=False,
        ),
        nullable=False,
    )
    trigger: Mapped[TierChangeTrigger] = mapped_column(
        Enum(
            TierChangeTrigger,
            values_callable=lambda x: [e.value for e in x],
            name="tierchangetrigger",
            create_type=False,
        ),
        nullable=False,
    )
    triggered_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utc_now_naive)

    user: Mapped["User"] = relationship("User", foreign_keys=[user_id])
    triggered_by: Mapped["User | None"] = relationship("User", foreign_keys=[triggered_by_id])


# ==================== CUSTOMER LOYALTY TIER CONFIGURATION ====================

class CustomerLoyaltyTierConfig(Base):
    """Dynamic customer loyalty tier configuration stored in database."""
    __tablename__ = "customer_loyalty_tier_configs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tier_level: Mapped[CustomerLoyaltyTier] = mapped_column(
        Enum(
            CustomerLoyaltyTier,
            values_callable=lambda x: [e.value for e in x],
            name="customerloyaltytier",
            create_type=False,
        ),
        unique=True,
        nullable=False,
    )
    display_name: Mapped[str] = mapped_column(String(50), nullable=False)
    min_completed_orders: Mapped[int] = mapped_column(Integer, nullable=False)
    discount_percentage: Mapped[int] = mapped_column(Integer, nullable=False)
    color: Mapped[str] = mapped_column(String(10), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utc_now_naive)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utc_now_naive, onupdate=_utc_now_naive)


class CustomerTierHistory(Base):
    """Records tier changes for customers."""
    __tablename__ = "customer_tier_histories"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )
    old_tier: Mapped[CustomerLoyaltyTier] = mapped_column(
        Enum(
            CustomerLoyaltyTier,
            values_callable=lambda x: [e.value for e in x],
            name="customerloyaltytier",
            create_type=False,
        ),
        nullable=False,
    )
    new_tier: Mapped[CustomerLoyaltyTier] = mapped_column(
        Enum(
            CustomerLoyaltyTier,
            values_callable=lambda x: [e.value for e in x],
            name="customerloyaltytier",
            create_type=False,
        ),
        nullable=False,
    )
    trigger: Mapped[TierChangeTrigger] = mapped_column(
        Enum(
            TierChangeTrigger,
            values_callable=lambda x: [e.value for e in x],
            name="tierchangetrigger",
            create_type=False,
        ),
        nullable=False,
    )
    triggered_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utc_now_naive)

    user: Mapped["User"] = relationship("User", foreign_keys=[user_id])
    triggered_by: Mapped["User | None"] = relationship("User", foreign_keys=[triggered_by_id])


# ==================== CUSTOMER MILESTONES ====================

class CustomerMilestone(str, enum.Enum):
    """Customer milestone thresholds based on completed order count."""
    FIRST_ORDER = "first_order"
    FIFTH_ORDER = "fifth_order"
    TENTH_ORDER = "tenth_order"
    TWENTY_FIFTH_ORDER = "twenty_fifth_order"
    FIFTIETH_ORDER = "fiftieth_order"
    HUNDREDTH_ORDER = "hundredth_order"


CUSTOMER_MILESTONES = {
    CustomerMilestone.FIRST_ORDER: {
        "label": "First Order!",
        "order_threshold": 1,
        "reward_type": "recognition",
        "reward_value": 0,
        "description": "Welcome to Infinity Boost!",
        "icon": "\U0001f389",
    },
    CustomerMilestone.FIFTH_ORDER: {
        "label": "Regular!",
        "order_threshold": 5,
        "reward_type": "bonus_gold",
        "reward_value": 25000,
        "description": "You've completed 5 orders! 25,000 gold bonus credited to your account.",
        "icon": "\u2b50",
    },
    CustomerMilestone.TENTH_ORDER: {
        "label": "Dedicated!",
        "order_threshold": 10,
        "reward_type": "bonus_gold",
        "reward_value": 75000,
        "description": "You've completed 10 orders! 75,000 gold bonus credited to your account.",
        "icon": "\U0001f31f",
    },
    CustomerMilestone.TWENTY_FIFTH_ORDER: {
        "label": "Loyal!",
        "order_threshold": 25,
        "reward_type": "bonus_gold",
        "reward_value": 200000,
        "description": "You've completed 25 orders! 200,000 gold bonus credited to your account.",
        "icon": "\U0001f48e",
    },
    CustomerMilestone.FIFTIETH_ORDER: {
        "label": "Champion!",
        "order_threshold": 50,
        "reward_type": "bonus_gold",
        "reward_value": 500000,
        "description": "You've completed 50 orders! 500,000 gold bonus credited to your account.",
        "icon": "\U0001f3c6",
    },
    CustomerMilestone.HUNDREDTH_ORDER: {
        "label": "Legend!",
        "order_threshold": 100,
        "reward_type": "bonus_gold",
        "reward_value": 1500000,
        "description": "You've completed 100 orders! 1,500,000 gold bonus credited to your account.",
        "icon": "\U0001f451",
    },
}


def normalize_milestone(raw: object) -> str:
    """Normalize a milestone enum or string value to its string representation."""
    if isinstance(raw, CustomerMilestone):
        return raw.value
    return str(raw)


class CustomerMilestoneConfig(Base):
    """Dynamic customer milestone configuration stored in database."""
    __tablename__ = "customer_milestone_configs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    milestone: Mapped[CustomerMilestone] = mapped_column(
        Enum(
            CustomerMilestone,
            values_callable=lambda x: [e.value for e in x],
            name="customermilestone",
            create_type=False,
        ),
        unique=True,
        nullable=False,
    )
    label: Mapped[str] = mapped_column(String(50), nullable=False)
    order_threshold: Mapped[int] = mapped_column(Integer, nullable=False)
    reward_type: Mapped[str] = mapped_column(String(20), nullable=False)
    reward_value: Mapped[int] = mapped_column(Integer, default=0)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    icon: Mapped[str | None] = mapped_column(String(10), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    retroactive: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utc_now_naive)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utc_now_naive, onupdate=_utc_now_naive)

    __table_args__ = (
        sa.Index("ix_milestone_config_active", "milestone", "is_active"),
    )


class CustomerMilestoneAchievement(Base):
    """Records customer milestone achievements."""
    __tablename__ = "customer_milestone_achievements"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )
    milestone: Mapped[CustomerMilestone] = mapped_column(
        Enum(
            CustomerMilestone,
            values_callable=lambda x: [e.value for e in x],
            name="customermilestone",
            create_type=False,
        ),
        nullable=False,
    )
    order_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id"), nullable=True
    )
    reward_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    reward_value: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reward_applied: Mapped[bool] = mapped_column(Boolean, default=False)
    achieved_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utc_now_naive)

    __table_args__ = (
        sa.UniqueConstraint("user_id", "milestone", name="uq_user_milestone"),
    )

    user: Mapped["User"] = relationship("User", foreign_keys=[user_id])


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

    # Game association
    game_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("games.id", ondelete="SET NULL"), nullable=True
    )

    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    # Relationships
    items: Mapped[list["BundleItem"]] = relationship(
        "BundleItem", back_populates="bundle", cascade="all, delete-orphan"
    )
    game: Mapped["Game | None"] = relationship("Game")

    def get_price(self, region: str) -> int:
        prices = {"eu": self.price_eu, "us": self.price_us, "kr": self.price_kr, "tw": self.price_tw}
        return prices.get(region.lower(), self.price_eu)

    def is_available(self) -> bool:
        now = datetime.now(timezone.utc)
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

    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )

    def is_available(self) -> bool:
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        if not self.is_active:
            return False
        if now < self.starts_at or now > self.ends_at:
            return False
        if self.max_uses and self.times_used >= self.max_uses:
            return False
        return True

    def time_remaining_seconds(self) -> int:
        now = datetime.now(timezone.utc).replace(tzinfo=None)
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

    # Lifetime stats (BigInteger to prevent overflow at ~2.1B)
    total_referrals: Mapped[int] = mapped_column(BigInteger, default=0)
    successful_referrals: Mapped[int] = mapped_column(BigInteger, default=0)  # Referrals that made a purchase
    total_gold_generated: Mapped[int] = mapped_column(BigInteger, default=0)
    total_earnings: Mapped[int] = mapped_column(BigInteger, default=0)  # Commission earned

    # Current balance (BigInteger to prevent overflow at ~2.1B)
    available_balance: Mapped[int] = mapped_column(BigInteger, default=0)  # Pending payout
    lifetime_payouts: Mapped[int] = mapped_column(BigInteger, default=0)

    # Additional info
    website_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    social_media: Mapped[dict | None] = mapped_column(JSONB, nullable=True)  # {platform: url}

    # Status
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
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
    total_purchases: Mapped[int] = mapped_column(BigInteger, default=0)
    total_gold_spent: Mapped[int] = mapped_column(BigInteger, default=0)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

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

    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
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

    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    processed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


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

    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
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
        now = datetime.now(timezone.utc)
        return self.is_active and self.starts_at <= now <= self.ends_at

    def time_remaining_seconds(self) -> int:
        now = datetime.now(timezone.utc)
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

    claimed_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
