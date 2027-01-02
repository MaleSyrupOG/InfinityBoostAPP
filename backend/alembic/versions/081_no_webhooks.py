"""The webhooks that an admin wrote for other platforms go away: nothing ever sent them an order, a payment or a dispute.

A database where somebody wrote one stops here and says so. Going back makes the two tables again, empty.
"""
from alembic import op

revision = "081_no_webhooks"
down_revision = "080_who_a_payout_pays"
branch_labels = None
depends_on = None

UPGRADE = (
    """
    DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM webhooks) OR EXISTS (SELECT 1 FROM webhook_deliveries) THEN
            RAISE EXCEPTION 'Somebody wrote webhooks here, and nothing sends them. Look at the tables webhooks and webhook_deliveries, and '
                'empty them before you update';
        END IF;
    END $$
    """,
    "DROP TABLE webhook_deliveries",
    "DROP TABLE webhooks",
    "DROP TYPE webhookdeliverystatus",
    "DROP TYPE webhookeventtype",
)
DOWNGRADE = (
    """
    CREATE TYPE webhookeventtype AS ENUM (
        'order.created', 'order.confirmed', 'order.assigned', 'order.in_progress', 'order.completed', 'order.cancelled',
        'payment.received', 'payment.refund', 'dispute.created', 'dispute.resolved', 'booster.approved', 'customer.registered'
    )
    """,
    "CREATE TYPE webhookdeliverystatus AS ENUM ('PENDING', 'SUCCESS', 'FAILED', 'RETRYING')",
    """
    CREATE TABLE webhooks (
        id UUID PRIMARY KEY, name VARCHAR(100) NOT NULL, url VARCHAR(500) NOT NULL, secret VARCHAR(100), events JSON,
        is_active BOOLEAN DEFAULT true, description TEXT, created_by UUID REFERENCES users (id), created_at TIMESTAMP, updated_at TIMESTAMP,
        last_triggered_at TIMESTAMP, last_success_at TIMESTAMP, last_failure_at TIMESTAMP, failure_count INTEGER DEFAULT 0
    )
    """,
    """
    CREATE TABLE webhook_deliveries (
        id UUID PRIMARY KEY, webhook_id UUID NOT NULL REFERENCES webhooks (id) ON DELETE CASCADE, event_type VARCHAR(50) NOT NULL,
        payload JSON NOT NULL, status webhookdeliverystatus, response_status INTEGER, response_body TEXT, error_message TEXT,
        attempt_count INTEGER DEFAULT 0, next_retry_at TIMESTAMP, created_at TIMESTAMP, delivered_at TIMESTAMP
    )
    """,
)


def upgrade():
    for statement in UPGRADE:
        op.execute(statement)


def downgrade():
    for statement in DOWNGRADE:
        op.execute(statement)
