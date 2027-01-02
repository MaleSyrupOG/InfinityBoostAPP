import uuid
import enum
import secrets
from datetime import datetime, timezone
from typing import Literal, get_args
from sqlalchemy import String, Enum, DateTime, Text, Integer, BigInteger, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID, JSONB
from app.database import Base
from app.models.marketing import AdvertiserTier, CustomerLoyaltyTier


def _utc_now_naive() -> datetime:
    """Return current UTC time as a naive datetime for TIMESTAMP WITHOUT TIME ZONE columns."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class UserRole(str, enum.Enum):
    CUSTOMER = "customer"
    BOOSTER = "booster"
    ADVERTISER = "advertiser"
    ADMIN = "admin"


# What somebody can say that they boost: the kinds of service (ServiceCategory) that are work for a booster, in small letters
Specialty = Literal["mythic_plus", "raid", "pvp", "leveling", "achievement"]
BOOSTER_SPECIALTIES: tuple[str, ...] = get_args(Specialty)


def generate_referral_code() -> str:
    """Generate a unique referral code."""
    return secrets.token_urlsafe(6).upper()[:8]


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    discord_id: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    discord_username: Mapped[str] = mapped_column(String(100))
    discord_avatar: Mapped[str | None] = mapped_column(String(255), nullable=True)
    battle_tag: Mapped[str | None] = mapped_column(String(50), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    role: Mapped[str] = mapped_column(
        Enum(
            UserRole,
            values_callable=lambda x: [e.value for e in x],
            name="userrole",
            create_type=False
        ),
        default=UserRole.CUSTOMER.value
    )
    is_available: Mapped[bool] = mapped_column(default=False)  # For boosters
    is_banned: Mapped[bool] = mapped_column(default=False)
    ban_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    warning_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    is_guild_member: Mapped[bool] = mapped_column(default=False)  # Discord server member
    discord_roles: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON array of Discord role IDs
    admin_permissions: Mapped[list | None] = mapped_column(JSONB, nullable=True)  # e.g. ["MANAGE_ORDERS"]. The owner has all of them without it
    roles: Mapped[list | None] = mapped_column(JSONB, nullable=True)  # e.g. ["customer", "booster", "advertiser"]
    has_seen_walkthrough: Mapped[bool] = mapped_column(Boolean, server_default="false", default=False)

    # Advertiser tier system
    advertiser_tier: Mapped[AdvertiserTier] = mapped_column(
        Enum(
            AdvertiserTier,
            values_callable=lambda x: [e.value for e in x],
            name="advertisertier",
            create_type=False,
        ),
        default=AdvertiserTier.BRONZE.value,
        server_default="bronze",
    )
    total_advertised_gold: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")

    # Customer loyalty tier system
    customer_loyalty_tier: Mapped[CustomerLoyaltyTier] = mapped_column(
        Enum(
            CustomerLoyaltyTier,
            values_callable=lambda x: [e.value for e in x],
            name="customerloyaltytier",
            create_type=False,
        ),
        default=CustomerLoyaltyTier.BRONZE.value,
        server_default="bronze",
    )
    loyalty_balance: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")

    # Email preferences
    email_order_updates: Mapped[bool] = mapped_column(Boolean, default=True)
    email_marketing: Mapped[bool] = mapped_column(Boolean, default=False)  # what they answered while it was asked. No such email is sent

    # Referral system
    referral_code: Mapped[str | None] = mapped_column(
        String(20), unique=True, nullable=True, default=generate_referral_code
    )
    referred_by_code: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)

    # Booster profile fields
    booster_bio: Mapped[str | None] = mapped_column(Text, nullable=True)
    booster_specialties: Mapped[str | None] = mapped_column(String(255), nullable=True)  # BOOSTER_SPECIALTIES, with commas
    total_completed: Mapped[int] = mapped_column(Integer, default=0)
    average_rating: Mapped[float | None] = mapped_column(nullable=True)

    # WoW role capabilities for booster recruitment (e.g., ["tank", "mdps"])
    wow_roles: Mapped[list | None] = mapped_column(JSONB, nullable=True)

    @property
    def specialties(self) -> list[str]:
        """What they said that they boost, one by one."""
        return [one.strip() for one in (self.booster_specialties or "").split(",") if one.strip()]

    @specialties.setter
    def specialties(self, chosen: list[str]) -> None:
        """In the order of the list, once each. None of them is an answer too, and it is saved: they do not say it."""
        self.booster_specialties = ",".join(one for one in BOOSTER_SPECIALTIES if one in chosen)

    @property
    def said_specialties(self) -> list[str] | None:
        """None: nobody has asked them yet, so their panel does."""
        return None if self.booster_specialties is None else self.specialties

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utc_now_naive
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utc_now_naive, onupdate=_utc_now_naive
    )
    # It is of nobody any more: the history of somebody whose account was deleted, without anything of them (services/accounts.py)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Relationships
    customer_orders: Mapped[list["Order"]] = relationship(
        "Order", back_populates="customer", foreign_keys="Order.customer_id"
    )
    booster_orders: Mapped[list["Order"]] = relationship(
        "Order", back_populates="booster", foreign_keys="Order.booster_id"
    )
    advertiser_orders: Mapped[list["Order"]] = relationship(
        "Order", back_populates="advertiser", foreign_keys="Order.advertiser_id"
    )
    confirmed_transactions: Mapped[list["Transaction"]] = relationship(
        "Transaction", back_populates="confirmed_by_user", foreign_keys="Transaction.confirmed_by"
    )
    notifications: Mapped[list["Notification"]] = relationship(
        "Notification", back_populates="user", cascade="all, delete-orphan"
    )
    push_subscriptions: Mapped[list["PushSubscription"]] = relationship(
        "PushSubscription", back_populates="user", cascade="all, delete-orphan"
    )

    def __repr__(self):
        roles_str = ",".join(self.roles or [])
        return f"<User {self.discord_username} roles=[{roles_str}]>"


# Priority order: admin > advertiser > booster > customer
_ROLE_PRIORITY: dict[str, int] = {
    "admin": 4,
    "advertiser": 3,
    "booster": 2,
    "customer": 1,
}


def compute_primary_role(roles: list[str] | None) -> UserRole:
    """Return the highest-priority role from a roles array."""
    best = "customer"
    best_priority = 0
    for r in (roles or []):
        p = _ROLE_PRIORITY.get(r, 0)
        if p > best_priority:
            best = r
            best_priority = p
    return UserRole(best)


def build_roles_from_single(role_value: str) -> list[str]:
    """Build a roles array from a legacy single role value. Customer is always included."""
    roles = ["customer"]
    if role_value and role_value != "customer" and role_value in _ROLE_PRIORITY:
        roles.append(role_value)
    return roles
