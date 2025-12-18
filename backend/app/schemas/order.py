from pydantic import BaseModel, field_validator
from uuid import UUID
from datetime import datetime
import re
import html
from app.models.order import OrderStatus, Faction, Region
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
    service_id: UUID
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
    pass


class OrderUpdate(BaseModel):
    status: OrderStatus | None = None
    booster_id: UUID | None = None
    notes: str | None = None
    discord_channel_id: str | None = None


class OrderResponse(OrderBase):
    id: UUID
    order_number: str
    service_id: UUID | None  # Override to allow NULL (deleted services)
    customer_id: UUID
    booster_id: UUID | None
    status: OrderStatus
    total_gold: int
    gold_paid: int
    discord_channel_id: str | None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None

    class Config:
        from_attributes = True


class OrderDetailResponse(OrderResponse):
    customer: UserResponse
    booster: UserResponse | None
    service: ServiceResponse

    class Config:
        from_attributes = True


class OrderListResponse(BaseModel):
    orders: list[OrderResponse]
    total: int
    page: int
    page_size: int
