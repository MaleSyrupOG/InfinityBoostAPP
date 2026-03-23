"""Create order_number_seq for atomic order number generation.

Revision ID: 047_order_number_seq
Revises: 046_api_partners
"""
from alembic import op
import sqlalchemy as sa

revision = '047_order_number_seq'
down_revision = '046_api_partners'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Seed the sequence from the current maximum order number so existing
    # numbers are never reused.  The SUBSTRING(... FROM 5) strips the
    # "WOW-" prefix, leaving the numeric part.
    op.execute(sa.text("""
        DO $$
        DECLARE
            max_num INT;
        BEGIN
            SELECT COALESCE(
                MAX(CAST(SUBSTRING(order_number FROM 5) AS INTEGER)), 0
            ) INTO max_num FROM orders;
            EXECUTE format(
                'CREATE SEQUENCE order_number_seq START WITH %s INCREMENT BY 1',
                max_num + 1
            );
        END $$;
    """))


def downgrade() -> None:
    op.execute(sa.text("DROP SEQUENCE IF EXISTS order_number_seq"))
