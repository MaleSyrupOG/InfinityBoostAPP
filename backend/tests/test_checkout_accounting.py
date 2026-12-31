"""Regression coverage for customer verification codes and per-booster accounting."""
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.models.order import (
    BoosterRole, Faction, Order, OrderBooster, OrderBoosterStatus, OrderStatus,
    PaymentStatus, Region,
)
from app.models.user import User
from app.models.transaction import Transaction, TransactionType
from app.routers.admin.payments import get_booster_earnings, get_advertiser_earnings
from app.routers.booster_payments import _process_payment_confirmation
from app.utils.code_generation import generate_payment_code


async def test_verification_code_only_in_customer_checkout_and_lookup(customer_client, test_service):
    created = await customer_client.post("/orders/", json={
        "service_id": str(test_service.id), "character_name": "Testchar",
        "character_realm": "Silvermoon", "faction": "horde", "region": "eu",
    })
    assert created.status_code == 200
    data = created.json()
    lookup = await customer_client.get("/orders/lookup/" + data["order_number"])
    detail = await customer_client.get("/orders/" + data["id"])
    listing = await customer_client.get("/orders/?my_orders=true")
    assert data.get("verification_code")
    assert lookup.json()["verification_code"] == data["verification_code"] == detail.json()["verification_code"]
    assert "verification_code" not in listing.json()["orders"][0]


def completed_order(customer, gold, size=1):
    return Order(
        id=uuid.uuid4(), order_number="WOW-" + uuid.uuid4().hex[:8].upper(),
        customer_id=customer.id, status=OrderStatus.COMPLETED, total_gold=gold,
        gold_paid=gold, character_name="Testchar", character_realm="Silvermoon",
        faction=Faction.HORDE, region=Region.EU, required_boosters=size,
        verification_code=generate_payment_code(),
    )


async def test_bot_history_never_falls_back_to_all_customers(
    db_session, bot_client, customer_user, booster_user,
):
    mine = completed_order(customer_user, 10000)
    other = completed_order(booster_user, 20000)
    db_session.add_all([mine, other])
    await db_session.flush()
    for customer_id in ("999999999999999999", "", " "):
        response = await bot_client.get("/bot/orders", params={"customer_discord_id": customer_id})
        assert response.status_code == 200
        assert response.json() == {"orders": [], "total": 0}
    filtered = await bot_client.get("/bot/orders", params={"customer_discord_id": customer_user.discord_id})
    assert [row["order_number"] for row in filtered.json()["orders"]] == [mine.order_number]
    all_orders = await bot_client.get("/bot/orders")
    assert {row["order_number"] for row in all_orders.json()["orders"]} >= {mine.order_number, other.order_number}
    page1 = await bot_client.get("/bot/orders", params={"limit": 1})
    page2 = await bot_client.get("/bot/orders", params={"limit": 1, "offset": 1})
    assert page1.json()["orders"] + page2.json()["orders"] == all_orders.json()["orders"][:2]


async def test_bot_statistics_include_orders_in_every_state(db_session, bot_client, customer_user):
    rows = []
    for status in OrderStatus:
        order = completed_order(customer_user, 10000)
        order.status = status
        order.gold_paid = 10000 if status == OrderStatus.COMPLETED else 0
        rows.append(order)
    db_session.add_all(rows)
    await db_session.flush()
    result = await bot_client.get("/bot/stats/orders")
    assert result.status_code == 200
    stats = result.json()
    assert stats["counts"] == {status.value: 1 for status in OrderStatus}
    assert stats["gold_received"] == stats["completed_gold"] == 10000


async def test_bot_schedule_uses_real_service_and_persists_utc(bot_client, test_service, customer_user, admin_client):
    when = (datetime.now(timezone.utc) + timedelta(days=1)).replace(microsecond=0)
    payload = {
        "discord_id": customer_user.discord_id, "discord_username": "Test Customer",
        "service_id": str(test_service.id), "service_name": test_service.name,
        "character_name": "Testchar", "character_realm": "Silvermoon", "region": "eu", "faction": "horde",
        "total_gold": test_service.price_eu, "scheduled_for": when.isoformat(),
    }
    created = await bot_client.post("/bot/orders", json=payload)
    assert created.status_code == 200
    order = created.json()
    detail = await bot_client.get("/bot/orders/" + order["order_number"])
    assert detail.json()["scheduled_for"] == order["scheduled_for"] == when.replace(tzinfo=None).isoformat()
    dashboard = await admin_client.get("/orders/" + order["id"])
    assert dashboard.json()["scheduled_for"] == order["scheduled_for"]
    repriced = await bot_client.post("/bot/orders", json={**payload, "total_gold": test_service.price_eu + 1})
    assert repriced.status_code == 409 and f"{test_service.price_eu:,}g" in repriced.json()["detail"]
    for invalid in ("tomorrow", "2020-01-01T10:00:00+00:00", "2050-01-01T10:00:00"):
        result = await bot_client.post("/bot/orders", json={**payload, "scheduled_for": invalid})
        assert result.status_code == 422


def participation(order, booster, amount):
    return OrderBooster(
        order_id=order.id, booster_id=booster.id, role=BoosterRole.TANK,
        status=OrderBoosterStatus.COMPLETED, payout_amount=amount,
        payment_status=PaymentStatus.UNPAID,
    )


def payment(booster, orders, amount):
    return SimpleNamespace(
        id=uuid.uuid4(), booster_id=booster.id, amount=amount, payment_code="TEST",
        order_ids=json.dumps([str(order.id) for order in orders]),
    )


async def test_unequal_payouts_are_recorded_per_order(db_session, customer_user, booster_user):
    small = completed_order(customer_user, 15385)
    large = completed_order(customer_user, 61539)
    db_session.add_all([small, large])
    await db_session.flush()
    db_session.add_all([participation(small, booster_user, 10000), participation(large, booster_user, 40000)])
    await db_session.flush()
    await _process_payment_confirmation(payment(booster_user, [small, large], 50000), booster_user, db_session)
    rows = await db_session.execute(
        select(Transaction.order_id, Transaction.gold_amount).where(Transaction.type == TransactionType.PAYOUT)
    )
    assert dict(rows.all()) == {small.id: 10000, large.id: 40000}


async def test_group_only_credits_the_recipient(db_session, customer_user, booster_user, booster2_user, admin_user):
    order = completed_order(customer_user, 100000, 2)
    db_session.add(order)
    await db_session.flush()
    db_session.add_all([participation(order, b, 32500) for b in (booster_user, booster2_user)])
    await db_session.flush()
    await _process_payment_confirmation(payment(booster_user, [order], 32500), booster_user, db_session)
    report = await get_booster_earnings(admin=admin_user, db=db_session)
    assert {row["booster_id"]: row["unpaid"] for row in report["orders"]} == {
        str(booster_user.id): 0, str(booster2_user.id): 32500,
    }


async def test_payment_panel_total_matches_allocated_orders(db_session, customer_user, booster_user, admin_user):
    done = completed_order(customer_user, 100000)
    ongoing = completed_order(customer_user, 100000)
    ongoing.status = OrderStatus.IN_PROGRESS
    legacy = completed_order(customer_user, 100000)
    legacy.booster_id = booster_user.id
    db_session.add_all([done, ongoing, legacy])
    await db_session.flush()
    active = participation(ongoing, booster_user, 65000)
    active.status = OrderBoosterStatus.ACTIVE
    db_session.add_all([participation(done, booster_user, 65000), active])
    await db_session.flush()
    report = await get_booster_earnings(admin=admin_user, db=db_session)
    summary = report["booster_totals"][0]
    assert summary["total_unpaid"] == 65000
    assert summary["unpaid_order_ids"] == [str(done.id)]
    assert summary["total_paid"] == 0
    assert summary["legacy_unpaid"] == 65000
    assert summary["in_progress"] == 65000


@pytest.mark.parametrize("gold, balance, boosters", [(100_000, 0, 1), (60_000, 40_000, 1), (0, 100_000, 1), (60_000, 40_001, 2)])
async def test_what_an_order_without_places_owes_is_what_can_be_written_down(
    gold, balance, boosters, db_session, customer_user, booster_user, admin_client, bot_client,
):
    """The balance of the customer pays its booster too. Booster Payouts, /admin payout and what the API takes are one number."""
    order = completed_order(customer_user, gold, boosters)
    order.booster_id, order.gold_paid, order.affiliate_balance_used, order.loyalty_balance_used = booster_user.id, gold, balance - 1 if balance else 0, balance and 1
    db_session.add(order)
    await db_session.commit()

    listed, = [one for one in (await admin_client.get("/admin/booster-earnings")).json()["orders"] if one["order_id"] == str(order.id)]
    in_discord = (await bot_client.get(f"/bot/transactions/{order.order_number}")).json()["boosters_earn"]

    async def written(amount: int):
        return await admin_client.post("/transactions", json={
            "order_number": order.order_number, "type": "payout", "gold_amount": amount, "arrived_before": 0,
            "character_received": "Alt", "realm_received": "Draenor",
        })
    assert listed["booster_earnings"] == listed["unpaid"] == in_discord == (gold + balance) * 65 // 100 // boosters * boosters
    assert (await written(in_discord + 1)).status_code == 409
    assert (await written(in_discord)).status_code == 200
    again, = [one for one in (await admin_client.get("/admin/booster-earnings")).json()["orders"] if one["order_id"] == str(order.id)]
    assert (again["paid_out"], again["unpaid"], again["payment_status"]) == (in_discord, 0, "paid")


@pytest.mark.parametrize("problem", ["duplicate", "mismatch", "missing", "paid", "malformed"])
async def test_invalid_batch_cannot_create_payout(db_session, customer_user, booster_user, problem):
    order = completed_order(customer_user, 100000)
    db_session.add(order)
    await db_session.flush()
    row = participation(order, booster_user, 65000)
    if problem == "paid":
        row.payment_status = PaymentStatus.PAID
    db_session.add(row)
    await db_session.flush()
    p = payment(booster_user, [order], 64999 if problem == "mismatch" else 65000)
    if problem == "duplicate":
        p.order_ids = json.dumps([str(order.id)] * 2)
    if problem == "missing":
        p.order_ids = json.dumps([str(order.id), str(uuid.uuid4())])
    if problem == "malformed":
        p.order_ids = "{"
    with pytest.raises(HTTPException) as error:
        await _process_payment_confirmation(p, booster_user, db_session)
    assert error.value.status_code in (400, 409, 422)
    assert not (await db_session.execute(select(Transaction))).all()


async def test_admin_only_owes_completed_advertiser_commission(db_session, customer_user, advertiser_user, admin_user):
    done = completed_order(customer_user, 100000)
    running = completed_order(customer_user, 100000)
    running.status = OrderStatus.IN_PROGRESS
    for order in (done, running):
        order.advertiser_id = advertiser_user.id
        order.advertiser_commission_rate_bp = 2500
    done.commission_rate_at_completion = 0.30
    db_session.add_all([running, done])
    await db_session.flush()
    report = await get_advertiser_earnings(admin=admin_user, db=db_session)
    assert report["advertisers"][0]["unpaid"] == 25000
    assert report["advertisers"][0]["unpaid_order_ids"] == [str(done.id)]


async def test_bot_cancel_returns_credit_once(bot_client, customer_user, db_session):
    order = completed_order(customer_user, 45000)
    order.status = OrderStatus.PENDING
    order.gold_paid = 0
    order.loyalty_balance_used = 5000
    db_session.add(order)
    await db_session.flush()
    start = customer_user.loyalty_balance
    for status in (200, 409):  # the second one reads that it is cancelled already
        response = await bot_client.patch(f"/bot/orders/{order.order_number}", json={"status": "cancelled"})
        assert response.status_code == status
    balance = await db_session.scalar(select(User.loyalty_balance).where(User.id == customer_user.id))
    assert balance == start + 5000


@pytest.mark.parametrize("channel", ["bot", "partial_review"])
async def test_completion_creates_payable_participation(
    bot_client, admin_client, customer_user, booster_user, db_session, channel
):
    order = completed_order(customer_user, 100000)
    order.status = OrderStatus.IN_PROGRESS
    order.booster_id = booster_user.id
    db_session.add(order)
    await db_session.flush()
    row = participation(order, booster_user, None)
    row.status = OrderBoosterStatus.ACTIVE
    db_session.add(row)
    await db_session.flush()
    if channel == "bot":
        response = await bot_client.patch(f"/bot/orders/{order.order_number}", json={"status": "completed"})
    else:
        response = await admin_client.post(
            f"/admin/orders/{order.id}/review-partial-completion",
            json={"decision": "complete", "reason": "Validated objectives"},
        )
    assert response.status_code == 200
    await db_session.refresh(row)
    assert row.status == OrderBoosterStatus.COMPLETED
    assert row.payout_amount == 65000


async def test_access_decoder_enforces_token_purpose(customer_user):
    from app.services.auth import create_refresh_token, decode_token

    renewal = await create_refresh_token(customer_user.discord_id)
    with pytest.raises(HTTPException) as error:
        decode_token(renewal)
    assert error.value.status_code == 401


async def test_refresh_grant_can_only_be_consumed_once(customer_user):
    import asyncio
    from app.services.auth import create_refresh_token, validate_refresh_token

    token = await create_refresh_token(customer_user.discord_id)
    outcomes = await asyncio.gather(
        validate_refresh_token(token, consume=True),
        validate_refresh_token(token, consume=True),
        return_exceptions=True,
    )
    assert sum(isinstance(value, dict) for value in outcomes) == 1
    assert sum(isinstance(value, HTTPException) and value.status_code == 401 for value in outcomes) == 1
