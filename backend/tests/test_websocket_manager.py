"""Who receives what from the WebSocket connection manager.

The web relies on these messages to refresh without a reload, and the Discord bot's
actions (a roll, an assignment) reach the web through the same manager.

Covers:
- A broadcast reaches every connected user that holds a staff role, and nobody else
- A broadcast can be limited to some roles and can skip given connections
- A personal message is delivered by Discord id and by internal user id
- A user who is not connected is skipped without error
- Disconnecting forgets the connection and, with the last one, the user
- A dead connection does not stop a broadcast
- An order update reaches each interested connection exactly once
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

from app.websocket import ConnectionManager

pytestmark = pytest.mark.asyncio(loop_scope="session")


class FakeSocket:
    """The part of a Starlette WebSocket the manager uses."""

    _hosts = 0

    def __init__(self, fail: bool = False):
        FakeSocket._hosts += 1
        # A distinct address each: the manager caps connections per IP.
        self.client = SimpleNamespace(host=f"10.0.{FakeSocket._hosts // 250}.{FakeSocket._hosts % 250}")
        self.client_state = SimpleNamespace(name="CONNECTED")
        self.fail = fail
        self.sent: list[dict] = []

    async def send_json(self, message: dict) -> None:
        if self.fail:
            raise RuntimeError("connection closed")
        self.sent.append(message)

    async def accept(self) -> None:
        pass

    async def close(self, code: int = 1000) -> None:
        pass


async def _join(manager: ConnectionManager, discord_id: str, roles: list[str], **kwargs) -> FakeSocket:
    socket = FakeSocket(**kwargs)
    await manager.connect(socket, discord_id, roles=roles, account_id=uuid.uuid4())
    return socket


MESSAGE = {"type": "rolling_update", "data": {"order_id": "o-1", "order_number": "WOW-0001"}}


async def test_broadcast_reaches_connected_staff_only():
    manager = ConnectionManager()
    booster = await _join(manager, "111", ["customer", "booster"])
    admin = await _join(manager, "222", ["admin"])
    advertiser = await _join(manager, "333", ["advertiser"])
    customer = await _join(manager, "444", ["customer"])

    await manager.broadcast(MESSAGE)

    assert booster.sent == [MESSAGE]
    assert admin.sent == [MESSAGE]
    assert advertiser.sent == [MESSAGE]
    assert customer.sent == []


async def test_broadcast_can_be_limited_to_some_roles():
    manager = ConnectionManager()
    booster = await _join(manager, "111", ["booster"])
    admin = await _join(manager, "222", ["admin", "booster"])

    await manager.broadcast(MESSAGE, audience=("admin",))

    assert admin.sent == [MESSAGE]
    assert booster.sent == []


async def test_broadcast_skips_given_connections():
    manager = ConnectionManager()
    first = await _join(manager, "111", ["booster"])
    second = await _join(manager, "222", ["booster"])

    await manager.broadcast(MESSAGE, skip={first})

    assert first.sent == []
    assert second.sent == [MESSAGE]


async def test_personal_message_by_discord_id_and_by_account_id():
    manager = ConnectionManager()
    account_id = uuid.uuid4()
    socket = FakeSocket()
    await manager.connect(socket, "111", roles=["booster"], account_id=account_id)
    other = await _join(manager, "222", ["booster"])

    by_discord = await manager.send_personal({"n": 1}, "111")
    by_account = await manager.send_personal({"n": 2}, str(account_id))

    assert socket.sent == [{"n": 1}, {"n": 2}]
    assert by_discord == {socket} and by_account == {socket}
    assert other.sent == []


async def test_personal_message_to_a_user_who_is_not_connected_is_skipped():
    manager = ConnectionManager()
    await _join(manager, "111", ["booster"])

    assert await manager.send_personal({"n": 1}, "999") == set()
    assert await manager.send_personal({"n": 1}, str(uuid.uuid4())) == set()


async def test_disconnect_forgets_the_connection_and_then_the_user():
    manager = ConnectionManager()
    account_id = uuid.uuid4()
    phone, laptop = FakeSocket(), FakeSocket()
    await manager.connect(phone, "111", roles=["booster"], account_id=account_id)
    await manager.connect(laptop, "111", roles=["booster"], account_id=account_id)

    manager.disconnect(phone, "111")
    await manager.broadcast(MESSAGE)
    await manager.send_personal({"n": 1}, str(account_id))
    assert phone.sent == []
    assert laptop.sent == [MESSAGE, {"n": 1}]

    manager.disconnect(laptop, "111")
    await manager.broadcast(MESSAGE)
    assert await manager.send_personal({"n": 2}, str(account_id)) == set()
    assert laptop.sent == [MESSAGE, {"n": 1}]


async def test_a_dead_connection_does_not_stop_a_broadcast():
    manager = ConnectionManager()
    dead = await _join(manager, "111", ["booster"], fail=True)
    alive = await _join(manager, "222", ["booster"])

    await manager.broadcast(MESSAGE)
    dead.fail = False
    await manager.broadcast(MESSAGE)

    assert alive.sent == [MESSAGE, MESSAGE]
    # Dropped after the failed send, so it is not tried again.
    assert dead.sent == []


async def test_an_order_update_reaches_each_connection_once():
    manager = ConnectionManager()
    customer_id, booster_id = uuid.uuid4(), uuid.uuid4()
    customer, booster = FakeSocket(), FakeSocket()
    await manager.connect(customer, "111", roles=["customer"], account_id=customer_id)
    await manager.connect(booster, "222", roles=["customer", "booster"], account_id=booster_id)
    admin = await _join(manager, "333", ["admin"])
    bystander = await _join(manager, "444", ["customer"])

    await manager.notify_order_update({"order_id": "o-1"}, str(customer_id), str(booster_id))

    expected = [{"type": "order_update", "data": {"order_id": "o-1"}}]
    assert customer.sent == expected
    assert booster.sent == expected
    assert admin.sent == expected
    assert bystander.sent == []


async def test_closing_everything_leaves_nothing_to_address():
    manager = ConnectionManager()
    account_id = uuid.uuid4()
    socket = FakeSocket()
    await manager.connect(socket, "111", roles=["booster"], account_id=account_id)

    assert await manager.close_all() == 1
    await manager.broadcast(MESSAGE)

    assert socket.sent == []
    assert await manager.send_personal({"n": 1}, str(account_id)) == set()
