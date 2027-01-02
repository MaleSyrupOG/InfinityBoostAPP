"""Every line of the Audit Log names what it is about: the number of its order, or whom a payout or a milestone is of.

The reminders of a review, the payouts of the boosters and the milestones were saved without it. Some of them said it in their details, and the
page shows, searches and opens a line by its name. An order that is not there any more gives the number that the line has in its details.
Going back leaves the names: they are true, and nothing tells them apart from the ones that the app wrote.
"""
from alembic import op

revision = "094_names_of_the_audit_log"
down_revision = "093_no_tables_of_nobody"
branch_labels = None
depends_on = None

UPGRADE = (
    """
    UPDATE audit_logs SET resource_name = orders.order_number FROM orders
    WHERE audit_logs.resource_type = 'order' AND audit_logs.resource_name IS NULL AND audit_logs.resource_id = orders.id::text
    """,
    """
    UPDATE audit_logs SET resource_name = details ->> 'order_number'
    WHERE resource_type = 'order' AND resource_name IS NULL AND details ->> 'order_number' IS NOT NULL
    """,
    """
    UPDATE audit_logs SET resource_name = users.discord_username FROM booster_payments JOIN users ON users.id = booster_payments.booster_id
    WHERE audit_logs.resource_type = 'booster_payment' AND audit_logs.resource_name IS NULL AND audit_logs.resource_id = booster_payments.id::text
    """,
    """
    UPDATE audit_logs SET resource_name = users.discord_username FROM users
    WHERE audit_logs.resource_type = 'user' AND audit_logs.resource_name IS NULL AND audit_logs.resource_id = users.id::text
    """,
)


def upgrade():
    for statement in UPGRADE:
        op.execute(statement)


def downgrade():
    pass
