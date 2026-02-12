from pydantic import BaseModel, ConfigDict
from uuid import UUID
from datetime import datetime
from app.models.service import ServiceCategory, OptionType
from app.schemas.game import GameResponse


class ServiceOptionCreate(BaseModel):
    model_config = ConfigDict()  # strict=True removed: FastAPI validate_python rejects string-to-Enum coercion in strict mode

    name: str
    option_type: OptionType
    choices: dict | None = None
    min_value: int | None = None
    max_value: int | None = None
    price_per_unit: int | None = None
    boolean_price: int | None = None
    is_required: bool = False
    sort_order: int = 0


class ServiceOptionResponse(ServiceOptionCreate):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    service_id: UUID


class ServiceBase(BaseModel):
    name: str
    category: ServiceCategory
    description: str
    price_eu: int = 0
    price_us: int = 0
    price_kr: int = 0
    price_tw: int = 0
    is_active: bool = True
    image_url: str | None = None
    sort_order: int = 0
    default_boosters_required: int = 1
    role_template: dict | None = None
    invitation_timeout_minutes: int | None = None
    game_id: UUID | None = None


class ServiceCreate(ServiceBase):
    model_config = ConfigDict()  # strict=True removed: inherits ServiceCategory enum from ServiceBase

    options: list[ServiceOptionCreate] | None = None


class ServiceUpdate(BaseModel):
    model_config = ConfigDict()  # strict=True removed: has ServiceCategory enum

    name: str | None = None
    category: ServiceCategory | None = None
    description: str | None = None
    price_eu: int | None = None
    price_us: int | None = None
    price_kr: int | None = None
    price_tw: int | None = None
    is_active: bool | None = None
    image_url: str | None = None
    sort_order: int | None = None
    default_boosters_required: int | None = None
    role_template: dict | None = None
    invitation_timeout_minutes: int | None = None
    game_id: UUID | None = None


class GameBrief(BaseModel):
    """Minimal game info embedded in service responses."""
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    subtitle: str | None = None


class ServiceResponse(ServiceBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    created_at: datetime
    options: list[ServiceOptionResponse] = []
    game: GameBrief | None = None
