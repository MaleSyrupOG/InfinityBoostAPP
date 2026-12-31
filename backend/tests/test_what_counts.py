"""Only the orders of 10,000g or more count to go up a tier, of a customer or of an advertiser, and for the milestones.

Covers:
- The price is what the order costs: the gold, and the balance that paid a part of it
- It is so wherever a tier or a milestone is given: when an order is completed, when they open their page, when an admin asks for it or
  changes a milestone, and in the figures of the admins
- An advertiser is compared with the orders that count, also for the part of them that is completed
- Whoever has a tier or a milestone keeps it, with its gold
- Everything else that counts orders goes on counting all of them
- The pages and Discord say which ones count
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from unittest.mock import patch

import pytest
from sqlalchemy import select, update

from app.models.marketing import AdvertiserTier, CustomerLoyaltyTier, CustomerMilestone, CustomerMilestoneAchievement
from app.models.order import OrderStatus
from app.models.user import User, UserRole
from app.routers.admin.milestones import _retroactive_milestone_award
from app.services import tier_service
from tests.test_discord_assign import FINISHERS, _finish
from tests.test_friend_reward import account, bought, web  # noqa: F401  fixtures
from tests.test_rates_and_rewards import saved  # noqa: F401  the tiers and the milestones as the migrations save them

pytestmark = pytest.mark.asyncio(loop_scope="session")

SAYS = "Orders of 10,000g or more count"
DONE = {"status": OrderStatus.COMPLETED}
PRICES = pytest.mark.parametrize("gold, paid_with, counts", [
    (10_000, {}, True), (9_999, {}, False), (0, {"loyalty_balance_used": 10_000}, True), (4_000, {"affiliate_balance_used": 6_000}, True),
    (4_000, {"affiliate_balance_used": 3_000, "loyalty_balance_used": 2_999}, False), (9_500, {"loyalty_discount_gold": 500}, False),
], ids=["just enough", "one less", "only balance", "a part with balance", "one less with balance", "less with a discount"])


@pytest.fixture
async def seller(account) -> User:  # noqa: F811
    return await account("Seller", role=UserRole.ADVERTISER, roles=["customer", "advertiser"])


@pytest.fixture
def tier_of(db_session):
    async def read(who: User) -> str:
        return await db_session.scalar(select(User.customer_loyalty_tier).where(User.id == who.id))
    return read


@pytest.fixture
def milestones_of(db_session):
    async def read(who: User) -> list[str]:
        return sorted(await db_session.scalars(
            select(CustomerMilestoneAchievement.milestone).where(CustomerMilestoneAchievement.user_id == who.id)))
    return read


# ------------------------------------------------------------------------------------------------------- a customer


@PRICES
async def test_what_an_order_costs_says_if_it_counts(gold, paid_with, counts, account, bought, web, saved):  # noqa: F811
    who = await account("Regular")
    for _ in range(4):
        await bought(who, 20_000, **DONE)
    await bought(who, gold, **paid_with, **DONE)

    page = (await web(who, "GET", "/customer/tier")).json()
    rewards = (await web(who, "GET", "/customer/milestones")).json()

    assert page["current_tier"] == ("silver" if counts else "bronze")
    assert page["orders_left"] == (10 if counts else 1)
    fifth = next(one for one in rewards["available_milestones"] if one["milestone"] == "fifth_order")
    assert (rewards["orders_that_count"], fifth["is_achieved"], fifth["orders_remaining"]) == (5 if counts else 4, counts, 0 if counts else 1)


@pytest.mark.parametrize("by", FINISHERS)
@pytest.mark.parametrize("gold, tier, reached", [
    (10_000, "silver", ["fifth_order", "first_order"]), (9_999, "bronze", ["first_order"]),
], ids=["it counts", "too small"])
async def test_an_order_that_is_completed_gives_them(
    gold, tier, reached, by, account, bought, admin_client, bot_client, tier_of, milestones_of, db_session, saved,  # noqa: F811
):
    who = await account("Regular")
    for _ in range(4):
        await bought(who, 20_000, **DONE)

    await _finish(by, await bought(who, gold), admin_client, bot_client)

    assert (await tier_of(who), await milestones_of(who)) == (tier, reached)
    assert await db_session.scalar(select(User.loyalty_balance).where(User.id == who.id)) == (500 if gold == 10_000 else 0)


async def test_an_admin_who_asks_for_it_and_one_who_changes_a_milestone_count_the_same(
    account, bought, admin_client, tier_of, milestones_of, db_session, saved,  # noqa: F811
):
    small, enough = await account("Small"), await account("Enough")
    for _ in range(5):
        await bought(small, 9_999, **DONE)
        await bought(enough, 10_000, **DONE)

    for who, tier in ((small, "bronze"), (enough, "silver")):
        asked = (await admin_client.post(f"/admin/loyalty-tiers/evaluate/{who.id}")).json()
        assert (asked["evaluated_tier"], await tier_of(who)) == (tier, tier)

    @asynccontextmanager
    async def this_session():
        yield db_session

    with patch("app.database.async_session", this_session):
        await _retroactive_milestone_award(CustomerMilestone.FIFTH_ORDER, 5, "bonus_gold", 500)
    assert (await milestones_of(small), await milestones_of(enough)) == ([], ["fifth_order"])


async def test_whoever_has_a_tier_or_a_milestone_keeps_it(account, bought, web, admin_client, bot_client, tier_of, milestones_of, db_session, saved):  # noqa: F811
    """They got them with orders that would not count now."""
    who = await account("Old", customer_loyalty_tier=CustomerLoyaltyTier.GOLD, loyalty_balance=500)
    for _ in range(15):
        await bought(who, 5_000, **DONE)
    db_session.add(CustomerMilestoneAchievement(
        user_id=who.id, milestone=CustomerMilestone.FIFTH_ORDER, reward_type="bonus_gold", reward_value=500, reward_applied=True,
    ))
    await db_session.commit()

    await _finish("web", await bought(who, 5_000), admin_client, bot_client)
    page = (await web(who, "GET", "/customer/tier")).json()
    rewards = (await web(who, "GET", "/customer/milestones")).json()

    assert (page["current_tier"], page["orders_left"], page["orders_progress_pct"]) == ("gold", 30, 0)
    assert [one["milestone"] for one in rewards["achievements"]] == ["fifth_order"]
    assert (await tier_of(who), await milestones_of(who)) == ("gold", ["fifth_order"])
    assert await db_session.scalar(select(User.loyalty_balance).where(User.id == who.id)) == 500


async def test_everything_else_counts_all_of_them(account, bought, web, bot_client, admin_client, saved):  # noqa: F811
    """What somebody ordered, on their page and in Discord, and the figures of the admins, whose tier is the one that the customer has."""
    who = await account("Regular")
    for gold in (9_000,) * 5 + (20_000,):
        await bought(who, gold, **DONE)

    page = (await web(who, "GET", "/customer/tier")).json()
    profile = (await bot_client.get(f"/bot/users/{who.discord_id}/profile")).json()
    figures = (await admin_client.get("/analytics/customers")).json()

    for shown in (page, profile):
        assert (shown["total_orders"], shown["completed_orders"], shown["total_gold_spent"], shown["orders_left"]) == (6, 6, 65_000, 4)
        assert shown["orders_that_count"] == 1  # with the ones that are left, they are the 5 of the next tier
    top, = figures["top_customers"]
    assert (top["order_count"], top["total_gold_spent"], top["tier"]) == (6, 65_000, "bronze")
    assert {one["tier"]: one["customers"] for one in figures["tiers"]}["bronze"] == 1


# ----------------------------------------------------------------------------------------------------- an advertiser


@PRICES
async def test_an_advertiser_goes_up_with_the_orders_that_count(
    gold, paid_with, counts, account, seller, bought, admin_client, bot_client, db_session,  # noqa: F811
):
    buyer = await account("Buyer")
    for _ in range(9):
        await bought(buyer, 20_000, advertiser_id=seller.id, **DONE)

    await _finish("web", await bought(buyer, gold, advertiser_id=seller.id, **paid_with), admin_client, bot_client)

    assert await db_session.scalar(select(User.advertiser_tier).where(User.id == seller.id)) == ("silver" if counts else "bronze")


async def test_a_small_order_is_not_in_the_completion_rate_either(account, seller, bought, web, db_session):  # noqa: F811
    """Ten that count, all of them completed. The small ones neither help nor take anything away, however they end."""
    buyer = await account("Buyer")
    for _ in range(10):
        await bought(buyer, 10_000, advertiser_id=seller.id, **DONE)
    for status in (OrderStatus.CANCELLED,) * 9 + (OrderStatus.COMPLETED,) * 3:
        await bought(buyer, 9_999, advertiser_id=seller.id, status=status)

    page = (await web(seller, "GET", "/advertiser/tier")).json()
    listed = (await web(seller, "GET", "/advertiser/orders")).json()

    assert (page["orders_30d"], page["completion_rate"], page["orders_progress_pct"]) == (10, 1.0, 100)
    assert await tier_service.evaluate_advertiser(db_session, seller.id) == AdvertiserTier.SILVER
    assert listed["total"] == 22


async def test_an_advertiser_keeps_the_tier_that_they_have(account, seller, bought, admin_client, bot_client, db_session):  # noqa: F811
    await db_session.execute(update(User).where(User.id == seller.id).values(advertiser_tier=AdvertiserTier.GOLD))
    await db_session.commit()

    await _finish("web", await bought(await account("Buyer"), 5_000, advertiser_id=seller.id), admin_client, bot_client)
    asked = (await admin_client.post(f"/admin/tiers/evaluate/{seller.id}")).json()

    assert (asked["current_tier"], asked["evaluated_tier"], asked["changed"]) == ("gold", "bronze", False)
    assert await db_session.scalar(select(User.advertiser_tier).where(User.id == seller.id)) == "gold"


# --------------------------------------------------------------------------------------------------- what they read


async def test_the_pages_and_discord_say_which_ones_count(account, seller, client, bot_client, saved):  # noqa: F811
    assert f"Orders of {tier_service.SMALLEST_THAT_COUNTS:,}g or more count" == tier_service.WHAT_COUNTS == SAYS
    who = await account("Regular")

    assert (await client.get("/config")).json()["what_counts"] == SAYS
    assert (await bot_client.get(f"/bot/users/{who.discord_id}/profile")).json()["what_counts"] == SAYS
    assert (await bot_client.get(f"/bot/advertiser/earnings/{seller.discord_id}")).json()["next_tier"]["what_counts"] == SAYS
