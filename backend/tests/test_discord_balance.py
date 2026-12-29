"""Paying with balance is one: in Discord it is the same as on the web, and with the same gold.

Covers:
- The same customer gets the same order from both sides: what is left, both balances, the discount and the boosters' pay
- What Discord asks before it orders (GET /bot/quote) is what the order takes, and asking takes nothing
- An order that the balance covers is confirmed on its own
- Less balance than what the customer confirmed is refused with the new figures, and more balance is not touched
- An order asked twice is one order. Two orders at once, one from each side, never use the same gold twice, and neither
  does an order while a reward or a commission changes the same balance
- Cancelling gives it back once, by any way, and the web that is open hears about both
- Who has no balance to use in Discord: a custom request, an order of an advertiser and a suspended account
"""

from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import delete, func, select, update

from app import main
from app.database import get_db
from app.models.audit import AuditAction, AuditLog
from app.models.marketing import (
    Affiliate, AffiliateEarning, AffiliateReferral, CustomerLoyaltyTier, CustomerMilestone, CustomerMilestoneAchievement,
)
from app.models.notification import Notification
from app.models.order import Faction, Order, OrderStatus, OrderTransitionHistory, Region
from app.models.service import OptionType, ServiceOption
from app.models.transaction import Transaction
from app.models.user import User, UserRole
from app.routers import bot
from app.routers.orders import crud
from app.services.customer_milestone_service import apply_milestone_reward
from app.services.marketing_service import marketing_service
from app.services.payment_deadline import _utc_now_naive
from app.websocket import manager
from tests.conftest import make_token
from tests.test_discord_loyalty import _facts, _window, with_tier  # noqa: F401  `with_tier` is a fixture
from tests.test_order_price import CHARACTER
from tests.test_payment_deadline import add_receiver  # noqa: F401  a fixture
from tests.test_sales_everywhere import (  # noqa: F401  `clients`, `catalogue` and `running` are fixtures
    NEWCOMER, _from_discord, _saved, _scheduled, catalogue, clients, running,
)

PRICE = 100000
BRONZE, GOLD = CustomerLoyaltyTier.BRONZE, CustomerLoyaltyTier.GOLD  # 0 % and 5 %


async def _fill(clients, affiliate=0, milestones=0) -> None:  # noqa: F811
    """What the customer has now, in the two balances of their account."""
    if not await clients.db.scalar(select(Affiliate.id).where(Affiliate.user_id == clients.user.id)):
        clients.db.add(Affiliate(user_id=clients.user.id, referral_code=f"BAL{uuid.uuid4().hex[:6].upper()}"))
        await clients.db.flush()
    await clients.db.execute(
        update(Affiliate).where(Affiliate.user_id == clients.user.id).values(available_balance=affiliate)
    )
    await clients.db.execute(update(User).where(User.id == clients.user.id).values(loyalty_balance=milestones))
    await clients.db.commit()


async def _have(clients) -> tuple[int, int]:  # noqa: F811
    return (
        await clients.db.scalar(select(Affiliate.available_balance).where(Affiliate.user_id == clients.user.id)),
        await clients.db.scalar(select(User.loyalty_balance).where(User.id == clients.user.id)),
    )


async def _ask(clients, service, affiliate=True, milestones=True, **changes):  # noqa: F811
    return await clients.bot.get("/bot/quote", params={
        "customer_discord_id": clients.user.discord_id, "service_id": str(service.id), "region": "eu",
        "use_affiliate_balance": affiliate, "use_loyalty_balance": milestones, **changes,
    })


async def _quote(clients, service, **use) -> dict:  # noqa: F811
    answer = await _ask(clients, service, **use)
    assert answer.status_code == 200, answer.text
    return answer.json()


def _confirmed(quote: dict, **changes) -> dict:
    """What the bot sends when the customer confirms what they read."""
    return {
        "affiliate_balance": quote["affiliate_balance_used"], "loyalty_balance": quote["loyalty_balance_used"],
        "expected_to_pay": quote["to_pay"], "order_id": str(uuid.uuid4()), **changes,
    }


async def _confirm(clients, service, quote, **changes):  # noqa: F811
    return await _from_discord(clients, service, quote["price"], **_confirmed(quote, **changes))


async def _orders(clients) -> int:  # noqa: F811
    return await clients.db.scalar(
        select(func.count()).select_from(Order).where(Order.customer_id == clients.user.id)
    )


@pytest.fixture
def told(monkeypatch):
    """Who hears that their balance changed: the open pages of the web."""
    people = []

    async def send_personal(message, user_id):
        if message["type"] == "balance_update":
            assert message["data"] == {}  # each page asks the API for what it shows
            people.append(str(user_id))
        return set()

    monkeypatch.setattr(manager, "send_personal", send_personal)
    return people


# --------------------------------------------------------------------------------- the same order


@pytest.mark.parametrize("sale, tier, price, wallet, use, left, used", [
    (None, BRONZE, PRICE, (40000, 20000), (True, True), 40000, (40000, 20000)),
    (None, GOLD, PRICE, (40000, 20000), (True, True), 35000, (40000, 20000)),
    (None, GOLD, PRICE, (40000, 20000), (True, False), 55000, (40000, 0)),
    (None, GOLD, PRICE, (40000, 20000), (False, True), 75000, (0, 20000)),
    (None, GOLD, PRICE, (40000, 20000), (False, False), 95000, (0, 0)),
    ({"discount_value": 20}, GOLD, 80000, (40000, 20000), (True, True), 16000, (40000, 20000)),
    (None, GOLD, 99999, (50000, 0), (True, True), 45000, (50000, 0)),
    (None, GOLD, PRICE, (500000, 20000), (True, True), 0, (95000, 0)),
    (None, GOLD, PRICE, (60000, 90000), (True, True), 0, (60000, 35000)),
    (None, GOLD, PRICE, (0, 500000), (True, True), 0, (0, 95000)),
], ids=[
    "both", "both and loyalty", "only affiliate", "only milestones", "none, on purpose", "sale", "rounded",
    "affiliate pays it all", "between the two", "milestones pay it all",
])
async def test_an_order_is_the_same_on_the_web_and_in_discord(
    clients, catalogue, running, with_tier, sale, tier, price, wallet, use, left, used,  # noqa: F811
):
    service = await catalogue(price_eu=99999 if price == 99999 else PRICE)
    if sale:
        await running(**sale)
    await with_tier(tier)
    affiliate, milestones = use

    await _fill(clients, *wallet)
    web = await _saved(clients, await clients.customer.post("/orders/", json={
        **_window(service, "eu", price), "use_affiliate_balance": affiliate, "use_loyalty_balance": milestones,
    }))
    after_web = await _have(clients)
    await _fill(clients, *wallet)
    quote = await _quote(clients, service, affiliate=affiliate, milestones=milestones)
    discord = await _saved(clients, await _confirm(clients, service, quote))
    after_discord = await _have(clients)
    await _fill(clients, *wallet)
    later = await _saved(clients, await _scheduled(clients, service, price, **_confirmed(quote)))

    def facts(order):
        return {**_facts(order), "balances": (order.affiliate_balance_used, order.loyalty_balance_used)}

    assert facts(web) == facts(discord) == facts(later)
    assert (web.total_gold, *facts(web)["balances"]) == (left, *used)
    assert web.booster_pay_base == left + sum(used)
    assert web.status == (OrderStatus.PENDING if left else OrderStatus.CONFIRMED)
    assert after_web == after_discord == await _have(clients) == (wallet[0] - used[0], wallet[1] - used[1])
    # What they read before ordering is what they got.
    assert (quote["price"], quote["to_pay"], quote["loyalty_discount_display"]) == (
        price, left, web.loyalty_discount_display
    )


async def test_asking_what_it_costs_takes_nothing(clients, catalogue, with_tier, told):  # noqa: F811
    service = await catalogue(price_eu=PRICE)
    await with_tier(GOLD)
    await _fill(clients, 40000, 20000)

    assert await _quote(clients, service, milestones=False) == {
        "price": PRICE, "loyalty_discount_gold": 5000, "loyalty_discount_display": "5% Gold tier discount (-5,000g)",
        "affiliate_balance": 40000, "loyalty_balance": 20000,
        "affiliate_balance_used": 40000, "loyalty_balance_used": 0, "to_pay": 55000,
    }
    assert (await _have(clients), await _orders(clients), told) == ((40000, 20000), 0, [])


async def test_only_the_bot_reads_the_balance_of_somebody(clients, catalogue):  # noqa: F811
    service = await catalogue(price_eu=PRICE)
    outsider = SimpleNamespace(bot=clients.customer, user=clients.user)

    assert (await _ask(outsider, service)).status_code == 401


async def test_who_has_no_account_has_no_balance(clients, catalogue, with_tier):  # noqa: F811
    service = await catalogue(price_eu=PRICE)
    await with_tier(BRONZE, percentage=10)

    answer = await _ask(clients, service, customer_discord_id=NEWCOMER)

    assert answer.json() == {
        "price": PRICE, "loyalty_discount_gold": 0, "loyalty_discount_display": None, "affiliate_balance": 0,
        "loyalty_balance": 0, "affiliate_balance_used": 0, "loyalty_balance_used": 0, "to_pay": PRICE,
    }
    assert not await clients.db.scalar(select(User.id).where(User.discord_id == NEWCOMER))


@pytest.mark.parametrize("changes, params, status, reason", [
    ({"is_active": False}, {}, 400, "Service is not available"),
    ({}, {"region": "kr"}, 400, "This service is not available in KR"),
    ({}, {"service_id": str(uuid.uuid4())}, 404, "Service not found"),
    ({"options": True}, {}, 400, "has options to choose (Runs)"),
], ids=["inactive", "not sold there", "unknown", "with options to choose"])
async def test_there_is_no_price_for_what_discord_does_not_sell(
    clients, catalogue, changes, params, status, reason,  # noqa: F811
):
    options = [ServiceOption(name="Runs", option_type=OptionType.NUMBER, sort_order=1, is_required=True)]
    service = await catalogue(*(options if changes.pop("options", None) else []), **changes)

    answer = await _ask(clients, service, **params)

    assert answer.status_code == status and reason in answer.json()["detail"], answer.text


# ------------------------------------------------------------------------------- nothing left to pay


async def test_an_order_that_the_balance_covers_is_confirmed_on_its_own(clients, catalogue):  # noqa: F811
    service = await catalogue(price_eu=PRICE)
    await _fill(clients, 60000, 60000)

    created = (await _confirm(clients, service, await _quote(clients, service))).json()

    assert (created["status"], created["total_gold"], created["paid_with_balance"]) == ("confirmed", 0, True)
    assert (created["affiliate_balance_used"], created["loyalty_balance_used"]) == (60000, 40000)
    assert created["payment_due_at"] is None
    read = (await clients.bot.get(f"/bot/orders/{created['order_number']}")).json()
    assert (read["affiliate_balance_used"], read["loyalty_balance_used"]) == (60000, 40000)

    order_id = uuid.UUID(created["id"])
    steps = (await clients.db.execute(
        select(OrderTransitionHistory.from_value, OrderTransitionHistory.to_value, OrderTransitionHistory.reason)
        .where(OrderTransitionHistory.order_id == order_id).order_by(OrderTransitionHistory.created_at)
    )).all()
    assert [tuple(step) for step in steps] == [(None, "pending", None), ("pending", "confirmed", "Paid in full with balance")]
    told = await clients.db.scalars(select(Notification.title).where(Notification.order_id == order_id))
    assert told.all() == ["Payment Confirmed"]
    # Only gold that somebody sent is in the ledger.
    assert not await clients.db.scalar(select(Transaction.id).where(Transaction.order_id == order_id))
    audit = dict((await clients.db.execute(
        select(AuditLog.action, AuditLog.details).where(AuditLog.resource_id == created["order_number"])
    )).tuples().all())
    assert audit.keys() == {AuditAction.ORDER_CREATED, AuditAction.PAYMENT_CONFIRMED}  # the staff finds both with its number
    paid = audit[AuditAction.PAYMENT_CONFIRMED]
    assert (paid["gold_amount"], paid["balance_used"]) == (0, PRICE)


async def test_what_is_left_waits_for_its_payment(clients, catalogue, add_receiver):  # noqa: F811
    await add_receiver()
    service = await catalogue(price_eu=PRICE)
    await _fill(clients, 60000)

    created = (await _confirm(clients, service, await _quote(clients, service))).json()

    assert (created["status"], created["total_gold"], created["paid_with_balance"]) == ("pending", 40000, False)
    assert created["payment_due_at"]


async def test_the_audit_log_says_the_same_of_both_sides(clients, catalogue, running, with_tier):  # noqa: F811
    service = await catalogue(price_eu=PRICE)
    await running(discount_value=20)
    await with_tier(GOLD)
    entries = []
    for confirm in (_window_order, _confirm):
        await _fill(clients, 40000, 20000)
        number = (await confirm(clients, service, await _quote(clients, service))).json()["order_number"]
        entry = await clients.db.scalar(select(AuditLog).where(
            AuditLog.resource_id == number, AuditLog.action == AuditAction.ORDER_CREATED,
        ))
        assert (entry.resource_type, entry.resource_name) == ("order", f"{number} - {service.name}")
        assert (str(entry.user_id), entry.user_role) == (str(clients.user.id), "customer")
        entries.append({name: value for name, value in entry.details.items() if name not in ("bundle_id", "character_name")})

    web, discord = entries
    assert discord == {**web, "source": "discord"}
    assert (web["affiliate_balance_used"], web["loyalty_balance_used"], web["loyalty_discount_gold"]) == (40000, 20000, 4000)


# ------------------------------------------------------------------------------ not what they confirmed


async def _window_order(clients, service, quote):  # noqa: F811
    """The order window sends what it showed too."""
    return await clients.customer.post("/orders/", json={
        **_window(service, "eu", quote["price"]), "expected_to_pay": quote["to_pay"],
        "use_affiliate_balance": True, "affiliate_balance_amount": quote["affiliate_balance_used"],
        "use_loyalty_balance": True, "loyalty_balance_amount": quote["loyalty_balance_used"],
    })


both_sides = pytest.mark.parametrize("confirm", [_window_order, _confirm], ids=["web", "Discord"])


@both_sides
@pytest.mark.parametrize("now, reason", [
    ((30000, 20000), "100,000g - 5,000g loyalty discount - 30,000g affiliate balance - 20,000g milestone balance = 45,000g"),
    ((40000, 0), "100,000g - 5,000g loyalty discount - 40,000g affiliate balance = 55,000g"),
    ((0, 0), "100,000g - 5,000g loyalty discount = 95,000g"),
], ids=["less affiliate", "no milestones", "none"])
async def test_less_balance_than_they_saw_is_refused_with_the_new_figures(
    clients, catalogue, with_tier, told, confirm, now, reason,  # noqa: F811
):
    service = await catalogue(price_eu=PRICE)
    await with_tier(GOLD)
    await _fill(clients, 40000, 20000)
    quote = await _quote(clients, service)
    await _fill(clients, *now)  # spent on the other side meanwhile

    refused = await confirm(clients, service, quote)

    assert refused.status_code == 409, refused.text
    assert refused.json()["detail"] == (
        f"What is left to pay has changed: {reason}. Nothing was ordered. Please check it and order again."
    )
    assert (await _have(clients), await _orders(clients), told) == (now, 0, [])


@both_sides
async def test_the_whole_price_is_said_without_a_sum(clients, catalogue, confirm):  # noqa: F811
    service = await catalogue(price_eu=PRICE)
    await _fill(clients, 40000)
    quote = await _quote(clients, service)
    await _fill(clients)

    assert (await confirm(clients, service, quote)).json()["detail"] == (
        "What is left to pay has changed: 100,000g. Nothing was ordered. Please check it and order again."
    )


@both_sides
async def test_a_smaller_discount_is_refused_too(clients, catalogue, with_tier, confirm):  # noqa: F811
    service = await catalogue(price_eu=PRICE)
    await with_tier(GOLD)
    await _fill(clients, 40000)
    quote = await _quote(clients, service)
    await with_tier(BRONZE)

    assert (await confirm(clients, service, quote)).status_code == 409
    assert (await _have(clients), await _orders(clients)) == ((40000, 0), 0)


@both_sides
async def test_more_balance_than_they_saw_stays_theirs(clients, catalogue, confirm):  # noqa: F811
    """They confirmed this much of each one. The rest is for another order."""
    service = await catalogue(price_eu=PRICE)
    await _fill(clients, 40000, 20000)
    quote = await _quote(clients, service)
    await _fill(clients, 70000, 90000)

    order = await _saved(clients, await confirm(clients, service, quote))

    assert (order.total_gold, order.affiliate_balance_used, order.loyalty_balance_used) == (40000, 40000, 20000)
    assert await _have(clients) == (30000, 70000)


@both_sides
async def test_a_better_discount_takes_less_balance(clients, catalogue, with_tier, confirm):  # noqa: F811
    service = await catalogue(price_eu=PRICE)
    await with_tier(BRONZE)
    await _fill(clients, 90000, 90000)
    quote = await _quote(clients, service)
    await with_tier(GOLD)

    order = await _saved(clients, await confirm(clients, service, quote))

    assert (order.total_gold, order.affiliate_balance_used, order.loyalty_balance_used) == (0, 90000, 5000)
    assert await _have(clients) == (0, 85000)


async def test_a_price_that_changed_is_refused_as_before(clients, catalogue):  # noqa: F811
    service = await catalogue(price_eu=PRICE)
    await _fill(clients, 40000)
    quote = await _quote(clients, service)
    service.price_eu = 120000
    await clients.db.commit()

    refused = await _confirm(clients, service, quote)

    assert (refused.status_code, refused.json()["detail"]) == (
        409, "The price is now 120,000g. Please check it and order again."
    )
    assert (await _have(clients), await _orders(clients)) == ((40000, 0), 0)


@pytest.mark.parametrize("missing", ["expected_to_pay", "order_id"])
async def test_no_balance_is_taken_without_what_the_customer_confirmed(clients, catalogue, missing):  # noqa: F811
    service = await catalogue(price_eu=PRICE)
    await _fill(clients, 40000)

    refused = await _confirm(clients, service, await _quote(clients, service), **{missing: None})

    assert refused.status_code == 422, refused.text
    assert (await _have(clients), await _orders(clients)) == ((40000, 0), 0)


# --------------------------------------------------------------------------------------------- once


async def test_an_order_asked_twice_is_one_order(clients, catalogue, told):  # noqa: F811
    """The first answer was lost, so the customer confirms again. They have gold for both."""
    service = await catalogue(price_eu=PRICE)
    await _fill(clients, 500000)
    asked = _confirmed(await _quote(clients, service))

    first = await _from_discord(clients, service, PRICE, **asked)
    second = await _from_discord(clients, service, PRICE, **asked)

    assert first.status_code == second.status_code == 200, second.text
    assert first.json() == second.json() and first.json()["id"] == asked["order_id"]
    assert (await _have(clients), await _orders(clients)) == ((400000, 0), 1)
    assert told == [str(clients.user.id)]
    third = await _from_discord(clients, service, PRICE, **{**asked, "order_id": str(uuid.uuid4())})
    assert third.json()["order_number"] != first.json()["order_number"]


async def test_the_order_of_somebody_else_is_not_given_away(clients, catalogue):  # noqa: F811
    service = await catalogue(price_eu=PRICE)
    await _fill(clients, 40000)
    asked = _confirmed(await _quote(clients, service))
    await _from_discord(clients, service, PRICE, **asked)

    other = await _from_discord(clients, service, PRICE, **{**asked, "discord_id": NEWCOMER})

    assert other.status_code == 409 and "WOW-" not in other.text


@pytest.fixture
async def apart(session_factory, test_app):
    """A customer whose requests have a connection each, as in production: the shared session of the tests hides it."""
    buyer = SimpleNamespace(id=uuid.uuid4(), discord_id=f"9{uuid.uuid4().int % 10**17:017d}")
    async with session_factory() as session:
        session.add(User(
            id=buyer.id, discord_id=buyer.discord_id, discord_username="TwoSides", role=UserRole.CUSTOMER,
            roles=["customer"], is_guild_member=True,
        ))
        await session.flush()
        session.add(Affiliate(user_id=buyer.id, referral_code=f"TWO{buyer.id.hex[:6].upper()}", is_active=True))
        await session.commit()

    async def own_session():
        async with session_factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    test_app.dependency_overrides[get_db] = own_session
    transport = httpx.ASGITransport(app=test_app)
    async with (
        session_factory() as db,
        httpx.AsyncClient(transport=transport, base_url="http://localhost", headers={
            "Authorization": "Bearer " + make_token(buyer.discord_id),
        }) as customer,
        httpx.AsyncClient(transport=transport, base_url="http://localhost", headers={
            "X-Bot-Key": "test-bot-api-key-12345",
        }) as discord,
    ):
        yield SimpleNamespace(customer=customer, bot=discord, db=db, user=buyer, session=session_factory)
        await db.rollback()
    async with session_factory() as session:
        orders = select(Order.id).where(Order.customer_id == buyer.id)
        numbers = select(Order.order_number).where(Order.customer_id == buyer.id)
        await session.execute(delete(Notification).where(Notification.user_id == buyer.id))
        await session.execute(delete(AuditLog).where(
            AuditLog.resource_id.in_(numbers) | AuditLog.resource_name.in_(numbers) | (AuditLog.user_id == buyer.id)
        ))
        await session.execute(delete(OrderTransitionHistory).where(OrderTransitionHistory.order_id.in_(orders)))
        await session.execute(delete(Order).where(Order.customer_id == buyer.id))
        await session.execute(delete(Affiliate).where(Affiliate.user_id == buyer.id))
        await session.execute(delete(User).where(User.id == buyer.id))
        await session.commit()


def _together(monkeypatch) -> None:
    """Both requests have arrived before either of them works out its price."""
    both, price = asyncio.Barrier(2), crud.charge_order_total

    async def charge(*args, **kwargs):
        await asyncio.wait_for(both.wait(), timeout=10)
        return await price(*args, **kwargs)

    async def quiet(*args, **kwargs):
        return None

    monkeypatch.setattr(crud, "charge_order_total", charge)
    monkeypatch.setattr(bot, "charge_order_total", charge)
    monkeypatch.setattr(crud, "open_payment_ticket", quiet)


@pytest.mark.parametrize("wallet", [(60000, 0), (0, 60000), (30000, 30000)], ids=["affiliate", "milestones", "both"])
async def test_two_orders_at_once_one_from_each_side_never_use_the_same_gold(
    apart, test_service, monkeypatch, wallet,
):
    """60,000 of balance and a service of 50,000: each side read that it pays for all of it."""
    await _fill(apart, *wallet)
    quote = await _quote(apart, test_service)
    assert quote["to_pay"] == 0
    _together(monkeypatch)

    answers = await asyncio.gather(
        _window_order(apart, test_service, quote), _confirm(apart, test_service, quote),
    )

    assert sorted(answer.status_code for answer in answers) == [200, 409], [answer.text for answer in answers]
    assert sum(await _have(apart)) == 10000
    used = (await apart.db.scalars(
        select(Order.affiliate_balance_used + Order.loyalty_balance_used).where(Order.customer_id == apart.user.id)
    )).all()
    assert used == [50000]


async def test_the_same_order_asked_twice_at_once_is_one(apart, test_service):
    """The bot stopped waiting for the first answer and asks again while the API still works on it."""
    await _fill(apart, 60000)
    asked = _confirmed(await _quote(apart, test_service))

    answers = await asyncio.gather(*(_from_discord(apart, test_service, 50000, **asked) for _ in range(3)))

    # With less balance now, the late ones must not read that their order was refused.
    assert [answer.status_code for answer in answers] == [200] * 3, [answer.text for answer in answers]
    assert {answer.json()["id"] for answer in answers} == {asked["order_id"]}
    assert (await _have(apart), await _orders(apart)) == ((10000, 0), 1)


@both_sides
async def test_the_web_hears_it_when_it_can_already_read_it(apart, test_service, monkeypatch, confirm):
    """A page asks as soon as it hears: before the end of the transaction it would read the old balance."""
    async def quiet(*args, **kwargs):
        return None

    async def send_personal(message, user_id):
        if message["type"] == "balance_update":
            async with apart.session() as page:
                read.append(await page.scalar(select(Affiliate.available_balance).where(Affiliate.user_id == apart.user.id)))
        return set()

    read = []
    monkeypatch.setattr(crud, "open_payment_ticket", quiet)
    monkeypatch.setattr(manager, "send_personal", send_personal)
    await _fill(apart, 40000)

    order = (await confirm(apart, test_service, await _quote(apart, test_service))).json()
    assert read == [0]
    cancelled = await apart.bot.patch(
        f"/bot/orders/{order['order_number']}", params={"admin_discord_id": "900000000000100003"}, json={"status": "cancelled"},
    )

    assert cancelled.status_code == 200 and read == [0, 40000]


@pytest.fixture
async def friend(apart, test_service):
    """Somebody whom the customer referred: one of their orders has just been completed, and another one paid its commission."""
    friend = SimpleNamespace(id=uuid.uuid4(), completed=uuid.uuid4(), rewarded=uuid.uuid4())
    async with apart.session() as session:
        session.add(User(
            id=friend.id, discord_id=f"8{uuid.uuid4().int % 10**17:017d}", discord_username="Referred",
            role=UserRole.CUSTOMER, roles=["customer"],
        ))
        await session.flush()
        account = await session.scalar(select(Affiliate.id).where(Affiliate.user_id == apart.user.id))
        referral = AffiliateReferral(affiliate_id=account, referred_user_id=friend.id, referral_code_used="TWO")
        session.add(referral)
        session.add_all(Order(
            id=order_id, order_number=f"BAL-{order_id.hex[:8]}", verification_code=f"BAL-{order_id.hex[8:16]}",
            customer_id=friend.id, service_id=test_service.id, total_gold=PRICE, character_name="Thrall", character_realm="Draenor", region=Region.EU,
            faction=Faction.HORDE, status=OrderStatus.COMPLETED,
        ) for order_id in (friend.completed, friend.rewarded))
        await session.flush()
        session.add(AffiliateEarning(
            affiliate_id=account, referral_id=referral.id, order_id=friend.rewarded, order_gold=PRICE,
            commission_rate=5, commission_gold=5000,
        ))
        await session.commit()
    yield friend
    async with apart.session() as session:
        await session.execute(delete(AffiliateEarning).where(AffiliateEarning.order_id.in_([friend.completed, friend.rewarded])))
        await session.execute(delete(AffiliateReferral).where(AffiliateReferral.referred_user_id == friend.id))
        await session.execute(delete(CustomerMilestoneAchievement).where(CustomerMilestoneAchievement.user_id == apart.user.id))
        await session.execute(delete(Order).where(Order.customer_id == friend.id))
        await session.execute(delete(User).where(User.id == friend.id))
        await session.commit()


async def _milestone(db, apart, friend):
    achievement = CustomerMilestoneAchievement(
        user_id=apart.user.id, milestone=CustomerMilestone.FIRST_ORDER, reward_type="bonus_gold", reward_value=25000,
    )
    db.add(achievement)
    await apply_milestone_reward(db, achievement)


async def _commission(db, apart, friend):
    earning = await marketing_service.process_affiliate_commission(db, friend.completed, friend.id, PRICE)
    assert earning.commission_gold == 5000


async def _commission_taken_back(db, apart, friend):
    assert await marketing_service.reverse_affiliate_commission(db, friend.rewarded)


@pytest.mark.parametrize("change, wallet, left", [
    (_milestone, (0, 120000), (0, 45000)), (_commission, (120000, 0), (25000, 0)),
    (_commission_taken_back, (120000, 0), (15000, 0)),
], ids=["milestone", "commission", "commission taken back"])
async def test_a_balance_that_changes_while_they_order_keeps_both_changes(
    apart, friend, test_service, monkeypatch, change, wallet, left,
):
    """One order of 50,000 after the other side read the account, and another one before it saves what it adds."""
    async def order():
        return await _confirm(apart, test_service, await _quote(apart, test_service))

    await _fill(apart, *wallet)
    late = []
    async with apart.session() as other:
        held = [await other.scalar(select(User).where(User.id == apart.user.id)),
                await other.scalar(select(Affiliate).where(Affiliate.user_id == apart.user.id))]
        assert (await order()).status_code == 200
        flush = other.flush

        async def meanwhile(*args):
            if not late:
                late.append(asyncio.create_task(order()))
                await asyncio.wait(late, timeout=0.5)  # it has to wait for the end of this transaction
            await flush(*args)

        monkeypatch.setattr(other, "flush", meanwhile)
        await change(other, apart, friend)
        await other.commit()
        assert held and (await late[0]).status_code == 200, late[0].result().text

    assert await _have(apart) == left


# -------------------------------------------------------------------------------------- given back


async def _customer_cancels(clients, order):  # noqa: F811
    return await clients.customer.post(f"/orders/{order['id']}/cancel")


async def _bot_cancels(clients, order):  # noqa: F811
    return await clients.bot.patch(f"/bot/orders/{order['order_number']}", json={"status": "cancelled"})


async def _admin_cancels(clients, order):  # noqa: F811
    return await clients.admin.patch(f"/orders/{order['id']}", json={"status": "cancelled"})


async def _admin_overrides(clients, order):  # noqa: F811
    return await clients.admin.post(f"/admin/orders/{order['id']}/override-status", json={
        "status": "cancelled", "reason": "The customer asked for it",
    })


async def _nobody_pays(clients, order):  # noqa: F811
    await clients.db.execute(
        update(Order).where(Order.id == uuid.UUID(order["id"])).values(
            payment_due_at=_utc_now_naive(), pay_to_character="Bankalt",
        )
    )
    await clients.db.commit()
    await main.run_payment_deadlines(clients.db)


@pytest.mark.parametrize("cancel, wallet", [
    (_customer_cancels, (40000, 20000)), (_bot_cancels, (40000, 20000)), (_admin_cancels, (40000, 20000)),
    (_admin_overrides, (40000, 20000)), (_nobody_pays, (40000, 20000)),
    (_bot_cancels, (90000, 90000)), (_admin_cancels, (90000, 90000)), (_admin_overrides, (90000, 90000)),
], ids=[
    "customer", "bot", "admin", "override", "deadline", "bot, all paid", "admin, all paid", "override, all paid",
])
async def test_cancelling_gives_it_back_once_by_any_way(clients, catalogue, told, cancel, wallet):  # noqa: F811
    service = await catalogue(price_eu=PRICE)
    await _fill(clients, *wallet)
    order = (await _confirm(clients, service, await _quote(clients, service))).json()
    assert await _have(clients) != wallet and told == [str(clients.user.id)]

    for _ in range(2):
        await cancel(clients, order)

    saved = await clients.db.get(Order, uuid.UUID(order["id"]), populate_existing=True)
    assert saved.status == OrderStatus.CANCELLED
    assert await _have(clients) == wallet
    assert told == [str(clients.user.id)] * 2
    # The next menu of Discord has it again.
    quote = await _quote(clients, service)
    assert (quote["affiliate_balance"], quote["loyalty_balance"]) == wallet


async def test_an_order_without_balance_changes_none(clients, catalogue, told):  # noqa: F811
    service = await catalogue(price_eu=PRICE)
    await _fill(clients, 40000)

    order = (await _from_discord(clients, service, PRICE)).json()
    await _bot_cancels(clients, order)

    assert (told, await _have(clients)) == ([], (40000, 0))


async def test_a_page_that_cannot_be_told_does_not_undo_the_order(clients, catalogue, monkeypatch):  # noqa: F811
    async def broken(message, user_id):
        raise RuntimeError("no live connection today")

    monkeypatch.setattr(manager, "send_personal", broken)
    service = await catalogue(price_eu=PRICE)
    await _fill(clients, 40000)

    created = await _confirm(clients, service, await _quote(clients, service))

    assert (created.status_code, await _have(clients)) == (200, (0, 0))


async def test_what_is_spent_on_the_web_is_what_discord_shows(clients, catalogue, told):  # noqa: F811
    service = await catalogue(price_eu=PRICE)
    await _fill(clients, 40000, 20000)

    await clients.customer.post("/orders/", json={
        **CHARACTER, "service_id": str(service.id), "use_affiliate_balance": True,
    })

    quote = await _quote(clients, service)
    assert (quote["affiliate_balance"], quote["loyalty_balance"], told) == (0, 20000, [str(clients.user.id)])


# ------------------------------------------------------------------------------ who has none to use


@pytest.mark.parametrize("order", [
    {"service_id": None, "service_name": "[CUSTOM] A raid"},
    {"service_id": None, "service_name": "[ADVERTISER] A raid", "advertiser_discord_id": "900000000000000999"},
    {"advertiser_discord_id": "900000000000000999"},
], ids=["custom", "advertiser", "advertiser with a service"])
async def test_an_agreed_price_takes_no_balance(clients, catalogue, order):  # noqa: F811
    """An advertiser writes the Discord id of their customer: that is not the customer asking to use their gold."""
    service = await catalogue(price_eu=PRICE)
    await _fill(clients, 40000)

    refused = await _confirm(clients, service, await _quote(clients, service), **order)

    assert refused.status_code == 422, refused.text
    assert (await _have(clients), await _orders(clients)) == ((40000, 0), 0)


async def test_who_has_no_account_uses_none(clients, catalogue):  # noqa: F811
    """There is nothing to use, and the order must not make them an account on its way to be refused."""
    service = await catalogue(price_eu=PRICE)
    await _fill(clients, 40000)
    asked = _confirmed(await _quote(clients, service))

    refused = await _from_discord(clients, service, PRICE, **asked, discord_id=NEWCOMER)

    assert refused.status_code == 403 and "Sign in there once" in refused.json()["detail"], refused.text
    assert not await clients.db.scalar(select(User.id).where(User.discord_id == NEWCOMER))
    assert not await clients.db.scalar(select(Order.id).where(Order.id == uuid.UUID(asked["order_id"])))


async def test_a_suspended_account_uses_none(clients, catalogue):  # noqa: F811
    """As on the web, where it cannot even open the order window."""
    service = await catalogue(price_eu=PRICE)
    await _fill(clients, 40000)
    quote = await _quote(clients, service)
    await clients.db.execute(update(User).where(User.id == clients.user.id).values(is_banned=True))
    await clients.db.commit()

    for refused in (await _ask(clients, service), await _confirm(clients, service, quote)):
        assert (refused.status_code, refused.json()["detail"]) == (403, "Your account has been suspended")
    assert (await _have(clients), await _orders(clients)) == ((40000, 0), 0)
