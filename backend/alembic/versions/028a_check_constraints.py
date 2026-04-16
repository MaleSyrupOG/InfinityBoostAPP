"""Add CHECK constraints on bounded columns and freeform status strings.

Revision ID: 025_check_constraints
Revises: 028_customer_loyalty
Create Date: 2026-03-11

Adds database-level CHECK constraints for:
- reviews: rating columns (1-5)
- order_progress: progress_percent (0-100)
- advertiser_payments: status (known enum values)
- affiliate_earnings: status (known enum values)
- affiliate_payouts: status (known enum values)
"""

from alembic import op

revision = "025_check_constraints"
down_revision = "028_customer_loyalty"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── Rating bounds on reviews table ──
    op.create_check_constraint(
        "ck_reviews_rating_range",
        "reviews",
        "rating >= 1 AND rating <= 5",
    )
    op.create_check_constraint(
        "ck_reviews_communication_rating_range",
        "reviews",
        "communication_rating >= 1 AND communication_rating <= 5",
    )
    op.create_check_constraint(
        "ck_reviews_speed_rating_range",
        "reviews",
        "speed_rating >= 1 AND speed_rating <= 5",
    )
    op.create_check_constraint(
        "ck_reviews_skill_rating_range",
        "reviews",
        "skill_rating >= 1 AND skill_rating <= 5",
    )

    # ── Progress percent on order_progress table ──
    op.create_check_constraint(
        "ck_order_progress_percent_range",
        "order_progress",
        "progress_percent >= 0 AND progress_percent <= 100",
    )

    # ── Advertiser payment status (freeform String(50) → constrained) ──
    op.create_check_constraint(
        "ck_advertiser_payments_status",
        "advertiser_payments",
        "status IN ('pending', 'awaiting_confirmation', 'confirmed', 'expired', 'cancelled')",
    )

    # ── Affiliate earning status (freeform String(20) → constrained) ──
    op.create_check_constraint(
        "ck_affiliate_earnings_status",
        "affiliate_earnings",
        "status IN ('pending', 'approved', 'paid', 'cancelled')",
    )

    # ── Affiliate payout status (freeform String(20) → constrained) ──
    op.create_check_constraint(
        "ck_affiliate_payouts_status",
        "affiliate_payouts",
        "status IN ('pending', 'processing', 'completed', 'failed')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_affiliate_payouts_status", "affiliate_payouts", type_="check")
    op.drop_constraint("ck_affiliate_earnings_status", "affiliate_earnings", type_="check")
    op.drop_constraint("ck_advertiser_payments_status", "advertiser_payments", type_="check")
    op.drop_constraint("ck_order_progress_percent_range", "order_progress", type_="check")
    op.drop_constraint("ck_reviews_skill_rating_range", "reviews", type_="check")
    op.drop_constraint("ck_reviews_speed_rating_range", "reviews", type_="check")
    op.drop_constraint("ck_reviews_communication_rating_range", "reviews", type_="check")
    op.drop_constraint("ck_reviews_rating_range", "reviews", type_="check")
