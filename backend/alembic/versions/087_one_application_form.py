"""One form for whoever wants to be a booster, an advertiser or both: the two applications have the experience in words and the hours as a number.

Before, an advertiser chose both in a list, and a booster chose how they wanted to be paid, which nothing read. What was chosen is kept in words,
after what they wrote, and the hours are the fewest that they said. Going back, the lists are chosen again from it, and a text that is in no list
goes after why they want to join. How a booster wanted to be paid goes back as trade, which was chosen for them: what they chose stays in words.
"""
from alembic import op

revision = "087_one_application_form"
down_revision = "086_whom_each_payout_paid"
branch_labels = None
depends_on = None

UPGRADE = (
    "ALTER TABLE advertiser_applications ADD COLUMN experience_description TEXT, ADD COLUMN hours_per_week INTEGER",
    """
    UPDATE advertiser_applications SET
        experience_description = CASE experience_level
            WHEN 'none' THEN 'No prior experience' WHEN 'some' THEN 'Some experience (1-6 months)'
            WHEN 'experienced' THEN 'Experienced (6+ months)' WHEN 'veteran' THEN 'Veteran (2+ years)' ELSE experience_level
        END || '. ' || availability || ' hours a week',
        hours_per_week = COALESCE(CAST(substring(availability FROM '[0-9]+') AS INTEGER), 1)
    """,
    "ALTER TABLE advertiser_applications ALTER COLUMN experience_description SET NOT NULL, ALTER COLUMN hours_per_week SET NOT NULL, "
    "DROP COLUMN experience_level, DROP COLUMN availability",
    """
    UPDATE booster_applications SET experience_description = experience_description || E'\\n\\nPreferred payout: ' ||
        CASE payment_preference WHEN 'MAIL' THEN 'In-game Mail' ELSE 'Auction House' END
    WHERE payment_preference <> 'TRADE'
    """,
    "ALTER TABLE booster_applications DROP COLUMN payment_preference",
    "DROP TYPE paymentpreference",
)
DOWNGRADE = (
    "CREATE TYPE paymentpreference AS ENUM ('TRADE', 'MAIL', 'AUCTION')",
    "ALTER TABLE booster_applications ADD COLUMN payment_preference paymentpreference NOT NULL DEFAULT 'TRADE'",
    "ALTER TABLE booster_applications ALTER COLUMN payment_preference DROP DEFAULT",
    "ALTER TABLE advertiser_applications ADD COLUMN experience_level VARCHAR(50), ADD COLUMN availability VARCHAR(20)",
    """
    UPDATE advertiser_applications SET
        experience_level = CASE substring(experience_description FROM '^(.*)\\. (5-10|10-20|20-30|30\\+) hours a week$')
            WHEN 'No prior experience' THEN 'none' WHEN 'Experienced (6+ months)' THEN 'experienced' WHEN 'Veteran (2+ years)' THEN 'veteran' ELSE 'some'
        END,
        availability = CASE WHEN hours_per_week < 10 THEN '5-10' WHEN hours_per_week < 20 THEN '10-20' WHEN hours_per_week < 30 THEN '20-30' ELSE '30+' END,
        why_join = CASE WHEN experience_description ~ ('^(No prior experience|Some experience \\(1-6 months\\)|Experienced \\(6\\+ months\\)|Veteran \\(2\\+ years\\))'
            || '\\. (5-10|10-20|20-30|30\\+) hours a week$')
            THEN why_join ELSE why_join || E'\\n\\nExperience: ' || experience_description END
    """,
    "ALTER TABLE advertiser_applications ALTER COLUMN experience_level SET NOT NULL, ALTER COLUMN availability SET NOT NULL, "
    "DROP COLUMN experience_description, DROP COLUMN hours_per_week",
)


def upgrade():
    for statement in UPGRADE:
        op.execute(statement)


def downgrade():
    for statement in DOWNGRADE:
        op.execute(statement)
