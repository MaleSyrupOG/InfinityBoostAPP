"""Add has_seen_walkthrough boolean column to users table.

Defaults to False so existing admins see the walkthrough on next login.

Revision ID: 041_admin_walkthrough
Revises: 040_admin_permissions
Create Date: 2026-03-17
"""
from alembic import op
import sqlalchemy as sa

revision = "041_admin_walkthrough"
down_revision = "040_admin_permissions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "has_seen_walkthrough",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "has_seen_walkthrough")
