"""/profile shows the tier that the backend uses: the same as the page of the customer, and not one of its own."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select, update

from app.models.marketing import CustomerLoyaltyTier, CustomerLoyaltyTierConfig
from app.models.order import OrderStatus
from app.models.user import User
from tests.test_friend_reward import account, bought, web  # noqa: F401  fixtures
from tests.test_rates_and_rewards import saved  # noqa: F401  the tiers as the migrations save them

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.fixture
def profile(bot_client):
    async def read(discord_id: str) -> dict:
        answer = await bot_client.get(f"/bot/users/{discord_id}/profile")
        assert answer.status_code == 200, answer.text
        return answer.json()
    return read


@pytest.mark.parametrize("completed, tier, discount, left", [
    (0, "Bronze", 0, 5), (4, "Bronze", 0, 1), (5, "Silver", 3, 10), (14, "Silver", 3, 1), (50, "Diamond", 12, None),
])
async def test_it_is_the_tier_of_the_page_of_the_customer(
    completed, tier, discount, left, profile, account, bought, web, saved,  # noqa: F811
):
    """A few expensive orders gave the highest tier in Discord and none on the web."""
    who = await account("Regular")
    for _ in range(completed):
        await bought(who, 9_000_000, status=OrderStatus.COMPLETED)
    await bought(who, 9_000_000, status=OrderStatus.CANCELLED)

    shown = await profile(who.discord_id)

    page = (await web(who, "GET", "/customer/tier")).json()
    assert (shown["tier"], shown["discount"], shown["orders_left"]) == (tier, discount, left)
    assert (shown["tier"], shown["color"], shown["discount"], shown["next_tier"], shown["progress"]) == (
        page["current_tier_display"], page["current_color"], page["current_discount"], page["next_tier_display"],
        page["orders_progress_pct"],
    )
    stats = (await web(who, "GET", "/customer/stats")).json()
    assert (shown["total_orders"], shown["completed_orders"], shown["total_gold_spent"]) == (
        stats["total_orders"], stats["completed_orders"], stats["total_gold_spent"],
    ) == (completed + 1, completed, completed * 9_000_000)


async def test_it_reads_what_the_owner_changed(profile, account, bought, db_session, saved):  # noqa: F811
    who = await account("Regular")
    await bought(who, status=OrderStatus.COMPLETED)
    await db_session.execute(update(CustomerLoyaltyTierConfig).where(
        CustomerLoyaltyTierConfig.tier_level == CustomerLoyaltyTier.SILVER,
    ).values(display_name="Moon", discount_percentage=4, min_completed_orders=3))
    await db_session.commit()

    shown = await profile(who.discord_id)
    assert (shown["tier"], shown["next_tier"], shown["orders_left"]) == ("Bronze", "Moon", 2)

    # A tier that an admin gave stays, whatever the orders say.
    await db_session.execute(update(User).where(User.id == who.id).values(customer_loyalty_tier=CustomerLoyaltyTier.SILVER))
    await db_session.commit()
    shown = await profile(who.discord_id)
    assert (shown["tier"], shown["discount"], shown["next_tier"], shown["orders_left"]) == ("Moon", 4, "Gold", 14)


async def test_somebody_without_an_account_reads_where_they_start(profile, db_session, saved):  # noqa: F811
    nobody = f"9{uuid.uuid4().int % 10**17:017d}"

    shown = await profile(nobody)

    assert (shown["tier"], shown["discount"], shown["total_orders"], shown["orders_left"]) == ("Bronze", 0, 0, 5)
    assert await db_session.scalar(select(User.id).where(User.discord_id == nobody)) is None
