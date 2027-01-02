"""What the people of a run are told: each one once, on the web and in Discord, whoever changed the run and from wherever.

tell_change compares how the run was when it was locked with how it is, so a new way of changing it says the same without asking for it.
What a customer hears of their seat is here too, and it opens the page of their order.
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
from app.models.order import Faction, Order, OrderBooster, OrderStatus, OrderTransitionHistory, _utc_now_naive
from app.models.raid import BOTH, IN_THE_RUN, TAKES_A_SEAT, WENT, RaidRun, RaidRunPrice, RaidSeat, RaidSignup
from app.models.user import User
from app.permissions import MANAGE_ORDERS, MANAGE_PAYMENTS
from app.services.admin_notices import Discord, tell_admins
from app.services.bot_webhook import TICKET_RETRIES, tell_bot
from app.services import email_service
from app.services.collected_orders import HAND_OVERS
from app.services.dispute_refunds import gold_to_give, gold_without_its_order
from app.services.notification_service import notify_person, order_page
from app.services.payment_deadline import waits_for_receiver
from app.services.push_service import push_soon
from app.services.raid_crew import estimates
from app.services.raid_pay import Parts
from app.services.raid_runs import (
    LAST_CALL, REMINDED, WHILE_THEY_GO, WITH_ITS_RAID, AsItIs, Place, as_it_is, as_public, faction_name, how_they_get_in, moments, people_in,
    why_not_play,
)
from app.services.refunds_to_give import refund_page
from app.services.state_machine import FROM_DISCORD
from app.websocket import manager
from app.wow_classes import plays
from app.wording import counted, time_mark

logger = logging.getLogger(__name__)

WAITS = timedelta(days=1)  # Discord says a notice of a run until it starts, and at least for this long
IN_IT = ("applied", *IN_THE_RUN)

# What each one reads of a change: the title, the text and how Discord shows it (NOTICES in bot/looks.py). None of them says that the leader
# earns more: each one reads their own amount
THEY_READ = {
    "leads": ("You Lead {run}", "You lead {run} ({raid}) as {plays}. It starts {when}. Accept there the boosters that it needs.", "run_leader"),
    "led": ("Another Leader in {run}", "{leader} leads {run} ({raid}) now. You keep your spot as {plays}.", "run_changed"),
    "in": ("You Are in {run}", "You have a spot in {run} ({raid}) as {plays}. It starts {when}.", "run_in"),
    "in_now": ("You Are in {run}", "You have a spot in {run} ({raid}) as {plays}. It has started: go now.", "run_in"),
    "leads_now": ("You Lead {run}", "You lead {run} ({raid}) now, so you say how it goes on its page.", "run_leader"),
    "led_until_now": ("Another Leader in {run}", "{leader} leads {run} ({raid}) now. What you earn is on its page.", "run_changed"),
    "led_unpaid": ("Another Leader in {run}", "{leader} leads {run} ({raid}) now.", "run_changed"),
    "not_there": (
        "You Are Not in {run}", "{run} ({raid}) goes on without you, so you are not paid for it. If you are there, tell its leader: they can "
        "take you back.", "run_out",
    ),
    "nobody_else": ("{run} Is Over", "{run} ({raid}) is over, and your sign-up with it: nobody else was needed.", "run_out"),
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


def _raid(run: RaidRun) -> str:
    """Which raid it is, and the faction of a run of only one: whatever names the run says it."""
    return run.service.name if run.faction == BOTH else f"{run.service.name}, only {faction_name(run.faction)}"


def _called(run: RaidRun) -> str:
    return f"{run.name} ({_raid(run)})"


async def run_of_order(db: AsyncSession, order: Order) -> str:
    """How the notices that are not of a run call the one of a seat."""
    return _called(await _run_of(db, order))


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
    if now.status != was.status and now.status in ("cancelled", "completed"):
        if now.status == "completed":  # who finished it hears what they earn, once all of its seats are closed (tell_it_is_over)
            return ["nobody_else"] if old == "applied" else []
        return ["cancelled"] if old in IN_THE_RUN else ["not_needed"] if old == "applied" else []
    if now.leader_id == who and was.leader_id != who:
        return ["leads" if now.status == "scheduled" else "leads_now"]
    if now.status == "reported":  # what it says of each one is told on its own (_tell_lines)
        if was.leader_id != who or now.leader_id == who:
            return []
        return ["led_until_now" if new == "finished" else "led_unpaid"]  # the page says what they earn only to who finished it
    if new == "accepted" and old != "accepted":
        return ["in" if now.status == "scheduled" else "in_now"]
    if new in ("absent", "left") and old == "accepted":
        return ["not_there"]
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
    await refresh_pages(db, run, [people[who] for who in in_it])
    leader = people.get(now.leader_id)
    for who in people.values():
        before, after = was.places.get(who.id), now.places[who.id]
        if who.id == by.id:
            continue
        words = {
            "run": run.name, "raid": _raid(run), "plays": plays(after.character_class, after.spec), "when": time_mark(run.start_at),
            "before": time_mark(was.start_at or run.start_at), "leader": leader.discord_username if leader else "Nobody",
        }
        for what in _news(was, now, who.id, before, after):
            title, message, look = THEY_READ[what]
            await _tell(db, run, who, title.format(**words), message.format(**words), look, tasks)
    await _tell_lines(db, run, was, now, by, people, tasks)
    left = [  # and not who says in the report that they did not finish it: nobody looks for somebody else after that
        who_id for who_id, before in was.places.items() if before.status == "accepted" and now.status in WHILE_THEY_GO and (
            now.places[who_id].status == "withdrawn" or now.places[who_id].status == "left" and who_id == by.id)
    ]
    for who_id in left:
        await _tell_who_left(db, run, now, people[who_id], was.places[who_id], leader, was.leader_id == who_id, tasks)
    if was.leader_id and leader is None and was.leader_id not in left:
        await _tell_admins(  # nobody is called: one of them did it
            db, run, f"{run.name} Has No Leader",
            f"{by.discord_username} left {_called(run)}, of {time_mark(run.start_at)}, without a leader: {people[was.leader_id].discord_username} "
            "led it until now. Choose another one.",
            tasks, call=False, but=by,
        )
    if was.start_at and now.start_at != was.start_at:
        await _tell_customers_the_date(db, run, was.start_at, tasks)
    await db.commit()


async def _tell_who_left(
    db: AsyncSession, run: RaidRun, now: AsItIs, who: User, before: Place, leader: User | None, led: bool, tasks: BackgroundTasks,
) -> None:
    """Somebody who was in cannot come: their leader looks for another one. Without a leader who can do it, the admins have to know."""
    waiting = sum(place.status == "applied" for place in now.places.values())
    message = (
        f"{who.discord_username} ({plays(before.character_class, before.spec)}) cannot come to {_called(run)}, of {time_mark(run.start_at)}. "
        f"It has {sum(place.status in IN_THE_RUN for place in now.places.values())} of {run.boosters} boosters, and "
        + (f"{counted(waiting, 'waits', 'wait')} for an answer." if waiting else "nobody waits for an answer.")
    )
    title = f"{who.discord_username} Cannot Come to {run.name}"
    if leader and why_not_play(leader) is None:
        await _tell(db, run, leader, title, message, "run_out", tasks)
        return
    why = f"Its leader, {leader.discord_username}, cannot answer the boosters any more" if leader else "It has no leader"
    await _tell_admins(db, run, f"{run.name} Has No Leader" if led else title, f"{message} {why}: choose another one.", tasks, but=who)


# ------------------------------------------------------------------------------------------- how it went


ITEM_SAID = {"given": "You got your item", "not_given": "Your item did not drop", "their_fault": "You could not receive your item"}
IF_WRONG = "If this is not right, say it on its page before an admin closes it."


async def _tell_lines(db: AsyncSession, run: RaidRun, was: AsItIs, now: AsItIs, by: User, people: dict, tasks: BackgroundTasks) -> None:
    """The run has a report, or another one: each one whose line changed reads it, and the admins that the run can be closed."""
    if now.status != "reported" or now.lines == was.lines and was.status == "reported":
        return
    died = f"{run.bosses_killed} of {run.bosses_total} bosses died"
    title = f"How {run.name} Went"
    for who in people.values():
        line = now.lines.get(who.id)
        if line and line != was.lines.get(who.id) and who.id != by.id:
            how = "and you finished it." if line[0] else "and you did not finish it, so you are not paid for it."
            await _tell(db, run, who, title, f"{_called(run)}: {died}, {how} {IF_WRONG}", "run_report", tasks)
    for order in await _with_a_seat(db, run, paid=True):
        line = now.lines.get(order.id)
        if line and line != was.lines.get(order.id):
            how = "you did not come, so its gold is not given back" if line[0] else ". ".join(filter(None, [died, ITEM_SAID.get(line[1])]))
            await _tell_customer(db, run, order, title, f"{_called(run)}: {how}. {IF_WRONG}", "seat_report", tasks)
    if was.status != "reported":
        await _tell_admins(
            db, run, f"{run.name} Is Ready to Close", f"{by.discord_username} said how {_called(run)} went: {died}. Read what goes back to "
            "each customer, and close it. Nobody is paid until then.", tasks, but=by,
        )


async def tell_objection(db: AsyncSession, run: RaidRun, by: User, text: str, tasks: BackgroundTasks, *, character: str | None = None) -> None:
    """Somebody does not agree with what the report says of them. `character`: of a customer, whom their leader knows by it."""
    title = f"{'A Customer' if character else by.discord_username} Does Not Agree in {run.name}"
    message = f"{character or by.discord_username} says that the report of {_called(run)} is not right: “{text}”. "
    leader = await db.get(User, run.leader_id) if run.leader_id else None
    if leader and leader.id != by.id and why_not_play(leader) is None:
        await _tell(db, run, leader, title, f"{message}Correct it, or leave it: an admin reads it before they close the run.", "run_changed", tasks)
    await _tell_admins(db, run, title, f"{message}Look at it before you close the run.", tasks, but=by)


async def tell_seat_over(db: AsyncSession, order: Order, tasks: BackgroundTasks, back: Parts | None = None) -> None:
    """The run of a seat is closed: how it went, and what goes back of it (`back`). Gold that had come twice goes back with it, and is said
    apart."""
    run = await _run_of(db, order)
    seat = await db.scalar(select(RaidSeat).where(RaidSeat.order_id == order.id).execution_options(populate_existing=True))
    how = "you did not come" if seat.is_absent else f"{run.bosses_killed} of {run.bosses_total} bosses died"
    if seat.is_absent and not seat.returned:
        how += ", so its gold is not given back"
    if back and not seat.is_absent and seat.item_result == "not_given":
        how += " and your item did not drop"
    said = [f"{_called(run)} is over: {how}."]
    if back:
        # Why it goes back is in how it went, as on the page of the order. What somebody decided apart from that is not
        decided = next((why for why in seat.return_why.split(". ") if why.endswith("decided it")), "")
        said.append(what_comes_back(back.gold, back.loyalty + back.affiliate, decided, paid=order.paid_a_debt))
    if twice := order.gold_to_give_back - (back.gold if back else 0):
        said.append(
            f"You had also paid {twice:,}g too much, so it is {order.gold_to_give_back:,}g in all." if back and back.gold
            else f"You had paid {twice:,}g too much, so an admin gives it back to you in the game, with a code to confirm that you have it."
        )
    if not seat.is_absent:
        said.append("Tell us how it went on the page of your order.")
    await _tell_customer(
        db, run, order, f"{run.name} Is Over", " ".join(said), OrderStatus.COMPLETED.value, tasks, kind=NotificationType.ORDER_COMPLETED,
        until=_utc_now_naive() + WAITS,
    )


def balance_is_back(balance: int, paid: int) -> str:
    """`paid`: how much of it paid what they owed as an affiliate (Order.paid_a_debt), so it is not in their account."""
    if not paid:
        return f"{balance:,}g of balance is in your account again."
    if paid == balance:
        return f"{balance:,}g of balance paid what you owed as an affiliate."
    return f"{balance - paid:,}g of balance is in your account again, and {paid:,}g paid what you owed as an affiliate."


def what_comes_back(gold: int, balance: int, why: str, *, had: int = 0, receipt: bool = True, paid: int = 0) -> str:
    """For the customer: how much, why if they have not read it yet, and how they get it. `had`: gold that an admin gave them before. `receipt`:
    they confirm the gold with a code. `paid`: as in balance_is_back."""
    said = f"{had + gold + balance:,}g goes back to you." + (f" {why}." if why else "")
    if had:
        said += f" You got {had:,}g of it in the game already."
    if gold:
        said += f" An admin gives you {gold:,}g in the game{', with a code to confirm that you have it' if receipt else ''}."
    if balance:
        said += f" {balance_is_back(balance, paid)}"
    return said


async def tell_paid_too(db: AsyncSession, run: RaidRun, who: User, gold: int, tasks: BackgroundTasks) -> None:
    """The run was closed without somebody who finished it, and an admin put it right."""
    from app.services.owed_gold import tell_owed  # it imports what imports this module

    await _tell(
        db, run, who, f"You Finished {run.name}", f"An admin corrected it: you finished {_called(run)}, and you earn {gold:,}g. An admin sends it to "
        "you, and you confirm it as always.", OrderStatus.COMPLETED.value, tasks, until=_utc_now_naive() + WAITS,
    )
    await tell_owed(db, run.name, [(who.discord_username, gold)] if gold else [], [], tasks)
    await refresh_pages(db, run, [who])


async def tell_it_is_over(db: AsyncSession, run: RaidRun, tasks: BackgroundTasks) -> None:
    """Every seat of a run is closed: whoever finished it hears what they earn, and who pays hears it once for all of them."""
    from app.services.owed_gold import tell_owed  # it imports what imports this module

    earned = [(who, int(gold)) for who, gold in await db.execute(
        select(User, func.sum(OrderBooster.payout_amount)).join(OrderBooster, OrderBooster.booster_id == User.id)
        .join(Order, Order.id == OrderBooster.order_id).where(Order.raid_run_id == run.id).group_by(User.id).order_by(User.discord_username)
    )]
    until = _utc_now_naive() + WAITS
    for who, gold in earned:
        await _tell(
            db, run, who, f"{run.name} Is Over", f"{_called(run)} is over. " + (
                f"You earn {gold:,}g. An admin sends it to you, and you confirm it as always." if gold
                else "Everything went back to its customers, so there is nothing to share."
            ), OrderStatus.COMPLETED.value, tasks, until=until,
        )
    await tell_owed(db, run.name, [(who.discord_username, gold) for who, gold in earned if gold], [], tasks)
    await refresh_pages(db, run, [who for who, _ in earned])


async def refresh_pages(db: AsyncSession, run: RaidRun, people: list[User]) -> None:
    """A live message for who is in the run or waits for a spot, for the admins, and for these ones, who were in it until now. It only says which
    run: each page reads what it may."""
    message = {"type": "raid_update", "data": {"run_number": run.number}}
    boosters = await db.scalars(
        select(User.discord_id).join(RaidSignup, RaidSignup.booster_id == User.id)
        .where(RaidSignup.run_id == run.id, RaidSignup.status.in_(("applied", *WENT)))
    )
    customers = await db.scalars(
        select(User.discord_id).join(Order, Order.customer_id == User.id)
        .where(Order.raid_run_id == run.id, Order.status != OrderStatus.CANCELLED)
    )
    try:
        await manager.send_to(message, (*(who.discord_id for who in people), *boosters, *customers), audience={"admin"})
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


# ------------------------------------------------------------------------------------------ the customers


def _in_its_page(run: RaidRun) -> str:
    return f"{_called(run)}, of {time_mark(run.start_at)}"


async def _tell_customer(
    db: AsyncSession, run: RaidRun, order: Order, title: str, message: str, look: str, tasks: BackgroundTasks, *,
    kind: NotificationType = NotificationType.PROGRESS_UPDATE, until: datetime | None = None,
) -> None:
    """The customer of a seat: in the bell, in their open pages, on their phone, by email and in Discord, also if the bot is off now."""
    who, url, number = await db.get(User, order.customer_id), order_page(order.order_number), order.order_number
    await notify_person(db, who, kind, title, message, tasks, order=order, status=look, url=url, until=until or _is_of_use_until(run))
    push_soon(user_id=who.id, title=title, body=message, url=url, tag=f"run-{run.number}")
    if who.email and who.email_order_updates:
        email_service.mail_soon(
            email_service.send_seat_notice, to_email=who.email, customer_name=who.discord_username, order_number=number,
            service_name=_called(run), title=title, message=message,
        )


async def _with_a_seat(db: AsyncSession, run: RaidRun, *, paid: bool) -> list[Order]:
    """The orders of the customers of a run: the ones whose seat is reserved, or all that are not cancelled."""
    status = Order.status.in_(TAKES_A_SEAT) if paid else Order.status != OrderStatus.CANCELLED
    return list(await db.scalars(select(Order).where(Order.raid_run_id == run.id, status).order_by(Order.created_at)))


async def _cannot_come(db: AsyncSession, run: RaidRun) -> set[UUID]:
    """The orders of the customers who said that they cannot come."""
    return set(await db.scalars(
        select(RaidSeat.order_id).join(Order, Order.id == RaidSeat.order_id).where(Order.raid_run_id == run.id, RaidSeat.is_absent)
    ))


async def _run_of(db: AsyncSession, order: Order) -> RaidRun:
    return await db.scalar(select(RaidRun).where(RaidRun.id == order.raid_run_id).options(*WITH_ITS_RAID).execution_options(populate_existing=True))


async def _who_invites(db: AsyncSession, run: RaidRun) -> dict[Faction, str]:
    """Who leads the run, and how a customer of each faction gets in the group."""
    leader = await db.get(User, run.leader_id) if run.leader_id else None
    character = (await as_it_is(db, run)).places[leader.id].character if leader else None
    leads, said = (await people_in(db, [run]))[run.id].leads, {}
    for faction in Faction:
        otherwise = how_they_get_in(run, leads, faction)
        if leader is None:
            said[faction] = otherwise or "It has no leader yet."
        elif otherwise:
            said[faction] = f"{leader.discord_username} leads it. {otherwise}"
        else:
            said[faction] = f"{leader.discord_username} leads it" + (f", and {character} invites you in the game." if character else ".")
    return said


async def tell_reserved(db: AsyncSession, order: Order, tasks: BackgroundTasks) -> None:
    """The payment of a seat is confirmed, or the balance covers it."""
    run = await _run_of(db, order)
    bought = [name for name, in await db.execute(
        select(RaidRunPrice.name).join(RaidSeat, or_(RaidSeat.run_price_id == RaidRunPrice.id, RaidSeat.item_id == RaidRunPrice.id))
        .where(RaidSeat.order_id == order.id).order_by(RaidRunPrice.kind.desc())
    )]
    can_cancel, invites = run.cancel_until > _utc_now_naive(), await _who_invites(db, run)
    await _tell_customer(
        db, run, order, "Seat Reserved",
        f"Your seat in {_called(run)} is reserved: {' with '.join(bought)}. It starts {time_mark(run.start_at)}. {invites[order.faction]} "
        + (f"You can cancel it and get everything back until {time_mark(run.cancel_until)}." if can_cancel
           else "It can no longer be cancelled for gold."),
        "seat_reserved", tasks, kind=NotificationType.ORDER_CONFIRMED,
    )


async def tell_seat_ended(db: AsyncSession, order: Order, tasks: BackgroundTasks) -> None:
    """A seat is cancelled, whoever did it and why. What they read says what comes back to them and how."""
    run = await _run_of(db, order)
    reason = await db.scalar(
        select(OrderTransitionHistory.reason).where(
            OrderTransitionHistory.order_id == order.id, OrderTransitionHistory.to_value == OrderStatus.CANCELLED.value,
            OrderTransitionHistory.reason.is_distinct_from(FROM_DISCORD),  # it says from where, and not why
        ).order_by(OrderTransitionHistory.created_at.desc()).limit(1)
    )
    reason, title = (reason or "").rstrip("."), "Seat Cancelled"
    if run.status == "cancelled":
        title, message = f"{run.name} Is Cancelled", f"{_in_its_page(run)}, is cancelled, and your seat with it."
    elif reason.startswith("Do not send the gold"):
        title, message = "Do Not Send the Gold", f"{reason}. Your order {order.order_number} is cancelled, and you owe nothing."
    else:
        message = f"Your seat in {_in_its_page(run)}, is cancelled{f': {reason}' if reason else ''}."
    if order.gold_paid:
        message += f" An admin gives you your {order.gold_paid:,}g back in the game, with a code to confirm that you have it."
    elif order.payment_submitted_at:  # no admin had found it yet
        message += " If you sent its gold already, an admin gives it back when it arrives."
    if order.balance_used:
        message += f" {balance_is_back(order.balance_used, order.paid_a_debt)}"
    await _tell_customer(
        db, run, order, title, message, OrderStatus.CANCELLED.value, tasks, kind=NotificationType.ORDER_CANCELLED,
        until=_utc_now_naive() + WAITS,
    )


async def tell_gold_to_give_back(db: AsyncSession, order_ids: list[UUID], tasks: BackgroundTasks) -> None:
    """The gold of some seats of a run that goes back, all of it or a part: who pays hears it once for all of them. Of an order that is not a
    seat, all of it if it is cancelled, and if not what its disputes gave back and nobody has written down as given
    (dispute_refunds.gold_to_give), also if the gold of the order is not written down."""
    found = (await db.execute(
        select(Order, User.discord_username).join(User, User.id == Order.customer_id).where(Order.id.in_(order_ids)).order_by(Order.created_at)
    )).all()
    orders = [order for order, _ in found]
    unwritten = {order_id: gold for order_id, (gold, _) in (await gold_without_its_order(db, *orders)).items()}
    by_hand = await gold_to_give(db, *orders) | unwritten
    rows = [(order, name, gold) for order, name in found if (gold := order.gold_to_give_back or by_hand.get(order.id, 0))]
    if not rows:
        return
    first, total = rows[0][0], sum(gold for *_, gold in rows)
    whose, page = ", ".join(f"{order.order_number} ({name}) {gold:,}g" for order, name, gold in rows), refund_page(first.order_number)
    if first.id in by_hand:
        message = f"{total:,}g that a dispute gave back is still to be given to its customer: {whose}. " + (
            "Nobody has written down the gold of the order: record it first in Transactions on the website, and then give it in the game."
            if first.id in unwritten else "Give it in the game, and write it down in Transactions on the website.")
    else:
        run = await _run_of(db, first) if first.raid_run_id else None
        what = "an order" if run is None else "a seat" if len(rows) == 1 else f"{len(rows)} seats"
        where = "Transactions"
        if len(rows) == 1 and first.was_collected:  # it is given where the hand-overs are, as the reminder of each day says
            where, page = "Advertiser Payouts", HAND_OVERS
        how = (
            f"Give it back with its code: in {where} on the website, or /admin refund {first.order_number} in Discord." if len(rows) == 1
            else "Give each one back with its code: in Transactions on the website, or /admin refund and its number in Discord."
        )
        if first.status == OrderStatus.CANCELLED:
            what += " that is cancelled" if len(rows) == 1 else " that are cancelled"
        if run:
            what += f" in {_called(run)}"
        message = f"{total:,}g of {what} goes back to {'its customer' if len(rows) == 1 else 'their customers'}: {whose}. {how}"
        if len(rows) > 1:
            page = refund_page(run.name)
    await tell_admins(
        db, MANAGE_PAYMENTS, "Gold to Give Back", message, page, tasks=tasks, discord=Discord.CHANNEL, call=True,
        until=_utc_now_naive() + WAITS,
    )


async def tell_to_wait(db: AsyncSession, run: RaidRun, order: Order, waits: bool, tasks: BackgroundTasks) -> None:
    """Who has not paid yet: somebody else says that they paid for the last one, or it is free again. Their payment ticket says it too."""
    if order.discord_channel_id:
        tasks.add_task(tell_bot, "payment-details", {"order_number": order.order_number}, again_after=TICKET_RETRIES)
    if waits:
        await _tell_customer(
            db, run, order, "Wait, Do Not Send the Gold Yet",
            f"Somebody says that they paid for the last seat of {_called(run)} that you can have. Do not send the gold of order "
            f"{order.order_number} yet: you will read here if it is free. No time to pay runs meanwhile. If you have made the trade already, say it on "
            "the page of the order.",
            "seat_wait", tasks, until=run.sales_close_at,
        )
        return
    title, due = "You Can Send the Gold Now", f" before {time_mark(order.pay_before)}" if order.pay_before else ""
    todo = f"Send {'the rest of its gold' if order.gold_paid else 'its gold'}{due}, and it is yours when an admin confirms it."
    if waits_for_receiver(order):
        title, todo = "Your Seat Is Free Again", "An admin will tell you which character receives its gold: your time to pay starts then."
    await _tell_customer(
        db, run, order, title, f"The seat of order {order.order_number} in {_called(run)} is free. {todo}", "seat_free", tasks, until=run.sales_close_at,
    )


async def tell_absent_customer(db: AsyncSession, run: RaidRun, order: Order, tasks: BackgroundTasks) -> None:
    """A customer cannot come and does not get their gold back: whoever invites them knows not to wait."""
    leader = await db.get(User, run.leader_id) if run.leader_id else None
    title = f"A Customer Cannot Come to {run.name}"
    message = f"{order.character_name}-{order.character_realm} cannot come to {_in_its_page(run)}. Their seat is paid and stays in the run."
    if leader and why_not_play(leader) is None:
        await _tell(db, run, leader, title, message, "run_out", tasks)
    else:
        await _tell_admins(db, run, title, message, tasks, call=False)


async def _tell_customers_the_date(db: AsyncSession, run: RaidRun, before: datetime, tasks: BackgroundTasks) -> None:
    now = _utc_now_naive()
    for order in await _with_a_seat(db, run, paid=False):
        if order.status == OrderStatus.PENDING and order.payment_submitted_at is None and not order.gold_paid:
            what = "If you cannot come then, cancel it: you have not paid it yet."
        elif order.status == OrderStatus.PENDING:
            what = "If you cannot come then, cancel your order, and you get everything back."
        elif run.cancel_until > now:
            what = f"If you cannot come then, cancel your seat before {time_mark(run.cancel_until)}, and you get everything back."
        else:
            what = "The limit to cancel for your gold has passed, and it stays as it was."
        await _tell_customer(
            db, run, order, f"{run.name} Has Another Date", f"{_called(run)} starts {time_mark(run.start_at)} now, and not {time_mark(before)}. {what}",
            "run_moved", tasks,
        )


# ------------------------------------------------------------------------------- the notices with an hour


async def _tell_last_call(db: AsyncSession, run: RaidRun, now: AsItIs, people: dict, tasks: BackgroundTasks) -> None:
    for order in await _with_a_seat(db, run, paid=True):
        await _tell_customer(
            db, run, order, f"Last Hours to Cancel {run.name}",
            f"You can cancel your seat in {_in_its_page(run)}, and get everything back, until {time_mark(run.cancel_until)}. After that it is not "
            "given back, also if you cannot come.",
            "seat_last_call", tasks, until=run.cancel_until,
        )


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
    said = Order.payment_submitted_at.is_not(None)
    unchecked, in_part = (await db.execute(
        select(func.count().filter(said), func.count().filter(~said, Order.gold_paid > 0))
        .where(Order.raid_run_id == run.id, Order.status == OrderStatus.PENDING)
    )).one()
    if unchecked or in_part:
        what = " and ".join(filter(None, (
            unchecked and f"{counted(unchecked, 'payment')} that nobody has checked",
            in_part and f"{counted(in_part, 'seat that is', 'seats that are')} paid only in part",
        )))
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
    invites, absent = await _who_invites(db, run), await _cannot_come(db, run)
    for order in await _with_a_seat(db, run, paid=True):
        if order.id in absent:
            continue
        await _tell_customer(
            db, run, order, f"{run.name} Starts Soon",
            f"{_called(run)} starts {time_mark(run.start_at)}. Be there with {order.character_name}-{order.character_realm}. {invites[order.faction]} "
            "What you miss if you are late is not given back. If you cannot come, say it now.",
            "seat_soon", tasks, until=run.start_at,
        )


async def _tell_late(db: AsyncSession, run: RaidRun, now: AsItIs, people: dict, tasks: BackgroundTasks) -> None:
    title, leader = f"{run.name} Has Not Started", people.get(now.leader_id)
    message = (
        f"{_called(run)} was going to start {time_mark(run.start_at)}, and nobody has started it. Start it on its page. An admin can also move it "
        "or cancel it."
    )
    if leader:
        await _tell(db, run, leader, title, message, "run_late", tasks)
    await _tell_admins(db, run, title, message, tasks, but=leader)


TELL = {"last_call": _tell_last_call, "limit": _tell_limit, "sales": _tell_sales, "soon": _tell_soon, "late": _tell_late}


def _due(run: RaidRun, now: datetime) -> list[str]:
    return [
        name for name, (since, until) in moments(run).items() if since <= now and (until is None or now < until) and name not in run.told
    ]


async def run_raid_notices(db: AsyncSession) -> None:
    """One pass: each notice with an hour whose hour came, once, and on its own: if one fails, the others are told. Moving the run starts
    them again (services/raid_runs.py)."""
    now = _utc_now_naive()
    runs = await db.scalars(select(RaidRun).where(
        RaidRun.status == "scheduled", or_(RaidRun.cancel_until <= now + LAST_CALL, RaidRun.start_at <= now + REMINDED),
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
