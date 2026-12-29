"""Give the orders that an admin created as paid, from before their payment was written down, the row of the ledger that they miss.

Who created an order is in the first step of its history, and only an admin begins one as confirmed. Any other order is left
out, and so is one that has a payment already: nobody can tell if its gold is in it.
"""
from alembic import op

revision = "071_payments_of_admin_orders"
down_revision = "070_unpaid_orders_of_partners"
branch_labels = None
depends_on = None

# gold_paid is what is left after the refunds, and the payment was of all of it. The id comes from the one of the order, so
# going back finds the rows of here and no other: a note can be written by anybody.
WRITE_THEM = """
    INSERT INTO transactions (
        id, order_id, type, gold_amount, character_received, realm_received, payment_method, confirmed_by, confirmed_at, notes,
        created_at
    )
    SELECT md5('071 ' || orders.id::text)::uuid, orders.id, 'PAYMENT', orders.gold_paid + (
            SELECT COALESCE(SUM(refund.gold_amount), 0) FROM transactions AS refund
            WHERE refund.order_id = orders.id AND refund.type = 'REFUND'
        ), 'Admin confirmation', 'N/A', 'TRADE', first_step.actor_id, orders.created_at,
        'Paid before an admin created the order. Written down later, by an update of the app', orders.created_at
    FROM orders CROSS JOIN LATERAL (
        SELECT step.actor_id FROM order_transition_history AS step
        WHERE step.order_id = orders.id AND step.transition_type = 'status' AND step.from_value IS NULL
            AND step.to_value = 'confirmed' AND step.actor_type = 'admin'
        LIMIT 1
    ) AS first_step
    WHERE orders.gold_paid > 0 AND NOT EXISTS (
        SELECT 1 FROM transactions AS payment WHERE payment.order_id = orders.id AND payment.type = 'PAYMENT'
    )
"""
TAKE_THEM_OUT = """
    DELETE FROM transactions WHERE id = md5('071 ' || order_id::text)::uuid
"""


def upgrade():
    op.execute(WRITE_THEM)


def downgrade():
    op.execute(TAKE_THEM_OUT)
