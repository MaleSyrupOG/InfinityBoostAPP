"""A bundle is only sold as the catalogue sells it: in its dates, within its limit and where it has a price.

Its order counts as a purchase until it is cancelled, and a customer holds one unpaid order of a bundle with a
limit. The same for an advertiser who sells it.
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path

import httpx
import pytest
from sqlalchemy import delete, func, select, text

import app
from app import database, main
from app.config import get_settings
from app.database import get_db
from app.models.audit import AuditLog
from app.models.marketing import Bundle, BundleItem
from app.models.notification import Notification
from app.models.order import AssemblyStatus, Order, OrderStatus, OrderTransitionHistory
from app.models.service import Service, ServiceCategory
from app.models.user import User, UserRole
from app.routers.orders import crud
from app.services.marketing_service import marketing_service
from app.services.stuck_order_service import check_stuck_orders
from app.websocket import manager
from tests.conftest import make_token
from tests.test_order_price import CHARACTER, _now, _order
from tests.test_price_guards import (  # noqa: F401  `clients` is a fixture
    _by_discord, _by_the_customer, _by_the_deadline, _by_the_override, _by_the_status, clients,
)
from tests.test_sla_alerts import bot, run  # noqa: F401  to run a background task
from tests.test_websocket_manager import FakeSocket

HOUR = timedelta(hours=1)
MIGRATION = Path(__file__).parent.parent / "alembic" / "versions" / "057_order_bundle.py"


def _new_bundle(*services: Service, **changes) -> Bundle:
    """starts_at and ends_at are how far they are from now."""
    dates = {name: _now() + changes.pop(name) for name in ("starts_at", "ends_at") if name in changes}
    return Bundle(**{
        "name": "Weekly pack", "description": "Two runs", "discount_type": "percentage", "discount_value": 10,
        "is_active": True, "price_eu": 500, "price_us": 400, "price_kr": 0, "price_tw": 0, "times_purchased": 0,
        "items": [BundleItem(service_id=service.id, quantity=1) for service in services], **changes, **dates,
    })


@pytest.fixture
async def on_sale(db_session):
    """Saves a bundle of two services with these changes. `retired` is for the second one."""
    async def add(*, retired=False, **changes) -> Bundle:
        services = [
            Service(
                id=uuid.uuid4(), name=f"Bundled {n}", category=ServiceCategory.MYTHIC_PLUS, description="A key",
                price_eu=300, price_us=300, is_active=not (retired and n == 2),
            ) for n in (1, 2)
        ]
        db_session.add_all(services)
        row = _new_bundle(*services, **changes)
        db_session.add(row)
        await db_session.commit()
        return row
    return add


async def _buy(client, bundle, region="eu"):
    return await client.post("/orders/", json={**CHARACTER, "bundle_id": str(bundle.id), "region": region})


async def _shown(client, bundle, region="eu") -> dict | None:
    """The bundle as the catalogue lists it, if it does."""
    listed = await client.get("/marketing/bundles", params={"region": region})
    assert listed.status_code == 200
    return next((row for row in listed.json()["bundles"] if row["id"] == str(bundle.id)), None)


async def _can_be_ordered(client, bundle) -> bool:
    """What its own page says."""
    page = await client.get(f"/marketing/bundles/{bundle.id}")
    return page.status_code == 200 and page.json()["is_available"]


not_for_sale = pytest.mark.parametrize("changes, reason", [
    ({"is_active": False}, "This bundle is not available"),
    ({"starts_at": HOUR}, "This bundle is not on sale yet"),
    ({"starts_at": -2 * HOUR, "ends_at": -HOUR}, "This bundle has ended"),
    ({"max_purchases": 2, "times_purchased": 2}, "This bundle is sold out"),
    ({"retired": True}, "This bundle includes a service that is not available"),
    ({"region": "kr"}, "This bundle is not available in KR"),
], ids=["inactive", "not started", "ended", "sold out", "a service is inactive", "no price in the region"])


@not_for_sale
async def test_a_bundle_that_is_not_for_sale_is_not_sold(changes, reason, customer_client, client, db_session, on_sale):
    region = changes.get("region", "eu")
    bundle = await on_sale(**{name: value for name, value in changes.items() if name != "region"})
    orders, purchases = await db_session.scalar(select(func.count(Order.id))), bundle.times_purchased

    refused = await _buy(customer_client, bundle, region)

    assert (refused.status_code, refused.json().get("detail")) == (400, reason)
    assert await db_session.scalar(select(func.count(Order.id))) == orders
    await db_session.refresh(bundle)
    assert bundle.times_purchased == purchases
    # The same that the catalogue says: it does not list it, or lists it without a price.
    shown = await _shown(client, bundle, region)
    assert shown["price"] == 0 if "region" in changes else shown is None
    assert await _can_be_ordered(client, bundle) == ("region" in changes)


async def test_a_bundle_is_sold_in_its_dates_until_its_limit(customer_client, admin_client, client, db_session, on_sale):
    bundle = await on_sale(starts_at=-HOUR, ends_at=HOUR, max_purchases=1)

    async def for_the_staff() -> bool:
        listed = (await admin_client.get("/marketing/bundles/all")).json()["bundles"]
        return next(row["is_available"] for row in listed if row["id"] == str(bundle.id))

    assert (await _shown(client, bundle))["is_available"] is True
    assert await _can_be_ordered(client, bundle) and await for_the_staff()

    bought = await _buy(customer_client, bundle, "us")

    assert (bought.status_code, bought.json()["total_gold"]) == (200, 400)
    await db_session.refresh(bundle)
    assert bundle.times_purchased == 1
    assert (await _buy(customer_client, bundle)).json()["detail"] == "This bundle is sold out"
    assert await _shown(client, bundle) is None
    assert not await _can_be_ordered(client, bundle) and not await for_the_staff()


# ------------------------------------------------------------------------- the order remembers its bundle


async def _sold(db_session, bundle) -> int:
    return await db_session.scalar(select(Bundle.times_purchased).where(Bundle.id == bundle.id))


async def _bought(client, db_session, bundle) -> Order:
    answer = await _buy(client, bundle)
    assert answer.status_code == 200, answer.text
    return await db_session.get(Order, uuid.UUID(answer.json()["id"]))


async def _pay(db_session, order) -> None:
    order.status, order.gold_paid = OrderStatus.CONFIRMED, order.total_gold
    await db_session.commit()


@pytest.mark.parametrize("limit", [5, None], ids=["limited", "without a limit"])
@pytest.mark.parametrize("cancel, paid", [
    (_by_the_customer, False), (_by_the_status, False), (_by_the_override, False), (_by_discord, False),
    (_by_the_deadline, False),
    (_by_the_status, True), (_by_the_override, True), (_by_discord, True),
])
async def test_every_cancellation_gives_the_purchase_back(clients, db_session, on_sale, cancel, paid, limit):  # noqa: F811
    bundle = await on_sale(max_purchases=limit, times_purchased=2)
    order = await _bought(clients["customer"], db_session, bundle)
    assert (order.bundle_id, order.total_gold, await _sold(db_session, bundle)) == (bundle.id, 500, 3)
    if paid:
        await _pay(db_session, order)

    answer = await cancel(clients, db_session, order)

    assert answer is None or answer.status_code == 200, answer.text
    await db_session.refresh(order)
    assert order.status == OrderStatus.CANCELLED
    assert await _sold(db_session, bundle) == 2
    # It is final: nothing cancels it again, so nothing gives it back twice.
    await _by_the_status(clients, db_session, order)
    assert await _sold(db_session, bundle) == 2


async def test_the_last_one_is_sold_again_when_its_order_is_cancelled(clients, booster_client, db_session, on_sale):  # noqa: F811
    bundle = await on_sale(max_purchases=1)
    order = await _bought(clients["customer"], db_session, bundle)
    assert (await _buy(booster_client, bundle)).json()["detail"] == "This bundle is sold out"

    await _by_the_customer(clients, db_session, order)

    assert (await _bought(booster_client, db_session, bundle)).total_gold == 500


async def test_the_order_of_a_service_gives_no_bundle_back(clients, db_session, on_sale, test_service):  # noqa: F811
    bundle = await on_sale(times_purchased=1)
    order_id = (await _order(clients["customer"], test_service)).json()["id"]
    order = await db_session.get(Order, uuid.UUID(order_id))

    assert (await _by_the_customer(clients, db_session, order)).status_code == 200

    assert (order.bundle_id, await _sold(db_session, bundle)) == (None, 1)


async def test_the_page_of_an_order_knows_if_it_is_of_a_bundle(clients, db_session, on_sale, test_service):  # noqa: F811
    """OrderLookup.tsx reads it here to offer "Save as Favorite" or not. In the older orders, and in those of a
    bundle that was deleted before the route refused it, only the notes say it."""
    bundle = await on_sale()
    bought = await _bought(clients["customer"], db_session, bundle)
    of_a_service = (await _order(clients["customer"], test_service)).json()["order_number"]

    async def read(number) -> tuple[str | None, bool]:
        page = await clients["customer"].get(f"/orders/lookup/{number}")
        assert page.status_code == 200, page.text
        order = page.json()  # without the fields that are empty
        return order.get("bundle_id"), order.get("notes", "").startswith("[BUNDLE ORDER: ")

    assert await read(bought.order_number) == (str(bundle.id), True)
    assert await read(of_a_service) == (None, False)

    await db_session.execute(delete(Bundle).where(Bundle.id == bundle.id))
    await db_session.commit()
    await db_session.refresh(bought)
    assert await read(bought.order_number) == (None, True)


async def test_the_purchases_never_go_below_zero(clients, db_session, on_sale):  # noqa: F811
    bundle = await on_sale()
    order = await _bought(clients["customer"], db_session, bundle)
    await db_session.refresh(bundle)
    bundle.times_purchased = 0
    await db_session.commit()

    assert (await _by_the_customer(clients, db_session, order)).status_code == 200

    assert await _sold(db_session, bundle) == 0


async def test_an_order_whose_bundle_was_deleted_can_be_cancelled(clients, db_session, on_sale):  # noqa: F811
    bundle = await on_sale(max_purchases=5)
    order = await _bought(clients["customer"], db_session, bundle)
    await db_session.execute(delete(Bundle).where(Bundle.id == bundle.id))  # before the route refused it
    await db_session.commit()
    await db_session.refresh(order)
    assert order.bundle_id is None

    assert (await _by_the_customer(clients, db_session, order)).status_code == 200


async def test_the_catalogue_says_the_price_of_each_region(client, on_sale):
    """/services in Discord lists them all, and the web sells in Korea and Taiwan too."""
    bundle = await on_sale(price_us=0, price_kr=700, price_tw=800)

    shown = await _shown(client, bundle)

    assert {region: shown[f"price_{region}"] for region in ("eu", "us", "kr", "tw")} == {"eu": 500, "us": 0, "kr": 700, "tw": 800}


@pytest.mark.parametrize("status", OrderStatus, ids=lambda status: status.value)
async def test_a_bundle_that_was_sold_is_disabled_and_not_deleted(status, clients, db_session, on_sale):  # noqa: F811
    """Without it, its orders would be named after their first service, also the ones that are finished."""
    bundle, never_sold = await on_sale(name="Weekly pack"), await on_sale()
    path = f"/marketing/bundles/{bundle.id}"
    order = await _bought(clients["customer"], db_session, bundle)
    order.status = status
    await db_session.commit()

    refused = await clients["admin"].delete(path)

    assert (refused.status_code, refused.json()["detail"]) == (
        409, "This bundle was sold, and its orders take their name from it. Disable the bundle instead",
    )
    await db_session.refresh(order)
    assert order.bundle_id == bundle.id
    listed = (await clients["customer"].get("/orders/", params={"my_orders": True})).json()["orders"]
    assert [row["service_name"] for row in listed if row["id"] == str(order.id)] == ["[BUNDLE] Weekly pack"]
    assert (await clients["admin"].put(path, json={"is_active": False})).status_code == 200
    assert await _shown(clients["customer"], bundle) is None

    assert (await clients["admin"].delete(f"/marketing/bundles/{never_sold.id}")).status_code == 200
    assert await db_session.scalar(select(func.count(Bundle.id)).where(Bundle.id == never_sold.id)) == 0


# ------------------------------------------------------- one unpaid order of a limited bundle per customer


async def test_a_second_unpaid_order_of_a_limited_bundle_is_refused(clients, booster_client, db_session, on_sale):  # noqa: F811
    bundle = await on_sale(max_purchases=5)
    first = await _bought(clients["customer"], db_session, bundle)

    refused = await _buy(clients["customer"], bundle)

    assert (refused.status_code, refused.json()["detail"]) == (400, (
        f"Your order {first.order_number} already has this bundle and its payment is not confirmed yet. "
        "You can order again when it is, or if you cancel that order."
    ))
    assert (await _bought(booster_client, db_session, bundle)).total_gold == 500  # it is one per customer

    await _pay(db_session, first)
    assert (await _buy(clients["customer"], bundle)).status_code == 200


async def test_a_cancelled_order_and_another_bundle_do_not_block_the_next(clients, db_session, on_sale):  # noqa: F811
    bundle, other = await on_sale(max_purchases=5), await on_sale(max_purchases=5)
    first = await _bought(clients["customer"], db_session, bundle)
    assert (await _buy(clients["customer"], other)).status_code == 200

    await _by_the_customer(clients, db_session, first)

    assert (await _buy(clients["customer"], bundle)).status_code == 200


async def test_a_bundle_without_a_limit_has_no_such_rule(clients, db_session, on_sale):  # noqa: F811
    bundle = await on_sale()

    for _ in range(2):
        await _bought(clients["customer"], db_session, bundle)

    assert await _sold(db_session, bundle) == 2


# ------------------------------------------------------------------------------ sold by an advertiser


@pytest.fixture
def book(advertiser_client, customer_user):
    """For the customer of the other tests. The price is the one that they agreed."""
    async def send(bundle, **more):
        return await advertiser_client.post("/advertiser/orders", json={
            **CHARACTER, "customer_discord_id": customer_user.discord_id, "bundle_id": str(bundle.id),
            "service_name": f"[BUNDLE] {bundle.name}", "total_gold": 70000, **more,
        })
    return send


@not_for_sale
async def test_an_advertiser_does_not_sell_what_the_catalogue_does_not(changes, reason, book, db_session, on_sale):
    bundle = await on_sale(**{name: value for name, value in changes.items() if name != "region"})
    orders, purchases = await db_session.scalar(select(func.count(Order.id))), bundle.times_purchased

    refused = await book(bundle, region=changes.get("region", "eu"))

    assert (refused.status_code, refused.json().get("detail")) == (400, reason)
    assert await db_session.scalar(select(func.count(Order.id))) == orders
    assert await _sold(db_session, bundle) == purchases


async def test_a_bundle_sold_by_an_advertiser_is_a_purchase_like_the_rest(clients, book, db_session, on_sale):  # noqa: F811
    bundle = await on_sale(max_purchases=5)

    booked = await book(bundle)

    assert booked.status_code == 200, booked.text
    order = await db_session.get(Order, uuid.UUID(booked.json()["id"]))
    assert (order.bundle_id, order.total_gold, await _sold(db_session, bundle)) == (bundle.id, 70000, 1)

    await _by_the_customer(clients, db_session, order)
    assert await _sold(db_session, bundle) == 0


async def test_the_unpaid_order_of_a_customer_counts_whoever_sells(clients, book, db_session, on_sale):  # noqa: F811
    bundle, other = await on_sale(max_purchases=5), await on_sale(max_purchases=5)
    bought = await _bought(clients["customer"], db_session, bundle)

    refused = await book(bundle)

    # The advertiser reads it, and the order is not theirs.
    assert (refused.status_code, refused.json()["detail"]) == (400, (
        f"The order {bought.order_number} of this customer already has this bundle and its payment is not confirmed "
        "yet. They can order again when it is, or if that order is cancelled."
    ))

    booked = (await book(other)).json()["order_number"]
    again = await _buy(clients["customer"], other)
    assert again.status_code == 400 and booked in again.json()["detail"]


# ---------------------------------------------------------------- whoever does it knows what was bought


NAME = "[BUNDLE] Weekly pack"
BOT = "http://bot.test"


async def _ok(request) -> dict | list:
    answer = await request
    assert answer.status_code == 200, answer.text
    return answer.json()


@pytest.fixture
def read(db_session):
    """How a list, or the page of an order, calls it."""
    async def name(client, path, order, *where) -> str:
        rows = await _ok(client.get(path))
        for key in where:
            rows = rows[key]
        if isinstance(rows, dict):
            return rows["service_name"]
        return next(
            row["service_name"] for row in rows
            if order.order_number == row.get("order_number") or str(order.id) == str(row.get("order_id"))
        )
    return name


@pytest.fixture
def told(monkeypatch):
    """What the bot hears: the path and the body. Every request to it is real up to the network."""
    messages = []

    async def answer(_transport, request):
        assert str(request.url).startswith(f"{BOT}/webhook/"), request.url
        messages.append((request.url.path.removeprefix("/webhook/"), json.loads(request.content)))
        return httpx.Response(200, json={})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", answer)
    monkeypatch.setattr(get_settings(), "bot_webhook_url", BOT)
    for name, module in list(sys.modules.items()):
        if name.startswith("app.") and hasattr(module, "BOT_WEBHOOK_URL"):
            monkeypatch.setattr(module, "BOT_WEBHOOK_URL", BOT)
    return messages


async def test_everybody_reads_the_bundle_and_not_its_first_service(  # noqa: F811
    clients, booster_client, bot_client, booster_user, db_session, on_sale, read,
):
    """From the order, not from its notes: anybody can write there."""
    bundle = await on_sale()
    order = await _bought(clients["customer"], db_session, bundle)
    assert order.notes == "[BUNDLE ORDER: Weekly pack]\n\nIncluded services:\n- 1x Bundled 1\n- 1x Bundled 2"
    order.notes = None
    await _pay(db_session, order)

    number = order.order_number
    assert await read(booster_client, "/orders/queue", order) == NAME
    assert await read(clients["admin"], "/orders/", order, "orders") == NAME
    assert await read(clients["admin"], f"/orders/{order.id}", order) == NAME
    assert await read(clients["customer"], f"/orders/{order.id}", order) == NAME

    started = await bot_client.post(f"/bot/orders/{number}/start-roll", json={})
    assert started.json()["service_name"] == NAME
    assert await read(booster_client, "/orders/rolling/active", order) == NAME

    assert (await booster_client.post(f"/orders/{order.id}/roll", json={"role": "tank"})).status_code == 200
    page = FakeSocket()
    await manager.connect(page, booster_user.discord_id, roles=["booster"], account_id=booster_user.id)
    try:
        assert (await clients["admin"].post(f"/orders/{order.id}/end-roll")).status_code == 200
    finally:
        manager.disconnect(page, booster_user.discord_id)
    won, = [message["data"] for message in page.sent if message["type"] == "booster_assigned"]
    assert won["service_name"] == NAME
    assert await read(booster_client, "/orders/assigned", order) == NAME
    assert (await booster_client.post(f"/orders/{order.id}/accept-assignment")).status_code == 200
    assert await read(booster_client, "/orders/?booster_orders=true", order, "orders") == NAME
    assert await read(booster_client, f"/orders/{order.id}/tracking", order) == NAME
    assert await read(bot_client, f"/bot/orders/{number}", order) == NAME
    assert await read(bot_client, "/bot/orders", order, "orders") == NAME
    assert await read(bot_client, f"/bot/boosters/{booster_user.discord_id}/orders", order, "orders") == NAME
    group = (await bot_client.get(f"/bot/orders/{number}/group")).json()
    assert group["order"]["service_name"] == NAME  # the messages of a team


async def test_every_message_and_list_until_it_is_paid_says_the_bundle(  # noqa: F811
    clients, advertiser_client, booster_client, bot_client, booster_user, advertiser_user, db_session, on_sale, read,
    told, run,
):
    """From the payment to the review, for the customer, the booster, the advertiser and the admins."""
    customer, admin = clients["customer"], clients["admin"]
    order = await _bought(customer, db_session, await on_sale())
    order.advertiser_id, order.payment_submitted_at = advertiser_user.id, _now()
    await db_session.commit()
    web = f"/orders/{order.id}"

    await _ok(admin.post(f"/admin{web}/confirm-payment"))
    recommended = await _ok(admin.get(f"/operations/booster-recommendations/{order.id}"))
    assert recommended["service_name"] == NAME
    await _ok(admin.post(f"/admin{web}/assign", params={"booster_id": str(booster_user.id)}))
    assigned = next(body for path, body in told if path == "notification" and body["status"] == "assigned")
    assert f"({NAME})" in assigned["message"]

    await _ok(booster_client.patch(f"{web}/tracking", json={"step": "preparing"}))
    await _ok(bot_client.patch(f"/bot/orders/{order.order_number}/tracking", json={
        "step": "in_progress", "discord_id": booster_user.discord_id,
    }))
    await _ok(customer.post("/operations/disputes", json={
        "order_id": str(order.id), "category": "timing", "subject": "Late", "description": "It has not finished yet",
    }))
    assert await read(admin, "/operations/sla/active", order, "orders") == NAME
    await _ok(admin.post(f"{web}/complete"))
    await db_session.refresh(order)
    order.completed_at = _now() - timedelta(days=2)
    await db_session.commit()
    await run(main.review_reminder_task, rounds=2)
    written = await _ok(customer.post("/customer/reviews", json={"order_id": str(order.id), "rating": 5}))
    assert written["service_name"] == NAME

    names = {path: {body["service_name"] for sent, body in told if sent == path and "service_name" in body}
             for path in {path for path, body in told if "service_name" in body}}
    assert {
        "order-created", "order-payment-confirmed", "tracking-update", "dispute-created", "order-complete",
        "review-reminder", "new-review",
    } <= names.keys()
    assert all(said == {NAME} for said in names.values()), names

    for who, path, *where in (
        (booster_client, "/orders/my-earnings", "recent_entries"),
        (booster_client, "/orders/my-performance", "recent_completions"),
        (advertiser_client, "/advertiser/orders", "orders"),
        (advertiser_client, "/advertiser/commission-pipeline", "confirmed", "entries"),
        (bot_client, f"/bot/advertiser/orders/{advertiser_user.discord_id}", "orders"),
        (admin, "/admin/booster-earnings", "orders"),
        (admin, "/admin/advertiser-earnings", "orders"),
        (admin, "/admin/reviews", "reviews"),
        (customer, f"/customer/orders/{order.id}/review"),
        (customer, "/customer/reviews"),
        (customer, f"/customer/boosters/{booster_user.id}/reviews", "reviews"),
    ):
        assert await read(who, path, order, *where) == NAME, path
    changed = await _ok(customer.put(f"/customer/reviews/{written['id']}", json={"rating": 4}))
    assert changed["service_name"] == NAME


@pytest.mark.parametrize("path", ["/transactions", "/admin/transactions"])
async def test_a_payout_made_by_hand_says_the_bundle(  # noqa: F811
    path, clients, booster_user, db_session, on_sale, read, told,
):
    """Only an order from before the places of the boosters has one."""
    order = await _bought(clients["customer"], db_session, await on_sale())
    order.booster_id, order.status = booster_user.id, OrderStatus.COMPLETED
    await db_session.commit()

    await _ok(clients["admin"].post(path, json={
        "order_id": str(order.id), "type": "payout", "gold_amount": 100, "character_received": "Alt",
        "realm_received": "Silvermoon",
    }))

    assert [body["service_name"] for sent, body in told if sent == "booster-payout"] == [NAME]
    assert await read(clients["admin"], "/transactions", order, "transactions") == NAME


async def test_so_does_the_notice_of_an_order_that_stopped(  # noqa: F811
    clients, bot_client, booster_user, db_session, on_sale, read,
):
    bundle, long_ago = await on_sale(), _now() - timedelta(days=2)
    orders = [await _bought(clients["customer"], db_session, bundle) for _ in range(4)]
    for order, changes in zip(orders, (
        {"status": OrderStatus.CONFIRMED, "booster_id": booster_user.id, "updated_at": long_ago},
        {"status": OrderStatus.IN_PROGRESS, "booster_id": booster_user.id, "step_updated_at": long_ago},
        {"status": OrderStatus.ROLLING, "roll_ends_at": long_ago},
        {"status": OrderStatus.CONFIRMED, "assembly_status": AssemblyStatus.ASSEMBLING, "assembly_timeout_at": long_ago},
    )):
        for name, value in changes.items():
            setattr(order, name, value)
    await db_session.commit()

    stuck = {flagged["order_number"]: flagged["service_name"] for flagged in await check_stuck_orders(db_session)}

    assert {order.order_number: NAME for order in orders[:3]}.items() <= stuck.items()
    assert await read(bot_client, "/bot/assembly/timed-out", orders[3], "timed_out") == NAME


async def test_the_home_page_says_that_a_bundle_was_bought(clients, client, db_session, on_sale, test_service):  # noqa: F811
    """ "Tes*** just bought a ...". Everybody reads it, so what a customer wrote in a custom request is never there."""
    bundle = await _bought(clients["customer"], db_session, await on_sale())
    service = await db_session.get(Order, uuid.UUID((await _order(clients["customer"], test_service)).json()["id"]))
    custom = Order(**{
        column.name: getattr(service, column.name) for column in Order.__table__.columns
        if column.name not in ("id", "order_number", "verification_code", "service_id", "notes")
    }, id=uuid.uuid4(), order_number="WOW-CUSTOM", verification_code="custom-1", notes="Custom Request: My own secret")
    db_session.add(custom)
    for minutes, order in enumerate((bundle, custom, service)):
        order.status, order.completed_at = OrderStatus.COMPLETED, datetime(2099, 1, 1, 12, minutes)
    await db_session.commit()

    latest = await _ok(client.get("/orders/recent-purchases"))

    assert latest[:2] == [{"name": "Tes***", "service": test_service.name}, {"name": "Tes***", "service": NAME}]
    assert "secret" not in str(latest)


def test_nothing_else_names_an_order_after_its_service():
    """A bundle has its first service too, so an order is named with Order.sold_as."""
    root = Path(app.__file__).parent
    by_service = re.compile(
        r"\b(?:order|o|t\.order)\.service\.name\b|\b(?:service|svc)\.name if (?:service|svc)\b"
        r"|\bService\.name\.label\(\"service_name\"\)"
    )
    found = {
        path.relative_to(root).as_posix(): len(by_service.findall(path.read_text(encoding="utf-8")))
        for path in root.rglob("*.py")
    }

    assert {path: times for path, times in found.items() if times} == {
        "models/order.py": 1,  # sold_as
        "routers/customer_experience.py": 1,  # a favourite, which is a service
        "services/analytics_service.py": 1,  # how much each service is ordered
        "services/order_import.py": 1,  # a file only has services
    }


async def test_a_service_keeps_its_own_name(clients, db_session, test_service):  # noqa: F811
    number = (await _order(clients["customer"], test_service)).json()["order_number"]

    listed = (await clients["admin"].get("/orders/")).json()["orders"]

    assert next(row["service_name"] for row in listed if row["order_number"] == number) == test_service.name


async def test_what_an_advertiser_calls_a_bundle_does_not_matter(book, db_session, on_sale):
    """They agreed the price. What was sold is the bundle, with everything in it."""
    bundle = await on_sale()

    booked = await book(bundle, service_name="[BUNDLE] Another pack", notes="After 20:00")

    assert booked.status_code == 200, booked.text
    order = await db_session.get(Order, uuid.UUID(booked.json()["id"]))
    assert order.notes == (
        "Custom Request: [BUNDLE] Weekly pack\n\nIncluded services:\n- 1x Bundled 1\n- 1x Bundled 2\n\n"
        "[Booked by advertiser: TestAdvertiser]\nAfter 20:00"
    )


# ------------------------------------------------------------------------------- ordering it again


async def _again(client, order) -> bool:
    """Does the list of the customer say that the bundle of this order can be bought now?"""
    listed = await client.get("/orders/", params={"my_orders": True})
    assert listed.status_code == 200, listed.text
    return next(row["bundle_on_sale"] for row in listed.json()["orders"] if row["id"] == str(order.id))


@pytest.mark.parametrize("changes", [
    {"is_active": False}, {"starts_at": HOUR}, {"ends_at": -HOUR}, {"max_purchases": 1}, {"retired": True},
    {"price_eu": 0},
], ids=["inactive", "not started", "ended", "sold out", "a service is inactive", "not in the region of the order"])
async def test_the_list_says_if_the_bundle_is_still_on_sale(changes, clients, db_session, on_sale):  # noqa: F811
    bundle, other = await on_sale(), await on_sale()
    order, kept = [await _bought(clients["customer"], db_session, row) for row in (bundle, other)]
    assert await _again(clients["customer"], order)

    await db_session.refresh(bundle)
    for name, value in changes.items():
        if name == "retired":
            included = select(BundleItem.service_id).where(BundleItem.bundle_id == bundle.id).limit(1)
            (await db_session.get(Service, await db_session.scalar(included))).is_active = False
        else:
            setattr(bundle, name, _now() + value if name in ("starts_at", "ends_at") else value)
    await db_session.commit()

    assert not await _again(clients["customer"], order)
    assert await _again(clients["customer"], kept)


async def test_the_order_of_a_service_has_no_bundle_on_sale(clients, db_session, test_service):  # noqa: F811
    bought = (await _order(clients["customer"], test_service)).json()

    assert not await _again(clients["customer"], await db_session.get(Order, uuid.UUID(bought["id"])))


# ------------------------------------------------------------------------ the last one, with real connections


def _new_buyer(**values) -> User:
    return User(
        id=uuid.uuid4(), discord_id=f"bundle_{uuid.uuid4().hex[:12]}", discord_username="Buyer",
        role=UserRole.CUSTOMER, roles=["customer"], is_guild_member=True, **values,
    )


@asynccontextmanager
async def _saved_for_all(session_factory, bundle, *buyers):
    """For every connection, so it is deleted after."""
    async with session_factory() as session:
        session.add_all([bundle, *buyers])
        await session.commit()
    ids = [buyer.id for buyer in buyers]
    try:
        yield
    finally:
        async with session_factory() as session:
            orders = select(Order.id).where(Order.customer_id.in_(ids))
            await session.execute(delete(Notification).where(Notification.user_id.in_(ids)))
            await session.execute(delete(OrderTransitionHistory).where(OrderTransitionHistory.order_id.in_(orders)))
            await session.execute(delete(AuditLog).where(AuditLog.user_id.in_(ids)))
            await session.execute(delete(Order).where(Order.customer_id.in_(ids)))
            await session.execute(delete(User).where(User.id.in_(ids)))
            await session.execute(delete(Bundle).where(Bundle.id == bundle.id))
            await session.commit()


@pytest.fixture
async def last_one(session_factory, test_service):
    """A bundle with one purchase left, and two customers."""
    bundle, buyers = _new_bundle(test_service, max_purchases=1), [_new_buyer(), _new_buyer()]
    async with _saved_for_all(session_factory, bundle, *buyers):
        yield bundle.id, buyers


async def _purchases(session_factory, bundle_id) -> int:
    async with session_factory() as session:
        return await session.scalar(select(Bundle.times_purchased).where(Bundle.id == bundle_id))


async def test_two_customers_at_once_do_not_buy_the_last_one_twice(session_factory, test_app, last_one, monkeypatch):
    bundle_id, buyers = last_one

    async def own_session():
        async with session_factory() as session:
            yield session

    async def quiet(*_args, **_kwargs):
        return None

    # Both have read the bundle, with one left, before either of them takes it.
    both = asyncio.Barrier(2)
    purchase = marketing_service.purchase_bundle

    async def together(*args, **kwargs):
        await asyncio.wait_for(both.wait(), timeout=10)
        return await purchase(*args, **kwargs)

    monkeypatch.setattr(marketing_service, "purchase_bundle", together)
    monkeypatch.setattr(crud, "notify_bot_order_created", quiet)
    test_app.dependency_overrides[get_db] = own_session
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=test_app), base_url="http://localhost") as web:
        answers = await asyncio.gather(*(
            web.post(
                "/orders/", json={**CHARACTER, "bundle_id": str(bundle_id)},
                headers={"Authorization": f"Bearer {make_token(buyer.discord_id)}"},
            ) for buyer in buyers
        ))

    bought, refused = sorted(answers, key=lambda answer: answer.status_code)
    assert (bought.status_code, refused.status_code) == (200, 400)
    assert refused.json()["detail"] == "This bundle is sold out"
    assert await _purchases(session_factory, bundle_id) == 1
    async with session_factory() as session:
        owners = list(await session.scalars(select(Order.customer_id).where(Order.customer_id.in_([b.id for b in buyers]))))
    assert len(owners) == 1


@pytest.mark.parametrize("first, second", [("commit", "This bundle is sold out"), ("rollback", None)])
async def test_the_second_purchase_waits_for_the_first(session_factory, last_one, first, second):
    """An order that is refused after counting its purchase leaves the last one to whoever waits."""
    bundle_id, _ = last_one
    async with session_factory() as one, session_factory() as other:
        await marketing_service.purchase_bundle(one, bundle_id)
        waiting = asyncio.create_task(marketing_service.purchase_bundle(other, bundle_id))
        done, _ = await asyncio.wait({waiting}, timeout=0.5)
        assert not done
        await getattr(one, first)()

        if second:
            with pytest.raises(ValueError, match=second):
                await asyncio.wait_for(waiting, timeout=10)
        else:
            await asyncio.wait_for(waiting, timeout=10)
        await other.commit()

    assert await _purchases(session_factory, bundle_id) == 1


# ------------------------------------------------ one customer, two requests at once, with real connections


@pytest.fixture
async def at_once(session_factory, test_app, test_service, monkeypatch):
    """Tells how to put a bundle on sale, and gives the web of a customer who has some balance."""
    monkeypatch.setattr(database, "async_session", session_factory)
    test_app.dependency_overrides.pop(get_db)
    buyer = _new_buyer(loyalty_balance=100)
    headers = {"Authorization": f"Bearer {make_token(buyer.discord_id)}"}

    @asynccontextmanager
    async def shop(**changes):
        bundle = _new_bundle(test_service, **changes)
        async with _saved_for_all(session_factory, bundle, buyer), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=test_app), base_url="http://localhost", headers=headers,
        ) as web:
            yield web, bundle
    return shop


async def test_two_orders_at_once_take_one_purchase(session_factory, at_once):
    """The second waits for the bundle and then sees the order of the first."""
    async with at_once(max_purchases=5) as (web, bundle):
        answers = await asyncio.gather(*(_buy(web, bundle) for _ in range(2)))

        bought, refused = sorted(answers, key=lambda answer: answer.status_code)
        assert (bought.status_code, refused.status_code) == (200, 400)
        assert bought.json()["order_number"] in refused.json()["detail"]
        assert await _purchases(session_factory, bundle.id) == 1


async def test_a_bundle_is_not_sold_at_another_price(session_factory, at_once):
    """Its page asks for the price that it shows. The purchase was already counted, so the refusal has to undo it."""
    async with at_once(max_purchases=5) as (web, bundle):
        async def buy_at(price):
            return await web.post("/orders/", json={
                **CHARACTER, "bundle_id": str(bundle.id), "expected_price": price,
            })

        refused = await buy_at(450)

        assert (refused.status_code, refused.json()["detail"]) == (
            409, "The price is now 500g. Please check it and order again.",
        )
        assert await _purchases(session_factory, bundle.id) == 0

        # Only one unpaid order fits: it would be refused if the other one had been saved.
        bought = await buy_at(500)
        assert (bought.status_code, bought.json()["total_gold"]) == (200, 500)
        assert await _purchases(session_factory, bundle.id) == 1


async def test_two_cancellations_at_once_give_one_purchase_back(session_factory, at_once):
    """Somebody else has the other one: it must still be counted."""
    async with at_once(max_purchases=2, times_purchased=1) as (web, bundle):
        order_id = (await _buy(web, bundle)).json()["id"]
        assert await _purchases(session_factory, bundle.id) == 2

        answers = await asyncio.gather(*(web.post(f"/orders/{order_id}/cancel") for _ in range(2)))

        assert sorted(answer.status_code for answer in answers) == [200, 400]
        assert await _purchases(session_factory, bundle.id) == 1


async def test_buying_and_cancelling_do_not_block_each_other(session_factory, at_once, monkeypatch):
    """The purchase has the bundle and asks for the balance. The cancellation has written in the history who
    cancels, which locks that user, and waits for the bundle."""
    sell, cancelling = crud.sell_bundle, []

    async with at_once() as (web, bundle):
        order_id = (await _buy(web, bundle)).json()["id"]

        async def sell_while_it_cancels(*args, **kwargs):
            await sell(*args, **kwargs)
            cancelling.append(asyncio.create_task(web.post(f"/orders/{order_id}/cancel")))
            done, _ = await asyncio.wait(cancelling, timeout=0.5)
            assert not done

        monkeypatch.setattr(crud, "sell_bundle", sell_while_it_cancels)
        try:
            bought = await web.post(
                "/orders/", json={**CHARACTER, "bundle_id": str(bundle.id), "use_loyalty_balance": True}
            )
            assert (bought.status_code, bought.json()["total_gold"]) == (200, 400)
            assert (await cancelling[0]).status_code == 200
            assert await _purchases(session_factory, bundle.id) == 1
        finally:
            await asyncio.gather(*cancelling, return_exceptions=True)


async def test_who_cancels_can_buy_again_without_waiting_for_the_answer(session_factory, at_once, monkeypatch):
    """The purchase waits for the bundle, and then that order is no longer an unpaid one."""
    settle, buying = crud.settle_cancellation, []

    async with at_once(max_purchases=5) as (web, bundle):
        order_id = (await _buy(web, bundle)).json()["id"]

        async def settle_while_they_buy(*args):
            await settle(*args)
            buying.append(asyncio.create_task(_buy(web, bundle)))
            done, _ = await asyncio.wait(buying, timeout=0.5)
            assert not done

        monkeypatch.setattr(crud, "settle_cancellation", settle_while_they_buy)
        try:
            assert (await web.post(f"/orders/{order_id}/cancel")).status_code == 200
            assert (await buying[0]).status_code == 200
            assert await _purchases(session_factory, bundle.id) == 1
        finally:
            await asyncio.gather(*buying, return_exceptions=True)


# ----------------------------------------------------------------------------------- the migration


def _in_migration(name: str) -> str:
    return re.search(rf'^{name} = "(.+)"$', MIGRATION.read_text(encoding="utf-8"), re.MULTILINE).group(1)


async def test_the_migration_adds_the_bundle_to_the_orders_that_exist(clients, db_session, on_sale):  # noqa: F811
    bundle = await on_sale()
    order = await _bought(clients["customer"], db_session, bundle)
    stored = text("SELECT bundle_id FROM orders WHERE id = :id").bindparams(id=order.id)
    await db_session.execute(text(_in_migration("DROP_BUNDLE")))

    await db_session.execute(text(_in_migration("ADD_BUNDLE")))

    assert await db_session.scalar(stored) is None
    await db_session.execute(text("UPDATE orders SET bundle_id = :bundle WHERE id = :id"), {
        "bundle": bundle.id, "id": order.id,
    })
    await db_session.execute(text("DELETE FROM bundles WHERE id = :bundle"), {"bundle": bundle.id})
    assert await db_session.scalar(stored) is None


def test_the_migration_comes_after_the_last_one():
    assert _in_migration("down_revision") == "056_team_size_limits"
    others = [f.read_text(encoding="utf-8") for f in MIGRATION.parent.glob("*.py") if f != MIGRATION]
    assert not any('down_revision = "056_team_size_limits"' in other for other in others)
