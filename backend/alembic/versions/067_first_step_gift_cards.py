"""Say who made the orders of before, and turn off the gift cards that were still on sale.

The history said that the customer made an order that an advertiser or an admin booked for them. A gift card is not sold any
more, and a service that was sold is turned off and not deleted.
"""
from alembic import op

revision = "067_first_step_gift_cards"
down_revision = "066_who_made_an_order"
branch_labels = None
depends_on = None

# The first step of an order only. An order that an admin books for the platform has no advertiser.
WHO_MADE_IT = """
    UPDATE order_transition_history AS step
    SET actor_type = CASE WHEN step.actor_id = orders.advertiser_id THEN 'advertiser' ELSE 'admin' END::actortype
    FROM orders
    WHERE orders.id = step.order_id AND step.from_value IS NULL AND step.transition_type = 'status'
        AND step.actor_type = 'customer' AND step.actor_id <> orders.customer_id
"""
TURN_OFF_GIFT_CARDS = """
    UPDATE services SET is_active = false WHERE category = 'GIFT_CARD' AND is_active
"""
# The version of before does not know these two. Which gift cards were on is lost: that version does not sell them either.
ONLY_CUSTOMERS = """
    UPDATE order_transition_history SET actor_type = 'customer' WHERE actor_type IN ('advertiser', 'partner')
"""


def upgrade():
    op.execute(WHO_MADE_IT)
    op.execute(TURN_OFF_GIFT_CARDS)


def downgrade():
    op.execute(ONLY_CUSTOMERS)
