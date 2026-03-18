"""Add loyalty_balance to users and loyalty_balance_used to orders.

Milestone gold bonuses are credited to User.loyalty_balance and can be
spent as a discount during order creation (similar to affiliate balance).

Revision ID: 043_loyalty_balance
Revises: 042_user_roles_jsonb
Create Date: 2026-03-18
"""
from alembic import op
import sqlalchemy as sa


revision = "043_loyalty_balance"
down_revision = "042_user_roles_jsonb"
branch_labels = None
depends_on = None


def _column_exists(table: str, column: str) -> bool:
    conn = op.get_bind()
    result = conn.execute(
        sa.text(
            "SELECT 1 FROM information_schema.columns "
            "WHERE table_name = :table AND column_name = :column"
        ),
        {"table": table, "column": column},
    )
    return result.scalar() is not None


def upgrade() -> None:
    if not _column_exists("users", "loyalty_balance"):
        op.add_column(
            "users",
            sa.Column("loyalty_balance", sa.BigInteger(), server_default="0", nullable=False),
        )

    if not _column_exists("orders", "loyalty_balance_used"):
        op.add_column(
            "orders",
            sa.Column("loyalty_balance_used", sa.BigInteger(), server_default="0", nullable=False),
        )


def downgrade() -> None:
    op.drop_column("orders", "loyalty_balance_used")
    op.drop_column("users", "loyalty_balance")
