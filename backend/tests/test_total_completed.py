"""User.total_completed follows the orders a booster really completed.

The counter feeds the Performance page, the public booster profile, badges and
recommendations. It is a recount of completed orders the booster holds a seat
in, refreshed whenever an order becomes COMPLETED (a terminal status).
"""

from __future__ import annotations

import ast
import uuid
from pathlib import Path

import httpx
import pytest
from sqlalchemy import text

from app.models.order import (
    AssemblyStatus,
    BoosterRole,
    BoostStep,
    Faction,
    Order,
    OrderBooster,
    OrderBoosterStatus,
    OrderStatus,
    Region,
    _utc_now_naive,
)
from app.models.user import User, UserRole
from app.services.assembly_service import assembly_service
from app.services.auth import create_access_token
from app.utils.code_generation import generate_payment_code

pytestmark = pytest.mark.asyncio(loop_scope="session")

MIGRATION = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "051_backfill_total_completed.py"


def _backfill_sql() -> str:
    """The migration's SQL, read without importing the file.

    Under pytest the project's ``alembic/`` folder shadows the Alembic package
    that the migration imports, so the module cannot be executed here.
    """
    for node in ast.parse(MIGRATION.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(getattr(target, "id", None) == "BACKFILL" for target in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError("BACKFILL not found in the migration")


async def _booster(db_session, name: str) -> User:
    now = _utc_now_naive()
    booster = User(
        id=uuid.uuid4(),
        discord_id=f"count_{name}_{uuid.uuid4().hex[:8]}",
        discord_username=f"Count{name}",
        role=UserRole.BOOSTER,
        roles=["customer", "booster"],
        is_guild_member=True,
        is_available=True,
        created_at=now,
        updated_at=now,
    )
    db_session.add(booster)
    await db_session.flush()
    return booster


async def _order(
    db_session,
    customer_id: uuid.UUID,
    service_id: uuid.UUID,
    lead: User,
    *,
    status: OrderStatus = OrderStatus.IN_PROGRESS,
    required_boosters: int = 1,
) -> Order:
    now = _utc_now_naive()
    order = Order(
        id=uuid.uuid4(),
        order_number=f"WOW-TC-{uuid.uuid4().hex[:6].upper()}",
        customer_id=customer_id,
        service_id=service_id,
        booster_id=lead.id,
        status=status,
        total_gold=50000,
        gold_paid=50000,
        character_name="CountChar",
        character_realm="Silvermoon",
        faction=Faction.HORDE,
        region=Region.EU,
        required_boosters=required_boosters,
        assembly_status=AssemblyStatus.IN_PROGRESS if required_boosters > 1 else None,
        current_step=BoostStep.WAITING_COMPLETION if status == OrderStatus.IN_PROGRESS else BoostStep.COMPLETED,
        verification_code=generate_payment_code(),
        created_at=now,
        updated_at=now,
        started_at=now,
        completed_at=now if status == OrderStatus.COMPLETED else None,
    )
    db_session.add(order)
    await db_session.flush()
    return order


async def _seat(
    db_session,
    order: Order,
    booster: User,
    *,
    role: BoosterRole = BoosterRole.LEAD,
    status: OrderBoosterStatus = OrderBoosterStatus.ACTIVE,
) -> OrderBooster:
    now = _utc_now_naive()
    seat = OrderBooster(
        id=uuid.uuid4(),
        order_id=order.id,
        booster_id=booster.id,
        role=role,
        status=status,
        invited_at=now,
        accepted_at=None if status == OrderBoosterStatus.INVITED else now,
        completed_at=now if status == OrderBoosterStatus.COMPLETED else None,
    )
    db_session.add(seat)
    await db_session.flush()
    return seat


def _client(test_app, user: User) -> httpx.AsyncClient:
    token = create_access_token({"sub": user.discord_id})
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=test_app),
        base_url="http://localhost",
        headers={"Authorization": f"Bearer {token}"},
    )


async def _count(db_session, booster: User) -> int:
    await db_session.refresh(booster)
    return booster.total_completed


async def test_completing_a_solo_order_counts_for_its_booster(
    test_app, db_session, customer_user, test_service
):
    booster = await _booster(db_session, "Solo")
    order = await _order(db_session, customer_user.id, test_service.id, booster)
    await _seat(db_session, order, booster)
    await db_session.commit()
    assert await _count(db_session, booster) == 0

    async with _client(test_app, booster) as client:
        resp = await client.post(f"/orders/{order.id}/complete")
    assert resp.status_code == 200, resp.text

    assert await _count(db_session, booster) == 1


async def test_completing_a_team_order_counts_for_every_seated_booster(
    admin_client, db_session, customer_user, test_service
):
    lead = await _booster(db_session, "Lead")
    tank = await _booster(db_session, "Tank")
    healer = await _booster(db_session, "Healer")
    dps = await _booster(db_session, "Dps")
    never_joined = await _booster(db_session, "Invited")
    order = await _order(db_session, customer_user.id, test_service.id, lead, required_boosters=4)
    await _seat(db_session, order, lead)
    await _seat(db_session, order, tank, role=BoosterRole.TANK)
    await _seat(db_session, order, healer, role=BoosterRole.HEALER, status=OrderBoosterStatus.ACCEPTED)
    await _seat(db_session, order, dps, role=BoosterRole.MDPS)
    # Still invited when the order closes: the settlement turns this seat into DECLINED.
    await _seat(db_session, order, never_joined, role=BoosterRole.RDPS, status=OrderBoosterStatus.INVITED)
    await db_session.commit()

    resp = await admin_client.post(f"/orders/{order.id}/complete")
    assert resp.status_code == 200, resp.text

    for member in (lead, tank, healer, dps):
        assert await _count(db_session, member) == 1, member.discord_username
    assert await _count(db_session, never_joined) == 0


async def test_a_booster_reassigned_before_completion_gets_no_credit(
    admin_client, db_session, customer_user, test_service
):
    replaced = await _booster(db_session, "Replaced")
    finisher = await _booster(db_session, "Finisher")
    order = await _order(db_session, customer_user.id, test_service.id, finisher)
    await _seat(db_session, order, replaced, status=OrderBoosterStatus.REASSIGNED)
    await _seat(db_session, order, finisher)
    await db_session.commit()

    resp = await admin_client.post(f"/orders/{order.id}/complete")
    assert resp.status_code == 200, resp.text

    assert await _count(db_session, finisher) == 1
    assert await _count(db_session, replaced) == 0


async def test_the_count_is_a_recount_of_real_orders_not_an_increment(
    test_app, db_session, customer_user, test_service
):
    booster = await _booster(db_session, "Veteran")
    # Two orders completed before the counter was maintained: the stored value is still 0.
    for _ in range(2):
        past = await _order(db_session, customer_user.id, test_service.id, booster, status=OrderStatus.COMPLETED)
        await _seat(db_session, past, booster, status=OrderBoosterStatus.COMPLETED)
    order = await _order(db_session, customer_user.id, test_service.id, booster)
    await _seat(db_session, order, booster)
    await db_session.commit()

    async with _client(test_app, booster) as client:
        resp = await client.post(f"/orders/{order.id}/complete")
        assert resp.status_code == 200, resp.text
        performance = await client.get("/orders/my-performance")

    assert await _count(db_session, booster) == 3
    assert performance.status_code == 200, performance.text
    assert performance.json()["total_completions"] == 3


async def test_an_admin_override_to_completed_counts_too(
    admin_client, db_session, customer_user, test_service
):
    booster = await _booster(db_session, "Overridden")
    order = await _order(db_session, customer_user.id, test_service.id, booster)
    await _seat(db_session, order, booster)
    await db_session.commit()

    resp = await admin_client.post(
        f"/admin/orders/{order.id}/override-status",
        json={"status": "completed", "reason": "Booster finished but could not close the order"},
    )
    assert resp.status_code == 200, resp.text

    assert await _count(db_session, booster) == 1


async def test_a_team_closed_through_the_assembly_service_counts_too(
    db_session, customer_user, test_service
):
    lead = await _booster(db_session, "AssemblyLead")
    member = await _booster(db_session, "AssemblyMember")
    order = await _order(db_session, customer_user.id, test_service.id, lead, required_boosters=2)
    await _seat(db_session, order, lead)
    await _seat(db_session, order, member, role=BoosterRole.HEALER)

    await assembly_service.transition_assembly(db_session, order, AssemblyStatus.COMPLETED)
    await db_session.commit()

    assert await _count(db_session, lead) == 1
    assert await _count(db_session, member) == 1


async def test_the_backfill_migration_recounts_every_booster(
    db_session, customer_user, test_service
):
    seated = await _booster(db_session, "Backfilled")
    lead_only = await _booster(db_session, "LeadOnly")
    replaced = await _booster(db_session, "BackfillReplaced")
    done = await _order(db_session, customer_user.id, test_service.id, seated, status=OrderStatus.COMPLETED)
    await _seat(db_session, done, seated, status=OrderBoosterStatus.COMPLETED)
    await _seat(db_session, done, replaced, role=BoosterRole.TANK, status=OrderBoosterStatus.REASSIGNED)
    # An older order with no seat rows: the booster is only named on the order.
    await _order(db_session, customer_user.id, test_service.id, lead_only, status=OrderStatus.COMPLETED)
    # Work in progress is not a completion.
    running = await _order(db_session, customer_user.id, test_service.id, seated)
    await _seat(db_session, running, seated)
    await db_session.flush()

    await db_session.execute(text(_backfill_sql()))

    assert await _count(db_session, seated) == 1
    assert await _count(db_session, lead_only) == 1
    assert await _count(db_session, replaced) == 0
