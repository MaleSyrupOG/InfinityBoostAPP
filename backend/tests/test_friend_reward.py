"""The reward for bringing a friend: each of the two gets a part of what the friend pays for the first completed order that
they make themselves. The orders that an advertiser books are in test_who_brings.py.

Covers:
- How much, once, with every button that completes an order, of a team too, and never for a cancelled one
- What is paid after the order is completed, and orders and codes that arrive at the same moment
- An order whose gold all went back gives nothing, and the code counts for the next one
- Both hear it, on the web and in Discord, and an open page reads its balance again
- Who can use a code is the same on both sides, and somebody who only uses Discord needs nothing before
- The field of the order window takes the code of a friend or of an affiliate, or says that it is not valid
- The owner changes the numbers and turns it off, and nobody loses what they were promised
- The rows that promised 50,000g before this rule keep it
"""

from __future__ import annotations

import ast
import asyncio
import json
import uuid
from types import SimpleNamespace

import httpx
import pytest
from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import func, select, text, update

from app.config import get_settings
from app.models.audit import AuditLog
from app.models.customer import Referral
from app.models.marketing import Affiliate, AffiliateEarning, AffiliateReferral, AffiliateTier
from app.models.notification import Notification
from app.models.operations import Dispute, DisputeCategory, DisputeStatus
from app.models.order import ActorType, Faction, Order, OrderStatus, Region, _utc_now_naive
from app.models.user import User, UserRole
from app.routers.orders._settlement import announce_end, finish_order
from app.services.marketing_service import marketing_service
from app.services.referral_service import pay_reward, use_friend_code
from app.services.state_machine import execute_status_transition
from app.utils.code_generation import generate_payment_code
from app.websocket import manager
from tests.conftest import make_token
from tests.test_discord_assign import FINISHERS, _finish
from tests.test_payment_deadline import MIGRATIONS
from tests.test_websocket_manager import FakeSocket

pytestmark = pytest.mark.asyncio(loop_scope="session")

THEIRS = "10% of the first order that they make themselves, for each of you, up to 50,000g"
YOURS = "10% of the first order that you make yourself, for each of you, up to 50,000g"
NO_REWARD = "There is no reward for bringing a friend now"
SIDES = ("web", "discord")
CONFIG = "/admin/referral-reward"


@pytest.fixture
def account(db_session):
    async def add(name: str, **values) -> User:
        user = User(**{
            "id": uuid.uuid4(), "discord_id": f"9{uuid.uuid4().int % 10**17:017d}", "discord_username": name,
            "role": UserRole.CUSTOMER, "roles": ["customer"], "is_guild_member": True, "loyalty_balance": 0, **values,
        })
        db_session.add(user)
        await db_session.commit()
        return user
    return add


@pytest.fixture
async def ana(account) -> User:
    """Who gives the code."""
    return await account("Ana")


@pytest.fixture
async def leo(account) -> User:
    """Who has just arrived."""
    return await account("Leo")


@pytest.fixture
def web(client):
    async def ask(who: User, method: str, path: str, **sent) -> httpx.Response:
        return await client.request(method, path, headers={"Authorization": f"Bearer {make_token(who.discord_id)}"}, **sent)
    return ask


@pytest.fixture
def use(web, bot_client):
    """Somebody writes a code, on one of the two sides."""
    async def send(side: str, who: User, code: str) -> httpx.Response:
        if side == "web":
            return await web(who, "POST", "/customer/referral/apply", params={"code": code})
        return await bot_client.post(f"/bot/users/{who.discord_id}/referral/apply", json={
            "discord_username": who.discord_username, "code": code,
        })
    return send


@pytest.fixture
def read(web, bot_client):
    """What /referral and the page of the customer show."""
    async def ask(side: str, who: User) -> dict:
        answer = await (web(who, "GET", "/customer/referral") if side == "web" else bot_client.post(
            f"/bot/users/{who.discord_id}/referral", json={"discord_username": who.discord_username},
        ))
        assert answer.status_code == 200, answer.text
        return answer.json()
    return ask


@pytest.fixture
async def friends(ana, leo, use) -> tuple[User, User]:
    assert (await use("web", leo, ana.referral_code)).status_code == 200
    return ana, leo


@pytest.fixture
def bought(db_session, test_service, booster_user):
    """An order of this customer that is being played, paid as it is written."""
    async def add(who: User, total: int = 200_000, **values) -> Order:
        now = _utc_now_naive()
        order = Order(**{
            "id": uuid.uuid4(), "order_number": f"WOW-F{uuid.uuid4().hex[:7].upper()}", "customer_id": who.id,
            "service_id": test_service.id, "booster_id": booster_user.id, "status": OrderStatus.IN_PROGRESS,
            "total_gold": total, "gold_paid": total, "character_name": "Friendly", "character_realm": "Silvermoon",
            "faction": Faction.HORDE, "region": Region.EU, "verification_code": generate_payment_code(), "created_at": now,
            "updated_at": now, "started_at": now, **values,
        })
        db_session.add(order)
        await db_session.commit()
        return order
    return add


@pytest.fixture
def balances(db_session):
    async def look(*people: User) -> list[int]:
        return [await db_session.scalar(select(User.loyalty_balance).where(User.id == one.id)) for one in people]
    return look


@pytest.fixture
def settings(admin_client, the_owner):
    """The owner changes the numbers in Rates & Rewards."""
    async def change(**values) -> httpx.Response:
        now = (await admin_client.get(CONFIG)).json()
        return await admin_client.put(CONFIG, json={
            **{name: now[name] for name in ("updated_at", "rate_bp", "max_gold", "is_active")}, **values,
        })
    return change


# ------------------------------------------------------------------------------------------ what they get


@pytest.mark.parametrize("team", [1, 3], ids=["solo", "team"])
@pytest.mark.parametrize("by", FINISHERS)
async def test_both_get_their_part_once_with_every_button_that_completes_an_order(
    by, team, friends, bought, balances, admin_client, bot_client, db_session, read,
):
    first, second = await bought(friends[1], required_boosters=team), await bought(friends[1])

    await _finish(by, first, admin_client, bot_client)

    assert await balances(*friends) == [20_000, 20_000]
    referral = await db_session.scalar(select(Referral).where(Referral.referred_id == friends[1].id))
    assert (referral.reward_claimed, referral.reward_amount, referral.reward_order_id) == (True, 20_000, first.id)
    await _finish(by, second, admin_client, bot_client)
    assert await balances(*friends) == [20_000, 20_000]
    shown = await read("web", friends[0])
    assert (shown["total_referrals"], shown["total_reward"]) == (1, 20_000)
    assert [(one["username"], one["claimed"], one["reward"]) for one in shown["referrals"]] == [("Leo", True, 20_000)]
    assert (await read("discord", friends[1]))["used"] == {"promise": YOURS, "claimed": True, "reward": 20_000}


@pytest.mark.parametrize("total, values, each", [
    (1_000_000, {}, 50_000), (500_000, {}, 50_000), (499_999, {}, 49_999), (25_000, {}, 2_500), (9, {}, 0),
    (60_000, {"loyalty_balance_used": 40_000}, 6_000), (0, {"loyalty_balance_used": 40_000}, 0),
    (45_000, {"loyalty_discount_gold": 5_000, "loyalty_discount_percentage": 10}, 4_500),
    (100_000, {"gold_paid": 30_000}, 3_000), (100_000, {"gold_paid": 0}, 0), (100_000, {"gold_paid": 130_000}, 10_000),
], ids=[
    "the limit", "just the limit", "under it", "a small order", "less than one", "part with balance", "all with balance",
    "with a discount", "paid in part", "never paid", "paid too much",
])
async def test_it_is_a_part_of_the_gold_that_the_friend_pays(total, values, each, friends, bought, balances, admin_client):
    order = await bought(friends[1], total, **values)

    assert (await admin_client.post(f"/orders/{order.id}/complete")).status_code == 200

    assert await balances(*friends) == [each, each]


async def test_a_cancelled_order_gives_nothing_and_the_next_one_does(friends, bought, balances, admin_client, bot_client):
    gone, done = await bought(friends[1], 300_000), await bought(friends[1], 100_000)

    cancelled = await admin_client.post(f"/admin/orders/{gone.id}/override-status", json={
        "status": "cancelled", "reason": "They changed their mind",
    })
    assert cancelled.status_code == 200, cancelled.text
    assert await balances(*friends) == [0, 0]
    await _finish("web", done, admin_client, bot_client)

    assert await balances(*friends) == [10_000, 10_000]


# What arrives together has its own connections, as in production.


@pytest.fixture
async def together(session_factory, test_service):
    """People and orders that every connection sees. They are deleted at the end."""
    made = []

    async def person(name: str, **values) -> User:
        user = User(**{
            "id": uuid.uuid4(), "discord_id": f"9{uuid.uuid4().int % 10**17:017d}", "discord_username": name,
            "role": UserRole.CUSTOMER, "roles": ["customer"], "loyalty_balance": 0, "referral_code": uuid.uuid4().hex[:8].upper(),
            **values,
        })
        async with session_factory() as session:
            session.add(user)
            await session.commit()
        made.append(user.id)
        return user

    async def order(customer: User, status: OrderStatus = OrderStatus.COMPLETED, **values) -> Order:
        row = Order(
            id=uuid.uuid4(), order_number=f"WOW-T{uuid.uuid4().hex[:7].upper()}", customer_id=customer.id,
            service_id=test_service.id, status=status, total_gold=100_000, gold_paid=100_000, character_name="Friendly",
            character_realm="Silvermoon", faction=Faction.HORDE, region=Region.EU, verification_code=generate_payment_code(),
            created_at=_utc_now_naive(), **values,
        )
        async with session_factory() as session:
            session.add(row)
            await session.commit()
        return row

    async def brings(friend: User, customer: User) -> None:
        async with session_factory() as session:
            session.add(Referral(
                referrer_id=friend.id, referred_id=customer.id, referral_code=friend.referral_code, reward_rate_bp=1000,
                reward_limit=50_000,
            ))
            await session.commit()

    async def balances(*people: User) -> list[int]:
        async with session_factory() as session:
            return [await session.scalar(select(User.loyalty_balance).where(User.id == one.id)) for one in people]

    yield SimpleNamespace(person=person, order=order, brings=brings, balances=balances)

    theirs = "(SELECT id FROM orders WHERE customer_id = ANY(:people))"
    async with session_factory() as session:
        for statement in (
            "DELETE FROM referrals WHERE referred_id = ANY(:people)",
            f"DELETE FROM order_transition_history WHERE order_id IN {theirs}",
            f"DELETE FROM order_boosters WHERE order_id IN {theirs}", "DELETE FROM notifications WHERE user_id = ANY(:people)",
            "DELETE FROM customer_milestone_achievements WHERE user_id = ANY(:people)",
            "DELETE FROM customer_tier_histories WHERE user_id = ANY(:people)", "DELETE FROM orders WHERE customer_id = ANY(:people)",
            "DELETE FROM users WHERE id = ANY(:people)",
        ):
            await session.execute(text(statement), {"people": made})
        await session.execute(
            text("DELETE FROM audit_logs WHERE resource_id = ANY(:people)"), {"people": [str(one) for one in made]},
        )
        await session.commit()


async def _waits(task: asyncio.Task) -> bool:
    done, _ = await asyncio.wait({task}, timeout=1)
    return not done


async def test_two_orders_that_end_at_once_give_it_once(session_factory, together):
    ana, leo = await together.person("Ana"), await together.person("Leo")
    await together.brings(ana, leo)
    orders = [await together.order(leo) for _ in range(2)]

    async with session_factory() as first, session_factory() as second:
        await pay_reward(first, await first.get(Order, orders[0].id))
        late = asyncio.create_task(pay_reward(second, await second.get(Order, orders[1].id)))
        assert await _waits(late)
        await first.commit()
        await asyncio.wait_for(late, timeout=10)
        await second.commit()

    assert await together.balances(ana, leo) == [10_000, 10_000]


async def test_whoever_brought_two_gets_both_rewards_when_their_orders_end_at_once(session_factory, together):
    """Each one adds to the same balance: the second one reads what the first one left."""
    ana, leo, eva = [await together.person(name) for name in ("Ana", "Leo", "Eva")]
    for friend in (leo, eva):
        await together.brings(ana, friend)
    orders = [await together.order(friend) for friend in (leo, eva)]

    async with session_factory() as first, session_factory() as second:
        await second.get(User, ana.id)  # read before the first one pays
        await pay_reward(first, await first.get(Order, orders[0].id))
        late = asyncio.create_task(pay_reward(second, await second.get(Order, orders[1].id)))
        assert await _waits(late)
        await first.commit()
        await asyncio.wait_for(late, timeout=10)
        await second.commit()

    assert await together.balances(ana, leo, eva) == [20_000, 10_000, 10_000]


async def test_orders_of_people_who_play_for_each_other_end_at_once(session_factory, together):
    """Who plays the first one brought the customer of the second, and the other way round: each order waited for the
    accounts that the other one had, and one of the two was not completed."""
    async def complete(session, order: Order) -> None:
        mine = await session.get(Order, order.id)
        await execute_status_transition(session, mine, OrderStatus.COMPLETED, ActorType.SYSTEM, None)
        started.append(order.id)
        await go_on.wait()
        await finish_order(session, mine, ActorType.SYSTEM, None)
        await session.commit()

    started, go_on = [], asyncio.Event()
    ana, eva = [await together.person(name, role=UserRole.BOOSTER, roles=["customer", "booster"]) for name in ("Ana", "Eva")]
    leo, tom = await together.person("Leo"), await together.person("Tom")
    await together.brings(eva, leo)
    await together.brings(ana, tom)
    orders = [
        await together.order(leo, OrderStatus.IN_PROGRESS, booster_id=ana.id),
        await together.order(tom, OrderStatus.IN_PROGRESS, booster_id=eva.id),
    ]

    async with session_factory() as first, session_factory() as second:
        ending = [asyncio.create_task(complete(first, orders[0]))]
        while not started:
            await asyncio.sleep(0.01)
        ending.append(asyncio.create_task(complete(second, orders[1])))
        await asyncio.wait({ending[1]}, timeout=1)  # it has its booster, or it waits for the first order
        go_on.set()
        ended = await asyncio.wait_for(asyncio.gather(*ending, return_exceptions=True), timeout=15)

    assert ended == [None, None]
    assert await together.balances(ana, eva, leo, tom) == [10_000] * 4


async def test_of_two_codes_at_once_the_second_one_is_refused(session_factory, together):
    ana, eva, leo = [await together.person(name) for name in ("Ana", "Eva", "Leo")]

    async with session_factory() as first, session_factory() as second:
        await use_friend_code(first, await first.get(User, leo.id), ana.referral_code)
        late = asyncio.create_task(use_friend_code(second, await second.get(User, leo.id), eva.referral_code))
        assert await _waits(late)
        await first.commit()
        with pytest.raises(HTTPException) as refused:
            await asyncio.wait_for(late, timeout=10)

    assert (refused.value.status_code, refused.value.detail) == (400, "You already used the code of a friend")


async def test_an_affiliate_and_a_friend_are_both_paid_and_the_platform_does_not_lose(
    friends, bought, balances, admin_client, db_session, booster_user,
):
    """The highest affiliate and the reward in the same order: the page of the owner counts with both."""
    affiliate = Affiliate(
        user_id=booster_user.id, referral_code=uuid.uuid4().hex[:10].upper(), tier=AffiliateTier.DIAMOND, is_active=True,
    )
    db_session.add(affiliate)
    await db_session.flush()
    db_session.add(AffiliateReferral(affiliate_id=affiliate.id, referred_user_id=friends[1].id, referral_code_used="CODE"))
    await db_session.commit()
    order = await bought(friends[1], 100_000)

    assert (await admin_client.post(f"/orders/{order.id}/complete")).status_code == 200

    commission = await db_session.scalar(select(AffiliateEarning.commission_gold).where(AffiliateEarning.order_id == order.id))
    share = await db_session.scalar(text("SELECT payout_amount FROM order_boosters WHERE order_id = :id"), {"id": order.id})
    given = await balances(*friends)
    assert (share, commission, given) == (65_000, 15_000, [10_000, 10_000])
    assert order.gold_paid - share - commission - sum(given) == 0


# ------------------------------------------------------------------------------------------- who hears it


@pytest.fixture
def discord(monkeypatch):
    """The private messages that the bot is asked to send."""
    sent = []

    async def answer(_transport, request):
        sent.append((request.url.path, json.loads(request.content)))
        return httpx.Response(200, json={})

    monkeypatch.setattr(get_settings(), "bot_webhook_url", "http://bot.test")
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", answer)
    return sent


async def test_both_hear_it_and_an_open_page_reads_its_balance_again(friends, bought, admin_client, db_session, discord):
    order, pages = await bought(friends[1], 100_000), []
    for one in friends:
        page = FakeSocket()
        await manager.connect(page, one.discord_id, roles=one.roles, account_id=one.id)
        pages.append(page)
    try:
        assert (await admin_client.post(f"/orders/{order.id}/complete")).status_code == 200
    finally:
        for one, page in zip(friends, pages):
            manager.disconnect(page, one.discord_id)

    ends = " It is in your milestone balance, which pays your next orders."
    said = {
        friends[0].id: f"Leo completed an order, and you got 10,000g for bringing them.{ends}",
        friends[1].id: f"You got 10,000g for your order, and so did the friend who gave you their code.{ends}",
    }
    for one, page in zip(friends, pages):
        kinds = [message["type"] for message in page.sent]
        assert "balance_update" in kinds
        notices = [m["data"] for m in page.sent if m["type"] == "notification" and m["data"]["title"] == "You got 10,000g"]
        assert [notice["message"] for notice in notices] == [said[one.id]]
        assert notices[0]["notification_type"] == "referral_reward"
        kept = (await db_session.scalars(select(Notification).where(
            Notification.user_id == one.id, Notification.title == "You got 10,000g",
        ))).all()
        assert [(n.message, n.order_id) for n in kept] == [(said[one.id], None if one is friends[0] else order.id)]
    private = [body for path, body in discord if path == "/webhook/notification" and body["title"].startswith("You got")]
    assert {body["discord_id"]: (body["title"], body["message"]) for body in private} == {
        one.discord_id: ("You got 10,000g", said[one.id]) for one in friends
    }
    # The order of the friend is theirs: whoever gave the code does not read its number.
    of_ana = next(body for body in private if body["discord_id"] == friends[0].discord_id)
    assert order.order_number not in json.dumps(of_ana)


PAYING = {"character_received": "Bank", "realm_received": "Draenor", "without_code": True}


async def _pay(where: str, order: Order, gold: int, admin_client, bot_client, admin_user) -> None:
    """Every route that records a payment."""
    if where == "discord":
        answer = await bot_client.post("/bot/transactions", json={
            **PAYING, "order_number": order.order_number, "gold_amount": gold, "arrived_before": order.gold_paid, "confirmed_by_discord_id": admin_user.discord_id,
        })
    else:
        answer = await admin_client.post(where, json={
            **PAYING, "order_id": str(order.id), "gold_amount": gold, "arrived_before": order.gold_paid, "type": "payment",
        })
    assert answer.status_code == 200, answer.text


@pytest.mark.parametrize("where", ["/transactions", "discord"])
async def test_the_gold_that_comes_after_the_order_counts_too(
    where, friends, bought, balances, admin_client, bot_client, admin_user, db_session, discord,
):
    """An order can be completed before its payment is written down: the code was used up with what there was."""
    order, another = await bought(friends[1], 100_000, gold_paid=30_000), await bought(friends[1], gold_paid=0)
    assert (await admin_client.post(f"/orders/{order.id}/complete")).status_code == 200
    assert (await admin_client.post(f"/orders/{another.id}/complete")).status_code == 200
    assert await balances(*friends) == [3_000, 3_000]
    discord.clear()

    await _pay(where, order, 20_000, admin_client, bot_client, admin_user)
    assert await balances(*friends) == [5_000, 5_000]
    await _pay(where, order, 90_000, admin_client, bot_client, admin_user)  # more than it costs

    assert await balances(*friends) == [10_000, 10_000]
    await _pay(where, another, 200_000, admin_client, bot_client, admin_user)  # not their first one
    assert await balances(*friends) == [10_000, 10_000]
    told = [body["title"] for path, body in discord if path == "/webhook/notification"]
    assert told == [
        "Payment Received", *["You got 2,000g"] * 2, "Payment Received", *["You got 5,000g"] * 2, "Payment Received",
    ]
    assert await db_session.scalar(select(Referral.reward_amount).where(Referral.referred_id == friends[1].id)) == 10_000


async def test_gold_that_is_given_back_and_paid_again_counts_once(
    friends, bought, balances, admin_client, bot_client, admin_user,
):
    order = await bought(friends[1], 100_000)
    assert (await admin_client.post(f"/orders/{order.id}/complete")).status_code == 200

    given_back = await admin_client.post("/transactions", json={
        **PAYING, "order_id": str(order.id), "gold_amount": 60_000, "arrived_before": 100_000, "type": "refund",
    })
    assert given_back.status_code == 200, given_back.text
    assert await balances(*friends) == [10_000, 10_000]  # it is not taken back
    await _pay("/transactions", order, 60_000, admin_client, bot_client, admin_user)

    assert await balances(*friends) == [10_000, 10_000]


FULL = {"resolution_type": "full_refund"}


@pytest.fixture
def solve(admin_client, db_session):
    """Its customer opens a dispute, and an admin answers it."""
    async def do(order: Order, answer: dict) -> httpx.Response:
        db_session.add(dispute := Dispute(
            order_id=order.id, customer_id=order.customer_id, category=DisputeCategory.TIMING, subject="Late", description="Nobody has come",
            status=DisputeStatus.OPEN))
        await db_session.commit()
        return await admin_client.post(f"/operations/disputes/{dispute.id}/resolve", json={"resolution_notes": "We looked at it", **answer})
    return do


@pytest.mark.parametrize("answer, balance, written", [
    (FULL, 0, False), (FULL, 0, True), ({"resolution_type": "partial_refund", "refund_amount": 500_000}, 40_000, False),
    ({"resolution_type": "partial_refund", "refund_amount": 500_000}, 40_000, True), (None, 0, True),
], ids=["decided", "given", "all of its gold, with a balance", "the same, given", "by hand"])
async def test_an_order_whose_gold_all_went_back_gives_no_reward(answer, balance, written, friends, bought, solve, balances, admin_client, db_session):
    """While it was played. The code is still theirs to use."""
    ana, leo = friends
    order = await bought(leo, 500_000, loyalty_balance_used=balance)
    if answer:
        assert (await solve(order, answer)).status_code == 200
    if written:
        given = await admin_client.post("/transactions", json={
            **PAYING, "order_id": str(order.id), "gold_amount": 500_000, "arrived_before": 500_000, "type": "refund"})
        assert given.status_code == 200, given.text

    assert (await admin_client.post(f"/orders/{order.id}/complete")).status_code == 200

    referral = await db_session.scalar(select(Referral).where(Referral.referred_id == leo.id).execution_options(populate_existing=True))
    assert (await balances(ana, leo), referral.reward_claimed, referral.reward_order_id) == ([0, 0], False, None)
    another = await bought(leo, 200_000)
    assert (await admin_client.post(f"/orders/{another.id}/complete")).status_code == 200
    assert await balances(ana, leo) == [20_000, 20_000]


@pytest.mark.parametrize("gold, used_up", [(40_000, False), (39_999, True)], ids=["all of it", "a part of it"])
async def test_nor_does_one_that_a_balance_paid_and_that_all_went_back(gold, used_up, friends, bought, solve, balances, admin_client, db_session):
    """It cost no gold, so there was no reward in it. The code waits for the next one if nothing is left of it."""
    ana, leo = friends
    order = await bought(leo, 0, loyalty_balance_used=40_000)
    assert (await solve(order, {"resolution_type": "partial_refund", "refund_amount": gold})).status_code == 200
    before = await balances(ana, leo)

    assert (await admin_client.post(f"/orders/{order.id}/complete")).status_code == 200

    referral = await db_session.scalar(select(Referral).where(Referral.referred_id == leo.id).execution_options(populate_existing=True))
    assert (await balances(ana, leo), referral.reward_claimed) == (before, used_up)


async def test_one_that_gave_back_a_part_gives_it_as_before(friends, bought, solve, balances, admin_client):
    order = await bought(friends[1], 500_000)
    assert (await solve(order, {"resolution_type": "partial_refund", "refund_amount": 499_999})).status_code == 200

    assert (await admin_client.post(f"/orders/{order.id}/complete")).status_code == 200

    assert await balances(*friends) == [50_000, 50_000]


async def test_a_payment_before_the_order_ends_gives_nothing_yet(
    friends, bought, balances, admin_client, bot_client, admin_user,
):
    order = await bought(friends[1], 100_000, gold_paid=0)

    await _pay("/transactions", order, 100_000, admin_client, bot_client, admin_user)
    assert await balances(*friends) == [0, 0]
    assert (await admin_client.post(f"/orders/{order.id}/complete")).status_code == 200

    assert await balances(*friends) == [10_000, 10_000]


async def test_discord_does_not_delay_the_answer(friends, bought, db_session, discord):
    """The bot waits 15 seconds for the API, and each message can take 10: the admin read that the order was not
    completed, and it was."""
    order, tasks = await bought(friends[1], 100_000, status=OrderStatus.COMPLETED), BackgroundTasks()
    await pay_reward(db_session, order)
    await db_session.commit()

    await announce_end(db_session, order, tasks)
    assert "/webhook/notification" not in [path for path, _ in discord]
    await tasks()

    told = {body["discord_id"] for path, body in discord if path == "/webhook/notification"}
    assert told == {one.discord_id for one in friends}


async def test_nobody_hears_of_nothing(friends, bought, admin_client, db_session, discord):
    order = await bought(friends[1], 0, loyalty_balance_used=40_000)

    assert (await admin_client.post(f"/orders/{order.id}/complete")).status_code == 200

    assert [path for path, _ in discord if path == "/webhook/notification"] == []
    kept = await db_session.scalars(select(Notification.title).where(Notification.user_id.in_([one.id for one in friends])))
    assert [title for title in kept if title.startswith("You got")] == []


async def test_the_history_of_the_admins_says_who_got_it(friends, bought, admin_client, db_session):
    order = await bought(friends[1], 100_000)
    assert (await admin_client.post(f"/orders/{order.id}/complete")).status_code == 200

    rows = (await db_session.scalars(select(AuditLog).where(AuditLog.action == "referral_reward_paid"))).all()

    assert {(row.resource_name, row.details["gold"], row.details["order"]) for row in rows} == {
        ("Ana", 10_000, order.order_number), ("Leo", 10_000, order.order_number),
    }


# ------------------------------------------------------------------------------------------ who can use a code


@pytest.mark.parametrize("side", SIDES)
async def test_the_promise_is_the_same_text_everywhere(side, ana, leo, use, read, db_session):
    theirs = await read(side, ana)
    assert (theirs["referral_code"], theirs["reward"]) == (ana.referral_code, THEIRS)
    # The web keeps the code of ?ref= (useReferral.ts), so whoever opens it has nothing to write.
    assert theirs["link"] == f"{get_settings().frontend_url.rstrip('/')}/?ref={ana.referral_code}"
    assert "milestone balance" in theirs["how_it_works"] and "not taken back" in theirs["how_it_works"]
    assert (await read(side, leo))["can_use_code"] is True

    used = await use(side, leo, f" {ana.referral_code.lower()} ")

    assert (used.status_code, used.json()["reward"]) == (200, YOURS), used.text
    for where in SIDES:
        mine, given = await read(where, leo), await read(where, ana)
        assert (mine["can_use_code"], mine["used"]) == (False, {"promise": YOURS, "claimed": False, "reward": 0})
        assert [(one["username"], one["promise"], one["claimed"]) for one in given["referrals"]] == [("Leo", THEIRS, False)]
    saved = await db_session.scalar(select(Referral).where(Referral.referred_id == leo.id))
    assert (saved.referrer_id, saved.reward_rate_bp, saved.reward_limit, saved.reward_amount) == (ana.id, 1000, 50_000, 0)


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("case, status, reason", [
    ("own", 400, "This is your own code. Share it with a friend"),
    ("twice", 400, "You already used the code of a friend"),
    ("late", 400, "The code of a friend only works before your first order. One that an advertiser booked for you counts too"),
    ("unknown", 400, "This code is not valid. Check it with whoever gave it to you"),
    ("suspended friend", 400, "This code is not valid. Check it with whoever gave it to you"),
    ("suspended", 403, "Your account has been suspended"),
    ("off", 400, f"{NO_REWARD}, so the code of a friend cannot be used"),
])
async def test_who_cannot_use_a_code_reads_why(
    side, case, status, reason, ana, leo, account, use, bought, settings, db_session,
):
    code = {"own": leo.referral_code, "unknown": "NOBODYS"}.get(case, ana.referral_code)
    if case == "twice":
        assert (await use(side, leo, (await account("Eva")).referral_code)).status_code == 200
    elif case == "late":
        await bought(leo, status=OrderStatus.CANCELLED)
    elif case.startswith("suspended"):
        (ana if "friend" in case else leo).is_banned = True
        await db_session.commit()
    elif case == "off":
        assert (await settings(is_active=False)).status_code == 200

    refused = await use(side, leo, code)

    assert (refused.status_code, refused.json()["detail"]) == (status, reason)
    saved = await db_session.scalar(select(func.count()).select_from(Referral).where(Referral.referrer_id == ana.id))
    assert saved == 0


async def test_who_only_uses_discord_needs_nothing_before(bot_client, db_session, ana, bought, admin_client, balances):
    """Both commands failed for somebody without an account: it is made as their first order makes it."""
    new = {"discord_username": "OnlyDiscord", "discord_avatar": "abc"}
    code, friend = "900000000000000881", "900000000000000882"

    shown = await bot_client.post(f"/bot/users/{code}/referral", json=new)
    used = await bot_client.post(f"/bot/users/{friend}/referral/apply", json={**new, "code": shown.json()["referral_code"]})

    assert (shown.status_code, used.status_code) == (200, 200), (shown.text, used.text)
    owner, buyer = [await db_session.scalar(select(User).where(User.discord_id == one)) for one in (code, friend)]
    assert (owner.discord_username, owner.discord_avatar, owner.roles) == ("OnlyDiscord", "abc", ["customer"])
    order = await bought(buyer, 100_000)
    assert (await admin_client.post(f"/orders/{order.id}/complete")).status_code == 200
    assert await balances(owner, buyer) == [10_000, 10_000]


async def test_a_code_that_is_refused_makes_no_account(bot_client, db_session):
    refused = await bot_client.post("/bot/users/900000000000000883/referral/apply", json={
        "discord_username": "Nobody", "code": "NOBODYS",
    })

    assert refused.status_code == 400
    await db_session.rollback()
    assert await db_session.scalar(select(User.id).where(User.discord_id == "900000000000000883")) is None


async def test_whoever_brought_a_friend_can_be_deleted_and_the_promise_stays(friends, admin_client, db_session):
    """It is of the two of them: the other one is still promised the same (test_deleted_people.py pays it)."""
    ana, leo = friends

    assert (await admin_client.delete(f"/admin/users/{ana.id}")).status_code == 200

    promise = await db_session.scalar(select(Referral).where(Referral.referred_id == leo.id).execution_options(populate_existing=True))
    assert promise.referrer_id != ana.id and not promise.reward_claimed
    assert await db_session.scalar(select(User.discord_username).where(User.id == promise.referrer_id)) == "Deleted user"


# --------------------------------------------------------------------------------- the field of the order window


@pytest.fixture
def order_with(web, test_service):
    async def send(who: User, code: str | None) -> httpx.Response:
        return await web(who, "POST", "/orders/", json={
            "service_id": str(test_service.id), "character_name": "Friendly", "character_realm": "Silvermoon",
            "faction": "horde", "region": "eu", "referral_code": code,
        })
    return send


@pytest.fixture
async def affiliate(db_session, booster_user) -> Affiliate:
    row = Affiliate(user_id=booster_user.id, referral_code=uuid.uuid4().hex[:10].upper(), is_active=True)
    db_session.add(row)
    await db_session.commit()
    return row


@pytest.mark.parametrize("side", SIDES)
async def test_the_code_of_an_affiliate_is_not_of_a_friend_and_says_where_it_goes(side, leo, affiliate, use, db_session):
    """It said that a good code was not valid."""
    refused = await use(side, leo, affiliate.referral_code.lower())

    assert (refused.status_code, refused.json()["detail"]) == (
        400, "This is the code of an affiliate, not of a friend. Write it in the order window, on the website",
    )
    assert await db_session.scalar(select(func.count()).select_from(AffiliateReferral)) == 0
    affiliate.is_active = False
    await db_session.commit()
    assert (await use(side, leo, affiliate.referral_code)).json()["detail"].startswith("This code is not valid")


async def test_the_order_window_takes_the_code_of_a_friend(ana, leo, web, order_with, db_session, balances, admin_client):
    looked = await web(leo, "GET", "/customer/referral/check", params={"code": ana.referral_code})
    assert looked.json() == {"kind": "friend", "message": f"The code of a friend: {YOURS}"}

    first = await order_with(leo, ana.referral_code.lower())

    assert first.status_code == 200, first.text
    saved = await db_session.scalar(select(Referral).where(Referral.referred_id == leo.id))
    assert saved.referrer_id == ana.id
    assert await db_session.scalar(select(func.count()).select_from(AffiliateReferral)) == 0  # one reward for one code
    again = await order_with(leo, ana.referral_code)
    assert (again.status_code, again.json()["detail"]) == (400, "You already used the code of a friend")


async def test_the_order_window_takes_the_code_of_an_affiliate(leo, affiliate, web, order_with, db_session):
    looked = await web(leo, "GET", "/customer/referral/check", params={"code": affiliate.referral_code})
    assert looked.json() == {"kind": "affiliate", "message": "The code of an affiliate. You pay the same with it"}

    # The page keeps the code of a link for a month, so the next orders bring it too.
    assert [(await order_with(leo, affiliate.referral_code)).status_code for _ in range(2)] == [200, 200]

    owners = await db_session.scalars(select(AffiliateReferral.affiliate_id).where(AffiliateReferral.referred_user_id == leo.id))
    assert list(owners) == [affiliate.id]
    assert await db_session.scalar(select(func.count()).select_from(Referral).where(Referral.referred_id == leo.id)) == 0


async def test_the_code_of_an_affiliate_is_saved_with_its_order_or_none_is(leo, affiliate, web, test_service, monkeypatch, db_session):
    asked = {
        "order_id": str(uuid.uuid4()), "service_id": str(test_service.id), "character_name": "Friendly", "character_realm": "Silvermoon",
        "faction": "horde", "region": "eu", "referral_code": affiliate.referral_code,
    }

    who, theirs = leo.id, affiliate.id

    async def fails(*_, **__):
        raise RuntimeError("the database went away")

    with monkeypatch.context() as broken:
        broken.setattr(marketing_service, "track_referral", fails)
        with pytest.raises(RuntimeError):
            await web(leo, "POST", "/orders/", json=asked)
    await db_session.rollback()
    await db_session.refresh(leo)
    assert await db_session.scalar(select(func.count(Order.id)).where(Order.customer_id == who)) == 0

    again = await web(leo, "POST", "/orders/", json=asked)

    assert again.status_code == 200, again.text
    assert await db_session.scalar(select(AffiliateReferral.affiliate_id).where(AffiliateReferral.referred_user_id == who)) == theirs


async def test_nor_is_it_saved_if_its_order_is_refused_after_it(leo, affiliate, web, test_service, db_session):
    asked = {
        "service_id": str(test_service.id), "character_name": "Friendly", "character_realm": "Silvermoon", "faction": "horde", "region": "eu",
        "referral_code": affiliate.referral_code,
    }
    who, brings = leo.id, affiliate.id

    refused = await web(leo, "POST", "/orders/", json={**asked, "expected_to_pay": 1})
    await db_session.rollback()  # as the session of a request that was refused

    assert refused.status_code == 409 and refused.json()["detail"].startswith("What is left to pay has changed"), refused.text
    assert await db_session.scalar(select(func.count(AffiliateReferral.id)).where(AffiliateReferral.referred_user_id == who)) == 0
    assert await db_session.scalar(select(Affiliate.total_referrals).where(Affiliate.id == brings)) == 0


async def test_somebody_who_comes_twice_at_once_comes_once_and_keeps_their_order(session_factory, together):
    """Their link and their order say it at the same moment: the second one is not saved, and what goes with it is."""
    from tests.test_raid_seats import _second_waits  # it imports this module

    brings, leo = await together.person("Brings"), await together.person("Leo")
    async with session_factory() as db:
        db.add(theirs := Affiliate(user_id=brings.id, referral_code=uuid.uuid4().hex[:10].upper(), is_active=True))
        await db.commit()

    async def link(db):
        db.add(AffiliateReferral(affiliate_id=theirs.id, referred_user_id=leo.id, referral_code_used="LINK"))
        await db.flush()

    async def order(db):
        (await db.get(User, leo.id)).discord_username = "Leo, who ordered"
        assert await marketing_service.track_referral(db, theirs.referral_code, leo.id, "order_checkout") is None

    try:
        assert await _second_waits(session_factory, link, order) is None
        async with session_factory() as db:
            assert (await db.get(User, leo.id)).discord_username == "Leo, who ordered"
            assert list(await db.scalars(select(AffiliateReferral.referral_code_used).where(AffiliateReferral.referred_user_id == leo.id))) == ["LINK"]
    finally:
        async with session_factory() as db:
            await db.execute(text("DELETE FROM affiliate_referrals WHERE affiliate_id = :one"), {"one": theirs.id})
            await db.execute(text("DELETE FROM affiliates WHERE id = :one"), {"one": theirs.id})
            await db.commit()


@pytest.mark.parametrize("case, reason", [
    ("unknown", "This code is not valid. Check it with whoever gave it to you"),
    ("own", "This is your own code. Share it with a friend"),
    ("own affiliate", "This is your own code. Share it with a friend"),
    ("another affiliate", "You already came with the code of another affiliate"),
    ("closed affiliate", "This code is not valid. Check it with whoever gave it to you"),
])
async def test_the_order_window_says_that_a_code_is_not_valid(
    case, reason, leo, affiliate, web, order_with, db_session, advertiser_user,
):
    """It was ignored, and the customer thought that it counted."""
    code = {"unknown": "NOBODYS", "own": leo.referral_code}.get(case, affiliate.referral_code)
    if case == "own affiliate":
        affiliate.user_id = leo.id
    elif case == "closed affiliate":
        affiliate.is_active = False
    elif case == "another affiliate":
        other = Affiliate(user_id=advertiser_user.id, referral_code=uuid.uuid4().hex[:10].upper(), is_active=True)
        db_session.add(other)
        await db_session.flush()
        db_session.add(AffiliateReferral(affiliate_id=other.id, referred_user_id=leo.id, referral_code_used="CODE"))
    await db_session.commit()

    looked = await web(leo, "GET", "/customer/referral/check", params={"code": code})
    refused = await order_with(leo, code)

    assert (looked.status_code, looked.json()["detail"]) == (refused.status_code, refused.json()["detail"]) == (400, reason)
    assert await db_session.scalar(select(func.count()).select_from(Order).where(Order.customer_id == leo.id)) == 0
    assert (await order_with(leo, None)).status_code == 200


async def test_a_link_with_the_code_of_a_friend_counts_when_they_sign_in(ana, leo, web, db_session):
    """The page sends the code of ?ref= after the sign-in, whoever it is of."""
    kept = await web(leo, "POST", "/marketing/affiliate/track-referral", json={"code": ana.referral_code, "source": "link"})

    assert kept.status_code == 200, kept.text
    assert await db_session.scalar(select(Referral.referrer_id).where(Referral.referred_id == leo.id)) == ana.id


async def test_an_affiliate_cannot_take_the_code_of_somebody(ana, booster_client, affiliate, db_session):
    """The order window reads the codes of the affiliates first."""
    ana.referral_code = "ANASCODE"
    await db_session.commit()

    refused = await booster_client.post("/marketing/affiliate/custom-code", json={"code": "anascode"})

    assert (refused.status_code, refused.json()["detail"]) == (400, "Somebody has this code already. Choose another one.")
    await db_session.refresh(affiliate)
    assert affiliate.custom_code is None


async def test_who_is_no_affiliate_does_not_read_that_the_code_is_taken(booster_client):
    refused = await booster_client.post("/marketing/affiliate/custom-code", json={"code": "MINE"})

    assert (refused.status_code, refused.json()["detail"]) == (400, "You are not in the affiliate program yet.")


# --------------------------------------------------------------------------------------- the page of the owner


async def test_the_owner_reads_and_changes_it(admin_client, settings, db_session, ana, read, client):
    now = (await admin_client.get(CONFIG)).json()
    assert (now["rate_bp"], now["max_gold"], now["is_active"], now["booster_rate_bp"], now["affiliate_rate_bp"]) == (
        1000, 50_000, True, 6500, 1500,
    )

    saved = await settings(rate_bp=750, max_gold=30_000)

    assert saved.status_code == 200, saved.text
    new = "7.5% of the first order that they make themselves, for each of you, up to 30,000g"
    assert (saved.json()["rate_bp"], saved.json()["max_gold"]) == (750, 30_000)
    assert [(await read(side, ana))["reward"] for side in SIDES] == [new, new]
    assert (await client.get("/config")).json()["friend_reward"] == new
    entry = await db_session.scalar(select(AuditLog).where(AuditLog.resource_type == "referral_reward_config"))
    assert (entry.user_name, entry.details["changes"]) == ("TestAdmin", {
        "rate_bp": {"before": 1000, "after": 750}, "max_gold": {"before": 50_000, "after": 30_000},
    })


@pytest.mark.parametrize("values, reason", [
    ({"rate_bp": 1001}, "The boosters get 65% of the price and an affiliate up to 15%, so each of the two can get 10% at most: "
                        "with 10.01% the platform would lose 0.02% of the order"),
    ({"rate_bp": 0}, None), ({"rate_bp": -5}, None), ({"max_gold": 0}, None), ({"max_gold": 10**9}, None),
], ids=["a loss", "nothing", "less than nothing", "no limit", "a limit that does not fit"])
async def test_numbers_that_make_the_platform_lose_are_refused(values, reason, settings, admin_client):
    before = (await admin_client.get(CONFIG)).json()

    refused = await settings(**values)

    assert refused.status_code == 422
    if reason:
        assert refused.json()["detail"] == reason
    assert (await admin_client.get(CONFIG)).json() == before


async def test_it_can_be_turned_off_with_a_rate_that_loses_gold(settings, admin_client, monkeypatch):
    """The boosters can get more than before, and then the switch is what the owner needs."""
    monkeypatch.setattr(get_settings(), "booster_earnings_rate_bp", 7000)

    assert (await settings(max_gold=40_000)).status_code == 422
    assert (await settings(is_active=False)).status_code == 200
    assert (await settings(is_active=True)).status_code == 422

    now = (await admin_client.get(CONFIG)).json()
    assert (now["is_active"], now["rate_bp"], now["max_gold"]) == (False, 1000, 50_000)


async def test_who_comes_second_does_not_save_over_what_they_did_not_read(admin_client, settings):
    old = (await admin_client.get(CONFIG)).json()
    assert (await settings(rate_bp=500)).status_code == 200

    late = await admin_client.put(CONFIG, json={**{k: old[k] for k in ("updated_at", "max_gold", "is_active")}, "rate_bp": 900})

    assert (late.status_code, late.json()["detail"]) == (
        409, "Somebody changed the reward for a friend after you opened it. Load what is saved now, and then change it",
    )


async def test_it_needs_the_permission_of_the_rates(client, account, web):
    boss = await account("Payments", role=UserRole.ADMIN, roles=["customer", "admin"], admin_permissions=["MANAGE_PAYMENTS"])

    assert (await web(boss, "GET", CONFIG)).status_code == 403
    assert (await web(boss, "PUT", CONFIG, json={})).status_code == 403
    assert (await client.get(CONFIG)).status_code == 401


async def test_a_change_does_not_break_a_promise(friends, account, use, bought, balances, settings, admin_client, read, client):
    """The numbers are the ones of the day that the code was used, also once it is off."""
    late = await account("Late")
    assert (await settings(rate_bp=200, max_gold=5_000)).status_code == 200
    assert (await use("web", late, friends[0].referral_code)).json()["reward"] == (
        "2% of the first order that you make yourself, for each of you, up to 5,000g"
    )
    assert (await settings(is_active=False)).status_code == 200

    for side in SIDES:
        shown = await read(side, friends[0])
        assert (shown["reward"], shown["link"]) == (None, None) and shown["how_it_works"].startswith(NO_REWARD)
        assert {(one["username"], one["promise"]) for one in shown["referrals"]} == {
            ("Leo", THEIRS), ("Late", "2% of the first order that they make themselves, for each of you, up to 5,000g"),
        }
        assert (await read(side, friends[1]))["can_use_code"] is False
    assert (await client.get("/config")).json()["friend_reward"] is None
    for one in (friends[1], late):
        order = await bought(one, 200_000)
        assert (await admin_client.post(f"/orders/{order.id}/complete")).status_code == 200

    assert await balances(*friends, late) == [24_000, 20_000, 4_000]


# ------------------------------------------------------------------------------------ the rows of before


def _in_migration(name: str, revision: str = "063_friend_reward"):
    """Under pytest the ``alembic/`` folder of the project hides the package that the migration imports."""
    for node in ast.parse((MIGRATIONS / f"{revision}.py").read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(getattr(target, "id", None) == name for target in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{name} not found in the migration")


async def test_a_promise_of_before_is_kept(db_session, ana, leo, bought, balances, admin_client):
    """They said 50,000g for each one, and nothing paid it."""
    async def run(step: str) -> None:
        revisions = ("063_friend_reward", "064_own_orders")  # the next one changes the same table
        for revision in revisions if step == "UPGRADE" else reversed(revisions):
            for statement in _in_migration(step, revision):
                if "notificationtype" not in statement:  # it cannot be used in the transaction that adds it
                    await db_session.execute(text(statement))

    await run("DOWNGRADE")
    await db_session.execute(text(
        "INSERT INTO referrals (id, referrer_id, referred_id, referral_code, reward_claimed, reward_amount, created_at)"
        " VALUES (gen_random_uuid(), :ana, :leo, 'OLD', false, 50000, now())"
    ), {"ana": ana.id, "leo": leo.id})
    await run("UPGRADE")

    promised = await db_session.scalar(select(Referral).where(Referral.referred_id == leo.id))
    assert (promised.reward_rate_bp, promised.reward_limit, promised.reward_amount, promised.reward_claimed) == (
        1000, 50_000, 0, False,
    )
    order = await bought(leo, 900_000)
    assert (await admin_client.post(f"/orders/{order.id}/complete")).status_code == 200
    assert await balances(ana, leo) == [50_000, 50_000]

    # The version of before reads the promise, or what was paid, in the same column.
    await db_session.execute(update(Referral).values(reward_claimed=False, reward_amount=0))
    await run("DOWNGRADE")
    assert (await db_session.execute(text("SELECT reward_amount FROM referrals WHERE referral_code = 'OLD'"))).scalar() == 50_000
    await run("UPGRADE")


def test_the_migration_comes_after_the_last_one():
    assert (_in_migration("revision"), _in_migration("down_revision")) == ("063_friend_reward", "062_advertiser_rates")
