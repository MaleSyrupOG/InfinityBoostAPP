"""The runs of a raid: a night with its date, its leader and its boosters, where several customers go together.

A raid is a service with `raid_max_players`, and what is sold of it is its price list. Each seat of a run is an order of its own
(Order.raid_run_id), so everything that an order has works for it. The places that are taken are not saved in any count: they
are the orders of the run (services/raid_runs.py).
"""
import uuid
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, Enum, ForeignKey, Identity, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.order import Faction, OrderStatus, Region, _utc_now_naive

RUN_STATUSES = ("scheduled", "in_progress", "reported", "completed", "cancelled")
ENDED = ("completed", "cancelled")  # these are final
SIGNUP_STATUSES = ("applied", "accepted", "declined", "withdrawn", "absent", "left", "finished")
IN_THE_RUN = ("accepted", "finished")  # who has a spot, while it is played and after it
WENT = (*IN_THE_RUN, "absent", "left")  # who had one when it started or since then: the report has a line for each of them
KINDS = ("seat", "item")
BOTH = "both"  # Alliance and Horde can raid together, and a run can be only for one of them
# What happened with an item that a customer paid for. With "their_fault" they could not receive it because of something of theirs
ITEM_RESULTS = ("given", "not_given", "their_fault")
# How a seat that is taken is: its payment is confirmed, whether the run has been played or not.
TAKES_A_SEAT = (OrderStatus.CONFIRMED, OrderStatus.IN_PROGRESS, OrderStatus.COMPLETED)
NOT_CLOSED = (OrderStatus.CONFIRMED, OrderStatus.IN_PROGRESS)  # and the run is not over for it yet


def _its_start(context) -> datetime:
    return context.get_current_parameters()["start_at"]


def _one_of(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


class RaidPrice(Base):
    """A line of the price list of a raid: a type of seat, or an item that a customer can pay for on top of their seat."""
    __tablename__ = "raid_prices"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    service_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("services.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(10))
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(Text)  # what the customer gets
    # 0: it is not sold in that region
    price_eu: Mapped[int] = mapped_column(BigInteger, default=0)
    price_us: Mapped[int] = mapped_column(BigInteger, default=0)
    price_kr: Mapped[int] = mapped_column(BigInteger, default=0)
    price_tw: Mapped[int] = mapped_column(BigInteger, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    __table_args__ = (CheckConstraint(_one_of("kind", KINDS), name="ck_raid_prices_kind"),)


class RaidRun(Base):
    """A run that an admin scheduled."""
    __tablename__ = "raid_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    number: Mapped[int] = mapped_column(Integer, Identity(), unique=True)
    # Without ON DELETE: a raid with runs is disabled (routers/services.py)
    service_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("services.id"), index=True)
    region: Mapped[Region] = mapped_column(Enum(Region))
    status: Mapped[str] = mapped_column(String(20), default="scheduled", server_default="scheduled", index=True)
    start_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    cancel_until: Mapped[datetime] = mapped_column(DateTime)
    # The start that its limit to cancel was counted from. A short delay does not open the limit again, so the start can be later
    agreed_start_at: Mapped[datetime] = mapped_column(DateTime, default=_its_start)
    sales_close_at: Mapped[datetime] = mapped_column(DateTime)
    seats: Mapped[int] = mapped_column(Integer)
    boosters: Mapped[int] = mapped_column(Integer)
    roles: Mapped[dict | None] = mapped_column(JSONB, nullable=True)  # GameRole -> how many. None: any combination
    armor: Mapped[str | None] = mapped_column(String(10), nullable=True)
    faction: Mapped[str] = mapped_column(String(10), default=BOTH, server_default=BOTH)
    leader_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True)
    leader_extra_bp: Mapped[int] = mapped_column(Integer)  # of the part of the boosters
    boosters_rate_bp: Mapped[int] = mapped_column(Integer)  # of what the customers pay
    # Of its message in the channel of the runs. None: it has none, or it needs no more changes
    message_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    # The private channel of who goes, and the message that is pinned there. None: nobody has opened it, or it was deleted
    channel_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    pinned_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # How it went, by its leader. None and 0: nobody has said it yet. The note is for the admin who closes it
    bosses_killed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    bosses_total: Mapped[int | None] = mapped_column(Integer, nullable=True)
    report_note: Mapped[str] = mapped_column(String(500), default="", server_default="")
    report_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    ended_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # its channel stays some hours more
    # What was told and is not told again: the notices with an hour, also the ones whose hour had passed when it got its date (moments in
    # services/raid_runs.py), that Discord does not open its channel (NO_CHANNEL there) and that it is closed with all its seats (IS_OVER)
    told: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    created_by_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utc_now_naive)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utc_now_naive, onupdate=_utc_now_naive)

    service: Mapped["Service"] = relationship("Service")
    prices: Mapped[list["RaidRunPrice"]] = relationship(
        "RaidRunPrice", cascade="all, delete-orphan", order_by="RaidRunPrice.sort_order", back_populates="run",
    )

    __table_args__ = (
        CheckConstraint(_one_of("status", RUN_STATUSES), name="ck_raid_runs_status"),
        CheckConstraint("seats >= 1 AND boosters >= 2", name="ck_raid_runs_people"),
        CheckConstraint("cancel_until <= sales_close_at AND sales_close_at <= start_at", name="ck_raid_runs_dates"),
        CheckConstraint("bosses_killed BETWEEN 0 AND bosses_total", name="ck_raid_runs_bosses"),
        CheckConstraint(_one_of("faction", (BOTH, *(one.value for one in Faction))), name="ck_raid_runs_faction"),
    )

    # Not a column. How it was when it was locked to be changed, for who has to hear the change (services/raid_notices.py)
    was = None

    @property
    def name(self) -> str:
        """How everybody calls it."""
        return f"RUN-{self.number}"


class RaidRunPrice(Base):
    """What a run sells, copied from the list when it was scheduled: a change there is for the next runs."""
    __tablename__ = "raid_run_prices"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("raid_runs.id", ondelete="CASCADE"), index=True)
    raid_price_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("raid_prices.id", ondelete="SET NULL"), nullable=True, index=True
    )
    kind: Mapped[str] = mapped_column(String(10))
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(Text)
    price: Mapped[int] = mapped_column(BigInteger)
    max_sold: Mapped[int | None] = mapped_column(Integer, nullable=True)  # None: as many as seats
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)  # off: somebody bought it, and it is not sold any more
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    run: Mapped["RaidRun"] = relationship("RaidRun", back_populates="prices")

    __table_args__ = (
        CheckConstraint(_one_of("kind", KINDS), name="ck_raid_run_prices_kind"),
        CheckConstraint("price > 0 AND (max_sold IS NULL OR max_sold > 0)", name="ck_raid_run_prices_numbers"),
        CheckConstraint("kind = 'seat' OR max_sold = 1", name="ck_raid_run_prices_one_item"),
    )


class RaidSeat(Base):
    """What an order bought in its run: the type of its seat and, if its customer wanted one, an item."""
    __tablename__ = "raid_seats"

    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), primary_key=True
    )
    run_price_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("raid_run_prices.id"), index=True)
    item_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("raid_run_prices.id"), nullable=True, index=True
    )
    # What the item added to the price of the order, with the loyalty discount off: it goes back if the item does not drop
    item_gold: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    # Their customer said, too late to cancel, that they cannot come. Since the report of the run: they did not come
    is_absent: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # They read that they do not send the gold yet: somebody else says that they paid for the same. No time to pay runs meanwhile
    told_to_wait: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    item_result: Mapped[str | None] = mapped_column(String(12), nullable=True)  # one of ITEM_RESULTS, by the report
    # What goes back when the seat is closed: an admin wrote it, or a dispute decided it before. None: what the report says (raid_pay.py)
    to_return: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    returned: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")  # gold and balance, all that its price went down
    return_why: Mapped[str] = mapped_column(Text, default="", server_default="")
    objection: Mapped[str | None] = mapped_column(String(500), nullable=True)  # why its customer says that the report is not right
    objected_to: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # which report: they say it once of each one

    __table_args__ = (CheckConstraint(_one_of("item_result", ITEM_RESULTS), name="ck_raid_seats_item_result"),)


class RaidSignup(Base):
    """A booster in a run: the leader that an admin named, or whoever signed up."""
    __tablename__ = "raid_signups"

    run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("raid_runs.id", ondelete="CASCADE"), primary_key=True)
    booster_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), primary_key=True, index=True)
    # None: a leader that an admin named, who has not linked a character of that region
    character_name: Mapped[str | None] = mapped_column(String(50), nullable=True)
    character_realm: Mapped[str | None] = mapped_column(String(100), nullable=True)
    faction: Mapped[Faction | None] = mapped_column(Enum(Faction), nullable=True)  # None: they have not said it yet
    character_class: Mapped[str] = mapped_column(String(20))  # keys of app/wow_classes.py
    spec: Mapped[str] = mapped_column(String(20))
    killed_bosses: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")  # this week, so they bring less loot
    note: Mapped[str] = mapped_column(String(300), default="", server_default="")  # for the leader: what else they can play
    status: Mapped[str] = mapped_column(String(20), default="applied")
    # An admin named them the leader and they never signed up, so they have not read what the run pays
    is_named: Mapped[bool] = mapped_column(Boolean, default=False)
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    objection: Mapped[str | None] = mapped_column(String(500), nullable=True)  # as in a seat
    objected_to: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utc_now_naive)

    __table_args__ = (CheckConstraint(_one_of("status", SIGNUP_STATUSES), name="ck_raid_signups_status"),)


from app.models.service import Service  # noqa: E402  it is at the end as in the other models
