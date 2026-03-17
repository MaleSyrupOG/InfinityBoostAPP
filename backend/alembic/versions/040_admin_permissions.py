"""Add admin_permissions JSONB column to users table.

Backfills existing admin users with ["*"] (superadmin) so nothing breaks.
New admins created after this migration get null (no access until configured).

Revision ID: 040_admin_permissions
Revises: 039_audit_action_varchar
Create Date: 2026-03-17
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "040_admin_permissions"
down_revision = "039_audit_action_varchar"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("admin_permissions", JSONB(), nullable=True))
    # Backfill existing admins with superadmin access
    op.execute(
        "UPDATE users SET admin_permissions = '[\"*\"]'::jsonb WHERE role = 'admin'"
    )


def downgrade() -> None:
    op.drop_column("users", "admin_permissions")
