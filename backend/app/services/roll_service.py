"""One set of roll rules, shared by the web routes and the bot routes."""
import secrets
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Iterable

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.models.order import (
    ActorType, BoosterRole, BoostStep, FORMER_BOOSTER_STATUSES, Order, OrderBooster, OrderBoosterStatus, OrderRoll,
    OrderStatus, TransitionType, _utc_now_naive,
)
from app.models.audit import AuditAction
from app.models.user import User
from app.permissions import pays_themselves, who_does_not_do_it
from app.schemas.user import GameRole, ROLE_LABELS
from app.services.assembly_service import (
    INVITATION_TIMEOUT_MINUTES, AssemblyRuleError, assembly_service, free_roles, no_place_for, refuse_unfit, role_names,
)
from app.services.audit_service import log_order_event
from app.services.auth import NOT_A_BOOSTER, has_role
from app.services.booster_payouts import payout_recorded, refuse_if_paid
from app.services.state_machine import execute_status_transition, execute_step_transition, record_transition

ROLL_MINUTES = 5  # how long a round is open, if nobody says it


def sort_rolls(rolls: Iterable[OrderRoll]) -> list[OrderRoll]:
    """Highest value first. A tie goes to the earliest roll, then to the lowest id."""
    return sorted(rolls, key=lambda r: (-r.roll_value, r.rolled_at, r.id))


async def load_rolls(db: AsyncSession, order_id: uuid.UUID) -> list[OrderRoll]:
    """Every roll of the order, winner first, with each booster loaded."""
    result = await db.execute(
        select(OrderRoll)
        .options(selectinload(OrderRoll.booster))
        .where(OrderRoll.order_id == order_id)
    )
    return sort_rolls(result.scalars().all())


def refuse_if_assigned(order: Order, named: object = None) -> None:
    """A status change must not reopen the roll of an order that has a booster.

    The start-roll of Discord refuses it already. The winner would get a second slot
    next to the first one, and completing the order would pay both. The same goes
    for a booster `named` in the request that opens the roll.
    """
    if order.booster_id or order.roll_winner_id:
        raise HTTPException(409, "A booster is already assigned. Use reassign instead.")
    if named:
        raise HTTPException(409, "Open the roll or assign a booster, not both.")


async def reset_round(db: AsyncSession, order: Order) -> None:
    """A new round starts clean: rolls of an earlier round must not block or win it.

    The old deadline goes too, or a round reopened after it would be over at once.
    """
    await db.execute(delete(OrderRoll).where(OrderRoll.order_id == order.id))
    # The collection may be loaded in this session; the next query reloads it.
    db.expire(order, ["rolls"])
    order.roll_ends_at = None


async def lead_slot(
    db: AsyncSession, order: Order, booster_id: uuid.UUID, *, invited: bool, plays: str | None = None
) -> OrderBooster:
    """The winner's place on the order: invited to accept, or active at once. `plays` is what they rolled with.

    uq_order_booster allows one row per order and booster, and whoever declined
    keeps theirs: it is used again, or closing the round would fail every time.
    """
    slot = await db.scalar(
        select(OrderBooster)
        .where(OrderBooster.order_id == order.id, OrderBooster.booster_id == booster_id)
        .with_for_update()
    )
    if slot is None:
        slot = OrderBooster(order_id=order.id, booster_id=booster_id)
        db.add(slot)
    now = _utc_now_naive()
    slot.role = BoosterRole.LEAD
    slot.game_role = plays
    # Of an invitation they had before, if any: Discord has nothing left to say of it
    slot.invited_by_id = slot.delivery = None
    slot.expiry_untold = False
    slot.status = OrderBoosterStatus.INVITED if invited else OrderBoosterStatus.ACTIVE
    slot.invited_at = now
    slot.accepted_at = None if invited else now
    slot.invitation_expires_at = now + timedelta(minutes=INVITATION_TIMEOUT_MINUTES) if invited else None
    slot.completed_at = None
    slot.payout_amount = None
    return slot


async def hand_over(db: AsyncSession, order: Order, booster_id: uuid.UUID) -> None:
    """A solo order is this booster's: the only slot that can be paid is theirs.

    For an order given to them or started with them by hand, and for one that ends.
    Whoever has a slot keeps it as it is. If they were the winner who had to answer, this
    counts as their yes: an invitation left open would end as declined, and nobody could
    pay them. Anybody else's open slot ends as REASSIGNED, as on the web, or both would be
    paid. The caller holds the order row lock.
    """
    slots = (await db.scalars(
        select(OrderBooster)
        .where(
            OrderBooster.order_id == order.id,
            OrderBooster.status.notin_([OrderBoosterStatus.DECLINED, OrderBoosterStatus.REASSIGNED]),
        )
        .with_for_update()
    )).all()
    own = None
    for slot in slots:
        if slot.booster_id == booster_id:
            own = slot
        elif slot.status != OrderBoosterStatus.COMPLETED:
            slot.status = OrderBoosterStatus.REASSIGNED

    if own is None:
        # Without a slot they could be paid by hand. If they were, a slot would pay them twice.
        if not await payout_recorded(db, order.id):
            await lead_slot(db, order, booster_id, invited=False)
    elif own.status == OrderBoosterStatus.INVITED:
        own.status = OrderBoosterStatus.ACTIVE
        own.invited_at = own.accepted_at = _utc_now_naive()  # an admin says it for them: it is no answer of theirs
        own.invitation_expires_at = None


async def give_order(
    db: AsyncSession, order: Order, booster_id: uuid.UUID, actor_type: ActorType, actor_id: uuid.UUID | None,
    reason: str | None = None,
) -> dict | None:
    """An admin names the booster of a solo order, or gives it to another one. The only way, for every route.

    What is paid starts at once with them, and what had started begins again: they have the whole time and the first
    stage. What is not paid waits for its payment. Whoever had it ends as REASSIGNED and is not paid. `reason` is why it
    changes hands, for the history. The caller has looked at who they are (refuse_unfit_booster) and that nobody was paid
    (refuse_if_paid), holds the order row lock and commits. Returns the round to announce, if this ended one.
    """
    before = order.status
    if order.booster_id and order.booster_id != booster_id:
        reason = f"Booster changed{f': {reason}' if reason else ''}"
    if before == OrderStatus.ROLLING:
        return await assign_over_roll(db, order, booster_id, actor_type, actor_id, reason)
    changes = order.booster_id is not None and order.booster_id != booster_id
    order.booster_id = booster_id
    await hand_over(db, order, booster_id)
    if before == OrderStatus.CONFIRMED:
        await execute_status_transition(
            db=db, order=order, new_status=OrderStatus.IN_PROGRESS, actor_type=actor_type, actor_id=actor_id, reason=reason,
        )
    else:
        order.version += 1
        if changes:  # its status is the same, and the history has to say it
            await record_transition(
                db=db, order_id=order.id, transition_type=TransitionType.STATUS, from_value=before.value, to_value=before.value,
                actor_type=actor_type, actor_id=actor_id, reason=reason,
            )
    if order.status == OrderStatus.IN_PROGRESS:
        order.current_step = None
        order.started_at = _utc_now_naive()
        await execute_step_transition(
            db=db, order=order, new_step=BoostStep.WAITING, actor_type=ActorType.SYSTEM, actor_id=None,
        )
    return None


def refuse_without_booster(order: Order) -> None:
    """An order that nobody does would leave the lists of the boosters without anybody noticing."""
    if not order.booster_id:
        raise HTTPException(409, "No booster has accepted this order yet")


async def change_leader(
    db: AsyncSession, order: Order, leader: User, role: GameRole | None, admin: User
) -> tuple[OrderBooster, User]:
    """An admin gives a team to somebody else, before or after the start. Whoever led it is out, and is not paid.

    Somebody of the team, or who was invited to it, keeps their role, and the one of the old leader is free.
    Anybody else takes the place that the old leader leaves: with `role`, or with the one they had. The order
    waits for its team as when somebody is replaced. The caller holds the order row lock and commits.
    Returns the place of the new leader, and who led before.
    """
    before = await db.get(User, order.booster_id) if order.booster_id else None
    if not before:
        raise AssemblyRuleError("This team has no leader yet: the highest roll leads it")
    if order.booster_id == leader.id:
        raise AssemblyRuleError("They already lead this team")
    if pays_themselves(admin, leader.id):
        raise HTTPException(403, "This team has a leader: another admin, or the owner, makes you its leader.")
    refuse_unfit(order, leader)
    if why := (await who_does_not_do_it(db, order, leader)).get(leader.id):
        raise AssemblyRuleError(f"{leader.discord_username} {why}")
    if not has_role(leader, "booster"):
        raise AssemblyRuleError(NOT_A_BOOSTER)
    await refuse_if_paid(db, order.id)

    # All of it before the first change: whoever is refused leaves the team as it was.
    places = await assembly_service.places(db, order)
    old = next((p for p in places if p.role is BoosterRole.LEAD and p.booster_id == order.booster_id), None)
    own = next((p for p in places if p.booster_id == leader.id and p.holds_place), None)
    if own:
        role = own.plays
    else:
        role = role or (old.plays if old else None)
        free = free_roles(order, [place for place in places if place is not old])
        if free is not None:
            role = role or next(iter(free), None)
            if role not in free:
                raise no_place_for(role, free)

    if old:
        old.status = OrderBoosterStatus.REASSIGNED
    order.booster_id = order.roll_winner_id = leader.id
    slot = await lead_slot(db, order, leader.id, invited=False, plays=role)
    await assembly_service.back_to_building(
        db, order, admin, f"{leader.discord_username} leads the team instead of {before.discord_username}"
    )
    await log_order_event(
        db, AuditAction.ORDER_REASSIGNED, order, admin,
        details={"old_leader": before.discord_username, "new_leader": leader.discord_username},
    )
    return slot, before


async def add_roll(db: AsyncSession, order: Order, user: User, role: GameRole) -> OrderRoll:
    """Register one roll. The caller holds the order row lock and commits."""
    if order.status != OrderStatus.ROLLING:
        raise HTTPException(status_code=400, detail="Order is not open for rolling")

    if order.required_boosters > 1 and not has_role(user, "booster"):
        raise HTTPException(403, "A booster role is required to lead a team")
    if user.is_banned or user.id in (order.customer_id, order.advertiser_id):
        raise HTTPException(403, "Not eligible for this roll")
    if why := (await who_does_not_do_it(db, order, user)).get(user.id):
        raise HTTPException(403, f"You {why}")
    # The leader takes one of the places of the team: with another role, a full team would miss one.
    needed = order.role_template_override
    if needed and not needed.get(role):
        raise HTTPException(
            status_code=400,
            detail=f"This team does not need a {ROLE_LABELS[role]}. It needs: {role_names(needed)}",
        )

    now = _utc_now_naive()
    if order.roll_ends_at and now > order.roll_ends_at:
        raise HTTPException(status_code=400, detail="The roll has ended")

    rolled = (
        await db.scalars(select(OrderRoll.booster_id).where(OrderRoll.order_id == order.id))
    ).all()
    if user.id in rolled:
        raise HTTPException(status_code=400, detail="You have already rolled on this order")

    if not rolled:
        # The first roll starts the countdown, for solo orders as well as teams.
        settings = get_settings()
        seconds = settings.group_roll_seconds if order.required_boosters > 1 else settings.solo_roll_seconds
        order.roll_ends_at = now + timedelta(seconds=seconds)

    roll = OrderRoll(order_id=order.id, booster_id=user.id, role=role, roll_value=secrets.randbelow(100) + 1)
    db.add(roll)
    await db.flush()
    return roll


@dataclass(frozen=True)
class RollClosure:
    """What closing a round produced. It holds ORM objects: read it before the commit."""
    order_id: uuid.UUID
    order_number: str
    rolls: list[OrderRoll]
    winner: User | None
    winning_roll: int | None


async def close_roll(
    db: AsyncSession, order: Order, actor_type: ActorType, actor_id: uuid.UUID | None
) -> RollClosure:
    """Close the round and pick the winner: the highest roll. The only way to end a roll.

    A solo winner is invited and has INVITATION_TIMEOUT_MINUTES to accept. A team
    winner leads at once and the order enters assembly. Without rolls the order
    is confirmed again. The caller holds the order row lock and commits.
    """
    if order.status != OrderStatus.ROLLING:
        raise HTTPException(status_code=400, detail="Order is not in rolling state")

    rolls = await load_rolls(db, order.id)
    # An order assigned by hand before that ended the round may still be here: its
    # booster stays. A winner next to them would leave two payable slots.
    winning = rolls[0] if rolls and not order.booster_id else None
    solo = order.required_boosters == 1

    if winning:
        order.booster_id = winning.booster_id
        order.roll_winner_id = winning.booster_id
        await lead_slot(db, order, winning.booster_id, invited=solo, plays=winning.role)
        if not solo:
            await assembly_service.begin_assembly(db, order)
    order.roll_ends_at = None

    # Confirmed in every case: nobody has accepted, or the team is not complete.
    await execute_status_transition(
        db=db, order=order, new_status=OrderStatus.CONFIRMED, actor_type=actor_type, actor_id=actor_id,
    )

    return RollClosure(
        order_id=order.id,
        order_number=order.order_number,
        rolls=rolls,
        winner=winning.booster if winning else None,
        winning_roll=winning.roll_value if winning else None,
    )


async def assign_over_roll(
    db: AsyncSession, order: Order, booster_id: uuid.UUID, actor_type: ActorType, actor_id: uuid.UUID | None,
    reason: str | None = None,
) -> dict:
    """An admin names the booster of a solo order while its roll is open.

    The round ends without a winner and the order starts with that booster, as if
    nobody had opened the roll. The caller holds the order row lock and commits.
    Returns the state to announce.
    """
    await reset_round(db, order)
    order.roll_winner_id = None
    order.booster_id = booster_id
    await execute_status_transition(
        db=db, order=order, new_status=OrderStatus.IN_PROGRESS, actor_type=actor_type, actor_id=actor_id,
        reason=reason or "Assigned by hand while the roll was open",
    )
    await hand_over(db, order, booster_id)
    await execute_step_transition(
        db=db, order=order, new_step=BoostStep.WAITING, actor_type=ActorType.SYSTEM, actor_id=None,
    )
    return await roll_state(db, order)


def pending_invitation():
    """Two columns for a query on Order: does its solo winner still have to answer, and until when.

    They travel in the statement that reads the order. With a second query an
    answer could arrive in between, and the bot would take the winner for an
    assigned booster and start the order.
    """
    invitation = (
        select(OrderBooster.invitation_expires_at)
        .where(
            OrderBooster.order_id == Order.id,
            OrderBooster.booster_id == Order.booster_id,
            OrderBooster.status == OrderBoosterStatus.INVITED,
            Order.status == OrderStatus.CONFIRMED,
            Order.required_boosters == 1,
        )
        .correlate(Order)
    )
    return (
        invitation.exists().label("pending_acceptance"),
        invitation.scalar_subquery().label("invitation_expires_at"),
    )


def former_boosters():
    """Column for a query on Order: the Discord ids of who had a place in it and has not now. They leave its ticket."""
    return func.array(
        select(User.discord_id)
        .join(OrderBooster, OrderBooster.booster_id == User.id)
        .where(
            OrderBooster.order_id == Order.id, OrderBooster.status.in_(FORMER_BOOSTER_STATUSES),
            User.id.is_distinct_from(Order.booster_id),
        )
        .correlate(Order)
        .scalar_subquery()
    ).label("former_boosters")


async def roll_state(db: AsyncSession, order: Order) -> dict:
    """The whole round of an order: the one thing Discord renders from.

    `winner` is the roll winner while the order is theirs. `booster` is whoever has
    the order now: when there is no winner, an admin assigned them by hand. A route
    that changes the order calls this before the commit, while it holds the row.
    """
    # One statement, so that the booster and their pending answer belong together.
    row = (await db.execute(
        select(
            Order.status, Order.booster_id, Order.roll_winner_id, Order.roll_ends_at,
            User.discord_id, User.discord_username, *pending_invitation(),
        )
        .outerjoin(User, User.id == Order.booster_id)
        .where(Order.id == order.id)
    )).one()
    rolls = [
        {
            "discord_id": r.booster.discord_id if r.booster else None,
            "username": r.booster.discord_username if r.booster else "Unknown",
            "role": r.role,
            "roll_value": r.roll_value,
        }
        for r in await load_rolls(db, order.id)
    ]
    winner = booster = None
    if row.booster_id:
        booster = {"discord_id": row.discord_id, "username": row.discord_username}
        if row.booster_id == row.roll_winner_id:
            winner = next((r for r in rolls if r["discord_id"] == row.discord_id), None)

    return {
        "order_id": str(order.id),
        "order_number": order.order_number,
        "status": row.status.value,
        "closed": row.status != OrderStatus.ROLLING,
        "required_boosters": order.required_boosters,
        "roll_ends_at": row.roll_ends_at.isoformat() if row.roll_ends_at else None,
        "rolls": rolls,
        "winner": winner,
        "booster": booster,
        "pending_acceptance": row.pending_acceptance,
        "invitation_expires_at": row.invitation_expires_at.isoformat() if row.invitation_expires_at else None,
    }
