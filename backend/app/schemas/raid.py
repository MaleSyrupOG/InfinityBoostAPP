"""The price list of a raid, and its runs: what an admin sends, and what each one reads."""
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, model_validator

from app.models.order import Faction, OrderStatus, Region
from app.models.service import MAX_RAID_PLAYERS
from app.schemas.team import TeamRoles
from app.validation import MAX_NUMBER, CharacterName, ClassName, DiscordId, Name, RealmName, UtcDateTime
from app.wow_classes import Armor, check_spec

Price = Annotated[int, Field(ge=0, le=MAX_NUMBER)]
BasisPoints = Annotated[int, Field(ge=0, le=10_000)]
Kind = Literal["seat", "item"]
MAX_LISTED = 50  # lines of a price list
MAX_BOSSES = 50
LEADER_EXTRA_BP = 500  # what a leader gets of the part of the boosters, unless an admin writes another thing
ItemResult = Literal["given", "not_given", "their_fault"]
RunFaction = Literal["both", "alliance", "horde"]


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
    faction: RunFaction = "both"
    leader: RunLeader | None = None
    leader_extra_bp: BasisPoints = LEADER_EXTRA_BP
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
    keep_leader: bool = False  # the leader of before stays as a booster, if there is a free place


class RunMove(RunVersion):
    start_at: UtcDateTime


class RunSeats(RunVersion):
    """More seats, or fewer, and nothing else of the form."""
    seats: int = Field(..., ge=1, le=MAX_RAID_PLAYERS)


# ------------------------------------------------------------------------------------------- its night


class RunStart(BaseModel):
    """The run starts with everybody who has a spot, but for the ones who have not come."""
    absent: list[UUID] = Field([], max_length=MAX_RAID_PLAYERS)
    payments_seen: int = Field(0, ge=0, le=MAX_NUMBER)  # how many payments that nobody checked whoever starts it read of


class SeatReport(BaseModel):
    """How it went for a customer. `item`: only of who paid for one and came."""
    seat_id: UUID
    came: bool
    item: ItemResult | None = None


class RunReport(RunVersion):
    """How the run went, by its leader or an admin: of the whole of it each time."""
    bosses_killed: int = Field(..., ge=0, le=MAX_BOSSES)
    bosses_total: int = Field(..., ge=1, le=MAX_BOSSES)
    note: Annotated[str, AfterValidator(str.strip)] = Field("", max_length=500)
    finished: list[UUID] = Field(..., max_length=MAX_RAID_PLAYERS)
    seats: list[SeatReport] = Field(..., max_length=MAX_RAID_PLAYERS)


class Objection(BaseModel):
    """Why somebody does not agree with what the report says of them."""
    objection: Annotated[str, BeforeValidator(lambda said: said.strip() if isinstance(said, str) else said)] = Field(..., min_length=1, max_length=500)


class SeatReturn(BaseModel):
    """What goes back of a seat, gold and balance, if it is not what the report says."""
    seat_id: UUID
    gold: Price


class SeatReturns(BaseModel):
    returns: list[SeatReturn] = Field([], max_length=MAX_RAID_PLAYERS)


class RunClose(RunVersion, SeatReturns):
    pass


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
    left: int  # of what can be bought: a payment that was sent holds its place
    armors: dict[str, int]  # how many of the customers who have it wear each one


class PublicRun(BaseModel):
    """What anybody reads of a run, on the web and in Discord. Not who leads it nor what its boosters earn."""
    number: int
    name: str
    status: str
    service: RunRaid
    region: Region
    armor: Armor | None
    faction: RunFaction
    leader_faction: Faction | None  # none: nobody leads it, or they have not said it
    gets_in: dict[Faction, str]  # what a customer of that faction reads if the leader may not be able to invite them
    start_at: datetime
    cancel_until: datetime
    sales_close_at: datetime
    seats: int
    seats_left: int
    boosters: int
    sales: Literal["open", "closed"]  # what the button of a seat says
    sale: RunSale | None
    sells: list[SoldInRun]


# ------------------------------------------------------------------------------------------ the seats


class SeatChoice(BaseModel):
    """A type of seat of a run and, if they want one, an item. With the balances that they use."""
    price_id: UUID
    item_id: UUID | None = None
    use_affiliate_balance: bool = False
    use_loyalty_balance: bool = False


class SeatBuy(SeatChoice):
    character_name: CharacterName
    character_realm: RealmName
    character_class: ClassName = Field(..., min_length=1)  # what they can wear depends on it
    faction: Faction
    # What they read before they said yes: the price of the seat with its item, and what is left to pay
    expected_price: Price
    expected_to_pay: Price
    order_id: UUID | None = None  # the page names the order before it asks for it: asking again gives the one that was made
    referral_code: str | None = Field(None, max_length=20)  # as in any other order: who brought them


class SeatBuyInDiscord(SeatBuy):
    """With who presses the button, for the account that is made if they have none."""
    discord_username: str | None = Field(None, max_length=100)
    discord_avatar: str | None = Field(None, max_length=255)


class SeatPrice(BaseModel):
    """What a seat costs now to whoever asks. Reading it takes nothing."""
    seat: int  # with the sale of the raid
    full_seat: int
    item: int
    price: int  # both. The boosters are paid on it, less the discount
    loyalty_discount_gold: int
    loyalty_discount_display: str | None
    affiliate_balance: int  # what they have
    loyalty_balance: int
    affiliate_balance_used: int
    loyalty_balance_used: int
    to_pay: int


class SeatOfOrder(BaseModel):
    """What an order bought in a run, and how that is now. It goes with the order wherever it is read."""
    run_number: int
    run_name: str
    run_status: str
    raid: str
    start_at: datetime
    estimated_minutes: int | None
    cancel_until: datetime
    sales_close_at: datetime
    seat: str
    description: str
    item: str | None
    item_description: str | None
    leader: str | None
    leader_character: str | None  # who invites them, in the game
    gets_in: str | None  # how they get in, if the leader may not be able to invite them
    can_cancel: bool  # now, and everything that they paid comes back
    can_say_absent: bool  # it is too late for that: they can only say that they cannot come
    is_absent: bool
    can_pay: bool  # they can send gold for it now. Not if they said that they sent it, nor with `hold`, nor once its sales are closed
    hold: bool  # they do not send the gold yet: somebody else says that they paid for the last one
    no_seat_left: str | None  # why its payment cannot be confirmed any more
    # How it went, once its leader has said it
    bosses_killed: int | None = None
    bosses_total: int | None = None
    item_result: ItemResult | None = None
    objection: str | None = None  # why they do not agree with it
    can_object: bool = False
    returned: int = 0  # gold and balance that went back to them since the run was closed
    return_why: str = ""
    can_review: bool = False  # it is closed, and they came


class MySeat(SeatOfOrder):
    """The same with its order, for whoever opens the run and not the order."""
    order_id: UUID
    order_number: str
    status: OrderStatus
    character_name: str
    character_realm: str
    character_class: str | None
    total_gold: int
    gold_paid: int
    balance_used: int
    affiliate_balance_used: int  # of it, what pays first what they owe as an affiliate if it comes back
    is_sent: bool  # they said that they sent the gold, and an admin has not looked for it yet
    pay_before: datetime | None
    is_back: bool  # they have what the run gave back: all of it was balance, or they confirmed its gold (Order.refund)


class SeatPage(BaseModel):
    """A run for whoever wants a seat in it, or has one."""
    run: PublicRun
    cannot_buy: str | None
    seat: MySeat | None


# ------------------------------------------------------------------------------- who boosts in a run


class SignupWrite(BaseModel):
    """What a booster writes to sign up for a run, or to correct it."""
    character_name: CharacterName
    character_realm: RealmName
    faction: Faction
    character_class: ClassName = Field(..., min_length=1)
    spec: str = Field(..., max_length=20)
    killed_bosses: bool = False
    note: Annotated[str, AfterValidator(str.strip)] = Field("", max_length=300)

    @model_validator(mode="after")
    def validate_spec(self):
        check_spec(self.character_class, self.spec)
        return self


class AcceptBooster(BaseModel):
    instead_of: UUID | None = None  # somebody who is in and leaves their place, in the same step


class SpecChange(BaseModel):
    spec: str = Field(..., max_length=20)


class LeaderChoice(BaseModel):
    """Who leads a run from now on: by their account, or by who they are in Discord. What they play is for somebody who is not in the
    run and has not signed up."""
    user_id: UUID | None = None
    discord_id: DiscordId | None = None
    character_class: ClassName | None = Field(None, min_length=1)
    spec: str | None = Field(None, max_length=20)
    keep: bool = False  # the one of before stays as a booster, if there is a free place

    @model_validator(mode="after")
    def validate_who_and_what(self):
        if (self.user_id is None) == (self.discord_id is None):
            raise ValueError("Say who leads the run, once")
        if (self.character_class is None) != (self.spec is None):
            raise ValueError("Say the class and the specialization, or none of them")
        if self.character_class:
            check_spec(self.character_class, self.spec)
        return self


class RoleCount(BaseModel):
    role: str
    filled: int
    needed: int | None  # none: any combination is valid


class RunPay(BaseModel):
    """What the run pays at least: what is sold now, and the rest of the seats at the cheapest price. An estimate until it is closed."""
    sold: int
    seats: int
    share: int  # each booster
    leader: int | None  # only for whoever leads it now, and for the admins of the orders and of the payments
    is_final: bool = False  # it is closed with all of its seats: this is what each one who finished it earns


class MySignup(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    character_name: str | None
    character_realm: str | None
    faction: Faction | None
    character_class: str
    spec: str
    killed_bosses: bool
    note: str
    status: str


class LinkedCharacter(BaseModel):
    name: str
    realm: str
    faction: Faction | None


class CrewMember(BaseModel):
    """Somebody who boosts in the run, as everybody who goes reads them."""
    booster_id: UUID
    name: str
    character_name: str | None
    character_realm: str | None
    faction: Faction | None  # none: they have not said it
    character_class: str
    spec: str
    role: str
    armor: str
    is_leader: bool


class TableRow(CrewMember):
    """The same for who answers them, also the ones who wait or are out."""
    status: str
    killed_bosses: bool
    note: str
    problem: str | None  # why they cannot play any more
    warnings: list[str]  # what is odd if they get in. They still can
    other_faction: str | None  # why the leader may not be able to invite them in the game
    objection: str | None = None  # why they do not agree with the report
    objected_before: bool = False  # with one of before: it was corrected since
    is_you: bool = False
    kept_out: str | None = None  # why whoever reads it does not put them in the run: what they said of its gold, or wrote that it pays
    cannot_lead: str | None = None  # and why nobody makes them its leader, if they have a place in it. Their own is in RunCrew


class RunCustomer(BaseModel):
    """A customer with a seat, for who goes. Never what they paid."""
    seat_id: UUID
    character_name: str
    character_realm: str
    faction: Faction
    other_faction: str | None = None  # as in TableRow, and only for who reads that
    character_class: str | None
    armor: str | None
    seat: str
    item: str | None
    is_absent: bool = False
    item_result: ItemResult | None = None


class SeatForAdmins(RunCustomer):
    """A seat with its order and what it costs, reserved or not: only for who manages the orders."""
    order_id: UUID
    order_number: str
    customer: str
    total_gold: int
    gold_paid: int  # what arrived. A part of it, if the seat is not reserved
    balance_used: int
    is_reserved: bool
    is_sent: bool  # their customer says that they sent it
    no_seat_left: str | None
    to_give_back: int  # this gold is still here, and it is not of the platform any more
    returned: int  # gold and balance that went back when the run was closed, or since then
    another_writes: str | None  # why another admin writes down its gold and gives it back, for whoever asks


class RunForBooster(BaseModel):
    """A run in the list of a booster."""
    run: PublicRun
    leader: str | None
    leader_extra_bp: int | None  # for the ones who read pay.leader
    spots_taken: int
    roles: list[RoleCount]
    armor_filled: int | None  # who wears the one of the run
    pay: RunPay
    me: MySignup | None
    is_leader: bool
    waiting: int | None  # for who answers them


class ReportRead(BaseModel):
    """How a run went, for who goes."""
    bosses_killed: int
    bosses_total: int
    note: str | None  # for who manages it
    number: int  # it was corrected if it is not the first one


class ClosingSeat(BaseModel):
    """A seat before the run is closed: what goes back and why."""
    seat_id: UUID
    order_number: str
    customer: str
    character_name: str
    character_realm: str
    seat: str
    item: str | None
    is_absent: bool
    item_result: ItemResult | None
    price: int  # gold and balance
    gives_back: int
    why: str
    by_report: int | None = None  # a dispute decided another amount before: this is what the report gives back
    objection: str | None
    objected_before: bool = False  # of a report of before this one
    dispute: str | None  # what an open one says


class ClosingBooster(BaseModel):
    booster_id: UUID
    name: str
    is_leader: bool
    earns: int
    problem: str | None  # an admin has to see it before anybody pays them
    objection: str | None
    objected_before: bool = False


class RunClosing(BaseModel):
    """What closing the run does, for the admin who does it. Nothing is saved until then."""
    seats: list[ClosingSeat]
    boosters: list[ClosingBooster]
    given_back: int
    stays: int
    boosters_part: int
    cannot_close: str | None


class RunCrew(RunForBooster):
    """The page of a run for who boosts in it, leads it or manages it. What they may not read is null."""
    my_character: LinkedCharacter | None
    cannot_sign_up: str | None
    kept_out: str | None  # as in TableRow, of whoever asks: their leader does not put them in it either
    can_manage: bool
    can_choose_leader: bool
    crew: list[CrewMember] | None
    customers: list[RunCustomer] | None
    table: list[TableRow] | None
    seats: list[SeatForAdmins] | None
    version: int | None  # for who manages it: what they send has it
    can_start_from: datetime
    cannot_start: str | None  # for who manages it: why it cannot start now, without the ones who cannot play any more
    unchecked_payments: int | None  # for them too: whoever sent them gets no seat if it starts now
    report: ReportRead | None
    objection: str | None  # why whoever asks does not agree with it
    can_object: bool
    closing: RunClosing | None  # for the admins, once it has its report
    cannot_cancel: str | None  # for them too, as in AdminRun
    cannot_lead: str | None  # why another admin has to make whoever asks its leader
    cannot_report: str | None  # and why its leader or another admin says how it went: what whoever asks gets depends on it


# ---------------------------------------------------------------------------------- what the bot shows


class ChannelMember(CrewMember):
    discord_id: str


class PaidTicket(BaseModel):
    """The payment ticket of a seat that is reserved, as any order says its own: it closes. A channel that is older than the order is of
    another one."""
    order_number: str
    discord_channel_id: str
    created_at: datetime


class RunChannel(BaseModel):
    """The private channel of a run: who goes reads it, and who is out does not."""
    id: str | None
    pinned_id: str | None
    is_over: bool  # it is deleted
    made_at: datetime  # when the run was scheduled: a channel that is older is of another copy of the app
    crew: list[ChannelMember]
    roles: list[RoleCount]
    customers: list[RunCustomer]
    paid_tickets: list[PaidTicket]
    inside: list[str]  # Discord ids
    outside: list[str]  # of who was in the run or waited, and is not in it


class BotRun(PublicRun):
    is_listed: bool  # among the runs that come
    is_over: bool  # nothing of it changes any more, so its message is right for ever once it says how it ended
    message_id: str | None
    channel: RunChannel | None  # none: nobody needs it yet, or it was deleted


class RunMessage(BaseModel):
    message_id: str | None = Field(..., max_length=50)


class ChannelIds(BaseModel):
    channel_id: str | None = Field(..., max_length=50)
    pinned_id: str | None = Field(..., max_length=50)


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
    faction: RunFaction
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
    cannot_cancel: str | None  # why another admin has to: whoever asks has a seat in it, and it is late for that seat
    cannot_lead: str | None  # why another admin has to make whoever asks its leader, as in RunCrew
    cannot_write_pay: str | None  # and why another one writes what it pays: whoever asks leads it, or has a place in it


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
