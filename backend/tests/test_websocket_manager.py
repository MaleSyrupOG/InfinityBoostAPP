"""Who receives what from the WebSocket connection manager.

The web relies on these messages to refresh without a reload, and the Discord bot's
actions (a roll, an assignment) reach the web through the same manager.

Covers:
- A broadcast reaches every connected user that holds a staff role, and nobody else
- A broadcast can be limited to some roles and can skip given connections
- A personal message is delivered by Discord id and by internal user id
- A user who is not connected is skipped without error
- Disconnecting forgets the connection and, with the last one, the user
- A dead connection does not stop a broadcast, and one that does not take what it is sent does not hold up the others
- An order update reaches each interested connection exactly once
- The connections of an address are the ones that are open, and each person has their own
- The ones that have not said whose they are have a few places apart, and the oldest one leaves its place to a new one
"""

from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace

import pytest
from starlette.datastructures import Headers

from app import websocket
from app.config import get_settings
from app.websocket import ConnectionManager

pytestmark = pytest.mark.asyncio(loop_scope="session")


class FakeSocket:
    """The part of a Starlette WebSocket the manager uses."""

    _hosts = 0

    def __init__(self, fail: bool = False, host: str | None = None, headers: dict[str, str] | None = None):
        FakeSocket._hosts += 1
        # A distinct address each: the manager caps connections per IP.
        self.client = SimpleNamespace(host=host or f"10.0.{FakeSocket._hosts // 250}.{FakeSocket._hosts % 250}")
        self.headers = Headers(headers or {})
        self.client_state = SimpleNamespace(name="CONNECTED")
        self.fail = fail
        self.sent: list[dict] = []
        self.closed: list[int] = []

    async def send_json(self, message: dict) -> None:
        if self.fail:
            raise RuntimeError("connection closed")
        self.sent.append(message)

    async def accept(self) -> None:
        pass

    async def close(self, code: int = 1000) -> None:
        self.closed.append(code)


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


class Stuck(FakeSocket):
    """A page that has stopped reading."""

    async def send_json(self, message: dict) -> None:
        await asyncio.Event().wait()


async def _gives_up(manager: ConnectionManager) -> None:
    """The time of the pages that do not take what they were sent is over, and they are closed."""
    await asyncio.wait_for(asyncio.gather(*manager._sending), 5)
    await asyncio.gather(*manager._closing)


async def test_a_page_that_does_not_take_a_message_is_closed_and_the_others_have_it(monkeypatch):
    """The others have it at once, and not after it. And two of them take the time of one."""
    monkeypatch.setattr(websocket, "SECONDS_TO_TAKE_IT", 1)
    manager = ConnectionManager()
    stuck = [Stuck(), Stuck()]
    for number, page in enumerate(stuck):
        await manager.connect(page, f"11{number}", roles=["booster"], account_id=uuid.uuid4())
    good = await _join(manager, "222", ["booster"])

    sending = asyncio.create_task(manager.broadcast(MESSAGE))
    await asyncio.sleep(0.05)
    assert good.sent == [MESSAGE]
    await sending
    assert [page.closed for page in stuck] == [[]] * 2  # whoever sent it goes on, and they still have a while
    await asyncio.wait_for(_gives_up(manager), 1.6)

    assert [page.closed for page in stuck] == [[1013]] * 2 and [*manager.active_connections] == ["222"]
    assert await manager.send_personal(MESSAGE, "110") == set() and manager._sending == set()


async def test_the_pages_of_a_person_do_not_wait_for_each_other(monkeypatch):
    monkeypatch.setattr(websocket, "SECONDS_TO_TAKE_IT", 0.1)
    manager = ConnectionManager()
    stuck, good = Stuck(), FakeSocket()
    for page in (stuck, good):
        await manager.connect(page, "111", roles=["customer"], account_id=uuid.uuid4())

    assert await asyncio.wait_for(manager.send_personal(MESSAGE, "111"), 2) == {good}
    await _gives_up(manager)
    assert (stuck.closed, good.sent, manager.active_connections) == ([1013], [MESSAGE], {"111": {good}})


async def test_whoever_tells_several_people_one_after_the_other_does_not_wait_for_their_pages(monkeypatch):
    """A notice is saved for each admin, or for each one of a raid run, and then sent to them: the last one has it at once too."""
    monkeypatch.setattr(websocket, "SECONDS_TO_TAKE_IT", 2)
    manager = ConnectionManager()
    stuck = [Stuck() for _ in range(5)]
    for number, page in enumerate(stuck):
        await manager.connect(page, f"11{number}", roles=["admin"], account_id=uuid.uuid4())
    last = await _join(manager, "222", ["admin"])

    async with asyncio.timeout(1.5):
        for who in (*(f"11{number}" for number in range(5)), "222"):
            await manager.send_personal(MESSAGE, who)

    assert last.sent == [MESSAGE] and [page.closed for page in stuck] == [[]] * 5
    await _gives_up(manager)
    assert [page.closed for page in stuck] == [[1013]] * 5


async def test_a_page_that_is_slow_once_stays(monkeypatch):
    """Nobody waits for it, and it has what it was sent."""
    monkeypatch.setattr(websocket, "A_MOMENT", 0.01)
    manager = ConnectionManager()
    reads = asyncio.Event()

    class Slow(FakeSocket):
        async def send_json(self, message: dict) -> None:
            await reads.wait()
            await super().send_json(message)
    slow = Slow()
    await manager.connect(slow, "111", roles=["customer"], account_id=uuid.uuid4())

    await manager.send_personal(MESSAGE, "111")
    assert slow.sent == []
    reads.set()
    await _gives_up(manager)

    assert (slow.sent, slow.closed, manager.active_connections) == ([MESSAGE], [], {"111": {slow}})


async def test_a_customer_whose_page_is_stuck_does_not_hold_up_the_others(monkeypatch):
    """Of an order hear its customer, its booster and then the staff. Each one has it at once, and once, also who is there by their two ids."""
    monkeypatch.setattr(websocket, "SECONDS_TO_TAKE_IT", 1)
    manager = ConnectionManager()
    stuck, booster_id = Stuck(), uuid.uuid4()
    await manager.connect(stuck, "111", roles=["customer"], account_id=uuid.uuid4())
    booster = FakeSocket()
    await manager.connect(booster, "222", roles=["booster"], account_id=booster_id)
    admin, advertiser = await _join(manager, "333", ["admin"]), await _join(manager, "444", ["advertiser"])

    sending = [
        asyncio.create_task(manager.notify_order_update({"order_id": "o-1"}, "111", str(booster_id))),
        asyncio.create_task(manager.send_to(MESSAGE, ["111", "222", str(booster_id), None, "nobody"], {"admin"})),
    ]
    await asyncio.sleep(0.05)
    update = {"type": "order_update", "data": {"order_id": "o-1"}}
    assert [page.sent for page in (booster, admin, advertiser)] == [[update, MESSAGE], [update, MESSAGE], [update]]
    await asyncio.gather(*sending)
    await asyncio.wait_for(_gives_up(manager), 1.6)
    assert stuck.closed == [1013]


async def test_a_page_that_does_not_close_does_not_hold_up_the_end_of_the_server():
    manager = ConnectionManager()
    ends = asyncio.Event()

    class Asleep(FakeSocket):
        async def close(self, code: int = 1000) -> None:
            await ends.wait()
    asleep, good = Asleep(), FakeSocket()
    for page in (asleep, good):
        await manager.connect(page, "111", roles=["customer"], account_id=uuid.uuid4())

    closing = asyncio.create_task(manager.close_all())
    await asyncio.sleep(0.05)
    assert good.closed == [1001]
    ends.set()
    assert await closing == 2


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
    """Each page takes itself out as it is closed, while the server goes on with the others. Half of them have not said who they are, or
    have only just said it."""
    manager = ConnectionManager()
    account_id = uuid.uuid4()

    class Leaves(FakeSocket):
        async def close(self, code: int = 1000) -> None:
            await super().close(code)
            manager.disconnect(self, "111")

    pages = [Leaves() for _ in range(6)]
    for page in pages:
        assert await manager.open(page)
    for page in pages[:3]:
        assert await manager.connect(page, "111", roles=["booster"], account_id=account_id)
    assert manager.is_of_somebody(pages[3])

    assert await manager.close_all() == 6
    await manager.broadcast(MESSAGE)

    assert [(page.closed, page.sent) for page in pages] == [([1001], [])] * 6
    assert await manager.send_personal({"n": 1}, str(account_id)) == set()
    assert manager._ip_connections == {} and manager._total_count() == 0


@pytest.mark.parametrize("cap", ["MAX_CONNECTIONS_PER_IP", "MAX_CONNECTIONS_PER_USER", "MAX_TOTAL_CONNECTIONS"])
async def test_an_address_has_the_connections_that_are_open(cap):
    """Each one is written down when it enters and taken off when it leaves, once."""
    manager = ConnectionManager()
    setattr(manager, cap, 2)
    address = {"host": "10.8.8.8"}
    first, second = await _join(manager, "111", ["booster"], **address), await _join(manager, "111", ["booster"], **address)
    third = await _join(manager, "111", ["booster"], **address)
    assert (len(third.closed), first.closed, second.closed) == (1, [], [])

    manager.disconnect(third, "111")
    assert manager._ip_connections == {"10.8.8.8": 2}

    for _ in range(2):
        manager.disconnect(first, "111")
    assert manager._ip_connections == {"10.8.8.8": 1}
    fourth = await _join(manager, "111", ["booster"], **address)
    assert fourth.closed == []
    for one in (second, fourth):
        manager.disconnect(one, "111")
    assert manager._ip_connections == {} and manager.active_connections == {}


async def test_how_many_an_address_and_a_person_can_have_is_a_setting(monkeypatch):
    monkeypatch.setattr(get_settings(), "live_pages_per_address", 4)
    monkeypatch.setattr(get_settings(), "live_pages_per_person", 2)
    manager = ConnectionManager()

    pages = [await _join(manager, person, ["booster"], host="10.8.8.8") for person in ("111", "111", "111", "222", "222")]

    # The third one of 111 is refused as theirs, and until it goes it is one of the four of the address
    assert [page.closed for page in pages] == [[], [], [1008], [], [1008]]
    manager.disconnect(pages[2], "111")
    assert (await _join(manager, "222", ["booster"], host="10.8.8.8")).closed == []


@pytest.mark.parametrize("pages, a_minute", [(5, 60), (20, 240)])
async def test_how_many_an_address_opens_in_a_minute_goes_with_how_many_it_has(pages, a_minute, monkeypatch):
    """After a restart a page tries seven times in the first minute, and each one that is open can do it."""
    monkeypatch.setattr(get_settings(), "live_pages_per_address", pages)

    assert ConnectionManager().opened.limit == a_minute


async def test_each_person_has_their_own_connections():
    """By the address that the limits of the requests use."""
    manager = ConnectionManager()
    most = manager.MAX_CONNECTIONS_PER_IP

    async def opens(person: int, address: int) -> list[int]:
        page = await _join(manager, str(person), ["booster"], host="172.18.0.1", headers={"X-Forwarded-For": f"203.0.113.{address}"})
        return page.closed

    assert [await opens(n, address=n) for n in range(2 * most)] == [[]] * 2 * most
    assert [await opens(100 + n, address=0) for n in range(most)] == [[]] * (most - 1) + [[1008]]


async def test_whoever_has_not_said_who_they_are_takes_the_place_of_nobody():
    manager = ConnectionManager()
    assert (manager.MAX_UNKNOWN_CONNECTIONS, manager.MAX_TOTAL_CONNECTIONS) == (100, 500)
    pages = [FakeSocket() for _ in range(manager.MAX_UNKNOWN_CONNECTIONS + 5)]

    assert all([await manager.open(page) for page in pages])
    await asyncio.gather(*manager._leaving)

    assert [page.closed for page in pages] == [[1013]] * 5 + [[]] * manager.MAX_UNKNOWN_CONNECTIONS
    assert len(manager.broadcast_connections) == len(manager._ip_connections) == manager.MAX_UNKNOWN_CONNECTIONS
    people = [await _join(manager, str(n), ["booster"]) for n in range(20)]
    assert [page.closed for page in people] == [[]] * 20
    await manager.broadcast(MESSAGE)
    assert [page.sent for page in people] == [[MESSAGE]] * 20


async def test_a_new_page_does_not_wait_for_the_one_that_leaves(monkeypatch):
    """That one can take seconds to say that it heard it."""
    manager = ConnectionManager()
    monkeypatch.setattr(manager, "MAX_UNKNOWN_CONNECTIONS", 1)
    ends = asyncio.Event()

    class Slow(FakeSocket):
        async def close(self, code: int = 1000) -> None:
            await ends.wait()
            await super().close(code)
    slow = Slow()
    await manager.open(slow)

    assert await asyncio.wait_for(manager.open(FakeSocket()), timeout=1)

    assert slow.closed == [] and len(manager.broadcast_connections) == 1
    ends.set()
    await asyncio.gather(*manager._leaving)
    assert slow.closed == [1013]
