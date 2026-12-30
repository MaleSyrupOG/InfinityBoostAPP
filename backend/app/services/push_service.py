"""
Web Push Notification Service

Handles sending push notifications to subscribed users via Web Push API.
"""

import asyncio
import logging
import os
import json
import re
from datetime import datetime, timezone
from uuid import UUID
import requests
from pywebpush import webpush, WebPushException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.models.notification import PushSubscription

logger = logging.getLogger(__name__)

# VAPID configuration
VAPID_PRIVATE_KEY = os.getenv("VAPID_PRIVATE_KEY", "")
VAPID_PUBLIC_KEY = os.getenv("VAPID_PUBLIC_KEY", "")
VAPID_CLAIMS_EMAIL = os.getenv("VAPID_CLAIMS_EMAIL", "admin@infinityboost.me")

# How long the push service of a browser can take to answer.
TIMEOUT_SECONDS = 10

# Where the browsers get their pushes: Google (Chrome, Opera, Samsung), Mozilla, Windows (Edge) and Apple. The address
# comes from whoever subscribes, and this server sends a request to it.
# From https://github.com/pushpad/known-push-services and the documentation of Microsoft and Apple.
PUSH_HOSTS = ("fcm.googleapis.com", "android.googleapis.com", "jmt17.google.com", "updates.push.services.mozilla.com")
PUSH_DOMAINS = (".notify.windows.com", ".push.apple.com")
# The whole text, and nothing that two libraries could read in two ways: no user, no backslash, no other port.
_ENDPOINT = re.compile(r"https://([a-z0-9][a-z0-9.-]*)(?::443)?/[A-Za-z0-9._~:/?#@!$&'()*+,;=%-]*", re.ASCII)


def is_push_service(endpoint: str) -> bool:
    address = _ENDPOINT.fullmatch(endpoint)
    return bool(address) and (address[1] in PUSH_HOSTS or address[1].endswith(PUSH_DOMAINS))


class _OneRequest(requests.Session):
    """A push service answers by itself: a redirect would take the request somewhere that nobody checked."""

    def request(self, *args, **kwargs):
        return super().request(*args, **{**kwargs, "allow_redirects": False})


def _send(**push) -> None:
    with _OneRequest() as session:
        webpush(requests_session=session, **push)


async def send_push_notification(
    db: AsyncSession,
    user_id: UUID,
    title: str,
    body: str,
    url: str | None = None,
    icon: str | None = None,
    badge: str | None = None,
    tag: str | None = None,
    data: dict | None = None,
    require_promotions: bool = False,
) -> dict:
    """
    Send a push notification to all subscribed devices for a user.

    Args:
        db: Database session
        user_id: Target user's ID
        title: Notification title
        body: Notification body text
        url: URL to open when notification is clicked
        icon: Icon URL
        badge: Badge icon URL
        tag: Notification tag (for grouping/replacing)
        data: Additional data payload

    Returns:
        dict with sent, failed counts and any errors
    """
    if not VAPID_PRIVATE_KEY or not VAPID_PUBLIC_KEY:
        logger.debug("VAPID keys not configured, skipping push notification")
        return {"sent": 0, "failed": 0, "error": "VAPID keys not configured"}

    # Get all push subscriptions for this user
    query = select(PushSubscription).where(PushSubscription.user_id == user_id)
    if require_promotions:
        query = query.where(PushSubscription.notify_promotions == True)
    result = await db.execute(query)
    subscriptions = result.scalars().all()

    if not subscriptions:
        return {"sent": 0, "failed": 0, "message": "No subscriptions found"}

    # Build notification payload
    payload = {
        "title": title,
        "body": body,
        "icon": icon or "/icons/icon-192x192.png",
        "badge": badge or "/icons/icon-72x72.png",
        "url": url or "/",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    if tag:
        payload["tag"] = tag
    if data:
        payload["data"] = data

    sent_count = 0
    failed_count = 0
    errors = []
    subscriptions_to_delete = []

    for subscription in subscriptions:
        if not is_push_service(subscription.endpoint):  # saved before this was checked
            subscriptions_to_delete.append(subscription)
            logger.warning("Push subscription is not of a push service, deleting: %s", subscription.id)
            continue

        subscription_info = {
            "endpoint": subscription.endpoint,
            "keys": {
                "p256dh": subscription.p256dh_key,
                "auth": subscription.auth_key
            }
        }

        try:
            # In a thread: it waits for the answer, and the whole API would wait with it.
            await asyncio.to_thread(
                _send,
                subscription_info=subscription_info,
                data=json.dumps(payload),
                vapid_private_key=VAPID_PRIVATE_KEY,
                vapid_claims={"sub": f"mailto:{VAPID_CLAIMS_EMAIL}"},
                timeout=TIMEOUT_SECONDS,
            )
            sent_count += 1

            # Update last used timestamp
            subscription.last_used_at = datetime.now(timezone.utc).replace(tzinfo=None)

        except (WebPushException, requests.RequestException) as e:
            failed_count += 1
            error_msg = str(e)
            errors.append(error_msg)

            # If subscription is expired/invalid (410 Gone, 404 Not Found), mark for deletion
            # `is not None`: a response with an error is false
            if e.response is not None and e.response.status_code in [404, 410]:
                subscriptions_to_delete.append(subscription)
                logger.info("Push subscription expired/invalid, deleting: %s", subscription.id)
            else:
                logger.warning("Failed to send push notification: %s", error_msg)

    # Delete expired subscriptions
    for sub in subscriptions_to_delete:
        await db.delete(sub)

    await db.flush()

    return {
        "sent": sent_count,
        "failed": failed_count,
        "deleted_expired": len(subscriptions_to_delete),
        "errors": errors if errors else None
    }


def in_utc(text: str) -> str:
    """The notification of a phone, or an email, cannot say a time on the clock of who reads it (notification_service.time_mark)."""
    return re.sub(
        r"<t:(\d+):\w>", lambda mark: f"{datetime.fromtimestamp(int(mark[1]), timezone.utc):%d %b %Y, %H:%M} UTC", text,
    )


# Pushes still on their way: asyncio only keeps a weak reference to a task. Each one holds a connection
# to the database while it waits, and a whole team can be invited at once.
on_their_way: set[asyncio.Task] = set()
_a_few_at_once = asyncio.Semaphore(5)


async def _push(notice: dict) -> None:
    from app.database import async_session

    async with _a_few_at_once:
        try:
            async with async_session() as db:
                await send_push_notification(db=db, **notice)
                await db.commit()
        except Exception:
            logger.warning("Could not push %s", notice.get("tag"), exc_info=True)


def push_soon(**notice) -> None:
    """A push on its own, after the commit of what it tells: the push service can take seconds, and nobody waits for it."""
    push = asyncio.create_task(_push({**notice, "body": in_utc(notice["body"])}))
    on_their_way.add(push)
    push.add_done_callback(on_their_way.discard)
