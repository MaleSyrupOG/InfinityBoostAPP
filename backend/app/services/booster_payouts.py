"""What the boosters are owed and what is reserved for them, shared by admin reads and writes, and by the bot.

A raid run is paid at once: everybody who finished it has a place in each of its seats, with their share of it (raid_seats.py), and here they
are one job, one amount and one code.
"""
import json
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Iterable
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, selectinload

from app.models.booster_character import BoosterCharacter
from app.models.booster_payment import BoosterPayment, PaymentStatus, _utc_now_naive
from app.models.order import Order, OrderBooster, OrderBoosterStatus, OrderStatus, Region
from app.models.order import PaymentStatus as SharePaymentStatus
from app.models.raid import NOT_CLOSED, RaidRun
from app.models.transaction import Transaction, TransactionType
from app.models.user import User
from app.permissions import NOBODY_PAYS_THEMSELVES, is_their_own, pays_themselves, refuse_to_pay_oneself, said_the_gold_that_pays_them
from app.services.assembly_service import estimated_share, share_to_lock
from app.services.auth import ACCOUNT_IS_SUSPENDED, has_role
from app.services.character_service import is_character_of
from app.wording import counted


_seat = aliased(Order)
# What Booster Payouts owes: the share that was saved for each booster who finished an order, until they confirm it. A raid run is owed once all
# of its seats are closed, so that nobody is paid half of it.
OWED = (
    ~select(_seat.id).where(_seat.raid_run_id == Order.raid_run_id, _seat.status.in_(NOT_CLOSED)).correlate(Order).exists(),
    Order.status == OrderStatus.COMPLETED,
    OrderBooster.status == OrderBoosterStatus.COMPLETED,
    OrderBooster.payment_status == SharePaymentStatus.UNPAID,
    OrderBooster.payout_amount > 0,
)


@dataclass
class Job:
    """What is paid at once: an order, or a raid run with all of its seats."""
    name: str
    places: list[OrderBooster] = field(default_factory=list)

    @property
    def gold(self) -> int:
        return sum(place.payout_amount or 0 for place in self.places)


def job_name(number: str, run: int | None, seats: int) -> str:
    return number if run is None else f"RUN-{run} ({counted(seats, 'seat')})"


def jobs_of(places: Iterable[OrderBooster]) -> list[Job]:
    """The jobs of these places of one booster, in their order. Each place comes with its order."""
    by_job: dict[UUID, list[OrderBooster]] = {}
    for place in places:
        by_job.setdefault(place.order.raid_run_id or place.order_id, []).append(place)
    return [Job(job_name(
        some[0].order.order_number, some[0].order.raid_run.number if some[0].order.raid_run else None, len(some),
    ), some) for some in by_job.values()]


async def names_of(db: AsyncSession, order_ids: Iterable[UUID]) -> dict[UUID, tuple[str, int | None]]:
    """The number of each order, and the one of its raid run if it is a seat."""
    return {order_id: (number, run) for order_id, number, run in await db.execute(
        select(Order.id, Order.order_number, RaidRun.number).outerjoin(RaidRun, RaidRun.id == Order.raid_run_id)
        .where(Order.id.in_(set(order_ids)))
    )}


def what_it_pays(names: Sequence[tuple[str, int | None]]) -> list[str]:
    """How a payout says what it pays: its orders, and "RUN-12 (8 seats)" for the seats of a raid run. Nobody knows those by their number."""
    seats = Counter(run for _, run in names if run is not None)
    return list(dict.fromkeys(job_name(number, run, seats[run]) for number, run in names))


def what_opens_it(orders: dict[UUID, tuple[str, int | None]], said: set[UUID]) -> list[dict]:
    """The same, each one with what opens it: its order, or the raid run of its seats. `orders`: names_of, in the order of the payout. `said`: the
    ones that whoever gets it said that were paid."""
    seats, runs = Counter(run for _, run in orders.values() if run is not None), {run for order_id, (_, run) in orders.items() if order_id in said}
    return list({run or order_id: {
        "order_number": job_name(number, run, seats[run]), "order_id": order_id if run is None else None, "run_number": run,
        "confirmed_its_gold": order_id in said if run is None else run in runs,
    } for order_id, (number, run) in orders.items()}.values())


def payout_order_ids(payment: BoosterPayment) -> list[UUID]:
    if payment.order_ids is None:
        return []  # From before a payout had to name its orders.
    try:
        values = json.loads(payment.order_ids)
        if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
            raise ValueError
        return [UUID(value) for value in values]
    except (ValueError, TypeError):
        raise HTTPException(409, "Invalid payout allocation. Review the payout record before continuing.")


def open_payout_filter():
    # Expiry releases an unsent draft. Gold marked sent still needs a receipt,
    # even if a background task has already expired the confirmation code.
    return or_(
        and_(BoosterPayment.status == PaymentStatus.PENDING, BoosterPayment.expires_at >= _utc_now_naive()),
        BoosterPayment.status == PaymentStatus.AWAITING_CONFIRMATION,
        and_(BoosterPayment.status == PaymentStatus.EXPIRED, BoosterPayment.sent_at.isnot(None)),
    )


async def open_payouts(db: AsyncSession, booster_id: UUID | None = None) -> list[BoosterPayment]:
    query = select(BoosterPayment).where(open_payout_filter())
    if booster_id is not None:
        query = query.where(BoosterPayment.booster_id == booster_id)
    else:
        query = query.options(selectinload(BoosterPayment.admin), selectinload(BoosterPayment.booster))
    return list((await db.scalars(query.order_by(BoosterPayment.created_at.desc()))).all())


def reservations(payments: list[BoosterPayment]) -> dict[tuple[UUID, UUID], BoosterPayment]:
    return {
        (payment.booster_id, order_id): payment
        for payment in payments for order_id in payout_order_ids(payment)
    }


async def paid_orders(db: AsyncSession, order_ids: Iterable[UUID]) -> set[UUID]:
    """Which of these completed orders have every payout confirmed, or none to make: a sale can take the whole price off, and the
    share of a very small one is nothing.

    One that costs gold and has no places is not, because nobody confirmed anything, until the admins have written down that
    they paid all of it by hand.
    """
    order_ids = list(order_ids)
    price = Order.total_gold + Order.affiliate_balance_used + Order.loyalty_balance_used  # Order.booster_pay_base
    free = await db.scalars(select(Order.id).where(Order.id.in_(order_ids), price == 0))
    rows = (await db.execute(
        select(OrderBooster.order_id, OrderBooster.payment_status, OrderBooster.payout_amount).where(
            OrderBooster.order_id.in_(order_ids),
            OrderBooster.status == OrderBoosterStatus.COMPLETED,
            OrderBooster.payout_amount.isnot(None),
        )
    )).all()
    by_hand = await db.scalars(
        select(Order.id).join(Transaction, Transaction.order_id == Order.id)
        .where(
            Order.id.in_(order_ids), Transaction.type == TransactionType.PAYOUT,
            ~select(OrderBooster.id).where(OrderBooster.order_id == Order.id).exists(),
        )
        .group_by(Order.id)
        .having(func.sum(Transaction.gold_amount) >= estimated_share(price) * func.greatest(Order.required_boosters, 1))
    )
    return {order_id for order_id, *_ in rows}.union(free, by_hand) - {
        order_id for order_id, status, amount in rows if status != SharePaymentStatus.PAID and amount
    }


async def owed_places(db: AsyncSession, open_now: list[BoosterPayment], *only) -> list[OrderBooster]:
    """The places that are owed and not reserved, each one with its order and its booster.

    `open_now` is what open_payouts gave, asked before: a payout that is confirmed between the two reads was
    reserved in the first one and is paid in this one. The other way round it would be owed again.
    """
    reserved = reservations(open_now)
    places = await db.scalars(
        select(OrderBooster).join(Order, Order.id == OrderBooster.order_id).where(*OWED, *only)
        .options(selectinload(OrderBooster.booster), selectinload(OrderBooster.order))
        .order_by(OrderBooster.completed_at, OrderBooster.id)
    )
    return [place for place in places if (place.booster_id, place.order_id) not in reserved]


_RUN = re.compile(r"RUN-(\d{1,9})")


@dataclass
class Asked:
    """What /payout-export was asked to pay: an order, or a raid run with all of its seats."""
    name: str
    orders: list[Order]
    run: RaidRun | None = None

    @property
    def why_not(self) -> str | None:
        """Why nobody is paid for it now. None: whoever finished it is."""
        if not self.run and not self.orders:
            return "not found"
        status = self.run.status if self.run else self.orders[0].status.value
        if status != "completed":
            return "cancelled" if status == "cancelled" else "not completed yet"
        if not self.run and (run := self.orders[0].raid_run):
            return f"it is a seat of {run.name}, which is paid at once: write {run.name}"
        if any(order.status in NOT_CLOSED for order in self.orders):
            return "its seats are being closed. Try again in a minute"
        return None


async def _asked(db: AsyncSession, names: Iterable[str]) -> list[Asked]:
    """Each one once, in the order that they were written."""
    names = [name.strip().upper() for name in names]
    names = list(dict.fromkeys(f"RUN-{int(run[1])}" if (run := _RUN.fullmatch(name)) else name for name in names))
    numbers = [int(run[1]) for name in names if (run := _RUN.fullmatch(name))]
    runs = {run.name: run for run in await db.scalars(select(RaidRun).where(RaidRun.number.in_(numbers)))}
    orders = list(await db.scalars(
        select(Order).where(or_(Order.order_number.in_(names), Order.raid_run_id.in_([run.id for run in runs.values()])))
        .options(selectinload(Order.order_boosters).selectinload(OrderBooster.booster)).order_by(Order.created_at)
    ))
    return [Asked(
        name, [order for order in orders if (order.raid_run_id == runs[name].id if name in runs else order.order_number == name)], runs.get(name),
    ) for name in names]


async def payouts_to_send(db: AsyncSession, numbers: list[str], admin: User) -> dict:
    """What /payout-export pays for these orders and raid runs, and what is left out and why: nobody is forgotten nor paid twice.

    `to_open` are the payouts that it opens if the admin says so, one for each booster, and `open_already` the ones that this admin has
    opened and not sent. `problem` is why they look at an account before they pay it, and `confirmed_gold_of` what they said themselves that was
    paid, as in Booster Payouts. It changes nothing by itself.
    """
    asked = await _asked(db, numbers)
    orders = [order for one in asked for order in one.orders]
    open_now = await open_payouts(db)
    reserved = reservations(open_now)
    due = {place.id for place in await owed_places(db, open_now, Order.id.in_([order.id for order in orders]))}
    characters = await characters_of(db, [place.booster for order in orders for place in order.order_boosters])
    # A payout that is open is one mail for all of its orders, also the ones that nobody asks for here
    where = await regions_of(db, [order.id for order in orders] + [
        one for payment in {reserved.get((place.booster_id, order.id)) for order in orders for place in order.order_boosters} - {None}
        for one in payout_order_ids(payment)])
    said = await said_the_gold_that_pays_them(db, {(order.id, place.booster_id) for order in orders for place in order.order_boosters})

    to_open: dict[UUID, dict] = {}
    theirs: dict[UUID, dict] = {}
    left_out = []

    def leave(name: str, reason: str, boosters: Iterable[str] = ()) -> None:
        left_out.append({"order_number": name, "reason": reason, "boosters": list(boosters)})

    for what in asked:
        if what.why_not:
            leave(what.name, what.why_not)
            continue
        places: dict[UUID, list[OrderBooster]] = {}  # of each booster: one in an order, and one in each seat of a run
        for order in what.orders:
            for place in order.order_boosters:
                if place.status == OrderBoosterStatus.COMPLETED:
                    places.setdefault(place.booster_id, []).append(place)
        if not places:
            # With any place at all, guard_manual_payout refuses to pay it by hand
            order = what.orders[0]
            leave(what.name, "already paid by hand" if await payout_recorded(db, order.id)
                  else "nobody has a share of it in Booster Payouts" if order.order_boosters
                  else "not in Booster Payouts: pay it by hand")
        why: dict[str, list[str]] = {}
        for mine in sorted(places.values(), key=lambda one: one[0].booster.discord_username.casefold()):  # twenty can be in a run
            who = mine[0].booster
            payment = next((found for place in mine if (found := reserved.get((who.id, place.order_id)))), None)
            owed = [place for place in mine if (reserved.get((who.id, place.order_id)) is payment if payment else place.id in due)]
            job = Job(job_name(what.name, what.run.number if what.run else None, len(owed)), owed)
            character = characters.get(who.discord_id)
            to = character and f"{character.payout_name}-{character.payout_realm}"
            about = {"name": who.discord_username, "to": to, "problem": ACCOUNT_IS_SUSPENDED if who.is_banned else None, "confirmed_gold_of": []}
            looks_at = [job.name] if any((place.order_id, who.id) in said for place in owed) else []
            if payment and payment.sent_at:
                reason = "sent, and not confirmed yet"
            elif owed and pays_themselves(admin, who.id):
                reason = NOBODY_PAYS_THEMSELVES
            elif payment and payment.admin_id != admin.id:
                reason = f"{payment.admin.discord_username} opened their payout, so they send it"
            elif owed and not to:
                reason = "without a character. They need /link-character"
            elif owed and not character.gets_gold:
                reason = "without a character that the game can have. They change it with /set-payout-alt"
            elif owed and (away := away_from(character, payout_order_ids(payment) if payment else [what.orders[0].id], where)):
                reason = (
                    f"with a character in {character.region.upper()}, and {'their open payout has' if payment else 'this is'} gold of "
                    f"{away.value.upper()}: pay it in Booster Payouts, or correct it with /admin-link"
                )
            elif payment:
                one = theirs.setdefault(payment.id, {**about, "payment_id": str(payment.id), "amount": payment.amount, "orders": []})
                one["orders"].append({"order_number": job.name, "amount": job.gold})
                one["confirmed_gold_of"] += looks_at
                continue
            elif owed:
                one = to_open.setdefault(who.id, {
                    **about, "booster_id": str(who.id), "discord_id": who.discord_id, "amount": 0, "orders": [], "order_ids": [],
                })
                one["amount"] += job.gold
                one["orders"].append({"order_number": job.name, "amount": job.gold})
                one["order_ids"] += [str(place.order_id) for place in owed]
                one["confirmed_gold_of"] += looks_at
                continue
            else:
                reason = (
                    "no share saved in Booster Payouts" if any(place.payout_amount is None for place in mine)
                    else "already paid" if any(place.payout_amount for place in mine) else "its share is 0g"
                )
            why.setdefault(reason, []).append(who.discord_username)
        for reason, boosters in why.items():
            leave(what.name, reason, boosters)

    return {"to_open": list(to_open.values()), "open_already": list(theirs.values()), "left_out": left_out}


async def characters_of(db: AsyncSession, people: Iterable[User]) -> dict[str, BoosterCharacter]:
    """The character of each one, by their Discord ID. Whoever has none is not there."""
    ids = {one.discord_id for one in people}
    return {one.discord_id: one for one in await db.scalars(
        select(BoosterCharacter).where(BoosterCharacter.discord_id.in_(ids)))} if ids else {}


async def regions_of(db: AsyncSession, order_ids: Iterable[UUID]) -> dict[UUID, Region]:
    return {order_id: region for order_id, region in await db.execute(select(Order.id, Order.region).where(Order.id.in_(set(order_ids))))}


def away_from(character: BoosterCharacter, order_ids: Iterable[UUID], where: dict[UUID, Region]) -> Region | None:
    """The region of one of these orders where their character is not: no gold gets there. None: it is where all of them are. `where`: regions_of."""
    return next((where[one] for one in order_ids if one in where and not character.is_in(where[one])), None)


async def _whom_it_pays(db: AsyncSession, order: Order, discord_id: str | None) -> User | None:
    """The booster of an old order that names none, as the admin says it. None: the order says who it is."""
    if order.booster_id:
        booster = await db.get(User, order.booster_id)
        if discord_id and discord_id != booster.discord_id:
            raise HTTPException(409, f"This order has its booster, and a payout of it is theirs: {booster.discord_username}.")
        return None
    if not discord_id:
        raise HTTPException(400, "This order names no booster: say which one this payout is for.")
    booster = await db.scalar(select(User).where(User.discord_id == discord_id))
    # Whoever did it long ago can have lost the role since
    if not booster or not (has_role(booster, "booster") or has_role(booster, "admin") or booster.total_completed):
        raise HTTPException(400, "Say a booster of the website: this payout is for whoever did the order.")
    if is_their_own(booster, order):  # as when an admin assigns one
        raise HTTPException(400, "Say who did the order: its customer and its advertiser cannot be its booster.")
    return booster


def most_by_hand(order: Order) -> int:
    """What the boosters of an order without places earn in all: the payouts by hand of it are not more, and Booster Payouts and /admin
    payout say it."""
    return share_to_lock(order) * max(order.required_boosters, 1)


async def guard_manual_payout(
    db: AsyncSession, order: Order, admin: User, gold: int, character: str, realm: str, booster_discord_id: str | None,
) -> User | None:
    """A payout by hand is only of an order that is completed and has no places, and not of the admin who writes it down: that is whose the
    order is, or whose the character that gets the gold. All of them are not more than what its boosters earn, which is when paid_orders says
    that it is paid. Returns whom it pays if the order does not say it."""
    if order.raid_run:
        raise HTTPException(409, f"This order is a seat of {order.raid_run.name}. Booster Payouts pays its boosters, once the run is closed")
    if await db.scalar(select(OrderBooster.id).where(OrderBooster.order_id == order.id).limit(1)):
        raise HTTPException(409, "Use Booster Payouts. Only the recipient can confirm this payout.")
    if order.status != OrderStatus.COMPLETED:
        raise HTTPException(
            409, f"Nobody is paid for this order yet: it is {order.status.value.replace('_', ' ')}. Its booster is paid once it is completed.",
        )
    named = await _whom_it_pays(db, order, booster_discord_id)
    is_theirs = await is_character_of(db, admin.discord_id, f"{character}-{realm}", order.region)
    refuse_to_pay_oneself(admin, admin.id if is_theirs else named.id if named else order.booster_id)
    most, before = most_by_hand(order), await paid_by_hand(db, order.id)
    if before + gold > most:
        raise HTTPException(
            409, f"Its boosters earn {most:,}g, and {f'{before:,}g is written down already' if before else 'nobody has written any down'}. "
                 "A payout cannot be of more than that.",
        )
    return named


async def paid_by_hand(db: AsyncSession, order_id: UUID) -> int:
    """The gold of the payouts of an order in the ledger. One without places has only the ones by hand."""
    return int(await db.scalar(select(func.sum(Transaction.gold_amount)).where(
        Transaction.order_id == order_id, Transaction.type == TransactionType.PAYOUT,
    )) or 0)


async def payout_recorded(db: AsyncSession, order_id: UUID) -> bool:
    """Has a payout been recorded for this order? Before it is completed, only one made by hand can be."""
    return bool(await db.scalar(
        select(Transaction.id)
        .where(Transaction.order_id == order_id, Transaction.type == TransactionType.PAYOUT)
        .limit(1)
    ))


async def refuse_if_paid(db: AsyncSession, order_id: UUID) -> None:
    """A new booster would be paid for an order that somebody was paid for already."""
    if await payout_recorded(db, order_id):
        raise HTTPException(409, "This order already has a payout recorded. Its booster cannot change.")
