import uuid
import enum
from datetime import datetime, timezone
from sqlalchemy import String, Text, Enum, DateTime, BigInteger, Integer, Boolean, CheckConstraint, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID, JSONB
from app.database import Base


class ServiceCategory(str, enum.Enum):
    MYTHIC_PLUS = "MYTHIC_PLUS"
    RAID = "RAID"
    PVP = "PVP"
    LEVELING = "LEVELING"
    GOLD = "GOLD"
    ACHIEVEMENT = "ACHIEVEMENT"
    GIFT_CARD = "GIFT_CARD"  # not sold any more (SoldCategory): only for the orders of before


class OptionType(str, enum.Enum):
    SELECT = "select"
    NUMBER = "number"
    BOOLEAN = "boolean"


# The most units of an option in one order, if the service does not set its own maximum.
MAX_QUANTITY = 1_000_000

# The most boosters one order can ask for, the leader included.
MAX_BOOSTERS = 40

# How many players fit in a raid. Fewer have no run: it needs two boosters and a customer.
MIN_RAID_PLAYERS, MAX_RAID_PLAYERS = 3, 40


class Service(Base):
    __tablename__ = "services"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(100))
    category: Mapped[ServiceCategory] = mapped_column(Enum(ServiceCategory))
    description: Mapped[str] = mapped_column(Text)
    plain_description: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Base prices per region (stored in gold). Of a raid, what its cheapest seat costs (services/raid_prices.py).
    price_eu: Mapped[int] = mapped_column(BigInteger, default=0)
    price_us: Mapped[int] = mapped_column(BigInteger, default=0)
    price_kr: Mapped[int] = mapped_column(BigInteger, default=0)
    price_tw: Mapped[int] = mapped_column(BigInteger, default=0)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    image_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    sort_order: Mapped[int] = mapped_column(default=0)

    # Estimated completion time in minutes (for ETA feature)
    estimated_minutes: Mapped[int | None] = mapped_column(nullable=True)

    # Multi-booster configuration
    default_boosters_required: Mapped[int] = mapped_column(default=1, server_default="1")
    role_template: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    invitation_timeout_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # A service with this is a raid: it is sold in its runs, by its price list, and nowhere else.
    raid_max_players: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Game association
    game_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("games.id", ondelete="SET NULL"), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )

    # Relationships
    game: Mapped["Game | None"] = relationship("Game", back_populates="services")
    options: Mapped[list["ServiceOption"]] = relationship(
        "ServiceOption", back_populates="service", cascade="all, delete-orphan"
    )
    raid_prices: Mapped[list["RaidPrice"]] = relationship(
        "RaidPrice", cascade="all, delete-orphan", order_by="RaidPrice.sort_order"
    )
    orders: Mapped[list["Order"]] = relationship("Order", back_populates="service")

    __table_args__ = (
        Index("idx_services_game_id", "game_id"),
        CheckConstraint(f"default_boosters_required BETWEEN 1 AND {MAX_BOOSTERS}", name="ck_services_boosters_range"),
        CheckConstraint(f"raid_max_players BETWEEN {MIN_RAID_PLAYERS} AND {MAX_RAID_PLAYERS}", name="ck_services_raid_players"),
    )

    def get_price(self, region: str) -> int:
        prices = {
            "eu": self.price_eu,
            "us": self.price_us,
            "kr": self.price_kr,
            "tw": self.price_tw
        }
        return prices.get(region.lower(), self.price_eu)

    def __repr__(self):
        return f"<Service {self.name} ({self.category.value})>"


class ServiceOption(Base):
    __tablename__ = "service_options"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    service_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("services.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(100))  # e.g., "Key Level", "Difficulty"
    option_type: Mapped[OptionType] = mapped_column(Enum(OptionType))

    # For SELECT type: list of choices with prices
    # e.g., [{"value": "10", "label": "+10", "price_modifier": 1.0}, ...]
    choices: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    # For NUMBER type: min, max, price per unit
    min_value: Mapped[int | None] = mapped_column(nullable=True)
    max_value: Mapped[int | None] = mapped_column(nullable=True)
    price_per_unit: Mapped[int | None] = mapped_column(BigInteger, nullable=True)

    # For BOOLEAN type: additional price if true
    boolean_price: Mapped[int | None] = mapped_column(BigInteger, nullable=True)

    is_required: Mapped[bool] = mapped_column(default=False)
    sort_order: Mapped[int] = mapped_column(default=0)

    # Relationship
    service: Mapped["Service"] = relationship("Service", back_populates="options")

    @property
    def choice_list(self) -> list[dict]:
        """The choices of a SELECT. Services imported in the past have them as a plain list."""
        return self.choices if isinstance(self.choices, list) else (self.choices or {}).get("items") or []

    def __repr__(self):
        return f"<ServiceOption {self.name} for {self.service_id}>"
