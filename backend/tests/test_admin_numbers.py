"""The numbers of Revenue & Trends, and the ones of Discord that are the same.

Covers:
- A customer is who completed an order: their gold, how many they have, their average and the ones who came back count only those
- Their tier is the one that their own page says
- Whether they come back has one answer, by the month of their first order, and no percentage of a few
- The gold of a category is the one of the orders next to it, and all the categories add up to the revenue
- The completion rate is one, on the web and in Discord, and nobody has one before an order ends
- With nothing before, nothing is compared
- The hours, the days and the months are the ones of whoever looks
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.models.advertiser_application import AdvertiserApplication
from app.models.booster_application import BoosterApplication
from app.models.marketing import CustomerLoyaltyTier
from app.models.order import OrderStatus
from app.models.service import Service, ServiceCategory
from tests.test_customer_loyalty import seed_loyalty_tier_configs  # noqa: F401  fixtures, this one and the next ones
from tests.test_friend_reward import account, bought, web  # noqa: F401
from tests.test_payment_deadline import _now
from tests.test_team_invitations import _ok

pytestmark = pytest.mark.asyncio(loop_scope="session")

EAST = "Etc/GMT-14"  # fourteen hours before UTC says it, all the year: the name is the other way round


@pytest.fixture
def completed(bought):  # noqa: F811
    """An order that somebody made `ago`, and that ended then."""
    async def add(who, gold: int = 100_000, ago: timedelta = timedelta(hours=1), **values):
        at = _now() - ago
        return await bought(who, gold, **{"status": OrderStatus.COMPLETED, "created_at": at, "completed_at": at, **values})
    return add


@pytest.fixture
def cancelled(completed):
    async def add(who, **values):
        return await completed(who, status=OrderStatus.CANCELLED, completed_at=None, **values)
    return add


# ------------------------------------------------------------------------------------------------- the customers


async def test_a_customer_is_who_completed_an_order(admin_client, account, completed, cancelled, bought):  # noqa: F811
    """Whoever completed 4 and cancelled 20 was of the ones with most orders, with a sixth of what they spend in each."""
    zoe, eva, max_ = [await account(name) for name in ("Zoë", "Eva", "Max")]
    for days in (30, 20, 10, 0):
        await completed(zoe, 50_000, timedelta(days=days, hours=1))
    for _ in range(20):
        await cancelled(zoe, gold=50_000)
    await cancelled(eva)
    await bought(max_)  # it is being played

    said = await _ok(admin_client.get("/analytics/customers"))

    assert [(one["total_gold_spent"], one["order_count"], one["avg_order_value"]) for one in said["top_customers"]] == [(200_000, 4, 50_000)]
    assert (said["customers"], said["average_gold"], said["average_orders"], said["average_days_between"]) == (1, 200_000, 4, 10)
    first, last = [(_now() - timedelta(days=days, hours=1)).date().isoformat() for days in (30, 0)]
    assert (said["top_customers"][0]["first_order"], said["top_customers"][0]["last_order"]) == (first, last)


async def test_without_customers_there_are_no_zeros_to_believe(admin_client, account, cancelled):  # noqa: F811
    await cancelled(await account("Eva"))

    said = await _ok(admin_client.get("/analytics/customers"))

    assert (said["customers"], said["average_days_between"], said["months"], said["top_customers"]) == (0, None, [], [])


async def test_who_cancelled_and_ordered_again_has_not_come_back(admin_client, account, completed, cancelled):  # noqa: F811
    people = [await account(f"Somebody {n}") for n in range(10)]
    for who in people:
        await cancelled(who)
        await completed(who)
    for who in people[:4]:
        await completed(who)

    said = await _ok(admin_client.get("/analytics/customers"))

    month = (_now() - timedelta(hours=1)).strftime("%Y-%m")
    assert said["months"] == [{"month": month, "customers": 10, "came_back": 4, "percent": 40.0}]


@pytest.mark.parametrize("many, back, percent", [(9, 9, None), (9, 0, None), (10, 0, 0.0), (10, 10, 100.0)])
async def test_of_a_few_customers_there_is_no_percentage(many, back, percent, admin_client, account, completed):  # noqa: F811
    for n in range(many):
        who = await account(f"Somebody {n}")
        for _ in range(2 if n < back else 1):
            await completed(who)

    month, = (await _ok(admin_client.get("/analytics/customers")))["months"]

    assert (month["customers"], month["came_back"], month["percent"]) == (many, back, percent)


async def test_the_month_is_the_one_of_their_first_order_for_whoever_looks(admin_client, account, completed):  # noqa: F811
    """Twelve hours before the month begins in UTC, it has begun in the East."""
    this_month = _now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    evening = this_month - timedelta(hours=12)
    late, old = [await account(name) for name in ("Late", "Old")]
    await completed(late, created_at=evening, completed_at=this_month + timedelta(seconds=1))  # the day that it ended does not move it
    await completed(old, created_at=this_month - timedelta(days=200))
    await completed(old)

    here, there = [await _ok(admin_client.get("/analytics/customers", params=asked)) for asked in ({}, {"time_zone": EAST})]

    assert [(one["month"], one["customers"]) for one in here["months"]] == [(evening.strftime("%Y-%m"), 1)]
    assert [(one["month"], one["customers"]) for one in there["months"]] == [(this_month.strftime("%Y-%m"), 1)]
    assert here["customers"] == there["customers"] == 2
    said = {one["name"]: one["first_order"] for one in there["top_customers"]}
    assert said["Late"] == this_month.date().isoformat()


async def test_only_the_last_six_months_come_and_the_newest_goes_first(admin_client, account, completed):  # noqa: F811
    now = _now()
    months = [divmod(now.year * 12 + now.month - 1 - ago, 12) for ago in range(7)]  # this one, and the six of before
    for ago in (3, 6, 0, 5):
        year, month = months[ago]
        await completed(await account(f"Somebody {ago}"), created_at=now.replace(year=year, month=month + 1, day=1, hour=0, minute=0))

    said = await _ok(admin_client.get("/analytics/customers"))

    assert [one["month"] for one in said["months"]] == [f"{year}-{month + 1:02d}" for year, month in (months[ago] for ago in (0, 3, 5))]
    assert said["customers"] == 4


async def test_the_tier_is_the_one_that_their_page_says(  # noqa: F811
    admin_client, account, completed, web, seed_loyalty_tier_configs,  # noqa: F811
):
    """Neither the one of their orders of a few days, nor a name that nobody else has: whoever had 11 orders was "VIP" here and Bronze there."""
    gift = await account("Given", customer_loyalty_tier=CustomerLoyaltyTier.DIAMOND)  # an admin gave it
    behind = await account("Behind")  # nobody gave it yet, and their page does
    new = await account("New one")
    await completed(gift)
    for _ in range(12):
        await completed(behind, 10_000)
    await completed(new, 10)

    said = await _ok(admin_client.get("/analytics/customers"))

    here = {one["name"]: (one["tier"], one["tier_name"]) for one in said["top_customers"]}
    for who, name in ((gift, "Given"), (behind, "Behind"), (new, "New one")):
        theirs = await _ok(web(who, "GET", "/customer/tier"))
        assert here[name] == (theirs["current_tier"], theirs["current_tier_display"]), name
    assert here["Given"][0] == "diamond" and here["Behind"][0] != "bronze" == here["New one"][0]
    assert sum(one["customers"] for one in said["tiers"]) == 3
    assert [one["tier"] for one in said["tiers"]] == ["bronze", "silver", "gold", "platinum", "diamond"]


async def test_the_list_of_the_first_fifty_says_how_many_there_are(admin_client, account, completed):  # noqa: F811
    for n in range(51):
        await completed(await account(f"Somebody {n}"), 1000 + n)

    said = await _ok(admin_client.get("/analytics/customers"))

    assert (said["customers"], len(said["top_customers"]), said["top_customers"][0]["total_gold_spent"]) == (51, 50, 1050)


@pytest.mark.parametrize("path", ["/analytics/retention", "/analytics/customer-ltv"])
async def test_the_other_answers_to_whether_they_come_back_are_gone(path, admin_client):
    assert (await admin_client.get(path)).status_code == 404


# ------------------------------------------------------------------------------------------------ what is ordered


async def test_a_category_counts_the_orders_whose_gold_it_adds(admin_client, account, completed, cancelled, bought, db_session):  # noqa: F811
    """It said 24 orders next to the gold of 4. An order that was made before these days and ended in them is in the revenue, so it is here."""
    pvp = Service(name="Arena 2v2", category=ServiceCategory.PVP, description="Ten wins", price_eu=1, price_us=1)
    db_session.add(pvp)
    await db_session.commit()
    zoe = await account("Zoë")
    await completed(zoe, 100_000)
    await completed(zoe, 40_000, created_at=_now() - timedelta(days=60))
    await completed(zoe, 25_000, service_id=pvp.id)
    await completed(zoe, 7_000, timedelta(days=60))
    for _ in range(3):
        await cancelled(zoe)
    await bought(zoe)

    said = await _ok(admin_client.get("/analytics/services", params={"days": 30}))
    revenue = await _ok(admin_client.get("/analytics/revenue", params={"days": 30}))

    assert said["by_category"] == [
        {"category": "MYTHIC_PLUS", "orders": 2, "revenue": 140_000}, {"category": "PVP", "orders": 1, "revenue": 25_000},
    ]
    assert [(one["name"], one["completed_orders"], one["total_revenue"]) for one in said["services"]] == [
        ("Mythic+ 10 Carry", 2, 140_000), ("Arena 2v2", 1, 25_000),
    ]
    assert (sum(one["orders"] for one in said["by_category"]), sum(one["revenue"] for one in said["by_category"])) == (
        revenue["total_orders"], revenue["total_revenue"])


async def test_the_completion_rate_is_the_same_in_discord(admin_client, bot_client, account, completed, cancelled, bought):  # noqa: F811
    """The web divided by the orders that ended and Discord by all of them: with some that go on, they said two things."""
    async def both() -> tuple:
        web_says = await _ok(admin_client.get("/analytics/orders", params={"days": 30}))
        return web_says["completion_rate"], (await _ok(bot_client.get("/bot/stats/orders")))["completion_rate"]

    zoe = await account("Zoë")
    assert await both() == (None, None)
    await bought(zoe)
    assert await both() == (None, None)  # it goes on: it has not failed
    await completed(zoe)
    await completed(zoe)
    await cancelled(zoe)

    assert await both() == (66.7, 66.7)


async def test_with_nothing_before_nothing_is_compared(admin_client, account, completed, cancelled, bought):  # noqa: F811
    async def changes() -> tuple:
        volume, revenue = [await _ok(admin_client.get(f"/analytics/{one}", params={"days": 7})) for one in ("orders", "revenue")]
        return volume["orders_change_percent"], volume["completion_rate_change"], revenue["revenue_change_percent"]

    zoe = await account("Zoë")
    await completed(zoe, 100_000)
    await completed(zoe, 100_000)
    assert await changes() == (None, None, None)

    await bought(zoe, created_at=_now() - timedelta(days=8))  # it was made then, and it has not ended
    assert await changes() == (100.0, None, None)

    await completed(zoe, 100_000, timedelta(days=8))
    await cancelled(zoe, ago=timedelta(days=8))
    assert await changes() == (-33.3, 50.0, 100.0)


# ---------------------------------------------------------------------------------------------------- the hours


async def test_the_hours_are_the_ones_of_whoever_looks(admin_client, account, completed):  # noqa: F811
    zoe = await account("Zoë")
    late = (_now() - timedelta(days=2)).replace(hour=22, minute=30, second=0, microsecond=0)
    await completed(zoe, 5_000, created_at=late, completed_at=late)
    tomorrow = late + timedelta(hours=14)

    for asked, at in (({}, late), ({"time_zone": "Nowhere/Nothing"}, late), ({"time_zone": EAST}, tomorrow)):
        hours, volume, revenue = [
            await _ok(admin_client.get(f"/analytics/{one}", params={"days": 7, **asked})) for one in ("peak-hours", "orders", "revenue")
        ]
        assert (hours["peak_hour"], hours["peak_day"]) == (at.strftime("%H:00"), at.strftime("%A"))
        assert [(one["day_name"], one["hour"], one["orders"]) for one in hours["heatmap"] if one["orders"]] == [(at.strftime("%A"), at.hour, 1)]
        assert [(one["date"], one["completed"]) for one in volume["daily"] if one["total"]] == [(at.date().isoformat(), 1)]
        assert [(one["date"], one["revenue"]) for one in revenue["daily"] if one["revenue"]] == [(at.date().isoformat(), 5_000)]
        assert len(volume["daily"]) == len(revenue["daily"]) == 7


async def test_without_orders_no_hour_is_the_busiest(admin_client):
    said = await _ok(admin_client.get("/analytics/peak-hours"))

    assert (said["peak_hour"], said["peak_day"]) == (None, None)


# --------------------------------------------------------------------------------------------- the applications


@pytest.mark.parametrize("kind", ["booster", "advertiser"])
async def test_only_the_pending_applications_are_counted(kind, admin_client, db_session):
    """Nobody used the other numbers, and they were asked for every ten seconds."""
    who = {"discord_username": "Zoë", "character_name": "Thrall", "character_realm": "Illidan", "region": "EU"}
    for n, status in enumerate(("pending", "pending", "approved", "rejected")):
        said = {**who, "discord_id": f"90000000000000077{n}", "status": status}
        db_session.add(
            BoosterApplication(**said, experience_description="Ten years", hours_per_week=10) if kind == "booster" else
            AdvertiserApplication(**said, experience_description="Ten years", hours_per_week=10, why_join="I know them all"),
        )
    await db_session.commit()

    assert await _ok(admin_client.get(f"/admin/{kind}-applications/stats")) == {"pending": 2}
