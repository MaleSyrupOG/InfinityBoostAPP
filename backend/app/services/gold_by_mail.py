"""The mails that the addon of the game sends for somebody: the gold that an advertiser hands over, and the payouts that an admin opened.

A list reserves nothing. What an advertiser hands over is theirs to send, and a payout reserved its orders when it was opened, for the
admin who opened it: the others read who that is, so that no payout is sent twice. How a list becomes a code is in addon_codes.py, and
what is done with the code that comes back in routers/addon.py.
"""
from typing import Literal, Sequence
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.advertiser_payment import AdvertiserPayment, AdvertiserPaymentStatus
from app.models.booster_payment import BoosterPayment, PaymentStatus, _utc_now_naive
from app.models.order import HandOverState, Order
from app.models.user import User
from app.permissions import NOBODY_PAYS_THEMSELVES, pays_themselves
from app.services.addon_codes import MOST, MOST_IN_A_MAIL, Mail, RowOf, gold_code, row_of_order, subject_of
from app.services.booster_payouts import away_from, characters_of, names_of, payout_order_ids, regions_of, what_it_pays
from app.services.collected_orders import hand_overs, named
from app.services.gold_receivers import place
from app.validation import is_in_the_game

Kind = Literal["booster", "advertiser"]
MOST_OPENED = 20  # payouts that a page opens at once, which it copies then for the addon

# What to do with a list, wherever it is copied. The addon does not know where its names are
HOW_TO_SEND = [
    "In the game, with a character in {region}, open a mailbox, type /ib gold-list and paste this code.",
    "The addon says how much it sends and to whom, and asks once before it sends anything.",
    "Then bring back the code that it gives: press Paste the Addon Code on the website, or use /gold-sent in Discord. A mail can take "
    "an hour to arrive.",
]
TOO_MUCH = f"It is more than a mail takes, which is {MOST_IN_A_MAIL:,}g: trade it"
NEXT_LIST = f"A list has {MOST} mails at most. Copy another one after these"
OF_ANOTHER_REGION = "It is gold of {}, and a list is for one region. Copy another one after these"
NOT_IN_THE_GAME = "The game has no character called {}. "  # the addon takes a list whole or not at all, and with it the others would wait
NO_CHARACTER = "They have no character. They need /link-character in Discord"


class MailToSend(BaseModel):
    what: str  # the order, or who gets a payout
    to: str
    gold: int
    subject: str


class LeftOut(BaseModel):
    what: str
    gold: int | None = None
    why: str


class ForTheAddon(BaseModel):
    code: str | None  # None: nothing can be sent
    mails: list[MailToSend]
    total: int
    left_out: list[LeftOut]
    how: list[str]


def _for_the_addon(found: list[tuple[str, str, Mail]], left_out: list[LeftOut]) -> ForTheAddon:
    """With as many as a list takes, of one region: the game sends them all from where whoever pastes it is, and there the other names are of
    somebody else."""
    here = found[0][1] if found else None
    left_out += [LeftOut(what=what, gold=mail.gold, why=OF_ANOTHER_REGION.format(region.upper())) for what, region, mail in found
                 if region != here]
    mails = [(what, mail) for what, region, mail in found if region == here]
    left_out += [LeftOut(what=what, gold=mail.gold, why=NEXT_LIST) for what, mail in mails[MOST:]]
    mails = mails[:MOST]
    return ForTheAddon(
        code=gold_code([mail for _, mail in mails]) if mails else None, left_out=left_out, total=sum(mail.gold for _, mail in mails),
        mails=[MailToSend(what=what, to=mail.to, gold=mail.gold, subject=mail.subject) for what, mail in mails],
        how=[step.format(region=here.upper()) for step in HOW_TO_SEND] if here else [],
    )


# --------------------------------------------------------------------------------------------------- an advertiser

_NOTHING_TO_SEND = {
    None: "An admin collects its gold",
    HandOverState.TO_COLLECT: "You have not said that you have its gold. Say it first",
    HandOverState.HANDED_OVER: "You said already that you handed it over",
    HandOverState.ARRIVED: "An admin has its gold already",
    HandOverState.CLOSED: "You do not collect it now, so it has no gold to hand over",
    HandOverState.MOVED: "An admin collects its gold",
}


async def hand_overs_by_mail(db: AsyncSession, advertiser: User, number: str | None = None) -> ForTheAddon:
    """One mail for each order whose gold they have, or only the one of this order: what is left of it, with the code of the order as
    the subject. It asks for no role: they can have lost it with the gold in their hands."""
    theirs = [Order.advertiser_id == advertiser.id, Order.order_number == number.upper() if number else Order.gold_with_advertiser]
    orders = (await db.scalars(select(Order).where(*theirs).order_by(Order.payment_submitted_at, Order.created_at))).all()
    if number and not orders:
        raise HTTPException(404, "Order not found")
    views = await hand_overs(db, orders)
    mails, left_out = [], []
    for order in orders:
        view = views.get(order.id)
        if order.hand_over_state != HandOverState.TO_HAND_OVER:
            left_out.append(LeftOut(what=order.order_number, why=_NOTHING_TO_SEND[order.hand_over_state]))
        elif not view.to:
            why = f"No character receives gold in {place(order.region, order.faction)} now. An admin will tell you which one"
            left_out.append(LeftOut(what=order.order_number, gold=view.left, why=why))
        elif not is_in_the_game(view.to.character, view.to.realm):
            why = NOT_IN_THE_GAME.format(named(view.to)) + "An admin will tell you which one"
            left_out.append(LeftOut(what=order.order_number, gold=view.left, why=why))
        elif view.left > MOST_IN_A_MAIL:
            left_out.append(LeftOut(what=order.order_number, gold=view.left, why=TOO_MUCH))
        elif view.left > 0:
            mails.append((order.order_number, order.region.value, Mail(row_of_order(order), named(view.to), view.left, order.verification_code)))
    return _for_the_addon(mails, left_out)


# -------------------------------------------------------------------------------------------------------- an admin


def _not_sent(kind: Kind) -> list:
    """The payouts that are open and whose gold nobody has sent."""
    model, waits = (BoosterPayment, PaymentStatus.PENDING) if kind == "booster" else (AdvertiserPayment, AdvertiserPaymentStatus.PENDING.value)
    return [model.status == waits, model.sent_at.is_(None), model.expires_at >= _utc_now_naive()]


async def left_to_send(db: AsyncSession, admin: User) -> int:
    """How many payouts this admin opened and has not sent."""
    return sum([await db.scalar(select(func.count(model.id)).where(*_not_sent(kind), model.admin_id == admin.id)) for kind, model in (
        ("booster", BoosterPayment), ("advertiser", AdvertiserPayment))])


async def payouts_by_mail(db: AsyncSession, admin: User, kind: Kind, only: Sequence[UUID] | None = None) -> ForTheAddon:
    """One mail for each payout that this admin opened and nobody has sent, or for these ones."""
    model = BoosterPayment if kind == "booster" else AdvertiserPayment
    person = model.booster if kind == "booster" else model.advertiser
    which = [model.id.in_(only)] if only is not None else []
    payouts = (await db.scalars(
        select(model).options(selectinload(person), selectinload(model.admin)).where(*_not_sent(kind), *which).order_by(model.created_at, model.id)
    )).all()
    people = {payout.id: payout.booster if kind == "booster" else payout.advertiser for payout in payouts}
    characters = await characters_of(db, list(people.values()))
    orders = {payout.id: payout_order_ids(payout) for payout in payouts}
    names = await names_of(db, (one for ids in orders.values() for one in ids))
    where = await regions_of(db, names)
    mails, left_out = [], []
    for payout in payouts:
        who = people[payout.id]
        character = characters.get(who.discord_id)
        to = character and f"{character.payout_name}-{character.payout_realm}"
        if pays_themselves(admin, who.id):
            why = NOBODY_PAYS_THEMSELVES
        elif payout.admin_id != admin.id:  # with two lists of the same payout, its gold would go out twice
            why = f"{payout.admin.discord_username} opened it, so they send it"
        elif not to:
            why = NO_CHARACTER
        elif not character.gets_gold:
            why = NOT_IN_THE_GAME.format(" ".join(to.split())) + "They change it with /set-payout-alt in Discord"
        elif away := away_from(character, orders[payout.id], where):
            why = (
                f"Their character is in {character.region.upper()}, and this pays orders of {away.value.upper()}: trade it there, or correct it with "
                "/admin-link in Discord"
            )
        elif payout.amount > MOST_IN_A_MAIL:
            why = TOO_MUCH
        else:
            subject = subject_of(what_it_pays(sorted(names[one] for one in orders[payout.id] if one in names)))
            # One from before a payout named its orders goes where they are
            mails.append((who.discord_username, character.region.lower(), Mail(RowOf(kind, payout=payout.id), to, payout.amount, subject)))
            continue
        left_out.append(LeftOut(what=who.discord_username, gold=payout.amount, why=why))
    return _for_the_addon(mails, left_out)
