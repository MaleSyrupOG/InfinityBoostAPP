from pydantic import BaseModel, ConfigDict, Field, field_validator
from uuid import UUID
from datetime import datetime

from app.validation import KindsOfService, SmallTexts


class GameCreate(BaseModel):
    name: str = Field(..., max_length=100)
    slug: str = Field(..., max_length=50)
    subtitle: str | None = Field(None, max_length=100)
    description: str | None = Field(None, max_length=2000)
    image_url: str | None = Field(None, max_length=500)
    is_active: bool = True
    sort_order: int = Field(0, ge=0, le=9999)
    categories: KindsOfService | None = None
    currency_name: str = Field("Gold", max_length=50)
    regions: SmallTexts | None = None

    @field_validator('slug')
    @classmethod
    def validate_slug(cls, v):
        import re
        if not re.match(r'^[a-z0-9-]+$', v):
            raise ValueError("Slug must contain only lowercase letters, digits, and hyphens")
        return v


class GameUpdate(BaseModel):
    # What is not sent stays as it was. A null is only for what a game can be without.
    name: str = Field(None, max_length=100)
    slug: str = Field(None, max_length=50)
    subtitle: str | None = Field(None, max_length=100)
    description: str | None = Field(None, max_length=2000)
    image_url: str | None = Field(None, max_length=500)
    is_active: bool = None
    sort_order: int = Field(None, ge=0, le=9999)
    categories: KindsOfService | None = None
    currency_name: str = Field(None, max_length=50)
    regions: SmallTexts | None = None

    @field_validator('slug')
    @classmethod
    def validate_slug(cls, v):
        import re
        if not re.match(r'^[a-z0-9-]+$', v):
            raise ValueError("Slug must contain only lowercase letters, digits, and hyphens")
        return v


class GameResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    subtitle: str | None = None
    description: str | None = None
    image_url: str | None = None
    is_active: bool
    sort_order: int
    categories: list[str] | None = None
    currency_name: str = "Gold"
    regions: list[str] | None = None
    created_at: datetime
    service_count: int = 0
