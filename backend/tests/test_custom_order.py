"""The "Custom Order" button of Discord: the order waits for its price, and it is not paid until it has one."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from app.config import get_settings
from app.models.notification import Notification, NotificationType
from app.models.order import Order, OrderStatus, OrderTransitionHistory, _utc_now_naive
from app.models.transaction import Transaction
from app.models.user import User
from tests.test_payment_deadline import add_receiver  # noqa: F401  a fixture

pytestmark = pytest.mark.asyncio(loop_scope="session")

REQUEST = "Heroic raid with loot, on two evenings.\n" + "We need a tank, a healer and all the bosses. " * 10
NEWCOMER = "900000000000000888"
ADMIN = "900000000000100003"
# Key by key what CustomOrderModal sends: bot/tests/test_custom_order.py checks the same payload in the form.
FORM = {
    "discord_id": NEWCOMER,
    "discord_username": "newcomer",
    "discord_avatar": "https://cdn.discordapp.com/embed/avatars/0.png",
    "service_name": f"[CUSTOM] {REQUEST}",
    "character_name": "Thrall",
    "character_realm": "Draenor",
    "region": "eu",
    "faction": "horde",
    "notes": "After 20:00, please",
    "total_gold": 0,
}
NEEDS_PRICE = "This order needs a price. Only a custom request can wait for one."
NEGATIVE = "The price cannot be negative"
PRICE_NOW = "The price is now 50,000g. Please check it and order again."
NO_PRICE = "This order has no price yet. It needs one before it can be paid or confirmed."


@pytest.fixture
def clients(customer_client, admin_client, bot_client):
    return SimpleNamespace(customer=customer_client, admin=admin_client, bot=bot_client)


@pytest.fixture
def ask(clients, db_session):
    """Send the form. Tells the order as it is saved."""
    async def run(**changes) -> Order:
        response = await clients.bot.post("/bot/orders", json={**FORM, **changes})
        assert response.status_code == 200, response.text
        return await db_session.scalar(select(Order).where(Order.order_number == response.json()["order_number"]))
    return run


# ------------------------------------------------------------------ the request


async def test_the_form_creates_an_order_that_waits_for_its_price(clients, db_session):
    response = await clients.bot.post("/bot/orders", json=FORM)

    assert response.status_code == 200, response.text
    created = response.json()
    assert (created["status"], created["total_gold"], created["payment_due_at"]) == ("pending", 0, None)
    order = await db_session.scalar(select(Order).where(Order.order_number == created["order_number"]))
    assert order.payment_due_at is None and order.service_id is None
    # Whoever sets the price reads the whole request, not its first line.
    assert order.notes == f"Custom Request: {REQUEST}\n\nAfter 20:00, please"

    read = (await clients.bot.get(f"/bot/orders/{order.order_number}")).json()
    listed, = (await clients.bot.get("/bot/orders", params={"customer_discord_id": NEWCOMER})).json()["orders"]
    assert read["needs_price"] is listed["needs_price"] is created["needs_price"] is True
    assert read["service_name"] == listed["service_name"] == "[Custom] Heroic raid with loot, on two evenings."


def _in_two_days() -> str:
    return (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()


def _catalogue(service) -> dict:
    return {"service_id": str(service.id), "service_name": service.name}


def _catalogue_by_name(service) -> dict:
    return {"service_name": service.name}


def _advertiser(service) -> dict:
    return {"service_name": "[ADVERTISER] A raid", "advertiser_discord_id": "900000000000000999"}


def _scheduled(service) -> dict:
    # Its price there is 0, so "the current regional price" would accept it.
    assert service.get_price("kr") == 0
    return {**_catalogue(service), "region": "kr", "scheduled_for": _in_two_days()}


def _custom(service) -> dict:
    return {}


@pytest.mark.parametrize("order, price, status, reason", [
    # Zero can be the price of a sale, so whoever sends it is told the price of now.
    (_catalogue, 0, 409, PRICE_NOW),
    (_catalogue_by_name, 0, 409, PRICE_NOW),
    (_advertiser, 0, 422, NEEDS_PRICE),
    (_scheduled, 0, 422, NEEDS_PRICE),
    (_custom, -1, 422, NEGATIVE),
    (_catalogue, -1, 422, NEGATIVE),
    (_advertiser, -1, 422, NEGATIVE),
    (_scheduled, -1, 422, NEGATIVE),
], ids=lambda value: getattr(value, "__name__", None))
async def test_any_other_order_needs_a_price(order, price, status, reason, clients, db_session, test_service):
    orders = await db_session.scalar(select(func.count(Order.id)))

    response = await clients.bot.post("/bot/orders", json={**FORM, **order(test_service), "total_gold": price})

    assert response.status_code == status
    assert response.json()["detail"] == reason  # a text: a list of fields says nothing to the customer
    assert await db_session.scalar(select(func.count(Order.id))) == orders
    assert await db_session.scalar(select(func.count(User.id)).where(User.discord_id == NEWCOMER)) == 0


async def test_for_everybody_it_is_only_a_custom_order(ask, clients, db_session, customer_user, test_service):
    """What somebody asked for is for them and for who works here. A message that everybody reads has a name of its own for it."""
    order = await ask(service_name="[CUSTOM] All of https://boost.test")
    bought = Order(
        order_number="WOW-PUB1", verification_code="IB-PUBLIC1", customer_id=customer_user.id, service_id=test_service.id, status=OrderStatus.PENDING, total_gold=5,
        character_name="Thrall", character_realm="Draenor", faction=order.faction, region=order.region, created_at=_utc_now_naive(), updated_at=_utc_now_naive(),
    )
    db_session.add(bought)
    await db_session.commit()

    listed = {one["order_number"]: one for one in (await clients.bot.get("/bot/orders", params={"status": "pending"})).json()["orders"]}
    for number, name, public in (
        (order.order_number, "[Custom] All of https://boost.test", "Custom Order"), ("WOW-PUB1", test_service.name, test_service.name),
    ):
        for one in (listed[number], (await clients.bot.get(f"/bot/orders/{number}")).json()):
            assert (one["service_name"], one["public_name"]) == (name, public)


async def test_a_custom_request_cannot_be_scheduled_without_a_price(clients, db_session):
    orders = await db_session.scalar(select(func.count(Order.id)))

    response = await clients.bot.post("/bot/orders", json={**FORM, "scheduled_for": _in_two_days()})

    assert response.status_code == 422
    assert response.json()["detail"] == "Select an active service at its current regional price"
    assert await db_session.scalar(select(func.count(Order.id))) == orders


# ------------------------------------------------------------------- its life


async def test_it_gets_a_price_is_paid_and_goes_to_the_roll(ask, clients, db_session, add_receiver):  # noqa: F811
    await add_receiver()
    order = await ask()
    number = order.order_number
    start_roll = {"roll_duration_minutes": 60}
    assert (await clients.bot.post(f"/bot/orders/{number}/start-roll", json=start_roll)).status_code == 400

    # /admin setprice
    assert (await clients.bot.patch(f"/bot/orders/{number}", json={"total_gold": 90000})).status_code == 200

    priced = (await clients.bot.get(f"/bot/orders/{number}")).json()
    due = datetime.fromisoformat(priced["payment_due_at"]) - _utc_now_naive()
    hours = timedelta(hours=get_settings().payment_deadline_hours)
    assert hours - timedelta(minutes=1) < due <= hours
    assert (priced["status"], priced["total_gold"], priced["needs_price"]) == ("pending", 90000, False)
    told, = await db_session.scalars(select(Notification).where(Notification.order_id == order.id))
    assert told.type == NotificationType.PRICE_SET and "90,000g" in told.message

    # /admin confirm
    paid = (await clients.bot.post("/bot/transactions", json={
        "order_number": number, "gold_amount": 90000, "paid_by_discord_id": NEWCOMER,
        "character_received": "Bank", "realm_received": "Draenor", "without_code": True, "payment_method": "trade", "arrived_before": 0,
        "confirmed_by_discord_id": ADMIN, "notes": "Confirmed by Admin",
    })).json()
    assert (paid["order_status"], paid["fully_paid"]) == ("confirmed", True)

    # The order check of the bot opens the roll of every confirmed order.
    waiting = (await clients.bot.get("/bot/orders", params={"status": "confirmed"})).json()["orders"]
    assert number in [listed["order_number"] for listed in waiting]
    rolling = await clients.bot.post(f"/bot/orders/{number}/start-roll", json=start_roll)
    assert rolling.status_code == 200, rolling.text
    assert rolling.json()["booster_earnings"] == 58500
    await db_session.refresh(order)
    assert order.status == OrderStatus.ROLLING


# ----------------------------------------------- nothing paid of nothing due is not paid

TRADE = {"gold_amount": 5000, "arrived_before": 0, "character_received": "Bank", "realm_received": "Draenor", "without_code": True}


async def _marked_as_sent(clients, order):
    return await clients.customer.post(f"/orders/{order.id}/submit-payment")


async def _confirmed_in_the_panel(clients, order):
    order.payment_submitted_at = _utc_now_naive()  # as it could be before this rule
    return await clients.admin.post(f"/admin/orders/{order.id}/confirm-payment", json={"without_code": True, "left": order.total_gold})


async def _status_changed_in_the_panel(clients, order):
    return await clients.admin.patch(f"/orders/{order.id}", json={"status": "confirmed"})


async def _status_forced_in_the_panel(clients, order):
    return await clients.admin.post(
        f"/admin/orders/{order.id}/override-status", json={"status": "confirmed", "reason": "Paid, I think"}
    )


async def _status_changed_by_the_bot(clients, order):
    return await clients.bot.patch(f"/bot/orders/{order.order_number}", json={"status": "confirmed"})


async def _payment_from_discord(clients, order, **price):
    return await clients.bot.post("/bot/transactions", json={
        **TRADE, "order_number": order.order_number, "confirmed_by_discord_id": ADMIN, **price,
    })


async def _payment(clients, order, **price):
    return await clients.admin.post("/transactions", json={**TRADE, "order_id": str(order.id), **price})


@pytest.mark.parametrize("take_as_paid", [
    _marked_as_sent, _confirmed_in_the_panel, _status_changed_in_the_panel, _status_forced_in_the_panel,
    _status_changed_by_the_bot, _payment_from_discord, _payment,
])
async def test_an_order_without_a_price_is_not_paid(take_as_paid, ask, clients, db_session, customer_user):
    """Its customer sees it on the web too, and the staff in both places."""
    order = await ask(discord_id=customer_user.discord_id)

    response = await take_as_paid(clients, order)

    # Not 409: the panel of the web takes it for a change by another admin and hides the reason.
    assert response.status_code == 400, response.text
    assert response.json()["detail"] == NO_PRICE
    await db_session.rollback()  # get_db does it with every refusal. The session of the tests does not.
    await db_session.refresh(order)
    assert (order.status, order.gold_paid) == (OrderStatus.PENDING, 0)
    assert await db_session.scalar(select(func.count(Transaction.id)).where(Transaction.order_id == order.id)) == 0
    # Only that it was made
    assert (await db_session.scalars(
        select(OrderTransitionHistory.to_value).where(OrderTransitionHistory.order_id == order.id)
    )).all() == ["pending"]
    if take_as_paid is _marked_as_sent:
        assert order.payment_submitted_at is None


@pytest.mark.parametrize("pay", [_payment_from_discord, _payment])
async def test_an_order_confirmed_before_this_rule_still_takes_payments(pay, ask, clients, db_session):
    order = await ask()
    order.status = OrderStatus.CONFIRMED
    await db_session.commit()

    assert (await pay(clients, order)).status_code == 200

    await db_session.refresh(order)
    assert (order.status, order.gold_paid) == (OrderStatus.CONFIRMED, 5000)


@pytest.mark.parametrize("pay", [_payment_from_discord, _payment])
async def test_the_price_can_arrive_with_the_payment(pay, ask, clients, db_session):
    order = await ask()

    assert (await pay(clients, order, total_gold=5000)).status_code == 200

    await db_session.refresh(order)
    assert (order.status, order.total_gold, order.gold_paid) == (OrderStatus.CONFIRMED, 5000, 5000)


@pytest.mark.parametrize("values", [
    {"affiliate_balance_used": 50000}, {"loyalty_balance_used": 50000}, {"loyalty_discount_gold": 50000},
    {"service": True},
], ids=["affiliate balance", "loyalty balance", "discount", "a free service"])
async def test_an_order_that_costs_nothing_is_confirmed_as_before(values, ask, clients, db_session, test_service):
    """It had a price, or it is a service of the catalogue: nobody has to quote it."""
    order = await ask()
    if values.pop("service", None):
        values = {"service_id": test_service.id}
    for name, value in values.items():
        setattr(order, name, value)
    await db_session.commit()

    assert (await _status_forced_in_the_panel(clients, order)).status_code == 200

    await db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED
