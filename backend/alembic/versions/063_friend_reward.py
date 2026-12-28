"""The reward for bringing a friend: 10% of their first completed order for each of the two, up to 50,000g.

An admin changes both numbers in Rates & Rewards, and each code that somebody uses keeps the ones of that day. The rows of
before promised 50,000g and nothing paid them: they keep it as the most they can get, with the 10%.
"""
from alembic import op

revision = "063_friend_reward"
down_revision = "062_advertiser_rates"
branch_labels = None
depends_on = None

UPGRADE = (
    """
    CREATE TABLE referral_reward_config (
        id UUID PRIMARY KEY,
        rate_bp INTEGER NOT NULL,
        max_gold INTEGER NOT NULL,
        is_active BOOLEAN NOT NULL,
        updated_at TIMESTAMP NOT NULL
    )
    """,
    """
    INSERT INTO referral_reward_config (id, rate_bp, max_gold, is_active, updated_at)
    VALUES (gen_random_uuid(), 1000, 50000, true, timezone('utc', now()))
    """,
    """
    ALTER TABLE referrals
        ADD COLUMN reward_rate_bp INTEGER NOT NULL DEFAULT 1000,
        ADD COLUMN reward_limit INTEGER NOT NULL DEFAULT 50000,
        ADD COLUMN reward_order_id UUID REFERENCES orders (id)
    """,
    # From now on it is what each of them got.
    "UPDATE referrals SET reward_limit = reward_amount, reward_amount = 0 WHERE NOT reward_claimed AND reward_amount > 0",
    "ALTER TABLE referrals ALTER COLUMN reward_rate_bp DROP DEFAULT, ALTER COLUMN reward_limit DROP DEFAULT",
    "ALTER TYPE notificationtype ADD VALUE IF NOT EXISTS 'REFERRAL_REWARD'",
)
DOWNGRADE = (
    "UPDATE referrals SET reward_amount = reward_limit WHERE NOT reward_claimed",
    "ALTER TABLE referrals DROP COLUMN reward_rate_bp, DROP COLUMN reward_limit, DROP COLUMN reward_order_id",
    "DROP TABLE referral_reward_config",
    # The version of before cannot read a notice of a kind that it does not know. PostgreSQL keeps the label.
    "DELETE FROM notifications WHERE type::text = 'REFERRAL_REWARD'",
)


def upgrade():
    for statement in UPGRADE:
        op.execute(statement)


def downgrade():
    for statement in DOWNGRADE:
        op.execute(statement)
