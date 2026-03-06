"""Add optional payment alt character columns to booster_characters

Revision ID: 022_payment_alt
Revises: 021_booster_chars
Create Date: 2026-03-06

Adds:
- payment_character_name (nullable) for gold payout targeting
- payment_character_realm (nullable) for gold payout targeting
If NULL, payouts go to the main verified character.
"""

from alembic import op
import sqlalchemy as sa

revision = "022_payment_alt"
down_revision = "021_booster_chars"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "booster_characters",
        sa.Column("payment_character_name", sa.String(50), nullable=True),
    )
    op.add_column(
        "booster_characters",
        sa.Column("payment_character_realm", sa.String(100), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("booster_characters", "payment_character_realm")
    op.drop_column("booster_characters", "payment_character_name")
