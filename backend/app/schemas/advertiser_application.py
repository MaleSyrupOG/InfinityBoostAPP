from pydantic import BaseModel, ConfigDict, Field, field_validator
from datetime import datetime
from uuid import UUID
from app.models.advertiser_application import AdvertiserApplicationStatus
from app.schemas.booster_application import OtherApplication
from app.validation import sanitize_string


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
    experience_description: str
    hours_per_week: int
    languages: list[str]
    previous_communities: str | None
    why_join: str
    status: AdvertiserApplicationStatus
    reviewed_by: UUID | None
    reviewed_by_name: str | None = None  # only in what the admins read
    reviewed_at: datetime | None
    admin_notes: str | None
    created_at: datetime
    updated_at: datetime
    other: OtherApplication | None = None  # only what the staff reads says it


class AdvertiserApplicationMessageUpdate(BaseModel):
    model_config = ConfigDict(strict=True)

    discord_message_id: str = Field(..., max_length=50)
