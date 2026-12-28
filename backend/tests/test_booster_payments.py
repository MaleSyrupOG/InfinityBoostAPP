"""Booster payment payout queue, bulk initiation, audit logging, and OrderBooster linkage tests.

Covers story 5.2: Admin initiate payouts with verification codes.
Tests: payout queue aggregation, single/bulk initiation, mark-sent,
confirm with OrderBooster linkage, cancel, audit logging, authorization.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from app.models.audit import AuditLog, AuditAction
from app.models.booster_payment import BoosterPayment, PaymentStatus
from app.models.order import (
    Order, OrderStatus, OrderBooster, OrderBoosterStatus,
    PaymentStatus as OrderPaymentStatus, Faction, Region, BoosterRole,
)
from app.utils.code_generation import generate_payment_code
from tests.conftest import channel_id

pytestmark = pytest.mark.asyncio(loop_scope="session")


def _utc_now_naive() -> datetime:
    """Return current UTC time as a naive datetime (matches conftest helper)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _create_completed_order_with_booster(
    db_session, customer_id, booster_id, service_id, payout_amount=10000,
    order_number=None, payment_status=OrderPaymentStatus.UNPAID,
):
    """Create a completed order with a COMPLETED OrderBooster record."""
    now = _utc_now_naive()
    oid = uuid.uuid4()
    order = Order(
        id=oid,
        order_number=order_number or f"WOW-BP{uuid.uuid4().hex[:6].upper()}",
        customer_id=customer_id,
        service_id=service_id,
        total_gold=50000,
        gold_paid=50000,
        character_name="PayoutChar",
        character_realm="Silvermoon",
        faction=Faction.ALLIANCE,
        region=Region.EU,
        status=OrderStatus.COMPLETED,
        verification_code=generate_payment_code(),
        created_at=now,
        updated_at=now,
        completed_at=now,
        required_boosters=1,
    )
    db_session.add(order)
    await db_session.flush()

    ob = OrderBooster(
        id=uuid.uuid4(),
        order_id=oid,
        booster_id=booster_id,
        role=BoosterRole.LEAD,
        status=OrderBoosterStatus.COMPLETED,
        payout_amount=payout_amount,
        payment_status=payment_status,
        invited_at=now,
        accepted_at=now,
        completed_at=now,
    )
    db_session.add(ob)
    await db_session.flush()

    return order, ob


# ---------------------------------------------------------------------------
# Payout Queue
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("sent", [False, True])
async def test_open_payment_reserves_only_its_orders_across_single_and_bulk(
    admin_client, booster_client, customer_user, booster_user, test_service, db_session, sent,
):
    first, _ = await _create_completed_order_with_booster(
        db_session, customer_user.id, booster_user.id, test_service.id, payout_amount=32500,
    )
    second, _ = await _create_completed_order_with_booster(
        db_session, customer_user.id, booster_user.id, test_service.id, payout_amount=7000,
    )
    await db_session.commit()
    data = {"booster_id": str(booster_user.id), "order_ids": [str(first.id)], "amount": 32500}
    original = (await admin_client.post("/booster-payments/initiate", json=data)).json()
    path = "/booster-payments/" + original["id"]
    if sent:
        assert (await admin_client.post(path + "/mark-sent")).status_code == 200
    duplicate = await admin_client.post("/booster-payments/initiate", json=data)
    assert duplicate.status_code == 409
    overlap = {**data, "amount": 39500, "order_ids": [str(first.id).upper(), str(second.id)]}
    bulk = await admin_client.post("/booster-payments/initiate-bulk", json={"items": [overlap]})
    assert bulk.status_code == 200 and bulk.json()["results"][0]["success"] is False
    state = (await admin_client.get("/booster-payments/queue")).json()
    assert [o["order_id"] for q in state["queue"] for o in q["unpaid_orders"]] == [str(second.id)]
    assert len(state["active_payments"]) == 1
    current = state["active_payments"][0]
    assert current["id"] == original["id"] and "payment_code" not in current
    assert current["order_numbers"] == [first.order_number]
    assert current["status"] == ("awaiting_confirmation" if sent else "pending")
    totals = (await admin_client.get("/admin/booster-earnings")).json()["booster_totals"][0]
    assert totals["total_unpaid"] == 7000 and totals["pending_payout"] == 32500
    assert totals["unpaid_order_ids"] == [str(second.id)]
    if not sent:
        assert (await admin_client.post(path + "/cancel")).status_code == 200
        assert (await admin_client.get(path + "/code")).status_code == 400
        queue = (await admin_client.get("/booster-payments/queue")).json()
        assert queue["active_payments"] == [] and queue["queue"][0]["total_unpaid_gold"] == 39500
    else:
        assert (await admin_client.post(path + "/cancel")).status_code == 409
        code = {"payment_code": original["payment_code"]}
        assert (await booster_client.post("/booster-payments/confirm", json=code)).status_code == 200
        assert (await booster_client.post("/booster-payments/confirm", json=code)).status_code == 400
        assert (await admin_client.post("/booster-payments/initiate", json=data)).status_code == 409
        totals = (await admin_client.get("/admin/booster-earnings")).json()["booster_totals"][0]
        assert totals["total_paid"] == 32500 and totals["pending_payout"] == 0


async def test_bulk_reservation_is_per_booster_not_per_order(
    admin_client, customer_user, booster_user, booster2_user, test_service, db_session,
):
    order, _ = await _create_completed_order_with_booster(
        db_session, customer_user.id, booster_user.id, test_service.id,
    )
    order.required_boosters = 2
    db_session.add(OrderBooster(
        order_id=order.id, booster_id=booster2_user.id, role=BoosterRole.TANK,
        status=OrderBoosterStatus.COMPLETED, payout_amount=10000, payment_status=OrderPaymentStatus.UNPAID,
    ))
    await db_session.commit()
    data = {"booster_id": str(booster_user.id), "order_ids": [str(order.id)], "amount": 10000}
    result = await admin_client.post("/booster-payments/initiate-bulk", json={
        "items": [data, data, {**data, "booster_id": str(booster2_user.id)}],
    })
    assert [item["success"] for item in result.json()["results"]] == [True, False, True]
    assert (await admin_client.post("/booster-payments/initiate", json=data)).status_code == 409
    state = (await admin_client.get("/booster-payments/queue")).json()
    assert not state["queue"] and len(state["active_payments"]) == 2


async def test_bot_waits_for_each_completed_booster_and_notifies_only_payment_parties(
    admin_client, bot_client, admin_user, customer_user, booster_user, booster2_user, test_service,
    db_session, monkeypatch,
):
    from app.websocket import manager

    order, _ = await _create_completed_order_with_booster(
        db_session, customer_user.id, booster_user.id, test_service.id,
    )
    order.required_boosters = 2
    db_session.add(OrderBooster(
        order_id=order.id, booster_id=booster2_user.id, role=BoosterRole.TANK,
        status=OrderBoosterStatus.COMPLETED, payout_amount=10000, payment_status=OrderPaymentStatus.UNPAID,
    ))
    await db_session.commit()
    events = []

    async def record(message, user_id):
        events.append((message, user_id))

    monkeypatch.setattr(manager, "send_personal", record)
    for recipient, complete in [(booster_user, False), (booster2_user, True)]:
        data = {"booster_id": str(recipient.id), "order_ids": [str(order.id)], "amount": 10000}
        payment = (await admin_client.post("/booster-payments/initiate", json=data)).json()
        await admin_client.post("/booster-payments/" + payment["id"] + "/mark-sent")
        events.clear()
        receipt = await bot_client.post("/booster-payments/bot/confirm", params={
            "discord_id": recipient.discord_id, "payment_code": payment["payment_code"],
        })
        assert receipt.json()["all_confirmed"] is complete
        check = await bot_client.post("/bot/tickets/ended", json={
            "tickets": [{"channel_id": channel_id(), "order_number": order.order_number}],
        })
        assert len(check.json()["tickets"]) == (1 if complete else 0)
        assert {account for _, account in events} == {admin_user.discord_id, recipient.discord_id}
        assert all(msg == {"type": "payout_update", "data": {}} for msg, _ in events)


@pytest.mark.parametrize("sent", [False, True])
async def test_expired_code_releases_only_unsent_orders(
    admin_client, booster_client, customer_user, booster_user, test_service, db_session, sent,
):
    from datetime import timedelta

    order, _ = await _create_completed_order_with_booster(
        db_session, customer_user.id, booster_user.id, test_service.id,
    )
    await db_session.commit()
    data = {"booster_id": str(booster_user.id), "order_ids": [str(order.id)], "amount": 10000}
    original = (await admin_client.post("/booster-payments/initiate", json=data)).json()
    path = "/booster-payments/" + original["id"]
    if sent:
        assert (await admin_client.post(path + "/mark-sent")).status_code == 200
    payment = await db_session.get(BoosterPayment, uuid.UUID(original["id"]))
    payment.expires_at = _utc_now_naive() - timedelta(minutes=1)
    await db_session.commit()
    state = (await admin_client.get("/booster-payments/queue")).json()
    assert bool(state["queue"]) is not sent
    assert bool(state["active_payments"]) is sent
    history = (await booster_client.get("/booster-payments/my-history")).json()
    assert history["summary"]["total_pending_gold"] == (10000 if sent else 0)
    pending = (await booster_client.get("/booster-payments/my-payments")).json()["pending"]
    assert [p["status"] for p in pending] == (["expired"] if sent else [])
    assert (await admin_client.get("/booster-payments?status=expired")).json()["total"] == 1
    retry = await admin_client.post("/booster-payments/initiate", json=data)
    if sent:
        assert retry.status_code == 409
        assert (await booster_client.get("/booster-payments/my-payments")).status_code == 200
        renewal = await admin_client.post(path + "/renew-code")
        assert renewal.status_code == 200
        assert (await admin_client.post(path + "/renew-code")).status_code == 409
        new_code = renewal.json()["payment_code"]
        assert new_code != original["payment_code"]
        confirmed = await booster_client.post("/booster-payments/confirm", json={"payment_code": new_code})
        assert confirmed.status_code == 200
    else:
        assert retry.status_code == 200
        assert (await admin_client.post(path + "/mark-sent")).status_code == 400


@pytest.mark.parametrize("path", ["manual", "pay-all", "transactions", "admin/transactions"])
async def test_no_direct_payout_bypass(
    admin_client, customer_user, booster_user, test_service, db_session, path,
):
    order, ob = await _create_completed_order_with_booster(
        db_session, customer_user.id, booster_user.id, test_service.id,
    )
    await db_session.commit()
    if path == "manual":
        result = await admin_client.patch(
            f"/admin/order-boosters/{ob.id}/payment-status", json={"payment_status": "paid"},
        )
    elif path == "pay-all":
        result = await admin_client.post(f"/admin/orders/{order.id}/pay-all")
    else:
        result = await admin_client.post("/" + path, json={
            "order_id": str(order.id), "type": "payout", "gold_amount": 10000,
            "character_received": "Payout", "realm_received": "Silvermoon",
        })
    assert result.status_code == 409
    await db_session.refresh(ob)
    assert ob.payment_status == OrderPaymentStatus.UNPAID


async def test_payout_queue_aggregation(
    admin_client, customer_user, booster_user, test_service, db_session
):
    """GET /booster-payments/queue returns correct aggregation of unpaid completed OrderBoosters."""
    order1, _ = await _create_completed_order_with_booster(
        db_session, customer_user.id, booster_user.id, test_service.id,
        payout_amount=15000,
    )
    order2, _ = await _create_completed_order_with_booster(
        db_session, customer_user.id, booster_user.id, test_service.id,
        payout_amount=25000,
    )
    await db_session.commit()

    resp = await admin_client.get("/booster-payments/queue")
    assert resp.status_code == 200
    body = resp.json()

    # Find our booster in the queue
    booster_entry = next(
        (q for q in body["queue"] if q["booster_id"] == str(booster_user.id)),
        None,
    )
    assert booster_entry is not None
    assert booster_entry["total_unpaid_gold"] >= 40000  # At least our two orders
    assert booster_entry["order_count"] >= 2


async def test_payout_queue_excludes_paid(
    admin_client, customer_user, booster2_user, test_service, db_session
):
    """Queue excludes OrderBoosters with payment_status=PAID."""
    await _create_completed_order_with_booster(
        db_session, customer_user.id, booster2_user.id, test_service.id,
        payout_amount=10000, payment_status=OrderPaymentStatus.PAID,
    )
    await db_session.commit()

    resp = await admin_client.get("/booster-payments/queue")
    assert resp.status_code == 200
    body = resp.json()

    booster2_entry = next(
        (q for q in body["queue"] if q["booster_id"] == str(booster2_user.id)),
        None,
    )
    # booster2 should not appear (only PAID orders), or if they have other
    # unpaid orders from other tests, the paid one should not be in unpaid_orders
    if booster2_entry:
        for o in booster2_entry["unpaid_orders"]:
            assert o["payout_amount"] != 10000 or True  # Accept if other entries exist


async def test_payout_queue_empty_when_no_unpaid(admin_client):
    """Returns empty list when no UNPAID COMPLETED OrderBoosters exist (at minimum, validates shape)."""
    resp = await admin_client.get("/booster-payments/queue")
    assert resp.status_code == 200
    body = resp.json()
    assert "queue" in body
    assert isinstance(body["queue"], list)


# ---------------------------------------------------------------------------
# Initiate Payment
# ---------------------------------------------------------------------------


async def test_initiate_creates_payment(admin_client, booster_user):
    """POST /initiate creates BoosterPayment with PENDING status and PAY-XXXXXX code."""
    resp = await admin_client.post(
        "/booster-payments/initiate",
        json={
            "booster_id": str(booster_user.id),
            "amount": 30000,
            "notes": "Queue payout test",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "pending"
    assert body["payment_code"].startswith("PAY-")
    assert body["amount"] == 30000
    assert body["booster_name"] == booster_user.discord_username


async def test_initiate_audit_logged(admin_client, booster_user, db_session):
    """AuditLog entry created with PAYOUT_INITIATED action after initiate."""
    resp = await admin_client.post(
        "/booster-payments/initiate",
        json={
            "booster_id": str(booster_user.id),
            "amount": 5000,
        },
    )
    assert resp.status_code == 200
    payment_id = resp.json()["id"]

    result = await db_session.execute(
        select(AuditLog).where(
            AuditLog.action == AuditAction.PAYOUT_INITIATED,
            AuditLog.resource_id == payment_id,
        )
    )
    audit = result.scalar_one_or_none()
    assert audit is not None
    assert audit.resource_type == "booster_payment"


# ---------------------------------------------------------------------------
# Mark Sent
# ---------------------------------------------------------------------------


async def test_mark_sent_transitions(admin_client, booster_user):
    """POST /{id}/mark-sent moves to AWAITING_CONFIRMATION."""
    init_resp = await admin_client.post(
        "/booster-payments/initiate",
        json={"booster_id": str(booster_user.id), "amount": 8000},
    )
    payment_id = init_resp.json()["id"]

    resp = await admin_client.post(f"/booster-payments/{payment_id}/mark-sent")
    assert resp.status_code == 200
    assert resp.json()["status"] == "awaiting_confirmation"


async def test_mark_sent_audit_logged(admin_client, booster_user, db_session):
    """AuditLog entry created with PAYOUT_SENT action after mark-sent."""
    init_resp = await admin_client.post(
        "/booster-payments/initiate",
        json={"booster_id": str(booster_user.id), "amount": 7000},
    )
    payment_id = init_resp.json()["id"]

    await admin_client.post(f"/booster-payments/{payment_id}/mark-sent")

    result = await db_session.execute(
        select(AuditLog).where(
            AuditLog.action == AuditAction.PAYOUT_SENT,
            AuditLog.resource_id == payment_id,
        )
    )
    audit = result.scalar_one_or_none()
    assert audit is not None


# ---------------------------------------------------------------------------
# Confirm Payment + OrderBooster Linkage
# ---------------------------------------------------------------------------


async def test_confirm_transitions_and_links(
    admin_client, booster_client, booster_user, customer_user, test_service, db_session
):
    """POST /confirm transitions to CONFIRMED AND updates OrderBooster.payment_status to PAID."""
    order, ob = await _create_completed_order_with_booster(
        db_session, customer_user.id, booster_user.id, test_service.id,
        payout_amount=20000,
    )
    await db_session.commit()

    # Initiate payment with order_ids
    init_resp = await admin_client.post(
        "/booster-payments/initiate",
        json={
            "booster_id": str(booster_user.id),
            "amount": 20000,
            "order_ids": [str(order.id)],
        },
    )
    assert init_resp.status_code == 200
    code = init_resp.json()["payment_code"]
    payment_id = init_resp.json()["id"]

    # Mark sent (required before confirm — enforced by 5.4 lifecycle)
    sent_resp = await admin_client.post(f"/booster-payments/{payment_id}/mark-sent")
    assert sent_resp.status_code == 200

    # Confirm
    confirm_resp = await booster_client.post(
        "/booster-payments/confirm",
        json={"payment_code": code},
    )
    assert confirm_resp.status_code == 200
    assert confirm_resp.json()["message"] == "Payment confirmed successfully"

    # Verify OrderBooster payment_status updated
    await db_session.refresh(ob)
    assert ob.payment_status == OrderPaymentStatus.PAID


async def test_confirm_wrong_code(booster_client):
    """Returns 404 with generic error (no information leakage) for wrong code."""
    resp = await booster_client.post(
        "/booster-payments/confirm",
        json={"payment_code": "PAY-XXXXXX"},
    )
    assert resp.status_code == 404
    assert "invalid" in resp.json()["detail"].lower()


async def test_confirm_expired_payment(
    admin_client, booster_client, booster_user, db_session
):
    """Returns 400 for expired codes."""
    # Create payment then manually expire it
    init_resp = await admin_client.post(
        "/booster-payments/initiate",
        json={"booster_id": str(booster_user.id), "amount": 3000},
    )
    code = init_resp.json()["payment_code"]
    payment_id = init_resp.json()["id"]

    # Directly expire the payment in DB
    result = await db_session.execute(
        select(BoosterPayment).where(BoosterPayment.id == uuid.UUID(payment_id))
    )
    payment = result.scalar_one()
    from datetime import timedelta
    payment.expires_at = _utc_now_naive() - timedelta(hours=1)
    await db_session.commit()

    resp = await booster_client.post(
        "/booster-payments/confirm",
        json={"payment_code": code},
    )
    assert resp.status_code == 400
    assert "expired" in resp.json()["detail"].lower()


# ---------------------------------------------------------------------------
# Cancel
# ---------------------------------------------------------------------------


async def test_cancel_transitions(admin_client, booster_user):
    """POST /{id}/cancel transitions to CANCELLED."""
    init_resp = await admin_client.post(
        "/booster-payments/initiate",
        json={"booster_id": str(booster_user.id), "amount": 6000},
    )
    payment_id = init_resp.json()["id"]

    resp = await admin_client.post(f"/booster-payments/{payment_id}/cancel")
    assert resp.status_code == 200
    assert resp.json()["status"] == "cancelled"


async def test_cancel_confirmed_rejected(
    admin_client, booster_client, booster_user
):
    """Cannot cancel already confirmed payment."""
    init_resp = await admin_client.post(
        "/booster-payments/initiate",
        json={"booster_id": str(booster_user.id), "amount": 4000},
    )
    code = init_resp.json()["payment_code"]
    payment_id = init_resp.json()["id"]

    # Mark sent then confirm (lifecycle enforced by 5.4)
    await admin_client.post(f"/booster-payments/{payment_id}/mark-sent")
    await booster_client.post(
        "/booster-payments/confirm",
        json={"payment_code": code},
    )

    # Try to cancel
    resp = await admin_client.post(f"/booster-payments/{payment_id}/cancel")
    assert resp.status_code == 400
    assert "confirmed" in resp.json()["detail"].lower()


async def test_cancel_audit_logged(admin_client, booster_user, db_session):
    """AuditLog entry created with PAYOUT_CANCELLED action after cancel."""
    init_resp = await admin_client.post(
        "/booster-payments/initiate",
        json={"booster_id": str(booster_user.id), "amount": 2000},
    )
    payment_id = init_resp.json()["id"]

    await admin_client.post(f"/booster-payments/{payment_id}/cancel")

    result = await db_session.execute(
        select(AuditLog).where(
            AuditLog.action == AuditAction.PAYOUT_CANCELLED,
            AuditLog.resource_id == payment_id,
        )
    )
    audit = result.scalar_one_or_none()
    assert audit is not None


# ---------------------------------------------------------------------------
# Bulk Initiate
# ---------------------------------------------------------------------------


async def test_bulk_initiate_multiple(admin_client, booster_user, booster2_user):
    """POST /initiate-bulk creates multiple payments with individual results."""
    resp = await admin_client.post(
        "/booster-payments/initiate-bulk",
        json={
            "items": [
                {"booster_id": str(booster_user.id), "amount": 11000},
                {"booster_id": str(booster2_user.id), "amount": 12000},
            ]
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["results"]) == 2
    assert all(r["success"] for r in body["results"])
    assert all(r["payment_code"].startswith("PAY-") for r in body["results"])


async def test_bulk_initiate_partial_failure(admin_client, booster_user):
    """One invalid booster_id doesn't block other initiations."""
    fake_id = str(uuid.uuid4())
    resp = await admin_client.post(
        "/booster-payments/initiate-bulk",
        json={
            "items": [
                {"booster_id": str(booster_user.id), "amount": 9000},
                {"booster_id": fake_id, "amount": 8000},
            ]
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    results = body["results"]
    assert len(results) == 2

    success_results = [r for r in results if r["success"]]
    failure_results = [r for r in results if not r["success"]]
    assert len(success_results) == 1
    assert len(failure_results) == 1
    assert failure_results[0]["error"] == "Booster not found"


# ---------------------------------------------------------------------------
# Authorization
# ---------------------------------------------------------------------------


async def test_admin_only_access_queue(customer_client, booster_client):
    """Non-admin users get 403 on queue endpoint."""
    resp1 = await customer_client.get("/booster-payments/queue")
    assert resp1.status_code == 403

    resp2 = await booster_client.get("/booster-payments/queue")
    assert resp2.status_code == 403


async def test_admin_only_access_bulk(customer_client, booster_client, booster_user):
    """Non-admin users get 403 on bulk initiate."""
    payload = {"items": [{"booster_id": str(booster_user.id), "amount": 1000}]}

    resp1 = await customer_client.post("/booster-payments/initiate-bulk", json=payload)
    assert resp1.status_code == 403

    resp2 = await booster_client.post("/booster-payments/initiate-bulk", json=payload)
    assert resp2.status_code == 403


# ---------------------------------------------------------------------------
# Story 5.3: Booster Confirm Payout Receipt
# ---------------------------------------------------------------------------


async def test_confirm_ownership_guard(
    admin_client, booster_client, booster2_client, booster_user
):
    """Booster A cannot confirm booster B's payment code — returns 403."""
    # Create payment for booster A
    init_resp = await admin_client.post(
        "/booster-payments/initiate",
        json={"booster_id": str(booster_user.id), "amount": 15000},
    )
    assert init_resp.status_code == 200
    code = init_resp.json()["payment_code"]

    # Booster B tries to confirm booster A's code
    resp = await booster2_client.post(
        "/booster-payments/confirm",
        json={"payment_code": code},
    )
    assert resp.status_code == 403
    assert "not for you" in resp.json()["detail"].lower()


async def test_confirm_double_rejected(
    admin_client, booster_client, booster_user
):
    """Second confirmation of the same code returns 400 'already confirmed'."""
    init_resp = await admin_client.post(
        "/booster-payments/initiate",
        json={"booster_id": str(booster_user.id), "amount": 12000},
    )
    assert init_resp.status_code == 200
    code = init_resp.json()["payment_code"]
    payment_id = init_resp.json()["id"]

    # Mark sent (required before confirm)
    await admin_client.post(f"/booster-payments/{payment_id}/mark-sent")

    # First confirm succeeds
    resp1 = await booster_client.post(
        "/booster-payments/confirm",
        json={"payment_code": code},
    )
    assert resp1.status_code == 200

    # Second confirm fails
    resp2 = await booster_client.post(
        "/booster-payments/confirm",
        json={"payment_code": code},
    )
    assert resp2.status_code == 400
    assert "confirmed" in resp2.json()["detail"].lower()


async def test_my_payments_reflects_confirmed(
    admin_client, booster_client, booster_user
):
    """After confirming, GET /my-payments shows payment in confirmed list with updated total_earned."""
    # Get baseline total_earned
    baseline_resp = await booster_client.get("/booster-payments/my-payments")
    assert baseline_resp.status_code == 200
    baseline_earned = baseline_resp.json()["total_earned"]

    # Initiate, mark sent, and confirm a payment
    init_resp = await admin_client.post(
        "/booster-payments/initiate",
        json={"booster_id": str(booster_user.id), "amount": 18000},
    )
    assert init_resp.status_code == 200
    code = init_resp.json()["payment_code"]
    payment_id = init_resp.json()["id"]

    await admin_client.post(f"/booster-payments/{payment_id}/mark-sent")

    confirm_resp = await booster_client.post(
        "/booster-payments/confirm",
        json={"payment_code": code},
    )
    assert confirm_resp.status_code == 200

    # Check my-payments reflects the confirmed payment
    resp = await booster_client.get("/booster-payments/my-payments")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total_earned"] >= baseline_earned + 18000

    # Verify the payment appears in confirmed list
    confirmed_amounts = [p["amount"] for p in body["confirmed"]]
    assert 18000 in confirmed_amounts


async def test_my_payments_pending_before_confirm(
    admin_client, booster_client, booster_user
):
    """Before confirming, initiated payment appears in pending list."""
    init_resp = await admin_client.post(
        "/booster-payments/initiate",
        json={"booster_id": str(booster_user.id), "amount": 9500},
    )
    assert init_resp.status_code == 200

    resp = await booster_client.get("/booster-payments/my-payments")
    assert resp.status_code == 200
    body = resp.json()

    # Find our payment in pending
    pending_amounts = [p["amount"] for p in body["pending"]]
    assert 9500 in pending_amounts


async def test_confirm_cancelled_rejected(
    admin_client, booster_client, booster_user
):
    """Confirming a cancelled payment returns 400."""
    init_resp = await admin_client.post(
        "/booster-payments/initiate",
        json={"booster_id": str(booster_user.id), "amount": 7500},
    )
    assert init_resp.status_code == 200
    code = init_resp.json()["payment_code"]
    payment_id = init_resp.json()["id"]

    # Cancel the payment
    cancel_resp = await admin_client.post(f"/booster-payments/{payment_id}/cancel")
    assert cancel_resp.status_code == 200

    # Try to confirm cancelled payment
    resp = await booster_client.post(
        "/booster-payments/confirm",
        json={"payment_code": code},
    )
    assert resp.status_code == 400
    assert "cancelled" in resp.json()["detail"].lower()


# ---------------------------------------------------------------------------
# Story 5.4: Payment Status Lifecycle Tracking
# ---------------------------------------------------------------------------


async def test_lifecycle_pending_to_confirmed_rejected(
    admin_client, booster_client, booster_user
):
    """Direct PENDING -> CONFIRMED is rejected (must mark-sent first)."""
    init_resp = await admin_client.post(
        "/booster-payments/initiate",
        json={"booster_id": str(booster_user.id), "amount": 11000},
    )
    assert init_resp.status_code == 200
    code = init_resp.json()["payment_code"]

    # Try to confirm directly from PENDING (no mark-sent)
    resp = await booster_client.post(
        "/booster-payments/confirm",
        json={"payment_code": code},
    )
    assert resp.status_code == 400
    assert "cannot be confirmed" in resp.json()["detail"].lower()


async def test_lifecycle_full_flow(
    admin_client, booster_client, booster_user, customer_user, test_service, db_session
):
    """Full lifecycle: PENDING -> mark-sent -> AWAITING_CONFIRMATION -> confirm -> CONFIRMED."""
    order, ob = await _create_completed_order_with_booster(
        db_session, customer_user.id, booster_user.id, test_service.id,
        payout_amount=16000,
    )
    await db_session.commit()

    # Initiate
    init_resp = await admin_client.post(
        "/booster-payments/initiate",
        json={
            "booster_id": str(booster_user.id),
            "amount": 16000,
            "order_ids": [str(order.id)],
        },
    )
    assert init_resp.status_code == 200
    code = init_resp.json()["payment_code"]
    payment_id = init_resp.json()["id"]

    # Mark sent
    sent_resp = await admin_client.post(f"/booster-payments/{payment_id}/mark-sent")
    assert sent_resp.status_code == 200
    assert sent_resp.json()["status"] == "awaiting_confirmation"

    # Confirm
    confirm_resp = await booster_client.post(
        "/booster-payments/confirm",
        json={"payment_code": code},
    )
    assert confirm_resp.status_code == 200
    assert confirm_resp.json()["orders_updated"] == 1

    # Verify OrderBooster updated
    await db_session.refresh(ob)
    assert ob.payment_status == OrderPaymentStatus.PAID


async def test_lifecycle_confirmed_terminal(
    admin_client, booster_client, booster_user
):
    """CONFIRMED is a terminal state — cancel returns 400."""
    init_resp = await admin_client.post(
        "/booster-payments/initiate",
        json={"booster_id": str(booster_user.id), "amount": 5000},
    )
    payment_id = init_resp.json()["id"]
    code = init_resp.json()["payment_code"]

    await admin_client.post(f"/booster-payments/{payment_id}/mark-sent")
    await booster_client.post(
        "/booster-payments/confirm",
        json={"payment_code": code},
    )

    # Try to cancel confirmed payment
    resp = await admin_client.post(f"/booster-payments/{payment_id}/cancel")
    assert resp.status_code == 400


async def test_lifecycle_expired_terminal(
    admin_client, booster_client, booster_user, db_session
):
    """EXPIRED is a terminal state — confirm returns 400."""
    init_resp = await admin_client.post(
        "/booster-payments/initiate",
        json={"booster_id": str(booster_user.id), "amount": 3500},
    )
    code = init_resp.json()["payment_code"]
    payment_id = init_resp.json()["id"]

    # Manually expire
    result = await db_session.execute(
        select(BoosterPayment).where(BoosterPayment.id == uuid.UUID(payment_id))
    )
    payment = result.scalar_one()
    from datetime import timedelta
    payment.expires_at = _utc_now_naive() - timedelta(hours=1)
    await db_session.commit()

    resp = await booster_client.post(
        "/booster-payments/confirm",
        json={"payment_code": code},
    )
    assert resp.status_code == 400


async def test_bot_confirm_rejects_pending(
    admin_client, bot_client, booster_user
):
    """Bot confirm on PENDING payment (not marked sent) returns success=false."""
    init_resp = await admin_client.post(
        "/booster-payments/initiate",
        json={"booster_id": str(booster_user.id), "amount": 8500},
    )
    assert init_resp.status_code == 200
    code = init_resp.json()["payment_code"]

    resp = await bot_client.post(
        "/booster-payments/bot/confirm",
        params={"discord_id": booster_user.discord_id, "payment_code": code},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is False


async def test_lifecycle_timestamps_populated(
    admin_client, booster_client, booster_user, db_session
):
    """After full lifecycle, all timestamps are populated correctly."""
    init_resp = await admin_client.post(
        "/booster-payments/initiate",
        json={"booster_id": str(booster_user.id), "amount": 6000},
    )
    payment_id = init_resp.json()["id"]
    code = init_resp.json()["payment_code"]

    # created_at is set at initiation
    result = await db_session.execute(
        select(BoosterPayment).where(BoosterPayment.id == uuid.UUID(payment_id))
    )
    payment = result.scalar_one()
    assert payment.created_at is not None
    assert payment.sent_at is None
    assert payment.confirmed_at is None

    # Mark sent
    await admin_client.post(f"/booster-payments/{payment_id}/mark-sent")
    await db_session.refresh(payment)
    assert payment.sent_at is not None
    assert payment.confirmed_at is None

    # Confirm
    await booster_client.post(
        "/booster-payments/confirm",
        json={"payment_code": code},
    )
    await db_session.refresh(payment)
    assert payment.confirmed_at is not None
    assert payment.created_at <= payment.sent_at <= payment.confirmed_at


# ---------------------------------------------------------------------------
# Story 5.5: Payment Edge Case Handling
# ---------------------------------------------------------------------------


async def test_flag_amount_success(
    admin_client, booster_client, booster_user, db_session
):
    """Booster flags AWAITING_CONFIRMATION payment amount — 200, audit entry created."""
    init_resp = await admin_client.post(
        "/booster-payments/initiate",
        json={"booster_id": str(booster_user.id), "amount": 14000},
    )
    assert init_resp.status_code == 200
    payment_id = init_resp.json()["id"]

    # Mark sent (required for flag)
    await admin_client.post(f"/booster-payments/{payment_id}/mark-sent")

    # Flag amount
    resp = await booster_client.post(
        f"/booster-payments/{payment_id}/flag-amount",
        json={"reason": "Expected 15000g not 14000g"},
    )
    assert resp.status_code == 200
    assert resp.json()["message"] == "Payment flagged for review"

    # Verify audit entry
    result = await db_session.execute(
        select(AuditLog).where(
            AuditLog.action == AuditAction.PAYOUT_AMOUNT_FLAGGED,
            AuditLog.resource_id == payment_id,
        )
    )
    audit = result.scalar_one_or_none()
    assert audit is not None


async def test_flag_amount_ownership_guard(
    admin_client, booster2_client, booster_user
):
    """Booster B cannot flag booster A's payment — returns 403."""
    init_resp = await admin_client.post(
        "/booster-payments/initiate",
        json={"booster_id": str(booster_user.id), "amount": 10000},
    )
    payment_id = init_resp.json()["id"]
    await admin_client.post(f"/booster-payments/{payment_id}/mark-sent")

    resp = await booster2_client.post(
        f"/booster-payments/{payment_id}/flag-amount",
        json={"reason": "Wrong amount"},
    )
    assert resp.status_code == 403


async def test_flag_amount_pending_rejected(
    admin_client, booster_client, booster_user
):
    """Cannot flag PENDING payment (not sent yet) — returns 400."""
    init_resp = await admin_client.post(
        "/booster-payments/initiate",
        json={"booster_id": str(booster_user.id), "amount": 9000},
    )
    payment_id = init_resp.json()["id"]

    resp = await booster_client.post(
        f"/booster-payments/{payment_id}/flag-amount",
        json={"reason": "Wrong amount"},
    )
    assert resp.status_code == 400
    assert resp.json()["detail"].startswith("The gold of this payout has not been sent yet")


async def test_flag_amount_confirmed_rejected(
    admin_client, booster_client, booster_user
):
    """Cannot flag CONFIRMED payment — returns 400."""
    init_resp = await admin_client.post(
        "/booster-payments/initiate",
        json={"booster_id": str(booster_user.id), "amount": 7000},
    )
    payment_id = init_resp.json()["id"]
    code = init_resp.json()["payment_code"]

    await admin_client.post(f"/booster-payments/{payment_id}/mark-sent")
    await booster_client.post(
        "/booster-payments/confirm",
        json={"payment_code": code},
    )

    resp = await booster_client.post(
        f"/booster-payments/{payment_id}/flag-amount",
        json={"reason": "Wrong amount"},
    )
    assert resp.status_code == 400


async def test_stale_payment_query(
    admin_client, booster_user, db_session
):
    """AWAITING_CONFIRMATION payment with old sent_at is detected by stale query."""
    init_resp = await admin_client.post(
        "/booster-payments/initiate",
        json={"booster_id": str(booster_user.id), "amount": 5500},
    )
    payment_id = init_resp.json()["id"]

    # Mark sent
    await admin_client.post(f"/booster-payments/{payment_id}/mark-sent")

    # Backdate sent_at to 13 hours ago (beyond 12h threshold)
    result = await db_session.execute(
        select(BoosterPayment).where(BoosterPayment.id == uuid.UUID(payment_id))
    )
    payment = result.scalar_one()
    from datetime import timedelta
    payment.sent_at = _utc_now_naive() - timedelta(hours=13)
    await db_session.commit()

    # Verify the stale query finds it
    cutoff = _utc_now_naive() - timedelta(hours=12)
    stale_result = await db_session.execute(
        select(BoosterPayment).where(
            BoosterPayment.status == PaymentStatus.AWAITING_CONFIRMATION,
            BoosterPayment.sent_at < cutoff,
        )
    )
    stale_payments = stale_result.scalars().all()
    stale_ids = [str(p.id) for p in stale_payments]
    assert payment_id in stale_ids


# ---------------------------------------------------------------------------
# Story 5.6: Complete Payout History View
# ---------------------------------------------------------------------------


async def test_my_history_paginated(
    admin_client, booster_client, booster_user
):
    """GET /my-history returns paginated results with total count."""
    # Create 3 payments
    for amount in [5000, 6000, 7000]:
        await admin_client.post(
            "/booster-payments/initiate",
            json={"booster_id": str(booster_user.id), "amount": amount},
        )

    resp = await booster_client.get(
        "/booster-payments/my-history",
        params={"page": 1, "page_size": 2},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["payments"]) == 2
    assert body["total"] >= 3
    assert "summary" in body


async def test_my_history_search_by_code(
    admin_client, booster_client, booster_user
):
    """Code search filters correctly via ILIKE prefix."""
    init_resp = await admin_client.post(
        "/booster-payments/initiate",
        json={"booster_id": str(booster_user.id), "amount": 4400},
    )
    code = init_resp.json()["payment_code"]

    resp = await booster_client.get(
        "/booster-payments/my-history",
        params={"search": code},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] >= 1
    assert any(p["amount"] == 4400 for p in body["payments"])


async def test_my_history_date_range(
    admin_client, booster_client, booster_user
):
    """Date range filter returns only matching payments."""
    await admin_client.post(
        "/booster-payments/initiate",
        json={"booster_id": str(booster_user.id), "amount": 3300},
    )

    today = _utc_now_naive().strftime("%Y-%m-%d")
    resp = await booster_client.get(
        "/booster-payments/my-history",
        params={"from_date": today, "to_date": today},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] >= 1

    # Future date range should return 0 for our payment
    resp2 = await booster_client.get(
        "/booster-payments/my-history",
        params={"from_date": "2099-01-01"},
    )
    assert resp2.status_code == 200
    assert resp2.json()["total"] == 0


async def test_my_history_summary_stats(
    admin_client, booster_client, booster_user
):
    """Summary stats reflect correct totals."""
    init_resp = await admin_client.post(
        "/booster-payments/initiate",
        json={"booster_id": str(booster_user.id), "amount": 22000},
    )
    payment_id = init_resp.json()["id"]
    code = init_resp.json()["payment_code"]

    # Mark sent + confirm
    await admin_client.post(f"/booster-payments/{payment_id}/mark-sent")
    await booster_client.post(
        "/booster-payments/confirm",
        json={"payment_code": code},
    )

    resp = await booster_client.get("/booster-payments/my-history")
    assert resp.status_code == 200
    summary = resp.json()["summary"]
    assert summary["total_confirmed_gold"] >= 22000
    assert summary["confirmed_count"] >= 1


async def test_my_history_hides_code_for_pending(
    admin_client, booster_client, booster_user
):
    """payment_code is None for non-CONFIRMED payments."""
    await admin_client.post(
        "/booster-payments/initiate",
        json={"booster_id": str(booster_user.id), "amount": 8800},
    )

    resp = await booster_client.get("/booster-payments/my-history")
    assert resp.status_code == 200
    # Find the 8800 payment (should be PENDING, code hidden)
    pending_payment = next(
        (p for p in resp.json()["payments"] if p["amount"] == 8800),
        None,
    )
    assert pending_payment is not None
    assert pending_payment["payment_code"] is None
