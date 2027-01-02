"""Which faction the run of a raid takes, and the one of the character of each booster.

Every run that there is takes both, as until now. Nobody has said the faction of their character yet: they say it when they write it. Going
back, a run of only one takes both again.
"""
from alembic import op

revision = "084_raid_faction"
down_revision = "083_data_of_a_person"
branch_labels = None
depends_on = None

UPGRADE = (
    "ALTER TABLE raid_runs ADD COLUMN faction VARCHAR(10) NOT NULL DEFAULT 'both', "
    "ADD CONSTRAINT ck_raid_runs_faction CHECK (faction IN ('both', 'alliance', 'horde'))",
    "ALTER TABLE raid_signups ADD COLUMN faction faction",
)
DOWNGRADE = (
    "ALTER TABLE raid_signups DROP COLUMN faction",
    "ALTER TABLE raid_runs DROP COLUMN faction",
)


def upgrade():
    for statement in UPGRADE:
        op.execute(statement)


def downgrade():
    for statement in DOWNGRADE:
        op.execute(statement)
