"""The seasonal events go away: no page could make one, and what they promised was never given.

A database where somebody wrote one stops here and says so. Going back makes the four tables again, empty.
"""
from alembic import op

revision = "089_no_seasonal_events"
down_revision = "088_gold_of_64_bits"
branch_labels = None
depends_on = None

UPGRADE = (
    # The other three have nothing without one of these
    """
    DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM seasonal_events) THEN
            RAISE EXCEPTION 'Somebody wrote seasonal events here, and nothing shows them. Look at the table seasonal_events, and empty it '
                'before you update: what each one has goes with it';
        END IF;
    END $$
    """,
    "DROP TABLE event_reward_claims",
    "DROP TABLE event_rewards",
    "DROP TABLE event_special_services",
    "DROP TABLE seasonal_events",
)
DOWNGRADE = (
    """
    CREATE TABLE seasonal_events (
        id UUID PRIMARY KEY, name VARCHAR(100) NOT NULL, description TEXT NOT NULL, theme VARCHAR(50) NOT NULL, banner_image_url VARCHAR(500),
        theme_colors JSONB, starts_at TIMESTAMP NOT NULL, ends_at TIMESTAMP NOT NULL, global_discount_type VARCHAR(20), global_discount_value INTEGER,
        is_active BOOLEAN NOT NULL DEFAULT true, created_at TIMESTAMP NOT NULL, created_by UUID REFERENCES users (id)
    )
    """,
    """
    CREATE TABLE event_special_services (
        id UUID PRIMARY KEY, event_id UUID NOT NULL REFERENCES seasonal_events (id) ON DELETE CASCADE,
        service_id UUID NOT NULL REFERENCES services (id) ON DELETE CASCADE, special_discount INTEGER, sort_order INTEGER NOT NULL DEFAULT 0
    )
    """,
    "CREATE INDEX ix_event_special_services_event_id ON event_special_services (event_id)",
    "CREATE INDEX ix_event_special_services_service_id ON event_special_services (service_id)",
    """
    CREATE TABLE event_rewards (
        id UUID PRIMARY KEY, event_id UUID NOT NULL REFERENCES seasonal_events (id) ON DELETE CASCADE, name VARCHAR(100) NOT NULL,
        description TEXT NOT NULL, icon VARCHAR(10), trigger_type VARCHAR(50) NOT NULL, trigger_value INTEGER, reward_type VARCHAR(50) NOT NULL,
        reward_value INTEGER NOT NULL, max_claims INTEGER, total_max_claims INTEGER, times_claimed INTEGER NOT NULL DEFAULT 0,
        sort_order INTEGER NOT NULL DEFAULT 0
    )
    """,
    "CREATE INDEX ix_event_rewards_event_id ON event_rewards (event_id)",
    """
    CREATE TABLE event_reward_claims (
        id UUID PRIMARY KEY, event_reward_id UUID NOT NULL REFERENCES event_rewards (id) ON DELETE CASCADE, user_id UUID NOT NULL REFERENCES users (id),
        order_id UUID REFERENCES orders (id), claimed_at TIMESTAMP NOT NULL
    )
    """,
    "CREATE INDEX ix_event_reward_claims_event_reward_id ON event_reward_claims (event_reward_id)",
    "CREATE INDEX ix_event_reward_claims_user_id ON event_reward_claims (user_id)",
)


def upgrade():
    for statement in UPGRADE:
        op.execute(statement)


def downgrade():
    for statement in DOWNGRADE:
        op.execute(statement)
