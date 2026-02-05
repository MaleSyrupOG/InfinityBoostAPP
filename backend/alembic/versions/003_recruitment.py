"""recruitment columns -- invitation expiry on order_boosters, timeout config on services

Revision ID: 003_recruitment
Revises: 002_multi_booster
Create Date: 2026-02-05

Adds:
- invitation_expires_at (DateTime, nullable) to order_boosters for timed invitation expiry
- invitation_timeout_minutes (Integer, nullable) to services for per-service expiry config
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "003_recruitment"
down_revision: Union[str, None] = "002_multi_booster"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add invitation expiry to order_boosters
    op.add_column("order_boosters", sa.Column(
        "invitation_expires_at", sa.DateTime(), nullable=True
    ))

    # Add per-service invitation timeout configuration
    op.add_column("services", sa.Column(
        "invitation_timeout_minutes", sa.Integer(), nullable=True
    ))


def downgrade() -> None:
    op.drop_column("services", "invitation_timeout_minutes")
    op.drop_column("order_boosters", "invitation_expires_at")
