"""Add reorder_from_id FK column to orders table

Revision ID: 019_one_click_reorder
Revises: 018_order_edge_cases
Create Date: 2026-03-02

Adds:
- 'reorder_from_id' nullable UUID FK column to orders (self-referential)
- Index 'ix_orders_reorder_from_id' for efficient lookups
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "019_one_click_reorder"
down_revision = "018_order_edge_cases"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "orders",
        sa.Column(
            "reorder_from_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("orders.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_orders_reorder_from_id", "orders", ["reorder_from_id"])


def downgrade() -> None:
    op.drop_index("ix_orders_reorder_from_id", table_name="orders")
    op.drop_column("orders", "reorder_from_id")
