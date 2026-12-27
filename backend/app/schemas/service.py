from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from uuid import UUID
from datetime import datetime
from app.models.order import Region
from app.models.service import MAX_QUANTITY, ServiceCategory, OptionType
from app.schemas.game import GameResponse
from app.validation import validate_dict_size


class CategoryResponse(BaseModel):
    """Category metadata with service count."""
    name: str
    slug: str
    icon: str
    service_count: int


MAX_INTEGER = 2_147_483_647  # what the column of a limit can hold


class ServiceOptionFields(BaseModel):
    """No limits here: an option saved before a rule existed must still be readable."""
    name: str
    option_type: OptionType
    choices: dict | None = None
    min_value: int | None = None
    max_value: int | None = None
    price_per_unit: int | None = None
    boolean_price: int | None = None
    is_required: bool = False
    sort_order: int = 0

    @field_validator('choices', mode='before')
    @classmethod
    def wrap_choices(cls, v):
        # The template of the import writes a plain list, and services were saved with it.
        return {"items": v} if isinstance(v, list) else v


class ServiceOptionCreate(ServiceOptionFields):
    model_config = ConfigDict()  # strict=True removed: FastAPI validate_python rejects string-to-Enum coercion in strict mode

    name: str = Field(..., max_length=200)
    min_value: int | None = Field(None, ge=0, le=MAX_INTEGER)
    max_value: int | None = Field(None, ge=0, le=MAX_INTEGER)
    price_per_unit: int | None = Field(None, ge=0, le=999_999_999)
    boolean_price: int | None = Field(None, ge=0, le=999_999_999)
    is_required: bool = False
    sort_order: int = Field(0, ge=0, le=9999)

    @field_validator('choices')
    @classmethod
    def validate_choices(cls, v):
        if v is not None:
            return validate_dict_size(v, max_bytes=10240)
        return v

    @model_validator(mode='after')
    def validate_limits(self):
        if self.min_value is not None and self.max_value is not None and self.max_value < self.min_value:
            raise ValueError("The maximum cannot be below the minimum")
        if self.max_value is None and (self.min_value or 0) > MAX_QUANTITY:
            raise ValueError(f"A minimum above {MAX_QUANTITY:,} needs a maximum")
        return self


class ServiceOptionResponse(ServiceOptionFields):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    service_id: UUID


class ServiceBase(BaseModel):
    name: str = Field(..., max_length=200)
    category: ServiceCategory
    description: str = Field(..., max_length=5000)
    plain_description: str | None = Field(None, max_length=5000)
    price_eu: int = Field(0, ge=0, le=999_999_999)
    price_us: int = Field(0, ge=0, le=999_999_999)
    price_kr: int = Field(0, ge=0, le=999_999_999)
    price_tw: int = Field(0, ge=0, le=999_999_999)
    is_active: bool = True
    image_url: str | None = Field(None, max_length=500)
    sort_order: int = Field(0, ge=0, le=9999)
    estimated_minutes: int | None = Field(None, ge=1, le=43200)
    default_boosters_required: int = Field(1, ge=1, le=20)
    role_template: dict | None = None
    invitation_timeout_minutes: int | None = Field(None, ge=1, le=1440)
    game_id: UUID | None = None

    @field_validator('role_template')
    @classmethod
    def validate_role_template(cls, v):
        if v is not None:
            return validate_dict_size(v, max_bytes=10240)
        return v


class ServiceCreate(ServiceBase):
    model_config = ConfigDict()  # strict=True removed: inherits ServiceCategory enum from ServiceBase

    options: list[ServiceOptionCreate] | None = None


class ServiceUpdate(BaseModel):
    model_config = ConfigDict()  # strict=True removed: has ServiceCategory enum

    name: str | None = Field(None, max_length=200)
    category: ServiceCategory | None = None
    description: str | None = Field(None, max_length=5000)
    plain_description: str | None = Field(None, max_length=5000)
    price_eu: int | None = Field(None, ge=0, le=999_999_999)
    price_us: int | None = Field(None, ge=0, le=999_999_999)
    price_kr: int | None = Field(None, ge=0, le=999_999_999)
    price_tw: int | None = Field(None, ge=0, le=999_999_999)
    is_active: bool | None = None
    image_url: str | None = Field(None, max_length=500)
    sort_order: int | None = Field(None, ge=0, le=9999)
    estimated_minutes: int | None = Field(None, ge=1, le=43200)
    default_boosters_required: int | None = Field(None, ge=1, le=20)
    role_template: dict | None = None
    invitation_timeout_minutes: int | None = Field(None, ge=1, le=1440)
    game_id: UUID | None = None

    @field_validator('role_template')
    @classmethod
    def validate_role_template(cls, v):
        if v is not None:
            return validate_dict_size(v, max_bytes=10240)
        return v


class PriceRequest(BaseModel):
    """The choice of a customer who has not ordered yet."""
    region: Region
    selected_options: dict | None = None

    @field_validator('selected_options')
    @classmethod
    def validate_selected_options(cls, v):
        return v if v is None else validate_dict_size(v, max_bytes=10240)


class PriceResponse(BaseModel):
    """What the order will cost, before balances and the loyalty discount."""
    total_gold: int
    full_price: int
    sale_name: str | None = None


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
