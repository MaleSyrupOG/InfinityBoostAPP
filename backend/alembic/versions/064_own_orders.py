"""The reward for a friend is for the first completed order that the friend makes themselves.

An order that an advertiser books pays the advertiser for the customer. The codes that were used before this promised the
first completed order, whoever booked it: they are marked, and they keep it.
"""
from alembic import op

revision = "064_own_orders"
down_revision = "063_friend_reward"
branch_labels = None
depends_on = None

UPGRADE = (
    "ALTER TABLE referrals ADD COLUMN any_order BOOLEAN NOT NULL DEFAULT true",
    "ALTER TABLE referrals ALTER COLUMN any_order DROP DEFAULT",
)
# The version of before counts any order for every code. If it goes up again, all the codes that exist by then keep that.
DOWNGRADE = ("ALTER TABLE referrals DROP COLUMN any_order",)


def upgrade():
    for statement in UPGRADE:
        op.execute(statement)


def downgrade():
    for statement in DOWNGRADE:
        op.execute(statement)
