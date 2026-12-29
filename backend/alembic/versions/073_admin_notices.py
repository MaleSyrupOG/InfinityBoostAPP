"""The page that a notice of the bell opens, and the hour of a scheduled order that the admins were told about.

The notices that there are open their order, as before. An order whose hour came with nobody to receive its gold is told once, also
if that was before this.
"""
import sqlalchemy as sa
from alembic import op

revision = "073_admin_notices"
down_revision = "072_raid_runs"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("notifications", sa.Column("url", sa.String(200), nullable=True))
    op.add_column("orders", sa.Column("missed_hour_told", sa.DateTime(), nullable=True))


def downgrade():
    op.drop_column("orders", "missed_hour_told")
    op.drop_column("notifications", "url")
