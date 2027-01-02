"""What is asked of whoever wants to be a booster, an advertiser or both: one form, on the web and in Discord.

What both ask is asked once. Then each one has its own part. The names of the refusals are the ones of the form.
"""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.user import BOOSTER_SPECIALTIES
from app.schemas.advertiser_application import AdvertiserApplicationResponse
from app.schemas.booster_application import BoosterApplicationResponse
from app.validation import sanitize_string, validate_discord_id, validate_url

SHORTEST, LONGEST = 20, 1000  # of a text. The message of the staff in Discord takes the two of an advertiser whole
CODED = 6 * LONGEST  # an apostrophe is saved with six characters, and nothing of what was written is cut


def _said(name: str, value: str, least: int = 1, most: int | None = None) -> str:
    value = value.strip()
    if not value:
        raise ValueError(f"{name} is required")
    if len(value) < least:
        raise ValueError(f"{name} takes {least} characters or more")
    if most and len(value) > most:
        raise ValueError(f"{name} takes {most:,} characters at most")
    return value


def _link(value: str | None, site: str) -> str | None:
    """As it is copied from the browser, https:// can be missing."""
    value = (value or "").strip()
    if not value:
        return None
    return validate_url(value if "://" in value else f"https://{value}", allowed_domains=[site])


class BoosterPart(BaseModel):
    model_config = ConfigDict(strict=True)

    specialties: list[str] = Field(max_length=len(BOOSTER_SPECIALTIES))
    raiderio_url: str | None = None
    warcraftlogs_url: str | None = None

    @field_validator("specialties")
    @classmethod
    def validate_specialties(cls, v):
        if not v:
            raise ValueError("Specialties is required")
        for one in v:
            if one not in BOOSTER_SPECIALTIES:
                raise ValueError(f"Invalid specialty: {one}")
        return v

    @field_validator("raiderio_url")
    @classmethod
    def validate_raiderio(cls, v):
        return sanitize_string(_link(v, "raider.io"), max_length=500)

    @field_validator("warcraftlogs_url")
    @classmethod
    def validate_warcraftlogs(cls, v):
        return sanitize_string(_link(v, "warcraftlogs.com"), max_length=500)


class AdvertiserPart(BaseModel):
    model_config = ConfigDict(strict=True)

    languages: list[str] = Field(max_length=50)
    previous_communities: str | None = None
    why_join: str

    @field_validator("languages")
    @classmethod
    def validate_languages(cls, v):
        said = [one.strip() for one in v if one.strip()]
        if not said:
            raise ValueError("Languages is required")
        _said("Languages", ",".join(said), most=200)  # what the box takes: as many as they speak
        return [sanitize_string(one, max_length=CODED) for one in said]

    @field_validator("previous_communities")
    @classmethod
    def validate_previous_communities(cls, v):
        return sanitize_string(_said("Communities", v, most=300), max_length=CODED) if v and v.strip() else None

    @field_validator("why_join")
    @classmethod
    def validate_why_join(cls, v):
        return sanitize_string(_said("Why You Want to Join", v, SHORTEST, LONGEST), max_length=CODED)


class ApplicationForm(BaseModel):
    """On the web, who they are is their account."""
    model_config = ConfigDict(strict=True)

    character_name: str
    character_realm: str
    region: str
    experience_description: str
    hours_per_week: int
    booster: BoosterPart | None = None
    advertiser: AdvertiserPart | None = None

    @field_validator("character_name")
    @classmethod
    def validate_character_name(cls, v):
        return sanitize_string(_said("Main Character", v), max_length=100)

    @field_validator("character_realm")
    @classmethod
    def validate_character_realm(cls, v):
        return sanitize_string(_said("Realm", v), max_length=100)

    @field_validator("region")
    @classmethod
    def validate_region(cls, v):
        if v.upper() not in ("EU", "US", "KR", "TW"):
            raise ValueError("Region must be EU, US, KR, or TW")
        return v.upper()

    @field_validator("experience_description")
    @classmethod
    def validate_experience(cls, v):
        return sanitize_string(_said("Experience", v, SHORTEST, LONGEST), max_length=CODED)

    @field_validator("hours_per_week")
    @classmethod
    def validate_hours(cls, v):
        if not 1 <= v <= 168:
            raise ValueError("Hours a Week is a number from 1 to 168")
        return v

    @model_validator(mode="after")
    def for_something(self):
        if not (self.booster or self.advertiser):
            raise ValueError("Say if you want to be a booster, an advertiser or both")
        return self


class DiscordApplicationForm(ApplicationForm):
    """In Discord, the bot says who applies."""
    discord_id: str
    discord_username: str

    @field_validator("discord_id")
    @classmethod
    def validate_discord_id_field(cls, v):
        return validate_discord_id(_said("Discord ID", v))

    @field_validator("discord_username")
    @classmethod
    def validate_discord_username(cls, v):
        return sanitize_string(v, max_length=100)


class SentApplications(BaseModel):
    """The ones that were sent."""
    booster: BoosterApplicationResponse | None = None
    advertiser: AdvertiserApplicationResponse | None = None


class ApplicationState(BaseModel):
    """`open`: it can be sent, and there is nothing to say of another one. `refused`: the last one was not approved, and it can be sent again."""
    state: Literal["open", "waiting", "refused", "has_role"]
    applied_at: datetime | None = None
    answered_at: datetime | None = None


class ApplicationStates(BaseModel):
    booster: ApplicationState
    advertiser: ApplicationState
