"""Remember which screenshots of an order Discord has to show, and where it showed them.

The bot sends each new one once, and deletes its message when the screenshot is deleted on the web. The ones of before
are not sent: they are not due.
"""
from alembic import op

revision = "061_screenshots_in_discord"
down_revision = "060_team_reviews"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE order_screenshots
            ADD COLUMN discord_due BOOLEAN NOT NULL DEFAULT false,
            ADD COLUMN discord_channel_id VARCHAR(50),
            ADD COLUMN discord_message_id VARCHAR(50),
            ADD COLUMN deleted_at TIMESTAMP
    """)


def downgrade():
    # Deleted already: only their message in Discord was left.
    op.execute("DELETE FROM order_screenshots WHERE deleted_at IS NOT NULL")
    op.execute("""
        ALTER TABLE order_screenshots
            DROP COLUMN discord_due, DROP COLUMN discord_channel_id,
            DROP COLUMN discord_message_id, DROP COLUMN deleted_at
    """)
