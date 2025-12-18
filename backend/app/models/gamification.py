"""Gamification models for achievements, ranks, daily rewards, and spin the wheel."""
import uuid
import enum
from datetime import datetime, date
from sqlalchemy import String, Enum, DateTime, Text, Integer, ForeignKey, Boolean, Date, Float
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID, JSONB
from app.database import Base


# ==================== ACHIEVEMENT BADGES ====================

class BadgeType(str, enum.Enum):
    """Types of badges customers can earn."""
    # Order count badges
    FIRST_ORDER = "first_order"
    FIVE_ORDERS = "five_orders"
    TEN_ORDERS = "ten_orders"
    TWENTY_FIVE_ORDERS = "twenty_five_orders"
    FIFTY_ORDERS = "fifty_orders"

    # Spending badges
    BIG_SPENDER = "big_spender"  # 500k gold total
    VIP = "vip"  # 1M gold total
    WHALE = "whale"  # 5M gold total

    # Special badges
    EARLY_ADOPTER = "early_adopter"  # First 100 customers
    LOYAL_CUSTOMER = "loyal_customer"  # 3+ months active
    REVIEWER = "reviewer"  # Left a review
    REFERRER = "referrer"  # Referred someone
    SPEED_DEMON = "speed_demon"  # 5 orders in one week


# Badge definitions with metadata
BADGE_DEFINITIONS = {
    BadgeType.FIRST_ORDER: {
        "name": "First Steps",
        "description": "Completed your first order",
        "icon": "🎮",
        "rarity": "common",
        "gold_reward": 0,
    },
    BadgeType.FIVE_ORDERS: {
        "name": "Getting Started",
        "description": "Completed 5 orders",
        "icon": "⭐",
        "rarity": "common",
        "gold_reward": 1000,
    },
    BadgeType.TEN_ORDERS: {
        "name": "Regular",
        "description": "Completed 10 orders",
        "icon": "🌟",
        "rarity": "uncommon",
        "gold_reward": 2500,
    },
    BadgeType.TWENTY_FIVE_ORDERS: {
        "name": "Dedicated",
        "description": "Completed 25 orders",
        "icon": "💫",
        "rarity": "rare",
        "gold_reward": 5000,
    },
    BadgeType.FIFTY_ORDERS: {
        "name": "Champion",
        "description": "Completed 50 orders",
        "icon": "🏆",
        "rarity": "epic",
        "gold_reward": 15000,
    },
    BadgeType.BIG_SPENDER: {
        "name": "Big Spender",
        "description": "Spent 500,000 gold total",
        "icon": "💰",
        "rarity": "uncommon",
        "gold_reward": 5000,
    },
    BadgeType.VIP: {
        "name": "VIP",
        "description": "Spent 1,000,000 gold total",
        "icon": "👑",
        "rarity": "rare",
        "gold_reward": 15000,
    },
    BadgeType.WHALE: {
        "name": "Whale",
        "description": "Spent 5,000,000 gold total",
        "icon": "🐋",
        "rarity": "legendary",
        "gold_reward": 50000,
    },
    BadgeType.EARLY_ADOPTER: {
        "name": "Early Adopter",
        "description": "One of the first 100 customers",
        "icon": "🚀",
        "rarity": "legendary",
        "gold_reward": 10000,
    },
    BadgeType.LOYAL_CUSTOMER: {
        "name": "Loyal Customer",
        "description": "Active customer for 3+ months",
        "icon": "💎",
        "rarity": "rare",
        "gold_reward": 5000,
    },
    BadgeType.REVIEWER: {
        "name": "Reviewer",
        "description": "Left a review on an order",
        "icon": "📝",
        "rarity": "common",
        "gold_reward": 500,
    },
    BadgeType.REFERRER: {
        "name": "Referrer",
        "description": "Referred a friend who made an order",
        "icon": "🤝",
        "rarity": "uncommon",
        "gold_reward": 2000,
    },
    BadgeType.SPEED_DEMON: {
        "name": "Speed Demon",
        "description": "Placed 5 orders in one week",
        "icon": "⚡",
        "rarity": "rare",
        "gold_reward": 3000,
    },
}


class UserBadge(Base):
    """Tracks badges earned by users."""
    __tablename__ = "user_badges"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), index=True
    )
    badge_type: Mapped[BadgeType] = mapped_column(Enum(BadgeType))
    earned_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # Optional: reference to the order that triggered the badge
    trigger_order_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id"), nullable=True
    )

    user: Mapped["User"] = relationship("User", backref="badges")


# ==================== BOOSTER RANKS ====================

class BoosterRank(str, enum.Enum):
    """Booster rank tiers based on performance."""
    APPRENTICE = "apprentice"
    JOURNEYMAN = "journeyman"
    EXPERT = "expert"
    MASTER = "master"
    LEGEND = "legend"


# Rank definitions with requirements
RANK_DEFINITIONS = {
    BoosterRank.APPRENTICE: {
        "name": "Apprentice",
        "description": "Starting out as a booster",
        "icon": "🌱",
        "min_orders": 0,
        "min_rating": 0.0,
        "color": "#9CA3AF",  # gray
        "perk": "Access to basic orders",
    },
    BoosterRank.JOURNEYMAN: {
        "name": "Journeyman",
        "description": "Proven your skills",
        "icon": "⚔️",
        "min_orders": 10,
        "min_rating": 4.0,
        "color": "#22C55E",  # green
        "perk": "Priority queue for orders",
    },
    BoosterRank.EXPERT: {
        "name": "Expert",
        "description": "Skilled and reliable",
        "icon": "🛡️",
        "min_orders": 25,
        "min_rating": 4.3,
        "color": "#3B82F6",  # blue
        "perk": "Access to premium orders",
    },
    BoosterRank.MASTER: {
        "name": "Master",
        "description": "Elite performer",
        "icon": "👑",
        "min_orders": 50,
        "min_rating": 4.5,
        "color": "#A855F7",  # purple
        "perk": "Higher cut percentage",
    },
    BoosterRank.LEGEND: {
        "name": "Legend",
        "description": "Among the best",
        "icon": "🌟",
        "min_orders": 100,
        "min_rating": 4.7,
        "color": "#F59E0B",  # gold
        "perk": "Featured booster status",
    },
}


class BoosterStats(Base):
    """Extended booster statistics for ranking."""
    __tablename__ = "booster_stats"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), unique=True, index=True
    )

    # Current rank
    rank: Mapped[BoosterRank] = mapped_column(
        Enum(BoosterRank), default=BoosterRank.APPRENTICE
    )

    # Statistics
    total_orders: Mapped[int] = mapped_column(Integer, default=0)
    total_gold_earned: Mapped[int] = mapped_column(Integer, default=0)
    average_completion_time: Mapped[float | None] = mapped_column(Float, nullable=True)  # hours
    on_time_rate: Mapped[float] = mapped_column(Float, default=100.0)  # percentage

    # Weekly/monthly stats for leaderboards
    weekly_orders: Mapped[int] = mapped_column(Integer, default=0)
    monthly_orders: Mapped[int] = mapped_column(Integer, default=0)
    weekly_gold: Mapped[int] = mapped_column(Integer, default=0)
    monthly_gold: Mapped[int] = mapped_column(Integer, default=0)

    # Timestamps
    rank_updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    stats_reset_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    user: Mapped["User"] = relationship("User", backref="booster_stats")


# ==================== DAILY LOGIN REWARDS ====================

class DailyLoginReward(Base):
    """Tracks daily login rewards claimed by users."""
    __tablename__ = "daily_login_rewards"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), index=True
    )

    # Streak tracking
    login_date: Mapped[date] = mapped_column(Date, index=True)
    streak_day: Mapped[int] = mapped_column(Integer, default=1)  # 1-7 for weekly cycle
    current_streak: Mapped[int] = mapped_column(Integer, default=1)

    # Reward given
    reward_type: Mapped[str] = mapped_column(String(50))  # "gold_discount", "bonus_gold", etc.
    reward_value: Mapped[int] = mapped_column(Integer)  # Amount of discount/gold

    claimed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    user: Mapped["User"] = relationship("User", backref="daily_rewards")


# Daily reward schedule (7-day cycle)
DAILY_REWARDS = [
    {"day": 1, "type": "gold_discount", "value": 500, "description": "500g discount on next order"},
    {"day": 2, "type": "gold_discount", "value": 750, "description": "750g discount on next order"},
    {"day": 3, "type": "gold_discount", "value": 1000, "description": "1,000g discount on next order"},
    {"day": 4, "type": "bonus_gold", "value": 500, "description": "500g store credit"},
    {"day": 5, "type": "gold_discount", "value": 1500, "description": "1,500g discount on next order"},
    {"day": 6, "type": "gold_discount", "value": 2000, "description": "2,000g discount on next order"},
    {"day": 7, "type": "spin_token", "value": 1, "description": "Free spin on the wheel!"},
]


class UserLoginStreak(Base):
    """Tracks user's current login streak."""
    __tablename__ = "user_login_streaks"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), unique=True, index=True
    )

    current_streak: Mapped[int] = mapped_column(Integer, default=0)
    longest_streak: Mapped[int] = mapped_column(Integer, default=0)
    last_login_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    total_logins: Mapped[int] = mapped_column(Integer, default=0)

    # Accumulated rewards
    gold_credit: Mapped[int] = mapped_column(Integer, default=0)  # Store credit balance
    spin_tokens: Mapped[int] = mapped_column(Integer, default=0)

    user: Mapped["User"] = relationship("User", backref="login_streak")


# ==================== SPIN THE WHEEL ====================

class SpinPrize(str, enum.Enum):
    """Possible prizes from the wheel."""
    GOLD_500 = "gold_500"
    GOLD_1000 = "gold_1000"
    GOLD_2500 = "gold_2500"
    GOLD_5000 = "gold_5000"
    DISCOUNT_5 = "discount_5"  # 5% off
    DISCOUNT_10 = "discount_10"  # 10% off
    DISCOUNT_15 = "discount_15"  # 15% off
    FREE_SPIN = "free_spin"
    BADGE_BOOST = "badge_boost"  # Double progress towards next badge
    NOTHING = "nothing"  # Better luck next time


# Prize definitions with weights (higher = more likely)
SPIN_PRIZES = {
    SpinPrize.NOTHING: {
        "name": "Better Luck Next Time",
        "description": "No prize this time",
        "icon": "😢",
        "weight": 25,
        "value": 0,
        "color": "#6B7280",
    },
    SpinPrize.GOLD_500: {
        "name": "500 Gold",
        "description": "500g store credit",
        "icon": "🪙",
        "weight": 20,
        "value": 500,
        "color": "#F59E0B",
    },
    SpinPrize.GOLD_1000: {
        "name": "1,000 Gold",
        "description": "1,000g store credit",
        "icon": "💰",
        "weight": 15,
        "value": 1000,
        "color": "#F59E0B",
    },
    SpinPrize.GOLD_2500: {
        "name": "2,500 Gold",
        "description": "2,500g store credit",
        "icon": "💎",
        "weight": 8,
        "value": 2500,
        "color": "#3B82F6",
    },
    SpinPrize.GOLD_5000: {
        "name": "5,000 Gold",
        "description": "5,000g store credit",
        "icon": "👑",
        "weight": 3,
        "value": 5000,
        "color": "#A855F7",
    },
    SpinPrize.DISCOUNT_5: {
        "name": "5% Off",
        "description": "5% discount on next order",
        "icon": "🏷️",
        "weight": 12,
        "value": 5,
        "color": "#22C55E",
    },
    SpinPrize.DISCOUNT_10: {
        "name": "10% Off",
        "description": "10% discount on next order",
        "icon": "🎫",
        "weight": 7,
        "value": 10,
        "color": "#22C55E",
    },
    SpinPrize.DISCOUNT_15: {
        "name": "15% Off",
        "description": "15% discount on next order",
        "icon": "🎟️",
        "weight": 3,
        "value": 15,
        "color": "#10B981",
    },
    SpinPrize.FREE_SPIN: {
        "name": "Free Spin",
        "description": "Another chance to win!",
        "icon": "🎰",
        "weight": 5,
        "value": 1,
        "color": "#EC4899",
    },
    SpinPrize.BADGE_BOOST: {
        "name": "Badge Boost",
        "description": "Double progress on your next order",
        "icon": "⚡",
        "weight": 2,
        "value": 2,
        "color": "#8B5CF6",
    },
}


class SpinHistory(Base):
    """Records of wheel spins."""
    __tablename__ = "spin_history"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), index=True
    )

    prize: Mapped[SpinPrize] = mapped_column(Enum(SpinPrize))
    spin_type: Mapped[str] = mapped_column(String(20))  # "order_completion", "daily_reward", "free_spin"

    # Reference to order if spin was from order completion
    order_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id"), nullable=True
    )

    spun_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    claimed: Mapped[bool] = mapped_column(Boolean, default=False)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    user: Mapped["User"] = relationship("User", backref="spin_history")


class UserDiscounts(Base):
    """Stores user's available discounts from spins/rewards."""
    __tablename__ = "user_discounts"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), index=True
    )

    discount_type: Mapped[str] = mapped_column(String(20))  # "percentage", "flat"
    discount_value: Mapped[int] = mapped_column(Integer)  # percentage or gold amount
    source: Mapped[str] = mapped_column(String(50))  # "spin", "daily_reward", "badge", etc.

    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    used: Mapped[bool] = mapped_column(Boolean, default=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    used_on_order_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id"), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    user: Mapped["User"] = relationship("User", backref="discounts")
