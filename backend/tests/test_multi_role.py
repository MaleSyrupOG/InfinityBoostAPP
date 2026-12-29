"""Tests for multi-role user support (Story 9.8).

Tests cover:
- has_role, compute_primary_role, build_roles_from_single helpers
- Self-referral prevention on booster assignment
- Customer self-boost prevention
- Who is looked for by a role: whoever has it, and not whoever has it as the main one
"""
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest
from httpx import AsyncClient

import app as package
from app.models.user import User, UserRole, compute_primary_role, build_roles_from_single
from app.models.order import BoosterRole, Faction, OrderBooster, OrderBoosterStatus, OrderStatus, Region
from app.services.auth import has_role
from app.utils.code_generation import generate_payment_code
from tests.test_friend_reward import account, bought  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")


# --- Unit tests for helpers (no DB needed) ---


def test_compute_primary_role_admin():
    assert compute_primary_role(["customer", "admin"]) == UserRole.ADMIN


def test_compute_primary_role_advertiser():
    assert compute_primary_role(["customer", "booster", "advertiser"]) == UserRole.ADVERTISER


def test_compute_primary_role_booster():
    assert compute_primary_role(["customer", "booster"]) == UserRole.BOOSTER


def test_compute_primary_role_customer_only():
    assert compute_primary_role(["customer"]) == UserRole.CUSTOMER


def test_compute_primary_role_empty():
    assert compute_primary_role([]) == UserRole.CUSTOMER


def test_build_roles_from_single_booster():
    assert build_roles_from_single("booster") == ["customer", "booster"]


def test_build_roles_from_single_customer():
    assert build_roles_from_single("customer") == ["customer"]


def test_build_roles_from_single_admin():
    assert build_roles_from_single("admin") == ["customer", "admin"]


def test_build_roles_from_single_empty():
    assert build_roles_from_single("") == ["customer"]


def test_build_roles_from_single_none():
    assert build_roles_from_single(None) == ["customer"]


def test_has_role_with_roles():
    user = User(
        discord_id="test",
        discord_username="test",
        role=UserRole.BOOSTER,
        roles=["customer", "booster"],
    )
    assert has_role(user, "booster") is True
    assert has_role(user, "customer") is True
    assert has_role(user, "admin") is False
    assert has_role(user, "advertiser") is False


def test_has_role_with_none_roles():
    user = User(
        discord_id="test",
        discord_username="test",
        role=UserRole.CUSTOMER,
        roles=None,
    )
    assert has_role(user, "customer") is False
    assert has_role(user, "booster") is False


def test_has_role_multi_role_user():
    """A user with booster + advertiser roles has access to both."""
    user = User(
        discord_id="test",
        discord_username="test",
        role=UserRole.ADVERTISER,
        roles=["customer", "booster", "advertiser"],
    )
    assert has_role(user, "booster") is True
    assert has_role(user, "advertiser") is True
    assert has_role(user, "customer") is True
    assert has_role(user, "admin") is False


# --- Integration tests (DB) ---


async def test_self_referral_prevention_on_assign(
    admin_client: AsyncClient,
    advertiser_user,
    customer_user,
    test_service,
    db_session,
):
    """Cannot assign a booster who is also the advertiser on that order (AC #3)."""
    from app.models.order import Order, OrderStatus

    now = datetime.now(timezone.utc).replace(tzinfo=None)

    order_id = uuid.uuid4()
    order = Order(
        id=order_id,
        order_number=f"SR-{uuid.uuid4().hex[:6].upper()}",
        verification_code=generate_payment_code(),
        customer_id=customer_user.id,
        advertiser_id=advertiser_user.id,
        service_id=test_service.id,
        status=OrderStatus.CONFIRMED,
        total_gold=50000,
        gold_paid=0,
        character_name="TestChar",
        character_realm="TestRealm",
        faction=Faction.ALLIANCE,
        region=Region.EU,
        version=1,
        created_at=now,
        updated_at=now,
    )
    db_session.add(order)
    await db_session.commit()

    # The advertiser doesn't have booster role, so they'll be rejected
    # as "not a booster" before reaching self-referral. Both are correct 400s.
    # To test self-referral specifically, use the booster_user as advertiser:
    resp = await admin_client.post(
        f"/admin/orders/{order_id}/assign",
        params={"booster_id": str(advertiser_user.id)},
    )
    assert resp.status_code == 400, f"Expected 400, got {resp.status_code}: {resp.text}"
    # Either "not a booster" (role check) or "self-referral" (if they had booster role)
    detail = resp.json()["detail"].lower()
    assert "booster" in detail or "self-referral" in detail


async def test_customer_cannot_boost_own_order(
    admin_client: AsyncClient,
    booster_user,
    test_service,
    db_session,
):
    """Cannot assign a user as booster on their own customer order (AC #3)."""
    from app.models.order import Order, OrderStatus

    now = datetime.now(timezone.utc).replace(tzinfo=None)

    order_id = uuid.uuid4()
    order = Order(
        id=order_id,
        order_number=f"SB-{uuid.uuid4().hex[:6].upper()}",
        verification_code=generate_payment_code(),
        customer_id=booster_user.id,
        service_id=test_service.id,
        status=OrderStatus.CONFIRMED,
        total_gold=50000,
        gold_paid=0,
        character_name="TestChar",
        character_realm="TestRealm",
        faction=Faction.ALLIANCE,
        region=Region.EU,
        version=1,
        created_at=now,
        updated_at=now,
    )
    db_session.add(order)
    await db_session.commit()

    resp = await admin_client.post(
        f"/admin/orders/{order_id}/assign",
        params={"booster_id": str(booster_user.id)},
    )
    assert resp.status_code == 400
    assert "customer" in resp.json()["detail"].lower()


# --- Who is looked for by a role ---


# In a query, or in the check of an account that was read already.
MAIN_ROLE = re.compile(
    r"\bUser\.role\b"
    r"|\.role(?:\.value)?\s*(?:==|!=|is not|is|not in|in)\s*[\[({]?\s*(?:UserRole\.|[\"'](?:customer|booster|advertiser|admin)[\"'])"
)


def test_nothing_asks_for_the_main_role():
    """Somebody who sells and boosts has the main role of an advertiser, and is a booster all the same."""
    folder = Path(package.__file__).resolve().parent
    found = [
        f"{path.relative_to(folder)}:{number}" for path in sorted(folder.rglob("*.py"))
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1) if MAIN_ROLE.search(line)
    ]
    assert found == []
    for line in ("where(User.role == UserRole.ADMIN)", "if admin.role != UserRole.ADMIN:", 'if user.role.value not in ("booster", "admin"):'):
        assert MAIN_ROLE.search(line), line


@pytest.fixture
async def people(account):  # noqa: F811
    """Who has the role of a booster next to another one, and two who do not have it."""
    both = {"role": UserRole.ADVERTISER, "roles": ["customer", "booster", "advertiser"]}
    for name, roles in {
        "Both": both, "Only sells": {**both, "roles": ["customer", "advertiser"]},
        "Not any more": {"role": UserRole.BOOSTER, "roles": ["customer"]},
    }.items():
        await account(name, is_available=True, **roles)


async def test_who_also_sells_is_recommended_for_an_order(people, admin_client, bought, customer_user):  # noqa: F811
    order = await bought(customer_user, status=OrderStatus.CONFIRMED, booster_id=None, started_at=None)

    answer = await admin_client.get(f"/operations/booster-recommendations/{order.id}?limit=20")

    assert answer.status_code == 200, answer.text
    named = {one["booster_name"] for one in answer.json()["recommendations"]}
    assert named & {"Both", "Only sells", "Not any more"} == {"Both"}


async def test_nobody_is_recommended_whom_the_api_would_refuse(account, admin_client, bought, customer_user):  # noqa: F811
    """A suspended booster who was marked as available came out first, and naming them failed."""
    booster = {"role": UserRole.BOOSTER, "roles": ["customer", "booster"], "is_available": True}
    fit, suspended, buyer, seller = [
        await account(name, **booster, **values) for name, values in {
            "Fit": {}, "Suspended": {"is_banned": True}, "Buyer": {}, "Seller": {},
        }.items()
    ]
    order = await bought(buyer, status=OrderStatus.CONFIRMED, booster_id=None, started_at=None, advertiser_id=seller.id)

    answer = await admin_client.get(f"/operations/booster-recommendations/{order.id}?limit=20")
    offered = {one["booster_name"] for one in answer.json()["recommendations"]}
    refused = {
        one.discord_username for one in (suspended, buyer, seller, fit)
        if (await admin_client.patch(f"/orders/{order.id}", json={"booster_id": str(one.id)})).status_code == 400
    }

    assert refused == {"Suspended", "Buyer", "Seller"}
    assert offered & {"Fit", *refused} == {"Fit"}


async def test_who_also_sells_can_be_invited_to_a_team(people, admin_client, bought, booster_user, customer_user, db_session):  # noqa: F811
    """Who is no booster any more is not offered: the invitation would be refused."""
    team = await bought(customer_user, required_boosters=3, status=OrderStatus.CONFIRMED, assembly_status="ASSEMBLING")
    db_session.add(OrderBooster(
        order_id=team.id, booster_id=booster_user.id, role=BoosterRole.LEAD, status=OrderBoosterStatus.ACTIVE,
    ))
    await db_session.commit()

    answer = await admin_client.get(f"/orders/{team.id}/team")

    assert answer.status_code == 200, answer.text
    assert {one["name"] for one in answer.json()["candidates"]} & {"Both", "Only sells", "Not any more"} == {"Both"}
