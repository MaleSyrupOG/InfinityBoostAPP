"""Shared helpers for admin sub-modules."""

from datetime import datetime
from types import SimpleNamespace

from fastapi import HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.middleware import whose_address
from app.models.audit import AuditAction
from app.models.user import User
from app.services.audit_service import log_audit_event


def refuse_if_changed(row, read_at: datetime, name: str) -> None:
    """Two admins can have the same settings open. The second one does not save over what they did not read.

    Lock the row before: whoever saves at the same time is seen here.
    """
    if row.updated_at != read_at:
        raise HTTPException(409, f"Somebody changed {name} after you opened it. Load what is saved now, and then change it")


def as_changed(rows: list, row, values: dict) -> list:
    """The rows of some settings as this change leaves them, to look at what it does before it is saved."""
    return [SimpleNamespace(**{
        **{column.key: getattr(one, column.key) for column in one.__table__.columns}, **(values if one is row else {}),
    }) for one in rows]


async def save_settings(
    db: AsyncSession, row, values: dict, *, admin: User, request: Request, resource_type: str, name: str, about: dict,
) -> None:
    """Give a row of settings its new values, and write down who changed what. The caller owns the commit."""
    changes = {
        field: {"before": getattr(row, field), "after": value}
        for field, value in values.items() if getattr(row, field) != value
    }
    if not changes:
        return
    for field, change in changes.items():
        setattr(row, field, change["after"])
    await log_audit_event(
        db=db, action=AuditAction.ADMIN_SETTING_CHANGED, user=admin,
        resource_type=resource_type, resource_id=str(row.id), resource_name=name,
        details={**about, "changes": changes}, ip_address=whose_address(request),
    )
