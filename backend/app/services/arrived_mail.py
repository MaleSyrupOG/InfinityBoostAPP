"""The gold that the addon of an admin saw in their mailbox, with the code of an order as its subject.

What it says is only what that computer says, so nothing is written down when it is pasted: an admin reads whose each mail is and what
would happen, and says yes to the ones that are right. Then each one is a payment as any other (ledger.py). What would happen is worked
out by doing it and undoing it, so what the admin reads is what comes later.
"""
import logging
from datetime import datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import BackgroundTasks, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.gold_receiver import GoldReceiver
from app.models.order import Order, OrderStatus
from app.models.raid import RaidRun
from app.models.transaction import PaymentMethod, Transaction, TransactionType
from app.models.user import User
from app.permissions import is_their_own
from app.schemas.transaction import TransactionCreate
from app.services.addon_codes import COPPER, MOST, ArrivedCode, ArrivedMail, Name
from app.services.character_service import is_character_of, same_character
from app.services.collected_orders import never_arrived, summaries
from app.services.commission_service import kept_of
from app.services.ledger import Written, announce_written, write_down
from app.services.raid_seats import seat_is_taken
from app.wording import time_mark

logger = logging.getLogger(__name__)

# When a mail arrived is worked out from the days that it has left, and each computer looks at it at another moment
ABOUT_THE_SAME_TIME = timedelta(hours=2)
WITH_THE_OTHERS = "This counts with the mails of this order that are before it here."
NO_ORDER = "No order has this code."

Giver = Literal["customer", "advertiser"]


class Outcome(BaseModel):
    """What happens if this one gave it."""
    given_by: Giver
    happens: str | None = None
    left: int | None = None  # of the order, afterwards
    gives_back: bool = False  # it is for a seat of a run that somebody else has: the order ends, and its gold goes back
    why_not: str | None = None


class MailSeen(BaseModel):
    """A mail, and what an admin needs to say yes to it."""
    sender: str
    code: str
    copper: int
    at: int
    arrived_at: datetime  # the same, as any other time of the API
    gold: int
    order_number: str | None = None
    service: str | None = None
    customer: str | None = None
    advertiser: str | None = None  # of an order that they collect, or did: then somebody has to say who gave it
    arrived_before: int | None = None  # what the order has now, without the other mails of the code: the admin can leave them out
    given_by: Giver | None = None  # None: the admin says it
    outcomes: list[Outcome] = []
    notes: list[str] = []
    doubts: list[str] = []  # why it has no tick
    why_not: str | None = None  # it cannot be written down
    tick: bool = False


class Arrived(BaseModel):
    character: str
    mails: list[MailSeen]


class MailTicked(ArrivedMail):
    """What the admin said yes to, with what they read of it."""
    given_by: Giver | None = None
    arrived_before: Annotated[int, Field(ge=0)]
    sure: bool = False  # they read a doubt, and it is right
    give_back: bool = False  # they read that the seat is taken and its gold goes back (Outcome.gives_back)


class ArrivedTicked(BaseModel):
    model_config = ConfigDict(strict=True)

    character: Name
    mails: Annotated[list[MailTicked], Field(min_length=1, max_length=MOST)]


class MailWritten(BaseModel):
    order_number: str | None
    gold: int
    outcome: Literal["done", "refused"]
    says: str


class ArrivedWritten(BaseModel):
    rows: list[MailWritten]
    says: str


# ------------------------------------------------------------------------------------------------- one of them


async def _looks_like(db: AsyncSession, order: Order, mail: ArrivedMail, now: set) -> str | None:
    """Is it one that was written down already, with a code or with the form? `now`: the ones of this same paste."""
    near = Transaction.mail_arrived_at.between(mail.arrived_at - ABOUT_THE_SAME_TIME, mail.arrived_at + ABOUT_THE_SAME_TIME)
    by_hand = Transaction.mail_arrived_at.is_(None) & (Transaction.created_at >= mail.arrived_at - ABOUT_THE_SAME_TIME)
    rows = await db.execute(
        select(Transaction, User.discord_username).outerjoin(User, User.id == Transaction.confirmed_by).where(
            Transaction.order_id == order.id, Transaction.type == TransactionType.PAYMENT, Transaction.gold_amount == mail.copper // COPPER,
            or_(near, by_hand), or_(Transaction.notes.is_(None), ~never_arrived()),
        ).order_by(Transaction.created_at)
    )
    for row, who in rows:
        if row.mail_sender is None or same_character(row.mail_sender, mail.sender):
            if row.id in now:
                return "It looks like another one of this code."
            return f"It looks like the one that {who or 'somebody'} wrote down on {time_mark(row.created_at)}."
    return None


async def _write(
    db: AsyncSession, order: Order, mail: ArrivedMail, receiver: str, admin: User, given_by: Giver | None, arrived_before: int, *,
    give_back: bool = False,
) -> Written:
    """As with the form. The caller has locked the order."""
    if mail.copper < COPPER:
        raise HTTPException(400, "It is less than 1g.")
    (sender, _, realm), (character, _, at_realm) = mail.sender.partition("-"), receiver.partition("-")
    return await write_down(db, order, TransactionCreate(
        order_number=order.order_number, gold_amount=mail.copper // COPPER, payment_code=order.verification_code, given_by=given_by,
        arrived_before=arrived_before, paid_by_character=sender[:50], paid_by_realm=realm[:100], character_received=character[:50],
        realm_received=(at_realm or "Unknown")[:100], payment_method=PaymentMethod.MAIL, give_back=give_back,
    ), admin, "addon", mail_sender=mail.sender, mail_arrived_at=mail.arrived_at)


async def _what_happened(db: AsyncSession, order: Order, written: Written) -> tuple[str, int]:
    """In the words of the page, and what is left of the order."""
    customer = (await db.get(User, order.customer_id)).discord_username
    if written.gave_back:
        return f"The seat is taken: the order is cancelled, and {order.gold_paid:,}g goes back to {customer}.", 0
    advertiser = (await db.get(User, order.advertiser_id)).discord_username if order.was_collected else None
    if order.status == OrderStatus.CANCELLED:
        if order.gold_with_advertiser:
            left = (await summaries(db, [order]))[order.id].left
            return f"The order is cancelled, and {left:,}g is still with {advertiser}. Give nothing back yet.", left
        kept = (await kept_of(db, order.id)).get(order.id, 0) if advertiser else 0
        return f"The order is cancelled: {order.gold_paid:,}g goes back to {customer}." + (f" {advertiser} kept {kept:,}g of it." if kept else ""), 0
    moved = f" {advertiser} does not collect it any more." if written.changed_hands else ""
    if written.handed_over and order.gold_with_advertiser:
        left = (await summaries(db, [order]))[order.id].left
        return f"{left:,}g is left to hand over.", left
    if order.gold_to_give_back:
        return f"The run of this seat is over: {order.gold_to_give_back:,}g goes back to {customer}.", 0
    if (left := order.total_gold - order.gold_paid) > 0:
        return f"{left:,}g is left to pay.{moved}", left
    starts = "The order starts." if written.before == OrderStatus.PENDING else "The order is paid."
    if order.raid_run_id:
        starts = "The seat is reserved."
    kept = f" {advertiser} keeps {written.kept:,}g." if written.kept else ""
    return f"{starts}{kept}{moved}", 0


# ------------------------------------------------------------------------------------------------- what they would do


async def look_at(db: AsyncSession, code: ArrivedCode, admin: User) -> Arrived:
    """What each mail would do, one after the other as they arrived. Nothing of it stays."""
    # All of them at once and always in the same order, and then the runs of the ones that are seats: two admins who look at the same ones, or at
    # other seats of the same runs, do not wait for each other
    found = list(await db.scalars(
        select(Order).where(Order.verification_code.in_({mail.code for mail in code.mails})).order_by(Order.id).with_for_update()
        .execution_options(populate_existing=True)))
    if runs := {order.raid_run_id for order in found if order.raid_run_id}:
        await db.execute(select(RaidRun.id).where(RaidRun.id.in_(runs)).order_by(RaidRun.id).with_for_update())
    orders = {order.verification_code: (order.id, order.gold_paid or 0) for order in found}
    seen, now = [], set()
    try:
        for mail in sorted(code.mails, key=lambda mail: mail.at):
            row = MailSeen(**mail.model_dump(), arrived_at=mail.arrived_at, gold=mail.copper // COPPER)
            if mail.code in orders:
                order_id, row.arrived_before = orders[mail.code]
                await _look(db, order_id, mail, row, code.character, admin, now)
            else:
                row.why_not = NO_ORDER
            seen.append(row)
    finally:
        await db.rollback()
    return Arrived(character=code.character, mails=seen)


async def _again(db: AsyncSession, order_id: UUID) -> Order:
    """What the database says of it now: what was tried before is not there any more."""
    return await db.scalar(
        select(Order).options(selectinload(Order.service), selectinload(Order.customer), selectinload(Order.advertiser))
        .where(Order.id == order_id).execution_options(populate_existing=True))


async def _is_from_its_advertiser(db: AsyncSession, order: Order, sender: str) -> bool:
    """The ones that they collect with, and the ones that they linked in Discord. Where the order is: in another region they are of others."""
    collects_with = [row.full_name for row in await db.scalars(
        select(GoldReceiver).where(GoldReceiver.advertiser_id == order.advertiser_id, GoldReceiver.region == order.region))]
    return same_character(sender, *collects_with) or await is_character_of(db, order.advertiser.discord_id, sender, order.region)


def _what_is_odd(order: Order, gold: int) -> str | None:
    """Why an admin has to look twice at gold of a customer, although it can be written down."""
    if order.status == OrderStatus.COMPLETED:
        return "This order is completed already."
    if order.status == OrderStatus.CANCELLED:
        return "This order is cancelled: its gold goes back to its customer."
    left = order.total_gold - (order.gold_paid or 0)
    if left <= 0:
        return None if order.needs_price else "Nothing is left to pay of this order."
    return f"It is {gold - left:,}g more than what is left to pay." if gold > left else None


async def _look(db: AsyncSession, order_id: UUID, mail: ArrivedMail, row: MailSeen, receiver: str, admin: User, now: set) -> None:
    order = await _again(db, order_id)
    advertiser = order.advertiser if order.was_collected else None
    row.order_number, row.service = order.order_number, order.sold_as(order.service)
    row.customer, row.advertiser = order.customer.discord_username, advertiser and advertiser.discord_username
    has = order.gold_paid or 0  # with the mails before this one
    if has != row.arrived_before:
        row.notes.append(WITH_THE_OTHERS)
    if mail.copper % COPPER:
        row.notes.append("It has some silver too, which is not written down.")
    if is_their_own(admin, order):
        row.doubts.append("It is your own order.")
    if not advertiser:
        row.given_by = "customer"
    elif await _is_from_its_advertiser(db, order, mail.sender):
        row.given_by = "advertiser"
    else:
        row.notes.append(f"{mail.sender} is not a character of {advertiser.discord_username} that we know. Say who gave it.")
    odd = _what_is_odd(order, row.gold) if row.given_by != "advertiser" else None
    taken = await seat_is_taken(db, order)
    row.doubts += filter(None, [odd, taken, await _looks_like(db, order, mail, now)])

    for given_by in ("advertiser", "customer") if advertiser else ("customer",):
        outcome = Outcome(given_by=given_by)
        step = await db.begin_nested()
        try:
            written = await _write(db, order, mail, receiver, admin, given_by, has, give_back=taken is not None)
            outcome.happens, outcome.left = await _what_happened(db, order, written)
            outcome.gives_back = written.gave_back
        except HTTPException as refused:
            outcome.why_not = str(refused.detail)
        await step.rollback()
        await db.refresh(admin)  # who can have got the reward of a friend with it: see pay_reward
        order = await _again(db, order_id)
        row.outcomes.append(outcome)
    reasons = {outcome.why_not for outcome in row.outcomes}
    if len(reasons) == 1:  # the same whoever gave it, or nothing
        row.why_not = reasons.pop()
    row.tick = not row.doubts and any(one.given_by == row.given_by and not one.why_not for one in row.outcomes)
    if row.tick:  # the next mail of the same order counts with it
        now.add((await _write(db, order, mail, receiver, admin, row.given_by, has)).transaction.id)


# ---------------------------------------------------------------------------------------------------- it is written


async def write_down_arrived(db: AsyncSession, said: ArrivedTicked, admin: User, tasks: BackgroundTasks) -> ArrivedWritten:
    """The ones that the admin said yes to: each one on its own, saved and told before the next one."""
    rows, paid, now = [], {}, set()
    there = set(await db.scalars(select(Order.verification_code).where(Order.verification_code.in_({mail.code for mail in said.mails}))))
    for mail in said.mails:
        number, gold = None, mail.copper // COPPER
        if mail.code not in there:
            rows.append(MailWritten(order_number=None, gold=gold, outcome="refused", says=NO_ORDER))
            continue
        try:
            order = await db.scalar(
                select(Order).where(Order.verification_code == mail.code).with_for_update().execution_options(populate_existing=True))
            if not order:
                raise HTTPException(404, NO_ORDER)
            number = order.order_number
            if not mail.sure and (like := await _looks_like(db, order, mail, now)):
                raise HTTPException(409, like)
            # What this same paste wrote down of it is not something that changed
            written = await _write(
                db, order, mail, said.character, admin, mail.given_by, paid.get(mail.code, mail.arrived_before), give_back=mail.give_back,
            )
            happens, _ = await _what_happened(db, order, written)
            await db.commit()
        except HTTPException as refused:
            await _start_again(db, admin)
            rows.append(MailWritten(order_number=number, gold=gold, outcome="refused", says=str(refused.detail)))
        except Exception:
            await _start_again(db, admin)
            logger.error("A mail that arrived could not be written down", exc_info=True)
            rows.append(MailWritten(order_number=number, gold=gold, outcome="refused", says="It could not be written down. Paste the code again."))
        else:
            paid[mail.code] = order.gold_paid
            now.add(written.transaction.id)
            rows.append(MailWritten(order_number=number, gold=gold, outcome="done", says=f"{gold:,}g written down. {happens}"))
            await _tell(db, order, written, admin, tasks)
    done = sum(row.outcome == "done" for row in rows)
    parts = [(done, "written down"), (len(rows) - done, "refused")]
    return ArrivedWritten(rows=rows, says=", ".join(f"{number} {what}" for number, what in parts if number) + ".")


async def _start_again(db: AsyncSession, admin: User) -> None:
    await db.rollback()
    await db.refresh(admin)


async def _tell(db: AsyncSession, order: Order, written: Written, admin: User, tasks: BackgroundTasks) -> None:
    """It is saved: a notice that fails does not undo it, nor stops the next mail."""
    try:
        await announce_written(db, order, written, tasks)
        await db.commit()
    except Exception:
        await _start_again(db, admin)
        logger.error("Could not tell what was written down of a mail", exc_info=True)
