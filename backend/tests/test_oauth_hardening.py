"""Tests for Discord OAuth hardening (Story 10.1).

Tests cover:
- Server-side CSRF state generation and validation
- Missing/invalid/expired state rejection
- Single-use nonce consumption
- Existing refresh token rotation (verification)
- Logout token invalidation (AC #4)
"""
import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_generate_oauth_state(client: AsyncClient):
    """POST /auth/oauth-state returns a UUID nonce."""
    resp = await client.post("/auth/oauth-state")
    assert resp.status_code == 200
    data = resp.json()
    assert "state" in data
    assert len(data["state"]) == 36  # UUID format


async def test_oauth_state_is_unique(client: AsyncClient):
    """Each call to /auth/oauth-state returns a different nonce."""
    resp1 = await client.post("/auth/oauth-state")
    resp2 = await client.post("/auth/oauth-state")
    assert resp1.json()["state"] != resp2.json()["state"]


async def test_discord_callback_rejects_missing_state(client: AsyncClient):
    """POST /auth/discord without state parameter returns 400."""
    resp = await client.post(
        "/auth/discord",
        params={"code": "fake_code"},
    )
    assert resp.status_code == 400
    assert "state" in resp.json()["detail"].lower()


async def test_discord_callback_rejects_invalid_state(client: AsyncClient):
    """POST /auth/discord with invalid state returns 400."""
    resp = await client.post(
        "/auth/discord",
        params={"code": "fake_code", "state": "not-a-valid-nonce"},
    )
    assert resp.status_code == 400
    detail = resp.json()["detail"].lower()
    assert "invalid" in detail or "expired" in detail


async def test_oauth_state_is_single_use(client: AsyncClient, db_session, monkeypatch):
    """A valid state nonce can only be used once (atomic GETDEL)."""
    from fastapi import HTTPException

    async def rejected_exchange(*args):
        raise HTTPException(status_code=400, detail="Invalid Discord code")

    monkeypatch.setattr("app.routers.auth.exchange_discord_code", rejected_exchange)
    state_resp = await client.post("/auth/oauth-state")
    nonce = state_resp.json()["state"]

    # First use — state consumed by GETDEL. Will fail at Discord exchange (fake code),
    # but the error should NOT be about state validation.
    resp1 = await client.post(
        "/auth/discord",
        params={"code": "fake_code", "state": nonce},
    )
    assert resp1.status_code in (400, 429)
    if resp1.status_code == 400:
        # Verify the error is from Discord exchange, NOT from state validation
        detail = resp1.json()["detail"].lower()
        assert "state" not in detail, f"State was rejected on first use: {detail}"

    # Second use — state already consumed, should fail with state error
    resp2 = await client.post(
        "/auth/discord",
        params={"code": "fake_code", "state": nonce},
    )
    assert resp2.status_code == 400
    detail2 = resp2.json()["detail"].lower()
    assert "invalid" in detail2 or "expired" in detail2


async def test_refresh_token_rotation_works(
    customer_client: AsyncClient,
    customer_token: str,
    db_session,
):
    """Existing refresh token rotation issues new pair (AC #3 verification)."""
    from app.services.auth import create_refresh_token

    refresh = await create_refresh_token("test_customer_100001")

    resp = await customer_client.post(
        "/auth/refresh",
        json={"refresh_token": refresh},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "access_token" in data
    assert "refresh_token" in data
    assert data["refresh_token"] != refresh

    # Old refresh token should be invalid (rotation consumed it)
    resp2 = await customer_client.post(
        "/auth/refresh",
        json={"refresh_token": refresh},
    )
    assert resp2.status_code == 401


async def test_logout_blacklists_access_token(
    customer_client: AsyncClient,
    customer_user,
    db_session,
):
    """Logout blacklists the access token so it can't be reused (AC #4)."""
    from app.services.auth import create_access_token, create_refresh_token

    token = create_access_token({"sub": customer_user.discord_id})
    refresh = await create_refresh_token(customer_user.discord_id)

    from httpx import AsyncClient as AC, ASGITransport
    from app.main import app as test_app

    async with AC(
        transport=ASGITransport(app=test_app),
        base_url="http://localhost",
        headers={"Authorization": f"Bearer {token}"},
    ) as auth_client:
        # Verify token works before logout
        resp = await auth_client.get("/auth/me")
        assert resp.status_code == 200

        # Logout
        resp = await auth_client.post(
            "/auth/logout",
            json={"refresh_token": refresh},
        )
        assert resp.status_code == 200

        # Token should now be blacklisted
        resp = await auth_client.get("/auth/me")
        assert resp.status_code == 401


async def test_logout_revokes_refresh_token(
    customer_client: AsyncClient,
    customer_user,
    db_session,
):
    """Logout revokes the refresh token (AC #4)."""
    from app.services.auth import create_access_token, create_refresh_token

    token = create_access_token({"sub": customer_user.discord_id})
    refresh = await create_refresh_token(customer_user.discord_id)

    from httpx import AsyncClient as AC, ASGITransport
    from app.main import app as test_app

    async with AC(
        transport=ASGITransport(app=test_app),
        base_url="http://localhost",
        headers={"Authorization": f"Bearer {token}"},
    ) as auth_client:
        # Logout with refresh token
        resp = await auth_client.post(
            "/auth/logout",
            json={"refresh_token": refresh},
        )
        assert resp.status_code == 200

    # Refresh token should now be invalid
    resp = await customer_client.post(
        "/auth/refresh",
        json={"refresh_token": refresh},
    )
    assert resp.status_code == 401
