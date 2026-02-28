"""Add service_disabled and service_enabled to AuditAction enum

Revision ID: 010_service_audit_actions
Revises: 009_review_booster_index
Create Date: 2026-02-28

Adds:
- 'service_disabled' value to auditaction PostgreSQL enum type
- 'service_enabled' value to auditaction PostgreSQL enum type
"""
from alembic import op


revision = "010_service_audit_actions"
down_revision = "009_review_booster_index"


def upgrade() -> None:
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'service_disabled'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'service_enabled'")


def downgrade() -> None:
    # PostgreSQL does not support removing enum values.
    # The extra values are harmless if the migration is rolled back.
    pass
