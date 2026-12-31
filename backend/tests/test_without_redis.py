"""Redis has the sessions. While it does not answer nobody can be let in, and the API says so instead of failing."""

from __future__ import annotations

import asyncio
import time

import pytest
from redis.exceptions import BusyLoadingError, ConnectionError, ResponseError, TimeoutError

from app import redis as our_redis
from app.config import get_settings

pytestmark = pytest.mark.asyncio(loop_scope="session")

SAYS = "We cannot check who is signed in right now. Nothing is lost: try again in a minute"


@pytest.fixture(autouse=True)
def nothing_left_in_it():
    """It gives the methods of the client of now. A test that puts one of them in it by its name, and takes it out with setattr, leaves the one of
    the client of then: use setitem(vars(redis_client), ...)."""
    assert vars(our_redis.redis_client).keys() == {"_client"}


@pytest.fixture
async def no_redis(monkeypatch):
    """The real client, with an address where nobody answers."""
    monkeypatch.setattr(get_settings(), "redis_url", "redis://127.0.0.1:1/0")
    client = our_redis._create_client()
    monkeypatch.setattr(our_redis.redis_client, "_client", client)
    yield
    await client.aclose()


@pytest.fixture
async def silent_redis(monkeypatch):
    """One that takes what it is asked and never answers, as when it is stuck with its disk. It gives what it was asked."""
    asked = []

    async def takes(reader, writer):
        while came := await reader.read(4096):
            asked.append(came)
            writer.write(b"+OK\r\n" * came.count(b"SETINFO"))  # what the client says of itself when it comes in
        writer.close()

    server = await asyncio.start_server(takes, "127.0.0.1", 0)
    monkeypatch.setattr(get_settings(), "redis_url", f"redis://127.0.0.1:{server.sockets[0].getsockname()[1]}/0")
    client = our_redis._create_client()
    monkeypatch.setattr(our_redis.redis_client, "_client", client)
    yield asked
    await client.aclose()
    server.close()


async def test_nobody_waits_long_for_one_that_never_answers(silent_redis, customer_client):
    start = time.monotonic()
    answer = await customer_client.get("/auth/me")

    assert (answer.status_code, answer.json()["detail"]) == (503, SAYS)
    assert time.monotonic() - start < 5


async def test_what_it_did_not_answer_is_not_asked_again(silent_redis):
    """It could have done it: the second time it would find nothing, and somebody with a good session would be told that theirs ended."""
    with pytest.raises(TimeoutError):
        await our_redis.redis_client.getdel("refresh:somebody")

    assert b"".join(silent_redis).count(b"GETDEL") == 1


async def test_a_page_with_a_session_says_that_it_has_to_wait(no_redis, customer_client):
    start = time.monotonic()
    answer = await customer_client.get("/auth/me")

    assert answer.status_code == 503, answer.text
    assert answer.json() == {"error": {"type": "service_unavailable", "message": SAYS}, "detail": SAYS}
    assert answer.headers["Retry-After"] == "60"
    assert time.monotonic() - start < 3  # and says it soon


@pytest.mark.parametrize("path, body", [("/auth/oauth-state", None), ("/auth/logout", {})], ids=["to sign in", "to sign out"])
async def test_so_does_whoever_comes_or_goes(path, body, no_redis, customer_client):
    answer = await customer_client.post(path, json=body)

    assert (answer.status_code, answer.json()["detail"]) == (503, SAYS)


@pytest.mark.parametrize("path", ["/services", "/games", "/services/categories"])
async def test_what_needs_no_session_goes_on(path, no_redis, client):
    """The catalogue is only kept there to be faster."""
    answer = await client.get(path)

    assert answer.status_code == 200, answer.text


@pytest.mark.parametrize("error, status", [
    (TimeoutError("slow"), 503), (BusyLoadingError("LOADING"), 503), (ConnectionError("gone"), 503), (ResponseError("WRONGTYPE"), 500),
], ids=["it takes too long", "it is starting", "it went away", "a fault of ours"])
async def test_only_a_redis_that_does_not_answer_is_said_so(error, status, monkeypatch, test_app, customer_token):
    import httpx

    async def fails(*_):
        raise error
    monkeypatch.setattr(our_redis.redis_client, "_client", type("Redis", (), {"mget": staticmethod(fails)})())

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=test_app, raise_app_exceptions=False), base_url="http://localhost",
    ) as client:
        answer = await client.get("/auth/me", headers={"Authorization": f"Bearer {customer_token}"})

    assert answer.status_code == status
