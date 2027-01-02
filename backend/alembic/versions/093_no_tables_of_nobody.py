"""Three tables that nothing writes go away: how many orders a service or a booster could take, and the messages of a dispute.

Each one goes if it is empty. One with rows stays with all of them, and the log says which: nothing of the app reads it, so somebody looks at what it
has and drops it by hand. What a row says of an account goes with that account when it is deleted, because the app does not look there any more.
Going back makes again the ones that went, empty, and leaves the others as they were.
"""
import logging

import sqlalchemy as sa
from alembic import context, op

revision = "093_no_tables_of_nobody"
down_revision = "092_no_gold_category"
branch_labels = None
depends_on = None

TABLES = ("booster_capacities", "dispute_messages", "service_capacities")
UPGRADE = (
    """
    DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM booster_capacities) THEN
            ALTER TABLE booster_capacities DROP CONSTRAINT booster_capacities_booster_id_fkey,
                ADD CONSTRAINT booster_capacities_booster_id_fkey FOREIGN KEY (booster_id) REFERENCES users (id) ON DELETE CASCADE;
        ELSE
            DROP TABLE booster_capacities;
        END IF;
    END $$
    """,
    """
    DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM dispute_messages) THEN
            ALTER TABLE dispute_messages DROP CONSTRAINT dispute_messages_author_id_fkey,
                ADD CONSTRAINT dispute_messages_author_id_fkey FOREIGN KEY (author_id) REFERENCES users (id) ON DELETE CASCADE;
        ELSE
            DROP TABLE dispute_messages;
        END IF;
    END $$
    """,
    """
    DO $$ BEGIN
        IF NOT EXISTS (SELECT 1 FROM service_capacities) THEN
            DROP TABLE service_capacities;
        END IF;
    END $$
    """,
)
DOWNGRADE = (
    """
    CREATE TABLE IF NOT EXISTS dispute_messages (
        id UUID PRIMARY KEY, dispute_id UUID NOT NULL REFERENCES disputes (id) ON DELETE CASCADE, author_id UUID NOT NULL REFERENCES users (id),
        message TEXT NOT NULL, is_internal BOOLEAN NOT NULL DEFAULT false, created_at TIMESTAMP NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_dispute_messages_dispute_id ON dispute_messages (dispute_id)",
    """
    CREATE TABLE IF NOT EXISTS service_capacities (
        id UUID PRIMARY KEY, service_id UUID NOT NULL UNIQUE REFERENCES services (id) ON DELETE CASCADE, max_daily_orders INTEGER,
        max_weekly_orders INTEGER, max_concurrent_orders INTEGER, current_daily INTEGER NOT NULL DEFAULT 0, current_weekly INTEGER NOT NULL DEFAULT 0,
        current_concurrent INTEGER NOT NULL DEFAULT 0, daily_reset_at TIMESTAMP, weekly_reset_at TIMESTAMP, updated_at TIMESTAMP NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS booster_capacities (
        id UUID PRIMARY KEY, booster_id UUID NOT NULL UNIQUE REFERENCES users (id), max_concurrent_orders INTEGER NOT NULL DEFAULT 5,
        max_daily_orders INTEGER, current_concurrent INTEGER NOT NULL DEFAULT 0, current_daily INTEGER NOT NULL DEFAULT 0, daily_reset_at TIMESTAMP,
        specialty_limits JSON, updated_at TIMESTAMP NOT NULL
    )
    """,
    # Of the ones that had stayed
    """
    ALTER TABLE booster_capacities DROP CONSTRAINT booster_capacities_booster_id_fkey,
        ADD CONSTRAINT booster_capacities_booster_id_fkey FOREIGN KEY (booster_id) REFERENCES users (id)
    """,
    """
    ALTER TABLE dispute_messages DROP CONSTRAINT dispute_messages_author_id_fkey,
        ADD CONSTRAINT dispute_messages_author_id_fkey FOREIGN KEY (author_id) REFERENCES users (id)
    """,
)


def upgrade():
    for statement in UPGRADE:
        op.execute(statement)
    if context.is_offline_mode():
        return
    for table in TABLES:
        if op.get_bind().scalar(sa.text("SELECT to_regclass(:name)"), {"name": table}):
            logging.getLogger("alembic.runtime.migration").warning(
                "The table %s has rows, so it stays. The app does not read it any more: look at what it has, and drop it by hand", table)


def downgrade():
    for statement in DOWNGRADE:
        op.execute(statement)
