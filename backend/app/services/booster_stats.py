"""Keeps ``User.total_completed`` equal to the orders a booster really completed."""
from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.order import SENT, Order, OrderBooster, OrderBoosterStatus, OrderStatus
from app.models.user import User

# A seat that was only offered (INVITED), turned down (DECLINED) or handed over
# (REASSIGNED) earns no credit. ACCEPTED and ACTIVE are listed because the count
# runs when the order closes, just before the settlement marks them COMPLETED.
CREDITED_SEATS = (
    OrderBoosterStatus.ACCEPTED,
    OrderBoosterStatus.ACTIVE,
    OrderBoosterStatus.COMPLETED,
)


def counts_for_acceptance():
    """Which places count for the acceptance rate, whether they were accepted or not.

    Not the ones handed over, nor an invitation that Discord could not deliver and nobody
    answered. The winner of a roll has no `delivery`: they rolled for the order.
    """
    return and_(
        OrderBooster.status != OrderBoosterStatus.REASSIGNED,
        or_(OrderBooster.delivery.is_(None), OrderBooster.delivery == SENT),
    )


def _completed_orders_of_user():
    """Completed orders where the user holds a credited seat or is the order's booster."""
    credited_seat = (
        exists()
        .where(
            OrderBooster.order_id == Order.id,
            OrderBooster.booster_id == User.id,
            OrderBooster.status.in_(CREDITED_SEATS),
        )
        .correlate(Order, User)
    )
    return (
        select(func.count())
        .select_from(Order)
        .where(
            Order.status == OrderStatus.COMPLETED,
            or_(Order.booster_id == User.id, credited_seat),
        )
        .correlate(User)
        .scalar_subquery()
    )


async def refresh_completed_counts(db: AsyncSession, order: Order) -> None:
    """Recount ``total_completed`` for every booster attached to ``order``.

    Call it when the order becomes COMPLETED. It counts instead of adding one,
    so calling it twice, or after a missed update, still leaves the right number.
    """
    await db.flush()

    booster_ids = set(
        await db.scalars(select(OrderBooster.booster_id).where(OrderBooster.order_id == order.id))
    )
    if order.booster_id:
        booster_ids.add(order.booster_id)
    if not booster_ids:
        return

    rows = await db.execute(
        select(User, _completed_orders_of_user()).where(User.id.in_(booster_ids))
    )
    for user, completed in rows.all():
        user.total_completed = completed
    await db.flush()
