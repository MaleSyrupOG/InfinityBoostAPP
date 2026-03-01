"""Recruitment API endpoint integration tests.

Tests cover the 8 multi-booster recruitment endpoints in bot.py:
- POST /bot/orders/{order_number}/invite (batch invite boosters)
- POST /bot/assembly/accept/{order_booster_id} (accept invitation)
- POST /bot/assembly/decline/{order_booster_id} (decline invitation)
- POST /bot/assembly/leave/{order_booster_id} (leave group)
- POST /bot/orders/{order_number}/start (start order as lead)
- GET  /bot/orders/{order_number}/group (group composition)
- GET  /bot/assembly/expired (list expired invitations)
- POST /bot/assembly/expire/{order_booster_id} (expire stale invitation)

All tests run against the real PostgreSQL test database via SSH tunnel.
"""

from __future__ import annotations

import os
import uuid
from datetime import timedelta

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import select

from app.models.order import (
    AssemblyStatus,
    BoosterRole,
    Order,
    OrderBooster,
    OrderBoosterStatus,
    OrderStatus,
    Faction,
    Region,
    _utc_now_naive,
)
from app.models.user import User, UserRole
from app.models.service import Service, ServiceCategory
from app.utils.code_generation import generate_payment_code

pytestmark = pytest.mark.asyncio(loop_scope="session")


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture(loop_scope="session")
async def bot_client(test_app):
    """HTTP client with bot API key for /bot/ endpoints."""
    transport = httpx.ASGITransport(app=test_app)
    headers = {"X-Bot-Key": os.getenv("BOT_API_KEY", "bot-secret-key")}
    async with httpx.AsyncClient(
        transport=transport, base_url="http://localhost", headers=headers
    ) as c:
        yield c


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _unique_order_number() -> str:
    """Generate a unique order number for test isolation."""
    return f"WOW-REC-{uuid.uuid4().hex[:6].upper()}"


async def _create_booster_user(db_session, discord_id: str, username: str) -> User:
    """Create a booster user for testing."""
    user = User(
        id=uuid.uuid4(),
        discord_id=discord_id,
        discord_username=username,
        role=UserRole.BOOSTER,
        is_guild_member=True,
        is_available=True,
        created_at=_utc_now_naive(),
        updated_at=_utc_now_naive(),
    )
    db_session.add(user)
    await db_session.flush()
    return user


async def _create_assembling_order(
    db_session,
    customer_user,
    booster_user,
    test_service,
    required_boosters: int = 4,
) -> Order:
    """Create an order in ASSEMBLING state with lead booster assigned.

    Returns the Order with one ACTIVE lead OrderBooster already present.
    """
    now = _utc_now_naive()
    order = Order(
        id=uuid.uuid4(),
        order_number=_unique_order_number(),
        customer_id=customer_user.id,
        booster_id=booster_user.id,
        service_id=test_service.id,
        status=OrderStatus.CONFIRMED,
        total_gold=100000,
        gold_paid=100000,
        character_name="TestChar",
        character_realm="Silvermoon",
        faction=Faction.HORDE,
        region=Region.EU,
        required_boosters=required_boosters,
        assembly_status=AssemblyStatus.ASSEMBLING,
        assembly_timeout_at=now + timedelta(minutes=60),
        verification_code=generate_payment_code(),
        created_at=now,
        updated_at=now,
    )
    db_session.add(order)
    await db_session.flush()

    lead_ob = OrderBooster(
        id=uuid.uuid4(),
        order_id=order.id,
        booster_id=booster_user.id,
        role=BoosterRole.LEAD,
        status=OrderBoosterStatus.ACTIVE,
        invited_at=now,
        accepted_at=now,
    )
    db_session.add(lead_ob)
    await db_session.flush()

    return order


# ---------------------------------------------------------------------------
# Class 1: TestInviteEndpoint
# ---------------------------------------------------------------------------


class TestInviteEndpoint:
    """Tests for POST /bot/orders/{order_number}/invite."""

    async def test_invite_single_booster(
        self, bot_client, db_session, customer_user, booster_user, test_service
    ):
        """Invite one booster to an assembling order."""
        order = await _create_assembling_order(
            db_session, customer_user, booster_user, test_service
        )
        extra = await _create_booster_user(
            db_session, f"inv_single_{uuid.uuid4().hex[:8]}", "InviteSingle"
        )
        await db_session.commit()

        resp = await bot_client.post(
            f"/bot/orders/{order.order_number}/invite",
            json={"booster_discord_ids": [extra.discord_id]},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert len(body["invited"]) == 1
        assert len(body["errors"]) == 0
        assert body["invited"][0]["discord_id"] == extra.discord_id
        assert body["invited"][0]["status"] == "invited"
        assert body["invited"][0]["invitation_expires_at"] is not None

    async def test_invite_batch_boosters(
        self, bot_client, db_session, customer_user, booster_user, test_service
    ):
        """Invite two boosters in one call."""
        order = await _create_assembling_order(
            db_session, customer_user, booster_user, test_service
        )
        uid = uuid.uuid4().hex[:8]
        b1 = await _create_booster_user(db_session, f"batch1_{uid}", "Batch1")
        b2 = await _create_booster_user(db_session, f"batch2_{uid}", "Batch2")
        await db_session.commit()

        resp = await bot_client.post(
            f"/bot/orders/{order.order_number}/invite",
            json={"booster_discord_ids": [b1.discord_id, b2.discord_id]},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert len(body["invited"]) == 2
        assert len(body["errors"]) == 0

    async def test_invite_unknown_discord_id(
        self, bot_client, db_session, customer_user, booster_user, test_service
    ):
        """Invite with a non-existent discord_id returns an error entry."""
        order = await _create_assembling_order(
            db_session, customer_user, booster_user, test_service
        )
        await db_session.commit()

        resp = await bot_client.post(
            f"/bot/orders/{order.order_number}/invite",
            json={"booster_discord_ids": ["nonexistent_discord_999"]},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert len(body["invited"]) == 0
        assert len(body["errors"]) == 1
        assert "not found" in body["errors"][0]["error"].lower()

    async def test_invite_non_booster_user(
        self, bot_client, db_session, customer_user, booster_user, test_service
    ):
        """Inviting a customer-role user is rejected."""
        order = await _create_assembling_order(
            db_session, customer_user, booster_user, test_service
        )
        # customer_user is already a CUSTOMER role
        await db_session.commit()

        resp = await bot_client.post(
            f"/bot/orders/{order.order_number}/invite",
            json={"booster_discord_ids": [customer_user.discord_id]},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert len(body["invited"]) == 0
        assert len(body["errors"]) == 1
        assert "not a booster" in body["errors"][0]["error"].lower()

    async def test_invite_duplicate_booster(
        self, bot_client, db_session, customer_user, booster_user, test_service
    ):
        """Inviting the same booster twice returns an error on the second call."""
        order = await _create_assembling_order(
            db_session, customer_user, booster_user, test_service
        )
        extra = await _create_booster_user(
            db_session, f"dup_{uuid.uuid4().hex[:8]}", "DuplicateBooster"
        )
        await db_session.commit()

        # First invite
        resp1 = await bot_client.post(
            f"/bot/orders/{order.order_number}/invite",
            json={"booster_discord_ids": [extra.discord_id]},
        )
        assert resp1.status_code == 200
        assert len(resp1.json()["invited"]) == 1

        # Second invite (duplicate)
        resp2 = await bot_client.post(
            f"/bot/orders/{order.order_number}/invite",
            json={"booster_discord_ids": [extra.discord_id]},
        )
        assert resp2.status_code == 200
        body = resp2.json()
        assert len(body["invited"]) == 0
        assert len(body["errors"]) == 1
        assert "already in this order" in body["errors"][0]["error"].lower()

    async def test_invite_over_capacity(
        self, bot_client, db_session, customer_user, booster_user, test_service
    ):
        """Over-inviting beyond required_boosters is rejected."""
        # required_boosters=2: lead fills 1 slot, so only 1 invite slot remains
        order = await _create_assembling_order(
            db_session, customer_user, booster_user, test_service,
            required_boosters=2,
        )
        uid = uuid.uuid4().hex[:8]
        b1 = await _create_booster_user(db_session, f"cap1_{uid}", "Cap1")
        b2 = await _create_booster_user(db_session, f"cap2_{uid}", "Cap2")
        await db_session.commit()

        # First invite uses the remaining slot
        resp1 = await bot_client.post(
            f"/bot/orders/{order.order_number}/invite",
            json={"booster_discord_ids": [b1.discord_id]},
        )
        assert resp1.status_code == 200
        assert len(resp1.json()["invited"]) == 1

        # Second invite exceeds capacity
        resp2 = await bot_client.post(
            f"/bot/orders/{order.order_number}/invite",
            json={"booster_discord_ids": [b2.discord_id]},
        )
        assert resp2.status_code == 200
        body = resp2.json()
        assert len(body["invited"]) == 0
        assert len(body["errors"]) == 1
        assert "filled" in body["errors"][0]["error"].lower() or "slots" in body["errors"][0]["error"].lower()

    async def test_invite_non_assembling_order(
        self, bot_client, db_session, customer_user, booster_user, test_service
    ):
        """Inviting on a non-assembling order returns 400."""
        now = _utc_now_naive()
        order = Order(
            id=uuid.uuid4(),
            order_number=_unique_order_number(),
            customer_id=customer_user.id,
            booster_id=booster_user.id,
            service_id=test_service.id,
            status=OrderStatus.CONFIRMED,
            total_gold=100000,
            gold_paid=100000,
            character_name="TestChar",
            character_realm="Silvermoon",
            faction=Faction.HORDE,
            region=Region.EU,
            required_boosters=4,
            assembly_status=AssemblyStatus.READY,  # Not ASSEMBLING
            verification_code=generate_payment_code(),
            created_at=now,
            updated_at=now,
        )
        db_session.add(order)
        extra = await _create_booster_user(
            db_session, f"noasm_{uuid.uuid4().hex[:8]}", "NoAsm"
        )
        await db_session.commit()

        resp = await bot_client.post(
            f"/bot/orders/{order.order_number}/invite",
            json={"booster_discord_ids": [extra.discord_id]},
        )
        assert resp.status_code == 400
        assert "not assembling" in resp.json()["detail"].lower()


# ---------------------------------------------------------------------------
# Class 2: TestAcceptDeclineEndpoint
# ---------------------------------------------------------------------------


class TestAcceptDeclineEndpoint:
    """Tests for accept and decline invitation endpoints."""

    async def test_accept_invitation(
        self, bot_client, db_session, customer_user, booster_user, test_service
    ):
        """Accept transitions INVITED to ACCEPTED."""
        order = await _create_assembling_order(
            db_session, customer_user, booster_user, test_service
        )
        extra = await _create_booster_user(
            db_session, f"acc_{uuid.uuid4().hex[:8]}", "AcceptBooster"
        )
        await db_session.commit()

        # Invite
        inv_resp = await bot_client.post(
            f"/bot/orders/{order.order_number}/invite",
            json={"booster_discord_ids": [extra.discord_id]},
        )
        ob_id = inv_resp.json()["invited"][0]["order_booster_id"]

        # Accept
        resp = await bot_client.post(f"/bot/assembly/accept/{ob_id}")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "accepted"
        assert body["order_number"] == order.order_number

    async def test_accept_triggers_auto_ready(
        self, bot_client, db_session, customer_user, booster_user, test_service
    ):
        """Accepting the last required booster triggers auto-ready."""
        # required_boosters=2: lead fills 1, invite 1 more -> accept = READY
        order = await _create_assembling_order(
            db_session, customer_user, booster_user, test_service,
            required_boosters=2,
        )
        extra = await _create_booster_user(
            db_session, f"autoready_{uuid.uuid4().hex[:8]}", "AutoReady"
        )
        await db_session.commit()

        # Invite
        inv_resp = await bot_client.post(
            f"/bot/orders/{order.order_number}/invite",
            json={"booster_discord_ids": [extra.discord_id]},
        )
        ob_id = inv_resp.json()["invited"][0]["order_booster_id"]

        # Accept -> should trigger auto-ready
        resp = await bot_client.post(f"/bot/assembly/accept/{ob_id}")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["group_ready"] is True
        assert body["assembly_status"] == "ready"

    async def test_decline_invitation(
        self, bot_client, db_session, customer_user, booster_user, test_service
    ):
        """Decline transitions INVITED to DECLINED."""
        order = await _create_assembling_order(
            db_session, customer_user, booster_user, test_service
        )
        extra = await _create_booster_user(
            db_session, f"dec_{uuid.uuid4().hex[:8]}", "DeclineBooster"
        )
        await db_session.commit()

        # Invite
        inv_resp = await bot_client.post(
            f"/bot/orders/{order.order_number}/invite",
            json={"booster_discord_ids": [extra.discord_id]},
        )
        ob_id = inv_resp.json()["invited"][0]["order_booster_id"]

        # Decline
        resp = await bot_client.post(f"/bot/assembly/decline/{ob_id}")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "declined"
        assert body["order_number"] == order.order_number

    async def test_accept_expired_invitation(
        self, bot_client, db_session, customer_user, booster_user, test_service
    ):
        """Accepting an expired invitation returns 400."""
        order = await _create_assembling_order(
            db_session, customer_user, booster_user, test_service
        )
        extra = await _create_booster_user(
            db_session, f"expired_acc_{uuid.uuid4().hex[:8]}", "ExpiredAccept"
        )
        # Create invitation manually with past expiry
        past = _utc_now_naive() - timedelta(hours=1)
        ob = OrderBooster(
            id=uuid.uuid4(),
            order_id=order.id,
            booster_id=extra.id,
            role=BoosterRole.MDPS,
            status=OrderBoosterStatus.INVITED,
            invited_at=past - timedelta(hours=1),
            invitation_expires_at=past,
        )
        db_session.add(ob)
        await db_session.commit()

        resp = await bot_client.post(f"/bot/assembly/accept/{ob.id}")
        assert resp.status_code == 400
        assert "expired" in resp.json()["detail"].lower()

    async def test_accept_already_accepted(
        self, bot_client, db_session, customer_user, booster_user, test_service
    ):
        """Accepting an already-accepted invitation returns 400."""
        order = await _create_assembling_order(
            db_session, customer_user, booster_user, test_service
        )
        extra = await _create_booster_user(
            db_session, f"dbl_acc_{uuid.uuid4().hex[:8]}", "DoubleAccept"
        )
        await db_session.commit()

        # Invite
        inv_resp = await bot_client.post(
            f"/bot/orders/{order.order_number}/invite",
            json={"booster_discord_ids": [extra.discord_id]},
        )
        ob_id = inv_resp.json()["invited"][0]["order_booster_id"]

        # Accept once
        resp1 = await bot_client.post(f"/bot/assembly/accept/{ob_id}")
        assert resp1.status_code == 200

        # Accept again
        resp2 = await bot_client.post(f"/bot/assembly/accept/{ob_id}")
        assert resp2.status_code == 400
        assert "cannot accept" in resp2.json()["detail"].lower()


# ---------------------------------------------------------------------------
# Class 3: TestLeaveEndpoint
# ---------------------------------------------------------------------------


class TestLeaveEndpoint:
    """Tests for POST /bot/assembly/leave/{order_booster_id}."""

    async def test_leave_group(
        self, bot_client, db_session, customer_user, booster_user, test_service
    ):
        """An accepted non-lead booster can leave the group."""
        order = await _create_assembling_order(
            db_session, customer_user, booster_user, test_service
        )
        extra = await _create_booster_user(
            db_session, f"leave_{uuid.uuid4().hex[:8]}", "LeaveBooster"
        )
        await db_session.commit()

        # Invite and accept
        inv_resp = await bot_client.post(
            f"/bot/orders/{order.order_number}/invite",
            json={"booster_discord_ids": [extra.discord_id]},
        )
        ob_id = inv_resp.json()["invited"][0]["order_booster_id"]
        await bot_client.post(f"/bot/assembly/accept/{ob_id}")

        # Leave
        resp = await bot_client.post(f"/bot/assembly/leave/{ob_id}")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["order_number"] == order.order_number

        # Verify booster was removed from DB
        result = await db_session.execute(
            select(OrderBooster).where(OrderBooster.id == uuid.UUID(ob_id))
        )
        assert result.scalar_one_or_none() is None

    async def test_leave_lead_rejected(
        self, bot_client, db_session, customer_user, booster_user, test_service
    ):
        """Lead booster cannot leave the group."""
        order = await _create_assembling_order(
            db_session, customer_user, booster_user, test_service
        )
        await db_session.commit()

        # Get lead OrderBooster
        result = await db_session.execute(
            select(OrderBooster).where(
                OrderBooster.order_id == order.id,
                OrderBooster.role == BoosterRole.LEAD,
            )
        )
        lead_ob = result.scalar_one()

        resp = await bot_client.post(f"/bot/assembly/leave/{lead_ob.id}")
        assert resp.status_code == 400
        assert "lead" in resp.json()["detail"].lower()

    async def test_leave_after_start_rejected(
        self, bot_client, db_session, customer_user, booster_user, test_service
    ):
        """Cannot leave a group after the order has started (IN_PROGRESS)."""
        # Create order in IN_PROGRESS assembly state
        order = await _create_assembling_order(
            db_session, customer_user, booster_user, test_service,
            required_boosters=2,
        )
        extra = await _create_booster_user(
            db_session, f"leave_started_{uuid.uuid4().hex[:8]}", "LeaveStarted"
        )
        await db_session.commit()

        # Invite, accept, start
        inv_resp = await bot_client.post(
            f"/bot/orders/{order.order_number}/invite",
            json={"booster_discord_ids": [extra.discord_id]},
        )
        ob_id = inv_resp.json()["invited"][0]["order_booster_id"]
        await bot_client.post(f"/bot/assembly/accept/{ob_id}")

        # Start the order as lead
        await bot_client.post(
            f"/bot/orders/{order.order_number}/start",
            json={"lead_discord_id": booster_user.discord_id},
        )

        # Try to leave after start
        resp = await bot_client.post(f"/bot/assembly/leave/{ob_id}")
        assert resp.status_code == 400
        assert "started" in resp.json()["detail"].lower()


# ---------------------------------------------------------------------------
# Class 4: TestStartEndpoint
# ---------------------------------------------------------------------------


class TestStartEndpoint:
    """Tests for POST /bot/orders/{order_number}/start."""

    async def test_start_order(
        self, bot_client, db_session, customer_user, booster_user, test_service
    ):
        """Start transitions READY -> IN_PROGRESS and ACCEPTED -> ACTIVE."""
        order = await _create_assembling_order(
            db_session, customer_user, booster_user, test_service,
            required_boosters=2,
        )
        extra = await _create_booster_user(
            db_session, f"start_{uuid.uuid4().hex[:8]}", "StartBooster"
        )
        await db_session.commit()

        # Invite and accept to reach READY
        inv_resp = await bot_client.post(
            f"/bot/orders/{order.order_number}/invite",
            json={"booster_discord_ids": [extra.discord_id]},
        )
        ob_id = inv_resp.json()["invited"][0]["order_booster_id"]
        accept_resp = await bot_client.post(f"/bot/assembly/accept/{ob_id}")
        assert accept_resp.json()["group_ready"] is True

        # Start as lead
        resp = await bot_client.post(
            f"/bot/orders/{order.order_number}/start",
            json={"lead_discord_id": booster_user.discord_id},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "in_progress"
        assert body["assembly_status"] == "in_progress"

        # Verify the extra booster is now ACTIVE
        db_session.expire_all()
        result = await db_session.execute(
            select(OrderBooster).where(OrderBooster.id == uuid.UUID(ob_id))
        )
        ob = result.scalar_one()
        assert ob.status == OrderBoosterStatus.ACTIVE

    async def test_start_non_lead_rejected(
        self, bot_client, db_session, customer_user, booster_user, test_service
    ):
        """Non-lead booster cannot start the order."""
        order = await _create_assembling_order(
            db_session, customer_user, booster_user, test_service,
            required_boosters=2,
        )
        extra = await _create_booster_user(
            db_session, f"nonlead_{uuid.uuid4().hex[:8]}", "NonLead"
        )
        await db_session.commit()

        # Invite and accept
        inv_resp = await bot_client.post(
            f"/bot/orders/{order.order_number}/invite",
            json={"booster_discord_ids": [extra.discord_id]},
        )
        ob_id = inv_resp.json()["invited"][0]["order_booster_id"]
        await bot_client.post(f"/bot/assembly/accept/{ob_id}")

        # Try to start as non-lead
        resp = await bot_client.post(
            f"/bot/orders/{order.order_number}/start",
            json={"lead_discord_id": extra.discord_id},
        )
        assert resp.status_code == 400
        assert "lead" in resp.json()["detail"].lower()

    async def test_start_not_ready_rejected(
        self, bot_client, db_session, customer_user, booster_user, test_service
    ):
        """Starting an order that is still ASSEMBLING returns 400."""
        order = await _create_assembling_order(
            db_session, customer_user, booster_user, test_service,
            required_boosters=4,
        )
        await db_session.commit()

        # Only lead is present (1 of 4), order is ASSEMBLING
        resp = await bot_client.post(
            f"/bot/orders/{order.order_number}/start",
            json={"lead_discord_id": booster_user.discord_id},
        )
        assert resp.status_code == 400
        assert "ready" in resp.json()["detail"].lower()


# ---------------------------------------------------------------------------
# Class 5: TestGroupAndExpiryEndpoints
# ---------------------------------------------------------------------------


class TestGroupAndExpiryEndpoints:
    """Tests for group composition query and invitation expiry endpoints."""

    async def test_get_group_composition(
        self, bot_client, db_session, customer_user, booster_user, test_service
    ):
        """GET /bot/orders/{order_number}/group returns full composition."""
        order = await _create_assembling_order(
            db_session, customer_user, booster_user, test_service,
            required_boosters=3,
        )
        extra = await _create_booster_user(
            db_session, f"grp_{uuid.uuid4().hex[:8]}", "GroupBooster"
        )
        await db_session.commit()

        # Invite one booster
        await bot_client.post(
            f"/bot/orders/{order.order_number}/invite",
            json={"booster_discord_ids": [extra.discord_id]},
        )

        resp = await bot_client.get(f"/bot/orders/{order.order_number}/group")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["order_number"] == order.order_number
        assert body["required_boosters"] == 3
        assert body["assembly_status"] == "assembling"
        # Lead (ACTIVE=filled) + invited booster (INVITED=not counted as filled)
        assert body["filled_slots"] == 1
        assert body["remaining_slots"] == 2
        assert body["is_ready"] is False
        assert len(body["boosters"]) == 2  # lead + invited

        # Verify booster fields are present
        for b in body["boosters"]:
            assert "id" in b
            assert "booster_id" in b
            assert "discord_id" in b
            assert "role" in b
            assert "status" in b

    async def test_expire_invitation(
        self, bot_client, db_session, customer_user, booster_user, test_service
    ):
        """Create a past-expiry invitation, query expired list, expire it."""
        order = await _create_assembling_order(
            db_session, customer_user, booster_user, test_service
        )
        extra = await _create_booster_user(
            db_session, f"exp_{uuid.uuid4().hex[:8]}", "ExpireBooster"
        )
        # Create invitation with past expiry directly
        past = _utc_now_naive() - timedelta(hours=1)
        ob = OrderBooster(
            id=uuid.uuid4(),
            order_id=order.id,
            booster_id=extra.id,
            role=BoosterRole.MDPS,
            status=OrderBoosterStatus.INVITED,
            invited_at=past - timedelta(hours=1),
            invitation_expires_at=past,
        )
        db_session.add(ob)
        await db_session.commit()

        # Query expired invitations
        expired_resp = await bot_client.get("/bot/assembly/expired")
        assert expired_resp.status_code == 200
        expired_list = expired_resp.json()["expired"]
        expired_ids = [e["order_booster_id"] for e in expired_list]
        assert str(ob.id) in expired_ids

        # Expire the invitation
        expire_resp = await bot_client.post(f"/bot/assembly/expire/{ob.id}")
        assert expire_resp.status_code == 200
        body = expire_resp.json()
        assert body["status"] == "declined"
        assert body["order_number"] == order.order_number

        # Verify it's now declined in DB
        ob_id = ob.id  # Save before expire_all to avoid sync lazy-load
        db_session.expire_all()
        result = await db_session.execute(
            select(OrderBooster).where(OrderBooster.id == ob_id)
        )
        fetched = result.scalar_one()
        assert fetched.status == OrderBoosterStatus.DECLINED
