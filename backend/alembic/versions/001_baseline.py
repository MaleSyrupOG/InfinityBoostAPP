"""baseline schema -- all existing tables

Revision ID: 001_baseline
Revises:
Create Date: 2026-02-04

This migration captures the complete schema as it exists in production.
It should be stamped (not executed) against the production database:

    alembic stamp 001_baseline

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "001_baseline"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ------------------------------------------------------------------
    # Enum types used by multiple tables.
    # create_type=False on some model columns means the type is created
    # manually or shared; we create them here so they exist before any
    # column references them.
    # ------------------------------------------------------------------
    userrole_enum = postgresql.ENUM(
        "customer", "booster", "advertiser", "admin",
        name="userrole", create_type=False,
    )
    userrole_enum.create(op.get_bind(), checkfirst=True)

    servicecategory_enum = postgresql.ENUM(
        "MYTHIC_PLUS", "RAID", "PVP", "LEVELING", "GOLD", "ACHIEVEMENT", "GIFT_CARD",
        name="servicecategory", create_type=False,
    )
    servicecategory_enum.create(op.get_bind(), checkfirst=True)

    optiontype_enum = postgresql.ENUM(
        "select", "number", "boolean",
        name="optiontype", create_type=False,
    )
    optiontype_enum.create(op.get_bind(), checkfirst=True)

    orderstatus_enum = postgresql.ENUM(
        "pending", "confirmed", "rolling", "in_progress", "completed", "cancelled",
        name="orderstatus", create_type=False,
    )
    orderstatus_enum.create(op.get_bind(), checkfirst=True)

    faction_enum = postgresql.ENUM(
        "alliance", "horde",
        name="faction", create_type=False,
    )
    faction_enum.create(op.get_bind(), checkfirst=True)

    region_enum = postgresql.ENUM(
        "eu", "us", "kr", "tw",
        name="region", create_type=False,
    )
    region_enum.create(op.get_bind(), checkfirst=True)

    booststep_enum = postgresql.ENUM(
        "waiting", "preparing", "in_progress", "final_stage",
        "wrapping_up", "waiting_completion", "completed",
        name="booststep", create_type=False,
    )
    booststep_enum.create(op.get_bind(), checkfirst=True)

    transactiontype_enum = postgresql.ENUM(
        "payment", "refund", "payout",
        name="transactiontype", create_type=False,
    )
    transactiontype_enum.create(op.get_bind(), checkfirst=True)

    paymentmethod_enum = postgresql.ENUM(
        "trade", "mail", "auction", "other",
        name="paymentmethod", create_type=False,
    )
    paymentmethod_enum.create(op.get_bind(), checkfirst=True)

    notificationtype_enum = postgresql.ENUM(
        "order_created", "order_confirmed", "order_in_progress",
        "order_completed", "order_cancelled", "price_set",
        "booster_assigned", "progress_update", "payment_received",
        "gift_card_delivered", "order_ready_for_completion",
        name="notificationtype", create_type=False,
    )
    notificationtype_enum.create(op.get_bind(), checkfirst=True)

    boosterapplicationstatus_enum = postgresql.ENUM(
        "pending", "reviewing", "approved", "rejected",
        name="boosterapplicationstatus", create_type=False,
    )
    boosterapplicationstatus_enum.create(op.get_bind(), checkfirst=True)

    paymentpreference_enum = postgresql.ENUM(
        "trade", "mail", "auction",
        name="paymentpreference", create_type=False,
    )
    paymentpreference_enum.create(op.get_bind(), checkfirst=True)

    advertiserapplicationstatus_enum = postgresql.ENUM(
        "pending", "reviewing", "approved", "rejected",
        name="advertiserapplicationstatus", create_type=False,
    )
    advertiserapplicationstatus_enum.create(op.get_bind(), checkfirst=True)

    affiliatetier_enum = postgresql.ENUM(
        "bronze", "silver", "gold", "platinum", "diamond",
        name="affiliatetier", create_type=False,
    )
    affiliatetier_enum.create(op.get_bind(), checkfirst=True)

    shiftstatus_enum = postgresql.ENUM(
        "available", "booked", "completed", "cancelled",
        name="shiftstatus", create_type=False,
    )
    shiftstatus_enum.create(op.get_bind(), checkfirst=True)

    disputestatus_enum = postgresql.ENUM(
        "open", "under_review", "awaiting_response", "resolved", "escalated", "closed",
        name="disputestatus", create_type=False,
    )
    disputestatus_enum.create(op.get_bind(), checkfirst=True)

    disputecategory_enum = postgresql.ENUM(
        "service_quality", "communication", "timing", "payment",
        "account_issue", "behavior", "other",
        name="disputecategory", create_type=False,
    )
    disputecategory_enum.create(op.get_bind(), checkfirst=True)

    disputeresolution_enum = postgresql.ENUM(
        "full_refund", "partial_refund", "redo_service",
        "booster_warning", "booster_suspended", "no_action", "customer_banned",
        name="disputeresolution", create_type=False,
    )
    disputeresolution_enum.create(op.get_bind(), checkfirst=True)

    slabreachstatus_enum = postgresql.ENUM(
        "warning", "breached", "resolved",
        name="slabreachstatus", create_type=False,
    )
    slabreachstatus_enum.create(op.get_bind(), checkfirst=True)

    auditaction_enum = postgresql.ENUM(
        "user_login", "user_logout", "user_role_change",
        "order_created", "order_confirmed", "order_assigned",
        "order_started", "order_completed", "order_cancelled", "order_price_set",
        "payment_received", "refund_issued", "payout_made",
        "service_created", "service_updated", "service_deleted",
        "booster_approved", "booster_rejected", "booster_suspended",
        "dispute_created", "dispute_resolved",
        "gift_card_created", "flash_sale_created", "bundle_created",
        "admin_setting_changed", "bulk_import", "webhook_created", "webhook_deleted",
        name="auditaction", create_type=False,
    )
    auditaction_enum.create(op.get_bind(), checkfirst=True)

    webhookeventtype_enum = postgresql.ENUM(
        "order.created", "order.confirmed", "order.assigned",
        "order.in_progress", "order.completed", "order.cancelled",
        "payment.received", "payment.refund",
        "dispute.created", "dispute.resolved",
        "booster.approved", "customer.registered",
        name="webhookeventtype", create_type=False,
    )
    webhookeventtype_enum.create(op.get_bind(), checkfirst=True)

    webhookdeliverystatus_enum = postgresql.ENUM(
        "pending", "success", "failed", "retrying",
        name="webhookdeliverystatus", create_type=False,
    )
    webhookdeliverystatus_enum.create(op.get_bind(), checkfirst=True)

    paymentstatus_enum = postgresql.ENUM(
        "pending", "awaiting_confirmation", "confirmed", "expired", "cancelled",
        name="paymentstatus", create_type=False,
    )
    paymentstatus_enum.create(op.get_bind(), checkfirst=True)

    # ------------------------------------------------------------------
    # Tables -- ordered by foreign key dependencies (parents first)
    # ------------------------------------------------------------------

    # 1. users (no FK dependencies)
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("discord_id", sa.String(50), nullable=False),
        sa.Column("discord_username", sa.String(100), nullable=False),
        sa.Column("discord_avatar", sa.String(255), nullable=True),
        sa.Column("battle_tag", sa.String(50), nullable=True),
        sa.Column("email", sa.String(255), nullable=True),
        sa.Column("role", userrole_enum, nullable=False),
        sa.Column("is_available", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("is_banned", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("ban_reason", sa.String(500), nullable=True),
        sa.Column("is_guild_member", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("discord_roles", sa.Text(), nullable=True),
        sa.Column("email_order_updates", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("email_marketing", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("referral_code", sa.String(20), nullable=True),
        sa.Column("referred_by_code", sa.String(20), nullable=True),
        sa.Column("booster_bio", sa.Text(), nullable=True),
        sa.Column("booster_specialties", sa.String(255), nullable=True),
        sa.Column("total_completed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("average_rating", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("discord_id"),
        sa.UniqueConstraint("referral_code"),
    )
    op.create_index("ix_users_discord_id", "users", ["discord_id"])

    # 2. services (no FK dependencies)
    op.create_table(
        "services",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("category", servicecategory_enum, nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("price_eu", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("price_us", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("price_kr", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("price_tw", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("image_url", sa.String(500), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("estimated_minutes", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )

    # 3. service_options (FK -> services)
    op.create_table(
        "service_options",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("service_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("services.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("option_type", optiontype_enum, nullable=False),
        sa.Column("choices", postgresql.JSONB(), nullable=True),
        sa.Column("min_value", sa.Integer(), nullable=True),
        sa.Column("max_value", sa.Integer(), nullable=True),
        sa.Column("price_per_unit", sa.BigInteger(), nullable=True),
        sa.Column("boolean_price", sa.BigInteger(), nullable=True),
        sa.Column("is_required", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
    )

    # 4. orders (FK -> users, services)
    op.create_table(
        "orders",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("order_number", sa.String(20), nullable=False),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("booster_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("advertiser_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("service_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("services.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", orderstatus_enum, nullable=False),
        sa.Column("total_gold", sa.BigInteger(), nullable=False),
        sa.Column("gold_paid", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("selected_options", postgresql.JSONB(), nullable=True),
        sa.Column("character_name", sa.String(50), nullable=False),
        sa.Column("character_realm", sa.String(100), nullable=False),
        sa.Column("character_class", sa.String(50), nullable=True),
        sa.Column("faction", faction_enum, nullable=False),
        sa.Column("region", region_enum, nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("discord_channel_id", sa.String(50), nullable=True),
        sa.Column("scheduled_for", sa.DateTime(), nullable=True),
        sa.Column("current_step", booststep_enum, nullable=True),
        sa.Column("step_updated_at", sa.DateTime(), nullable=True),
        sa.Column("roll_ends_at", sa.DateTime(), nullable=True),
        sa.Column("roll_winner_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("cancellation_dm_sent", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("affiliate_balance_used", sa.BigInteger(), nullable=False, server_default="0"),
        sa.UniqueConstraint("order_number"),
    )
    op.create_index("ix_orders_order_number", "orders", ["order_number"])
    op.create_index("ix_orders_customer_id", "orders", ["customer_id"])
    op.create_index("ix_orders_booster_id", "orders", ["booster_id"])
    op.create_index("ix_orders_advertiser_id", "orders", ["advertiser_id"])
    op.create_index("ix_orders_service_id", "orders", ["service_id"])
    op.create_index("ix_orders_status", "orders", ["status"])
    op.create_index("ix_orders_created_at", "orders", ["created_at"])

    # 5. order_rolls (FK -> orders, users)
    op.create_table(
        "order_rolls",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("booster_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("roll_value", sa.BigInteger(), nullable=False),
        sa.Column("rolled_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_order_rolls_order_id", "order_rolls", ["order_id"])
    op.create_index("ix_order_rolls_booster_id", "order_rolls", ["booster_id"])

    # 6. transactions (FK -> orders, users)
    op.create_table(
        "transactions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("type", transactiontype_enum, nullable=False),
        sa.Column("gold_amount", sa.BigInteger(), nullable=False),
        sa.Column("paid_by_discord_id", sa.String(50), nullable=True),
        sa.Column("paid_by_character", sa.String(100), nullable=True),
        sa.Column("paid_by_realm", sa.String(100), nullable=True),
        sa.Column("character_received", sa.String(100), nullable=False),
        sa.Column("realm_received", sa.String(100), nullable=False),
        sa.Column("payment_method", paymentmethod_enum, nullable=True),
        sa.Column("screenshot_url", sa.String(500), nullable=True),
        sa.Column("confirmed_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("confirmed_by_discord_id", sa.String(50), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )

    # 7. notifications (FK -> users, orders)
    op.create_table(
        "notifications",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("orders.id"), nullable=True),
        sa.Column("type", notificationtype_enum, nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("is_read", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("read_at", sa.DateTime(), nullable=True),
    )

    # 8. push_subscriptions (FK -> users)
    op.create_table(
        "push_subscriptions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("endpoint", sa.Text(), nullable=False),
        sa.Column("p256dh_key", sa.String(200), nullable=False),
        sa.Column("auth_key", sa.String(50), nullable=False),
        sa.Column("user_agent", sa.String(500), nullable=True),
        sa.Column("device_name", sa.String(100), nullable=True),
        sa.Column("notify_orders", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("notify_messages", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("notify_promotions", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("endpoint"),
    )

    # 9. booster_applications (FK -> users)
    op.create_table(
        "booster_applications",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("discord_id", sa.String(50), nullable=False),
        sa.Column("discord_username", sa.String(100), nullable=False),
        sa.Column("discord_message_id", sa.String(50), nullable=True),
        sa.Column("character_name", sa.String(100), nullable=False),
        sa.Column("character_realm", sa.String(100), nullable=False),
        sa.Column("region", sa.String(10), nullable=False),
        sa.Column("experience_description", sa.Text(), nullable=False),
        sa.Column("specialties", sa.JSON(), nullable=False),
        sa.Column("hours_per_week", sa.Integer(), nullable=False),
        sa.Column("raiderio_url", sa.String(500), nullable=True),
        sa.Column("warcraftlogs_url", sa.String(500), nullable=True),
        sa.Column("payment_preference", paymentpreference_enum, nullable=False),
        sa.Column("status", boosterapplicationstatus_enum, nullable=False),
        sa.Column("reviewed_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(), nullable=True),
        sa.Column("admin_notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_booster_applications_discord_id", "booster_applications", ["discord_id"])

    # 10. advertiser_applications (FK -> users)
    op.create_table(
        "advertiser_applications",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("discord_id", sa.String(50), nullable=False),
        sa.Column("discord_username", sa.String(100), nullable=False),
        sa.Column("discord_message_id", sa.String(50), nullable=True),
        sa.Column("character_name", sa.String(100), nullable=False),
        sa.Column("character_realm", sa.String(100), nullable=False),
        sa.Column("region", sa.String(10), nullable=False),
        sa.Column("experience_level", sa.String(50), nullable=False),
        sa.Column("previous_communities", sa.Text(), nullable=True),
        sa.Column("languages", sa.JSON(), nullable=False),
        sa.Column("availability", sa.String(20), nullable=False),
        sa.Column("why_join", sa.Text(), nullable=False),
        sa.Column("status", advertiserapplicationstatus_enum, nullable=False),
        sa.Column("reviewed_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(), nullable=True),
        sa.Column("admin_notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_advertiser_applications_discord_id", "advertiser_applications", ["discord_id"])

    # 11. order_favorites (FK -> users, services)
    op.create_table(
        "order_favorites",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("service_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("services.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("character_name", sa.String(50), nullable=False),
        sa.Column("character_realm", sa.String(100), nullable=False),
        sa.Column("character_class", sa.String(50), nullable=True),
        sa.Column("faction", sa.String(10), nullable=False),
        sa.Column("region", sa.String(5), nullable=False),
        sa.Column("selected_options", postgresql.JSONB(), nullable=True),
        sa.Column("times_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )

    # 12. order_screenshots (FK -> orders, users)
    op.create_table(
        "order_screenshots",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("booster_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("image_url", sa.String(500), nullable=False),
        sa.Column("caption", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )

    # 13. reviews (FK -> orders, users)
    op.create_table(
        "reviews",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("orders.id"), nullable=False),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("booster_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("rating", sa.Integer(), nullable=False),
        sa.Column("communication_rating", sa.Integer(), nullable=True),
        sa.Column("speed_rating", sa.Integer(), nullable=True),
        sa.Column("skill_rating", sa.Integer(), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("is_public", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("would_recommend", sa.Boolean(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("order_id"),
    )

    # 14. referrals (FK -> users)
    op.create_table(
        "referrals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("referrer_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("referred_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("referral_code", sa.String(20), nullable=False),
        sa.Column("reward_claimed", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("reward_amount", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("referred_id"),
    )
    op.create_index("ix_referrals_referral_code", "referrals", ["referral_code"])

    # 15. saved_characters (FK -> users)
    op.create_table(
        "saved_characters",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("name", sa.String(50), nullable=False),
        sa.Column("realm", sa.String(50), nullable=False),
        sa.Column("region", sa.String(5), nullable=False),
        sa.Column("faction", sa.String(10), nullable=False),
        sa.Column("character_class", sa.String(30), nullable=True),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )

    # 16. order_progress (FK -> orders, users)
    op.create_table(
        "order_progress",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("orders.id"), nullable=False),
        sa.Column("booster_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("message", sa.String(500), nullable=False),
        sa.Column("progress_percent", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )

    # 17. bundles (no FK dependencies)
    op.create_table(
        "bundles",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("image_url", sa.String(500), nullable=True),
        sa.Column("discount_type", sa.String(20), nullable=False),
        sa.Column("discount_value", sa.Integer(), nullable=False),
        sa.Column("price_eu", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("price_us", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("price_kr", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("price_tw", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("starts_at", sa.DateTime(), nullable=True),
        sa.Column("ends_at", sa.DateTime(), nullable=True),
        sa.Column("max_purchases", sa.Integer(), nullable=True),
        sa.Column("times_purchased", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )

    # 18. bundle_items (FK -> bundles, services)
    op.create_table(
        "bundle_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("bundle_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("bundles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("service_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("services.id", ondelete="CASCADE"), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("preset_options", postgresql.JSONB(), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_bundle_items_bundle_id", "bundle_items", ["bundle_id"])
    op.create_index("ix_bundle_items_service_id", "bundle_items", ["service_id"])

    # 19. flash_sales (FK -> users)
    op.create_table(
        "flash_sales",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("banner_image_url", sa.String(500), nullable=True),
        sa.Column("discount_type", sa.String(20), nullable=False),
        sa.Column("discount_value", sa.Integer(), nullable=False),
        sa.Column("applies_to", sa.String(20), nullable=False),
        sa.Column("category", sa.String(50), nullable=True),
        sa.Column("service_ids", postgresql.JSONB(), nullable=True),
        sa.Column("starts_at", sa.DateTime(), nullable=False),
        sa.Column("ends_at", sa.DateTime(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("max_uses", sa.Integer(), nullable=True),
        sa.Column("times_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("show_on_homepage", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("homepage_priority", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
    )

    # 20. affiliates (FK -> users)
    op.create_table(
        "affiliates",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("referral_code", sa.String(20), nullable=False),
        sa.Column("custom_code", sa.String(20), nullable=True),
        sa.Column("tier", affiliatetier_enum, nullable=False),
        sa.Column("total_referrals", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("successful_referrals", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_gold_generated", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_earnings", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("available_balance", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("lifetime_payouts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("website_url", sa.String(500), nullable=True),
        sa.Column("social_media", postgresql.JSONB(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("is_verified", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("tier_updated_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("user_id"),
        sa.UniqueConstraint("referral_code"),
        sa.UniqueConstraint("custom_code"),
    )
    op.create_index("ix_affiliates_user_id", "affiliates", ["user_id"])
    op.create_index("ix_affiliates_referral_code", "affiliates", ["referral_code"])

    # 21. affiliate_referrals (FK -> affiliates, users)
    op.create_table(
        "affiliate_referrals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("affiliate_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("affiliates.id", ondelete="CASCADE"), nullable=False),
        sa.Column("referred_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("referral_code_used", sa.String(20), nullable=False),
        sa.Column("referral_source", sa.String(100), nullable=True),
        sa.Column("has_purchased", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("first_purchase_at", sa.DateTime(), nullable=True),
        sa.Column("total_purchases", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_gold_spent", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("referred_user_id"),
    )
    op.create_index("ix_affiliate_referrals_affiliate_id", "affiliate_referrals", ["affiliate_id"])
    op.create_index("ix_affiliate_referrals_referred_user_id", "affiliate_referrals", ["referred_user_id"])

    # 22. affiliate_earnings (FK -> affiliates, affiliate_referrals, orders)
    op.create_table(
        "affiliate_earnings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("affiliate_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("affiliates.id", ondelete="CASCADE"), nullable=False),
        sa.Column("referral_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("affiliate_referrals.id"), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("orders.id"), nullable=False),
        sa.Column("order_gold", sa.Integer(), nullable=False),
        sa.Column("commission_rate", sa.Integer(), nullable=False),
        sa.Column("commission_gold", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("approved_at", sa.DateTime(), nullable=True),
        sa.Column("paid_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_affiliate_earnings_affiliate_id", "affiliate_earnings", ["affiliate_id"])
    op.create_index("ix_affiliate_earnings_referral_id", "affiliate_earnings", ["referral_id"])
    op.create_index("ix_affiliate_earnings_order_id", "affiliate_earnings", ["order_id"])

    # 23. affiliate_payouts (FK -> affiliates)
    op.create_table(
        "affiliate_payouts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("affiliate_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("affiliates.id", ondelete="CASCADE"), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("payout_method", sa.String(50), nullable=False),
        sa.Column("payout_details", postgresql.JSONB(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("processed_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
    )
    op.create_index("ix_affiliate_payouts_affiliate_id", "affiliate_payouts", ["affiliate_id"])

    # 24. seasonal_events (FK -> users)
    op.create_table(
        "seasonal_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("theme", sa.String(50), nullable=False),
        sa.Column("banner_image_url", sa.String(500), nullable=True),
        sa.Column("theme_colors", postgresql.JSONB(), nullable=True),
        sa.Column("starts_at", sa.DateTime(), nullable=False),
        sa.Column("ends_at", sa.DateTime(), nullable=False),
        sa.Column("global_discount_type", sa.String(20), nullable=True),
        sa.Column("global_discount_value", sa.Integer(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
    )

    # 25. event_special_services (FK -> seasonal_events, services)
    op.create_table(
        "event_special_services",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("event_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("seasonal_events.id", ondelete="CASCADE"), nullable=False),
        sa.Column("service_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("services.id", ondelete="CASCADE"), nullable=False),
        sa.Column("special_discount", sa.Integer(), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_event_special_services_event_id", "event_special_services", ["event_id"])
    op.create_index("ix_event_special_services_service_id", "event_special_services", ["service_id"])

    # 26. event_rewards (FK -> seasonal_events)
    op.create_table(
        "event_rewards",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("event_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("seasonal_events.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("icon", sa.String(10), nullable=True),
        sa.Column("trigger_type", sa.String(50), nullable=False),
        sa.Column("trigger_value", sa.Integer(), nullable=True),
        sa.Column("reward_type", sa.String(50), nullable=False),
        sa.Column("reward_value", sa.Integer(), nullable=False),
        sa.Column("max_claims", sa.Integer(), nullable=True),
        sa.Column("total_max_claims", sa.Integer(), nullable=True),
        sa.Column("times_claimed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_event_rewards_event_id", "event_rewards", ["event_id"])

    # 27. event_reward_claims (FK -> event_rewards, users, orders)
    op.create_table(
        "event_reward_claims",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("event_reward_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("event_rewards.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("orders.id"), nullable=True),
        sa.Column("claimed_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_event_reward_claims_event_reward_id", "event_reward_claims", ["event_reward_id"])
    op.create_index("ix_event_reward_claims_user_id", "event_reward_claims", ["user_id"])

    # 28. booster_shifts (FK -> users)
    op.create_table(
        "booster_shifts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("booster_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("start_time", sa.DateTime(), nullable=False),
        sa.Column("end_time", sa.DateTime(), nullable=False),
        sa.Column("status", shiftstatus_enum, nullable=False),
        sa.Column("specialties", sa.JSON(), nullable=False),
        sa.Column("max_orders", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("orders_taken", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_booster_shifts_booster_id", "booster_shifts", ["booster_id"])
    op.create_index("ix_booster_shifts_start_time", "booster_shifts", ["start_time"])

    # 29. shift_templates (FK -> users)
    op.create_table(
        "shift_templates",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("booster_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("days_of_week", sa.JSON(), nullable=False),
        sa.Column("start_hour", sa.Integer(), nullable=False),
        sa.Column("end_hour", sa.Integer(), nullable=False),
        sa.Column("specialties", sa.JSON(), nullable=False),
        sa.Column("max_orders", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_shift_templates_booster_id", "shift_templates", ["booster_id"])

    # 30. auto_assign_config (FK -> users)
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

    # 31. disputes (FK -> orders, users)
    op.create_table(
        "disputes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("orders.id"), nullable=False),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("booster_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("category", disputecategory_enum, nullable=False),
        sa.Column("subject", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", disputestatus_enum, nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("assigned_to", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("resolution_type", disputeresolution_enum, nullable=True),
        sa.Column("resolution_notes", sa.Text(), nullable=True),
        sa.Column("refund_amount", sa.Integer(), nullable=True),
        sa.Column("discord_channel_id", sa.String(50), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_disputes_order_id", "disputes", ["order_id"])
    op.create_index("ix_disputes_customer_id", "disputes", ["customer_id"])
    op.create_index("ix_disputes_created_at", "disputes", ["created_at"])

    # 32. dispute_evidence (FK -> disputes, users)
    op.create_table(
        "dispute_evidence",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("dispute_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("disputes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("uploaded_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("file_url", sa.String(500), nullable=False),
        sa.Column("file_type", sa.String(50), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("uploaded_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_dispute_evidence_dispute_id", "dispute_evidence", ["dispute_id"])

    # 33. dispute_messages (FK -> disputes, users)
    op.create_table(
        "dispute_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("dispute_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("disputes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("author_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("is_internal", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_dispute_messages_dispute_id", "dispute_messages", ["dispute_id"])

    # 34. service_capacities (FK -> services)
    op.create_table(
        "service_capacities",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("service_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("services.id", ondelete="CASCADE"), nullable=False),
        sa.Column("max_daily_orders", sa.Integer(), nullable=True),
        sa.Column("max_weekly_orders", sa.Integer(), nullable=True),
        sa.Column("max_concurrent_orders", sa.Integer(), nullable=True),
        sa.Column("current_daily", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("current_weekly", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("current_concurrent", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("daily_reset_at", sa.DateTime(), nullable=True),
        sa.Column("weekly_reset_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("service_id"),
    )

    # 35. booster_capacities (FK -> users)
    op.create_table(
        "booster_capacities",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("booster_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("max_concurrent_orders", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("max_daily_orders", sa.Integer(), nullable=True),
        sa.Column("current_concurrent", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("current_daily", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("daily_reset_at", sa.DateTime(), nullable=True),
        sa.Column("specialty_limits", sa.JSON(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("booster_id"),
    )

    # 36. sla_configs (FK -> services)
    op.create_table(
        "sla_configs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("service_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("services.id", ondelete="CASCADE"), nullable=True),
        sa.Column("category", sa.String(50), nullable=True),
        sa.Column("max_assignment_time", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("max_start_time", sa.Integer(), nullable=False, server_default="120"),
        sa.Column("max_completion_time", sa.Integer(), nullable=True),
        sa.Column("warning_threshold", sa.Integer(), nullable=False, server_default="75"),
        sa.Column("critical_threshold", sa.Integer(), nullable=False, server_default="90"),
        sa.Column("auto_reassign_on_breach", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("notify_admin_on_warning", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("notify_admin_on_breach", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("service_id"),
    )

    # 37. sla_breaches (FK -> orders, sla_configs)
    op.create_table(
        "sla_breaches",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("orders.id"), nullable=False),
        sa.Column("sla_config_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("sla_configs.id"), nullable=True),
        sa.Column("breach_type", sa.String(50), nullable=False),
        sa.Column("status", slabreachstatus_enum, nullable=False),
        sa.Column("expected_by", sa.DateTime(), nullable=False),
        sa.Column("actual_time", sa.DateTime(), nullable=True),
        sa.Column("time_over_minutes", sa.Integer(), nullable=True),
        sa.Column("admin_notified", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("customer_notified", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
        sa.Column("resolution_notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_sla_breaches_order_id", "sla_breaches", ["order_id"])

    # 38. audit_logs (FK -> users)
    op.create_table(
        "audit_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("user_name", sa.String(100), nullable=True),
        sa.Column("user_role", sa.String(50), nullable=True),
        sa.Column("action", auditaction_enum, nullable=False),
        sa.Column("resource_type", sa.String(50), nullable=True),
        sa.Column("resource_id", sa.String(100), nullable=True),
        sa.Column("resource_name", sa.String(200), nullable=True),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column("ip_address", sa.String(45), nullable=True),
        sa.Column("user_agent", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )

    # 39. webhooks (FK -> users)
    op.create_table(
        "webhooks",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("url", sa.String(500), nullable=False),
        sa.Column("secret", sa.String(100), nullable=True),
        sa.Column("events", sa.JSON(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=True, server_default="true"),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("last_triggered_at", sa.DateTime(), nullable=True),
        sa.Column("last_success_at", sa.DateTime(), nullable=True),
        sa.Column("last_failure_at", sa.DateTime(), nullable=True),
        sa.Column("failure_count", sa.Integer(), nullable=True, server_default="0"),
    )

    # 40. webhook_deliveries (FK -> webhooks)
    op.create_table(
        "webhook_deliveries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("webhook_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("webhooks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_type", sa.String(50), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("status", webhookdeliverystatus_enum, nullable=True),
        sa.Column("response_status", sa.Integer(), nullable=True),
        sa.Column("response_body", sa.Text(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("attempt_count", sa.Integer(), nullable=True, server_default="0"),
        sa.Column("next_retry_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("delivered_at", sa.DateTime(), nullable=True),
    )

    # 41. booster_payments (FK -> users)
    op.create_table(
        "booster_payments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("booster_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("admin_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("payment_code", sa.String(20), nullable=False),
        sa.Column("status", paymentstatus_enum, nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("sent_at", sa.DateTime(), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("order_ids", sa.Text(), nullable=True),
        sa.UniqueConstraint("payment_code"),
    )
    op.create_index("ix_booster_payments_booster_id", "booster_payments", ["booster_id"])
    op.create_index("ix_booster_payments_admin_id", "booster_payments", ["admin_id"])
    op.create_index("ix_booster_payments_payment_code", "booster_payments", ["payment_code"])

    # 42. advertiser_payments (FK -> users)
    op.create_table(
        "advertiser_payments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("advertiser_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("admin_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("payment_code", sa.String(20), nullable=False),
        sa.Column("status", sa.String(50), nullable=False, server_default="pending"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("sent_at", sa.DateTime(), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("order_ids", sa.Text(), nullable=True),
        sa.UniqueConstraint("payment_code"),
    )
    op.create_index("ix_advertiser_payments_advertiser_id", "advertiser_payments", ["advertiser_id"])
    op.create_index("ix_advertiser_payments_admin_id", "advertiser_payments", ["admin_id"])
    op.create_index("ix_advertiser_payments_payment_code", "advertiser_payments", ["payment_code"])


def downgrade() -> None:
    # Drop tables in reverse dependency order
    op.drop_table("advertiser_payments")
    op.drop_table("booster_payments")
    op.drop_table("webhook_deliveries")
    op.drop_table("webhooks")
    op.drop_table("audit_logs")
    op.drop_table("sla_breaches")
    op.drop_table("sla_configs")
    op.drop_table("booster_capacities")
    op.drop_table("service_capacities")
    op.drop_table("dispute_messages")
    op.drop_table("dispute_evidence")
    op.drop_table("disputes")
    op.drop_table("auto_assign_config")
    op.drop_table("shift_templates")
    op.drop_table("booster_shifts")
    op.drop_table("event_reward_claims")
    op.drop_table("event_rewards")
    op.drop_table("event_special_services")
    op.drop_table("seasonal_events")
    op.drop_table("affiliate_payouts")
    op.drop_table("affiliate_earnings")
    op.drop_table("affiliate_referrals")
    op.drop_table("affiliates")
    op.drop_table("flash_sales")
    op.drop_table("bundle_items")
    op.drop_table("bundles")
    op.drop_table("order_progress")
    op.drop_table("saved_characters")
    op.drop_table("referrals")
    op.drop_table("reviews")
    op.drop_table("order_screenshots")
    op.drop_table("order_favorites")
    op.drop_table("advertiser_applications")
    op.drop_table("booster_applications")
    op.drop_table("push_subscriptions")
    op.drop_table("notifications")
    op.drop_table("transactions")
    op.drop_table("order_rolls")
    op.drop_table("orders")
    op.drop_table("service_options")
    op.drop_table("services")
    op.drop_table("users")

    # Drop enum types
    sa.Enum(name="paymentstatus").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="webhookdeliverystatus").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="webhookeventtype").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="auditaction").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="slabreachstatus").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="disputeresolution").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="disputecategory").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="disputestatus").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="shiftstatus").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="affiliatetier").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="advertiserapplicationstatus").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="paymentpreference").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="boosterapplicationstatus").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="notificationtype").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="paymentmethod").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="transactiontype").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="booststep").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="region").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="faction").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="orderstatus").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="optiontype").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="servicecategory").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="userrole").drop(op.get_bind(), checkfirst=True)
