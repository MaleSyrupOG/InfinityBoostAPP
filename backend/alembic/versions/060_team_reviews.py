"""Count the reviews of before for the whole team that did each order, and remember who had left a team.

A review of a team only moved the average of its leader. From now on it counts for everybody who finished the order
(app/services/booster_stats.py, review_credits), and this applies the same rule once to whoever is in a team that has
a review. The averages of everybody else stay as they are.

Somebody who left a team and is invited again gets a new place, and the old one said that they had been in it.
"""
from alembic import op

revision = "060_team_reviews"
down_revision = "059_team_recovery"
branch_labels = None
depends_on = None

COUNT_FOR_THE_TEAM = """
    WITH credits AS (
        SELECT ob.booster_id, r.rating
        FROM reviews AS r
        JOIN orders AS o ON o.id = r.order_id AND o.required_boosters > 1
        JOIN order_boosters AS ob ON ob.order_id = r.order_id AND ob.status = 'COMPLETED'
        UNION ALL
        SELECT r.booster_id, r.rating
        FROM reviews AS r
        JOIN orders AS o ON o.id = r.order_id
        WHERE o.required_boosters = 1 OR NOT EXISTS (
            SELECT 1 FROM order_boosters AS ob WHERE ob.order_id = r.order_id AND ob.status = 'COMPLETED'
        )
    )
    UPDATE users
    SET average_rating = (SELECT avg(rating) FROM credits WHERE credits.booster_id = users.id)
    WHERE id IN (
        SELECT unnest(ARRAY[r.booster_id, ob.booster_id])
        FROM reviews AS r
        JOIN orders AS o ON o.id = r.order_id AND o.required_boosters > 1
        LEFT JOIN order_boosters AS ob ON ob.order_id = o.id
    )
"""
COUNT_FOR_THE_LEADER = """
    UPDATE users
    SET average_rating = (SELECT avg(rating) FROM reviews WHERE reviews.booster_id = users.id)
    WHERE id IN (
        SELECT unnest(ARRAY[r.booster_id, ob.booster_id])
        FROM reviews AS r
        JOIN orders AS o ON o.id = r.order_id AND o.required_boosters > 1
        LEFT JOIN order_boosters AS ob ON ob.order_id = o.id
    )
"""


def upgrade():
    op.execute("ALTER TABLE order_boosters ADD COLUMN had_left BOOLEAN NOT NULL DEFAULT false")
    op.execute(COUNT_FOR_THE_TEAM)


def downgrade():
    op.execute(COUNT_FOR_THE_LEADER)
    op.execute("ALTER TABLE order_boosters DROP COLUMN had_left")
