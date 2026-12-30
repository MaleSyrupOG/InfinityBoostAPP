"""What the people of a run are told: each one once, on the web and in Discord, whoever changed the run and from wherever.

tell_change compares how the run was when it was locked with how it is, so a new way of changing it says the same without asking for it.
run_raid_notices is the pass that tells the ones with an hour. The table of who hears what is in
docs/superpowers/specs/2026-12-27-runs-de-raid-design.md.
"""
import logging
from datetime import datetime, timedelta
from uuid import UUID

from fastapi import BackgroundTasks
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.notification import NotificationType
from app.models.order import Order, OrderStatus, _utc_now_naive
from app.models.raid import RaidRun
from app.models.user import User
from app.permissions import MANAGE_ORDERS
from app.services.admin_notices import Discord, tell_admins
from app.services.notification_service import notify_person, time_mark
from app.services.push_service import push_soon
from app.services.raid_crew import estimates
from app.services.raid_runs import REMINDED, WITH_ITS_RAID, AsItIs, Place, as_it_is, as_public, moments, why_not_play
from app.websocket import manager
from app.wow_classes import plays

logger = logging.getLogger(__name__)

WAITS = timedelta(days=1)  # Discord says a notice of a run until it starts, and at least for this long
IN_IT = ("applied", "accepted")

# What each one reads of a change: the title, the text and how Discord shows it (NOTICES in bot/looks.py)
THEY_READ = {
    "leads": ("You Lead {run}", "You lead {run} ({raid}) as {plays}. It starts {when}. Accept there the boosters that it needs.", "run_leader"),
    "led": ("Another Leader in {run}", "{leader} leads {run} ({raid}) now. You keep your spot as {plays}.", "run_changed"),
    "in": ("You Are in {run}", "You have a spot in {run} ({raid}) as {plays}. It starts {when}.", "run_in"),
    "out": ("Out of {run}", "You are out of {run} ({raid}), so you are not paid for it. You can still be accepted again.", "run_out"),
    "not_chosen": (
        "Not Chosen for {run}", "You were not chosen for {run} ({raid}). You can still be accepted, if somebody cannot come.", "run_out",
    ),
    "plays": ("You Play {plays} in {run}", "You play {plays} in {run} ({raid}) now. It starts {when}.", "run_changed"),
    "moved": (
        "{run} Has Another Date", "{run} ({raid}) starts {when} now, and not {before}. If you cannot come then, say it on its page.", "run_moved",
    ),
    "cancelled": ("{run} Is Cancelled", "{run} ({raid}), of {when}, is cancelled, so nobody is paid for it.", OrderStatus.CANCELLED.value),
    "not_needed": ("{run} Is Cancelled", "{run} ({raid}), of {when}, is cancelled, and your sign-up is over.", OrderStatus.CANCELLED.value),
}


def booster_page(run: RaidRun) -> str:
    return f"/booster/raids/{run.number}"


def admin_page(run: RaidRun) -> str:
    return f"/admin/raids/{run.number}"


def _called(run: RaidRun) -> str:
    return f"{run.name} ({run.service.name})"


def _is_of_use_until(run: RaidRun) -> datetime:
    return max(run.start_at, _utc_now_naive() + WAITS)


async def _tell(
    db: AsyncSession, run: RaidRun, who: User, title: str, message: str, look: str, tasks: BackgroundTasks, *, until: datetime | None = None,
) -> None:
    """In the bell, in their open pages, on their phone and in Discord, also if the bot is off now."""
    url = booster_page(run)
    await notify_person(
        db, who, NotificationType.PROGRESS_UPDATE, title, message, tasks, status=look, url=url, until=until or _is_of_use_until(run),
    )
    push_soon(user_id=who.id, title=title, body=message, url=url, tag=f"run-{run.number}")


async def _tell_admins(
    db: AsyncSession, run: RaidRun, title: str, message: str, tasks: BackgroundTasks, *, call: bool = True, but: User | None = None,
    until: datetime | None = None,
) -> None:
    """In the bell and on the phone of each one, and once in their channel of Discord, also if the bot is off now."""
    await tell_admins(
        db, MANAGE_ORDERS, title, message, admin_page(run), tasks=tasks, discord=Discord.CHANNEL, call=call, but=but,
        until=until or _is_of_use_until(run),
    )


# ---------------------------------------------------------------------------------------------- a change


def _news(was: AsItIs, now: AsItIs, who, before: Place | None, after: Place) -> list[str]:
    """What a change of a run is for one of its boosters: keys of THEY_READ. Who left says it to the others (_tell_who_left)."""
    old, new = before.status if before else None, after.status
    if now.status == "cancelled" and was.status != "cancelled":
        return {"accepted": ["cancelled"], "applied": ["not_needed"]}.get(old, [])
    if now.leader_id == who and was.leader_id != who:
        return ["leads"]
    if new == "accepted" and old != "accepted":
        return ["in"]
    if new not in IN_IT:
        return {("accepted", "declined"): ["out"], ("applied", "declined"): ["not_chosen"]}.get((old, new), [])
    said = []
    if new == "accepted":
        if was.leader_id == who and now.leader_id != who:
            said.append("led")
        elif (before.character_class, before.spec) != (after.character_class, after.spec):
            said.append("plays")
    if old in IN_IT and now.start_at != was.start_at:
        said.append("moved")
    return said


async def tell_change(db: AsyncSession, run: RaidRun, now: AsItIs, by: User, tasks: BackgroundTasks) -> None:
    """After the commit. Whoever did it knows it. A run that has just been scheduled was nothing before."""
    was = run.was or AsItIs()
    people = {who.id: who for who in await db.scalars(select(User).where(User.id.in_(list(now.places))).order_by(User.discord_username))}
    in_it = {who for places in (was.places, now.places) for who, place in places.items() if place.status in IN_IT}
    await _refresh_pages(db, run, [people[who] for who in in_it])
    leader = people.get(now.leader_id)
    for who in people.values():
        before, after = was.places.get(who.id), now.places[who.id]
        if who.id == by.id:
            continue
        words = {
            "run": run.name, "raid": run.service.name, "plays": plays(after.character_class, after.spec), "when": time_mark(run.start_at),
            "before": time_mark(was.start_at or run.start_at), "leader": leader.discord_username if leader else "Nobody",
        }
        for what in _news(was, now, who.id, before, after):
            title, message, look = THEY_READ[what]
            await _tell(db, run, who, title.format(**words), message.format(**words), look, tasks)
    left = [who_id for who_id, before in was.places.items() if before.status == "accepted" and now.places[who_id].status == "withdrawn"]
    for who_id in left:
        await _tell_who_left(db, run, now, people[who_id], was.places[who_id], leader, was.leader_id == who_id, tasks)
    if was.leader_id and leader is None and was.leader_id not in left:
        await _tell_admins(  # nobody is called: one of them did it
            db, run, f"{run.name} Has No Leader",
            f"{by.discord_username} left {_called(run)}, of {time_mark(run.start_at)}, without a leader: {people[was.leader_id].discord_username} "
            "led it until now. Choose another one.",
            tasks, call=False, but=by,
        )
    await db.commit()


async def _tell_who_left(
    db: AsyncSession, run: RaidRun, now: AsItIs, who: User, before: Place, leader: User | None, led: bool, tasks: BackgroundTasks,
) -> None:
    """Somebody who was in cannot come: their leader looks for another one. Without a leader who can do it, the admins have to know."""
    waiting = sum(place.status == "applied" for place in now.places.values())
    message = (
        f"{who.discord_username} ({plays(before.character_class, before.spec)}) cannot come to {_called(run)}, of {time_mark(run.start_at)}. "
        f"It has {sum(place.status == 'accepted' for place in now.places.values())} of {run.boosters} boosters, and "
        + (f"{waiting} wait{'s' if waiting == 1 else ''} for an answer." if waiting else "nobody waits for an answer.")
    )
    title = f"{who.discord_username} Cannot Come to {run.name}"
    if leader and why_not_play(leader) is None:
        await _tell(db, run, leader, title, message, "run_out", tasks)
        return
    why = f"Its leader, {leader.discord_username}, cannot answer the boosters any more" if leader else "It has no leader"
    await _tell_admins(db, run, f"{run.name} Has No Leader" if led else title, f"{message} {why}: choose another one.", tasks, but=who)


async def _refresh_pages(db: AsyncSession, run: RaidRun, people: list[User]) -> None:
    """A live message for who is in the run, or was until now, and for the admins. It only says which run: each page reads what it may."""
    message, reached = {"type": "raid_update", "data": {"run_number": run.number}}, set()
    customers = await db.scalars(
        select(User.discord_id).join(Order, Order.customer_id == User.id)
        .where(Order.raid_run_id == run.id, Order.status != OrderStatus.CANCELLED)
    )
    try:
        for discord_id in {*(who.discord_id for who in people), *customers}:
            reached |= await manager.send_personal(message, discord_id)
        await manager.broadcast(message, audience={"admin"}, skip=reached)
    except Exception:
        logger.warning("Could not refresh the pages of %s", run.name, exc_info=True)


async def tell_no_channel(db: AsyncSession, run: RaidRun, tasks: BackgroundTasks) -> None:
    """The bot could not open the channel of a run, and another try would end the same: the admins hear it."""
    await _tell_admins(
        db, run, f"{run.name} Has No Channel",
        f"Discord did not let the bot open the channel of {_called(run)}: who goes has nowhere to talk. Its category may be full (Discord "
        "takes 50 channels in each one), or the bot may be without permission. When that is solved it opens by itself, in some minutes.",
        tasks,
    )


# ------------------------------------------------------------------------------- the notices with an hour


async def _tell_limit(db: AsyncSession, run: RaidRun, now: AsItIs, people: dict, tasks: BackgroundTasks) -> None:
    page, = await as_public(db, [run])
    pay = (await estimates(db, [run], [page]))[run.id]
    boosters = sum(place.status == "accepted" for place in now.places.values())
    await _tell_admins(
        db, run, f"{run.name} Is at Its Limit to Cancel",
        f"{_called(run)} starts {time_mark(run.start_at)}, and from now on a seat that is cancelled is not given back. It has {pay.sold} of "
        f"{run.seats} seats and {boosters} of {run.boosters} boosters, and each of them would earn about {pay.share:,}g. You can leave it as "
        "it is, move it or cancel it.",
        tasks, call=False, until=run.start_at,
    )


async def _tell_sales(db: AsyncSession, run: RaidRun, now: AsItIs, people: dict, tasks: BackgroundTasks) -> None:
    unchecked = await db.scalar(select(func.count()).select_from(Order).where(
        Order.raid_run_id == run.id, Order.status == OrderStatus.PENDING, Order.payment_submitted_at.is_not(None),
    ))
    if unchecked:
        what = "1 payment that nobody has checked" if unchecked == 1 else f"{unchecked} payments that nobody has checked"
        await _tell_admins(
            db, run, f"{run.name} Has Payments to Check",
            f"The sales of {_called(run)} are closed, and it has {what}. Check them before it starts, {time_mark(run.start_at)}.",
            tasks, until=run.start_at,
        )


async def _tell_soon(db: AsyncSession, run: RaidRun, now: AsItIs, people: dict, tasks: BackgroundTasks) -> None:
    """Who goes. The bot puts the button to say that they cannot come under this one."""
    leader = people.get(now.leader_id)
    for who in people.values():
        place = now.places[who.id]
        if place.status != "accepted":
            continue
        character = f", with {place.character}" if place.character else ""
        leads = "You lead it." if who is leader else f"{leader.discord_username} leads it." if leader else "It has no leader yet."
        await _tell(
            db, run, who, f"{run.name} Starts Soon",
            f"{_called(run)} starts {time_mark(run.start_at)}. You play as {plays(place.character_class, place.spec)}{character}. {leads} If "
            "you cannot come, say it now.",
            "run_soon", tasks, until=run.start_at,
        )


async def _tell_late(db: AsyncSession, run: RaidRun, now: AsItIs, people: dict, tasks: BackgroundTasks) -> None:
    title, leader = f"{run.name} Has Not Started", people.get(now.leader_id)
    message = f"{_called(run)} was going to start {time_mark(run.start_at)}, and nobody has started it. An admin can move it or cancel it."
    if leader:
        await _tell(db, run, leader, title, message, "run_late", tasks)
    await _tell_admins(db, run, title, message, tasks, but=leader)


TELL = {"limit": _tell_limit, "sales": _tell_sales, "soon": _tell_soon, "late": _tell_late}


def _due(run: RaidRun, now: datetime) -> list[str]:
    return [
        name for name, (since, until) in moments(run).items() if since <= now and (until is None or now < until) and name not in run.told
    ]


async def run_raid_notices(db: AsyncSession) -> None:
    """One pass: each notice with an hour whose hour came, once, and on its own: if one fails, the others are told. Moving the run starts
    them again (services/raid_runs.py)."""
    now = _utc_now_naive()
    runs = await db.scalars(select(RaidRun).where(
        RaidRun.status == "scheduled", or_(RaidRun.cancel_until <= now, RaidRun.start_at <= now + REMINDED),
    ).order_by(RaidRun.start_at))
    due = [(run.id, name) for run in runs for name in _due(run, now)]  # plain ids: a rollback expires every object of the session
    await db.commit()
    for run_id, name in due:
        try:
            await _tell_what_is_due(db, run_id, name, now)
        except Exception:
            await db.rollback()
            logger.error("Could not tell what is due of a run: %s, %s", name, run_id, exc_info=True)


async def _tell_what_is_due(db: AsyncSession, run_id: UUID, name: str, now: datetime) -> None:
    """It is written down before anybody hears it, so a round that stops half way does not repeat it."""
    # If somebody else holds the row the run is changing, or another copy of the API tells it: the next pass looks again.
    run = await db.scalar(
        select(RaidRun).where(RaidRun.id == run_id, RaidRun.status == "scheduled").options(*WITH_ITS_RAID)
        .with_for_update(of=RaidRun, skip_locked=True).execution_options(populate_existing=True)
    )
    if run is None or name not in _due(run, now):
        await db.commit()
        return
    run.told = [*run.told, name]
    there = await as_it_is(db, run)
    await db.commit()
    people = {who.id: who for who in await db.scalars(select(User).where(User.id.in_(list(there.places))))}
    tasks = BackgroundTasks()
    await TELL[name](db, run, there, people, tasks)
    await db.commit()
    await tasks()
