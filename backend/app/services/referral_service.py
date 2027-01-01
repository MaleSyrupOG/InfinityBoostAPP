"""The reward for bringing a friend: the one set of rules, and of words, for the web and for Discord.

Each of the two gets a part of the gold that the friend pays for the first completed order that they make themselves, up to a
limit. An order that an advertiser books pays the advertiser for the customer, so the code waits for the next one. Both
numbers are saved in the referral when the code is used, so a later change breaks no promise. The gold goes to the balance of
the milestones, and stays there whatever happens to the order later.

Nothing here commits, except track_code and announce_reward: the caller does.
"""
import logging
from dataclasses import dataclass, replace
from uuid import UUID

from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.models.audit import AuditAction
from app.models.customer import Referral, ReferralRewardConfig
from app.models.marketing import Affiliate, AffiliateReferral
from app.models.notification import NotificationType
from app.models.order import Order, OrderStatus
from app.models.user import User, generate_referral_code
from app.permissions import said_that_it_was_paid
from app.services.audit_service import log_audit_event
from app.services.dispute_refunds import all_its_gold_went_back
from app.services.marketing_service import marketing_service
from app.services.notification_service import notify_person
from app.services.order_service import refuse_suspended
from app.websocket import manager
from app.wording import percent

logger = logging.getLogger(__name__)

HOW_IT_WORKS = (
    "The reward is worked out on the gold paid, after discounts and balance. When the order is completed, it goes to your milestone "
    "balance, which pays your next orders, and it is not taken back. An order that an advertiser books pays the advertiser for the "
    "customer: it gives no reward, and the code can still be used."
)
OLD_CODES = "A code that says so below counts it too."
THEIRS, YOURS = "they make themselves", "you make yourself"  # who reads it: whoever gave the code, or whoever used it
NO_REWARD = "There is no reward for bringing a friend now"
NOT_VALID = "This code is not valid. Check it with whoever gave it to you"
OWN_CODE = "This is your own code. Share it with a friend"
OF_AN_AFFILIATE = "This is the code of an affiliate, not of a friend. Write it in the order window, on the website"


def _too_late(whose: str) -> str:
    return f"The code of {whose} only works before your first order. One that an advertiser booked for you counts too"


def reward_text(rate_bp: int, limit: int, who: str = THEIRS) -> str:
    """The rule in words. Every page and message shows this one."""
    return f"{percent(rate_bp / 100)} of the first order that {who}, for each of you, up to {limit:,}g"


def promise_text(referral: Referral, who: str = THEIRS) -> str:
    """What the two were told when the code was used."""
    if not referral.any_order:
        return reward_text(referral.reward_rate_bp, referral.reward_limit, who)
    whose = "your" if who == YOURS else "their"
    return (f"{percent(referral.reward_rate_bp / 100)} of {whose} first order for each of you, up to {referral.reward_limit:,}g, "
            "also if an advertiser books it")


async def reward_config(db: AsyncSession, *, lock: bool = False) -> ReferralRewardConfig:
    query = select(ReferralRewardConfig)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    return (await db.scalars(query)).one()


async def current_reward(db: AsyncSession) -> str | None:
    """What a code gives now, or None while the reward is off."""
    config = await reward_config(db)
    return reward_text(config.rate_bp, config.max_gold) if config.is_active else None


# ------------------------------------------------------------------------------------------ using a code


async def has_ordered(db: AsyncSession, user: User) -> bool:
    """Then no new code is taken, of an affiliate or of a friend."""
    return bool(await db.scalar(select(Order.id).where(Order.customer_id == user.id).limit(1)))


async def _why_no_code(db: AsyncSession, user: User) -> str | None:
    """Why this customer cannot use the code of any friend."""
    if await db.scalar(select(Referral.id).where(Referral.referred_id == user.id)):
        return "You already used the code of a friend"
    if await has_ordered(db, user):
        return _too_late("a friend")
    if not (await reward_config(db)).is_active:
        return f"{NO_REWARD}, so the code of a friend cannot be used"
    return None


async def _affiliate_of(db: AsyncSession, code: str) -> Affiliate | None:
    affiliate = await marketing_service.get_affiliate_by_code(db, code.strip())
    return affiliate if affiliate and affiliate.is_active else None


async def _friend_of(db: AsyncSession, user: User, code: str) -> User:
    """Whose code it is, if this customer can use it. Raises HTTPException with the reason if not."""
    refuse_suspended(user)
    friend = await db.scalar(select(User).where(User.referral_code == code.strip().upper()))
    if friend and friend.id == user.id:
        raise HTTPException(400, OWN_CODE)
    if not friend or friend.is_banned:
        if not await _affiliate_of(db, code):
            raise HTTPException(400, NOT_VALID)
        raise HTTPException(400, _too_late("an affiliate") if await has_ordered(db, user) else OF_AN_AFFILIATE)
    if reason := await _why_no_code(db, user):
        raise HTTPException(400, reason)
    return friend


async def use_friend_code(db: AsyncSession, user: User, code: str) -> Referral:
    """Keep who brought this customer, and what the two are promised today."""
    # Locked: of two codes at once, the second one is refused. key_share: see settle_cancellation.
    await db.scalar(select(User.id).where(User.id == user.id).with_for_update(key_share=True))
    friend, config = await _friend_of(db, user, code), await reward_config(db)
    referral = Referral(
        referrer_id=friend.id, referred_id=user.id, referral_code=friend.referral_code,
        reward_rate_bp=config.rate_bp, reward_limit=config.max_gold,
    )
    db.add(referral)
    user.referred_by_code = friend.referral_code
    await db.flush()
    return referral


@dataclass(frozen=True)
class Code:
    """What somebody wrote in the order window, which takes the codes of the affiliates and of the friends."""
    text: str
    affiliate: Affiliate | None  # None: it is of a friend
    is_new: bool = True  # they had not come with it before (bring_code)


async def _came_with(db: AsyncSession, user: User) -> UUID | None:
    return await db.scalar(select(AffiliateReferral.affiliate_id).where(AffiliateReferral.referred_user_id == user.id))


async def read_code(db: AsyncSession, user: User, text: str) -> Code:
    """Whose code it is. One code gives one reward. Raises HTTPException with the reason if this customer cannot use it."""
    affiliate = await _affiliate_of(db, text)
    if not affiliate:
        await _friend_of(db, user, text)
        return Code(text, None)
    if affiliate.user_id == user.id:
        raise HTTPException(400, OWN_CODE)
    is_late = await has_ordered(db, user)  # first: another order of theirs saves its code with it, and can do it between the two questions
    came_with = await _came_with(db, user)
    if came_with not in (None, affiliate.id):  # the same one again is fine: the page keeps the code of a link
        raise HTTPException(400, "You already came with the code of another affiliate")
    if came_with is None and is_late:
        raise HTTPException(400, _too_late("an affiliate"))
    return Code(text, affiliate)


async def bring_code(db: AsyncSession, user: User, code: Code | None, source: str | None) -> Code | None:
    """The code of an affiliate is kept with the order that brings it, and before its balances: an affiliate is locked before the people.
    Whoever came with it already keeps it, also if another order of theirs has saved it at this moment."""
    if not code or not code.affiliate:
        return code
    referral = await marketing_service.track_referral(db, affiliate_code=code.text, referred_user_id=user.id, source=source)
    return replace(code, is_new=referral is not None or await _came_with(db, user) != code.affiliate.id)


async def keep_code(db: AsyncSession, user: User, code: Code | None) -> None:
    """The code that comes with an order, before that order is saved. The one of an affiliate is kept already (bring_code): here it is
    only looked at again. The caller has locked the customer (refuse_more_unpaid), so another order of theirs that came at once is seen."""
    if code and not code.affiliate:
        await use_friend_code(db, user, code.text)
    elif code and code.is_new and await has_ordered(db, user):
        raise HTTPException(400, _too_late("an affiliate"))


async def what_it_gives(db: AsyncSession, code: Code) -> str:
    if code.affiliate:
        return "The code of an affiliate. You pay the same with it"
    config = await reward_config(db)
    return f"The code of a friend: {reward_text(config.rate_bp, config.max_gold, YOURS)}"


async def track_code(db: AsyncSession, user: User, text: str, source: str | None) -> None:
    """The code of a link, once whoever opened it signs in."""
    code = await bring_code(db, user, await read_code(db, user, text), source)
    await db.scalar(select(User.id).where(User.id == user.id).with_for_update(key_share=True))  # keep_code asks for it
    await keep_code(db, user, code)
    await db.commit()


# ------------------------------------------------------------------------------------------ reading it


async def referral_info(db: AsyncSession, user: User) -> dict:
    """What /referral and the page of the customer show."""
    refuse_suspended(user)
    if not user.referral_code:
        user.referral_code = generate_referral_code()
        await db.flush()
    brought = (await db.scalars(
        select(Referral).options(selectinload(Referral.referred)).where(Referral.referrer_id == user.id)
        .order_by(Referral.created_at.desc())
    )).all()
    used = await db.scalar(select(Referral).where(Referral.referred_id == user.id))
    # Of the gold that they wrote down themselves they have nothing, and of a part that another admin wrote they do
    got = {one.id: max(0, one.reward_amount - one.reward_not_given) if one.reward_not_given and await _said_it_was_paid(db, one)
           else one.reward_amount for one in brought}
    reward = await current_reward(db)
    how = HOW_IT_WORKS
    if any(one.any_order and not one.reward_claimed for one in (*brought, used) if one):
        how += f" {OLD_CODES}"
    return {
        "referral_code": user.referral_code,
        # The web keeps the code of ?ref= until they sign in or order (useReferral.ts). While it is off, nobody can use it.
        "link": f"{get_settings().frontend_url.rstrip('/')}/?ref={user.referral_code}" if reward else None,
        "reward": reward,
        "how_it_works": how if reward else f"{NO_REWARD}. Whoever used a code before still gets what they were promised.",
        "total_referrals": len(brought),
        "total_reward": sum(got.values()),
        "referrals": [{
            "username": one.referred.discord_username, "joined_at": one.created_at,
            "promise": promise_text(one), "claimed": one.reward_claimed, "reward": got[one.id],
        } for one in brought],
        "used": {
            "promise": promise_text(used, YOURS), "claimed": used.reward_claimed, "reward": used.reward_amount,
        } if used else None,
        "can_use_code": await _why_no_code(db, user) is None,
    }


# ------------------------------------------------------------------------------------------ paying it


async def _said_it_was_paid(db: AsyncSession, referral: Referral) -> bool:
    """Did the friend who gave the code write down the gold of the order that gives its reward? Then only the other one gets it."""
    return bool(await said_that_it_was_paid(db, referral.reward_order_id, await db.get(User, referral.referrer_id)))


async def pay_reward(db: AsyncSession, order: Order) -> int:
    """An order was completed, or paid after it: if it is the first one that somebody who used a code makes, the two get their
    gold. Not the one who brought the other, if they wrote down the gold of that order. An order whose gold all went back is not that first one.

    Returns what each one gets now. It can be called again: an admin can write down a payment once the order is completed,
    and it adds what is missing. The referral is locked first, so two orders of the same friend that end at once wait for each
    other here, and then the two people in the order of their ids (_lock_accounts, in state_machine.py).
    """
    if order.status != OrderStatus.COMPLETED or await all_its_gold_went_back(db, order):
        return 0  # with nothing to give a part of, the code waits for their next order
    referral = await db.scalar(
        select(Referral).where(Referral.referred_id == order.customer_id).with_for_update()
        .execution_options(populate_existing=True)
    )
    if not referral or referral.reward_claimed and referral.reward_order_id != order.id:
        return 0
    if order.by_advertiser and not referral.any_order:
        return 0  # the advertiser is paid for the customer, and the code waits for the first order that they make
    # What they sent for it: an admin can note more gold than it costs.
    paid = min(order.gold_paid or 0, order.total_gold)
    gold = max(0, min(paid * referral.reward_rate_bp // 10_000, referral.reward_limit) - referral.reward_amount)
    referral.reward_claimed, referral.reward_order_id = True, order.id
    if gold:
        referral.reward_amount += gold
        # key_share: see settle_cancellation.
        people = (await db.scalars(
            select(User).where(User.id.in_((referral.referrer_id, referral.referred_id)), User.deleted_at.is_(None)).order_by(User.id)
            .with_for_update(key_share=True).execution_options(populate_existing=True)
        )).all()
        if await _said_it_was_paid(db, referral):
            people = [one for one in people if one.id != referral.referrer_id]
        referral.reward_not_given += gold * (2 - len(people))
        for person in people:
            person.loyalty_balance = (person.loyalty_balance or 0) + gold
            await log_audit_event(
                db, AuditAction.REFERRAL_REWARD_PAID, user_name="System", resource_type="user", resource_id=str(person.id),
                resource_name=person.discord_username, details={
                    "gold": gold, "order": order.order_number, "rate_bp": referral.reward_rate_bp,
                    "limit": referral.reward_limit, "new_loyalty_balance": person.loyalty_balance,
                },
            )
    await db.flush()
    return gold


async def announce_reward(db: AsyncSession, order: Order, tasks: BackgroundTasks, given: int | None = None) -> None:
    """After the commit: the two hear it, on the web and in Discord, and their open pages read the balance again.

    `given` is what a payment that came after the order added. A notice that fails is only logged: the gold is theirs.
    """
    if given == 0:
        return
    number = order.order_number
    try:
        referral = await db.scalar(
            select(Referral).options(selectinload(Referral.referrer), selectinload(Referral.referred))
            .where(Referral.referred_id == order.customer_id, Referral.reward_order_id == order.id, Referral.reward_amount > 0)
        )
        if not referral:
            return
        gold = f"{given or referral.reward_amount:,}g"
        where = "It is in your milestone balance, which pays your next orders."
        alone = referral.referrer.deleted_at or await _said_it_was_paid(db, referral)
        too = "" if alone else ", and so did the friend who gave you their code"
        for person, message, theirs in (
            (referral.referred, f"You got {gold} for your order{too}. {where}", order),
            # Without the number: the order is not theirs.
            (referral.referrer, f"{referral.referred.discord_username} completed an order, and you got {gold} for bringing them. "
                                f"{where}", None),
        ):
            if person.deleted_at or person is referral.referrer and alone:
                continue
            await notify_person(db, person, NotificationType.REFERRAL_REWARD, f"You got {gold}", message, tasks, order=theirs)
            await manager.send_personal({"type": "balance_update", "data": {}}, str(person.id))
    except Exception:
        logger.warning("Could not tell the reward for a friend of %s", number, exc_info=True)
