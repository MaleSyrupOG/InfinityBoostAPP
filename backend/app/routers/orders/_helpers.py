"""Private helper functions shared across orders sub-modules.

Contains bot webhook notifiers, tier/milestone processors, queue fetchers,
and utility functions used by multiple endpoint modules.
"""
import asyncio
import logging

import httpx
from datetime import datetime, timedelta, timezone
from uuid import UUID
from fastapi import BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.websocket import manager
from app.models.order import (
    FORMER_BOOSTER_STATUSES, Order, OrderStatus, OrderRoll, OrderBooster, OrderBoosterStatus, _utc_now_naive,
)
from app.models.service import Service
from app.models.user import User
from app.models.marketing import (
    AdvertiserTier, TierChangeTrigger, TIER_ORDER,
    CUSTOMER_TIER_ORDER, CustomerMilestoneConfig, normalize_customer_tier, normalize_milestone,
)
from app.services.commission_service import order_rate_bp, tier_rate
from app.services.tier_service import evaluate_advertiser, assign_tier, get_active_configs
from app.services.customer_tier_service import (
    evaluate_customer_loyalty, assign_customer_tier, get_active_loyalty_configs, get_customer_completed_count,
)
from app.services.customer_milestone_service import apply_milestone_reward, check_and_award_milestones
from app.services.notification_service import notify_order_status_change
from app.services.push_service import send_push_notification
from app.services.recommendation_service import _compute_filled_roles
from app.services.assembly_service import booster_share
from app.services.team_sync import tell_leader

logger = logging.getLogger(__name__)

# What OrderDetailResponse shows. Read before: an answer cannot go to the database while it is written.
ORDER_DETAIL = (
    selectinload(Order.customer),
    selectinload(Order.booster),
    selectinload(Order.service).selectinload(Service.options),
    selectinload(Order.service).selectinload(Service.game),
    selectinload(Order.order_boosters).selectinload(OrderBooster.booster),
)

_settings = get_settings()
BOT_WEBHOOK_URL = _settings.bot_webhook_url
FRONTEND_URL = _settings.frontend_url


async def _process_advertiser_tier(
    db: AsyncSession, order: Order, advertiser: "User | None" = None,
) -> None:
    """Evaluate and promote advertiser tier on order completion.

    Writes down the rate that the order is paid at, then evaluates tier
    via tier_service (30-day metrics). Promotes if qualified for a higher tier.
    Wrapped in try/except -- order completion must never fail due to tier processing.

    Args:
        advertiser: Pre-loaded User to avoid redundant query. Loaded from DB if not provided.
    """
    if not order.advertiser_id:
        return

    try:
        if advertiser is None:
            advertiser_result = await db.execute(select(User).where(User.id == order.advertiser_id))
            advertiser = advertiser_result.scalar_one_or_none()
        if not advertiser:
            return

        # The one that it saved when it was made. Only an order without it takes the one of now.
        order.commission_rate_at_completion = order_rate_bp(order, await tier_rate(db, advertiser.advertiser_tier)) / 10000

        # Evaluate tier based on 30-day metrics
        evaluated_tier = await evaluate_advertiser(db, order.advertiser_id)

        # Normalize current tier for comparison
        raw_old_tier = advertiser.advertiser_tier
        old_tier = AdvertiserTier(raw_old_tier) if isinstance(raw_old_tier, str) else raw_old_tier

        # Only promote, never demote (demotion handled by background task with grace period)
        if TIER_ORDER.index(evaluated_tier) > TIER_ORDER.index(old_tier):
            history = await assign_tier(
                db=db,
                user_id=order.advertiser_id,
                new_tier=evaluated_tier,
                trigger=TierChangeTrigger.ORDER_COMPLETION,
                reason=f"Promoted on order completion (order {order.order_number})",
            )
            logger.info(
                "Advertiser %s promoted %s -> %s on order %s",
                advertiser.discord_username, old_tier.value, evaluated_tier.value, order.order_number,
            )
            # Notify via Discord bot webhook (fire-and-forget)
            try:
                new_tier = next(c for c in await get_active_configs(db) if c.tier_level == evaluated_tier)
                async with httpx.AsyncClient() as client:
                    await client.post(
                        f"{BOT_WEBHOOK_URL}/webhook/advertiser-tier-upgrade",
                        json={
                            "discord_id": advertiser.discord_id,
                            "discord_username": advertiser.discord_username,
                            "old_tier": old_tier.value,
                            "new_tier": evaluated_tier.value,
                            "new_tier_label": new_tier.display_name,
                            "new_rate": new_tier.commission_rate_bp / 10000,
                        },
                        headers={"X-Bot-Key": get_settings().bot_api_key},
                        timeout=10.0,
                    )
            except Exception as e:
                logger.warning("Failed to notify bot of tier upgrade for %s: %s", advertiser.discord_username, e)
    except Exception:
        logger.exception("Tier processing failed for advertiser_id=%s", order.advertiser_id)


async def _process_customer_loyalty_tier(
    db: AsyncSession, order: Order, customer: "User | None" = None,
) -> None:
    """Evaluate and promote customer loyalty tier on order completion.

    Based on lifetime completed order count. Only promotes, never demotes.
    Wrapped in try/except -- order completion must never fail due to tier processing.

    Args:
        customer: Pre-loaded User to avoid redundant query. Loaded from DB if not provided.
    """
    if not order.customer_id:
        return

    try:
        if customer is None:
            customer_result = await db.execute(select(User).where(User.id == order.customer_id))
            customer = customer_result.scalar_one_or_none()
        if not customer:
            return

        evaluated_tier = await evaluate_customer_loyalty(db, order.customer_id)

        current_tier = normalize_customer_tier(customer.customer_loyalty_tier)

        if CUSTOMER_TIER_ORDER.index(evaluated_tier) > CUSTOMER_TIER_ORDER.index(current_tier):
            await assign_customer_tier(
                db=db,
                user_id=order.customer_id,
                new_tier=evaluated_tier,
                trigger=TierChangeTrigger.ORDER_COMPLETION,
                reason=f"Promoted after completing order {order.order_number}",
            )
            logger.info(
                "Customer %s promoted %s -> %s on order %s",
                customer.discord_username, current_tier.value, evaluated_tier.value, order.order_number,
            )
            # Notify via Discord bot webhook (fire-and-forget)
            try:
                new_tier = next(c for c in await get_active_loyalty_configs(db) if c.tier_level == evaluated_tier)
                async with httpx.AsyncClient() as client:
                    await client.post(
                        f"{BOT_WEBHOOK_URL}/webhook/customer-tier-upgrade",
                        json={
                            "discord_id": customer.discord_id,
                            "discord_username": customer.discord_username,
                            "old_tier": current_tier.value,
                            "new_tier": evaluated_tier.value,
                            "new_tier_label": new_tier.display_name,
                            "discount_percentage": new_tier.discount_percentage,
                        },
                        headers={"X-Bot-Key": get_settings().bot_api_key},
                        timeout=10.0,
                    )
            except Exception as e:
                logger.warning("Failed to notify bot of customer tier upgrade for %s: %s", customer.discord_username, e)
    except Exception:
        logger.exception("Customer loyalty tier processing failed for customer_id=%s", order.customer_id)


async def _process_customer_milestones(
    db: AsyncSession, order: Order, completed_count: int | None = None,
    customer: "User | None" = None,
) -> None:
    """Evaluate and award customer milestones on order completion.

    Checks if the customer's completed order count crosses any milestone thresholds.
    Awards milestones, applies rewards, creates notifications, and sends WebSocket/Discord messages.
    Wrapped in try/except -- order completion must never fail due to milestone processing.

    Args:
        completed_count: If provided, reuses the count from the caller to avoid a duplicate query.
    """
    if not order.customer_id:
        return

    try:
        if customer is None:
            customer_result = await db.execute(select(User).where(User.id == order.customer_id))
            customer = customer_result.scalar_one_or_none()
        if not customer:
            return

        if completed_count is None:
            completed_count = await get_customer_completed_count(db, order.customer_id)
        new_achievements = await check_and_award_milestones(
            db, order.customer_id, completed_count, order_id=order.id,
        )

        if not new_achievements:
            return

        # What each one says is in its settings, next to the reward: an admin changes both. One that has just been turned
        # off is here too, because it was given.
        settings_of = {config.milestone: config for config in await db.scalars(select(CustomerMilestoneConfig).where(
            CustomerMilestoneConfig.milestone.in_([achievement.milestone for achievement in new_achievements]),
        ))}
        milestone_data = []
        for achievement in new_achievements:
            await apply_milestone_reward(db, achievement)

            milestone_val = normalize_milestone(achievement.milestone)
            config = settings_of[achievement.milestone]
            label, icon = config.label, config.icon or ""
            description = config.description or f"You achieved the {label} milestone!"

            # In-app notification
            try:
                from app.services.notification_service import create_notification
                from app.models.notification import NotificationType
                await create_notification(
                    db=db,
                    user_id=order.customer_id,
                    notification_type=NotificationType.MILESTONE_ACHIEVED,
                    title=f"Milestone Achieved: {label}",
                    message=description,
                    order_id=order.id,
                )
            except Exception as e:
                logger.warning("Failed to create milestone notification for %s: %s", customer.discord_username, e)

            # WebSocket notification
            try:
                await manager.send_personal(
                    {
                        "type": "milestone",
                        "data": {
                            "milestone": milestone_val,
                            "label": label,
                            "icon": icon,
                            "reward_type": achievement.reward_type or "recognition",
                            "reward_value": achievement.reward_value or 0,
                            "description": description,
                        },
                    },
                    customer.discord_id,
                )
            except Exception as e:
                logger.warning("Failed to send milestone WebSocket for %s: %s", customer.discord_username, e)

            # Discord DM webhook (fire-and-forget)
            try:
                async with httpx.AsyncClient() as client:
                    await client.post(
                        f"{BOT_WEBHOOK_URL}/webhook/customer-milestone",
                        json={
                            "discord_id": customer.discord_id,
                            "discord_username": customer.discord_username,
                            "milestone_label": label,
                            "reward_type": achievement.reward_type or "recognition",
                            "reward_value": achievement.reward_value or 0,
                            "description": description,
                            "icon": icon,
                        },
                        headers={"X-Bot-Key": get_settings().bot_api_key},
                        timeout=10.0,
                    )
            except Exception as e:
                logger.warning("Failed to notify bot of milestone for %s: %s", customer.discord_username, e)

            logger.info(
                "Customer %s achieved milestone %s on order %s",
                customer.discord_username, milestone_val, order.order_number,
            )

            milestone_data.append({
                "val": milestone_val,
                "label": label,
                "icon": icon,
                "description": description,
                "reward_type": achievement.reward_type or "recognition",
                "reward_value": achievement.reward_value or 0,
            })

        # Push notification -- batched for multiple milestones, single for one
        if milestone_data:
            try:
                if len(milestone_data) == 1:
                    md = milestone_data[0]
                    push_title = f"{md['icon']} {md['label']}"
                    push_body = md["description"]
                    push_tag = f"milestone-{md['val']}"
                    push_data = {"type": "milestone", "milestone": md["val"]}
                else:
                    labels = [md["label"] for md in milestone_data]
                    vals = [md["val"] for md in milestone_data]
                    total_bonus = sum(
                        md["reward_value"] for md in milestone_data
                        if md["reward_type"] == "bonus_gold" and md["reward_value"]
                    )
                    push_title = f"\U0001f389 {len(milestone_data)} Milestones Achieved!"
                    body_parts = ", ".join(labels)
                    push_body = f"{body_parts} \u2014 {total_bonus} gold bonus credited!" if total_bonus > 0 else body_parts
                    push_tag = "milestone-batch"
                    push_data = {"type": "milestone_batch", "milestones": vals}

                await send_push_notification(
                    db=db,
                    user_id=order.customer_id,
                    title=push_title,
                    body=push_body,
                    url="/dashboard?section=milestones",
                    tag=push_tag,
                    data=push_data,
                    require_promotions=True,
                )
            except Exception as e:
                logger.warning("Push notification failed for milestone user %s: %s", order.customer_id, e)

    except Exception:
        logger.exception("Customer milestone processing failed for customer_id=%s", order.customer_id)


async def notify_bot_order_complete(order_number: str, customer_discord_id: str, service_name: str, discord_channel_id: str | None):
    """Notify the bot that an order has been completed."""
    try:
        async with httpx.AsyncClient() as client:
            await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/order-complete",
                json={
                    "order_number": order_number,
                    "customer_discord_id": customer_discord_id,
                    "service_name": service_name,
                    "discord_channel_id": discord_channel_id,
                    "frontend_url": FRONTEND_URL
                },
                headers={"X-Bot-Key": get_settings().bot_api_key},
                timeout=10.0
            )
            logger.info("Notified bot of order completion: %s", order_number)
    except httpx.HTTPError as e:
        logger.warning("Failed to notify bot of order completion %s: %s", order_number, e)


async def announce_new_order(order: Order) -> None:
    """Tell the web sessions of the staff that an order exists, after the commit of whatever created it.

    The order is saved, so a message that fails is only logged. Every booster and
    advertiser gets it too, so it only says which order: the API gives each one what they may see.
    """
    try:
        await manager.notify_new_order({
            "id": str(order.id), "order_number": order.order_number, "status": order.status.value,
        })
    except Exception:
        logger.warning("Could not announce the new order %s", order.order_number, exc_info=True)


async def announce_balance(order: Order) -> None:
    """Tell the open pages of the customer that their balance changed: this order used some, or gave it back.

    After the commit, because each page asks again as soon as it hears. The order is saved: a message that fails is
    only logged.
    """
    if not order.balance_used:
        return
    try:
        await manager.send_personal({"type": "balance_update", "data": {}}, str(order.customer_id))
    except Exception:
        logger.warning("Could not announce the balance after %s", order.order_number, exc_info=True)


async def announce_imported_orders(count: int) -> None:
    """The same for all the orders of a file, in one message: one each would fill the screen of the staff."""
    try:
        await manager.notify_new_order({"imported": count})
    except Exception:
        logger.warning("Could not announce %d imported orders", count, exc_info=True)


async def tell_paid_with_balance(db: AsyncSession, order: Order) -> None:
    """Tell the customer that their balance paid the order, after the commit that created it.

    The order is saved and the balance spent, so a notice that fails is only logged: with an error
    the customer would buy again. The checkout sends the message of Discord after its answer.
    """
    try:
        async with db.begin_nested():
            await notify_order_status_change(
                db, order, OrderStatus.PENDING, OrderStatus.CONFIRMED, discord_dm=False
            )
    except Exception:
        logger.warning("Could not tell the customer that %s is confirmed", order.order_number, exc_info=True)
    await db.commit()


async def notify_bot_order_created(
    order_number: str,
    customer_discord_id: str,
    service_name: str,
    total_gold: int,
    character_name: str,
    character_realm: str,
    region: str,
    verification_code: str,
):
    """Notify the bot that a new order has been created (to create payment ticket)."""
    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/order-created",
                json={
                    "order_number": order_number,
                    "customer_discord_id": customer_discord_id,
                    "service_name": service_name,
                    "total_gold": total_gold,
                    "character_name": character_name,
                    "character_realm": character_realm,
                    "region": region,
                    "verification_code": verification_code,
                },
                headers={"X-Bot-Key": get_settings().bot_api_key},
                timeout=10.0
            )
            logger.info("Notified bot of new order: %s, status: %s", order_number, response.status_code)
    except httpx.HTTPError as e:
        logger.warning("Failed to notify bot of new order %s: %s", order_number, e)


async def notify_bot_roll_started(order_number: str, roll_ends_at: datetime, total_gold: int, service_name: str):
    """Notify the bot that rolling has started for an order."""
    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/roll-started",
                json={
                    "order_number": order_number,
                    "roll_ends_at": roll_ends_at.isoformat(),
                    "total_gold": total_gold,
                    "service_name": service_name
                },
                headers={"X-Bot-Key": get_settings().bot_api_key},
                timeout=10.0
            )
            response.raise_for_status()
            logger.info("Notified bot of roll start: %s", order_number)
    except httpx.HTTPError as e:
        logger.warning("Failed to notify bot of roll start %s: %s", order_number, e)


async def notify_web_pending_acceptance(
    order_id: str,
    order_number: str,
    booster_id: str,
    service_name: str | None,
    total_gold: int,
    payout_amount: int,
    invitation_expires_at: datetime | None,
) -> None:
    """Tell the winner's web session that the order waits for their answer."""
    await manager.send_personal({
        "type": "booster_assigned",
        "data": {
            "order_id": order_id,
            "order_number": order_number,
            "booster_id": booster_id,
            "service_name": service_name,
            "total_gold": total_gold,
            "payout_amount": payout_amount,
            "invitation_expires_at": invitation_expires_at.isoformat() if invitation_expires_at else None,
        }
    }, booster_id)


async def notify_bot_roll_state(state: dict) -> None:
    """Send the bot the whole round, after the commit: Discord shows what the database says.

    A state that does not arrive is not repeated. The bot reads in its order check a
    closure, a round it does not show and a first roll. A later roll shows with the next state.
    """
    if not BOT_WEBHOOK_URL:
        return
    number = state["order_number"]
    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/roll-state",
                json=state,
                headers={"X-Bot-Key": get_settings().bot_api_key},
                timeout=10.0
            )
            response.raise_for_status()
            logger.info("Sent the roll state of %s to the bot", number)
    except httpx.HTTPError as e:
        logger.warning("Failed to send the roll state of %s to the bot: %s", number, e)


async def announce_closed_roll(db: AsyncSession, state: dict) -> None:
    """Tell the web that a round is over, after the commit, whoever closed it.

    The staff reload their lists, the customer and the winner see the order change,
    a solo winner gets the message that starts the 30 minutes to accept, and whoever
    leads a team the one that asks to build it.
    """
    order_id, number = state["order_id"], state["order_number"]
    await manager.broadcast({"type": "rolling_update", "data": {"order_id": order_id, "order_number": number}})

    order, service = (await db.execute(
        select(Order, Service)
        .outerjoin(Service, Service.id == Order.service_id)
        .where(Order.id == UUID(order_id))
        .execution_options(populate_existing=True)
    )).one()
    booster_id = str(order.booster_id) if order.booster_id else None
    if state["pending_acceptance"] and booster_id:
        await notify_web_pending_acceptance(
            order_id, number, booster_id, order.sold_as(service), order.total_gold, booster_share(order),
            datetime.fromisoformat(state["invitation_expires_at"]),
        )
    elif state["winner"] and booster_id and order.required_boosters > 1:
        await tell_leader(db, order, await db.get(User, order.booster_id))
    await manager.notify_order_update(
        {"id": order_id, "order_number": number, "status": state["status"]}, str(order.customer_id), booster_id,
    )


async def announce_roll_closed_by_request(db: AsyncSession, state: dict, background_tasks: BackgroundTasks) -> None:
    """After the commit of a route that closed a round: the same notices as at its deadline.

    The round is saved, so a notice that fails is only logged: an error would say it is still open.
    """
    background_tasks.add_task(notify_bot_roll_state, state)
    try:
        await announce_closed_roll(db, state)
        # It read the order, and get_db ends after the background tasks: a transaction
        # left open would keep its connection for as long as the bot takes to answer.
        await db.commit()
    except Exception as e:
        await db.rollback()
        logger.error("Could not announce the closed roll of %s: %s", state["order_number"], e, exc_info=True)


# Seconds before the second and the third attempt: enough for a bot that is reconnecting.
_ACCEPTED_RETRY_DELAYS = (1, 3)


async def notify_bot_assignment(order_number: str, action: str, booster_discord_id: str | None) -> None:
    """Tell the bot what the winner of a solo roll answered: "accepted", "declined", or "expired" if nothing.

    Only "accepted" is repeated when it does not arrive: it opens the order's
    ticket. The bot ignores a repeated notice.
    """
    if not BOT_WEBHOOK_URL:
        return

    delays = list(_ACCEPTED_RETRY_DELAYS) if action == "accepted" else []
    while True:
        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    f"{BOT_WEBHOOK_URL}/webhook/assignment-update",
                    json={
                        "order_number": order_number,
                        "action": action,
                        "booster_discord_id": booster_discord_id,
                    },
                    headers={"X-Bot-Key": get_settings().bot_api_key},
                    timeout=10.0
                )
                response.raise_for_status()
                logger.info("Notified bot of assignment %s: %s", action, order_number)
                return
        except httpx.HTTPError as e:
            logger.warning("Failed to notify bot of assignment %s for %s: %s", action, order_number, e)
            refused = isinstance(e, httpx.HTTPStatusError) and e.response.status_code < 500
            if refused or not delays:
                return
        await asyncio.sleep(delays.pop(0))


async def announce_assigned_over_roll(state: dict, background_tasks: BackgroundTasks) -> None:
    """After the commit: the round went away because an admin named the booster.

    The route already tells the customer and the booster that the order changed.
    """
    await manager.broadcast({
        "type": "rolling_update",
        "data": {"order_id": state["order_id"], "order_number": state["order_number"]},
    })
    background_tasks.add_task(notify_bot_roll_state, state)


async def _fetch_queue_orders(db: AsyncSession) -> list[Order]:
    """Fetch CONFIRMED, unassigned orders with services eagerly loaded.

    Shared by the queue listing and the recommendation engine so the
    filter criteria live in exactly one place.
    """
    result = await db.execute(
        select(Order)
        .options(selectinload(Order.service), selectinload(Order.order_boosters))
        .where(
            Order.status == OrderStatus.CONFIRMED,
            Order.booster_id.is_(None),
        )
        .order_by(Order.created_at.asc())
        .limit(100)
    )
    return list(result.scalars().all())


def my_share(order: Order, user_id: UUID) -> int | None:
    """What this booster earns in the order, for their own screens. None if they are not in it."""
    # Whoever declined or was replaced has nothing here, unless a share was locked for them.
    slot = next((
        ob for ob in order.order_boosters
        if ob.booster_id == user_id
        and (ob.payout_amount is not None or ob.status not in FORMER_BOOSTER_STATUSES)
    ), None)
    if slot is None and order.booster_id != user_id:
        return None
    return booster_share(order, slot.payout_amount if slot else None)


def _build_queue_fields(order: Order) -> dict:
    """Build the common field dict shared by QueueOrderResponse and
    RecommendedOrderResponse.  Caller can merge additional fields."""
    svc = order.service
    payout = booster_share(order)

    # The roles of the order, not the ones that its service has today: whoever invites only looks at the order
    required_roles = order.role_template_override

    # Compute filled roles from eagerly loaded order_boosters
    obs = order.order_boosters or []
    filled_roles = _compute_filled_roles(obs) if required_roles else None

    return {
        "id": order.id,
        "order_number": order.order_number,
        "status": order.status,
        "total_gold": order.total_gold,
        "needs_price": order.needs_price,
        "paid_with_balance": order.paid_with_balance,
        "character_name": order.character_name,
        "character_realm": order.character_realm,
        "faction": order.faction,
        "region": order.region,
        "created_at": order.created_at,
        "required_boosters": order.required_boosters,
        "assembly_status": order.assembly_status,
        "roll_ends_at": order.roll_ends_at,
        "selected_options": order.selected_options,
        "service_name": order.sold_as(svc),
        "service_category": svc.category.value if svc else None,
        "estimated_minutes": svc.estimated_minutes if svc else None,
        "payout_gold": payout,
        "required_roles": required_roles,
        "filled_roles": filled_roles,
    }


def _compute_delta(current: float | int | None, previous: float | int | None) -> float | None:
    """Compute percentage delta: (current - previous) / previous * 100.

    Returns None if previous is zero/None or current is None.
    """
    if current is None or previous is None or previous == 0:
        return None
    return round((current - previous) / previous * 100, 1)


def _verify_bot_key(request):
    """Verify bot API key for bot-only endpoints."""
    from fastapi import HTTPException, Request
    import secrets as _secrets
    x_bot_key = request.headers.get("X-Bot-Key")
    if not x_bot_key:
        raise HTTPException(status_code=401, detail="Not authenticated")
    current_settings = get_settings()
    if _secrets.compare_digest(x_bot_key, current_settings.bot_api_key):
        return True
    # During key rotation, accept previous key as fallback
    previous_key = current_settings.previous_bot_api_key
    if previous_key and _secrets.compare_digest(x_bot_key, previous_key):
        return True
    raise HTTPException(status_code=401, detail="Not authenticated")
