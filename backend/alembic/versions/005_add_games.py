"""Add games table and services.game_id FK

Revision ID: 005_add_games
Revises: 004_payment_status
Create Date: 2026-02-12

Adds:
- games table (id, name, slug, subtitle, description, image_url, is_active, sort_order, created_at)
- game_id FK column on services table
- Index on services.game_id
- Seeds "World of Warcraft: Midnight" game and assigns all existing active services to it
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision: str = "005_add_games"
down_revision: Union[str, None] = "004_payment_status"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create games table (IF NOT EXISTS handles pre-existing table from auto-create)
    op.execute("""
        CREATE TABLE IF NOT EXISTS games (
            id UUID DEFAULT gen_random_uuid() NOT NULL PRIMARY KEY,
            name VARCHAR(100) NOT NULL,
            slug VARCHAR(50) NOT NULL UNIQUE,
            subtitle VARCHAR(100),
            description TEXT,
            image_url VARCHAR(500),
            is_active BOOLEAN DEFAULT true NOT NULL,
            sort_order INTEGER DEFAULT 0 NOT NULL,
            created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL
        );
    """)

    # Ensure created_at has a server default (may be missing if table was auto-created)
    op.execute("""
        ALTER TABLE games ALTER COLUMN created_at SET DEFAULT now();
    """)

    # Add game_id FK to services
    op.add_column("services", sa.Column(
        "game_id",
        UUID(as_uuid=True),
        sa.ForeignKey("games.id", ondelete="SET NULL"),
        nullable=True,
    ))
    op.create_index("idx_services_game_id", "services", ["game_id"])

    # Seed: Insert "World of Warcraft: Midnight" and assign all existing services to it
    op.execute("""
        INSERT INTO games (id, name, slug, subtitle, description, image_url, is_active, sort_order, created_at)
        VALUES (
            gen_random_uuid(),
            'World of Warcraft',
            'wow-midnight',
            'Midnight',
            'The next chapter of Azeroth awaits. Explore the revamped world in WoW Midnight.',
            'https://i.redd.it/946pcwwaf1df1.png',
            true,
            0,
            now()
        )
        ON CONFLICT (slug) DO NOTHING;
    """)

    # Assign all existing services to the Midnight game
    op.execute("""
        UPDATE services
        SET game_id = (SELECT id FROM games WHERE slug = 'wow-midnight')
        WHERE game_id IS NULL;
    """)


def downgrade() -> None:
    op.drop_index("idx_services_game_id", table_name="services")
    op.drop_column("services", "game_id")
    op.drop_table("games")
