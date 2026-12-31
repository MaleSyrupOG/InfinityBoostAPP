"""Since when a review is hidden, and which admin hid it.

Going back, a hidden one is as one that its customer left private: what an admin took out of the website does not come back by itself.
"""
from alembic import op

revision = "090_hidden_reviews"
down_revision = "089_no_seasonal_events"
branch_labels = None
depends_on = None

UPGRADE = ("ALTER TABLE reviews ADD COLUMN hidden_at TIMESTAMP, ADD COLUMN hidden_by_id UUID REFERENCES users (id)",)
DOWNGRADE = (
    "UPDATE reviews SET is_public = false WHERE hidden_at IS NOT NULL",
    "ALTER TABLE reviews DROP COLUMN hidden_by_id, DROP COLUMN hidden_at",
)


def upgrade():
    for statement in UPGRADE:
        op.execute(statement)


def downgrade():
    for statement in DOWNGRADE:
        op.execute(statement)
