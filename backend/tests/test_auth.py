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
from app.models.user import User
from app.redis import redis_client
from app.services import auth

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


@pytest.mark.parametrize("email", [
    "hello", "a, b@x", "a@b", "a@b.com, c@d.com", "a b@example.com", "a@@example.com", "@example.com", "a@example.com\r\nBcc: c@example.com", "a@example.com\x01", "a@.com",
    "<a@example.com>", "a@exa mple.com",
])
async def test_an_email_has_the_form_of_one_wherever_it_is_written(email, customer_client, admin_client, customer_user, db_session):
    for refused in (await customer_client.patch("/auth/me", json={"email": email}), await admin_client.patch(f"/admin/users/{customer_user.id}", json={"email": email})):
        assert refused.status_code == 422, refused.text
        assert refused.json()["detail"][0]["msg"] == "Value error, This is not an email address. It looks like name@example.com"
    assert (await db_session.get(User, customer_user.id, populate_existing=True)).email is None


@pytest.mark.parametrize("email", ["ana@example.com", " ana.b+shop@mail.example.co.uk ", "ñandú@correo.es", "o'neill@example.com", "a_b-c@xn--80ak6aa92e.xn--p1ai"])
async def test_the_ones_that_people_have_are_taken(email, customer_client, admin_client, customer_user):
    for answer in (await customer_client.patch("/auth/me", json={"email": email}), await admin_client.patch(f"/admin/users/{customer_user.id}", json={"email": email})):
        assert (answer.status_code, answer.json()["email"]) == (200, email.strip())


@pytest.mark.parametrize("tag, is_one", [
    ("Zug#1234", True), ("Ñandú7#21345", True), ("Бориска#2112345", True), ("gold", False), ("refund #1234", False), ("Zug#12", False), ("1Zug#1234", False), ("#1234", False),
])
async def test_a_battle_tag_has_the_form_of_one(tag, is_one, customer_client, admin_client, customer_user):
    for answer in (await customer_client.patch("/auth/me", json={"battle_tag": tag}), await admin_client.patch(f"/admin/users/{customer_user.id}", json={"battle_tag": tag})):
        assert answer.status_code == (200 if is_one else 422), answer.text
        assert is_one or answer.json()["detail"][0]["msg"] == "Value error, This is not a Battle.net tag. It looks like Name#1234"


async def test_an_account_of_before_is_read_whatever_it_has(customer_client, customer_user, db_session):
    """What was saved before there was a rule."""
    (await db_session.get(User, customer_user.id)).email = "hello"
    await db_session.commit()

    assert (await customer_client.get("/auth/me")).json()["email"] == "hello"


@pytest.fixture
def discord(monkeypatch):
    """The copy has a server, and Discord answers this when it is asked for a member of it. None: it does not answer."""
    asked = []

    def answers(status: int | None, member: dict | None = None):
        class Discord(httpx.AsyncClient):
            async def get(self, url, **kwargs):
                asked.append(url)
                if status is None:
                    raise httpx.ConnectTimeout("out")
                return httpx.Response(status, json=member or {}, request=httpx.Request("GET", url))
        monkeypatch.setattr(auth.settings, "discord_bot_token", "a-token")
        monkeypatch.setattr(auth.settings, "discord_guild_id", "77")
        monkeypatch.setattr(auth.httpx, "AsyncClient", Discord)
        return asked
    return answers


@pytest.mark.parametrize("status", [None, 500, 503, 429, 401], ids=["no answer", "it fails", "it is out", "too many questions", "the bot has no key"])
async def test_the_account_is_read_as_it_is_saved_while_discord_says_nothing(status, discord, booster_client, booster_user, db_session):
    """The pages ask for it when they open: without an answer nobody could use the website."""
    asked = discord(status)
    await redis_client.delete(f"role_sync:{booster_user.discord_id}")

    read = [await booster_client.get("/auth/me") for _ in range(2)]

    assert [(one.status_code, one.json()["roles"], one.json()["is_guild_member"]) for one in read] == [(200, ["customer", "booster"], True)] * 2
    assert len(asked) == 1  # and it is left alone for a minute: each page would wait for it
    saved = await db_session.get(User, booster_user.id, populate_existing=True)
    assert (saved.roles, saved.is_guild_member) == (["customer", "booster"], True)
    await redis_client.delete(f"role_sync:{booster_user.discord_id}")


async def test_who_discord_says_that_is_not_there_has_left_the_server(discord, booster_client, booster_user, db_session):
    discord(404)
    await redis_client.delete(f"role_sync:{booster_user.discord_id}")

    read = (await booster_client.get("/auth/me")).json()

    assert (read["is_guild_member"], read["roles"]) == (False, ["customer", "booster"])
    await redis_client.delete(f"role_sync:{booster_user.discord_id}")
