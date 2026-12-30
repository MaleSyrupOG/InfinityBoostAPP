"""How a live connection starts and ends (/ws/orders). It counts for its address from the moment that it opens, and its page is told once it
is in. In the end nothing of it is left and nobody reads an error in the log, whether its page went before it said who it is, after that,
or while the server sent to it.

Starlette does not say WebSocketDisconnect once a send has found that the page is not there, or once the server closed it: it raises a
RuntimeError. The WebSocket here is the one of Starlette, over a page that is played.
"""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager

import pytest
from sqlalchemy import update
from starlette.websockets import WebSocket

from app import database, main
from app.models.user import User
from app.websocket import manager
from tests.conftest import make_token

pytestmark = pytest.mark.asyncio(loop_scope="session")

HEARTBEAT = {"type": "websocket.receive", "text": '{"type": "pong"}'}
CLOSED = {"type": "websocket.disconnect", "code": 1001}


class Page:
    """A page that says who it is and then does what `then` says, in order: a message for the server, or something that happens first."""

    def __init__(self, discord_id: str | None, *then, peer: str = "10.9.9.9", headers: tuple = ()):
        said = [{"type": "websocket.receive", "text": f'{{"type": "auth", "token": "{make_token(discord_id)}"}}'}] if discord_id else []
        self.then, self.is_there, self.codes, self.heard = [{"type": "websocket.connect"}, *said, *then], True, [], []
        self.socket = WebSocket({"type": "websocket", "client": (peer, 1), "headers": [*headers]}, self._says, self._hears)

    async def _says(self) -> dict:
        while callable(self.then[0]):
            await self.then.pop(0)()
        return self.then.pop(0)

    async def _hears(self, message: dict) -> None:
        self.heard.append(json.loads(message["text"]) if "text" in message else message["type"].removeprefix("websocket."))
        if message["type"] == "websocket.close":
            self.codes.append(message["code"])
        if not self.is_there:
            raise OSError("gone")  # what uvicorn says of a page that closed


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


async def test_with_too_many_pages_in_all_no_other_opens(monkeypatch):
    monkeypatch.setattr(manager, "MAX_TOTAL_CONNECTIONS", 1)
    second = Page(None, CLOSED, peer="10.9.9.10")

    async def one_more():
        await main.websocket_orders(second.socket)

    await main.websocket_orders(Page(None, one_more, CLOSED).socket)

    assert second.heard == ["close"] and second.codes == [1013]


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


@pytest.mark.parametrize("peer, address", [("172.18.0.1", "203.0.113.5"), ("198.51.100.7", "198.51.100.7")])
async def test_the_address_of_a_page(peer, address, visitor):
    """The same as in any other request."""
    counted = {}

    async def is_open():
        counted.update(manager._ip_connections)

    await main.websocket_orders(Page(visitor, is_open, CLOSED, peer=peer, headers=((b"cf-connecting-ip", b"203.0.113.5"),)).socket)

    assert counted == {address: 1} and manager._ip_connections == {}


async def test_any_other_error_is_seen(visitor):
    async def breaks():
        raise RuntimeError("something else")

    with pytest.raises(RuntimeError, match="something else"):
        await main.websocket_orders(Page(visitor, breaks).socket)
