"""payment_status column on order_boosters

Revision ID: 004_payment_status
Revises: 003_recruitment
Create Date: 2026-02-05

Adds:
- orderboosterpaymentstatus enum type ('UNPAID', 'PAID')
- payment_status column to order_boosters (NOT NULL, server_default='UNPAID')
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "004_payment_status"
down_revision: Union[str, None] = "003_recruitment"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create the enum type first
    payment_status_enum = sa.Enum(
        "UNPAID", "PAID", name="orderboosterpaymentstatus"
    )
    payment_status_enum.create(op.get_bind(), checkfirst=True)

    # Add payment_status column with server default
    op.add_column("order_boosters", sa.Column(
        "payment_status",
        payment_status_enum,
        nullable=False,
        server_default="UNPAID",
    ))


def downgrade() -> None:
    op.drop_column("order_boosters", "payment_status")

    # Drop the enum type
    sa.Enum(name="orderboosterpaymentstatus").drop(
        op.get_bind(), checkfirst=True
    )
