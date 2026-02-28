"""Add bundle_updated and bundle_deleted to AuditAction enum

Revision ID: 011_bundle_audit_actions
Revises: 010_service_audit_actions
Create Date: 2026-02-28

Adds:
- 'bundle_updated' value to auditaction PostgreSQL enum type
- 'bundle_deleted' value to auditaction PostgreSQL enum type
"""
from alembic import op


revision = "011_bundle_audit_actions"
down_revision = "010_service_audit_actions"


def upgrade() -> None:
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'bundle_updated'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'bundle_deleted'")


def downgrade() -> None:
    # PostgreSQL does not support removing enum values.
    # The extra values are harmless if the migration is rolled back.
    pass
