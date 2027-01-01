"""Who boosts in a run: they sign up, the leader or an admin answers them, and somebody leads it. And what each one reads of it.

One set of rules for the web and for Discord (routers/raids.py gives both the same routes). Every change locks the run and nothing
else, so two answers at once are one after the other, and the last spot is of one booster. The routes commit and tell it.
Once it started, all of it still goes for who takes the place of somebody else. How the night goes is in raid_night.py.
"""
import uuid
from collections import Counter, defaultdict
from collections.abc import Sequence
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, selectinload

from app.models.audit import AuditAction
from app.models.order import Faction, Order, OrderBooster, OrderStatus, _utc_now_naive
from app.models.raid import ENDED, IN_THE_RUN, TAKES_A_SEAT, WENT, RaidRun, RaidRunPrice, RaidSeat, RaidSignup
from app.models.user import User
from app.owner import is_owner
from app.permissions import MANAGE_ORDERS, MANAGE_PAYMENTS, has_permission, refuse_unless_can, who_else_writes, who_said_its_seats_were_paid
from app.schemas.raid import (
    AcceptBooster, BotRun, ChannelMember, CrewMember, LeaderChoice, LinkedCharacter, MySignup, PaidTicket, PublicRun, ReportRead, RoleCount,
    RunChannel, RunCrew, RunCustomer, RunForBooster, RunLeader, RunPay, SeatForAdmins, SignupWrite, SpecChange, TableRow,
)
from app.schemas.user import ROLE_LABELS
from app.services.auth import refuse_outside_the_server
from app.services.raid_pay import GoesBack, goes_back, share_of
from app.services.raid_runs import (
    IS_OVER, STARTS_BEFORE, WHILE_THEY_GO, as_public, comes, has_a_seat, how_it_is, is_coming, kept_out, linked_character, lock_run, log_run,
    may_not_be_invited, name_leader, new_leader, out_of, people_in, places_left, read_runs, refuse_other_faction, refuse_who_said_it_was_paid,
    run_of_number, said_so, signups_of, who_else_cancels, why_not_lead, why_not_play,
)
from app.wow_classes import CLASSES, check_spec, role_of

ROLES = ("tank", "healer", "mdps", "rdps")
IN_LINE = ("applied", "accepted")
SUSPENDED = "Your account has been suspended"
ONLY_BOOSTERS = (
    "This is for the boosters. You can apply to be one: /apply-booster in Discord, or Join Team on the website"
)
TO_SIGN_UP = "The channel of the run is in our Discord server, so you have to be in it. Join it, and then sign up"
CHANNEL_STAYS = timedelta(hours=24)  # after the run ended


# ------------------------------------------------------------------------------------- who can do what


def refuse_unless_manager(run: RaidRun, by: User) -> None:
    """Who answers the boosters, starts the run and says how it went: the leader, while they can play, and the admins of the orders."""
    if not leads_now(run, by):
        refuse_unless_can(by, MANAGE_ORDERS, f"Only the leader of {run.name} or an admin can do this")


def leads_now(run: RaidRun, who: User) -> bool:
    return run.leader_id == who.id and why_not_play(who) is None


def _reads_who_goes(signup: RaidSignup, who: User) -> bool:
    """The people of the run and its channel, for a booster with a spot. Who cannot play any more keeps the spot until the leader decides,
    and reads neither."""
    return signup.status in IN_THE_RUN and why_not_play(who) is None


def _refuse_outsiders(who: User) -> None:
    if who.is_banned:
        raise HTTPException(403, SUSPENDED)
    if why_not_play(who):
        raise HTTPException(403, ONLY_BOOSTERS)


def _has_a_spot(run: RaidRun) -> str:
    return f"You have a spot in {run.name} already. Its leader can change what you play"


async def why_not_sign_up(db: AsyncSession, run: RaidRun, who: User, signup: RaidSignup | None, out: str | None) -> str | None:
    """Why this booster cannot sign up for a run now, or correct what they wrote. None: they can. `out`: why they do not put themselves in it
    (kept_out)."""
    if run.status not in WHILE_THEY_GO:
        return f"{how_it_is(run)}, so nobody signs up for it"
    if await has_a_seat(db, run, who):
        return f"You have a seat in {run.name}, so you cannot be a booster of it too"
    if out and (signup is None or signup.status not in IN_LINE):  # whoever waits or has a place only corrects what they wrote
        return out
    if signup is None or signup.is_named or run.leader_id == who.id:
        return None  # an admin named them without knowing it all: they can write it, also after somebody else leads the run
    if signup.status == "accepted" and signup.faction is None:
        return None  # they signed up before anybody asked for it. What they play stays as it is (sign_up)
    if signup.status == "accepted":
        return _has_a_spot(run)
    if signup.status == "declined":
        return f"You were not chosen for {run.name}. Its leader can still give you a spot"
    if signup.status in ("absent", "left"):
        return f"You are out of {run.name}. If you can play, tell its leader: they can take you back"
    return None


# ------------------------------------------------------------------------------------------ the booster


async def sign_up(db: AsyncSession, number: int, data: SignupWrite, who: User) -> RaidRun:
    """They wait for an answer, or correct what they wrote and keep their place in the line. Whoever an admin named the leader writes here
    what the admin did not know. The caller commits."""
    _refuse_outsiders(who)
    before = await run_of_number(db, number)
    if why := await why_not_sign_up(db, before, who, await db.get(RaidSignup, (before.id, who.id)), (await kept_out(db, before, who, who)).get(who.id)):
        raise HTTPException(409, why)
    await db.commit()  # it only read: Discord can take seconds, and neither the run nor a connection waits for it
    await refuse_outside_the_server(who.discord_id, TO_SIGN_UP)
    run = await lock_run(db, number, states=WHILE_THEY_GO)
    signup = (await signups_of(db, run)).get(who.id)
    if why := await why_not_sign_up(db, run, who, signup, (await kept_out(db, run, who, who)).get(who.id)):
        raise HTTPException(409, why)
    refuse_other_faction(run.faction, data.faction)
    if signup and signup.status == "accepted" and not signup.is_named and run.leader_id != who.id \
            and (signup.character_class, signup.spec) != (data.character_class, data.spec):
        raise HTTPException(409, _has_a_spot(run))
    if signup is None:
        signup = RaidSignup(run_id=run.id, booster_id=who.id, status="applied")
        db.add(signup)
    elif signup.status in ("withdrawn", "declined"):  # they come back at the end of the line
        signup.status, signup.decided_by_id, signup.created_at = "applied", None, _utc_now_naive()
    for name, value in data.model_dump().items():
        setattr(signup, name, value)
    signup.is_named = False  # they have read what it pays
    if run.leader_id == who.id:
        run.version += 1  # the form of an admin has what the leader played
    return run


async def withdraw(db: AsyncSession, number: int, who: User) -> RaidRun:
    """They do not wait any more, or cannot come. In a run that started, they leave it. Without its leader, it waits for another one. The
    caller commits."""
    if who.is_banned:
        raise HTTPException(403, SUSPENDED)
    run = await lock_run(db, number, states=WHILE_THEY_GO)
    signup = (await signups_of(db, run)).get(who.id)
    if not signup or signup.status not in IN_LINE:
        raise HTTPException(409, f"You are not in {run.name}")
    left = run.status == "in_progress" and signup.status == "accepted"
    signup.status, signup.decided_by_id = "left" if left else "withdrawn", who.id
    if run.leader_id == who.id:
        run.leader_id = None
        run.version += 1
    elif left:
        _who_plays_changed(run)
    return run


def _who_plays_changed(run: RaidRun) -> None:
    """The report says who finished it: one with the people of before is refused. A run that has not started keeps its version, or the form that
    an admin has open would be lost each time that somebody gets in."""
    if run.status == "in_progress":
        run.version += 1


# ----------------------------------------------------------------------------- the leader and the admins


async def _managed(
    db: AsyncSession, number: int, booster_id: uuid.UUID, by: User,
) -> tuple[RaidRun, dict[uuid.UUID, RaidSignup], RaidSignup, User]:
    """The run, locked, with everybody who signed up, and the one that this is about."""
    run = await lock_run(db, number, states=WHILE_THEY_GO)
    refuse_unless_manager(run, by)
    signups = await signups_of(db, run)
    signup = signups.get(booster_id)
    if signup is None:
        raise HTTPException(404, f"They have not signed up for {run.name}")
    return run, signups, signup, await db.get(User, booster_id)


async def _answer(db: AsyncSession, run: RaidRun, signup: RaidSignup, who: User, status: str, by: User) -> None:
    before = signup.status
    signup.status, signup.decided_by_id = status, by.id
    if run.leader_id != by.id:  # what the leader decides is in the run. An admin acts on what is of others
        await log_run(db, AuditAction.RAID_BOOSTER_CHANGED, run, by, {"booster": who.discord_username, "from": before, "to": status})


def _refuse_the_leader(run: RaidRun, who: User) -> None:
    if run.leader_id == who.id:
        raise HTTPException(409, f"{who.discord_username} leads {run.name}: an admin chooses another leader first")


async def accept(db: AsyncSession, number: int, booster_id: uuid.UUID, data: AcceptBooster, by: User) -> RaidRun:
    """Somebody gets a spot, or takes the one of somebody else. Their role and their armor are a warning, and the number of spots the
    only limit. The caller commits."""
    run, signups, signup, who = await _managed(db, number, booster_id, by)
    name = who.discord_username
    leaves = None
    if data.instead_of:
        leaves = signups.get(data.instead_of)
        if leaves is None:
            raise HTTPException(404, f"They have not signed up for {run.name}")
        out = await db.get(User, data.instead_of)
        _refuse_the_leader(run, out)
        if leaves.status != "accepted":
            raise HTTPException(409, f"{out.discord_username} is not in {run.name}")
    if signup.status == "accepted":
        raise HTTPException(409, f"{name} is in {run.name} already")
    if signup.status == "withdrawn":
        raise HTTPException(409, f"{name} has withdrawn from {run.name}: they have to sign up again")
    if why := why_not_play(who):
        raise HTTPException(409, why)
    refuse_other_faction(run.faction, signup.faction, name)
    if await has_a_seat(db, run, who):
        raise HTTPException(409, f"{name} has a seat in {run.name}: they cannot be a booster of it too")
    if why := (await kept_out(db, run, by, who)).get(who.id):
        raise HTTPException(403, why)
    taken = sum(one.status == "accepted" for one in signups.values()) - bool(leaves)
    if taken >= run.boosters:
        raise HTTPException(409, f"{run.name} has its {run.boosters} boosters. Take somebody out first, or swap them in one step")
    if leaves:
        await _answer(db, run, leaves, out, out_of(run), by)
    await _answer(db, run, signup, who, "accepted", by)
    _who_plays_changed(run)
    return run


async def decline(db: AsyncSession, number: int, booster_id: uuid.UUID, by: User) -> RaidRun:
    """They were not chosen, or they are out of the run. They can be accepted later. The caller commits."""
    run, _, signup, who = await _managed(db, number, booster_id, by)
    _refuse_the_leader(run, who)
    if signup.status not in IN_LINE:
        raise HTTPException(409, f"{who.discord_username} is not in {run.name}")
    if signup.status == "accepted":
        await _answer(db, run, signup, who, out_of(run), by)
        _who_plays_changed(run)
    else:
        await _answer(db, run, signup, who, "declined", by)
    return run


async def change_spec(db: AsyncSession, number: int, booster_id: uuid.UUID, data: SpecChange, by: User) -> RaidRun:
    """Somebody who is in plays another specialization of their class. The caller commits."""
    run, _, signup, who = await _managed(db, number, booster_id, by)
    if signup.status != "accepted":
        raise HTTPException(409, f"{who.discord_username} is not in {run.name}")
    try:
        check_spec(signup.character_class, data.spec)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if signup.spec == data.spec:
        return run
    before, signup.spec = signup.spec, data.spec
    if run.leader_id == who.id:
        run.version += 1  # the form of an admin has what the leader played
    if run.leader_id != by.id:
        await log_run(db, AuditAction.RAID_BOOSTER_CHANGED, run, by, {"booster": who.discord_username, "from": before, "to": data.spec})
    return run


async def choose_leader(db: AsyncSession, number: int, data: LeaderChoice, by: User) -> RaidRun:
    """Another leader, who can be somebody from outside. After the report, one of the ones who finished. The caller commits."""
    refuse_unless_can(by, MANAGE_ORDERS)
    run = await lock_run(db, number, states=(*WHILE_THEY_GO, "reported"))
    who = await db.scalar(select(User).where(User.id == data.user_id if data.user_id else User.discord_id == data.discord_id))
    if not who:
        raise HTTPException(404, "This account does not exist")
    name = who.discord_username
    if run.leader_id == who.id:
        raise HTTPException(409, f"{name} leads {run.name} already")
    signups = await signups_of(db, run)
    signup, before = signups.get(who.id), run.leader_id
    if run.status == "reported" and (signup is None or signup.status != "finished"):
        raise HTTPException(409, f"{name} did not finish {run.name}: its leader is one of the ones who did")
    if who.id == by.id and (why := why_not_lead(run, by, (await who_said_its_seats_were_paid(db, run.id))[run.id], signup)):
        raise HTTPException(403, why)
    if run.status == "reported":
        await refuse_who_said_it_was_paid(db, run, who)
        run.leader_id = who.id
    else:
        if data.character_class is None and signup is None:
            raise HTTPException(400, f"Say what {name} plays in {run.name}")
        plays = RunLeader(
            user_id=who.id, character_class=data.character_class or signup.character_class, spec=data.spec or signup.spec,
        )
        await name_leader(db, run, await new_leader(db, run, plays, run.boosters, signups, keep=data.keep), signups, by)
    run.version += 1
    await log_run(db, AuditAction.RAID_RUN_UPDATED, run, by, {
        "changes": {"leader_id": {"old": str(before) if before else None, "new": str(who.id)}},
    })
    return run


# ---------------------------------------------------------------------------------------- what is read


Boosters = list[tuple[RaidSignup, User]]


async def _boosters_of(db: AsyncSession, runs: Sequence[RaidRun]) -> dict[uuid.UUID, Boosters]:
    """Everybody who signed up for each run, or was named, in the order of the line."""
    found = defaultdict(list)
    for signup, who in await db.execute(
        select(RaidSignup, User).join(User, User.id == RaidSignup.booster_id).where(RaidSignup.run_id.in_([run.id for run in runs]))
        .order_by(RaidSignup.created_at, User.discord_username)
    ):
        found[signup.run_id].append((signup, who))
    return found


async def _customers_of(db: AsyncSession, runs: Sequence[RaidRun]) -> dict[uuid.UUID, list[tuple[RunCustomer, User]]]:
    """Who has a seat in each run, with their account: the bot needs it to let them in."""
    seat, item, found = aliased(RaidRunPrice), aliased(RaidRunPrice), defaultdict(list)
    for order, who, bought, extra, is_absent, item_result in await db.execute(
        select(Order, User, seat.name, item.name, RaidSeat.is_absent, RaidSeat.item_result)
        .join(User, User.id == Order.customer_id).join(RaidSeat, RaidSeat.order_id == Order.id)
        .join(seat, seat.id == RaidSeat.run_price_id).outerjoin(item, item.id == RaidSeat.item_id)
        .where(Order.raid_run_id.in_([run.id for run in runs]), Order.status.in_(TAKES_A_SEAT)).order_by(Order.created_at)
    ):
        character_class = CLASSES.get(order.character_class or "")
        found[order.raid_run_id].append((RunCustomer(
            seat_id=order.id, character_name=order.character_name, character_realm=order.character_realm, faction=order.faction,
            character_class=order.character_class, armor=character_class.armor if character_class else None, seat=bought, item=extra,
            is_absent=is_absent, item_result=item_result,
        ), who))
    return found


async def _seats_for_admins(db: AsyncSession, run: RaidRun, who: User) -> list[SeatForAdmins]:
    """Every seat of a run with its order: the ones that are reserved, the payments that wait, and the gold that has to go back."""
    from app.services.raid_seats import seats_of  # it imports what imports this module

    orders = list(await db.scalars(
        select(Order).where(Order.raid_run_id == run.id, or_(Order.status != OrderStatus.CANCELLED, Order.gold_paid > 0))
        .options(selectinload(Order.customer)).order_by(Order.created_at)
    ))
    seats, others, rows = await seats_of(db, orders), await who_else_writes(db, who, *orders), []
    for order in sorted(orders, key=lambda order: order.status not in TAKES_A_SEAT):
        seat, wears = seats[order.id], CLASSES.get(order.character_class or "")
        rows.append(SeatForAdmins(
            seat_id=order.id, order_id=order.id, order_number=order.order_number, customer=order.customer.discord_username,
            character_name=order.character_name,
            character_realm=order.character_realm, faction=order.faction, character_class=order.character_class,
            armor=wears.armor if wears else None,
            seat=seat.seat, item=seat.item, is_absent=seat.is_absent, item_result=seat.item_result, total_gold=order.total_gold,
            gold_paid=order.gold_paid or 0,
            balance_used=order.balance_used, is_reserved=order.status in TAKES_A_SEAT, is_sent=order.payment_submitted_at is not None,
            no_seat_left=seat.no_seat_left, to_give_back=order.gold_to_give_back, returned=seat.returned, another_writes=others.get(order.id),
        ))
    return rows


async def estimates(db: AsyncSession, runs: Sequence[RaidRun], shown: Sequence[dict]) -> dict[uuid.UUID, RunPay]:
    """What each run pays at least, with all its spots taken: what is sold now, and the rest of the seats at the cheapest price that is
    left, without items. Once the sales close, only what was sold. Once it is played it is shared between the ones who are in it, less what
    goes back by the report. Once it is closed with all of its seats, this is what was saved for each one: until the last of them is, what
    is saved is only a part. `shown`: as_public of the same runs."""
    sold = defaultdict(list)
    for run_id, status, price, seat in await db.execute(
        select(  # the last one is booster_pay_base
            Order.raid_run_id, Order.status, Order.total_gold + Order.affiliate_balance_used + Order.loyalty_balance_used, RaidSeat,
        ).outerjoin(RaidSeat, RaidSeat.order_id == Order.id)
        .where(Order.raid_run_id.in_([run.id for run in runs]), Order.status.in_(TAKES_A_SEAT))
    ):
        sold[run_id].append((status, price, seat))
    found, people = {}, await people_in(db, runs)  # a payment that was sent is not sold yet, and can be a seat for somebody else
    saved = await _what_was_saved(db, [run for run in runs if IS_OVER in run.told])
    for run, page in zip(runs, shown):
        prices, there = [price for _, price, _ in sold[run.id]], people[run.id]
        boosters = run.boosters if run.status in ("scheduled", "cancelled") else max(1, there.spots)
        if run.status in ("reported", "completed"):  # a seat that is closed costs what is left of it already
            prices = [
                price if status == OrderStatus.COMPLETED else price - what_goes_back(run, price, seat).gold for status, price, seat in sold[run.id]
            ]
        if page["sales"] != "closed":
            left, lines = places_left(run, there, but_sent=False), {line.id: line for line in run.prices}
            for line in sorted((line for line in page["sells"] if line.kind == "seat"), key=lambda line: line.price):
                more = min(places_left(run, there, lines[line.id], but_sent=False), left)
                prices += [line.price] * more
                left -= more
        shares = [share_of(price, rate_bp=run.boosters_rate_bp, extra_bp=run.leader_extra_bp, boosters=boosters) for price in prices]
        share, leader = saved.get(run.id) or (sum(one.share for one in shares), sum(one.leader for one in shares))
        found[run.id] = RunPay(sold=len(sold[run.id]), seats=run.seats, share=share, leader=leader, is_final=run.id in saved)
    return found


def by_the_report(run: RaidRun, price: int, seat: RaidSeat) -> GoesBack:
    """What the report of a run gives back of a seat."""
    return goes_back(
        price, seat.item_gold, came=not seat.is_absent, item=seat.item_result, killed=run.bosses_killed, total=run.bosses_total,
    )


def what_goes_back(run: RaidRun, price: int, seat: RaidSeat) -> GoesBack:
    """The same, but what was decided before the run is closed counts more than what the report says."""
    return by_the_report(run, price, seat) if seat.to_return is None else GoesBack(min(seat.to_return, price), seat.return_why)


def objected_before(run: RaidRun, line: RaidSeat | RaidSignup) -> bool:
    """What somebody said that is not right was of a report of before. It can be right in this one, or nobody looked at it: whoever reads it has
    to know."""
    return line.objection is not None and line.objected_to != run.report_version


async def _what_was_saved(db: AsyncSession, runs: Sequence[RaidRun]) -> dict[uuid.UUID, tuple[int, int]]:
    """What each booster of a run that is closed earns in all of its seats, and its leader."""
    earned = defaultdict(dict)
    for run_id, booster_id, gold in await db.execute(
        select(Order.raid_run_id, OrderBooster.booster_id, func.sum(OrderBooster.payout_amount)).join(Order, Order.id == OrderBooster.order_id)
        .where(Order.raid_run_id.in_([run.id for run in runs])).group_by(Order.raid_run_id, OrderBooster.booster_id)
    ):
        earned[run_id][booster_id] = int(gold)
    found = {}
    for run in runs:
        leader = earned[run.id].pop(run.leader_id, 0)
        found[run.id] = min(earned[run.id].values(), default=0), leader
    return found


def _in_it(boosters: Boosters) -> Boosters:
    return [(signup, who) for signup, who in boosters if signup.status in IN_THE_RUN]


def _roles(run: RaidRun, boosters: Boosters) -> list[RoleCount]:
    filled = Counter(role_of(signup.character_class, signup.spec) for signup, _ in _in_it(boosters))
    return [RoleCount(role=role, filled=filled[role], needed=run.roles.get(role, 0) if run.roles else None) for role in ROLES]


def _member(run: RaidRun, signup: RaidSignup, who: User) -> dict:
    return dict(
        booster_id=who.id, name=who.discord_username, character_name=signup.character_name, character_realm=signup.character_realm,
        faction=signup.faction, character_class=signup.character_class, spec=signup.spec, role=role_of(signup.character_class, signup.spec),
        armor=CLASSES[signup.character_class].armor, is_leader=run.leader_id == who.id,
    )


def _crew(run: RaidRun, boosters: Boosters) -> list[dict]:
    """Who goes: the leader first, and then by what they play."""
    return sorted(
        (_member(run, signup, who) for signup, who in _in_it(boosters)),
        key=lambda one: (not one["is_leader"], ROLES.index(one["role"]), one["name"].casefold()),
    )


def _warnings(run: RaidRun, member: dict, roles: Sequence[RoleCount]) -> list[str]:
    role = next(one for one in roles if one.role == member["role"])
    said = []
    if role.needed is not None and role.filled >= role.needed:
        label = ROLE_LABELS[role.role]
        said.append(f"{label} is full: {role.filled} of {role.needed}" if role.needed else f"The run asks for no {label}")
    if run.armor and member["armor"] != run.armor:
        said.append(f"Wears {member['armor']}, in a run of {run.armor}")
    return said


def _table(
    run: RaidRun, boosters: Boosters, roles: Sequence[RoleCount], leads: Faction | None, who: User, out: dict[uuid.UUID, str], said: set[uuid.UUID],
) -> list[TableRow]:
    """Everybody, for who answers them: first who waits, then who goes, and then who is out. `out`: who they do not put in it, and why. `said`: who
    said that a seat of it was paid."""
    signups, order = {signup.booster_id: signup for signup, _ in boosters}, ("applied", *IN_THE_RUN)
    people = {who.id: who for _, who in boosters}
    going = _crew(run, boosters)
    rows = [_member(run, signup, who) for signup, who in boosters if signup.status == "applied"] + going \
        + [_member(run, signup, who) for signup, who in boosters if signup.status not in order]
    return [
        TableRow(
            **row, status=(signup := signups[row["booster_id"]]).status, killed_bosses=signup.killed_bosses, note=signup.note,
            problem=why_not_play(people[row["booster_id"]]), objection=signup.objection, objected_before=objected_before(run, signup),
            warnings=[] if signup.status in IN_THE_RUN else _warnings(run, row, roles),
            other_faction=may_not_be_invited(run, leads, signup.faction), is_you=row["booster_id"] == who.id,
            kept_out=out.get(row["booster_id"]) if signup.status not in IN_THE_RUN else None,
            cannot_lead=said_so(row["name"], run) if signup.status in IN_THE_RUN and row["booster_id"] in said - {who.id, run.leader_id}
            and not is_owner(people[row["booster_id"]].discord_id) else None,
        ) for row in rows
    ]


def _reads_what_the_leader_earns(run: RaidRun, who: User) -> bool:
    """Each booster reads what they get. That the leader gets another amount is for the leader, and for the admins who decide it or pay it."""
    return run.leader_id == who.id or has_permission(who, MANAGE_ORDERS) or has_permission(who, MANAGE_PAYMENTS)


def _for_booster(run: RaidRun, page: dict, boosters: Boosters, pay: RunPay, who: User) -> dict:
    """What every booster reads of a run, and how they are in it: a RunForBooster."""
    mine, going = next((signup for signup, one in boosters if one.id == who.id), None), _in_it(boosters)
    manages = leads_now(run, who) or has_permission(who, MANAGE_ORDERS)
    reads_all = _reads_what_the_leader_earns(run, who)
    return dict(
        run=PublicRun(**page), leader=next((one.discord_username for _, one in boosters if one.id == run.leader_id), None),
        leader_extra_bp=run.leader_extra_bp if reads_all else None, spots_taken=len(going), roles=_roles(run, boosters),
        pay=pay if reads_all else pay.model_copy(update={"leader": None}),
        armor_filled=sum(CLASSES[signup.character_class].armor == run.armor for signup, _ in going) if run.armor else None,
        me=MySignup.model_validate(mine) if mine else None, is_leader=run.leader_id == who.id,
        waiting=sum(signup.status == "applied" for signup, _ in boosters) if manages else None,
    )


async def runs_of_booster(db: AsyncSession, who: User) -> list[RunForBooster]:
    """The runs that come, the ones that are played now, where somebody can still be needed, and the ones where they are, wait or were until
    they end."""
    _refuse_outsiders(who)
    mine = exists().where(RaidSignup.run_id == RaidRun.id, RaidSignup.booster_id == who.id, RaidSignup.status.in_(("applied", *WENT)))
    runs = await read_runs(db, or_(
        and_(*comes(_utc_now_naive())), RaidRun.status == "in_progress", and_(RaidRun.status.not_in(ENDED), mine),
    ))
    shown, boosters = await as_public(db, runs), await _boosters_of(db, runs)
    pays = await estimates(db, runs, shown)
    return [RunForBooster(**_for_booster(run, page, boosters[run.id], pays[run.id], who)) for run, page in zip(runs, shown)]


async def crew_of(db: AsyncSession, number: int, who: User) -> RunCrew:
    """The page of a run for a booster, its leader or an admin."""
    from app.services import raid_night  # it imports this module

    run = await run_of_number(db, number)
    shown, boosters = await as_public(db, [run]), (await _boosters_of(db, [run]))[run.id]
    signup = next((signup for signup, one in boosters if one.id == who.id), None)
    if signup is None or who.is_banned:  # who lost the role still reads the run where they are
        _refuse_outsiders(who)
    common = _for_booster(run, shown[0], boosters, (await estimates(db, [run], shown))[run.id], who)
    manages = common["waiting"] is not None
    goes = manages or signup is not None and _reads_who_goes(signup, who)
    mine = signup if signup and signup.status in WENT else None
    linked, leads = await linked_character(db, who, run.region), shown[0]["leader_faction"]
    bought = (await _customers_of(db, [run]))[run.id] if goes else []
    customers = [customer for customer, _ in bought] if goes else None
    if manages:
        for customer in customers:
            customer.other_faction = may_not_be_invited(run, leads, customer.faction)
    out = await kept_out(db, run, who, who, *(one for _, one in boosters)) if run.status in WHILE_THEY_GO else {}
    of_orders = has_permission(who, MANAGE_ORDERS)
    gets_a_leader = of_orders and run.status in (*WHILE_THEY_GO, "reported")
    said = (await who_said_its_seats_were_paid(db, run.id))[run.id] if gets_a_leader else set()
    return RunCrew(
        **common, my_character=LinkedCharacter(
            name=linked.character_name, realm=linked.character_realm, faction=linked.known_faction) if linked else None,
        cannot_sign_up=await why_not_sign_up(db, run, who, signup, out.get(who.id)), can_manage=manages,
        kept_out=out.get(who.id) if signup is None or signup.status not in IN_LINE else None,
        can_choose_leader=of_orders, crew=[CrewMember(**one) for one in _crew(run, boosters)] if goes else None,
        customers=customers, table=_table(run, boosters, common["roles"], leads, who, out, said) if manages else None,
        seats=await _seats_for_admins(db, run, who) if of_orders else None,
        version=run.version if manages else None, can_start_from=run.start_at - STARTS_BEFORE,
        cannot_start=await raid_night.why_not_start(db, run, [
            one.id for signup, one in boosters if signup.status == "accepted" and one.id != run.leader_id and why_not_play(one)
        ]) if manages and run.status == "scheduled" else None,
        unchecked_payments=(await people_in(db, [run]))[run.id].sent if manages and run.status == "scheduled" else None,
        report=ReportRead(
            bosses_killed=run.bosses_killed, bosses_total=run.bosses_total, note=run.report_note if manages else None, number=run.report_version,
        ) if run.report_version and goes else None,
        objection=mine.objection if mine else None, can_object=mine is not None and raid_night.can_object(run, mine),
        closing=await raid_night.closing_of(db, run, by=who) if of_orders and run.status == "reported" else None,
        cannot_cancel=(await who_else_cancels(db, [run], who)).get(run.id) if of_orders else None,
        cannot_lead=why_not_lead(run, who, said, signup) if gets_a_leader and run.leader_id != who.id and (
            run.status != "reported" or signup is not None and signup.status == "finished") else None,
        cannot_report=raid_night.who_else_reports(
            run, who, [one.id for signup, one in boosters if signup.status in WENT], [one.id for _, one in bought],
        ) if manages and run.status in ("in_progress", "reported") else None,
    )


# ------------------------------------------------------------------------------------------- Discord


def _needs_channel(run: RaidRun, boosters: Boosters, customers: list) -> bool:
    """With the first booster who is accepted, or the first seat. A leader alone has nobody to talk to."""
    return run.status not in ENDED and (bool(customers) or any(who.id != run.leader_id for _, who in _in_it(boosters)))


async def runs_for_discord(db: AsyncSession) -> list[BotRun]:
    """The runs that come, and every other one with something in Discord: until it is over, an admin can still move it or cancel it, and
    its channel is deleted some hours after that. Or one whose channel is not open yet."""
    now = _utc_now_naive()
    goes = exists().where(RaidSignup.run_id == RaidRun.id, RaidSignup.status.in_(IN_THE_RUN))
    bought = exists().where(Order.raid_run_id == RaidRun.id, Order.status.in_(TAKES_A_SEAT))
    runs = await read_runs(db, or_(
        and_(*comes(now)), RaidRun.message_id.is_not(None), RaidRun.channel_id.is_not(None),
        and_(RaidRun.status.not_in(ENDED), or_(goes, bought)),
    ))
    all_boosters, all_customers, listed = await _boosters_of(db, runs), await _customers_of(db, runs), []
    bought_once = defaultdict(set)  # who has ordered a seat, also if they do not have it any more
    for run_id, discord_id in await db.execute(
        select(Order.raid_run_id, User.discord_id).join(User, User.id == Order.customer_id).where(Order.raid_run_id.in_([run.id for run in runs]))
    ):
        bought_once[run_id].add(discord_id)
    paid_tickets = defaultdict(list)  # the payment ticket of a seat closes once it is reserved, and the bot reads no paid seat in its lists
    for run_id, number, ticket, made_at in await db.execute(
        select(Order.raid_run_id, Order.order_number, Order.discord_channel_id, Order.created_at).where(
            Order.raid_run_id.in_([run.id for run in runs]), Order.status.in_(TAKES_A_SEAT), Order.discord_channel_id.is_not(None),
        )
    ):
        paid_tickets[run_id].append(PaidTicket(order_number=number, discord_channel_id=ticket, created_at=made_at))
    for run, page in zip(runs, await as_public(db, runs)):
        boosters, customers, channel = all_boosters[run.id], all_customers[run.id], None
        if run.channel_id or _needs_channel(run, boosters, customers):
            ids = {who.id: who.discord_id for _, who in boosters}
            inside = {who.discord_id for signup, who in boosters if _reads_who_goes(signup, who)} | {who.discord_id for _, who in customers}
            channel = RunChannel(
                id=run.channel_id, pinned_id=run.pinned_id, made_at=run.created_at,
                is_over=run.status in ENDED and (run.ended_at or now) + CHANNEL_STAYS <= now, roles=_roles(run, boosters),
                crew=[ChannelMember(**one, discord_id=ids[one["booster_id"]]) for one in _crew(run, boosters)],
                customers=[customer for customer, _ in customers], paid_tickets=paid_tickets[run.id], inside=sorted(inside),
                outside=sorted({*ids.values(), *bought_once[run.id]} - inside),
            )
        listed.append(BotRun(
            **page, is_listed=is_coming(run, now), is_over=run.status in ENDED, message_id=run.message_id, channel=channel,
        ))
    return listed
