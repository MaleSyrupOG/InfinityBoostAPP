"""The code of an affiliate is for before the first order of a customer, as the one of a friend.

Covers:
- Whoever has an order cannot put one: with their link, in the order window and in a seat of a raid run. They read it with the words of the
  code of a friend, also in Discord, which sends the others to the website
- An order that an advertiser booked for them counts, and one that was cancelled too, as for the code of a friend
- Whoever came with a code keeps it, and the page can send it again
- An order and a code that arrive at the same moment, and two orders with the same code
- The order window asks for a code only until their first order
"""

from __future__ import annotations

import asyncio
import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select, text

from app.models.marketing import Affiliate, AffiliateReferral
from app.models.order import Faction, Order, OrderStatus, Region
from app.models.user import User
from app.services.order_service import refuse_more_unpaid
from app.services.referral_service import bring_code, keep_code, read_code, track_code
from app.utils.code_generation import generate_payment_code
from tests.test_friend_reward import (  # noqa: F401  fixtures
    SIDES, _waits, account, affiliate, ana, bought, leo, order_with, together, use, web,
)
from tests.test_raid_prices import new_raid, raid  # noqa: F401  fixtures
from tests.test_raid_runs import form, schedule  # noqa: F401  fixtures
from tests.test_raid_seats import _second_waits, at, seat_of  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

LATE = "The code of an affiliate only works before your first order. One that an advertiser booked for you counts too"


async def _brings(db, who: User, code: str) -> None:
    """As an order does, before it is saved."""
    brought = await bring_code(db, who, await read_code(db, who, code), "order_checkout")
    await refuse_more_unpaid(db, who)
    await keep_code(db, who, brought)


@pytest.fixture
def came_with(db_session):
    async def look(who: User) -> list[uuid.UUID]:
        return list(await db_session.scalars(select(AffiliateReferral.affiliate_id).where(AffiliateReferral.referred_user_id == who.id)))
    return look


@pytest.mark.parametrize("before", ["theirs", "of an advertiser", "cancelled"])
async def test_whoever_has_an_order_cannot_put_one(before, leo, affiliate, bought, advertiser_user, web, order_with, came_with):  # noqa: F811
    await bought(leo, **{
        "theirs": {}, "of an advertiser": {"advertiser_id": advertiser_user.id, "advertiser_commission_rate_bp": 2000},
        "cancelled": {"status": OrderStatus.CANCELLED},
    }[before])

    answers = [
        await web(leo, "GET", "/customer/referral/check", params={"code": affiliate.referral_code}),
        await web(leo, "POST", "/marketing/affiliate/track-referral", json={"code": affiliate.referral_code, "source": "link"}),
        await order_with(leo, affiliate.referral_code),
    ]

    assert [(one.status_code, one.json()["detail"]) for one in answers] == [(400, LATE)] * 3
    assert await came_with(leo) == [] and affiliate.total_referrals == 0
    assert (await order_with(leo, None)).status_code == 200  # the order is not refused, only its code


async def test_nor_in_a_seat_of_a_raid_run(leo, affiliate, bought, schedule, seat_of, came_with):  # noqa: F811
    run = await schedule()
    await bought(leo)

    refused = await seat_of(leo, run, referral_code=affiliate.referral_code)

    assert (refused.status_code, refused.json()["detail"]) == (400, LATE)
    assert await came_with(leo) == []


@pytest.mark.parametrize("side", SIDES)
async def test_whoever_writes_it_as_the_one_of_a_friend_is_not_sent_to_be_refused(side, leo, affiliate, bought, use):  # noqa: F811
    assert (await use(side, leo, affiliate.referral_code)).json()["detail"].startswith("This is the code of an affiliate, not of a friend")
    await bought(leo)

    refused = await use(side, leo, affiliate.referral_code)

    assert (refused.status_code, refused.json()["detail"]) == (400, LATE)


async def test_whoever_came_with_one_keeps_it(leo, affiliate, bought, web, order_with, came_with, db_session):  # noqa: F811
    """The page keeps the code of a link for a month, so their next orders bring it too."""
    tracked = await web(leo, "POST", "/marketing/affiliate/track-referral", json={"code": affiliate.referral_code, "source": "link"})
    assert tracked.status_code == 200, tracked.text
    await bought(leo)

    looked = await web(leo, "GET", "/customer/referral/check", params={"code": affiliate.referral_code})
    again = await web(leo, "POST", "/marketing/affiliate/track-referral", json={"code": affiliate.referral_code, "source": "link"})
    ordered = await order_with(leo, affiliate.referral_code)

    assert [one.status_code for one in (looked, again, ordered)] == [200, 200, 200]
    assert await came_with(leo) == [affiliate.id]
    assert await db_session.scalar(select(Affiliate.total_referrals).where(Affiliate.id == affiliate.id)) == 1


@pytest.mark.parametrize("where", ["with a link", "in another order"])
async def test_of_an_order_and_a_code_at_once_the_code_is_late(where, session_factory, together):  # noqa: F811
    brings, leo = await together.person("Brings"), await together.person("Leo")
    async with session_factory() as db:
        db.add(theirs := Affiliate(user_id=brings.id, referral_code=uuid.uuid4().hex[:10].upper(), is_active=True))
        await db.commit()

    async def puts_it(db) -> None:
        who = await db.get(User, leo.id)
        if where == "with a link":
            await track_code(db, who, theirs.referral_code, "link")
            return
        await _brings(db, who, theirs.referral_code)

    try:
        async with session_factory() as first, session_factory() as second:
            await refuse_more_unpaid(first, await first.get(User, leo.id))  # as whoever makes an order does
            late = asyncio.create_task(puts_it(second))
            assert await _waits(late)
            await together.order(leo, OrderStatus.PENDING)
            await first.commit()
            with pytest.raises(HTTPException) as refused:
                await asyncio.wait_for(late, timeout=10)
        assert (refused.value.status_code, refused.value.detail) == (400, LATE)
        async with session_factory() as db:
            assert await db.scalar(select(func.count(AffiliateReferral.id)).where(AffiliateReferral.referred_user_id == leo.id)) == 0
            assert (await db.get(Affiliate, theirs.id)).total_referrals == 0
    finally:
        async with session_factory() as db:
            await db.execute(text("DELETE FROM affiliate_referrals WHERE affiliate_id = :one"), {"one": theirs.id})
            await db.execute(text("DELETE FROM affiliates WHERE id = :one"), {"one": theirs.id})
            await db.commit()


async def test_of_two_orders_at_once_with_the_same_code_both_go_on(session_factory, together):  # noqa: F811
    """They came with it already, as if the second one had come a moment later. It was refused."""
    brings, leo = await together.person("Brings"), await together.person("Leo")
    async with session_factory() as db:
        db.add(theirs := Affiliate(user_id=brings.id, referral_code=uuid.uuid4().hex[:10].upper(), is_active=True))
        await db.commit()

    async def orders(db) -> None:
        await _brings(db, who := await db.get(User, leo.id), theirs.referral_code)
        db.add(Order(
            order_number=f"WOW-T{uuid.uuid4().hex[:7].upper()}", customer_id=who.id, total_gold=100_000, character_name="Friendly",
            character_realm="Silvermoon", faction=Faction.HORDE, region=Region.EU, verification_code=generate_payment_code(),
        ))
        await db.flush()

    try:
        assert await _second_waits(session_factory, orders, orders) is None
        async with session_factory() as db:
            assert await db.scalar(select(func.count(Order.id)).where(Order.customer_id == leo.id)) == 2
            assert list(await db.scalars(select(AffiliateReferral.affiliate_id).where(AffiliateReferral.referred_user_id == leo.id))) == [theirs.id]
            assert (await db.get(Affiliate, theirs.id)).total_referrals == 1
    finally:
        async with session_factory() as db:
            await db.execute(text("DELETE FROM affiliate_referrals WHERE affiliate_id = :one"), {"one": theirs.id})
            await db.execute(text("DELETE FROM affiliates WHERE id = :one"), {"one": theirs.id})
            await db.commit()


async def test_the_order_window_asks_for_one_until_their_first_order(leo, bought, web):  # noqa: F811
    seen = [(await web(leo, "GET", "/customer/discount-preview")).json()["takes_code"]]
    await bought(leo, status=OrderStatus.CANCELLED)
    seen.append((await web(leo, "GET", "/customer/discount-preview")).json()["takes_code"])

    assert seen == [True, False]
