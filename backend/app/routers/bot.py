"""Bot-specific API endpoints for Discord bot integration."""
import logging
import re

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Response, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy import and_, or_, select, func
from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from app.config import get_settings
from app.database import get_db
from app.middleware import rate_limit_payment_mutations, verify_bot_key
from app.routers.orders.booster import answer_assignment, booster_earnings, completed_list
from app.services.booster_payouts import most_by_hand, paid_orders, refuse_if_paid
from app.routers.orders.completion import complete
from app.routers.orders.crud import mark_handed_over, mark_payment_sent
from app.routers.orders.refunds import BotReceipt, SendRefund, confirm_discord, send_discord
from app.schemas.order import CollectedBy, HandOver, PayTo, RefundSummary
from app.schemas.raid import SeatOfOrder
from app.schemas.transaction import CameWith, GivenBy, TransactionCreate
from app.schemas.user import GameRole
from app.routers.orders._settlement import announce_end, finish_order, settle_cancellation
from app.errors import validate_enum
from app.models.order import CUSTOM_REQUEST, Order, OrderStatus, Faction, Region, BoostStep, ActorType
from app.models.order import TransitionType, without_marks
from app.models.order import FORMER_BOOSTER_STATUSES, Delivery, OrderBooster, BoosterRole, OrderBoosterStatus, AssemblyStatus
from app.models.order import _utc_now_naive
from app.permissions import (
    ALL_PERMISSIONS, MANAGE_ORDERS, MANAGE_PAYMENTS, discord_admin, discord_permission, has_permission, refuse_gold_of_ones_own,
)
from app.services.state_machine import (
    FROM_DISCORD, cancel_reason, execute_status_transition, execute_step_transition, first_started_at, record_transition, sent_back,
)
from app.services.assembly_service import (
    InvalidStateError,
    AssemblyRuleError,
    NotEligibleError,
    RoleCapacityError,
    assembly_service,
    booster_names,
    booster_order_filter,
    booster_share,
    locked_share,
    open_orders,
)
from sqlalchemy.orm import joinedload
from uuid import NAMESPACE_OID, UUID, uuid4, uuid5
from app.models.user import User, UserRole
from app.services.auth import (
    NOT_A_BOOSTER, YOU_ARE_NO_BOOSTER, YOU_HAVE_NO_PROFILE, discord_account, has_role, refuse_outside_the_server, refuse_unless_booster,
)
from app.models.service import MAX_BOOSTERS, Service, ServiceCategory
from app.models.customer import OrderProgress
from app.models.customer_experience import STEP_INFO, OrderScreenshot
from app.models.transaction import Transaction, TransactionType, PaymentMethod
from app.services.notification_service import notify_price_set
from app.services.order_notices import (
    announce_booster, announce_no_order_ticket, announce_no_ticket, announce_progress, announce_ready, announce_stage, everybody_in,
)
from app.services.analytics_service import analytics_service, completion_rate
from app.services.collected_notices import announce_new_price
from app.services.collected_orders import (
    collected_by, collects_with, hand_over_of, not_allowed, pay_back_to, summaries, to_hand_over,
)
from app.services.commission_service import advertiser_totals, commissions, format_rate_display, kept_of, order_commission, order_rate_bp, tier_rate
from app.services.customer_tier_service import tier_progress
from app.services.dispute_refunds import given_back
from app.services.marketing_service import marketing_service
from app.services.order_service import (
    balances_of, calculate_order_total, charge_order_total, generate_order_number, loyalty_tier_of, made_before,
    pay_with_balance, platform_earnings, refuse_another_price, refuse_booking_for_oneself, refuse_more_requests, refuse_more_unpaid,
    refuse_options_to_choose, refuse_suspended, required_options, service_price, take_the_sale_booked, team_for, who_earns,
)
from app.services.ledger import announce_written, write_down
from app.services.payment_confirmation import (
    confirm_if_paid, confirm_payment, refuse_to_cancel_ones_own, refuse_to_confirm_ones_own,
)
from app.services.operations_service import current_orders_of, open_dispute
from app.services.payment_deadline import (
    asks_for_gold, cancelled_since, latest_schedule, payment_expired, set_price, waits_for_receiver,
)
from app.services.raid_prices import refuse_raids
from app.services.booster_stats import completed_jobs
from app.services.raid_seats import seats_of
from app.services.referral_service import (
    HOW_IT_WORKS, YOURS, promise_text, referral_info, use_friend_code,
)
from app.validation import CharacterName, DiscordId, OrderNotes, RealmName, refuse_bundle_mark
from app.websocket import QUEUE, ROLLS, manager
from app.services.tier_service import WHAT_COUNTS, get_active_configs, get_tier_config, how_to_reach, next_by_orders
from app.services.team_sync import (
    TEAM, announce_status, announce_team, refresh_team, refuse_unless_builder,
    refuse_unless_leader, refuse_unless_replacer, team_state, tell_customer, tell_invited,
)
from app.services.assignment_service import (
    is_in_order, log_assignment, refuse_if_finished, refuse_unfit_booster, refuse_unless_doing,
)
from app.services.roll_service import (
    ROLL_MINUTES, add_roll, change_leader, close_roll, former_boosters, give_order, hand_over, load_rolls, pending_invitation,
    refuse_if_assigned, refuse_without_booster, reset_round, roll_state,
)
from app.routers.orders._helpers import (
    announce_assigned_over_roll, announce_balance, announce_new_order, announce_roll, announce_roll_closed_by_request,
    notify_bot_roll_state, tell_paid_with_balance,
)
from app.services.audit_service import log_audit_event, log_order_event
from app.services.screenshots import CAPTION_LENGTH, add_screenshot, announce_screenshots, waiting_for_discord
from app.models.audit import AuditAction, AuditLog
from app.wording import category_name, counted

logger = logging.getLogger(__name__)


router = APIRouter(prefix="/bot", tags=["Bot Integration"])


# The limit of these two is of whoever uses the command: a raid run gives the gold of all its seats back at once.
@router.post("/orders/{order_number}/refund/confirm", response_model=RefundSummary, dependencies=[Depends(verify_bot_key)])
async def confirm_bot_refund(order_number: str, data: BotReceipt, db: AsyncSession = Depends(get_db)):
    rate_limit_payment_mutations.take(f"discord:{data.discord_id}")
    return await confirm_discord(db, order_number, data)


@router.post("/orders/{order_number}/refund/send", dependencies=[Depends(verify_bot_key)])
async def send_bot_refund(
    order_number: str, data: SendRefund, response: Response, db: AsyncSession = Depends(get_db),
    admin: User = discord_permission(MANAGE_PAYMENTS),
):
    """/admin refund: the admin returned the gold of a cancelled order in the game, or needs another code."""
    rate_limit_payment_mutations.take(f"discord:{admin.discord_id}")
    return await send_discord(db, order_number, data, admin, response)


class BotSale(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    ends_at: datetime


class BotLoyalty(BaseModel):
    tier: str  # how it is called, as in /profile
    percentage: int


class BotService(BaseModel):
    """A service at the price of an order made now. full_price is the one without its sale, 0 where it is not sold.

    customer_price is what the customer who asks would pay: the price less the discount of their loyalty tier. An
    order is sent with the price without it, as on the web.
    """
    id: str
    name: str
    category: str
    category_name: str  # as the web calls it
    description: str
    price_eu: int
    price_us: int
    price_kr: int
    price_tw: int
    full_price_eu: int
    full_price_us: int
    full_price_kr: int
    full_price_tw: int
    customer_price_eu: int
    customer_price_us: int
    customer_price_kr: int
    customer_price_tw: int
    loyalty: BotLoyalty | None  # none for a customer without a discount, or if the bot does not say who asks
    sale: BotSale | None
    required_options: list[str]
    required_boosters: int  # the price is for all of them
    is_raid: bool  # it is only sold in its runs, and these are the prices of its cheapest seat


@router.get("/services", response_model=list[BotService])
async def list_bot_services(
    category: ServiceCategory | None = None,
    game_id: UUID | None = None,
    customer_discord_id: str | None = Query(None, max_length=50),
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
):
    """What Discord sells now. Not GET /services: that one is cached for an hour, and a sale can end in a minute."""
    query = select(Service).options(selectinload(Service.options)).where(Service.is_active.is_(True))
    if category:
        query = query.where(Service.category == category)
    if game_id:
        query = query.where(Service.game_id == game_id)
    services = (await db.scalars(query.order_by(Service.sort_order, Service.name))).all()
    sales = await marketing_service.get_flash_sales_of(db, services)
    customer = None
    if customer_discord_id:
        customer = await db.scalar(select(User).where(User.discord_id == customer_discord_id))
    loyalty = await loyalty_tier_of(db, customer) if customer else None

    def listed(service: Service) -> BotService:
        prices = {region.value: service_price(service, region.value, sales[service.id]) for region in Region}
        return BotService(
            id=str(service.id), name=service.name, category=service.category.value, description=service.description,
            category_name=category_name(service.category),
            **{f"price_{region}": price for region, price in prices.items()},
            **{f"full_price_{region}": service.get_price(region) for region in prices},
            **{
                f"customer_price_{region}": price - loyalty.discount(price) if loyalty else price
                for region, price in prices.items()
            },
            loyalty=BotLoyalty(tier=loyalty.called, percentage=loyalty.percentage) if loyalty else None,
            sale=sales[service.id],
            required_options=required_options(service),
            required_boosters=team_for(service).boosters,
            is_raid=service.raid_max_players is not None,
        )

    return [listed(service) for service in services]


class BotQuote(BaseModel):
    """What an order would be now, for the customer who asks. Reading it saves nothing and takes nothing."""
    price: int  # with its sale
    loyalty_discount_gold: int
    loyalty_discount_display: str | None
    affiliate_balance: int  # what the customer has
    loyalty_balance: int
    affiliate_balance_used: int
    loyalty_balance_used: int
    to_pay: int


@router.get("/quote", response_model=BotQuote)
async def quote_bot_order(
    service_id: UUID,
    region: Region,
    customer_discord_id: DiscordId,
    use_affiliate_balance: bool = False,
    use_loyalty_balance: bool = False,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
):
    """What the customer reads before they confirm, worked out as the order does it. The order checks it again."""
    service = await db.scalar(select(Service).options(selectinload(Service.options)).where(Service.id == service_id))
    if not service:
        raise HTTPException(404, "Service not found")
    if not service.is_active:
        raise HTTPException(400, "Service is not available")
    refuse_raids(service)
    if service.get_price(region.value) <= 0:
        raise HTTPException(400, f"This service is not available in {region.value.upper()}")
    refuse_options_to_choose(service)
    price = (await calculate_order_total(db, service, region.value, None)).total

    customer = await db.scalar(select(User).where(User.discord_id == customer_discord_id))
    if not customer:  # their first order makes their account
        return BotQuote(
            price=price, loyalty_discount_gold=0, loyalty_discount_display=None, affiliate_balance=0,
            loyalty_balance=0, affiliate_balance_used=0, loyalty_balance_used=0, to_pay=price,
        )
    refuse_suspended(customer)
    affiliate, milestones = await balances_of(db, customer)
    payment = await pay_with_balance(
        db, customer, price, affiliate=affiliate if use_affiliate_balance else 0,
        milestones=milestones if use_loyalty_balance else 0, spend=False,
    )
    return BotQuote(
        price=price,
        loyalty_discount_gold=payment.loyalty.gold if payment.loyalty else 0,
        loyalty_discount_display=payment.loyalty.name if payment.loyalty else None,
        affiliate_balance=affiliate, loyalty_balance=milestones,
        affiliate_balance_used=payment.affiliate, loyalty_balance_used=payment.milestones, to_pay=payment.to_pay,
    )


# A text, because a strict body takes no other thing from JSON.
OrderId = Annotated[str, AfterValidator(lambda value: str(UUID(value)))]


class BotOrderCreate(BaseModel):
    model_config = ConfigDict(strict=True)

    discord_id: DiscordId  # an advertiser writes the one of their customer
    discord_username: str = Field(..., max_length=100)
    discord_avatar: str | None = Field(None, max_length=255)
    service_id: str | None = Field(None, max_length=100)
    service_name: str = Field(..., max_length=600)  # a custom request brings its whole text here
    character_name: CharacterName
    character_realm: RealmName
    region: str = Field(..., max_length=10)
    faction: str = Field(..., max_length=10)
    notes: OrderNotes | None = Field(None, max_length=2000)
    # The price of the service, before the loyalty discount: the route works it out and refuses another one.
    total_gold: int = Field(..., le=999_999_999)
    advertiser_discord_id: DiscordId | None = None
    # Does whoever books it have the Advertiser role in Discord? The bot lets an admin in without it.
    is_advertiser: bool = True
    # They collect the gold of the customer, and hand it over less their commission. An admin has to allow it.
    advertiser_collects: bool = False
    scheduled_for: str | None = Field(None, max_length=50)
    # What the customer confirmed: the most to take from each balance, and what they read that is left to pay.
    affiliate_balance: int = Field(0, ge=0, le=999_999_999)
    loyalty_balance: int = Field(0, ge=0, le=999_999_999)
    expected_to_pay: int | None = Field(None, ge=0, le=999_999_999)
    # The bot names the order before it asks for it. Asking again with the same one gives the order that was made.
    order_id: OrderId | None = None


class BotOrderResponse(BaseModel):
    refund: RefundSummary | None = None
    given_back: int = 0  # gold that its customer has again, as on its page
    id: str
    order_number: str
    status: str
    current_step: BoostStep | None = None
    total_gold: int
    needs_price: bool = False
    paid_with_balance: bool = False
    loyalty_discount_gold: int | None = None
    loyalty_discount_display: str | None = None
    affiliate_balance_used: int = 0
    loyalty_balance_used: int = 0
    gold_paid: int = 0
    customer_discord_id: str
    booster_discord_id: str | None = None
    booster_names: list[str] = []  # who does it, as on its page
    discord_channel_id: str | None = None
    service_name: str
    character_name: str
    character_realm: str
    region: str
    faction: str
    notes: str | None = None
    required_boosters: int = 1
    role_template_override: dict[str, int] | None = None
    booster_earnings: int = 0
    assembly_status: str | None = None
    created_at: datetime
    payment_due_at: datetime | None = None
    scheduled_for: datetime | None = None
    pending_acceptance: bool = False
    invitation_expires_at: datetime | None = None
    started_at: datetime | None = None
    first_started_at: datetime | None = None
    former_boosters: list[str] = []  # who had a place in it and has not now: they are not in its ticket
    public_name: str | None = None  # the service, in a message that everybody reads. Not of an order that has just been made
    # Of an order that an advertiser has just booked.
    advertiser_cut: int = 0
    commission_rate_display: str | None = None
    hand_over: HandOver | None = None  # and that they collect
    collected_by: CollectedBy | None = None  # what its customer reads, if its advertiser collects it or did
    seat: SeatOfOrder | None = None  # what it bought in the run of a raid


class BotOrderUpdate(BaseModel):
    model_config = ConfigDict(strict=True)

    status: str | None = Field(None, max_length=50)
    reason: str | None = Field(None, max_length=2000)  # why, for the history of the order
    booster_discord_id: str | None = Field(None, max_length=50)
    total_gold: int | None = Field(None, gt=0, le=999_999_999)
    discord_channel_id: str | None = Field(None, max_length=50)
    deleted_channel_id: str | None = Field(None, max_length=50)  # the ticket that a null takes off, and no other

    @property
    def permissions(self) -> list[str]:
        """What an admin needs on the web to change this. Nothing for what the bot does by itself: it keeps the ticket of an
        order, and starts one whose booster has said yes."""
        sent = self.model_dump(exclude_unset=True, exclude={"discord_channel_id", "deleted_channel_id"})
        if sent in ({}, {"status": "in_progress"}):
            return []
        price = sent.keys() & {"total_gold"}  # in Record Payment, on the web
        return [*([MANAGE_PAYMENTS] if price else []), *([MANAGE_ORDERS] if sent.keys() - price else [])]


# How /book-order begins the notes of an order.
_BOOKED_BY = re.compile(r"^\[Booked by advertiser: [^\]]*\]")


def _made_order(order: Order, data: BotOrderCreate, hand_over: HandOver | None) -> BotOrderResponse:
    rate_bp = order.advertiser_commission_rate_bp
    return BotOrderResponse(
        id=str(order.id),
        order_number=order.order_number,
        status=order.status.value,
        total_gold=order.total_gold,
        needs_price=order.needs_price,
        paid_with_balance=order.paid_with_balance,
        loyalty_discount_gold=order.loyalty_discount_gold,
        loyalty_discount_display=order.loyalty_discount_display,
        affiliate_balance_used=order.affiliate_balance_used,
        loyalty_balance_used=order.loyalty_balance_used,
        customer_discord_id=data.discord_id,
        service_name=data.service_name,
        scheduled_for=order.scheduled_for,
        current_step=order.current_step,
        character_name=order.character_name,
        character_realm=order.character_realm,
        region=order.region.value,
        faction=order.faction.value,
        required_boosters=order.required_boosters,
        booster_earnings=booster_share(order),
        assembly_status=order.assembly_status.value if order.assembly_status else None,
        created_at=order.created_at,
        payment_due_at=order.pay_before,
        advertiser_cut=order_commission(order, 0) if rate_bp is not None else 0,
        commission_rate_display=format_rate_display(rate_bp) if rate_bp is not None else None,
        hand_over=hand_over,
    )


@router.post("/orders", response_model=BotOrderResponse)
async def create_bot_order(
    data: BotOrderCreate,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """Create an order from the Discord bot."""
    if data.total_gold < 0:
        raise HTTPException(422, "The price cannot be negative")
    if data.advertiser_discord_id:
        refuse_booking_for_oneself(data.advertiser_discord_id, data.discord_id)
    elif data.advertiser_collects:
        raise HTTPException(422, "Only an advertiser can collect the gold of an order that they book.")
    if data.order_id and (made := await made_before(db, UUID(data.order_id), data.discord_id)):
        return _made_order(made, data, await hand_over_of(db, made))

    scheduled_for = None
    if data.scheduled_for is not None:
        try:
            requested = datetime.fromisoformat(data.scheduled_for)
        except ValueError:
            raise HTTPException(422, "Invalid schedule date")
        if requested.tzinfo is None or requested <= datetime.now(timezone.utc):
            raise HTTPException(422, "Provide a future time with a UTC offset")
        if requested > latest_schedule().replace(tzinfo=timezone.utc):
            days = get_settings().schedule_max_days
            raise HTTPException(422, f"Provide a time within the next {counted(days, 'day')}")
        scheduled_for = requested.astimezone(timezone.utc).replace(tzinfo=None)

    # Validate region and faction -- reject invalid values instead of silently
    # defaulting to EU/Horde which would place orders in the wrong region.
    region = validate_enum(data.region.lower(), Region, "region")
    faction = validate_enum(data.faction.lower(), Faction, "faction")

    # Check if this is a custom order (no service required)
    is_custom_order = data.service_name and (data.service_name.startswith("[CUSTOM]") or data.service_name.startswith("[ADVERTISER]"))

    if is_custom_order:
        try:
            refuse_bundle_mark(data.service_name, "request")
        except ValueError as e:
            raise HTTPException(422, str(e))

    # Find service by ID or name (unless custom order)
    service = None

    if not is_custom_order:
        if data.service_id:
            # Use provided service ID. Invalid UUIDs fall through to the
            # name-based lookup below -- this is intentional since callers
            # may pass a service name where a UUID is expected.
            from uuid import UUID as _UUID
            try:
                result = await db.execute(
                    select(Service).options(selectinload(Service.options)).where(Service.id == _UUID(data.service_id))
                )
                service = result.scalar_one_or_none()
            except ValueError:
                logger.debug("service_id %s is not a valid UUID, falling back to name lookup", data.service_id)

        if not service:
            # Fallback: try to find by name
            result = await db.execute(
                select(Service).options(selectinload(Service.options)).where(Service.name == data.service_name)
            )
            service = result.scalar_one_or_none()

        if not service:
            raise HTTPException(
                status_code=400,
                detail=f"Service not found. Please select a valid service from the list."
            )

        if not service.is_active:
            raise HTTPException(400, "Service is not available")
        refuse_raids(service)

    # Whatever an advertiser books has the price that they agreed with the customer.
    from_catalogue = service is not None and not data.advertiser_discord_id
    # An admin sets the price of a custom request later, as on the web, and a sale can take the whole price off.
    is_sold_here = from_catalogue and service.get_price(region.value) > 0
    if data.total_gold == 0 and not is_sold_here and not data.service_name.startswith("[CUSTOM]"):
        raise HTTPException(422, "This order needs a price. Only a custom request can wait for one.")
    if data.total_gold == 0 and data.advertiser_collects:
        raise HTTPException(422, "This order needs a price: its advertiser collects it now.")
    if scheduled_for is not None and not service:
        raise HTTPException(422, "Select an active service at its current regional price")

    uses_balance = data.affiliate_balance > 0 or data.loyalty_balance > 0
    if uses_balance and not from_catalogue:
        # An advertiser also writes the Discord id of their customer, who has not agreed to use their gold.
        raise HTTPException(422, "Balance only pays the services of the catalogue")
    if uses_balance and (data.expected_to_pay is None or data.order_id is None):
        raise HTTPException(422, "Using balance needs what the customer confirmed and the id of the order")

    if uses_balance:
        user = await discord_account(db, data.discord_id)
    else:
        user = await db.scalar(select(User).where(User.discord_id == data.discord_id))
    refuse_suspended(user, booked=data.advertiser_discord_id is not None)
    advertiser = booker = None  # who is paid for bringing the customer, and who made the order for them
    if data.advertiser_discord_id:
        advertiser = await db.scalar(select(User).where(User.discord_id == data.advertiser_discord_id))
        refuse_suspended(advertiser)
        if not data.is_advertiser and not (advertiser and has_role(advertiser, "advertiser")):
            # Nothing says that they bring customers: they are here as an admin, and it is their account that says it.
            await discord_admin(db, data.advertiser_discord_id, MANAGE_ORDERS)
        booker = advertiser
        if advertiser and not (advertiser := who_earns(advertiser)):
            data.notes = _BOOKED_BY.sub("[Booked by an admin]", data.notes or "")
        await refuse_outside_the_server(data.discord_id)
    theirs = (None, None)  # the character that the customer pays. The platform gives its own when the order is saved
    if data.advertiser_collects:
        if not booker:  # an account that does not exist yet has not been allowed
            raise not_allowed(region, faction)
        theirs = await collects_with(db, advertiser, region, faction)
    if service is None and data.total_gold == 0 and user:
        await refuse_more_requests(db, user, booked=data.advertiser_discord_id is not None)

    total_gold, sale, payment = data.total_gold, None, None
    if from_catalogue:
        refuse_options_to_choose(service)
        try:
            price = await charge_order_total(
                db, service, region.value, None, customer_id=user.id if user else None
            )
        except ValueError as e:
            raise HTTPException(400, str(e))
        refuse_another_price(data.total_gold, price.total)
        total_gold, sale = price.total, price.sale
        # As the order window of the web: off the price with the sale.
        if user:
            payment = await pay_with_balance(
                db, user, total_gold, affiliate=data.affiliate_balance, milestones=data.loyalty_balance,
                expected_to_pay=data.expected_to_pay,
            )
            total_gold = payment.to_pay
    elif service and data.advertiser_discord_id:
        try:
            sale = await take_the_sale_booked(db, service, region.value, total_gold, customer_id=user.id if user else None)
        except ValueError as e:
            raise HTTPException(400, str(e))
    loyalty = payment.loyalty if payment else None
    if user and not data.advertiser_discord_id:
        await refuse_more_unpaid(db, user)

    if not user:
        user = User(
            discord_id=data.discord_id,
            discord_username=data.discord_username,
            discord_avatar=data.discord_avatar,
            role=UserRole.CUSTOMER,
            roles=["customer"],
        )
        db.add(user)
        await db.flush()

    if data.advertiser_discord_id and not booker:
        # Create advertiser user if doesn't exist
        advertiser = booker = User(
            discord_id=data.advertiser_discord_id,
            discord_username=f"Advertiser-{data.advertiser_discord_id[-4:]}",
            role=UserRole.ADVERTISER,
            roles=["customer", "advertiser"],
        )
        db.add(advertiser)
        await db.flush()

    # Generate order number (centralised helper, uses MAX to avoid race conditions)
    order_number = await generate_order_number(db)

    # For custom orders, include the service description in notes
    notes = data.notes
    if is_custom_order:
        custom_desc = without_marks(data.service_name)
        notes = CUSTOM_REQUEST + custom_desc + (f"\n\n{notes}" if notes else "")

    # Snapshot advertiser commission rate at creation time (basis points)
    commission_rate_bp = await tier_rate(db, advertiser.advertiser_tier) if advertiser else None

    # Create order
    team = team_for(service)
    from app.utils.code_generation import generate_payment_code as _gen_code
    order = Order(
        id=UUID(data.order_id) if data.order_id else uuid4(),
        order_number=order_number,
        verification_code=_gen_code(),
        customer_id=user.id,
        service_id=service.id if service else None,
        game_id=service.game_id if service else None,
        required_boosters=team.boosters,
        role_template_override=team.roles,
        advertiser_id=advertiser.id if advertiser else None,
        advertiser_commission_rate_bp=commission_rate_bp,
        advertiser_collects=data.advertiser_collects,
        pay_to_character=theirs[0],
        pay_to_realm=theirs[1],
        total_gold=total_gold,
        affiliate_balance_used=payment.affiliate if payment else 0,
        loyalty_balance_used=payment.milestones if payment else 0,
        loyalty_discount_percentage=loyalty.percentage if loyalty else None,
        loyalty_tier_at_creation=loyalty.tier if loyalty else None,
        loyalty_discount_gold=loyalty.gold if loyalty else None,
        flash_sale_id=sale.id if sale else None,
        character_name=data.character_name,
        character_realm=data.character_realm,
        region=region,
        faction=faction,
        scheduled_for=scheduled_for,
        notes=notes,
        status=OrderStatus.PENDING
    )

    db.add(order)
    await db.flush()
    # The same beginning and the same entry for the staff as on the web, with whoever made it.
    author = booker or user
    await record_transition(
        db=db, order_id=order.id, transition_type=TransitionType.STATUS, from_value=None, to_value=OrderStatus.PENDING.value,
        actor_type=ActorType.ADVERTISER if advertiser else ActorType.ADMIN if booker else ActorType.CUSTOMER, actor_id=author.id,
    )
    await log_audit_event(
        db, AuditAction.ORDER_CREATED, author, resource_type="order", resource_id=order_number,
        resource_name=f"{order_number} - {order.sold_as(service)}",
        details={
            "source": "discord", "service_id": str(service.id) if service else None, "character_name": data.character_name,
            "region": region.value, "total_gold": total_gold, **({"advertiser_collects": True} if data.advertiser_collects else {}),
            **({"flash_sale": sale.name} if sale else {}),
            **({"affiliate_balance_used": order.affiliate_balance_used} if order.affiliate_balance_used else {}),
            **({"loyalty_balance_used": order.loyalty_balance_used} if order.loyalty_balance_used else {}),
            **({"loyalty_discount_percentage": loyalty.percentage, "loyalty_tier": loyalty.tier,
                "loyalty_discount_gold": loyalty.gold} if loyalty else {}),
        },
    )
    if order.paid_with_balance:
        await confirm_payment(db, order, admin=None, client_ip=None)
    await db.commit()
    await db.refresh(order)

    await announce_new_order(order)
    await announce_balance(order)
    if order.paid_with_balance:
        await tell_paid_with_balance(db, order)

    return _made_order(order, data, await hand_over_of(db, order))


@router.get("/orders/{order_number}", response_model=BotOrderResponse)
async def get_bot_order(
    order_number: str,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """Get order by order number."""
    result = await db.execute(
        select(Order, *pending_invitation(), locked_share(), former_boosters(), first_started_at(), booster_names())
        .where(Order.order_number == order_number.upper())
    )
    row = result.one_or_none()

    if not row:
        raise HTTPException(status_code=404, detail="Order not found")
    order, pending_acceptance, invitation_expires_at, locked, former, first_start, names = row

    # Get customer discord_id
    customer_result = await db.execute(
        select(User).where(User.id == order.customer_id)
    )
    customer = customer_result.scalar_one()

    # Get service name (might be NULL if deleted)
    service = None
    if order.service_id:
        service_result = await db.execute(
            select(Service).where(Service.id == order.service_id)
        )
        service = service_result.scalar_one_or_none()

    # Get booster discord_id if assigned
    booster_discord_id = None
    if order.booster_id:
        booster_result = await db.execute(
            select(User).where(User.id == order.booster_id)
        )
        booster = booster_result.scalar_one_or_none()
        if booster:
            booster_discord_id = booster.discord_id

    service_name = order.sold_as(service)  # as on its page

    return BotOrderResponse(
        id=str(order.id),
        order_number=order.order_number,
        status=order.status.value,
        total_gold=order.total_gold,
        needs_price=order.needs_price,
        paid_with_balance=order.paid_with_balance,
        loyalty_discount_gold=order.loyalty_discount_gold,
        loyalty_discount_display=order.loyalty_discount_display,
        affiliate_balance_used=order.affiliate_balance_used,
        loyalty_balance_used=order.loyalty_balance_used,
        gold_paid=order.gold_paid,
        refund=order.refund,
        given_back=(await given_back(db, order)).get(order.id, 0),
        customer_discord_id=customer.discord_id,
        booster_discord_id=booster_discord_id,
        booster_names=names,
        discord_channel_id=order.discord_channel_id,
        service_name=service_name,
        public_name=order.shown_as(service),
        scheduled_for=order.scheduled_for,
        current_step=order.current_step,
        character_name=order.character_name,
        character_realm=order.character_realm,
        region=order.region.value,
        faction=order.faction.value,
        notes=order.notes,
        required_boosters=order.required_boosters,
        role_template_override=order.role_template_override,
        booster_earnings=booster_share(order, locked),
        assembly_status=order.assembly_status.value if order.assembly_status else None,
        created_at=order.created_at,
        payment_due_at=order.pay_before,
        pending_acceptance=pending_acceptance,
        invitation_expires_at=invitation_expires_at,
        started_at=order.started_at,
        first_started_at=first_start,
        former_boosters=former,
        collected_by=(await collected_by(db, [order])).get(order.id),
        seat=(await seats_of(db, [order])).get(order.id),
    )


class AssignmentBotRequest(BaseModel):
    """Who answers, completes or pays an order from Discord."""
    model_config = ConfigDict(strict=True)

    discord_id: str = Field(..., max_length=50)


class PaidFromDiscord(AssignmentBotRequest):
    paid_advertiser: bool = False  # as SaidPaid, on the web


class BotPayment(BaseModel):
    """What the customer reads in their ticket to pay. The code proves whose the gold is: the bot writes it there, and only an
    admin of the payments reads it anywhere else (BotGold)."""
    order_number: str
    left: int = 0  # nothing: it is paid, it has no price yet or the customer says that they sent it (is_sent)
    is_sent: bool = False  # an admin has to look for it: nobody asks the customer for it again
    pay_to: PayTo | None = None  # none: an admin says it in the ticket
    waits: bool = False  # nobody can be paid yet, so no time runs (payment_deadline.py)
    code: str | None = None
    collected_by: CollectedBy | None = None  # its advertiser receives it, and not an admin
    hold: bool = False  # a seat of a run: somebody else says that they paid for the last one, so this gold is not sent yet


@router.get("/orders/{order_number}/payment", response_model=BotPayment)
async def bot_order_payment(order_number: str, db: AsyncSession = Depends(get_db), _: bool = Depends(verify_bot_key)):
    """How to pay an order that waits for its payment."""
    order = await db.scalar(select(Order).where(Order.order_number == order_number.upper()))
    if not order:
        raise HTTPException(404, "Order not found")
    left = order.total_gold - (order.gold_paid or 0) if order.status == OrderStatus.PENDING else 0
    is_sent = left > 0 and order.payment_submitted_at is not None
    who = (await collected_by(db, [order])).get(order.id)
    seat = (await seats_of(db, [order])).get(order.id)
    if left > 0 and not is_sent and seat and not seat.can_pay:
        return BotPayment(order_number=order.order_number, hold=seat.hold)
    if left <= 0 or is_sent:
        return BotPayment(order_number=order.order_number, is_sent=is_sent, collected_by=who)
    return BotPayment(
        order_number=order.order_number, left=left, pay_to=order.pay_to, waits=waits_for_receiver(order), code=order.verification_code,
        collected_by=who,
    )


class BotGold(BaseModel):
    """What an admin reads before they write down the gold of an order, or give it back: whose it is. Several customers can send
    the same amount at once."""
    order_number: str
    status: OrderStatus
    service_name: str
    character_name: str
    character_realm: str
    total_gold: int
    gold_paid: int
    left: int
    is_sent: bool  # the customer says that they sent it
    code: str
    refund: RefundSummary | None
    customer_discord_id: str
    collected_by: CollectedBy | None = None
    hand_over: HandOver | None = None  # what its advertiser has to give to an admin
    seat: SeatOfOrder | None = None  # what it bought in the run of a raid, and if it is taken


@router.get("/orders/{order_number}/gold", response_model=BotGold, dependencies=[Depends(verify_bot_key)])
async def bot_order_gold(order_number: str, db: AsyncSession = Depends(get_db), admin: User = discord_permission(MANAGE_PAYMENTS)):
    """For /admin confirm and /admin refund. Only an admin of the payments reads the code here."""
    order = await db.scalar(
        select(Order).options(selectinload(Order.service), selectinload(Order.customer))
        .where(Order.order_number == order_number.upper())
    )
    if not order:
        raise HTTPException(404, "Order not found")
    await refuse_gold_of_ones_own(db, admin, order, is_locked=False)  # here, and not after they have written the code in a window
    paid = order.gold_paid or 0
    return BotGold(
        order_number=order.order_number, status=order.status, service_name=order.sold_as(order.service),
        character_name=order.character_name, character_realm=order.character_realm, total_gold=order.total_gold, gold_paid=paid,
        left=max(0, order.total_gold - paid), is_sent=order.payment_submitted_at is not None, code=order.verification_code,
        refund=order.refund, customer_discord_id=order.customer.discord_id,
        collected_by=(await collected_by(db, [order])).get(order.id), hand_over=await hand_over_of(db, order),
        seat=(await seats_of(db, [order])).get(order.id),
    )


@router.get("/orders/{order_number}/hand-over", response_model=HandOver, dependencies=[Depends(verify_bot_key)])
async def bot_hand_over(order_number: str, discord_id: str = Query(..., max_length=50), db: AsyncSession = Depends(get_db)):
    """What the advertiser of a collected order does with its gold. It asks for no role: they can have lost it with the gold in
    their hands. For anybody else it does not exist."""
    order = await db.scalar(select(Order).where(Order.order_number == order_number.upper()))
    user = await db.scalar(select(User).where(User.discord_id == discord_id))
    if not order or not user or order.advertiser_id != user.id:
        raise HTTPException(404, "Order not found")
    if not (view := await hand_over_of(db, order)):
        raise HTTPException(409, "An admin collects the gold of this order.")
    return view


@router.post("/orders/{order_number}/handed-over", response_model=HandOver, dependencies=[Depends(verify_bot_key)])
async def bot_handed_over(
    order_number: str, data: AssignmentBotRequest, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db),
):
    """Its advertiser says that an admin has the gold, by the rules of the web."""
    advertiser = await discord_account(db, data.discord_id)
    refuse_suspended(advertiser)
    order = await mark_handed_over(db, Order.order_number == order_number.upper(), advertiser, background_tasks)
    return await hand_over_of(db, order)


@router.get("/orders/{order_number}/export")
async def export_order(
    order_number: str,
    discord_id: str = Query(..., max_length=50),
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """What the addon needs of an order: the character of its customer and who does it.

    For its boosters, the advertiser who booked it and the admins of the orders. For anybody else it does not exist.
    """
    order = await db.scalar(
        select(Order).options(selectinload(Order.service)).where(Order.order_number == order_number.upper())
    )
    user = await db.scalar(select(User).where(User.discord_id == discord_id))
    if not (order and user and not user.is_banned and (
        order.advertiser_id == user.id or has_permission(user, MANAGE_ORDERS) or await is_in_order(db, order, user)
    )):
        raise HTTPException(status_code=404, detail="Order not found")

    # Not whoever declined or was replaced: the exports of the addon invite with this list.
    ob_result = await db.execute(
        select(OrderBooster)
        .where(
            OrderBooster.order_id == order.id,
            OrderBooster.status.notin_([OrderBoosterStatus.DECLINED, OrderBoosterStatus.REASSIGNED]),
        )
        .options(joinedload(OrderBooster.booster))
    )
    order_boosters = ob_result.unique().scalars().all()

    boosters = []
    for ob in order_boosters:
        booster_data = {
            "discord_id": ob.booster.discord_id if ob.booster else None,
            "discord_username": ob.booster.discord_username if ob.booster else None,
            "role": ob.plays or ob.role.value,
            "status": ob.status.value if ob.status else "pending",
        }
        boosters.append(booster_data)

    # Fallback: if none of those entries but order has a single booster_id
    if not boosters and order.booster_id:
        booster_result = await db.execute(
            select(User).where(User.id == order.booster_id)
        )
        booster = booster_result.scalar_one_or_none()
        if booster:
            boosters.append({
                "discord_id": booster.discord_id,
                "discord_username": booster.discord_username,
                "role": "dps",
                "status": "accepted",
            })

    return {
        "order_number": order.order_number, "service_name": order.sold_as(order.service),
        "character_name": order.character_name, "character_realm": order.character_realm, "faction": order.faction, "region": order.region,
        "boosters": boosters,
    }


@router.get("/permission", dependencies=[Depends(verify_bot_key)])
async def check_bot_permission(
    permission: Literal[tuple(ALL_PERMISSIONS)], admin_discord_id: str = Query(..., max_length=50),
    db: AsyncSession = Depends(get_db),
):
    """For a command of an admin that asks for nothing else here, like the one that posts the prices in a channel."""
    await discord_admin(db, admin_discord_id, permission)
    return {"allowed": True}


@router.get("/stats/orders", dependencies=[Depends(verify_bot_key)])
async def bot_order_stats(
    db: AsyncSession = Depends(get_db),
    admin: User = discord_permission(MANAGE_ORDERS),
):
    """Count all statuses in the same snapshot without loading individual orders."""
    rows = await db.execute(
        select(Order.status, func.count(Order.id), func.sum(Order.total_gold), func.sum(Order.gold_paid))
        .group_by(Order.status)
    )
    counts = {status.value: 0 for status in OrderStatus}
    completed_gold = gold_received = 0
    for status, count, value, paid in rows:
        counts[status.value] = count
        gold_received += int(paid or 0)
        if status == OrderStatus.COMPLETED:
            completed_gold = int(value or 0)
    return {
        "counts": counts, "completed_gold": completed_gold, "gold_received": gold_received,
        "platform_earnings": await platform_earnings(db), "completion_rate": completion_rate(counts["completed"], counts["cancelled"]),
    }


@router.get("/stats/boosters", dependencies=[Depends(verify_bot_key)])
async def bot_top_boosters(
    limit: int = Query(5, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
    admin: User = discord_permission(MANAGE_ORDERS),
):
    """Who leads the list of /admin summary: every member of a team counts, with what they earned."""
    return {"boosters": await analytics_service.get_top_boosters(db, limit)}


@router.get("/orders")
async def list_bot_orders(
    status: str | None = None,
    customer_discord_id: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    admin_discord_id: str | None = Query(None, max_length=50),
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """List orders for bot. The commands of the admins say who asks, and the bot asks for its own checks without anybody."""
    if admin_discord_id is not None:
        await discord_admin(db, admin_discord_id, MANAGE_ORDERS)
    query = select(
        Order, *pending_invitation(), payment_expired(), locked_share(), open_dispute(), cancel_reason(),
        former_boosters(), sent_back(), first_started_at(), booster_names(),
    ).options(
        selectinload(Order.customer), selectinload(Order.service), selectinload(Order.booster),
    )

    wanted = []
    if status:
        status_enum = validate_enum(status.lower(), OrderStatus, "status")
        wanted.append(Order.status == status_enum)
        if status_enum == OrderStatus.CANCELLED:
            # Only the bot tells the customer and the boosters about these, and it reads the first page: an
            # old order must be on it until it is told. Not one from before this rule, weeks later.
            query = query.order_by(and_(
                Order.cancellation_dm_sent.is_(False), or_(payment_expired(), cancelled_since(timedelta(days=7))),
            ).desc())

    if customer_discord_id is None:
        # A seat of a run that is paid is of its run (GET /bot/raids). Before that it has a payment ticket as any other order, and
        # after it is cancelled that ticket closes
        wanted.append(or_(Order.takes_a_booster, Order.status.in_([OrderStatus.PENDING, OrderStatus.CANCELLED])))
    if customer_discord_id is not None:
        # A first-time Discord user may have no local account yet. Only an
        # omitted filter denotes the staff listing.
        if not customer_discord_id.strip():
            return {"orders": [], "total": 0}
        wanted.append(Order.customer_id.in_(
            select(User.id).where(User.discord_id == customer_discord_id)
        ))

    query = query.where(*wanted).order_by(Order.created_at.desc(), Order.id.desc()).offset(offset).limit(limit)
    result = (await db.execute(query)).all()
    who_collects, seats = await collected_by(db, [row[0] for row in result]), await seats_of(db, [row[0] for row in result])
    went_back = await given_back(db, *(row[0] for row in result)) if customer_discord_id is not None else {}  # only /my-status says it

    response = []
    for order, pending_acceptance, invitation_expires_at, expired_unpaid, locked, disputed, why, former, back, first_start, names in result:
        customer = order.customer
        service = order.service
        booster_discord_id = order.booster.discord_id if order.booster else None

        service_name = order.sold_as(service)

        response.append({
            "id": str(order.id),
            "order_number": order.order_number,
            "status": order.status.value,
            "total_gold": order.total_gold,
            "needs_price": order.needs_price,
            "paid_with_balance": order.paid_with_balance,
            # Its payment ticket has the button that says that it was sent
            "asks_for_gold": asks_for_gold(order) and (order.id not in seats or seats[order.id].can_pay),
            "gold_paid": order.gold_paid,
            "collected_by": who_collects.get(order.id),
            "seat": seats.get(order.id),
            "refund": order.refund,
            "given_back": went_back.get(order.id, 0),
            "customer_discord_id": customer.discord_id,
            "customer_name": customer.discord_username,
            "scheduled_for": order.scheduled_for,
            "current_step": order.current_step,
            "booster_discord_id": booster_discord_id,
            "booster_names": names,
            "discord_channel_id": order.discord_channel_id,
            "service_name": service_name,
            "public_name": order.shown_as(service),  # for a message that everybody reads
            "character_name": order.character_name,
            "character_realm": order.character_realm,
            "region": order.region.value,
            "faction": order.faction.value,
            "booster_id": str(order.booster_id) if order.booster_id else None,
            "notes": order.notes,
            "required_boosters": order.required_boosters,
            "role_template_override": order.role_template_override,
            "assembly_status": order.assembly_status.value if order.assembly_status else None,
            "roll_ends_at": order.roll_ends_at,
            "booster_earnings": booster_share(order, locked),
            "created_at": order.created_at.isoformat(),
            "cancellation_dm_sent": order.cancellation_dm_sent,
            "payment_expired": expired_unpaid,
            "cancel_reason": why,
            "open_dispute": disputed,  # it keeps its ticket
            "pending_acceptance": pending_acceptance,
            "invitation_expires_at": invitation_expires_at.isoformat() if invitation_expires_at else None,
            "started_at": order.started_at.isoformat() if order.started_at else None,
            "first_started_at": first_start.isoformat() if first_start else None,  # its ticket is from then
            "former_boosters": former,  # who had a place in it and has not now: they are not in its ticket
            "sent_back": back,  # an admin took it back from in progress: only its booster starts it again
        })

    return {"orders": response, "total": await db.scalar(select(func.count(Order.id)).where(*wanted))}


class OpenTicket(BaseModel):
    model_config = ConfigDict(strict=True)

    channel_id: str = Field(..., pattern=r"^\d{1,20}$")
    order_number: str | None = Field(None, max_length=50)  # the one in its name, if it has one


class OpenTickets(BaseModel):
    model_config = ConfigDict(strict=True)

    tickets: list[OpenTicket] = Field(..., max_length=500)  # a server has no more channels


def _made_at(channel_id: str) -> datetime:
    """When Discord made a channel, in UTC: its id counts the milliseconds since 2015."""
    return datetime(2015, 1, 1) + timedelta(milliseconds=int(channel_id) >> 22)


@router.post("/tickets/ended")
async def list_ended_tickets(data: OpenTickets, db: AsyncSession = Depends(get_db), _: bool = Depends(verify_bot_key)):
    """Which of the tickets that are open in Discord are of an order that ended: cancelled, or completed and paid.

    An order with an open dispute keeps its ticket. Asked for each ticket, so an old order is found too, and by its
    number when the order lost the id of its channel. Not one older than the order, also if the order has its id: it is of
    another order, from a database that this server had before, and the bot took it for this one by its name.
    """
    numbers = [ticket.order_number.upper() for ticket in data.tickets if ticket.order_number]
    rows = (await db.execute(
        select(Order.id, Order.order_number, Order.status, Order.discord_channel_id, Order.created_at,
               payment_expired().label("payment_expired"), cancel_reason().label("cancel_reason"),
               open_dispute().label("disputed"))
        .where(or_(
            Order.discord_channel_id.in_([ticket.channel_id for ticket in data.tickets]), Order.order_number.in_(numbers),
        ))
    )).all()
    by_channel = {row.discord_channel_id: row for row in rows if row.discord_channel_id}
    by_number = {row.order_number: row for row in rows}
    paid = await paid_orders(db, [row.id for row in rows if row.status == OrderStatus.COMPLETED])
    ended = []
    for ticket in data.tickets:
        # The clocks of Discord and of this server can differ a little
        made = _made_at(ticket.channel_id) + timedelta(minutes=5)
        named = by_number.get((ticket.order_number or "").upper())
        order = next((one for one in (by_channel.get(ticket.channel_id), named) if one and made > one.created_at), None)
        if order and not order.disputed and (order.status == OrderStatus.CANCELLED or order.id in paid):
            ended.append({
                "channel_id": ticket.channel_id, "order_number": order.order_number, "status": order.status.value,
                "cancel_reason": order.cancel_reason, "payment_expired": order.payment_expired,
            })
    return {"tickets": ended}


class ClosedTicket(BaseModel):
    """A support ticket that is not there any more. People are their Discord ID."""
    model_config = ConfigDict(strict=True)

    channel_id: str = Field(..., pattern=r"^\d{1,20}$")  # no other ticket has it
    opened_by: str | None = Field(None, max_length=50)  # None: the bot could not tell
    closed_by: str | None = Field(None, max_length=50)  # None: nobody did, and `why` says it
    why: str | None = Field(None, max_length=200)
    transcript: str | None = Field(None, max_length=200)  # its link. None: the server keeps none


@router.post("/tickets/closed")
async def write_down_a_closed_ticket(data: ClosedTicket, db: AsyncSession = Depends(get_db), _: bool = Depends(verify_bot_key)):
    """One line of the Audit Log, which is all that the website knows of the ticket. The bot asks again if the answer does not arrive."""
    line = uuid5(NAMESPACE_OID, f"ticket {data.channel_id}")
    if await db.get(AuditLog, line):
        return {"success": True}
    people = {user.discord_id: user for user in await db.scalars(select(User).where(User.discord_id.in_([data.opened_by, data.closed_by])))}
    opened_by, nobody_here = people.get(data.opened_by), "Somebody without an account"
    # Only an account has its name and its ID in the line, which go with it (accounts.py). Of anybody else, also of whoever asked in the ticket
    # to be deleted, nobody could take them out of here: the transcript has who they are. Only who opened it and the admins can close it
    await log_audit_event(
        db, AuditAction.TICKET_CLOSED, people.get(data.closed_by), resource_type="ticket", id=line,
        user_name=None if not data.closed_by else nobody_here if data.closed_by == data.opened_by else "An admin without an account",
        resource_id=opened_by.discord_id if opened_by else None,
        resource_name=opened_by.discord_username if opened_by else nobody_here if data.opened_by else "Not known",
        details={**({"reason": data.why} if data.why else {}), "transcript": data.transcript or "This server keeps none"},
    )
    await db.commit()
    return {"success": True}


@router.patch("/orders/{order_number}")
async def update_bot_order(
    order_number: str,
    data: BotOrderUpdate,
    background_tasks: BackgroundTasks,
    admin_discord_id: str | None = Query(None, max_length=50),
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """Update order from bot: what an admin does with a command, or what the bot does by itself."""
    admin = None
    for permission in data.permissions:
        admin = await discord_admin(db, admin_discord_id, permission)
    actor = {
        "actor_type": ActorType.ADMIN if admin else ActorType.SYSTEM, "actor_id": admin.id if admin else None,
    }
    reason = (data.reason or "").strip()

    result = await db.execute(
        select(Order).where(Order.order_number == order_number.upper()).with_for_update()
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    # What it was, to tell what changed
    old_status = order.status
    old_total_gold = order.total_gold
    old_booster_id = order.booster_id
    former = earned = None
    is_paid_now = False

    new_status = validate_enum(data.status.lower(), OrderStatus, "status") if data.status else None
    booster = None
    changes_booster = False
    # Without naming a booster, the bot only starts an order that has one who does not owe an answer. The order row is
    # locked: no answer can cross.
    unanswered = order.status == OrderStatus.CONFIRMED and await db.scalar(select(pending_invitation()[0]).where(Order.id == order.id))
    finished = order.status in (OrderStatus.COMPLETED, OrderStatus.CANCELLED)
    if data.booster_discord_id:
        booster = await db.scalar(select(User).where(User.discord_id == data.booster_discord_id))
        # All of it before the first change. Who leads a team is not named here, and is refused below.
        if order.required_boosters == 1:
            await refuse_unfit_booster(db, order, booster, admin)
            changes_booster = booster.id != order.booster_id
        if changes_booster:
            refuse_if_finished(order)
            await refuse_if_paid(db, order.id)

    if finished and new_status == order.status and not booster:
        # Somebody did it a moment before, or the deadline: a reason that is not kept does not look kept.
        raise HTTPException(409, f"This order is already {order.status.value}")
    # Whoever has a booster and is paid starts, from any of these, and over an open roll too: /admin assign sends back the
    # status it read, so "rolling" is one of them. "Confirmed" is the payment.
    names = booster is not None and order.required_boosters == 1 and not finished
    starts = names and order.status in (OrderStatus.CONFIRMED, OrderStatus.ROLLING, OrderStatus.IN_PROGRESS) and (
        new_status in (None, OrderStatus.CONFIRMED, OrderStatus.IN_PROGRESS) or new_status == order.status
    )
    if new_status and new_status != order.status and not starts:
        if order.required_boosters > 1 and new_status == OrderStatus.IN_PROGRESS:
            raise HTTPException(409, "Start a team through the team endpoint")
        if new_status == OrderStatus.IN_PROGRESS and not data.booster_discord_id:
            if unanswered:
                raise HTTPException(409, "No booster has accepted this order yet")
            refuse_without_booster(order)
            if admin is None and await db.scalar(select(sent_back()).where(Order.id == order.id)):
                raise HTTPException(409, "An admin took this order back: its booster starts it")
        if new_status == OrderStatus.ROLLING:
            refuse_if_assigned(order, data.booster_discord_id)
        await refuse_to_confirm_ones_own(db, order, new_status, admin, booster)
        await refuse_to_cancel_ones_own(db, order, new_status, admin)
        await execute_status_transition(
            db=db,
            order=order,
            new_status=new_status,
            reason=reason or FROM_DISCORD,
            **actor,
        )
        if new_status == OrderStatus.ROLLING:
            await reset_round(db, order)
        elif new_status == OrderStatus.IN_PROGRESS:
            await hand_over(db, order, order.booster_id)
            await execute_step_transition(
                db=db, order=order, new_step=BoostStep.WAITING, actor_type=ActorType.SYSTEM, actor_id=None,
            )

    if data.booster_discord_id and order.required_boosters > 1:
        raise HTTPException(409, "The highest roll leads a team. Later, /leader in its ticket chooses another leader")
    ended_round = None
    ended = old_status != order.status and order.status in (OrderStatus.COMPLETED, OrderStatus.CANCELLED)
    if names and ended:
        order.booster_id = booster.id  # it ends with them
        await hand_over(db, order, booster.id)
    elif names and (changes_booster or order.status == OrderStatus.CONFIRMED):
        ended_round = await give_order(db, order, booster.id, **actor)
    elif names:
        await hand_over(db, order, booster.id)  # it is theirs already: only the place of somebody from before can be wrong
    if changes_booster and old_booster_id:
        former = await db.get(User, old_booster_id)
        await log_order_event(db, AuditAction.ORDER_REASSIGNED, order, admin, details={
            "source": "discord", "old_booster_id": str(old_booster_id), "old_booster_name": former.discord_username,
            "new_booster_id": str(booster.id), "new_booster_name": booster.discord_username,
            "original_status": old_status.value,
        })
    elif changes_booster:
        await log_assignment(db, order, booster, admin)

    if data.total_gold is not None and await set_price(db, order, data.total_gold, admin, "bot_order_update"):
        is_paid_now = await confirm_if_paid(db, order, admin)

    # Null: the bot deleted the ticket. It waits before it does, and meanwhile the order can get the one of its booster.
    if "discord_channel_id" in data.model_fields_set and data.deleted_channel_id in (None, order.discord_channel_id):
        order.discord_channel_id = data.discord_channel_id

    if ended and order.status == OrderStatus.COMPLETED:
        earned = await finish_order(db, order, **actor)
        await log_order_event(db, AuditAction.ORDER_COMPLETED, order, admin, details={"source": "discord"})
    elif ended:
        await settle_cancellation(db, order, admin)
        await log_order_event(
            db, AuditAction.ORDER_CANCELLED, order, admin, details={"source": "discord", "reason": reason or None},
        )

    await db.commit()
    await db.refresh(order)

    if order.total_gold != old_total_gold and not is_paid_now:  # one that completes the payment is told as the payment, below
        await tell_customer(db, order, notify_price_set(db, order, order.total_gold, background_tasks))
        await db.commit()
        await announce_new_price(db, order, background_tasks)
    # Naming the booster that it has already changes nothing. While a roll winner had to answer, nobody heard their name.
    names_booster = changes_booster or bool(names and unanswered)
    if ended_round:
        await announce_assigned_over_roll(ended_round, background_tasks)
    if names_booster and order.status != OrderStatus.CANCELLED:
        # It says that they have the order, and how it is now: the start is not told apart.
        await announce_booster(db, order, background_tasks, booster, former)
    if ended:
        await announce_end(db, order, background_tasks, earned)
    elif not names_booster:
        await announce_status(db, order, old_status, background_tasks, by_the_bot=admin is None)
    elif new_status == OrderStatus.CONFIRMED or is_paid_now:  # it is paid too, and that is told apart
        await announce_status(db, order, old_status, background_tasks, now=OrderStatus.CONFIRMED)

    # Broadcast order update to web clients (manager auto-resolves UUID → discord_id)
    try:
        order_data = {"id": str(order.id), "order_number": order.order_number, "status": order.status.value}
        await manager.notify_order_update(order_data, str(order.customer_id) if order.customer_id else None, str(order.booster_id) if order.booster_id else None)
    except Exception:
        pass

    answer = {"success": True, "order_number": order.order_number, "status": order.status.value}
    if order.status == OrderStatus.CANCELLED and order.was_collected:  # whoever cancels it reads where the gold of its customer is
        answer |= {"collected_by": (await collected_by(db, [order]))[order.id], "kept": (await kept_of(db, order.id)).get(order.id, 0)}
    return answer


@router.post("/orders/{order_number}/no-ticket")
async def bot_without_a_ticket(
    order_number: str,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
):
    """The bot could not open the ticket of the booster of an order, or the payment ticket of one made in Discord. The ones of
    the web are asked from here, and the backend knows it (open_payment_ticket)."""
    order = await db.scalar(select(Order).where(Order.order_number == order_number.upper()))
    if not order:
        raise HTTPException(404, "Order not found")
    if order.booster_id and order.status != OrderStatus.PENDING:
        await announce_no_order_ticket(db, order, background_tasks)
    elif not order.discord_channel_id:
        await announce_no_ticket(db, order, background_tasks)
    return {"success": True}


class BotProgressCreate(BaseModel):
    model_config = ConfigDict(strict=True)

    booster_discord_id: str = Field(..., max_length=50)
    message: str = Field(..., max_length=500)
    progress_percent: int | None = Field(None, ge=0, le=100)


@router.post("/orders/{order_number}/progress")
async def create_order_progress(
    order_number: str,
    data: BotProgressCreate,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """Create a progress update for an order."""
    # Get order
    result = await db.execute(
        select(Order).where(Order.order_number == order_number.upper())
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    # Get booster
    booster_result = await db.execute(
        select(User).where(User.discord_id == data.booster_discord_id)
    )
    booster = booster_result.scalar_one_or_none()

    if not booster:
        raise HTTPException(status_code=404, detail=YOU_HAVE_NO_PROFILE)

    # Its booster, or anybody of its team
    if not await is_in_order(db, order, booster):
        raise HTTPException(status_code=403, detail="Not assigned to this order")
    refuse_unless_booster(booster)

    # Create progress update
    progress = OrderProgress(
        order_id=order.id,
        booster_id=booster.id,
        message=data.message,
        progress_percent=data.progress_percent
    )
    db.add(progress)
    await db.commit()
    await announce_progress(db, order, data.message, data.progress_percent, background_tasks)

    return {"success": True, "message": "Progress update created"}


@router.post("/orders/{order_number}/progress/picture")
async def create_order_progress_with_picture(
    order_number: str,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    booster_discord_id: str = Form(..., max_length=50),
    message: str = Form(..., max_length=500),
    progress_percent: int | None = Form(None, ge=0, le=100),
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
):
    """An update with a picture, by the rules of the web. If the picture is refused nothing is saved: they send it again."""
    order = await db.scalar(select(Order).where(Order.order_number == order_number.upper()))
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    user = await discord_account(db, booster_discord_id)
    refuse_unless_booster(user)

    await add_screenshot(db, order, user, file, message[:CAPTION_LENGTH])
    db.add(OrderProgress(order_id=order.id, booster_id=user.id, message=message, progress_percent=progress_percent))
    await db.commit()
    await announce_progress(db, order, message, progress_percent, background_tasks)
    await announce_screenshots(db, order, background_tasks, tell_discord="screenshot-uploaded")
    return {"success": True, "message": "Progress update created"}


@router.get("/screenshots")
async def list_screenshots_for_discord(db: AsyncSession = Depends(get_db), _: bool = Depends(verify_bot_key)):
    """What the bot has to show, and which of its messages it has to delete."""
    return await waiting_for_discord(db)


class ScreenshotMessage(BaseModel):
    model_config = ConfigDict(strict=True)

    channel_id: str | None = Field(None, max_length=50)
    message_id: str | None = Field(None, max_length=50)


async def _lock_screenshot(db: AsyncSession, screenshot_id: UUID) -> OrderScreenshot | None:
    return await db.scalar(select(OrderScreenshot).where(OrderScreenshot.id == screenshot_id).with_for_update())


@router.post("/screenshots/{screenshot_id}/message")
async def save_screenshot_message(
    screenshot_id: UUID, data: ScreenshotMessage, db: AsyncSession = Depends(get_db), _: bool = Depends(verify_bot_key),
):
    """Where the bot showed a screenshot. Without a message, there was nobody to show it to.

    404: somebody deleted it meanwhile, and the bot deletes the message that it has just sent.
    """
    screenshot = await _lock_screenshot(db, screenshot_id)
    if not screenshot or screenshot.deleted_at:
        raise HTTPException(status_code=404, detail="Screenshot not found")
    screenshot.discord_due = False
    screenshot.discord_channel_id, screenshot.discord_message_id = data.channel_id, data.message_id
    await db.commit()
    return {"success": True}


@router.delete("/screenshots/{screenshot_id}/message")
async def forget_screenshot_message(
    screenshot_id: UUID, db: AsyncSession = Depends(get_db), _: bool = Depends(verify_bot_key),
):
    """The bot deleted the message of a screenshot that was deleted on the web: nothing of it is left."""
    screenshot = await _lock_screenshot(db, screenshot_id)
    if screenshot and screenshot.deleted_at:
        await db.delete(screenshot)
        await db.commit()
    return {"success": True}


@router.get("/orders/{order_number}/progress")
async def get_order_progress_updates(
    order_number: str,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """Get progress updates for an order."""
    # Get order
    result = await db.execute(
        select(Order).where(Order.order_number == order_number.upper())
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    # Get progress updates
    progress_result = await db.execute(
        select(OrderProgress)
        .where(OrderProgress.order_id == order.id)
        .order_by(OrderProgress.created_at.asc())
    )
    updates = progress_result.scalars().all()

    response = []
    for update in updates:
        booster_result = await db.execute(select(User).where(User.id == update.booster_id))
        booster = booster_result.scalar_one()
        response.append({
            "id": str(update.id),
            "message": update.message,
            "progress_percent": update.progress_percent,
            "booster_name": booster.discord_username,
            "created_at": update.created_at.isoformat()
        })

    return {"updates": response}


@router.get("/users/{discord_id}/profile")
async def get_bot_profile(
    discord_id: str,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
):
    """What /profile shows: the tier and the figures of the page of the customer. Nobody needs an account to read it."""
    user = await db.scalar(select(User).where(User.discord_id == discord_id))
    tier = await tier_progress(db, user)
    await db.commit()
    return {
        **{name: tier[name] for name in ("total_orders", "completed_orders", "orders_that_count", "total_gold_spent", "orders_left")},
        "tier": tier["current_tier_display"], "color": tier["current_color"], "discount": tier["current_discount"],
        "next_tier": tier["next_tier_display"], "progress": tier["orders_progress_pct"], "what_counts": WHAT_COUNTS,
    }


class BotPerson(BaseModel):
    """Who uses a command, for the account that is made if they have none."""
    model_config = ConfigDict(strict=True)

    discord_username: str = Field(..., max_length=100)
    discord_avatar: str | None = Field(None, max_length=255)


class BotFriendCode(BotPerson):
    code: str = Field(..., max_length=20)


async def customer_account(db: AsyncSession, discord_id: str, who: BotPerson) -> User:
    """Their account, or a new one, as their first order makes it."""
    user = await db.scalar(select(User).where(User.discord_id == discord_id))
    if not user:
        user = User(
            discord_id=discord_id, discord_username=who.discord_username, discord_avatar=who.discord_avatar,
            role=UserRole.CUSTOMER, roles=["customer"],
        )
        db.add(user)
        await db.flush()
    return user


@router.post("/users/{discord_id}/referral")
async def get_bot_referral(
    discord_id: DiscordId,
    data: BotPerson,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """What /referral shows. A post, because whoever only uses Discord gets their account, and their code, here."""
    info = await referral_info(db, await customer_account(db, discord_id, data))
    await db.commit()
    return info


@router.post("/users/{discord_id}/referral/apply")
async def bot_apply_referral_code(
    discord_id: DiscordId,
    data: BotFriendCode,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
):
    """Use the code of a friend, with the rules of the web. A code that is refused makes no account."""
    referral = await use_friend_code(db, await customer_account(db, discord_id, data), data.code)
    await db.commit()
    return {"success": True, "reward": promise_text(referral, YOURS), "how_it_works": HOW_IT_WORKS}


class BotTransactionCreate(CameWith, GivenBy):
    model_config = ConfigDict(strict=True)

    order_number: str = Field(..., max_length=20)
    gold_amount: int = Field(..., gt=0, le=999_999_999)
    type: str = Field("payment", max_length=20)
    paid_by_discord_id: str | None = Field(None, max_length=50)
    paid_by_character: str | None = Field(None, max_length=50)
    paid_by_realm: str | None = Field(None, max_length=100)
    character_received: str = Field(..., max_length=50)
    realm_received: str = Field(..., max_length=100)
    payment_method: str = Field("trade", max_length=20)
    confirmed_by_discord_id: str = Field(..., max_length=50)
    notes: str | None = Field(None, max_length=2000)
    screenshot_url: str | None = Field(None, max_length=500)
    total_gold: int | None = Field(None, gt=0, le=999_999_999)
    booster_discord_id: str | None = Field(None, max_length=50)  # as in TransactionCreate


@router.post("/transactions")
async def create_bot_transaction(
    data: BotTransactionCreate,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """Record a transaction from the Discord bot (payment, payout, or refund), by the admin who confirms it."""
    admin = await discord_admin(db, data.confirmed_by_discord_id, MANAGE_PAYMENTS)

    # Get order
    result = await db.execute(
        select(Order).where(Order.order_number == data.order_number.upper()).with_for_update()
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    # Validate payment method and transaction type -- reject invalid values
    # instead of silently defaulting to TRADE/PAYMENT.
    payment_method = validate_enum(data.payment_method.lower(), PaymentMethod, "payment_method")
    transaction_type = validate_enum(data.type.lower(), TransactionType, "type")
    if transaction_type == TransactionType.PAYOUT and order.required_boosters > 1:
        raise HTTPException(409, "Use Booster Payouts to pay each team member individually")
    asked = TransactionCreate(**{
        **data.model_dump(exclude={"confirmed_by_discord_id"}), "payment_method": payment_method, "type": transaction_type,
    })
    written = await write_down(db, order, asked, admin, "discord")
    await db.commit()
    await db.refresh(written.transaction)
    await announce_written(db, order, written, background_tasks)

    return {
        "success": True,
        "transaction_id": str(written.transaction.id),
        "transaction_type": transaction_type.value,
        "order_number": order.order_number,
        "order_status": order.status.value,
        "gold_paid": order.gold_paid,
        "total_gold": order.total_gold,
        "fully_paid": order.status != OrderStatus.CANCELLED and order.gold_paid >= order.total_gold,
        # Only then does the admin trade it back: until its advertiser hands over the rest, nobody has all of it
        "refund_open": bool(order.refund) and order.refund["status"] == "pending",
        "with_advertiser": who.has if (who := (await collected_by(db, [order])).get(order.id)) else 0,
    }


@router.get("/transactions/{order_number}", dependencies=[Depends(verify_bot_key)])
async def get_bot_order_transactions(
    order_number: str,
    db: AsyncSession = Depends(get_db),
    admin: User = discord_permission(MANAGE_PAYMENTS),
):
    """Get all transactions for an order."""
    # Get order
    result = await db.execute(
        select(Order).where(Order.order_number == order_number.upper())
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    # Get transactions
    trans_result = await db.execute(
        select(Transaction).options(selectinload(Transaction.booster))
        .where(Transaction.order_id == order.id)
        .order_by(Transaction.created_at.desc())
    )
    transactions = trans_result.scalars().all()

    return {
        "order_number": order.order_number,
        "total_gold": order.total_gold,
        "gold_paid": order.gold_paid,
        "boosters_earn": most_by_hand(order),
        "transactions": [
            {
                "id": str(t.id),
                "type": t.type.value,
                "gold_amount": t.gold_amount,
                "paid_by_discord_id": t.paid_by_discord_id,
                "paid_by_character": t.paid_by_character,
                "character_received": t.character_received,
                "realm_received": t.realm_received,
                "payment_method": t.payment_method.value if t.payment_method else None,
                "booster_discord_username": t.booster and t.booster.discord_username,
                "confirmed_by_discord_id": t.confirmed_by_discord_id,
                "confirmed_at": t.confirmed_at.isoformat() if t.confirmed_at else None,
                "notes": t.notes,
                "created_at": t.created_at.isoformat()
            }
            for t in transactions
        ]
    }


class BotTrackingUpdate(BaseModel):
    model_config = ConfigDict(strict=True)

    step: str
    discord_id: str = Field(..., max_length=50)  # who moves it


@router.patch("/orders/{order_number}/tracking")
async def update_bot_order_tracking(
    order_number: str,
    data: BotTrackingUpdate,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """Update tracking step for an order from Discord bot."""
    # Validate step
    valid_steps = ["waiting", "preparing", "in_progress", "final_stage", "wrapping_up", "waiting_completion", "completed"]
    if data.step not in valid_steps:
        raise HTTPException(status_code=400, detail=f"Invalid step. Must be one of: {', '.join(valid_steps)}")

    # Get order. Locked: it may be changing hands, and the new booster starts from the first step
    result = await db.execute(
        select(Order).where(Order.order_number == order_number.upper()).with_for_update()
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    user = await discord_account(db, data.discord_id)
    await refuse_unless_doing(db, order, user)

    if order.status != OrderStatus.IN_PROGRESS:
        raise HTTPException(status_code=400, detail="Order is not in progress")

    # Safety net: auto-initialize step to WAITING if missing
    if order.current_step is None:
        await execute_step_transition(
            db=db,
            order=order,
            new_step=BoostStep.WAITING,
            actor_type=ActorType.SYSTEM,
            actor_id=None,
        )

    # Update step via state machine (validates + records history + timestamps)
    await execute_step_transition(
        db=db,
        order=order,
        new_step=BoostStep(data.step),
        actor_type=ActorType.ADMIN if has_permission(user, MANAGE_ORDERS) else ActorType.BOOSTER,
        actor_id=user.id,
    )

    # Save IDs before commit to avoid MissingGreenlet on lazy-load
    ws_customer_id = str(order.customer_id)
    ws_booster_id = str(order.booster_id) if order.booster_id else None
    ws_order_id = str(order.id)
    ws_order_number = order.order_number

    await db.commit()

    # Fire-and-forget WebSocket step notification
    try:
        await manager.notify_step_update(
            {
                "order_id": ws_order_id,
                "order_number": ws_order_number,
                "step": data.step,
                "step_name": STEP_INFO.get(data.step, {}).get("name", data.step),
            },
            ws_customer_id,
            ws_booster_id,
        )
    except Exception:
        logger.warning("WebSocket step notification failed for order %s", ws_order_id, exc_info=True)

    await announce_stage(db, order, user, background_tasks)

    if data.step == "waiting_completion":
        await announce_ready(db, order, background_tasks)

    return {"success": True, "current_step": data.step}


@router.post("/orders/{order_number}/complete")
async def complete_bot_order(
    order_number: str,
    data: AssignmentBotRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
):
    """A booster completes their order at its last stage, by the rules of the web. /admin complete is of the admins."""
    user = await discord_account(db, data.discord_id)
    refuse_unless_booster(user)
    order = await db.scalar(select(Order).where(Order.order_number == order_number.upper()).with_for_update())
    if order and order.booster_id != user.id and has_role(user, "admin"):
        raise HTTPException(403, "This order is not yours. With Manage Orders, complete it with /admin complete")
    order = await complete(db, order, user, background_tasks)
    return {"success": True, "order_number": order.order_number, "status": order.status.value}


@router.post("/orders/{order_number}/submit-payment", dependencies=[Depends(verify_bot_key)])
async def submit_bot_payment(
    order_number: str, data: PaidFromDiscord, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db),
):
    """The button of the payment ticket: its customer says that they sent the gold, by the rules of the web. In an order that its
    advertiser collects they say it too."""
    person = await discord_account(db, data.discord_id)
    refuse_suspended(person)
    order = await mark_payment_sent(
        db, Order.order_number == order_number.upper(), person, background_tasks, paid_advertiser=data.paid_advertiser,
    )
    answer = {"success": True, "order_number": order.order_number}
    if order.advertiser_collects:  # each one reads what is theirs: where the gold is, or what to hand over
        answer["status"] = order.status.value  # of one that is cancelled, that gold goes back
        who = await hand_over_of(db, order) if order.advertiser_id == person.id else (await collected_by(db, [order]))[order.id]
        answer["hand_over" if order.advertiser_id == person.id else "collected_by"] = who
    return answer


@router.post("/boosters/{discord_id}/toggle-availability")
async def toggle_booster_availability(
    discord_id: str,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """Toggle booster availability status."""
    result = await db.execute(
        select(User).where(User.discord_id == discord_id)
    )
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=404, detail=YOU_HAVE_NO_PROFILE)

    if not (has_role(user, "booster") or has_role(user, "admin")):
        raise HTTPException(status_code=403, detail=YOU_ARE_NO_BOOSTER)

    # Toggle availability
    user.is_available = not user.is_available
    await db.commit()

    return {
        "success": True,
        "discord_id": discord_id,
        "is_available": user.is_available,
        "message": f"You are now {'available' if user.is_available else 'unavailable'} for orders"
    }


@router.put("/boosters/{discord_id}/availability")
async def set_booster_availability(
    discord_id: str,
    available: bool = Query(...),
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """Set booster availability to a specific value (for auto-presence sync)."""
    result = await db.execute(
        select(User).where(User.discord_id == discord_id)
    )
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=404, detail=YOU_HAVE_NO_PROFILE)

    if not (has_role(user, "booster") or has_role(user, "admin")):
        raise HTTPException(status_code=403, detail=YOU_ARE_NO_BOOSTER)

    if user.is_available == available:
        return {"success": True, "discord_id": discord_id, "is_available": available, "changed": False}

    user.is_available = available
    await db.commit()

    return {"success": True, "discord_id": discord_id, "is_available": available, "changed": True}


@router.get("/boosters/{discord_id}")
async def get_booster_info(
    discord_id: str,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """Get booster information including availability and stats."""
    result = await db.execute(
        select(User).where(User.discord_id == discord_id)
    )
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=404, detail=YOU_HAVE_NO_PROFILE)

    if not (has_role(user, "booster") or has_role(user, "admin")):
        raise HTTPException(status_code=403, detail=YOU_ARE_NO_BOOSTER)

    # Count orders
    in_progress_count = await current_orders_of(db, user.id)

    completed_count = await db.scalar(completed_jobs(user.id))

    earnings = await booster_earnings(db, user.id)
    return {
        **earnings.model_dump(),
        "recent_entries": (await completed_list(db, user.id, page=1, page_size=5)).jobs,
        "discord_id": discord_id,
        "discord_username": user.discord_username,
        "is_available": user.is_available,
        "role": user.role.value,
        "in_progress_orders": in_progress_count,
        "completed_orders": completed_count,
        "average_rating": user.average_rating,
        "total_completed": user.total_completed
    }


@router.get("/boosters/{discord_id}/orders")
async def get_booster_orders(
    discord_id: str,
    status: str | None = None,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """Get orders assigned to a booster."""
    user_result = await db.execute(
        select(User).where(User.discord_id == discord_id)
    )
    user = user_result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=404, detail=YOU_HAVE_NO_PROFILE)

    if not (has_role(user, "booster") or has_role(user, "admin")):
        raise HTTPException(status_code=403, detail=YOU_ARE_NO_BOOSTER)

    query = select(Order).options(selectinload(Order.order_boosters)).where(booster_order_filter(user.id))

    if status:
        status_enum = validate_enum(status.lower(), OrderStatus, "status")
        query = query.where(Order.status == status_enum)

    query = query.order_by(Order.created_at.desc()).limit(20)
    result = await db.execute(query)
    orders = result.scalars().all()

    response = []
    for order in orders:
        # Get service name
        service = await db.get(Service, order.service_id) if order.service_id else None
        service_name = order.sold_as(service)

        # Get customer info
        customer_result = await db.execute(select(User).where(User.id == order.customer_id))
        customer = customer_result.scalar_one_or_none()

        payout = booster_share(
            order, next((ob.payout_amount for ob in order.order_boosters if ob.booster_id == user.id), None)
        )
        response.append({
            "order_number": order.order_number,
            "status": order.status.value,
            "pending_acceptance": any(ob.booster_id == user.id and ob.status == OrderBoosterStatus.INVITED for ob in order.order_boosters),
            "service_name": service_name,
            "character_name": order.character_name,
            "character_realm": order.character_realm,
            "region": order.region.value,
            "total_gold": order.total_gold,
            "booster_earnings": payout,
            "required_boosters": order.required_boosters,
            "assembly_status": order.assembly_status.value if order.assembly_status else None,
            "customer_discord_id": customer.discord_id if customer else None,
            "customer_name": customer.discord_username if customer else "Unknown",
            "created_at": order.created_at.isoformat()
        })

    return {"orders": response}


# ==================== ROLL SYSTEM BOT ENDPOINTS ====================

class StartRollBotRequest(BaseModel):
    model_config = ConfigDict(strict=True)

    roll_duration_minutes: int = Field(ROLL_MINUTES, ge=1, le=1440)


class RollBotRequest(BaseModel):
    model_config = ConfigDict(strict=True)

    discord_id: str
    role: GameRole


@router.post("/orders/{order_number}/start-roll")
async def bot_start_roll(
    order_number: str,
    data: StartRollBotRequest,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """Start roll period for an order (bot endpoint)."""
    result = await db.execute(
        select(Order).where(Order.order_number == order_number.upper()).with_for_update()
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.status != OrderStatus.CONFIRMED:
        raise HTTPException(status_code=400, detail="Order must be confirmed to start roll")

    if order.booster_id or order.roll_winner_id:
        raise HTTPException(409, "A leader was already selected")

    # Get service name
    service = await db.get(Service, order.service_id) if order.service_id else None
    service_name = order.sold_as(service)

    await reset_round(db, order)

    # Set roll end time and change status
    await execute_status_transition(db, order, OrderStatus.ROLLING, actor_type=ActorType.SYSTEM, actor_id=None)
    order.roll_ends_at = _utc_now_naive() + timedelta(minutes=data.roll_duration_minutes)
    people = await everybody_in(db, order.id)

    await db.commit()
    await manager.broadcast({"type": "rolling_update", "data": {"order_id": str(order.id), "lists": [QUEUE, ROLLS]}})
    await db.refresh(order)

    # Broadcast rolling status to web clients (manager auto-resolves UUID → discord_id)
    try:
        await manager.notify_order_update(
            {"id": str(order.id), "order_number": order.order_number, "status": "rolling"},
            str(order.customer_id) if order.customer_id else None, None, lists=[QUEUE, ROLLS], people=people,
        )
    except Exception:
        pass

    return {
        "order_number": order.order_number,
        "status": "rolling",
        "roll_ends_at": order.roll_ends_at.isoformat(),
        "service_name": service_name,
        "total_gold": order.total_gold,
        "booster_earnings": booster_share(order),
        "required_boosters": order.required_boosters,  # an admin can change it until this moment
        "role_template_override": order.role_template_override,
    }


@router.post("/orders/{order_number}/roll")
async def bot_roll_on_order(
    order_number: str,
    data: RollBotRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """Booster rolls on an order via Discord bot."""
    # Get user by discord_id
    user_result = await db.execute(
        select(User).where(User.discord_id == data.discord_id)
    )
    user = user_result.scalar_one_or_none()

    # Their role in the Discord server gets here when they sign in. Before that they have no account,
    # or the one of a customer that the bot opened for an order.
    there = f"with Discord at {get_settings().frontend_url.rstrip('/')}, then click your role again."
    if not user:
        raise HTTPException(status_code=404, detail=f"Sign in once {there}")

    if not (has_role(user, "booster") or has_role(user, "admin")):
        raise HTTPException(
            status_code=403, detail=f"Only boosters can roll on orders. If you are one, sign in {there}",
        )

    # Get order
    result = await db.execute(
        select(Order).where(Order.order_number == order_number.upper()).with_for_update()
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    new_roll = await add_roll(db, order, user, data.role)
    rolls = await load_rolls(db, order.id)

    # Read everything before commit to avoid MissingGreenlet on expired attributes
    response = {
        "order_number": order.order_number,
        "your_roll": new_roll.roll_value,
        "all_rolls": [
            {
                "discord_id": r.booster.discord_id if r.booster else None,
                "username": r.booster.discord_username if r.booster else "Unknown",
                "role": r.role,
                "roll_value": r.roll_value,
                "rolled_at": r.rolled_at.isoformat()
            }
            for r in rolls
        ],
        "roll_ends_at": order.roll_ends_at.isoformat() if order.roll_ends_at else None
    }
    state = await roll_state(db, order)

    await db.commit()
    await announce_roll(state)
    # A roll made in Discord too: the message of the round is painted from this and nothing else.
    background_tasks.add_task(notify_bot_roll_state, state)

    return response


@router.get("/orders/{order_number}/rolls")
async def bot_get_rolls(
    order_number: str,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """Get the whole round of an order. The bot reads it when a round opens or closes, or if it missed a notice."""
    result = await db.execute(
        select(Order).where(Order.order_number == order_number.upper())
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    state = await roll_state(db, order)
    rolls = await load_rolls(db, order.id)
    return {
        **state,
        "rolls": [
            {
                "discord_id": r.booster.discord_id if r.booster else None,
                "username": r.booster.discord_username if r.booster else "Unknown",
                "role": r.role,
                "roll_value": r.roll_value,
                "rolled_at": r.rolled_at.isoformat()
            }
            for r in rolls
        ],
        "roll_count": len(rolls)
    }


@router.post("/orders/{order_number}/end-roll")
async def bot_end_roll(
    order_number: str,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """End roll period and determine winner. The same rule as the web: close_roll."""
    result = await db.execute(
        select(Order).where(Order.order_number == order_number.upper()).with_for_update()
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    await close_roll(db, order, ActorType.SYSTEM, None)

    # Read everything before commit to avoid MissingGreenlet on expired attributes
    state = await roll_state(db, order)
    assembly_status = order.assembly_status.value if order.assembly_status else None

    await db.commit()

    await announce_roll_closed_by_request(db, state, background_tasks)

    if not state["winner"]:
        return {
            "order_number": state["order_number"],
            "winner": None,
            "message": "No boosters rolled. Order returned to confirmed status.",
            "all_rolls": [],
            "status": state["status"],
            "pending_acceptance": False,
            "invitation_expires_at": None,
        }

    return {
        "order_number": state["order_number"],
        "winner": state["winner"],
        "all_rolls": state["rolls"],
        "status": state["status"],
        "required_boosters": state["required_boosters"],
        "assembly_status": assembly_status,
        "pending_acceptance": state["pending_acceptance"],
        "invitation_expires_at": state["invitation_expires_at"],
    }


async def _answer_from_discord(
    db: AsyncSession, order_number: str, discord_id: str, answer: str, background_tasks: BackgroundTasks,
) -> dict:
    """The roll winner answers from their DM. First the checks that a web session goes through."""
    user = await db.scalar(select(User).where(User.discord_id == discord_id))
    if not user:
        raise HTTPException(status_code=404, detail=YOU_HAVE_NO_PROFILE)
    refuse_unless_booster(user)

    order = await db.scalar(select(Order).where(Order.order_number == order_number.upper()).with_for_update())
    order = await answer_assignment(db, order, user, answer, background_tasks)
    return {"success": True, "order_number": order.order_number, "status": order.status.value}


@router.post("/orders/{order_number}/assignment/accept")
async def bot_accept_assignment(
    order_number: str,
    data: AssignmentBotRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """The roll winner accepts the order from Discord."""
    return await _answer_from_discord(db, order_number, data.discord_id, "accepted", background_tasks)


@router.post("/orders/{order_number}/assignment/decline")
async def bot_decline_assignment(
    order_number: str,
    data: AssignmentBotRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """The roll winner declines the order from Discord. It goes back to the queue."""
    return await _answer_from_discord(db, order_number, data.discord_id, "declined", background_tasks)


@router.post("/orders/{order_id}/mark-cancellation-dm-sent")
async def bot_mark_cancellation_dm_sent(
    order_id: str,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """Mark that cancellation DM has been sent for this order (called by bot)."""
    from uuid import UUID
    try:
        order_uuid = UUID(order_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid order ID format")

    result = await db.execute(select(Order).where(Order.id == order_uuid))
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    order.cancellation_dm_sent = True
    await db.commit()

    return {"success": True, "order_id": order_id}


# ==================== ADVERTISER BOT ENDPOINTS ====================

@router.get("/advertiser/orders/{discord_id}")
async def bot_get_advertiser_orders(
    discord_id: str,
    to_do: bool = Query(False),
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """Get orders created by an advertiser (for Discord bot). `to_do`: only the ones whose gold they have or have to collect."""
    # Get advertiser user
    result = await db.execute(
        select(User).where(User.discord_id == discord_id)
    )
    user = result.scalar_one_or_none()

    if not user:
        return {"orders": []}

    # Get orders where this user is the advertiser
    which = [or_(Order.gold_with_advertiser, and_(
        Order.advertiser_collects, Order.status == OrderStatus.PENDING, Order.handed_over_at.is_(None),
    ))] if to_do else []
    orders_result = await db.execute(
        select(Order)
        .where(Order.advertiser_id == user.id, *which)
        .order_by(Order.gold_with_advertiser.desc(), Order.created_at.desc())  # first the ones whose gold they have
        .limit(100 if to_do else 20)
    )
    orders = orders_result.scalars().all()
    hand_overs = await summaries(db, orders)
    current_rate_bp, earns = await tier_rate(db, user.advertiser_tier), await commissions(db, user)

    response = []
    for order in orders:
        # Get service name
        service = await db.get(Service, order.service_id) if order.service_id else None
        service_name = order.sold_as(service)

        response.append({
            "advertiser_cut": earns[order.id].gold,
            "commission_state": earns[order.id].state,
            "commission_paid": earns[order.id].paid,
            "commission_rate_display": format_rate_display(order_rate_bp(order, current_rate_bp)),
            "order_number": order.order_number,
            "status": order.status.value,
            "service_name": service_name,
            "total_gold": order.total_gold,
            "needs_price": order.needs_price,
            "paid_with_balance": order.paid_with_balance,
            "gold_paid": order.gold_paid,
            "hand_over": hand_overs.get(order.id),
            "created_at": order.created_at.isoformat()
        })

    return {"orders": response}


@router.get("/advertiser/earnings/{discord_id}")
async def bot_get_advertiser_earnings(
    discord_id: str,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """Get earnings summary for an advertiser (for Discord bot)."""
    # Get advertiser user
    result = await db.execute(
        select(User).where(User.discord_id == discord_id)
    )
    user = result.scalar_one_or_none()

    if not user:
        return None

    configs = await get_active_configs(db)
    tier = await get_tier_config(db, user.advertiser_tier)
    above = next_by_orders(configs, tier)
    totals = await advertiser_totals(db, user)
    return {
        **totals,
        "pay_back_to": await pay_back_to(db, user.id) if totals["owes"] else None,
        "to_hand_over": await to_hand_over(db, user.id),
        "current_tier": tier.display_name,
        "current_rate_display": tier.commission_rate_display,
        "next_tier": {
            "name": above.display_name, "rate_display": above.commission_rate_display, "how_to_reach": how_to_reach(above),
            "what_counts": WHAT_COUNTS,
        } if above else None,
    }


# ==================== MULTI-BOOSTER RECRUITMENT ENDPOINTS ====================


NO_PROFILE = (
    "Profile not found on the website. It is created a few minutes after they get the Booster role, "
    "or when they sign in there once"
)


class InviteBoostersBody(BaseModel):
    model_config = ConfigDict()

    booster_discord_ids: list[str] = Field(max_length=MAX_BOOSTERS)
    roles: dict[str, str] | None = None
    invited_by_discord_id: str


class RemoveBoosterBody(BaseModel):
    booster_discord_id: str
    removed_by_discord_id: str


class NewLeaderBody(BaseModel):
    booster_discord_id: str
    role: GameRole | None = None  # as on the web
    changed_by_discord_id: str


class DeliveryBody(BaseModel):
    result: Delivery


class StartOrderBody(BaseModel):
    model_config = ConfigDict(strict=True)

    lead_discord_id: str


OPEN = (OrderStatus.CONFIRMED, OrderStatus.IN_PROGRESS)


async def _team_for(
    db: AsyncSession, order_number: str, discord_id: str, refuse_unless, statuses=(OrderStatus.CONFIRMED,),
) -> tuple[Order, User]:
    """The team, locked, and the account of whoever changes it in Discord: the same people as on the web."""
    order = await db.scalar(
        select(Order).where(Order.order_number == order_number.upper()).options(*TEAM).with_for_update()
    )
    # The booster of a solo order is changed in another way: what they were paid counts there.
    if not order or order.required_boosters < 2:
        raise HTTPException(status_code=404, detail="Team order not found")
    user = await discord_account(db, discord_id)
    refuse_unless(order, user)
    if order.status not in statuses:
        raise HTTPException(409, "This team is closed")
    return order, user


@router.post("/orders/{order_number}/invite")
async def bot_invite_boosters(
    order_number: str,
    data: InviteBoostersBody,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
):
    """Invite one or more boosters to a multi-booster order by Discord ID.

    Creates OrderBooster records with INVITED status for each valid booster.
    Returns per-booster results. The bot reads what their messages say from the
    group, as for an invitation of the web.
    """
    # Lock the order row to prevent concurrent invite races
    order, sender = await _team_for(db, order_number, data.invited_by_discord_id, refuse_unless_builder)

    if order.assembly_status is not AssemblyStatus.ASSEMBLING:
        raise HTTPException(status_code=400, detail="This team is not accepting invitations")

    # Validate explicit role assignments if provided
    valid_invite_roles = {r for r in BoosterRole if r is not BoosterRole.LEAD}
    if data.roles is not None:
        for did, role_str in data.roles.items():
            try:
                role_enum = BoosterRole(role_str.lower())
            except ValueError:
                raise HTTPException(
                    status_code=422,
                    detail=f"Invalid role '{role_str}' for booster {did}. "
                           f"Valid roles: {[r.value for r in valid_invite_roles]}",
                )
            if role_enum is BoosterRole.LEAD:
                raise HTTPException(status_code=422, detail="An invited booster cannot be the leader")

    # Without a time of its own, the service leaves the default one
    timeout_minutes = order.service.invitation_timeout_minutes if order.service else None

    # Calculate payout estimate
    payout_per_booster = booster_share(order)

    invited: list[dict] = []
    errors: list[dict] = []
    guests: list[tuple[OrderBooster, User]] = []

    accounts = {one.discord_id: one for one in await db.scalars(select(User).where(User.discord_id.in_(data.booster_discord_ids)))}
    for discord_id in data.booster_discord_ids:
        booster_user = accounts.get(discord_id)
        if not booster_user:
            errors.append({"discord_id": discord_id, "error": NO_PROFILE})
            continue

        if not has_role(booster_user, "booster"):
            errors.append({"discord_id": discord_id, "error": NOT_A_BOOSTER})
            continue

        role = (data.roles or {}).get(discord_id)
        try:
            ob = await assembly_service.invite_booster(
                db, order, booster_user, role=BoosterRole(role.lower()) if role else None,
                timeout_minutes=timeout_minutes, invited_by=sender,
            )
            await db.flush()  # Populate defaults (id, invited_at)
        except ValueError as exc:
            logger.warning("Invite booster %s failed: %s", booster_user.id, exc)
            errors.append({"discord_id": discord_id, "error": str(exc) if isinstance(exc, AssemblyRuleError) else "Invitation failed"})
            continue
        guests.append((ob, booster_user))
        invited.append({
            "order_booster_id": str(ob.id),
            "booster_id": str(ob.booster_id),
            "discord_id": discord_id,
            "status": ob.status.value,
            "role": ob.role.value,
            "payout_per_booster": payout_per_booster,
            "invitation_expires_at": ob.invitation_expires_at.isoformat() if ob.invitation_expires_at else None,
        })

    busy = await open_orders(db, [ob.booster_id for ob, _ in guests])
    for item, (ob, _) in zip(invited, guests):
        item["open_orders"] = busy[ob.booster_id]

    await db.commit()
    await refresh_team(db, order, invitation_only=True)
    for ob, guest in guests:
        await tell_invited(db, order, ob, guest, sender)

    return {"invited": invited, "errors": errors}


@router.post("/orders/{order_number}/remove")
async def bot_remove_booster(
    order_number: str,
    data: RemoveBoosterBody,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
):
    """Take somebody out of a team, or take their invitation back. Once the order has started, only an admin does it."""
    order, remover = await _team_for(db, order_number, data.removed_by_discord_id, refuse_unless_replacer, OPEN)
    place = next((
        ob for ob in order.order_boosters
        if ob.booster.discord_id == data.booster_discord_id and ob.status not in FORMER_BOOSTER_STATUSES
    ), None)
    if not place:
        raise HTTPException(404, "They are not in this team")
    was_member = place.status != OrderBoosterStatus.INVITED
    try:
        if order.status == OrderStatus.IN_PROGRESS:
            await assembly_service.replace_member(db, order, place.booster, remover)
        else:
            await assembly_service.remove_booster(db, order, place.booster_id)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    await db.commit()
    await announce_team(db, order, "remove", place, by=remover)
    return {"order_booster_id": str(place.id), "was_member": was_member}


@router.post("/orders/{order_number}/leader")
async def bot_change_leader(
    order_number: str,
    data: NewLeaderBody,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
):
    """An admin gives the team to somebody else, as on the web."""
    admin = await discord_admin(db, data.changed_by_discord_id, MANAGE_ORDERS)
    order, _admin = await _team_for(db, order_number, admin.discord_id, lambda order, user: None, OPEN)
    leader = await db.scalar(select(User).where(User.discord_id == data.booster_discord_id))
    if not leader:
        raise HTTPException(404, NO_PROFILE)
    try:
        place, old = await change_leader(db, order, leader, data.role, admin)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    await db.commit()
    await announce_team(db, order, "lead", place, by=admin, old=old, tasks=background_tasks)
    return {"order_booster_id": str(place.id)}


async def _compute_available_slots(
    db: AsyncSession, order: Order
) -> list[dict]:
    """Compute which role slots still have capacity for an order.

    Returns a list of dicts with role, required, and filled counts for
    roles that are not yet fully occupied.
    """
    if not order.role_template_override:
        return []

    in_team = (await db.scalars(select(OrderBooster).where(
        OrderBooster.order_id == order.id,
        OrderBooster.status.in_([OrderBoosterStatus.ACCEPTED, OrderBoosterStatus.ACTIVE]),
    ))).all()
    available: list[dict] = []
    for role_name, required_count in order.role_template_override.items():
        filled_count = sum(ob.plays == role_name for ob in in_team)
        if filled_count < required_count:
            available.append({
                "role": role_name,
                "required": required_count,
                "filled": filled_count,
            })
    return available


async def _lock_invitation(db: AsyncSession, member_id: UUID):
    # All membership changes lock the parent first, including the web endpoints.
    parent = select(OrderBooster.order_id).where(OrderBooster.id == member_id).scalar_subquery()
    order = await db.scalar(select(Order).where(Order.id == parent)
                            .options(selectinload(Order.service)).with_for_update())
    ob = await db.scalar(select(OrderBooster).where(OrderBooster.id == member_id).with_for_update()) if order else None
    if not ob:
        raise HTTPException(404, "This invitation no longer exists. If there is a newer one, use that")
    return order, ob


@router.post("/assembly/accept/{order_booster_id}")
async def bot_accept_invitation(
    order_booster_id: UUID,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
):
    """Accept a booster invitation. Triggers auto-ready check on the order."""
    order, ob = await _lock_invitation(db, order_booster_id)

    # Capture service name before refresh() invalidates the eagerly-loaded relationship
    service_name = order.sold_as(order.service)

    try:
        await assembly_service.accept_invitation(db, ob, order=order)
    except RoleCapacityError as exc:
        error_msg = str(exc)
        logger.warning("Accept invitation %s failed: %s", order_booster_id, error_msg)
        raise HTTPException(
            status_code=409,
            detail={
                "message": error_msg,
                "order_number": order.order_number,
                "available_slots": await _compute_available_slots(db, order),
            },
        )
    except NotEligibleError as exc:
        raise HTTPException(
            status_code=403,
            detail={"message": str(exc), "order_number": order.order_number},
        )
    except InvalidStateError as exc:
        error_msg = str(exc)
        logger.warning("Accept invitation %s failed: %s", order_booster_id, error_msg)
        raise HTTPException(
            status_code=409,
            detail={"message": error_msg, "order_number": order.order_number},
        )
    except ValueError as exc:
        error_msg = str(exc)
        logger.warning("Accept invitation %s failed: %s", order_booster_id, error_msg)
        raise HTTPException(
            status_code=400,
            detail={"message": error_msg, "order_number": order.order_number},
        )

    # Flush so the in-memory assembly_status change is persisted before refresh
    await db.flush()
    await db.refresh(order)
    ready = order.assembly_status is AssemblyStatus.READY

    # Count filled slots (ACCEPTED + ACTIVE)
    filled_slots = await assembly_service.get_filled_slots(db, order)

    # Collect team member discord_ids when group is complete
    team_members: list[str] = []
    if ready:
        members_result = await db.execute(
            select(OrderBooster)
            .options(selectinload(OrderBooster.booster))
            .where(
                OrderBooster.order_id == order.id,
                OrderBooster.status.in_([
                    OrderBoosterStatus.ACCEPTED,
                    OrderBoosterStatus.ACTIVE,
                ]),
            )
        )
        for member in members_result.scalars().all():
            if member.booster and member.booster.discord_id:
                team_members.append(member.booster.discord_id)

    # Save IDs before commit to avoid MissingGreenlet on lazy-load
    ws_order_id = str(order.id)
    ws_order_number = order.order_number
    ws_customer_id = str(order.customer_id)
    ws_booster_id = str(ob.booster_id)

    await db.commit()
    await announce_team(db, order, "accept", ob)

    # Fire-and-forget WebSocket notification
    try:
        await manager.notify_order_update(
            {"order_id": ws_order_id, "order_number": ws_order_number},
            ws_customer_id,
            ws_booster_id,
        )
    except Exception:
        logger.warning("WebSocket notification failed for order %s", ws_order_id, exc_info=True)

    # Post-commit: load order_boosters with booster relationship for role_breakdown
    # (separate query avoids FOR UPDATE + joinedload conflict)
    ob_result_rb = await db.execute(
        select(OrderBooster)
        .options(selectinload(OrderBooster.booster))
        .where(OrderBooster.order_id == order.id)
    )
    order_boosters_all = list(ob_result_rb.scalars().all())
    role_breakdown = await assembly_service.get_role_breakdown(order, order_boosters_all)

    return {
        "order_booster_id": str(ob.id),
        "status": ob.status.value,
        "group_ready": ready,
        "assembly_status": order.assembly_status.value if order.assembly_status else None,
        "order_number": order.order_number,
        "team_members": team_members,
        "role": ob.role.value,
        "filled_slots": filled_slots,
        "required_boosters": order.required_boosters,
        "payout_per_booster": booster_share(order),
        "service_name": service_name,
        "role_breakdown": role_breakdown,
    }


@router.post("/assembly/decline/{order_booster_id}")
async def bot_decline_invitation(
    order_booster_id: UUID,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
):
    """Decline a booster invitation."""
    order, ob = await _lock_invitation(db, order_booster_id)

    try:
        await assembly_service.decline_invitation(db, ob)
    except InvalidStateError as exc:
        error_msg = str(exc)
        logger.warning("Decline invitation %s failed: %s", order_booster_id, error_msg)
        raise HTTPException(
            status_code=400,
            detail={"message": error_msg, "order_number": order.order_number},
        )

    # Save IDs before commit to avoid MissingGreenlet on lazy-load
    ws_order_id = str(order.id)
    ws_order_number = order.order_number
    ws_customer_id = str(order.customer_id)
    ws_booster_id = str(ob.booster_id)

    await db.commit()
    await announce_team(db, order, "decline", ob)

    # Fire-and-forget WebSocket notification
    try:
        await manager.notify_order_update(
            {"order_id": ws_order_id, "order_number": ws_order_number},
            ws_customer_id,
            ws_booster_id,
        )
    except Exception:
        logger.warning("WebSocket notification failed for order %s", ws_order_id, exc_info=True)

    return {
        "order_booster_id": str(ob.id),
        "status": "declined",
        "order_number": order.order_number,
    }


@router.post("/assembly/leave/{order_booster_id}")
async def bot_leave_group(
    order_booster_id: UUID,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
):
    """Allow a booster to leave a group before the order starts."""
    order, ob = await _lock_invitation(db, order_booster_id)
    refuse_unless_booster(await db.get(User, ob.booster_id))  # each one leaves from their own account

    try:
        await assembly_service.leave_group(db, order, ob.booster_id)
    except ValueError as exc:
        logger.warning("Leave group for booster %s failed: %s", ob.booster_id, exc)
        raise HTTPException(status_code=400, detail=str(exc) if isinstance(exc, AssemblyRuleError) else "Cannot leave the team")

    # Save IDs before commit to avoid MissingGreenlet on lazy-load
    ws_order_id = str(order.id)
    ws_order_number = order.order_number
    ws_customer_id = str(order.customer_id)
    ws_booster_id = str(ob.booster_id)

    await db.commit()
    await announce_team(db, order, "leave", ob)

    # Fire-and-forget WebSocket notification
    try:
        await manager.notify_order_update(
            {"order_id": ws_order_id, "order_number": ws_order_number},
            ws_customer_id,
            ws_booster_id,
        )
    except Exception:
        logger.warning("WebSocket notification failed for order %s", ws_order_id, exc_info=True)

    return {
        "order_number": order.order_number,
        "booster_id": str(ob.booster_id),
        "assembly_status": order.assembly_status.value if order.assembly_status else None,
    }


@router.post("/orders/{order_number}/start")
async def bot_start_order(
    order_number: str,
    data: StartOrderBody,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
):
    """Start a multi-booster order. Only the lead booster may trigger this."""
    # Lock order row
    order_result = await db.execute(
        select(Order)
        .where(Order.order_number == order_number.upper())
        .options(*TEAM)
        .with_for_update()
    )
    order = order_result.scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    lead_user = await discord_account(db, data.lead_discord_id)
    refuse_unless_leader(order, lead_user)

    try:
        await assembly_service.start_order(db, order, lead_user.id)
    except ValueError as exc:
        logger.warning("Start order %s failed: %s", order_number, type(exc).__name__)  # not why: it can name somebody of the team
        raise HTTPException(status_code=400, detail=str(exc) if isinstance(exc, AssemblyRuleError) else "Cannot start order")

    # Save IDs before commit to avoid MissingGreenlet on lazy-load
    ws_order_id = str(order.id)
    ws_order_number = order.order_number
    ws_customer_id = str(order.customer_id)
    ws_booster_id = str(order.booster_id) if order.booster_id else None

    await db.commit()
    await announce_team(db, order, "start", tasks=background_tasks)

    # Fire-and-forget WebSocket notification
    try:
        await manager.notify_order_update(
            {"order_id": ws_order_id, "order_number": ws_order_number},
            ws_customer_id,
            ws_booster_id,
        )
    except Exception:
        logger.warning("WebSocket notification failed for order %s", ws_order_id, exc_info=True)

    return {
        "order_number": order.order_number,
        "status": order.status.value,
        "assembly_status": order.assembly_status.value if order.assembly_status else None,
    }


@router.get("/orders/{order_number}/group")
async def bot_get_group_status(
    order_number: str,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
):
    """Get full group composition for a multi-booster order including Discord info."""
    order = await db.scalar(select(Order).where(Order.order_number == order_number.upper()).options(*TEAM))
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return team_state(order)


@router.get("/assembly/teams")
async def bot_get_teams(
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
):
    """Every team that is being built or playing: Discord repairs with it what a lost notice left behind."""
    orders = await db.scalars(
        select(Order)
        .where(
            Order.required_boosters > 1,
            Order.status.in_([OrderStatus.CONFIRMED, OrderStatus.IN_PROGRESS]),
            Order.assembly_status.isnot(None),
        )
        .options(*TEAM)
        .order_by(Order.created_at)
    )
    return {"teams": [team_state(order) for order in orders]}


@router.post("/assembly/delivery/{order_booster_id}")
async def bot_report_delivery(
    order_booster_id: UUID,
    data: DeliveryBody,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
):
    """Save how the private message of an invitation ended, for whoever invited."""
    order, ob = await _lock_invitation(db, order_booster_id)
    # Whoever answered meanwhile got it.
    if ob.status == OrderBoosterStatus.INVITED:
        ob.delivery = data.result
        await db.commit()
        await refresh_team(db, order, invitation_only=True)
    return {"delivery": ob.delivery}


@router.post("/assembly/expiry-told/{order_booster_id}")
async def bot_mark_expiry_told(
    order_booster_id: UUID,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
):
    """The leader knows that the time of an invitation ran out. Until then every read of the team asks for it."""
    _order, ob = await _lock_invitation(db, order_booster_id)
    ob.expiry_untold = False
    await db.commit()
    return {"success": True}


@router.get("/assembly/timed-out")
async def bot_get_timed_out_assemblies(
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
):
    """Return orders with expired assembly timeouts that haven't been notified."""
    now = _utc_now_naive()
    result = await db.execute(
        select(Order)
        .options(
            selectinload(Order.order_boosters),
            selectinload(Order.service),
            selectinload(Order.customer),
            selectinload(Order.booster),
        )
        .where(
            Order.status == OrderStatus.CONFIRMED,
            Order.assembly_status == AssemblyStatus.ASSEMBLING,
            Order.assembly_timeout_at < now,
            Order.timeout_notified_at.is_(None),
        )
    )
    orders = result.scalars().all()

    timed_out = []
    for order in orders:
        filled = sum(
            1 for ob in order.order_boosters
            if ob.status in (OrderBoosterStatus.ACCEPTED, OrderBoosterStatus.ACTIVE)
        )
        role_breakdown = {}
        if order.role_template_override:
            for role_name, required_count in order.role_template_override.items():
                role_filled = sum(
                    1 for ob in order.order_boosters
                    if ob.plays == role_name
                    and ob.status in (OrderBoosterStatus.ACCEPTED, OrderBoosterStatus.ACTIVE)
                )
                role_breakdown[role_name] = {"required": required_count, "filled": role_filled}

        timed_out.append({
            "order_id": str(order.id),
            "order_number": order.order_number,
            "created_at": order.created_at.isoformat(),
            "service_name": order.sold_as(order.service),
            "required_boosters": order.required_boosters,
            "filled_slots": filled,
            "role_breakdown": role_breakdown,
            "assembly_timeout_at": order.assembly_timeout_at.isoformat() if order.assembly_timeout_at else None,
            "customer_discord_id": order.customer.discord_id if order.customer else None,
            "leader_discord_id": order.booster.discord_id if order.booster else None,
        })

    return {"timed_out": timed_out}


@router.post("/assembly/timeout-notify/{order_id}")
async def bot_mark_timeout_notified(
    order_id: UUID,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
):
    """Discord told that the time of a team ran out, and does not tell it again.

    If it has more time since, what was told is not about it: when it runs out, Discord is asked again.
    """
    result = await db.execute(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.assembly_status != AssemblyStatus.ASSEMBLING:
        raise HTTPException(status_code=400, detail="This team is not being built now")

    if order.assembly_timeout_at and order.assembly_timeout_at < _utc_now_naive():
        order.timeout_notified_at = _utc_now_naive()

    ws_order_number = order.order_number
    await db.commit()

    return {"success": True, "order_number": ws_order_number}
