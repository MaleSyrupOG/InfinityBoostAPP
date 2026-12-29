"""What /health answers: to anybody, whether the API works. With ?detail=true, to an admin, how each part of it is."""

from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app import main
from app.models.user import UserRole
from tests.test_friend_reward import account, web  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

BOSS = {"role": UserRole.ADMIN, "roles": ["customer", "admin"]}


@pytest.fixture(autouse=True)
async def parts(db_session, monkeypatch) -> dict:
    """The database of the tests, which the route opens by itself, and a bot that answers."""
    connection = await db_session.connection()
    monkeypatch.setattr("app.database.async_session", lambda: AsyncSession(bind=connection, expire_on_commit=False))
    bot = {"answers": True}

    async def check_bot():
        return bot["answers"], "reachable" if bot["answers"] else "unreachable"
    monkeypatch.setattr(main, "_check_bot", check_bot)
    return bot


@pytest.mark.parametrize("answers", [True, False])
@pytest.mark.parametrize("who", [BOSS, {**BOSS, "role": UserRole.ADVERTISER, "roles": ["customer", "advertiser", "admin"]}],
                         ids=["an admin", "an admin who also sells"])
async def test_an_admin_reads_how_each_part_is(who, answers, parts, web, account):  # noqa: F811
    parts["answers"] = answers

    answer = await web(await account("Boss", **who), "GET", "/health?detail=true")

    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert isinstance(body.pop("uptime"), int)
    assert body == {
        "status": "healthy" if answers else "degraded", "db": "connected", "bot": "reachable" if answers else "unreachable",
    }


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer nothing"}], ids=["without a session", "with a wrong one"])
async def test_nobody_else_reads_it(headers, client):
    answer = await client.get("/health?detail=true", headers=headers)

    assert answer.status_code == 401 and set(answer.json()) == {"detail"}


@pytest.mark.parametrize("who", [{}, {**BOSS, "is_banned": True}], ids=["a customer", "a suspended admin"])
async def test_an_account_that_is_no_admin_does_not_either(who, web, account):  # noqa: F811
    answer = await web(await account("Curious", **who), "GET", "/health?detail=true")

    assert (answer.status_code, answer.json()) == (403, {"detail": "Admin access required"})


async def test_anybody_reads_if_it_works(client):
    answer = await client.get("/health")

    assert (answer.status_code, answer.json()) == (200, {"status": "healthy"})
