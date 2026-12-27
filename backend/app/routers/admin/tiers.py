"""Admin advertiser tier and customer loyalty tier management endpoints."""

import logging
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from uuid import UUID

from app.database import get_db
from app.models.user import User
from app.models.audit import AuditAction
from app.models.marketing import (
    AdvertiserTier, TierChangeTrigger, TierConfig, TierHistory,
    CustomerLoyaltyTier, CustomerLoyaltyTierConfig, CustomerTierHistory,
    CUSTOMER_TIER_ORDER, normalize_customer_tier,
)
from app.services.auth import has_role
from app.services import tier_service
from app.services import customer_tier_service
from app.services.commission_service import format_rate_display
from app.services.audit_service import log_audit_event
from app.permissions import require_permission, MANAGE_TIERS
from app.validation import MAX_NUMBER

logger = logging.getLogger(__name__)

router = APIRouter()


# ==================== ADVERTISER TIER SCHEMAS ====================

class TierConfigResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tier_level: AdvertiserTier
    display_name: str
    min_orders_30d: int
    min_completion_rate: float
    commission_rate_bp: int
    commission_rate_display: str
    color: str
    sort_order: int
    is_active: bool


class TierConfigUpdateRequest(BaseModel):
    min_orders_30d: int = Field(..., ge=0, le=MAX_NUMBER)
    min_completion_rate: float = Field(..., ge=0.0, le=1.0)
    commission_rate_bp: int = Field(..., gt=0, le=MAX_NUMBER)
    display_name: str | None = Field(None, max_length=50)
    color: str | None = Field(None, max_length=10)


class TierHistoryResponse(BaseModel):
    id: UUID
    user_id: UUID
    user_name: str
    old_tier: AdvertiserTier
    new_tier: AdvertiserTier
    trigger: TierChangeTrigger
    triggered_by_name: str | None
    reason: str | None
    created_at: datetime


class TierOverrideRequest(BaseModel):
    new_tier: AdvertiserTier
    reason: str = Field(..., min_length=1)


class TierHistoryPageResponse(BaseModel):
    items: list[TierHistoryResponse]
    total_count: int
    page: int
    page_size: int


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


class LoyaltyTierConfigUpdateRequest(BaseModel):
    min_completed_orders: int = Field(..., ge=0, le=MAX_NUMBER)
    discount_percentage: int = Field(..., ge=0, le=100)
    display_name: str | None = Field(None, max_length=50)
    color: str | None = Field(None, max_length=10)


class LoyaltyTierOverrideRequest(BaseModel):
    new_tier: CustomerLoyaltyTier
    reason: str = Field(..., min_length=1)


# ==================== ADVERTISER TIER ENDPOINTS ====================

@router.get("/tiers", response_model=list[TierConfigResponse])
async def get_tier_configs(
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """Return all active tier configurations ordered by sort_order."""
    configs = await tier_service.get_active_configs(db)
    return [TierConfigResponse.model_validate(c) for c in configs]


@router.put("/tiers/{tier_level}", response_model=TierConfigResponse)
async def update_tier_config(
    tier_level: AdvertiserTier,
    data: TierConfigUpdateRequest,
    request: Request,
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """Update thresholds and rates for a specific tier."""
    result = await db.execute(
        select(TierConfig).where(TierConfig.tier_level == tier_level)
    )
    config = result.scalar_one_or_none()
    if not config:
        raise HTTPException(status_code=404, detail=f"Tier config not found: {tier_level.value}")

    # Build config list for monotonicity validation
    all_configs = await tier_service.get_active_configs(db)
    validation_list = []
    for c in all_configs:
        if c.tier_level == tier_level:
            validation_list.append({
                "sort_order": c.sort_order,
                "min_orders_30d": data.min_orders_30d,
                "min_completion_rate": data.min_completion_rate,
            })
        else:
            validation_list.append({
                "sort_order": c.sort_order,
                "min_orders_30d": c.min_orders_30d,
                "min_completion_rate": c.min_completion_rate,
            })

    try:
        tier_service.validate_configs(validation_list)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

    config.min_orders_30d = data.min_orders_30d
    config.min_completion_rate = data.min_completion_rate
    config.commission_rate_bp = data.commission_rate_bp
    if data.display_name is not None:
        config.display_name = data.display_name
    if data.color is not None:
        config.color = data.color

    await log_audit_event(
        db=db,
        action=AuditAction.ADMIN_SETTING_CHANGED,
        user=admin,
        resource_type="tier_config",
        resource_id=str(config.id),
        resource_name=config.display_name,
        details={
            "tier_level": tier_level.value,
            "min_orders_30d": data.min_orders_30d,
            "min_completion_rate": data.min_completion_rate,
            "commission_rate_bp": data.commission_rate_bp,
        },
        ip_address=request.client.host if request.client else None,
    )

    await db.commit()

    await db.refresh(config)
    return TierConfigResponse.model_validate(config)


@router.post("/tiers/evaluate/{user_id}")
async def evaluate_advertiser_tier(
    user_id: UUID,
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """Manually evaluate an advertiser's tier based on 30-day metrics."""
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if not has_role(user, "advertiser"):
        raise HTTPException(status_code=400, detail="User is not an advertiser")

    current_tier = user.advertiser_tier
    evaluated_tier = await tier_service.evaluate_advertiser(db, user_id)

    changed = False
    if evaluated_tier != current_tier:
        await tier_service.assign_tier(
            db=db,
            user_id=user_id,
            new_tier=evaluated_tier,
            trigger=TierChangeTrigger.ADMIN_OVERRIDE,
            triggered_by_id=admin.id,
            reason="Manual tier evaluation by admin",
        )
        await db.commit()
        changed = True

    return {
        "user_id": str(user_id),
        "current_tier": current_tier.value,
        "evaluated_tier": evaluated_tier.value,
        "changed": changed,
    }


@router.post("/tiers/override/{user_id}")
async def override_advertiser_tier(
    user_id: UUID,
    data: TierOverrideRequest,
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """Override an advertiser's tier to a specific value."""
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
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

    return {
        "user_id": str(user_id),
        "old_tier": old_tier.value,
        "new_tier": data.new_tier.value,
        "changed": True,
        "reason": data.reason,
    }


@router.get("/tiers/history", response_model=TierHistoryPageResponse)
async def get_tier_history(
    user_id: UUID | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """Paginated list of tier changes. Optionally filter by user_id."""
    # Count total matching rows
    count_query = select(func.count(TierHistory.id))
    if user_id is not None:
        count_query = count_query.where(TierHistory.user_id == user_id)
    total_count = (await db.execute(count_query)).scalar() or 0

    query = (
        select(TierHistory, User.discord_username.label("user_name"))
        .join(User, TierHistory.user_id == User.id)
    )

    if user_id is not None:
        query = query.where(TierHistory.user_id == user_id)

    query = (
        query
        .order_by(TierHistory.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )

    result = await db.execute(query)
    rows = result.all()

    # For triggered_by_name, we need a separate lookup
    triggered_by_ids = {r[0].triggered_by_id for r in rows if r[0].triggered_by_id}
    triggered_by_names: dict[UUID, str] = {}
    if triggered_by_ids:
        tb_result = await db.execute(
            select(User.id, User.discord_username)
            .where(User.id.in_(triggered_by_ids))
        )
        triggered_by_names = {row.id: row.discord_username for row in tb_result.all()}

    items = []
    for history, user_name in rows:
        items.append(TierHistoryResponse(
            id=history.id,
            user_id=history.user_id,
            user_name=user_name,
            old_tier=history.old_tier,
            new_tier=history.new_tier,
            trigger=history.trigger,
            triggered_by_name=triggered_by_names.get(history.triggered_by_id),
            reason=history.reason,
            created_at=history.created_at,
        ))

    return TierHistoryPageResponse(
        items=items,
        total_count=total_count,
        page=page,
        page_size=page_size,
    )


# ==================== CUSTOMER LOYALTY TIER ENDPOINTS ====================

@router.get("/loyalty-tiers", response_model=list[LoyaltyTierConfigResponse])
async def get_loyalty_tier_configs(
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """Return all active customer loyalty tier configurations ordered by sort_order."""
    configs = await customer_tier_service.get_active_loyalty_configs(db)
    return [LoyaltyTierConfigResponse.model_validate(c) for c in configs]


@router.put("/loyalty-tiers/{tier_level}", response_model=LoyaltyTierConfigResponse)
async def update_loyalty_tier_config(
    tier_level: CustomerLoyaltyTier,
    data: LoyaltyTierConfigUpdateRequest,
    request: Request,
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """Update thresholds and discounts for a specific customer loyalty tier."""
    result = await db.execute(
        select(CustomerLoyaltyTierConfig).where(CustomerLoyaltyTierConfig.tier_level == tier_level)
    )
    config = result.scalar_one_or_none()
    if not config:
        raise HTTPException(status_code=404, detail=f"Loyalty tier config not found: {tier_level.value}")

    # Build config list for monotonicity validation
    all_configs = await customer_tier_service.get_active_loyalty_configs(db)
    validation_list = []
    for c in all_configs:
        if c.tier_level == tier_level:
            validation_list.append({
                "sort_order": c.sort_order,
                "min_completed_orders": data.min_completed_orders,
            })
        else:
            validation_list.append({
                "sort_order": c.sort_order,
                "min_completed_orders": c.min_completed_orders,
            })

    try:
        customer_tier_service.validate_loyalty_configs(validation_list)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

    config.min_completed_orders = data.min_completed_orders
    config.discount_percentage = data.discount_percentage
    if data.display_name is not None:
        config.display_name = data.display_name
    if data.color is not None:
        config.color = data.color

    await log_audit_event(
        db=db,
        action=AuditAction.ADMIN_SETTING_CHANGED,
        user=admin,
        resource_type="customer_loyalty_tier_config",
        resource_id=str(config.id),
        resource_name=config.display_name,
        details={
            "tier_level": tier_level.value,
            "min_completed_orders": data.min_completed_orders,
            "discount_percentage": data.discount_percentage,
        },
        ip_address=request.client.host if request.client else None,
    )

    await db.commit()
    await db.refresh(config)
    return LoyaltyTierConfigResponse.model_validate(config)


@router.post("/loyalty-tiers/evaluate/{user_id}")
async def evaluate_customer_loyalty_tier(
    user_id: UUID,
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """Manually evaluate a customer's loyalty tier (promote only, no demotion)."""
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    current_tier = normalize_customer_tier(user.customer_loyalty_tier)
    evaluated_tier = await customer_tier_service.evaluate_customer_loyalty(db, user_id)

    changed = False
    if CUSTOMER_TIER_ORDER.index(evaluated_tier) > CUSTOMER_TIER_ORDER.index(current_tier):
        await customer_tier_service.assign_customer_tier(
            db=db,
            user_id=user_id,
            new_tier=evaluated_tier,
            trigger=TierChangeTrigger.ADMIN_OVERRIDE,
            triggered_by_id=admin.id,
            reason="Manual loyalty tier evaluation by admin",
        )
        await db.commit()
        changed = True

    return {
        "user_id": str(user_id),
        "current_tier": current_tier.value,
        "evaluated_tier": evaluated_tier.value,
        "changed": changed,
    }


@router.post("/loyalty-tiers/override/{user_id}")
async def override_customer_loyalty_tier(
    user_id: UUID,
    data: LoyaltyTierOverrideRequest,
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """Override a customer's loyalty tier to a specific value."""
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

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

    return {
        "user_id": str(user_id),
        "old_tier": old_tier.value,
        "new_tier": data.new_tier.value,
        "changed": True,
        "reason": data.reason,
    }
