import uuid
import enum
from datetime import datetime, timezone
from typing import Literal
from sqlalchemy import (
    String, Text, Enum, DateTime, BigInteger, Integer, Float, ForeignKey, Boolean, CheckConstraint, Index, UniqueConstraint,
    and_, cast, false, select, text,
)
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, column_property, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID, JSONB
from app.database import Base
from app.models.marketing import CustomerLoyaltyTierConfig
from app.models.service import MAX_BOOSTERS
from app.models.written import WrittenText
from app.wording import percent


def _utc_now_naive() -> datetime:
    """Return current UTC time as a naive datetime.

    asyncpg 0.31+ rejects timezone-aware datetimes for TIMESTAMP WITHOUT
    TIME ZONE columns.  All model defaults must use naive UTC values.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)


class ActorType(str, enum.Enum):
    """Who performed a state transition."""
    CUSTOMER = "customer"
    BOOSTER = "booster"
    ADMIN = "admin"
    SYSTEM = "system"
    ADVERTISER = "advertiser"  # they booked it for their customer
    PARTNER = "partner"  # another community, with its key: it has no account


class TransitionType(str, enum.Enum):
    """What kind of state transition occurred."""
    STATUS = "status"   # OrderStatus change
    STEP = "step"       # BoostStep change


class OrderStatus(str, enum.Enum):
    PENDING = "pending"          # Waiting for payment
    CONFIRMED = "confirmed"      # Payment received, waiting for booster
    ROLLING = "rolling"          # Open for booster rolls
    IN_PROGRESS = "in_progress"  # Booster working on it
    COMPLETED = "completed"      # Service delivered
    CANCELLED = "cancelled"      # Order cancelled


class Faction(str, enum.Enum):
    ALLIANCE = "alliance"
    HORDE = "horde"


class Region(str, enum.Enum):
    EU = "eu"
    US = "us"
    KR = "kr"
    TW = "tw"


class BoostStep(str, enum.Enum):
    """Standard boost steps for live tracking."""
    WAITING = "waiting"
    PREPARING = "preparing"
    IN_PROGRESS = "in_progress"
    FINAL_STAGE = "final_stage"
    WRAPPING_UP = "wrapping_up"
    WAITING_COMPLETION = "waiting_completion"
    COMPLETED = "completed"


class BoosterRole(str, enum.Enum):
    """WoW-specific roles for group composition."""
    LEAD = "lead"
    TANK = "tank"
    HEALER = "healer"
    MDPS = "mdps"
    RDPS = "rdps"


class OrderBoosterStatus(str, enum.Enum):
    """Lifecycle of a booster's participation in an order."""
    INVITED = "invited"
    ACCEPTED = "accepted"
    ACTIVE = "active"
    COMPLETED = "completed"
    DECLINED = "declined"
    REASSIGNED = "reassigned"


FORMER_BOOSTER_STATUSES = (OrderBoosterStatus.DECLINED, OrderBoosterStatus.REASSIGNED)

# How the private message of an invitation ended in Discord (OrderBooster.delivery). What to do about each
# one is in TeamPanel.tsx. Whoever answers got it, wherever they saw it: that is SENT too. With their private
# messages closed they are mentioned in the orders channel (dm_closed), if that can be done (not_mentioned).
Delivery = Literal["sent", "dm_closed", "not_mentioned", "not_in_server", "failed"]
SENT: Delivery = "sent"
NOT_SENT: Delivery = "failed"


class PaymentStatus(str, enum.Enum):
    """Tracks whether a booster has been paid for their participation."""
    UNPAID = "unpaid"
    PAID = "paid"


class AssemblyStatus(str, enum.Enum):
    """Group assembly states for multi-booster orders."""
    ASSEMBLING = "assembling"
    READY = "ready"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"


class HandOverState(str, enum.Enum):
    """Where the gold of a collected order is (Order.hand_over_state)."""
    TO_COLLECT = "to_collect"  # nobody has paid it
    TO_HAND_OVER = "to_hand_over"  # its advertiser has the gold, or what is left of it
    HANDED_OVER = "handed_over"  # they say that they handed it over, and no admin has found it yet
    ARRIVED = "arrived"  # an admin has all of it, less what they kept
    CLOSED = "closed"  # it was cancelled, and its advertiser has no gold of it
    MOVED = "moved"  # an admin collects it now, and nobody has cancelled it


def _first_payment_deadline(context) -> datetime | None:
    """Whatever creates an order that has to be paid, it gets its deadline: no route has to remember it."""
    from app.services.payment_deadline import full_period  # it imports this module

    new = context.get_current_parameters()
    return full_period(
        new.get("status", OrderStatus.PENDING), new["total_gold"], new.get("gold_paid"), new.get("scheduled_for"),
    )


# How the notes of an order start when it has no service of the catalogue: what was asked for goes on that line.
CUSTOM_REQUEST = "Custom Request: "
# What an order made to measure is called when nobody wrote what it is. The web and the bot have it too (status.ts, looks.py)
CUSTOM_ORDER = "Custom Order"


def without_marks(name: str) -> str:
    """What was asked for, without how the bot says that it is not of the catalogue. That is not for the customer."""
    for mark in ("[CUSTOM] ", "[ADVERTISER] "):
        name = name.removeprefix(mark)
    return name


def _what_they_asked_for(notes: str | None) -> str | None:
    if not (notes or "").startswith(CUSTOM_REQUEST):
        return None
    asked = without_marks(notes.removeprefix(CUSTOM_REQUEST).split("\n")[0])
    return f"[Custom] {asked[:50]}"


def what_was_sold(bundle: str | None, service: str | None, run: int | None, notes: str | None) -> str:
    """Order.sold_as, for a list that reads columns and not orders: the name of its bundle, the one of its service and the number of its raid run.
    `notes`: only of an order without a service."""
    if bundle:
        return f"[BUNDLE] {bundle}"
    if run is not None and service:
        return f"{service} · RUN-{run}"
    return service or _what_they_asked_for(notes) or CUSTOM_ORDER


def loyalty_discount_name(percentage: int, tier: str) -> str:
    """What the line of the discount is called in the sum of an order, before and after they order, as in the window of the web (discountName of
    price.ts). `tier`: how it is called now."""
    return f"{tier} discount ({percent(percentage)})"


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint(f"required_boosters BETWEEN 1 AND {MAX_BOOSTERS}", name="ck_orders_boosters_range"),
        CheckConstraint(
            "NOT advertiser_collects OR (advertiser_id IS NOT NULL AND advertiser_commission_rate_bp IS NOT NULL)",
            name="ck_orders_advertiser_collects",
        ),
        # A customer has one seat in each run, also if they buy twice at once
        Index(
            "uq_orders_one_seat", "raid_run_id", "customer_id", unique=True,
            postgresql_where=text("raid_run_id IS NOT NULL AND status <> 'CANCELLED'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    order_number: Mapped[str] = mapped_column(
        String(20), unique=True, index=True
    )  # e.g., WOW-0001
    verification_code: Mapped[str] = mapped_column(
        String(20), unique=True, index=True
    )  # e.g., PAY-XXXXXX

    # Relations (with indexes for faster queries)
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), index=True
    )
    booster_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True
    )
    advertiser_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True
    )
    service_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("services.id", ondelete="SET NULL"), nullable=True, index=True
    )
    game_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("games.id", ondelete="SET NULL"), nullable=True, index=True
    )
    partner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("api_partners.id", ondelete="SET NULL"), nullable=True, index=True
    )

    # Order details (status indexed for filtering)
    status: Mapped[OrderStatus] = mapped_column(
        Enum(OrderStatus), default=OrderStatus.PENDING, index=True
    )
    total_gold: Mapped[int] = mapped_column(BigInteger)
    gold_paid: Mapped[int] = mapped_column(BigInteger, default=0)

    # Selected options stored as JSON
    # e.g., {"key_level": "15", "timed": true, "armor_stack": 2}
    selected_options: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    # Character info
    character_name: Mapped[str] = mapped_column(String(50))
    character_realm: Mapped[str] = mapped_column(String(100))
    character_class: Mapped[str | None] = mapped_column(String(50), nullable=True)
    faction: Mapped[Faction] = mapped_column(Enum(Faction))
    region: Mapped[Region] = mapped_column(Enum(Region))

    # Additional info
    notes: Mapped[str | None] = mapped_column(WrittenText, nullable=True)
    discord_channel_id: Mapped[str | None] = mapped_column(String(50), nullable=True)

    # Scheduled boost
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # The hour of those that the admins were told about, because it came and nobody received the gold of the order
    missed_hour_told: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Live tracking
    current_step: Mapped[BoostStep | None] = mapped_column(
        Enum(BoostStep), nullable=True, default=None
    )
    step_updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Roll system
    roll_ends_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    roll_winner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )

    # Timestamps (created_at indexed for sorting)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utc_now_naive, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utc_now_naive, onupdate=_utc_now_naive
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # When an unpaid order is cancelled. Null: no deadline. The rules are in services/payment_deadline.py. Whoever says it to
    # somebody reads pay_before.
    payment_due_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, default=_first_payment_deadline
    )

    @property
    def pay_before(self) -> datetime | None:
        from app.services.payment_deadline import shown_deadline  # it imports this module

        return shown_deadline(self)

    # Payment submission tracking
    payment_submitted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    payment_rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    # The character that receives its gold: the first one that its customer was shown (services/gold_receivers.py)
    pay_to_character: Mapped[str | None] = mapped_column(String(50), nullable=True)
    pay_to_realm: Mapped[str | None] = mapped_column(String(100), nullable=True)

    @property
    def pay_to(self) -> dict | None:
        """None: there was none for its region and faction, and an admin says it in the ticket."""
        return {
            "character": self.pay_to_character, "realm": self.pay_to_realm, "region": self.region.value,
            "faction": self.faction.value,
        } if self.pay_to_character else None

    # Its advertiser takes the gold of the customer, and hands it over less their commission (services/collected_orders.py)
    advertiser_collects: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # It was theirs to collect until then. If they collect it again, it stays
    stopped_collecting_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # When they said that they have the gold, or a part of it arrived. Null with the gold in their hands: only the customer says it
    collected_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # When they said that they handed it over, or when an admin wrote down the last part
    handed_over_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    @property
    def was_collected(self) -> bool:
        """Its advertiser collects it, or did until an admin took it."""
        return bool(self.advertiser_collects) or self.stopped_collecting_at is not None

    @hybrid_property
    def gold_with_advertiser(self) -> bool:
        """The gold of the customer, or a part of it, is with its advertiser. In a collected order that is what
        payment_submitted_at says, whoever said it."""
        return bool(self.advertiser_collects) and self.payment_submitted_at is not None and self.status in (
            OrderStatus.PENDING, OrderStatus.CANCELLED,
        )

    @gold_with_advertiser.inplace.expression
    @classmethod
    def _gold_with_advertiser(cls):
        return and_(
            cls.advertiser_collects, cls.payment_submitted_at.is_not(None), cls.status.in_([OrderStatus.PENDING, OrderStatus.CANCELLED]),
        )

    @property
    def hand_over_state(self) -> HandOverState | None:
        """None: an admin has collected it since it was made."""
        if not self.was_collected:
            return None
        if self.gold_with_advertiser:
            return HandOverState.HANDED_OVER if self.handed_over_at else HandOverState.TO_HAND_OVER
        if self.handed_over_at:
            return HandOverState.ARRIVED
        if self.status == OrderStatus.CANCELLED:
            return HandOverState.CLOSED
        return HandOverState.TO_COLLECT if self.advertiser_collects else HandOverState.MOVED

    # Cancellation tracking
    cancellation_dm_sent: Mapped[bool] = mapped_column(Boolean, default=False)

    # The return of gold that is open, or the last one: all that is left in a cancelled order, or a part of what a seat of a raid run
    # cost. One at a time: the next one begins when its customer has confirmed this one, and all of them are in the ledger.
    refund_amount: Mapped[int | None] = mapped_column(BigInteger)
    refund_sent_at: Mapped[datetime | None] = mapped_column(DateTime)
    refund_expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    refund_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime)
    refund_code_digest: Mapped[str | None] = mapped_column(String(64))

    @property
    def gold_to_give_back(self) -> int:
        """What is here and is of the customer. A seat that was closed costs less if a part of it goes back (raid_seats.give_back)."""
        if self.status == OrderStatus.CANCELLED:
            return self.gold_paid or 0
        if self.status == OrderStatus.COMPLETED and self.raid_run_id:
            return max(0, (self.gold_paid or 0) - self.total_gold)
        return 0

    @property
    def refund(self) -> dict | None:
        # An admin gives all of it back at once, so not while its advertiser has some
        if self.status not in (OrderStatus.CANCELLED, OrderStatus.COMPLETED) or self.gold_with_advertiser:
            return None
        amount = self.refund_amount
        if self.refund_sent_at and not self.refund_confirmed_at:
            status = "expired" if self.refund_expires_at <= _utc_now_naive() else "awaiting_confirmation"
        elif self.gold_to_give_back:
            status, amount = "pending", self.gold_to_give_back
        elif self.refund_confirmed_at:
            status = "refunded"
        else:
            return None
        is_new = status == "pending"  # what is saved is of the one of before
        return {
            "status": status, "amount": amount, "sent_at": None if is_new else self.refund_sent_at,
            "expires_at": None if is_new else self.refund_expires_at, "confirmed_at": None if is_new else self.refund_confirmed_at,
        }

    # Advertiser commission rate snapshot at completion time (legacy float field)
    commission_rate_at_completion: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Advertiser commission rate snapshot at creation time (integer basis points, e.g., 2500 = 25.00%)
    advertiser_commission_rate_bp: Mapped[int | None] = mapped_column(BigInteger, nullable=True)

    # Optimistic concurrency control
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)

    # One-click reorder tracking
    reorder_from_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("orders.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # The sale this order was bought with. It holds one of its uses until it is cancelled, which is final.
    flash_sale_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("flash_sales.id", ondelete="SET NULL"), nullable=True
    )

    # The same for a bundle. The orders made before migration 057 have none.
    bundle_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bundles.id", ondelete="SET NULL"), nullable=True
    )

    # The run of a raid that this order is a seat of. What it bought there is in raid_seats.
    raid_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("raid_runs.id"), nullable=True, index=True
    )

    @hybrid_property
    def takes_a_booster(self) -> bool:
        """It is work for somebody. A seat is not: the boosters of its run do it, so it is in no queue, roll, recommendation, workload,
        alert or list of the bot (tests/test_takes_a_booster.py)."""
        return self.raid_run_id is None

    @takes_a_booster.inplace.expression
    @classmethod
    def _takes_a_booster(cls):
        return cls.raid_run_id.is_(None)

    # Affiliate balance discount
    affiliate_balance_used: Mapped[int] = mapped_column(BigInteger, default=0)  # Gold discount from affiliate balance
    loyalty_balance_used: Mapped[int] = mapped_column(BigInteger, default=0)  # Gold discount from milestone loyalty balance
    # Not a column. Of the balance that has just come back of it, what paid a debt of its customer: the notice after that says it
    paid_a_debt = 0

    # Loyalty discount snapshot (captured at order creation time)
    loyalty_discount_percentage: Mapped[int | None] = mapped_column(Integer, nullable=True)
    loyalty_tier_at_creation: Mapped[str | None] = mapped_column(String(20), nullable=True)
    loyalty_discount_gold: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    # Not a column of the order, which keeps the key: how that tier is called now. Its settings can give it another name after the order.
    # A change of the order does not forget it: to read it again needs an await, and what shows an order has none
    loyalty_tier_name: Mapped[str | None] = column_property(
        select(CustomerLoyaltyTierConfig.display_name).where(cast(CustomerLoyaltyTierConfig.tier_level, String) == loyalty_tier_at_creation)
        .correlate_except(CustomerLoyaltyTierConfig).scalar_subquery(),
        expire_on_flush=False,
    )

    # Multi-booster assembly
    assembly_status: Mapped[AssemblyStatus | None] = mapped_column(
        Enum(AssemblyStatus, name="assemblystatus", create_type=False),
        nullable=True, default=None, index=True
    )
    assembly_timeout_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # When Discord and the web said that the time ran out. Each side on its own: the bot can be off.
    timeout_notified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    timeout_told_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    required_boosters: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    role_template_override: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    # Relationships
    customer: Mapped["User"] = relationship(
        "User", back_populates="customer_orders", foreign_keys=[customer_id]
    )
    booster: Mapped["User | None"] = relationship(
        "User", back_populates="booster_orders", foreign_keys=[booster_id]
    )
    advertiser: Mapped["User | None"] = relationship(
        "User", back_populates="advertiser_orders", foreign_keys=[advertiser_id]
    )
    service: Mapped["Service | None"] = relationship("Service", back_populates="orders")
    # Comes with every order of a bundle: whatever shows an order names it with sold_as.
    bundle: Mapped["Bundle | None"] = relationship("Bundle", lazy="selectin")
    # The same for a seat: whatever shows it says which run it is of
    raid_run: Mapped["RaidRun | None"] = relationship("RaidRun", lazy="selectin")
    transactions: Mapped[list["Transaction"]] = relationship(
        "Transaction", back_populates="order", cascade="all, delete-orphan"
    )
    review: Mapped["Review | None"] = relationship(
        "Review", back_populates="order", uselist=False
    )
    progress_updates: Mapped[list["OrderProgress"]] = relationship(
        "OrderProgress", back_populates="order", cascade="all, delete-orphan"
    )
    screenshots: Mapped[list["OrderScreenshot"]] = relationship(
        "OrderScreenshot", back_populates="order", cascade="all, delete-orphan"
    )
    rolls: Mapped[list["OrderRoll"]] = relationship(
        "OrderRoll", back_populates="order", cascade="all, delete-orphan"
    )
    order_boosters: Mapped[list["OrderBooster"]] = relationship(
        "OrderBooster", back_populates="order", cascade="all, delete-orphan"
    )
    roll_winner: Mapped["User | None"] = relationship(
        "User", foreign_keys=[roll_winner_id]
    )
    transition_history: Mapped[list["OrderTransitionHistory"]] = relationship(
        "OrderTransitionHistory", back_populates="order", cascade="all, delete-orphan"
    )
    reorder_from: Mapped["Order | None"] = relationship(
        "Order", remote_side="Order.id", foreign_keys="Order.reorder_from_id",
    )

    def sold_as(self, service: "Service | None") -> str:
        """What was bought, for whoever delivers the order and whoever paid it: always, and the same for everybody. `service` is the one
        of the order.

        A bundle comes first: its order has the first of its services too. It is never read from the notes, where
        anybody can write.
        """
        return what_was_sold(
            self.bundle.name if self.bundle else None, service.name if service else None, self.raid_run.number if self.raid_run else None,
            None if self.service_id else self.notes,
        )

    def shown_as(self, service: "Service | None") -> str:
        """The same for anybody who looks at the website: what the customer of a custom order asked for is not said."""
        return self.sold_as(service) if service or self.bundle else CUSTOM_ORDER

    @property
    def custom_name(self) -> str | None:
        """What to call an order without a service of the catalogue, as Discord does. None: nobody wrote it."""
        return None if self.service_id else _what_they_asked_for(self.notes)

    @property
    def needs_price(self) -> bool:
        """A custom request that nobody has priced yet.

        An order can also cost nothing because a balance or a discount covers its whole price.
        """
        covered = self.affiliate_balance_used or self.loyalty_balance_used or self.loyalty_discount_gold
        return self.service_id is None and not self.total_gold and not covered

    @property
    def balance_used(self) -> int:
        """Gold the platform owed the customer (affiliate or milestones) and took off this order."""
        return (self.affiliate_balance_used or 0) + (self.loyalty_balance_used or 0)

    @property
    def team_size(self) -> int:
        """How many boosters did it as a team, for whatever says it. A seat of a raid run has no team of its own."""
        return self.required_boosters if self.takes_a_booster else 1

    @property
    def paid_with_balance(self) -> bool:
        """The balance covers the whole price: nothing is left to pay, and it needs no price."""
        return not self.total_gold and self.balance_used > 0

    @property
    def booster_pay_base(self) -> int:
        """The price the boosters are paid on. Sales and discounts lower it for everybody; balance does not."""
        return self.total_gold + self.balance_used

    @property
    def by_advertiser(self) -> bool:
        """An advertiser booked it, so nobody else is paid for bringing the customer. An account with orders could be deleted
        before: those orders only have the rate, and it says so."""
        return self.advertiser_id is not None or self.advertiser_commission_rate_bp is not None

    @property
    def is_paid(self) -> bool:
        return self.gold_paid >= self.total_gold

    @property
    def loyalty_discount_display(self) -> str | None:
        """The name of its line, on the web and in Discord. Its gold is loyalty_discount_gold."""
        if not self.loyalty_discount_gold or not self.loyalty_tier_at_creation:
            return None
        return loyalty_discount_name(self.loyalty_discount_percentage, self.loyalty_tier_name or self.loyalty_tier_at_creation.capitalize())

    def __repr__(self):
        return f"<Order {self.order_number} ({self.status.value})>"


class OrderBooster(Base):
    """Tracks individual booster participation in an order (multi-booster junction)."""
    __tablename__ = "order_boosters"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), index=True
    )
    booster_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), index=True
    )
    role: Mapped[BoosterRole] = mapped_column(
        Enum(BoosterRole, name="boosterrole", create_type=False)
    )
    status: Mapped[OrderBoosterStatus] = mapped_column(
        Enum(OrderBoosterStatus, name="orderboosterstatus", create_type=False),
        default=OrderBoosterStatus.INVITED
    )
    payout_amount: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    payment_status: Mapped[PaymentStatus] = mapped_column(
        Enum(PaymentStatus, name="orderboosterpaymentstatus", create_type=False),
        default=PaymentStatus.UNPAID,
        server_default="UNPAID",
    )
    invited_at: Mapped[datetime] = mapped_column(DateTime, default=_utc_now_naive)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    invitation_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # A GameRole (schemas/user.py): what the leader rolled with. The others play their `role`.
    game_role: Mapped[str | None] = mapped_column(String(10), nullable=True)
    # Who sent the invitation to a team. None for the winner of a roll.
    invited_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # A Delivery. None: Discord has not said yet.
    delivery: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # Their time ran out, and the leader has not been told in Discord yet.
    expiry_untold: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # They were in the team before this invitation, which took the place of the one they had. A dispute names them.
    had_left: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())

    # Relationships
    order: Mapped["Order"] = relationship("Order", back_populates="order_boosters")
    booster: Mapped["User"] = relationship("User", foreign_keys=[booster_id])
    invited_by: Mapped["User | None"] = relationship("User", foreign_keys=[invited_by_id])

    __table_args__ = (
        UniqueConstraint("order_id", "booster_id", name="uq_order_booster"),
    )

    @property
    def plays(self) -> str | None:
        """The role they fill in the team. None: a leader from before the roll asked for it."""
        return self.game_role if self.role == BoosterRole.LEAD else self.role.value

    @property
    def holds_place(self) -> bool:
        """In the team, or still in time to answer. The others leave their place and their role free."""
        if self.status == OrderBoosterStatus.INVITED:
            return self.invitation_expires_at is None or self.invitation_expires_at >= _utc_now_naive()
        return self.status not in FORMER_BOOSTER_STATUSES

    @property
    def booster_discord_username(self) -> str | None:
        """Proxy booster display name from the User relationship."""
        return self.booster.discord_username if self.booster else None

    @property
    def booster_discord_avatar(self) -> str | None:
        """Proxy booster avatar URL from the User relationship."""
        return self.booster.discord_avatar if self.booster else None

    def __repr__(self):
        return f"<OrderBooster order={self.order_id} booster={self.booster_id} role={self.role.value}>"


class OrderRoll(Base):
    """Tracks booster rolls on orders."""
    __tablename__ = "order_rolls"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), index=True
    )
    booster_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), index=True
    )
    roll_value: Mapped[int] = mapped_column(BigInteger)  # Random roll value 1-100
    # A GameRole (schemas/user.py). None in the rolls made before it was asked for.
    role: Mapped[str | None] = mapped_column(String(10), nullable=True)
    rolled_at: Mapped[datetime] = mapped_column(DateTime, default=_utc_now_naive)

    # Relationships
    order: Mapped["Order"] = relationship("Order", back_populates="rolls")
    booster: Mapped["User"] = relationship("User")

    def __repr__(self):
        return f"<OrderRoll order={self.order_id} booster={self.booster_id} roll={self.roll_value}>"


class OrderTransitionHistory(Base):
    """Records every state transition (status or step) on an order."""
    __tablename__ = "order_transition_history"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), index=True
    )
    transition_type: Mapped[TransitionType] = mapped_column(
        Enum(TransitionType, name="transitiontype", create_type=False,
             values_callable=lambda e: [x.value for x in e])
    )
    from_value: Mapped[str | None] = mapped_column(String(50), nullable=True)
    to_value: Mapped[str] = mapped_column(String(50))
    actor_type: Mapped[ActorType] = mapped_column(
        Enum(ActorType, name="actortype", create_type=False,
             values_callable=lambda e: [x.value for x in e])
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_override: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utc_now_naive, index=True
    )

    # Relationships
    order: Mapped["Order"] = relationship("Order", back_populates="transition_history")
    actor: Mapped["User | None"] = relationship("User", foreign_keys=[actor_id])

    @property
    def actor_display_name(self) -> str | None:
        """Proxy actor display name from the User relationship."""
        return self.actor.discord_username if self.actor else None

    def __repr__(self):
        return f"<OrderTransitionHistory {self.transition_type.value}: {self.from_value}→{self.to_value}>"


# Import at bottom to avoid circular imports
from app.models.user import User
from app.models.service import Service
from app.models.transaction import Transaction
from app.models.customer import Review, OrderProgress
from app.models.customer_experience import OrderScreenshot
