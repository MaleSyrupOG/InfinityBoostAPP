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
from app.routers.admin._helpers import refuse_if_changed, save_settings
from app.services import customer_milestone_service
from app.services.audit_service import log_audit_event
from app.services.commission_service import most_of_a_milestone, refuse_milestone_at_a_loss
from app.services.tier_service import costs_enough
from app.permissions import require_permission, who_changes_the_rates, MANAGE_TIERS
from app.validation import MAX_NUMBER, UtcDateTime, refuse_out_of_order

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
    most_gold: int  # that it can give, with the orders that it asks for and what the others give now
    created_at: datetime
    updated_at: datetime


class MilestoneConfigUpdateRequest(BaseModel):
    updated_at: UtcDateTime  # the one that was read: see refuse_if_changed
    label: str | None = Field(None, max_length=50)
    order_threshold: int | None = Field(None, ge=1, le=MAX_NUMBER)
    reward_type: str | None = Field(None, max_length=20)
    reward_value: int | None = Field(None, ge=0, le=MAX_NUMBER)
    description: str | None = None
    icon: str | None = Field(None, max_length=10)
    is_active: bool | None = None
    retroactive: bool | None = None


def _gives(config: CustomerMilestoneConfig, **changes) -> tuple[int, int] | None:
    """What a milestone asks for and the gold that it gives, with some changes. None: it gives none."""
    now = {name: changes.get(name, getattr(config, name)) for name in ("order_threshold", "reward_type", "reward_value", "is_active")}
    return (now["order_threshold"], now["reward_value"]) if now["is_active"] and now["reward_type"] == "bonus_gold" else None


def _others(configs: list[CustomerMilestoneConfig], config: CustomerMilestoneConfig) -> list[tuple[int, int]]:
    return [gives for one in configs if one is not config and (gives := _gives(one))]


def _response(config: CustomerMilestoneConfig, configs: list[CustomerMilestoneConfig]) -> MilestoneConfigResponse:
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
        most_gold=most_of_a_milestone(config.order_threshold, _others(configs, config)),
        created_at=config.created_at,
        updated_at=config.updated_at,
    )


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
    configs = list(result.scalars().all())
    return [_response(config, configs) for config in configs]


@router.put("/milestone-configs/{milestone}", response_model=MilestoneConfigResponse)
async def update_milestone_config(
    milestone: CustomerMilestone,
    data: MilestoneConfigUpdateRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    admin: User = who_changes_the_rates,
    db: AsyncSession = Depends(get_db),
):
    """Update a milestone config. If retroactive=True, whoever has its orders already gets it now."""
    configs = list(await db.scalars(
        select(CustomerMilestoneConfig).with_for_update().execution_options(populate_existing=True)
    ))
    config = next((c for c in configs if c.milestone == milestone), None)
    if not config:
        raise HTTPException(status_code=404, detail=f"Milestone config not found: {milestone.value}")
    refuse_if_changed(config, data.updated_at, config.label)

    if data.order_threshold is not None:
        order = list(CustomerMilestone)
        configs.sort(key=lambda c: order.index(c.milestone))
        try:
            refuse_out_of_order([
                (c.label, data.order_threshold if c is config else c.order_threshold) for c in configs
            ])
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))

    values = data.model_dump(exclude={"updated_at"}, exclude_none=True)
    # One of before that gives more stays until somebody changes what it gives
    if (gives := _gives(config, **values)) and gives != _gives(config):
        try:
            refuse_milestone_at_a_loss(*gives, _others(configs, config))
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))

    await save_settings(
        db, config, values, admin=admin, request=request,
        resource_type="customer_milestone_config", name=config.label, about={"milestone": milestone.value},
    )
    await db.commit()
    await db.refresh(config)

    # One that is off gives nothing to anybody.
    if config.retroactive and config.is_active:
        background_tasks.add_task(
            _retroactive_milestone_award, milestone, config.order_threshold,
            config.reward_type, config.reward_value,
        )

    return _response(config, configs)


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
                .where(Order.status == OrderStatus.COMPLETED, costs_enough())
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
                    # Each one on their own, and saved before the next: what fails takes nothing from the others, and nobody waits for all
                    async with db.begin_nested():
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
                            resource_name=await db.scalar(select(User.discord_username).where(User.id == user_id)),
                            details={
                                "milestone": milestone.value,
                                "threshold": order_threshold,
                                "reward_type": reward_type,
                                "reward_value": reward_value,
                                "trigger": "retroactive_award",
                            },
                        )
                    await db.commit()
                    awarded_count += 1
                except IntegrityError:
                    logger.debug("Milestone %s already awarded to user %s (concurrent award)", milestone.value, user_id)
                except Exception:
                    await db.rollback()
                    logger.exception("Milestone %s could not be given to user %s", milestone.value, user_id)

            logger.info("Retroactive milestone award complete: %s awarded to %d customers", milestone.value, awarded_count)
    except Exception:
        logger.exception("Retroactive milestone award failed for %s", milestone.value)
