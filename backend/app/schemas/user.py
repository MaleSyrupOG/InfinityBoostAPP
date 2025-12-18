from pydantic import BaseModel
from uuid import UUID
from datetime import datetime
from app.models.user import UserRole


class UserBase(BaseModel):
    discord_username: str
    battle_tag: str | None = None
    email: str | None = None


class UserCreate(UserBase):
    discord_id: str
    discord_avatar: str | None = None


class UserUpdate(BaseModel):
    battle_tag: str | None = None
    email: str | None = None
    role: UserRole | None = None
    is_available: bool | None = None


class UserResponse(UserBase):
    id: UUID
    discord_id: str
    discord_avatar: str | None
    role: UserRole
    is_available: bool
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse
