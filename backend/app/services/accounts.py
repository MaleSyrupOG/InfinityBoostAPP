"""When an account can be deleted: nothing of the database names it any more, but for what goes with it.

Every table that points at an account is in one of the three lists (tests/test_removing_people.py goes through them), so none
of them ends in an error of the database.
"""
from sqlalchemy import exists, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import Base
from app.models.user import User

ORDERS = "Cannot delete user with order history. Ban them instead."


def _who(has: str) -> str:
    return f"Cannot delete a user {has}. Ban them instead."


# Why somebody is not deleted, by the column that names them. The first one that is true is what the admin reads.
KEEPS = {
    "orders.customer_id": ORDERS,
    "orders.booster_id": ORDERS,
    "orders.advertiser_id": "Cannot delete an advertiser who booked orders: they would lose their commission. Ban them instead.",
    "order_boosters.booster_id": ORDERS,
    "orders.roll_winner_id": ORDERS,
    "order_rolls.booster_id": ORDERS,
    # The other one keeps what they were promised, and it says who brought whom.
    "referrals.referrer_id": _who("who brought a friend or used the code of one"),
    "referrals.referred_id": _who("who brought a friend or used the code of one"),
    "affiliates.user_id": _who("who is an affiliate"),
    "affiliate_referrals.referred_user_id": _who("who came with the code of an affiliate"),
    "booster_payments.booster_id": _who("who has payouts"),
    "booster_payments.admin_id": _who("who made payouts"),
    "advertiser_payments.advertiser_id": _who("who has payouts"),
    "advertiser_payments.admin_id": _who("who made payouts"),
    "transactions.confirmed_by": _who("who wrote down payments"),
    "transactions.booster_id": _who("who has payouts"),
    "order_transition_history.actor_id": _who("who changed orders"),
    "order_progress.booster_id": ORDERS,
    "order_screenshots.booster_id": ORDERS,
    "reviews.customer_id": _who("who wrote reviews"),
    "reviews.booster_id": _who("who has reviews"),
    "disputes.customer_id": _who("who is in a dispute"),
    "disputes.booster_id": _who("who is in a dispute"),
    "disputes.assigned_to": _who("who looks at a dispute"),
    "dispute_messages.author_id": _who("who is in a dispute"),
    "dispute_evidence.uploaded_by": _who("who is in a dispute"),
    "booster_applications.reviewed_by": _who("who answered applications"),
    "advertiser_applications.reviewed_by": _who("who answered applications"),
    "tier_histories.user_id": _who("whose tier changed"),
    "tier_histories.triggered_by_id": _who("who changed tiers"),
    "customer_tier_histories.user_id": _who("whose tier changed"),
    "customer_tier_histories.triggered_by_id": _who("who changed tiers"),
    "customer_milestone_achievements.user_id": _who("who reached milestones"),
    "event_reward_claims.user_id": _who("who got the reward of an event"),
    "booster_shifts.booster_id": _who("who has shifts"),
    "shift_templates.booster_id": _who("who has shifts"),
    "booster_capacities.booster_id": _who("who has a limit of orders of their own"),
    "saved_characters.user_id": _who("who has saved characters"),
    "order_favorites.user_id": _who("who has saved orders"),
    "auto_assign_config.updated_by": _who("who changed the settings"),
    "flash_sales.created_by": _who("who made sales"),
    "seasonal_events.created_by": _who("who made events"),
    "raid_signups.booster_id": _who("who signed up for raid runs"),
    "raid_signups.decided_by_id": _who("who answered boosters of raid runs"),
    "raid_runs.leader_id": _who("who leads raid runs"),
    "raid_runs.created_by_id": _who("who scheduled raid runs"),
}
# What is only theirs, and the models delete with them.
GOES_WITH_THEM = ("notifications.user_id", "push_subscriptions.user_id")
# The audit log has the name of whoever did each thing written next to it. Everybody who has signed in is in it.
STAYS_WITHOUT_THEM = ("audit_logs.user_id",)


def _column(name: str):
    table, _, column = name.partition(".")
    return Base.metadata.tables[table].c[column]


async def why_kept(db: AsyncSession, user: User) -> str | None:
    """Why this account cannot be deleted, or None."""
    names = list(KEEPS)
    found = (await db.execute(select(*(exists().where(_column(name) == user.id) for name in names)))).one()
    return next((KEEPS[name] for name, is_there in zip(names, found) if is_there), None)


async def delete_account(db: AsyncSession, user: User) -> None:
    """The caller has asked why_kept, and commits."""
    for name in STAYS_WITHOUT_THEM:
        column = _column(name)
        await db.execute(update(column.table).where(column == user.id).values({column.name: None}))
    await db.delete(user)
