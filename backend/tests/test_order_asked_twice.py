"""The answer to an order can be lost: the customer presses again, and there is one order.

The page names the order before it asks for it, as the bot does (test_discord_balance.py has its side).
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime

import pytest
from sqlalchemy import select

from app.main import cancel_unpaid_orders
from app.models.marketing import Bundle, BundleItem
from app.models.order import Order, OrderStatus
from app.routers import advertiser
from app.routers.orders import crud
from app.websocket import manager
from tests.conftest import make_token
from tests.test_discord_balance import PRICE, _fill, _have, _orders, apart, told  # noqa: F401  the last two are fixtures
from tests.test_order_price import CHARACTER
from tests.test_sales_everywhere import catalogue, clients  # noqa: F401  fixtures


@pytest.fixture
def tickets(monkeypatch):
    """The payment tickets that the checkout asks the bot for."""
    asked = []

    async def created(_db, order, _service_name):
        asked.append(order.order_number)

    for page in (crud, advertiser):
        monkeypatch.setattr(page, "open_payment_ticket", created)
    return asked


@pytest.fixture
def announced(monkeypatch):
    numbers = []

    async def new_order(order):
        numbers.append(order["order_number"])

    monkeypatch.setattr(manager, "notify_new_order", new_order)
    return numbers


async def _bundle(clients, *services) -> Bundle:  # noqa: F811
    row = Bundle(
        id=uuid.uuid4(), name="Twice", description="One run", discount_type="percentage", discount_value=10,
        price_eu=80000, is_active=True, times_purchased=0,
        items=[BundleItem(service_id=service.id, quantity=1, sort_order=n) for n, service in enumerate(services)],
    )
    clients.db.add(row)
    await clients.db.commit()
    return row


async def _asked(clients, service, what: str) -> dict:  # noqa: F811
    """What each page of the web sends."""
    order = {**CHARACTER, "notes": "After 20:00", "order_id": str(uuid.uuid4())}
    if what == "a bundle":
        return {**order, "bundle_id": str((await _bundle(clients, service)).id)}
    return {**order, "service_id": str(service.id) if what == "a service" else None}


@pytest.mark.parametrize("what", ["a service", "a bundle", "a custom request"])
async def test_an_order_asked_twice_is_one_order(clients, catalogue, tickets, announced, what):  # noqa: F811
    asked = await _asked(clients, await catalogue(price_eu=PRICE), what)

    first = await clients.customer.post("/orders/", json=asked)
    second = await clients.customer.post("/orders/", json=asked)

    assert first.status_code == second.status_code == 200, second.text
    assert first.json() == second.json() and first.json()["id"] == asked["order_id"]
    assert await _orders(clients) == 1
    assert tickets == announced == [first.json()["order_number"]]


async def test_the_balance_is_taken_once(clients, catalogue, told):  # noqa: F811
    """After the first order the page reads what is left of the balance, so it does not send the same figures again."""
    service = await catalogue(price_eu=PRICE)
    await _fill(clients, 150000)
    asked = {
        **CHARACTER, "service_id": str(service.id), "order_id": str(uuid.uuid4()), "use_affiliate_balance": True,
        "affiliate_balance_amount": PRICE, "expected_to_pay": 0,
    }

    first = await clients.customer.post("/orders/", json=asked)
    again = await clients.customer.post("/orders/", json={
        **asked, "affiliate_balance_amount": 50000, "expected_to_pay": 50000,
    })

    assert again.status_code == 200 and again.json() == first.json(), again.text
    assert (await _have(clients), await _orders(clients)) == ((50000, 0), 1)
    assert told == [str(clients.user.id)]


async def test_asked_twice_at_once_is_one(apart, test_service, tickets):  # noqa: F811
    await _fill(apart, 60000)
    asked = {
        **CHARACTER, "service_id": str(test_service.id), "order_id": str(uuid.uuid4()), "use_affiliate_balance": True,
        "affiliate_balance_amount": 50000, "expected_to_pay": 0,
    }

    answers = await asyncio.gather(*(apart.customer.post("/orders/", json=asked) for _ in range(3)))

    # With less balance now, the late ones must not read that their order was refused.
    assert [answer.status_code for answer in answers] == [200] * 3, [answer.text for answer in answers]
    assert {answer.json()["id"] for answer in answers} == {asked["order_id"]}
    assert (await _have(apart), await _orders(apart)) == ((10000, 0), 1)


@pytest.mark.parametrize("change", [
    {"region": "us"}, {"character_name": "Anothername"}, {"character_realm": "Illidan"}, {"faction": "alliance"},
    {"notes": "In the morning"}, {"notes": "20:00"}, {"notes": None}, {"service_id": None}, {"character_class": "mage"},
], ids=lambda change: next(iter(change)))
async def test_another_order_is_not_answered_with_the_first_one(clients, catalogue, tickets, change):  # noqa: F811
    """The answer was lost, and the customer corrected the form before pressing again. They have to know that the first
    order is there: neither a second one nor a confirmation of what they did not ask now."""
    asked = await _asked(clients, await catalogue(price_eu=PRICE, price_us=PRICE), "a service")
    number = (await clients.customer.post("/orders/", json=asked)).json()["order_number"]

    refused = await clients.customer.post("/orders/", json={**asked, **change})

    assert refused.status_code == 409, refused.text
    assert refused.json()["detail"].startswith(f"Your order {number} was already created")
    assert (await _orders(clients), tickets) == (1, [number])


@pytest.mark.parametrize("before, now", [("After 20:00", "20:00"), ("After 20:00", None), (None, "20:00"), (None, "Twice run")])
async def test_a_bundle_with_other_notes_is_another_order(clients, catalogue, tickets, before, now):  # noqa: F811
    """Its order says what it includes before what the customer wrote."""
    bundle = await _bundle(clients, await catalogue(name="Twice run", price_eu=PRICE))
    asked = {**CHARACTER, "bundle_id": str(bundle.id), "order_id": str(uuid.uuid4()), "notes": before}

    first, same, other = [
        await clients.customer.post("/orders/", json={**asked, "notes": notes}) for notes in (before, before, now)
    ]

    assert (first.status_code, same.status_code, other.status_code) == (200, 200, 409), other.text
    assert same.json() == first.json() and await _orders(clients) == 1


@pytest.mark.parametrize("by", ["the customer", "its deadline"])
async def test_an_order_that_was_cancelled_meanwhile_is_not_given_as_a_new_one(clients, catalogue, tickets, by):  # noqa: F811
    """The customer saw it in Discord and cancelled it, or did not pay it in time. The page would ask for its gold."""
    asked = await _asked(clients, await catalogue(price_eu=PRICE), "a service")
    made = (await clients.customer.post("/orders/", json=asked)).json()
    if by == "the customer":
        assert (await clients.customer.post(f"/orders/{made['id']}/cancel")).status_code == 200
    else:
        order = await clients.db.get(Order, uuid.UUID(made["id"]))
        order.payment_due_at, order.pay_to_character = datetime(2026, 1, 1), "Bankalt"
        await clients.db.commit()
        assert len(await cancel_unpaid_orders(clients.db)) == 1

    refused = await clients.customer.post("/orders/", json=asked)

    assert refused.status_code == 409, refused.text
    assert refused.json()["detail"] == (
        f"Your order {made['order_number']} was created, and it is cancelled now. To order again, load the page again"
    )
    assert (await _orders(clients), tickets) == (1, [made["order_number"]])


async def test_the_order_of_somebody_else_is_not_given_away(clients, catalogue, booster_user):  # noqa: F811
    asked = await _asked(clients, await catalogue(price_eu=PRICE), "a service")
    await clients.customer.post("/orders/", json=asked)

    other = await clients.customer.post(
        "/orders/", json=asked, headers={"Authorization": f"Bearer {make_token(booster_user.discord_id)}"},
    )

    assert other.status_code == 409 and "WOW-" not in other.text


async def test_a_refused_order_can_be_asked_again(clients, catalogue):  # noqa: F811
    """The price changed: nothing was made, and the same page orders with the new one."""
    asked = await _asked(clients, await catalogue(price_eu=PRICE), "a service")

    refused = await clients.customer.post("/orders/", json={**asked, "expected_price": 5})
    made = await clients.customer.post("/orders/", json={**asked, "expected_price": PRICE})

    assert (refused.status_code, made.status_code) == (409, 200), made.text
    assert await clients.db.scalar(select(Order.id).where(Order.customer_id == clients.user.id)) == uuid.UUID(asked["order_id"])


async def test_without_a_name_each_one_is_an_order(clients, catalogue):  # noqa: F811
    """A page that was open since before this rule."""
    asked = await _asked(clients, await catalogue(price_eu=PRICE), "a service")
    del asked["order_id"]

    numbers = {(await clients.customer.post("/orders/", json=asked)).json()["order_number"] for _ in range(2)}

    assert len(numbers) == 2


async def test_the_name_has_to_be_an_id(clients, catalogue):  # noqa: F811
    asked = await _asked(clients, await catalogue(price_eu=PRICE), "a service")

    assert (await clients.customer.post("/orders/", json={**asked, "order_id": "mine"})).status_code == 422


@pytest.mark.parametrize("what", ["/order without balance", "Custom Order", "/book-order"])
async def test_so_is_one_that_is_asked_for_twice_in_discord(what, clients, catalogue, advertiser_user):  # noqa: F811
    service = await catalogue(price_eu=PRICE)
    asked = {
        **{field: CHARACTER[field] for field in ("character_name", "character_realm", "region", "faction")}, "order_id": str(uuid.uuid4()),
        "discord_id": clients.user.discord_id, "discord_username": clients.user.discord_username, **{
            "/order without balance": {"service_id": str(service.id), "service_name": service.name, "total_gold": PRICE},
            "Custom Order": {"service_name": "[CUSTOM] A raid", "total_gold": 0},
            "/book-order": {"service_name": "[ADVERTISER] A raid", "total_gold": 5000, "advertiser_discord_id": advertiser_user.discord_id},
        }[what],
    }

    first, second = [await clients.bot.post("/bot/orders", json=asked) for _ in range(2)]

    assert first.status_code == second.status_code == 200, second.text
    assert first.json() == second.json() and first.json()["id"] == asked["order_id"]
    assert await _orders(clients) == 1


# ------------------------------------------------------------------------------------------- the two forms


@pytest.fixture
def page(clients, advertiser_client, catalogue):  # noqa: F811
    """What each of the other pages that order sends, for the customer of the tests. Returns how to send it again, with changes."""
    async def of(which: str):
        service = await catalogue(price_eu=PRICE)
        name = {"order_id": str(uuid.uuid4())}
        form = {
            **CHARACTER, "notes": "After 20:00", "customer_discord_id": clients.user.discord_id, "service_id": str(service.id),
            "total_gold": PRICE, **name,
        }
        who, path = (advertiser_client, "/advertiser/orders") if which == "an advertiser" else (clients.admin, "/admin/orders")
        return lambda **change: who.post(path, json={**form, **change})
    return of


PAGES = ["an advertiser", "an admin"]


@pytest.mark.parametrize("which", PAGES)
async def test_every_page_that_orders_makes_one(which, page, clients, tickets, announced):  # noqa: F811
    send = await page(which)

    first, second = await send(), await send()

    assert first.status_code == second.status_code == 200, second.text
    assert first.json() == second.json()
    assert await _orders(clients) == 1
    assert announced == [first.json()["order_number"]]
    assert tickets == ([] if which == "an admin" else announced)  # an admin has the gold already


@pytest.mark.parametrize("which", PAGES)
async def test_what_was_changed_before_asking_again_is_another_order(which, page, clients):  # noqa: F811
    send = await page(which)
    number = (await send()).json()["order_number"]

    refused = await send(notes="In the morning")

    assert (refused.status_code, refused.json()["detail"].startswith(f"The order {number} was already created")) == (409, True), refused.text
    assert await _orders(clients) == 1


@pytest.mark.parametrize("which", ["an advertiser", "an admin"])
@pytest.mark.parametrize("change", [{"total_gold": 5}, {"character_name": "Jaina"}, {"region": "us"}], ids=str)
async def test_so_is_every_other_field_of_a_form(which, change, page, clients):  # noqa: F811
    send = await page(which)
    await send()

    assert (await send(**change)).status_code == 409
    assert await _orders(clients) == 1


async def test_an_order_that_another_advertiser_booked_is_not_given_away(page, clients, advertiser_user, db_session, booster_user):  # noqa: F811
    send = await page("an advertiser")
    number = (await send()).json()["order_number"]
    order = await db_session.scalar(select(Order).where(Order.order_number == number))
    order.advertiser_id = booster_user.id
    await db_session.commit()

    refused = await send()

    assert refused.status_code == 409 and number not in refused.text


@pytest.mark.parametrize("which", PAGES)
@pytest.mark.parametrize("status", [OrderStatus.IN_PROGRESS, OrderStatus.COMPLETED, OrderStatus.CANCELLED], ids=lambda one: one.value)
async def test_an_order_that_has_gone_on_is_not_given_as_a_new_one(which, status, page, clients, db_session):  # noqa: F811
    """The name is kept while its answer is unknown, and that can be a while: the page would say that it has just been made."""
    send = await page(which)
    number = (await send()).json()["order_number"]
    order = await db_session.scalar(select(Order).where(Order.order_number == number))
    order.status = status
    await db_session.commit()

    refused = await send()

    assert (refused.status_code, refused.json()["detail"]) == (409, (
        f"The order {number} was created, and it is {status.value.replace('_', ' ')} now. To order again, load the page again"
    ))


async def test_an_order_that_was_paid_since_is_not_asked_to_be_paid_again(clients, catalogue, tickets):  # noqa: F811
    asked = await _asked(clients, await catalogue(price_eu=PRICE), "a service")
    made = (await clients.customer.post("/orders/", json=asked)).json()
    order = await clients.db.get(Order, uuid.UUID(made["id"]))
    order.status, order.gold_paid = OrderStatus.CONFIRMED, PRICE
    await clients.db.commit()

    refused = await clients.customer.post("/orders/", json=asked)

    assert (refused.status_code, "it is confirmed now" in refused.json()["detail"]) == (409, True), refused.text


async def test_the_order_of_an_admin_starts_paid_and_can_be_rolling_when_they_ask_again(page, clients, db_session):  # noqa: F811
    """The bot opens its roll within seconds."""
    send = await page("an admin")
    first = (await send()).json()
    order = await db_session.get(Order, uuid.UUID(first["id"]))
    order.status = OrderStatus.ROLLING
    await db_session.commit()

    again = await send()

    assert (again.status_code, again.json()["order_number"]) == (200, first["order_number"])
