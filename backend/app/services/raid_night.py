"""The night of a run: it starts, its leader says how it went, whoever does not agree says so, and an admin closes it.

One set of rules for the web and for Discord. Each change locks the run and nothing else, as every other one (raid_runs.py), but for pay_too.
What it does to the seats is done after its commit, each one on its own (raid_seats.follow_run): so a server that stops in the middle goes
on later.
The gold is worked out in raid_pay.py, by what an admin read before they closed it.
"""
import uuid
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, lazyload

from app.models.audit import AuditAction
from app.models.operations import Dispute
from app.models.order import BoosterRole, Order, OrderBooster, OrderBoosterStatus, OrderStatus, _utc_now_naive
from app.models.raid import TAKES_A_SEAT, WENT, RaidRun, RaidRunPrice, RaidSeat, RaidSignup
from app.models.user import User
from app.permissions import MANAGE_ORDERS, pays_themselves, refuse_unless_can
from app.schemas.raid import ClosingBooster, ClosingSeat, RunClose, RunClosing, RunReport, RunStart, SeatReturns
from app.services.booster_stats import average_again, completed_jobs
from app.services.operations_service import open_dispute
from app.services.raid_crew import by_the_report, leads_now, objected_before, refuse_unless_manager, what_goes_back
from app.services.raid_pay import share_of
from app.services.raid_runs import IS_OVER, STARTS_BEFORE, how_it_is, lock_run, log_run, people_in, signups_of, why_not_play
from app.wording import counted
from app.wow_classes import role_of

BY_AN_ADMIN = "An admin decided it"
SAID_ALREADY = "You have said it already. Its leader or an admin looks at it"


async def _people(db: AsyncSession, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, User]:
    return {who.id: who for who in await db.scalars(select(User).where(User.id.in_(list(ids))).order_by(User.discord_username))}


# ------------------------------------------------------------------------------------------------ start


async def why_not_start(db: AsyncSession, run: RaidRun, absent: Iterable[uuid.UUID] = ()) -> str | None:
    """Why a run cannot start now, without the boosters who have not come. None: it can."""
    if run.status != "scheduled":
        return f"{how_it_is(run)}, so it cannot start"
    if _utc_now_naive() < run.start_at - STARTS_BEFORE:
        return f"{run.name} can start from an hour before its time"
    if run.leader_id is None:
        return f"{run.name} has no leader: an admin chooses one first"
    here = {who for who, signup in (await signups_of(db, run)).items() if signup.status == "accepted"} - set(absent)
    people = await _people(db, {*here, run.leader_id})
    leader = people.pop(run.leader_id)
    if leader.id not in here:
        return f"{leader.discord_username} leads {run.name}, so it does not start without them. An admin chooses another leader first"
    if why_not_play(leader):
        return f"{leader.discord_username} leads {run.name} and cannot play any more: an admin chooses another leader first"
    if len(here) < 2:
        return f"{run.name} needs two boosters at least"
    for who in people.values():
        if why := why_not_play(who):
            return f"{who.discord_username} cannot play in {run.name}: {why}. Take them out, or say that they have not come"
    if not (await people_in(db, [run]))[run.id].seats:
        return f"Nobody has a seat in {run.name}: it can be moved or cancelled"
    return None


async def start_run(db: AsyncSession, number: int, data: RunStart, by: User) -> RaidRun:
    """The seats that are reserved are played, and whoever has not paid is out after the commit. The caller commits."""
    run = await lock_run(db, number, states=None)
    refuse_unless_manager(run, by)
    if why := await why_not_start(db, run, data.absent):
        raise HTTPException(409, why)
    waiting = (await people_in(db, [run]))[run.id].sent
    if waiting > data.payments_seen:
        what = counted(waiting, f"payment of {run.name} waits for an admin to check it", f"payments of {run.name} wait for an admin to check them")
        raise HTTPException(
            409, f"{what}. If it starts now, they get no seat and their gold goes back",
        )
    out = [signup for signup in (await signups_of(db, run)).values() if signup.booster_id in data.absent and signup.status == "accepted"]
    for signup in out:
        signup.status, signup.decided_by_id = "absent", by.id
    run.status, run.started_at = "in_progress", _utc_now_naive()
    run.version += 1
    missing = [who.discord_username for who in (await _people(db, [signup.booster_id for signup in out])).values()]
    await log_run(db, AuditAction.RAID_RUN_STARTED, run, by, {"absent": missing})
    return run


# ------------------------------------------------------------------------------------------ how it went


@dataclass
class Row:
    """A seat that is taken, with its order and what it bought."""
    seat: RaidSeat
    order: Order
    customer: User
    bought: str
    item: str | None
    dispute: str | None  # what an open one says

    @property
    def character(self) -> str:
        return f"{self.order.character_name}-{self.order.character_realm}"


async def rows_of(db: AsyncSession, run: RaidRun) -> dict[uuid.UUID, Row]:
    line, item = aliased(RaidRunPrice), aliased(RaidRunPrice)
    about = select(Dispute.subject).where(Dispute.order_id == Order.id, open_dispute()).limit(1).correlate(Order).scalar_subquery()
    return {order.id: Row(seat, order, *rest) for seat, order, *rest in await db.execute(
        select(RaidSeat, Order, User, line.name, item.name, about).join(Order, Order.id == RaidSeat.order_id)
        .join(User, User.id == Order.customer_id).join(line, line.id == RaidSeat.run_price_id).outerjoin(item, item.id == RaidSeat.item_id)
        .where(Order.raid_run_id == run.id, Order.status.in_(TAKES_A_SEAT)).order_by(Order.created_at)
        # Not with their run: it would be read again without its raid, for whoever has it locked
        .options(lazyload(Order.raid_run)).execution_options(populate_existing=True)
    )}


def who_else_reports(run: RaidRun, by: User, went: Iterable[uuid.UUID], customers: Iterable[uuid.UUID]) -> str | None:
    """Why this admin leaves the report to its leader, or to another admin: what they get of the run is worked out with it, as a booster who
    went or as a customer. Not for its leader, who writes it, nor for the owner, who may be the only admin."""
    if leads_now(run, by):
        return None
    what = f"You have a seat in {run.name}" if any(pays_themselves(by, who) for who in customers) \
        else f"You were in {run.name}" if any(pays_themselves(by, who) for who in went) else None
    return what and f"{what}, so its leader or another admin says how it went"


async def report_run(db: AsyncSession, number: int, data: RunReport, by: User) -> RaidRun:
    """How the run went: the bosses, each customer and who finished it. It can be written again until the run is closed. The caller
    commits, and each one hears what it says of them."""
    run = await lock_run(db, number, data, states=None)
    refuse_unless_manager(run, by)
    if run.status not in ("in_progress", "reported"):
        raise HTTPException(409, f"{how_it_is(run)}, so {'it has no report yet' if run.status == 'scheduled' else 'its report cannot change'}")
    if data.bosses_killed > data.bosses_total:
        raise HTTPException(400, f"The bosses that died are {data.bosses_killed}, and the raid has {data.bosses_total}")
    went = {who: signup for who, signup in (await signups_of(db, run)).items() if signup.status in WENT}
    finished, rows = set(data.finished), await rows_of(db, run)
    if why := who_else_reports(run, by, went, [row.order.customer_id for row in rows.values()]):
        raise HTTPException(403, why)
    if finished - went.keys():
        raise HTTPException(409, f"Somebody who is not in {run.name} cannot have finished it. Load the page again")
    if len(finished) > run.boosters:
        raise HTTPException(400, f"{len(finished)} boosters cannot have finished {run.name}: it has {run.boosters} spots")
    said = {one.seat_id: one for one in data.seats}
    if said.keys() - rows.keys():
        raise HTTPException(409, f"A seat of this report is not in {run.name}. Load the page again")
    for order_id, row in rows.items():
        if order_id not in said:
            raise HTTPException(400, f"Say of each customer if they came: {row.character} is missing")
        if row.item and said[order_id].came and said[order_id].item is None:
            raise HTTPException(400, f"Say what happened with “{row.item}”")
    # Everything that can refuse it goes before anything is written
    for who, signup in went.items():
        if who in finished:
            signup.status = "finished"
        elif signup.status not in ("absent", "left"):
            signup.status = "left"
    for order_id, row in rows.items():
        one = said[order_id]
        row.seat.is_absent = not one.came
        row.seat.item_result = one.item if one.came and row.item else None
    before = run.report_version
    run.status, run.bosses_killed, run.bosses_total, run.report_note = "reported", data.bosses_killed, data.bosses_total, data.note
    run.report_version = before + 1
    run.version += 1
    await log_run(db, AuditAction.RAID_RUN_REPORTED, run, by, {
        "bosses": f"{run.bosses_killed}/{run.bosses_total}", "finished": len(finished), "report": run.report_version,
        "did_not_come": [row.order.order_number for row in rows.values() if row.seat.is_absent],
        **({"note": run.report_note} if run.report_note else {}),
    })
    return run


def can_object(run: RaidRun, line: RaidSeat | RaidSignup) -> bool:
    """Each one says once of each report that it is not right."""
    return run.status == "reported" and line.objected_to != run.report_version


async def _object(db: AsyncSession, run: RaidRun, line: RaidSeat | RaidSignup, text: str, by: User) -> None:
    if not can_object(run, line):
        raise HTTPException(409, SAID_ALREADY)
    line.objection, line.objected_to = text, run.report_version
    run.version += 1  # an admin who is closing it reads this first
    await log_run(db, AuditAction.RAID_REPORT_WRONG, run, by, {"says": text})


async def _lock_reported(db: AsyncSession, number: int) -> RaidRun:
    run = await lock_run(db, number, states=None)
    if run.status in ("scheduled", "in_progress"):
        raise HTTPException(409, f"{run.name} has no report yet")
    if run.status != "reported":
        raise HTTPException(409, f"{how_it_is(run)}, so its report cannot change")
    return run


async def object_as_booster(db: AsyncSession, number: int, text: str, who: User) -> RaidRun:
    """What the report says of a booster is not right. The caller commits, and tells it."""
    run = await _lock_reported(db, number)
    signup = (await signups_of(db, run)).get(who.id)
    if signup is None or signup.status not in WENT:
        raise HTTPException(409, f"You were not in {run.name}")
    await _object(db, run, signup, text, who)
    return run


async def object_as_customer(db: AsyncSession, number: int, text: str, who: User) -> tuple[RaidRun, str]:
    """The same of a customer. Returns their character too: it is how their leader knows them."""
    run = await _lock_reported(db, number)
    row = next((row for row in (await rows_of(db, run)).values() if row.customer.id == who.id), None)
    if row is None:
        raise HTTPException(409, f"You have no seat in {run.name}")
    await _object(db, run, row.seat, text, who)
    return run, row.character


# ------------------------------------------------------------------------------------------------ close


def _gold_of_their_own(run: RaidRun, by: User, finished: Iterable[uuid.UUID], customers: Iterable[uuid.UUID]) -> str | None:
    """Why this admin does not say what goes back and what stays: a part of it is theirs. Not for the owner, who may be the only admin."""
    what = f"You lead {run.name}" if pays_themselves(by, run.leader_id) \
        else f"You are paid for {run.name}" if any(pays_themselves(by, who) for who in finished) \
        else f"You have a seat in {run.name}" if any(pays_themselves(by, who) for who in customers) else None
    return what and f"{what}, so another admin closes it"


async def _why_not_close(db: AsyncSession, run: RaidRun, finished: dict[uuid.UUID, RaidSignup]) -> str | None:
    if run.leader_id is None:
        return f"{run.name} has no leader: choose one among the ones who finished it" if finished else f"Nobody finished {run.name}"
    if run.leader_id not in finished:
        leader = await db.get(User, run.leader_id)
        return f"{leader.discord_username} leads {run.name} and did not finish it: choose a leader among the ones who did"
    return None


async def closing_of(db: AsyncSession, run: RaidRun, data: SeatReturns | None = None, *, by: User) -> RunClosing:
    """What closing the run does: what goes back of each seat, and what each one earns of what stays. With `data`, with what the admin
    wrote for some of the seats."""
    rows, wrote = await rows_of(db, run), {one.seat_id: one.gold for one in data.returns} if data else {}
    if wrote.keys() - rows.keys():
        raise HTTPException(409, f"A seat of this list is not in {run.name}. Load the page again")
    finished = {who: signup for who, signup in (await signups_of(db, run)).items() if signup.status == "finished"}
    people, seats, each, part = await _people(db, finished), [], [], 0
    for order_id, row in rows.items():
        price = row.order.booster_pay_base
        back = what_goes_back(run, price, row.seat)
        if (gold := wrote.get(order_id, back.gold)) != back.gold:
            if gold > price:
                raise HTTPException(400, f"{row.character} paid {price:,}g: no more than that goes back")
            back = back._replace(gold=gold, why=BY_AN_ADMIN if gold else "")
        stays = price - back.gold
        part += stays * run.boosters_rate_bp // 10_000
        each.append(share_of(stays, rate_bp=run.boosters_rate_bp, extra_bp=run.leader_extra_bp, boosters=max(1, len(finished))))
        seats.append(ClosingSeat(
            seat_id=order_id, order_number=row.order.order_number, customer=row.customer.discord_username,
            character_name=row.order.character_name, character_realm=row.order.character_realm, seat=row.bought, item=row.item,
            is_absent=row.seat.is_absent, item_result=row.seat.item_result, price=price, gives_back=back.gold, why=back.why,
            by_report=None if row.seat.to_return is None else by_the_report(run, price, row.seat).gold,
            objection=row.seat.objection, objected_before=objected_before(run, row.seat), dispute=row.dispute,
        ))
    share, leads = sum(one.share for one in each), sum(one.leader for one in each)
    boosters = [ClosingBooster(
        booster_id=who.id, name=who.discord_username, is_leader=who.id == run.leader_id, earns=leads if who.id == run.leader_id else share,
        problem=why_not_play(who), objection=finished[who.id].objection, objected_before=objected_before(run, finished[who.id]),
    ) for who in people.values()]
    given_back = sum(one.gives_back for one in seats)
    return RunClosing(
        seats=seats, boosters=sorted(boosters, key=lambda one: not one.is_leader), given_back=given_back,
        stays=sum(one.price for one in seats) - given_back, boosters_part=part,
        cannot_close=await _why_not_close(db, run, finished)
        or _gold_of_their_own(run, by, finished, [row.order.customer_id for row in rows.values()]),
    )


async def preview(db: AsyncSession, run: RaidRun, data: SeatReturns, by: User) -> RunClosing:
    """The same for who is about to close it, with the amounts that they wrote. It saves nothing."""
    refuse_unless_can(by, MANAGE_ORDERS)
    if run.status != "reported":
        raise HTTPException(409, f"{how_it_is(run)}: it is closed after its report")
    return await closing_of(db, run, data, by=by)


async def close_run(db: AsyncSession, number: int, data: RunClose, by: User) -> RaidRun:
    """It is final. What goes back of each seat is written down here, and each one is closed after the commit with it. The caller
    commits."""
    run = await lock_run(db, number, data, states=None)
    closing = await preview(db, run, data, by)
    rows = await rows_of(db, run)
    if closing.cannot_close:
        is_theirs = closing.cannot_close == _gold_of_their_own(
            run, by, [one.booster_id for one in closing.boosters], [row.order.customer_id for row in rows.values()],
        )
        raise HTTPException(403 if is_theirs else 409, closing.cannot_close)
    for one in closing.seats:
        seat = rows[one.seat_id].seat
        seat.to_return, seat.return_why = one.gives_back, one.why
    run.status, run.ended_at = "completed", _utc_now_naive()
    run.version += 1
    await db.execute(
        update(RaidSignup).where(RaidSignup.run_id == run.id, RaidSignup.status == "applied").values(status="declined", decided_by_id=by.id)
    )
    await log_run(db, AuditAction.RAID_RUN_CLOSED, run, by, {
        "given_back": closing.given_back, "stays": closing.stays, "boosters": {one.name: one.earns for one in closing.boosters},
        "seats": {one.order_number: one.gives_back for one in closing.seats if one.gives_back},
    })
    return run


async def pay_too(db: AsyncSession, number: int, booster_id: uuid.UUID, admin: User) -> tuple[RaidRun, User, int]:
    """Somebody finished a run that was closed without them. They get the same share as the others and Booster Payouts pays it: the platform puts
    it, and nobody else earns less. The caller commits, and tells it. Returns what they earn."""
    if pays_themselves(admin, booster_id):
        raise HTTPException(403, f"You were in RUN-{number}, so another admin says that you finished it")
    # They get a place in each of its seats. The seats go before their run, and an account after it
    await db.execute(
        select(Order.id).join(RaidRun, RaidRun.id == Order.raid_run_id).where(RaidRun.number == number, Order.status == OrderStatus.COMPLETED)
        .order_by(Order.id).with_for_update(of=Order)
    )
    run = await lock_run(db, number, states=("completed",))
    signup = (await signups_of(db, run)).get(booster_id)
    who = await db.scalar(
        select(User).where(User.id == booster_id).with_for_update(key_share=True).execution_options(populate_existing=True)
    )
    if signup is None or signup.status not in WENT:
        raise HTTPException(409, f"They were not in {run.name}")
    if signup.status == "finished":
        raise HTTPException(409, f"{who.discord_username} is paid for {run.name} already")
    if who.deleted_at:
        raise HTTPException(409, "Their account was deleted, so nobody would get that gold")
    places = defaultdict(list)
    for place in await db.scalars(select(OrderBooster).join(Order, Order.id == OrderBooster.order_id).where(Order.raid_run_id == run.id)):
        places[place.order_id].append(place)
    if IS_OVER not in run.told:
        raise HTTPException(409, f"The seats of {run.name} are being closed. Try again in a minute")
    earns, role = 0, role_of(signup.character_class, signup.spec)
    for order_id, theirs in places.items():
        leads = next(place.payout_amount for place in theirs if place.role == BoosterRole.LEAD)
        # Whoever led it alone has the whole part: a share is what is left of it without the extra
        share = next((place.payout_amount for place in theirs if place.role != BoosterRole.LEAD), leads - leads * run.leader_extra_bp // 10_000)
        db.add(OrderBooster(
            order_id=order_id, booster_id=who.id, role=BoosterRole(role), game_role=role, status=OrderBoosterStatus.COMPLETED,
            payout_amount=share, invited_at=run.started_at, accepted_at=run.started_at, completed_at=_utc_now_naive(),
        ))
        earns += share
    signup.status, signup.decided_by_id = "finished", admin.id
    # Their reviews count for them too
    await db.execute(update(Order).where(Order.id.in_(places)).values(required_boosters=Order.required_boosters + 1))
    await db.flush()
    await average_again(db, [who.id])
    who.total_completed = await db.scalar(completed_jobs(who.id))
    await log_run(db, AuditAction.RAID_BOOSTER_CHANGED, run, admin, {"booster": who.discord_username, "paid_too": earns})
    return run, who, earns
