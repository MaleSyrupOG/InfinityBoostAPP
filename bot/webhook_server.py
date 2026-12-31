import logging
import time
from aiohttp import web
import webhook_handlers
from webhook_handlers import (
    handle_order_complete,
    handle_order_created,
    handle_booster_payout,
    handle_notification,
    handle_new_application,
    handle_application_result,
    handle_new_advertiser_application,
    handle_advertiser_application_result,
    handle_new_review,
    handle_screenshots_changed,
    handle_tracking_update,
    handle_admin_notice,
    handle_payment_details,
    handle_dispute_created,
    handle_dispute_resolved,
    handle_user_ban,
    handle_user_kick,
    handle_roll_state, handle_team_update, handle_assignment_update, handle_raid_update,
    handle_advertiser_payout_sent,
    handle_payment_initiated,
    handle_payment_confirmed,
    handle_payout_confirmed_admin,
    handle_payment_stale,
    handle_payment_flagged,
    handle_sla_alert,
    handle_stuck_order,
    handle_recovery_scan,
    handle_review_reminder,
    handle_role_change,
    _verify_api_key,
)

logger = logging.getLogger(__name__)


class WebhookRateLimiter:
    """Simple in-memory sliding-window rate limiter for webhook requests without the bot key."""

    def __init__(self, max_requests: int = 100, window_seconds: int = 60):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._requests: dict[str, list[float]] = {}

    def is_allowed(self, client_ip: str) -> bool:
        now = time.time()
        timestamps = self._requests.get(client_ip)
        if timestamps is None:
            timestamps = []
            self._requests[client_ip] = timestamps
        # Prune expired entries
        cutoff = now - self.window_seconds
        self._requests[client_ip] = timestamps = [
            t for t in timestamps if t > cutoff
        ]
        if not timestamps:
            del self._requests[client_ip]
            # Empty after pruning — allow the request and re-insert
            self._requests[client_ip] = [now]
            return True
        if len(timestamps) >= self.max_requests:
            return False
        timestamps.append(now)
        return True


_webhook_rate_limiter = WebhookRateLimiter()


@web.middleware
async def rate_limit_middleware(request: web.Request, handler):
    """Enforce per-IP rate limiting on every request that does not carry the bot key.

    The backend sends all of them from one address, and every roll is one: a
    limit on it would lose the state of a round.
    """
    client_ip = request.remote or "unknown"
    if not _verify_api_key(request.headers.get("X-Bot-Key")) and not _webhook_rate_limiter.is_allowed(client_ip):
        return web.json_response({"error": "Rate limit exceeded"}, status=429)
    return await handler(request)


async def _health(_request):
    """Liveness probe used by Docker healthcheck. No auth (private network only). `discord` is for the monitoring of the backend: out of
    Discord it still answers here, and starting it again would not bring Discord back."""
    return web.json_response({"status": "ok", "discord": webhook_handlers._bot.in_discord})


def create_webhook_app(*middlewares):
    """Build the same webhook routes for the gateway and the isolated demo."""
    app = web.Application(middlewares=[rate_limit_middleware, *middlewares])
    # Health endpoint must be defined BEFORE the rate-limited routes hit
    # — middleware applies to all paths, but the path "/health" is not in the
    # webhook prefix so the rate limiter's allowance check is fine. Kept
    # minimal: no DB or Discord calls — it says that the HTTP server is alive, and if the bot is in Discord.
    app.router.add_get("/health", _health)
    app.router.add_post("/webhook/order-complete", handle_order_complete)
    app.router.add_post("/webhook/order-created", handle_order_created)
    app.router.add_post("/webhook/booster-payout", handle_booster_payout)
    app.router.add_post("/webhook/notification", handle_notification)
    app.router.add_post("/webhook/new-application", handle_new_application)
    app.router.add_post("/webhook/application-result", handle_application_result)
    app.router.add_post("/webhook/new-advertiser-application", handle_new_advertiser_application)
    app.router.add_post("/webhook/advertiser-application-result", handle_advertiser_application_result)
    app.router.add_post("/webhook/new-review", handle_new_review)
    app.router.add_post("/webhook/screenshot-uploaded", handle_screenshots_changed)
    app.router.add_post("/webhook/screenshot-deleted", handle_screenshots_changed)
    app.router.add_post("/webhook/tracking-update", handle_tracking_update)
    app.router.add_post("/webhook/admin-notice", handle_admin_notice)
    app.router.add_post("/webhook/payment-details", handle_payment_details)
    app.router.add_post("/webhook/dispute-created", handle_dispute_created)
    app.router.add_post("/webhook/dispute-resolved", handle_dispute_resolved)
    app.router.add_post("/webhook/user-ban", handle_user_ban)
    app.router.add_post("/webhook/user-kick", handle_user_kick)
    app.router.add_post("/webhook/assignment-update", handle_assignment_update)
    app.router.add_post("/webhook/team-update", handle_team_update)
    app.router.add_post("/webhook/roll-state", handle_roll_state)
    app.router.add_post("/webhook/raid-update", handle_raid_update)
    app.router.add_post("/webhook/payment-initiated", handle_payment_initiated)
    app.router.add_post("/webhook/advertiser-payout-sent", handle_advertiser_payout_sent)
    app.router.add_post("/webhook/payment-confirmed", handle_payment_confirmed)
    app.router.add_post("/webhook/payout-confirmed-admin", handle_payout_confirmed_admin)
    app.router.add_post("/webhook/payment-stale", handle_payment_stale)
    app.router.add_post("/webhook/payment-flagged", handle_payment_flagged)
    app.router.add_post("/webhook/sla-alert", handle_sla_alert)
    app.router.add_post("/webhook/stuck-order", handle_stuck_order)
    app.router.add_post("/webhook/recovery-scan", handle_recovery_scan)
    app.router.add_post("/webhook/review-reminder", handle_review_reminder)
    app.router.add_post("/webhook/role-change", handle_role_change)

    return app


async def start_webhook_server():
    runner = web.AppRunner(create_webhook_app())
    await runner.setup()
    # Binds to 0.0.0.0 intentionally: required for Docker inter-container networking.
    # Access is restricted via BOT_API_KEY authentication on every handler.
    site = web.TCPSite(runner, "0.0.0.0", 8080)
    await site.start()
    logger.info("[Webhook] Server started on port 8080")
