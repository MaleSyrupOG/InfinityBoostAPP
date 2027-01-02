"""What the booster wrote about one order is found without reading what was written about all of them.

The page of an order asks for it when it opens and each time that the booster writes.
"""
from alembic import op

revision = "096_index_of_the_progress"
down_revision = "095_indexes_of_what_is_asked"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE INDEX ix_order_progress_order_id ON order_progress (order_id)")


def downgrade():
    op.execute("DROP INDEX ix_order_progress_order_id")
