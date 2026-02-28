"""Add flash_sale_updated and flash_sale_deleted to AuditAction enum

Revision ID: 012_flash_sale_audit_actions
Revises: 011_bundle_audit_actions
Create Date: 2026-02-28

Adds:
- 'flash_sale_updated' value to auditaction PostgreSQL enum type
- 'flash_sale_deleted' value to auditaction PostgreSQL enum type
"""
from alembic import op


revision = "012_flash_sale_audit_actions"
down_revision = "011_bundle_audit_actions"


def upgrade() -> None:
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'flash_sale_updated'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'flash_sale_deleted'")


def downgrade() -> None:
    # PostgreSQL does not support removing enum values.
    # The extra values are harmless if the migration is rolled back.
    pass
