"""The backend cancels the orders whose payment does not arrive in time (decision D3)."""

from __future__ import annotations

import ast
import asyncio
import hashlib
import inspect
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import BackgroundTasks, HTTPException
from pydantic import ValidationError
from sqlalchemy import delete, func, select, text, update

from app import main
from app.config import Settings, get_settings
from app.models.audit import AuditAction, AuditLog
from app.models.customer_experience import OrderFavorite
from app.models.gold_receiver import GoldReceiver
from app.models.marketing import Bundle, BundleItem
from app.models.notification import Notification, NotificationType
from app.models.order import (
    ActorType, Faction, Order, OrderStatus, OrderTransitionHistory, Region,
)
from app.models.partner import ApiPartner
from app.models.transaction import Transaction
from app.models.user import User
from app.routers.admin.orders import reject_order_payment
from app.routers.orders import _settlement
from app.routers.orders.crud import submit_payment
from app.schemas.order import RejectPaymentRequest
from app.services import notification_service, payment_deadline
from app.utils.code_generation import generate_payment_code
from app.websocket import manager

pytestmark = pytest.mark.asyncio(loop_scope="session")

MIGRATIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"
ADMIN = "900000000000100003"
CHARACTER = {"character_name": "Deadline", "character_realm": "Silvermoon", "region": "eu", "faction": "horde"}


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _is_a_full_period(due: datetime | None) -> bool:
    period = timedelta(hours=get_settings().payment_deadline_hours)
    return due is not None and period - timedelta(minutes=1) < due - _now() <= period


def _new_order(customer_id, service_id, **values) -> Order:
    """A priced order nobody paid, a minute over its deadline unless a test says otherwise. Its customer knows whom to pay."""
    return Order(**{
        "id": uuid.uuid4(),
        "order_number": f"WOW-D{uuid.uuid4().hex[:6].upper()}",
        "customer_id": customer_id,
        "service_id": service_id,
        "status": OrderStatus.PENDING,
        "total_gold": 100000,
        "gold_paid": 0,
        "character_name": "DeadlineTest",
        "character_realm": "Silvermoon",
        "faction": Faction.HORDE,
        "region": Region.EU,
        "verification_code": generate_payment_code(),
        "notes": "Please play after 20:00",
        "payment_due_at": _now() - timedelta(minutes=1),
        "pay_to_character": "Bankalt",
        "pay_to_realm": "Draenor",
        **values,
    })


@pytest.fixture
def make_order(db_session, customer_user, test_service):
    async def build(**values) -> Order:
        order = _new_order(customer_user.id, test_service.id, **values)
        db_session.add(order)
        await db_session.commit()
        return order
    return build


@pytest.fixture
def add_receiver(db_session):
    """The first character that receives the gold of EU Horde, as an admin adds it in the panel."""
    async def add() -> None:
        db_session.add(GoldReceiver(
            region=Region.EU, faction=Faction.HORDE, character_name="Bankalt", character_realm="Draenor",
        ))
        await db_session.commit()
    return add


async def _cancellations(db_session, order: Order) -> list[OrderTransitionHistory]:
    return list(await db_session.scalars(
        select(OrderTransitionHistory)
        .where(OrderTransitionHistory.order_id == order.id, OrderTransitionHistory.to_value == "cancelled")
    ))


# ----------------------------------------------- every way to create an order


async def _from_web(clients, db_session, user, service) -> dict:
    return await clients.customer.post("/orders/", json={**CHARACTER, "service_id": str(service.id)})


async def _custom_from_web(clients, db_session, user, service):
    return await clients.customer.post("/orders/", json={**CHARACTER, "notes": "A quote, please"})


async def _again_from_web(clients, db_session, user, service):
    done = _new_order(user.id, service.id, status=OrderStatus.COMPLETED, gold_paid=100000)
    db_session.add(done)
    await db_session.commit()
    return await clients.customer.post(
        "/orders/", json={**CHARACTER, "service_id": str(service.id), "reorder_from_id": str(done.id)}
    )


async def _bundle_from_web(clients, db_session, user, service):
    bundle = Bundle(
        name="Deadline bundle", description="One run", discount_type="percentage", discount_value=10,
        price_eu=80000, price_us=80000, price_kr=80000, price_tw=80000, is_active=True,
        items=[BundleItem(service_id=service.id, quantity=1)],
    )
    db_session.add(bundle)
    await db_session.commit()
    return await clients.customer.post("/orders/", json={**CHARACTER, "bundle_id": str(bundle.id)})


async def _from_favorite(clients, db_session, user, service):
    favorite = OrderFavorite(user_id=user.id, service_id=service.id, name="Weekly", **CHARACTER)
    db_session.add(favorite)
    await db_session.commit()
    return await clients.customer.post(f"/customer/favorites/{favorite.id}/reorder")


async def _from_discord(clients, db_session, user, service, **values):
    return await clients.bot.post("/bot/orders", json={
        **CHARACTER, "discord_id": user.discord_id, "discord_username": user.discord_username,
        "service_id": str(service.id), "service_name": service.name, "total_gold": service.price_eu, **values,
    })


async def _from_advertiser(clients, db_session, user, service):
    return await clients.advertiser.post("/advertiser/orders", json={
        **CHARACTER, "customer_discord_id": user.discord_id, "service_id": str(service.id), "total_gold": 70000,
    })


async def _from_partner(clients, db_session, user, service):
    db_session.add(ApiPartner(
        name="Guild", api_key_hash=hashlib.sha256(b"partner-key").hexdigest(), permissions=["orders:create"],
    ))
    await db_session.commit()
    return await clients.bot.post("/partner/orders", headers={"X-Partner-Key": "partner-key"}, json={
        **CHARACTER, "customer_discord_id": user.discord_id, "service_id": str(service.id),
    })


async def _from_admin(clients, db_session, user, service):
    return await clients.admin.post("/admin/orders", json={
        **CHARACTER, "customer_discord_id": "900000000000000555", "service_id": str(service.id), "total_gold": 70000,
    })


@pytest.fixture
def clients(customer_client, admin_client, advertiser_client, bot_client):
    return SimpleNamespace(customer=customer_client, admin=admin_client, advertiser=advertiser_client, bot=bot_client)


@pytest.mark.parametrize("create, has_deadline", [
    (_from_web, True),
    (_again_from_web, True),
    (_bundle_from_web, True),
    (_from_favorite, True),
    (_from_discord, True),
    (_from_advertiser, True),
    (_from_partner, True),
    (_custom_from_web, False),  # it waits for a price
    (_from_admin, False),  # it is created already paid
], ids=lambda value: getattr(value, "__name__", None))
async def test_a_new_order_has_a_deadline_if_the_customer_can_pay_it(
    create, has_deadline, clients, db_session, customer_user, test_service
):
    response = await create(clients, db_session, customer_user, test_service)

    assert response.status_code in (200, 201), response.text
    order = await db_session.scalar(
        select(Order).where(Order.order_number == response.json()["order_number"])
        .execution_options(populate_existing=True)
    )
    assert _is_a_full_period(order.payment_due_at) if has_deadline else order.payment_due_at is None


async def test_an_order_saved_by_any_other_code_has_it_too(db_session, customer_user, test_service):
    """No route has to remember it: any code that saves an Order gets it."""
    order = Order(
        order_number="WOW-DPLAIN", verification_code=generate_payment_code(), customer_id=customer_user.id,
        service_id=test_service.id, total_gold=5000, **{**CHARACTER, "faction": Faction.HORDE, "region": Region.EU},
    )
    db_session.add(order)
    await db_session.commit()

    assert _is_a_full_period(order.payment_due_at)


@pytest.mark.parametrize("values", [{"gold_paid": 1}, {"status": OrderStatus.CONFIRMED}], ids=["paid", "confirmed"])
async def test_an_order_that_waits_for_no_payment_has_none(values, make_order):
    order = await make_order(payment_due_at=None, **values)

    assert order.payment_due_at is None


async def test_the_hours_are_a_setting(make_order, monkeypatch):
    monkeypatch.setattr(get_settings(), "payment_deadline_hours", 3)

    order = await make_order(payment_due_at=None)

    assert timedelta(hours=2) < order.payment_due_at - _now() <= timedelta(hours=3)


# ------------------------------------------------------- the period starts again


async def _price_from_bot(clients, order, total):
    return await clients.bot.patch(f"/bot/orders/{order.order_number}", json={"total_gold": total})


TRADE = {"gold_amount": 1000, "arrived_before": 0, "character_received": "Bank", "realm_received": "Silvermoon", "without_code": True}
REFUND = {**TRADE, "gold_amount": 40000, "arrived_before": 40000, "type": "refund"}


async def _price_with_a_bot_transaction(clients, order, total):
    return await clients.bot.post("/bot/transactions", json={
        **TRADE, "order_number": order.order_number, "confirmed_by_discord_id": ADMIN, "total_gold": total,
    })


async def _price_with_a_transaction(clients, order, total):
    return await clients.admin.post("/transactions", json={**TRADE, "order_id": str(order.id), "total_gold": total})


PRICES = [_price_from_bot, _price_with_a_bot_transaction, _price_with_a_transaction]


@pytest.mark.parametrize("set_price", PRICES)
async def test_the_first_price_starts_a_full_period(set_price, clients, db_session, make_order):
    """A custom order can wait days for its quote: that time is not the customer's."""
    order = await make_order(total_gold=0)

    assert (await set_price(clients, order, 90000)).status_code == 200

    await db_session.refresh(order)
    assert order.total_gold == 90000
    assert _is_a_full_period(order.payment_due_at)


async def test_a_changed_price_does_not_move_the_deadline(clients, db_session, make_order):
    due = _now() + timedelta(hours=2)
    order = await make_order(payment_due_at=due)

    assert (await _price_from_bot(clients, order, 90000)).status_code == 200

    await db_session.refresh(order)
    assert order.total_gold == 90000 and order.payment_due_at == due


async def test_a_rejected_payment_starts_a_full_period(clients, db_session, make_order):
    """Without it, an order older than a day would be cancelled a minute after the rejection."""
    order = await make_order(payment_submitted_at=_now())

    response = await clients.admin.post(f"/admin/orders/{order.id}/reject-payment", json={"reason": "No trade seen"})

    assert response.status_code == 200, response.text
    await db_session.refresh(order)
    assert order.payment_submitted_at is None
    assert _is_a_full_period(order.payment_due_at)


@pytest.mark.parametrize("with_version", [True, False])
async def test_an_unpaid_order_back_to_pending_starts_a_full_period(with_version, clients, db_session, make_order):
    order = await make_order(status=OrderStatus.CONFIRMED)
    body = {"status": "pending", "reason": "Confirmed by mistake"}

    response = await clients.admin.post(
        f"/admin/orders/{order.id}/override-status", json={**body, "version": order.version} if with_version else body
    )

    assert response.status_code == 200, response.text
    await db_session.refresh(order)
    assert order.status == OrderStatus.PENDING
    assert _is_a_full_period(order.payment_due_at)


async def _refund_from_bot(clients, order):
    return await clients.bot.post("/bot/transactions", json={
        **REFUND, "order_number": order.order_number, "confirmed_by_discord_id": ADMIN,
    })


async def _refund(clients, order):
    return await clients.admin.post("/transactions", json={**REFUND, "order_id": str(order.id)})


@pytest.mark.parametrize("refund", [_refund_from_bot, _refund])
async def test_a_part_payment_given_back_starts_a_full_period(refund, clients, db_session, make_order):
    """The same reason as a rejection: the customer has to pay again, and the old deadline is long gone."""
    order = await make_order(gold_paid=40000)

    assert (await refund(clients, order)).status_code == 200

    await db_session.refresh(order)
    assert order.gold_paid == 0
    assert _is_a_full_period(order.payment_due_at)


# ------------------------------------------------------------ an order for a later date

FAR, NEAR, PAST = timedelta(days=5), timedelta(hours=5), timedelta(days=-5)
TOO_FAR = timedelta(days=30000)  # no new order can ask for it, but one of before could
UTC, MADRID = timezone.utc, timezone(timedelta(hours=2))


def _is_the_limit(due: datetime) -> bool:
    limit = timedelta(days=get_settings().schedule_max_days)
    return limit - timedelta(minutes=1) < due - _now() <= limit


def _ends_as_agreed(order: Order, ahead: timedelta) -> bool:
    """At its time if it is far away, up to the limit. A date that is near or gone leaves the normal hours."""
    if ahead == TOO_FAR:
        return _is_the_limit(order.payment_due_at)
    return order.payment_due_at == order.scheduled_for if ahead == FAR else _is_a_full_period(order.payment_due_at)


@pytest.mark.parametrize("ahead", [FAR, NEAR, PAST, TOO_FAR], ids=["far", "near", "past", "too far"])
async def test_an_order_for_a_later_date_can_be_paid_until_then(ahead, make_order):
    order = await make_order(payment_due_at=None, scheduled_for=_now() + ahead)

    assert _ends_as_agreed(order, ahead)


@pytest.mark.parametrize("ahead, clock", [(FAR, UTC), (NEAR, UTC), (FAR, MADRID)], ids=["far", "near", "another clock"])
async def test_the_customer_of_schedule_reads_the_same_date_everywhere(
    ahead, clock, clients, db_session, customer_user, test_service, add_receiver
):
    """The request is the one of /schedule, which always sends UTC. The route accepts any offset and saves UTC."""
    await add_receiver()
    when = (datetime.now(clock) + ahead).replace(second=0, microsecond=0)

    response = await _from_discord(
        clients, db_session, customer_user, test_service,
        discord_avatar=None, notes=None, scheduled_for=when.isoformat(),
    )

    assert response.status_code == 200, response.text
    created = response.json()
    number = created["order_number"]
    on_the_web = (await clients.customer.get(f"/orders/lookup/{number}")).json()["payment_due_at"]
    in_the_ticket = (await clients.bot.get(f"/bot/orders/{number}")).json()["payment_due_at"]
    assert on_the_web == in_the_ticket == created["payment_due_at"]
    due = datetime.fromisoformat(on_the_web)
    assert due == when.astimezone(UTC).replace(tzinfo=None) if ahead == FAR else _is_a_full_period(due)


async def _first_price(clients, order):
    return await _price_from_bot(clients, order, 90000)


async def _reject(clients, order):
    return await clients.admin.post(f"/admin/orders/{order.id}/reject-payment", json={"reason": "No trade seen"})


async def _back_to_pending(clients, order):
    return await clients.admin.post(
        f"/admin/orders/{order.id}/override-status", json={"status": "pending", "reason": "Confirmed by mistake"}
    )


@pytest.mark.parametrize("ahead", [FAR, NEAR, PAST, TOO_FAR], ids=["far", "near", "past", "too far"])
@pytest.mark.parametrize("values, start", [
    ({"total_gold": 0}, _first_price),
    ({"payment_submitted_at": datetime(2026, 1, 1)}, _reject),
    ({"status": OrderStatus.CONFIRMED}, _back_to_pending),
    ({"gold_paid": 40000}, _refund_from_bot),
], ids=["first price", "rejected payment", "back to pending", "gold given back"])
async def test_a_period_that_starts_again_looks_at_the_date_too(values, start, ahead, clients, db_session, make_order):
    order = await make_order(scheduled_for=_now() + ahead, **values)

    assert (await start(clients, order)).status_code == 200

    await db_session.refresh(order)
    assert _ends_as_agreed(order, ahead)


async def test_an_order_for_a_later_date_is_cancelled_at_that_time(db_session, make_order, monkeypatch):
    when = _now() + FAR
    number = (await make_order(payment_due_at=None, scheduled_for=when)).order_number

    async def cancelled_at(moment: datetime) -> list[str]:
        monkeypatch.setattr(payment_deadline, "_utc_now_naive", lambda: moment)
        return [notice["order_number"] for notice in await main.cancel_unpaid_orders(db_session)]

    assert await cancelled_at(_now() + timedelta(days=2)) == []  # any other order is cancelled by now
    assert await cancelled_at(when - timedelta(minutes=1)) == []
    assert await cancelled_at(when + timedelta(minutes=1)) == [number]


async def test_the_limit_never_shortens_the_normal_hours(make_order, monkeypatch):
    monkeypatch.setattr(get_settings(), "payment_deadline_hours", 72)
    monkeypatch.setattr(get_settings(), "schedule_max_days", 1)

    order = await make_order(payment_due_at=None, scheduled_for=_now() + TOO_FAR)

    assert _is_a_full_period(order.payment_due_at)


# --------------------------------------------------- how far ahead an order can be asked for


@pytest.fixture
def ask_for(clients, db_session, customer_user, test_service, monkeypatch):
    """/schedule from somebody the site has never seen, with the clock stopped."""
    now = _now()
    monkeypatch.setattr(payment_deadline, "_utc_now_naive", lambda: now)
    newcomer = SimpleNamespace(discord_id="900000000000000777", discord_username="Newcomer")

    async def run(when: timedelta | str):
        if isinstance(when, timedelta):
            when = (now + when).replace(tzinfo=UTC).isoformat()
        return await _from_discord(clients, db_session, newcomer, test_service, scheduled_for=when)

    async def saved() -> tuple[int, int]:
        return (
            await db_session.scalar(select(func.count(User.id)).where(User.discord_id == newcomer.discord_id)),
            await db_session.scalar(select(func.count(Order.id))),
        )

    run.now, run.saved = now, saved
    return run


@pytest.mark.parametrize("when", [
    timedelta(days=60, microseconds=1),
    "2090-01-01T20:00:00+00:00",
    "9999-12-31T23:59:59-05:00",  # it does not exist in UTC
], ids=["just over", "2090", "the last year"])
async def test_a_time_over_the_limit_is_refused_and_creates_nothing(when, ask_for):
    before = await ask_for.saved()

    response = await ask_for(when)

    assert response.status_code == 422, response.text
    assert response.json()["detail"] == "Provide a time within the next 60 days"
    assert await ask_for.saved() == before and before[0] == 0


@pytest.mark.parametrize("ahead", [timedelta(days=60), timedelta(days=20)], ids=["exactly the limit", "a normal date"])
async def test_a_time_up_to_the_limit_is_accepted(ahead, ask_for, add_receiver):
    await add_receiver()
    response = await ask_for(ahead)

    assert response.status_code == 200, response.text
    created = response.json()
    assert datetime.fromisoformat(created["scheduled_for"]) == ask_for.now + ahead
    assert created["payment_due_at"] == created["scheduled_for"]


@pytest.mark.parametrize("days, said", [(3, "3 days"), (1, "1 day")])
async def test_the_limit_is_a_setting(days, said, ask_for, clients, monkeypatch):
    monkeypatch.setattr(get_settings(), "schedule_max_days", days)

    refused = await ask_for(timedelta(days=days, minutes=1))

    assert refused.status_code == 422
    assert refused.json()["detail"] == f"Provide a time within the next {said}"
    assert (await ask_for(timedelta(days=days))).status_code == 200
    # The bot reads it here to write it in the form.
    assert (await clients.bot.get("/config")).json()["schedule_max_days"] == days


async def test_the_limit_is_sixty_days_and_at_least_one():
    required = {"database_url": "postgresql://test", "bot_api_key": "k", "secret_key": "s"}

    assert Settings(**required).schedule_max_days == 60
    with pytest.raises(ValidationError):
        Settings(**required, schedule_max_days=0)


# --------------------------------------------------------------- who is cancelled


async def test_an_order_nobody_paid_in_time_is_cancelled_once(db_session, make_order):
    order = await make_order()
    number = order.order_number

    first = [notice["order_number"] for notice in await main.cancel_unpaid_orders(db_session)]
    second = [notice["order_number"] for notice in await main.cancel_unpaid_orders(db_session)]

    assert first == [number] and second == []
    await db_session.refresh(order)
    assert order.status == OrderStatus.CANCELLED
    # The customer's notes are theirs: the reason goes to the history.
    assert order.notes == "Please play after 20:00"
    entry, = await _cancellations(db_session, order)
    assert (entry.from_value, entry.actor_type, entry.actor_id) == ("pending", ActorType.SYSTEM, None)
    assert entry.reason == "Payment not received before the deadline"


@pytest.mark.parametrize("values", [
    {"payment_submitted_at": datetime(2026, 1, 1)},
    {"gold_paid": 1},
    {"total_gold": 0},
    {"payment_due_at": datetime(2126, 1, 1)},
    {"status": OrderStatus.CONFIRMED},
], ids=["marked as sent", "partly paid", "without a price", "not due yet", "already confirmed"])
async def test_who_is_never_cancelled(values, db_session, make_order):
    order = await make_order(**values)

    assert await main.cancel_unpaid_orders(db_session) == []

    await db_session.refresh(order)
    assert order.status == values.get("status", OrderStatus.PENDING)
    assert await _cancellations(db_session, order) == []


async def test_an_order_without_a_deadline_is_never_cancelled(db_session, make_order):
    order = await make_order()
    await db_session.execute(update(Order).where(Order.id == order.id).values(payment_due_at=None))
    await db_session.commit()

    assert await main.cancel_unpaid_orders(db_session) == []


# ----------------------------------------------------------- nobody can be paid yet

NOBODY = {"pay_to_character": None, "pay_to_realm": None}  # no character receives the gold of its region and faction


@pytest.fixture
def read_dates(clients):
    """Until when an order can be paid, as its page and its ticket read it."""
    async def read(order: Order) -> set[str | None]:
        return {
            (await clients.customer.get(f"/orders/lookup/{order.order_number}")).json().get("payment_due_at"),
            (await clients.bot.get(f"/bot/orders/{order.order_number}")).json()["payment_due_at"],
        }
    return read


@pytest.mark.parametrize("values", [{}, {"scheduled_for": _now() - timedelta(minutes=1)}], ids=["any", "its time came"])
async def test_the_time_does_not_run_while_there_is_nobody_to_pay(values, db_session, make_order, read_dates):
    """The customer waits for an admin. Nothing cancels it, not even the time that they asked for, and no date is shown."""
    order = await make_order(**NOBODY, **values)

    await main.run_payment_deadlines(db_session)

    await db_session.refresh(order)
    assert order.status == OrderStatus.PENDING and await read_dates(order) == {None}


@pytest.mark.parametrize("ahead", [None, FAR, PAST], ids=["any", "for a later date", "its time came"])
async def test_the_whole_period_starts_with_the_character(ahead, db_session, make_order, read_dates, add_receiver):
    order = await make_order(**NOBODY, scheduled_for=ahead and _now() + ahead)

    await add_receiver()
    await main.run_payment_deadlines(db_session)

    await db_session.refresh(order)
    assert (order.status, order.pay_to_character) == (OrderStatus.PENDING, "Bankalt")
    assert _ends_as_agreed(order, ahead or PAST)
    assert await read_dates(order) == {order.payment_due_at.isoformat()}


@pytest.mark.parametrize("create", [_from_web, _from_favorite, _from_discord], ids=lambda value: value.__name__)
@pytest.mark.parametrize("can_be_paid", [True, False])
async def test_a_new_order_says_a_date_only_if_it_can_be_paid(
    can_be_paid, create, clients, db_session, customer_user, test_service, read_dates, add_receiver
):
    if can_be_paid:
        await add_receiver()

    created = (await create(clients, db_session, customer_user, test_service)).json()

    order = await db_session.scalar(select(Order).where(Order.order_number == created["order_number"]))
    said = {created["payment_due_at"]} if "payment_due_at" in created else set()  # the favourites open its page
    said |= await read_dates(order)
    assert said == {order.payment_due_at.isoformat() if can_be_paid else None}


@pytest.mark.parametrize("values", [{"payment_submitted_at": datetime(2026, 1, 1)}, {"gold_paid": 1}], ids=["marked as sent", "partly paid"])
async def test_whoever_sent_gold_was_told_whom_to_pay(values, db_session, make_order, read_dates):
    """An admin said it in the ticket, so nothing changes for them: as always, nobody cancels it."""
    order = await make_order(**NOBODY, **values)

    assert await main.cancel_unpaid_orders(db_session) == []
    assert await read_dates(order) == {order.payment_due_at.isoformat()}


async def test_the_customer_gets_their_balance_back(db_session, make_order, customer_user):
    order = await make_order(loyalty_balance_used=700)
    before = await db_session.scalar(select(User.loyalty_balance).where(User.id == customer_user.id)) or 0

    await main.cancel_unpaid_orders(db_session)

    assert await db_session.scalar(select(User.loyalty_balance).where(User.id == customer_user.id)) == before + 700
    logged = await db_session.scalar(select(AuditLog).where(
        AuditLog.action == AuditAction.REFUND_ISSUED, AuditLog.resource_id == str(order.id),
    ))
    # Nobody did it from Discord any more.
    assert logged.user_id is None and logged.user_name == "Payment deadline"


async def test_an_order_that_fails_does_not_stop_the_next(db_session, make_order, monkeypatch):
    broken = await make_order(payment_due_at=_now() - timedelta(hours=2))
    healthy = await make_order()
    broken_id, broken_number, healthy_number = broken.id, broken.order_number, healthy.order_number
    real, logged = _settlement.settle_cancellation, []

    async def flaky(db, order, *args, **kwargs):
        if order.id == broken_id:
            raise RuntimeError("boom")
        return await real(db, order, *args, **kwargs)

    monkeypatch.setattr(_settlement, "settle_cancellation", flaky)
    monkeypatch.setattr(main.audit_logger, "error", lambda message, *args, **kwargs: logged.append(args[0]))

    assert [n["order_number"] for n in await main.cancel_unpaid_orders(db_session)] == [healthy_number]
    assert logged == [broken_id]
    # Nothing of the failed one was saved, and the next pass tries again.
    assert await db_session.scalar(select(Order.status).where(Order.id == broken_id)) == OrderStatus.PENDING
    monkeypatch.setattr(_settlement, "settle_cancellation", real)
    assert [n["order_number"] for n in await main.cancel_unpaid_orders(db_session)] == [broken_number]


# ------------------------------------------------------------- telling the customer


@pytest.fixture
def told(monkeypatch):
    """What one pass tells the web (the parties of an order, one user) and Discord."""
    sent = {"parties": [], "personal": [], "discord": []}

    async def notify_order_update(data, customer_id=None, booster_id=None):
        sent["parties"].append((data, customer_id, booster_id))

    async def send_personal(message, user_id):
        sent["personal"].append((message, str(user_id)))
        return set()

    async def send_discord_notification(**message):
        sent["discord"].append(message)

    monkeypatch.setattr(manager, "notify_order_update", notify_order_update)
    monkeypatch.setattr(manager, "send_personal", send_personal)
    monkeypatch.setattr(notification_service, "send_discord_notification", send_discord_notification)
    return sent


async def test_the_web_hears_it_like_any_cancellation(told, db_session, make_order, customer_user):
    order = await make_order()

    await main.run_payment_deadlines(db_session)

    assert told["parties"] == [(
        {"id": str(order.id), "order_number": order.order_number, "status": "cancelled"}, str(customer_user.id), None,
    )]
    (message, user_id), = told["personal"]
    assert user_id == str(customer_user.id) and message["type"] == "notification"
    assert message["data"]["notification_type"] == "order_cancelled"
    saved, = await db_session.scalars(select(Notification).where(Notification.order_id == order.id))
    assert saved.type == NotificationType.ORDER_CANCELLED and saved.user_id == customer_user.id


async def test_discord_is_left_to_the_bot(told, customer_client, db_session, make_order):
    """The bot writes one direct message, with the reason, when it closes the payment ticket: whoever cancels the order."""
    await make_order()
    await main.run_payment_deadlines(db_session)
    by_hand = await make_order(payment_due_at=_now() + timedelta(hours=1))
    assert (await customer_client.post(f"/orders/{by_hand.id}/cancel")).status_code == 200

    assert told["discord"] == []
    assert len([message for message, _ in told["personal"] if message["type"] == "notification"]) == 2


async def test_a_failed_message_does_not_silence_the_rest(told, monkeypatch, db_session, make_order):
    first = await make_order(payment_due_at=_now() - timedelta(hours=2))
    second = await make_order()
    first_number, second_number = first.order_number, second.order_number
    second_id = second.id

    async def notify_order_update(data, *args):
        if data["order_number"] == first_number:
            raise RuntimeError("socket")
        told["parties"].append(data["order_number"])

    monkeypatch.setattr(manager, "notify_order_update", notify_order_update)

    await main.run_payment_deadlines(db_session)

    assert told["parties"] == [second_number]
    assert await db_session.scalar(select(Notification.id).where(Notification.order_id == second_id))


async def test_the_bot_reads_why_an_order_was_cancelled(clients, db_session, make_order):
    late = await make_order()
    await main.cancel_unpaid_orders(db_session)
    by_hand = await make_order()
    assert (await clients.customer.post(f"/orders/{by_hand.id}/cancel")).status_code == 200

    listed = (await clients.bot.get("/bot/orders", params={"status": "cancelled", "limit": 200})).json()["orders"]

    why = {order["order_number"]: order["payment_expired"] for order in listed}
    assert why[late.order_number] is True and why[by_hand.order_number] is False


async def test_the_bot_finds_an_old_order_among_newer_cancellations(clients, db_session, make_order):
    """The bot reads the first 50 cancelled orders, newest first, and nobody else sends this message."""
    late = await make_order(created_at=_now() - timedelta(days=30))
    late_id, late_number = late.id, late.order_number
    db_session.add_all([
        _new_order(late.customer_id, late.service_id, status=OrderStatus.CANCELLED) for _ in range(50)
    ])
    await db_session.commit()
    await main.cancel_unpaid_orders(db_session)

    async def first_page():
        listed = (await clients.bot.get("/bot/orders", params={"status": "cancelled"})).json()["orders"]
        return [order["order_number"] for order in listed]

    assert (await first_page())[0] == late_number
    # Once told it leaves its place: more than 50 can expire in one pass.
    assert (await clients.bot.post(f"/bot/orders/{late_id}/mark-cancellation-dm-sent")).status_code == 200
    assert late_number not in await first_page()


@pytest.mark.parametrize("days, is_found", [(0, True), (30, False)], ids=["now", "long ago"])
async def test_the_bot_finds_an_old_order_that_somebody_cancels(days, is_found, clients, db_session, make_order):
    """Its customer and its team read it in Discord. One that was never told is not told weeks later."""
    order = await make_order(created_at=_now() - timedelta(days=60))
    number = order.order_number
    assert (await clients.customer.post(f"/orders/{order.id}/cancel")).status_code == 200
    ended = await db_session.scalar(select(OrderTransitionHistory).where(
        OrderTransitionHistory.order_id == order.id, OrderTransitionHistory.to_value == "cancelled",
    ))
    ended.created_at = _now() - timedelta(days=days)
    db_session.add_all([
        _new_order(order.customer_id, order.service_id, status=OrderStatus.CANCELLED) for _ in range(50)
    ])
    await db_session.commit()

    listed = (await clients.bot.get("/bot/orders", params={"status": "cancelled"})).json()["orders"]

    assert (number in [each["order_number"] for each in listed]) is is_found


# ---------------------------------------------------------------- where it is shown


async def test_who_reads_the_deadline(clients, db_session, make_order):
    created = (await clients.customer.post("/orders/", json={**CHARACTER, "notes": "Quote"})).json()
    order = await make_order(payment_due_at=datetime(2126, 5, 1, 18, 30))
    due = "2126-05-01T18:30:00"

    # The checkout and the order page of the customer, and the payment ticket of the bot.
    assert created["payment_due_at"] is None
    assert (await clients.customer.get(f"/orders/lookup/{order.order_number}")).json()["payment_due_at"] == due
    assert (await clients.bot.get(f"/bot/orders/{order.order_number}")).json()["payment_due_at"] == due
    assert "payment_due_at" not in (await clients.customer.get(f"/orders/{order.id}")).json()
    listed = (await clients.customer.get("/orders/", params={"my_orders": True})).json()["orders"]
    assert listed and not any("payment_due_at" in item for item in listed)


# ------------------------------------------------------------- nobody crosses the task


@asynccontextmanager
async def _saved(session_factory, order: Order):
    """An order that several real connections can see. db_session shares one and never commits for real."""
    order_id = order.id
    async with session_factory() as session:
        session.add(order)
        await session.commit()
    try:
        yield order_id
    finally:
        async with session_factory() as session:
            for model in (OrderTransitionHistory, Notification, Transaction):
                await session.execute(delete(model).where(model.order_id == order_id))
            await session.execute(delete(Order).where(Order.id == order_id))
            await session.commit()


async def _reader(session_factory, order_id) -> Order:
    async with session_factory() as session:
        return await session.get(Order, order_id)


async def _is_waiting(task: asyncio.Task) -> bool:
    done, _ = await asyncio.wait({task}, timeout=0.5)
    return not done


async def test_a_payment_marked_while_the_task_cancels_comes_too_late(
    session_factory, customer_user, test_service, monkeypatch
):
    order = _new_order(customer_user.id, test_service.id)
    real, clicks, waited = _settlement.settle_cancellation, [], []

    async with _saved(session_factory, order) as order_id:
        async with session_factory() as canceller, session_factory() as customer:

            async def settle_while_the_customer_clicks(db, order, *args, **kwargs):
                clicks.append(asyncio.create_task(submit_payment(order_id, BackgroundTasks(), db=customer, current_user=customer_user)))
                waited.append(await _is_waiting(clicks[0]))
                return await real(db, order, *args, **kwargs)

            monkeypatch.setattr(_settlement, "settle_cancellation", settle_while_the_customer_clicks)
            await asyncio.wait_for(main.cancel_unpaid_orders(canceller), timeout=10)

            with pytest.raises(HTTPException) as refused:
                await asyncio.wait_for(clicks[0], timeout=10)

        assert waited == [True] and refused.value.status_code == 400
        saved = await _reader(session_factory, order_id)
        assert saved.status == OrderStatus.CANCELLED and saved.payment_submitted_at is None


async def test_the_task_does_not_touch_an_order_somebody_is_changing(session_factory, customer_user, test_service):
    order = _new_order(customer_user.id, test_service.id)
    async with _saved(session_factory, order) as order_id:
        async with session_factory() as customer, session_factory() as canceller:
            await customer.execute(select(Order.id).where(Order.id == order_id).with_for_update())

            skipped = await asyncio.wait_for(main.cancel_unpaid_orders(canceller), timeout=10)

            assert order_id not in [notice["id"] for notice in skipped]
            await customer.rollback()
        assert (await _reader(session_factory, order_id)).status == OrderStatus.PENDING


async def test_a_payment_marked_after_the_order_was_listed_wins(
    session_factory, customer_user, test_service, monkeypatch
):
    """The pass lists the orders first and locks them one by one: the rule is checked again."""
    order = _new_order(customer_user.id, test_service.id)
    async with _saved(session_factory, order) as order_id:
        async with session_factory() as canceller:
            listing = canceller.scalars

            async def list_and_submit(statement):
                listed = await listing(statement)
                monkeypatch.setattr(canceller, "scalars", listing)
                async with session_factory() as customer:
                    await submit_payment(order_id, BackgroundTasks(), db=customer, current_user=customer_user)
                return listed

            monkeypatch.setattr(canceller, "scalars", list_and_submit)
            await main.cancel_unpaid_orders(canceller)

        saved = await _reader(session_factory, order_id)
        assert saved.status == OrderStatus.PENDING and saved.payment_submitted_at is not None


async def test_a_rejection_waits_for_who_holds_the_order(session_factory, customer_user, admin_user, test_service):
    """Two admins at once: whoever comes second reads what the first one saved."""
    order = _new_order(customer_user.id, test_service.id, payment_submitted_at=_now())
    async with _saved(session_factory, order) as order_id:
        async with session_factory() as first, session_factory() as second:
            await first.execute(select(Order.id).where(Order.id == order_id).with_for_update())
            rejection = asyncio.create_task(reject_order_payment(
                order_id, RejectPaymentRequest(reason="No trade seen"), SimpleNamespace(client=None),
                BackgroundTasks(), admin=admin_user, db=second,
            ))
            waited = await _is_waiting(rejection)
            await first.execute(update(Order).where(Order.id == order_id).values(status=OrderStatus.CONFIRMED))
            await first.commit()

            with pytest.raises(HTTPException) as refused:
                await asyncio.wait_for(rejection, timeout=10)

        assert waited and refused.value.status_code == 400
        assert (await _reader(session_factory, order_id)).payment_submitted_at is not None


# ------------------------------------------------------------------------ the task


async def test_the_task_runs_the_pass_until_the_app_stops(monkeypatch):
    passes = []

    async def run(db):
        passes.append(db)
        if len(passes) == 1:
            raise RuntimeError("database is away")  # one bad pass does not end the task
        raise asyncio.CancelledError

    async def no_wait(seconds):
        assert seconds <= 60

    monkeypatch.setattr(main, "run_payment_deadlines", run)
    monkeypatch.setattr(main.asyncio, "sleep", no_wait)

    with pytest.raises(asyncio.CancelledError):
        await main.payment_deadline_task()

    assert len(passes) == 2


async def test_the_app_starts_and_stops_the_task():
    # The tests never run the lifespan: without this, nobody would miss the task.
    source = inspect.getsource(main.lifespan)

    assert "payment_task = asyncio.create_task(payment_deadline_task())" in source
    assert "payment_task.cancel()" in source


# ------------------------------------------------------------------ the migrations


def _migration_sql(revision: str, name: str) -> str:
    """The migration's SQL, read without importing the file (see test_total_completed.py)."""
    for node in ast.parse((MIGRATIONS / f"{revision}.py").read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{name} not found in the migration")


@pytest.mark.parametrize("values, gets_one", [
    ({}, True),
    ({"payment_submitted_at": datetime(2026, 1, 1)}, False),
    ({"gold_paid": 1}, False),
    ({"total_gold": 0}, False),
    ({"status": OrderStatus.CONFIRMED}, False),
    ({"status": OrderStatus.CANCELLED}, False),
], ids=["unpaid", "marked as sent", "partly paid", "without a price", "confirmed", "cancelled"])
async def test_the_orders_of_before_get_a_full_day(values, gets_one, db_session, make_order):
    """Nobody loses an order the moment the version is installed."""
    order = await make_order(created_at=_now() - timedelta(days=30), **values)
    await db_session.execute(update(Order).where(Order.id == order.id).values(payment_due_at=None))

    await db_session.execute(text(_migration_sql("052_order_payment_due_at", "GIVE_DEADLINE")))

    await db_session.refresh(order)
    if gets_one:
        assert timedelta(hours=23, minutes=59) < order.payment_due_at - _now() <= timedelta(hours=24)
    else:
        assert order.payment_due_at is None


DUE = _now() + timedelta(hours=20)
LATER = DUE + timedelta(days=7)


@pytest.mark.parametrize("values, expected", [
    ({"scheduled_for": LATER}, LATER),
    ({"scheduled_for": DUE - timedelta(hours=5)}, DUE),
    ({}, DUE),
    ({"scheduled_for": LATER, "payment_due_at": None, "gold_paid": 1}, None),
    ({"scheduled_for": LATER, "status": OrderStatus.CONFIRMED}, DUE),
    ({"scheduled_for": LATER, "status": OrderStatus.CANCELLED}, DUE),
], ids=["later", "before the deadline", "no date", "without a deadline", "confirmed", "cancelled"])
async def test_the_orders_already_scheduled_get_their_time(values, expected, db_session, make_order):
    order = await make_order(**{"payment_due_at": DUE, **values})

    await db_session.execute(text(_migration_sql("053_scheduled_payment_due_at", "USE_SCHEDULED_TIME")))

    await db_session.refresh(order)
    assert order.payment_due_at == expected


async def test_an_order_scheduled_too_far_ahead_does_not_wait_for_years(db_session, make_order):
    order = await make_order(payment_due_at=DUE, scheduled_for=datetime(2090, 1, 1))

    await db_session.execute(text(_migration_sql("053_scheduled_payment_due_at", "USE_SCHEDULED_TIME")))

    await db_session.refresh(order)
    assert _is_the_limit(order.payment_due_at)
