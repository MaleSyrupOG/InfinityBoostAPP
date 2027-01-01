"""Admin permission constants and FastAPI dependency for granular access control.

Permissions are stored as a JSONB array on User.admin_permissions, and only the owner gives them.
``None`` or ``[]`` means no admin access beyond basic dashboard view.
The owner (app/owner.py) has all of them, and nothing is saved for it: they are the only superadmin.
"""

from __future__ import annotations

import logging
from uuid import UUID

from fastapi import Depends, HTTPException, Query
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.owner import is_owner
from app.services.auth import get_admin_user, has_role
from app.models.audit import AuditAction, AuditLog
from app.models.order import FORMER_BOOSTER_STATUSES, Order, OrderBooster, OrderRoll, OrderStatus, OrderTransitionHistory
from app.models.transaction import Transaction, TransactionType
from app.models.user import User

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Permission constants
# ---------------------------------------------------------------------------

MANAGE_ORDERS = "MANAGE_ORDERS"
MANAGE_PAYMENTS = "MANAGE_PAYMENTS"
MANAGE_USERS = "MANAGE_USERS"
MANAGE_RECRUITMENT = "MANAGE_RECRUITMENT"
MANAGE_TIERS = "MANAGE_TIERS"
VIEW_AUDIT_LOGS = "VIEW_AUDIT_LOGS"
MANAGE_SYSTEM = "MANAGE_SYSTEM"
MANAGE_CATALOG = "MANAGE_CATALOG"

ALL_PERMISSIONS = [
    MANAGE_ORDERS,
    MANAGE_PAYMENTS,
    MANAGE_USERS,
    MANAGE_RECRUITMENT,
    MANAGE_TIERS,
    VIEW_AUDIT_LOGS,
    MANAGE_SYSTEM,
    MANAGE_CATALOG,
]

# What an admin reads that one lets them do, when its name does not say it. The web has the same names (utils/permissions.ts).
WHAT_IT_OPENS = {MANAGE_SYSTEM: "manage partners"}


# ---------------------------------------------------------------------------
# FastAPI dependency
# ---------------------------------------------------------------------------

def has_permission(user: User, permission: str) -> bool:
    """Is this account an admin with *permission*? The owner has every one."""
    return is_owner(user.discord_id) or has_role(user, "admin") and permission in (user.admin_permissions or [])


def why_not(user: User | None, permission: str) -> str:
    """What this account needs to do what *permission* allows, and who can give it."""
    what = WHAT_IT_OPENS.get(permission) or permission.replace("_", " ").lower()
    if not user:
        return (
            "Your Discord account has no profile on the website. Sign in there once, and the owner of the website can give you "
            f"permission to {what} in Users"
        )
    if user.is_banned:
        return "Your account has been suspended"
    if has_role(user, "admin"):
        return f"Your admin account has no permission to {what}. The owner of the website can give it to you in Users"
    return f"Only an admin with permission to {what} can do this. The role is given in the Discord server, and the permission in Users, on the website"


def refuse_unless_can(user: User, permission: str, otherwise: str | None = None) -> None:
    """For what is of somebody else, in a route that whoever it belongs to uses too: an admin needs the permission of its page.

    `otherwise` is what somebody who is no admin reads.
    """
    if not has_permission(user, permission):
        raise HTTPException(403, otherwise if otherwise and not has_role(user, "admin") else why_not(user, permission))


NOBODY_PAYS_THEMSELVES = "Nobody pays themselves: another admin with Manage Payments has to do it."


def pays_themselves(admin: User, who: UUID | None) -> bool:
    """Would this admin pay their own payout? One rule for every way of paying: opening it, marking it as sent, writing it down by hand
    and the codes of the addon. Not for the owner, who may be the only admin."""
    return who == admin.id and not is_owner(admin.discord_id)


def refuse_to_pay_oneself(admin: User, who: UUID | None) -> None:
    if pays_themselves(admin, who):
        raise HTTPException(403, NOBODY_PAYS_THEMSELVES)


GOLD_OF_YOUR_OWN = "It is your own order: another admin, or the owner, writes down its gold and its price."
GOLD_OF_WHAT_YOU_DO = "You do this order, or rolled for it: another admin, or the owner, writes down its gold and its price."


def is_their_own(who: User, order: Order) -> bool:
    """Are they the customer of the order, or its advertiser?"""
    return who.id in (order.customer_id, order.advertiser_id)


def leaves_its_gold(admin: User, order: Order) -> bool:
    """Is it an order of theirs, whose gold is for another admin to say, and which they do not cancel once it has begun? Not for the owner,
    who may be the only admin."""
    return is_their_own(admin, order) and not is_owner(admin.discord_id)


async def does_it(db: AsyncSession, who: User, *orders: UUID) -> set[UUID]:
    """Which of these orders are paid to this person, or can be: whoever has it, a place in its team, an invitation or a roll in the round that
    is open. Not whoever is out of it, who is not paid. Only of an order with a booster of its own (Order.takes_a_booster)."""
    places = select(OrderBooster.order_id).where(OrderBooster.booster_id == who.id, OrderBooster.status.not_in(FORMER_BOOSTER_STATUSES))
    rolls = select(OrderRoll.order_id).where(OrderRoll.booster_id == who.id)
    return set(await db.scalars(select(Order.id).where(Order.id.in_(orders), Order.takes_a_booster, or_(
        Order.booster_id == who.id, Order.id.in_(places), and_(Order.status == OrderStatus.ROLLING, Order.id.in_(rolls)),
    )))) if orders else set()


async def who_else_writes(db: AsyncSession, admin: User, *orders: Order) -> dict[UUID, str]:
    """The orders where another admin has to say what gold came, or goes back, and what it costs, with what this one reads where the button
    would be. One rule for every way of writing it down: the ledger, the buttons of a payment, a refund, the one that a dispute decides, what an
    advertiser hands over and the price. They are the ones that are theirs, and the ones that they are paid for. Not for the owner, who may be
    the only admin."""
    if is_owner(admin.discord_id):
        return {}
    did = await does_it(db, admin, *(order.id for order in orders))
    return {order.id: GOLD_OF_YOUR_OWN if is_their_own(admin, order) else GOLD_OF_WHAT_YOU_DO
            for order in orders if order.id in did or is_their_own(admin, order)}


async def refuse_gold_of_ones_own(db: AsyncSession, admin: User, order: Order) -> None:
    if why := (await who_else_writes(db, admin, order)).get(order.id):
        raise HTTPException(403, why)


async def _said_paid(db: AsyncSession, orders: list[UUID], people: dict[UUID, User]) -> set[tuple[UUID, UUID]]:
    """Who wrote down the gold of which of these orders, or confirmed it without writing any: the order, and then the person."""
    if not orders or not people:
        return set()
    wrote = select(Transaction.order_id, Transaction.confirmed_by).where(
        Transaction.order_id.in_(orders), Transaction.type == TransactionType.PAYMENT, Transaction.confirmed_by.in_(people))
    confirmed = select(OrderTransitionHistory.order_id, OrderTransitionHistory.actor_id).where(
        OrderTransitionHistory.order_id.in_(orders), OrderTransitionHistory.actor_id.in_(people),
        OrderTransitionHistory.to_value == OrderStatus.CONFIRMED.value,
        or_(OrderTransitionHistory.from_value.is_(None), OrderTransitionHistory.from_value == OrderStatus.PENDING.value))
    return {(order, who) for order, who in await db.execute(wrote.union(confirmed))}


def _not_the_owner(people: tuple[User, ...]) -> dict[UUID, User]:
    """They may be the only admin."""
    return {one.id: one for one in people if not is_owner(one.discord_id)}


async def said_that_it_was_paid(db: AsyncSession, order_id: UUID, *people: User) -> set[UUID]:
    """Which of these people wrote down the gold of this order, or confirmed it without writing any? Nobody is paid for doing an order that they
    said was paid, nor for having brought its customer. Not the owner."""
    return {who for _, who in await _said_paid(db, [order_id], _not_the_owner(people))}


async def _decided_its_gold(db: AsyncSession, orders: tuple[Order, ...], people: tuple[User, ...]) -> set[tuple[UUID, UUID]]:
    """Who cannot be paid for doing which of these orders, because of what they said of its gold: that it was paid, or that it costs more than
    when somebody else looked at it. Before it is paid its price counts for nobody: whoever confirms it looks at it. All of them are asked for
    at once: a list has many."""
    asked = _not_the_owner(people)
    said = await _said_paid(db, [order.id for order in orders], asked)
    priced = {str(order.id): order for order in orders if order.status != OrderStatus.PENDING}
    wrote_a_price = (await db.execute(select(AuditLog.resource_id, AuditLog.user_id).distinct().where(
        AuditLog.action == AuditAction.ORDER_PRICE_SET.value, AuditLog.resource_id.in_(priced), AuditLog.user_id.in_(asked),
    ))).all() if priced and asked else []
    for order, who in ((priced[number], who) for number, who in wrote_a_price):
        if (order.id, who) not in said and await price_others_looked_at(db, asked[who], order) < order.total_gold:
            said.add((order.id, who))
    return said


def writes_gold(who: User) -> bool:
    """Can they say that an order is paid, or what it costs? A list that is read every few seconds asks who_does_not_do_it only for them. Whoever
    could before, and has no permission now, is refused when they try."""
    return has_permission(who, MANAGE_PAYMENTS) or has_permission(who, MANAGE_ORDERS)


async def who_does_not_do_it(db: AsyncSession, order: Order, *people: User) -> set[UUID]:
    """Which of these people leave this order to somebody else (_decided_its_gold). Whoever gives it to somebody asks here."""
    return {who for _, who in await _decided_its_gold(db, (order,), people)}


async def what_they_do_not_do(db: AsyncSession, who: User, *orders: Order) -> set[UUID]:
    """The same of one person, for a list: which of these orders they leave to somebody else."""
    return {order for order, _ in await _decided_its_gold(db, orders, (who,))}


def said_its_gold(name: str) -> str:
    """Why they do not do it, for whoever names them. `name`: "You", if it is themselves."""
    return f"{name} said that this order was paid, or raised its price after that, so somebody else does it"


async def price_others_looked_at(db: AsyncSession, who: User, order: Order) -> int:
    """How much of the price of this order somebody else has looked at: the commission of an affiliate is a part of that. Whoever confirms the
    order looks at it, and so does another admin who changes it later or writes its gold down. What they put on top of it by themselves is not,
    and a price that they lowered and put back is the one of before. All of it for the owner, who may be the only admin."""
    if is_owner(who.discord_id) or (order.gold_paid or 0) >= order.total_gold:
        return order.total_gold
    confirmed_at = await db.scalar(select(func.max(OrderTransitionHistory.created_at)).where(
        OrderTransitionHistory.order_id == order.id, OrderTransitionHistory.to_value == OrderStatus.CONFIRMED.value,
        or_(OrderTransitionHistory.from_value.is_(None), OrderTransitionHistory.from_value == OrderStatus.PENDING.value)))
    changes = (await db.execute(select(AuditLog.user_id, AuditLog.details).where(
        AuditLog.action == AuditAction.ORDER_PRICE_SET.value, AuditLog.resource_id == str(order.id),
        *([AuditLog.created_at > confirmed_at] if confirmed_at else [])).order_by(AuditLog.created_at))).all()
    seen = (changes[0].details.get("old_total_gold") or 0) if changes else order.total_gold
    for by, details in changes:
        if by != who.id:
            seen = details.get("new_total_gold") or 0
    return min(max(seen, order.gold_paid or 0), order.total_gold)


def refuse_ones_own_tier(admin: User, who: UUID) -> None:
    """A tier is what they earn with each order, or what they pay for theirs."""
    if pays_themselves(admin, who):
        raise HTTPException(403, "Nobody changes their own tier: another admin, or the owner, does it.")


def refuse_what_ones_own_tier_gets(admin: User, before: int | None, after: int | None) -> None:
    """The settings of the tiers changed, and with them the rate or the discount that this admin has. None: they have none."""
    if before != after and not is_owner(admin.discord_id):
        raise HTTPException(403, "This is what your own tier gets: another admin, or the owner, changes it.")


async def discord_admin(db: AsyncSession, discord_id: str | None, permission: str) -> User:
    """The admin who uses a command or a button of the bot that needs *permission* on the web. It is their account that
    says it: the role of Discord, or being an administrator of the server or having made it, knows nothing of permissions."""
    admin = await db.scalar(select(User).where(User.discord_id == discord_id)) if discord_id else None
    if not admin or admin.is_banned or not has_permission(admin, permission):
        raise HTTPException(403, why_not(admin, permission))
    return admin


def discord_permission(permission: str):
    """The same as require_permission for a route of the bot that only a command of an admin uses. The key of the bot has to
    be in the `dependencies` of the route, which are looked at before."""
    async def _check(
        admin_discord_id: str = Query(..., max_length=50), db: AsyncSession = Depends(get_db),
    ) -> User:
        return await discord_admin(db, admin_discord_id, permission)

    return Depends(_check)


def require_permission(permission: str):
    """Return a FastAPI dependency that checks the admin has *permission*.

    Usage::

        @router.get("/orders", dependencies=[require_permission(MANAGE_ORDERS)])
        async def list_orders(...):
            ...

    Or as a parameter dependency::

        async def create_order(
            admin: User = require_permission(MANAGE_ORDERS),
        ):
            ...
    """

    async def _check(admin: User = Depends(get_admin_user)) -> User:
        if has_permission(admin, permission):
            return admin
        logger.warning(
            "Permission denied: user %s missing %s",
            admin.id, permission,
        )
        raise HTTPException(
            status_code=403,
            detail=why_not(admin, permission),
        )

    return Depends(_check)
