"""How long an order waits for its payment, and who is cancelled when it does not arrive.

The end of the wait is stored in the order (payment_due_at), like the end of a roll. It
counts from the moment the customer can pay. An order for a later date (scheduled_for) can be
paid until that time, up to latest_schedule(), and never less than the normal hours. Null: no
deadline. The task that cancels is in main.py.

The time does not run while no character receives the gold of the region and faction of the order (Order.pay_to): its
customer cannot pay. What is stored then is not shown to anybody and cancels nothing, not even at the time that was asked for.
The whole period starts when there is a character (gold_receivers.fill_waiting).
"""
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.audit import AuditAction
from app.models.order import Order, OrderStatus, OrderTransitionHistory, _utc_now_naive
from app.models.raid import RaidSeat
from app.models.user import User
from app.permissions import pays_themselves, refuse_gold_of_ones_own
from app.services.audit_service import log_order_event

# Saved in the history of the order. It is also how the bot knows what to tell the customer.
UNPAID_REASON = "Payment not received before the deadline"


def latest_schedule() -> datetime:
    """The last time an order can be asked for now. Later than this it would stay open, unpaid, with today's price."""
    return _utc_now_naive() + timedelta(days=get_settings().schedule_max_days)


def full_period(
    status: OrderStatus, total_gold: int, gold_paid: int | None, scheduled_for: datetime | None, sales_close_at: datetime | None = None,
) -> datetime | None:
    """The end of a period that starts now. None if the customer has nothing to pay yet, or paid already.

    A seat of a run is not paid after its sales close (`sales_close_at`).

    A reserved time that is near or gone changes nothing: nobody gets less than the normal hours.
    An order made before the limit can have a time beyond it: it is paid within the limit too.
    """
    if status != OrderStatus.PENDING or not total_gold or gold_paid:
        return None
    end = _utc_now_naive() + timedelta(hours=get_settings().payment_deadline_hours)
    if sales_close_at:
        return min(end, sales_close_at)
    return max(end, min(scheduled_for, latest_schedule())) if scheduled_for else end


def restart_period(order: Order) -> None:
    """The customer has to pay from now on: they get the whole time, however old the order is.

    A new order does not need it: the default of the column does the same.
    """
    order.payment_due_at = full_period(
        order.status, order.total_gold, order.gold_paid, order.scheduled_for, order.raid_run.sales_close_at if order.raid_run else None,
    )


def who_else_prices(admin: User, order: Order) -> str | None:
    """Why another admin changes the price of this seat: whoever leads its run gets a part of it. None: they can, or it is no seat. The price of
    any other order is a part of its gold (permissions.who_else_writes)."""
    if order.raid_run and pays_themselves(admin, order.raid_run.leader_id):
        return f"You lead {order.raid_run.name}: another admin, or the owner, changes what a seat of it costs."
    return None


async def set_price(
    db: AsyncSession, order: Order, total_gold: int, admin: User, source: str, *, given_back: int = 0, **details,
) -> bool:
    """Change the price, for every route that can. False: it is the one that the order has already.

    It does not go below what the customer has paid, and the audit log says who changed it, and from where (`source`).
    `given_back`: the gold of a refund that is written down with the price, and that the caller takes off gold_paid later.

    Only the first price starts the period and says whom to pay: a new amount gives no extra time.
    """
    from app.services.gold_receivers import show_one  # it imports what imports this module

    if order.raid_run_id and order.status != OrderStatus.PENDING and total_gold != order.total_gold:
        raise HTTPException(
            409, f"This order is a seat of {order.raid_run.name}, and it is paid: its price does not change. What goes back of it is written when "
                 "the run is closed",
        )
    paid = max(0, (order.gold_paid or 0) - given_back)
    if total_gold < paid:
        raise HTTPException(
            400, f"The price cannot be lower than what the customer has paid: {paid:,}g{' after this refund' if given_back else ''}",
        )
    if total_gold == order.total_gold:
        return False
    await refuse_gold_of_ones_own(db, admin, order)
    if why := who_else_prices(admin, order):
        raise HTTPException(403, why)
    if order.gold_with_advertiser:
        customer, advertiser = await db.get(User, order.customer_id), await db.get(User, order.advertiser_id)
        raise HTTPException(
            409, f"{customer.discord_username} has paid {order.total_gold:,}g to {advertiser.discord_username} already. An admin with "
                 "Manage Payments records the hand-over first, and then the price can change.",
        )
    before, order.total_gold = order.total_gold, total_gold
    if not before:
        restart_period(order)
        await show_one(db, order)
    await log_order_event(db, AuditAction.ORDER_PRICE_SET, order, admin, details={
        "old_total_gold": before, "new_total_gold": total_gold, "source": source, **details,
    })
    return True


def waits_for_receiver(order: Order) -> bool:
    """Its customer cannot pay, because nobody receives that gold. Not whoever sent some: an admin told them whom to pay."""
    return (
        order.status == OrderStatus.PENDING and order.total_gold > 0 and not order.pay_to_character
        and not order.gold_paid and order.payment_submitted_at is None
    )


def asks_for_gold(order: Order) -> bool:
    """Its customer has something to send now, and somebody to send it to: only then can they say in its ticket that they did."""
    return (
        order.status == OrderStatus.PENDING and order.total_gold > (order.gold_paid or 0) and order.payment_submitted_at is None
        and not waits_for_receiver(order)
    )


def shown_deadline(order: Order) -> datetime | None:
    """Until when it can be paid, for whatever says it: the pages, the ticket, the emails. None: no time runs."""
    return None if waits_for_receiver(order) else order.payment_due_at


def refuse_without_price(order: Order) -> None:
    """Nothing paid of nothing due is not a paid order: a custom request needs its price first."""
    if order.needs_price:
        raise HTTPException(400, "This order has no price yet. It needs one before it can be paid or confirmed.")


def overdue() -> tuple:
    """Conditions on Order: who is cancelled now. The only place that says it.

    Not whoever says they paid, paid a part, or waits for a price or for a character to pay (waits_for_receiver), nor who was told
    not to send the gold of a seat yet. An order for a later date needs no condition here: its payment_due_at already waits for it.
    """
    return (
        Order.status == OrderStatus.PENDING,
        Order.payment_due_at < _utc_now_naive(),
        Order.payment_submitted_at.is_(None),
        or_(Order.gold_paid == 0, Order.gold_paid.is_(None)),
        Order.total_gold > 0,
        Order.pay_to_character.is_not(None),
        ~exists().where(RaidSeat.order_id == Order.id, RaidSeat.told_to_wait).correlate(Order),
    )


def cancelled_since(age: timedelta):
    """Condition on Order: it was cancelled not longer ago than that, by anybody."""
    return (
        select(OrderTransitionHistory.id)
        .where(
            OrderTransitionHistory.order_id == Order.id,
            OrderTransitionHistory.to_value == OrderStatus.CANCELLED.value,
            OrderTransitionHistory.created_at > _utc_now_naive() - age,
        )
        .correlate(Order)
        .exists()
    )


def payment_expired():
    """Condition on Order: the deadline cancelled it, not a person."""
    return (
        select(OrderTransitionHistory.id)
        .where(
            OrderTransitionHistory.order_id == Order.id,
            OrderTransitionHistory.to_value == OrderStatus.CANCELLED.value,
            OrderTransitionHistory.reason == UNPAID_REASON,
        )
        .correlate(Order)
        .exists()
    )
