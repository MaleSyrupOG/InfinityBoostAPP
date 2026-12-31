from pydantic import BaseModel, ConfigDict, Field, field_validator
from datetime import datetime
from uuid import UUID
from app.models.booster_application import BoosterApplicationStatus, PaymentPreference
from app.models.user import BOOSTER_SPECIALTIES
from app.validation import sanitize_string, validate_discord_id, validate_url


class BoosterApplicationForm(BaseModel):
    """What somebody writes to apply. On the web, who they are is their account."""
    model_config = ConfigDict()  # strict=True removed: has PaymentPreference enum that fails FastAPI validate_python in strict mode

    character_name: str
    character_realm: str
    region: str
    experience_description: str
    specialties: list[str]
    hours_per_week: int
    raiderio_url: str | None = None
    warcraftlogs_url: str | None = None
    payment_preference: PaymentPreference = PaymentPreference.TRADE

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
        if not v or len(v) == 0:
            raise ValueError("Please select at least one specialty")
        for spec in v:
            if spec not in BOOSTER_SPECIALTIES:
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
        if v:
            v = validate_url(v, allowed_domains=["raider.io"])
        return sanitize_string(v, max_length=500) if v else None

    @field_validator('warcraftlogs_url')
    @classmethod
    def validate_warcraftlogs(cls, v):
        if v:
            v = validate_url(v, allowed_domains=["warcraftlogs.com"])
        return sanitize_string(v, max_length=500) if v else None


class BoosterApplicationCreate(BoosterApplicationForm):
    """In Discord, the bot says who applies."""
    discord_id: str
    discord_username: str

    @field_validator('discord_id')
    @classmethod
    def validate_discord_id_field(cls, v):
        if not v or not v.strip():
            raise ValueError("Discord ID is required")
        return validate_discord_id(v)

    @field_validator('discord_username')
    @classmethod
    def validate_discord_username(cls, v):
        return sanitize_string(v, max_length=100)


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
    reviewed_by_name: str | None = None  # only in what the admins read
    reviewed_at: datetime | None
    admin_notes: str | None
    created_at: datetime
    updated_at: datetime


class BoosterApplicationMessageUpdate(BaseModel):
    model_config = ConfigDict(strict=True)

    discord_message_id: str = Field(..., max_length=50)


class BoosterApplicationStatusCheck(BaseModel):
    has_applied: bool
    status: BoosterApplicationStatus | None = None
    applied_at: datetime | None = None
    can_reapply: bool = True
