"""Payment flow tests.

Covers the booster payment initiate/confirm lifecycle, role gating on
payment endpoints, double-confirmation prevention, and admin gold
transaction recording with auto-confirm logic on orders.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest

from app.models.order import Order, OrderStatus, Faction, Region
from app.models.transaction import TransactionType
from app.utils.code_generation import generate_payment_code
from tests.test_booster_payments import owes  # noqa: F401  a fixture

pytestmark = pytest.mark.asyncio(loop_scope="session")


def _utc_now_naive() -> datetime:
    """Return current UTC time as a naive datetime (matches conftest helper)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------------------
# Booster Payment Lifecycle
# ---------------------------------------------------------------------------


async def test_admin_can_initiate_booster_payment(
    admin_client, booster_user, db_session, owes,  # noqa: F811
):
    """Admin can initiate a booster payment, receiving a payment code."""
    resp = await admin_client.post(
        "/booster-payments/initiate",
        json={**await owes(booster_user, 100000), "notes": "Test payout"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["amount"] == 100000
    assert body["status"] == "pending"
    assert body["payment_code"].startswith("PAY-")
    assert body["booster_name"] == booster_user.discord_username


async def test_booster_can_confirm_payment_with_code(
    admin_client, booster_client, booster_user, db_session, owes,  # noqa: F811
):
    """Booster confirms a payment using the correct payment code."""
    # Admin initiates payment
    init_resp = await admin_client.post(
        "/booster-payments/initiate",
        json=await owes(booster_user, 50000),
    )
    assert init_resp.status_code == 200
    payment_code = init_resp.json()["payment_code"]

    sent = await admin_client.post(f"/booster-payments/{init_resp.json()['id']}/mark-sent")
    assert sent.status_code == 200
    # Booster confirms
    confirm_resp = await booster_client.post(
        "/booster-payments/confirm",
        json={"payment_code": payment_code},
    )
    assert confirm_resp.status_code == 200
    body = confirm_resp.json()
    assert body["message"] == "Payout confirmed"
    assert body["amount"] == 50000


async def test_double_confirm_rejected(
    admin_client, booster_client, booster_user, db_session, owes,  # noqa: F811
):
    """Confirming an already-confirmed payment returns 400."""
    # Initiate
    init_resp = await admin_client.post(
        "/booster-payments/initiate",
        json=await owes(booster_user, 25000),
    )
    code = init_resp.json()["payment_code"]

    sent = await admin_client.post(f"/booster-payments/{init_resp.json()['id']}/mark-sent")
    assert sent.status_code == 200
    # First confirm succeeds
    first = await booster_client.post(
        "/booster-payments/confirm",
        json={"payment_code": code},
    )
    assert first.status_code == 200

    # Second confirm is rejected
    second = await booster_client.post(
        "/booster-payments/confirm",
        json={"payment_code": code},
    )
    assert second.status_code == 400
    assert second.json()["detail"] == "You have already confirmed this payout"


async def test_customer_cannot_access_booster_payments(customer_client):
    """A customer cannot view booster payment endpoints (403)."""
    resp = await customer_client.get("/booster-payments/my-payments")
    assert resp.status_code == 403


async def test_invalid_payment_code_rejected(booster_client):
    """An invalid payment code returns 404."""
    resp = await booster_client.post(
        "/booster-payments/confirm",
        json={"payment_code": "PAY-INVALID"},
    )
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Admin Gold Transaction Recording
# ---------------------------------------------------------------------------


async def test_admin_record_payment_transaction(
    admin_client, admin_user, customer_user, test_service, db_session
):
    """Admin can record a gold payment transaction on an order."""
    now = _utc_now_naive()
    order = Order(
        id=uuid.uuid4(),
        order_number="WOW-T001",
        customer_id=customer_user.id,
        service_id=test_service.id,
        total_gold=100000,
        gold_paid=0,
        character_name="TestChar",
        character_realm="Silvermoon",
        faction=Faction.ALLIANCE,
        region=Region.EU,
        status=OrderStatus.PENDING,
        verification_code=generate_payment_code(),
        created_at=now,
        updated_at=now,
    )
    db_session.add(order)
    await db_session.flush()

    resp = await admin_client.post(
        "/transactions",
        json={
            "order_id": str(order.id),
            "type": "payment",
            "gold_amount": 100000,
            "character_received": "GoldChar",
            "realm_received": "Silvermoon",
            "payment_code": order.verification_code,
            "arrived_before": 0,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["gold_amount"] == 100000
    assert body["type"] == "payment"


async def test_payment_auto_confirms_order_when_fully_paid(
    admin_client, admin_user, customer_user, test_service, db_session
):
    """When gold_paid reaches total_gold on a PENDING order, status auto-confirms."""
    now = _utc_now_naive()
    order = Order(
        id=uuid.uuid4(),
        order_number="WOW-T002",
        customer_id=customer_user.id,
        service_id=test_service.id,
        total_gold=50000,
        gold_paid=0,
        character_name="AutoChar",
        character_realm="Silvermoon",
        faction=Faction.HORDE,
        region=Region.EU,
        status=OrderStatus.PENDING,
        verification_code=generate_payment_code(),
        created_at=now,
        updated_at=now,
    )
    db_session.add(order)
    await db_session.flush()

    # Pay full amount
    resp = await admin_client.post(
        "/transactions",
        json={
            "order_id": str(order.id),
            "type": "payment",
            "gold_amount": 50000,
            "character_received": "PayChar",
            "realm_received": "Silvermoon",
            "payment_code": order.verification_code,
            "arrived_before": 0,
        },
    )
    assert resp.status_code == 200

    # Verify order status changed to confirmed
    await db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED


async def test_admin_record_refund_decreases_gold_paid(
    admin_client, admin_user, customer_user, test_service, db_session
):
    """A refund transaction decreases the order's gold_paid."""
    now = _utc_now_naive()
    order = Order(
        id=uuid.uuid4(),
        order_number="WOW-T003",
        customer_id=customer_user.id,
        service_id=test_service.id,
        total_gold=80000,
        gold_paid=80000,
        character_name="RefundChar",
        character_realm="Silvermoon",
        faction=Faction.ALLIANCE,
        region=Region.EU,
        status=OrderStatus.CONFIRMED,
        verification_code=generate_payment_code(),
        created_at=now,
        updated_at=now,
    )
    db_session.add(order)
    await db_session.flush()

    resp = await admin_client.post(
        "/transactions",
        json={
            "order_id": str(order.id),
            "type": "refund",
            "gold_amount": 30000,
            "arrived_before": order.gold_paid,
            "character_received": "RefundChar",
            "realm_received": "Silvermoon",
        },
    )
    assert resp.status_code == 200

    await db_session.refresh(order)
    assert order.gold_paid == 50000
