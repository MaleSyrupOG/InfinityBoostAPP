"""Customer-related API endpoints: Reviews, Referrals, Saved Characters, Progress, Stats."""
import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from pydantic import BaseModel, ConfigDict, field_validator, model_validator
from uuid import UUID
from datetime import datetime, timezone
import re
import html
import httpx

logger = logging.getLogger(__name__)

from app.config import get_settings
from app.database import get_db
from app.models.user import User
from app.models.order import Order, OrderStatus
from app.models.customer import Review, Referral, SavedCharacter, OrderProgress
from app.models.marketing import (
    CustomerLoyaltyTier, CustomerLoyaltyTierConfig, CustomerTierHistory,
    TierChangeTrigger, CUSTOMER_TIER_ORDER, normalize_customer_tier,
    CustomerMilestone, CustomerMilestoneConfig, CustomerMilestoneAchievement,
    normalize_milestone,
)
from app.services.auth import get_current_user, has_role
from app.services.customer_tier_service import (
    get_active_loyalty_configs, get_customer_completed_count,
    evaluate_customer_loyalty, assign_customer_tier,
)
from app.services.badge_service import compute_badges, compute_trust_score, get_category_counts, get_booster_ob_stats
from app.services.customer_milestone_service import (
    get_customer_achievements, check_and_award_milestones, apply_milestone_reward,
)

_settings = get_settings()
BOT_WEBHOOK_URL = _settings.bot_webhook_url
BOT_API_KEY = _settings.bot_api_key

router = APIRouter(prefix="/customer", tags=["Customer"])


def sanitize_string(value: str, max_length: int = 500) -> str:
    """Sanitize string input to prevent XSS and limit length."""
    if not value:
        return value
    sanitized = html.escape(value.strip())
    return sanitized[:max_length]


def validate_wow_name(value: str) -> str:
    """Validate WoW character/realm names."""
    if not value:
        return value
    sanitized = value.strip()
    if len(sanitized) < 2:
        raise ValueError("Name is too short (min 2 characters)")
    if not re.match(r"^[a-zA-Z0-9\s'\-_àáâãäåæçèéêëìíîïðñòóôõöøùúûüýþÿ]+$", sanitized):
        raise ValueError("Name contains invalid characters")
    if len(sanitized) > 50:
        raise ValueError("Name is too long (max 50 characters)")
    return sanitized


# ==================== SCHEMAS ====================

class ReviewCreate(BaseModel):
    order_id: UUID
    rating: int  # 1-5 overall
    comment: str | None = None
    is_public: bool = True
    # Detailed feedback (optional survey fields)
    communication_rating: int | None = None  # 1-5
    speed_rating: int | None = None  # 1-5
    skill_rating: int | None = None  # 1-5
    would_recommend: bool | None = None

    @field_validator('rating', 'communication_rating', 'speed_rating', 'skill_rating')
    @classmethod
    def validate_rating(cls, v):
        if v is None:
            return v
        if not 1 <= v <= 5:
            raise ValueError("Rating must be between 1 and 5")
        return v

    @field_validator('comment')
    @classmethod
    def validate_comment(cls, v):
        if v is None:
            return v
        return sanitize_string(v, max_length=1000)


class ReviewUpdate(BaseModel):
    rating: int | None = None  # 1-5
    comment: str | None = None
    is_public: bool | None = None
    communication_rating: int | None = None  # 1-5
    speed_rating: int | None = None  # 1-5
    skill_rating: int | None = None  # 1-5
    would_recommend: bool | None = None

    @field_validator('rating', 'communication_rating', 'speed_rating', 'skill_rating')
    @classmethod
    def validate_rating(cls, v):
        if v is None:
            return v
        if not 1 <= v <= 5:
            raise ValueError("Rating must be between 1 and 5")
        return v

    @field_validator('comment')
    @classmethod
    def validate_comment(cls, v):
        if v is None:
            return v
        return sanitize_string(v, max_length=1000)


class ReviewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    order_id: UUID
    rating: int
    comment: str | None
    is_public: bool
    customer_name: str
    booster_id: UUID | None = None
    booster_name: str | None
    service_name: str
    created_at: datetime
    updated_at: datetime | None = None
    is_verified: bool = True
    # Detailed feedback fields
    communication_rating: int | None = None
    speed_rating: int | None = None
    skill_rating: int | None = None
    would_recommend: bool | None = None


class PaginatedReviewsResponse(BaseModel):
    reviews: list[ReviewResponse]
    total: int
    page: int
    page_size: int


class SavedCharacterCreate(BaseModel):
    model_config = ConfigDict(strict=True)

    name: str
    realm: str
    region: str
    faction: str
    character_class: str | None = None
    is_default: bool = False

    @field_validator('name', 'realm')
    @classmethod
    def validate_names(cls, v):
        return validate_wow_name(v)

    @field_validator('region')
    @classmethod
    def validate_region(cls, v):
        valid_regions = ['eu', 'us', 'kr', 'tw']
        if v.lower() not in valid_regions:
            raise ValueError(f"Invalid region. Must be one of: {', '.join(valid_regions)}")
        return v.lower()

    @field_validator('faction')
    @classmethod
    def validate_faction(cls, v):
        valid_factions = ['horde', 'alliance']
        if v.lower() not in valid_factions:
            raise ValueError(f"Invalid faction. Must be one of: {', '.join(valid_factions)}")
        return v.lower()

    @field_validator('character_class')
    @classmethod
    def validate_class(cls, v):
        if v is None:
            return v
        if isinstance(v, str) and not v.strip():
            return None
        return validate_wow_name(v)


class SavedCharacterResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    realm: str
    region: str
    faction: str
    character_class: str | None
    is_default: bool


class SavedCharacterUpdate(BaseModel):
    model_config = ConfigDict(strict=True)

    name: str | None = None
    realm: str | None = None
    region: str | None = None
    faction: str | None = None
    character_class: str | None = None
    is_default: bool | None = None

    @model_validator(mode='before')
    @classmethod
    def reject_null_for_required_fields(cls, data):
        """Reject explicit null for name and realm — these are NOT NULL in the DB."""
        if isinstance(data, dict):
            for field in ('name', 'realm'):
                if field in data and data[field] is None:
                    raise ValueError(f"{field} cannot be set to null")
        return data

    @field_validator('name', 'realm')
    @classmethod
    def validate_names(cls, v):
        if v is None:
            return v
        return validate_wow_name(v)

    @field_validator('region')
    @classmethod
    def validate_region(cls, v):
        if v is None:
            return v
        valid_regions = ['eu', 'us', 'kr', 'tw']
        if v.lower() not in valid_regions:
            raise ValueError(f"Invalid region. Must be one of: {', '.join(valid_regions)}")
        return v.lower()

    @field_validator('faction')
    @classmethod
    def validate_faction(cls, v):
        if v is None:
            return v
        valid_factions = ['horde', 'alliance']
        if v.lower() not in valid_factions:
            raise ValueError(f"Invalid faction. Must be one of: {', '.join(valid_factions)}")
        return v.lower()

    @field_validator('character_class')
    @classmethod
    def validate_class(cls, v):
        if v is None:
            return v
        if isinstance(v, str) and not v.strip():
            return None
        return validate_wow_name(v)


class ReferralResponse(BaseModel):
    referral_code: str
    total_referrals: int
    total_reward: int
    referrals: list[dict]


class OrderProgressCreate(BaseModel):
    model_config = ConfigDict(strict=True)

    order_id: UUID
    message: str
    progress_percent: int | None = None


class OrderProgressResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    message: str
    progress_percent: int | None
    booster_name: str
    created_at: datetime


class BadgeResponse(BaseModel):
    key: str
    name: str
    icon: str
    description: str

class TrustBreakdownFactor(BaseModel):
    score: int
    weight: int
    label: str

class TrustBreakdownResponse(BaseModel):
    completions: TrustBreakdownFactor
    rating: TrustBreakdownFactor
    response_time: TrustBreakdownFactor
    acceptance_rate: TrustBreakdownFactor
    account_age: TrustBreakdownFactor

class BoosterProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    discord_username: str
    discord_avatar: str | None
    booster_bio: str | None
    booster_specialties: list[str]
    total_completed: int
    average_rating: float | None
    is_available: bool
    badges: list[BadgeResponse] = []
    trust_score: int | None = None
    trust_breakdown: TrustBreakdownResponse | None = None

    @field_validator('discord_avatar', mode='before')
    @classmethod
    def sanitize_avatar_url(cls, v):
        """Strip Discord user ID from avatar CDN URL to prevent PII leakage.

        Converts 'https://cdn.discordapp.com/avatars/123456789/hash.png'
        to just the avatar hash, which the frontend can use with the
        booster's public profile ID instead.
        """
        if v and 'cdn.discordapp.com/avatars/' in str(v):
            parts = str(v).rsplit('/', 1)
            if len(parts) == 2:
                return parts[1]  # Return just 'hash.png'
        return v


# ==================== CUSTOMER STATS ====================

class CustomerStatsResponse(BaseModel):
    total_orders: int
    total_gold_spent: int
    completed_orders: int
    average_rating_given: float | None
    member_since: datetime


@router.get("/stats", response_model=CustomerStatsResponse)
async def get_customer_stats(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get lifetime statistics for the authenticated customer."""
    order_stats = await db.execute(
        select(
            func.count(Order.id).label("total_orders"),
            func.count(Order.id).filter(Order.status == OrderStatus.COMPLETED).label("completed_orders"),
            func.coalesce(func.sum(Order.total_gold).filter(Order.status == OrderStatus.COMPLETED), 0).label("total_gold_spent"),
        ).where(Order.customer_id == user.id)
    )
    row = order_stats.one()

    avg_rating_result = await db.execute(
        select(func.avg(Review.rating)).where(Review.customer_id == user.id)
    )
    avg_rating = avg_rating_result.scalar()

    return CustomerStatsResponse(
        total_orders=row.total_orders,
        completed_orders=row.completed_orders,
        total_gold_spent=row.total_gold_spent,
        average_rating_given=float(avg_rating) if avg_rating is not None else None,
        member_since=user.created_at,
    )


# ==================== CUSTOMER LOYALTY TIERS ====================

class CustomerTierBenefitInfo(BaseModel):
    tier: str
    display_name: str
    color: str
    min_completed_orders: int
    discount_percentage: int
    is_current: bool
    is_next: bool


class CustomerTierProgressResponse(BaseModel):
    current_tier: str
    current_tier_display: str
    current_color: str
    current_discount: int
    completed_orders: int
    next_tier: str | None
    next_tier_display: str | None
    next_tier_orders_required: int | None
    orders_progress_pct: float
    tier_benefits: list[CustomerTierBenefitInfo]


class CustomerTierHistoryItem(BaseModel):
    id: UUID
    old_tier: str
    new_tier: str
    trigger: str
    triggered_by_name: str | None
    reason: str | None
    created_at: datetime


class CustomerTierHistoryPageResponse(BaseModel):
    items: list[CustomerTierHistoryItem]
    total_count: int
    page: int
    page_size: int


@router.get("/tier", response_model=CustomerTierProgressResponse)
async def get_customer_tier(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get the authenticated customer's loyalty tier progress."""
    configs = await get_active_loyalty_configs(db)
    completed_count = await get_customer_completed_count(db, user.id)

    # Self-healing: re-evaluate tier in case promotion was missed
    stored_tier = normalize_customer_tier(user.customer_loyalty_tier)
    evaluated_tier = await evaluate_customer_loyalty(db, user.id)
    if CUSTOMER_TIER_ORDER.index(evaluated_tier) > CUSTOMER_TIER_ORDER.index(stored_tier):
        await assign_customer_tier(
            db=db,
            user_id=user.id,
            new_tier=evaluated_tier,
            trigger=TierChangeTrigger.ORDER_COMPLETION,
            reason="Self-healing promotion on tier endpoint access",
        )
        await db.commit()
        current_tier = evaluated_tier
    else:
        current_tier = stored_tier
    current_idx = CUSTOMER_TIER_ORDER.index(current_tier)

    # Find current config
    current_config = next((c for c in configs if c.tier_level == current_tier), None)
    current_display = current_config.display_name if current_config else current_tier.value.capitalize()
    current_color = current_config.color if current_config else "#CD7F32"
    current_discount = current_config.discount_percentage if current_config else 0

    # Find next tier
    next_tier = None
    next_display = None
    next_orders_required = None
    orders_progress_pct = 100.0

    if current_idx + 1 < len(CUSTOMER_TIER_ORDER):
        next_tier_enum = CUSTOMER_TIER_ORDER[current_idx + 1]
        next_config = next((c for c in configs if c.tier_level == next_tier_enum), None)
        if next_config:
            next_tier = next_tier_enum.value
            next_display = next_config.display_name
            next_orders_required = next_config.min_completed_orders
            # Progress between current tier threshold and next tier threshold
            current_threshold = current_config.min_completed_orders if current_config else 0
            span = next_orders_required - current_threshold
            if span > 0:
                progress_in_span = completed_count - current_threshold
                orders_progress_pct = min(100.0, max(0.0, (progress_in_span / span) * 100))
            else:
                orders_progress_pct = 100.0

    # Build benefits list
    tier_benefits = []
    for config in sorted(configs, key=lambda c: c.sort_order):
        tier_benefits.append(CustomerTierBenefitInfo(
            tier=config.tier_level.value if hasattr(config.tier_level, 'value') else str(config.tier_level),
            display_name=config.display_name,
            color=config.color,
            min_completed_orders=config.min_completed_orders,
            discount_percentage=config.discount_percentage,
            is_current=config.tier_level == current_tier,
            is_next=(next_tier is not None and config.tier_level.value == next_tier),
        ))

    return CustomerTierProgressResponse(
        current_tier=current_tier.value,
        current_tier_display=current_display,
        current_color=current_color,
        current_discount=current_discount,
        completed_orders=completed_count,
        next_tier=next_tier,
        next_tier_display=next_display,
        next_tier_orders_required=next_orders_required,
        orders_progress_pct=orders_progress_pct,
        tier_benefits=tier_benefits,
    )


@router.get("/tier/history", response_model=CustomerTierHistoryPageResponse)
async def get_customer_tier_history(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get paginated tier change history for the authenticated customer."""
    count_result = await db.execute(
        select(func.count(CustomerTierHistory.id))
        .where(CustomerTierHistory.user_id == user.id)
    )
    total_count = count_result.scalar() or 0

    query = (
        select(CustomerTierHistory)
        .where(CustomerTierHistory.user_id == user.id)
        .order_by(CustomerTierHistory.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    result = await db.execute(query)
    histories = result.scalars().all()

    # Batch-load triggered_by names
    triggered_by_ids = {h.triggered_by_id for h in histories if h.triggered_by_id}
    triggered_by_names: dict[UUID, str] = {}
    if triggered_by_ids:
        tb_result = await db.execute(
            select(User.id, User.discord_username)
            .where(User.id.in_(triggered_by_ids))
        )
        triggered_by_names = {row.id: row.discord_username for row in tb_result.all()}

    items = []
    for h in histories:
        old_tier_val = h.old_tier.value if hasattr(h.old_tier, 'value') else str(h.old_tier)
        new_tier_val = h.new_tier.value if hasattr(h.new_tier, 'value') else str(h.new_tier)
        trigger_val = h.trigger.value if hasattr(h.trigger, 'value') else str(h.trigger)
        items.append(CustomerTierHistoryItem(
            id=h.id,
            old_tier=old_tier_val,
            new_tier=new_tier_val,
            trigger=trigger_val,
            triggered_by_name=triggered_by_names.get(h.triggered_by_id),
            reason=h.reason,
            created_at=h.created_at,
        ))

    return CustomerTierHistoryPageResponse(
        items=items,
        total_count=total_count,
        page=page,
        page_size=page_size,
    )


# ==================== DISCOUNT PREVIEW ====================


class CustomerDiscountPreviewResponse(BaseModel):
    tier: str
    tier_display: str
    discount_percentage: int
    color: str


@router.get("/discount-preview", response_model=CustomerDiscountPreviewResponse)
async def get_customer_discount_preview(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return the customer's current loyalty tier discount info for service listing display."""
    current_tier = normalize_customer_tier(user.customer_loyalty_tier)

    config_result = await db.execute(
        select(CustomerLoyaltyTierConfig)
        .where(CustomerLoyaltyTierConfig.tier_level == current_tier)
        .where(CustomerLoyaltyTierConfig.is_active == True)  # noqa: E712
    )
    config = config_result.scalar_one_or_none()

    if config:
        return CustomerDiscountPreviewResponse(
            tier=current_tier.value,
            tier_display=config.display_name,
            discount_percentage=config.discount_percentage,
            color=config.color,
        )

    # Fallback for missing config
    return CustomerDiscountPreviewResponse(
        tier=current_tier.value,
        tier_display=current_tier.value.capitalize(),
        discount_percentage=0,
        color="#CD7F32",
    )


@router.get("/loyalty-balance")
async def get_customer_loyalty_balance(
    user: User = Depends(get_current_user),
):
    """Return the customer's loyalty balance from milestone gold bonuses."""
    balance = user.loyalty_balance or 0
    return {"has_balance": balance > 0, "balance": balance}


# ==================== MILESTONES ====================

class MilestoneAchievementResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    milestone: str
    label: str
    icon: str
    reward_type: str
    reward_value: int
    reward_applied: bool
    achieved_at: datetime


class MilestoneProgressResponse(BaseModel):
    milestone: str
    label: str
    icon: str
    order_threshold: int
    reward_type: str
    reward_value: int
    description: str | None
    is_achieved: bool
    achieved_at: datetime | None
    orders_remaining: int


class CustomerMilestonesResponse(BaseModel):
    achievements: list[MilestoneAchievementResponse]
    available_milestones: list[MilestoneProgressResponse]
    completed_orders: int


@router.get("/milestones", response_model=CustomerMilestonesResponse)
async def get_customer_milestones(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get the authenticated customer's milestone progress and achievements."""
    completed_count = await get_customer_completed_count(db, user.id)

    # Self-healing: award any milestones missed during prior order completions
    new_achievements = await check_and_award_milestones(db, user.id, completed_count)
    for achievement in new_achievements:
        await apply_milestone_reward(db, achievement)
    if new_achievements:
        await db.commit()

    # Single query: left join configs with achievements for this user
    result = await db.execute(
        select(CustomerMilestoneConfig, CustomerMilestoneAchievement)
        .outerjoin(
            CustomerMilestoneAchievement,
            (CustomerMilestoneConfig.milestone == CustomerMilestoneAchievement.milestone)
            & (CustomerMilestoneAchievement.user_id == user.id),
        )
        .where(CustomerMilestoneConfig.is_active.is_(True))
        .order_by(CustomerMilestoneConfig.order_threshold)
    )
    rows = result.all()

    achievements: list[MilestoneAchievementResponse] = []
    available_milestones: list[MilestoneProgressResponse] = []

    for config, achievement in rows:
        milestone_val = normalize_milestone(config.milestone)
        is_achieved = achievement is not None

        if is_achieved:
            achievements.append(MilestoneAchievementResponse(
                milestone=milestone_val,
                label=config.label,
                icon=config.icon or "",
                reward_type=achievement.reward_type or "recognition",
                reward_value=achievement.reward_value or 0,
                reward_applied=achievement.reward_applied,
                achieved_at=achievement.achieved_at,
            ))

        orders_remaining = max(0, config.order_threshold - completed_count) if not is_achieved else 0
        available_milestones.append(MilestoneProgressResponse(
            milestone=milestone_val,
            label=config.label,
            icon=config.icon or "",
            order_threshold=config.order_threshold,
            reward_type=config.reward_type,
            reward_value=config.reward_value,
            description=config.description,
            is_achieved=is_achieved,
            achieved_at=achievement.achieved_at if is_achieved else None,
            orders_remaining=orders_remaining,
        ))

    # Sort achievements most recent first
    achievements.sort(key=lambda a: a.achieved_at, reverse=True)

    return CustomerMilestonesResponse(
        achievements=achievements,
        available_milestones=available_milestones,
        completed_orders=completed_count,
    )


# ==================== REVIEWS ====================

@router.post("/reviews", response_model=ReviewResponse)
async def create_review(
    data: ReviewCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Submit a review for a completed order."""
    # Get order
    result = await db.execute(
        select(Order).where(Order.id == data.order_id)
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.customer_id != user.id:
        raise HTTPException(status_code=403, detail="Not your order")

    if order.status != OrderStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="Can only review completed orders")

    # Check if already reviewed
    existing = await db.execute(
        select(Review).where(Review.order_id == data.order_id)
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Order already reviewed")

    # Validate rating
    if not 1 <= data.rating <= 5:
        raise HTTPException(status_code=400, detail="Rating must be 1-5")

    # Create review with detailed feedback
    review = Review(
        order_id=data.order_id,
        customer_id=user.id,
        booster_id=order.booster_id,
        rating=data.rating,
        comment=data.comment,
        is_public=data.is_public,
        communication_rating=data.communication_rating,
        speed_rating=data.speed_rating,
        skill_rating=data.skill_rating,
        would_recommend=data.would_recommend
    )
    db.add(review)

    # Update booster's average rating
    booster = None
    if order.booster_id:
        booster_result = await db.execute(
            select(User).where(User.id == order.booster_id)
        )
        booster = booster_result.scalar_one_or_none()
        if booster:
            # Flush so the new review is included in the avg calculation
            await db.flush()
            avg_result = await db.execute(
                select(func.avg(Review.rating)).where(Review.booster_id == booster.id)
            )
            avg_rating = avg_result.scalar()
            booster.average_rating = float(avg_rating) if avg_rating else data.rating

    await db.commit()
    await db.refresh(review)

    # Invalidate booster reviews cache so new review is immediately visible
    if order.booster_id:
        try:
            from app.redis import redis_client
            pattern = f"booster:reviews:{order.booster_id}:*"
            async for key in redis_client.scan_iter(match=pattern):
                await redis_client.delete(key)
        except Exception as e:
            logger.error("Failed to invalidate booster reviews cache: %s", e, exc_info=True)

    # Save booster fields before commit to avoid re-fetching (booster already loaded above)
    booster_name = booster.discord_username if booster else None
    booster_discord_id = booster.discord_id if booster else None

    # Get service name (might be NULL if deleted)
    from app.models.service import Service
    service = None
    if order.service_id:
        service_result = await db.execute(select(Service).where(Service.id == order.service_id))
        service = service_result.scalar_one_or_none()
    service_name = service.name if service else "[Deleted Service]"

    # Send webhook to notify booster of new review
    if booster_discord_id:
        try:
            async with httpx.AsyncClient() as client:
                await client.post(
                    f"{BOT_WEBHOOK_URL}/webhook/new-review",
                    json={
                        "booster_discord_id": booster_discord_id,
                        "order_number": order.order_number,
                        "service_name": service_name if service else "Unknown",
                        "rating": review.rating,
                        "communication_rating": review.communication_rating,
                        "speed_rating": review.speed_rating,
                        "skill_rating": review.skill_rating,
                        "would_recommend": review.would_recommend,
                        "comment": review.comment,
                        "customer_name": user.discord_username,
                    },
                    headers={"X-Bot-Key": BOT_API_KEY},
                    timeout=10.0
                )
        except httpx.HTTPError as e:
            logger.warning("Failed to send review webhook: %s", e)

    return ReviewResponse(
        id=review.id,
        order_id=review.order_id,
        rating=review.rating,
        comment=review.comment,
        is_public=review.is_public,
        customer_name=user.discord_username,
        booster_id=review.booster_id,
        booster_name=booster_name,
        service_name=service_name,
        created_at=review.created_at,
        updated_at=review.updated_at,
        communication_rating=review.communication_rating,
        speed_rating=review.speed_rating,
        skill_rating=review.skill_rating,
        would_recommend=review.would_recommend
    )


@router.get("/orders/{order_id}/has-review")
async def check_order_has_review(
    order_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Check if an order already has a review."""
    # Verify user owns the order
    order_result = await db.execute(select(Order).where(Order.id == order_id))
    order = order_result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.customer_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied")

    # Check for existing review
    result = await db.execute(
        select(Review).where(Review.order_id == order_id)
    )
    review = result.scalar_one_or_none()

    return {"has_review": review is not None}


@router.get("/orders/{order_id}/review", response_model=ReviewResponse)
async def get_order_review(
    order_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get the review for a specific order (for edit pre-fill)."""
    order_result = await db.execute(select(Order).where(Order.id == order_id))
    order = order_result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.customer_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied")

    result = await db.execute(
        select(Review).where(Review.order_id == order_id)
    )
    review = result.scalar_one_or_none()

    if not review:
        raise HTTPException(status_code=404, detail="No review found for this order")

    customer_result = await db.execute(select(User).where(User.id == review.customer_id))
    customer = customer_result.scalar_one()

    booster_name = None
    if review.booster_id:
        booster_result = await db.execute(select(User).where(User.id == review.booster_id))
        booster = booster_result.scalar_one_or_none()
        if booster:
            booster_name = booster.discord_username

    from app.models.service import Service
    service = None
    if order.service_id:
        service_result = await db.execute(select(Service).where(Service.id == order.service_id))
        service = service_result.scalar_one_or_none()

    return ReviewResponse(
        id=review.id,
        order_id=review.order_id,
        rating=review.rating,
        comment=review.comment,
        is_public=review.is_public,
        customer_name=customer.discord_username,
        booster_id=review.booster_id,
        booster_name=booster_name,
        service_name=service.name if service else "[Deleted Service]",
        created_at=review.created_at,
        updated_at=review.updated_at,
        communication_rating=review.communication_rating,
        speed_rating=review.speed_rating,
        skill_rating=review.skill_rating,
        would_recommend=review.would_recommend,
    )


@router.put("/reviews/{review_id}", response_model=ReviewResponse)
async def update_review(
    review_id: UUID,
    data: ReviewUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Edit an existing review. Only the review's author can edit."""
    result = await db.execute(
        select(Review).where(Review.id == review_id)
    )
    review = result.scalar_one_or_none()

    if not review:
        raise HTTPException(status_code=404, detail="Review not found")

    if review.customer_id != user.id:
        raise HTTPException(status_code=403, detail="You can only edit your own reviews")

    update_data = data.model_dump(exclude_unset=True)
    if not update_data:
        raise HTTPException(status_code=400, detail="No fields to update")

    # Reject explicit null for non-nullable fields
    non_nullable = ("rating", "is_public")
    for field_name in non_nullable:
        if field_name in update_data and update_data[field_name] is None:
            raise HTTPException(
                status_code=422,
                detail=f"{field_name} cannot be null",
            )

    _REVIEW_ALLOWED_FIELDS = {
        "rating", "comment", "is_public", "communication_rating",
        "speed_rating", "skill_rating", "would_recommend",
    }
    for field, value in update_data.items():
        if field in _REVIEW_ALLOWED_FIELDS:
            setattr(review, field, value)

    review.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)

    # Recalculate booster's average rating if rating was changed
    if "rating" in update_data and review.booster_id:
        await db.flush()
        avg_result = await db.execute(
            select(func.avg(Review.rating)).where(Review.booster_id == review.booster_id)
        )
        avg_rating = avg_result.scalar()
        booster_result = await db.execute(
            select(User).where(User.id == review.booster_id)
        )
        booster = booster_result.scalar_one_or_none()
        if booster:
            booster.average_rating = float(avg_rating) if avg_rating else None

    await db.commit()
    await db.refresh(review)

    # Invalidate Redis cache for booster reviews
    if review.booster_id:
        try:
            from app.redis import redis_client
            pattern = f"booster:reviews:{review.booster_id}:*"
            async for key in redis_client.scan_iter(match=pattern):
                await redis_client.delete(key)
        except Exception as e:
            logger.error("Failed to invalidate booster reviews cache: %s", e, exc_info=True)

    # Build response
    customer_result = await db.execute(select(User).where(User.id == review.customer_id))
    customer = customer_result.scalar_one()

    booster_name = None
    if review.booster_id:
        booster_result = await db.execute(select(User).where(User.id == review.booster_id))
        booster = booster_result.scalar_one_or_none()
        if booster:
            booster_name = booster.discord_username

    order_result = await db.execute(select(Order).where(Order.id == review.order_id))
    order = order_result.scalar_one()

    from app.models.service import Service
    service = None
    if order.service_id:
        service_result = await db.execute(select(Service).where(Service.id == order.service_id))
        service = service_result.scalar_one_or_none()

    return ReviewResponse(
        id=review.id,
        order_id=review.order_id,
        rating=review.rating,
        comment=review.comment,
        is_public=review.is_public,
        customer_name=customer.discord_username,
        booster_id=review.booster_id,
        booster_name=booster_name,
        service_name=service.name if service else "[Deleted Service]",
        created_at=review.created_at,
        updated_at=review.updated_at,
        communication_rating=review.communication_rating,
        speed_rating=review.speed_rating,
        skill_rating=review.skill_rating,
        would_recommend=review.would_recommend,
    )


@router.get("/reviews", response_model=list[ReviewResponse])
async def get_public_reviews(
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db)
):
    """Get public reviews."""
    from app.models.service import Service

    result = await db.execute(
        select(Review)
        .where(Review.is_public == True)
        .order_by(Review.created_at.desc())
        .limit(limit)
    )
    reviews = result.scalars().all()

    if not reviews:
        return []

    # Batch-load related entities to avoid N+1 queries
    customer_ids = {r.customer_id for r in reviews}
    booster_ids = {r.booster_id for r in reviews if r.booster_id}
    order_ids = {r.order_id for r in reviews}

    customers_result = await db.execute(
        select(User).where(User.id.in_(customer_ids))
    )
    customers_map: dict[UUID, User] = {u.id: u for u in customers_result.scalars().all()}

    boosters_map: dict[UUID, User] = {}
    if booster_ids:
        boosters_result = await db.execute(
            select(User).where(User.id.in_(booster_ids))
        )
        boosters_map = {u.id: u for u in boosters_result.scalars().all()}

    orders_result = await db.execute(
        select(Order).where(Order.id.in_(order_ids))
    )
    orders_map: dict[UUID, Order] = {o.id: o for o in orders_result.scalars().all()}

    service_ids = {o.service_id for o in orders_map.values() if o.service_id}
    services_map: dict[UUID, Service] = {}
    if service_ids:
        services_result = await db.execute(
            select(Service).where(Service.id.in_(service_ids))
        )
        services_map = {s.id: s for s in services_result.scalars().all()}

    response = []
    for review in reviews:
        customer = customers_map[review.customer_id]
        booster = boosters_map.get(review.booster_id) if review.booster_id else None
        order = orders_map[review.order_id]
        service = services_map.get(order.service_id) if order.service_id else None

        response.append(ReviewResponse(
            id=review.id,
            order_id=review.order_id,
            rating=review.rating,
            comment=review.comment,
            is_public=review.is_public,
            customer_name=customer.discord_username,
            booster_id=review.booster_id,
            booster_name=booster.discord_username if booster else None,
            service_name=service.name if service else "[Deleted Service]",
            created_at=review.created_at,
            updated_at=review.updated_at,
            communication_rating=review.communication_rating,
            speed_rating=review.speed_rating,
            skill_rating=review.skill_rating,
            would_recommend=review.would_recommend
        ))

    return response


# ==================== SAVED CHARACTERS ====================

@router.get("/characters", response_model=list[SavedCharacterResponse])
async def get_saved_characters(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get user's saved characters."""
    result = await db.execute(
        select(SavedCharacter)
        .where(SavedCharacter.user_id == user.id)
        .order_by(SavedCharacter.is_default.desc(), SavedCharacter.created_at.desc())
    )
    characters = result.scalars().all()
    return [SavedCharacterResponse.model_validate(c) for c in characters]


@router.post("/characters", response_model=SavedCharacterResponse)
async def create_saved_character(
    data: SavedCharacterCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Save a character for quick ordering."""
    # Check limit (max 10 characters)
    count_result = await db.execute(
        select(func.count()).where(SavedCharacter.user_id == user.id)
    )
    count = count_result.scalar()
    if count >= 10:
        raise HTTPException(status_code=400, detail="Maximum 10 saved characters")

    # If setting as default, unset others
    if data.is_default:
        await db.execute(
            SavedCharacter.__table__.update()
            .where(SavedCharacter.user_id == user.id)
            .values(is_default=False)
        )

    character = SavedCharacter(
        user_id=user.id,
        name=data.name,
        realm=data.realm,
        region=data.region.lower(),
        faction=data.faction.lower(),
        character_class=data.character_class,
        is_default=data.is_default
    )
    db.add(character)
    await db.commit()
    await db.refresh(character)

    return SavedCharacterResponse.model_validate(character)


@router.patch("/characters/{character_id}", response_model=SavedCharacterResponse)
async def update_saved_character(
    character_id: UUID,
    data: SavedCharacterUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Update a saved character (partial update)."""
    result = await db.execute(
        select(SavedCharacter).where(
            SavedCharacter.id == character_id,
            SavedCharacter.user_id == user.id
        )
    )
    character = result.scalar_one_or_none()

    if not character:
        raise HTTPException(status_code=404, detail="Character not found")

    update_data = data.model_dump(exclude_unset=True)
    if not update_data:
        return SavedCharacterResponse.model_validate(character)

    # If setting as default, unset others first
    if update_data.get("is_default") is True:
        await db.execute(
            SavedCharacter.__table__.update()
            .where(SavedCharacter.user_id == user.id)
            .values(is_default=False)
        )

    _CHARACTER_ALLOWED_FIELDS = {
        "name", "realm", "region", "faction", "character_class", "is_default",
    }
    for field, value in update_data.items():
        if field in _CHARACTER_ALLOWED_FIELDS:
            setattr(character, field, value)

    await db.flush()
    await db.refresh(character)
    await db.commit()

    return SavedCharacterResponse.model_validate(character)


@router.delete("/characters/{character_id}")
async def delete_saved_character(
    character_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Delete a saved character."""
    result = await db.execute(
        select(SavedCharacter).where(
            SavedCharacter.id == character_id,
            SavedCharacter.user_id == user.id
        )
    )
    character = result.scalar_one_or_none()

    if not character:
        raise HTTPException(status_code=404, detail="Character not found")

    await db.delete(character)
    await db.commit()

    return {"success": True}


# ==================== REFERRALS ====================

@router.get("/referral", response_model=ReferralResponse)
async def get_referral_info(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get user's referral code and stats."""
    # Get referrals made by this user
    result = await db.execute(
        select(Referral).where(Referral.referrer_id == user.id)
    )
    referrals = result.scalars().all()

    referral_list = []
    total_reward = 0
    for ref in referrals:
        referred_result = await db.execute(
            select(User).where(User.id == ref.referred_id)
        )
        referred = referred_result.scalar_one()
        referral_list.append({
            "username": referred.discord_username,
            "joined_at": ref.created_at.isoformat(),
            "reward": ref.reward_amount
        })
        total_reward += ref.reward_amount

    return ReferralResponse(
        referral_code=user.referral_code or "",
        total_referrals=len(referrals),
        total_reward=total_reward,
        referrals=referral_list
    )


@router.post("/referral/apply")
async def apply_referral_code(
    code: str = Query(..., max_length=20),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Apply a referral code (for new users only)."""
    # Check if user already has a referrer
    if user.referred_by_code:
        raise HTTPException(status_code=400, detail="Already used a referral code")

    # Check if user has orders (not a new user)
    order_count = await db.execute(
        select(func.count()).where(Order.customer_id == user.id)
    )
    if order_count.scalar() > 0:
        raise HTTPException(status_code=400, detail="Referral codes only for new customers")

    # Find referrer
    referrer_result = await db.execute(
        select(User).where(User.referral_code == code.upper())
    )
    referrer = referrer_result.scalar_one_or_none()

    if not referrer:
        raise HTTPException(status_code=404, detail="Invalid referral code")

    if referrer.id == user.id:
        raise HTTPException(status_code=400, detail="Cannot refer yourself")

    # Create referral record
    referral = Referral(
        referrer_id=referrer.id,
        referred_id=user.id,
        referral_code=code.upper(),
        reward_amount=50000  # 50k gold reward
    )
    db.add(referral)

    # Update user
    user.referred_by_code = code.upper()

    await db.commit()

    return {"success": True, "message": "Referral code applied! Both you and the referrer will receive rewards."}


# ==================== ORDER PROGRESS ====================

@router.get("/orders/{order_id}/progress", response_model=list[OrderProgressResponse])
async def get_order_progress(
    order_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get progress updates for an order."""
    # Get order and verify access
    order_result = await db.execute(select(Order).where(Order.id == order_id))
    order = order_result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    # Allow customer, assigned booster, or admin
    if order.customer_id != user.id and order.booster_id != user.id and not has_role(user, "admin"):
        raise HTTPException(status_code=403, detail="Access denied")

    result = await db.execute(
        select(OrderProgress)
        .where(OrderProgress.order_id == order_id)
        .order_by(OrderProgress.created_at.asc())
    )
    updates = result.scalars().all()

    response = []
    for update in updates:
        booster_result = await db.execute(select(User).where(User.id == update.booster_id))
        booster = booster_result.scalar_one()
        response.append(OrderProgressResponse(
            id=update.id,
            message=update.message,
            progress_percent=update.progress_percent,
            booster_name=booster.discord_username,
            created_at=update.created_at
        ))

    return response


# ==================== BOOSTER PROFILES ====================

@router.get("/boosters", response_model=list[BoosterProfileResponse])
async def get_boosters(
    available_only: bool = False,
    game_id: UUID | None = Query(None, description="Filter boosters who completed orders in this game"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db)
):
    """Get list of booster profiles."""
    from app.models.order import OrderBooster, OrderBoosterStatus, Order as OrderModel

    query = select(User).where(User.roles.contains(["booster"]))
    if available_only:
        query = query.where(User.is_available == True)

    # Filter to boosters who have completed orders in the selected game
    if game_id:
        game_booster_ids = (
            select(OrderBooster.booster_id)
            .join(OrderModel, OrderBooster.order_id == OrderModel.id)
            .where(
                OrderModel.game_id == game_id,
                OrderBooster.status == OrderBoosterStatus.COMPLETED,
            )
            .distinct()
        )
        query = query.where(User.id.in_(game_booster_ids))

    query = query.order_by(User.average_rating.desc().nullslast(), User.total_completed.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    boosters = result.scalars().all()

    responses = []
    for b in boosters:
        # Lightweight badge computation for list view (no DB query for categories — use total only)
        badges = compute_badges(b.total_completed, {})
        responses.append(
            BoosterProfileResponse(
                id=b.id,
                discord_username=b.discord_username,
                discord_avatar=b.discord_avatar,
                booster_bio=b.booster_bio,
                booster_specialties=b.booster_specialties.split(",") if b.booster_specialties else [],
                total_completed=b.total_completed,
                average_rating=b.average_rating,
                is_available=b.is_available,
                badges=[BadgeResponse(**bg) for bg in badges[:3]],
                trust_score=None,  # Only computed on detail view with full stats
            )
        )
    return responses


@router.get("/boosters/{booster_id}", response_model=BoosterProfileResponse)
async def get_booster_profile(
    booster_id: UUID,
    db: AsyncSession = Depends(get_db)
):
    """Get a specific booster's profile."""
    result = await db.execute(
        select(User).where(User.id == booster_id, User.roles.contains(["booster"]))
    )
    booster = result.scalar_one_or_none()

    if not booster:
        raise HTTPException(status_code=404, detail="Booster not found")

    category_counts = await get_category_counts(db, booster.id)
    ob_stats = await get_booster_ob_stats(db, booster.id)
    badges = compute_badges(booster.total_completed, category_counts)

    now_naive = datetime.now(timezone.utc).replace(tzinfo=None)
    account_age_days = (now_naive - booster.created_at).days if booster.created_at else 0
    trust_result = compute_trust_score(
        booster.total_completed, booster.average_rating,
        ob_stats["avg_response_minutes"], ob_stats["acceptance_rate"],
        account_age_days,
    )

    return BoosterProfileResponse(
        id=booster.id,
        discord_username=booster.discord_username,
        discord_avatar=booster.discord_avatar,
        booster_bio=booster.booster_bio,
        booster_specialties=booster.booster_specialties.split(",") if booster.booster_specialties else [],
        total_completed=booster.total_completed,
        average_rating=booster.average_rating,
        is_available=booster.is_available,
        badges=[BadgeResponse(**bg) for bg in badges],
        trust_score=trust_result["total"] if trust_result else None,
        trust_breakdown=trust_result["breakdown"] if trust_result else None,
    )


@router.get("/boosters/{booster_id}/reviews", response_model=PaginatedReviewsResponse)
async def get_booster_reviews(
    booster_id: UUID,
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
):
    """Get paginated public reviews for a specific booster."""
    from app.models.user import UserRole
    from app.models.service import Service
    from app.redis import redis_client

    # Verify booster exists
    booster_result = await db.execute(
        select(User).where(User.id == booster_id, User.roles.contains(["booster"]))
    )
    booster = booster_result.scalar_one_or_none()
    if not booster:
        raise HTTPException(status_code=404, detail="Booster not found")

    # Try Redis cache
    cache_key = f"booster:reviews:{booster_id}:{page}:{page_size}"
    try:
        cached = await redis_client.get(cache_key)
        if cached:
            return json.loads(cached)
    except Exception as e:
        logger.error("Redis cache read failed for booster reviews: %s", e, exc_info=True)

    # Count total public reviews for this booster
    count_result = await db.execute(
        select(func.count()).select_from(Review).where(
            Review.booster_id == booster_id,
            Review.is_public == True,
        )
    )
    total = count_result.scalar() or 0

    # Fetch paginated reviews ordered by created_at DESC
    offset = (page - 1) * page_size
    reviews_result = await db.execute(
        select(Review)
        .where(Review.booster_id == booster_id, Review.is_public == True)
        .order_by(Review.created_at.desc())
        .offset(offset)
        .limit(page_size)
    )
    reviews = reviews_result.scalars().all()

    # Batch-load related entities to avoid N+1 queries
    customer_ids = {r.customer_id for r in reviews}
    order_ids = {r.order_id for r in reviews}

    customers_map: dict[UUID, User] = {}
    if customer_ids:
        customers_result = await db.execute(
            select(User).where(User.id.in_(customer_ids))
        )
        customers_map = {u.id: u for u in customers_result.scalars().all()}

    orders_map: dict[UUID, Order] = {}
    if order_ids:
        orders_result = await db.execute(
            select(Order).where(Order.id.in_(order_ids))
        )
        orders_map = {o.id: o for o in orders_result.scalars().all()}

    service_ids = {o.service_id for o in orders_map.values() if o.service_id}
    services_map: dict[UUID, Service] = {}
    if service_ids:
        services_result = await db.execute(
            select(Service).where(Service.id.in_(service_ids))
        )
        services_map = {s.id: s for s in services_result.scalars().all()}

    # Build response from pre-loaded data
    review_list: list[ReviewResponse] = []
    for review in reviews:
        customer = customers_map[review.customer_id]
        order = orders_map[review.order_id]
        service = services_map.get(order.service_id) if order.service_id else None

        review_list.append(ReviewResponse(
            id=review.id,
            order_id=review.order_id,
            rating=review.rating,
            comment=review.comment,
            is_public=review.is_public,
            customer_name=customer.discord_username,
            booster_id=booster.id,
            booster_name=booster.discord_username,
            service_name=service.name if service else "[Deleted Service]",
            created_at=review.created_at,
            updated_at=review.updated_at,
            communication_rating=review.communication_rating,
            speed_rating=review.speed_rating,
            skill_rating=review.skill_rating,
            would_recommend=review.would_recommend,
        ))

    response_data = PaginatedReviewsResponse(
        reviews=review_list,
        total=total,
        page=page,
        page_size=page_size,
    )

    # Cache for 5 minutes
    try:
        await redis_client.setex(cache_key, 300, response_data.model_dump_json())
    except Exception as e:
        logger.error("Failed to cache booster reviews: %s", e, exc_info=True)

    return response_data
