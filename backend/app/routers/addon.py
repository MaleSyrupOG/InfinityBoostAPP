"""What somebody copies for the addon of the game, and what they paste of it, on the web and in Discord.

A code of the addon is what whoever pastes it says: each mail of it does what a button of theirs does, by the rules of that button. The
codes are in services/addon_codes.py, the lists in services/gold_by_mail.py and what arrived in the mail in services/arrived_mail.py.
"""
import logging
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import ARRAY, String, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.middleware import rate_limit_payment_mutations, verify_bot_key
from app.models.advertiser_payment import AdvertiserPayment, AdvertiserPaymentStatus
from app.models.audit import AuditAction, AuditLog
from app.models.booster_payment import BoosterPayment, PaymentStatus
from app.models.order import HandOverState, Order
from app.models.user import User
from app.permissions import (
    MANAGE_PAYMENTS, discord_permission, has_permission, refuse_to_pay_oneself, refuse_unless_can, require_permission, why_not,
)
from app.routers import advertiser_payments, booster_payments
from app.services.addon_codes import RowOf, SentCode, SentMail, read_arrived, read_sent, what_it_pays
from app.services.arrived_mail import Arrived, ArrivedTicked, ArrivedWritten, look_at, write_down_arrived
from app.services.audit_service import log_audit_event
from app.services.auth import discord_account, get_current_user
from app.services.collected_notices import announce_handed_over, tell_gold_out_of_place, tell_not_to_send
from app.services.collected_orders import say_it_was_handed_over, summaries, to_hand_over
from app.services.gold_by_mail import MOST_OPENED, ForTheAddon, Kind, hand_overs_by_mail, left_to_send, payouts_by_mail
from app.services.order_service import refuse_suspended
from app.wording import counted

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/addon", tags=["Addon"])
bot_router = APIRouter(prefix="/bot/addon", tags=["Bot Integration"], dependencies=[Depends(verify_bot_key)])


class Pasted(BaseModel):
    code: str


class PastedInDiscord(Pasted):
    discord_id: str = Field(max_length=50)


# ---------------------------------------------------------------------------------------------------- the lists


@router.get("/hand-overs", response_model=ForTheAddon)
async def copy_hand_overs(
    order: Annotated[str | None, Query(max_length=20)] = None, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    """The gold that somebody has of the orders that they collect, or of one of them."""
    return await hand_overs_by_mail(db, user, order)


@bot_router.get("/hand-overs", response_model=ForTheAddon)
async def copy_hand_overs_in_discord(
    discord_id: Annotated[str, Query(max_length=50)], order: Annotated[str | None, Query(max_length=20)] = None,
    db: AsyncSession = Depends(get_db),
):
    """The button under /hand-over."""
    return await hand_overs_by_mail(db, await discord_account(db, discord_id), order)


@router.get("/payouts/{kind}", response_model=ForTheAddon)
async def copy_payouts(
    kind: Kind, ids: Annotated[list[UUID] | None, Query(max_length=MOST_OPENED)] = None, admin: User = require_permission(MANAGE_PAYMENTS),
    db: AsyncSession = Depends(get_db),
):
    """The payouts that this admin opened and nobody has sent, or the ones that they have just opened."""
    return await payouts_by_mail(db, admin, kind, ids)


# ------------------------------------------------------------------------------------- the code that says "sent"


class Said(BaseModel):
    """What happened to one mail of the code."""
    what: str  # the order, or who gets the payout
    gold: int
    outcome: Literal["done", "already", "refused"]
    says: str


NOT_BOOKED = "You booked no order with this number."
CANCELLED = "this payout was cancelled"
OUT_OF_PLACE = "Its gold was sent, and {}. The admins with Manage Payments know it."
NOT_WRITTEN = "It could not be written down. Paste the code again."


class WhatWasSaid(BaseModel):
    rows: list[Said]
    says: str
    left: str | None  # what whoever pasted it has still to send


@router.post("/sent", response_model=WhatWasSaid, dependencies=[Depends(rate_limit_payment_mutations)])
async def paste_sent(
    data: Pasted, request: Request, tasks: BackgroundTasks, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    """The code that the addon gives once it has sent the mails: of the orders that somebody collects, or of the payouts of an admin."""
    return await _say_sent(db, read_sent(data.code), user, request, tasks)


@bot_router.post("/sent", response_model=WhatWasSaid)
async def paste_sent_in_discord(data: PastedInDiscord, request: Request, tasks: BackgroundTasks, db: AsyncSession = Depends(get_db)):
    """/gold-sent"""
    person = await discord_account(db, data.discord_id)
    refuse_suspended(person)
    return await _say_sent(db, read_sent(data.code), person, request, tasks)


async def _say_sent(db: AsyncSession, code: SentCode, person: User, request: Request, tasks: BackgroundTasks) -> WhatWasSaid:
    """Each mail on its own, saved before the next one is looked at: one that is refused stops none of the others."""
    mails = [(what_it_pays(mail.id), mail) for mail in code.sent]
    kinds, refused_already = {of.kind for of, _ in mails if of}, await _of_nobody(db, mails, person, tasks)
    rows, handed_over = [], []
    for of, mail in mails:
        if mail.id in refused_already:
            rows.append(refused_already[mail.id])
            continue
        what = of.order_number if of.kind == "order" else "A payout"
        try:
            if of.kind == "order":
                said, first = await _order_was_sent(db, of, mail, person)
                if first is not None:
                    handed_over.append((of.order_number, first, mail.gold))
            else:
                said = await _payout_was_sent(db, of, mail, person, request, tasks)
        except HTTPException as refused:
            await _start_again(db, person)
            said = Said(what=what, gold=mail.gold, outcome="refused", says=str(refused.detail))
        except Exception:
            await _start_again(db, person)
            logger.error("A mail of a code of the addon could not be written down", exc_info=True)
            said = Said(what=what, gold=mail.gold, outcome="refused", says=NOT_WRITTEN)
        rows.append(said)
    if handed_over:
        orders = {order.order_number: order for order in await db.scalars(
            select(Order).where(Order.order_number.in_([number for number, *_ in handed_over])).execution_options(populate_existing=True))}
        mailed = {orders[number].id: gold for number, _, gold in handed_over}
        await announce_handed_over(db, [(orders[number], first) for number, first, _ in handed_over], tasks, mailed=mailed)
    return WhatWasSaid(rows=rows, says=_how_many(rows), left=await _what_is_left(db, person, kinds))


async def _of_nobody(
    db: AsyncSession, mails: list[tuple[RowOf | None, SentMail]], person: User, tasks: BackgroundTasks,
) -> dict[str, Said]:
    """What is said of the mails that are of nobody, by their id. All of them are looked for at once: a code can have many."""
    orders = {of.order_number for of, _ in mails if of and of.kind == "order"}
    booked = set(await db.scalars(select(Order.order_number).where(
        Order.order_number.in_(orders), Order.advertiser_id == person.id))) if orders else set()
    refused = {}

    def refuse(some: list[SentMail], what: str, says: str) -> None:
        refused.update((mail.id, Said(what=what, gold=mail.gold, outcome="refused", says=says)) for mail in some)

    for of, mail in mails:
        if of is None:
            refuse([mail], "A payout", "No list has this mail.")
        elif of.kind == "order" and of.order_number not in booked:
            refuse([mail], of.order_number, NOT_BOOKED)
    for kind, model in (("booster", BoosterPayment), ("advertiser", AdvertiserPayment)):
        payouts = [(of, mail) for of, mail in mails if of and of.kind == kind]
        if payouts and not has_permission(person, MANAGE_PAYMENTS):
            refuse([mail for _, mail in payouts], "A payout", why_not(person, MANAGE_PAYMENTS))
        elif payouts:
            there = set(await db.scalars(select(model.id).where(model.id.in_([of.payout for of, _ in payouts]))))
            if lost := [(of, mail) for of, mail in payouts if of.payout not in there]:
                says = OUT_OF_PLACE.format(CANCELLED)
                try:
                    await _tell_out_of_place(db, lost, "Somebody", person, tasks, CANCELLED)
                except Exception:  # the other mails of the code go on
                    await _start_again(db, person)
                    logger.error("The gold of payouts that nobody has could not be told", exc_info=True)
                    says = NOT_WRITTEN
                refuse([mail for _, mail in lost], "Somebody", says)
    return refused


async def _start_again(db: AsyncSession, person: User) -> None:
    """Nothing of this mail stays, nor its locks. A rollback forgets what was read of whoever pasted it too."""
    await db.rollback()
    await db.refresh(person)


def _how_many(rows: list[Said]) -> str:
    count = {one: sum(row.outcome == one for row in rows) for one in ("done", "already", "refused")}
    were = "was" if count["already"] == 1 else "were"
    parts = [(count["done"], "written down"), (count["already"], f"{were} there already"), (count["refused"], "refused")]
    return ", ".join(f"{number} {what}" for number, what in parts if number) + "."


async def _what_is_left(db: AsyncSession, person: User, kinds: set[str]) -> str | None:
    parts = []
    if "order" in kinds:
        left = await to_hand_over(db, person.id)
        parts.append(f"{left['gold']:,}g of {counted(left['orders'], 'order')} is left to hand over." if left["orders"] else "You have no gold left to hand over.")
    if kinds - {"order"} and has_permission(person, MANAGE_PAYMENTS):
        left = await left_to_send(db, person)
        parts.append(
            f"{counted(left, 'payout that you opened is', 'payouts that you opened are')} left to send." if left
            else "No payout that you opened is left to send.")
    return " ".join(parts) or None


async def _order_was_sent(db: AsyncSession, of: RowOf, mail: SentMail, advertiser: User) -> tuple[Said, bool | None]:
    """What I Handed It Over does. Also whether they had not said before that they had the gold, or None if it was said already."""
    order = await db.scalar(
        select(Order).where(Order.order_number == of.order_number).with_for_update().execution_options(populate_existing=True))
    if not order or order.advertiser_id != advertiser.id:
        raise HTTPException(404, NOT_BOOKED)

    def said(outcome: str, says: str) -> Said:
        return Said(what=order.order_number, gold=mail.gold, outcome=outcome, says=says)

    if order.hand_over_state in (HandOverState.HANDED_OVER, HandOverState.ARRIVED):
        text = f"{order.order_number} was already said." if order.hand_over_state == HandOverState.HANDED_OVER \
            else f"An admin has the gold of {order.order_number} already."
        await db.commit()
        return said("already", text), None
    summary = (await summaries(db, [order])).get(order.id)
    left = summary.left if summary else mail.gold
    if order.gold_with_advertiser and (order.gold_paid or 0) != of.arrived:
        raise HTTPException(
            409, f"An admin wrote down a part of it since you copied the list. {left:,}g is left to hand over: copy the list again.")
    first = await say_it_was_handed_over(db, order, advertiser)
    await db.commit()
    note = f" {left:,}g had to be handed over." if left != mail.gold else ""
    return said("done", f"An admin looks for its {mail.gold:,}g now.{note}"), first


async def _payout_was_sent(
    db: AsyncSession, of: RowOf, mail: SentMail, admin: User, request: Request, tasks: BackgroundTasks,
) -> Said:
    """What Mark as Sent does. If its code ran out while its gold was on its way it gets another one: back in the queue it would be paid
    again. Gold that no payout waits for is told to the admins."""
    refuse_unless_can(admin, MANAGE_PAYMENTS)
    is_booster = of.kind == "booster"
    model, person, column = (BoosterPayment, BoosterPayment.booster, BoosterPayment.booster_id) if is_booster else (
        AdvertiserPayment, AdvertiserPayment.advertiser, AdvertiserPayment.advertiser_id)
    if who_id := await db.scalar(select(column).where(model.id == of.payout)):
        # Before their payouts, as whoever starts one of an advertiser does. key_share: see settle_cancellation
        await db.execute(select(User.id).where(User.id == who_id).with_for_update(key_share=True))
    payment = await db.scalar(
        select(model).options(selectinload(person), selectinload(model.admin)).where(model.id == of.payout)
        .with_for_update(of=model).execution_options(populate_existing=True))
    if not payment or payment.status in (PaymentStatus.CANCELLED, AdvertiserPaymentStatus.CANCELLED.value):
        return await _out_of_place(db, of, mail, who_id, admin, tasks, CANCELLED)
    refuse_to_pay_oneself(admin, who_id)
    who = payment.booster if is_booster else payment.advertiser
    name = who.discord_username
    if payment.sent_at:
        await db.commit()
        return Said(what=name, gold=mail.gold, outcome="already", says=f"The {payment.amount:,}g for {name} was already marked as sent.")
    if mail.gold != payment.amount:
        raise HTTPException(409, f"{mail.gold:,}g was sent, and this payout is of {payment.amount:,}g.")

    late, replaced = payment.is_expired or payment.status in (PaymentStatus.EXPIRED, AdvertiserPaymentStatus.EXPIRED.value), []
    try:
        if late and is_booster:
            replaced = await booster_payments.mark_sent_late(db, payment, admin, request)
        elif late:
            replaced = await advertiser_payments.mark_sent_late(db, payment)
        elif is_booster:
            await booster_payments.mark_sent(db, payment, admin, request)
        else:
            payment.mark_as_sent()
    except booster_payments.OpenedMeanwhile:
        raise
    except HTTPException as refused:  # its orders are paid with other gold, or are not owed any more
        why = str(refused.detail)
        await _start_again(db, admin)
        return await _out_of_place(db, of, mail, who_id, admin, tasks, f"{why[0].lower()}{why[1:].rstrip('.')}")
    openers = [await db.get(User, one.admin_id) for one in replaced]
    await db.commit()
    if is_booster:  # their new code comes with it
        await booster_payments.tell_sent(db, payment, tasks, admin)
    elif late:
        await advertiser_payments.tell_sent_late(db, payment, replaced, tasks)
    new_code = meanwhile = ""
    if late:
        new_code = " Its code had run out, so it has a new one."
        if not is_booster:  # and only an admin gives it to them
            new_code += " Give it to them: it is in Advertiser Payouts, in View Code." if payment.admin_id == admin.id else \
                f" {payment.admin.discord_username} gives it to them: only they see it, in Advertiser Payouts."
    for one, opener in zip(replaced, openers):
        by = "you" if opener.id == admin.id else opener.discord_username
        meanwhile += f" The one of {one.amount:,}g that {by} had opened meanwhile is cancelled: do not send it."
        if opener.id != admin.id:
            await tell_not_to_send(db, opener, name, one, of.kind, tasks)
    return Said(what=name, gold=mail.gold, outcome="done", says=(
        f"Its {mail.gold:,}g is marked as sent.{new_code} They confirm it with their code once they have it.{meanwhile}"))


async def _out_of_place(
    db: AsyncSession, of: RowOf, mail: SentMail, who_id: UUID | None, admin: User, tasks: BackgroundTasks, why: str,
) -> Said:
    """Its gold went out, and no payout waits for it."""
    name = who.discord_username if (who := await db.get(User, who_id) if who_id else None) else "Somebody"
    await _tell_out_of_place(db, [(of, mail)], name, admin, tasks, why)
    return Said(what=name, gold=mail.gold, outcome="refused", says=OUT_OF_PLACE.format(why))


async def _tell_out_of_place(
    db: AsyncSession, mails: list[tuple[RowOf, SentMail]], name: str, admin: User, tasks: BackgroundTasks, why: str,
) -> None:
    """The admins of the payments hear of each payout once, however often it is pasted and whatever else its code has: the next code of the same
    list has the mails of before too. All that is new is one line of the log and one notice. All of them are of a kind."""
    of, gold = mails[0][0], {str(one.payout): mail.gold for one, mail in mails}
    # Whoever pastes one of them at the same moment waits here, and finds it said. In order, so that two codes never wait for each other
    one = func.unnest(cast(sorted(gold), ARRAY(String))).column_valued("one")
    await db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(func.concat("gold out of place ", one), 0))))
    before = await db.execute(select(AuditLog.resource_id, AuditLog.details).where(
        AuditLog.action == AuditAction.GOLD_OUT_OF_PLACE, or_(AuditLog.resource_id.in_([*gold]), AuditLog.resource_id.is_(None))))
    for payout, details in before:  # a line of several has no id of its own, and says which ones
        for told in [payout] if payout else (details or {}).get("payouts", []):
            gold.pop(told, None)
    if not gold:
        await db.commit()
        return
    amount, several = sum(gold.values()), len(gold) > 1
    if several:
        why = f"these {counted(len(gold), 'payout')} were cancelled"
    await log_audit_event(
        db, AuditAction.GOLD_OUT_OF_PLACE, admin, resource_type=f"{of.kind}_payment", resource_id=None if several else next(iter(gold)),
        resource_name=name, details={"amount": amount, "why": why, **({"payouts": [*gold]} if several else {})},
    )
    await db.commit()
    await tell_gold_out_of_place(db, admin, name, amount, why, of.kind, tasks)


# ------------------------------------------------------------------------------------------- what arrived in the mail


@router.post("/arrived", response_model=Arrived)
async def paste_arrived(data: Pasted, admin: User = require_permission(MANAGE_PAYMENTS), db: AsyncSession = Depends(get_db)):
    """What the addon of an admin saw in their mailbox. It writes nothing: it says what each mail would do."""
    return await look_at(db, read_arrived(data.code), admin)


@bot_router.post("/arrived", response_model=Arrived)
async def paste_arrived_in_discord(data: Pasted, admin: User = discord_permission(MANAGE_PAYMENTS), db: AsyncSession = Depends(get_db)):
    """/admin arrived"""
    return await look_at(db, read_arrived(data.code), admin)


@router.post("/arrived/write", response_model=ArrivedWritten, dependencies=[Depends(rate_limit_payment_mutations)])
async def write_arrived(
    data: ArrivedTicked, tasks: BackgroundTasks, admin: User = require_permission(MANAGE_PAYMENTS), db: AsyncSession = Depends(get_db),
):
    """The mails that the admin ticked."""
    return await write_down_arrived(db, data, admin, tasks)


@bot_router.post("/arrived/write", response_model=ArrivedWritten)
async def write_arrived_in_discord(
    data: ArrivedTicked, tasks: BackgroundTasks, admin: User = discord_permission(MANAGE_PAYMENTS), db: AsyncSession = Depends(get_db),
):
    return await write_down_arrived(db, data, admin, tasks)
