"""Operations models for scheduling, disputes, capacity, and SLA monitoring."""
import uuid
import enum
from datetime import datetime, timezone
from sqlalchemy import (
    Column, String, Integer, Boolean, DateTime, Text, ForeignKey,
    Enum as SQLEnum, JSON, Float, UniqueConstraint
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


# ==================== BOOSTER SHIFT SCHEDULING ====================

class ShiftStatus(str, enum.Enum):
    AVAILABLE = "available"      # Booster signed up, slot open
    BOOKED = "booked"            # Booster is working during this shift
    COMPLETED = "completed"      # Shift ended
    CANCELLED = "cancelled"      # Booster cancelled


class BoosterShift(Base):
    """Booster availability shifts for scheduling."""
    __tablename__ = "booster_shifts"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    booster_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), index=True
    )

    # Shift timing
    start_time: Mapped[datetime] = mapped_column(DateTime, index=True)
    end_time: Mapped[datetime] = mapped_column(DateTime)

    # Shift details
    status: Mapped[ShiftStatus] = mapped_column(
        SQLEnum(ShiftStatus), default=ShiftStatus.AVAILABLE
    )
    specialties: Mapped[list] = mapped_column(JSON, default=list)  # ["mythic_plus", "raid"]
    max_orders: Mapped[int] = mapped_column(Integer, default=3)  # Max concurrent orders

    # Tracking
    orders_taken: Mapped[int] = mapped_column(Integer, default=0)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )

    # Relationships
    booster = relationship("User", foreign_keys=[booster_id])


class ShiftTemplate(Base):
    """Recurring shift templates for easy scheduling."""
    __tablename__ = "shift_templates"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    booster_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), index=True
    )

    name: Mapped[str] = mapped_column(String(100))  # "Weekday Evenings"

    # Weekly schedule (0=Monday, 6=Sunday)
    days_of_week: Mapped[list] = mapped_column(JSON, default=list)  # [0, 1, 2, 3, 4]
    start_hour: Mapped[int] = mapped_column(Integer)  # 18 (6 PM)
    end_hour: Mapped[int] = mapped_column(Integer)    # 23 (11 PM)

    specialties: Mapped[list] = mapped_column(JSON, default=list)
    max_orders: Mapped[int] = mapped_column(Integer, default=3)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


# ==================== AUTO-ASSIGN SETTINGS ====================

class AutoAssignConfig(Base):
    """Configuration for automatic booster assignment algorithm."""
    __tablename__ = "auto_assign_config"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )

    # Feature toggle
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=False)

    # Weights for scoring (must sum to 100)
    weight_specialty: Mapped[int] = mapped_column(Integer, default=30)    # Matches service category
    weight_rating: Mapped[int] = mapped_column(Integer, default=25)       # Higher rating = better
    weight_workload: Mapped[int] = mapped_column(Integer, default=20)     # Fewer orders = better
    weight_availability: Mapped[int] = mapped_column(Integer, default=15) # On shift = better
    weight_response_time: Mapped[int] = mapped_column(Integer, default=10) # Faster response = better

    # Thresholds
    min_rating: Mapped[float] = mapped_column(Float, default=4.0)  # Min rating to auto-assign
    max_concurrent_orders: Mapped[int] = mapped_column(Integer, default=5)  # Max orders per booster

    # Fallback
    fallback_to_roll: Mapped[bool] = mapped_column(Boolean, default=True)  # If no match, use roll

    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )


# ==================== DISPUTE RESOLUTION ====================

class DisputeStatus(str, enum.Enum):
    OPEN = "open"                # Just submitted
    UNDER_REVIEW = "under_review"  # Admin is investigating
    AWAITING_RESPONSE = "awaiting_response"  # Waiting for party response
    RESOLVED = "resolved"        # Issue resolved
    ESCALATED = "escalated"      # Needs higher authority
    CLOSED = "closed"            # Closed without resolution


class DisputeCategory(str, enum.Enum):
    SERVICE_QUALITY = "service_quality"    # Boost wasn't done properly
    WRONG_SERVICE = "wrong_service"        # Wrong service was delivered
    COMMUNICATION = "communication"        # Booster was unresponsive
    TIMING = "timing"                      # Took too long
    PAYMENT = "payment"                    # Payment issues
    ACCOUNT_ISSUE = "account_issue"        # Something happened to account
    BEHAVIOR = "behavior"                  # Inappropriate behavior
    OTHER = "other"


class DisputeResolution(str, enum.Enum):
    FULL_REFUND = "full_refund"
    PARTIAL_REFUND = "partial_refund"
    REDO_SERVICE = "redo_service"
    BOOSTER_WARNING = "booster_warning"
    BOOSTER_SUSPENDED = "booster_suspended"
    NO_ACTION = "no_action"
    CUSTOMER_BANNED = "customer_banned"


class Dispute(Base):
    """Customer disputes and complaints."""
    __tablename__ = "disputes"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )

    # Related entities
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id"), index=True
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), index=True
    )
    booster_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )

    # Dispute details
    category: Mapped[DisputeCategory] = mapped_column(SQLEnum(DisputeCategory))
    subject: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)

    # Status tracking
    status: Mapped[DisputeStatus] = mapped_column(
        SQLEnum(DisputeStatus), default=DisputeStatus.OPEN
    )
    priority: Mapped[int] = mapped_column(Integer, default=1)  # 1=low, 2=medium, 3=high

    # Assignment
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )

    # Resolution
    resolution_type: Mapped[DisputeResolution | None] = mapped_column(
        SQLEnum(DisputeResolution), nullable=True
    )
    resolution_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    refund_amount: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Discord integration
    discord_channel_id: Mapped[str | None] = mapped_column(String(50), nullable=True)

    # Auto-captured context snapshot (frozen at dispute creation time)
    context_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), index=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Relationships
    order = relationship("Order", foreign_keys=[order_id])
    customer = relationship("User", foreign_keys=[customer_id])
    booster = relationship("User", foreign_keys=[booster_id])
    assigned_admin = relationship("User", foreign_keys=[assigned_to])
    evidence = relationship("DisputeEvidence", back_populates="dispute", cascade="all, delete-orphan")
    messages = relationship("DisputeMessage", back_populates="dispute", cascade="all, delete-orphan")


class DisputeEvidence(Base):
    """Evidence attached to disputes (screenshots, logs)."""
    __tablename__ = "dispute_evidence"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    dispute_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("disputes.id", ondelete="CASCADE"), index=True
    )

    uploaded_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id")
    )

    file_url: Mapped[str] = mapped_column(String(500))
    file_type: Mapped[str] = mapped_column(String(50))  # image, video, document
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    # Relationships
    dispute = relationship("Dispute", back_populates="evidence")
    uploader = relationship("User", foreign_keys=[uploaded_by])


class DisputeMessage(Base):
    """Messages/comments on disputes."""
    __tablename__ = "dispute_messages"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    dispute_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("disputes.id", ondelete="CASCADE"), index=True
    )

    author_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id")
    )

    message: Mapped[str] = mapped_column(Text)
    is_internal: Mapped[bool] = mapped_column(Boolean, default=False)  # Admin-only notes

    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    # Relationships
    dispute = relationship("Dispute", back_populates="messages")
    author = relationship("User", foreign_keys=[author_id])


# ==================== CAPACITY/INVENTORY LIMITS ====================

class ServiceCapacity(Base):
    """Capacity limits per service."""
    __tablename__ = "service_capacities"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    service_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("services.id", ondelete="CASCADE"), unique=True
    )

    # Limits
    max_daily_orders: Mapped[int | None] = mapped_column(Integer, nullable=True)  # None = unlimited
    max_weekly_orders: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_concurrent_orders: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Current counts (updated by triggers/service)
    current_daily: Mapped[int] = mapped_column(Integer, default=0)
    current_weekly: Mapped[int] = mapped_column(Integer, default=0)
    current_concurrent: Mapped[int] = mapped_column(Integer, default=0)

    # Reset tracking
    daily_reset_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    weekly_reset_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )

    # Relationships
    service = relationship("Service")


class BoosterCapacity(Base):
    """Capacity limits per booster."""
    __tablename__ = "booster_capacities"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    booster_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), unique=True
    )

    # Limits (can override global defaults)
    max_concurrent_orders: Mapped[int] = mapped_column(Integer, default=5)
    max_daily_orders: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Current state
    current_concurrent: Mapped[int] = mapped_column(Integer, default=0)
    current_daily: Mapped[int] = mapped_column(Integer, default=0)
    daily_reset_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Specialty limits (optional)
    specialty_limits: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # e.g., {"mythic_plus": 3, "raid": 2}

    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )

    # Relationships
    booster = relationship("User")


# ==================== SLA MONITORING ====================

class SLAConfig(Base):
    """SLA configuration per service category."""
    __tablename__ = "sla_configs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )

    # Can be global (service_id=None) or per-service
    service_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("services.id", ondelete="CASCADE"), nullable=True, unique=True
    )
    category: Mapped[str | None] = mapped_column(String(50), nullable=True)  # Or per-category

    # Time limits (in minutes)
    max_assignment_time: Mapped[int] = mapped_column(Integer, default=60)      # Time to assign booster
    max_start_time: Mapped[int] = mapped_column(Integer, default=120)          # Time for booster to start
    max_completion_time: Mapped[int | None] = mapped_column(Integer, nullable=True)  # Total completion time

    # Warning thresholds (percentage of max time)
    warning_threshold: Mapped[int] = mapped_column(Integer, default=75)  # Warn at 75%
    critical_threshold: Mapped[int] = mapped_column(Integer, default=90)  # Critical at 90%

    # Actions
    auto_reassign_on_breach: Mapped[bool] = mapped_column(Boolean, default=False)
    notify_admin_on_warning: Mapped[bool] = mapped_column(Boolean, default=True)
    notify_admin_on_breach: Mapped[bool] = mapped_column(Boolean, default=True)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )


class SLABreachStatus(str, enum.Enum):
    WARNING = "warning"
    BREACHED = "breached"
    RESOLVED = "resolved"


class SLABreach(Base):
    """Tracked SLA breaches for orders."""
    __tablename__ = "sla_breaches"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id"), index=True
    )
    sla_config_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sla_configs.id"), nullable=True
    )

    breach_type: Mapped[str] = mapped_column(String(50))  # assignment, start, completion
    status: Mapped[SLABreachStatus] = mapped_column(
        SQLEnum(SLABreachStatus), default=SLABreachStatus.WARNING
    )

    # Timing
    expected_by: Mapped[datetime] = mapped_column(DateTime)
    actual_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    time_over_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Notifications
    admin_notified: Mapped[bool] = mapped_column(Boolean, default=False)
    customer_notified: Mapped[bool] = mapped_column(Boolean, default=False)

    # Resolution
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    resolution_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    # Relationships
    order = relationship("Order")


# Definitions for export
DISPUTE_PRIORITY_LABELS = {
    1: "Low",
    2: "Medium",
    3: "High"
}

SLA_BREACH_TYPES = {
    "assignment": "Booster Assignment",
    "start": "Service Start",
    "completion": "Service Completion"
}
