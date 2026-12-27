"""Store the role somebody rolls with. The rolls made before have none.

Discord asked for it and the API ignored it; the web did not ask.
"""
from alembic import op

revision = "054_order_roll_role"
down_revision = "053_scheduled_payment_due_at"
branch_labels = None
depends_on = None

ADD_ROLE = "ALTER TABLE order_rolls ADD COLUMN role VARCHAR(10)"
DROP_ROLE = "ALTER TABLE order_rolls DROP COLUMN role"


def upgrade():
    op.execute(ADD_ROLE)


def downgrade():
    op.execute(DROP_ROLE)
