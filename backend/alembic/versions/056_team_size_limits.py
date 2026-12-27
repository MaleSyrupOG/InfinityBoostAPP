"""One maximum of boosters for the database, the API and the forms.

A service imported from a file could have any number, and one out of the range of the API took the whole
catalogue down. Those numbers go to the nearest valid one. Roles that do not fill their team would leave it
unable to start, and one booster plays any role, so both are removed: without roles any combination is valid.
"""
from alembic import op

revision = "056_team_size_limits"
down_revision = "055_order_flash_sale"
branch_labels = None
depends_on = None

UPGRADE = (
    """
    UPDATE services SET default_boosters_required = LEAST(GREATEST(default_boosters_required, 1), 40)
    WHERE default_boosters_required NOT BETWEEN 1 AND 40
    """,
    """
    UPDATE orders SET required_boosters = LEAST(GREATEST(required_boosters, 1), 40)
    WHERE required_boosters NOT BETWEEN 1 AND 40
    """,
    # CASE: PostgreSQL can evaluate the parts of an AND in any order, and these fail on another type.
    """
    UPDATE services SET role_template = NULL
    WHERE CASE jsonb_typeof(role_template)
        WHEN 'object' THEN default_boosters_required = 1 OR default_boosters_required IS DISTINCT FROM (
            SELECT sum(CASE
                WHEN role IN ('tank', 'healer', 'mdps', 'rdps') AND jsonb_typeof(places) = 'number'
                    AND places::text ~ '^[1-9][0-9]?$' THEN places::text::int
                ELSE 1000
            END) FROM jsonb_each(role_template) AS places_of(role, places)
        )
        ELSE role_template IS NOT NULL
    END
    """,
    "ALTER TABLE services ADD CONSTRAINT ck_services_boosters_range CHECK (default_boosters_required BETWEEN 1 AND 40)",
    "ALTER TABLE orders ADD CONSTRAINT ck_orders_boosters_range CHECK (required_boosters BETWEEN 1 AND 40)",
)
DOWNGRADE = (
    "ALTER TABLE orders DROP CONSTRAINT ck_orders_boosters_range",
    "ALTER TABLE services DROP CONSTRAINT ck_services_boosters_range",
)


def upgrade():
    for statement in UPGRADE:
        op.execute(statement)


def downgrade():
    for statement in DOWNGRADE:
        op.execute(statement)
