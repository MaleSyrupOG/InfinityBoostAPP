"""API endpoints for the audit log and the import of orders."""

import asyncio
import logging
import re
from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel, ConfigDict
from typing import Literal, Optional
from datetime import datetime

from app.database import get_db
from app.list_pages import Direction, Search
from app.models.user import User
from app.models.audit import AuditAction
from app.models.order import Order
from app.own_days import FirstDay, LastDay
from app.permissions import require_permission, MANAGE_ORDERS, VIEW_AUDIT_LOGS
from app.routers.orders._helpers import announce_imported_orders
from app.services import audit_service
from app.services.audit_service import ORDER_OF, action_name, get_audit_logs, get_audit_users, log_audit_event, resource_type_name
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
    action_name: str  # in words
    resource_type: Optional[str]
    resource_type_name: Optional[str]  # the same. resource_name says which one it is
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
    logs, total = await get_audit_logs(
        db=db,
        action=action,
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
    # Some lines have the id of their order and others its number: with the number that they write, all of them can open it
    numbers = {number for log in logs for number in re.findall(r"[A-Z]+-[0-9A-Z]+", log.resource_name or "")}
    named = await db.execute(select(Order.order_number, Order.id).where(Order.order_number.in_(numbers)))

    return {
        "orders": {number: str(order_id) for number, order_id in named},
        "logs": [
            AuditLogResponse(
                id=str(log.id),
                user_id=str(log.user_id) if log.user_id else None,
                user_name=log.user_name,
                user_role=log.user_role,
                action=log.action,
                action_name=action_name(log.action),
                resource_type=log.resource_type,
                resource_type_name=resource_type_name(log.resource_type),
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
    admin: User = require_permission(VIEW_AUDIT_LOGS),
    db: AsyncSession = Depends(get_db)
):
    """The actions that the log has, for its filter."""
    return {"actions": await audit_service.get_audit_actions(db)}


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
    """What the lines of the log are about, for its filter."""
    return {"resource_types": await audit_service.get_audit_resource_types(db)}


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
