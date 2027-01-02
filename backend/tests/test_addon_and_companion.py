"""What the companion (companion/companion_app.py) copies of the live orders, in the real addon: somebody pastes it in Quick Import, and invites
from the list of Live Orders. With the names that people have. And how it waits: for a server that does not take it, and for the answer of the
sign-in with Discord.
"""

from __future__ import annotations

import asyncio
import base64
import importlib.util
import socket
from contextlib import nullcontext
from pathlib import Path
from threading import Thread
from types import SimpleNamespace

import pytest
import requests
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


# ------------------------------------------------------------------------------------------ the sign-in with Discord


@pytest.fixture
def signs_in(companion, monkeypatch):
    """Sign in, with these answers in the browser one after the other. Returns what it got, what the API was asked and what each page said."""
    def run(*answers: str, seconds: float = 20, state: str = "ours", silent: bool = False):
        asked, pages = [], []

        def post(url, **sent):
            asked.append((url.removeprefix(companion.API_BASE), sent.get("params")))
            said = {"state": state} if url.endswith("/oauth-state") else {"access_token": "a", "refresh_token": "r", "user": {"username": "Ana"}}
            return SimpleNamespace(raise_for_status=lambda: None, json=lambda: said)

        def browser(address):
            assert address.endswith(f"&state={state}")

            def visits():
                with socket.create_connection(("127.0.0.1", companion.OAUTH_PORT)) if silent else nullcontext():
                    for answer in answers:
                        page = requests.get(f"http://127.0.0.1:{companion.OAUTH_PORT}{answer}", timeout=10)
                        pages.append((page.status_code, page.text))
            visitor.append(Thread(target=visits))
            visitor[0].start()

        visitor = []
        with monkeypatch.context() as patched:
            patched.setattr(companion, "OAUTH_PORT", 19847)  # nobody else has it here
            patched.setattr(companion, "SIGN_IN_SECONDS", seconds)
            patched.setattr(companion.OAuthCallbackHandler, "timeout", companion.OAuthCallbackHandler.timeout and 1)  # it has one, and here it is short
            patched.setattr(companion, "requests", SimpleNamespace(post=post))
            patched.setattr(companion, "webbrowser", SimpleNamespace(open=browser))
            got = companion.discord_login()
            visitor[0].join()
        return got, asked, pages
    return run


def test_it_waits_for_the_answer_of_its_own_sign_in(signs_in):
    """Whatever else comes to its address meanwhile."""
    got, asked, pages = signs_in("/", "/callback?code=other&state=other", "/callback?code=other", "/callback?error=no", "/callback?code=mine&state=ours")

    assert got == ("a", "r")
    assert asked[1:] == [("/auth/discord", {"code": "mine", "redirect_uri": "http://localhost:9847/callback", "state": "ours"})]
    assert [status for status, _ in pages] == [404, 400, 400, 400, 200]
    assert "Login Successful" in pages[-1][1] and all("Login Successful" not in text for _, text in pages[:-1])


def test_a_no_is_read_as_text(signs_in):
    """Somebody presses Cancel in Discord. The page says why, as Discord wrote it, and they can go back and say yes."""
    got, _, pages = signs_in(
        "/callback?error=access_denied&error_description=The+%3Cb%3Euser%3C/b%3E+said+%26+no&state=ours", "/callback?code=mine&state=ours")

    (status, text), (again, _) = pages
    assert got == ("a", "r") and again == 200
    assert status == 400 and "Login Failed" in text and "The &lt;b&gt;user&lt;/b&gt; said &amp; no" in text and "<b>" not in text


def test_a_connection_that_says_nothing_does_not_stop_it(signs_in):
    """A browser opens some before it needs them."""
    got, _, pages = signs_in("/callback?code=mine&state=ours", silent=True)

    assert got == ("a", "r") and [status for status, _ in pages] == [200]


def test_nobody_comes_and_it_ends(signs_in):
    got, asked, _ = signs_in("/callback?code=other&state=other", seconds=1)

    assert got is None and len(asked) == 1
