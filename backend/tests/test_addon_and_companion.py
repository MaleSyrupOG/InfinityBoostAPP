"""What the companion (companion/companion_app.py) copies of the live orders, in the real addon: somebody pastes it in Quick Import, and invites
from the list of Live Orders. With the names that people have. And how it waits for a server that does not take it.
"""

from __future__ import annotations

import asyncio
import base64
import importlib.util
from pathlib import Path

import pytest
from websockets.asyncio.server import serve

from tests.addon import Addon

COMPANION = Path(__file__).resolve().parents[2] / "companion" / "companion_app.py"  # in the container it is /companion (checks.yaml)
# As the API gives them to whoever is in the companion
ORDERS = [
    {"id": "o-1", "order_number": "WOW-0001", "service_name": "Palacio del Sueño", "character_name": "Zânkor", "character_realm": "Azjol-Nerub",
     "status": "in_progress", "total_gold": 80_000, "region": "eu"},
    {"id": "o-2", "order_number": "WOW-0002", "service": {"name": "Дворец Снов"}, "character_name": "Бориска", "character_realm": "Ревущий фьорд",
     "status": "pending", "gold_paid": 5_000, "region": "eu"},
]


@pytest.fixture(scope="module")
def companion():
    spec = importlib.util.spec_from_file_location("companion_app", COMPANION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def copied(companion) -> str:
    """What it leaves in the clipboard."""
    cache = companion.OrderCache()
    assert cache.update(ORDERS)
    return f"[IBLive:1]{cache.get_compact_payload()}"


def test_the_live_orders_have_the_names_as_they_are(copied):
    assert "Zânkor-Azjol-Nerub".encode() in base64.b64decode(copied.removeprefix("[IBLive:1]"))
    game = Addon()
    game.unlock()
    game.do("/ib quickimport")
    bar = game.IBQuickImport

    bar.importBox.Paste(bar.importBox, copied)
    bar.importBox.Run(bar.importBox, "OnEnterPressed")
    game.game.press(True)
    game.do("/ib orders")

    rows = game.IBLiveOrders.orderRows
    shown = [[rows[n].labels[column].GetText(rows[n].labels[column]) for column in (1, 2, 3)] for n in (1, 2)]
    assert shown == [["WOW-0001", "Palacio del Sueño", "Zânkor-Azjol-Nerub"], ["WOW-0002", "Дворец Снов", "Бориска-Ревущий фьорд"]]

    rows[1].Click(rows[1])
    game.IBGroupInviter.parseBtn.Click(game.IBGroupInviter.parseBtn)
    assert list(game.game.invited.values()) == ["Zânkor-AzjolNerub"]


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("opens", [False, True], ids=["before it opens", "once it says who it is"])
async def test_a_server_that_does_not_take_it_is_asked_again_later(opens, companion, monkeypatch):
    """There are too many pages of that person, or at that address. It goes on by itself, and waits longer each time."""
    async def refuses(page):
        await page.recv()
        await page.close(1008)

    refused = None if opens else lambda page, _: page.respond(403, "")
    assert await _waits(8, refuses, companion, monkeypatch, process_request=refused) == [1, 2, 4, 8, 16, 32, 60, 60]


@pytest.mark.asyncio(loop_scope="session")
async def test_once_a_server_took_it_the_waits_start_again(companion, monkeypatch):
    """The fourth time there is room for it, until that server starts again."""
    asked = []

    async def takes_the_fourth(page):
        asked.append(await page.recv())
        if len(asked) == 4:
            await page.send('{"type": "connected"}')
        await page.close(1012 if len(asked) == 4 else 1008)

    assert await _waits(6, takes_the_fourth, companion, monkeypatch) == [1, 2, 4, 1, 2, 4]


async def _waits(how_many: int, server_does, companion, monkeypatch, **server_options) -> list[float]:
    """How long the companion waits each time before it asks that server again."""
    waits = []

    async def wait(seconds: float) -> None:
        waits.append(seconds)
        if len(waits) == how_many:
            client.stop()

    async def reads_nothing() -> None:
        pass

    async with serve(server_does, "127.0.0.1", 0, **server_options) as server:
        port = server.sockets[0].getsockname()[1]
        client = companion.WSClient({"api_url": f"ws://127.0.0.1:{port}", "auth_token": "token"}, companion.OrderCache(), lambda status: None)
        client._fetch_and_update = reads_nothing  # the orders are not in this server
        with monkeypatch.context() as patched:
            patched.setattr(companion, "asyncio", _with_its_own_sleep(wait))
            await client.run()
    return waits


def _with_its_own_sleep(sleep):
    """asyncio for the companion only: the server of the test goes on with the real one."""
    class Asyncio:
        def __getattr__(self, name):
            return sleep if name == "sleep" else getattr(asyncio, name)
    return Asyncio()
