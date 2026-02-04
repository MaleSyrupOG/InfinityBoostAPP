from pydantic import BaseModel, ConfigDict, field_validator
from datetime import datetime
from uuid import UUID
import html
from app.models.booster_application import BoosterApplicationStatus, PaymentPreference


def sanitize_string(value: str, max_length: int = 500) -> str:
    """Sanitize input string to prevent XSS."""
    if not value:
        return value
    sanitized = html.escape(value.strip())
    return sanitized[:max_length]


class BoosterApplicationCreate(BaseModel):
    model_config = ConfigDict(strict=True)

    discord_id: str
    discord_username: str
    character_name: str
    character_realm: str
    region: str
    experience_description: str
    specialties: list[str]
    hours_per_week: int
    raiderio_url: str | None = None
    warcraftlogs_url: str | None = None
    payment_preference: PaymentPreference = PaymentPreference.TRADE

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

    @field_validator('experience_description')
    @classmethod
    def validate_experience(cls, v):
        if not v or len(v.strip()) < 20:
            raise ValueError("Please provide more detail about your experience (at least 20 characters)")
        return sanitize_string(v, max_length=2000)

    @field_validator('specialties')
    @classmethod
    def validate_specialties(cls, v):
        valid_specialties = ['mythic_plus', 'raid', 'pvp', 'leveling', 'achievement']
        if not v or len(v) == 0:
            raise ValueError("Please select at least one specialty")
        for spec in v:
            if spec not in valid_specialties:
                raise ValueError(f"Invalid specialty: {spec}")
        return v

    @field_validator('hours_per_week')
    @classmethod
    def validate_hours(cls, v):
        if v < 1 or v > 168:
            raise ValueError("Hours per week must be between 1 and 168")
        return v

    @field_validator('raiderio_url')
    @classmethod
    def validate_raiderio(cls, v):
        if v and 'raider.io' not in v.lower():
            raise ValueError("Invalid Raider.io URL")
        return sanitize_string(v, max_length=500) if v else None

    @field_validator('warcraftlogs_url')
    @classmethod
    def validate_warcraftlogs(cls, v):
        if v and 'warcraftlogs.com' not in v.lower():
            raise ValueError("Invalid Warcraftlogs URL")
        return sanitize_string(v, max_length=500) if v else None


class BoosterApplicationReview(BaseModel):
    model_config = ConfigDict(strict=True)

    approved: bool
    admin_notes: str | None = None

    @field_validator('admin_notes')
    @classmethod
    def validate_notes(cls, v):
        if v:
            return sanitize_string(v, max_length=2000)
        return v


class BoosterApplicationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    discord_id: str
    discord_username: str
    discord_message_id: str | None
    character_name: str
    character_realm: str
    region: str
    experience_description: str
    specialties: list[str]
    hours_per_week: int
    raiderio_url: str | None
    warcraftlogs_url: str | None
    payment_preference: PaymentPreference
    status: BoosterApplicationStatus
    reviewed_by: UUID | None
    reviewed_at: datetime | None
    admin_notes: str | None
    created_at: datetime
    updated_at: datetime


class BoosterApplicationMessageUpdate(BaseModel):
    model_config = ConfigDict(strict=True)

    discord_message_id: str


class BoosterApplicationStatusCheck(BaseModel):
    has_applied: bool
    status: BoosterApplicationStatus | None = None
    applied_at: datetime | None = None
    can_reapply: bool = True
    is_booster: bool = False
