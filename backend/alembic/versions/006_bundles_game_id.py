"""Add game_id FK to bundles table

Revision ID: 006_bundles_game_id
Revises: 005_add_games
Create Date: 2026-02-12

Adds:
- game_id FK column on bundles table referencing games(id)
- Index on bundles.game_id
- Backfills game_id from first bundle item's service.game_id
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision: str = "006_bundles_game_id"
down_revision: Union[str, None] = "005_add_games"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("bundles", sa.Column(
        "game_id",
        UUID(as_uuid=True),
        sa.ForeignKey("games.id", ondelete="SET NULL"),
        nullable=True,
    ))
    op.create_index("idx_bundles_game_id", "bundles", ["game_id"])

    # Infer game_id from the first bundle item's service
    op.execute("""
        UPDATE bundles SET game_id = (
            SELECT s.game_id FROM bundle_items bi
            JOIN services s ON bi.service_id = s.id
            WHERE bi.bundle_id = bundles.id
            LIMIT 1
        )
        WHERE game_id IS NULL;
    """)


def downgrade() -> None:
    op.drop_index("idx_bundles_game_id", table_name="bundles")
    op.drop_column("bundles", "game_id")
