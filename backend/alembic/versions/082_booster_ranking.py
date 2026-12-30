"""What each booster said that they boost, in their profile, and no table for the weights of the recommendation.

The specialties were only in the application: nobody wrote them in the profile, where the recommendation of a booster looks
(services/booster_ranking.py). An application that is approved writes them from now on, and this does it for the ones of before.
A profile that has some keeps them.

The weights are in the code, in one place and with their tests. The table had one row, which the app made with the ones of the code
the first time that somebody opened the page, and no page could change it. Going back, the app makes it again.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "082_booster_ranking"
down_revision = "081_no_webhooks"
branch_labels = None
depends_on = None

WHAT_THEY_SAID = """
    UPDATE users SET booster_specialties = said.specialties FROM (
        SELECT DISTINCT ON (discord_id) discord_id,
            (SELECT string_agg(DISTINCT one, ',') FROM json_array_elements_text(specialties) AS one) AS specialties
        FROM booster_applications WHERE lower(status::text) = 'approved' AND json_typeof(specialties) = 'array'
        ORDER BY discord_id, reviewed_at DESC NULLS LAST
    ) AS said WHERE said.discord_id = users.discord_id AND coalesce(users.booster_specialties, '') = ''
"""


def upgrade():
    op.execute(WHAT_THEY_SAID)
    op.drop_table("auto_assign_config")


def downgrade():
    op.create_table(
        "auto_assign_config",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("weight_specialty", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("weight_rating", sa.Integer(), nullable=False, server_default="25"),
        sa.Column("weight_workload", sa.Integer(), nullable=False, server_default="20"),
        sa.Column("weight_availability", sa.Integer(), nullable=False, server_default="15"),
        sa.Column("weight_response_time", sa.Integer(), nullable=False, server_default="10"),
        sa.Column("min_rating", sa.Float(), nullable=False, server_default="4.0"),
        sa.Column("max_concurrent_orders", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("fallback_to_roll", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("updated_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
    )
