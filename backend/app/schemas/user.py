from pydantic import BaseModel, ConfigDict, Field, field_validator
from uuid import UUID
from datetime import datetime
from app.models.user import UserRole


class UserBase(BaseModel):
    discord_username: str
    battle_tag: str | None = None
    email: str | None = None


class UserCreate(UserBase):
    model_config = ConfigDict(strict=True)

    discord_id: str
    discord_avatar: str | None = None


class UserUpdate(BaseModel):
    model_config = ConfigDict()  # strict=True removed: has UserRole enum that fails FastAPI validate_python in strict mode

    battle_tag: str | None = Field(None, max_length=50)
    email: str | None = Field(None, max_length=254)
    role: UserRole | None = None
    is_available: bool | None = None
    is_banned: bool | None = None
    ban_reason: str | None = Field(None, max_length=500)
    email_order_updates: bool | None = None
    email_marketing: bool | None = None
    wow_roles: list[str] | None = None

    @field_validator('wow_roles')
    @classmethod
    def validate_wow_roles(cls, v):
        if v is not None:
            if len(v) > 20:
                raise ValueError("Maximum 20 roles allowed")
            return [r[:50] for r in v]
        return v


class UserResponse(UserBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    discord_id: str
    discord_avatar: str | None
    role: UserRole
    is_available: bool
    is_banned: bool = False
    ban_reason: str | None = None
    is_guild_member: bool = False
    discord_roles: str | None = None  # JSON array of Discord role IDs for multi-role access
    referral_code: str | None = None
    total_completed: int = 0
    average_rating: float | None = None
    email_order_updates: bool = True
    email_marketing: bool = False
    wow_roles: list[str] | None = None
    created_at: datetime
    updated_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse
