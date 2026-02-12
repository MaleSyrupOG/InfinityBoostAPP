from pydantic import BaseModel, ConfigDict
from uuid import UUID
from datetime import datetime


class GameCreate(BaseModel):
    name: str
    slug: str
    subtitle: str | None = None
    description: str | None = None
    image_url: str | None = None
    is_active: bool = True
    sort_order: int = 0


class GameUpdate(BaseModel):
    name: str | None = None
    slug: str | None = None
    subtitle: str | None = None
    description: str | None = None
    image_url: str | None = None
    is_active: bool | None = None
    sort_order: int | None = None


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
    created_at: datetime
    service_count: int = 0
