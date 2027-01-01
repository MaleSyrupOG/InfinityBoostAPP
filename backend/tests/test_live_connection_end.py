"""How a live connection starts and ends (/ws/orders). It counts for its address from the moment that it opens, and its page is told once it
is in. In the end nothing of it is left and nobody reads an error in the log, whether its page went before it said who it is, after that,
or while the server sent to it.

Starlette does not say WebSocketDisconnect once a send has found that the page is not there, or once the server closed it: it raises a
RuntimeError. The WebSocket here is the one of Starlette, over a page that is played.

And whose it is can change while it is open: the page of somebody who is suspended, deleted or signed out is closed, without waiting for it,
and the one of somebody with other roles hears what is theirs from then on.
"""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from contextlib import asynccontextmanager

import pytest
import uvicorn
import websockets
from sqlalchemy import update
from starlette.websockets import WebSocket

from app import database, main, websocket
from app.models.user import User, UserRole
from app.redis import redis_client
from app.services import auth
from app.websocket import ConnectionManager, manager
from tests.conftest import make_token

pytestmark = pytest.mark.asyncio(loop_scope="session")

HEARTBEAT = {"type": "websocket.receive", "text": '{"type": "pong"}'}
CLOSED = {"type": "websocket.disconnect", "code": 1001}


class Page:
    """A page that says who it is and then does what `then` says, in order: a message for the server, or something that happens first."""

    def __init__(self, discord_id: str | None, *then, peer: str = "10.9.9.9", headers: tuple = (), is_asleep: bool = False):
        said = [{"type": "websocket.receive", "text": f'{{"type": "auth", "token": "{make_token(discord_id)}"}}'}] if discord_id else []
        self.then, self.is_there, self.codes, self.heard = [{"type": "websocket.connect"}, *said, *then], True, [], []
        self.answers = asyncio.Event()  # one that sleeps does not say that it has closed
        if not is_asleep:
            self.answers.set()
        self.socket = WebSocket({"type": "websocket", "client": (peer, 1), "headers": [*headers]}, self._says, self._hears)

    async def _says(self) -> dict:
        while callable(self.then[0]):
            await self.then.pop(0)()
        await asyncio.sleep(0)  # what the server was closing goes on meanwhile
        return self.then.pop(0)

    async def _hears(self, message: dict) -> None:
        self.heard.append(json.loads(message["text"]) if "text" in message else message["type"].removeprefix("websocket."))
        if message["type"] == "websocket.close":
            self.codes.append(message["code"])
            await self.answers.wait()
        if not self.is_there:
            raise OSError("gone")  # what uvicorn says of a page that closed


@asynccontextmanager
async def _a_real_server(**settings):
    """The API as uvicorn serves it. Where its live connections are."""
    server = uvicorn.Server(uvicorn.Config(main.app, port=0, lifespan="off", log_config=None, **settings))
    serves = asyncio.create_task(server.serve())
    async with asyncio.timeout(10):
        while not server.started:
            await asyncio.sleep(0.01)
    try:
        yield f"ws://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}/ws/orders"
    finally:
        server.should_exit = True
        await serves


@pytest.fixture
async def visitor(customer_user, db_session, monkeypatch) -> str:
    @asynccontextmanager
    async def session():
        yield db_session
    monkeypatch.setattr(database, "async_session", session)
    yield customer_user.discord_id
    assert customer_user.discord_id not in manager.active_connections  # whatever happened, nothing is left
    assert "10.9.9.9" not in manager._ip_connections and manager._total_count() == 0


async def test_a_page_is_told_that_it_is_in(visitor):
    """From then on it hears everything. It reads its data again after that, and not before."""
    page = Page(visitor, CLOSED)

    await main.websocket_orders(page.socket)

    assert page.heard == ["accept", {"type": "connected"}]


async def test_a_page_counts_before_it_says_who_it_is():
    counted = {}

    async def is_open():
        counted.update(manager._ip_connections, total=manager._total_count())

    await main.websocket_orders(Page(None, is_open, CLOSED).socket)

    assert counted == {"10.9.9.9": 1, "total": 1}
    assert manager._ip_connections == {} and manager._total_count() == 0


async def test_a_page_has_a_moment_to_say_who_it_is(monkeypatch):
    assert main.SECONDS_TO_SAY_WHO == 5  # a slow phone needs one round trip, and a page that is still loading a little more
    monkeypatch.setattr(main, "SECONDS_TO_SAY_WHO", 0.01)

    async def says_nothing():
        await asyncio.sleep(30)
    page = Page(None, says_nothing)

    await main.websocket_orders(page.socket)

    assert page.heard == ["accept", "close"] and page.codes == [4001]
    assert manager._ip_connections == {} and manager._total_count() == 0


async def test_one_page_too_many_of_an_address_never_opens(monkeypatch):
    monkeypatch.setattr(manager, "MAX_CONNECTIONS_PER_IP", 2)
    third, of_somebody_else = Page(None, CLOSED), Page(None, CLOSED, peer="10.9.9.10")

    async def two_more():
        await main.websocket_orders(third.socket)
        await main.websocket_orders(of_somebody_else.socket)

    async def the_second():
        await main.websocket_orders(Page(None, two_more, CLOSED).socket)

    await main.websocket_orders(Page(None, the_second, CLOSED).socket)

    assert third.heard == ["close"] and third.codes == [1008]
    assert of_somebody_else.heard == ["accept"]
    assert manager._ip_connections == {} and manager._total_count() == 0


async def test_an_address_opens_so_many_in_a_minute(monkeypatch):
    """One after the other. Whoever is refused does not wait longer for having tried."""
    monkeypatch.setattr(manager.opened, "limit", 3)

    async def opens(peer: str = "10.9.9.9") -> list:
        page = Page(None, CLOSED, peer=peer)
        await main.websocket_orders(page.socket)
        return page.heard

    assert [await opens() for _ in range(6)] == [["accept"]] * 3 + [["close"]] * 3
    assert await opens(peer="10.9.9.10") == ["accept"]
    assert manager._ip_connections == {} and manager._total_count() == 0

    first, *others = manager.opened._hits["10.9.9.9"]
    manager.opened._hits["10.9.9.9"] = [first - 60, *others]  # a minute goes by for the first one
    assert [await opens() for _ in range(2)] == [["accept"], ["close"]]


async def test_who_is_refused_is_not_written_one_by_one(monkeypatch, caplog):
    """By the real server, which writes three lines of each. A minute after the first one, a line says how many there have been."""
    manager = ConnectionManager()
    monkeypatch.setattr(main, "manager", manager)
    monkeypatch.setattr(manager.opened, "limit", 1)
    async with _a_real_server() as address:
        with caplog.at_level("INFO"):
            async with websockets.connect(address):
                pass
            for times in (5, 1):
                for _ in range(times):
                    with pytest.raises(websockets.exceptions.InvalidStatus):
                        await websockets.connect(address)
                assert 50 < manager.says_refused.when() - asyncio.get_running_loop().time() <= 60
                manager.says_refused.cancel()  # and the minute goes by
                manager._say_how_many_were_refused()
                assert (manager.refused, manager.says_refused) == (0, None)

    # Without the ports and the number of the process: they are random, and one with a 403 in it is not a line of a connection that was refused
    said = [re.sub(r"[:\[]\d+", "", record.getMessage()) for record in caplog.records if record.name in ("uvicorn.error", "app.websocket")]
    assert len([line for line in said if line.endswith("[accepted]")]) == 1
    assert [line for line in said if "403" in line or line == "connection closed"] == []
    assert [line for line in said if "refused" in line] == [
        f"Live connections refused in a minute: {number}. Their address has too many open, or has opened too many" for number in (5, 1)]


async def test_with_too_many_people_in_all_no_other_gets_in(visitor, monkeypatch):
    """Whoever has not said who they are takes no place of theirs, so it is said once they do."""
    monkeypatch.setattr(manager, "MAX_TOTAL_CONNECTIONS", 1)
    second, of_nobody = Page(visitor, CLOSED, peer="10.9.9.10"), Page(None, CLOSED, peer="10.9.9.11")

    async def two_more():
        await main.websocket_orders(second.socket)
        await main.websocket_orders(of_nobody.socket)

    await main.websocket_orders(Page(visitor, two_more, CLOSED).socket)

    assert second.heard == ["accept", "close"] and second.codes == [1013]
    assert of_nobody.heard == ["accept"]


async def test_the_pages_of_nobody_leave_room_for_who_says_who_they_are(visitor, monkeypatch):
    """They have a few places of their own. The one that has waited longest leaves its place, and its connection ends without an error."""
    monkeypatch.setattr(manager, "MAX_UNKNOWN_CONNECTIONS", 2)
    waiting, opened = asyncio.Event(), []

    def of_nobody(number: int) -> Page:
        async def waits():
            opened.append(number)
            await waiting.wait()
        return Page(None, waits, CLOSED, peer=f"10.9.8.{number}")

    first, second = of_nobody(1), of_nobody(2)
    tasks = [asyncio.create_task(main.websocket_orders(page.socket)) for page in (first, second)]
    while len(opened) < 2:
        await asyncio.sleep(0)
    counted = {}

    async def is_in():
        counted.update(unknown=len(manager.broadcast_connections), addresses=sorted(manager._ip_connections))
    third = Page(visitor, is_in, CLOSED)

    await main.websocket_orders(third.socket)

    assert third.heard == ["accept", {"type": "connected"}]
    assert counted == {"unknown": 1, "addresses": ["10.9.8.2", "10.9.9.9"]}
    assert (first.codes, second.codes) == ([1013], [])
    waiting.set()
    assert await asyncio.gather(*tasks) == [None, None]
    assert manager._total_count() == 0 and manager._ip_connections == {}


async def test_a_page_that_is_being_looked_for_keeps_its_place(visitor, monkeypatch):
    """After a restart every page comes back at the same moment, and the database takes a while with each one. Its token is good, so it is
    not of nobody, and the ones that come do not take its place."""
    monkeypatch.setattr(manager, "MAX_UNKNOWN_CONNECTIONS", 1)
    session, one_by_one, goes_on, looked_for = database.async_session, asyncio.Lock(), asyncio.Event(), []

    @asynccontextmanager
    async def slowly():
        looked_for.append(1)
        await goes_on.wait()
        async with one_by_one, session() as db:
            yield db
    monkeypatch.setattr(database, "async_session", slowly)
    pages = [Page(visitor, CLOSED, peer=f"10.9.7.{number}") for number in range(4)]
    tasks = []

    for number, page in enumerate(pages, start=1):
        tasks.append(asyncio.create_task(main.websocket_orders(page.socket)))
        async with asyncio.timeout(10):
            while len(looked_for) < number:
                await asyncio.sleep(0.001)
    assert len(manager._ip_connections) == 4  # they count for their address all the same
    goes_on.set()
    await asyncio.gather(*tasks)

    assert [page.heard for page in pages] == [["accept", {"type": "connected"}]] * 4


async def test_a_page_whose_place_was_taken_while_it_said_who_it_is(visitor, monkeypatch):
    """It is closed already: it does not take another place, which would be the one of somebody else."""
    monkeypatch.setattr(manager, "MAX_UNKNOWN_CONNECTIONS", 1)
    page = Page(visitor, CLOSED)
    opens, says = page.then.pop(0), page.then.pop(0)
    of_nobody = Page(None, CLOSED, peer="10.9.9.10")

    async def another_opens():
        assert await manager.open(of_nobody.socket)
    page.then[:0] = [opens, another_opens, says]

    await main.websocket_orders(page.socket)
    await asyncio.gather(*manager._leaving)

    assert page.heard == ["accept", "close"] and page.codes == [1013]
    assert of_nobody.codes == [] and of_nobody.socket in manager.broadcast_connections
    manager.disconnect(of_nobody.socket)


async def test_a_page_whose_place_was_taken_before_it_was_accepted(monkeypatch):
    """It was closed already: it is not accepted, and nobody reads an error."""
    monkeypatch.setattr(manager, "MAX_UNKNOWN_CONNECTIONS", 1)
    page = Page(None, CLOSED)
    connects = page.then.pop(0)

    async def another_opens():
        await main.websocket_orders(Page(None, CLOSED, peer="10.9.9.10").socket)
        await asyncio.gather(*manager._leaving)
    page.then[:0] = [another_opens, connects]

    await main.websocket_orders(page.socket)

    assert page.heard == ["close"] and page.codes == [1013]
    assert manager._total_count() == 0 and manager._ip_connections == {}


@pytest.mark.parametrize("said", ["not even JSON", '{"type": "auth"}', '{"type": "auth", "token": "of nobody"}', "x" * 9000])
async def test_nothing_is_left_of_a_page_that_does_not_say_who_it_is(said):
    page = Page(None, {"type": "websocket.receive", "text": said})

    await main.websocket_orders(page.socket)

    assert page.heard == ["accept", "close"] and page.codes == [4001]
    assert manager._ip_connections == {} and manager._total_count() == 0


async def test_nothing_is_left_of_the_page_of_somebody_who_is_banned(visitor, db_session):
    """With another one open, which was there before."""
    banned = Page(visitor, CLOSED)
    left = {}

    async def they_are_banned():
        await db_session.execute(update(User).where(User.discord_id == visitor).values(is_banned=True))
        await main.websocket_orders(banned.socket)
        left.update(manager._ip_connections, total=manager._total_count())

    await main.websocket_orders(Page(visitor, they_are_banned, CLOSED).socket)

    assert banned.heard == ["accept", "close"] and banned.codes == [4003]
    assert left == {"10.9.9.9": 1, "total": 1}


async def test_a_page_that_closes(visitor):
    await main.websocket_orders(Page(visitor, HEARTBEAT, CLOSED).socket)


async def test_a_page_that_closes_before_it_says_who_it_is():
    page = Page(None, CLOSED)

    await main.websocket_orders(page.socket)

    assert page.codes == []  # nobody is there to be told, and the server of the connections fails if somebody tries


async def test_a_page_that_closes_while_the_server_sends_it_something(visitor):
    """What it had said before is still read, and the next time Starlette says that it is not connected."""
    async def the_server_sends():
        page.is_there = False
        assert await manager.send_personal({"type": "order_update"}, visitor) == set()
    page = Page(visitor, the_server_sends, HEARTBEAT, CLOSED)

    await main.websocket_orders(page.socket)

    assert page.then == [CLOSED]


async def test_a_page_that_the_server_refused(visitor):
    """Somebody with too many of them open."""
    async def three_more():
        for _ in range(manager.MAX_CONNECTIONS_PER_USER - 1):
            manager.active_connections[visitor].add(object())
        await main.websocket_orders(refused.socket)
        assert manager._ip_connections["10.9.9.9"] == 1  # the first page, which is open
        del manager.active_connections[visitor]
    refused = Page(visitor, CLOSED)

    await main.websocket_orders(Page(visitor, three_more, CLOSED).socket)

    assert refused.heard == ["accept", "close"] and refused.codes == [1008]


async def test_a_page_that_stops_reading_keeps_nobody_waiting(visitor, booster, admin_user, monkeypatch):
    """By the real server, whose pings do not see it: they wait behind what the page has not read. It is closed, and comes back when it can."""
    assert websocket.SECONDS_TO_TAKE_IT == 3  # nobody's page has so much waiting for it, however slow its phone is
    monkeypatch.setattr(websocket, "SECONDS_TO_TAKE_IT", 0.5)
    large = {"type": "notification", "data": {"text": "a" * 200_000}}

    async def opens(address: str, discord_id: str):
        page = await websockets.connect(address, compression=None, max_queue=1)
        await page.send(json.dumps({"type": "auth", "token": make_token(discord_id)}))
        assert json.loads(await page.recv()) == {"type": "connected"}
        return page

    async with _a_real_server(ws_ping_interval=0.3, ws_ping_timeout=0.3) as address:
        stuck, also_stuck, reads = [await opens(address, who) for who in (booster.discord_id, visitor, admin_user.discord_id)]
        heard = []

        async def goes_on_reading():
            async for message in reads:
                heard.append(message)
        reading = asyncio.create_task(goes_on_reading())
        async with asyncio.timeout(10):
            sent = 0
            while manager._total_count() > 1:  # until what is on its way to them is as much as the two computers keep
                await manager.broadcast(large)
                await manager.send_personal(large, visitor)
                sent += 1
            await manager.broadcast({"type": "new_order"})
            while len(heard) <= sent:
                await asyncio.sleep(0.01)

        assert json.loads(heard[-1]) == {"type": "new_order"}
        assert booster.discord_id not in manager.active_connections and visitor not in manager.active_connections
        assert [*manager._roles.values()] == [frozenset(admin_user.roles)]
        for page in (stuck, also_stuck):
            page.transport.abort()
        await reads.close()
        await reading
        await asyncio.gather(*manager._closing)


@pytest.mark.parametrize("peer, says, address", [
    ("172.18.0.1", "203.0.113.5", "203.0.113.5"), ("198.51.100.7", "203.0.113.5", "198.51.100.7"), ("172.18.0.1", "2001:db8:1:2::7", "2001:db8:1:2::/64"),
])
async def test_the_address_of_a_page(peer, says, address, visitor):
    """The same as in any other request."""
    counted = {}

    async def is_open():
        counted.update(manager._ip_connections)

    await main.websocket_orders(Page(visitor, is_open, CLOSED, peer=peer, headers=((b"x-forwarded-for", says.encode()),)).socket)

    assert counted == {address: 1} and manager._ip_connections == {}


async def test_any_other_error_is_seen(visitor):
    async def breaks():
        raise RuntimeError("something else")

    with pytest.raises(RuntimeError, match="something else"):
        await main.websocket_orders(Page(visitor, breaks).socket)


# ------------------------------------------------------------------------------------- whose account changes meanwhile


@pytest.fixture
def ask(client, admin_user):
    async def send(method: str, path: str, **sent):
        answer = await client.request(method, path, headers={"Authorization": f"Bearer {make_token(admin_user.discord_id)}"}, **sent)
        assert answer.status_code == 200, answer.text
    return send


async def _hears_of_a_new_order(page: Page) -> bool:
    before = len(page.heard)
    await manager.notify_new_order({"id": "o-1"})
    return page.heard[before:] == [{"type": "new_order", "data": {"id": "o-1"}}]


@pytest.fixture
async def booster(visitor, db_session) -> User:
    """Not the one of the other tests, whose token would be over for them too."""
    user = User(id=uuid.uuid4(), discord_id=f"9{uuid.uuid4().int % 10**17:017d}", discord_username="Bruno", role=UserRole.BOOSTER, roles=["customer", "booster"])
    db_session.add(user)
    await db_session.commit()
    return user


async def test_the_page_of_whoever_is_suspended_is_closed_at_once(booster, ask, db_session):
    heard = []

    async def they_are_suspended():
        heard.append(await _hears_of_a_new_order(page))
        await ask("POST", f"/admin/users/{booster.id}/ban")
        heard.append(await _hears_of_a_new_order(page))
        await ask("POST", f"/admin/users/{booster.id}/ban", params={"ban": False})
    page = Page(booster.discord_id, they_are_suspended, CLOSED)

    await main.websocket_orders(page.socket)

    assert heard == [True, False] and page.codes == [4003]


async def test_a_page_that_does_not_answer_keeps_nobody_waiting(booster, ask):
    """On a computer that sleeps, it takes many seconds to close. Meanwhile the others of that person hear nothing, and the admin has their
    answer."""
    heard = []

    async def they_are_suspended():
        assert [await _hears_of_a_new_order(one) for one in (page, asleep)] == [True, True]
        await asyncio.wait_for(ask("POST", f"/admin/users/{booster.id}/ban"), timeout=5)
        heard.extend([await _hears_of_a_new_order(one) for one in (page, asleep)])

    async def another_opens():
        await main.websocket_orders(page.socket)
    page = Page(booster.discord_id, they_are_suspended, CLOSED)
    asleep = Page(booster.discord_id, another_opens, CLOSED, is_asleep=True)

    await main.websocket_orders(asleep.socket)

    assert heard == [False, False] and (page.codes, asleep.codes) == ([4003], [4003])
    asleep.answers.set()


@pytest.mark.parametrize("who_does_it", ["an admin", "the server, in the sync", "the server, on their page"])
async def test_the_page_of_whoever_loses_a_role_hears_what_is_theirs_at_once(who_does_it, booster, ask, client, db_session, monkeypatch):
    member = {"user": {"id": booster.discord_id, "username": "Bruno"}, "roles": []}

    async def they_lose_it():
        assert await _hears_of_a_new_order(page)
        if who_does_it == "an admin":
            await ask("PATCH", f"/admin/users/{booster.id}", json={"roles": ["customer"]})
        elif who_does_it == "the server, in the sync":
            await main.sync_guild_roles(db_session, {booster.discord_id: member})
        else:
            async def says(discord_id):
                return member
            monkeypatch.setattr("app.routers.auth.get_discord_guild_member", says)
            await redis_client.delete(f"role_sync:{booster.discord_id}")
            await client.get("/auth/me", headers={"Authorization": f"Bearer {make_token(booster.discord_id)}"})
        assert not await _hears_of_a_new_order(page)
        assert await manager.send_personal({"type": "notification"}, booster.discord_id)  # it is still theirs
    page = Page(booster.discord_id, they_lose_it, CLOSED)

    await main.websocket_orders(page.socket)

    assert page.codes == []


async def test_what_changed_somewhere_else_is_seen_in_the_next_pass(booster, db_session):
    """Another copy of the API, the database by hand or a notice that was lost: it is read again every minute."""
    heard = []

    async def the_account_changes():
        for values in ({"roles": ["customer"]}, {"roles": ["customer", "booster"]}, {"is_banned": True}):
            await db_session.execute(update(User).where(User.id == booster.id).values(**values))
            await main.follow_who_is_connected(db_session)
            heard.append(await _hears_of_a_new_order(page))
    page = Page(booster.discord_id, the_account_changes, CLOSED)

    await main.websocket_orders(page.socket)

    assert heard == [False, True, False] and page.codes == [4003]


async def test_a_page_whose_session_ended_somewhere_else_is_closed_in_the_next_pass(booster, db_session):
    """In another copy of the API, or while the page was opening. The one of who signs in again after that stays."""
    async def they_sign_out_everywhere():
        await auth.revoke_sessions(booster.discord_id)
        await main.websocket_orders(again.socket)

    async def the_pass():
        await main.follow_who_is_connected(db_session)
        assert not await _hears_of_a_new_order(page) and await _hears_of_a_new_order(again)

    async def they_sign_in():
        said = {"type": "auth", "token": auth.create_access_token({"sub": booster.discord_id})}
        again.then.insert(0, {"type": "websocket.receive", "text": json.dumps(said)})
    page, again = Page(booster.discord_id, they_sign_out_everywhere, CLOSED), Page(None, they_sign_in, the_pass, CLOSED)

    await main.websocket_orders(page.socket)

    assert (page.codes, again.codes) == ([4001], []) and manager.tokens == {}


async def test_the_page_of_an_account_that_is_not_there_is_closed(booster, db_session):
    async def the_account_goes():
        manager.active_connections["900000000000000999"] = manager.active_connections.pop(booster.discord_id)
        await main.follow_who_is_connected(db_session)
    page = Page(booster.discord_id, the_account_goes, CLOSED)

    await main.websocket_orders(page.socket)

    assert page.codes == [4001] and "900000000000000999" not in manager.active_connections


async def test_the_pass_goes_every_minute_and_its_failure_stops_nothing(booster, monkeypatch, db_session):
    done = []

    async def times(db):
        done.append("times")
        raise asyncio.CancelledError

    async def sleep(seconds):
        assert seconds == 60

    async def fails(*args, **kwargs):
        done.append("looked")
        raise ConnectionError("The database is not there")
    monkeypatch.setattr(main, "run_team_times", times)
    monkeypatch.setattr(main.asyncio, "sleep", sleep)
    monkeypatch.setitem(manager.active_connections, "900000000000000999", set())
    monkeypatch.setattr(db_session, "execute", fails)

    with pytest.raises(asyncio.CancelledError):
        await main.expired_assignment_task()

    assert done == ["looked", "times"]
