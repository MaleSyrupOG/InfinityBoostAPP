"""When a session ends, and what ends with it.

Covers:
- Signing out ends the token that the page was using too, and the notices of that browser, also if that token was over already
- "Sign out everywhere" ends all of them, with their open pages and the notices of every browser, and nobody else's. The owner does it for
  somebody else, no other admin does, and the Audit Log has it
- A renewal that was on its way at that moment does not survive it, and a new sign-in works at once
- A session ends some days after its sign-in, however it is used
- Whoever is suspended has no session left, and reads why when they sign in
- The token that Discord gives to know who signs in is not kept: Discord ends it when it was used, and nobody waits for that
"""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import httpx
import jwt
import pytest
from sqlalchemy import select

from app import main
from app.config import get_settings
from app.models.audit import AuditLog
from app.models.notification import PushSubscription
from app.models.user import User, UserRole
from app.permissions import ALL_PERMISSIONS
from app.redis import redis_client
from app.routers import auth as routes
from app.services import auth
from app.services.auth import create_access_token, create_refresh_token
from app.websocket import manager
from tests.test_friend_reward import account  # noqa: F401  a fixture
from tests.test_live_connection_end import CLOSED, Page, visitor  # noqa: F401  a fixture
from tests.test_owner import server, sign_in  # noqa: F401  fixtures
from tests.test_push import CHROME, FIREFOX, KEYS

pytestmark = pytest.mark.asyncio(loop_scope="session")

DAY = 86_400
EVERYWHERE = "/auth/logout-everywhere"


class Session:
    """A browser where somebody is signed in."""

    def __init__(self, client, who: User, **signed_in):
        self.client, self.who, self.signed_in = client, who, signed_in

    async def begin(self) -> Session:
        self.token = create_access_token({"sub": self.who.discord_id})
        self.renewal = await create_refresh_token(self.who.discord_id, **self.signed_in)
        return self

    async def ask(self, method: str, path: str, **sent) -> httpx.Response:
        return await self.client.request(method, path, headers={"Authorization": f"Bearer {self.token}"}, **sent)

    async def renew(self) -> httpx.Response:
        return await self.client.post("/auth/refresh", json={"refresh_token": self.renewal})

    async def is_over(self) -> tuple[bool, bool]:
        """The token of now, and the one that gets another."""
        return (await self.ask("GET", "/notifications/unread-count")).status_code == 401, (await self.renew()).status_code == 401


@pytest.fixture
def session(client):
    async def begin(who: User, **signed_in) -> Session:
        return await Session(client, who, **signed_in).begin()
    return begin


@pytest.fixture
async def eva(account) -> User:  # noqa: F811
    return await account("Eva")


@pytest.fixture
def notices(db_session):
    """The browsers that get the notices of somebody."""
    async def of(who: User) -> set[str]:
        return set(await db_session.scalars(select(PushSubscription.endpoint).where(PushSubscription.user_id == who.id)))

    async def turn_on(who: User, *endpoints: str) -> None:
        db_session.add_all(PushSubscription(user_id=who.id, endpoint=one, **KEYS) for one in endpoints)
        await db_session.commit()
    return SimpleNamespace(of=of, turn_on=turn_on)


# -------------------------------------------------------------------------------------------------- signing out


async def test_signing_out_ends_this_session_and_its_notices(session, eva, customer_user, notices):
    here, phone = await session(eva), await session(eva)
    await notices.turn_on(eva, CHROME, FIREFOX)
    await notices.turn_on(customer_user, f"{CHROME}-of-another")

    out = await here.ask("POST", "/auth/logout", json={"refresh_token": here.renewal, "push_endpoint": CHROME})

    assert out.status_code == 200, out.text
    assert await here.is_over() == (True, True)
    assert await phone.is_over() == (False, False)
    assert await notices.of(eva) == {FIREFOX}
    assert await notices.of(customer_user) == {f"{CHROME}-of-another"}


@pytest.mark.parametrize("sent", ["without it", "one that is over", "nonsense"])
async def test_the_notices_end_also_when_the_token_was_over(sent, client, session, eva, notices):
    """A page that nobody used for half an hour signs out by itself, and its token lasted less."""
    here = await session(eva)
    await notices.turn_on(eva, CHROME)
    token = {"without it": None, "one that is over": create_access_token({"sub": eva.discord_id}, main.timedelta(minutes=-5)), "nonsense": "x"}[sent]

    out = await client.post("/auth/logout", json={"refresh_token": here.renewal, "push_endpoint": CHROME},
                            headers={"Authorization": f"Bearer {token}"} if token else {})

    assert out.status_code == 200, out.text
    assert (await here.renew()).status_code == 401
    assert await notices.of(eva) == set()


async def test_nobody_ends_the_notices_of_somebody_else(client, session, eva, customer_user, notices):
    here = await session(eva)
    await notices.turn_on(customer_user, CHROME)

    for renewal in (here.renewal, None):
        out = await client.post("/auth/logout", json={"refresh_token": renewal, "push_endpoint": CHROME})
        assert out.status_code == 200
    assert await notices.of(customer_user) == {CHROME}


# --------------------------------------------------------------------------------------------------- everywhere


async def test_signing_out_everywhere_ends_all_of_their_sessions(session, eva, customer_user, notices, visitor, db_session):  # noqa: F811
    here, phone, of_another = await session(eva), await session(eva), await session(customer_user)
    await notices.turn_on(eva, CHROME, FIREFOX)
    await notices.turn_on(customer_user, f"{CHROME}-of-another")

    async def they_press_it():
        assert (await here.ask("POST", EVERYWHERE)).status_code == 200
    page, theirs = Page(eva.discord_id, they_press_it, CLOSED), Page(eva.discord_id, CLOSED)
    await main.websocket_orders(page.socket)

    assert page.codes == [4001]
    for one in (here, phone):
        assert await one.is_over() == (True, True)
    assert await of_another.is_over() == (False, False)
    assert (await notices.of(eva), await notices.of(customer_user)) == (set(), {f"{CHROME}-of-another"})
    # Nor does the token of one of them open another page
    theirs.then[1] = {"type": "websocket.receive", "text": f'{{"type": "auth", "token": "{phone.token}"}}'}
    await main.websocket_orders(theirs.socket)
    assert theirs.heard == ["accept", "close"] and theirs.codes == [4001]

    # They sign in again at once
    again = await session(eva)
    assert await again.is_over() == (False, False)
    line = await db_session.scalar(select(AuditLog).where(AuditLog.action == "user_logout"))
    assert (line.user_id, line.resource_id, line.details) == (eva.id, str(eva.id), {"everywhere": True})


async def test_it_needs_a_session(client):
    assert (await client.post(EVERYWHERE)).status_code == 401


async def test_a_renewal_on_its_way_does_not_survive_it(session, eva, monkeypatch):
    """It had used up the old token already, and the new one was not there to be ended."""
    here, phone = await session(eva), await session(eva)
    create = routes.create_refresh_token

    async def they_press_it_meanwhile(*args, **kwargs):
        monkeypatch.setattr(routes, "create_refresh_token", create)
        assert (await here.ask("POST", EVERYWHERE)).status_code == 200
        return await create(*args, **kwargs)
    monkeypatch.setattr(routes, "create_refresh_token", they_press_it_meanwhile)

    renewed = await phone.renew()

    assert renewed.status_code == 401, renewed.text
    assert not [key async for key in redis_client.scan_iter(match="refresh:*") if await redis_client.get(key) == eva.discord_id]


@pytest.fixture
def without_redis(monkeypatch):
    async def fails(*args):
        raise ConnectionError("Redis is not there")
    monkeypatch.setattr("app.services.accounts.revoke_sessions", fails)


async def test_if_it_cannot_be_done_they_are_told(session, eva, notices, without_redis, test_app, db_session):
    """And nothing says that it is done."""
    here = await session(eva)
    await notices.turn_on(eva, CHROME)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=test_app, raise_app_exceptions=False), base_url="http://localhost") as web:
        answer = await web.post(EVERYWHERE, headers={"Authorization": f"Bearer {here.token}"})

    assert answer.status_code == 500
    await db_session.rollback()  # what was not saved
    await db_session.refresh(eva)
    assert await notices.of(eva) == {CHROME}
    assert await db_session.scalar(select(AuditLog).where(AuditLog.action == "user_logout")) is None


# --------------------------------------------------------------------------------------- the owner, for somebody


@pytest.fixture
async def staff(account, monkeypatch) -> SimpleNamespace:  # noqa: F811
    owner = await account("Olga")
    monkeypatch.setattr(get_settings(), "owner_discord_id", owner.discord_id)
    admin = await account("Boss", role=UserRole.ADMIN, roles=["customer", "admin"], admin_permissions=ALL_PERMISSIONS)
    return SimpleNamespace(owner=owner, admin=admin)


async def test_the_owner_signs_somebody_out_everywhere(staff, session, eva, notices, db_session):
    """Also another admin, who cannot be suspended."""
    for who in (eva, staff.admin):
        theirs = await session(who)
        await notices.turn_on(who, f"{CHROME}-{who.discord_username}")

        done = await (await session(staff.owner)).ask("POST", f"/admin/users/{who.id}/sign-out")

        assert (done.status_code, done.json()) == (200, {"message": f"{who.discord_username} is signed out everywhere"})
        assert await theirs.is_over() == (True, True) and await notices.of(who) == set()
    lines = (await db_session.scalars(select(AuditLog).where(AuditLog.action == "user_logout"))).all()
    assert {(one.user_name, one.resource_name) for one in lines} == {("Olga", "Eva"), ("Olga", "Boss")}


async def test_no_other_admin_does_it(staff, session, eva):
    theirs = await session(eva)

    refused = await (await session(staff.admin)).ask("POST", f"/admin/users/{eva.id}/sign-out")

    assert (refused.status_code, refused.json()["detail"]) == (403, "Only the owner of the website can sign somebody out everywhere")
    assert await theirs.is_over() == (False, False)


async def test_whoever_is_suspended_has_no_session_left(admin_client, session, eva):
    theirs = await session(eva)

    assert (await admin_client.post(f"/admin/users/{eva.id}/ban")).status_code == 200
    assert (await theirs.renew()).status_code == 401
    assert (await admin_client.post(f"/admin/users/{eva.id}/ban", params={"ban": False})).status_code == 200

    assert await theirs.is_over() == (True, True)  # the ban ended, and not what it ended


async def test_they_are_suspended_also_if_their_sessions_could_not_be_ended(admin_client, eva, visitor, without_redis, db_session):  # noqa: F811
    """No request of theirs is answered since then."""
    async def an_admin_does_it():
        assert (await admin_client.post(f"/admin/users/{eva.id}/ban")).status_code == 200
    page = Page(eva.discord_id, an_admin_does_it, CLOSED)

    await main.websocket_orders(page.socket)

    await db_session.refresh(eva)
    assert eva.is_banned and page.codes == [4003]


@pytest.mark.parametrize("is_member", [True, False])
async def test_whoever_is_suspended_reads_why_when_they_sign_in(is_member, eva, sign_in, server, db_session):  # noqa: F811
    """The ban takes them out of the Discord server too: to join it is not what they need."""
    eva.is_banned = True
    await db_session.commit()
    if is_member:
        server(eva.discord_id)

    refused = await sign_in(eva.discord_id)

    assert (refused.status_code, refused.json()["detail"]) == (403, "Your account has been banned. Contact support for details.")


# --------------------------------------------------------------------------------------------- how long it lasts


def _said(token: str) -> dict:
    return jwt.decode(token, options={"verify_signature": False})


async def test_a_session_ends_some_days_after_its_sign_in_however_it_is_used(session, eva):
    assert get_settings().session_max_days == 30
    now = time.time()
    here = await session(eva, signed_in_at=now - 28 * DAY)

    for _ in range(3):
        here.renewal = (await here.renew()).json()["refresh_token"]
        said = _said(here.renewal)
        assert (said["auth_time"], said["exp"]) == (pytest.approx(now - 28 * DAY, abs=1), pytest.approx(now + 2 * DAY, abs=5))
        assert await redis_client.ttl(f"refresh:{said['jti']}") <= 2 * DAY

    new = _said((await session(eva)).renewal)
    assert (new["auth_time"], new["exp"]) == (pytest.approx(now, abs=5), pytest.approx(now + 7 * DAY, abs=5))


async def test_when_it_is_over_they_sign_in_again(session, eva, monkeypatch):
    """Also if the setting is shorter than when they signed in."""
    here = await session(eva, signed_in_at=time.time() - 21 * DAY)
    monkeypatch.setattr(auth.settings, "session_max_days", 20)

    over = await here.renew()

    assert (over.status_code, over.json()["detail"]) == (401, "Your session has ended. Sign in again")
    assert (await here.renew()).status_code == 401


async def test_a_session_of_before_counts_from_its_last_renewal(session, eva):
    """Its token does not say when they signed in."""
    here = await session(eva)
    said = {key: value for key, value in _said(here.renewal).items() if key != "auth_time"} | {"iat": time.time() - 4 * DAY}
    here.renewal = jwt.encode(said, get_settings().secret_key, algorithm="HS256")

    renewed = _said((await here.renew()).json()["refresh_token"])

    assert renewed["auth_time"] == pytest.approx(said["iat"], abs=1)


# --------------------------------------------------------------------------------------------- the token of Discord


@pytest.fixture
def discord(monkeypatch):
    """What it is asked to end. It answers when `answers` says so."""
    ended, answers = [], asyncio.Event()

    class Discord(httpx.AsyncClient):
        async def post(self, url, **sent):
            await answers.wait()
            ended.append((url, sent["data"]["token"], sent["data"]["client_secret"]))
            return SimpleNamespace(status_code=200, text="")
    monkeypatch.setattr(auth.httpx, "AsyncClient", Discord)
    monkeypatch.setattr(auth.settings, "discord_client_id", "77")
    monkeypatch.setattr(auth.settings, "discord_client_secret", "a-secret")

    async def told() -> list:
        answers.set()
        await asyncio.wait_for(asyncio.gather(*auth.on_their_way), timeout=5)
        return ended
    return SimpleNamespace(ended=ended, told=told)


@pytest.mark.parametrize("who, status", [("a member", 200), ("nobody of the server", 403), ("suspended", 403)])
async def test_the_token_of_discord_is_ended_once_it_was_used(who, status, sign_in, server, discord, eva, db_session):  # noqa: F811
    if who != "nobody of the server":
        server(eva.discord_id)
    eva.is_banned = who == "suspended"
    await db_session.commit()

    answer = await sign_in(eva.discord_id)

    assert answer.status_code == status, answer.text
    assert discord.ended == []  # Discord has not answered, and nobody waited for it
    assert [key async for key in redis_client.scan_iter(match="discord_token:*")] == []
    assert await discord.told() == [("https://discord.com/api/v10/oauth2/token/revoke", "of-discord", "a-secret")]


async def test_it_is_ended_also_if_discord_does_not_say_who_they_are(client, discord, monkeypatch):
    async def exchange(*args):
        return {"access_token": "of-discord"}

    async def fails(token):
        raise auth.HTTPException(400, "Failed to get Discord user")
    monkeypatch.setattr(routes, "exchange_discord_code", exchange)
    monkeypatch.setattr(routes, "get_discord_user", fails)
    state = (await client.post("/auth/oauth-state")).json()["state"]

    assert (await client.post("/auth/discord", params={"code": "one", "state": state})).status_code == 400
    assert [token for _, token, _ in await discord.told()] == ["of-discord"]


async def test_signing_in_does_not_fail_if_it_cannot_be_ended(sign_in, server, discord, eva, monkeypatch):  # noqa: F811
    server(eva.discord_id)

    class Out(httpx.AsyncClient):
        async def post(self, url, **sent):
            raise httpx.ConnectError("Discord is out")
    monkeypatch.setattr(auth.httpx, "AsyncClient", Out)

    assert (await sign_in(eva.discord_id)).status_code == 200
    await discord.told()
    assert manager.active_connections == {}
