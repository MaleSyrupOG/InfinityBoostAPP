"""Store the sale an order was bought with, to give its use back if the order is cancelled.

The orders made before have none: which sale they used was only written in the audit log, by name.
"""
from alembic import op

revision = "055_order_flash_sale"
down_revision = "054_order_roll_role"
branch_labels = None
depends_on = None

ADD_SALE = "ALTER TABLE orders ADD COLUMN flash_sale_id UUID REFERENCES flash_sales (id) ON DELETE SET NULL"
DROP_SALE = "ALTER TABLE orders DROP COLUMN flash_sale_id"


def upgrade():
    op.execute(ADD_SALE)


def downgrade():
    op.execute(DROP_SALE)
