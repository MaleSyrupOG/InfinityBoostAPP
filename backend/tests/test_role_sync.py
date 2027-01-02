"""The roles of the Discord server are only applied from the whole list of its members."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from functools import partial

import httpx
import pytest

from app import database, main
from app.config import get_settings
from app.models.user import User
from app.services import auth

pytestmark = pytest.mark.asyncio(loop_scope="session")

BOOSTERS = "50"


def _member(discord_id: str, *roles: str) -> dict:
    return {"user": {"id": discord_id, "username": f"user-{discord_id}", "avatar": None}, "roles": list(roles)}


FIRST_PAGE = [_member(str(10**17 + n)) for n in range(1000)]  # a full one: Discord has more


@pytest.fixture
def one_pass(db_session, monkeypatch):
    """Run the task until it goes to sleep for its next pass. `discord` is what each page of members answers."""
    monkeypatch.setattr(get_settings(), "discord_bot_token", "token")
    monkeypatch.setattr(get_settings(), "discord_guild_id", "1")
    monkeypatch.setattr(auth.settings, "booster_role_id", BOOSTERS)

    @asynccontextmanager
    async def session():
        yield db_session

    monkeypatch.setattr(database, "async_session", session)
    real_sleep = asyncio.sleep

    async def sleep(seconds, *args):
        if seconds == 300:
            raise asyncio.CancelledError
        await real_sleep(0)

    async def run(*discord) -> list[str]:
        asked, answers = [], iter(discord)

        def answer(request):
            asked.append(request.url.params["after"])
            page = next(answers)
            if isinstance(page, Exception):
                raise page
            return page

        with monkeypatch.context() as patch:
            patch.setattr(main.httpx, "AsyncClient", partial(httpx.AsyncClient, transport=httpx.MockTransport(answer)))
            patch.setattr(main.asyncio, "sleep", sleep)
            with pytest.raises(asyncio.CancelledError):
                await main.discord_role_sync_task()
        return asked
    return run


async def _roles(db_session, user) -> list[str]:
    return (await db_session.get(User, user.id, populate_existing=True)).roles


@pytest.mark.parametrize("failure", [
    httpx.Response(500), httpx.Response(429, json={"retry_after": 1}), httpx.ReadTimeout("too slow"),
], ids=["an error", "too many requests", "no answer"])
async def test_nobody_loses_their_roles_when_a_page_fails(failure, one_pass, db_session, booster_user, booster2_user):
    asked = await one_pass(httpx.Response(200, json=FIRST_PAGE), failure)

    assert asked == ["0", FIRST_PAGE[-1]["user"]["id"]]
    for user in (booster_user, booster2_user):
        assert "booster" in await _roles(db_session, user)


async def test_the_whole_list_is_applied(one_pass, db_session, booster_user, booster2_user):
    second_page = [_member(booster_user.discord_id, BOOSTERS), _member(booster2_user.discord_id)]

    await one_pass(httpx.Response(200, json=FIRST_PAGE), httpx.Response(200, json=second_page))

    assert "booster" in await _roles(db_session, booster_user)
    assert "booster" not in await _roles(db_session, booster2_user)  # they lost it in Discord


async def test_a_list_that_fills_its_last_page_is_whole(one_pass, db_session, booster_user):
    page = [*FIRST_PAGE[1:], _member(booster_user.discord_id, BOOSTERS)]

    asked = await one_pass(httpx.Response(200, json=page), httpx.Response(200, json=[]))

    assert len(asked) == 2 and "booster" in await _roles(db_session, booster_user)
