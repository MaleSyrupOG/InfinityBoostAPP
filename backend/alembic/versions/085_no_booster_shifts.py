"""The shifts of the boosters go away: no page could make one, and nothing read them.

A database where somebody wrote one stops here and says so. Going back makes the two tables again, empty.
"""
from alembic import op

revision = "085_no_booster_shifts"
down_revision = "084_raid_faction"
branch_labels = None
depends_on = None

UPGRADE = (
    """
    DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM booster_shifts) OR EXISTS (SELECT 1 FROM shift_templates) THEN
            RAISE EXCEPTION 'Somebody wrote shifts here, and nothing reads them. Look at the tables booster_shifts and shift_templates, and '
                'empty them before you update';
        END IF;
    END $$
    """,
    "DROP TABLE shift_templates",
    "DROP TABLE booster_shifts",
    "DROP TYPE shiftstatus",
)
DOWNGRADE = (
    "CREATE TYPE shiftstatus AS ENUM ('AVAILABLE', 'BOOKED', 'COMPLETED', 'CANCELLED')",
    """
    CREATE TABLE booster_shifts (
        id UUID PRIMARY KEY, booster_id UUID NOT NULL REFERENCES users (id), start_time TIMESTAMP NOT NULL, end_time TIMESTAMP NOT NULL,
        status shiftstatus NOT NULL, specialties JSON NOT NULL, max_orders INTEGER NOT NULL DEFAULT 3, orders_taken INTEGER NOT NULL DEFAULT 0,
        notes TEXT, created_at TIMESTAMP NOT NULL, updated_at TIMESTAMP NOT NULL
    )
    """,
    "CREATE INDEX ix_booster_shifts_booster_id ON booster_shifts (booster_id)",
    "CREATE INDEX ix_booster_shifts_start_time ON booster_shifts (start_time)",
    """
    CREATE TABLE shift_templates (
        id UUID PRIMARY KEY, booster_id UUID NOT NULL REFERENCES users (id), name VARCHAR(100) NOT NULL, days_of_week JSON NOT NULL,
        start_hour INTEGER NOT NULL, end_hour INTEGER NOT NULL, specialties JSON NOT NULL, max_orders INTEGER NOT NULL DEFAULT 3,
        is_active BOOLEAN NOT NULL DEFAULT true, created_at TIMESTAMP NOT NULL
    )
    """,
    "CREATE INDEX ix_shift_templates_booster_id ON shift_templates (booster_id)",
)


def upgrade():
    for statement in UPGRADE:
        op.execute(statement)


def downgrade():
    for statement in DOWNGRADE:
        op.execute(statement)
