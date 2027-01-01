"""Audit logging service for tracking admin actions."""

from datetime import datetime
from typing import Optional
from uuid import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import case, func, select

from app.list_pages import has_text, in_order
from app.models.audit import AuditLog, AuditAction
from app.models.order import Order
from app.models.transaction import Transaction, TransactionType
from app.models.user import User


# What a line says that was done, where the words of its action are of the program. The rest are read as they are: "Refund Issued"
ACTION_NAMES = {action.value: name for action, name in {
    AuditAction.ADMIN_SETTING_CHANGED: "Setting Changed", AuditAction.BULK_IMPORT: "Orders Imported",
    AuditAction.EXTEND_TIMEOUT: "Time to Build a Team Extended",
    AuditAction.GOLD_OUT_OF_PLACE: "Gold Without a Payout", AuditAction.HAND_OVER: "Gold of an Advertiser", AuditAction.ORDER_FLAGGED_STUCK: "Order Stuck",
    AuditAction.ORDER_RECOVERY_FLAGGED: "Order Found After a Restart", AuditAction.OVERRIDE_STATUS: "Status Changed by Hand",
    AuditAction.PARTIAL_APPROVE: "Started With a Part of the Team", AuditAction.PAYOUT_STALE_ALERT: "Late Payout Alert",
    AuditAction.SERVICE_DISABLED: "Service Turned Off", AuditAction.SERVICE_ENABLED: "Service Turned On", AuditAction.SLA_ALERT_SENT: "Late Order Alert",
    AuditAction.USER_ROLE_CHANGE: "Role Changed",
}.items()}
# And to what: each kind of row that the app writes a line about
RESOURCE_NAMES = {
    "admin_permissions": "Permissions", "advertiser_payment": "Advertiser payout", "api_partner": "Partner", "booster_payment": "Booster payout",
    "bundle": "Bundle", "character": "Character", "customer_loyalty_tier_config": "Loyalty tier", "customer_milestone_config": "Milestone",
    "dispute": "Dispute", "flash_sale": "Flash sale", "gold_receiver": "Gold receiver", "order": "Order", "orders": "Orders",
    "payout_reminder": "Payout reminder", "raid_run": "Raid run", "referral_reward_config": "Reward for a friend", "review": "Review", "service": "Service",
    "ticket": "Ticket", "tier_config": "Advertiser tier", "transaction": "Transaction", "user": "User",
}


def action_name(action: str) -> str:
    """Also of one that nothing writes any more, and of the oldest ones, which are saved in capitals."""
    return ACTION_NAMES.get(action.lower()) or action.replace("_", " ").title()


def resource_type_name(resource_type: str | None) -> str | None:
    return resource_type and (RESOURCE_NAMES.get(resource_type) or resource_type.replace("_", " ").capitalize())


# The same in a query, so that a line is found and put in order by what the list writes of it
_ACTION_IN_WORDS = case(ACTION_NAMES, value=func.lower(AuditLog.action), else_=func.replace(AuditLog.action, "_", " "))
_RESOURCE_IN_WORDS = case(RESOURCE_NAMES, value=AuditLog.resource_type, else_=func.replace(AuditLog.resource_type, "_", " "))

SYSTEM = "System"  # who does what the app does by itself. The details of the line say why


async def log_audit_event(
    db: AsyncSession,
    action: AuditAction,
    user: Optional[User] = None,
    user_id: Optional[str] = None,
    user_name: Optional[str] = None,
    user_role: Optional[str] = None,
    resource_type: Optional[str] = None,
    resource_id: Optional[str] = None,
    resource_name: Optional[str] = None,
    details: Optional[dict] = None,
    ip_address: Optional[str] = None,
    user_agent: Optional[str] = None,
    id: Optional[UUID] = None,
) -> AuditLog:
    """
    Create an audit log entry.

    Args:
        db: Database session
        action: The action being logged
        user: User object (optional, will extract info from it)
        user_id: User ID (used if user object not provided)
        user_name: User name (used if user object not provided)
        user_role: User role (used if user object not provided)
        resource_type: Type of resource affected (e.g., "order", "user")
        resource_id: ID of the affected resource
        resource_name: Human-readable name/identifier
        details: Additional JSON details
        ip_address: Client IP address
        user_agent: Client user agent string
        id: Of the entry, if whoever writes it has to know it again (optional)

    Returns:
        Created AuditLog entry
    """
    # Extract user info from user object if provided
    if user:
        user_id = str(user.id)
        user_name = user.discord_username
        user_role = user.role.value if user.role else None
    elif user_id is None:
        user_name = user_name or SYSTEM

    audit_entry = AuditLog(
        id=id,
        user_id=user_id,
        user_name=user_name,
        user_role=user_role,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        resource_name=resource_name,
        details=details or {},
        ip_address=ip_address,
        user_agent=user_agent
    )

    db.add(audit_entry)
    await db.flush()

    return audit_entry


# The columns that put the list in order, by the name that each one has in it
ORDER_OF = {
    "created_at": AuditLog.created_at, "user_name": func.lower(func.coalesce(AuditLog.user_name, SYSTEM)), "action": func.lower(_ACTION_IN_WORDS),
    "resource_name": func.lower(func.coalesce(AuditLog.resource_name, "")),
}


async def get_audit_logs(
    db: AsyncSession,
    action: Optional[str] = None,
    user_id: Optional[str] = None,
    resource_type: Optional[str] = None,
    resource_id: Optional[str] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    search: Optional[str] = None,
    sort: Optional[str] = None,
    direction: str = "asc",
    limit: int = 100,
    offset: int = 0
) -> tuple[list[AuditLog], int]:
    """
    Retrieve audit logs with filtering.

    Returns:
        Tuple of (logs, total_count)
    """
    query = select(AuditLog)
    count_query = select(func.count(AuditLog.id))

    # Apply filters
    if action:
        is_it = func.lower(AuditLog.action) == action.lower()  # the oldest ones are saved in capitals
        query = query.where(is_it)
        count_query = count_query.where(is_it)

    if user_id:
        query = query.where(AuditLog.user_id == user_id)
        count_query = count_query.where(AuditLog.user_id == user_id)

    if resource_type:
        query = query.where(AuditLog.resource_type == resource_type)
        count_query = count_query.where(AuditLog.resource_type == resource_type)

    if resource_id:
        query = query.where(AuditLog.resource_id == resource_id)
        count_query = count_query.where(AuditLog.resource_id == resource_id)

    if start_date:
        query = query.where(AuditLog.created_at >= start_date)
        count_query = count_query.where(AuditLog.created_at >= start_date)

    if end_date:  # when the last day ends
        query = query.where(AuditLog.created_at < end_date)
        count_query = count_query.where(AuditLog.created_at < end_date)

    if search:
        # The list writes "Order Cancelled" of an order_cancelled: it is found in both ways
        found = has_text(
            search, func.coalesce(AuditLog.user_name, SYSTEM), AuditLog.action, func.replace(AuditLog.action, "_", " "), _ACTION_IN_WORDS,
            AuditLog.resource_name, AuditLog.resource_type, _RESOURCE_IN_WORDS,
        )
        query = query.where(found)
        count_query = count_query.where(found)

    # Get total count
    total_result = await db.execute(count_query)
    total = total_result.scalar()

    # Get paginated results
    query = in_order(query, ORDER_OF, sort, direction, AuditLog.created_at, AuditLog.id).offset(offset).limit(limit)
    result = await db.execute(query)
    logs = result.scalars().all()

    return list(logs), total


async def get_audit_users(db: AsyncSession) -> list[tuple[UUID, str]]:
    """Everybody who is in the log, once and with the last name that they had in it."""
    people = await db.execute(
        select(AuditLog.user_id, AuditLog.user_name).distinct(AuditLog.user_id)
        .where(AuditLog.user_id.is_not(None), AuditLog.user_name.is_not(None)).order_by(AuditLog.user_id, AuditLog.created_at.desc())
    )
    return sorted(((user_id, name) for user_id, name in people), key=lambda one: one[1].lower())


async def _in_the_log(db: AsyncSession, column, name) -> list[dict[str, str]]:
    """What the log has of a column, in words and in the order of the alphabet."""
    there = await db.scalars(select(column).where(column.is_not(None)).distinct())
    return sorted(({"value": value, "label": name(value)} for value in there), key=lambda one: one["label"].lower())


async def get_audit_actions(db: AsyncSession) -> list[dict[str, str]]:
    return await _in_the_log(db, func.lower(AuditLog.action), action_name)


async def get_audit_resource_types(db: AsyncSession) -> list[dict[str, str]]:
    return await _in_the_log(db, AuditLog.resource_type, resource_type_name)


# Helper functions to log specific events
async def log_order_event(
    db: AsyncSession,
    action: AuditAction,
    order,
    user: Optional[User] = None,
    details: Optional[dict] = None,
    ip_address: Optional[str] = None
):
    """Log an order-related event."""
    return await log_audit_event(
        db=db,
        action=action,
        user=user,
        resource_type="order",
        resource_id=str(order.id),
        resource_name=order.order_number,
        details=details,
        ip_address=ip_address
    )


async def log_user_event(
    db: AsyncSession,
    action: AuditAction,
    target_user: User,
    admin_user: Optional[User] = None,
    details: Optional[dict] = None,
    ip_address: Optional[str] = None
):
    """Log a user-related event."""
    return await log_audit_event(
        db=db,
        action=action,
        user=admin_user,
        resource_type="user",
        resource_id=str(target_user.id),
        resource_name=target_user.discord_username,
        details=details,
        ip_address=ip_address
    )


# What the Audit Log calls each movement that an admin writes down.
_MOVEMENTS = {
    TransactionType.PAYMENT: AuditAction.PAYMENT_RECEIVED, TransactionType.REFUND: AuditAction.REFUND_ISSUED,
    TransactionType.PAYOUT: AuditAction.PAYOUT_MADE,
}


async def log_transaction_event(
    db: AsyncSession, transaction: Transaction, order: Order, admin: User, source: str, *, without_code: bool = False, kept: int = 0,
    booster: User | None = None,
) -> AuditLog:
    """A payment, a refund or a payout by hand: who wrote it down, from where ("web" or "discord"), and if its gold came without
    a payment code. `kept`: what its advertiser kept of the order with it. `booster`: whom a payout pays, if the order does not say it."""
    await db.flush()  # it has its id then
    return await log_audit_event(
        db=db,
        action=_MOVEMENTS[transaction.type],
        user=admin,
        resource_type="transaction",
        resource_id=str(transaction.id),
        resource_name=f"{order.order_number} - {transaction.gold_amount}g",
        details={
            "source": source, "gold_amount": transaction.gold_amount, **({"without_code": True} if without_code else {}),
            **({"kept_by_advertiser": kept} if kept else {}), **({"booster_name": booster.discord_username} if booster else {}),
        },
    )
