"""Gamification service for badges, ranks, daily rewards, and spin the wheel."""
import random
from datetime import datetime, date, timedelta
from uuid import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_
from sqlalchemy.orm import selectinload

from app.models.user import User
from app.models.order import Order, OrderStatus
from app.models.gamification import (
    BadgeType, UserBadge, BADGE_DEFINITIONS,
    BoosterRank, BoosterStats, RANK_DEFINITIONS,
    DailyLoginReward, UserLoginStreak, DAILY_REWARDS,
    SpinPrize, SpinHistory, UserDiscounts, SPIN_PRIZES
)
from app.models.customer import Review


# ==================== BADGE FUNCTIONS ====================

async def get_user_badges(db: AsyncSession, user_id: UUID) -> list[dict]:
    """Get all badges earned by a user."""
    result = await db.execute(
        select(UserBadge).where(UserBadge.user_id == user_id).order_by(UserBadge.earned_at.desc())
    )
    badges = result.scalars().all()

    return [
        {
            "id": str(badge.id),
            "badge_type": badge.badge_type.value,
            "earned_at": badge.earned_at.isoformat(),
            **BADGE_DEFINITIONS[badge.badge_type]
        }
        for badge in badges
    ]


async def get_all_badges_with_status(db: AsyncSession, user_id: UUID) -> list[dict]:
    """Get all possible badges with user's unlock status."""
    result = await db.execute(
        select(UserBadge).where(UserBadge.user_id == user_id)
    )
    earned_badges = {badge.badge_type for badge in result.scalars().all()}

    all_badges = []
    for badge_type, definition in BADGE_DEFINITIONS.items():
        all_badges.append({
            "badge_type": badge_type.value,
            "earned": badge_type in earned_badges,
            **definition
        })

    return all_badges


async def award_badge(
    db: AsyncSession,
    user_id: UUID,
    badge_type: BadgeType,
    trigger_order_id: UUID | None = None
) -> UserBadge | None:
    """Award a badge to a user if they don't already have it."""
    # Check if user already has this badge
    existing = await db.execute(
        select(UserBadge).where(
            and_(UserBadge.user_id == user_id, UserBadge.badge_type == badge_type)
        )
    )
    if existing.scalar_one_or_none():
        return None

    # Award the badge
    badge = UserBadge(
        user_id=user_id,
        badge_type=badge_type,
        trigger_order_id=trigger_order_id
    )
    db.add(badge)

    # Award gold reward if any
    badge_def = BADGE_DEFINITIONS[badge_type]
    if badge_def["gold_reward"] > 0:
        streak = await get_or_create_login_streak(db, user_id)
        streak.gold_credit += badge_def["gold_reward"]

    await db.flush()
    return badge


async def check_and_award_badges(
    db: AsyncSession,
    user_id: UUID,
    order: Order | None = None
) -> list[BadgeType]:
    """Check user's eligibility for badges and award them."""
    awarded = []

    # Get user stats
    order_count = await db.execute(
        select(func.count(Order.id)).where(
            and_(Order.customer_id == user_id, Order.status == OrderStatus.COMPLETED)
        )
    )
    total_orders = order_count.scalar() or 0

    gold_spent = await db.execute(
        select(func.sum(Order.total_gold)).where(
            and_(Order.customer_id == user_id, Order.status == OrderStatus.COMPLETED)
        )
    )
    total_gold = gold_spent.scalar() or 0

    # Check order count badges
    order_badges = [
        (1, BadgeType.FIRST_ORDER),
        (5, BadgeType.FIVE_ORDERS),
        (10, BadgeType.TEN_ORDERS),
        (25, BadgeType.TWENTY_FIVE_ORDERS),
        (50, BadgeType.FIFTY_ORDERS),
    ]
    for count, badge_type in order_badges:
        if total_orders >= count:
            badge = await award_badge(db, user_id, badge_type, order.id if order else None)
            if badge:
                awarded.append(badge_type)

    # Check spending badges
    spending_badges = [
        (500000, BadgeType.BIG_SPENDER),
        (1000000, BadgeType.VIP),
        (5000000, BadgeType.WHALE),
    ]
    for amount, badge_type in spending_badges:
        if total_gold >= amount:
            badge = await award_badge(db, user_id, badge_type, order.id if order else None)
            if badge:
                awarded.append(badge_type)

    # Check review badge
    review_count = await db.execute(
        select(func.count(Review.id)).where(Review.customer_id == user_id)
    )
    if (review_count.scalar() or 0) >= 1:
        badge = await award_badge(db, user_id, BadgeType.REVIEWER)
        if badge:
            awarded.append(BadgeType.REVIEWER)

    # Check early adopter (first 100 customers)
    user_result = await db.execute(select(User).where(User.id == user_id))
    user = user_result.scalar_one_or_none()
    if user:
        user_count = await db.execute(
            select(func.count(User.id)).where(User.created_at <= user.created_at)
        )
        if (user_count.scalar() or 0) <= 100:
            badge = await award_badge(db, user_id, BadgeType.EARLY_ADOPTER)
            if badge:
                awarded.append(BadgeType.EARLY_ADOPTER)

    # Check loyal customer (3+ months)
    if user and (datetime.utcnow() - user.created_at).days >= 90:
        badge = await award_badge(db, user_id, BadgeType.LOYAL_CUSTOMER)
        if badge:
            awarded.append(BadgeType.LOYAL_CUSTOMER)

    # Check speed demon (5 orders in one week)
    week_ago = datetime.utcnow() - timedelta(days=7)
    week_orders = await db.execute(
        select(func.count(Order.id)).where(
            and_(
                Order.customer_id == user_id,
                Order.status == OrderStatus.COMPLETED,
                Order.completed_at >= week_ago
            )
        )
    )
    if (week_orders.scalar() or 0) >= 5:
        badge = await award_badge(db, user_id, BadgeType.SPEED_DEMON, order.id if order else None)
        if badge:
            awarded.append(BadgeType.SPEED_DEMON)

    # Check referrer badge
    if user and user.referral_code:
        referred = await db.execute(
            select(func.count(User.id)).where(User.referred_by_code == user.referral_code)
        )
        if (referred.scalar() or 0) >= 1:
            badge = await award_badge(db, user_id, BadgeType.REFERRER)
            if badge:
                awarded.append(BadgeType.REFERRER)

    return awarded


# ==================== BOOSTER RANK FUNCTIONS ====================

async def get_or_create_booster_stats(db: AsyncSession, user_id: UUID) -> BoosterStats:
    """Get or create booster stats for a user."""
    result = await db.execute(
        select(BoosterStats).where(BoosterStats.user_id == user_id)
    )
    stats = result.scalar_one_or_none()

    if not stats:
        stats = BoosterStats(user_id=user_id)
        db.add(stats)
        await db.flush()

    return stats


async def calculate_booster_rank(stats: BoosterStats, average_rating: float | None) -> BoosterRank:
    """Calculate booster rank based on stats."""
    rating = average_rating or 0.0

    # Check ranks from highest to lowest
    for rank in reversed(list(BoosterRank)):
        requirements = RANK_DEFINITIONS[rank]
        if stats.total_orders >= requirements["min_orders"] and rating >= requirements["min_rating"]:
            return rank

    return BoosterRank.APPRENTICE


async def update_booster_stats(db: AsyncSession, booster_id: UUID, order: Order) -> BoosterStats:
    """Update booster stats after completing an order."""
    stats = await get_or_create_booster_stats(db, booster_id)

    # Update totals
    stats.total_orders += 1
    stats.total_gold_earned += order.total_gold
    stats.weekly_orders += 1
    stats.monthly_orders += 1
    stats.weekly_gold += order.total_gold
    stats.monthly_gold += order.total_gold

    # Update average completion time
    if order.completed_at and order.created_at:
        hours = (order.completed_at - order.created_at).total_seconds() / 3600
        if stats.average_completion_time:
            stats.average_completion_time = (stats.average_completion_time + hours) / 2
        else:
            stats.average_completion_time = hours

    # Get user's average rating
    user_result = await db.execute(select(User).where(User.id == booster_id))
    user = user_result.scalar_one_or_none()
    avg_rating = user.average_rating if user else None

    # Calculate new rank
    new_rank = await calculate_booster_rank(stats, avg_rating)
    if new_rank != stats.rank:
        stats.rank = new_rank
        stats.rank_updated_at = datetime.utcnow()

    await db.flush()
    return stats


async def get_booster_leaderboard(db: AsyncSession, period: str = "weekly", limit: int = 10) -> list[dict]:
    """Get top boosters for leaderboard."""
    if period == "weekly":
        order_col = BoosterStats.weekly_orders
        gold_col = BoosterStats.weekly_gold
    else:
        order_col = BoosterStats.monthly_orders
        gold_col = BoosterStats.monthly_gold

    result = await db.execute(
        select(BoosterStats, User)
        .join(User, BoosterStats.user_id == User.id)
        .order_by(order_col.desc())
        .limit(limit)
    )
    rows = result.all()

    return [
        {
            "user_id": str(stats.user_id),
            "username": user.discord_username,
            "avatar": user.discord_avatar,
            "rank": stats.rank.value,
            "rank_info": RANK_DEFINITIONS[stats.rank],
            "orders": stats.weekly_orders if period == "weekly" else stats.monthly_orders,
            "gold_earned": stats.weekly_gold if period == "weekly" else stats.monthly_gold,
            "total_orders": stats.total_orders,
            "average_rating": user.average_rating,
        }
        for stats, user in rows
    ]


# ==================== DAILY LOGIN FUNCTIONS ====================

async def get_or_create_login_streak(db: AsyncSession, user_id: UUID) -> UserLoginStreak:
    """Get or create login streak for a user."""
    result = await db.execute(
        select(UserLoginStreak).where(UserLoginStreak.user_id == user_id)
    )
    streak = result.scalar_one_or_none()

    if not streak:
        streak = UserLoginStreak(user_id=user_id)
        db.add(streak)
        await db.flush()

    return streak


async def claim_daily_reward(db: AsyncSession, user_id: UUID) -> dict | None:
    """Claim daily login reward. Returns reward info or None if already claimed."""
    today = date.today()
    streak = await get_or_create_login_streak(db, user_id)

    # Check if already claimed today
    if streak.last_login_date == today:
        return None

    # Calculate streak
    if streak.last_login_date == today - timedelta(days=1):
        # Consecutive day
        streak.current_streak += 1
    else:
        # Streak broken
        streak.current_streak = 1

    # Update longest streak
    if streak.current_streak > streak.longest_streak:
        streak.longest_streak = streak.current_streak

    streak.last_login_date = today
    streak.total_logins += 1

    # Get reward for current day in cycle (1-7)
    day_in_cycle = ((streak.current_streak - 1) % 7) + 1
    reward = DAILY_REWARDS[day_in_cycle - 1]

    # Record the reward
    daily_reward = DailyLoginReward(
        user_id=user_id,
        login_date=today,
        streak_day=day_in_cycle,
        current_streak=streak.current_streak,
        reward_type=reward["type"],
        reward_value=reward["value"]
    )
    db.add(daily_reward)

    # Apply reward
    if reward["type"] == "gold_discount":
        # Create a discount entry
        discount = UserDiscounts(
            user_id=user_id,
            discount_type="flat",
            discount_value=reward["value"],
            source="daily_reward",
            expires_at=datetime.utcnow() + timedelta(days=7)
        )
        db.add(discount)
    elif reward["type"] == "bonus_gold":
        streak.gold_credit += reward["value"]
    elif reward["type"] == "spin_token":
        streak.spin_tokens += reward["value"]

    await db.flush()

    return {
        "day": day_in_cycle,
        "streak": streak.current_streak,
        "longest_streak": streak.longest_streak,
        "reward": reward,
        "gold_credit": streak.gold_credit,
        "spin_tokens": streak.spin_tokens
    }


async def get_daily_reward_status(db: AsyncSession, user_id: UUID) -> dict:
    """Get user's daily reward status."""
    today = date.today()
    streak = await get_or_create_login_streak(db, user_id)

    # Check if can claim today
    can_claim = streak.last_login_date != today

    # Calculate next reward day
    if streak.last_login_date == today - timedelta(days=1):
        next_day = ((streak.current_streak) % 7) + 1
    elif streak.last_login_date == today:
        next_day = ((streak.current_streak) % 7) + 1
    else:
        next_day = 1  # Streak would reset

    return {
        "can_claim": can_claim,
        "current_streak": streak.current_streak,
        "longest_streak": streak.longest_streak,
        "last_login": streak.last_login_date.isoformat() if streak.last_login_date else None,
        "next_reward_day": next_day,
        "next_reward": DAILY_REWARDS[next_day - 1],
        "weekly_rewards": DAILY_REWARDS,
        "gold_credit": streak.gold_credit,
        "spin_tokens": streak.spin_tokens
    }


# ==================== SPIN THE WHEEL FUNCTIONS ====================

def select_spin_prize() -> SpinPrize:
    """Randomly select a prize based on weights."""
    prizes = list(SPIN_PRIZES.keys())
    weights = [SPIN_PRIZES[p]["weight"] for p in prizes]
    return random.choices(prizes, weights=weights, k=1)[0]


async def spin_wheel(
    db: AsyncSession,
    user_id: UUID,
    spin_type: str = "order_completion",
    order_id: UUID | None = None
) -> dict:
    """Spin the wheel and award a prize."""
    streak = await get_or_create_login_streak(db, user_id)

    # Check if using token
    if spin_type == "token":
        if streak.spin_tokens <= 0:
            return {"error": "No spin tokens available"}
        streak.spin_tokens -= 1

    # Select prize
    prize = select_spin_prize()
    prize_info = SPIN_PRIZES[prize]

    # Record spin
    spin = SpinHistory(
        user_id=user_id,
        prize=prize,
        spin_type=spin_type,
        order_id=order_id,
        claimed=True,
        claimed_at=datetime.utcnow()
    )
    db.add(spin)

    # Apply prize
    if prize == SpinPrize.NOTHING:
        pass  # No reward
    elif prize in [SpinPrize.GOLD_500, SpinPrize.GOLD_1000, SpinPrize.GOLD_2500, SpinPrize.GOLD_5000]:
        streak.gold_credit += prize_info["value"]
    elif prize in [SpinPrize.DISCOUNT_5, SpinPrize.DISCOUNT_10, SpinPrize.DISCOUNT_15]:
        discount = UserDiscounts(
            user_id=user_id,
            discount_type="percentage",
            discount_value=prize_info["value"],
            source="spin",
            expires_at=datetime.utcnow() + timedelta(days=30)
        )
        db.add(discount)
    elif prize == SpinPrize.FREE_SPIN:
        streak.spin_tokens += 1

    await db.flush()

    return {
        "prize": prize.value,
        "prize_info": prize_info,
        "gold_credit": streak.gold_credit,
        "spin_tokens": streak.spin_tokens
    }


async def get_spin_history(db: AsyncSession, user_id: UUID, limit: int = 10) -> list[dict]:
    """Get user's recent spin history."""
    result = await db.execute(
        select(SpinHistory)
        .where(SpinHistory.user_id == user_id)
        .order_by(SpinHistory.spun_at.desc())
        .limit(limit)
    )
    spins = result.scalars().all()

    return [
        {
            "id": str(spin.id),
            "prize": spin.prize.value,
            "prize_info": SPIN_PRIZES[spin.prize],
            "spin_type": spin.spin_type,
            "spun_at": spin.spun_at.isoformat()
        }
        for spin in spins
    ]


async def can_spin_after_order(db: AsyncSession, user_id: UUID, order_id: UUID) -> bool:
    """Check if user can spin for a specific order (one spin per order)."""
    result = await db.execute(
        select(SpinHistory).where(
            and_(SpinHistory.user_id == user_id, SpinHistory.order_id == order_id)
        )
    )
    return result.scalar_one_or_none() is None


# ==================== DISCOUNT FUNCTIONS ====================

async def get_user_discounts(db: AsyncSession, user_id: UUID) -> list[dict]:
    """Get user's available (unused, not expired) discounts."""
    now = datetime.utcnow()
    result = await db.execute(
        select(UserDiscounts).where(
            and_(
                UserDiscounts.user_id == user_id,
                UserDiscounts.used == False,
                (UserDiscounts.expires_at == None) | (UserDiscounts.expires_at > now)
            )
        ).order_by(UserDiscounts.created_at.desc())
    )
    discounts = result.scalars().all()

    return [
        {
            "id": str(d.id),
            "discount_type": d.discount_type,
            "discount_value": d.discount_value,
            "source": d.source,
            "expires_at": d.expires_at.isoformat() if d.expires_at else None
        }
        for d in discounts
    ]


async def use_discount(db: AsyncSession, discount_id: UUID, order_id: UUID) -> bool:
    """Mark a discount as used on an order."""
    result = await db.execute(
        select(UserDiscounts).where(UserDiscounts.id == discount_id)
    )
    discount = result.scalar_one_or_none()

    if not discount or discount.used:
        return False

    discount.used = True
    discount.used_at = datetime.utcnow()
    discount.used_on_order_id = order_id
    await db.flush()
    return True


async def get_user_gold_credit(db: AsyncSession, user_id: UUID) -> int:
    """Get user's gold credit balance."""
    streak = await get_or_create_login_streak(db, user_id)
    return streak.gold_credit


async def use_gold_credit(db: AsyncSession, user_id: UUID, amount: int) -> bool:
    """Use gold credit from user's balance."""
    streak = await get_or_create_login_streak(db, user_id)
    if streak.gold_credit < amount:
        return False
    streak.gold_credit -= amount
    await db.flush()
    return True
