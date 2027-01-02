from typing import Annotated, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from uuid import UUID
from datetime import datetime
from app.models.user import BOOSTER_SPECIALTIES, Specialty, UserRole
from app.models.marketing import AdvertiserTier
from app.owner import has_owner, is_owner, with_admin
from app.validation import BattleTag, Email


class UserBase(BaseModel):
    discord_username: str
    battle_tag: str | None = None
    email: str | None = None


class UserCreate(UserBase):
    model_config = ConfigDict(strict=True)

    discord_id: str
    discord_avatar: str | None = None


# What somebody plays in a run: a roll, an invitation on the web and the profile take these.
# BoosterRole (models/order.py) is what the database stores for a place in a team: the same ones and "lead".
GameRole = Literal["tank", "healer", "mdps", "rdps"]
# How people read them, on the web and in Discord too (GAME_ROLES in wow-constants.ts, ROLE_LABELS in roll_embed.py).
ROLE_LABELS: dict[str, str] = {"tank": "Tank", "healer": "Healer", "mdps": "Melee DPS", "rdps": "Ranged DPS"}
# A profile can also say that its owner leads groups.
_VALID_WOW_ROLES = frozenset({*get_args(GameRole), "lead"})
# The length of a list is in its field: a validator looks at it once each of its values has been read, and has given its own reason.
WowRoles = Annotated[list[str], Field(max_length=len(_VALID_WOW_ROLES))]


# None of them is an answer too: they do not say it.
ChosenSpecialties = Annotated[list[Specialty], Field(max_length=len(BOOSTER_SPECIALTIES))]


class SpecialtiesUpdate(BaseModel):
    """What a booster says that they boost, on the web and in Discord."""
    specialties: ChosenSpecialties


class UserSelfUpdate(BaseModel):
    """Fields a user can update on their own profile via PATCH /me."""
    battle_tag: BattleTag = None
    email: Email = None
    email_order_updates: bool | None = None
    wow_roles: WowRoles | None = None

    @field_validator("wow_roles")
    @classmethod
    def validate_wow_roles(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return v
        seen: set[str] = set()
        for role in v:
            if role not in _VALID_WOW_ROLES:
                raise ValueError(
                    f"Invalid role '{role}'. Must be one of: {', '.join(sorted(_VALID_WOW_ROLES))}"
                )
            if role in seen:
                raise ValueError(f"Duplicate role '{role}'")
            seen.add(role)
        return v


class AdminUserUpdate(BaseModel):
    """Fields an admin can update on any user via PATCH /admin/users/{id}."""
    model_config = ConfigDict()  # strict=True removed: has UserRole enum that fails FastAPI validate_python in strict mode

    # What is not sent stays as it was. A null is only for what a user can be without.
    battle_tag: BattleTag = None
    email: Email = None
    role: UserRole = None
    roles: list[str] | None = Field(None, max_length=len(UserRole))
    is_available: bool = None
    advertiser_tier: AdvertiserTier = None
    email_order_updates: bool = None
    wow_roles: WowRoles | None = None
    specialties: ChosenSpecialties = None

    @model_validator(mode="before")
    @classmethod
    def refuse_a_ban(cls, sent):
        """It has its own route, which says who cannot be banned, tells Discord and leaves who did it."""
        if isinstance(sent, dict) and sent.keys() & {"is_banned", "ban_reason"}:
            raise ValueError("Somebody is banned with Ban User, and not by editing their account")
        return sent

    @field_validator('roles')
    @classmethod
    def validate_roles(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return v
        valid_roles = {"customer", "booster", "advertiser", "admin"}
        for r in v:
            if r not in valid_roles:
                raise ValueError(f"Invalid role '{r}'. Must be one of: {', '.join(sorted(valid_roles))}")
        if "customer" not in v:
            v = ["customer"] + v
        return list(dict.fromkeys(v))  # deduplicate preserving order

    @field_validator('wow_roles')
    @classmethod
    def validate_wow_roles(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return v
        seen: set[str] = set()
        for role in v:
            if role not in _VALID_WOW_ROLES:
                raise ValueError(
                    f"Invalid role '{role}'. Must be one of: {', '.join(sorted(_VALID_WOW_ROLES))}"
                )
            if role in seen:
                raise ValueError(f"Duplicate role '{role}'")
            seen.add(role)
        return v


# Backward-compatible alias for imports that haven't been updated
UserUpdate = AdminUserUpdate


class UserResponse(UserBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    discord_id: str
    discord_avatar: str | None
    role: UserRole
    is_available: bool
    is_banned: bool = False
    ban_reason: str | None = None
    is_guild_member: bool = False
    discord_roles: str | None = None  # JSON array of Discord role IDs for multi-role access
    referral_code: str | None = None
    total_completed: int = 0
    average_rating: float | None = None
    advertiser_tier: AdvertiserTier = AdvertiserTier.BRONZE
    total_advertised_gold: int = 0
    email_order_updates: bool = True
    roles: list[str] | None = None
    wow_roles: list[str] | None = None
    said_specialties: list[str] | None = None  # what they boost. None: nobody has asked them yet
    admin_permissions: list[str] | None = None
    is_owner: bool = False  # the only superadmin: they have every permission, whatever admin_permissions says
    has_owner: bool = True  # this website. Without one, what only they do waits until whoever runs the server names one
    has_seen_walkthrough: bool = False
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def say_who_the_owner_is(self):
        self.is_owner, self.has_owner = is_owner(self.discord_id), has_owner()
        if self.is_owner:
            self.role, self.roles = UserRole.ADMIN, with_admin(self.discord_id, self.roles)
        return self


class BoosterToChoose(BaseModel):
    """Who can be given an order, for the admins of the orders. The account is for the ones of the users."""
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    discord_id: str
    discord_username: str
    discord_avatar: str | None
    roles: list[str] | None = None
    is_available: bool
    is_banned: bool
    said_specialties: list[str] | None = None


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str | None = None
    token_type: str = "bearer"
    user: UserResponse
