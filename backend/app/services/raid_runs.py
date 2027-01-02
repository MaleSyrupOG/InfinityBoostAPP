"""The runs of a raid: what an admin writes in one, what cannot change any more and since when, and what each one reads of it.

One set of rules for the panel, the public pages and Discord. The routes commit, and after that announce_run tells the bot and
raid_notices.py whoever has to hear it. Who signs up and who gets in is in raid_crew.py, and who buys a seat in raid_seats.py.

The order of the locks: whoever changes a run locks its raid and then the run, or only the run. Whoever changes a raid
(routers/services.py) locks it first and then looks at its runs. A seat is an order: it is locked before its run. Nobody who has a run
locks a raid or an order after it, so nobody waits in a circle. Whoever writes in all the seats of a run takes them by their id, before it
(raid_night.pay_too). Whoever needs several runs at once takes them by their id, after all the orders (arrived_mail.look_at). What a change
of a run does to its seats is done after its commit, each seat on its own (raid_seats.follow_run). The sale, the balances of a customer and
every other account come after the run, as they come after an order.
What the report and the close write in the seats of a run (raid_night.py) is written with the lock of the run, and not of each order.
"""
import uuid
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import and_, func, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.models.audit import AuditAction, AuditLog
from app.models.booster_character import BoosterCharacter
from app.models.order import Faction, Order, OrderStatus, Region, _utc_now_naive
from app.models.raid import BOTH, ENDED, IN_THE_RUN, TAKES_A_SEAT, WENT, RaidRun, RaidRunPrice, RaidSeat, RaidSignup
from app.models.service import Service
from app.models.user import User
from app.owner import is_owner
from app.permissions import MANAGE_ORDERS, has_permission, pays_themselves, who_said_its_seats_were_paid
from app.schemas.raid import (
    LEADER_EXTRA_BP, AdminRun, FormBooster, FormRaid, LeaderResponse, PublicRun, RunEdit, RunForm, RunLeader, RunMove, RunRaid, RunSale, RunSeats,
    RunSellsResponse, RunVersion, RunWrite, SoldInRun,
)
from app.services.audit_service import log_audit_event
from app.services.auth import ACCOUNT_IS_SUSPENDED, NOT_A_BOOSTER, has_role
from app.services.bot_webhook import tell_bot
from app.services.marketing_service import marketing_service
from app.services.order_service import sale_price
from app.wow_classes import CLASSES

# What an admin gets without writing anything else.
CANCEL_BEFORE, SALES_CLOSE_BEFORE = timedelta(hours=24), timedelta(hours=2)
LISTED = 100  # of the runs that ended, the last ones
REMINDED, LATE = timedelta(hours=1), timedelta(minutes=30)  # before the run starts, and after it had to
LAST_CALL = timedelta(hours=12)  # before the limit to cancel
SHORT_DELAY = timedelta(hours=3)  # a run that starts so much later is the same night: its limit to cancel stays as it was
TO_DECIDE = timedelta(hours=48)  # what the customers of a run have to cancel, once it gets another date
STARTS_BEFORE = timedelta(hours=1)  # its leader can start it since then
NO_CHANNEL, IS_OVER = "no_channel", "over"  # in `told`: until its channel opens, and once it is closed with all of its seats
WHILE_THEY_GO = ("scheduled", "in_progress")  # somebody can still take the place of another booster

WITH_ITS_RAID = (selectinload(RaidRun.service), selectinload(RaidRun.prices))


# ------------------------------------------------------------------------------------- who is in a run


@dataclass
class People:
    """Who is in a run now. It is counted each time: a number that is saved can be wrong, and this one cannot."""
    seats: int = 0  # with their payment confirmed
    spots: int = 0  # boosters who are in, the leader included
    taken: Counter = field(default_factory=Counter)  # of each line that the run sells
    sent: int = 0  # seats whose customer says that they paid: nobody else buys them meanwhile, and only an admin takes them off
    sent_of: Counter = field(default_factory=Counter)
    armors: dict[uuid.UUID, Counter] = field(default_factory=lambda: defaultdict(Counter))  # who has each line
    bought: set[uuid.UUID] = field(default_factory=set)  # the lines that somebody has bought at any time
    was_bought: bool = False
    signed_up: bool = False  # a booster read what it pays and signed up, whatever happened since. A leader that was named did not
    leads: Faction | None = None  # the faction of the leader. None: there is none, or they have not said it


def is_sent():
    """Condition on Order: it waits for its payment, and its customer says that they sent it or a part of it arrived."""
    return and_(Order.status == OrderStatus.PENDING, or_(Order.payment_submitted_at.is_not(None), Order.gold_paid > 0))


async def people_in(db: AsyncSession, runs: Sequence[RaidRun]) -> dict[uuid.UUID, People]:
    found = {run.id: People() for run in runs}
    for run_id, status, sent, character_class, line, item, number in await db.execute(
        select(
            Order.raid_run_id, Order.status, is_sent().label("sent"), Order.character_class, RaidSeat.run_price_id, RaidSeat.item_id,
            func.count(),
        )
        .outerjoin(RaidSeat, RaidSeat.order_id == Order.id).where(Order.raid_run_id.in_(list(found)))
        .group_by(
            Order.raid_run_id, Order.status, text("sent"), Order.character_class, RaidSeat.run_price_id, RaidSeat.item_id,
        )
    ):
        people, lines = found[run_id], [one for one in (line, item) if one]
        people.was_bought = True
        people.bought.update(lines)
        if status in TAKES_A_SEAT:
            people.seats += number
            people.taken.update(dict.fromkeys(lines, number))
            if wears := CLASSES.get(character_class or ""):
                for one in lines:
                    people.armors[one][wears.armor] += number
        elif sent:
            people.sent += number
            people.sent_of.update(dict.fromkeys(lines, number))
    leaders = {run.id: run.leader_id for run in runs}
    for run_id, booster_id, status, is_named, faction in await db.execute(
        select(RaidSignup.run_id, RaidSignup.booster_id, RaidSignup.status, RaidSignup.is_named, RaidSignup.faction)
        .where(RaidSignup.run_id.in_(list(found)))
    ):
        found[run_id].spots += status in IN_THE_RUN
        found[run_id].signed_up |= not is_named
        if booster_id == leaders[run_id]:
            found[run_id].leads = faction
    return found


def places_left(run: RaidRun, people: People, line: RaidRunPrice | None = None, *, but_sent: bool = True) -> int:
    """How many seats of a run are left, or how many of a line that it sells. With `but_sent` the payments that were sent hold theirs:
    it is what can be bought. Without it, only who is confirmed does: it is what can be taken."""
    left = run.seats - people.seats - (people.sent if but_sent else 0)
    if line is not None and line.max_sold is not None:
        left = min(left, line.max_sold - people.taken[line.id] - (people.sent_of[line.id] if but_sent else 0))
    return max(0, left)


def left_to_buy(run: RaidRun, people: People) -> int:
    """How many seats somebody can still buy. The maximums of the types can add up to fewer than the seats of the run, and a type can be off."""
    types = sum(places_left(run, people, line) for line in run.prices if line.kind == "seat" and line.is_active)
    return min(places_left(run, people), types)


@dataclass
class Place:
    status: str
    character_class: str
    spec: str
    character: str | None


@dataclass
class AsItIs:
    """What somebody has to hear if it changes. Two of them say what a change did, whoever made it and from wherever."""
    status: str = "scheduled"
    start_at: datetime | None = None
    leader_id: uuid.UUID | None = None
    places: dict[uuid.UUID, Place] = field(default_factory=dict)  # everybody who signed up or was named
    lines: dict[uuid.UUID, tuple] = field(default_factory=dict)  # what the report says of each one: their account, or their order


async def as_it_is(db: AsyncSession, run: RaidRun) -> AsItIs:
    signups = await signups_of(db, run)
    return AsItIs(run.status, run.start_at, run.leader_id, {
        who: Place(
            signup.status, signup.character_class, signup.spec,
            f"{signup.character_name}-{signup.character_realm}" if signup.character_name else None,
        ) for who, signup in signups.items()
    }, await _lines_of(db, run, signups) if run.report_version else {})


async def _lines_of(db: AsyncSession, run: RaidRun, signups: dict[uuid.UUID, RaidSignup]) -> dict[uuid.UUID, tuple]:
    """Whoever did not come has no bosses in their line: for them it does not matter how many died."""
    bosses = run.bosses_killed, run.bosses_total
    lines = {who: (signup.status == "finished", bosses) for who, signup in signups.items() if signup.status in WENT}
    for order_id, is_absent, item in await db.execute(
        select(RaidSeat.order_id, RaidSeat.is_absent, RaidSeat.item_result).join(Order, Order.id == RaidSeat.order_id)
        .where(Order.raid_run_id == run.id, Order.status.in_(TAKES_A_SEAT))
    ):
        lines[order_id] = (True,) if is_absent else (False, item, bosses)
    return lines


# ----------------------------------------------------------------------------------- Alliance and Horde


def faction_name(faction: str) -> str:
    return Faction(faction).value.capitalize()


async def linked_character(db: AsyncSession, who: User, region: Region) -> BoosterCharacter | None:
    """The one that they linked, if it is of this region."""
    return await db.scalar(select(BoosterCharacter).where(
        BoosterCharacter.discord_id == who.discord_id, BoosterCharacter.region == region.value,
    ))


def refuse_other_faction(takes: str, faction: Faction | None, who: str | None = None) -> None:
    """Nobody of the other faction is in a run of one: `takes` is the one of the run, or BOTH. `faction`: None if nobody knows it. `who`:
    their name, if it is somebody else who reads this."""
    if takes != BOTH and faction and faction != takes:
        about = f", and {who} plays {faction_name(faction)}" if who else ""
        raise HTTPException(409, f"This run is only for the {faction_name(takes)}{about}")


def how_they_get_in(run: RaidRun, leads: Faction | None, theirs: Faction) -> str | None:
    """What a customer reads if the leader may not be able to invite them: before they pay, in their order and in what they are told. None: there
    is nothing to say. The game has let more people in with each version, so it says what always works, and not that it is forbidden.
    `leads`: the faction of the leader (People.leads)."""
    if run.faction != BOTH or run.status not in WHILE_THEY_GO or leads == theirs:
        return None
    if leads:
        why = f"Its leader plays {faction_name(leads)} and you {faction_name(theirs)}, so"
    elif run.leader_id:
        why = "Its leader has not said their faction yet. If it is not yours,"
    else:
        why = "It has no leader yet. If theirs is not your faction,"
    return f"{why} the game may not let them invite you: they put the raid in the Group Finder and you apply to it, or you become BattleTag friends."


def may_not_be_invited(run: RaidRun, leads: Faction | None, theirs: Faction | None) -> str | None:
    """The same of a customer or a booster, for who leads the run. None if nobody knows one of the two factions."""
    if not leads or not theirs or leads == theirs or run.status not in WHILE_THEY_GO:
        return None
    return f"Plays {faction_name(theirs)} and the leader {faction_name(leads)}: they may have to come in by the Group Finder"


# ------------------------------------------------------------------------------- the notices with an hour


def moments(run: RaidRun) -> dict[str, tuple[datetime, datetime | None]]:
    """When each notice with an hour is told, and until when it is of any use (raid_notices.py says them)."""
    return {
        "last_call": (run.cancel_until - LAST_CALL, run.cancel_until), "limit": (run.cancel_until, run.start_at),
        "sales": (run.sales_close_at, run.start_at),
        "soon": (run.start_at - REMINDED, run.start_at), "late": (run.start_at + LATE, None),
    }


def _start_the_notices_again(run: RaidRun) -> None:
    """The run has another date. What has passed in it too is not told: whoever wrote the date knows."""
    now, hours = _utc_now_naive(), moments(run)
    run.told = [name for name in run.told or [] if name not in hours] + [name for name, (since, _) in hours.items() if since <= now]


# ------------------------------------------------------------------------------------ writing in a run


async def _raid(db: AsyncSession, service_id: uuid.UUID) -> Service:
    """The raid of a run that is being written, locked: it stays a raid, with room for the run and with its list."""
    raid = await db.scalar(
        select(Service).where(Service.id == service_id).options(selectinload(Service.raid_prices))
        .with_for_update(key_share=True).execution_options(populate_existing=True)
    )
    if not raid:
        raise HTTPException(404, "This raid is gone. Load the page again")
    if raid.raid_max_players is None:
        raise HTTPException(409, f"{raid.name} is not a raid")
    return raid


async def lock_run(
    db: AsyncSession, number: int, seen: RunVersion | None = None, *, states: Sequence[str] | None = ("scheduled",),
) -> RaidRun:
    """The run that somebody changes. Refused if it is in none of the `states`, or if it is not the one that whoever changes it has on
    their screen any more (`seen`). Without `states`, whoever calls it looks at that. How it was is in `was`."""
    run = await db.scalar(
        select(RaidRun).where(RaidRun.number == number)
        .options(*WITH_ITS_RAID, selectinload(RaidRun.service).selectinload(Service.raid_prices))
        .with_for_update(of=RaidRun).execution_options(populate_existing=True)
    )
    if not run:
        raise HTTPException(404, "This run does not exist")
    if seen and run.version != seen.version:
        raise HTTPException(409, f"Somebody has changed {run.name} meanwhile. Load the page again to see it")
    if states and run.status not in states:
        raise HTTPException(409, f"{how_it_is(run)}, so it cannot change")
    run.was = await as_it_is(db, run)
    return run


def how_it_is(run: RaidRun) -> str:
    """The beginning of a refusal."""
    return f"{run.name} is {run.status.replace('_', ' ')}"


def _refuse_off(raid: Service) -> None:
    if not raid.is_active:
        raise HTTPException(409, f"{raid.name} is not on sale: turn it on in Services first")


def _refuse_past(start_at: datetime) -> None:
    """It goes before anything is worked out from the date: there is no day before the first one of the calendar."""
    if start_at <= _utc_now_naive():
        raise HTTPException(400, "The run has to start in the future")


def _check_dates(start_at: datetime, cancel_until: datetime, sales_close_at: datetime) -> None:
    _refuse_past(start_at)
    if sales_close_at > start_at:
        raise HTTPException(400, "The sales close before the run starts, or when it does")
    if cancel_until > sales_close_at:
        raise HTTPException(400, "A seat cannot be cancelled after the sales close")
    if sales_close_at <= _utc_now_naive():
        raise HTTPException(400, "The sales would have closed already: they close before the run starts. Write a later date for them")


def _refuse_frozen(run: RaidRun, data: RunWrite, people: People) -> None:
    """What somebody has read before they paid, or before they signed up, does not change under them."""
    if people.was_bought:
        for what, is_same in (
            ("raid", data.service_id == run.service_id), ("region", data.region == run.region), ("armor", data.armor == run.armor),
        ):
            if not is_same:
                raise HTTPException(409, f"Somebody has bought a seat in {run.name}, so its {what} cannot change")
    if people.signed_up:
        for what, is_same in (
            ("the extra of its leader", data.leader_extra_bp == run.leader_extra_bp),
            ("what its boosters earn", data.boosters_rate_bp in (None, run.boosters_rate_bp)),
        ):
            if not is_same:
                raise HTTPException(409, f"A booster has signed up for {run.name} and read what it pays, so {what} cannot change")
    if people.seats:
        if data.start_at != run.start_at:
            raise HTTPException(409, f"Somebody has a seat in {run.name}, so its date only changes with Move run")
        if _dates(data)[1] < run.cancel_until:  # what would be saved: a form that leaves it out gets 24 hours before
            raise HTTPException(409, f"Somebody has a seat in {run.name}, so its limit to cancel cannot be earlier")
    if data.seats < people.seats:
        raise HTTPException(409, f"{people.seats} seats of {run.name} are taken: it cannot have fewer")


def _lines(kept: Sequence[RaidRunPrice], raid: Service, data: RunWrite, people: People) -> list[RaidRunPrice]:
    """What the run sells for each row of the form: a line that it has, or a new one with the name and the text of the list.
    `kept` are the lines of the run, also the ones that are off."""
    listed = {price.id: price for price in raid.raid_prices}
    by_id, by_list = {line.id: line for line in kept}, {line.raid_price_id: line for line in kept if line.raid_price_id}
    lines: list[RaidRunPrice] = []
    for row in data.sells:
        line = by_list.get(row.raid_price_id) if row.raid_price_id else by_id.get(row.id)
        if line is None:
            price = listed.get(row.raid_price_id)
            if price is None:
                raise HTTPException(
                    409, f"Something that this run sells is not in the price list of {raid.name} any more. Load the page again",
                )
            if not price.is_active:
                raise HTTPException(409, f"“{price.name}” is off in the price list of {raid.name}")
            line = by_list[price.id] = RaidRunPrice(
                id=uuid.uuid4(), raid_price_id=price.id, kind=price.kind, name=price.name, description=price.description,
            )
        if line in lines:
            raise HTTPException(400, "The same type is there twice")
        if line.kind == "item" and row.max_sold not in (None, 1):
            raise HTTPException(400, f"“{line.name}” is for one customer: an item has no maximum")
        if row.max_sold and row.max_sold > data.seats:
            raise HTTPException(400, f"“{line.name}” has a maximum of {row.max_sold}, and the run has {data.seats} seats")
        if row.max_sold and row.max_sold < people.taken[line.id]:
            raise HTTPException(
                409, f"{people.taken[line.id]} seats of “{line.name}” are taken: its maximum cannot be lower",
            )
        lines.append(line)
    if not any(line.kind == "seat" for line in lines):
        raise HTTPException(400, "A run sells one type of seat at least")
    return lines


def _sell(run: RaidRun, lines: Sequence[RaidRunPrice], data: RunWrite, people: People) -> None:
    """The run sells these lines, in this order. One that is missing goes, or stays off if somebody bought it: their order says
    what it was."""
    for place, (line, row) in enumerate(zip(lines, data.sells)):
        line.price, line.sort_order, line.is_active = row.price, place, True
        line.max_sold = 1 if line.kind == "item" else row.max_sold
    off = [line for line in run.prices if line not in lines and line.id in people.bought]
    for place, line in enumerate(off, len(lines)):
        line.is_active, line.sort_order = False, place
    run.prices = [*lines, *off]


def why_not_play(booster: User | None) -> str | None:
    """Why somebody has no place among the boosters of a run. None: they can."""
    if not booster or not (has_role(booster, "booster") or has_role(booster, "admin")):
        return NOT_A_BOOSTER
    return ACCOUNT_IS_SUSPENDED if booster.is_banned else None


async def signups_of(db: AsyncSession, run: RaidRun) -> dict[uuid.UUID, RaidSignup]:
    return {signup.booster_id: signup for signup in await db.scalars(
        select(RaidSignup).where(RaidSignup.run_id == run.id).execution_options(populate_existing=True)
    )}


async def has_a_seat(db: AsyncSession, run: RaidRun, who: User) -> bool:
    return await db.scalar(select(Order.id).where(
        Order.raid_run_id == run.id, Order.customer_id == who.id, Order.status != OrderStatus.CANCELLED,
    ).limit(1)) is not None


def _usual_pay() -> tuple[int, int]:
    """What a run pays, unless an admin writes another thing: the extra of its leader and the part of its boosters."""
    return LEADER_EXTRA_BP, get_settings().booster_earnings_rate_bp


def said_so(name: str, run: RaidRun) -> str:
    """Why nobody puts them in a run. `name`: "You", if it is themselves who read it."""
    return f"{name} said that a seat of {run.name} was paid, so somebody else boosts in it"


async def who_wrote_its_pay(db: AsyncSession, run: RaidRun) -> set[uuid.UUID]:
    """Who wrote what the leader or the boosters of a run get now, if it is not the usual. The Audit Log has who changed each of the two: not
    who only saved the form again."""
    names = [name for name, usual in zip(("leader_extra_bp", "boosters_rate_bp"), _usual_pay()) if getattr(run, name) != usual]
    wrote = {}
    for by, details in await db.execute(select(AuditLog.user_id, AuditLog.details).where(
        AuditLog.resource_type == "raid_run", AuditLog.resource_id == run.name,
        AuditLog.action.in_((AuditAction.RAID_RUN_SCHEDULED.value, AuditAction.RAID_RUN_UPDATED.value)),
    ).order_by(AuditLog.created_at)) if names else ():
        wrote |= {name: by for name in names if name in details.get("changes", details)}  # a new run has everything that it was written with
    return set(wrote.values())


async def kept_out(db: AsyncSession, run: RaidRun, by: User, *people: User) -> dict[uuid.UUID, str]:
    """Which of these people `by` does not put among the boosters of a run, and why. Nobody puts in it whoever said that one of its seats was paid,
    and another admin puts in it whoever wrote what it pays, if it is not the usual. Not the owner, who may be the only admin."""
    said, wrote = (await who_said_its_seats_were_paid(db, run.id))[run.id], await who_wrote_its_pay(db, run)
    found, is_admin = {}, has_permission(by, MANAGE_ORDERS)
    for who in people:
        name, them = ("You", "you") if who.id == by.id else (who.discord_username, "them")
        if is_owner(who.discord_id):
            continue
        if who.id in said:
            found[who.id] = said_so(name, run)
        elif who.id in wrote and (who.id == by.id or not is_admin):
            found[who.id] = f"{name} wrote what {run.name} pays, and it is not the usual: another admin, or the owner, puts {them} in it"
    return found


def why_not_lead(run: RaidRun, admin: User, said: Collection[uuid.UUID], signup: RaidSignup | None = None) -> str | None:
    """Why this admin does not make themselves the leader of a run: what its leader gets would be what they decided. None: they can. `said`: who
    said that its seats were paid. `signup`: theirs, once it has started. Not for the owner, who may be the only admin."""
    if is_owner(admin.discord_id):
        return None
    if run.status == "reported":
        return f"You finished {run.name}, so another admin makes you its leader"
    if admin.id in said:
        return said_so("You", run)
    if run.status == "in_progress" and signup is not None and signup.status in WENT:
        return f"{run.name} has started and you have been in it, so another admin makes you its leader"
    if (run.leader_extra_bp, run.boosters_rate_bp) != _usual_pay():
        return f"What the leader or the boosters of {run.name} get is not the usual: another admin, or the owner, makes you its leader"
    return None


def _another_writes_pay(run: RaidRun | None, admin: User, leads: bool, signup: RaidSignup | None) -> str | None:
    """Why another admin writes what a run pays: this one leads it, or has a place in it. Not for the owner, who may be the only admin."""
    if is_owner(admin.discord_id):
        return None
    are = "lead" if leads or run and run.leader_id == admin.id else "boost in" if signup and signup.status == "accepted" else None
    return are and f"You {are} this run: another admin, or the owner, writes what its leader and its boosters get."


async def _refuse_ones_own_pay(
    db: AsyncSession, run: RaidRun | None, data: RunWrite, admin: User, signups: dict[uuid.UUID, RaidSignup],
) -> None:
    """Whoever leads a run, before this form or after it, or has a place in it, does not write what it pays to them and to its boosters. None: it
    is a new one."""
    leads = data.leader is not None and pays_themselves(admin, data.leader.user_id)
    led = run is not None and pays_themselves(admin, run.leader_id)
    before = (run.leader_extra_bp, run.boosters_rate_bp) if run else _usual_pay()
    if before != (data.leader_extra_bp, before[1] if data.boosters_rate_bp is None else data.boosters_rate_bp) and (
        another := _another_writes_pay(run, admin, leads, signups.get(admin.id))
    ):
        raise HTTPException(403, another)
    if leads and run and not led and (why := why_not_lead(run, admin, (await who_said_its_seats_were_paid(db, run.id))[run.id])):
        raise HTTPException(403, why)


@dataclass
class Leads:
    """Who leads a run from now on, once everything that can refuse it was looked at."""
    who: User | None
    plays: RunLeader | None
    before_stays: bool  # the leader of before is a booster of the run now
    character: BoosterCharacter | None = None  # what they linked, of somebody who has not signed up


async def refuse_who_said_it_was_paid(db: AsyncSession, run: RaidRun, who: User) -> None:
    """For who names them the leader. What they read if it is themselves is in why_not_lead."""
    if not is_owner(who.discord_id) and who.id in (await who_said_its_seats_were_paid(db, run.id))[run.id]:
        raise HTTPException(403, said_so(who.discord_username, run))


async def new_leader(
    db: AsyncSession, run: RaidRun, leader: RunLeader | None, boosters: int, signups: dict[uuid.UUID, RaidSignup], *, keep: bool = False,
    written: RunWrite | None = None,
) -> Leads:
    """Refused if they cannot lead, or if the run has no place for them. `keep`: the leader of before stays as a booster if there is a
    free place, and if not they leave theirs. `written`: what the run is going to be, if it changes in the same step."""
    who, character = await db.get(User, leader.user_id) if leader else None, None
    if leader and leader.user_id != run.leader_id:
        if why := why_not_play(who):
            raise HTTPException(400, why)
        if await has_a_seat(db, run, who):
            raise HTTPException(409, f"{who.discord_username} has a seat in {run.name}: they cannot be a booster of it too")
        await refuse_who_said_it_was_paid(db, run, who)
        signup, place = signups.get(who.id), written or run
        if signup is None:
            character = await linked_character(db, who, place.region)
        known = signup.faction if signup else character.known_faction if character else None
        refuse_other_faction(place.faction, known, who.discord_username)
    accepted = {booster_id for booster_id, signup in signups.items() if signup.status == "accepted"}
    there = accepted | ({who.id} if who else set())  # the new one can have a place already
    leaves = {run.leader_id} - {who.id if who else None}
    stays = keep and bool(leaves & there) and len(there) <= boosters
    spots = len(there if stays else there - leaves)
    if spots == boosters + 1 and there != accepted:
        raise HTTPException(
            409, f"{run.name} has its {boosters} boosters, and {who.discord_username} is not one of them. Take somebody out first, or choose "
            "a leader who is in it",
        )
    if spots > boosters:
        raise HTTPException(409, f"{spots} boosters of {run.name} are in: it cannot have fewer")
    return Leads(who, leader, stays, character)


async def name_leader(db: AsyncSession, run: RaidRun, leads: Leads, signups: dict[uuid.UUID, RaidSignup], admin: User) -> None:
    """Who leads the run has one of its places. The one of before leaves theirs, unless they stay as a booster, and can be accepted again.
    Their row stays, also if they never signed up: it says who leaves the channel of the run."""
    who, before = leads.who, signups.get(run.leader_id)
    if before and (who is None or who.id != run.leader_id) and not leads.before_stays and before.status == "accepted":
        before.status, before.decided_by_id = out_of(run), admin.id
    run.leader_id = who.id if who else None
    if who is None:
        return
    signup = signups.get(who.id)
    if signup is None:
        character = leads.character
        named = character if character and character.in_the_game else None  # with another name nobody can invite them: they write it, as who has none
        signup = RaidSignup(
            run_id=run.id, booster_id=who.id, character_name=named.character_name if named else None,
            character_realm=named.character_realm if named else None, faction=character.known_faction if character else None, is_named=True,
        )
        db.add(signup)
    signup.character_class, signup.spec = leads.plays.character_class, leads.plays.spec
    if signup.status != "accepted":
        signup.status, signup.decided_by_id = "accepted", admin.id


def out_of(run: RaidRun) -> str:
    """How a booster is whom somebody takes out of a run: once it started, they were in it."""
    return "declined" if run.status == "scheduled" else "left"


async def _refuse_left_out(db: AsyncSession, run: RaidRun, faction: str, signups: dict[uuid.UUID, RaidSignup], leads: Leads) -> None:
    """Whoever bought a seat or signed up is not put out of the run by the faction that it takes. The leader of before does not count if they
    leave it in the same step, and neither does who has not said their faction."""
    if faction in (BOTH, run.faction):
        return
    gone = run.leader_id if not leads.before_stays and (leads.who is None or leads.who.id != run.leader_id) else None
    boosters = [
        who for who, signup in signups.items()
        if signup.status in ("applied", "accepted") and signup.faction not in (None, faction) and who != gone
    ]
    out = [
        *await db.scalars(
            select(User.discord_username).join(Order, Order.customer_id == User.id)
            .where(Order.raid_run_id == run.id, Order.status != OrderStatus.CANCELLED, Order.faction != Faction(faction)).order_by(Order.created_at)
        ),
        *await db.scalars(select(User.discord_username).where(User.id.in_(boosters)).order_by(User.discord_username)),
    ]
    if out:
        shown = out if len(out) <= 6 else [*out[:5], f"{len(out) - 5} more"]
        names = shown[0] if len(shown) == 1 else f"{', '.join(shown[:-1])} and {shown[-1]}"
        plays = f"{'plays' if len(out) == 1 else 'play'} {faction_name(next(one for one in Faction if one != faction))}"
        raise HTTPException(409, f"{names} {plays} in {run.name}, so it cannot be only for the {faction_name(faction)}")


def _dates(data: RunWrite) -> tuple[datetime, datetime, datetime]:
    """When it starts, until when a seat is cancelled and when the sales close."""
    return (
        data.start_at, data.cancel_until or data.start_at - CANCEL_BEFORE, data.sales_close_at or data.start_at - SALES_CLOSE_BEFORE,
    )


def _refuse_size(raid: Service, data: RunWrite) -> None:
    people = data.seats + data.boosters
    if people > raid.raid_max_players:
        raise HTTPException(
            400, f"{data.seats} seats and {data.boosters} boosters are {people} people, and {raid.raid_max_players} fit in {raid.name}",
        )


def _write(run: RaidRun, raid: Service, data: RunWrite) -> None:
    """What the form says, but for what the run sells and who leads it."""
    before, now = (run.start_at, run.cancel_until, run.sales_close_at), _dates(data)
    run.start_at, run.cancel_until, run.sales_close_at = now
    if now[:2] != before[:2]:  # and not for the sales alone: the next delay would count from now, and not from the date of the limit
        run.agreed_start_at = run.start_at
    if now != before:
        _start_the_notices_again(run)
    run.service, run.region, run.armor, run.faction = raid, data.region, data.armor, data.faction
    run.seats, run.boosters, run.roles = data.seats, data.boosters, data.roles
    run.leader_extra_bp = data.leader_extra_bp
    if data.boosters_rate_bp is not None:
        run.boosters_rate_bp = data.boosters_rate_bp


async def log_run(db: AsyncSession, action: AuditAction, run: RaidRun, admin: User, details: dict) -> None:
    await log_audit_event(
        db, action, admin, resource_type="raid_run", resource_id=run.name, resource_name=f"{run.name} - {run.service.name}",
        details=details,
    )


def _as_logged(run: RaidRun) -> dict:
    """What the audit log keeps of a run, to see what an edit changed."""
    written = ("seats", "boosters", "roles", "armor", "faction", "leader_extra_bp", "boosters_rate_bp")
    return {
        "raid": run.service.name, "region": run.region.value, **{name: getattr(run, name) for name in written},
        **{name: getattr(run, name).isoformat() for name in ("start_at", "cancel_until", "sales_close_at")},
        "leader_id": str(run.leader_id) if run.leader_id else None,
        "sells": [{"name": line.name, "price": line.price, "max_sold": line.max_sold} for line in run.prices if line.is_active],
    }


async def schedule_run(db: AsyncSession, data: RunWrite, admin: User) -> RaidRun:
    """A new run. The caller commits."""
    raid = await _raid(db, data.service_id)
    _refuse_off(raid)
    run = RaidRun(
        id=uuid.uuid4(), created_by_id=admin.id, boosters_rate_bp=get_settings().booster_earnings_rate_bp, status="scheduled",
        version=1,
    )
    await _refuse_ones_own_pay(db, None, data, admin, {})
    _refuse_size(raid, data)
    _refuse_past(data.start_at)
    _check_dates(*_dates(data))
    lines, leads = _lines([], raid, data, People()), await new_leader(db, run, data.leader, data.boosters, {}, written=data)
    _write(run, raid, data)
    _sell(run, lines, data, People())
    db.add(run)
    await db.flush()
    await name_leader(db, run, leads, {}, admin)
    await log_run(db, AuditAction.RAID_RUN_SCHEDULED, run, admin, _as_logged(run))
    return run


async def edit_run(db: AsyncSession, number: int, data: RunEdit, admin: User) -> RaidRun:
    """The form of a run, sent again. The caller commits."""
    raid = await _raid(db, data.service_id)
    run = await lock_run(db, number, data)
    people, signups, before = (await people_in(db, [run]))[run.id], await signups_of(db, run), _as_logged(run)
    # Everything that can refuse it goes before anything is written
    _refuse_frozen(run, data, people)
    await _refuse_ones_own_pay(db, run, data, admin, signups)
    if raid.id != run.service_id:  # the runs of a raid that was turned off can still change
        _refuse_off(raid)
    _refuse_size(raid, data)
    if data.start_at != run.start_at:
        _refuse_past(data.start_at)
    if _dates(data) != (run.start_at, run.cancel_until, run.sales_close_at):
        _check_dates(*_dates(data))
        if _dates(data)[1] > _utc_now_naive():
            await _refuse_to_give_back_ones_own(db, run, admin)
    # Of another raid it keeps nothing: nobody has bought it
    lines = _lines(run.prices if raid.id == run.service_id else [], raid, data, people)
    leads = await new_leader(db, run, data.leader, data.boosters, signups, keep=data.keep_leader, written=data)
    await _refuse_left_out(db, run, data.faction, signups, leads)
    _write(run, raid, data)
    _sell(run, lines, data, people)
    await name_leader(db, run, leads, signups, admin)
    run.version += 1
    now = _as_logged(run)
    if changes := {name: {"old": before[name], "new": value} for name, value in now.items() if before[name] != value}:
        await log_run(db, AuditAction.RAID_RUN_UPDATED, run, admin, {"changes": changes})
    return run


async def who_else_cancels(db: AsyncSession, runs: Sequence[RaidRun], admin: User) -> dict[uuid.UUID, str]:
    """The runs where this admin has a seat that its customer cannot cancel any more, with what they read where the button would be. Cancelling the
    run, or giving everybody time to cancel again, is for another admin there, as cancelling that seat is (refuse_to_cancel_ones_own).
    Not for the owner, who may be the only admin."""
    now = _utc_now_naive()
    late = [run for run in runs if (
        run.cancel_until <= now if run.status == "scheduled" else run.status == "reported" and not run.bosses_killed)]
    if not late or is_owner(admin.discord_id):
        return {}
    theirs = set(await db.scalars(select(Order.raid_run_id).where(
        Order.raid_run_id.in_([run.id for run in late]), Order.status.in_(TAKES_A_SEAT),
        or_(Order.customer_id == admin.id, Order.advertiser_id == admin.id),  # is_their_own
    )))
    or_moves_it = ", or gives it another date or another limit to cancel: you can only delay it, 3 hours at most"  # SHORT_DELAY
    return {run.id: (
        f"You have a seat in {run.name} that can no longer be cancelled for gold. Another admin, or the owner, cancels the run"
        f"{or_moves_it if run.status == 'scheduled' else ''}"
    ) for run in late if run.id in theirs}


async def _refuse_to_give_back_ones_own(db: AsyncSession, run: RaidRun, admin: User) -> None:
    if why := (await who_else_cancels(db, [run], admin)).get(run.id):
        raise HTTPException(403, why)


async def set_seats(db: AsyncSession, number: int, data: RunSeats, admin: User) -> RaidRun:
    """Room for more customers, or for fewer, without the rest of the form. The caller commits."""
    run = await lock_run(db, number, data)
    taken, before = (await people_in(db, [run]))[run.id].seats, run.seats
    if data.seats < taken:
        raise HTTPException(409, f"{taken} seats of {run.name} are taken: it cannot have fewer")
    if (people := data.seats + run.boosters) > run.service.raid_max_players:
        raise HTTPException(
            400, f"{data.seats} seats and {run.boosters} boosters are {people} people, and {run.service.raid_max_players} fit in "
            f"{run.service.name}",
        )
    if high := next((line for line in run.prices if line.is_active and line.kind == "seat" and (line.max_sold or 0) > data.seats), None):
        raise HTTPException(409, f"“{high.name}” has a maximum of {high.max_sold}: change it on the website first")
    if data.seats == before:
        return run
    run.seats = data.seats
    run.version += 1
    await log_run(db, AuditAction.RAID_RUN_UPDATED, run, admin, {"changes": {"seats": {"old": before, "new": run.seats}}})
    return run


async def _has_customers(db: AsyncSession, run: RaidRun) -> bool:
    return await db.scalar(
        select(Order.id).where(Order.raid_run_id == run.id, Order.status != OrderStatus.CANCELLED).limit(1)
    ) is not None


def _with_another_date(run: RaidRun, start_at: datetime, now: datetime, has_customers: bool) -> tuple[datetime, datetime, datetime]:
    """The limits keep their distance. Who has a seat gets TO_DECIDE at least to cancel it, until the sales close."""
    closes, limit = run.sales_close_at + (start_at - run.start_at), start_at - (run.agreed_start_at - run.cancel_until)
    if has_customers and closes <= now:
        raise HTTPException(
            400, f"{run.name} would start too soon: its customers need time to cancel, and its sales would have closed already. Choose a "
            "later date, or cancel it",
        )
    dates = start_at, min(closes, max(limit, now + TO_DECIDE) if has_customers else limit), closes
    _check_dates(*dates)
    return dates


async def move_run(db: AsyncSession, number: int, data: RunMove, admin: User) -> RaidRun:
    """Another date. A short delay is counted from the date that the limit to cancel was agreed with, so several of them are not a longer
    one. The caller commits."""
    run = await lock_run(db, number, data)
    _refuse_past(data.start_at)
    before, now, has_customers = run.start_at, _utc_now_naive(), await _has_customers(db, run)
    is_short, later = has_customers and timedelta() <= data.start_at - run.agreed_start_at <= SHORT_DELAY, data.start_at - before
    if is_short and run.cancel_until <= now:
        # The same night. Who had lost the right to their gold does not have it again for it, and sales that were closed stay closed
        dates = data.start_at, run.cancel_until, run.sales_close_at + (later if run.sales_close_at > now else timedelta())
    elif is_short:  # nobody has lost anything yet: the limit goes with the run
        dates, run.agreed_start_at = (data.start_at, run.cancel_until + later, run.sales_close_at + later), data.start_at
    else:
        dates = _with_another_date(run, data.start_at, now, has_customers)
        await _refuse_to_give_back_ones_own(db, run, admin)
        run.agreed_start_at = data.start_at
        # Who could not come said it of the other date. With this one they decide again
        seats = select(Order.id).where(Order.raid_run_id == run.id)
        await db.execute(update(RaidSeat).where(RaidSeat.order_id.in_(seats), RaidSeat.is_absent).values(is_absent=False))
    run.start_at, run.cancel_until, run.sales_close_at = dates
    _start_the_notices_again(run)
    run.version += 1
    await log_run(db, AuditAction.RAID_RUN_MOVED, run, admin, {"from": before.isoformat(), "to": data.start_at.isoformat()})
    return run


async def cancel_run(db: AsyncSession, number: int, data: RunVersion, admin: User) -> RaidRun:
    """It is final. Whoever waited for an answer to their sign-up has one, and who has a seat gets everything back after the commit
    (raid_seats.follow_run). Once it started, only if its report says that no boss died. The caller commits."""
    run = await lock_run(db, number, data, states=("scheduled", "in_progress", "reported"))
    if run.status == "in_progress":
        raise HTTPException(409, f"{run.name} has started: write its report first. If no boss died, it can be cancelled")
    if run.bosses_killed:
        raise HTTPException(409, f"A boss died in {run.name}, so it is closed with what goes back, and not cancelled")
    await _refuse_to_give_back_ones_own(db, run, admin)
    run.status, run.ended_at = "cancelled", _utc_now_naive()
    run.version += 1
    await db.execute(
        update(RaidSignup).where(RaidSignup.run_id == run.id, RaidSignup.status == "applied")
        .values(status="declined", decided_by_id=admin.id)
    )
    await log_run(db, AuditAction.RAID_RUN_CANCELLED, run, admin, {"start_at": run.start_at.isoformat()})
    return run


def announce_run(run: RaidRun, tasks: BackgroundTasks) -> None:
    """After the commit: its message in Discord shows how it is now. If this is lost, the bot finds it by itself."""
    tasks.add_task(tell_bot, "raid-update", {"run_number": run.number})


# ------------------------------------------------------------------------------------- reading the runs


def comes(now: datetime) -> tuple:
    """Conditions on RaidRun and its Service: it is in the list of the runs that come, for everybody."""
    return RaidRun.status == "scheduled", RaidRun.start_at > now, Service.is_active.is_(True)


def is_coming(run: RaidRun, now: datetime) -> bool:
    """The same, for a run that has been read."""
    return run.status == "scheduled" and run.start_at > now and run.service.is_active


async def read_runs(db: AsyncSession, *where, order_by=(RaidRun.start_at, RaidRun.number), limit: int | None = None) -> list[RaidRun]:
    return list(await db.scalars(
        select(RaidRun).join(RaidRun.service).where(*where).options(*WITH_ITS_RAID).order_by(*order_by).limit(limit)
    ))


async def as_public(db: AsyncSession, runs: Sequence[RaidRun], people: dict[uuid.UUID, People] | None = None) -> list[dict]:
    """What anybody reads of each run: a PublicRun. `people`: people_in of them, for whoever has read it already."""
    people = people or await people_in(db, runs)
    sales = await marketing_service.get_flash_sales_of(db, [run.service for run in runs])
    now, shown = _utc_now_naive(), []
    for run in runs:
        there, sale = people[run.id], sales[run.service_id]
        is_on = is_coming(run, now) and run.sales_close_at > now
        shown.append({
            **{name: getattr(run, name) for name in (
                "number", "name", "status", "region", "armor", "faction", "start_at", "cancel_until", "sales_close_at", "seats", "boosters",
            )},
            "leader_faction": there.leads,
            "gets_in": {one: how for one in Faction if (how := how_they_get_in(run, there.leads, one))},
            "service": RunRaid.model_validate(run.service), "seats_left": left_to_buy(run, there),
            "sales": "open" if is_on else "closed",
            "sale": RunSale.model_validate(sale) if sale and is_on else None,
            "sells": [
                SoldInRun(
                    id=line.id, kind=line.kind, name=line.name, description=line.description, full_price=line.price,
                    left=places_left(run, there, line), armors=there.armors[line.id],
                    # An item adds its whole price: the sale is of the raid
                    price=sale_price(line.price, sale) if sale and is_on and line.kind == "seat" else line.price,
                ) for line in run.prices if line.is_active
            ],
        })
    return shown


async def coming_runs(db: AsyncSession, service_id: uuid.UUID | None, region: Region | None) -> list[PublicRun]:
    where = [*comes(_utc_now_naive())]
    if service_id:
        where.append(RaidRun.service_id == service_id)
    if region:
        where.append(RaidRun.region == region)
    return [PublicRun(**run) for run in await as_public(db, await read_runs(db, *where))]


async def run_of_number(db: AsyncSession, number: int) -> RaidRun:
    runs = await read_runs(db, RaidRun.number == number)
    if not runs:
        raise HTTPException(404, "This run does not exist")
    return runs[0]


async def one_run(db: AsyncSession, number: int) -> PublicRun:
    return PublicRun(**(await as_public(db, [await run_of_number(db, number)]))[0])


async def admin_runs(db: AsyncSession, runs: Sequence[RaidRun], admin: User) -> list[AdminRun]:
    people, cannot_cancel = await people_in(db, runs), await who_else_cancels(db, runs, admin)
    can_lead = [run.id for run in runs if run.status == "scheduled" and run.leader_id != admin.id]
    said = await who_said_its_seats_were_paid(db, *can_lead)
    theirs = {signup.run_id: signup for signup in await db.scalars(select(RaidSignup).where(
        RaidSignup.run_id.in_([run.id for run in runs]), RaidSignup.booster_id == admin.id))}
    led = [run.id for run in runs if run.leader_id]
    leaders = {
        signup.run_id: LeaderResponse(
            user_id=who.id, name=who.discord_username, character_class=signup.character_class, spec=signup.spec,
            problem=why_not_play(who),
        )
        for signup, who in await db.execute(
            select(RaidSignup, User).join(RaidRun, RaidRun.id == RaidSignup.run_id).join(User, User.id == RaidSignup.booster_id)
            .where(RaidSignup.run_id.in_(led), RaidSignup.booster_id == RaidRun.leader_id)
        )
    }
    return [
        AdminRun(
            **{name: getattr(run, name) for name in (
                "number", "name", "status", "version", "region", "armor", "faction", "start_at", "cancel_until", "sales_close_at", "seats",
                "boosters", "roles", "leader_extra_bp", "boosters_rate_bp",
            )},
            service=RunRaid.model_validate(run.service), leader=leaders.get(run.id),
            sells=[
                RunSellsResponse(
                    **{name: getattr(line, name) for name in ("id", "raid_price_id", "kind", "name", "description", "price", "max_sold")},
                    taken=people[run.id].taken[line.id],
                ) for line in run.prices if line.is_active
            ],
            seats_taken=people[run.id].seats, spots_taken=people[run.id].spots, bought=people[run.id].was_bought,
            signed_up=people[run.id].signed_up, cannot_cancel=cannot_cancel.get(run.id),
            cannot_lead=why_not_lead(run, admin, said[run.id]) if run.id in can_lead else None,
            cannot_write_pay=_another_writes_pay(run, admin, False, theirs.get(run.id)),
        ) for run in runs
    ]


async def listed_for_admins(db: AsyncSession, admin: User, *, ended: bool) -> list[AdminRun]:
    """The ones that are not over, the next one first, or the last ones that are."""
    if ended:
        return await admin_runs(db, await read_runs(
            db, RaidRun.status.in_(ENDED), order_by=(RaidRun.start_at.desc(), RaidRun.number.desc()), limit=LISTED,
        ), admin)
    return await admin_runs(db, await read_runs(db, RaidRun.status.not_in(ENDED)), admin)


def _by_name(rows: Iterable) -> list:
    return sorted(rows, key=lambda row: row.name.casefold())


async def run_form(db: AsyncSession) -> RunForm:
    """What the form of a run offers: the raids that are on sale, and who can lead."""
    raids = await db.scalars(
        select(Service).where(Service.raid_max_players.is_not(None), Service.is_active.is_(True))
        .options(selectinload(Service.raid_prices))
    )
    boosters = await db.scalars(
        select(User).where(User.is_banned.is_(False), or_(User.roles.contains(["booster"]), User.roles.contains(["admin"])))
    )
    return RunForm(
        raids=_by_name(FormRaid.model_validate(raid) for raid in raids),
        boosters=_by_name(FormBooster(id=one.id, name=one.discord_username) for one in boosters),
        boosters_rate_bp=get_settings().booster_earnings_rate_bp,
    )
