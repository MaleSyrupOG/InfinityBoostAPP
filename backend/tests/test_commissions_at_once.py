"""The commission of an affiliate, added and taken away at the same time, with two real connections.

Covers:
- Two orders of the people that they brought end at once, and one ends while a dispute takes back the commission of another
- The commission of one order is taken back once, also if two admins resolve its disputes at the same moment
"""

from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import delete, select

from app.models.marketing import Affiliate, AffiliateEarning, AffiliateReferral
from app.models.order import Order
from app.services.marketing_service import marketing_service
from tests.test_friend_reward import _waits, together  # noqa: F401  a fixture

pytestmark = pytest.mark.asyncio(loop_scope="session")

GOLD, COMMISSION = 100_000, 5_000  # of an affiliate who has just begun


@pytest.fixture
async def brought(session_factory, together):  # noqa: F811
    """An affiliate, two customers that they brought, and an order of each one that has just been completed."""
    boss = await together.person("Boss")
    people = [await together.person(name) for name in ("Leo", "Eva")]
    orders = [await together.order(one) for one in people]
    affiliate = Affiliate(id=uuid.uuid4(), user_id=boss.id, referral_code=f"AT{uuid.uuid4().hex[:8].upper()}", is_active=True)
    async with session_factory() as session:
        session.add(affiliate)
        await session.flush()
        session.add_all(AffiliateReferral(affiliate_id=affiliate.id, referred_user_id=one.id, referral_code_used="AT") for one in people)
        await session.commit()

    async def account() -> tuple[int, int, int]:
        async with session_factory() as session:
            now = await session.get(Affiliate, affiliate.id)
            return now.available_balance, now.total_earnings, now.successful_referrals

    async def add(session, number: int) -> None:
        assert await marketing_service.process_affiliate_commission(session, orders[number].id, people[number].id, GOLD)

    async def take_back(session, number: int) -> bool:
        return await marketing_service.reverse_affiliate_commission(session, orders[number].id)

    async def give_again(session, number: int) -> bool:
        return await marketing_service.give_commission_again(session, orders[number])

    async def owes() -> int:
        async with session_factory() as session:
            return (await session.get(Affiliate, affiliate.id)).owes

    async def hold(session) -> None:
        """What a session read before: without the lock it would save on top of it."""
        await session.get(Affiliate, affiliate.id)

    yield SimpleNamespace(id=affiliate.id, account=account, add=add, take_back=take_back, give_again=give_again, owes=owes, hold=hold)
    async with session_factory() as session:
        for model in (AffiliateEarning, AffiliateReferral):
            await session.execute(delete(model).where(model.affiliate_id == affiliate.id))
        await session.execute(delete(Affiliate).where(Affiliate.id == affiliate.id))
        await session.commit()


async def _at_once(session_factory, first, second, hold) -> list:
    """The second one starts when the first one has done its part and has not saved it yet: it waits, and then goes on."""
    async with session_factory() as one, session_factory() as other:
        await hold(other)
        done = [await first(one)]
        late = asyncio.create_task(second(other))
        assert await _waits(late)
        await one.commit()
        done.append(await asyncio.wait_for(late, timeout=10))
        await other.commit()
    return done


async def test_two_orders_that_end_at_once_give_the_two_commissions(session_factory, brought):
    await _at_once(session_factory, lambda s: brought.add(s, 0), lambda s: brought.add(s, 1), brought.hold)

    assert await brought.account() == (2 * COMMISSION, 2 * COMMISSION, 2)


@pytest.mark.parametrize("added_first", [True, False])
async def test_one_is_added_while_another_is_taken_back(added_first, session_factory, brought):
    async with session_factory() as before:
        await brought.add(before, 0)
        await before.commit()
    both = [lambda s: brought.add(s, 1), lambda s: brought.take_back(s, 0)]

    await _at_once(session_factory, *(both if added_first else both[::-1]), brought.hold)

    assert await brought.account() == (COMMISSION, COMMISSION, 1)


async def test_a_commission_is_taken_back_once(session_factory, brought):
    """Two disputes about the same order that end in a full refund at once: the other commission of the affiliate stays."""
    async with session_factory() as before:
        await brought.add(before, 0)
        await brought.add(before, 1)
        await before.commit()

    done = await _at_once(session_factory, *(lambda s: brought.take_back(s, 0),) * 2, brought.hold)

    assert done == [True, False]
    assert await brought.account() == (COMMISSION, COMMISSION, 1)
    async with session_factory() as session:
        assert sorted(await session.scalars(select(AffiliateEarning.status))) == ["cancelled", "pending"]
