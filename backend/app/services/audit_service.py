"""Audit logging service for tracking admin actions."""

from datetime import datetime
from typing import Optional, Any
from uuid import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import func, select

from app.list_pages import has_text, in_order
from app.models.audit import AuditLog, AuditAction
from app.models.order import Order
from app.models.transaction import Transaction, TransactionType
from app.models.user import User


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
    user_agent: Optional[str] = None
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

    Returns:
        Created AuditLog entry
    """
    # Extract user info from user object if provided
    if user:
        user_id = str(user.id)
        user_name = user.discord_username
        user_role = user.role.value if user.role else None

    audit_entry = AuditLog(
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
    "created_at": AuditLog.created_at, "user_name": func.lower(func.coalesce(AuditLog.user_name, "System")), "action": AuditLog.action,
    "resource_name": func.lower(func.coalesce(AuditLog.resource_name, "")),
}


async def get_audit_logs(
    db: AsyncSession,
    action = None,  # AuditAction or str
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
        query = query.where(AuditLog.action == action)
        count_query = count_query.where(AuditLog.action == action)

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
        # The list writes "order cancelled" of an order_cancelled: it is found in both ways
        found = has_text(search, AuditLog.user_name, AuditLog.action, func.replace(AuditLog.action, "_", " "), AuditLog.resource_name, AuditLog.resource_type)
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
