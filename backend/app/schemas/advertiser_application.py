from pydantic import BaseModel, ConfigDict, field_validator
from datetime import datetime
from uuid import UUID
import html
from app.models.advertiser_application import AdvertiserApplicationStatus


def sanitize_string(value: str, max_length: int = 500) -> str:
    """Sanitize input string to prevent XSS."""
    if not value:
        return value
    sanitized = html.escape(value.strip())
    return sanitized[:max_length]


class AdvertiserApplicationCreate(BaseModel):
    model_config = ConfigDict(strict=True)

    discord_id: str
    discord_username: str
    character_name: str
    character_realm: str
    region: str
    experience_level: str
    previous_communities: str | None = None
    languages: list[str]
    availability: str
    why_join: str

    @field_validator('discord_id')
    @classmethod
    def validate_discord_id(cls, v):
        if not v or not v.strip():
            raise ValueError("Discord ID is required")
        return v.strip()

    @field_validator('discord_username')
    @classmethod
    def validate_discord_username(cls, v):
        return sanitize_string(v, max_length=100)

    @field_validator('character_name')
    @classmethod
    def validate_character_name(cls, v):
        return sanitize_string(v, max_length=100)

    @field_validator('character_realm')
    @classmethod
    def validate_character_realm(cls, v):
        return sanitize_string(v, max_length=100)

    @field_validator('region')
    @classmethod
    def validate_region(cls, v):
        if v.upper() not in ['EU', 'US', 'KR', 'TW']:
            raise ValueError("Region must be EU, US, KR, or TW")
        return v.upper()

    @field_validator('experience_level')
    @classmethod
    def validate_experience(cls, v):
        valid_levels = ['none', 'some', 'experienced', 'veteran']
        if v.lower() not in valid_levels:
            raise ValueError(f"Experience level must be one of: {', '.join(valid_levels)}")
        return v.lower()

    @field_validator('availability')
    @classmethod
    def validate_availability(cls, v):
        valid_options = ['5-10', '10-20', '20-30', '30+']
        if v not in valid_options:
            raise ValueError(f"Availability must be one of: {', '.join(valid_options)}")
        return v

    @field_validator('languages')
    @classmethod
    def validate_languages(cls, v):
        if not v or len(v) == 0:
            raise ValueError("Please specify at least one language")
        return [sanitize_string(lang, max_length=50) for lang in v[:10]]

    @field_validator('why_join')
    @classmethod
    def validate_why_join(cls, v):
        if not v or len(v.strip()) < 20:
            raise ValueError("Please provide more detail about why you want to join (at least 20 characters)")
        return sanitize_string(v, max_length=2000)

    @field_validator('previous_communities')
    @classmethod
    def validate_previous_communities(cls, v):
        if v:
            return sanitize_string(v, max_length=500)
        return v


class AdvertiserApplicationReview(BaseModel):
    model_config = ConfigDict(strict=True)

    approved: bool
    admin_notes: str | None = None

    @field_validator('admin_notes')
    @classmethod
    def validate_notes(cls, v):
        if v:
            return sanitize_string(v, max_length=2000)
        return v


class AdvertiserApplicationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    discord_id: str
    discord_username: str
    discord_message_id: str | None
    character_name: str
    character_realm: str
    region: str
    experience_level: str
    previous_communities: str | None
    languages: list[str]
    availability: str
    why_join: str
    status: AdvertiserApplicationStatus
    reviewed_by: UUID | None
    reviewed_at: datetime | None
    admin_notes: str | None
    created_at: datetime
    updated_at: datetime


class AdvertiserApplicationMessageUpdate(BaseModel):
    model_config = ConfigDict(strict=True)

    discord_message_id: str


class AdvertiserApplicationStatusCheck(BaseModel):
    has_applied: bool
    status: AdvertiserApplicationStatus | None = None
    applied_at: datetime | None = None
    can_reapply: bool = True
    is_advertiser: bool = False
