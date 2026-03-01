"""Add verification_code column to orders table

Revision ID: 013_order_verification_code
Revises: 012_flash_sale_audit_actions
Create Date: 2026-03-01

Adds:
- verification_code VARCHAR(20) NOT NULL UNIQUE column to orders table
- Index ix_orders_verification_code for fast lookups
- Populates existing orders with generated codes
"""
import secrets
import string

import sqlalchemy as sa
from alembic import op


revision = "013_order_verification_code"
down_revision = "012_flash_sale_audit_actions"


def _generate_code() -> str:
    """Generate a PAY-XXXXXX code (self-contained, no app imports)."""
    chars = string.ascii_uppercase + string.digits
    chars = chars.replace('O', '').replace('0', '').replace('I', '').replace('1', '').replace('L', '')
    code = ''.join(secrets.choice(chars) for _ in range(6))
    return f"PAY-{code}"


def upgrade() -> None:
    # 1. Add column as nullable first (to handle existing rows)
    op.add_column('orders', sa.Column('verification_code', sa.String(20), nullable=True))

    # 2. Populate existing rows with unique codes
    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT id FROM orders WHERE verification_code IS NULL")).fetchall()
    for row in rows:
        while True:
            code = _generate_code()
            exists = conn.execute(
                sa.text("SELECT 1 FROM orders WHERE verification_code = :code"),
                {"code": code}
            ).fetchone()
            if not exists:
                conn.execute(
                    sa.text("UPDATE orders SET verification_code = :code WHERE id = :id"),
                    {"code": code, "id": row[0]}
                )
                break

    # 3. Now make NOT NULL + add unique constraint + index
    op.alter_column('orders', 'verification_code', nullable=False)
    op.create_unique_constraint('uq_orders_verification_code', 'orders', ['verification_code'])
    op.create_index('ix_orders_verification_code', 'orders', ['verification_code'])


def downgrade() -> None:
    op.drop_index('ix_orders_verification_code', table_name='orders')
    op.drop_constraint('uq_orders_verification_code', 'orders', type_='unique')
    op.drop_column('orders', 'verification_code')
