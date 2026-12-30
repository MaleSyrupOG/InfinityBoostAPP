"""Audit trail and webhooks models for admin functionality."""

import enum
from datetime import datetime, timezone
from sqlalchemy import Column, String, DateTime, Text, ForeignKey, Boolean, Integer, Enum, JSON
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
import uuid

from app.database import Base


class AuditAction(str, enum.Enum):
    """Types of auditable actions."""
    # User actions
    USER_LOGIN = "user_login"
    USER_LOGOUT = "user_logout"
    USER_ROLE_CHANGE = "user_role_change"
    USER_BANNED = "user_banned"
    USER_UNBANNED = "user_unbanned"
    USER_DELETED = "user_deleted"

    # Order actions
    ORDER_CREATED = "order_created"
    ORDER_CONFIRMED = "order_confirmed"
    ORDER_ASSIGNED = "order_assigned"
    ORDER_STARTED = "order_started"
    ORDER_COMPLETED = "order_completed"
    ORDER_CANCELLED = "order_cancelled"
    ORDER_PRICE_SET = "order_price_set"
    ORDER_TEAM_CHANGED = "order_team_changed"

    # Transaction actions
    PAYMENT_RECEIVED = "payment_received"
    PAYMENT_CONFIRMED = "payment_confirmed"
    PAYMENT_REJECTED = "payment_rejected"
    REFUND_ISSUED = "refund_issued"
    REFUND_SENT = "refund_sent"
    REFUND_REISSUED = "refund_reissued"
    REFUND_CONFIRMED = "refund_confirmed"
    PAYOUT_MADE = "payout_made"

    # Service actions
    SERVICE_CREATED = "service_created"
    SERVICE_UPDATED = "service_updated"
    SERVICE_DISABLED = "service_disabled"
    SERVICE_ENABLED = "service_enabled"
    SERVICE_DELETED = "service_deleted"

    # The runs of a raid
    RAID_RUN_SCHEDULED = "raid_run_scheduled"
    RAID_RUN_UPDATED = "raid_run_updated"
    RAID_RUN_MOVED = "raid_run_moved"
    RAID_RUN_CANCELLED = "raid_run_cancelled"
    RAID_BOOSTER_CHANGED = "raid_booster_changed"
    RAID_SEAT_ABSENT = "raid_seat_absent"
    RAID_RUN_STARTED = "raid_run_started"
    RAID_RUN_REPORTED = "raid_run_reported"
    RAID_REPORT_WRONG = "raid_report_wrong"
    RAID_RUN_CLOSED = "raid_run_closed"
    RAID_SEAT_RETURNED = "raid_seat_returned"

    # Booster actions
    BOOSTER_APPROVED = "booster_approved"
    BOOSTER_REJECTED = "booster_rejected"
    BOOSTER_SUSPENDED = "booster_suspended"

    # Dispute actions
    DISPUTE_CREATED = "dispute_created"
    DISPUTE_RESOLVED = "dispute_resolved"

    # Marketing actions
    GIFT_CARD_CREATED = "gift_card_created"
    FLASH_SALE_CREATED = "flash_sale_created"
    FLASH_SALE_UPDATED = "flash_sale_updated"
    FLASH_SALE_DELETED = "flash_sale_deleted"
    BUNDLE_CREATED = "bundle_created"
    BUNDLE_UPDATED = "bundle_updated"
    BUNDLE_DELETED = "bundle_deleted"

    # Admin actions
    ADMIN_SETTING_CHANGED = "admin_setting_changed"
    BULK_IMPORT = "bulk_import"
    WEBHOOK_CREATED = "webhook_created"
    WEBHOOK_DELETED = "webhook_deleted"

    # Override actions
    OVERRIDE_STATUS = "override_status"

    # Reassignment actions
    ORDER_REASSIGNED = "order_reassigned"

    # Edge case handling actions
    ORDER_FLAGGED_STUCK = "order_flagged_stuck"
    ORDER_PARTIAL_COMPLETION_REVIEWED = "order_partial_completion_reviewed"
    ORDER_RECOVERY_FLAGGED = "order_recovery_flagged"

    # Assembly actions
    PARTIAL_APPROVE = "partial_approve"
    EXTEND_TIMEOUT = "extend_timeout"

    # Payout actions
    PAYOUT_INITIATED = "payout_initiated"
    PAYOUT_SENT = "payout_sent"
    PAYOUT_CANCELLED = "payout_cancelled"
    PAYOUT_CONFIRMED = "payout_confirmed"
    PAYOUT_STALE_ALERT = "payout_stale_alert"
    PAYOUT_REMINDER_SENT = "payout_reminder_sent"
    HAND_OVER = "hand_over"  # what was said and decided of the gold that an advertiser collected: `step` in its details
    GOLD_PAID_BACK = "gold_paid_back"
    GOLD_OUT_OF_PLACE = "gold_out_of_place"  # an admin sent it, and no payout waited for it
    PAYOUT_AMOUNT_FLAGGED = "payout_amount_flagged"

    # Tier actions
    TIER_PROMOTED = "tier_promoted"
    TIER_DEMOTED = "tier_demoted"
    LOYALTY_TIER_PROMOTED = "loyalty_tier_promoted"

    # Milestone actions
    MILESTONE_ACHIEVED = "milestone_achieved"

    # The reward for bringing a friend
    REFERRAL_REWARD_PAID = "referral_reward_paid"

    # An admin gave somebody their character, or took it off
    CHARACTER_LINKED = "character_linked"
    CHARACTER_UNLINKED = "character_unlinked"

    # Review actions
    REVIEW_REMINDER_SENT = "review_reminder_sent"

    # SLA actions
    SLA_ALERT_SENT = "sla_alert_sent"


class AuditLog(Base):
    """Audit log entry for tracking admin actions."""
    __tablename__ = "audit_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Who performed the action
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    user_name = Column(String(100))  # Cached for display
    user_role = Column(String(50))

    # Action details
    action = Column(String(100), nullable=False)
    resource_type = Column(String(50))  # e.g., "order", "user", "service"
    resource_id = Column(String(100))   # ID of affected resource
    resource_name = Column(String(200)) # e.g., order number, username

    # Additional context
    details = Column(JSON, default=dict)  # Flexible JSON for action-specific data
    ip_address = Column(String(45))
    user_agent = Column(String(500))

    # Timestamps
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    # Relationships
    user = relationship("User", foreign_keys=[user_id])


class WebhookEventType(str, enum.Enum):
    """Types of events that can trigger webhooks."""
    ORDER_CREATED = "order.created"
    ORDER_CONFIRMED = "order.confirmed"
    ORDER_ASSIGNED = "order.assigned"
    ORDER_IN_PROGRESS = "order.in_progress"
    ORDER_COMPLETED = "order.completed"
    ORDER_CANCELLED = "order.cancelled"

    PAYMENT_RECEIVED = "payment.received"
    REFUND_ISSUED = "payment.refund"

    DISPUTE_CREATED = "dispute.created"
    DISPUTE_RESOLVED = "dispute.resolved"

    BOOSTER_APPROVED = "booster.approved"

    CUSTOMER_REGISTERED = "customer.registered"


class Webhook(Base):
    """Webhook configuration for external integrations."""
    __tablename__ = "webhooks"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Webhook configuration
    name = Column(String(100), nullable=False)
    url = Column(String(500), nullable=False)
    secret = Column(String(100))  # For HMAC signature verification

    # Event subscriptions (stored as JSON array)
    events = Column(JSON, default=list)  # List of WebhookEventType values

    # Status
    is_active = Column(Boolean, default=True)

    # Metadata
    description = Column(Text)
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    # Delivery tracking
    last_triggered_at = Column(DateTime)
    last_success_at = Column(DateTime)
    last_failure_at = Column(DateTime)
    failure_count = Column(Integer, default=0)

    # Relationships
    creator = relationship("User", foreign_keys=[created_by])
    delivery_logs = relationship("WebhookDelivery", back_populates="webhook", cascade="all, delete-orphan")


class WebhookDeliveryStatus(str, enum.Enum):
    """Status of webhook delivery attempt."""
    PENDING = "pending"
    SUCCESS = "success"
    FAILED = "failed"
    RETRYING = "retrying"


class WebhookDelivery(Base):
    """Log of webhook delivery attempts."""
    __tablename__ = "webhook_deliveries"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    webhook_id = Column(UUID(as_uuid=True), ForeignKey("webhooks.id", ondelete="CASCADE"), nullable=False)

    # Event info
    event_type = Column(String(50), nullable=False)
    payload = Column(JSON, nullable=False)

    # Delivery status
    status = Column(Enum(WebhookDeliveryStatus), default=WebhookDeliveryStatus.PENDING)
    response_status = Column(Integer)  # HTTP status code
    response_body = Column(Text)
    error_message = Column(Text)

    # Retry tracking
    attempt_count = Column(Integer, default=0)
    next_retry_at = Column(DateTime)

    # Timestamps
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    delivered_at = Column(DateTime)

    # Relationships
    webhook = relationship("Webhook", back_populates="delivery_logs")
