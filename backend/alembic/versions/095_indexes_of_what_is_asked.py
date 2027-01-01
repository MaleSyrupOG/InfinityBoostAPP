"""The lines of the Audit Log about one thing, and the notices of one person, are found without reading the whole table.

Each roll for an order asks who changed its price or its team, while the others wait for that order, and so do the pay of a raid run and the
reminders. And the bell of every page that is open asks each half minute how many notices its person has not read.
"""
from alembic import op

revision = "095_indexes_of_what_is_asked"
down_revision = "094_names_of_the_audit_log"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE INDEX ix_audit_logs_resource_id ON audit_logs (resource_id)")
    op.execute("CREATE INDEX ix_notifications_user_id ON notifications (user_id)")


def downgrade():
    op.execute("DROP INDEX ix_notifications_user_id")
    op.execute("DROP INDEX ix_audit_logs_resource_id")
