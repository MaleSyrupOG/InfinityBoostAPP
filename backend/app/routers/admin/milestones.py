"""Admin customer milestone configuration endpoints."""

import logging
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from uuid import UUID

from app.database import get_db
from app.models.user import User
from app.models.order import Order, OrderStatus, _utc_now_naive
from app.models.audit import AuditAction
from app.models.marketing import (
    CustomerMilestone, CustomerMilestoneConfig, CustomerMilestoneAchievement,
    normalize_milestone,
)
from app.services import customer_milestone_service
from app.services.audit_service import log_audit_event
from app.permissions import require_permission, MANAGE_TIERS
from app.validation import MAX_NUMBER

logger = logging.getLogger(__name__)

router = APIRouter()


# ==================== SCHEMAS ====================

class MilestoneConfigResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    milestone: str
    label: str
    order_threshold: int
    reward_type: str
    reward_value: int
    description: str | None
    icon: str | None
    is_active: bool
    retroactive: bool
    created_at: datetime
    updated_at: datetime


class MilestoneConfigUpdateRequest(BaseModel):
    label: str | None = Field(None, max_length=50)
    order_threshold: int | None = Field(None, ge=1, le=MAX_NUMBER)
    reward_type: str | None = Field(None, max_length=20)
    reward_value: int | None = Field(None, ge=0, le=MAX_NUMBER)
    description: str | None = None
    icon: str | None = Field(None, max_length=10)
    is_active: bool | None = None
    retroactive: bool | None = None


# ==================== ENDPOINTS ====================

@router.get("/milestone-configs", response_model=list[MilestoneConfigResponse])
async def get_milestone_configs(
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """Return all customer milestone configurations (active and inactive)."""
    result = await db.execute(
        select(CustomerMilestoneConfig).order_by(CustomerMilestoneConfig.order_threshold)
    )
    configs = result.scalars().all()
    return [MilestoneConfigResponse(
        id=c.id,
        milestone=normalize_milestone(c.milestone),
        label=c.label,
        order_threshold=c.order_threshold,
        reward_type=c.reward_type,
        reward_value=c.reward_value,
        description=c.description,
        icon=c.icon,
        is_active=c.is_active,
        retroactive=c.retroactive,
        created_at=c.created_at,
        updated_at=c.updated_at,
    ) for c in configs]


@router.put("/milestone-configs/{milestone}", response_model=MilestoneConfigResponse)
async def update_milestone_config(
    milestone: CustomerMilestone,
    data: MilestoneConfigUpdateRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    admin: User = require_permission(MANAGE_TIERS),
    db: AsyncSession = Depends(get_db),
):
    """Update a milestone config. If retroactive=True, retroactively awards to qualifying customers."""
    result = await db.execute(
        select(CustomerMilestoneConfig).where(CustomerMilestoneConfig.milestone == milestone)
    )
    config = result.scalar_one_or_none()
    if not config:
        raise HTTPException(status_code=404, detail=f"Milestone config not found: {milestone.value}")

    # Apply updates
    if data.label is not None:
        config.label = data.label
    if data.order_threshold is not None:
        config.order_threshold = data.order_threshold
    if data.reward_type is not None:
        config.reward_type = data.reward_type
    if data.reward_value is not None:
        config.reward_value = data.reward_value
    if data.description is not None:
        config.description = data.description
    if data.icon is not None:
        config.icon = data.icon
    if data.is_active is not None:
        config.is_active = data.is_active
    if data.retroactive is not None:
        config.retroactive = data.retroactive

    # Validate monotonicity if threshold changed
    if data.order_threshold is not None:
        all_configs_result = await db.execute(
            select(CustomerMilestoneConfig).order_by(CustomerMilestoneConfig.order_threshold)
        )
        all_configs = list(all_configs_result.scalars().all())
        rank = {key: i for i, key in enumerate(CustomerMilestone)}
        all_configs.sort(key=lambda c: rank[normalize_milestone(c.milestone)])
        validation_list = []
        for c in all_configs:
            threshold = data.order_threshold if c.milestone == milestone else c.order_threshold
            validation_list.append({"order_threshold": threshold})
        try:
            customer_milestone_service.validate_milestone_configs(validation_list)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))

    await log_audit_event(
        db=db,
        action=AuditAction.ADMIN_SETTING_CHANGED,
        user=admin,
        resource_type="customer_milestone_config",
        resource_id=str(config.id),
        resource_name=config.label,
        details={
            "milestone": milestone.value,
            "updates": data.model_dump(exclude_none=True),
        },
        ip_address=request.client.host if request.client else None,
    )

    await db.commit()
    await db.refresh(config)

    # Retroactive award if configured
    if config.retroactive:
        background_tasks.add_task(
            _retroactive_milestone_award, milestone, config.order_threshold,
            config.reward_type, config.reward_value,
        )

    return MilestoneConfigResponse(
        id=config.id,
        milestone=normalize_milestone(config.milestone),
        label=config.label,
        order_threshold=config.order_threshold,
        reward_type=config.reward_type,
        reward_value=config.reward_value,
        description=config.description,
        icon=config.icon,
        is_active=config.is_active,
        retroactive=config.retroactive,
        created_at=config.created_at,
        updated_at=config.updated_at,
    )


async def _retroactive_milestone_award(
    milestone: CustomerMilestone,
    order_threshold: int,
    reward_type: str,
    reward_value: int,
) -> None:
    """Background task: award a milestone retroactively to all qualifying customers."""
    from app.database import async_session
    try:
        async with async_session() as db:
            subq = (
                select(Order.customer_id, func.count(Order.id).label("cnt"))
                .where(Order.status == OrderStatus.COMPLETED)
                .group_by(Order.customer_id)
                .having(func.count(Order.id) >= order_threshold)
                .subquery()
            )
            existing = select(CustomerMilestoneAchievement.user_id).where(
                CustomerMilestoneAchievement.milestone == milestone
            )
            qualifying = await db.execute(
                select(subq.c.customer_id).where(~subq.c.customer_id.in_(existing))
            )
            user_ids = [row[0] for row in qualifying.all()]

            awarded_count = 0
            for user_id in user_ids:
                try:
                    achievement = CustomerMilestoneAchievement(
                        user_id=user_id,
                        milestone=milestone,
                        order_id=None,
                        reward_type=reward_type,
                        reward_value=reward_value,
                        reward_applied=False,
                        achieved_at=_utc_now_naive(),
                    )
                    db.add(achievement)
                    await db.flush()

                    await customer_milestone_service.apply_milestone_reward(db, achievement)

                    await log_audit_event(
                        db=db,
                        action=AuditAction.MILESTONE_ACHIEVED,
                        resource_type="user",
                        resource_id=str(user_id),
                        details={
                            "milestone": milestone.value,
                            "threshold": order_threshold,
                            "reward_type": reward_type,
                            "reward_value": reward_value,
                            "trigger": "retroactive_award",
                        },
                    )
                    awarded_count += 1
                except IntegrityError:
                    await db.rollback()
                    logger.debug("Milestone %s already awarded to user %s (concurrent award)", milestone.value, user_id)

            await db.commit()
            logger.info("Retroactive milestone award complete: %s awarded to %d customers", milestone.value, awarded_count)
    except Exception:
        logger.exception("Retroactive milestone award failed for %s", milestone.value)
