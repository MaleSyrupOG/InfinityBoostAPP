"""Store what the leader of a team plays, who sent each invitation, whether it arrived in Discord and
whether the leader still has to be told there that its time ran out.

The leaders of before get the role of their roll. Nobody knows who sent the older invitations, nor how they ended.
"""
from alembic import op

revision = "058_team_invitations"
down_revision = "057_order_bundle"
branch_labels = None
depends_on = None

ADD_COLUMNS = """
    ALTER TABLE order_boosters
        ADD COLUMN game_role VARCHAR(10),
        ADD COLUMN invited_by_id UUID REFERENCES users (id) ON DELETE SET NULL,
        ADD COLUMN delivery VARCHAR(20),
        ADD COLUMN expiry_untold BOOLEAN NOT NULL DEFAULT false
"""
GIVE_ROLE_OF_THE_ROLL = """
    UPDATE order_boosters SET game_role = order_rolls.role
    FROM order_rolls
    WHERE order_boosters.role = 'LEAD'
        AND order_rolls.order_id = order_boosters.order_id
        AND order_rolls.booster_id = order_boosters.booster_id
"""
DROP_COLUMNS = """
    ALTER TABLE order_boosters
        DROP COLUMN game_role, DROP COLUMN invited_by_id, DROP COLUMN delivery, DROP COLUMN expiry_untold
"""


def upgrade():
    op.execute(ADD_COLUMNS)
    op.execute(GIVE_ROLE_OF_THE_ROLL)


def downgrade():
    op.execute(DROP_COLUMNS)
