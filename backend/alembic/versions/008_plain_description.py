"""Add plain_description column to services

Revision ID: 008_plain_description
Revises: 007_advertiser_tiers
Create Date: 2026-02-27

Adds:
- plain_description (TEXT, nullable) on services table for customer-facing jargon-free descriptions
"""
from alembic import op
import sqlalchemy as sa


revision = "008_plain_description"
down_revision = "007_advertiser_tiers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("services", sa.Column("plain_description", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("services", "plain_description")
