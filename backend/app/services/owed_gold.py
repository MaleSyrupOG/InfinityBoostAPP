"""The gold that somebody waits for: the admins hear who has to be paid when an order is completed, and once a day who still waits.
That is also the customers of the cancelled orders, and the platform itself, for the gold that the advertisers have collected and not
handed over.

The amounts are the ones that are saved for each person: the share of a booster (OWED in booster_payouts.py), the commission of an
advertiser (commission_service.py) and what is left of a hand-over (collected_orders.py). No code of a payout is said here.
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Sequence
from uuid import UUID

from fastapi import BackgroundTasks
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.advertiser_payment import AdvertiserPayment, AdvertiserPaymentStatus
from app.models.audit import AuditAction, AuditLog
from app.models.operations import Dispute
from app.models.order import Order, OrderBooster, OrderStatus, OrderTransitionHistory, _utc_now_naive
from app.models.transaction import Transaction, TransactionType
from app.models.user import User
from app.permissions import MANAGE_PAYMENTS
from app.services.admin_notices import Discord, tell_admins
from app.services.audit_service import log_audit_event
from app.services.booster_payouts import open_payouts, owed_places
from app.services.collected_notices import remind_late
from app.services.collected_orders import ADVERTISER_PAYS, LATE, hand_overs
from app.services.commission_service import open_commission_filter, waiting_commissions
from app.wording import counted, time_mark

BOOSTER_PAYS = "/admin/payments/booster"
# The hour (UTC) of the reminder of whoever has waited for more than LATE. If nobody waits then, it goes when somebody does, on the
# same day.
REMIND_AT = 9
MOST = 3500  # characters of a list: Discord takes 4096, and it also has its first line and how many more there are


# ------------------------------------------------------------------------------------------ an order is completed


async def announce_owed(db: AsyncSession, order: Order, tasks: BackgroundTasks) -> None:
    """After the commit: an order was completed, whoever did it. One notice for all of the ones that have to be paid for it."""
    places = await owed_places(db, await open_payouts(db), Order.id == order.id)
    advertiser = await db.get(User, order.advertiser_id) if order.advertiser_id else None
    # What they kept of it, or owe of others, is not left to pay
    left = {one.id: gold for one, gold in await waiting_commissions(db, advertiser)} if advertiser else {}
    commission = left.get(order.id, 0)
    await tell_owed(
        db, f"Order {order.order_number}", [(place.booster.discord_username, place.payout_amount) for place in places],
        [(advertiser.discord_username, commission)] if commission else [], tasks, order=order,
    )


async def tell_owed(
    db: AsyncSession, what: str, boosters: Sequence[tuple[str, int]], advertisers: Sequence[tuple[str, int]], tasks: BackgroundTasks, *,
    order: Order | None = None,
) -> None:
    """`what` is completed, an order or the run of a raid with all of its seats: who has to be paid, with the gold of each one.
    Nothing if nobody is owed anything."""
    people = [f"{name} {gold:,}g" for name, gold in boosters] + [f"{name} {gold:,}g as its advertiser" for name, gold in advertisers]
    if not people:
        await db.commit()
        return
    *others, last = people
    if others:  # with the comma, or the last booster would read as the advertiser too
        last = f"{', '.join(others)}{',' if advertisers else ''} and {last}"
    await tell_admins(
        db, MANAGE_PAYMENTS, "Payouts to Send", f"{what} is completed. To pay: {last}.",
        BOOSTER_PAYS if boosters else ADVERTISER_PAYS, tasks=tasks, discord=Discord.CHANNEL, order=order,
    )


# --------------------------------------------------------------------------------------------- who still waits


@dataclass
class Waiting:
    """Somebody who waits for gold that nobody has sent."""
    name: str
    gold: int
    of: str  # what it is for: "of" an order, or of how many
    since: datetime
    page: str  # where it is paid
    how: str | None = None  # what else an admin has to know
    who: User | None = None  # of a booster or an advertiser, for the pages

    def __str__(self) -> str:
        return " · ".join(filter(None, [self.name, f"{self.gold:,}g {self.of}", f"since {time_mark(self.since)}", self.how]))


def _of(numbers: Sequence[str]) -> str:
    """The seats of a raid run have its name, and are one."""
    numbers = list(dict.fromkeys(numbers))
    return f"of {numbers[0]}" if len(numbers) == 1 else f"of {counted(len(numbers), 'order')}"


async def _boosters(db: AsyncSession, before: datetime) -> list[Waiting]:
    # What was sent only needs its receipt. What an admin has only prepared is still to be sent.
    sent = [payment for payment in await open_payouts(db) if payment.sent_at]
    done = func.coalesce(OrderBooster.completed_at, Order.completed_at, Order.created_at)
    theirs: dict[UUID, list[OrderBooster]] = {}
    for place in await owed_places(db, sent, done < before):
        theirs.setdefault(place.booster_id, []).append(place)
    return [
        Waiting(
            places[0].booster.discord_username, sum(place.payout_amount for place in places), _of([
                place.order.raid_run.name if place.order.raid_run else place.order.order_number for place in places
            ]),
            min(place.completed_at or place.order.completed_at or place.order.created_at for place in places), BOOSTER_PAYS,
            who=places[0].booster,
        ) for places in theirs.values()
    ]


async def _advertisers(db: AsyncSession, before: datetime) -> list[Waiting]:
    waiting = []
    done = select(Order.advertiser_id).where(
        Order.status == OrderStatus.COMPLETED, func.coalesce(Order.completed_at, Order.created_at) < before,
    )
    paid_back = select(AdvertiserPayment.advertiser_id).where(  # it can be owed to them without any completed order
        AdvertiserPayment.status == AdvertiserPaymentStatus.CONFIRMED.value, AdvertiserPayment.amount < 0, AdvertiserPayment.confirmed_at < before,
    )
    for advertiser in (await db.scalars(select(User).where(or_(User.id.in_(done), User.id.in_(paid_back))))).all():
        late = [(order, gold) for order, gold in await waiting_commissions(db, advertiser) if order.done_at < before]
        if late:
            numbers = [order.order_number for order, _ in late if order.order_number]
            back = sum(gold for order, gold in late if not order.order_number)
            waiting.append(Waiting(
                f"{advertiser.discord_username} (advertiser)", sum(gold for _, gold in late), _of(numbers) if numbers else "that they paid back",
                min(order.done_at for order, _ in late), ADVERTISER_PAYS, f"with {back:,}g that they paid back" if numbers and back else None,
                advertiser,
            ))
    return waiting


async def _customers(db: AsyncSession, before: datetime) -> list[Waiting]:
    """Whoever has to get their gold back since their order was cancelled, or since the last of it reached an admin. And a part of a seat, since
    its raid run was closed or a dispute decided it after that."""
    def last(what, *which):
        return select(func.max(what.created_at)).where(what.order_id == Order.id, *which).correlate(Order).scalar_subquery()

    decided = select(func.max(Dispute.resolved_at)).where(
        Dispute.order_id == Order.id, Dispute.refund_amount > 0, Order.status == OrderStatus.COMPLETED,
    ).correlate(Order).scalar_subquery()
    since = func.coalesce(func.greatest(
        decided,
        last(OrderTransitionHistory, OrderTransitionHistory.to_value.in_((OrderStatus.CANCELLED.value, OrderStatus.COMPLETED.value))),
        last(Transaction, Transaction.type == TransactionType.PAYMENT),
    ), Order.created_at)
    return [Waiting(
        name, order.refund["amount"], f"as the refund of {order.order_number}", at,
        ADVERTISER_PAYS if order.was_collected else f"/admin/orders/{order.id}", f"/admin refund {order.order_number}",
    ) for order, name, at in await db.execute(
        select(Order, User.discord_username, since).join(User, User.id == Order.customer_id).where(
            or_(
                and_(Order.status == OrderStatus.CANCELLED, Order.gold_paid > 0),
                and_(Order.status == OrderStatus.COMPLETED, Order.raid_run_id.is_not(None), Order.gold_paid > Order.total_gold),
            ), since < before, ~Order.gold_with_advertiser,
            # Once it was sent, it waits for the customer
            or_(Order.refund_sent_at.is_(None), Order.refund_confirmed_at.is_not(None)),
        )
    ) if order.refund and order.refund["status"] == "pending"]


# Who the reminder is about. Another kind of gold that somebody waits for goes here, with a function like these.
WHO_WAITS = (_boosters, _advertisers, _customers)


async def owed_now(db: AsyncSession) -> dict[str, dict]:
    """The same boosters and advertisers without the day of patience, whoever has waited most first, and the payouts of each kind that are open:
    what Command Center and the menu count, and the pages of the payouts list."""
    now = _utc_now_naive()
    of_boosters = await open_payouts(db)
    of_advertisers = list(await db.scalars(select(AdvertiserPayment).where(open_commission_filter())))
    return {
        kind: {
            "waiting": [
                {"id": str(one.who.id), "name": one.who.discord_username, "gold": one.gold, "since": one.since.isoformat()}
                for one in sorted(await find(db, now), key=lambda one: one.since)
            ],
            "started": {
                "payouts": len(started), "gold": sum(payment.amount for payment in started),
                "to_send": sum(payment.sent_at is None for payment in started),
            },
        }
        for kind, find, started in (("boosters", _boosters, of_boosters), ("advertisers", _advertisers, of_advertisers))
    }


async def _not_handed_over(db: AsyncSession, before: datetime) -> list[tuple[Order, Waiting]]:
    """The gold that has been with an advertiser for more than a day, as each of them says that it is."""
    orders = (await db.scalars(
        select(Order).where(Order.gold_with_advertiser, Order.payment_submitted_at < before).order_by(Order.payment_submitted_at)
    )).all()
    views = await hand_overs(db, orders)
    late = []
    for order in orders:
        view, advertiser = views[order.id], await db.get(User, order.advertiser_id)
        how = [
            "says it was handed over" if order.handed_over_at else "only the customer says so" if view.only_customer_says else None,
            f"cancelled: all of it goes back to {view.customer}" if view.is_cancelled else None,
        ]
        late.append((order, Waiting(
            advertiser.discord_username, view.left, f"of {order.order_number}", view.since, ADVERTISER_PAYS, ", ".join(filter(None, how)) or None,
        )))
    return late


async def remind_owed(db: AsyncSession, tasks: BackgroundTasks, now: datetime | None = None) -> None:
    """One pass: who has waited for their gold for more than LATE, and which advertisers have not handed over the one of their
    customers, all in one message, once a day. What was said today is in the audit log, so neither a restart nor another process says
    it again. The advertisers who have not said that they handed it over hear it too."""
    now = now or _utc_now_naive()
    if now.hour < REMIND_AT:
        return
    today = now.date().isoformat()
    # Whoever comes second waits here, and finds it said
    await db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended("the reminder of the payouts", 0))))
    if await db.scalar(select(AuditLog.id).where(
        AuditLog.action == AuditAction.PAYOUT_REMINDER_SENT, AuditLog.resource_id == today,
    ).limit(1)):
        await db.commit()
        return
    waiting = sorted([one for find in WHO_WAITS for one in await find(db, now - LATE)], key=lambda one: one.since)
    late = await _not_handed_over(db, now - LATE)
    if not waiting and not late:
        await db.commit()
        return
    people, gold, with_them = len(waiting), sum(one.gold for one in waiting), sum(one.gold for _, one in late)
    await log_audit_event(
        db, AuditAction.PAYOUT_REMINDER_SENT, resource_type="payout_reminder", resource_id=today,
        details={"people": people, "gold": gold, **({"with_advertisers": with_them} if late else {})},
    )
    await db.commit()

    who = counted(people, "person has", "people have")
    parts = [
        (f"{who} waited for their gold for more than 24 hours: {gold:,}g in all.", waiting),
        (f"Gold that advertisers have not handed over for more than 24 hours: {with_them:,}g in all.", [one for _, one in late]),
    ]
    parts = [(first, some) for first, some in parts if some]
    pages = {one.page for _, some in parts for one in some}
    await tell_admins(
        db, MANAGE_PAYMENTS, "Payouts Are Waiting" if waiting else "Gold Not Handed Over",
        "\n".join(line for first, some in parts for line in (first, *_as_many(some, MOST // len(parts)))),
        next((page for page in (BOOSTER_PAYS, ADVERTISER_PAYS) if page in pages), None) or waiting[0].page,
        tasks=tasks, discord=Discord.CHANNEL, call=True,
    )
    unsaid = [order for order, _ in late if not order.handed_over_at]
    views = await hand_overs(db, unsaid)
    await remind_late(db, [(order, views[order.id]) for order in unsaid], tasks)


def _as_many(some: Sequence[Waiting], most: int) -> list[str]:
    """The lines that fit, and how many more there are."""
    lines, size = [], 0
    for one in some:
        size += len(str(one)) + 1
        if size > most:
            break
        lines.append(str(one))
    if left := len(some) - len(lines):
        lines.append(f"And {left} more.")
    return lines
