import math
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator, model_validator
from uuid import UUID
from datetime import datetime
from app.models.order import Region
from app.models.service import MAX_QUANTITY, MAX_RAID_PLAYERS, MIN_RAID_PLAYERS, ServiceCategory, OptionType
from app.schemas.game import GameResponse
from app.schemas.raid import PriceList, RaidPriceResponse, check_raid
from app.schemas.team import TeamRoles, TeamSize, check_roles
from app.validation import Name, validate_dict_size


class CategoryResponse(BaseModel):
    """Category metadata with service count."""
    name: str
    slug: str
    icon: str
    service_count: int


MAX_INTEGER = 2_147_483_647  # what the column of a limit can hold


def _is_choice(item: object) -> bool:
    """What the order window and the price can read. Without price_modifier the price stays as it is."""
    if not isinstance(item, dict) or type(item.get("value")) not in (str, int, float) or item["value"] == "":
        return False
    modifier = item.get("price_modifier", 1.0)
    return type(modifier) in (int, float) and 0 < modifier < math.inf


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

    name: Name
    min_value: int | None = Field(None, ge=0, le=MAX_INTEGER)
    max_value: int | None = Field(None, ge=0, le=MAX_INTEGER)
    price_per_unit: int | None = Field(None, ge=0, le=999_999_999)
    boolean_price: int | None = Field(None, ge=0, le=999_999_999)
    is_required: bool = False
    sort_order: int = Field(0, ge=0, le=9999)

    @field_validator('choices')
    @classmethod
    def validate_choices(cls, v):
        if v is None:
            return v
        items = v.get("items", [])
        if not isinstance(items, list) or not all(map(_is_choice, items)):
            raise ValueError("Each choice needs a value and, if it changes the price, a price_modifier above 0")
        return validate_dict_size(v, max_bytes=10240)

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


def _refuse_gift_cards(category: ServiceCategory) -> ServiceCategory:
    if category is ServiceCategory.GIFT_CARD:
        raise ValueError("Gift cards are not sold any more. Choose another category")
    return category


# What a service can be now. A service of before keeps the category that it had.
SoldCategory = Annotated[ServiceCategory, AfterValidator(_refuse_gift_cards)]


class ServiceBase(BaseModel):
    """No limits here, they are in ServiceCreate: a service saved before one existed must still be readable."""
    name: str
    category: ServiceCategory
    description: str
    plain_description: str | None = None
    price_eu: int = 0
    price_us: int = 0
    price_kr: int = 0
    price_tw: int = 0
    is_active: bool = True
    image_url: str | None = None
    sort_order: int = 0
    estimated_minutes: int | None = None
    default_boosters_required: int = 1
    role_template: dict | None = None
    invitation_timeout_minutes: int | None = None
    raid_max_players: int | None = None
    game_id: UUID | None = None


# How many players fit in a raid. A service without it is not one.
RaidPlayers = Annotated[int, Field(ge=MIN_RAID_PLAYERS, le=MAX_RAID_PLAYERS)]


class ServiceCreate(ServiceBase):
    model_config = ConfigDict()  # strict=True removed: inherits ServiceCategory enum from ServiceBase

    name: Name
    category: SoldCategory
    description: str = Field(..., max_length=5000)
    plain_description: str | None = Field(None, max_length=5000)
    price_eu: int = Field(0, ge=0, le=999_999_999)
    price_us: int = Field(0, ge=0, le=999_999_999)
    price_kr: int = Field(0, ge=0, le=999_999_999)
    price_tw: int = Field(0, ge=0, le=999_999_999)
    image_url: str | None = Field(None, max_length=500)
    sort_order: int = Field(0, ge=0, le=9999)
    estimated_minutes: int | None = Field(None, ge=1, le=43200)
    invitation_timeout_minutes: int | None = Field(None, ge=1, le=1440)
    default_boosters_required: TeamSize = 1
    role_template: TeamRoles | None = None
    options: list[ServiceOptionCreate] | None = Field(None, max_length=100)
    raid_max_players: RaidPlayers | None = None
    raid_prices: PriceList | None = None  # of a raid: the prices above are the ones of its cheapest seat

    @model_validator(mode='after')
    def validate_team(self):
        check_roles(self.default_boosters_required, self.role_template)
        check_raid(self.raid_max_players, self.raid_prices, self.default_boosters_required, bool(self.options))
        return self


class ServiceUpdate(BaseModel):
    model_config = ConfigDict()  # strict=True removed: has ServiceCategory enum

    # What is not sent stays as it was. A null is only for what a service can be without.
    name: Name = None
    category: SoldCategory = None
    description: str = Field(None, max_length=5000)
    plain_description: str | None = Field(None, max_length=5000)
    price_eu: int = Field(None, ge=0, le=999_999_999)
    price_us: int = Field(None, ge=0, le=999_999_999)
    price_kr: int = Field(None, ge=0, le=999_999_999)
    price_tw: int = Field(None, ge=0, le=999_999_999)
    is_active: bool = None
    image_url: str | None = Field(None, max_length=500)
    sort_order: int = Field(None, ge=0, le=9999)
    estimated_minutes: int | None = Field(None, ge=1, le=43200)
    # Without it the service keeps its number. The route checks the roles against what was saved.
    default_boosters_required: TeamSize = 1
    role_template: TeamRoles | None = None
    invitation_timeout_minutes: int | None = Field(None, ge=1, le=1440)
    raid_max_players: RaidPlayers | None = None
    raid_prices: PriceList = None  # the whole list: what is missing is deleted
    game_id: UUID | None = None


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


class DeleteCheck(BaseModel):
    refusal: str | None  # why the service cannot be deleted, as whoever tries would read it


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


class CatalogueService(ServiceResponse):
    """A service in the catalogue, with the price list of a raid. An order does not carry it."""
    raid_prices: list[RaidPriceResponse] = []  # the answers that were in Redis before this field do not have it
