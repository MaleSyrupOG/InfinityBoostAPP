"""What somebody is told that is done is saved already.

FastAPI ends a dependency with `yield` after the answer is sent, and get_db saves when it ends. A route without a commit of its own said "done"
first: who read it at once did not find it, and if it could not be saved, nobody heard it.

Covers:
- A route that only leaves its change in the session: when the first byte of the answer goes out, anybody else reads it
- If it cannot be saved, the answer is an error and not "done"
- What is refused saves nothing, as before
- It is so in every route of the API, also in the ones that are written from now on
"""

from __future__ import annotations

import asyncio

import httpx
import pytest
import pytest_asyncio
from fastapi.routing import APIRoute
from sqlalchemy import delete, func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import get_settings
from app.models.audit import AuditLog
from app.models.booster_character import BoosterCharacter

pytestmark = pytest.mark.asyncio(loop_scope="session")

WHO = "900000000000777001"
THEIRS = {"discord_id": WHO, "character_name": "Saved", "character_realm": "Draenor", "region": "eu", "faction": "horde"}


class Slow(AsyncSession):
    """A database that takes a moment to save: without it, who is first is a matter of luck."""
    async def commit(self):
        await asyncio.sleep(0.2)
        await super().commit()


class Broken(AsyncSession):
    async def commit(self):
        raise OperationalError("COMMIT", {}, Exception("the connection was lost"))


@pytest_asyncio.fixture(loop_scope="session")
async def bot(session_factory, db_engine, admin_user, monkeypatch):
    """The bot against the app with its own get_db. `bot.read` has what another session read when each answer began to go out."""
    from app.main import app
    monkeypatch.setattr("app.database.async_session", async_sessionmaker(db_engine, class_=Slow, expire_on_commit=False))
    read = []
    async with session_factory() as other:
        lines = set(await other.scalars(select(AuditLog.id)))

    async def count() -> int:
        async with session_factory() as other:
            return await other.scalar(select(func.count()).select_from(BoosterCharacter).where(BoosterCharacter.discord_id == WHO))

    async def looking(scope, receive, send):
        async def look(message):
            if message["type"] == "http.response.start":
                read.append(await count())
            await send(message)
        await app(scope, receive, look)

    transport = httpx.ASGITransport(app=looking, raise_app_exceptions=False)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://localhost", headers={"X-Bot-Key": get_settings().bot_api_key},
        params={"admin_discord_id": admin_user.discord_id},
    ) as client:
        client.read = read
        yield client
    async with session_factory() as other:
        await other.execute(delete(BoosterCharacter).where(BoosterCharacter.discord_id == WHO))
        await other.execute(delete(AuditLog).where(AuditLog.id.not_in(lines)))
        await other.commit()


async def test_what_is_answered_is_saved(bot):
    done = await bot.post("/bot/characters/verify", json=THEIRS)
    assert (done.status_code, bot.read) == (200, [1]), done.text

    gone = await bot.delete(f"/bot/characters/{WHO}")
    assert (gone.status_code, bot.read) == (200, [1, 0]), gone.text


async def test_what_cannot_be_saved_is_not_done(bot, db_engine, monkeypatch):
    monkeypatch.setattr("app.database.async_session", async_sessionmaker(db_engine, class_=Broken, expire_on_commit=False))

    said = await bot.post("/bot/characters/verify", json=THEIRS)

    assert (said.status_code, bot.read) == (500, [0]), said.text
    assert "connection" not in said.text  # and not why


async def test_what_is_refused_saves_nothing(bot):
    await bot.post("/bot/characters/verify", json=THEIRS)
    refused = await bot.post("/bot/characters/verify", json={**THEIRS, "character_name": "Another"})
    assert (refused.status_code, bot.read) == (409, [1, 1]), refused.text
    assert (await bot.get(f"/bot/characters/{WHO}")).json()["character_name"] == "Saved"


async def test_it_is_so_in_every_route():
    from app.database import saved_before_the_answer
    from app.main import app
    routes = [route for route in app.routes if isinstance(route, APIRoute)]
    assert len(routes) > 300
    assert [route.path for route in routes if (saved_before_the_answer, "function") not in [
        (one.call, one.scope) for one in route.dependant.dependencies]] == []
