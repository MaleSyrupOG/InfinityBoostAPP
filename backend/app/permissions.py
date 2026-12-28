"""Admin permission constants and FastAPI dependency for granular access control.

Permissions are stored as a JSONB array on User.admin_permissions.
The wildcard ``"*"`` grants all permissions (superadmin).
``None`` or ``[]`` means no admin access beyond basic dashboard view.
"""

from __future__ import annotations

import logging
from fastapi import Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.auth import discord_account, get_admin_user, has_role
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

SUPERADMIN = "*"


# ---------------------------------------------------------------------------
# FastAPI dependency
# ---------------------------------------------------------------------------

def has_permission(user: User, permission: str) -> bool:
    """Is this account an admin with *permission*?"""
    granted = user.admin_permissions or []
    return has_role(user, "admin") and (SUPERADMIN in granted or permission in granted)


async def discord_admin(db: AsyncSession, discord_id: str, permission: str) -> User:
    """The admin who uses a command or a button of the bot that needs *permission* on the web. It is their account that
    says it: the role of Discord knows nothing of permissions."""
    admin = await discord_account(db, discord_id)
    if admin.is_banned:
        raise HTTPException(403, "Your account has been suspended")
    if not has_permission(admin, permission):
        what = permission.replace("_", " ").lower()
        raise HTTPException(403, f"Your admin account has no permission to {what}" if has_role(admin, "admin")
                            else f"Only an admin with permission to {what} can do this")
    return admin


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
            "Permission denied: user %s (%s) missing %s",
            admin.discord_username, admin.id, permission,
        )
        raise HTTPException(
            status_code=403,
            detail="Insufficient permissions",
        )

    return Depends(_check)
