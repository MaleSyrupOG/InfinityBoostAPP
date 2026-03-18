"""Add game_id FK to orders table with backfill from services.

Revision ID: 045_order_game_id
Revises: 044_game_config_cols
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = '045_order_game_id'
down_revision = '044_game_config_cols'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('orders', sa.Column('game_id', UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        'fk_orders_game_id', 'orders', 'games',
        ['game_id'], ['id'], ondelete='SET NULL'
    )
    op.create_index('ix_orders_game_id', 'orders', ['game_id'])

    # Backfill game_id from the service's game_id
    op.execute("""
        UPDATE orders o
        SET game_id = s.game_id
        FROM services s
        WHERE o.service_id = s.id AND o.game_id IS NULL AND s.game_id IS NOT NULL
    """)


def downgrade() -> None:
    op.drop_index('ix_orders_game_id', table_name='orders')
    op.drop_constraint('fk_orders_game_id', 'orders', type_='foreignkey')
    op.drop_column('orders', 'game_id')
