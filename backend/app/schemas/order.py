from pydantic import BaseModel, ConfigDict, field_validator
from uuid import UUID
from datetime import datetime
import re
import html
from app.models.order import OrderStatus, Faction, Region, BoosterRole, OrderBoosterStatus, AssemblyStatus, PaymentStatus
from app.schemas.user import UserResponse
from app.schemas.service import ServiceResponse


def sanitize_string(value: str, max_length: int = 500) -> str:
    """Sanitize string input to prevent XSS and limit length."""
    if not value:
        return value
    # HTML escape to prevent XSS
    sanitized = html.escape(value.strip())
    # Limit length
    return sanitized[:max_length]


def validate_wow_name(value: str) -> str:
    """Validate WoW character/realm names (alphanumeric, spaces, apostrophes, hyphens, underscores)."""
    if not value:
        return value
    # WoW names can contain letters, numbers, spaces, apostrophes, hyphens, underscores
    sanitized = value.strip()
    if not re.match(r"^[a-zA-Z0-9\s'\-_àáâãäåæçèéêëìíîïðñòóôõöøùúûüýþÿ]+$", sanitized):
        raise ValueError("Name contains invalid characters")
    if len(sanitized) > 50:
        raise ValueError("Name is too long (max 50 characters)")
    return sanitized


class OrderBase(BaseModel):
    service_id: UUID | None = None  # Optional for bundle orders
    bundle_id: UUID | None = None  # For bundle orders
    character_name: str
    character_realm: str
    character_class: str | None = None
    faction: Faction
    region: Region
    selected_options: dict | None = None
    notes: str | None = None

    @field_validator('character_name', 'character_realm')
    @classmethod
    def validate_names(cls, v):
        return validate_wow_name(v)

    @field_validator('character_class')
    @classmethod
    def validate_class(cls, v):
        if v is None:
            return v
        return validate_wow_name(v)

    @field_validator('notes')
    @classmethod
    def validate_notes(cls, v):
        if v is None:
            return v
        return sanitize_string(v, max_length=2000)


class OrderCreate(OrderBase):
    model_config = ConfigDict()  # strict=True removed: FastAPI uses validate_python on parsed JSON dicts, and strict mode rejects string-to-UUID/Enum coercion

    referral_code: str | None = None  # Optional referral code for affiliate tracking
    use_affiliate_balance: bool = False  # Apply affiliate balance as discount
    affiliate_balance_amount: int | None = None  # Specific amount to use (optional, defaults to max available)

    @field_validator('referral_code')
    @classmethod
    def validate_referral_code(cls, v):
        if v is None:
            return v
        # Clean and uppercase the code
        return v.strip().upper()[:20]


class OrderUpdate(BaseModel):
    model_config = ConfigDict()  # strict=True removed: same reason as OrderCreate

    status: OrderStatus | None = None
    booster_id: UUID | None = None
    advertiser_id: UUID | None = None
    notes: str | None = None
    discord_channel_id: str | None = None


class OrderRollResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    booster_id: UUID
    booster_username: str | None = None
    roll_value: int
    rolled_at: datetime


class OrderBoosterResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    order_id: UUID
    booster_id: UUID
    role: BoosterRole
    status: OrderBoosterStatus
    payout_amount: int | None = None
    payment_status: PaymentStatus = PaymentStatus.UNPAID
    invited_at: datetime
    accepted_at: datetime | None = None
    completed_at: datetime | None = None
    invitation_expires_at: datetime | None = None
    booster_discord_username: str | None = None
    booster_discord_avatar: str | None = None


class OrderResponse(OrderBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    order_number: str
    service_id: UUID | None  # Override to allow NULL (deleted services)
    customer_id: UUID
    booster_id: UUID | None
    advertiser_id: UUID | None = None
    status: OrderStatus
    total_gold: int
    gold_paid: int
    discord_channel_id: str | None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None
    # Roll system fields
    roll_ends_at: datetime | None = None
    roll_count: int = 0
    # Multi-booster assembly fields
    assembly_status: AssemblyStatus | None = None
    required_boosters: int = 1
    role_template_override: dict | None = None
    # Customer Discord info
    customer_discord_username: str | None = None
    customer_discord_avatar: str | None = None


class OrderDetailResponse(OrderResponse):
    model_config = ConfigDict(from_attributes=True)

    customer: UserResponse
    booster: UserResponse | None
    service: ServiceResponse
    order_boosters: list[OrderBoosterResponse] = []


class OrderListResponse(BaseModel):
    orders: list[OrderResponse]
    total: int
    page: int
    page_size: int


class OrderRollCreate(BaseModel):
    """Request to roll on an order."""
    model_config = ConfigDict(strict=True)


class OrderRollResult(BaseModel):
    """Result of a roll attempt."""
    order_id: UUID
    order_number: str
    roll_value: int
    current_rolls: list[OrderRollResponse]
    roll_ends_at: datetime | None


class StartRollRequest(BaseModel):
    """Request to start rolling for an order (admin only)."""
    model_config = ConfigDict(strict=True)

    roll_duration_minutes: int = 5  # Default 5 minutes


class RollWinnerResponse(BaseModel):
    """Response when determining roll winner."""
    order_id: UUID
    order_number: str
    winner_id: UUID | None
    winner_username: str | None
    winning_roll: int | None
    all_rolls: list[OrderRollResponse]


class AssemblyApproveRequest(BaseModel):
    """Request to approve assembled group and start the order."""
    model_config = ConfigDict(strict=True)


class OrderBoosterListResponse(BaseModel):
    """Response showing all boosters in a multi-booster order."""
    order_id: UUID
    order_number: str
    required_boosters: int
    assembly_status: AssemblyStatus | None = None
    boosters: list[OrderBoosterResponse]
    filled_slots: int
    remaining_slots: int


class InviteBoostersRequest(BaseModel):
    """Request to invite boosters to a multi-booster order."""
    model_config = ConfigDict()

    booster_discord_ids: list[str]


class InviteBoostersResponse(BaseModel):
    """Response after inviting boosters, including per-booster errors."""
    invited: list[OrderBoosterResponse]
    errors: list[dict]


class GroupStatusResponse(BaseModel):
    """Detailed group status for a multi-booster order."""
    order_number: str
    required_boosters: int
    assembly_status: AssemblyStatus | None = None
    boosters: list[OrderBoosterResponse]
    filled_slots: int
    remaining_slots: int
    is_ready: bool
