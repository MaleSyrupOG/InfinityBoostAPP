"""The characters that receive the gold of the customers, and the one that each order showed. No more gift cards.

The admins fill the list in the panel. The orders that wait for their payment get the first character that they add for their
region and faction. Gift cards were taken out of the app before: a game does not offer their category any more, and the
services and the orders that have it keep it.
"""
from alembic import op

revision = "065_gold_receivers"
down_revision = "064_own_orders"
branch_labels = None
depends_on = None

UPGRADE = (
    """
    CREATE TABLE gold_receivers (
        id UUID PRIMARY KEY,
        region region NOT NULL,
        faction faction NOT NULL,
        character_name VARCHAR(50) NOT NULL,
        character_realm VARCHAR(100) NOT NULL,
        is_active BOOLEAN NOT NULL,
        created_at TIMESTAMP NOT NULL
    )
    """,
    "CREATE UNIQUE INDEX uq_gold_receiver ON gold_receivers (region, faction, lower(character_name), lower(character_realm))",
    "ALTER TABLE orders ADD COLUMN pay_to_character VARCHAR(50), ADD COLUMN pay_to_realm VARCHAR(100)",
    "UPDATE games SET categories = categories - 'GIFT_CARD' WHERE categories @> '[\"GIFT_CARD\"]'",
)
# What an order showed is lost with its columns: the version of before never said it.
DOWNGRADE = (
    "ALTER TABLE orders DROP COLUMN pay_to_character, DROP COLUMN pay_to_realm",
    "DROP TABLE gold_receivers",
)


def upgrade():
    for statement in UPGRADE:
        op.execute(statement)


def downgrade():
    for statement in DOWNGRADE:
        op.execute(statement)
