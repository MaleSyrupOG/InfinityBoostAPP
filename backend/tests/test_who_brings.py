"""Who is paid for bringing a customer, and with which orders.

Covers:
- An order that an advertiser books pays its boosters and its advertiser. An affiliate and a friend are paid for the orders
  that the customer makes: the affiliate for each of them, and the friend for the first one that is completed
- It is so with every button that completes an order, with both forms of an advertiser, with the gold that is written down
  after the order, and for an order that loses its advertiser
- A code of a friend that was used before this rule keeps what it said: the first completed order, whoever booked it
- What each one reads, and what Rates & Rewards says that is left of each kind of order
"""

from __future__ import annotations

from typing import NamedTuple

import pytest
from sqlalchemy import select, text, update

from app.models.customer import Referral
from app.models.marketing import Affiliate, AffiliateEarning, AffiliateReferral, AffiliateTier
from app.models.order import Order, OrderStatus
from app.models.user import User, UserRole
from app.services.commission_service import order_commission
from tests.test_discord_assign import FINISHERS, _finish
from tests.test_friend_reward import (  # noqa: F401  fixtures
    CONFIG, SIDES, THEIRS, YOURS, _in_migration, _pay, account, affiliate, ana, balances, bought, discord, friends, leo, read,
    use, web,
)

# What a code of before this rule says.
OLD = "10% of {} first order for each of you, up to 50,000g, also if an advertiser books it"
# The general rule is another one, and whoever has one of these codes waiting reads this next to it.
TOO = " A code that says so below counts it too."


class Paid(NamedTuple):
    boosters: int
    advertiser: int
    affiliate: int
    friends: list[int]


@pytest.fixture
async def customer(friends, affiliate, db_session) -> User:  # noqa: F811
    """Leo, who came with the code of Ana and with the one of an affiliate."""
    db_session.add(AffiliateReferral(affiliate_id=affiliate.id, referred_user_id=friends[1].id, referral_code_used="CODE"))
    await db_session.commit()
    return friends[1]


@pytest.fixture
def booked(bought, advertiser_user):  # noqa: F811
    """An order that an advertiser has booked for them, which is being played."""
    async def add(who: User, total: int = 100_000, **values) -> Order:
        values = {"advertiser_id": advertiser_user.id, "advertiser_commission_rate_bp": 2000, **values}
        return await bought(who, total, **values)
    return add


@pytest.fixture
def paid(db_session, balances, friends):  # noqa: F811
    """Who has got what: for this order, and the two friends for all of them."""
    async def look(order: Order) -> Paid:
        shares = await db_session.execute(
            text("SELECT payout_amount FROM order_boosters WHERE order_id = :id AND status = 'COMPLETED'"), {"id": order.id},
        )
        commission = await db_session.scalar(select(AffiliateEarning.commission_gold).where(AffiliateEarning.order_id == order.id))
        advertiser = order_commission(order, 0) if order.advertiser_commission_rate_bp else 0
        return Paid(sum(share for share, in shares), advertiser, commission or 0, await balances(*friends))
    return look


@pytest.fixture
def code_of(db_session):
    async def look(who: User) -> Referral:
        return await db_session.scalar(select(Referral).where(Referral.referred_id == who.id))
    return look


@pytest.fixture
async def old_code(customer, db_session) -> User:
    """Their code is from before the rule."""
    await db_session.execute(update(Referral).where(Referral.referred_id == customer.id).values(any_order=True))
    await db_session.commit()
    return customer


# ------------------------------------------------------------------------------------------ which orders


@pytest.mark.parametrize("team", [1, 3], ids=["solo", "team"])
@pytest.mark.parametrize("by", FINISHERS)
async def test_an_affiliate_and_a_friend_are_paid_for_the_orders_that_the_customer_makes(
    by, team, customer, booked, bought, paid, code_of, affiliate, admin_client, bot_client, db_session,  # noqa: F811
):
    first = await booked(customer, required_boosters=team)
    own, late = await bought(customer, 100_000), await bought(customer, 100_000)

    await _finish(by, first, admin_client, bot_client)

    assert (await paid(first))[1:] == (20_000, 0, [0, 0])
    code = await code_of(customer)
    assert (code.reward_claimed, code.reward_amount, code.reward_order_id) == (False, 0, None)
    came = await db_session.scalar(select(AffiliateReferral).where(AffiliateReferral.referred_user_id == customer.id))
    assert (affiliate.available_balance, affiliate.successful_referrals, came.total_purchases) == (0, 0, 0)

    await _finish(by, own, admin_client, bot_client)
    assert await paid(own) == (65_000, 0, 5_000, [10_000, 10_000])
    assert (code.reward_claimed, code.reward_order_id) == (True, own.id)
    assert (affiliate.available_balance, affiliate.successful_referrals, came.total_purchases) == (5_000, 1, 1)

    await _finish(by, late, admin_client, bot_client)
    assert await paid(late) == (65_000, 0, 5_000, [10_000, 10_000])  # the friend, only for the first one


@pytest.mark.parametrize("where", SIDES)
async def test_it_is_so_with_both_forms_of_an_advertiser(
    where, customer, paid, booster_user, advertiser_user, advertiser_client, bot_client, admin_client, admin_user, db_session,
):
    character = {"character_name": "Friendly", "character_realm": "Silvermoon", "region": "eu", "total_gold": 100_000}
    if where == "web":
        made = await advertiser_client.post("/advertiser/orders", json={
            **character, "customer_discord_id": customer.discord_id, "service_name": "Any boost", "faction": "horde",
        })
    else:  # /book-order
        made = await bot_client.post("/bot/orders", json={
            **character, "discord_id": customer.discord_id, "discord_username": "Leo", "service_name": "[ADVERTISER] Any boost",
            "advertiser_discord_id": advertiser_user.discord_id,
        })
    assert made.status_code == 200, made.text
    order = await db_session.scalar(select(Order).where(Order.order_number == made.json()["order_number"]))
    await _pay("/transactions", order, 100_000, admin_client, bot_client, admin_user)
    order.status, order.booster_id = OrderStatus.IN_PROGRESS, booster_user.id
    await db_session.commit()

    await _finish("discord", order, admin_client, bot_client)

    assert await paid(order) == (65_000, 15_000, 0, [0, 0])


@pytest.mark.parametrize("where", ["/transactions", "/admin/transactions", "discord"])
async def test_the_gold_that_comes_after_the_order_of_an_advertiser_gives_no_reward(
    where, customer, booked, bought, paid, code_of, admin_client, bot_client, admin_user, discord,  # noqa: F811
):
    order, own = await booked(customer, gold_paid=30_000), await bought(customer, 100_000)
    await _finish("web", order, admin_client, bot_client)

    await _pay(where, order, 70_000, admin_client, bot_client, admin_user)

    assert await paid(order) == (65_000, 20_000, 0, [0, 0])
    assert not (await code_of(customer)).reward_claimed
    assert [body["title"] for path, body in discord if path == "/webhook/notification"] == ["Payment Received"]
    await _finish("web", own, admin_client, bot_client)
    assert (await paid(own)).friends == [10_000, 10_000]


async def test_an_order_that_loses_its_advertiser_is_still_the_one_that_they_booked(
    customer, account, booked, paid, admin_client, bot_client, admin_user, db_session,  # noqa: F811
):
    """Deleting an account leaves its orders without it, and they keep the rate that they saved."""
    seller = await account("Seller", role=UserRole.ADVERTISER, roles=["customer", "advertiser"])
    playing, done = [await booked(customer, advertiser_id=seller.id, gold_paid=gold) for gold in (100_000, 0)]
    await _finish("web", done, admin_client, bot_client)

    assert (await admin_client.delete(f"/admin/users/{seller.id}")).status_code == 200
    for order in (playing, done):
        await db_session.refresh(order)
        assert order.advertiser_id is None
    await _finish("web", playing, admin_client, bot_client)
    await _pay("/transactions", done, 100_000, admin_client, bot_client, admin_user)

    for order in (playing, done):
        assert (await paid(order))[2:] == (0, [0, 0])


# ------------------------------------------------------------------------------- the codes of before the rule


async def test_a_code_of_before_counts_the_first_completed_order_whoever_booked_it(
    old_code, booked, bought, paid, admin_client, bot_client, admin_user, discord, friends, read,  # noqa: F811
):
    """It is what they read. The affiliate promised nothing, so the rule is the same for all of them."""
    order = await booked(old_code, gold_paid=30_000, advertiser_commission_rate_bp=1500)
    own = await bought(old_code, 100_000)

    await _finish("web", order, admin_client, bot_client)
    assert await paid(order) == (65_000, 4_500, 0, [3_000, 3_000])
    await _pay("/transactions", order, 70_000, admin_client, bot_client, admin_user)
    assert await paid(order) == (65_000, 15_000, 0, [10_000, 10_000])
    await _finish("web", own, admin_client, bot_client)
    assert await paid(own) == (65_000, 0, 5_000, [10_000, 10_000])

    ends = " It is in your milestone balance, which pays your next orders."
    told = [body["message"] for path, body in discord if path == "/webhook/notification"]
    assert [message for message in told if message.endswith(ends)] == [
        said.format(gold) + ends for gold in ("3,000g", "7,000g")
        for said in ("You got {} for your order, and so did the friend who gave you their code.",
                     "Leo completed an order, and you got {} for bringing them.")
    ]
    for side in SIDES:  # no code waits now, so nobody reads about them
        assert [(await read(side, who))["how_it_works"].endswith(TOO) for who in friends] == [False, False]


async def test_the_migration_tells_the_codes_of_before_apart(db_session, ana, leo, account, use, read, code_of):  # noqa: F811
    async def run(step: str) -> None:
        for statement in _in_migration(step, "064_own_orders"):
            await db_session.execute(text(statement))

    late = await account("Late")
    await run("DOWNGRADE")
    await db_session.execute(text(
        "INSERT INTO referrals (id, referrer_id, referred_id, referral_code, reward_rate_bp, reward_limit, reward_claimed,"
        " reward_amount, created_at) VALUES (gen_random_uuid(), :ana, :leo, 'OLD', 1000, 50000, false, 0, now())"
    ), {"ana": ana.id, "leo": leo.id})
    await run("UPGRADE")
    assert (await use("web", late, ana.referral_code)).json()["reward"] == YOURS

    assert [(await code_of(who)).any_order for who in (leo, late)] == [True, False]
    for side in SIDES:
        assert {(one["username"], one["promise"]) for one in (await read(side, ana))["referrals"]} == {
            ("Leo", OLD.format("their")), ("Late", THEIRS),
        }
        assert (await read(side, leo))["used"]["promise"] == OLD.format("your")
        assert [(await read(side, who))["how_it_works"].endswith(TOO) for who in (ana, leo, late)] == [True, True, False]


def test_the_migration_comes_after_the_last_one():
    names = [_in_migration(name, "064_own_orders") for name in ("revision", "down_revision")]
    assert names == ["064_own_orders", "063_friend_reward"]


# ------------------------------------------------------------------------------------------- what they read


@pytest.mark.parametrize("side", SIDES)
async def test_the_rule_says_which_orders_count(side, ana, leo, use, read, client):  # noqa: F811
    assert THEIRS == "10% of the first order that they make themselves, for each of you, up to 50,000g"
    assert YOURS == "10% of the first order that you make yourself, for each of you, up to 50,000g"
    says = ("An order that an advertiser books pays the advertiser for the customer: it gives no reward and does not use the "
            "code up.")

    shown = await read(side, ana)
    assert (shown["reward"], (await client.get("/config")).json()["friend_reward"]) == (THEIRS, THEIRS)
    assert shown["how_it_works"].endswith(says)
    used = (await use(side, leo, ana.referral_code)).json()
    assert used["reward"] == YOURS and used["how_it_works"].endswith(says)


@pytest.mark.parametrize("side", SIDES)
async def test_whoever_has_only_an_order_of_an_advertiser_reads_why_a_code_is_late(side, ana, leo, use, booked):  # noqa: F811
    """They have never made one, and the rule talks about the first one that they make."""
    await booked(leo)

    refused = await use(side, leo, ana.referral_code)

    assert (refused.status_code, refused.json()["detail"]) == (
        400, "The code of a friend is for before your first order. One that an advertiser booked for you counts too",
    )


# ------------------------------------------------------------------------------------- what is left of each kind


@pytest.mark.parametrize("kind, left", [("of an advertiser", 3_000), ("of the customer", 0)])
async def test_rates_and_rewards_says_what_is_left_of_each_kind_of_order(
    kind, left, customer, booked, bought, paid, affiliate, admin_client, bot_client, db_session,  # noqa: F811
):
    """With the highest advertiser, and with the highest affiliate and a friend."""
    await db_session.execute(update(Affiliate).where(Affiliate.id == affiliate.id).values(tier=AffiliateTier.DIAMOND))
    await db_session.commit()
    if kind == "of an advertiser":
        diamond = next(one for one in (await admin_client.get("/admin/tiers")).json() if one["tier_level"] == "diamond")
        order = await booked(customer, advertiser_commission_rate_bp=diamond["commission_rate_bp"])
        says = diamond["platform_rate_bp"]
    else:
        reward = (await admin_client.get(CONFIG)).json()
        order = await bought(customer, 100_000)
        says = 10_000 - reward["booster_rate_bp"] - reward["affiliate_rate_bp"] - 2 * reward["rate_bp"]

    await _finish("web", order, admin_client, bot_client)

    boosters, advertiser, commission, given = await paid(order)
    assert order.gold_paid - boosters - advertiser - commission - sum(given) == left == order.gold_paid * says // 10_000
