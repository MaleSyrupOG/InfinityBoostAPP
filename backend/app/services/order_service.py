import logging
import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import String, case, cast, select, func, text
from uuid import UUID
from datetime import datetime, timedelta, timezone

from app.config import get_settings
from app.models.customer import Referral
from app.models.marketing import (
    Affiliate, AffiliateEarning, Bundle, CustomerLoyaltyTierConfig, CustomerMilestoneAchievement, FlashSale,
    normalize_customer_tier,
)
from app.models.operations import Dispute
from app.models.order import (
    CUSTOM_ORDER, CUSTOM_REQUEST, Order, OrderBooster, OrderBoosterStatus, OrderStatus, OrderTransitionHistory, loyalty_discount_name,
)
from app.models.raid import RaidRun
from app.models.service import MAX_QUANTITY, OptionType, Service, ServiceOption
from app.models.user import User, UserRole
from app.permissions import MANAGE_ORDERS, refuse_unless_can
from app.services.assembly_service import estimated_share
from app.services.auth import has_role
from app.services.commission_service import order_rate_column
from app.services.marketing_service import marketing_service
from app.utils.code_generation import generate_payment_code
from app.wording import counted

_logger = logging.getLogger(__name__)

_MAX_ORDER_NUMBER_RETRIES = 5


async def generate_order_number(db: AsyncSession) -> str:
    """Generate a unique order number like WOW-0001.

    Uses a PostgreSQL sequence (order_number_seq) for atomic, collision-free
    number generation.  Two concurrent transactions will always receive
    different numbers without requiring retries.
    """
    result = await db.execute(text("SELECT nextval('order_number_seq')"))
    next_num = result.scalar()
    return f"WOW-{next_num:04d}"


async def made_before(db: AsyncSession, order_id: UUID, discord_id: str) -> Order | None:
    """The order of this id, if this customer asked for it before and did not get the answer.

    Whoever asks at the same time waits here for the first one to end: later they would find the balance spent, and
    the customer would read that an order that exists was refused.
    """
    await db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(str(order_id), 0))))
    order = await db.get(Order, order_id)
    if order and not await db.scalar(
        select(User.id).where(User.id == order.customer_id, User.discord_id == discord_id)
    ):
        raise HTTPException(409, "This order was made for somebody else")
    return order


async def given_before(
    db: AsyncSession, order_id: UUID, discord_id: str, is_this: Callable[[Order], bool], *, booked: bool = False,
    starts_paid: bool = False,
) -> Order | None:
    """The order that a page of the web asks for again with the same name, because its answer was lost.

    Refused with its number if it is not the one that is asked for now (`is_this`), or if it has gone on: the page would show
    it as new, and ask for its gold. `booked`: somebody makes it for the customer. `starts_paid`: an admin has the gold.
    """
    order = await made_before(db, order_id, discord_id)
    if not order:
        return None
    whose, where = ("The", "among the orders") if booked else ("Your", "in My Orders")
    waits = order.status in (OrderStatus.CONFIRMED, OrderStatus.ROLLING) and (starts_paid or not order.gold_paid)
    if order.status != OrderStatus.PENDING and not waits:
        raise HTTPException(
            409, f"{whose} order {order.order_number} was created, and it is {order.status.value.replace('_', ' ')} now. "
                 "To order again, load the page again",
        )
    if not is_this(order):
        raise HTTPException(
            409, f"{whose} order {order.order_number} was already created with what you sent before. You have it {where}. "
                 "To order something else, load the page again",
        )
    return order


def refuse_booking_for_oneself(booker_discord_id: str, customer_discord_id: str) -> None:
    """Who books an order for somebody is not its customer, on the web, in Discord and in a file: they would be paid for
    bringing themselves."""
    if booker_discord_id == customer_discord_id:
        raise HTTPException(400, "You cannot book an order for yourself: order it as a customer")


def who_earns(booker: User) -> User | None:
    """The advertiser of an order that this account books. None: an admin, who does it for the platform and earns nothing.

    An admin books with the permission of the orders, as in the panel. Who is an advertiser too books as one.
    """
    if has_role(booker, "advertiser") or not has_role(booker, "admin"):
        return booker
    refuse_unless_can(booker, MANAGE_ORDERS)
    return None


def _listed(numbers: Sequence[str]) -> str:
    return " and ".join(part for part in (", ".join(numbers[:-1]), numbers[-1]) if part)


# How many custom orders of a customer can wait for a price at once.
MAX_WITHOUT_PRICE = 3


async def refuse_more_requests(db: AsyncSession, customer: User, *, booked: bool = False) -> None:
    """A customer has MAX_WITHOUT_PRICE custom orders without a price at most, asked for by them or by anybody, anywhere.

    Call it before creating one. The customer is locked until the commit: of two requests at once, the second counts the first.
    """
    # key_share: see settle_cancellation.
    await db.scalar(select(User.id).where(User.id == customer.id).with_for_update(key_share=True))
    waiting = (await db.scalars(
        select(Order).where(Order.customer_id == customer.id, Order.status == OrderStatus.PENDING, Order.service_id.is_(None))
        .order_by(Order.created_at, Order.order_number)
    )).all()
    numbers = [order.order_number for order in waiting if order.needs_price]
    if len(numbers) < MAX_WITHOUT_PRICE:
        return
    listed = _listed(numbers)
    if booked:
        raise HTTPException(
            409, f"This customer already has {len(numbers)} custom orders that wait for a price: {listed}. They can have another "
                 "one when one of them gets its price or is cancelled",
        )
    raise HTTPException(
        409, f"You already have {len(numbers)} custom orders that wait for a price: {listed}. You can ask for another one when "
             "one of them gets its price, or if you cancel it",
    )


async def refuse_more_unpaid(db: AsyncSession, customer: User) -> None:
    """A customer has a few orders that wait for their first payment, of any kind and from anywhere: each one has a ticket in Discord, and the
    category takes 50 for everybody. Only what they ordered themselves counts, so nobody who books for them stops them.

    Call it before creating one of theirs, after its sale and its balance: the customer is locked until the commit, and whoever cancels an
    order takes them in that order (settle_cancellation). Of two orders at once, the second counts the first.
    """
    await db.scalar(select(User.id).where(User.id == customer.id).with_for_update(key_share=True))
    made_by_them = select(OrderTransitionHistory.order_id).where(
        OrderTransitionHistory.from_value.is_(None), OrderTransitionHistory.actor_id == customer.id,
    )
    numbers = (await db.scalars(
        select(Order.order_number).where(
            Order.customer_id == customer.id, Order.status == OrderStatus.PENDING, Order.gold_paid == 0, Order.id.in_(made_by_them),
        ).order_by(Order.created_at, Order.order_number)
    )).all()
    if len(numbers) >= get_settings().unpaid_orders_per_customer:
        waits = counted(len(numbers), "order that waits for its", "orders that wait for their")
        raise HTTPException(
            409, f"You already have {waits} payment: {_listed(numbers)}. You can order again when one of them is paid, or if you cancel one",
        )


async def unique_verification_code(db: AsyncSession) -> str:
    """A payment code that no order has."""
    for _attempt in range(100):
        code = generate_payment_code()
        if not await db.scalar(select(Order.id).where(Order.verification_code == code)):
            return code
    raise HTTPException(status_code=500, detail="Failed to generate unique verification code")


def refuse_suspended(customer: User | None, *, booked: bool = False) -> None:
    """No order is made for a suspended account. On the web its session is refused before.

    This is for who orders in Discord and, with `booked`, for the customer of an order that somebody else makes.
    """
    if customer and customer.is_banned:
        if booked:
            raise HTTPException(400, "The account of this customer is suspended")
        raise HTTPException(403, "Your account has been suspended")


async def find_or_create_customer(db: AsyncSession, discord_id: str, username: str | None = None) -> User:
    """Whoever has this Discord ID, to book an order for them. The name is only for an account that is created now."""
    customer = await db.scalar(select(User).where(User.discord_id == discord_id))
    refuse_suspended(customer, booked=True)
    if not customer:
        customer = User(
            discord_id=discord_id,
            discord_username=username or f"Customer_{discord_id[-4:]}",
            role=UserRole.CUSTOMER,
            is_guild_member=False,
        )
        db.add(customer)
        await db.flush()
    return customer


@dataclass(frozen=True)
class Team:
    """Who an order needs: how many boosters, the leader included, and which roles. None: any combination."""
    boosters: int
    roles: dict[str, int] | None


def team_for(*services: Service | None) -> Team:
    """The team of a new order: the one of its service, or the largest among the services of a bundle.

    Give the services of a bundle in its order: the first of the largest says the roles. One booster without
    a service of the catalogue: an administrator corrects it in the order. Once created, only the order says it.
    """
    largest = max(filter(None, services), key=lambda service: service.default_boosters_required, default=None)
    if largest is None or largest.default_boosters_required == 1:
        return Team(1, None)
    return Team(largest.default_boosters_required, largest.role_template)


@dataclass(frozen=True)
class OrderPrice:
    """What a service costs before the loyalty discount and the balances, in this order."""
    total: int
    full: int  # the same choice without the sale
    sale: FlashSale | None


def sale_price(price: int, sale: FlashSale) -> int:
    """What is left of a price with a sale."""
    if sale.discount_type == "percentage":
        return price * (100 - sale.discount_value) // 100
    return max(0, price - sale.discount_value)


def service_price(service: Service, region: str, sale: FlashSale | None) -> int:
    """The service without options, at the price of its sale: what a catalogue shows."""
    price = service.get_price(region)
    return sale_price(price, sale) if sale else price


async def calculate_order_total(
    db: AsyncSession, service: Service, region: str, selected_options: dict | None
) -> OrderPrice:
    """The one price of a service: shown before buying and charged in the order.

    The sale is on the service itself, as its page shows it. The options cost what they say: a choice
    multiplies the reduced price, and runs or extras add their own.
    """
    sale = await marketing_service.get_flash_sale_for_service(db, service.id, service.category.value)
    full = _add_options(service.get_price(region), service, selected_options)
    total = _add_options(service_price(service, region, sale), service, selected_options) if sale else full
    return OrderPrice(total=total, full=full, sale=sale)


async def _unpaid_order(db: AsyncSession, customer_id: UUID | None, bought) -> str | None:
    """The number of the order without a confirmed payment that this customer has of something with a limit.

    A customer holds one of them, or a few orders nobody pays would empty it for everybody. Call it after
    counting, which locks the sale or the bundle: of two orders at once, the second sees the first.
    """
    return await db.scalar(
        select(Order.order_number).where(
            Order.customer_id == customer_id, bought, Order.status == OrderStatus.PENDING,
        ).limit(1)
    )


async def charge_order_total(
    db: AsyncSession, service: Service, region: str, selected_options: dict | None, *, customer_id: UUID | None,
    by_import: bool = False,
) -> OrderPrice:
    """The price of an order that is being created. Counts the use of the sale in its transaction.

    customer_id is None for somebody who has no account yet.

    The second unpaid order of a limited sale is refused, not charged at the normal price: the window shows
    the price of the sale to all, so the customer would be asked for more than they saw without knowing why.
    """
    if service.get_price(region) <= 0:  # not a free order: a sale is the only thing that can leave it at 0
        raise ValueError(f"This service is not available in {region.upper()}")
    check_options(service, selected_options)
    return await take_the_sale(
        db, lambda: calculate_order_total(db, service, region, selected_options), customer_id=customer_id, by_import=by_import,
    )


async def take_the_sale(
    db: AsyncSession, work_out: Callable[[], Awaitable[OrderPrice]], *, customer_id: UUID | None, by_import: bool = False,
    by_advertiser: bool = False,
) -> OrderPrice:
    """The price that `work_out` gives, with the use of its sale counted. As charge_order_total, whatever is sold: a seat of a run too."""
    while True:
        price = await work_out()
        if price.sale is None:
            return price
        if not await marketing_service.use_flash_sale(db, price.sale.id):
            continue  # somebody took the last use just now, so the sale no longer applies
        if price.sale.max_uses is not None:
            unpaid = await _unpaid_order(db, customer_id, Order.flash_sale_id == price.sale.id)
            if unpaid and by_import:
                raise ValueError(
                    f"The order {unpaid} of this customer already has the price of this sale and its payment is not "
                    "confirmed yet. Write a price in total_gold, or import this row when it is"
                )
            if unpaid and by_advertiser:
                raise ValueError(
                    f"The order {unpaid} of this customer already has the price of this sale and its payment is not confirmed yet. They can order "
                    "again when it is, or if that order is cancelled."
                )
            if unpaid:
                raise ValueError(
                    f"Your order {unpaid} already has the price of this sale and its payment is not confirmed yet. "
                    "You can order again when it is, or if you cancel that order."
                )
        return price


async def take_the_sale_booked(
    db: AsyncSession, service: Service, region: str, agreed: int, *, customer_id: UUID | None, listed: int | None = None,
) -> FlashSale | None:
    """An advertiser agrees on the price with their customer, and one below the whole price of a service on sale uses that sale, as if the
    customer bought it. Returns it, for Order.flash_sale_id.

    `listed` is the price that the page wrote by itself, if they did not write another one: the sale can end while they fill in the form.
    Raises ValueError as take_the_sale.
    """
    async def work_out() -> OrderPrice:
        full = service.get_price(region)
        sale = await marketing_service.get_flash_sale_for_service(db, service.id, service.category.value)
        total = service_price(service, region, sale)
        if listed is not None and listed != total:
            ended = "The sale of this service has ended. " if not sale and listed < full else ""
            raise HTTPException(409, f"{ended}The price is now {total:,}g. Please check it and order again.")
        return OrderPrice(total=total, full=full, sale=sale if agreed < full else None)

    return (await take_the_sale(db, work_out, customer_id=customer_id, by_advertiser=True)).sale


async def sell_bundle(
    db: AsyncSession, bundle: Bundle, region: str, *, customer_id: UUID, by_advertiser: bool = False
) -> None:
    """Count the purchase of an order of this bundle, in its transaction. Whoever calls it saves Order.bundle_id.

    Raises ValueError with the reason if it is not for sale there, or if the customer cannot have another one.
    """
    if bundle.get_price(region) <= 0:
        raise ValueError(f"This bundle is not available in {region.upper()}")
    await marketing_service.purchase_bundle(db, bundle.id)
    if bundle.max_purchases is None:
        return
    unpaid = await _unpaid_order(db, customer_id, Order.bundle_id == bundle.id)
    if unpaid and by_advertiser:
        raise ValueError(
            f"The order {unpaid} of this customer already has this bundle and its payment is not confirmed yet. "
            "They can order again when it is, or if that order is cancelled."
        )
    if unpaid:
        raise ValueError(
            f"Your order {unpaid} already has this bundle and its payment is not confirmed yet. "
            "You can order again when it is, or if you cancel that order."
        )


def bundle_contents(bundle: Bundle) -> str:
    """For the notes of its order: the bundle can change later, or be deleted. It comes with its items and services."""
    return "Included services:\n" + "\n".join(
        f"- {item.quantity}x {item.service.name if item.service else 'Service'}" for item in bundle.sorted_items
    )


def refuse_another_price(expected: int, total: int) -> None:
    """A sale can end, or a price change, while the customer has the order window or the menu of Discord open."""
    if expected != total:
        raise HTTPException(409, f"The price is now {total:,}g. Please check it and order again.")


@dataclass(frozen=True)
class TierDiscount:
    percentage: int
    tier: str  # its key, which is what the order keeps
    called: str
    gold: int

    @property
    def name(self) -> str:
        return loyalty_discount_name(self.percentage, self.called)


@dataclass(frozen=True)
class LoyaltyTier:
    """The tier of a customer that takes something off their orders."""
    percentage: int
    tier: str
    called: str  # what people read

    def discount(self, total_gold: int) -> int:
        return min(total_gold * self.percentage // 100, total_gold)


async def loyalty_tier_of(db: AsyncSession, customer: User) -> LoyaltyTier | None:
    if not customer.customer_loyalty_tier:
        return None
    tier = normalize_customer_tier(customer.customer_loyalty_tier)
    config = (await db.execute(
        select(CustomerLoyaltyTierConfig.discount_percentage, CustomerLoyaltyTierConfig.display_name).where(
            CustomerLoyaltyTierConfig.tier_level == tier,
            CustomerLoyaltyTierConfig.is_active == True,  # noqa: E712
        )
    )).one_or_none()
    return LoyaltyTier(config.discount_percentage, tier.value, config.display_name) if config and config.discount_percentage else None


async def loyalty_tier_discount(db: AsyncSession, customer: User, total_gold: int) -> TierDiscount | None:
    """What the loyalty tier takes off an order: off its whole price, after the sale and the options.

    Take it off before the balances. They only pay what is left, so using them changes neither the discount
    nor the price that the boosters are paid on.
    """
    tier = await loyalty_tier_of(db, customer)
    gold = tier.discount(total_gold) if tier else 0
    return TierDiscount(tier.percentage, tier.tier, tier.called, gold) if gold > 0 else None


@dataclass(frozen=True)
class OrderPayment:
    """How the price of an order is paid: what comes off it, in this order, and what is left for the customer to send."""
    price: int  # with the sale and the options
    loyalty: TierDiscount | None
    affiliate: int  # gold of each balance
    milestones: int

    @property
    def to_pay(self) -> int:
        return self.price - (self.loyalty.gold if self.loyalty else 0) - self.affiliate - self.milestones

    @property
    def steps(self) -> str:
        parts = [f"{self.price:,}g"]
        if self.loyalty:
            parts.append(f"{self.loyalty.gold:,}g loyalty discount")
        if self.affiliate:
            parts.append(f"{self.affiliate:,}g affiliate balance")
        if self.milestones:
            parts.append(f"{self.milestones:,}g milestone balance")
        return " - ".join(parts) + (f" = {self.to_pay:,}g" if len(parts) > 1 else "")


async def balances_of(db: AsyncSession, customer: User) -> tuple[int, int]:
    """What the customer can use now: the affiliate balance and the milestone one. For showing it: it is not locked."""
    affiliate = await db.scalar(select(Affiliate.available_balance).where(Affiliate.user_id == customer.id))
    milestones = await db.scalar(select(User.loyalty_balance).where(User.id == customer.id))
    return max(0, affiliate or 0), max(0, milestones or 0)


async def pay_with_balance(
    db: AsyncSession, customer: User, price: int, *, affiliate: int = 0, milestones: int = 0,
    expected_to_pay: int | None = None, spend: bool = True,
) -> OrderPayment:
    """What is left to pay of a price, for the web and for Discord: less the loyalty discount, then the affiliate
    balance and then the milestone one. Each balance is the most to use of it: no more than there is, nor than is left.

    It takes the gold in the transaction of the order. `spend=False` only works it out, for who has not confirmed yet.
    expected_to_pay is what the customer read: the balance can be spent on the other side while they decide, and an
    order that would ask them for more is refused before anything is taken.
    """
    loyalty = await loyalty_tier_discount(db, customer, price)
    left = price - (loyalty.gold if loyalty else 0)
    used = []
    for most, model, owner, balance in (
        (affiliate, Affiliate, Affiliate.user_id, "available_balance"),
        (milestones, User, User.id, "loyalty_balance"),
    ):
        account, gold = None, 0
        if min(most, left) > 0:
            # The session can hold this account from before the wait: without populate_existing it keeps that balance.
            query = select(model).where(owner == customer.id).execution_options(populate_existing=True)
            if spend:
                # key_share: see settle_cancellation, which can be waiting for the sale or the bundle of this order.
                query = query.with_for_update(key_share=True)
            account = await db.scalar(query)
            gold = max(0, min(most, left, getattr(account, balance) or 0)) if account else 0
        left -= gold
        used.append((account, balance, gold))

    payment = OrderPayment(price, loyalty, *(gold for _, _, gold in used))
    if expected_to_pay is not None and payment.to_pay > expected_to_pay:
        raise HTTPException(409, (
            f"What is left to pay has changed: {payment.steps}. Nothing was ordered. Please check it and order again."
        ))
    if spend:
        for account, balance, gold in used:
            if gold:
                setattr(account, balance, getattr(account, balance) - gold)
    return payment


def check_options(service: Service, selected_options: dict | None) -> None:
    """Raise ValueError if the service cannot be ordered with this choice."""
    check_choices(service, selected_options)
    for option in service.options:
        if option.is_required and not _is_answered(option, (selected_options or {}).get(option.name)):
            raise ValueError(f"Option '{option.name}' is required")


def required_options(service: Service) -> list[str]:
    return [option.name for option in service.options if option.is_required]


def refuse_options_to_choose(service: Service) -> None:
    """For who sells without asking for options, Discord and the partners: what they show is not the whole price."""
    required = required_options(service)
    if required:
        page = f"{get_settings().frontend_url.rstrip('/')}/service/{service.id}"
        raise HTTPException(
            400, f"{service.name} has options to choose ({', '.join(required)}). Please order it on its page: {page}"
        )


def check_choices(service: Service, selected_options: dict | None) -> None:
    """Raise ValueError if the service does not have what was chosen. What is required can be missing: the
    order window asks for the price before the customer has chosen, and an administrator sets their own."""
    _add_options(0, service, selected_options)


def _is_answered(option: ServiceOption, value: object) -> bool:
    """As the order window asks for it: a choice, at least one unit or a ticked box."""
    if option.option_type == OptionType.SELECT:
        return value not in (None, "")
    return bool(value.lstrip("0") if isinstance(value, str) else value)


def _quantity(option: ServiceOption, value: object) -> int:
    """How many units: a whole number that is never negative, whatever limits the service has."""
    limit = MAX_QUANTITY if option.max_value is None else option.max_value
    # int() would also take True, 2.9, " 5" and "1_0"
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,10}", value):
        value = int(value)
    if type(value) is not int or value < 0:
        raise ValueError(f"Value for option '{option.name}' must be a whole number from 0 to {limit:,}")
    if option.min_value is not None and value < option.min_value:
        raise ValueError(f"Value {value} for option '{option.name}' is below minimum {option.min_value}")
    if value > limit:
        raise ValueError(f"Value {value} for option '{option.name}' exceeds maximum {limit:,}")
    return value


def _add_options(total: int, service: Service, selected_options: dict | None) -> int:
    chosen = {name: value for name, value in (selected_options or {}).items() if value is not None}
    # The order keeps what the customer sent and the booster reads it, so nothing is ignored.
    unknown = next((name for name in chosen if name not in {option.name for option in service.options}), None)
    if unknown is not None:
        raise ValueError(f"This service has no option '{unknown}'")

    for option in service.options if chosen else ():
        if option.name not in chosen:
            continue
        value = chosen[option.name]

        if option.option_type == OptionType.SELECT:
            if value == "":  # the form sends it when the customer clears the choice
                continue
            # As text: the browser sends every choice so, and the service can have it as a number.
            chosen_text = str(value) if type(value) in (str, int, float) else None
            choice = next((c for c in option.choice_list if str(c.get("value")) == chosen_text), None)
            if choice is None:
                raise ValueError(f"The choice for option '{option.name}' is not available")
            modifier = choice.get("price_modifier", 1.0)
            if modifier <= 0:
                raise ValueError(f"Invalid price modifier {modifier} for option '{option.name}': must be positive")
            total = int(total * modifier)

        elif option.option_type == OptionType.NUMBER:
            quantity = _quantity(option, value)
            if option.price_per_unit:
                if option.price_per_unit < 0:
                    raise ValueError(f"Invalid price per unit for option '{option.name}': must be positive")
                total += quantity * option.price_per_unit

        elif option.option_type == OptionType.BOOLEAN:
            if not isinstance(value, bool):
                raise ValueError(f"Value for option '{option.name}' must be yes or no")
            if value and option.boolean_price:
                total += option.boolean_price

    # Ensure total never goes negative (e.g. from misconfigured modifiers)
    if total < 0:
        raise ValueError(f"Calculated order total is negative ({total}): check service pricing configuration")

    return total


def sold_as_column():
    """What Order.sold_as gives. Column for a query on Order that looks for it or puts it in order."""
    def one(what, *where):
        return select(what).where(*where).correlate(Order).scalar_subquery()

    run = one(" · RUN-" + cast(RaidRun.number, String), RaidRun.id == Order.raid_run_id)
    asked = func.split_part(func.substr(Order.notes, len(CUSTOM_REQUEST) + 1), "\n", 1)  # as Order.custom_name and without_marks
    asked = "[Custom] " + func.left(func.regexp_replace(asked, r"^(\[CUSTOM\] )?(\[ADVERTISER\] )?", ""), 50)
    return func.coalesce(
        one("[BUNDLE] " + Bundle.name, Bundle.id == Order.bundle_id),
        one(Service.name, Service.id == Order.service_id) + func.coalesce(run, ""),
        case((Order.notes.startswith(CUSTOM_REQUEST), asked)), CUSTOM_ORDER,
    )


async def platform_earnings(db: AsyncSession, since: datetime | None = None, until: datetime | None = None) -> int:
    """What the platform keeps of the completed orders: what they were paid with, less what their boosters and advertisers earn
    and what it gave for the customers, to the affiliates, to the friends and with the milestones.

    That gold goes to a balance, and it is taken off here when it is given. So the balance that pays an order counts as gold:
    otherwise it would be taken off twice. The panel and the commands of the admins show this one figure.

    `since` and `until`: only the orders that were completed then, and what was given then.
    """
    def then(moment) -> list:
        return [*([moment >= since] if since else []), *([moment < until] if until else [])]

    completed = func.coalesce(Order.completed_at, Order.created_at)
    share = estimated_share()  # of an order older than the shares that are saved
    places = (
        select(func.sum(func.coalesce(OrderBooster.payout_amount, share)))
        .where(OrderBooster.order_id == Order.id, OrderBooster.status == OrderBoosterStatus.COMPLETED)
        .correlate(Order).scalar_subquery()
    )
    boosters = func.coalesce(places, share * func.greatest(Order.required_boosters, 1))
    advertiser = func.coalesce(func.floor(Order.gold_paid * order_rate_column() / 10000), 0)  # none without one
    # What goes back of a seat is of its customer since it is closed, and not since they have it
    gold = case((Order.raid_run_id.is_not(None), func.least(Order.gold_paid, Order.total_gold)), else_=Order.gold_paid)
    # The balance that a dispute gave back paid nothing. A seat says it by itself
    back = func.coalesce(
        select(func.sum(Dispute.refund_balance)).where(Dispute.order_id == Order.id, Order.takes_a_booster).correlate(Order).scalar_subquery(), 0,
    )
    paid = gold + Order.affiliate_balance_used + Order.loyalty_balance_used - back
    kept = select(func.sum(paid - boosters - advertiser)).where(Order.status == OrderStatus.COMPLETED, *then(completed))
    affiliates = select(func.sum(AffiliateEarning.commission_gold)).where(AffiliateEarning.status != "cancelled", *then(AffiliateEarning.created_at))
    # Each of the two gets it, if they are still there, when the order that gives it is completed
    friends = select(func.sum(2 * Referral.reward_amount - Referral.reward_not_given))
    if since or until:
        friends = friends.join(Order, Order.id == Referral.reward_order_id).where(*then(completed))
    milestones = select(func.sum(CustomerMilestoneAchievement.reward_value)).where(
        CustomerMilestoneAchievement.reward_type == "bonus_gold", CustomerMilestoneAchievement.reward_applied,
        *then(CustomerMilestoneAchievement.achieved_at),
    )
    kept, *given = [int(await db.scalar(figure) or 0) for figure in (kept, affiliates, friends, milestones)]
    return kept - sum(given)


A_WEEK = timedelta(days=7)


async def get_order_stats(db: AsyncSession, today: datetime | None = None) -> dict:
    """Get order statistics for admin dashboard. `today`: when the day of whoever looks begins. Without it, the one of UTC."""
    from sqlalchemy import text

    # Total orders
    total_result = await db.execute(select(func.count()).select_from(Order))
    total_orders = total_result.scalar() or 0

    # Orders by status - use raw SQL to avoid enum mismatch issues
    status_counts = {}
    status_result = await db.execute(
        text("SELECT status::text, COUNT(*) FROM orders GROUP BY status")
    )
    for row in status_result:
        # Normalize to lowercase for consistency
        status_key = row[0].lower() if row[0] else 'unknown'
        status_counts[status_key] = row[1]

    # Ensure all expected statuses exist in the dict
    for status_name in ['pending', 'confirmed', 'rolling', 'in_progress', 'completed', 'cancelled']:
        if status_name not in status_counts:
            status_counts[status_name] = 0

    # Use naive UTC datetimes because created_at is TIMESTAMP WITHOUT TIME ZONE
    # and asyncpg rejects tz-aware values against naive columns.
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    async def made(since: datetime, until: datetime) -> int:
        return await db.scalar(select(func.count(Order.id)).where(Order.created_at >= since, Order.created_at < until))

    week, before = (now - A_WEEK, now), (now - 2 * A_WEEK, now - A_WEEK)
    return {
        "total_orders": total_orders,
        "orders_by_status": status_counts,
        "total_gold_earned": await platform_earnings(db),
        "orders_today": await made(today or now.replace(hour=0, minute=0, second=0, microsecond=0), now),
        # Each one with the same thing of the 7 days before
        "last_7_days": {
            "orders": {"now": await made(*week), "before": await made(*before)},
            "earnings": {"now": await platform_earnings(db, *week), "before": await platform_earnings(db, *before)},
        },
    }
