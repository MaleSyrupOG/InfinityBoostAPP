"""Auth security and role-based access control tests.

Covers JWT validation edge cases (expired, malformed, wrong key, missing claims)
and role-based access gating (customer, booster, admin boundaries).
"""

from __future__ import annotations

from datetime import timedelta

import httpx
import jwt
import pytest

from app.config import get_settings

pytestmark = pytest.mark.asyncio(loop_scope="session")

settings = get_settings()


# ---------------------------------------------------------------------------
# JWT Validation Edge Cases
# ---------------------------------------------------------------------------


async def test_valid_jwt_returns_user(admin_client, admin_user):
    """A valid JWT on /auth/me returns 200 with the authenticated user's data."""
    resp = await admin_client.get("/auth/me")
    assert resp.status_code == 200
    body = resp.json()
    assert body["discord_id"] == admin_user.discord_id
    assert body["discord_username"] == admin_user.discord_username
    assert body["role"] == "admin"


async def test_expired_jwt_returns_401(test_app):
    """An expired JWT is rejected with 401."""
    from app.services.auth import create_access_token

    token = create_access_token(
        {"sub": "any-discord-id"},
        expires_delta=timedelta(seconds=-1),
    )
    transport = httpx.ASGITransport(app=test_app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://localhost",
        headers={"Authorization": f"Bearer {token}"},
    ) as c:
        resp = await c.get("/auth/me")
    assert resp.status_code == 401


async def test_malformed_jwt_returns_401(test_app):
    """A malformed JWT string is rejected with 401."""
    transport = httpx.ASGITransport(app=test_app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://localhost",
        headers={"Authorization": "Bearer not-a-valid-jwt"},
    ) as c:
        resp = await c.get("/auth/me")
    assert resp.status_code == 401


async def test_wrong_signing_key_returns_401(test_app):
    """A JWT signed with the wrong secret key is rejected with 401."""
    from datetime import datetime, timezone

    payload = {
        "sub": "some-discord-id",
        "exp": datetime.now(timezone.utc) + timedelta(hours=1),
    }
    bad_token = jwt.encode(payload, "completely-wrong-secret-key", algorithm="HS256")
    transport = httpx.ASGITransport(app=test_app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://localhost",
        headers={"Authorization": f"Bearer {bad_token}"},
    ) as c:
        resp = await c.get("/auth/me")
    assert resp.status_code == 401


async def test_missing_auth_header_returns_401(client):
    """A request with no Authorization header is rejected with 401."""
    resp = await client.get("/auth/me")
    assert resp.status_code == 401


async def test_empty_bearer_token_returns_401(test_app):
    """An empty Bearer token value is rejected with 401."""
    transport = httpx.ASGITransport(app=test_app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://localhost",
        headers={"Authorization": "Bearer "},
    ) as c:
        resp = await c.get("/auth/me")
    assert resp.status_code == 401


async def test_missing_sub_claim_returns_401(test_app):
    """A JWT with no 'sub' claim is rejected with 401."""
    from app.services.auth import create_access_token

    token = create_access_token({})  # no "sub" key
    transport = httpx.ASGITransport(app=test_app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://localhost",
        headers={"Authorization": f"Bearer {token}"},
    ) as c:
        resp = await c.get("/auth/me")
    assert resp.status_code == 401


async def test_nonexistent_user_id_returns_404(test_app):
    """A valid JWT whose 'sub' does not match any user returns 404."""
    from tests.conftest import make_token

    token = make_token("nonexistent-discord-id-99999")
    transport = httpx.ASGITransport(app=test_app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://localhost",
        headers={"Authorization": f"Bearer {token}"},
    ) as c:
        resp = await c.get("/auth/me")
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Role-Based Access Control
# ---------------------------------------------------------------------------


async def test_customer_cannot_access_admin_endpoint(customer_client):
    """A customer user is rejected from admin-only endpoints with 403."""
    resp = await customer_client.get("/admin/stats")
    assert resp.status_code == 403


async def test_booster_cannot_access_admin_endpoint(booster_client):
    """A booster user is rejected from admin-only endpoints with 403."""
    resp = await booster_client.get("/admin/stats")
    assert resp.status_code == 403


async def test_admin_can_access_admin_endpoint(admin_client):
    """An admin user can access admin-only endpoints (200)."""
    resp = await admin_client.get("/admin/stats")
    assert resp.status_code == 200


async def test_customer_can_access_own_orders(customer_client):
    """A customer can access the orders list endpoint (200)."""
    resp = await customer_client.get("/orders", params={"my_orders": True})
    assert resp.status_code == 200


async def test_booster_can_access_booster_endpoints(booster_client):
    """A booster can access booster-accessible endpoints (200)."""
    resp = await booster_client.get("/booster-payments/my-payments")
    assert resp.status_code == 200


@pytest.mark.parametrize("emptied", [None, "", "  "], ids=["nothing", "an empty field", "only spaces"])
async def test_somebody_takes_off_their_email_and_their_battle_tag(emptied, customer_client, customer_user, db_session):
    """What was emptied in Settings stayed as it was."""
    saved = await customer_client.patch("/auth/me", json={"email": "one@example.com", "battle_tag": "One#1234"})
    assert (saved.json()["email"], saved.json()["battle_tag"]) == ("one@example.com", "One#1234")

    # What is not sent stays
    saved = await customer_client.patch("/auth/me", json={"email_order_updates": False})
    assert (saved.json()["email"], saved.json()["battle_tag"], saved.json()["email_order_updates"]) == ("one@example.com", "One#1234", False)

    saved = await customer_client.patch("/auth/me", json={"email": emptied, "battle_tag": emptied, "email_order_updates": None})

    assert saved.status_code == 200, saved.text
    assert (saved.json()["email"], saved.json()["battle_tag"], saved.json()["email_order_updates"]) == (None, None, False)
