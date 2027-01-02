"""Give the orders of a partner from before the first step of their history.

An order made with the key of a partner began without it. When it was made is known: created_at is written with the order, and
nothing changes it. They all began waiting for their payment.
"""
from alembic import op

revision = "069_first_step_of_partners"
down_revision = "068_only_one_owner"
branch_labels = None
depends_on = None

BEGIN_THEM = """
    INSERT INTO order_transition_history (id, order_id, transition_type, from_value, to_value, actor_type, is_override, created_at)
    SELECT gen_random_uuid(), orders.id, 'status', NULL, 'pending', 'partner', false, orders.created_at
    FROM orders
    WHERE orders.partner_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM order_transition_history AS step
        WHERE step.order_id = orders.id AND step.transition_type = 'status' AND step.from_value IS NULL
    )
"""


def upgrade():
    op.execute(BEGIN_THEM)


def downgrade():
    """Nothing: what they say is true, and that version writes it in the new ones."""
