from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Depends, Request, Response, Query, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import RedirectResponse
from contextlib import asynccontextmanager
from pathlib import Path
import mimetypes
import time
import logging
import asyncio
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import select, cast, or_, String
from sqlalchemy.orm import selectinload
from sqlalchemy import text

from app.config import get_settings
from app.logging_config import PIIRedactionFilter, setup_logging
from app.errors import register_exception_handlers
from app.middleware import BoundedRateLimiter, BoundedLoginTracker, _extract_client_ip
from app.metrics import REQUEST_COUNT, REQUEST_DURATION, ACTIVE_CONNECTIONS, generate_latest, CONTENT_TYPE_LATEST

settings = get_settings()

# Register MIME types missing from slim Python images
mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("image/avif", ".avif")

# Ensure directories exist
UPLOAD_DIR = Path("/app/uploads")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
(UPLOAD_DIR / "services").mkdir(parents=True, exist_ok=True)
(UPLOAD_DIR / "disputes").mkdir(parents=True, exist_ok=True)
LOGS_DIR = Path("/app/logs")
LOGS_DIR.mkdir(parents=True, exist_ok=True)

# Configure centralized logging with PII redaction (replaces logging.basicConfig)
setup_logging(debug=settings.debug)
audit_logger = logging.getLogger("audit")
audit_logger.setLevel(logging.INFO)

# Create rotating file handler for audit logs (50MB, 5 backups)
audit_log_path = LOGS_DIR / "audit.log"
from logging.handlers import RotatingFileHandler
audit_handler = RotatingFileHandler(audit_log_path, maxBytes=50 * 1024 * 1024, backupCount=5)
audit_handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
audit_handler.addFilter(PIIRedactionFilter())
audit_logger.addHandler(audit_handler)
import os
os.chmod(audit_log_path, 0o600)

logger = logging.getLogger("app")

# Uptime tracking for health endpoint
_start_time = time.monotonic()

from app.routers import auth_router, services_router, orders_router, admin_router, bot_router, transactions_router, notifications_router
from app.routers.games import router as games_router
from app.routers.customer import router as customer_router
from app.routers.booster_applications import router as booster_applications_router
from app.routers.advertiser_applications import router as advertiser_applications_router
from app.routers.customer_experience import router as customer_experience_router
from app.routers.marketing import router as marketing_router
from app.routers.analytics import router as analytics_router
from app.routers.operations import router as operations_router
from app.routers.audit import router as audit_router
from app.routers.push import router as push_router
from app.routers.booster_payments import router as booster_payments_router
from app.routers.advertiser import router as advertiser_router
from app.routers.advertiser_payments import router as advertiser_payments_router
from app.routers.config import router as config_router
from app.routers.bot_characters import router as bot_characters_router
from app.routers.seo import router as seo_router
from app.routers.partner import router as partner_router, admin_router as partner_admin_router
from app.websocket import manager
from app.services.auth import decode_token, get_current_user
from app.models.user import User


# Security headers middleware
class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        # Prevent clickjacking
        response.headers["X-Frame-Options"] = "DENY"
        # Prevent MIME type sniffing
        response.headers["X-Content-Type-Options"] = "nosniff"
        # Referrer policy
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        # Permissions policy
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        # HSTS header for HTTPS enforcement (browsers will remember to use HTTPS)
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        # Content Security Policy - primary XSS defense
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob: https://cdn.discordapp.com https://api.infinityboost.me; "
            "connect-src 'self' https://discord.com https://*.infinityboost.me wss://*.infinityboost.me; "
            "font-src 'self'; "
            "frame-ancestors 'none'; "
            "base-uri 'self'; "
            "form-action 'self'"
        )
        # Cross-origin isolation headers
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        # Allow cross-origin loading for uploaded assets (frontend is on a different origin)
        if request.url.path.startswith("/uploads/"):
            response.headers["Cross-Origin-Resource-Policy"] = "cross-origin"
        else:
            response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        return response


# Cache control middleware for Cloudflare edge caching
class CacheControlMiddleware(BaseHTTPMiddleware):
    # Match the public root exactly. A prefix of "/" would cache every new route,
    # including collection URLs such as /booster-payments without a trailing slash.
    PUBLIC_ROUTES = {"/": 3600, "/health": 60}
    PUBLIC_ASSETS = ("/uploads/services/", "/uploads/games/", "/uploads/bundles/")

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        if request.method != "GET":
            response.headers["Cache-Control"] = "no-store"
            return response

        path = request.url.path
        max_age = self.PUBLIC_ROUTES.get(path) if not request.url.query else None
        if path.startswith(self.PUBLIC_ASSETS):
            max_age = 86400
        if (
            max_age is None or response.status_code != 200
            or "authorization" in request.headers or "x-bot-key" in request.headers
            or "set-cookie" in response.headers or "cache-control" in response.headers
        ):
            response.headers["Cache-Control"] = "private, no-cache, no-store, must-revalidate"
            response.headers["Pragma"] = "no-cache"
            return response

        response.headers["Cache-Control"] = (
            f"public, s-maxage={max_age}, max-age={max_age // 2}, stale-while-revalidate={max_age}"
        )
        response.headers.add_vary_header("Accept-Encoding")
        return response


# HTTPS enforcement middleware (for production behind reverse proxy)
_INTERNAL_HOSTS = frozenset({"localhost", "127.0.0.1", "backend", "0.0.0.0"})


class HTTPSRedirectMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        from app.middleware import _is_trusted_proxy

        # Only trust X-Forwarded-Proto when the direct peer is a known proxy.
        # External clients can set this header to spoof the protocol, so we
        # fall back to the connection scheme when the peer is untrusted.
        peer_ip = request.client.host if request.client else "unknown"
        if _is_trusted_proxy(peer_ip):
            forwarded_proto = request.headers.get("X-Forwarded-Proto", "http")
        else:
            forwarded_proto = request.url.scheme

        # Only enforce in production (when not debug mode and not localhost)
        settings = get_settings()
        if not settings.debug and forwarded_proto == "http":
            host = request.headers.get("Host", "")
            if host.split(":")[0] not in _INTERNAL_HOSTS:
                url = request.url.replace(scheme="https")
                return RedirectResponse(url=str(url), status_code=301)

        return await call_next(request)


# Request logging/auditing middleware
class AuditLogMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        # Get client info (only trust X-Forwarded-For from known proxies)
        client_ip = _extract_client_ip(request)

        # Get user from Authorization header (if present)
        user_id = "anonymous"
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            try:
                from app.services.auth import decode_token
                token = auth_header.replace("Bearer ", "")
                payload = decode_token(token)
                user_id = payload.get("sub", "unknown")
            except Exception:
                user_id = "invalid_token"

        # Log request
        start_time = time.time()

        response = await call_next(request)

        # Calculate duration
        duration = time.time() - start_time

        # Log sensitive endpoints
        sensitive_paths = ["/auth/", "/admin/", "/bot/", "/transactions"]
        path = request.url.path

        if any(sensitive in path for sensitive in sensitive_paths):
            audit_logger.info(
                f"[AUDIT] {request.method} {path} | "
                f"User: {user_id} | IP: {client_ip} | "
                f"Status: {response.status_code} | Duration: {duration:.3f}s"
            )

        return response


# Global login tracker instance (imported by routers/auth.py)
login_tracker = BoundedLoginTracker(max_attempts=5, lockout_minutes=15, max_entries=10_000)


async def _check_db() -> tuple[bool, str]:
    """Probe database connectivity with a timeout."""
    from app.database import async_session
    try:
        async with async_session() as session:
            await asyncio.wait_for(
                session.execute(text("SELECT 1")),
                timeout=5.0,
            )
        return (True, "connected")
    except asyncio.TimeoutError:
        return (False, "timeout")
    except Exception:
        return (False, "connection_error")


async def _check_bot() -> tuple[bool, str]:
    """Probe bot process reachability."""
    try:
        async with httpx.AsyncClient() as client:
            await client.get(settings.bot_webhook_url, timeout=3.0)
        return (True, "reachable")
    except Exception:
        return (False, "unreachable")


class HealthCheckFilter(logging.Filter):
    """Suppress successful /health requests from uvicorn access logs.

    Uvicorn access log records pass request components as positional args.
    args layout: (client_addr, method, path, http_version, status_code).
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if record.args and len(record.args) >= 5:
            path = str(record.args[2])
            status = str(record.args[4])
            if "/health" in path and status == "200":
                return False
        return True


async def sla_monitoring_task():
    """Background task that periodically checks SLA status for active orders.

    Uses AuditLog-based dedup (4-hour window) instead of in-memory sets
    so that dedup state survives restarts.
    """
    import aiohttp
    from app.database import async_session
    from app.services.operations_service import operations_service, _utc_now_naive
    from app.services.audit_service import log_audit_event
    from app.models.order import Order, OrderStatus
    from app.models.operations import SLABreachStatus
    from app.models.audit import AuditLog, AuditAction
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    DEDUP_HOURS = 4

    async def _already_notified(db, order_id: str, breach_type: str, alert_status: str) -> bool:
        """Check if an SLA alert was already sent within the dedup window."""
        dedup_cutoff = _utc_now_naive() - timedelta(hours=DEDUP_HOURS)
        result = await db.execute(
            select(AuditLog).where(
                AuditLog.action == AuditAction.SLA_ALERT_SENT,
                AuditLog.resource_id == order_id,
                AuditLog.created_at > dedup_cutoff,
            ).filter(
                cast(AuditLog.details["breach_type"], String) == breach_type,
                cast(AuditLog.details["alert_status"], String) == alert_status,
            )
        )
        return result.scalars().first() is not None

    async def send_sla_alert(db, order, breach_type: str, alert_status: str, percentage: float = None, minutes_over: int = None, elapsed_minutes: int = None, expected_minutes: int = None, admins: list = None):
        """Send SLA alert webhook to Discord bot with AuditLog dedup.

        On webhook failure, still creates AuditLog entry and in-app
        notifications so the web dashboard always shows alerts regardless
        of bot connectivity.  The AuditLog entry includes a
        ``delivery_status`` field ("delivered" or "pending_retry") so a
        retry task can re-send failed alerts later.
        """
        order_id_str = str(order.id)

        if await _already_notified(db, order_id_str, breach_type, alert_status):
            return

        frontend_url = settings.frontend_url.rstrip("/")
        order_deep_link = f"{frontend_url}/admin/orders/{order_id_str}"

        webhook_delivered = False
        try:
            bot_url = settings.bot_webhook_url or "http://bot:8080"
            async with aiohttp.ClientSession() as session:
                resp = await session.post(
                    f"{bot_url}/webhook/sla-alert",
                    json={
                        "order_id": order_id_str,
                        "order_number": order.order_number,
                        "booster_discord_id": order.booster.discord_id if order.booster else None,
                        "booster_name": order.booster.discord_username if order.booster else None,
                        "service_name": order.service.name if order.service else "Custom Order",
                        "breach_type": breach_type,
                        "alert_status": alert_status,
                        "percentage": percentage,
                        "minutes_over": minutes_over,
                        "elapsed_minutes": elapsed_minutes,
                        "expected_minutes": expected_minutes,
                        "frontend_url": order_deep_link,
                    },
                    headers={"X-Bot-Key": settings.bot_api_key},
                    timeout=aiohttp.ClientTimeout(total=10)
                )
                if resp.status < 300:
                    webhook_delivered = True
        except Exception as e:
            audit_logger.error(f"[SLA] Failed to send alert webhook: {e}")

        delivery_status = "delivered" if webhook_delivered else "pending_retry"

        await log_audit_event(
            db,
            action=AuditAction.SLA_ALERT_SENT,
            resource_type="order",
            resource_id=order_id_str,
            resource_name=order.order_number,
            details={
                "breach_type": breach_type,
                "alert_status": alert_status,
                "percentage": percentage,
                "minutes_over": minutes_over,
                "elapsed_minutes": elapsed_minutes,
                "expected_minutes": expected_minutes,
                "delivery_status": delivery_status,
                "frontend_url": order_deep_link,
                "booster_discord_id": order.booster.discord_id if order.booster else None,
                "booster_name": order.booster.discord_username if order.booster else None,
                "service_name": order.service.name if order.service else "Custom Order",
                "retry_count": 0,
            },
        )

        # Broadcast SLA alert to admin dashboard via WebSocket
        try:
            await manager.broadcast({
                "type": "sla_alert",
                "data": {
                    "order_id": order_id_str,
                    "order_number": order.order_number,
                    "service_name": order.service.name if order.service else "Custom Order",
                    "booster_name": order.booster.discord_username if order.booster else None,
                    "breach_type": breach_type,
                    "alert_status": alert_status,
                    "percentage": percentage,
                    "minutes_over": minutes_over,
                },
            }, audience=("admin",))
        except Exception as e:
            audit_logger.error(f"[SLA] Failed to broadcast WebSocket alert: {e}")

        # Create in-app notification records for admin users
        try:
            from app.services.notification_service import create_notification
            from app.models.notification import NotificationType

            if admins is None:
                from app.models.user import User, UserRole
                admin_result = await db.execute(select(User).where(User.role == UserRole.ADMIN))
                admins = admin_result.scalars().all()

            pct_str = f"{percentage:.0f}%" if percentage is not None else ""
            over_str = f"{minutes_over} min over" if minutes_over is not None else ""
            detail = pct_str or over_str
            notif_title = f"SLA {alert_status.title()}: Order #{order.order_number}"
            notif_message = f"Order #{order.order_number} ({breach_type}): {detail}"

            notif_type_map = {
                "warning": NotificationType.SLA_WARNING,
                "critical": NotificationType.SLA_BREACH,
                "breached": NotificationType.SLA_BREACH,
            }
            notif_type = notif_type_map.get(alert_status, NotificationType.SLA_BREACH)

            for admin in admins:
                notification = await create_notification(
                    db=db,
                    user_id=admin.id,
                    notification_type=notif_type,
                    title=notif_title,
                    message=notif_message,
                    order_id=order.id,
                )
                # Send personal WebSocket notification to each admin
                await manager.send_personal(
                    {
                        "type": "notification",
                        "data": {
                            "id": str(notification.id),
                            "notification_type": notif_type.value,
                            "title": notif_title,
                            "message": notif_message,
                            "order_number": order.order_number,
                            "order_id": order_id_str,
                            "created_at": notification.created_at.isoformat(),
                        },
                    },
                    admin.discord_id,
                )
        except Exception as e:
            audit_logger.error(f"[SLA] Failed to create admin notifications: {e}")

        audit_logger.info(f"[SLA] Sent {alert_status} alert for order {order.order_number} ({breach_type})")

    while True:
        try:
            await asyncio.sleep(300)  # Check every 5 minutes

            async with async_session() as db:
                from app.models.user import User, UserRole
                admin_result = await db.execute(select(User).where(User.role == UserRole.ADMIN))
                admins = admin_result.scalars().all()

                result = await db.execute(
                    select(Order)
                    .options(
                        selectinload(Order.service),
                        selectinload(Order.booster)
                    )
                    .where(Order.status.in_([
                        OrderStatus.PENDING,
                        OrderStatus.CONFIRMED,
                        OrderStatus.IN_PROGRESS
                    ]))
                )
                orders = result.scalars().all()

                for order in orders:
                    try:
                        sla_status = await operations_service.check_order_sla(db, order)

                        for breach in sla_status.get("breaches", []):
                            breach_type = breach.get("type")
                            status = breach.get("status")

                            if status == "breached":
                                from datetime import datetime as dt
                                expected_by = dt.fromisoformat(breach["expected_by"])
                                await operations_service.record_sla_breach(
                                    db,
                                    order.id,
                                    breach_type,
                                    expected_by,
                                    SLABreachStatus.BREACHED
                                )
                                await send_sla_alert(
                                    db, order, breach_type, "breached",
                                    minutes_over=breach.get("minutes_over", 0),
                                    elapsed_minutes=breach.get("elapsed_minutes"),
                                    expected_minutes=breach.get("expected_minutes"),
                                    admins=admins,
                                )
                                audit_logger.warning(
                                    f"[SLA] Breach detected for order {order.order_number}: "
                                    f"{breach_type} - {breach.get('minutes_over', 0)} minutes over"
                                )
                            elif status in ("warning", "critical"):
                                await send_sla_alert(
                                    db, order, breach_type, status,
                                    percentage=breach.get("percentage"),
                                    elapsed_minutes=breach.get("elapsed_minutes"),
                                    expected_minutes=breach.get("expected_minutes"),
                                    admins=admins,
                                )

                    except Exception as e:
                        audit_logger.error(f"[SLA] Error checking order {order.id}: {e}")

                await db.commit()

        except Exception as e:
            audit_logger.error(f"[SLA] Background task error: {e}")
            await asyncio.sleep(60)


async def retry_failed_sla_alerts():
    """Retry SLA alert webhooks that failed delivery.

    Scans AuditLog for SLA_ALERT_SENT entries with
    delivery_status="pending_retry" created in the last 4 hours,
    and re-sends the webhook.  On success the AuditLog entry is
    updated to "delivered".  Runs every 2 minutes.

    Caps at 5 retries per entry to avoid infinite retry loops.
    """
    import aiohttp
    from app.database import async_session
    from app.services.operations_service import _utc_now_naive
    from app.models.audit import AuditLog, AuditAction

    RETRY_WINDOW_HOURS = 4
    MAX_RETRIES = 5

    while True:
        try:
            await asyncio.sleep(120)  # Every 2 minutes

            async with async_session() as db:
                cutoff = _utc_now_naive() - timedelta(hours=RETRY_WINDOW_HOURS)
                result = await db.execute(
                    select(AuditLog).where(
                        AuditLog.action == AuditAction.SLA_ALERT_SENT,
                        AuditLog.created_at > cutoff,
                    ).filter(
                        cast(AuditLog.details["delivery_status"], String) == "pending_retry",
                    )
                )
                pending = result.scalars().all()

                if not pending:
                    continue

                bot_url = settings.bot_webhook_url or "http://bot:8080"
                async with aiohttp.ClientSession(
                    timeout=aiohttp.ClientTimeout(total=10)
                ) as session:
                    for entry in pending:
                        try:
                            details = entry.details or {}

                            # Skip entries with missing required fields
                            if not details.get("breach_type") or not details.get("alert_status"):
                                audit_logger.warning(
                                    "[SLA-Retry] Skipping entry %s: missing breach_type or alert_status",
                                    entry.id,
                                )
                                updated = dict(details)
                                updated["delivery_status"] = "abandoned"
                                entry.details = updated
                                continue

                            # Cap retries to prevent infinite loops
                            retry_count = details.get("retry_count", 0)
                            if retry_count >= MAX_RETRIES:
                                audit_logger.warning(
                                    "[SLA-Retry] Max retries (%d) reached for order %s, abandoning",
                                    MAX_RETRIES, entry.resource_name,
                                )
                                updated = dict(details)
                                updated["delivery_status"] = "abandoned"
                                entry.details = updated
                                continue

                            resp = await session.post(
                                f"{bot_url}/webhook/sla-alert",
                                json={
                                    "order_id": entry.resource_id,
                                    "order_number": entry.resource_name,
                                    "breach_type": details.get("breach_type"),
                                    "alert_status": details.get("alert_status"),
                                    "percentage": details.get("percentage"),
                                    "minutes_over": details.get("minutes_over"),
                                    "elapsed_minutes": details.get("elapsed_minutes"),
                                    "expected_minutes": details.get("expected_minutes"),
                                    "frontend_url": details.get("frontend_url"),
                                    "booster_discord_id": details.get("booster_discord_id"),
                                    "booster_name": details.get("booster_name"),
                                    "service_name": details.get("service_name"),
                                    "idempotency_key": str(entry.id),
                                },
                                headers={"X-Bot-Key": settings.bot_api_key},
                            )
                            updated = dict(details)
                            if 200 <= resp.status < 300:
                                updated["delivery_status"] = "delivered"
                                entry.details = updated
                                audit_logger.info(
                                    "[SLA-Retry] Delivered alert for order %s",
                                    entry.resource_name,
                                )
                            else:
                                updated["retry_count"] = retry_count + 1
                                entry.details = updated
                                audit_logger.warning(
                                    "[SLA-Retry] HTTP %d for order %s (retry %d/%d)",
                                    resp.status, entry.resource_name,
                                    retry_count + 1, MAX_RETRIES,
                                )
                        except Exception as e:
                            # Increment retry count on network failures too
                            d = dict(entry.details or {})
                            d["retry_count"] = d.get("retry_count", 0) + 1
                            entry.details = d
                            audit_logger.warning(
                                "[SLA-Retry] Failed for %s (retry %d/%d): %s",
                                entry.resource_name, d["retry_count"], MAX_RETRIES, e,
                            )

                await db.commit()

        except Exception as e:
            audit_logger.error(f"[SLA-Retry] Background task error: {e}")
            await asyncio.sleep(60)


async def expire_assignments(db) -> list[tuple[str, str]]:
    """One pass: free the solo orders whose roll winner did not answer in time.

    Tells the web and the bot, and returns (order_number, booster_discord_id) of each
    order that is free again. The bot expires the invitations to a team.
    """
    from app.models.order import Order, OrderBooster, OrderBoosterStatus, _utc_now_naive
    from app.routers.orders import _helpers
    from app.services import assignment_service
    from app.services.assembly_service import assembly_service

    # Plain ids: a rollback expires every object of the session.
    due = [(slot.id, slot.order_id) for slot in await assembly_service.get_expired_invitations(db)]

    released: list[tuple] = []
    for slot_id, order_id in due:
        # One transaction each: an order that fails must not undo or stop the others.
        try:
            # The order before the slot, as in accept and decline, or they could wait for each other.
            order = await db.scalar(
                select(Order).where(Order.id == order_id, Order.required_boosters == 1)
                .with_for_update().execution_options(populate_existing=True)
            )
            slot = order and await db.scalar(
                select(OrderBooster)
                .where(
                    OrderBooster.id == slot_id,
                    OrderBooster.status == OrderBoosterStatus.INVITED,
                    OrderBooster.invitation_expires_at < _utc_now_naive(),
                )
                .with_for_update().execution_options(populate_existing=True)
            )
            if not slot:
                # A team's, or somebody answered meanwhile.
                await db.rollback()
                continue

            number, status, booster_id = order.order_number, order.status.value, slot.booster_id
            booster_discord_id = await db.scalar(select(User.discord_id).where(User.id == booster_id))
            is_free = await assignment_service.expire_assignment(db, order, slot)
            await db.commit()
            if is_free:
                released.append((order_id, number, status, booster_discord_id))
                audit_logger.info("[ASSIGNMENT] Expired assignment for order %s, booster %s", number, booster_id)
        except Exception as e:
            await db.rollback()
            audit_logger.error("[ASSIGNMENT] Could not expire the assignment of order %s: %s", order_id, e, exc_info=True)

    for order_id, number, status, booster_discord_id in released:
        try:
            await manager.send_personal({
                "type": "notification",
                "data": {
                    "notification_type": "assignment_expired",
                    "title": "Assignment Expired",
                    "message": f"Your assignment for order {number} has expired.",
                    "order_id": str(order_id),
                }
            }, booster_discord_id)
            # Broadcast order update so it reappears in queue, if it is confirmed
            await manager.broadcast({
                "type": "order_update",
                "data": {"order_id": str(order_id), "order_number": number, "status": status},
            })
        except Exception as e:
            audit_logger.error("[ASSIGNMENT] Could not announce the expiry of %s: %s", number, e, exc_info=True)

    # At the end and together: a slow bot must not hold up the other orders.
    expired = [(number, booster_discord_id) for _, number, _, booster_discord_id in released]
    await asyncio.gather(
        *(_helpers.notify_bot_assignment(number, "expired", discord_id) for number, discord_id in expired),
        return_exceptions=True,
    )
    return expired


async def expired_assignment_task():
    """Expire single-booster assignments that have timed out (30 min)."""
    from app.database import async_session

    while True:
        try:
            await asyncio.sleep(60)  # Check every 60 seconds
            async with async_session() as db:
                await expire_assignments(db)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            audit_logger.error("[ASSIGNMENT] Error in expiry task: %s", e, exc_info=True)


# Orders whose roll could not be closed. The pass runs every two seconds: their reason is logged once.
_unclosable_rolls: set = set()


async def close_expired_rolls(db) -> list[dict]:
    """Close every roll whose deadline has passed and return the state of each one.

    A round opened by a status change has no deadline until somebody rolls. It gets
    the default one of start-roll, or it could stay open for ever.
    """
    from app.models.order import ActorType, Order, OrderStatus, _utc_now_naive
    from app.schemas.order import StartRollRequest
    from app.services import roll_service

    due = (
        Order.status == OrderStatus.ROLLING,
        or_(Order.roll_ends_at.is_(None), Order.roll_ends_at < _utc_now_naive()),
    )
    order_ids = (await db.scalars(select(Order.id).where(*due).order_by(Order.roll_ends_at))).all()

    states: list[dict] = []
    for order_id in order_ids:
        # One transaction each: an order that fails must not undo or stop the others.
        try:
            # A row somebody else holds is being closed or started: the next pass looks again.
            order = await db.scalar(
                select(Order).where(Order.id == order_id, *due)
                .with_for_update(skip_locked=True)
                .execution_options(populate_existing=True)
            )
            if order is None:
                await db.rollback()
                continue
            if order.roll_ends_at is None:
                order.roll_ends_at = _utc_now_naive() + timedelta(minutes=StartRollRequest().roll_duration_minutes)
                await db.commit()
                continue
            await roll_service.close_roll(db, order, ActorType.SYSTEM, None)
            state = await roll_service.roll_state(db, order)
            await db.commit()
            states.append(state)
            _unclosable_rolls.discard(order_id)
        except Exception as e:
            await db.rollback()
            if order_id not in _unclosable_rolls:
                _unclosable_rolls.add(order_id)
                audit_logger.error("[ROLL] Could not close the expired roll of order %s: %s", order_id, e, exc_info=True)
    return states


# Notices to the bot still on their way: asyncio only keeps a weak reference to a task.
_roll_notices: set[asyncio.Task] = set()


async def run_roll_expiry(db) -> None:
    """One pass: close the expired rolls and tell the web and the bot."""
    from app.routers.orders import _helpers

    for state in await close_expired_rolls(db):
        audit_logger.info("[ROLL] Closed the expired roll of order %s", state["order_number"])
        try:
            await _helpers.announce_closed_roll(db, state)
        except Exception as e:
            await db.rollback()
            audit_logger.error("[ROLL] Could not announce the closed roll of %s: %s", state["order_number"], e, exc_info=True)
        # The bot opens tickets before it answers: the next roll must not wait for it.
        notice = asyncio.create_task(_helpers.notify_bot_roll_state(state))
        _roll_notices.add(notice)
        notice.add_done_callback(_roll_notices.discard)


async def expired_roll_task():
    """Close rolls at their deadline: the backend owns roll_ends_at, no side keeps its own timer."""
    from app.database import async_session

    while True:
        try:
            await asyncio.sleep(2)
            async with async_session() as db:
                await run_roll_expiry(db)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            audit_logger.error("[ROLL] Error in roll expiry task: %s", e, exc_info=True)


async def cancel_unpaid_orders(db) -> list[dict]:
    """Cancel every order whose payment did not arrive in time, and return what to tell about each one."""
    from app.models.order import ActorType, Order, OrderStatus
    from app.routers.orders._settlement import settle_cancellation
    from app.services.payment_deadline import UNPAID_REASON, overdue
    from app.services.state_machine import execute_status_transition

    # Plain ids: a rollback expires every object of the session.
    order_ids = (await db.scalars(select(Order.id).where(*overdue()).order_by(Order.payment_due_at))).all()

    cancelled: list[dict] = []
    for order_id in order_ids:
        # One transaction each: an order that fails must not undo or stop the others.
        try:
            # The rule again, now with the row locked: the customer may have marked the payment
            # meanwhile. If somebody else holds the row it is changing: the next pass looks again.
            order = await db.scalar(
                select(Order).where(Order.id == order_id, *overdue())
                .with_for_update(skip_locked=True)
                .execution_options(populate_existing=True)
            )
            if order is None:
                await db.rollback()
                continue
            await execute_status_transition(
                db=db, order=order, new_status=OrderStatus.CANCELLED, actor_type=ActorType.SYSTEM, actor_id=None,
                reason=UNPAID_REASON,
            )
            await settle_cancellation(db, order, None, actor_name="Payment deadline")
            notice = {
                "id": order.id, "order_number": order.order_number, "customer_id": str(order.customer_id),
                "booster_id": str(order.booster_id) if order.booster_id else None,
            }
            await db.commit()
            cancelled.append(notice)
        except Exception as e:
            await db.rollback()
            audit_logger.error("[PAYMENT] Could not cancel the unpaid order %s: %s", order_id, e, exc_info=True)
    return cancelled


async def run_payment_deadlines(db) -> None:
    """One pass: cancel the orders nobody paid in time and tell the web, as with any cancellation."""
    from app.models.order import Order, OrderStatus
    from app.services.notification_service import notify_order_status_change

    for notice in await cancel_unpaid_orders(db):
        number = notice["order_number"]
        audit_logger.info("[PAYMENT] Cancelled order %s: it was not paid in time", number)
        try:
            await manager.notify_order_update(
                {"id": str(notice["id"]), "order_number": number, "status": OrderStatus.CANCELLED.value},
                notice["customer_id"], notice["booster_id"],
            )
            order = await db.get(Order, notice["id"], populate_existing=True)
            # Not the direct message: the bot writes it, with the reason, when it closes the payment ticket.
            await notify_order_status_change(
                db, order, OrderStatus.PENDING, OrderStatus.CANCELLED, discord_dm=False,
            )
            await db.commit()
        except Exception as e:
            await db.rollback()
            audit_logger.error("[PAYMENT] Could not announce that %s was cancelled: %s", number, e, exc_info=True)


async def payment_deadline_task():
    """Cancel unpaid orders at their deadline: the backend owns payment_due_at, with or without the bot."""
    from app.database import async_session

    while True:
        try:
            await asyncio.sleep(60)
            async with async_session() as db:
                await run_payment_deadlines(db)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            audit_logger.error("[PAYMENT] Error in payment deadline task: %s", e, exc_info=True)


async def stuck_order_monitoring_task():
    """Monitor for stuck orders (no progress beyond 2x SLA thresholds)."""
    from app.database import async_session
    from app.services.stuck_order_service import check_stuck_orders

    await asyncio.sleep(150)  # Offset from SLA task to reduce DB contention

    while True:
        try:
            async with async_session() as db:
                # check_stuck_orders deduplicates against 24h audit log entries,
                # so it only returns newly-flagged orders. No in-memory set needed.
                flagged = await check_stuck_orders(db)
                for order_info in flagged:
                    try:
                        bot_url = settings.bot_webhook_url or "http://bot:8080"
                        async with httpx.AsyncClient() as client:
                            await client.post(
                                f"{bot_url}/webhook/stuck-order",
                                json=order_info,
                                headers={"X-Bot-Key": settings.bot_api_key},
                                timeout=10.0,
                            )
                    except Exception as e:
                        audit_logger.warning("[STUCK] Failed to send alert webhook: %s", e)

        except asyncio.CancelledError:
            raise
        except Exception as e:
            audit_logger.error("[STUCK] Error in monitoring: %s", e, exc_info=True)

        await asyncio.sleep(300)  # 5 minutes


async def stale_payment_monitoring_task():
    """Monitor for payments stuck in AWAITING_CONFIRMATION beyond the configured threshold."""
    from app.database import async_session
    from app.models.booster_payment import BoosterPayment, PaymentStatus
    from app.models.audit import AuditLog, AuditAction
    from app.services.audit_service import log_audit_event

    await asyncio.sleep(180)  # Offset from other tasks to reduce DB contention

    while True:
        try:
            stale_hours = settings.payment_stale_alert_hours
            cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=stale_hours)

            async with async_session() as db:
                result = await db.execute(
                    select(BoosterPayment)
                    .options(
                        selectinload(BoosterPayment.booster),
                        selectinload(BoosterPayment.admin),
                    )
                    .where(
                        BoosterPayment.status == PaymentStatus.AWAITING_CONFIRMATION,
                        BoosterPayment.sent_at < cutoff,
                    )
                )
                stale_payments = result.scalars().all()

                for payment in stale_payments:
                    try:
                        # Dedup: skip if already alerted in last 24h
                        dedup_cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=24)
                        existing = await db.execute(
                            select(AuditLog).where(
                                AuditLog.action == AuditAction.PAYOUT_STALE_ALERT,
                                AuditLog.resource_id == str(payment.id),
                                AuditLog.created_at > dedup_cutoff,
                            )
                        )
                        if existing.scalar_one_or_none():
                            continue

                        hours_stale = (datetime.now(timezone.utc).replace(tzinfo=None) - payment.sent_at).total_seconds() / 3600

                        await log_audit_event(
                            db=db,
                            action=AuditAction.PAYOUT_STALE_ALERT,
                            user=payment.admin,
                            resource_type="booster_payment",
                            resource_id=str(payment.id),
                            details={
                                "amount": payment.amount,
                                "hours_stale": round(hours_stale, 1),
                                "booster_name": payment.booster.discord_username if payment.booster else "Unknown",
                            },
                        )
                        await db.commit()

                        # Send webhook to bot
                        try:
                            bot_url = settings.bot_webhook_url or "http://bot:8080"
                            async with httpx.AsyncClient() as client:
                                await client.post(
                                    f"{bot_url}/webhook/payment-stale",
                                    json={
                                        "booster_discord_id": payment.booster.discord_id if payment.booster else "",
                                        "admin_discord_id": payment.admin.discord_id if payment.admin else "",
                                        "amount": payment.amount,
                                        "payment_code": payment.payment_code,
                                        "hours_stale": round(hours_stale, 1),
                                        "booster_name": payment.booster.discord_username if payment.booster else "Unknown",
                                    },
                                    headers={"X-Bot-Key": settings.bot_api_key},
                                    timeout=10.0,
                                )
                        except Exception as e:
                            audit_logger.warning("[STALE] Failed to send payment stale webhook: %s", e)
                    except Exception as e:
                        audit_logger.warning("[STALE] Error processing payment %s: %s", payment.id, e)

        except asyncio.CancelledError:
            raise
        except Exception as e:
            audit_logger.error("[STALE] Error in payment monitoring: %s", e, exc_info=True)

        await asyncio.sleep(300)  # 5 minutes


async def review_reminder_task():
    """Send review reminder DMs for completed orders past the configured delay."""
    from app.database import async_session
    from app.models.audit import AuditAction
    from app.services.audit_service import log_audit_event
    from app.services.notification_service import send_review_reminder
    from app.services.review_reminder_service import get_orders_needing_reminder

    await asyncio.sleep(240)  # Offset from other tasks

    while True:
        try:
            delay_hours = settings.review_reminder_delay_hours

            async with async_session() as db:
                orders = await get_orders_needing_reminder(db, delay_hours)

                for order in orders:
                    try:
                        # Skip if customer has no Discord linked
                        customer_discord_id = order.customer.discord_id if order.customer else None
                        if not customer_discord_id:
                            continue

                        # Save fields before potential session expiry
                        order_id = str(order.id)
                        order_number = order.order_number
                        service_name = order.service.name if order.service else None

                        await send_review_reminder(
                            discord_id=customer_discord_id,
                            order_number=order_number,
                            service_name=service_name,
                        )

                        await log_audit_event(
                            db=db,
                            action=AuditAction.REVIEW_REMINDER_SENT,
                            user=None,
                            resource_type="order",
                            resource_id=order_id,
                            details={"order_number": order_number},
                        )
                        await db.commit()
                    except Exception:
                        logger.exception("Failed to send review reminder for order %s", order.id)
                        await db.rollback()

        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Review reminder task error")

        await asyncio.sleep(900)  # 15 minutes


async def tier_demotion_evaluation_task():
    """Background task that evaluates all advertisers for tier demotion every 6 hours.

    Uses a 7-day grace period: first detection creates a grace marker,
    demotion only executes after the grace marker is >7 days old.
    """
    from app.database import async_session
    from app.models.user import User, UserRole
    from app.models.marketing import AdvertiserTier, TierChangeTrigger, TIER_ORDER
    from app.services.tier_service import (
        evaluate_advertiser, assign_tier, get_grace_period_entry,
        create_grace_marker, is_in_grace_period, _utc_now_naive,
    )

    await asyncio.sleep(300)  # Offset 5 min after startup to avoid thundering herd

    while True:
        try:
            async with async_session() as db:
                # Query all active advertisers
                result = await db.execute(
                    select(User).where(User.role == UserRole.ADVERTISER)
                )
                advertisers = result.scalars().all()

                for advertiser in advertisers:
                    try:
                        raw_tier = advertiser.advertiser_tier
                        current_tier = AdvertiserTier(raw_tier) if isinstance(raw_tier, str) else raw_tier

                        # Bronze can never be demoted
                        if current_tier == AdvertiserTier.BRONZE:
                            continue

                        evaluated_tier = await evaluate_advertiser(db, advertiser.id)

                        if TIER_ORDER.index(evaluated_tier) >= TIER_ORDER.index(current_tier):
                            # Metrics qualify for current tier or higher — no demotion needed.
                            # Any existing grace marker becomes stale naturally.
                            continue

                        # Metrics below current tier threshold
                        grace_entry = await get_grace_period_entry(db, advertiser.id)

                        if grace_entry is None:
                            # First detection — create grace marker
                            await create_grace_marker(
                                db=db,
                                user_id=advertiser.id,
                                current_tier=current_tier,
                                reason=f"Grace period started: metrics below {current_tier.value} thresholds",
                            )
                            await db.commit()
                            logger.info(
                                "[TIER] Grace period started for advertiser %s (%s)",
                                advertiser.discord_username, current_tier.value,
                            )
                        else:
                            # Grace entry exists — check if expired (>7 days)
                            grace_age = _utc_now_naive() - grace_entry.created_at
                            if grace_age > timedelta(days=7):
                                # Grace expired — execute demotion
                                await assign_tier(
                                    db=db,
                                    user_id=advertiser.id,
                                    new_tier=evaluated_tier,
                                    trigger=TierChangeTrigger.SCHEDULED_EVALUATION,
                                    reason=f"Demoted after 7-day grace period ({current_tier.value} -> {evaluated_tier.value})",
                                )
                                await db.commit()
                                logger.info(
                                    "[TIER] Demoted advertiser %s: %s -> %s (grace expired)",
                                    advertiser.discord_username, current_tier.value, evaluated_tier.value,
                                )
                            # else: grace still active, skip
                    except Exception:
                        logger.exception(
                            "[TIER] Error evaluating advertiser %s", advertiser.id
                        )
                        await db.rollback()

        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("[TIER] Background demotion task error")

        await asyncio.sleep(21600)  # 6 hours


async def discord_role_sync_task():
    """Background task that syncs Discord guild roles to DB every 5 minutes.

    Fetches all guild members in bulk (paginated, 1000/call), builds a
    discord_id -> roles map, and updates any DB users whose roles diverge.
    This ensures role revocations in Discord are reflected in the webapp
    even if the affected user never logs in.
    """
    from app.database import async_session
    from app.models.user import User, compute_primary_role
    from app.services.auth import determine_user_roles

    _settings = get_settings()

    await asyncio.sleep(120)  # Offset 2 min after startup

    while True:
        try:
            if not _settings.discord_bot_token or not _settings.discord_guild_id:
                logger.warning("[ROLE_SYNC] Discord bot token or guild ID not configured, skipping")
                await asyncio.sleep(300)
                continue

            # Bulk-fetch all guild members (paginated by 1000)
            guild_members: dict[str, dict] = {}
            after = "0"
            async with httpx.AsyncClient() as client:
                while True:
                    resp = await client.get(
                        f"https://discord.com/api/v10/guilds/{_settings.discord_guild_id}/members",
                        params={"limit": 1000, "after": after},
                        headers={"Authorization": f"Bot {_settings.discord_bot_token}"},
                        timeout=15.0,
                    )
                    if resp.status_code != 200:
                        logger.warning("[ROLE_SYNC] Discord API returned %d, skipping cycle", resp.status_code)
                        break
                    batch = resp.json()
                    if not batch:
                        break
                    for member in batch:
                        uid = member.get("user", {}).get("id")
                        if uid:
                            guild_members[uid] = member
                    if len(batch) < 1000:
                        break
                    after = batch[-1]["user"]["id"]

            if not guild_members:
                await asyncio.sleep(300)
                continue

            # Query all DB users with a discord_id
            async with async_session() as db:
                result = await db.execute(
                    select(User).where(User.discord_id.isnot(None))
                )
                users = result.scalars().all()

                updated = 0
                for user in users:
                    member_data = guild_members.get(user.discord_id)
                    discord_roles = determine_user_roles(member_data)

                    if set(discord_roles) != set(user.roles or []):
                        old_roles = list(user.roles or [])
                        user.roles = discord_roles
                        user.role = compute_primary_role(discord_roles)
                        updated += 1
                        logger.info(
                            "[ROLE_SYNC] Updated %s: %s → %s",
                            user.discord_username, old_roles, discord_roles,
                        )

                    # Update guild membership
                    is_member = member_data is not None
                    if user.is_guild_member != is_member:
                        user.is_guild_member = is_member
                        updated += 1

                if updated:
                    await db.commit()
                    logger.info("[ROLE_SYNC] Synced %d user(s) from %d guild members", updated, len(guild_members))

        except asyncio.CancelledError:
            raise
        except Exception:
            logger.error("[ROLE_SYNC] Error in role sync task", exc_info=True)

        await asyncio.sleep(300)  # 5 minutes


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Suppress successful health-check requests from uvicorn access logs
    logging.getLogger("uvicorn.access").addFilter(HealthCheckFilter())

    # Startup — validate critical secrets before accepting traffic.
    _s = get_settings()
    if len(_s.secret_key) < 32:
        raise RuntimeError("SECRET_KEY must be at least 32 characters (use: openssl rand -hex 32)")
    if len(_s.bot_api_key) < 16:
        raise RuntimeError("BOT_API_KEY must be at least 16 characters")
    if _s.previous_secret_key and not _s.secret_key_rotated_at:
        logger.warning("[SECURITY] previous_secret_key is set but secret_key_rotated_at is empty — old key accepted indefinitely")

    # Startup — verify DB connectivity without running create_all.
    # Schema management is handled exclusively by Alembic migrations.
    from app.database import engine as _db_engine
    async with _db_engine.connect() as _conn:
        await _conn.execute(text("SELECT 1"))
    logger.info("DB connected")

    # Recovery scan: identify orders in transitional states after startup
    try:
        from app.database import async_session
        from app.services.recovery_service import scan_transitional_orders

        async with async_session() as recovery_db:
            recovery_flagged = await scan_transitional_orders(recovery_db)
            if recovery_flagged:
                # Build breakdown by status
                breakdown: dict[str, int] = {}
                for item in recovery_flagged:
                    key = item["status"]
                    breakdown[key] = breakdown.get(key, 0) + 1
                # Fire-and-forget notification to bot
                try:
                    bot_url = settings.bot_webhook_url or "http://bot:8080"
                    async with httpx.AsyncClient() as client:
                        await client.post(
                            f"{bot_url}/webhook/recovery-scan",
                            json={
                                "flagged_count": len(recovery_flagged),
                                "breakdown": breakdown,
                                "message": f"Startup recovery scan flagged {len(recovery_flagged)} orders for admin review.",
                            },
                            headers={"X-Bot-Key": settings.bot_api_key},
                            timeout=10.0,
                        )
                except Exception as e:
                    logger.warning("Failed to send recovery scan notification: %s", e)
    except Exception as e:
        logger.error("Recovery scan failed: %s", e, exc_info=True)

    # Force-build the middleware stack so BoundedRateLimiter is instantiated
    # and its singleton reference is available for lifecycle management.
    app.build_middleware_stack()
    rate_limiter = BoundedRateLimiter.get_instance()
    if rate_limiter is not None:
        rate_limiter.start_cleanup()
    else:
        logger.warning("BoundedRateLimiter instance not found; cleanup task not started")

    # Start login tracker cleanup task
    login_tracker.start_cleanup()

    # Start SLA monitoring background task
    sla_task = asyncio.create_task(sla_monitoring_task())
    logger.info("SLA monitor started")

    # Start SLA alert retry background task (re-sends failed webhook deliveries)
    sla_retry_task = asyncio.create_task(retry_failed_sla_alerts())
    logger.info("SLA alert retry monitor started")

    # Start stuck order monitoring background task
    stuck_task = asyncio.create_task(stuck_order_monitoring_task())
    logger.info("Stuck order monitor started")

    # Start expired assignment monitoring background task (60s interval)
    assignment_task = asyncio.create_task(expired_assignment_task())
    logger.info("Assignment expiry monitor started")

    # Start expired roll monitoring background task (2s interval)
    roll_expiry_task = asyncio.create_task(expired_roll_task())
    logger.info("Roll expiry monitor started")

    # Start payment deadline background task (60s interval)
    payment_task = asyncio.create_task(payment_deadline_task())
    logger.info("Payment deadline monitor started")

    # Start stale payment monitoring background task
    stale_payment_task = asyncio.create_task(stale_payment_monitoring_task())
    logger.info("Stale payment monitor started")

    # Start review reminder background task (15min interval, 4min offset)
    review_reminder_bg_task = asyncio.create_task(review_reminder_task())
    logger.info("Review reminder monitor started")

    # Start tier demotion evaluation background task (6h interval, 5min offset)
    tier_task = asyncio.create_task(tier_demotion_evaluation_task())
    logger.info("Tier demotion monitor started")

    # Start Discord role sync background task (5min interval, 2min offset)
    role_sync_task = asyncio.create_task(discord_role_sync_task())
    logger.info("Discord role sync monitor started")

    logger.info("Listening on port 8000")

    yield

    # Shutdown
    logger.info("Shutdown initiated")

    # 1. Close WebSocket connections
    ws_count = await manager.close_all()
    logger.info("Closed %d WebSocket connections", ws_count)

    # 2. Stop bounded rate limiter and login tracker cleanup tasks
    if rate_limiter is not None:
        await rate_limiter.stop_cleanup()
    await login_tracker.stop_cleanup()

    # 3. Cancel background monitoring tasks
    sla_task.cancel()
    sla_retry_task.cancel()
    stuck_task.cancel()
    assignment_task.cancel()
    roll_expiry_task.cancel()
    payment_task.cancel()
    stale_payment_task.cancel()
    review_reminder_bg_task.cancel()
    tier_task.cancel()
    role_sync_task.cancel()
    for task in [sla_task, sla_retry_task, stuck_task, assignment_task, roll_expiry_task, payment_task, stale_payment_task, review_reminder_bg_task, tier_task, role_sync_task]:
        try:
            await task
        except asyncio.CancelledError:
            pass
    logger.info("Background monitors stopped")

    # 4. Dispose database engine
    from app.database import engine
    await engine.dispose()
    logger.info("DB connections closed")

    # 5. Close Redis connection
    from app.redis import close_redis
    await close_redis()
    logger.info("Redis connection closed")

    logger.info("Shutdown complete")


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    lifespan=lifespan,
    # Disable trailing-slash redirects — they use the internal http:// scheme
    # which triggers mixed-content blocks when behind a TLS-terminating proxy.
    redirect_slashes=False,
    # Disable API docs in production to avoid exposing the full API surface
    docs_url="/docs" if settings.debug else None,
    redoc_url="/redoc" if settings.debug else None,
    openapi_url="/openapi.json" if settings.debug else None,
)

# Register global exception handlers (structured JSON error responses)
register_exception_handlers(app)

# Build allowed origins list — localhost origins only in debug mode
allowed_origins = [
    # Production domains
    "https://infinityboost.me",
    "https://www.infinityboost.me",
]

# Include frontend_url if it is not a localhost origin, or if debug is on
if settings.debug or "localhost" not in settings.frontend_url:
    allowed_origins.append(settings.frontend_url)

# Only allow localhost/ngrok origins in debug mode
if settings.debug:
    allowed_origins.extend([
        "http://localhost:3000",
        "http://localhost:5173",
    ])
    if settings.ngrok_domain:
        allowed_origins.append(f"https://{settings.ngrok_domain}")

# Middleware stack: added in reverse execution order (last added = outermost = runs first).
# Execution order: CORS → RateLimiter → AuditLog → HTTPSRedirect → CacheControl → SecurityHeaders → App
#
# CORS MUST be outermost so preflight OPTIONS and error responses always get CORS headers.

# Add security headers middleware (innermost - runs last)
app.add_middleware(SecurityHeadersMiddleware)

# Add cache control middleware for Cloudflare edge caching
app.add_middleware(CacheControlMiddleware)

# Add HTTPS redirect middleware (for production)
app.add_middleware(HTTPSRedirectMiddleware)

# Add audit logging middleware
app.add_middleware(AuditLogMiddleware)

# Metrics middleware — track request count, duration, and active connections.
# Skips /metrics itself to avoid self-instrumentation loops.
@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    if request.url.path == "/metrics":
        return await call_next(request)
    ACTIVE_CONNECTIONS.inc()
    start = time.monotonic()
    response = None
    try:
        response = await call_next(request)
        return response
    finally:
        duration = time.monotonic() - start
        endpoint = request.url.path
        status_code = response.status_code if response is not None else 500
        REQUEST_COUNT.labels(
            method=request.method,
            endpoint=endpoint,
            status_code=status_code,
        ).inc()
        REQUEST_DURATION.labels(
            method=request.method,
            endpoint=endpoint,
        ).observe(duration)
        ACTIVE_CONNECTIONS.dec()


# Add rate limiting middleware (300 requests per minute per IP, 50K entry cap)
app.add_middleware(BoundedRateLimiter, requests_per_minute=300, max_entries=50_000)

# CORS middleware (outermost - runs first, ensures CORS headers on ALL responses)
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Bot-Key", "Cache-Control"],
)

# Include routers
app.include_router(auth_router)
app.include_router(games_router)
app.include_router(services_router)
app.include_router(orders_router)
app.include_router(admin_router)
app.include_router(bot_router)
app.include_router(customer_router)
app.include_router(transactions_router)
app.include_router(notifications_router)
app.include_router(booster_applications_router)
app.include_router(advertiser_applications_router)
app.include_router(customer_experience_router)
app.include_router(marketing_router)
app.include_router(analytics_router)
app.include_router(operations_router)
app.include_router(audit_router)
app.include_router(push_router)
app.include_router(booster_payments_router)
app.include_router(advertiser_router)
app.include_router(advertiser_payments_router)
app.include_router(config_router)
app.include_router(bot_characters_router)
app.include_router(seo_router)
app.include_router(partner_router)
app.include_router(partner_admin_router)

# Serve uploaded files — authenticated endpoint for dispute evidence
# Public static file mounts for uploaded assets (disputes are authenticated separately below)
for _subdir in ("services", "games", "bundles"):
    _path = UPLOAD_DIR / _subdir
    _path.mkdir(parents=True, exist_ok=True)
    app.mount(f"/uploads/{_subdir}", StaticFiles(directory=str(_path)), name=f"uploads-{_subdir}")

# Screenshots require authentication (may contain sensitive in-game data)
(UPLOAD_DIR / "screenshots").mkdir(parents=True, exist_ok=True)


@app.get("/uploads/screenshots/{filename}")
async def serve_screenshot(
    filename: str,
    current_user: User = Depends(get_current_user),
):
    """Serve order screenshots only to authenticated users."""
    from fastapi.responses import FileResponse
    import re as _re
    if not _re.match(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.\w{1,10}$", filename):
        raise HTTPException(status_code=400, detail="Invalid filename")
    filepath = UPLOAD_DIR / "screenshots" / filename
    if not filepath.resolve().is_relative_to((UPLOAD_DIR / "screenshots").resolve()):
        raise HTTPException(status_code=400, detail="Invalid filename")
    if not filepath.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(filepath)


@app.get("/uploads/disputes/{filename}")
async def serve_dispute_evidence(
    filename: str,
    current_user: User = Depends(get_current_user),
):
    """Serve dispute evidence files only to authenticated users.

    Access control: any authenticated user can view evidence.
    Fine-grained per-dispute access is enforced at upload/view time.
    The UUID filename provides additional obscurity.
    """
    from fastapi.responses import FileResponse

    # Validate filename is a UUID with extension (rejects path traversal, encoded dots, etc.)
    import re as _re
    if not _re.match(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.\w{1,10}$", filename):
        raise HTTPException(status_code=400, detail="Invalid filename")
    filepath = UPLOAD_DIR / "disputes" / filename
    # Belt-and-suspenders: verify resolved path is under the expected directory
    if not filepath.resolve().is_relative_to((UPLOAD_DIR / "disputes").resolve()):
        raise HTTPException(status_code=400, detail="Invalid filename")
    if not filepath.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(filepath)


@app.get("/")
async def root():
    return {"message": "Infinity Boost API", "version": "1.0.0"}


@app.get("/health")
async def health_check(request: Request, detail: bool = Query(False)):
    """Production health check with optional detailed breakdown.

    Simple mode (default): Returns 200/503 based on DB connectivity. No auth required.
    Detail mode (?detail=true): Returns component-level breakdown. Requires admin JWT.

    Status logic:
        - DB down -> "unhealthy" (503)
        - DB up + bot down -> "degraded" (200)
        - DB up + bot up -> "healthy" (200)
    """
    db_ok, db_status = await _check_db()

    if not detail:
        status_code = 200 if db_ok else 503
        status_label = "healthy" if db_ok else "unhealthy"
        return JSONResponse({"status": status_label}, status_code=status_code)

    # Detail mode requires admin authentication
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return JSONResponse(
            {"detail": "Authentication required"},
            status_code=401,
        )
    token = auth_header[len("Bearer "):]
    try:
        payload = decode_token(token)
    except Exception:
        return JSONResponse(
            {"detail": "Invalid authentication token"},
            status_code=401,
        )
    # Check token blacklist (revoked tokens)
    from app.services.auth import is_token_blacklisted
    jti = payload.get("jti")
    if jti and await is_token_blacklisted(jti):
        return JSONResponse(
            {"detail": "Token has been revoked"},
            status_code=401,
        )
    # JWT contains discord_id in "sub", not a role claim — look up user from DB
    discord_id = payload.get("sub")
    if not discord_id:
        return JSONResponse({"detail": "Invalid token"}, status_code=401)
    from app.database import async_session
    from app.models.user import User, has_role
    try:
        async with async_session() as session:
            result = await session.execute(
                select(User).where(User.discord_id == discord_id)
            )
            user = result.scalar_one_or_none()
    except Exception:
        return JSONResponse({"detail": "Auth check failed"}, status_code=500)
    if not user or not has_role(user, "admin"):
        return JSONResponse(
            {"detail": "Admin access required"},
            status_code=403,
        )

    bot_ok, bot_status = await _check_bot()

    if not db_ok:
        overall = "unhealthy"
        status_code = 503
    elif not bot_ok:
        overall = "degraded"
        status_code = 200
    else:
        overall = "healthy"
        status_code = 200

    uptime_seconds = int(time.monotonic() - _start_time)

    return JSONResponse(
        {
            "status": overall,
            "db": db_status,
            "bot": bot_status,
            "uptime": uptime_seconds,
        },
        status_code=status_code,
    )


@app.get("/metrics")
async def metrics(request: Request):
    """Prometheus metrics endpoint.

    Gated behind ``Authorization: Bearer <BOT_API_KEY>`` so internal Prometheus
    scrapes succeed but the public-facing tunnel cannot leak request counts,
    endpoint paths, or load patterns to anonymous callers.
    """
    import secrets as _secrets
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        return Response(status_code=401)
    token = auth[7:]
    if not _secrets.compare_digest(token, get_settings().bot_api_key):
        return Response(status_code=401)
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.websocket("/ws/orders")
async def websocket_orders(websocket: WebSocket):
    """WebSocket endpoint for real-time order updates.

    Authentication flow: the server accepts the TCP/TLS handshake, then
    waits for the client to send ``{"type": "auth", "token": "<JWT>"}``
    as the first frame.  The token is validated and the DB is queried to
    verify the user exists and is not banned.  Only after successful
    authentication is the connection added to the broadcast manager, so
    unauthenticated clients never receive any order data.  Failed auth
    results in an immediate close with code 4001 (auth) or 4003 (banned).
    """
    # Accept the WebSocket handshake first — required by the ASGI protocol
    # before any data frames can be exchanged.
    await websocket.accept()

    # Wait for the auth message with a short timeout and size limit.
    import json as _json
    _WS_MAX_AUTH_SIZE = 8192  # 8KB max for auth frame
    try:
        raw = await asyncio.wait_for(websocket.receive_text(), timeout=10)
        if len(raw) > _WS_MAX_AUTH_SIZE:
            await websocket.close(code=4001)
            return
        msg = _json.loads(raw)
        token = msg.get("token") if isinstance(msg, dict) and msg.get("type") == "auth" else None
    except Exception as e:
        logger.debug("WS auth frame parse failed: %s: %s", type(e).__name__, e)
        await websocket.close(code=4001)
        return

    if not token:
        await websocket.close(code=4001)
        return

    try:
        payload = decode_token(token)
        user_id = payload.get("sub")
    except Exception as e:
        logger.debug("WS token decode failed: %s: %s", type(e).__name__, e)
        await websocket.close(code=4001)
        return

    if not user_id:
        await websocket.close(code=4001)
        return

    # Check if access token has been revoked (logout)
    from app.services.auth import is_token_blacklisted
    jti = payload.get("jti")
    if jti:
        try:
            if await is_token_blacklisted(jti):
                await websocket.close(code=4001)
                return
        except Exception as e:
            # Redis down — allow connection, token expiry is the fallback.
            # Logged at WARNING so ops can detect silent fail-open windows.
            logger.warning(
                "WS blacklist check skipped (Redis unavailable): %s: %s",
                type(e).__name__, e,
            )

    # Query DB to verify user exists and is not banned
    # Note: JWT sub contains discord_id (string), not UUID user ID
    from app.database import async_session
    from app.models.user import User
    try:
        async with async_session() as session:
            result = await session.execute(
                select(User).where(User.discord_id == user_id)
            )
            user = result.scalar_one_or_none()
    except Exception:
        await websocket.close(code=4001)
        return

    if user is None:
        await websocket.close(code=4001)
        return

    if getattr(user, "is_banned", False):
        await websocket.close(code=4003)
        return

    # Authentication passed — register with broadcast manager.
    # No data is sent to the client until this point.
    await manager.connect(websocket, user_id, roles=user.roles or [], account_id=user.id)
    _WS_MAX_MSG_SIZE = 65536  # 64KB max per message
    try:
        while True:
            data = await websocket.receive_text()
            if len(data) > _WS_MAX_MSG_SIZE:
                await websocket.close(code=1009)  # Message Too Big
                break
    except WebSocketDisconnect:
        pass
    finally:
        # Always disconnect — previously the size-limit `break` path leaked
        # the connection in active_connections (counted toward per-user cap
        # and caused future broadcasts to a dead socket).
        manager.disconnect(websocket, user_id)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
