"""Track a single customer-confirmed refund on the cancelled order."""
from alembic import op
import sqlalchemy as sa

revision = "050_order_refund"
down_revision = "049_enum_labels"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("orders", sa.Column("refund_amount", sa.BigInteger(), nullable=True))
    for name in ("refund_sent_at", "refund_expires_at", "refund_confirmed_at"):
        op.add_column("orders", sa.Column(name, sa.DateTime(), nullable=True))
    op.add_column("orders", sa.Column("refund_code_digest", sa.String(64), nullable=True))


def downgrade():
    for name in ("refund_code_digest", "refund_confirmed_at", "refund_expires_at",
                 "refund_sent_at", "refund_amount"):
        op.drop_column("orders", name)
