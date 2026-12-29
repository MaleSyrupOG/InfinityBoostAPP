"""The price list of a raid, and its runs: what an admin sends, and what each one reads."""
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from app.models.order import Region
from app.models.service import MAX_RAID_PLAYERS
from app.schemas.team import TeamRoles
from app.validation import MAX_NUMBER, ClassName, Name, UtcDateTime
from app.wow_classes import Armor, check_spec

Price = Annotated[int, Field(ge=0, le=MAX_NUMBER)]
BasisPoints = Annotated[int, Field(ge=0, le=10_000)]
Kind = Literal["seat", "item"]
MAX_LISTED = 50  # lines of a price list


class RaidPriceFields(BaseModel):
    kind: Kind
    name: str
    description: str
    price_eu: int = 0
    price_us: int = 0
    price_kr: int = 0
    price_tw: int = 0
    is_active: bool = True


class RaidPriceWrite(RaidPriceFields):
    id: UUID | None = None  # none: a new one, or the one with this name (a file has no ids)
    name: Annotated[Name, AfterValidator(str.strip)]
    description: str = Field("", max_length=500)
    price_eu: Price = 0
    price_us: Price = 0
    price_kr: Price = 0
    price_tw: Price = 0


class RaidPriceResponse(RaidPriceFields):
    model_config = ConfigDict(from_attributes=True)

    id: UUID


def check_raid(players: int | None, prices: list | None, boosters: int, has_options: bool) -> None:
    """Raise ValueError unless a service is one of the two things: a raid with its list, or a service without one."""
    if players is None:
        if prices:
            raise ValueError("Only a raid has a price list: say how many players fit in it")
        return
    if boosters > 1:
        raise ValueError("A raid has its boosters in each run: leave one here")
    if has_options:
        raise ValueError("A raid has no options: what a customer chooses is in its price list")


def refuse_twice(prices: list[RaidPriceWrite] | None) -> list[RaidPriceWrite] | None:
    seen = set()
    for price in prices or ():
        known_by = {(price.kind, price.name.casefold()), price.id} - {None}
        if known_by & seen:
            raise ValueError(f"“{price.name}” is in the list twice")
        seen |= known_by
    return prices


PriceList = Annotated[list[RaidPriceWrite], Field(max_length=MAX_LISTED), AfterValidator(refuse_twice)]


# ------------------------------------------------------------------------------------------- the runs


class RunLeader(BaseModel):
    """Who leads a run, and what they play in it."""
    user_id: UUID
    character_class: ClassName = Field(..., min_length=1)
    spec: str = Field(..., max_length=20)

    @model_validator(mode="after")
    def validate_spec(self):
        check_spec(self.character_class, self.spec)
        return self


class RunSells(BaseModel):
    """A line of what a run sells. `id` is for one that the list does not have any more."""
    raid_price_id: UUID | None = None
    id: UUID | None = None
    price: int = Field(..., ge=1, le=MAX_NUMBER)
    max_sold: int | None = Field(None, ge=1, le=MAX_RAID_PLAYERS)


class RunWrite(BaseModel):
    """The form of a run. Without a date for them, the limit to cancel is 24 hours before and the sales close 2 hours before."""
    service_id: UUID
    region: Region
    start_at: UtcDateTime
    cancel_until: UtcDateTime | None = None
    sales_close_at: UtcDateTime | None = None
    seats: int = Field(..., ge=1, le=MAX_RAID_PLAYERS)
    boosters: int = Field(..., ge=2, le=MAX_RAID_PLAYERS)
    roles: TeamRoles | None = None
    armor: Armor | None = None
    leader: RunLeader | None = None
    leader_extra_bp: BasisPoints = 500
    boosters_rate_bp: BasisPoints | None = None  # none: what the boosters earn in every other order
    sells: list[RunSells] = Field(..., max_length=MAX_LISTED)

    @model_validator(mode="after")
    def validate_roles(self):
        if self.roles is not None and sum(self.roles.values()) != self.boosters:
            raise ValueError(
                f"The roles add up to {sum(self.roles.values())} and the run has {self.boosters} boosters, the leader included"
            )
        return self


class RunVersion(BaseModel):
    """The run that an admin has on their screen: somebody else can have changed it since."""
    version: int = Field(..., ge=1, le=MAX_NUMBER)


class RunEdit(RunWrite, RunVersion):
    pass


class RunMove(RunVersion):
    start_at: UtcDateTime


class RunRaid(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str
    image_url: str | None
    estimated_minutes: int | None


class RunSale(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    ends_at: datetime


class SoldInRun(BaseModel):
    id: UUID
    kind: Kind
    name: str
    description: str
    price: int  # now, with the sale of the raid. An item has none
    full_price: int
    left: int


class PublicRun(BaseModel):
    """What anybody reads of a run, on the web and in Discord. Not who leads it nor what its boosters earn."""
    number: int
    name: str
    status: str
    service: RunRaid
    region: Region
    armor: Armor | None
    start_at: datetime
    cancel_until: datetime
    sales_close_at: datetime
    seats: int
    seats_left: int
    boosters: int
    sales: Literal["coming_soon", "closed"]  # what the button of a seat says
    sale: RunSale | None
    sells: list[SoldInRun]


class BotRun(PublicRun):
    is_listed: bool  # among the runs that come
    is_over: bool  # nothing of it changes any more, so its message is right for ever once it says how it ended
    message_id: str | None


class RunMessage(BaseModel):
    message_id: str | None = Field(..., max_length=50)


class LeaderResponse(BaseModel):
    user_id: UUID
    name: str
    character_class: str
    spec: str
    problem: str | None  # why they cannot play any more


class RunSellsResponse(BaseModel):
    id: UUID
    raid_price_id: UUID | None
    kind: Kind
    name: str
    description: str
    price: int
    max_sold: int | None
    taken: int


class AdminRun(BaseModel):
    """A run for who manages it: everything that its form has, and why something of it cannot change any more."""
    number: int
    name: str
    status: str
    version: int
    service: RunRaid
    region: Region
    armor: Armor | None
    start_at: datetime
    cancel_until: datetime
    sales_close_at: datetime
    seats: int
    boosters: int
    roles: dict[str, int] | None
    leader: LeaderResponse | None
    leader_extra_bp: int
    boosters_rate_bp: int
    sells: list[RunSellsResponse]
    seats_taken: int
    spots_taken: int
    bought: bool
    signed_up: bool


class AdminRuns(BaseModel):
    runs: list[AdminRun]


class FormRaid(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    raid_max_players: int
    raid_prices: list[RaidPriceResponse]


class FormBooster(BaseModel):
    id: UUID
    name: str


class RunForm(BaseModel):
    """What the form of a run offers."""
    raids: list[FormRaid]
    boosters: list[FormBooster]
    boosters_rate_bp: int
