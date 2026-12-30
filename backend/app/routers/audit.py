"""API endpoints for the audit log and the import of orders."""

import asyncio
import logging
from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel, ConfigDict
from typing import Literal, Optional
from datetime import datetime

from app.database import get_db
from app.list_pages import Direction, Search
from app.middleware import rate_limit_admin_mutations
from app.models.user import User
from app.models.audit import AuditAction, AuditLog
from app.own_days import FirstDay, LastDay
from app.services.auth import get_admin_user
from app.permissions import require_permission, MANAGE_ORDERS, VIEW_AUDIT_LOGS
from app.routers.orders._helpers import announce_imported_orders
from app.services.audit_service import ORDER_OF, get_audit_logs, get_audit_users, log_audit_event
from app.services import order_import

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/admin",
    tags=["Admin - Audit"],
)


# ==================== Schemas ====================

class AuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: Optional[str]
    user_name: Optional[str]
    user_role: Optional[str]
    action: str
    resource_type: Optional[str]
    resource_id: Optional[str]
    resource_name: Optional[str]
    details: dict
    ip_address: Optional[str]
    created_at: Optional[datetime]


class BulkImportError(BaseModel):
    row: int
    error: str


class BulkImportResult(BaseModel):
    total_rows: int
    successful: int
    failed: int
    errors: list[BulkImportError]


# ==================== Audit Log Endpoints ====================

@router.get("/audit-logs", response_model=dict)
async def list_audit_logs(
    action: Optional[str] = None,
    user_id: Optional[str] = None,
    resource_type: Optional[str] = None,
    resource_id: Optional[str] = None,
    start_date: Optional[FirstDay] = None,
    end_date: Optional[LastDay] = None,
    search: Search = None,
    sort: Optional[Literal[tuple(ORDER_OF)]] = None,
    direction: Direction = "asc",
    limit: int = Query(default=50, le=200),
    offset: int = Query(default=0, ge=0),
    admin: User = require_permission(VIEW_AUDIT_LOGS),
    db: AsyncSession = Depends(get_db)
):
    """
    Get audit logs with filtering.

    Filters:
    - action: Filter by action type (e.g., "order_created", "payment_received")
    - user_id: Filter by user who performed the action
    - resource_type: Filter by resource type (e.g., "order", "user", "service")
    - resource_id: Filter by specific resource ID
    - start_date/end_date: the first day and the last one, or when they begin and end
    """
    # Pass action as string — column is now varchar, not enum
    action_filter = None
    if action:
        try:
            action_filter = AuditAction(action)
        except ValueError:
            action_filter = action  # Accept raw string for legacy UPPERCASE values

    logs, total = await get_audit_logs(
        db=db,
        action=action_filter,
        user_id=user_id,
        resource_type=resource_type,
        resource_id=resource_id,
        start_date=start_date,
        end_date=end_date,
        search=search,
        sort=sort,
        direction=direction,
        limit=limit,
        offset=offset
    )

    return {
        "logs": [
            AuditLogResponse(
                id=str(log.id),
                user_id=str(log.user_id) if log.user_id else None,
                user_name=log.user_name,
                user_role=log.user_role,
                action=log.action.value if hasattr(log.action, 'value') else str(log.action),
                resource_type=log.resource_type,
                resource_id=log.resource_id,
                resource_name=log.resource_name,
                details=log.details or {},
                ip_address=log.ip_address,
                created_at=log.created_at
            )
            for log in logs
        ],
        "total": total,
        "limit": limit,
        "offset": offset
    }


@router.get("/audit-logs/actions")
async def get_audit_actions(
    admin: User = require_permission(VIEW_AUDIT_LOGS)
):
    """Get all available audit action types."""
    return {
        "actions": [
            {"value": action.value, "label": action.value.replace("_", " ").title()}
            for action in AuditAction
        ]
    }


@router.get("/audit-logs/users")
async def list_audit_users(
    admin: User = require_permission(VIEW_AUDIT_LOGS),
    db: AsyncSession = Depends(get_db)
):
    """Everybody who has done something, for the filter of the log: the page that comes only has some of them."""
    return {"users": [{"id": str(user_id), "name": name} for user_id, name in await get_audit_users(db)]}


@router.get("/audit-logs/resource-types")
async def get_resource_types(
    admin: User = require_permission(VIEW_AUDIT_LOGS),
    db: AsyncSession = Depends(get_db)
):
    """Get all resource types that have audit entries."""
    from sqlalchemy import select, distinct

    result = await db.execute(
        select(distinct(AuditLog.resource_type)).where(AuditLog.resource_type.isnot(None))
    )
    types = [row[0] for row in result.fetchall()]

    return {"resource_types": types}


# ==================== Bulk Import Endpoint ====================

@router.post("/bulk-import/orders", response_model=BulkImportResult)
async def bulk_import_orders(
    file: UploadFile = File(...),
    admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db)
):
    """
    Create orders from a CSV file, one per row. They wait for their payment like any other order.

    The columns are the ones of GET /bulk-import/template. A row that is wrong is
    reported and the others are created.
    """
    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="File must be a CSV")

    max_size = order_import.MAX_MB * 1024 * 1024
    content = await file.read(max_size + 1)
    if len(content) > max_size:
        raise HTTPException(
            status_code=413,
            detail=(
                f"Nothing was imported. A file can have {order_import.MAX_MB} MB at most: split it into several files"
            ),
        )

    try:
        # In a thread: nobody else would be answered while the file is read.
        rows = await asyncio.to_thread(order_import.read_rows, content)
    except order_import.ImportFileError as problem:
        raise HTTPException(status_code=400, detail=str(problem))

    created, errors = await order_import.import_orders(db, rows, admin)

    if created:
        await log_audit_event(
            db=db,
            action=AuditAction.BULK_IMPORT,
            user=admin,
            resource_type="orders",
            details={
                "filename": file.filename,
                "total_rows": len(rows),
                "successful": created,
                "failed": len(errors)
            }
        )
        await db.commit()
        await announce_imported_orders(created)

    return BulkImportResult(total_rows=len(rows), successful=created, failed=len(errors), errors=errors)


@router.get("/bulk-import/template")
async def get_import_template(
    admin: User = require_permission(MANAGE_ORDERS)
):
    """Get CSV template for bulk order import."""
    return {
        "columns": order_import.COLUMNS,
        "example": order_import.EXAMPLE,
        "max_rows": order_import.MAX_ROWS,
        "max_mb": order_import.MAX_MB,
    }
