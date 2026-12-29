"""The requests per minute of a partner, which an admin writes in Partners, are the ones that its key can make.

Covers:
- Every route of a partner counts, and the one that is too many says how long to wait and does nothing
- Each partner has its own, wherever it asks from, and a change in Partners counts at once
- The limit of the web for each address neither lowers it nor is used up by it
- What is not known to be of a partner is still counted by address, like any other page, and no partner waits for it
- An address over its limit is refused before the API reads its body or looks for its key, unless it comes with a key that was good
- A key that is good has the limit of an address for what does not get to its route, and one that is revoked is the one of nobody
"""

from __future__ import annotations

import asyncio
import hashlib
import inspect
import uuid
from types import SimpleNamespace

import pytest
from fastapi.routing import APIRoute
from sqlalchemy import func, select

from app import main
from app.main import app
from app.middleware import BoundedRateLimiter, rate_limit_partner
from app.models.order import Order
from app.models.partner import ApiPartner
from app.routers.partner import know_the_keys

pytestmark = pytest.mark.asyncio(loop_scope="session")

SCOPES = ["catalog:read", "orders:create", "orders:read"]
NOTHING = str(uuid.uuid4())
OF_A_PARTNER = [
    (method, route.path) for route in app.routes if isinstance(route, APIRoute) and route.path.startswith("/partner/")
    for method in sorted(route.methods)
]


@pytest.fixture
def partner(db_session):
    """A partner with a key of its own. Its name is the key."""
    async def add(name: str, per_minute: int, permissions=SCOPES) -> ApiPartner:
        saved = ApiPartner(
            name=name, api_key_hash=hashlib.sha256(name.encode()).hexdigest(), permissions=permissions,
            rate_limit_per_minute=per_minute,
        )
        db_session.add(saved)
        await db_session.commit()
        return saved
    return add


@pytest.fixture
def ask(client):
    async def send(key: str, path: str = "/partner/catalog", method: str = "GET", address: str = "203.0.113.7", **kwargs):
        headers = {"X-Partner-Key": key, "X-Forwarded-For": address, "Content-Type": "application/json"}
        return await client.request(method, path, headers=headers, **kwargs)
    return send


@pytest.fixture
def clock(monkeypatch):
    """The clock of the limits. It moves only when a test says it."""
    now = [1000.0]
    monkeypatch.setattr("app.middleware.time", SimpleNamespace(monotonic=lambda: now[0]))

    def pass_by(seconds: float) -> None:
        now[0] += seconds
    return pass_by


@pytest.mark.parametrize("method, path", OF_A_PARTNER, ids=lambda value: value)
async def test_every_route_of_a_partner_counts(method, path, partner, ask):
    await partner("Guild", 2)
    path = path.replace("{order_id}", NOTHING).replace("{service_id}", NOTHING)

    answers = [(await ask("Guild", path, method)).status_code for _ in range(3)]

    assert answers[2] == 429 and 429 not in answers[:2]
    assert (await ask("Guild")).status_code == 429  # all of them together


async def test_there_is_a_route_to_count():
    assert len(OF_A_PARTNER) >= 4


async def test_the_answer_says_how_long_to_wait(partner, ask, clock):
    await partner("Guild", 2)
    await ask("Guild")
    clock(20)
    await ask("Guild")

    refused = await ask("Guild")

    assert (refused.status_code, refused.headers["Retry-After"]) == (429, "40")  # when the first one is a minute old
    assert refused.json()["detail"] == "Too many requests: this key can make 2 a minute. Try again in 40 seconds"
    assert refused.json()["error"]["type"] == "rate_limited"
    clock(39)
    assert (await ask("Guild")).headers["Retry-After"] == "1"
    clock(1)
    assert [(await ask("Guild")).status_code for _ in range(2)] == [200, 429]


async def test_the_order_that_is_too_many_is_not_made(partner, ask, db_session, customer_user, test_service):
    """Each one opens a ticket in Discord."""
    guild = await partner("Guild", 2)
    order = {
        "service_id": str(test_service.id), "customer_discord_id": customer_user.discord_id, "character_name": "Thrall",
        "character_realm": "Draenor", "faction": "horde",
    }

    answers = [(await ask("Guild", "/partner/orders", "POST", json=order)).status_code for _ in range(4)]

    assert answers == [201, 201, 429, 429]
    assert await db_session.scalar(select(func.count(Order.id)).where(Order.partner_id == guild.id)) == 2


async def test_each_partner_has_its_own_wherever_it_asks_from(partner, ask):
    await partner("Guild", 1)
    await partner("Another guild", 1)

    assert (await ask("Guild", address="203.0.113.7")).status_code == 200
    assert (await ask("Guild", address="198.51.100.9")).status_code == 429  # the same one, from another server
    assert (await ask("Another guild", address="203.0.113.7")).status_code == 200  # another one, from the same server


async def test_a_change_counts_at_once(partner, ask, admin_client, clock):
    guild = await partner("Guild", 3)
    for _ in range(3):
        assert (await ask("Guild")).status_code == 200
        clock(10)

    async def set_to(per_minute: int) -> int:
        saved = await admin_client.put(f"/admin/partners/{guild.id}", json={"rate_limit_per_minute": per_minute})
        assert saved.status_code == 200, saved.text
        return (await ask("Guild")).status_code

    assert await set_to(4) == 200
    assert await set_to(1) == 429
    # With one a minute, all of them have to be older than that: not only the first one, as with four
    assert (await ask("Guild")).headers["Retry-After"] == "60"


async def test_the_limit_of_the_web_for_an_address_is_not_the_one_of_a_partner(partner, ask):
    """A partner asks for all its customers from one server. It got less than what Partners says, or left the others without."""
    limiter = BoundedRateLimiter.get_instance()
    await partner("Guild", limiter.requests_per_minute + 5)

    answers = {(await ask("Guild", f"/partner/orders/{NOTHING}")).status_code for _ in range(limiter.requests_per_minute + 5)}

    assert answers == {404}
    assert (await ask("Guild")).status_code == 429
    assert (await ask("", "/services", address="203.0.113.7")).status_code == 200


async def test_a_key_of_nobody_is_counted_by_address(partner, ask):
    guild = await partner("Guild", 5)
    assert (await ask("Guild")).status_code == 200
    most = BoundedRateLimiter.get_instance().requests_per_minute

    answers = [(await ask(f"key {n}")).status_code for n in range(most + 1)]

    assert set(answers[:-1]) == {401} and answers[-1] == 429
    assert (await ask("One more", address="198.51.100.9")).status_code == 401
    # Somebody else can share the address of a partner, or keep an old key of it: the good one does not wait for them
    assert (await ask("Guild")).status_code == 200
    assert list(rate_limit_partner._hits) == [str(guild.id)]  # nothing is kept of a key that is of nobody


@pytest.fixture
def below(monkeypatch) -> list[str]:
    """What gets past the limit of each address: the API works for it, whatever it answers."""
    limiter, got_there = BoundedRateLimiter.get_instance(), []
    inside = limiter.app

    async def count(scope, receive, send):
        got_there.append(scope["path"])
        await inside(scope, receive, send)
    monkeypatch.setattr(limiter, "app", count)
    return got_there


@pytest.mark.parametrize("key", ["", "Guild"], ids=["without a key", "with a key that nobody has used"])
@pytest.mark.parametrize("answer, method, path, sent", [
    (422, "POST", "/partner/orders", {"content": "{"}),
    (422, "GET", "/partner/catalog?note=%00", {}),
    (404, "GET", "/partner/nothing", {}),
    (405, "DELETE", "/partner/catalog", {}),
], ids=["broken JSON", "a character that cannot be saved", "a page that is not there", "another method"])
async def test_what_is_answered_before_its_key_is_looked_for_is_counted_by_address(
    answer, method, path, sent, key, partner, ask, monkeypatch,
):
    monkeypatch.setattr(BoundedRateLimiter.get_instance(), "requests_per_minute", 3)
    await partner("Guild", 5)
    await partner("Another guild", 5)
    assert (await ask("Another guild")).status_code == 200

    answers = [await ask(key, path, method, **sent) for _ in range(4)]

    assert [one.status_code for one in answers] == [answer] * 3 + [429]
    assert answers[-1].headers["Retry-After"] and answers[-1].json()["error"]["type"] == "rate_limited"
    assert (await ask("", "/services")).status_code == 429  # with the other pages that this address asks for
    assert (await ask("Another guild")).status_code == 200


@pytest.mark.parametrize("key, sent", [
    ("Of nobody", {}), ("", {}), ("Of nobody", {"content": "{"}), ("", {"content": "{"}),
], ids=["a wrong key", "no key", "a wrong key and broken JSON", "no key and broken JSON"])
async def test_over_its_limit_an_address_gets_no_further(key, sent, partner, ask, below, monkeypatch):
    """Its body was read and its key was looked for in the database, every time, and only then it was refused."""
    monkeypatch.setattr(BoundedRateLimiter.get_instance(), "requests_per_minute", 2)
    await partner("Guild", 5)
    assert (await ask("Guild")).status_code == 200
    for _ in range(2):
        assert (await ask(key, "/partner/orders", "POST", **sent)).status_code in (401, 422)
    below.clear()

    refused = [(await ask(key, "/partner/orders", "POST", **sent)).status_code for _ in range(5)]

    assert (refused, below) == ([429] * 5, [])
    assert (await ask("Guild")).status_code == 200  # a partner whose server has the same address


async def test_many_at_once_are_counted_when_they_come(ask, below, monkeypatch):
    """Counted when each one was answered, all of them got in: none had been answered yet."""
    monkeypatch.setattr(BoundedRateLimiter.get_instance(), "requests_per_minute", 3)

    answers = await asyncio.gather(*(ask("") for _ in range(10)))

    assert sorted(one.status_code for one in answers) == [401] * 3 + [429] * 7 and len(below) == 3


async def test_the_first_time_that_a_key_is_used_is_not_counted_by_address(partner, ask, monkeypatch):
    """The API does not know yet that it is good: it is told when the request gets to its route."""
    limiter = BoundedRateLimiter.get_instance()
    monkeypatch.setattr(limiter, "requests_per_minute", 1)
    await partner("Guild", 5)

    assert (await ask("Guild")).status_code == 200

    assert (await ask("", "/services")).status_code == 200


async def test_a_partner_that_was_just_made_gets_in_too(ask, admin_client, monkeypatch):
    """It has never used its key, and somebody with its address can be over the limit already."""
    monkeypatch.setattr(BoundedRateLimiter.get_instance(), "requests_per_minute", 1)
    made = await admin_client.post("/admin/partners", json={"name": "New guild", "permissions": SCOPES})
    assert [(await ask("Of nobody")).status_code for _ in range(2)] == [401, 429]

    assert (await ask(made.json()["api_key"])).status_code == 200


@pytest.mark.parametrize("path, method, sent, answer", [
    ("/partner/orders", "POST", {"content": "{"}, 422), ("/partner/nothing", "GET", {}, 404),
], ids=["broken JSON", "a page that is not there"])
async def test_what_a_good_key_sends_and_its_route_does_not_count_has_a_limit_too(
    path, method, sent, answer, partner, ask, below, monkeypatch,
):
    """Its own number did not count it, and over the limit of its address nothing else did."""
    monkeypatch.setattr(BoundedRateLimiter.get_instance(), "requests_per_minute", 3)
    for name in ("Guild", "Another guild"):
        await partner(name, 5)
        assert (await ask(name)).status_code == 200
    assert [(await ask("Of nobody")).status_code for _ in range(4)] == [401] * 3 + [429]
    below.clear()

    answers = [await ask("Guild", path, method, **sent) for _ in range(6)]

    assert [one.status_code for one in answers] == [answer] * 3 + [429] * 3 and len(below) == 3
    assert answers[-1].headers["Retry-After"] and answers[-1].json()["error"]["type"] == "rate_limited"
    assert (await ask("Guild", address="198.51.100.9")).status_code == 429  # the key, wherever it comes from
    assert (await ask("Another guild")).status_code == 200  # and no other one


async def test_what_its_route_counts_has_only_the_number_of_the_partner(partner, ask, monkeypatch):
    monkeypatch.setattr(BoundedRateLimiter.get_instance(), "requests_per_minute", 2)
    await partner("Guild", 5)

    assert [(await ask("Guild")).status_code for _ in range(7)] == [200] * 5 + [429] * 2


async def test_a_restart_leaves_no_partner_out(partner, ask, below, db_session, monkeypatch):
    """Somebody with its address can be over the limit before its first request: the API knows the keys since it starts."""
    monkeypatch.setattr(BoundedRateLimiter.get_instance(), "requests_per_minute", 1)
    await partner("Guild", 5)
    (await partner("Revoked", 5)).is_active = False
    await db_session.commit()

    await know_the_keys(db_session)

    assert [(await ask("Of nobody")).status_code for _ in range(2)] == [401, 429]
    below.clear()
    assert ((await ask("Guild")).status_code, (await ask("Revoked")).status_code, len(below)) == (200, 429, 1)


async def test_the_keys_are_known_when_the_api_starts():
    assert inspect.getsource(main.lifespan).count("await know_the_keys(") == 1


async def test_a_key_that_was_revoked_is_the_one_of_nobody(partner, ask, admin_client, below, monkeypatch):
    monkeypatch.setattr(BoundedRateLimiter.get_instance(), "requests_per_minute", 2)
    guild = await partner("Guild", 5)
    assert (await ask("Guild")).status_code == 200
    assert (await admin_client.delete(f"/admin/partners/{guild.id}")).status_code == 200
    below.clear()

    answers = [(await ask("Guild")).status_code for _ in range(4)]

    assert answers == [401, 401, 429, 429] and len(below) == 2
    assert (await ask("", "/services")).status_code == 429


@pytest.mark.parametrize("path, method, sent", [
    ("/partner/catalog", "GET", {}), ("/partner/orders", "POST", {"content": "{"}), ("/partner/nothing", "GET", {}),
], ids=["a page", "broken JSON", "a page that is not there"])
async def test_a_key_that_was_revoked_does_not_get_past_the_limit_of_its_address(
    path, method, sent, partner, ask, admin_client, below, monkeypatch,
):
    """It did for whatever is answered before its key is looked for, which is what finds out that it is revoked."""
    monkeypatch.setattr(BoundedRateLimiter.get_instance(), "requests_per_minute", 1)
    guild = await partner("Guild", 5)
    assert (await ask("Guild")).status_code == 200
    assert [(await ask("Of nobody")).status_code for _ in range(2)] == [401, 429]
    assert (await admin_client.delete(f"/admin/partners/{guild.id}")).status_code == 200
    below.clear()

    assert [(await ask("Guild", path, method, **sent)).status_code for _ in range(3)] == [429] * 3 and below == []


async def test_a_key_that_was_revoked_somewhere_else_gets_in_once(partner, ask, below, db_session, monkeypatch):
    """In the database, or in another copy of the API: its route finds out."""
    monkeypatch.setattr(BoundedRateLimiter.get_instance(), "requests_per_minute", 1)
    guild = await partner("Guild", 5)
    assert (await ask("Guild")).status_code == 200
    assert [(await ask("Of nobody")).status_code for _ in range(2)] == [401, 429]
    guild.is_active = False
    await db_session.commit()
    below.clear()

    assert [(await ask("Guild")).status_code for _ in range(3)] == [401, 429, 429] and len(below) == 1


async def test_a_partner_without_the_permission_counts_too(partner, ask):
    await partner("Guild", 2, permissions=[])

    assert [(await ask("Guild")).status_code for _ in range(3)] == [403, 403, 429]
