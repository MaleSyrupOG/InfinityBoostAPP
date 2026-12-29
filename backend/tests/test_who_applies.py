"""An application to be a booster or an advertiser is of whoever sends it: on the web, of the account that is signed in.

Covers:
- Without a session, or with a suspended account, there is no application. The one of the bot says who applies, as before
- The Discord ID and the name are the ones of the account, whatever comes in the body, and so is who gets the role
- Whoever left the server is told to join it. If Discord does not say it, the application goes on
"""

from __future__ import annotations

from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select

from app.models.advertiser_application import AdvertiserApplication
from app.models.booster_application import BoosterApplication
from app.models.user import User
from app.services import auth
from tests.test_application_reviews import SENT, WHO, kind  # noqa: F401  a fixture
from tests.test_friend_reward import account, web  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

MODELS = {"booster": BoosterApplication, "advertiser": AdvertiserApplication}
SOMEBODY_ELSE = {"discord_id": "900000000000100077", "discord_username": "Somebody else"}
CHARACTER = {name: WHO[name] for name in ("character_name", "character_realm", "region")}


@pytest.fixture
def body(kind):  # noqa: F811
    return {**CHARACTER, **SENT[kind]}


async def _applications(db_session, kind: str) -> list[tuple[str, str]]:  # noqa: F811
    rows = await db_session.scalars(select(MODELS[kind]))
    return [(one.discord_id, one.discord_username) for one in rows]


@pytest.fixture
def server(monkeypatch):
    """The copy has a server, and Discord answers this when it is asked for a member."""
    asked = []

    def answers(status: int | None):
        class Discord(httpx.AsyncClient):
            async def get(self, url, **kwargs):
                asked.append(url)
                if status is None:
                    raise httpx.ConnectError("out")
                return SimpleNamespace(status_code=status)
        monkeypatch.setattr(auth.settings, "discord_bot_token", "a-token")
        monkeypatch.setattr(auth.settings, "discord_guild_id", "77")
        monkeypatch.setattr(auth.httpx, "AsyncClient", Discord)
        return asked
    return answers


async def test_nobody_applies_without_a_session(kind, body, client, db_session):  # noqa: F811
    refused = await client.post(f"/{kind}-applications", json={**body, **SOMEBODY_ELSE})

    assert refused.status_code == 401, refused.text
    assert await _applications(db_session, kind) == []


async def test_a_suspended_account_does_not_apply(kind, body, web, account, db_session):  # noqa: F811
    refused = await web(await account("Ana", is_banned=True), "POST", f"/{kind}-applications", json=body)

    assert (refused.status_code, refused.json()["detail"]) == (403, "Your account has been suspended")
    assert await _applications(db_session, kind) == []


@pytest.mark.parametrize("sent", [{}, SOMEBODY_ELSE, {"discord_id": "no ID", "discord_username": None}], ids=["nothing", "somebody else", "nonsense"])
async def test_it_is_of_the_account_that_sends_it(sent, kind, body, web, account, admin_client, db_session):  # noqa: F811
    """The pages still send the two, and so could anybody with the ones of another person, who got the role with a yes."""
    ana = await account("Ana")

    made = await web(ana, "POST", f"/{kind}-applications", json={**body, **sent})

    assert made.status_code == 200, made.text
    assert (made.json()["discord_id"], made.json()["discord_username"]) == (ana.discord_id, "Ana")
    assert await _applications(db_session, kind) == [(ana.discord_id, "Ana")]

    yes = await admin_client.patch(f"/admin/{kind}-applications/{made.json()['id']}/review", json={"approved": True})
    assert yes.status_code == 200, yes.text
    with_the_role = await db_session.scalars(select(User).where(User.discord_id.in_([ana.discord_id, SOMEBODY_ELSE["discord_id"]])))
    assert [(one.discord_id, kind in one.roles) for one in with_the_role] == [(ana.discord_id, True)]


async def test_one_at_a_time_is_of_the_account_too(kind, body, web, account):  # noqa: F811
    ana, bea = await account("Ana"), await account("Bea")
    assert (await web(ana, "POST", f"/{kind}-applications", json=body)).status_code == 200

    again = await web(ana, "POST", f"/{kind}-applications", json={**body, "discord_id": bea.discord_id})
    of_bea = await web(bea, "POST", f"/{kind}-applications", json={**body, "discord_id": ana.discord_id})

    assert (again.status_code, again.json()["detail"]) == (400, "You already have a pending application. Please wait for review.")
    assert of_bea.status_code == 200, of_bea.text


async def test_whoever_has_the_role_is_the_account_too(kind, body, web, account):  # noqa: F811
    has_it = await account("Ana", roles=["customer", kind])

    refused = await web(has_it, "POST", f"/{kind}-applications", json={**body, **SOMEBODY_ELSE})

    assert refused.status_code == 400 and refused.json()["detail"].startswith("You are already a")


async def test_whoever_left_the_server_is_told_to_join_it(kind, body, web, account, server, db_session):  # noqa: F811
    ana, asked = await account("Ana"), server(404)

    refused = await web(ana, "POST", f"/{kind}-applications", json=body)

    assert (refused.status_code, refused.json()["detail"]) == (400, (
        "You must be a member of our Discord server to apply: the staff answers you there. Join it, and then send your application"
    ))
    assert asked == [f"{auth.DISCORD_API_URL}/guilds/77/members/{ana.discord_id}"]
    assert await _applications(db_session, kind) == []


@pytest.mark.parametrize("status", [200, 500, None], ids=["a member", "Discord fails", "Discord is out"])
async def test_the_others_apply(status, kind, body, web, account, server):  # noqa: F811
    server(status)

    assert (await web(await account("Ana"), "POST", f"/{kind}-applications", json=body)).status_code == 200


async def test_the_customer_of_an_advertiser_reads_the_reason_of_before(server):
    server(404)

    with pytest.raises(auth.HTTPException) as refused:
        await auth.refuse_outside_the_server("900000000000100077")

    assert refused.value.detail.startswith("The customer must be a member of our Discord server, where their payment ticket opens.")


async def test_in_discord_the_bot_says_who_applies(kind, body, bot_client, server):  # noqa: F811
    asked = server(404)

    made = await bot_client.post(f"/bot/{kind}-applications", json={**body, **SOMEBODY_ELSE})
    nobody = await bot_client.post(f"/bot/{kind}-applications", json=body)

    assert (made.status_code, made.json()["discord_username"], asked) == (200, "Somebody else", [])
    assert nobody.status_code == 422
