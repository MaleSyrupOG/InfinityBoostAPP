"""Add booster_characters table for addon-Discord character linking

Revision ID: 021_booster_chars
Revises: 020_timeout_notify
Create Date: 2026-03-06

Adds:
- 'booster_characters' table: one verified WoW character per Discord user
  for addon-Discord integration (payout targeting, roster export, etc.)
- 'linkedby' enum type for tracking who created the link (self or admin)
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "021_booster_chars"
down_revision = "020_timeout_notify"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Use create_type=False since we create it manually with checkfirst
    conn = op.get_bind()
    conn.execute(sa.text(
        "DO $$ BEGIN "
        "CREATE TYPE linkedby AS ENUM ('self', 'admin'); "
        "EXCEPTION WHEN duplicate_object THEN NULL; "
        "END $$"
    ))

    linkedby_enum = sa.Enum("self", "admin", name="linkedby", create_type=False)

    op.create_table(
        "booster_characters",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("discord_id", sa.String(50), unique=True, index=True, nullable=False),
        sa.Column("character_name", sa.String(50), nullable=False),
        sa.Column("character_realm", sa.String(100), nullable=False),
        sa.Column("region", sa.String(10), nullable=False),
        sa.Column("faction", sa.String(10), nullable=False),
        sa.Column("verified", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("verified_at", sa.DateTime(), nullable=True),
        sa.Column("linked_by", linkedby_enum, nullable=False, server_default="self"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("booster_characters")
    sa.Enum(name="linkedby").drop(op.get_bind(), checkfirst=True)
