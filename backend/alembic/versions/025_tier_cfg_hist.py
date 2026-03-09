"""Add tier_configs and tier_histories tables for dynamic tier system.

Revision ID: 025_tier_cfg_hist
Revises: 024_payout_audit
Create Date: 2026-03-09
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "025_tier_cfg_hist"
down_revision = "024_payout_audit"
branch_labels = None
depends_on = None

# Reference existing enum — DO NOT create_type (already exists from User model)
advertisertier = postgresql.ENUM(
    'bronze', 'silver', 'gold', 'platinum', 'diamond',
    name='advertisertier', create_type=False
)


def upgrade():
    # 1. Create tierchangetrigger enum (both lowercase and UPPERCASE values)
    tierchangetrigger = postgresql.ENUM(
        'order_completion', 'scheduled_evaluation', 'admin_override', 'system_migration',
        'ORDER_COMPLETION', 'SCHEDULED_EVALUATION', 'ADMIN_OVERRIDE', 'SYSTEM_MIGRATION',
        name='tierchangetrigger', create_type=True
    )
    tierchangetrigger.create(op.get_bind(), checkfirst=True)

    tierchangetrigger_col = postgresql.ENUM(
        'order_completion', 'scheduled_evaluation', 'admin_override', 'system_migration',
        name='tierchangetrigger', create_type=False
    )

    # 2. Create tier_configs table
    op.create_table(
        'tier_configs',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('tier_level', advertisertier, nullable=False, unique=True),
        sa.Column('display_name', sa.String(50), nullable=False),
        sa.Column('min_orders_30d', sa.Integer, nullable=False),
        sa.Column('min_completion_rate', sa.Float, nullable=False),
        sa.Column('commission_rate_bp', sa.Integer, nullable=False),
        sa.Column('color', sa.String(10), nullable=False),
        sa.Column('sort_order', sa.Integer, nullable=False),
        sa.Column('is_active', sa.Boolean, server_default='true', nullable=False),
        sa.Column('created_at', sa.DateTime, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime, server_default=sa.func.now()),
    )

    # 3. Create tier_histories table
    op.create_table(
        'tier_histories',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('user_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id'), nullable=False, index=True),
        sa.Column('old_tier', advertisertier, nullable=False),
        sa.Column('new_tier', advertisertier, nullable=False),
        sa.Column('trigger', tierchangetrigger_col, nullable=False),
        sa.Column('triggered_by_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id'), nullable=True),
        sa.Column('reason', sa.Text, nullable=True),
        sa.Column('created_at', sa.DateTime, server_default=sa.func.now()),
    )

    # 4. Add TIER_PROMOTED and TIER_DEMOTED to auditaction enum
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'tier_promoted'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'tier_demoted'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'TIER_PROMOTED'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'TIER_DEMOTED'")

    # 5. Seed default tier configs
    op.execute("""
        INSERT INTO tier_configs (id, tier_level, display_name, min_orders_30d, min_completion_rate, commission_rate_bp, color, sort_order)
        VALUES
        (gen_random_uuid(), 'bronze', 'Bronze', 0, 0.0, 2500, '#CD7F32', 1),
        (gen_random_uuid(), 'silver', 'Silver', 10, 0.80, 3000, '#C0C0C0', 2),
        (gen_random_uuid(), 'gold', 'Gold', 25, 0.85, 3500, '#FFD700', 3),
        (gen_random_uuid(), 'platinum', 'Platinum', 50, 0.90, 3800, '#E5E4E2', 4)
    """)


def downgrade():
    op.drop_table('tier_histories')
    op.drop_table('tier_configs')
    # Note: Cannot remove individual enum values in PostgreSQL. tierchangetrigger type remains.
