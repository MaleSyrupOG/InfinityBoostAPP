"""API endpoints for audit logs and webhooks management."""

import logging
import re
from urllib.parse import urlparse
from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel, ConfigDict, HttpUrl, field_validator
from typing import Optional
from datetime import datetime, timezone
from uuid import UUID
import csv
import io

from app.database import get_db
from app.errors import validate_enum
from app.middleware import rate_limit_admin_mutations
from app.models.user import User
from app.models.audit import AuditAction, AuditLog, WebhookEventType, Webhook, WebhookDeliveryStatus
from app.services.auth import get_admin_user
from app.permissions import require_permission, VIEW_AUDIT_LOGS
from app.services.audit_service import get_audit_logs, log_audit_event
from app.services import webhook_service

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/admin",
    tags=["Admin - Audit & Webhooks"],
    dependencies=[Depends(rate_limit_admin_mutations)],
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


# Patterns that indicate internal/private hostnames or IP addresses.
# Used by WebhookCreate and WebhookUpdate to prevent SSRF.
_PRIVATE_IP_PATTERNS = [
    re.compile(r"^127\."),               # 127.0.0.0/8 loopback
    re.compile(r"^10\."),                # 10.0.0.0/8 private
    re.compile(r"^172\.(1[6-9]|2\d|3[01])\."),  # 172.16.0.0/12 private
    re.compile(r"^192\.168\."),          # 192.168.0.0/16 private
    re.compile(r"^169\.254\."),          # 169.254.0.0/16 link-local
    re.compile(r"^0\."),                 # 0.0.0.0/8
    re.compile(r"^\[?::1\]?$"),          # IPv6 loopback
    re.compile(r"^\[?fe80:"),            # IPv6 link-local
    re.compile(r"^\[?fc"),               # IPv6 unique-local (fc00::/7)
    re.compile(r"^\[?fd"),               # IPv6 unique-local (fc00::/7)
]
_BLOCKED_HOSTNAMES = frozenset({
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "metadata.internal",
})
_BLOCKED_HOSTNAME_SUFFIXES = (
    ".internal",
    ".local",
    ".localhost",
)


def _validate_webhook_url(url: str) -> str:
    """Validate a webhook URL is HTTPS and does not point to internal addresses."""
    parsed = urlparse(url)

    if parsed.scheme != "https":
        raise ValueError("Webhook URL must use HTTPS")

    hostname = (parsed.hostname or "").lower()
    if not hostname:
        raise ValueError("Webhook URL must contain a valid hostname")

    # Block known internal hostnames
    if hostname in _BLOCKED_HOSTNAMES:
        raise ValueError("Webhook URL must not point to internal hosts")

    # Block internal hostname suffixes
    if any(hostname.endswith(suffix) for suffix in _BLOCKED_HOSTNAME_SUFFIXES):
        raise ValueError("Webhook URL must not point to internal hosts")

    # Block private/loopback IP addresses embedded in the hostname
    for pattern in _PRIVATE_IP_PATTERNS:
        if pattern.search(hostname):
            raise ValueError("Webhook URL must not point to private or loopback IP addresses")

    return url


class WebhookCreate(BaseModel):
    model_config = ConfigDict(strict=True)

    name: str
    url: str
    events: list[str]
    secret: Optional[str] = None
    description: Optional[str] = None

    @field_validator("url")
    @classmethod
    def validate_url_not_internal(cls, v: str) -> str:
        return _validate_webhook_url(v)


class WebhookUpdate(BaseModel):
    model_config = ConfigDict(strict=True)

    name: Optional[str] = None
    url: Optional[str] = None
    events: Optional[list[str]] = None
    secret: Optional[str] = None
    description: Optional[str] = None
    is_active: Optional[bool] = None

    @field_validator("url")
    @classmethod
    def validate_url_not_internal(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        return _validate_webhook_url(v)


class WebhookResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    url: str
    events: list[str]
    is_active: bool
    description: Optional[str]
    created_at: datetime
    updated_at: datetime
    last_triggered_at: Optional[datetime]
    last_success_at: Optional[datetime]
    last_failure_at: Optional[datetime]
    failure_count: int


class WebhookDeliveryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    webhook_id: str
    event_type: str
    payload: dict
    status: str
    response_status: Optional[int]
    error_message: Optional[str]
    attempt_count: int
    created_at: datetime
    delivered_at: Optional[datetime]


class BulkImportResult(BaseModel):
    total_rows: int
    successful: int
    failed: int
    errors: list[dict]


# ==================== Audit Log Endpoints ====================

@router.get("/audit-logs", response_model=dict)
async def list_audit_logs(
    action: Optional[str] = None,
    user_id: Optional[str] = None,
    resource_type: Optional[str] = None,
    resource_id: Optional[str] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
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
    - start_date/end_date: Filter by date range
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


# ==================== Webhook Endpoints ====================

@router.get("/webhooks", response_model=list[WebhookResponse])
async def list_webhooks(
    active_only: bool = False,
    admin: User = require_permission(VIEW_AUDIT_LOGS),
    db: AsyncSession = Depends(get_db)
):
    """List all webhook configurations."""
    webhooks = await webhook_service.get_webhooks(db, active_only=active_only)

    return [
        WebhookResponse(
            id=str(w.id),
            name=w.name,
            url=w.url,
            events=w.events or [],
            is_active=w.is_active,
            description=w.description,
            created_at=w.created_at,
            updated_at=w.updated_at,
            last_triggered_at=w.last_triggered_at,
            last_success_at=w.last_success_at,
            last_failure_at=w.last_failure_at,
            failure_count=w.failure_count
        )
        for w in webhooks
    ]


@router.post("/webhooks", response_model=WebhookResponse)
async def create_webhook(
    data: WebhookCreate,
    admin: User = require_permission(VIEW_AUDIT_LOGS),
    db: AsyncSession = Depends(get_db)
):
    """Create a new webhook configuration."""
    # Validate event types
    valid_events = [e.value for e in WebhookEventType]
    for event in data.events:
        if event not in valid_events:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid event type: {event}. Valid types: {valid_events}"
            )

    webhook = await webhook_service.create_webhook(
        db=db,
        name=data.name,
        url=data.url,
        events=data.events,
        secret=data.secret,
        description=data.description,
        created_by=str(admin.id)
    )

    # Log the action
    await log_audit_event(
        db=db,
        action=AuditAction.WEBHOOK_CREATED,
        user=admin,
        resource_type="webhook",
        resource_id=str(webhook.id),
        resource_name=webhook.name,
        details={"url": webhook.url, "events": webhook.events}
    )

    return WebhookResponse(
        id=str(webhook.id),
        name=webhook.name,
        url=webhook.url,
        events=webhook.events or [],
        is_active=webhook.is_active,
        description=webhook.description,
        created_at=webhook.created_at,
        updated_at=webhook.updated_at,
        last_triggered_at=webhook.last_triggered_at,
        last_success_at=webhook.last_success_at,
        last_failure_at=webhook.last_failure_at,
        failure_count=webhook.failure_count
    )


@router.get("/webhooks/event-types")
async def get_webhook_event_types(
    admin: User = require_permission(VIEW_AUDIT_LOGS)
):
    """Get all available webhook event types."""
    return {
        "event_types": [
            {"value": e.value, "label": e.value.replace(".", " - ").replace("_", " ").title()}
            for e in WebhookEventType
        ]
    }


@router.get("/webhooks/{webhook_id}", response_model=WebhookResponse)
async def get_webhook(
    webhook_id: UUID,
    admin: User = require_permission(VIEW_AUDIT_LOGS),
    db: AsyncSession = Depends(get_db)
):
    """Get a specific webhook configuration."""
    webhook = await webhook_service.get_webhook_by_id(db, str(webhook_id))
    if not webhook:
        raise HTTPException(status_code=404, detail="Webhook not found")

    return WebhookResponse(
        id=str(webhook.id),
        name=webhook.name,
        url=webhook.url,
        events=webhook.events or [],
        is_active=webhook.is_active,
        description=webhook.description,
        created_at=webhook.created_at,
        updated_at=webhook.updated_at,
        last_triggered_at=webhook.last_triggered_at,
        last_success_at=webhook.last_success_at,
        last_failure_at=webhook.last_failure_at,
        failure_count=webhook.failure_count
    )


@router.patch("/webhooks/{webhook_id}", response_model=WebhookResponse)
async def update_webhook(
    webhook_id: UUID,
    data: WebhookUpdate,
    admin: User = require_permission(VIEW_AUDIT_LOGS),
    db: AsyncSession = Depends(get_db)
):
    """Update a webhook configuration."""
    # Validate event types if provided
    if data.events:
        valid_events = [e.value for e in WebhookEventType]
        for event in data.events:
            if event not in valid_events:
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid event type: {event}"
                )

    update_data = data.model_dump(exclude_unset=True)
    webhook = await webhook_service.update_webhook(db, str(webhook_id), **update_data)

    if not webhook:
        raise HTTPException(status_code=404, detail="Webhook not found")

    return WebhookResponse(
        id=str(webhook.id),
        name=webhook.name,
        url=webhook.url,
        events=webhook.events or [],
        is_active=webhook.is_active,
        description=webhook.description,
        created_at=webhook.created_at,
        updated_at=webhook.updated_at,
        last_triggered_at=webhook.last_triggered_at,
        last_success_at=webhook.last_success_at,
        last_failure_at=webhook.last_failure_at,
        failure_count=webhook.failure_count
    )


@router.delete("/webhooks/{webhook_id}")
async def delete_webhook(
    webhook_id: UUID,
    admin: User = require_permission(VIEW_AUDIT_LOGS),
    db: AsyncSession = Depends(get_db)
):
    """Delete a webhook configuration."""
    webhook = await webhook_service.get_webhook_by_id(db, str(webhook_id))
    if not webhook:
        raise HTTPException(status_code=404, detail="Webhook not found")

    webhook_name = webhook.name
    success = await webhook_service.delete_webhook(db, str(webhook_id))

    if success:
        # Log the action
        await log_audit_event(
            db=db,
            action=AuditAction.WEBHOOK_DELETED,
            user=admin,
            resource_type="webhook",
            resource_id=str(webhook_id),
            resource_name=webhook_name
        )

    return {"success": success, "message": f"Webhook '{webhook_name}' deleted"}


@router.get("/webhooks/{webhook_id}/deliveries", response_model=dict)
async def get_webhook_deliveries(
    webhook_id: UUID,
    status: Optional[str] = None,
    limit: int = Query(default=50, le=100),
    offset: int = Query(default=0, ge=0),
    admin: User = require_permission(VIEW_AUDIT_LOGS),
    db: AsyncSession = Depends(get_db)
):
    """Get delivery logs for a specific webhook."""
    status_enum = None
    if status:
        status_enum = validate_enum(status, WebhookDeliveryStatus, "status")

    deliveries, total = await webhook_service.get_webhook_deliveries(
        db=db,
        webhook_id=str(webhook_id),
        status=status_enum,
        limit=limit,
        offset=offset
    )

    return {
        "deliveries": [
            WebhookDeliveryResponse(
                id=str(d.id),
                webhook_id=str(d.webhook_id),
                event_type=d.event_type,
                payload=d.payload,
                status=d.status.value,
                response_status=d.response_status,
                error_message=d.error_message,
                attempt_count=d.attempt_count,
                created_at=d.created_at,
                delivered_at=d.delivered_at
            )
            for d in deliveries
        ],
        "total": total,
        "limit": limit,
        "offset": offset
    }


@router.post("/webhooks/{webhook_id}/test")
async def test_webhook(
    webhook_id: UUID,
    admin: User = require_permission(VIEW_AUDIT_LOGS),
    db: AsyncSession = Depends(get_db)
):
    """Send a test event to a webhook."""
    webhook = await webhook_service.get_webhook_by_id(db, str(webhook_id))
    if not webhook:
        raise HTTPException(status_code=404, detail="Webhook not found")

    # Create test payload
    test_payload = {
        "test": True,
        "message": "This is a test webhook from Infinity Boost",
        "timestamp": datetime.now(timezone.utc).isoformat()
    }

    # Create delivery record
    from app.models.audit import WebhookDelivery, WebhookDeliveryStatus
    delivery = WebhookDelivery(
        webhook_id=webhook.id,
        event_type="test",
        payload=test_payload,
        status=WebhookDeliveryStatus.PENDING
    )
    db.add(delivery)
    await db.commit()
    await db.refresh(delivery)

    # Attempt delivery
    success = await webhook_service.deliver_webhook(db, delivery, webhook)

    return {
        "success": success,
        "delivery_id": str(delivery.id),
        "status": delivery.status.value,
        "response_status": delivery.response_status,
        "error_message": delivery.error_message
    }


# ==================== Bulk Import Endpoint ====================

@router.post("/bulk-import/orders", response_model=BulkImportResult)
async def bulk_import_orders(
    file: UploadFile = File(...),
    admin: User = require_permission(VIEW_AUDIT_LOGS),
    db: AsyncSession = Depends(get_db)
):
    """
    Bulk import orders from a CSV file.

    Expected CSV columns:
    - service_name (required): Name of the service
    - character_name (required): Character name
    - character_realm (required): Character realm
    - region (required): eu, us, kr, or tw
    - customer_discord_id (optional): Discord ID of customer
    - notes (optional): Order notes
    - total_gold (optional): Override price in gold
    """
    if not file.filename.endswith('.csv'):
        raise HTTPException(status_code=400, detail="File must be a CSV")

    # Read file content in chunks with a 10 MB hard limit
    max_size = 10 * 1024 * 1024  # 10 MB
    chunk_size = 1024 * 1024     # 1 MB
    chunks: list[bytes] = []
    total_read = 0
    while True:
        chunk = await file.read(chunk_size)
        if not chunk:
            break
        total_read += len(chunk)
        if total_read > max_size:
            raise HTTPException(
                status_code=413,
                detail=f"File exceeds maximum allowed size of {max_size // (1024 * 1024)} MB",
            )
        chunks.append(chunk)
    content = b"".join(chunks)

    try:
        decoded = content.decode('utf-8')
    except UnicodeDecodeError:
        decoded = content.decode('latin-1')

    reader = csv.DictReader(io.StringIO(decoded))

    from app.models.order import Order, OrderStatus, Region
    from app.models.service import Service
    from app.models.user import User
    from sqlalchemy import select
    import uuid as uuid_module

    results = {
        "total_rows": 0,
        "successful": 0,
        "failed": 0,
        "errors": []
    }

    # Get services lookup
    services_result = await db.execute(select(Service).where(Service.is_active == True))
    services = {s.name.lower(): s for s in services_result.scalars().all()}

    for row_num, row in enumerate(reader, start=2):  # Start at 2 (header is row 1)
        results["total_rows"] += 1

        try:
            # Validate required fields
            service_name = row.get('service_name', '').strip()
            character_name = row.get('character_name', '').strip()
            character_realm = row.get('character_realm', '').strip()
            region_str = row.get('region', '').strip().lower()

            if not all([service_name, character_name, character_realm, region_str]):
                raise ValueError("Missing required fields: service_name, character_name, character_realm, region")

            # Validate region
            try:
                region = Region(region_str)
            except ValueError:
                raise ValueError(f"Invalid region: {region_str}. Must be: eu, us, kr, or tw")

            # Find service
            service = services.get(service_name.lower())
            if not service:
                raise ValueError(f"Service not found: {service_name}")

            # Get price based on region
            price_map = {
                Region.EU: service.price_eu,
                Region.US: service.price_us,
                Region.KR: service.price_kr,
                Region.TW: service.price_tw
            }
            total_gold = int(row.get('total_gold', 0)) or price_map.get(region, service.price_eu)

            # Look up customer if discord_id provided
            customer_id = None
            customer_discord_id = row.get('customer_discord_id', '').strip()
            if customer_discord_id:
                user_result = await db.execute(
                    select(User).where(User.discord_id == customer_discord_id)
                )
                customer = user_result.scalar_one_or_none()
                if customer:
                    customer_id = customer.id

            # Generate order number
            from sqlalchemy import func
            count_result = await db.execute(select(func.count(Order.id)))
            order_count = count_result.scalar() or 0
            order_number = f"WOW-{order_count + 1:04d}"

            # Create order
            order = Order(
                order_number=order_number,
                service_id=service.id,
                service_name=service.name,
                customer_id=customer_id,
                customer_discord_id=customer_discord_id or None,
                customer_name=row.get('customer_name', 'Imported'),
                character_name=character_name,
                character_realm=character_realm,
                region=region,
                total_gold=total_gold,
                gold_paid=0,
                status=OrderStatus.PENDING,
                notes=row.get('notes', 'Bulk imported')
            )

            db.add(order)
            await db.flush()  # Get the order ID without committing

            results["successful"] += 1

        except (ValueError, KeyError, TypeError) as e:
            results["failed"] += 1
            results["errors"].append({
                "row": row_num,
                "error": str(e),
                "data": dict(row)
            })
            logger.warning("Bulk import row %d failed: %s", row_num, e)

    # Commit all successful orders
    if results["successful"] > 0:
        await db.commit()

        # Log the bulk import
        await log_audit_event(
            db=db,
            action=AuditAction.BULK_IMPORT,
            user=admin,
            resource_type="orders",
            details={
                "filename": file.filename,
                "total_rows": results["total_rows"],
                "successful": results["successful"],
                "failed": results["failed"]
            }
        )

    return BulkImportResult(**results)


@router.get("/bulk-import/template")
async def get_import_template(
    admin: User = require_permission(VIEW_AUDIT_LOGS)
):
    """Get CSV template for bulk order import."""
    return {
        "columns": [
            {"name": "service_name", "required": True, "description": "Name of the service (must match exactly)"},
            {"name": "character_name", "required": True, "description": "Character name"},
            {"name": "character_realm", "required": True, "description": "Character realm/server"},
            {"name": "region", "required": True, "description": "Region: eu, us, kr, or tw"},
            {"name": "customer_discord_id", "required": False, "description": "Customer's Discord ID"},
            {"name": "customer_name", "required": False, "description": "Customer display name"},
            {"name": "notes", "required": False, "description": "Additional order notes"},
            {"name": "total_gold", "required": False, "description": "Override price (uses service price if empty)"}
        ],
        "example": "service_name,character_name,character_realm,region,customer_discord_id,customer_name,notes,total_gold\nMythic+ 10 Key,Thrall,Illidan,us,123456789,JohnDoe,Rush order,200000"
    }
