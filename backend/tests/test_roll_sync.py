"""Every roll and every closure, made on the web or in Discord, sends the bot the whole round, once."""

from __future__ import annotations

import json
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import text

from app.config import get_settings
from app.models.order import OrderStatus
from app.routers.orders import _helpers
from app.services import team_sync
from app.websocket import manager
from tests.test_roll_expiry import _public, _roll, _rolling_order, _slots

pytestmark = pytest.mark.asyncio(loop_scope="session")

ROUTES = ("web", "bot")
BOT = "http://bot.test"


@pytest.fixture
def log(monkeypatch, db_session):
    """In order: the commits, every request the bot gets and every message to the open web sessions."""
    entries: list[tuple] = []

    def heard():
        # Whoever hears of it reads the order. And the bot can take seconds to answer.
        entries.append(("saved and released", not db_session.in_transaction()))

    class BotAddress:
        """httpx.AsyncClient for the two modules that write to the bot. The test clients are httpx too."""

        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return None

        async def post(self, url, json=None, **kwargs):
            heard()
            entries.append(("bot", url.removeprefix(BOT), _through_the_wire(json)))
            return httpx.Response(200, request=httpx.Request("POST", url))

    commit = db_session.commit

    async def record_commit():
        await commit()
        entries.append(("commit",))

    async def broadcast(message, *args, **kwargs):
        heard()
        entries.append(("staff", message))

    async def send_personal(message, user_id):
        entries.append(("personal", message["type"], str(user_id)))
        return set()

    async def notify_order_update(data, customer_id=None, booster_id=None):
        entries.append(("parties", data, customer_id, booster_id))

    for module in (_helpers, team_sync):
        monkeypatch.setattr(module, "httpx", SimpleNamespace(
            AsyncClient=BotAddress, HTTPError=httpx.HTTPError, HTTPStatusError=httpx.HTTPStatusError,
        ))
    monkeypatch.setattr(_helpers, "BOT_WEBHOOK_URL", BOT)
    monkeypatch.setattr(get_settings(), "bot_webhook_url", BOT)
    monkeypatch.setattr(db_session, "commit", record_commit)
    monkeypatch.setattr(manager, "broadcast", broadcast)
    monkeypatch.setattr(manager, "send_personal", send_personal)
    monkeypatch.setattr(manager, "notify_order_update", notify_order_update)
    return entries


def _through_the_wire(body: dict) -> dict:
    return json.loads(json.dumps(body))


def _of(log, kind: str) -> list[tuple]:
    return [entry[1:] for entry in log if entry[0] == kind]


@pytest.fixture
def act(log, admin_client, booster_client, bot_client, booster_user):
    """Roll as the booster, or close the round, by either route. The log starts with the request."""
    async def request(route: str, action: str, order) -> httpx.Response:
        order_id, number = order.id, order.order_number
        log.clear()
        if route == "web":
            client = booster_client if action == "roll" else admin_client
            body = {"json": {"role": "tank"}} if action == "roll" else {}
            return await client.post(f"/orders/{order_id}/{action}", **body)
        body = {"json": {"discord_id": booster_user.discord_id, "role": "tank"}} if action == "roll" else {}
        return await bot_client.post(f"/bot/orders/{number}/{action}", **body)
    return request


@pytest.mark.parametrize("required_boosters", [1, 4])
@pytest.mark.parametrize("route", ROUTES)
async def test_a_roll_sends_the_round_to_discord(
    route, required_boosters, act, log, db_session, customer_user, booster_user, test_service,
):
    order = await _rolling_order(
        db_session, customer_user.id, test_service.id, ends_in_seconds=3600, required_boosters=required_boosters,
    )
    posted_with = order.roll_ends_at

    resp = await act(route, "roll", order)

    assert resp.status_code == 200, resp.text
    await db_session.refresh(order)
    assert order.roll_ends_at < posted_with  # the first roll starts the countdown
    assert _of(log, "bot") == [("/webhook/roll-state", {
        "order_id": str(order.id),
        "order_number": order.order_number,
        "status": "rolling",
        "closed": False,
        "required_boosters": required_boosters,
        "roll_ends_at": order.roll_ends_at.isoformat(),
        "rolls": [{
            **_public(booster_user), "role": "tank",
            "roll_value": resp.json()["roll_value" if route == "web" else "your_roll"],
        }],
        "winner": None,
        "booster": None,
        "pending_acceptance": False,
        "invitation_expires_at": None,
    })]


@pytest.mark.parametrize("required_boosters", [1, 4])
@pytest.mark.parametrize("route", ROUTES)
async def test_a_closure_sends_the_round_to_discord(
    route, required_boosters, act, log, db_session, customer_user, booster_user, booster2_user, test_service,
):
    order = await _rolling_order(
        db_session, customer_user.id, test_service.id, ends_in_seconds=300, required_boosters=required_boosters,
    )
    await _roll(db_session, order, booster2_user, 20)
    await _roll(db_session, order, booster_user, 90)

    resp = await act(route, "end-roll", order)

    assert resp.status_code == 200, resp.text
    slot, = await _slots(db_session, order)
    solo = required_boosters == 1
    winner = {**_public(booster_user), "role": None, "roll_value": 90}
    assert _of(log, "bot") == [("/webhook/roll-state", {
        "order_id": str(order.id),
        "order_number": order.order_number,
        "status": "confirmed",
        "closed": True,
        "required_boosters": required_boosters,
        "roll_ends_at": None,
        "rolls": [winner, {**_public(booster2_user), "role": None, "roll_value": 20}],
        "winner": winner,
        "booster": _public(booster_user),
        "pending_acceptance": solo,
        "invitation_expires_at": slot.invitation_expires_at.isoformat() if solo else None,
    })]


@pytest.mark.parametrize("route", ROUTES)
async def test_a_round_nobody_rolled_on_is_also_sent(route, act, log, db_session, customer_user, test_service):
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=300)

    resp = await act(route, "end-roll", order)

    assert resp.status_code == 200, resp.text
    (path, state), = _of(log, "bot")
    assert path == "/webhook/roll-state"
    assert (state["closed"], state["status"]) == (True, "confirmed")
    assert (state["rolls"], state["winner"], state["booster"]) == ([], None, None)


@pytest.mark.parametrize("rolled", [False, True])
@pytest.mark.parametrize("route", ROUTES)
async def test_the_customer_and_the_winner_see_the_order_change(
    route, rolled, act, log, db_session, customer_user, booster_user, test_service,
):
    """As when the deadline closes the round: whoever ends it, both hear it once."""
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=300)
    if rolled:
        await _roll(db_session, order, booster_user, 90)

    assert (await act(route, "end-roll", order)).status_code == 200

    assert _of(log, "parties") == [(
        {"id": str(order.id), "order_number": order.order_number, "status": "confirmed"},
        str(customer_user.id), str(booster_user.id) if rolled else None,
    )]
    assert _of(log, "personal") == ([("booster_assigned", str(booster_user.id))] if rolled else [])


@pytest.mark.parametrize("action", ["roll", "end-roll"])
@pytest.mark.parametrize("route", ROUTES)
async def test_everybody_is_told_with_no_transaction_open(
    route, action, act, log, db_session, customer_user, test_service,
):
    """Before the commit they would read the old order. After it, a read left open keeps a
    connection of the pool for as long as the bot takes to answer."""
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=300)

    assert (await act(route, action, order)).status_code == 200

    kinds = [entry[0] for entry in log]
    assert kinds.index("commit") < min(kinds.index("staff"), kinds.index("bot"))
    assert _of(log, "saved and released") == [(True,), (True,)]  # the web, the bot


@pytest.mark.parametrize("route", ROUTES)
async def test_a_web_notice_that_fails_does_not_undo_the_closure(
    route, act, log, monkeypatch, db_session, customer_user, test_service,
):
    """The round is over and saved: an error would say that it is not, and Discord would not hear of it."""
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=300)
    number = order.order_number

    async def fail(*args, **kwargs):
        await db_session.execute(text("SELECT 1/0"))

    monkeypatch.setattr(manager, "broadcast", fail)

    resp = await act(route, "end-roll", order)

    assert resp.status_code == 200, resp.text
    assert resp.json()["order_number"] == number
    (path, state), = _of(log, "bot")
    assert (path, state["order_number"], state["closed"]) == ("/webhook/roll-state", number, True)
    assert _of(log, "saved and released") == [(True,)]


@pytest.mark.parametrize("action, status, seconds, detail", [
    ("roll", OrderStatus.ROLLING, -60, "Roll period has ended"),
    ("roll", OrderStatus.CONFIRMED, 300, "Order is not open for rolling"),
    ("end-roll", OrderStatus.CONFIRMED, 300, "Order is not in rolling state"),
])
@pytest.mark.parametrize("route", ROUTES)
async def test_what_is_refused_is_not_told(
    route, action, status, seconds, detail, act, log, db_session, customer_user, test_service,
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=seconds)
    order.status = status
    await db_session.commit()

    resp = await act(route, action, order)

    assert (resp.status_code, resp.json()["detail"]) == (400, detail)
    assert [entry for entry in log if entry[0] != "commit"] == []
