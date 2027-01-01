"""Admin endpoints of Rates & Rewards: advertiser tiers, customer loyalty tiers and the reward for a friend."""

import logging
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from uuid import UUID

from app.database import get_db
from app.models.user import User
from app.models.customer import ReferralRewardConfig
from app.models.marketing import (
    AdvertiserTier, TierChangeTrigger, TierConfig,
    CustomerLoyaltyTier,
    normalize_customer_tier,
)
from app.config import get_settings
from app.owner import is_owner, refuse_to_touch
from app.routers.admin._helpers import as_changed, refuse_if_changed, save_settings
from app.routers.orders._helpers import news_of_a_loyalty_tier, news_of_a_tier, tell_new_tier
from app.services.auth import has_role
from app.services import tier_service
from app.services import customer_tier_service
from app.services.commission_service import (
    HIGHEST_AFFILIATE_RATE_BP, platform_rate_bp, refuse_rate_at_a_loss, refuse_reward_at_a_loss,
)
from app.services.referral_service import reward_config
from app.permissions import refuse_ones_own_tier, refuse_what_ones_own_tier_gets, require_permission, MANAGE_TIERS
from app.validation import MAX_NUMBER, UtcDateTime, refuse_out_of_order

logger = logging.getLogger(__name__)

router = APIRouter()


# ==================== ADVERTISER TIER SCHEMAS ====================

class TierConfigResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tier_level: AdvertiserTier
    display_name: str
    min_orders_30d: int | None
    min_completion_rate: float
    how_to_reach: str
    commission_rate_bp: int
    commission_rate_display: str
    booster_rate_bp: int  # the parts of the boosters and of the platform in an order of this tier
    platform_rate_bp: int
    color: str
    sort_order: int
    is_active: bool
    is_own: bool = False  # it is the one of the admin who asks: another one changes what it gets
    updated_at: datetime


class TierConfigUpdateRequest(BaseModel):
    updated_at: UtcDateTime  # the one that was read: see refuse_if_changed
    min_orders_30d: int | None = Field(..., ge=0, le=MAX_NUMBER)  # none: only an admin gives this tier
    min_completion_rate: float = Field(..., ge=0.0, le=1.0)
    commission_rate_bp: int = Field(..., gt=0, le=MAX_NUMBER)
    display_name: str | None = Field(None, max_length=50)
    color: str | None = Field(None, max_length=10)


class TierOverrideRequest(BaseModel):
    new_tier: AdvertiserTier
    reason: str = Field(..., min_length=1)


# ==================== CUSTOMER LOYALTY TIER SCHEMAS ====================

class LoyaltyTierConfigResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tier_level: CustomerLoyaltyTier
    display_name: str
    min_completed_orders: int
    discount_percentage: int
    color: str
    sort_order: int
    is_active: bool
    is_own: bool = False  # as in TierConfigResponse
    updated_at: datetime


class LoyaltyTierConfigUpdateRequest(BaseModel):
    updated_at: UtcDateTime
    min_completed_orders: int = Field(..., ge=0, le=MAX_NUMBER)
    discount_percentage: int = Field(..., ge=0, le=100)
    # None: as it was. It is what people read, so it is never empty
    display_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)] | None = None
    color: str | None = Field(None, max_length=10)


class LoyaltyTierOverrideRequest(BaseModel):
    new_tier: CustomerLoyaltyTier
    reason: str = Field(..., min_length=1)


# ==================== REWARD FOR A FRIEND ====================

class ReferralRewardResponse(BaseModel):
    """What each of the two gets, and the parts of the others: the page works out with them what is left of an order."""

    id: UUID
    rate_bp: int
    max_gold: int
    is_active: bool
    booster_rate_bp: int
    affiliate_rate_bp: int  # the highest one
    updated_at: datetime


class ReferralRewardUpdateRequest(BaseModel):
    updated_at: UtcDateTime
    rate_bp: int = Field(..., gt=0, le=10_000)
    max_gold: int = Field(..., gt=0, le=MAX_NUMBER)
    is_active: bool


def _reward_response(config: ReferralRewardConfig) -> ReferralRewardResponse:
    return ReferralRewardResponse(
        id=config.id, rate_bp=config.rate_bp, max_gold=config.max_gold, is_active=config.is_active, updated_at=config.updated_at,
        booster_rate_bp=get_settings().booster_earnings_rate_bp, affiliate_rate_bp=HIGHEST_AFFILIATE_RATE_BP,
    )


@router.get("/referral-reward", response_model=ReferralRewardResponse)
async def get_referral_reward(
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """What the code of a friend gives now."""
    return _reward_response(await reward_config(db))


@router.put("/referral-reward", response_model=ReferralRewardResponse)
async def update_referral_reward(
    data: ReferralRewardUpdateRequest,
    request: Request,
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """Change what the next codes give, or turn it off. Whoever used one before keeps what they were promised."""
    config = await reward_config(db, lock=True)
    refuse_if_changed(config, data.updated_at, "the reward for a friend")
    if data.is_active:  # off, nobody is promised it: a rate that loses gold is why somebody turns it off
        try:
            refuse_reward_at_a_loss(data.rate_bp)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
    await save_settings(
        db, config, data.model_dump(exclude={"updated_at"}), admin=admin, request=request,
        resource_type="referral_reward_config", name="Reward for a friend", about={},
    )
    await db.commit()
    await db.refresh(config)
    return _reward_response(config)


# ==================== ADVERTISER TIER ENDPOINTS ====================

def _own_id(admin: User, theirs) -> UUID | None:
    """Which row is the one of this admin, if another one changes what it gets. The owner changes theirs too: they may be the only admin."""
    return theirs.id if theirs and not is_owner(admin.discord_id) else None


def _tier_response(config: TierConfig, own: UUID | None) -> TierConfigResponse:
    columns = {column.key: getattr(config, column.key) for column in TierConfig.__table__.columns}
    return TierConfigResponse(
        **columns, how_to_reach=tier_service.how_to_reach(config), commission_rate_display=config.commission_rate_display,
        booster_rate_bp=get_settings().booster_earnings_rate_bp, platform_rate_bp=platform_rate_bp(config.commission_rate_bp),
        is_own=config.id == own,
    )


@router.get("/tiers", response_model=list[TierConfigResponse])
async def get_tier_configs(
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """Return all active tier configurations ordered by sort_order."""
    configs = await tier_service.get_active_configs(db)
    own = _own_id(admin, await tier_service.config_of(db, admin, configs))
    return [_tier_response(config, own) for config in configs]


@router.put("/tiers/{tier_level}", response_model=TierConfigResponse)
async def update_tier_config(
    tier_level: AdvertiserTier,
    data: TierConfigUpdateRequest,
    request: Request,
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """Update the rate of a tier and what leads to it. The orders that exist keep the rate that they saved."""
    # All of them: each one is compared with the others.
    configs = await tier_service.get_active_configs(db, lock=True)
    config = next((c for c in configs if c.tier_level == tier_level), None)
    if not config:
        raise HTTPException(status_code=404, detail=f"Tier config not found: {tier_level.value}")
    refuse_if_changed(config, data.updated_at, config.display_name)

    values = data.model_dump(exclude={"updated_at"})
    for name in ("display_name", "color"):  # not sent
        if values[name] is None:
            del values[name]
    if tier_level == AdvertiserTier.BRONZE and data.min_orders_30d != 0:
        raise HTTPException(status_code=422, detail=f"Everybody starts in {config.display_name}: it needs 0 orders")
    try:
        refuse_rate_at_a_loss(data.commission_rate_bp)
        tier_service.validate_configs([{
            "name": c.display_name, "sort_order": c.sort_order,
            "min_orders_30d": (data if c is config else c).min_orders_30d,
            "min_completion_rate": (data if c is config else c).min_completion_rate,
        } for c in configs])
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

    # With fewer orders they can be in another one, with another rate
    before = await tier_service.config_of(db, admin, configs)
    after = await tier_service.config_of(db, admin, as_changed(configs, config, values))
    refuse_what_ones_own_tier_gets(admin, before and before.commission_rate_bp, after and after.commission_rate_bp)
    await save_settings(
        db, config, values, admin=admin, request=request, resource_type="tier_config", name=config.display_name,
        about={"tier_level": tier_level.value},
    )
    await db.commit()
    await db.refresh(config)
    return _tier_response(config, _own_id(admin, after))


async def _tell_their_tier(db: AsyncSession, person: User, tasks: BackgroundTasks, *, loyalty: bool = False) -> None:
    """After the commit: an admin changed it. They hear it as when an order takes them up. `loyalty`: the one that they have as a customer."""
    configs = await (customer_tier_service.get_active_loyalty_configs(db) if loyalty else tier_service.get_active_configs(db))
    now = person.customer_loyalty_tier if loyalty else person.advertiser_tier
    config = next((one for one in configs if one.tier_level == now), None)
    if config:
        await tell_new_tier(db, *(news_of_a_loyalty_tier if loyalty else news_of_a_tier)(person, config), tasks)
    await db.commit()


@router.post("/tiers/override/{user_id}")
async def override_advertiser_tier(
    user_id: UUID,
    data: TierOverrideRequest,
    tasks: BackgroundTasks,
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """Override an advertiser's tier to a specific value."""
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    refuse_to_touch(user.discord_id, admin)
    refuse_ones_own_tier(admin, user.id)
    if not has_role(user, "advertiser"):
        raise HTTPException(status_code=400, detail="User is not an advertiser")

    old_tier = user.advertiser_tier
    if data.new_tier == old_tier:
        return {
            "user_id": str(user_id),
            "old_tier": old_tier.value,
            "new_tier": data.new_tier.value,
            "changed": False,
            "reason": data.reason,
        }

    await tier_service.assign_tier(
        db=db,
        user_id=user_id,
        new_tier=data.new_tier,
        trigger=TierChangeTrigger.ADMIN_OVERRIDE,
        triggered_by_id=admin.id,
        reason=data.reason,
    )
    await db.commit()
    await _tell_their_tier(db, user, tasks)

    return {
        "user_id": str(user_id),
        "old_tier": old_tier.value,
        "new_tier": data.new_tier.value,
        "changed": True,
        "reason": data.reason,
    }


# ==================== CUSTOMER LOYALTY TIER ENDPOINTS ====================

@router.get("/loyalty-tiers", response_model=list[LoyaltyTierConfigResponse])
async def get_loyalty_tier_configs(
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """Return all active customer loyalty tier configurations ordered by sort_order."""
    configs = await customer_tier_service.get_active_loyalty_configs(db)
    own = _own_id(admin, await customer_tier_service.config_of(db, admin, configs))
    return [LoyaltyTierConfigResponse.model_validate(c).model_copy(update={"is_own": c.id == own}) for c in configs]


@router.put("/loyalty-tiers/{tier_level}", response_model=LoyaltyTierConfigResponse)
async def update_loyalty_tier_config(
    tier_level: CustomerLoyaltyTier,
    data: LoyaltyTierConfigUpdateRequest,
    request: Request,
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """Update thresholds and discounts for a specific customer loyalty tier."""
    configs = await customer_tier_service.get_active_loyalty_configs(db, lock=True)
    config = next((c for c in configs if c.tier_level == tier_level), None)
    if not config:
        raise HTTPException(status_code=404, detail=f"Loyalty tier config not found: {tier_level.value}")
    refuse_if_changed(config, data.updated_at, config.display_name)

    if tier_level == CustomerLoyaltyTier.BRONZE and data.min_completed_orders != 0:
        raise HTTPException(status_code=422, detail=f"Everybody starts in {config.display_name}: it needs 0 orders")
    try:
        refuse_out_of_order([
            (c.display_name, (data if c is config else c).min_completed_orders) for c in configs
        ])
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

    values = data.model_dump(exclude={"updated_at"}, exclude_none=True)
    before = await customer_tier_service.config_of(db, admin, configs)
    after = await customer_tier_service.config_of(db, admin, as_changed(configs, config, values))
    refuse_what_ones_own_tier_gets(admin, before and before.discount_percentage, after and after.discount_percentage)
    await save_settings(
        db, config, values, admin=admin, request=request,
        resource_type="customer_loyalty_tier_config", name=config.display_name, about={"tier_level": tier_level.value},
    )
    await db.commit()
    await db.refresh(config)
    return LoyaltyTierConfigResponse.model_validate(config).model_copy(update={"is_own": config.id == _own_id(admin, after)})


@router.post("/loyalty-tiers/override/{user_id}")
async def override_customer_loyalty_tier(
    user_id: UUID,
    data: LoyaltyTierOverrideRequest,
    tasks: BackgroundTasks,
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """Override a customer's loyalty tier to a specific value."""
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    refuse_to_touch(user.discord_id, admin)
    refuse_ones_own_tier(admin, user.id)

    old_tier = normalize_customer_tier(user.customer_loyalty_tier)

    if data.new_tier == old_tier:
        return {
            "user_id": str(user_id),
            "old_tier": old_tier.value,
            "new_tier": data.new_tier.value,
            "changed": False,
            "reason": data.reason,
        }

    await customer_tier_service.assign_customer_tier(
        db=db,
        user_id=user_id,
        new_tier=data.new_tier,
        trigger=TierChangeTrigger.ADMIN_OVERRIDE,
        triggered_by_id=admin.id,
        reason=data.reason,
    )
    await db.commit()
    await _tell_their_tier(db, user, tasks, loyalty=True)

    return {
        "user_id": str(user_id),
        "old_tier": old_tier.value,
        "new_tier": data.new_tier.value,
        "changed": True,
        "reason": data.reason,
    }
