"""Terminal order effects. Call once after a successful, locked status transition."""
import logging
from uuid import UUID

from fastapi import BackgroundTasks
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditAction
from app.models.marketing import Affiliate
from app.models.notification import NotificationType
from app.models.order import (
    ActorType, AssemblyStatus, BoostStep, Order, OrderBooster, OrderBoosterStatus, OrderStatus, _utc_now_naive,
)
from app.models.service import Service
from app.models.user import User
from app.services.assembly_service import share_to_lock
from app.services.audit_service import log_audit_event
from app.services.booster_stats import refresh_completed_counts
from app.services.collected_notices import announce_cancelled, announce_lower_commission, what_the_customer_gets_back
from app.services.collected_orders import collected_by
from app.services.customer_tier_service import orders_that_count
from app.services.dispute_refunds import all_went_back, balance_left, told_by_its_disputes
from app.services.marketing_service import marketing_service
from app.services.notification_service import notify_order_status_change
from app.services import raid_notices, raid_seats
from app.services.owed_gold import announce_owed
from app.services.raid_pay import Parts
from app.services.referral_service import announce_reward, pay_reward
from app.services.roll_service import hand_over
from app.services.state_machine import execute_step_transition
from app.services.team_sync import MY_ORDERS, announce_team, notify_team, tell, tell_customer
from app.routers.orders._helpers import (
    Earned,
    _process_advertiser_tier,
    _process_customer_loyalty_tier,
    _process_customer_milestones,
    announce_balance,
    announce_earned,
)

logger = logging.getLogger(__name__)


async def finish_order(db: AsyncSession, order: Order, actor_type: ActorType, actor_id: UUID | None) -> Earned:
    """An order ends well, with whatever button: its last stage and its gold. announce_end tells it after the commit, with what
    this returns."""
    if order.current_step != BoostStep.COMPLETED:
        await execute_step_transition(
            db=db, order=order, new_step=BoostStep.COMPLETED, actor_type=actor_type, actor_id=actor_id, is_override=True,
        )
    return await settle_completion(db, order)


async def announce_end(
    db: AsyncSession, order: Order, tasks: BackgroundTasks, earned: Earned | None = None, *, by_its_run: bool = False,
    back: Parts | None = None,
) -> None:
    """After the commit: an order was completed or cancelled, and the same people hear it whoever did it.

    The customer reads that it is completed, with the message of Discord that asks for their opinion and closes the
    ticket for them, and then what the order gave them and the others: `earned`, from finish_order, and the reward for a
    friend. A cancelled order gives back its balance, and its pages read it again. The bot writes in Discord that it is
    cancelled, to the customer and to the boosters, because it closes the ticket with the reason. And the admins of the payments
    read who has to be paid for it, or that the gold of a cancelled one goes back, and its advertiser if they kept more than they earned.
    The order is saved, so a notice that fails is only logged.

    A seat of a raid run has its own words, and the others of its run follow. `by_its_run`: it is the run that ended it, and it
    tells the admins once whose gold goes back. One that is completed was closed by its run, which also tells its boosters and who has to be
    paid, once for all of its seats (raid_seats._tell_it_is_over). `back`: what went back of it then.
    """
    completed = order.status == OrderStatus.COMPLETED
    if order.raid_run_id and completed:
        number = order.order_number
        await raid_notices.tell_seat_over(db, order, tasks, back)
        await _announce_what_it_gave(db, order, number, earned, tasks)
        await announce_balance(order)
        return
    if order.raid_run_id:
        await raid_notices.tell_seat_ended(db, order, tasks)
        await announce_balance(order)
        if not by_its_run:
            if order.gold_paid:
                await raid_notices.tell_gold_to_give_back(db, [order.id], tasks)
            await raid_seats.seat_changed(db, order, tasks)
        return
    service = await db.get(Service, order.service_id) if order.service_id else None
    await tell_customer(db, order, notify_order_status_change(
        db, order, OrderStatus.IN_PROGRESS if completed else OrderStatus.PENDING, order.status,
        order.sold_as(service),
        discord_dm=completed, tasks=tasks, note=None if completed else await _where_the_gold_is(db, order),
    ))
    await db.commit()
    if completed:
        await _announce_what_it_gave(db, order, order.order_number, earned, tasks)
    else:
        await announce_balance(order)
        if order.was_collected:
            await announce_cancelled(db, order, tasks)
        # All of it goes back at once, so not while an advertiser has a part: announce_cancelled asks for it. Nor if a dispute said all of it
        if not order.gold_with_advertiser and order.gold_to_give_back > await told_by_its_disputes(db, order):
            await raid_notices.tell_gold_to_give_back(db, [order.id], tasks)
        if order.required_boosters == 1 and order.booster_id:
            await tell(
                db, order, await db.get(User, order.booster_id), "Order Cancelled", f"Order {order.order_number} was cancelled.",
                MY_ORDERS, kind=NotificationType.ORDER_CANCELLED,
            )
            await db.commit()
    if order.required_boosters > 1:
        action = "completed" if completed else "cancel"
        await announce_team(db, order, action)
        tasks.add_task(notify_team, order.order_number, action)
    if completed:
        number = order.order_number
        for announce in (announce_owed, announce_lower_commission):
            try:
                await announce(db, order, tasks)
            except Exception:
                logger.warning("Could not tell who has to be paid for %s, or owes gold", number, exc_info=True)
                await db.rollback()
                await db.refresh(order)


async def _announce_what_it_gave(db: AsyncSession, order: Order, number: str, earned: Earned | None, tasks: BackgroundTasks) -> None:
    try:
        await announce_earned(db, order, earned or Earned(), tasks)
    except Exception:
        logger.warning("Could not tell what %s gave", number, exc_info=True)
        await db.rollback()
        await db.refresh(order)  # the session forgets it with the rollback, and the others still have to hear it
    await announce_reward(db, order, tasks)


async def _where_the_gold_is(db: AsyncSession, order: Order) -> str | None:
    """For the customer of a cancelled order whose advertiser collected it, or did."""
    who = (await collected_by(db, [order])).get(order.id)
    return who and what_the_customer_gets_back(who.name, who.has, who.can_say_paid)


async def settle_completion(db: AsyncSession, order: Order) -> Earned:
    await db.flush()
    earned = Earned()
    if order.required_boosters > 1 and order.takes_a_booster:  # a seat has no team of its own: its run saved who finished it
        order.assembly_status = AssemblyStatus.COMPLETED
        order.assembly_timeout_at = None
    elif order.booster_id:
        # Discord used to name a booster without a slot, and to leave the one they replaced
        # with theirs. The status change has already counted the order, for both.
        await hand_over(db, order, order.booster_id)
        await refresh_completed_counts(db, order)
    # Complete all active/accepted OrderBooster records
    await db.execute(
        update(OrderBooster)
        .where(
            OrderBooster.order_id == order.id,
            OrderBooster.status.in_([OrderBoosterStatus.ACCEPTED, OrderBoosterStatus.ACTIVE])
        )
        .values(status=OrderBoosterStatus.COMPLETED, completed_at=_utc_now_naive())
    )

    # Decline any boosters still in INVITED state (they never participated)
    await db.execute(
        update(OrderBooster)
        .where(
            OrderBooster.order_id == order.id,
            OrderBooster.status == OrderBoosterStatus.INVITED
        )
        .values(status=OrderBoosterStatus.DECLINED)
    )

    # Assembly usually sets amounts. Fill only missing ones (e.g. manual assignment).
    if order.booster_pay_base > 0:
        amount = share_to_lock(order)
        await db.execute(
            update(OrderBooster)
            .where(
                OrderBooster.order_id == order.id,
                OrderBooster.status == OrderBoosterStatus.COMPLETED,
                OrderBooster.payout_amount.is_(None),
            )
            .values(payout_amount=amount)
        )

    # Process affiliate commission if customer was referred. An advertiser is the one who brought them to an order that they
    # book: the affiliate is paid for the ones that the customer makes, and so is the friend (pay_reward).
    if order.total_gold and order.total_gold > 0 and not order.by_advertiser and not await all_went_back(db, order):
        await marketing_service.process_affiliate_commission(
            db, order.id, order.customer_id, order.total_gold
        )

    await pay_reward(db, order)

    # Pre-load users once to avoid redundant queries in tier/milestone processing
    _advertiser = None
    if order.advertiser_id:
        # Serialize simultaneous completions. Lifetime gold is separate from the
        # rolling 30-day eligibility rules in tier_service. The change of status has already locked it, with
        # key_share too: a stronger lock would wait for an order that this advertiser is making.
        _adv_result = await db.execute(
            select(User).where(User.id == order.advertiser_id).with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        )
        _advertiser = _adv_result.scalar_one_or_none()
        if _advertiser and order.total_gold > 0:
            _advertiser.total_advertised_gold += order.total_gold
    _customer = None
    if order.customer_id:
        _cust_result = await db.execute(select(User).where(User.id == order.customer_id))
        _customer = _cust_result.scalar_one_or_none()

    # Process advertiser tier: snapshot rate, accumulate gold, upgrade if threshold crossed
    await _process_advertiser_tier(db, order, earned, advertiser=_advertiser)

    # Process customer loyalty tier: promote if the orders that count reach the next one
    await _process_customer_loyalty_tier(db, order, earned, customer=_customer)

    # Process customer milestones: reuse completed count to avoid duplicate query
    _completed_count = await orders_that_count(db, order.customer_id) if order.customer_id else None
    await _process_customer_milestones(db, order, earned, completed_count=_completed_count, customer=_customer)
    return earned


async def settle_cancellation(
    db: AsyncSession, order: Order, actor: User | None, because: str | None = None
) -> None:
    """`because`: why the app does it by itself, for the Audit Log."""
    if order.raid_run_id:
        order.cancellation_dm_sent = True  # raid_notices.tell_seat_ended says it in Discord too, so the bot does not say it by itself
    if order.was_collected:
        # From now on it says why an admin closed it. What was not found before is no answer to who says later that it was paid
        order.payment_rejection_reason = None
    # The sale, the bundle and then the balances, as an order that is being created does. The history has already
    # locked the user who cancels, in a shared way: both lock the balance with key_share, or each would wait for
    # the other.
    if order.flash_sale_id:
        await marketing_service.give_back_flash_sale(db, order.flash_sale_id)
    if order.bundle_id:
        await marketing_service.give_back_bundle(db, order.bundle_id)
    loyalty, affiliate = await balance_left(db, order)
    await give_balance_back(db, order, actor, because, affiliate=affiliate, loyalty=loyalty)
    await marketing_service.reverse_affiliate_commission(db, order.id)


async def give_balance_back(
    db: AsyncSession, order: Order, actor: User | None, because: str | None, *, affiliate: int, loyalty: int,
) -> None:
    """The balance that paid an order, or a part of it, is of its customer again. The one of an affiliate pays what they owe first."""
    for source, amount, model, key, attr in (
        ("affiliate", affiliate, Affiliate, Affiliate.user_id, "available_balance"), ("loyalty", loyalty, User, User.id, "loyalty_balance"),
    ):
        if amount <= 0:
            continue
        account = (await db.execute(
            select(model).where(key == order.customer_id).with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        )).scalar_one()
        paid = 0
        if source == "affiliate":
            paid = order.paid_a_debt = account.credit(amount)
        else:
            account.loyalty_balance += amount
        await log_audit_event(
            db, action=AuditAction.REFUND_ISSUED, user=actor,
            resource_type="order", resource_id=str(order.id), resource_name=order.order_number,
            details={"type": f"{source}_balance_refund", "refunded_gold": amount,
                     f"new_{source}_balance": getattr(account, attr), **({"paid_what_they_owed": paid} if paid else {}),
                     **({} if actor else {"reason": because})},
        )
