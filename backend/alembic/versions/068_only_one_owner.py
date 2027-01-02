"""Write every permission in the accounts that had "*".

It gave all of them and also the right to give them, to anybody who had it. Now only the owner gives them, and they are the
account of OWNER_DISCORD_ID (app/owner.py): nothing is saved about them.
"""
from alembic import op

revision = "068_only_one_owner"
down_revision = "067_first_step_gift_cards"
branch_labels = None
depends_on = None

EVERY_PERMISSION = """
    UPDATE users
    SET admin_permissions = '["MANAGE_ORDERS", "MANAGE_PAYMENTS", "MANAGE_USERS", "MANAGE_RECRUITMENT", "MANAGE_TIERS",
        "VIEW_AUDIT_LOGS", "MANAGE_SYSTEM", "MANAGE_CATALOG"]'::jsonb
    WHERE admin_permissions @> '["*"]'::jsonb
"""


def upgrade():
    op.execute(EVERY_PERMISSION)


def downgrade():
    """Nothing: that version understands the list too. Who had "*" is not written anywhere, and giving it back to whoever has
    every permission would let them give permissions to others."""
