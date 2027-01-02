"""Private helper functions shared across orders sub-modules.

Contains bot webhook notifiers, tier/milestone processors, queue fetchers,
and utility functions used by multiple endpoint modules.
"""
import logging
from dataclasses import dataclass, field

from datetime import datetime
from uuid import UUID
from fastapi import BackgroundTasks
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import selectinload

from app.websocket import QUEUE, ROLLS, manager
from app.models.order import (
    FORMER_BOOSTER_STATUSES, Order, OrderBooster, OrderBoosterStatus, OrderStatus,
)
from app.models.service import Service
from app.models.user import User
from app.models.marketing import (
    AdvertiserTier, TierChangeTrigger, TIER_ORDER,
    CUSTOMER_TIER_ORDER, CustomerLoyaltyTierConfig, CustomerMilestoneAchievement, CustomerMilestoneConfig, TierConfig, normalize_customer_tier,
    normalize_milestone,
)
from app.models.notification import NotificationType
from app.permissions import MANAGE_ORDERS, has_permission, refuse_unless_can
from app.services.bot_webhook import TICKET_RETRIES, tell_bot
from app.services.commission_service import format_rate_display, order_rate_bp, tier_rate
from app.services.tier_service import evaluate_advertiser, assign_tier, get_active_configs
from app.services.customer_tier_service import (
    evaluate_customer_loyalty, assign_customer_tier, get_active_loyalty_configs, orders_that_count,
)
from app.services.customer_milestone_service import apply_milestone_reward, check_and_award_milestones
from app.services.notification_service import notify_booster_assigned, notify_order_status_change, notify_person
from app.services.order_notices import everybody_in
from app.services.push_service import push_soon
from app.services.assembly_service import SAID_YES, booster_share, filled_team_slots, free_roles
from app.services.team_sync import tell_customer, tell_leader
from app.wording import percent

logger = logging.getLogger(__name__)

# What OrderDetailResponse shows. Read before: an answer cannot go to the database while it is written.
ORDER_DETAIL = (
    selectinload(Order.customer),
    selectinload(Order.booster),
    selectinload(Order.service).selectinload(Service.options),
    selectinload(Order.service).selectinload(Service.game),
    selectinload(Order.order_boosters).selectinload(OrderBooster.booster),
)


def may_open(order: Order, user: User) -> bool:
    """Who can open the page of an order: whoever is in it, and the admins of the orders. Not a booster who left it, nor the ones of a
    seat of a raid run: they read the run, which does not say what each customer paid. The order comes with its places."""
    if order.raid_run_id:
        return user.id == order.customer_id or has_permission(user, MANAGE_ORDERS)
    return has_permission(user, MANAGE_ORDERS) or user.id in (order.customer_id, order.booster_id, order.advertiser_id) or any(
        ob.booster_id == user.id and ob.status not in FORMER_BOOSTER_STATUSES for ob in order.order_boosters
    )


def has_taken(order: Order, user: User) -> bool:
    """Does this booster do the order, or did they? Not whoever was only invited, nor the winner of a roll who has not answered. The order comes
    with its places. An old one can have a booster without a place."""
    place = next((one for one in order.order_boosters if one.booster_id == user.id), None)
    return place.status in SAID_YES if place else order.booster_id == user.id


def reads_who_bought_it(user: User):
    """Condition: the orders where this person reads the name of the customer, without being an admin (for_a_booster)."""
    places = select(OrderBooster.order_id).where(OrderBooster.booster_id == user.id)
    return or_(
        Order.customer_id == user.id, Order.advertiser_id == user.id, Order.id.in_(places.where(OrderBooster.status.in_(SAID_YES))),
        and_(Order.booster_id == user.id, Order.id.not_in(places)),
    )


# What an answer with an order says of whoever buys, besides the character and what they ask for
WHO_BUYS = {
    "customer_id", "customer", "customer_discord_username", "customer_discord_avatar", "discord_channel_id", "gold_paid",
    "reorder_from_id",  # whoever did that one knows who bought it
}
# What its page says to its booster only while it has to be paid
UNTIL_IT_IS_PAID = {"gold_paid", "payment_submitted_at"}


def for_a_booster(answer: BaseModel, order: Order, user: User, *, taken: bool) -> BaseModel:
    """The same answer, once it is written, with what a booster reads of whoever buys: nothing before they take the order, and then who it is,
    as in its ticket of Discord. Whoever bought or booked the order, and the admins of the orders, read all of it."""
    if has_permission(user, MANAGE_ORDERS) or user.id in (order.customer_id, order.advertiser_id):
        return answer
    left_out = set() if taken else WHO_BUYS
    if order.status != OrderStatus.PENDING:
        left_out = left_out | UNTIL_IT_IS_PAID
    for name in left_out:
        if name in type(answer).model_fields:
            setattr(answer, name, None)
    return answer


def refuse_unless_opens(order: Order, user: User) -> None:
    if not may_open(order, user):
        refuse_unless_can(user, MANAGE_ORDERS, "Access denied")


@dataclass
class Earned:
    """What an order gives when it ends, besides its gold, for announce_end to tell once it is saved."""
    tiers: list[tuple[User, str, str | None, str]] = field(default_factory=list)  # as tell_new_tier takes them
    milestones: list[CustomerMilestoneAchievement] = field(default_factory=list)


async def _process_advertiser_tier(
    db: AsyncSession, order: Order, earned: Earned, advertiser: "User | None" = None,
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

        # Only up: nobody goes down by itself, however few orders they have now. An admin can change it by hand.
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
                advertiser.id, old_tier.value, evaluated_tier.value, order.order_number,
            )
            new_tier = next(c for c in await get_active_configs(db) if c.tier_level == evaluated_tier)
            earned.tiers.append(news_of_a_tier(advertiser, new_tier))
    except Exception:
        logger.exception("Tier processing failed for advertiser_id=%s", order.advertiser_id)


async def _process_customer_loyalty_tier(
    db: AsyncSession, order: Order, earned: Earned, customer: "User | None" = None,
) -> None:
    """Evaluate and promote customer loyalty tier on order completion.

    Based on the completed orders that count, since the first one. Only promotes, never demotes.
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
                customer.id, current_tier.value, evaluated_tier.value, order.order_number,
            )
            new_tier = next(c for c in await get_active_loyalty_configs(db) if c.tier_level == evaluated_tier)
            earned.tiers.append(news_of_a_loyalty_tier(customer, new_tier))
    except Exception:
        logger.exception("Customer loyalty tier processing failed for customer_id=%s", order.customer_id)


async def _process_customer_milestones(
    db: AsyncSession, order: Order, earned: Earned, completed_count: int | None = None,
    customer: "User | None" = None,
) -> None:
    """Evaluate and award customer milestones on order completion.

    Checks if the customer's completed order count crosses any milestone thresholds.
    Awards milestones and applies their rewards. announce_earned tells them.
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
            completed_count = await orders_that_count(db, order.customer_id)
        new_achievements = await check_and_award_milestones(
            db, order.customer_id, completed_count, order_id=order.id,
        )

        for achievement in new_achievements:
            await apply_milestone_reward(db, achievement)
            logger.info(
                "Customer %s achieved milestone %s on order %s",
                customer.id, normalize_milestone(achievement.milestone), order.order_number,
            )
        earned.milestones += new_achievements

    except Exception:
        logger.exception("Customer milestone processing failed for customer_id=%s", order.customer_id)


TIER_PROGRESS = "/advertiser/tier/history"


def news_of_a_tier(advertiser: User, tier: TierConfig) -> tuple[User, str, str | None, str]:
    """For tell_new_tier: an advertiser has this one now, whoever gave it to them."""
    return advertiser, tier.display_name, f"so you earn {format_rate_display(tier.commission_rate_bp)} of the orders that you book from now on", \
        TIER_PROGRESS


def news_of_a_loyalty_tier(customer: User, tier: CustomerLoyaltyTierConfig) -> tuple[User, str, str | None, str]:
    """The same of a customer."""
    off = tier.discount_percentage
    return customer, tier.display_name, f"so your next orders cost {percent(off)} less" if off else None, "/dashboard"


async def tell_new_tier(
    db: AsyncSession, person: User, tier: str, gives: str | None, url: str, tasks: BackgroundTasks, order: Order | None = None,
) -> None:
    """After the commit. `url` is the page of their tier, and it is what the bell of an advertiser opens: the page of the order says nothing of
    it. So does the one of a customer if an admin changed it, and no order."""
    await notify_person(
        db, person, NotificationType.MILESTONE_ACHIEVED, f"You Are {tier} Now", f"You are {tier} now{f', {gives}' if gives else ''}.", tasks,
        order=order, url=url, bell_opens_url=order is None or url == TIER_PROGRESS,
    )


async def announce_earned(db: AsyncSession, order: Order, earned: Earned, tasks: BackgroundTasks) -> None:
    """After the commit: what an order gave when it ended is told, once each, to whoever got it."""
    for news in earned.tiers:
        await tell_new_tier(db, *news, tasks, order)
    if not earned.milestones:
        return
    # What each one says is in its settings, next to the reward: the owner changes both. One that has just been turned
    # off is here too, because it was given.
    settings_of = {config.milestone: config for config in await db.scalars(select(CustomerMilestoneConfig).where(
        CustomerMilestoneConfig.milestone.in_([achievement.milestone for achievement in earned.milestones]),
    ))}
    customer = await db.get(User, order.customer_id)
    page, shown = "/dashboard?section=milestones", []
    for achievement in earned.milestones:
        config = settings_of[achievement.milestone]
        one = {
            "milestone": normalize_milestone(achievement.milestone), "label": config.label, "icon": config.icon or "",
            "reward_type": achievement.reward_type or "recognition", "reward_value": achievement.reward_value or 0,
            "description": config.description or f"You achieved the {config.label} milestone.",
        }
        shown.append(one)
        await notify_person(
            db, customer, NotificationType.MILESTONE_ACHIEVED, f"Milestone Achieved: {config.label}", one["description"], tasks,
            order=order, live={"type": "milestone", "data": one}, url=page,
        )

    # One push for all of them
    if len(shown) == 1:
        one, = shown
        title, body, tag = f"{one['icon']} {one['label']}", one["description"], f"milestone-{one['milestone']}"
        data = {"type": "milestone", "milestone": one["milestone"]}
    else:
        bonus = sum(one["reward_value"] for one in shown if one["reward_type"] == "bonus_gold")
        title, tag = f"\U0001f389 {len(shown)} Milestones Achieved", "milestone-batch"
        body = ", ".join(one["label"] for one in shown) + (f" \u2014 {bonus} gold bonus credited" if bonus else "")
        data = {"type": "milestone_batch", "milestones": [one["milestone"] for one in shown]}
    push_soon(user_id=order.customer_id, title=title, body=body, url=page, tag=tag, data=data, require_promotions=True)
    await db.commit()


async def announce_new_order(order: Order) -> None:
    """Tell the web sessions of the staff that an order exists, after the commit of whatever created it.

    The order is saved, so a message that fails is only logged. Every booster and
    advertiser gets it too, so it only says which order: the API gives each one what they may see. A seat of a raid run is no work
    for any of them, so only the admins hear of it.
    """
    try:
        await manager.notify_new_order({
            "id": str(order.id), "order_number": order.order_number, "status": order.status.value,
        }, **({} if order.takes_a_booster else {"audience": {"admin"}}))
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
    await tell_bot("roll-state", state)


async def announce_roll(state: dict) -> None:
    """Tell the web that somebody rolled, after the commit. `state`: roll_state.

    Of most of the rolls a page only needs how many there are. The first one also changes when the round ends (add_roll), and that is read in
    the list of the open rolls: without it the others would see minutes where there are seconds.
    """
    rolls = len(state["rolls"])
    await manager.broadcast({"type": "rolling_update", "data": {
        "order_id": state["order_id"], "order_number": state["order_number"], "rolls": rolls, **({"lists": [ROLLS]} if rolls == 1 else {}),
    }})


async def announce_closed_roll(db: AsyncSession, state: dict, tasks: BackgroundTasks) -> None:
    """Tell the web that a round is over, after the commit, whoever closed it.

    The staff reload their lists, the customer and the winner see the order change,
    a solo winner gets the message that starts the 30 minutes to accept, and whoever
    leads a team the one that asks to build it. They have nothing to accept, so the customer
    hears who they are now. `tasks` are the messages of Discord, for after the answer.
    """
    order_id, number = state["order_id"], state["order_number"]
    await manager.broadcast({"type": "rolling_update", "data": {"order_id": order_id, "order_number": number, "lists": [QUEUE, ROLLS]}})

    order, service = (await db.execute(
        select(Order, Service)
        .outerjoin(Service, Service.id == Order.service_id)
        .where(Order.id == UUID(order_id))
        .execution_options(populate_existing=True)
    )).one()
    people = await everybody_in(db, order.id)
    booster_id = str(order.booster_id) if order.booster_id else None
    if state["pending_acceptance"] and booster_id:
        await notify_web_pending_acceptance(
            order_id, number, booster_id, order.sold_as(service), order.total_gold, booster_share(order),
            datetime.fromisoformat(state["invitation_expires_at"]),
        )
    elif state["winner"] and booster_id and order.required_boosters > 1:
        leader = await db.get(User, order.booster_id)
        await tell_leader(db, order, leader)
        await tell_customer(db, order, notify_booster_assigned(db, order, leader.discord_username, tasks))
    await db.commit()  # the pages can take a moment, and need no connection
    await manager.notify_order_update(
        {"id": order_id, "order_number": number, "status": state["status"]}, str(order.customer_id), booster_id,
        lists=[QUEUE, ROLLS], people=people,
    )


async def announce_roll_closed_by_request(db: AsyncSession, state: dict, background_tasks: BackgroundTasks) -> None:
    """After the commit of a route that closed a round: the same notices as at its deadline.

    The round is saved, so a notice that fails is only logged: an error would say it is still open.
    """
    background_tasks.add_task(notify_bot_roll_state, state)
    try:
        await announce_closed_roll(db, state, background_tasks)
        # It read the order, and get_db ends after the background tasks: a transaction
        # left open would keep its connection for as long as the bot takes to answer.
        await db.commit()
    except Exception as e:
        await db.rollback()
        logger.error("Could not announce the closed roll of %s: %s", state["order_number"], e, exc_info=True)


async def notify_bot_assignment(order_number: str, action: str, booster_discord_id: str | None) -> None:
    """Tell the bot what the winner of a solo roll answered: "accepted", "declined", or "expired" if nothing.

    Only "accepted" is repeated when it does not arrive: it opens the order's
    ticket. The bot ignores a repeated notice.
    """
    await tell_bot("assignment-update", {
        "order_number": order_number, "action": action, "booster_discord_id": booster_discord_id,
    }, again_after=TICKET_RETRIES if action == "accepted" else ())


async def announce_assigned_over_roll(state: dict, background_tasks: BackgroundTasks) -> None:
    """After the commit: the round went away because an admin named the booster.

    The route already tells the customer and the booster that the order changed.
    """
    await manager.broadcast({
        "type": "rolling_update",
        "data": {"order_id": state["order_id"], "order_number": state["order_number"], "lists": [QUEUE, ROLLS]},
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
            Order.takes_a_booster,
        )
        .order_by(Order.created_at.asc())
        .limit(100)
    )
    return list(result.scalars().all())


def _place_of(order: Order, user_id: UUID) -> OrderBooster | None:
    """The place of this booster. Whoever declined or was replaced has none, unless a share was locked for them."""
    return next((
        ob for ob in order.order_boosters
        if ob.booster_id == user_id
        and (ob.payout_amount is not None or ob.status not in FORMER_BOOSTER_STATUSES)
    ), None)


def my_role(order: Order, user_id: UUID) -> str | None:
    """What this booster plays in the order, for their own screens. None if they are not in it, or nobody asked it when they rolled."""
    slot = _place_of(order, user_id)
    return slot.plays if slot else None


def waits_for_answer(order: Order, user_id: UUID) -> bool:
    """Is it kept for this booster until they accept it? Whoever wins a roll has the order already (Order.booster_id)."""
    slot = _place_of(order, user_id)
    return slot is not None and slot.status == OrderBoosterStatus.INVITED


def my_share(order: Order, user_id: UUID) -> int | None:
    """What this booster earns in the order, for their own screens. None if they are not in it."""
    slot = _place_of(order, user_id)
    if slot is None and order.booster_id != user_id:
        return None
    return booster_share(order, slot.payout_amount if slot else None)


def what_it_takes(order: Order) -> dict:
    """What a booster looks at before they take an order, the same while it waits, while it is open for a roll and once they have won it. The
    order comes with its service and with its places."""
    places = order.order_boosters or []
    return {
        "service_name": order.sold_as(order.service),
        "service_category": order.service.category.value if order.service else None,
        "estimated_minutes": order.service.estimated_minutes if order.service else None,
        # The roles of the order, not the ones that its service has today: whoever invites only looks at the order
        "required_roles": order.role_template_override,
        # The panel of the team counts them with it too: a place that is kept for somebody who has not answered yet is not free
        "free_roles": free_roles(order, places),
        "places_taken": filled_team_slots(places),
    }


def _build_queue_fields(order: Order) -> dict:
    """Build the common field dict shared by QueueOrderResponse and
    RecommendedOrderResponse.  Caller can merge additional fields."""
    return {
        "id": order.id,
        "order_number": order.order_number,
        "status": order.status,
        "total_gold": order.total_gold,
        "needs_price": order.needs_price,
        "paid_with_balance": order.paid_with_balance,
        "character_name": order.character_name,
        "character_realm": order.character_realm,
        "character_class": order.character_class,
        "faction": order.faction,
        "region": order.region,
        "notes": order.notes,
        "created_at": order.created_at,
        "scheduled_for": order.scheduled_for,
        "required_boosters": order.required_boosters,
        "assembly_status": order.assembly_status,
        "roll_ends_at": order.roll_ends_at,
        "selected_options": order.selected_options,
        "payout_gold": booster_share(order),
        **what_it_takes(order),
    }


def _compute_delta(current: float | int | None, previous: float | int | None) -> float | None:
    """Compute percentage delta: (current - previous) / previous * 100.

    Returns None if previous is zero/None or current is None.
    """
    if current is None or previous is None or previous == 0:
        return None
    return round((current - previous) / previous * 100, 1)
