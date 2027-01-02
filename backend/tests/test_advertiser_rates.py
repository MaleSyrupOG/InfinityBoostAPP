"""What an advertiser earns: one table says the rate of each tier, and an order keeps the one that it saved.

Covers:
- A change in the panel reaches the orders, the panels of the advertiser and of the admin, the analytics and the bot
- An order that exists keeps its rate, and the part of the platform is worked out with what each order saved
- The orders of the last 30 days decide the tier, every page says so, and only an admin gives Diamond
- A tier always has a name, and its advertiser, the public page and Revenue & Trends read that one
- A rate that leaves less than nothing is refused, and so is a change over what somebody else has just saved
- The migration only touches the rates that nobody changed
"""

from __future__ import annotations

import ast
import re
import uuid
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select, text, update

from app.config import get_settings
from app.models.audit import AuditAction, AuditLog
from app.models.customer import Referral
from app.models.marketing import (
    AdvertiserTier, Affiliate, AffiliateEarning, AffiliateReferral, CustomerMilestone, CustomerMilestoneAchievement, TierChangeTrigger,
    TierConfig, TierHistory,
)
from app.models.order import (
    BoosterRole, Faction, Order, OrderBooster, OrderBoosterStatus, OrderStatus, Region, _utc_now_naive,
)
from app.models.user import User, UserRole
from app.routers.orders._helpers import _process_advertiser_tier
from app.services import tier_service
from app.services.auth import create_access_token
from app.services.order_service import get_order_stats
from app.utils.code_generation import generate_payment_code
from tests.test_rates_and_rewards import _give

APP = Path(__file__).resolve().parents[1] / "app"
MIGRATION = APP.parent / "alembic" / "versions" / "062_advertiser_rates.py"
GOLD = 100_000


@pytest.fixture
async def seller(db_session, advertiser_user) -> User:
    """The advertiser of the clients, in Gold."""
    user = await db_session.get(User, advertiser_user.id, populate_existing=True)
    user.advertiser_tier = AdvertiserTier.GOLD
    await db_session.commit()
    return user


async def _row(admin_client, tier: str) -> dict:
    return next(row for row in (await admin_client.get("/admin/tiers")).json() if row["tier_level"] == tier)


async def _save(admin_client, tier: str, **changes):
    """As the page does: everything it read, with what was changed."""
    read = await _row(admin_client, tier)
    fields = ("min_orders_30d", "min_completion_rate", "commission_rate_bp", "updated_at")
    return await admin_client.put(f"/admin/tiers/{tier}", json={**{name: read[name] for name in fields}, **changes})


async def _book(advertiser_client, gold: int = GOLD) -> dict:
    answer = await advertiser_client.post("/advertiser/orders", json={
        "customer_discord_id": "900000000000222001", "service_name": "A raid", "character_name": "Thrall",
        "character_realm": "Draenor", "faction": "horde", "region": "eu", "total_gold": gold,
    })
    assert answer.status_code == 200, answer.text
    return answer.json()


async def _book_in_discord(bot_client, seller: User, gold: int = GOLD) -> dict:
    answer = await bot_client.post("/bot/orders", json={
        "discord_id": "900000000000222002", "discord_username": "Buyer", "service_name": "[ADVERTISER] A raid",
        "character_name": "Thrall", "character_realm": "Draenor", "region": "eu", "faction": "horde", "total_gold": gold,
        "advertiser_discord_id": seller.discord_id,
    })
    assert answer.status_code == 200, answer.text
    return answer.json()


async def _saved_rate(db_session, order: dict) -> int:
    return await db_session.scalar(select(Order.advertiser_commission_rate_bp).where(Order.id == uuid.UUID(order["id"])))


def _order(customer: User, advertiser: User | None, **values) -> Order:
    now = _utc_now_naive()
    return Order(**{
        "id": uuid.uuid4(), "order_number": f"WOW-R{uuid.uuid4().hex[:8].upper()}", "customer_id": customer.id,
        "advertiser_id": advertiser and advertiser.id, "status": OrderStatus.COMPLETED, "total_gold": GOLD,
        "gold_paid": GOLD, "required_boosters": 1, "character_name": "Thrall", "character_realm": "Draenor",
        "faction": Faction.HORDE, "region": Region.EU, "verification_code": generate_payment_code(),
        "created_at": now, "updated_at": now, **values,
    })


# ------------------------------------------------------------------------------------- one source


def test_no_code_has_a_rate_of_its_own():
    """Every rate was also in a dictionary, which most of the code read: a change in the panel only reached the rest."""
    fixed = re.compile(r"ADVERTISER_TIERS|get_advertiser_rate|get_tier_for_gold|\"rate\": 0\.|commission_rate\w*, 0\.")
    found = [
        f"{path.relative_to(APP)}: {line.strip()}"
        for path in APP.rglob("*.py") for line in path.read_text(encoding="utf-8").splitlines() if fixed.search(line)
    ]

    assert found == []


@pytest.mark.usefixtures("the_owner")
async def test_a_change_in_the_panel_reaches_everything(
    admin_client, advertiser_client, bot_client, client, db_session, customer_user, seller,
):
    before = _order(customer_user, seller, status=OrderStatus.IN_PROGRESS)  # it saved no rate: it has the one of now
    db_session.add(before)
    await db_session.commit()

    saved = await _save(admin_client, "gold", commission_rate_bp=1234)
    assert saved.status_code == 200, saved.text
    web, discord = await _book(advertiser_client), await _book_in_discord(bot_client, seller)

    assert [await _saved_rate(db_session, order) for order in (web, discord)] == [1234, 1234]
    assert (discord["advertiser_cut"], discord["commission_rate_display"]) == (12340, "12.34%")
    mine = (await advertiser_client.get("/advertiser/orders")).json()["orders"]
    assert {(o["commission_rate_display"], o["commission_rate"], o["advertiser_cut"]) for o in mine} == {("12.34%", 0.1234, 12340)}
    earnings = (await advertiser_client.get("/advertiser/earnings")).json()
    assert (earnings["current_tier"], earnings["current_rate"], earnings["current_rate_display"]) == ("Gold", 0.1234, "12.34%")
    progress = (await advertiser_client.get("/advertiser/tier")).json()
    assert progress["current_rate_display"] == "12.34%"
    assert next(b for b in progress["tier_benefits"] if b["tier"] == "gold")["commission_rate_display"] == "12.34%"
    admin = (await admin_client.get("/admin/advertiser-earnings")).json()["orders"]
    assert [o["commission_rate"] for o in admin if o["order_id"] == str(before.id)] == [0.1234]
    analytics = (await admin_client.get("/analytics/advertiser-performance")).json()
    assert [row["rate_display"] for row in analytics["tier_summary"] if row["tier"] == "gold"] == ["12.34%"]
    in_discord = (await bot_client.get(f"/bot/advertiser/earnings/{seller.discord_id}")).json()
    assert (in_discord["current_tier"], in_discord["current_rate_display"]) == ("Gold", "12.34%")
    listed = (await bot_client.get(f"/bot/advertiser/orders/{seller.discord_id}")).json()["orders"]
    assert {(o["advertiser_cut"], o["commission_rate_display"]) for o in listed} == {(12340, "12.34%")}
    public = (await client.get("/config")).json()["advertiser_rates"]
    assert [row["rate_display"] for row in public if row["tier"] == "gold"] == ["12.34%"]


@pytest.mark.usefixtures("the_owner")
@pytest.mark.parametrize("name", ["", "   "])
async def test_a_tier_always_has_a_name(admin_client, advertiser_client, client, seller, name):
    async def is_called() -> set[str]:
        public = (await client.get("/config")).json()["advertiser_rates"]
        trends = (await admin_client.get("/analytics/advertiser-performance")).json()
        return {
            (await _row(admin_client, "gold"))["display_name"], (await advertiser_client.get("/advertiser/tier")).json()["current_tier_display"],
            *(row["name"] for row in (*public, *trends["tier_summary"]) if row["tier"] == "gold"),
            next(row["tier_name"] for row in trends["advertisers"] if row["id"] == str(seller.id)),
        }

    refused = await _save(admin_client, "gold", display_name=name)

    assert (refused.status_code, await is_called()) == (422, {"Gold"}), refused.text
    assert (await _save(admin_client, "gold", display_name=" VIP of the guild ")).status_code == 200
    assert await is_called() == {"VIP of the guild"}


async def test_the_notice_of_a_new_tier_says_its_rate(db_session, customer_user, seller):
    """The rate of the notice is the one of the new tier, as the panel has it."""
    await db_session.execute(
        update(TierConfig).where(TierConfig.tier_level == AdvertiserTier.PLATINUM).values(
            commission_rate_bp=1717, min_orders_30d=1, min_completion_rate=0.0, display_name="Plat",
        )
    )
    order = _order(customer_user, seller)
    db_session.add(order)
    await db_session.flush()

    told = await _give(db_session, order, _process_advertiser_tier)

    assert [notice["message"] for notice in told] == [
        "You are Plat now, so you earn 17.17% of the orders that you book from now on.",
    ]


# ------------------------------------------------------------------------------- what an order saved


@pytest.mark.usefixtures("the_owner")
async def test_an_order_keeps_the_rate_that_it_saved(
    admin_client, advertiser_client, bot_client, db_session, booster_user, seller,
):
    web, discord = await _book(advertiser_client), await _book_in_discord(bot_client, seller)
    assert [await _saved_rate(db_session, order) for order in (web, discord)] == [2500, 2500]
    await db_session.execute(update(Order).where(Order.advertiser_id == seller.id).values(
        status=OrderStatus.IN_PROGRESS, gold_paid=GOLD, booster_id=booster_user.id,
    ))
    await db_session.commit()

    assert (await _save(admin_client, "gold", commission_rate_bp=500)).status_code == 200
    seller.advertiser_tier = AdvertiserTier.BRONZE  # nor does another tier change it
    await db_session.commit()
    waits = (await bot_client.get(f"/bot/advertiser/earnings/{seller.discord_id}")).json()["commissions"]
    assert waits == (await advertiser_client.get("/advertiser/earnings")).json()["commissions"] == {"not_done": 50_000, "waiting": 0, "paid": 0}
    done = await admin_client.patch(f"/orders/{web['id']}", json={"status": "completed"})
    assert done.status_code == 200, done.text

    order = await db_session.get(Order, uuid.UUID(web["id"]), populate_existing=True)
    assert (order.advertiser_commission_rate_bp, order.commission_rate_at_completion) == (2500, 0.25)
    for earned in (
        (await advertiser_client.get("/advertiser/earnings")).json(),
        (await bot_client.get(f"/bot/advertiser/earnings/{seller.discord_id}")).json(),
    ):
        assert earned["commissions"] == {"not_done": 25_000, "waiting": 25_000, "paid": 0} and "total_earnings" not in earned
    listed = (await advertiser_client.get("/advertiser/orders")).json()["orders"]
    assert {o["commission_rate_display"] for o in listed} == {"25%"}
    analytics = (await admin_client.get("/analytics/advertiser-performance")).json()
    assert analytics["summary"]["total_commission_gold"] == 25_000


async def test_a_cancelled_order_earns_nothing(advertiser_client, bot_client, db_session, customer_user, seller):
    db_session.add(_order(customer_user, seller, status=OrderStatus.CANCELLED, gold_paid=0, advertiser_commission_rate_bp=2500))
    await db_session.commit()

    for orders in (
        (await advertiser_client.get("/advertiser/orders")).json()["orders"],
        (await bot_client.get(f"/bot/advertiser/orders/{seller.discord_id}")).json()["orders"],
    ):
        assert [o["advertiser_cut"] for o in orders] == [0]


async def test_what_the_platform_earns_comes_from_what_each_order_saved(db_session, customer_user, booster_user, booster2_user, seller):
    before = (await get_order_stats(db_session))["total_gold_earned"]

    async def left(order: Order, *shares: int | None) -> int:
        db_session.add(order)
        await db_session.flush()
        for booster, share in zip((booster_user, booster2_user), shares):
            db_session.add(OrderBooster(
                order_id=order.id, booster_id=booster.id, role=BoosterRole.LEAD if booster is booster_user else BoosterRole.MDPS,
                status=OrderBoosterStatus.COMPLETED, payout_amount=share,
            ))
        await db_session.flush()
        return (await get_order_stats(db_session))["total_gold_earned"] - before

    # What each one saved: the share of the booster and the rate of the advertiser, which is not the one of their tier.
    assert await left(_order(customer_user, seller, advertiser_commission_rate_bp=2800), 65_000) == 7_000
    # Nobody else in the middle, and two boosters with the shares of another day.
    assert await left(_order(customer_user, None, required_boosters=2), 30_000, 30_000) == 7_000 + 40_000
    # Older than the saved shares, and with the rate of when it was completed.
    assert await left(_order(customer_user, seller, commission_rate_at_completion=0.27), None) == 47_000 + 8_000
    # It saved nothing at all: what an advertiser earns now in their tier, as in Advertiser Payouts.
    assert await left(_order(customer_user, seller), 65_000) == 55_000 + 10_000


async def test_what_the_platform_earns_leaves_out_what_it_gave_for_bringing_the_customer(
    db_session, admin_client, bot_client, customer_user, booster_user,
):
    """The commission of an affiliate, the reward of the two friends and the gold of a milestone are not of the platform. It is
    counted when it is given and not again when it is spent: an order paid with balance is worth its whole price."""
    async def earned() -> int:
        web, discord = (await admin_client.get("/admin/stats")).json(), (await bot_client.get("/bot/stats/orders")).json()
        assert web["total_gold_earned"] == discord["platform_earnings"]
        return web["total_gold_earned"]

    before, order = await earned(), _order(customer_user, None)
    db_session.add(order)
    await db_session.flush()
    db_session.add(OrderBooster(
        order_id=order.id, booster_id=booster_user.id, role=BoosterRole.LEAD, status=OrderBoosterStatus.COMPLETED, payout_amount=65_000,
    ))
    affiliate = Affiliate(user_id=booster_user.id, referral_code=f"AFF{uuid.uuid4().hex[:6].upper()}")
    db_session.add(affiliate)
    await db_session.flush()
    came = AffiliateReferral(affiliate_id=affiliate.id, referred_user_id=customer_user.id, referral_code_used="AFF")
    db_session.add(came)
    await db_session.flush()
    commission = AffiliateEarning(
        affiliate_id=affiliate.id, referral_id=came.id, order_id=order.id, order_gold=100_000, commission_rate=5, commission_gold=5_000,
    )
    db_session.add(commission)
    await db_session.commit()
    assert await earned() - before == 35_000 - 5_000

    db_session.add_all([
        Referral(
            referrer_id=booster_user.id, referred_id=customer_user.id, referral_code="FRIEND", reward_rate_bp=1000, reward_limit=50_000,
            reward_claimed=True, reward_amount=10_000, reward_order_id=order.id,
        ),
        CustomerMilestoneAchievement(
            user_id=customer_user.id, milestone=CustomerMilestone.FIRST_ORDER, order_id=order.id, reward_type="bonus_gold",
            reward_value=1_000, reward_applied=True,
        ),
        CustomerMilestoneAchievement(
            user_id=customer_user.id, milestone=CustomerMilestone.FIFTH_ORDER, order_id=order.id, reward_type="recognition",
            reward_value=7, reward_applied=True,
        ),
    ])
    await db_session.commit()
    left = 35_000 - 5_000 - 2 * 10_000 - 1_000
    assert await earned() - before == left

    # 11,000g of what they were given pay a part of the next one: the platform gets 89,000g and pays the booster on 100,000g.
    spent = _order(customer_user, None, total_gold=89_000, gold_paid=89_000, loyalty_balance_used=11_000)
    db_session.add(spent)
    await db_session.flush()
    db_session.add(OrderBooster(
        order_id=spent.id, booster_id=booster_user.id, role=BoosterRole.LEAD, status=OrderBoosterStatus.COMPLETED, payout_amount=65_000,
    ))
    await db_session.commit()
    assert await earned() - before == left + 35_000

    commission.status = "cancelled"  # a full refund took it back
    await db_session.commit()
    assert await earned() - before == left + 35_000 + 5_000


# --------------------------------------------------------------------------------- how a tier is reached


def _advertiser(tier: AdvertiserTier) -> User:
    return User(
        id=uuid.uuid4(), discord_id=f"9{uuid.uuid4().int % 10**17:017d}", discord_username="Seller",
        role=UserRole.ADVERTISER, roles=["customer", "advertiser"], is_guild_member=True, advertiser_tier=tier,
    )


@pytest.fixture
def progress_of(test_app, db_session):
    """What the page of an advertiser of this tier says."""
    async def read(tier: AdvertiserTier) -> dict:
        user = _advertiser(tier)
        db_session.add(user)
        await db_session.commit()
        token = create_access_token({"sub": user.discord_id})
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=test_app), base_url="http://localhost",
            headers={"Authorization": f"Bearer {token}"},
        ) as page:
            answer = await page.get("/advertiser/tier")
        assert answer.status_code == 200, answer.text
        return answer.json()
    return read


async def test_every_place_says_the_rule_that_decides_the_tier(admin_client, bot_client, client, progress_of, seller):
    """The orders of 30 days, and not the gold sold, which the earnings of the advertiser said."""
    rule = {
        "bronze": "From the start",
        "silver": "10 completed orders in 30 days, with a completion rate of 80%",
        "gold": "25 completed orders in 30 days, with a completion rate of 85%",
        "platinum": "50 completed orders in 30 days, with a completion rate of 90%",
        "diamond": "Given by an admin",
    }

    assert {row["tier_level"]: row["how_to_reach"] for row in (await admin_client.get("/admin/tiers")).json()} == rule
    assert {row["tier"]: row["how_to_reach"] for row in (await client.get("/config")).json()["advertiser_rates"]} == rule
    page = await progress_of(AdvertiserTier.BRONZE)
    assert {row["tier"]: row["how_to_reach"] for row in page["tier_benefits"]} == rule
    in_discord = (await bot_client.get(f"/bot/advertiser/earnings/{seller.discord_id}")).json()
    assert in_discord["next_tier"] == {
        "name": "Platinum", "rate_display": "30%", "how_to_reach": rule["platinum"], "what_counts": "Orders of 10,000g or more count",
    }


@pytest.mark.usefixtures("the_owner")
async def test_only_an_admin_gives_diamond(admin_client, bot_client, db_session, customer_user, progress_of, seller):
    """It had no row, so no orders led to it and its advertisers could not open their page."""
    db_session.add_all(_order(customer_user, seller) for _ in range(120))
    await db_session.commit()
    assert await tier_service.evaluate_advertiser(db_session, seller.id) == AdvertiserTier.PLATINUM

    diamond, platinum = await progress_of(AdvertiserTier.DIAMOND), await progress_of(AdvertiserTier.PLATINUM)
    assert (diamond["current_rate_display"], diamond["next_tier"]) == ("32%", None)
    assert (platinum["next_tier"], platinum["next_tier_orders_required"]) == (None, None)

    # The owner decides how many orders lead to it, in the panel.
    assert (await _save(admin_client, "diamond", min_orders_30d=100)).status_code == 200
    assert (await progress_of(AdvertiserTier.PLATINUM))["next_tier_orders_required"] == 100
    assert await tier_service.evaluate_advertiser(db_session, seller.id) == AdvertiserTier.DIAMOND


@pytest.mark.usefixtures("the_owner")
async def test_a_tier_that_only_an_admin_gives_is_skipped(admin_client, db_session, customer_user, progress_of, seller):
    db_session.add_all(_order(customer_user, seller) for _ in range(12))
    await db_session.commit()

    assert (await _save(admin_client, "silver", min_orders_30d=None)).status_code == 200

    assert (await progress_of(AdvertiserTier.BRONZE))["next_tier"] == "gold"
    assert await tier_service.evaluate_advertiser(db_session, seller.id) == AdvertiserTier.BRONZE


async def test_an_advertiser_with_few_orders_is_not_told_that_they_lose_their_tier(
    admin_client, advertiser_client, db_session, advertiser_user, progress_of,
):
    """Nobody goes down by itself. The page asked for more orders "to maintain" the tier, and nothing took it away."""
    page = await progress_of(AdvertiserTier.SILVER)

    assert (page["orders_30d"], page["current_tier"]) == (0, "silver")
    assert not [said for said in [*page, *map(str, page.values())] if "maintain" in said or "grace" in said]
    # The marks that the warning left in the history say that a time started: no change of theirs, nor of the admins, says it.
    db_session.add_all([
        TierHistory(user_id=advertiser_user.id, old_tier=AdvertiserTier.SILVER, new_tier=now, trigger=trigger, reason=why)
        for now, trigger, why in (
            (AdvertiserTier.SILVER, TierChangeTrigger.SCHEDULED_EVALUATION, "Grace period started: metrics below silver thresholds"),
            (AdvertiserTier.GOLD, TierChangeTrigger.ADMIN_OVERRIDE, "They sell a lot"),
        )
    ])
    await db_session.commit()
    history = (await advertiser_client.get("/advertiser/tier/history")).json()
    assert ([row["reason"] for row in history["items"]], history["total_count"]) == (["They sell a lot"], 1)


@pytest.mark.usefixtures("the_owner")
async def test_a_completion_rate_with_decimals_is_the_same_everywhere(admin_client, progress_of):
    assert (await _save(admin_client, "silver", min_completion_rate=0.825)).status_code == 200

    page = await progress_of(AdvertiserTier.SILVER)

    rule = next(row["how_to_reach"] for row in page["tier_benefits"] if row["is_current"])
    assert rule == "10 completed orders in 30 days, with a completion rate of 82.5%"


@pytest.mark.usefixtures("the_owner")
async def test_bronze_is_for_everybody(admin_client):
    for orders in (None, 3):
        refused = await _save(admin_client, "bronze", min_orders_30d=orders)
        assert (refused.status_code, refused.json()["detail"]) == (422, "Everybody starts in Bronze: it needs 0 orders")


# ------------------------------------------------------------------------------------------ the panel


async def test_each_rate_says_what_is_left_for_the_platform(admin_client):
    rows = (await admin_client.get("/admin/tiers")).json()

    assert [(row["commission_rate_bp"], row["booster_rate_bp"], row["platform_rate_bp"]) for row in rows] == [
        (1500, 6500, 2000), (2000, 6500, 1500), (2500, 6500, 1000), (3000, 6500, 500), (3200, 6500, 300),
    ]


@pytest.mark.usefixtures("the_owner")
@pytest.mark.parametrize("boosters, most", [(6500, 3500), (7000, 3000), (10000, 0)])
async def test_a_rate_that_takes_more_than_the_price_is_refused(admin_client, monkeypatch, boosters, most):
    monkeypatch.setattr(get_settings(), "booster_earnings_rate_bp", boosters)

    refused = await _save(admin_client, "diamond", commission_rate_bp=most + 1)

    assert refused.status_code == 422
    assert refused.json()["detail"] == (
        f"The boosters get {boosters / 100:g}% of the price, so an advertiser can get {most / 100:g}% at most: "
        f"with {(most + 1) / 100:g}% the platform would lose 0.01% of each order"
    )
    assert (await _row(admin_client, "diamond"))["commission_rate_bp"] == 3200
    if most:
        saved = await _save(admin_client, "diamond", commission_rate_bp=most)
        assert (saved.status_code, saved.json()["platform_rate_bp"]) == (200, 0)


@pytest.mark.usefixtures("the_owner")
async def test_who_comes_second_does_not_save_over_what_they_did_not_read(admin_client, db_session):
    first_read = await _row(admin_client, "silver")
    assert (await _save(admin_client, "silver", commission_rate_bp=2100)).status_code == 200

    late = await admin_client.put("/admin/tiers/silver", json={
        "min_orders_30d": 10, "min_completion_rate": 0.8, "commission_rate_bp": 1900, "updated_at": first_read["updated_at"],
    })

    assert late.status_code == 409
    assert late.json()["detail"] == "Somebody changed Silver after you opened it. Load what is saved now, and then change it"
    assert (await _row(admin_client, "silver"))["commission_rate_bp"] == 2100
    blind = await admin_client.put("/admin/tiers/silver", json={
        "min_orders_30d": 10, "min_completion_rate": 0.8, "commission_rate_bp": 1900,
    })
    assert (blind.status_code, blind.json()["detail"][0]["loc"][-1]) == (422, "updated_at")


@pytest.mark.usefixtures("the_owner")
async def test_the_audit_log_says_who_changed_what(admin_client, admin_user, db_session):
    saved = (await _save(admin_client, "silver", commission_rate_bp=2100, min_orders_30d=12)).json()
    assert (await _save(admin_client, "silver")).status_code == 200  # nothing changed, so there is nothing to write down

    [entry] = (await db_session.scalars(select(AuditLog).where(
        AuditLog.action == AuditAction.ADMIN_SETTING_CHANGED, AuditLog.resource_id == saved["id"],
    ))).all()
    assert (entry.user_name, entry.resource_name) == (admin_user.discord_username, "Silver")
    assert entry.details == {"tier_level": "silver", "changes": {
        "commission_rate_bp": {"before": 2000, "after": 2100}, "min_orders_30d": {"before": 10, "after": 12},
    }}


@pytest.mark.parametrize("granted", [[], ["MANAGE_PAYMENTS", "MANAGE_USERS"]])
async def test_the_rates_are_for_who_has_the_permission(admin_client, db_session, admin_user, granted):
    sent = {name: value for name, value in (await _row(admin_client, "gold")).items()}
    admin = await db_session.get(User, admin_user.id, populate_existing=True)
    admin.admin_permissions = granted
    await db_session.commit()

    assert (await admin_client.get("/admin/tiers")).status_code == 403
    assert (await admin_client.put("/admin/tiers/gold", json=sent)).status_code == 403


# --------------------------------------------------------------------------------------- the migration


def _in_migration(name: str):
    """Under pytest the ``alembic/`` folder of the project hides the package that the migration imports."""
    for node in ast.parse(MIGRATION.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(getattr(target, "id", None) == name for target in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{name} not found in the migration")


async def _run(db_session, *steps: str) -> dict[str, tuple]:
    for step in steps:
        for statement in _in_migration(step):
            await db_session.execute(text(statement))
    rows = await db_session.execute(text(
        "SELECT tier_level::text, commission_rate_bp, min_orders_30d FROM tier_configs ORDER BY sort_order"
    ))
    return {tier: (rate, orders) for tier, rate, orders in rows}


@pytest.fixture
async def as_it_was(db_session):
    """The table before the migration: four rows, with the rates of then."""
    await db_session.execute(text("DELETE FROM tier_configs WHERE tier_level = 'diamond'"))
    for tier, rate in {"bronze": 2500, "silver": 3000, "gold": 3500, "platinum": 3800}.items():
        await db_session.execute(text(f"UPDATE tier_configs SET commission_rate_bp = {rate} WHERE tier_level = '{tier}'"))
    await db_session.execute(text("ALTER TABLE tier_configs ALTER COLUMN min_orders_30d SET NOT NULL"))
    return {"bronze": (2500, 0), "silver": (3000, 10), "gold": (3500, 25), "platinum": (3800, 50)}


NEW = {"bronze": (1500, 0), "silver": (2000, 10), "gold": (2500, 25), "platinum": (3000, 50), "diamond": (3200, None)}


async def test_the_migration_gives_the_new_rates_and_takes_them_back(db_session, as_it_was):
    assert await _run(db_session, "UPGRADE") == NEW
    assert await _run(db_session, "DOWNGRADE") == as_it_was
    assert await _run(db_session, "UPGRADE") == NEW


async def test_the_migration_leaves_what_the_owner_changed(db_session, as_it_was):
    await db_session.execute(text("UPDATE tier_configs SET commission_rate_bp = 2800 WHERE tier_level = 'silver'"))
    assert await _run(db_session, "UPGRADE") == {**NEW, "silver": (2800, 10)}

    # After it: another rate for Gold and for Diamond, and Platinum only from an admin.
    await db_session.execute(text("UPDATE tier_configs SET commission_rate_bp = 2600 WHERE tier_level = 'gold'"))
    await db_session.execute(text("UPDATE tier_configs SET commission_rate_bp = 3100 WHERE tier_level = 'diamond'"))
    await db_session.execute(text("UPDATE tier_configs SET min_orders_30d = NULL WHERE tier_level = 'platinum'"))
    nobody = 999_999_999  # the version of before has no other way to say that no orders lead to it
    assert await _run(db_session, "DOWNGRADE") == {
        **as_it_was, "silver": (2800, 10), "gold": (2600, 25), "platinum": (3800, nobody), "diamond": (3100, nobody),
    }
    assert (await _run(db_session, "UPGRADE"))["diamond"] == (3100, nobody)


async def test_the_migration_gives_every_order_the_rate_it_was_promised(db_session, customer_user, seller, as_it_was):
    """The ones without a rate of their own showed the one of their tier: 35% in Gold."""
    saved, completed, without, own = (
        _order(customer_user, seller, advertiser_commission_rate_bp=3800),
        _order(customer_user, seller, commission_rate_at_completion=0.27),
        _order(customer_user, seller, status=OrderStatus.CONFIRMED),
        _order(customer_user, None),
    )
    db_session.add_all([saved, completed, without, own])
    await db_session.commit()

    await _run(db_session, "UPGRADE")

    rates = dict((await db_session.execute(select(Order.id, Order.advertiser_commission_rate_bp))).all())
    assert [rates[order.id] for order in (saved, completed, without, own)] == [3800, 2700, 3500, None]


def test_the_migration_comes_after_the_last_one():
    assert (_in_migration("revision"), _in_migration("down_revision")) == ("062_advertiser_rates", "061_screenshots_in_discord")
    others = [f.read_text(encoding="utf-8") for f in MIGRATION.parent.glob("*.py") if f != MIGRATION]
    assert not any('down_revision = "061_screenshots_in_discord"' in other for other in others)
