"""Gold is no kind of service any more: nobody sells it.

It goes out of the games that had it, and out of the type. A service that has it stops this and is named, with the orders that were made of it:
somebody has to say what it is, and nothing changes until then. Going back puts it again where the first version had it.
"""
from alembic import op

revision = "092_no_gold_category"
down_revision = "091_affiliate_debt"
branch_labels = None
depends_on = None

UPGRADE = (
    """
    DO $$
    DECLARE
        its_services TEXT;
        its_orders TEXT;
    BEGIN
        SELECT string_agg(name, ', ' ORDER BY name) INTO its_services FROM services WHERE category = 'GOLD';
        SELECT string_agg(order_number, ', ' ORDER BY order_number) INTO its_orders
        FROM orders JOIN services ON services.id = orders.service_id WHERE services.category = 'GOLD';
        IF its_services IS NOT NULL THEN
            RAISE EXCEPTION 'The category Gold goes away, and these services have it: %. Give each one another category, or delete it, before you '
                'update. Orders of them: %', its_services, coalesce(its_orders, 'none');
        END IF;
    END $$
    """,
    "UPDATE games SET categories = categories - 'GOLD' WHERE categories @> '[\"GOLD\"]'",
    # A value cannot be taken out of a type: another one takes its place
    "ALTER TYPE servicecategory RENAME TO servicecategory_before",
    "CREATE TYPE servicecategory AS ENUM ('MYTHIC_PLUS', 'RAID', 'PVP', 'LEVELING', 'ACHIEVEMENT', 'GIFT_CARD')",
    "ALTER TABLE services ALTER COLUMN category TYPE servicecategory USING category::text::servicecategory",
    "DROP TYPE servicecategory_before",
)
# The games that had it are the ones that 044_game_config_cols gave it to
DOWNGRADE = (
    "ALTER TYPE servicecategory RENAME TO servicecategory_before",
    "CREATE TYPE servicecategory AS ENUM ('MYTHIC_PLUS', 'RAID', 'PVP', 'LEVELING', 'GOLD', 'ACHIEVEMENT', 'GIFT_CARD')",
    "ALTER TABLE services ALTER COLUMN category TYPE servicecategory USING category::text::servicecategory",
    "DROP TYPE servicecategory_before",
    "UPDATE games SET categories = categories || '[\"GOLD\"]'::jsonb WHERE slug LIKE 'wow%' AND jsonb_typeof(categories) = 'array' "
    "AND NOT categories @> '[\"GOLD\"]'",
)


def upgrade():
    for statement in UPGRADE:
        op.execute(statement)


def downgrade():
    for statement in DOWNGRADE:
        op.execute(statement)
