"""Create api_partners table and add partner_id FK to orders.

Revision ID: 046_api_partners
Revises: 045_order_game_id
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, JSONB

revision = '046_api_partners'
down_revision = '045_order_game_id'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'api_partners',
        sa.Column('id', UUID(as_uuid=True), primary_key=True),
        sa.Column('name', sa.String(100), nullable=False),
        sa.Column('api_key_hash', sa.String(64), nullable=False, unique=True),
        sa.Column('permissions', JSONB, server_default='[]'),
        sa.Column('rate_limit_per_minute', sa.Integer, server_default='60'),
        sa.Column('is_active', sa.Boolean, server_default='true'),
        sa.Column('created_at', sa.DateTime, nullable=False),
        sa.Column('revoked_at', sa.DateTime, nullable=True),
        sa.Column('last_used_at', sa.DateTime, nullable=True),
    )
    op.create_index('ix_api_partners_key_hash', 'api_partners', ['api_key_hash'])

    op.add_column('orders', sa.Column('partner_id', UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        'fk_orders_partner_id', 'orders', 'api_partners',
        ['partner_id'], ['id'], ondelete='SET NULL'
    )
    op.create_index('ix_orders_partner_id', 'orders', ['partner_id'])


def downgrade() -> None:
    op.drop_index('ix_orders_partner_id', table_name='orders')
    op.drop_constraint('fk_orders_partner_id', 'orders', type_='foreignkey')
    op.drop_column('orders', 'partner_id')
    op.drop_index('ix_api_partners_key_hash', table_name='api_partners')
    op.drop_table('api_partners')
