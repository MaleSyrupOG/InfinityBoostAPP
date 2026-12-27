"""Admin permission constants and FastAPI dependency for granular access control.

Permissions are stored as a JSONB array on User.admin_permissions.
The wildcard ``"*"`` grants all permissions (superadmin).
``None`` or ``[]`` means no admin access beyond basic dashboard view.
"""

from __future__ import annotations

import logging
from fastapi import Depends, HTTPException

from app.services.auth import get_admin_user, has_role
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
