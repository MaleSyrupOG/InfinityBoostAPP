"""What is still open of somebody, so their account cannot be deleted yet: work that is not done, and gold that somebody waits for.

Their balance is not here. It only pays orders of their own, and nobody can give it to them in another way, so whoever has some left
could never be deleted: the question of the web says how much they lose.
"""
from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.advertiser_payment import AdvertiserPayment
from app.models.booster_payment import BoosterPayment
from app.models.marketing import Affiliate
from app.models.operations import Dispute, DisputeStatus
from app.models.order import Order, OrderBooster, OrderBoosterStatus, OrderRoll, OrderStatus
from app.models.raid import ENDED, NOT_CLOSED, WENT, RaidRun, RaidSignup
from app.models.user import User
from app.services.booster_payouts import open_payout_filter, open_payouts, owed_places, paid_orders
from app.services.collected_orders import what_they_have
from app.services.commission_service import open_commission_filter, waiting_commissions
from app.services.dispute_refunds import gold_to_give, gold_without_its_order
from app.services.operations_service import takes_part

OVER = (OrderStatus.COMPLETED, OrderStatus.CANCELLED)
MOST = 5  # numbers in a line


def _these(numbers: list[str], one: str, some: str) -> list[str]:
    """One line for all of them. Nothing if there is none."""
    numbers = sorted(set(numbers))
    if not numbers:
        return []
    listed = ", ".join(numbers[:MOST]) + (f" and {len(numbers) - MOST} more" if len(numbers) > MOST else "")
    return [f"{one if len(numbers) == 1 else some}: {listed}"]


async def _work(db: AsyncSession, who: User) -> list[str]:
    in_a_team = exists().where(
        OrderBooster.order_id == Order.id, OrderBooster.booster_id == who.id,
        OrderBooster.status.in_((OrderBoosterStatus.INVITED, OrderBoosterStatus.ACCEPTED, OrderBoosterStatus.ACTIVE)),
    )
    rolled = and_(Order.status == OrderStatus.ROLLING, exists().where(OrderRoll.order_id == Order.id, OrderRoll.booster_id == who.id))
    orders = (await db.execute(
        select(Order.order_number, RaidRun.number).outerjoin(RaidRun, RaidRun.id == Order.raid_run_id).where(
            Order.status.not_in(OVER),
            or_(Order.customer_id == who.id, Order.booster_id == who.id, Order.advertiser_id == who.id, in_a_team, rolled),
        )
    )).all()
    runs = await db.scalars(select(RaidRun.number).where(
        # Also who did not come or left: until it is closed, the report can say that they finished it
        or_(RaidRun.leader_id == who.id, exists().where(
            RaidSignup.run_id == RaidRun.id, RaidSignup.booster_id == who.id, RaidSignup.status.in_(("applied", *WENT)),
        )),
        # Who finished it has no share until each of its seats is closed
        or_(RaidRun.status.not_in(ENDED), and_(
            RaidRun.status == "completed", exists().where(Order.raid_run_id == RaidRun.id, Order.status.in_(NOT_CLOSED)),
        )),
    ))
    disputes = await db.scalars(select(Order.order_number).join(Dispute, Dispute.order_id == Order.id).where(
        Dispute.status.not_in((DisputeStatus.RESOLVED, DisputeStatus.CLOSED)), or_(takes_part(who.id), Dispute.assigned_to == who.id),
    ))
    return [
        *_these([number for number, run in orders if run is None], "An order is not over", "Orders are not over"),
        *_these([f"RUN-{run} ({number})" for number, run in orders if run], "Their seat in a raid run is not over", "Their seats in raid runs are not over"),
        *_these([f"RUN-{run}" for run in runs], "A raid run that they go to as a booster is not over", "Raid runs that they go to as a booster are not over"),
        *_these(list(disputes), "A dispute is not solved", "Disputes are not solved"),
    ]


async def _to_give_back(db: AsyncSession, who: User) -> list[str]:
    """The gold of their orders that they wait for."""
    by_a_dispute = exists().where(Dispute.order_id == Order.id, Dispute.refund_amount > 0)
    orders = list(await db.scalars(select(Order).where(Order.customer_id == who.id, or_(by_a_dispute, and_(
        Order.status.in_(OVER),
        or_(Order.gold_paid > 0, Order.gold_with_advertiser, and_(Order.refund_sent_at.is_not(None), Order.refund_confirmed_at.is_(None))),
    )))))
    refunds = [order.order_number for order in orders if order.gold_with_advertiser or order.refund and order.refund["status"] != "refunded"]
    others = [order for order in orders if order.order_number not in refunds]
    decided = await gold_to_give(db, *others) | await gold_without_its_order(db, *others)
    return [
        *_these(refunds, "A refund is not over", "Refunds are not over"),
        *_these([order.order_number for order in orders if order.id in decided],
                "A dispute gave gold back, and nobody has written it down as a refund", "Disputes gave gold back, and nobody has written it down as a refund"),
    ]


async def _as_a_booster(db: AsyncSession, who: User) -> list[str]:
    found = []
    opened = await open_payouts(db, who.id)
    if opened:
        found.append(f"A payout of {sum(one.amount for one in opened):,}g waits for them to confirm it, or to be sent")
    if owed := sum(place.payout_amount for place in await owed_places(db, opened, OrderBooster.booster_id == who.id)):
        found.append(f"{owed:,}g that they earned as a booster is not paid")
    # From before each booster had a place in their order
    alone = {order_id: number for order_id, number in await db.execute(select(Order.id, Order.order_number).where(
        Order.booster_id == who.id, Order.status == OrderStatus.COMPLETED, ~exists().where(OrderBooster.order_id == Order.id),
    ))}
    paid = await paid_orders(db, alone) if alone else set()
    return found + _these([number for one, number in alone.items() if one not in paid], "Nobody has written down their payout", "Nobody has written down their payouts")


async def _as_an_advertiser(db: AsyncSession, who: User) -> list[str]:
    found = []
    on_its_way = await db.scalar(select(func.sum(AdvertiserPayment.amount)).where(AdvertiserPayment.advertiser_id == who.id, open_commission_filter()))
    if on_its_way:
        found.append(f"A payout of {on_its_way:,}g as an advertiser waits for them to confirm it, or to be sent")
    if owed := sum(gold for _, gold in await waiting_commissions(db, who)):
        found.append(f"{owed:,}g of their commissions is not paid")
    if has := await what_they_have(db, who):
        found.append(has.rstrip("."))
    return found


async def _as_an_affiliate(db: AsyncSession, who: User) -> list[str]:
    owes = await db.scalar(select(Affiliate.owes).where(Affiliate.user_id == who.id))
    return [
        f"{who.discord_username} owes {owes:,}g as an affiliate. Their next commissions pay it, or an admin who has Manage Payments too forgives it "
        "in their panel"] if owes else []


async def _that_they_opened(db: AsyncSession, who: User) -> list[str]:
    """Somebody who was an admin: another one cannot send what they opened."""
    if await db.scalar(select(or_(
        exists().where(BoosterPayment.admin_id == who.id, open_payout_filter()),
        exists().where(AdvertiserPayment.admin_id == who.id, open_commission_filter()),
    ))):
        return ["A payout that they opened for somebody is not over"]
    return []


async def what_is_open(db: AsyncSession, who: User) -> list[str]:
    """Each thing on its own, as the admin who wants to delete the account reads it. Nothing: it can be deleted."""
    return [one for find in (_work, _to_give_back, _as_a_booster, _as_an_advertiser, _as_an_affiliate, _that_they_opened) for one in await find(db, who)]
