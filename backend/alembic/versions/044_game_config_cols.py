"""Add per-game config columns: categories, currency_name, regions.

Revision ID: 044_game_config_cols
Revises: 043_loyalty_balance
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '044_game_config_cols'
down_revision = '043_loyalty_balance'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('games', sa.Column('categories', JSONB, nullable=True))
    op.add_column('games', sa.Column('currency_name', sa.String(50), server_default='Gold', nullable=False))
    op.add_column('games', sa.Column('regions', JSONB, nullable=True))

    # Backfill WoW games with default categories and regions (scoped to wow slugs)
    op.execute("""
        UPDATE games
        SET categories = '["MYTHIC_PLUS","RAID","PVP","LEVELING","GOLD","ACHIEVEMENT","GIFT_CARD"]'::jsonb,
            regions = '["eu","us"]'::jsonb
        WHERE slug LIKE 'wow%' AND categories IS NULL
    """)


def downgrade() -> None:
    op.drop_column('games', 'regions')
    op.drop_column('games', 'currency_name')
    op.drop_column('games', 'categories')
