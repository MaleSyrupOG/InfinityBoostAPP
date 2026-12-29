"""The gold that the platform owes since an order is completed: the admins hear who has to be paid, and once a day who still waits.

The amounts are the ones that are saved for each person: the share of a booster (OWED in booster_payouts.py) and the commission of
an advertiser (commission_service.py). No code of a payout is said here.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Sequence
from uuid import UUID

from fastapi import BackgroundTasks
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditAction, AuditLog
from app.models.order import Order, OrderBooster, OrderStatus, _utc_now_naive
from app.models.user import User
from app.permissions import MANAGE_PAYMENTS
from app.services.admin_notices import Discord, tell_admins
from app.services.audit_service import log_audit_event
from app.services.booster_payouts import open_payouts, owed_places
from app.services.commission_service import order_commission, tier_rate, waiting_commissions

BOOSTER_PAYS, ADVERTISER_PAYS = "/admin/payments/booster", "/admin/payments/advertiser"
# How long somebody waits for their gold before the admins are reminded, and the hour (UTC) of the reminder. If nobody waits then, it
# goes when somebody does, on the same day.
LATE = timedelta(hours=24)
REMIND_AT = 9
MOST = 3500  # characters of a list: Discord takes 4096, and it also has its first line and how many more there are


# ------------------------------------------------------------------------------------------ an order is completed


async def announce_owed(db: AsyncSession, order: Order, tasks: BackgroundTasks) -> None:
    """After the commit: an order was completed, whoever did it. One notice for all of the ones that have to be paid for it."""
    places = await owed_places(db, await open_payouts(db), Order.id == order.id)
    advertiser = await db.get(User, order.advertiser_id) if order.advertiser_id else None
    commission = order_commission(order, await tier_rate(db, advertiser.advertiser_tier)) if advertiser else 0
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
    of: str  # what it is for: an order, or how many
    since: datetime
    page: str  # where it is paid

    def __str__(self) -> str:
        return f"{self.name} · {self.gold:,}g of {self.of} · since {self.since:%d %b %Y, %H:%M} UTC"


def _of(numbers: Sequence[str]) -> str:
    return numbers[0] if len(numbers) == 1 else f"{len(numbers)} orders"


async def _boosters(db: AsyncSession, before: datetime) -> list[Waiting]:
    # What was sent only needs its receipt. What an admin has only prepared is still to be sent.
    sent = [payment for payment in await open_payouts(db) if payment.sent_at]
    done = func.coalesce(OrderBooster.completed_at, Order.completed_at, Order.created_at)
    theirs: dict[UUID, list[OrderBooster]] = {}
    for place in await owed_places(db, sent, done < before):
        theirs.setdefault(place.booster_id, []).append(place)
    return [
        Waiting(
            places[0].booster.discord_username, sum(place.payout_amount for place in places), _of([place.order.order_number for place in places]),
            min(place.completed_at or place.order.completed_at or place.order.created_at for place in places), BOOSTER_PAYS,
        ) for places in theirs.values()
    ]


async def _advertisers(db: AsyncSession, before: datetime) -> list[Waiting]:
    waiting = []
    for advertiser in (await db.scalars(select(User).where(User.id.in_(
        select(Order.advertiser_id).where(
            Order.status == OrderStatus.COMPLETED, func.coalesce(Order.completed_at, Order.created_at) < before,
        )
    )))).all():
        late = [(order, gold) for order, gold in await waiting_commissions(db, advertiser) if order.done_at < before]
        if late:
            waiting.append(Waiting(
                f"{advertiser.discord_username} (advertiser)", sum(gold for _, gold in late), _of([order.order_number for order, _ in late]),
                min(order.done_at for order, _ in late), ADVERTISER_PAYS,
            ))
    return waiting


# Who the reminder is about. Another kind of gold that somebody waits for goes here, with a function like these two.
WHO_WAITS = (_boosters, _advertisers)


async def remind_owed(db: AsyncSession, tasks: BackgroundTasks, now: datetime | None = None) -> None:
    """One pass: who has waited for their gold for more than LATE, all in one message, once a day. What was said today is in the
    audit log, so neither a restart nor another process says it again."""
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
    if not waiting:
        await db.commit()
        return
    people, gold = len(waiting), sum(one.gold for one in waiting)
    await log_audit_event(
        db, AuditAction.PAYOUT_REMINDER_SENT, resource_type="payout_reminder", resource_id=today, details={"people": people, "gold": gold},
    )
    await db.commit()

    lines, size = [], 0
    for one in waiting:
        size += len(str(one)) + 1
        if size > MOST:
            break
        lines.append(str(one))
    if left := people - len(lines):
        lines.append(f"And {left} more.")
    who = f"{people} people have" if people > 1 else "1 person has"
    first = f"{who} waited for their gold for more than 24 hours: {gold:,}g in all."
    await tell_admins(
        db, MANAGE_PAYMENTS, "Payouts Are Waiting", "\n".join([first, *lines]),
        BOOSTER_PAYS if any(one.page == BOOSTER_PAYS for one in waiting) else ADVERTISER_PAYS, tasks=tasks, discord=Discord.CHANNEL, call=True,
    )
