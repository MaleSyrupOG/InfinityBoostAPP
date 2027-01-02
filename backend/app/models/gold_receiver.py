"""The characters that receive the gold of the customers: the ones of the platform, and the ones of the advertisers who collect."""
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Index, String, event, func, or_, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.order import Faction, Order, OrderStatus, Region, _utc_now_naive
from app.models.user import User


class GoldReceiver(Base):
    """One of them, for a region and a faction. The first one that is on is what a new order shows (first_on)."""
    __tablename__ = "gold_receivers"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    region: Mapped[Region] = mapped_column(Enum(Region))
    faction: Mapped[Faction] = mapped_column(Enum(Faction))
    character_name: Mapped[str] = mapped_column(String(50))
    character_realm: Mapped[str] = mapped_column(String(100))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utc_now_naive)
    # Whose it is. Null: of the platform. One that is on lets them collect there the gold of the orders that they book
    advertiser_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )

    owner: Mapped[User | None] = relationship(User)

    # Twice in the list, turning one off would leave the other one on.
    __table_args__ = (
        Index("uq_gold_receiver", region, faction, func.lower(character_name), func.lower(character_realm), unique=True),
    )

    @property
    def full_name(self) -> str:
        return f"{self.character_name}-{self.character_realm}"


# Whatever looks for whom a customer pays, or an advertiser hands the gold to, looks only at these
OF_THE_PLATFORM = GoldReceiver.advertiser_id.is_(None)


def first_on(region: Region, faction: Faction, advertiser_id: uuid.UUID | None = None):
    """The name and the realm of the one that a new order shows: of the platform, or of the advertiser who collects it."""
    whose = OF_THE_PLATFORM if advertiser_id is None else GoldReceiver.advertiser_id == advertiser_id
    return (
        select(GoldReceiver.character_name, GoldReceiver.character_realm)
        .where(GoldReceiver.region == region, GoldReceiver.faction == faction, GoldReceiver.is_active.is_(True), whose)
        .order_by(GoldReceiver.created_at, GoldReceiver.id).limit(1)
    )


def waits_for_gold() -> tuple:
    """Conditions on Order: somebody has to send gold for it. Not whoever says that they sent it: an admin told them where."""
    return (
        Order.status == OrderStatus.PENDING, Order.total_gold > 0, Order.payment_submitted_at.is_(None),
        or_(Order.gold_paid.is_(None), Order.gold_paid < Order.total_gold),
    )


@event.listens_for(Order, "before_insert")
def _show_one(_mapper, connection, order: Order) -> None:
    """Whatever creates an order that has to be paid, it gets the character that receives its gold: no route has to remember
    it. The defaults of the columns are not there yet."""
    if order.status not in (None, OrderStatus.PENDING) or not order.total_gold or order.pay_to_character:
        return
    if order.total_gold > (order.gold_paid or 0):
        row = connection.execute(first_on(Region(order.region), Faction(order.faction))).first()
        if row:
            order.pay_to_character, order.pay_to_realm = row
