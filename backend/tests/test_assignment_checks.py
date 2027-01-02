"""Three routes name a booster by hand. They refuse the same people, before they change anything."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import func, select

from app.models.audit import AuditAction, AuditLog
from app.models.order import (
    BoosterRole, Order, OrderBooster, OrderBoosterStatus, OrderStatus, OrderTransitionHistory,
)
from app.models.user import User, UserRole
from app.services.auth import NOT_A_BOOSTER
from tests.test_roll_assignment import _assign, _roll_count
from tests.test_roll_expiry import _now, _roll, _rolling_order, _slots

pytestmark = pytest.mark.asyncio(loop_scope="session")

ROUTES = ("assign", "web_patch", "bot_patch")

REFUSALS = {
    "customer": "Cannot assign the customer as booster on their own order",
    "advertiser": "Cannot assign booster who is also the advertiser on this order (self-referral)",
    "suspended": "Cannot assign a booster whose account is suspended",
}


async def _member(db_session, *roles: str, is_banned: bool = False) -> User:
    tag = uuid.uuid4().hex[:8]
    member = User(
        id=uuid.uuid4(), discord_id=f"test_{tag}", discord_username=f"Member-{tag}",
        role=UserRole.BOOSTER if "booster" in roles else UserRole.CUSTOMER, roles=["customer", *roles],
        is_banned=is_banned, created_at=_now(), updated_at=_now(),
    )
    db_session.add(member)
    await db_session.commit()
    return member


async def _order(db_session, was: str, customer, service, rolled_by, **changes) -> Order:
    """An order nobody has: with its roll open and one roll on it, or confirmed."""
    order = await _rolling_order(db_session, customer.id, service.id, ends_in_seconds=60)
    if was == "confirmed":
        order.status, order.roll_ends_at = OrderStatus.CONFIRMED, None
    for name, value in changes.items():
        setattr(order, name, value)
    if was == "rolling":
        await _roll(db_session, order, rolled_by, 20)
    await db_session.commit()
    return order


def _status_sent(route: str, was: str) -> str | None:
    """/admin assign starts a confirmed order, and sends any other status back as it read it."""
    if route != "bot_patch":
        return None
    return "in_progress" if was == "confirmed" else was


async def _snapshot(db_session, order: Order, target: User) -> dict:
    await db_session.refresh(order)
    await db_session.refresh(target)

    async def count(model, *where) -> int:
        return await db_session.scalar(select(func.count()).select_from(model).where(*where))

    return {
        "order": (order.status, order.booster_id, order.roll_ends_at, order.version, order.started_at),
        "rolls": await _roll_count(db_session, order),
        "slots": len(await _slots(db_session, order)),
        "moves": await count(OrderTransitionHistory, OrderTransitionHistory.order_id == order.id),
        "audit": await count(AuditLog, AuditLog.resource_id == str(order.id)),
        "target": (target.role, list(target.roles), target.discord_username),
    }


@pytest.mark.parametrize("was", ["confirmed", "rolling"])
@pytest.mark.parametrize("reason", REFUSALS)
@pytest.mark.parametrize("route", ROUTES)
async def test_an_unfit_booster_is_refused_and_nothing_changes(
    route, reason, was, admin_client, bot_client, db_session, customer_user, booster2_user, test_service,
):
    target = await _member(db_session, "booster", is_banned=reason == "suspended")
    party = {f"{reason}_id": target.id} if reason != "suspended" else {}
    order = await _order(db_session, was, customer_user, test_service, booster2_user, **party)
    before = await _snapshot(db_session, order, target)

    resp = await _assign(route, _status_sent(route, was), order, target, admin_client, bot_client)

    assert (resp.status_code, resp.json()["detail"]) == (400, REFUSALS[reason])
    assert await _snapshot(db_session, order, target) == before


@pytest.mark.parametrize("was", ["confirmed", "rolling"])
@pytest.mark.parametrize("route", ROUTES)
async def test_only_a_booster_that_exists_can_be_named(
    route, was, admin_client, bot_client, db_session, customer_user, booster2_user, test_service,
):
    nobody = User(id=uuid.uuid4(), discord_id="900000000000000999")
    target = await _member(db_session)
    order = await _order(db_session, was, customer_user, test_service, booster2_user)
    before = await _snapshot(db_session, order, target)

    unknown = await _assign(route, _status_sent(route, was), order, nobody, admin_client, bot_client)
    not_a_booster = await _assign(route, _status_sent(route, was), order, target, admin_client, bot_client)

    # The web chooses from a list, and in Discord any member of the server can be named.
    assert (unknown.status_code, unknown.json()["detail"]) == (
        (400, NOT_A_BOOSTER) if route == "bot_patch" else (404, "Booster not found")
    )
    assert (not_a_booster.status_code, not_a_booster.json()["detail"]) == (400, NOT_A_BOOSTER)
    assert await _snapshot(db_session, order, target) == before


@pytest.mark.parametrize("was", ["confirmed", "rolling"])
async def test_every_route_leaves_the_same_audit_event(
    was, admin_client, bot_client, db_session, customer_user, admin_user, booster_user, booster2_user, test_service,
):
    events = []
    for route in ROUTES:
        order = await _order(db_session, was, customer_user, test_service, booster2_user)
        named = await _assign(route, _status_sent(route, was), order, booster_user, admin_client, bot_client)
        assert named.status_code == 200, named.text
        entry = (await db_session.scalars(select(AuditLog).where(
            AuditLog.action == AuditAction.ORDER_ASSIGNED, AuditLog.resource_id == str(order.id),
        ))).one()
        assert entry.resource_name == order.order_number
        events.append((entry.resource_type, entry.user_id, entry.user_name, entry.details))

    assert events[0] == events[1] == events[2] == (
        "order", admin_user.id, admin_user.discord_username,
        {"booster_id": str(booster_user.id), "booster_name": booster_user.discord_username},
    )


@pytest.mark.parametrize("route", ROUTES)
async def test_whoever_declined_a_confirmed_order_can_be_chosen(
    route, admin_client, bot_client, db_session, customer_user, booster_user, test_service,
):
    """uq_order_booster allows one slot per booster, and declining is something normal now."""
    order = await _order(db_session, "confirmed", customer_user, test_service, None)
    db_session.add(OrderBooster(
        order_id=order.id, booster_id=booster_user.id, role=BoosterRole.LEAD, status=OrderBoosterStatus.DECLINED,
        invitation_expires_at=_now(),
    ))
    await db_session.commit()

    resp = await _assign(route, _status_sent(route, "confirmed"), order, booster_user, admin_client, bot_client)

    assert resp.status_code == 200, resp.text
    slot, = await _slots(db_session, order)
    assert (slot.booster_id, slot.status) == (booster_user.id, OrderBoosterStatus.ACTIVE)
    assert slot.accepted_at is not None and slot.invitation_expires_at is None
    await db_session.refresh(order)
    assert order.booster_id == booster_user.id
