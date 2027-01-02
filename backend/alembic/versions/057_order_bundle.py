"""Store the bundle an order was bought as, to give its purchase back if the order is cancelled.

The orders made before have none: it was only written in their notes, by name, and in the audit log.
"""
from alembic import op

revision = "057_order_bundle"
down_revision = "056_team_size_limits"
branch_labels = None
depends_on = None

ADD_BUNDLE = "ALTER TABLE orders ADD COLUMN bundle_id UUID REFERENCES bundles (id) ON DELETE SET NULL"
DROP_BUNDLE = "ALTER TABLE orders DROP COLUMN bundle_id"


def upgrade():
    op.execute(ADD_BUNDLE)


def downgrade():
    op.execute(DROP_BUNDLE)
