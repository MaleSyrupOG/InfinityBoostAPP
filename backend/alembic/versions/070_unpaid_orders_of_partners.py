"""How many orders of a partner can wait for their payment at once.

Each one has a ticket in Discord, whose category takes 50. The partners of before get 20, like a new one: the owner changes it
in Partners.
"""
from alembic import op

revision = "070_unpaid_orders_of_partners"
down_revision = "069_first_step_of_partners"
branch_labels = None
depends_on = None

ADD_IT = "ALTER TABLE api_partners ADD COLUMN max_unpaid_orders INTEGER NOT NULL DEFAULT 20"


def upgrade():
    op.execute(ADD_IT)


def downgrade():
    op.drop_column("api_partners", "max_unpaid_orders")
