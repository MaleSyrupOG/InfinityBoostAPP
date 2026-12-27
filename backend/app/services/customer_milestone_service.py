"""Customer milestone evaluation and reward service.

All functions use db.flush() only — the caller owns the commit.
Milestones are based on lifetime completed order count thresholds.
Each milestone can only be achieved once per customer.
"""

import logging
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

from app.models.marketing import (
    CustomerMilestone,
    CustomerMilestoneConfig,
    CustomerMilestoneAchievement,
    normalize_milestone,
    _utc_now_naive,
)
from app.models.user import User
from app.models.audit import AuditAction
from app.services.audit_service import log_audit_event


async def get_active_milestone_configs(db: AsyncSession) -> list[CustomerMilestoneConfig]:
    """Return all active milestone configs ordered by order_threshold ascending."""
    result = await db.execute(
        select(CustomerMilestoneConfig)
        .where(CustomerMilestoneConfig.is_active.is_(True))
        .order_by(CustomerMilestoneConfig.order_threshold)
    )
    return list(result.scalars().all())


async def get_customer_achievements(
    db: AsyncSession, user_id: UUID
) -> list[CustomerMilestoneAchievement]:
    """Return all milestone achievements for a customer, most recent first."""
    result = await db.execute(
        select(CustomerMilestoneAchievement)
        .where(CustomerMilestoneAchievement.user_id == user_id)
        .order_by(CustomerMilestoneAchievement.achieved_at.desc())
    )
    return list(result.scalars().all())


async def check_and_award_milestones(
    db: AsyncSession,
    user_id: UUID,
    completed_count: int,
    order_id: UUID | None = None,
) -> list[CustomerMilestoneAchievement]:
    """Check and award any milestones the customer qualifies for.

    For each active milestone config where order_threshold <= completed_count,
    creates an achievement record if one doesn't already exist for (user_id, milestone).
    Returns list of newly achieved milestones (can be multiple if customer jumps thresholds).
    Uses db.flush() only.
    """
    configs = await get_active_milestone_configs(db)
    existing_result = await db.execute(
        select(CustomerMilestoneAchievement.milestone)
        .where(CustomerMilestoneAchievement.user_id == user_id)
    )
    existing_milestones = {row[0] if isinstance(row[0], CustomerMilestone) else CustomerMilestone(row[0]) for row in existing_result.all()}

    new_achievements: list[CustomerMilestoneAchievement] = []
    for config in configs:
        milestone = config.milestone if isinstance(config.milestone, CustomerMilestone) else CustomerMilestone(config.milestone)
        if config.order_threshold > completed_count:
            continue
        if milestone in existing_milestones:
            continue

        achievement = CustomerMilestoneAchievement(
            user_id=user_id,
            milestone=milestone,
            order_id=order_id,
            reward_type=config.reward_type,
            reward_value=config.reward_value,
            reward_applied=False,
            achieved_at=_utc_now_naive(),
        )
        try:
            async with db.begin_nested():
                db.add(achievement)
                await db.flush()
        except IntegrityError as exc:
            if "uq_user_milestone" not in str(exc.orig):
                raise
            # The savepoint preserves the order and all previous awards.
            logger.info("Milestone %s already awarded to user %s (concurrent)", milestone.value, user_id)
            continue

        await log_audit_event(
            db=db,
            action=AuditAction.MILESTONE_ACHIEVED,
            resource_type="user",
            resource_id=str(user_id),
            details={
                "milestone": milestone.value,
                "threshold": config.order_threshold,
                "reward_type": config.reward_type,
                "reward_value": config.reward_value,
            },
        )
        new_achievements.append(achievement)

    return new_achievements


async def apply_milestone_reward(
    db: AsyncSession, achievement: CustomerMilestoneAchievement
) -> None:
    """Apply the reward for a milestone achievement.

    For bonus_gold: credits reward_value to User.loyalty_balance.
    For recognition/discount_code: marks as applied with no gold change.
    Uses db.flush() only.
    """
    if achievement.reward_applied:
        return

    if achievement.reward_type == "bonus_gold" and achievement.reward_value:
        # Their orders take gold from this row: read it again and keep it until the reward is saved, because the
        # session can hold it from before one of them. key_share: see settle_cancellation.
        user = await db.scalar(
            select(User).where(User.id == achievement.user_id).with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        )
        if user:
            user.loyalty_balance = (user.loyalty_balance or 0) + achievement.reward_value

    achievement.reward_applied = True
    await db.flush()


def validate_milestone_configs(configs: list[dict]) -> None:
    """Validate milestone configs for monotonically increasing order_threshold.

    Raises ValueError if order_threshold is not strictly increasing
    in the caller's canonical milestone order.
    """
    for i in range(1, len(configs)):
        if configs[i]["order_threshold"] <= configs[i - 1]["order_threshold"]:
            raise ValueError(
                f"order_threshold must be strictly increasing across milestones. "
                f"Milestone at threshold {configs[i]['order_threshold']} "
                f"must be greater than {configs[i - 1]['order_threshold']}"
            )
