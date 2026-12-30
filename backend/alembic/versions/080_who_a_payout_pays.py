"""Whom a payout by hand pays, if its order names no booster.

What is in the ledger already does not say it, and nobody guesses it. Going back, the payouts stay without it.
"""
from alembic import op

revision = "080_who_a_payout_pays"
down_revision = "079_raid_night"
branch_labels = None
depends_on = None

UPGRADE = "ALTER TABLE transactions ADD COLUMN booster_id UUID REFERENCES users (id)"
DOWNGRADE = "ALTER TABLE transactions DROP COLUMN booster_id"


def upgrade():
    op.execute(UPGRADE)


def downgrade():
    op.execute(DOWNGRADE)
