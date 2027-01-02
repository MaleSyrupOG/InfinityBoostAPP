"""What an affiliate owes: the part of a commission that was taken back after they had spent it. Their next commissions pay it.

Nobody owes anything when it begins. Going back, what is still owed is forgotten.
"""
from alembic import op

revision = "091_affiliate_debt"
down_revision = "090_hidden_reviews"
branch_labels = None
depends_on = None

UPGRADE = ("ALTER TABLE affiliates ADD COLUMN owes BIGINT NOT NULL DEFAULT 0",)
DOWNGRADE = ("ALTER TABLE affiliates DROP COLUMN owes",)


def upgrade():
    for statement in UPGRADE:
        op.execute(statement)


def downgrade():
    for statement in DOWNGRADE:
        op.execute(statement)
