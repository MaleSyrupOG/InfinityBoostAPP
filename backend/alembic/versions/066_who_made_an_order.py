"""The history of an order can say that an advertiser or a partner made it.

PostgreSQL does not let a new value be used in the transaction that adds it: 067 uses them.
"""
from alembic import op

revision = "066_who_made_an_order"
down_revision = "065_gold_receivers"
branch_labels = None
depends_on = None


def upgrade():
    for who in ("advertiser", "partner"):
        op.execute(f"ALTER TYPE actortype ADD VALUE IF NOT EXISTS '{who}'")


def downgrade():
    """A value of an enum cannot be taken off. 067 leaves no row with them, and nothing reads the type."""
