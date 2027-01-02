"""Whom a payout with a code paid, in the ledger: it only said "Booster Payout".

It names the place of the booster in its notes, so it is known also of the ones of a team. The others stay without it: one by hand is of
the booster of its order, and nobody guesses the rest. Going back changes nothing: the column is of before, and it can be empty.
"""
from alembic import op

revision = "086_whom_each_payout_paid"
down_revision = "085_no_booster_shifts"
branch_labels = None
depends_on = None

UPGRADE = """
UPDATE transactions SET booster_id = order_boosters.booster_id FROM order_boosters
WHERE transactions.type = 'PAYOUT' AND transactions.booster_id IS NULL AND order_boosters.order_id = transactions.order_id
  AND transactions.notes LIKE 'Booster payout % / participation %'
  AND order_boosters.id::text = split_part(transactions.notes, ' / participation ', 2)
"""


def upgrade():
    op.execute(UPGRADE)


def downgrade():
    pass
