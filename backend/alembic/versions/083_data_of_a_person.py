"""An account that was deleted, the part of the refund of a dispute that was balance, and the part of the reward for a friend that nobody got.

What was solved before gave back no balance, so it stays without it. Every reward until now was given to the two. Going back, a deleted account is not told apart from the others: it
has no name, no Discord ID and no history that says whose it was.
"""
from alembic import op

revision = "083_data_of_a_person"
down_revision = "082_booster_ranking"
branch_labels = None
depends_on = None

UPGRADE = (
    "ALTER TABLE users ADD COLUMN deleted_at TIMESTAMP",
    "ALTER TABLE disputes ADD COLUMN refund_balance INTEGER",
    "ALTER TABLE referrals ADD COLUMN reward_not_given INTEGER NOT NULL DEFAULT 0",
)
DOWNGRADE = (
    "ALTER TABLE referrals DROP COLUMN reward_not_given",
    "ALTER TABLE disputes DROP COLUMN refund_balance",
    "ALTER TABLE users DROP COLUMN deleted_at",
)


def upgrade():
    for statement in UPGRADE:
        op.execute(statement)


def downgrade():
    for statement in DOWNGRADE:
        op.execute(statement)
