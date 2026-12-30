"""How a live connection ends (/ws/orders): nothing of it is left and nobody reads an error in the log, whether its page went before it
said who it is, after that, or while the server sent to it.

Starlette does not say WebSocketDisconnect once a send has found that the page is not there, or once the server closed it: it raises a
RuntimeError. The WebSocket here is the one of Starlette, over a page that is played.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

import pytest
from starlette.websockets import WebSocket

from app import database, main
from app.websocket import manager
from tests.conftest import make_token

pytestmark = pytest.mark.asyncio(loop_scope="session")

HEARTBEAT = {"type": "websocket.receive", "text": '{"type": "pong"}'}
CLOSED = {"type": "websocket.disconnect", "code": 1001}


class Page:
    """A page that says who it is and then does what `then` says, in order: a message for the server, or something that happens first."""

    def __init__(self, discord_id: str | None, *then, peer: str = "10.9.9.9", headers: tuple = ()):
        said = [{"type": "websocket.receive", "text": f'{{"type": "auth", "token": "{make_token(discord_id)}"}}'}] if discord_id else []
        self.then, self.is_there, self.codes = [{"type": "websocket.connect"}, *said, *then], True, []
        self.socket = WebSocket({"type": "websocket", "client": (peer, 1), "headers": [*headers]}, self._says, self._hears)

    async def _says(self) -> dict:
        while callable(self.then[0]):
            await self.then.pop(0)()
        return self.then.pop(0)

    async def _hears(self, message: dict) -> None:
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
    assert "10.9.9.9" not in manager._ip_connections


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

    assert refused.codes == [1008]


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
