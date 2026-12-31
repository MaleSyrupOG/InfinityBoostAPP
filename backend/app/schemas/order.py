from typing import Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator, model_validator
from uuid import UUID
from datetime import datetime
from app.models.order import OrderStatus, BoostStep, Faction, Region, BoosterRole, OrderBoosterStatus, AssemblyStatus, PaymentStatus, ActorType, TransitionType
from app.models.order import HandOverState
from app.schemas.user import GameRole, UserResponse
from app.schemas.service import ServiceResponse
from app.schemas.raid import SeatOfOrder
from app.schemas.team import TeamRoles, TeamSize, check_roles
from app.validation import (
    CharacterName, ClassName, DiscordId, OrderNotes, OrderVersion, RealmName, only_what_was_chosen, sanitize_string,
    validate_dict_size, validate_discord_id,
)


class OrderBase(BaseModel):
    """No rules here: an order saved before a rule existed must still be readable. They are in OrderInput."""
    service_id: UUID | None = None  # Optional for bundle orders
    bundle_id: UUID | None = None  # For bundle orders
    character_name: str
    character_realm: str
    character_class: str | None = None
    faction: Faction
    region: Region
    selected_options: dict | None = None
    notes: str | None = None


class OrderInput(OrderBase):
    """What somebody sends to create an order."""
    character_name: CharacterName
    character_realm: RealmName
    character_class: ClassName | None = None
    notes: OrderNotes | None = None

    @field_validator('notes')
    @classmethod
    def validate_notes(cls, v):
        if v is None:
            return v
        return sanitize_string(v, max_length=2000)

    @field_validator('selected_options')
    @classmethod
    def validate_selected_options(cls, v):
        return only_what_was_chosen(validate_dict_size(v, max_bytes=10240))


class OrderCreate(OrderInput):
    model_config = ConfigDict()  # strict=True removed: FastAPI uses validate_python on parsed JSON dicts, and strict mode rejects string-to-UUID/Enum coercion

    referral_code: str | None = None  # Of an affiliate, or of a friend before the first order
    use_affiliate_balance: bool = False  # Apply affiliate balance as discount
    affiliate_balance_amount: int | None = Field(None, ge=0, le=999_999_999)  # The most to use: all of it without this
    use_loyalty_balance: bool = False  # Apply milestone loyalty balance as discount
    loyalty_balance_amount: int | None = Field(None, ge=0, le=999_999_999)
    # What the customer read that they would pay, after everything. An order that asks for more is refused.
    expected_to_pay: int | None = Field(None, ge=0)
    reorder_from_id: UUID | None = None  # Original order ID for one-click reorder tracking
    favorite_id: UUID | None = None  # The saved order that filled in the window: it counts how many times it is used
    expected_price: int | None = Field(None, ge=0)  # The price the customer saw, before balances and loyalty
    # The page names the order before it asks for it. Asking again with the same one gives the order that was made.
    order_id: UUID | None = None

    @field_validator('referral_code')
    @classmethod
    def validate_referral_code(cls, v):
        if v is None:
            return v
        # Clean and uppercase the code
        return v.strip().upper()[:20]


class AdminOrderCreate(OrderInput):
    """Schema for admin-created orders. Admins set price directly and can configure multi-booster."""
    model_config = ConfigDict()

    service_id: UUID  # Required for admin orders (override Optional from OrderBase)
    customer_discord_id: DiscordId = Field(..., description="Customer's Discord ID (snowflake)")
    total_gold: int = Field(..., ge=1, le=999_999_999, description="Total gold price set by admin")
    required_boosters: TeamSize | None = None  # without it, the number and the roles of the service
    role_template_override: TeamRoles | None = None
    order_id: UUID | None = None  # as in OrderCreate: asked again with the same one, it is the order that was made

    @model_validator(mode='after')
    def validate_team(self):
        if self.required_boosters is not None:
            check_roles(self.required_boosters, self.role_template_override)
        elif self.role_template_override is not None:
            raise ValueError("Say how many boosters the roles are for")
        return self


class OrderUpdate(BaseModel):
    model_config = ConfigDict()  # strict=True removed: same reason as OrderCreate

    status: OrderStatus | None = None
    booster_id: UUID | None = None
    advertiser_id: UUID | None = None
    notes: str | None = None
    discord_channel_id: str | None = Field(None, max_length=50)
    reason: str | None = Field(None, max_length=500)  # of the change of status. Everybody in the order reads why it was cancelled

    @field_validator('notes')
    @classmethod
    def validate_notes(cls, v):
        if v is None:
            return v
        return sanitize_string(v, max_length=2000)

    @field_validator('reason')
    @classmethod
    def validate_reason(cls, v):
        return (v or "").strip() or None


class SaidPaid(BaseModel):
    """With the button that says that an order was paid."""
    model_config = ConfigDict(strict=True)

    paid_advertiser: bool = False  # to its advertiser, and not to an admin


class RejectPaymentRequest(BaseModel):
    """Request body for rejecting a customer's payment claim."""
    model_config = ConfigDict(strict=True)

    reason: str

    @field_validator('reason')
    @classmethod
    def validate_reason(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Rejection reason is required")
        if len(v) > 500:
            raise ValueError("Rejection reason must be 500 characters or fewer")
        return v


class OverrideStatusRequest(BaseModel):
    """Request body for admin status override."""
    model_config = ConfigDict()  # strict=True removed: FastAPI JSON body parsing sends strings, strict mode rejects string-to-Enum coercion

    status: OrderStatus
    reason: str
    version: OrderVersion | None = None

    @field_validator('reason')
    @classmethod
    def validate_reason(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Override reason is required")
        if len(v) > 500:
            raise ValueError("Override reason must be 500 characters or fewer")
        return v


class ReassignBoosterRequest(BaseModel):
    """Request body for admin booster reassignment."""
    model_config = ConfigDict()

    new_booster_id: UUID
    reason: str
    version: OrderVersion | None = None

    @field_validator('reason')
    @classmethod
    def validate_reason(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Reassignment reason is required")
        if len(v) > 500:
            raise ValueError("Reassignment reason must be 500 characters or fewer")
        return v


class PartialCompletionReviewRequest(BaseModel):
    """Request body for admin partial completion review."""
    model_config = ConfigDict()

    decision: Literal["complete", "reassign", "continue"]
    reason: str = Field(..., min_length=1, max_length=500)
    version: OrderVersion | None = None

    @field_validator('reason')
    @classmethod
    def validate_reason(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Reason is required")
        return v


class OrderChange(BaseModel):
    """What everybody in an order reads of each change: what happened, when, and why it was cancelled."""
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    order_id: UUID
    transition_type: TransitionType
    from_value: str | None = None
    to_value: str
    actor_type: ActorType
    reason: str | None = None
    created_at: datetime


class OrderTransitionHistoryResponse(OrderChange):
    """The whole record, for the admins: who made the change and what they wrote about it."""
    actor_id: UUID | None = None
    actor_display_name: str | None = None
    is_override: bool = False


class OrderRollResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    booster_id: UUID
    booster_username: str | None = None
    role: str | None = None
    roll_value: int
    rolled_at: datetime


class OrderBoosterResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    order_id: UUID
    booster_id: UUID
    role: BoosterRole
    plays: str | None = None  # the role in the game: `role` is "lead" for the leader
    status: OrderBoosterStatus
    payout_amount: int | None = None
    payment_status: PaymentStatus = PaymentStatus.UNPAID
    invited_at: datetime
    accepted_at: datetime | None = None
    completed_at: datetime | None = None
    invitation_expires_at: datetime | None = None
    booster_discord_username: str | None = None
    booster_discord_avatar: str | None = None


class RefundSummary(BaseModel):
    status: str
    amount: int
    sent_at: datetime | None
    expires_at: datetime | None
    confirmed_at: datetime | None


class PayTo(BaseModel):
    """The character that receives the gold of an order."""
    character: str
    realm: str
    region: Region
    faction: Faction


class CollectedBy(BaseModel):
    """What the customer of an order that its advertiser collects, or did, reads of it. Never the commission, nor what was kept."""
    name: str
    has: int  # what the advertiser still has of the gold of the customer
    before: datetime | None  # until when they have to hand it over
    until: datetime | None  # an admin collects it since then
    can_say_paid: bool  # nobody wrote it down: they can say that they had paid the advertiser


class HandOverSummary(BaseModel):
    """Where the gold of a collected order is, for its advertiser and for the admins (services/collected_orders.py)."""
    state: HandOverState
    is_cancelled: bool
    kept: int  # the part of their commission that they have already
    left: int  # what has still to reach an admin
    before: datetime | None


class HandOver(HandOverSummary):
    """The same in the order itself: how much, to whom, until when, and what the advertiser owes in all."""
    customer: str
    price: int
    keep: int  # their commission: nothing if the order was cancelled
    commission: int  # what they may take from this gold: in a cancelled order they owe it
    rate_display: str
    arrived: int  # what reached an admin
    code: str | None  # none: they do not collect it any more
    collect_with: PayTo | None  # their character
    to: PayTo | None  # none: an admin says it
    since: datetime | None
    is_late: bool
    only_customer_says: bool  # that it was paid: the advertiser has not said it, and nothing of it has arrived
    can_say_paid: bool
    owes: int
    pay_back_to: PayTo | None


class CustomerMoney(BaseModel):
    """What comes off an order for its customer, and what comes back to them. It is between them and the admins: who does
    the order, or who booked it, reads its total and what they are paid."""
    refund: RefundSummary | None = None
    given_back: int | None = None  # gold that they have again. Not in the order: dispute_refunds.given_back reads it. None: nobody did
    payment_rejection_reason: str | None = None
    pay_to: PayTo | None = None  # none while it has to be paid: an admin says it in the ticket
    affiliate_balance_used: int = 0
    loyalty_balance_used: int = 0
    # Loyalty discount snapshot
    loyalty_discount_percentage: int | None = None
    loyalty_tier_at_creation: str | None = None
    loyalty_discount_gold: int | None = None
    loyalty_discount_display: str | None = None
    # Not in the order: collected_orders.say_who_collects writes it
    collected_by: CollectedBy | None = None


class OrderResponse(OrderBase):
    """An order for anybody who is in it."""
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    order_number: str
    service_id: UUID | None  # Override to allow NULL (deleted services)
    customer_id: UUID | None  # none for a booster who has not taken the order (orders/_helpers.py, for_a_booster)
    booster_id: UUID | None
    advertiser_id: UUID | None = None
    status: OrderStatus
    total_gold: int
    # A total of 0 is a custom order nobody priced yet, an order paid with balance, or one that costs
    # nothing (a sale). Only the order knows which.
    needs_price: bool = False
    paid_with_balance: bool = False
    gold_paid: int | None
    discord_channel_id: str | None
    created_at: datetime
    scheduled_for: datetime | None = None
    updated_at: datetime
    completed_at: datetime | None
    payment_submitted_at: datetime | None = None
    # Roll system fields
    roll_ends_at: datetime | None = None
    roll_count: int = 0
    roll_winner_id: UUID | None = None
    my_payout: int | None = None
    # Multi-booster assembly fields
    assembly_status: AssemblyStatus | None = None
    assembly_timeout_at: datetime | None = None
    required_boosters: int = 1
    role_template_override: dict | None = None
    # Boost step tracking
    current_step: BoostStep | None = None
    # Optimistic concurrency control
    version: int = 1
    # One-click reorder tracking
    reorder_from_id: UUID | None = None
    # Customer Discord info
    customer_discord_username: str | None = None
    customer_discord_avatar: str | None = None
    # Service and booster info for order history
    service_name: str | None = None  # what was bought: Order.sold_as
    booster_discord_username: str | None = None
    booster_discord_avatar: str | None = None
    # What it bought in the run of a raid. Not in the order: raid_seats.say_which_seat writes it
    seat: SeatOfOrder | None = None


class RollingOrderResponse(OrderResponse):
    """An order that is open for a roll, with what QueueOrderResponse says of it before that (orders/_helpers.py, what_it_takes)."""
    service_category: str | None = None
    estimated_minutes: int | None = None
    required_roles: dict[str, int] | None = None
    filled_roles: dict[str, int] | None = None


class OrderOwnerResponse(CustomerMoney, OrderResponse):
    """An order for its customer or for an admin."""
    model_config = ConfigDict(from_attributes=True)


class AdminOrderResponse(OrderOwnerResponse):
    """Admin order creation response with computed payout preview."""
    model_config = ConfigDict(from_attributes=True)

    payout_per_booster: int = 0


class OrderLookupResponse(OrderResponse):
    """An order found by its number, for anybody in it."""
    # Order.pay_before: what is stored is not always for the customer
    payment_due_at: datetime | None = Field(None, validation_alias=AliasChoices("pay_before", "payment_due_at"))
    filled_slots: int | None = None
    booster_names: list[str] = []  # who does it, the leader first. Not in the order: assembly_service.who_does_it reads them
    hand_over: HandOver | None = None  # only for its advertiser and the admins, as collected_by for the customer


class CheckoutOrderResponse(CustomerMoney, OrderLookupResponse):
    """Payment instructions for the order owner. Never use as a list item."""
    verification_code: str | None = None
    open_dispute_id: UUID | None = None  # as in the list


class OrderPerson(BaseModel):
    """What two people in the same order may know of each other."""
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    discord_username: str
    discord_avatar: str | None = None


class OrderPlace(BaseModel):
    """A place in an order for whoever is not an admin: who holds it, never what it pays."""
    model_config = ConfigDict(from_attributes=True)

    booster_id: UUID
    role: BoosterRole
    plays: str | None = None
    status: OrderBoosterStatus
    booster_discord_username: str | None = None
    booster_discord_avatar: str | None = None


class OrderMemberDetail(OrderResponse):
    """An order for a booster or the advertiser in it. my_payout is the only payout it can carry."""
    model_config = ConfigDict(from_attributes=True)

    customer: OrderPerson | None  # none for a booster who was only invited
    booster: OrderPerson | None
    service: ServiceResponse | None = None
    order_boosters: list[OrderPlace] = []
    hand_over: HandOver | None = None  # only for its advertiser


class OrderCustomerDetail(CustomerMoney, OrderMemberDetail):
    """The same order for its customer, with their own data and their payment code."""
    verification_code: str | None = None
    customer: UserResponse


class OrderDetailResponse(OrderOwnerResponse):
    """The whole order with everybody's data. Only for admins."""
    model_config = ConfigDict(from_attributes=True)

    verification_code: str | None = None
    customer: UserResponse
    booster: UserResponse | None
    # Service is nullable because services can be deleted while orders persist;
    # without this guard the endpoint 500s when accessing legacy/orphaned orders.
    service: ServiceResponse | None = None
    order_boosters: list[OrderBoosterResponse] = []
    hand_over: HandOver | None = None
    gold_to_give: int = 0  # a dispute gave it back, and nobody has written it down as given (dispute_refunds.gold_to_give)


class OrderListEntry(OrderOwnerResponse):
    """The list has the orders of everybody: the money of the customer is empty for whoever is not them nor an admin."""
    order_boosters: list[OrderBoosterResponse] = []
    bundle_on_sale: bool = False  # its bundle can be bought again now, in the region of the order
    screenshot_count: int = 0  # only in the orders of a customer
    open_dispute_id: UUID | None = None  # the same: the one that they can add to, so they do not open another
    hand_over: HandOverSummary | None = None  # only for the admins


class OrderListResponse(BaseModel):
    orders: list[OrderListEntry]
    total: int
    page: int
    page_size: int


class OrderRollCreate(BaseModel):
    """Request to roll on an order."""
    model_config = ConfigDict(strict=True)

    role: GameRole


class OrderRollResult(BaseModel):
    """Result of a roll attempt."""
    order_id: UUID
    order_number: str
    roll_value: int
    current_rolls: list[OrderRollResponse]
    roll_ends_at: datetime | None


class RollWinnerResponse(BaseModel):
    """Response when determining roll winner."""
    order_id: UUID
    order_number: str
    winner_id: UUID | None
    winner_username: str | None
    winning_roll: int | None
    all_rolls: list[OrderRollResponse]


class ExtendTimeoutRequest(BaseModel):
    """Request to extend assembly timeout for a multi-booster order."""
    model_config = ConfigDict()

    minutes: int = Field(..., ge=15, le=1440, description="Minutes to extend timeout by (15-1440)")


class OrderBoosterListResponse(BaseModel):
    """Response showing all boosters in a multi-booster order."""
    order_id: UUID
    order_number: str
    required_boosters: int
    assembly_status: AssemblyStatus | None = None
    boosters: list[OrderBoosterResponse]
    filled_slots: int
    remaining_slots: int


class SlotBoosterInfo(BaseModel):
    """Booster info for a filled role slot."""
    booster_id: UUID
    status: OrderBoosterStatus
    discord_username: str | None = None
    discord_avatar: str | None = None
    payout_amount: int | None = None


class RoleSlotInfo(BaseModel):
    """Role breakdown entry showing required vs filled for a single role."""
    required: int
    filled: int
    boosters: list[SlotBoosterInfo]


class AssemblyStateResponse(OrderBoosterListResponse):
    """Extended assembly response with role breakdown for multi-booster orders."""
    role_breakdown: dict[str, RoleSlotInfo] | None = None


class InviteBoostersRequest(BaseModel):
    """Request to invite boosters to a multi-booster order."""
    model_config = ConfigDict()

    booster_discord_ids: list[str]

    @field_validator('booster_discord_ids')
    @classmethod
    def validate_booster_ids(cls, v):
        if len(v) > 50:
            raise ValueError("Cannot invite more than 50 boosters at once")
        return [validate_discord_id(discord_id) for discord_id in v]


class InviteBoostersResponse(BaseModel):
    """Response after inviting boosters, including per-booster errors."""
    invited: list[OrderBoosterResponse]
    errors: list[dict]


class GroupStatusResponse(BaseModel):
    """Detailed group status for a multi-booster order."""
    order_number: str
    required_boosters: int
    assembly_status: AssemblyStatus | None = None
    boosters: list[OrderBoosterResponse]
    filled_slots: int
    remaining_slots: int
    is_ready: bool


class QueueOrderResponse(BaseModel):
    """Response schema for orders in the available queue (CONFIRMED, unassigned)."""
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    order_number: str
    status: OrderStatus
    total_gold: int
    needs_price: bool = False
    paid_with_balance: bool = False
    character_name: str
    character_realm: str
    faction: Faction
    region: Region
    created_at: datetime
    required_boosters: int
    assembly_status: AssemblyStatus | None = None
    roll_ends_at: datetime | None = None
    selected_options: dict | None = None
    service_name: str | None = None
    service_category: str | None = None
    estimated_minutes: int | None = None
    payout_gold: int = 0
    required_roles: dict[str, int] | None = None
    filled_roles: dict[str, int] | None = None


class AssignedOrderResponse(BaseModel):
    invitation_id: UUID | None = None
    invitation_role: str | None = None
    invited_by: str | None = None
    """Response schema for orders assigned to a booster pending acceptance."""
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    order_number: str
    status: OrderStatus
    total_gold: int
    needs_price: bool = False
    paid_with_balance: bool = False
    character_name: str
    character_realm: str
    character_class: str | None = None
    faction: Faction
    region: Region
    notes: str | None = None
    created_at: datetime
    required_boosters: int
    selected_options: dict | None = None
    service_name: str | None = None
    service_category: str | None = None
    estimated_minutes: int | None = None
    payout_amount: int = 0
    invitation_expires_at: datetime | None = None


class CompletedJobResponse(BaseModel):
    """What a booster finished: an order, or a raid run with all of its seats."""
    order_id: str
    order_number: str
    run_number: int | None = None  # it is a raid run: they open it, and not the orders of its customers
    service_name: str
    character_name: str | None = None  # not of a run: each seat has its own
    character_realm: str | None = None
    completed_at: datetime | None = None
    gold_amount: int
    status: str  # confirmed: it was paid. pending: not yet
    rating: int | None = None


class CompletedJobsResponse(BaseModel):
    """The completed orders of a booster, the last one first."""
    jobs: list[CompletedJobResponse]
    total: int
    page: int
    page_size: int


class BoosterEarningsResponse(BaseModel):
    """Aggregated booster earnings across all orders."""
    pending_earnings: int
    on_its_way: int  # how much of what is pending is in a payout that is not confirmed yet
    confirmed_earnings: int
    lifetime_earnings: int


class BoosterPerformanceResponse(BaseModel):
    """Booster performance metrics aggregation."""
    total_completions: int
    average_rating: float | None = None
    review_count: int
    avg_response_time_minutes: float | None = None
    acceptance_rate: float | None = None


class PerformanceTrendPoint(BaseModel):
    """A single data point in the performance trend chart."""
    period: str
    completions: int
    avg_rating: float | None = None
    avg_response_time_minutes: float | None = None
    earnings: int


class PeriodComparison(BaseModel):
    """Percentage deltas comparing current period to previous equivalent period."""
    completions_delta: float | None = None
    rating_delta: float | None = None
    response_time_delta: float | None = None
    earnings_delta: float | None = None


class PerformanceTrendsResponse(BaseModel):
    """Historical trend data for booster performance dashboard."""
    data: list[PerformanceTrendPoint]
    comparison: PeriodComparison
    start_date: str
    end_date: str
    granularity: str


class PlaceResponse(BaseModel):
    """The place of somebody among the ones who have the figure. The best of four is 1 of 4."""
    place: int
    of: int


class BoosterPlacesResponse(BaseModel):
    """The place of a booster among the others in each figure. None: they do not have it."""
    completions: PlaceResponse | None = None
    rating: PlaceResponse | None = None
    response_time: PlaceResponse | None = None
    acceptance_rate: PlaceResponse | None = None


class RecommendedOrderResponse(BaseModel):
    """A queue order augmented with recommendation scoring data."""
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    order_number: str
    status: OrderStatus
    total_gold: int
    needs_price: bool = False
    paid_with_balance: bool = False
    character_name: str
    character_realm: str
    faction: Faction
    region: Region
    created_at: datetime
    required_boosters: int
    assembly_status: AssemblyStatus | None = None
    roll_ends_at: datetime | None = None
    selected_options: dict | None = None
    service_name: str | None = None
    service_category: str | None = None
    estimated_minutes: int | None = None
    payout_gold: int = 0
    required_roles: dict[str, int] | None = None
    filled_roles: dict[str, int] | None = None
    match_score: int  # 0-100 percentage
    reasons: list[str]
