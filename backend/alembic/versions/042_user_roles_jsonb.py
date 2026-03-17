"""Add roles JSONB column to users and backfill from existing role field.

Every user gets 'customer' as base role. Additional roles are additive:
  role='customer'    -> roles=['customer']
  role='booster'     -> roles=['customer','booster']
  role='advertiser'  -> roles=['customer','advertiser']
  role='admin'       -> roles=['customer','admin']

Revision ID: 042_user_roles_jsonb
Revises: 041_admin_walkthrough
Create Date: 2026-03-17
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "042_user_roles_jsonb"
down_revision = "041_admin_walkthrough"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("roles", JSONB, nullable=True))

    # Backfill from existing role column (using op.execute for async-safe migration)
    op.execute(sa.text("""
        UPDATE users SET roles = '["customer"]'::jsonb
        WHERE role = 'customer' OR role IS NULL
    """))
    op.execute(sa.text("""
        UPDATE users SET roles = '["customer","booster"]'::jsonb
        WHERE role = 'booster'
    """))
    op.execute(sa.text("""
        UPDATE users SET roles = '["customer","advertiser"]'::jsonb
        WHERE role = 'advertiser'
    """))
    op.execute(sa.text("""
        UPDATE users SET roles = '["customer","admin"]'::jsonb
        WHERE role = 'admin'
    """))


def downgrade() -> None:
    op.drop_column("users", "roles")
