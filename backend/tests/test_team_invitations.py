"""Invitations to a team reach whoever is invited, and whoever invites knows it.

Covers:
- The leader fills the role they rolled with: counts, free roles, picker, /invite and exports
- The web tells whoever is invited, whoever has to build a team, and when an invitation is over
- Discord says how each message ended, and reads the teams to repair what it missed
- Admins invite and remove like the leader, and Discord hears of it
- Who can accept, what a refusal says, and which invitations count for the acceptance rate
- An invitation ends at its time with the bot off
- Boosters of the Discord server without an account can be invited
- The same people build, start and leave a team and move its stages on both sides
"""

from __future__ import annotations

import asyncio
import json
import re
import threading
import uuid
from contextlib import asynccontextmanager
from datetime import timedelta
from types import SimpleNamespace

import httpx
import pytest
import requests
from sqlalchemy import func, select, text

from app import database, main
from app.config import get_settings
from app.models.customer import OrderProgress
from app.models.notification import Notification, NotificationType, PushSubscription
from app.models.order import (
    ActorType, AssemblyStatus, BoosterRole, BoostStep, Order, OrderBooster, OrderBoosterStatus, OrderRoll, OrderStatus,
    OrderTransitionHistory,
)
from app.models.user import User, UserRole
from app.permissions import ALL_PERMISSIONS
from app.services import bot_webhook, push_service, roll_service
from app.services.analytics_service import analytics_service
from app.services.badge_service import get_booster_ob_stats
from app.services.recommendation_service import _compute_filled_roles
from app.websocket import manager
from tests.conftest import make_token
from tests.test_payment_deadline import MIGRATIONS
from tests.test_roll_expiry import _new_order, _now, _rolling_order, _slots
from tests.test_websocket_manager import FakeSocket

pytestmark = pytest.mark.asyncio(loop_scope="session")

FIVE = {"tank": 1, "healer": 1, "mdps": 2, "rdps": 1}
SIDES = ("web", "discord")
ADMIN = "900000000000100003"


async def _ok(request, status: int = 200) -> dict:
    response = await request
    assert response.status_code == status, response.text
    return response.json()


def _refusal(response) -> tuple[int, str]:
    detail = response.json()["detail"]
    return response.status_code, detail["message"] if isinstance(detail, dict) else detail


@pytest.fixture
def person(db_session):
    """An account of the server, a booster unless the test says otherwise."""
    async def add(name: str, *roles: str, **values) -> User:
        user = User(**{
            "id": uuid.uuid4(), "discord_id": f"{name}_{uuid.uuid4().hex[:8]}", "discord_username": name,
            "role": UserRole.BOOSTER, "roles": ["customer", *(roles or ["booster"])], "is_guild_member": True,
            "is_available": True, **values,
        })
        db_session.add(user)
        await db_session.commit()
        return user
    return add


@pytest.fixture(autouse=True)
def fresh_places(db_session, client, bot_client, admin_client, booster_client):
    """Every real request has its own session and reads the places again. Here they share one."""
    async def forget(request):
        for thing in list(db_session.identity_map.values()):
            if isinstance(thing, Order):
                db_session.expire(thing, ["order_boosters"])

    for each in (client, bot_client, admin_client, booster_client):
        each.event_hooks["request"].append(forget)


@pytest.fixture
def as_user(client):
    """Ask the web API as somebody."""
    def signed(user: User):
        headers = {"Authorization": "Bearer " + make_token(user.discord_id)}

        class Client:
            def get(self, path, **kwargs):
                return client.get(path, headers=headers, **kwargs)

            def post(self, path, **kwargs):
                return client.post(path, headers=headers, **kwargs)

            def patch(self, path, **kwargs):
                return client.patch(path, headers=headers, **kwargs)

            def delete(self, path, **kwargs):
                return client.delete(path, headers=headers, **kwargs)
        return Client()
    return signed


@pytest.fixture
def build(db_session, customer_user, booster_user, test_service):
    """An order whose roll has just closed: the booster of the tests leads the team."""
    async def make(boosters: int = 5, roles: dict | None = None, leads_as: str = "tank", leader=booster_user, **values):
        order = await _rolling_order(
            db_session, customer_user.id, test_service.id, ends_in_seconds=60, required_boosters=boosters,
        )
        order.role_template_override = roles
        for name, value in values.items():
            setattr(order, name, value)
        db_session.add(OrderRoll(order_id=order.id, booster_id=leader.id, roll_value=90, role=leads_as))
        await db_session.flush()
        await roll_service.close_roll(db_session, order, ActorType.SYSTEM, None)
        await db_session.commit()
        return order
    return make


@pytest.fixture
def invite(as_user, bot_client, booster_user):
    """The leader, or whoever `by` is, invites somebody on one of the two sides. Returns the answer."""
    async def send(side: str, order: Order, guest: User, role: str = "healer", by: User = booster_user):
        if side == "web":
            return await as_user(by).post(
                f"/orders/{order.id}/team/invite", json={"booster_id": str(guest.id), "role": role},
            )
        return await bot_client.post(f"/bot/orders/{order.order_number}/invite", json={
            "booster_discord_ids": [guest.discord_id], "roles": {guest.discord_id: role},
            "invited_by_discord_id": by.discord_id,
        })
    return send


@pytest.fixture
def invited(invite, db_session):
    """The same, for tests that begin with the invitation made."""
    async def send(order: Order, guest: User, role: str = "healer", side: str = "web") -> OrderBooster:
        await _ok(invite(side, order, guest, role))
        return await _place(db_session, order, guest)
    return send


async def _place(db_session, order: Order, user: User) -> OrderBooster | None:
    return next((slot for slot in await _slots(db_session, order) if slot.booster_id == user.id), None)


@pytest.fixture
async def pages():
    """Open web sessions, on the manager that the app uses. Each one keeps the messages it gets."""
    opened = []

    async def join(user: User) -> FakeSocket:
        socket = FakeSocket()
        await manager.connect(socket, user.discord_id, roles=user.roles, account_id=user.id)
        opened.append((socket, user.discord_id))
        return socket

    yield join
    for socket, discord_id in opened:
        manager.disconnect(socket, discord_id)


def _messages(page: FakeSocket, kind: str) -> list[dict]:
    return [message["data"] for message in page.sent if message["type"] == kind]


@pytest.fixture
def pushes(monkeypatch):
    sent = []

    async def send_push_notification(*, db, user_id, title, body, url=None, tag=None, **kwargs):
        sent.append((user_id, title, body, url))

    monkeypatch.setattr(push_service, "send_push_notification", send_push_notification)
    return sent


async def _pushed() -> None:
    """The pushes go after the answer, on their own."""
    await asyncio.gather(*push_service.on_their_way)


@pytest.fixture
def discord(monkeypatch):
    """What the bot hears about teams, through the real client of the backend."""
    heard = []

    class BotAddress:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return None

        async def post(self, url, json=None, headers=None, **kwargs):
            assert headers == {"X-Bot-Key": get_settings().bot_api_key}
            if url == "http://bot.test/webhook/team-update":  # what the customer hears is in test_who_hears.py
                heard.append(json)
            return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(bot_webhook, "httpx", SimpleNamespace(
        AsyncClient=BotAddress, HTTPError=httpx.HTTPError, HTTPStatusError=httpx.HTTPStatusError,
    ))
    monkeypatch.setattr(get_settings(), "bot_webhook_url", "http://bot.test")
    return heard


async def _bell(db_session, user: User) -> list[tuple[str, str]]:
    entries = await db_session.scalars(select(Notification).where(Notification.user_id == user.id))
    return [(entry.title, entry.message) for entry in entries]


async def _run_out(db_session, slot: OrderBooster) -> None:
    slot.invitation_expires_at = _now() - timedelta(minutes=1)
    await db_session.commit()


# ------------------------------------------------------------------- the role of the leader


@pytest.mark.parametrize("side", SIDES)
async def test_the_role_of_the_roll_is_the_place_of_the_leader(
    side, booster_client, bot_client, db_session, customer_user, booster_user, test_service,
):
    order = await _rolling_order(
        db_session, customer_user.id, test_service.id, ends_in_seconds=60, required_boosters=5,
    )
    order.role_template_override = FIVE
    await db_session.commit()
    if side == "web":
        await _ok(booster_client.post(f"/orders/{order.id}/roll", json={"role": "healer"}))
    else:
        await _ok(bot_client.post(
            f"/bot/orders/{order.order_number}/roll", json={"discord_id": booster_user.discord_id, "role": "healer"},
        ))
    await _ok(bot_client.post(f"/bot/orders/{order.order_number}/end-roll"))

    slot = await _place(db_session, order, booster_user)

    assert (slot.role, slot.game_role, slot.plays) == (BoosterRole.LEAD, "healer", "healer")
    team = await _ok(booster_client.get(f"/orders/{order.id}/team"))
    assert [(m["role"], m["plays"]) for m in team["members"]] == [("lead", "healer")]
    assert team["free"] == {"tank": 1, "mdps": 2, "rdps": 1}


@pytest.mark.parametrize("side", SIDES)
async def test_nobody_leads_with_a_role_that_the_team_does_not_need(
    side, booster_client, bot_client, db_session, customer_user, booster_user, test_service,
):
    """They would take a place of the roles it needs, and the full team would miss one."""
    order = await _rolling_order(
        db_session, customer_user.id, test_service.id, ends_in_seconds=60, required_boosters=3,
    )
    order.role_template_override = {"healer": 1, "mdps": 2}
    await db_session.commit()

    def roll(role):
        if side == "web":
            return booster_client.post(f"/orders/{order.id}/roll", json={"role": role})
        return bot_client.post(
            f"/bot/orders/{order.order_number}/roll", json={"discord_id": booster_user.discord_id, "role": role},
        )

    assert _refusal(await roll("tank")) == (400, "This team does not need a Tank. It needs: Healer, Melee DPS")
    await _ok(roll("mdps"))


@pytest.mark.parametrize("side", SIDES)
async def test_the_role_of_the_leader_is_not_free(side, build, invite, bot_client, booster_user, person):
    order = await build(roles=FIVE, leads_as="tank")

    answer = await invite(side, order, await person("Second"), "tank")

    if side == "web":
        assert _refusal(answer) == (409, "No place is left for a Tank. Free roles: Healer, Melee DPS, Ranged DPS")
    else:
        refused, = answer.json()["errors"]
        assert refused["error"] == "No place is left for a Tank. Free roles: Healer, Melee DPS, Ranged DPS"
        # Without a role, /invite gives the first one that is free.
        chosen = await _ok(bot_client.post(f"/bot/orders/{order.order_number}/invite", json={
            "booster_discord_ids": [(await person("Third")).discord_id], "invited_by_discord_id": booster_user.discord_id,
        }))
        assert chosen["invited"][0]["role"] == "healer"


async def test_a_full_team_misses_no_role(
    build, invited, bot_client, admin_client, as_user, db_session, booster_user, person,
):
    order = await build(roles=FIVE, leads_as="mdps")
    for name, role in (("T", "tank"), ("H", "healer"), ("M", "mdps"), ("R", "rdps")):
        slot = await invited(order, await person(name), role)
        await _ok(bot_client.post(f"/bot/assembly/accept/{slot.id}"))

    team = await _ok(as_user(booster_user).get(f"/orders/{order.id}/team"))
    group = await _ok(bot_client.get(f"/bot/orders/{order.order_number}/group"))
    page = await _ok(admin_client.get(f"/admin/orders/{order.id}/boosters"))

    assert team["status"] == group["assembly_status"] == "ready"
    assert team["free"] == group["free_roles"] == {}
    assert {role: (e["required"], e["filled"]) for role, e in page["role_breakdown"].items()} == {
        role: (places, places) for role, places in FIVE.items()
    }
    # The export for the game has no use for "lead".
    exported = await _ok(bot_client.get(
        f"/bot/orders/{order.order_number}/export", params={"discord_id": booster_user.discord_id},
    ))
    assert sorted(b["role"] for b in exported["boosters"]) == ["healer", "mdps", "mdps", "rdps", "tank"]
    assert _compute_filled_roles(await _slots(db_session, order)) == FIVE


async def test_the_notice_of_the_hour_counts_the_role_of_the_leader(build, bot_client):
    order = await build(roles=FIVE, leads_as="rdps", )
    order.assembly_timeout_at = _now() - timedelta(minutes=1)

    listed = (await _ok(bot_client.get("/bot/assembly/timed-out")))["timed_out"]

    late, = [item for item in listed if item["order_number"] == order.order_number]
    assert late["role_breakdown"]["rdps"] == {"required": 1, "filled": 1}
    assert late["role_breakdown"]["tank"] == {"required": 1, "filled": 0}
    assert late["created_at"] == order.created_at.isoformat()  # an older channel with its name is not its ticket


async def test_a_leader_from_before_the_roles_only_takes_a_place(build, as_user, booster_user):
    order = await build(boosters=2, roles={"tank": 1, "healer": 1}, leads_as=None)

    team = await _ok(as_user(booster_user).get(f"/orders/{order.id}/team"))

    assert team["members"][0]["plays"] is None and team["free"] == {"tank": 1, "healer": 1}


# ------------------------------------------------------------------- the web tells whoever is invited


@pytest.mark.parametrize("side", SIDES)
async def test_whoever_is_invited_finds_out_on_the_web(
    side, build, invite, pages, pushes, db_session, booster_user, customer_user, person,
):
    order = await build(roles=FIVE)
    guest = await person("Guest")
    theirs, leader, customer = await pages(guest), await pages(booster_user), await pages(customer_user)

    await _ok(invite(side, order, guest))

    slot = await _place(db_session, order, guest)
    assert _messages(theirs, "team_invitation") == [{
        "order_id": str(order.id), "order_number": order.order_number, "invitation_id": str(slot.id),
        "invited_by": "TestBooster", "role": "healer", "invitation_expires_at": slot.invitation_expires_at.isoformat(),
    }]
    for page in (leader, customer):
        assert _messages(page, "team_invitation") == []
    title = "Team Invitation"
    message = (
        f"TestBooster invites you to order {order.order_number} as Healer. You have 30 minutes to answer in My Orders."
    )
    assert await _bell(db_session, guest) == [(title, message)]
    await _pushed()
    assert pushes == [(guest.id, title, message, "/booster/orders")]


@pytest.mark.parametrize("broken", ["socket", "push"])
async def test_a_notice_that_fails_does_not_lose_the_invitation(
    broken, build, invite, monkeypatch, db_session, pushes, discord, person,
):
    order, guest = await build(roles=FIVE), await person("Guest")

    async def fail(*args, **kwargs):
        raise RuntimeError("down")

    if broken == "socket":
        monkeypatch.setattr(manager, "send_personal", fail)
    else:
        monkeypatch.setattr(push_service, "send_push_notification", fail)

    await _ok(invite("web", order, guest))
    await _pushed()

    assert (await _place(db_session, order, guest)).status == OrderBoosterStatus.INVITED
    assert len(await _bell(db_session, guest)) == 1
    assert [notice["action"] for notice in discord] == ["invite"]


@pytest.fixture
def push_services(db_session, monkeypatch):
    """The real push code with the keys of a server. Tells what each browser is sent: `browsers` are its answers."""
    browsers = {}

    def webpush(subscription_info, data, timeout, **kwargs):
        assert timeout == 10
        return browsers[subscription_info["endpoint"]](json.loads(data))

    @asynccontextmanager
    async def session():
        yield db_session

    async def add(user: User, *answers):
        for answer in answers:
            endpoint = f"https://fcm.googleapis.com/fcm/send/{uuid.uuid4()}"
            browsers[endpoint] = answer
            db_session.add(PushSubscription(user_id=user.id, endpoint=endpoint, p256dh_key="k", auth_key="a"))
        await db_session.commit()

    monkeypatch.setattr(push_service, "webpush", webpush)
    monkeypatch.setattr(push_service, "VAPID_PRIVATE_KEY", "private")
    monkeypatch.setattr(push_service, "VAPID_PUBLIC_KEY", "public")
    monkeypatch.setattr(database, "async_session", session)
    return add


@pytest.mark.parametrize("what", ["the web invites", "Discord invites", "a roll ends"])
async def test_a_slow_push_does_not_hold_up_anybody(
    what, push_services, build, invite, db_session, customer_user, test_service, person, monkeypatch,
):
    """The bot gives up after 15 seconds: it would say that nobody was invited."""
    guest = await person("Guest")
    # Here a push shares the session with whoever sends it, so they start once the request is over.
    after = asyncio.Semaphore(0)
    monkeypatch.setattr(push_service, "_a_few_at_once", after)
    answered, sent = threading.Event(), []
    await push_services(guest, lambda message: sent.append((message["title"], answered.wait(3))))
    if what == "a roll ends":
        order = await _rolling_order(
            db_session, customer_user.id, test_service.id, ends_in_seconds=-1, required_boosters=2,
        )
        db_session.add(OrderRoll(order_id=order.id, booster_id=guest.id, roll_value=90, role="tank"))
        await db_session.commit()
        await main.run_roll_expiry(db_session)
    else:
        order = await build(roles=FIVE)
        await _ok(invite("web" if "web" in what else "discord", order, guest))
    answered.set()
    after.release()
    await _pushed()

    assert sent == [("You Lead a Team" if what == "a roll ends" else "Team Invitation", True)]


async def test_a_browser_that_does_not_answer_does_not_stop_the_others(push_services, db_session, person):
    guest, reached = await person("Guest"), []

    def silent(message):
        raise requests.ConnectTimeout("no answer")

    await push_services(guest, silent, reached.append, silent)

    result = await push_service.send_push_notification(db_session, guest.id, "Title", "Body")

    assert (result["sent"], result["failed"]) == (1, 2) and [message["title"] for message in reached] == ["Title"]


@pytest.mark.parametrize("closed_by", ["route", "task"])
async def test_whoever_wins_the_roll_of_a_team_is_told_to_build_it(
    closed_by, bot_client, db_session, pages, pushes, customer_user, booster_user, booster2_user, test_service,
):
    order = await _rolling_order(
        db_session, customer_user.id, test_service.id, ends_in_seconds=60, required_boosters=4,
    )
    for user, value in ((booster_user, 90), (booster2_user, 20)):
        db_session.add(OrderRoll(order_id=order.id, booster_id=user.id, roll_value=value, role="tank"))
    if closed_by == "task":
        order.roll_ends_at = _now() - timedelta(seconds=1)
    await db_session.commit()
    winner, loser = await pages(booster_user), await pages(booster2_user)

    if closed_by == "task":
        await main.run_roll_expiry(db_session)
    else:
        await _ok(bot_client.post(f"/bot/orders/{order.order_number}/end-roll"))

    assert not db_session.in_transaction()  # saved, whoever closed the roll
    assert _messages(winner, "team_lead") == [{
        "order_id": str(order.id), "order_number": order.order_number, "required_boosters": 4,
    }]
    assert _messages(loser, "team_lead") == [] and await _bell(db_session, booster2_user) == []
    title = "You Lead a Team"
    message = f"You won the roll for order {order.order_number}. Invite 3 more boosters in My Orders to start it."
    assert (title, message) in await _bell(db_session, booster_user)
    await _pushed()
    assert [push for push in pushes if push[0] != customer_user.id] == [(booster_user.id, title, message, "/booster/orders")]


@pytest.mark.parametrize("end", ["accept", "decline", "remove", "expire"])
@pytest.mark.parametrize("side", SIDES)
async def test_the_web_hears_that_an_invitation_is_over(
    side, end, build, invited, pages, as_user, bot_client, db_session, booster_user, person,
):
    order, guest = await build(roles=FIVE), await person("Guest")
    slot, other = await invited(order, guest), await invited(order, await person("Other"), "rdps")
    page = await pages(guest)

    if end == "expire":
        await _run_out(db_session, slot)
        await main.expire_assignments(db_session)
    elif end == "remove" and side == "discord":
        await _ok(bot_client.post(f"/bot/orders/{order.order_number}/remove", json={
            "booster_discord_id": guest.discord_id, "removed_by_discord_id": booster_user.discord_id,
        }))
    elif side == "discord":
        await _ok(bot_client.post(f"/bot/assembly/{end}/{slot.id}"))
    else:
        by = booster_user if end == "remove" else guest
        await _ok(as_user(by).post(f"/orders/{order.id}/team/{slot.id}/{end}"))

    assert _messages(page, "team_update") == [
        {"order_id": str(order.id), "invitation_only": False, "ended_invitation": str(slot.id)},
    ]
    # An answer of somebody else says nothing about theirs.
    page.sent.clear()
    await _ok(bot_client.post(f"/bot/assembly/decline/{other.id}"))
    assert str(slot.id) not in json.dumps(page.sent)


# ------------------------------------------------------------------- how the message ended in Discord


@pytest.mark.parametrize("result", ["sent", "dm_closed", "not_mentioned", "not_in_server", "failed"])
async def test_the_panel_says_if_the_invitation_arrived(
    result, build, invited, pages, bot_client, as_user, booster_user, admin_user, person,
):
    order, guest = await build(roles=FIVE), await person("Guest")
    slot = await invited(order, guest)
    mate = await person("Mate")
    await _ok(bot_client.post(f"/bot/assembly/accept/{(await invited(order, mate, 'rdps')).id}"))
    # The admins build teams too. Whoever is not in this one hears nothing.
    leader, admin, stranger = await pages(booster_user), await pages(admin_user), await pages(await person("Stranger"))

    async def seen_by(user):
        team = await _ok(as_user(user).get(f"/orders/{order.id}/team"))
        return next(m["delivery"] for m in team["members"] if m["id"] == str(slot.id))

    assert await seen_by(booster_user) is None

    await _ok(bot_client.post(f"/bot/assembly/delivery/{slot.id}", json={"result": result}))

    assert await seen_by(booster_user) == result
    assert await seen_by(mate) is None  # only who can do something about it
    for page in (leader, admin):
        assert _messages(page, "team_update") == [{"order_id": str(order.id), "invitation_only": True}]
    assert _messages(stranger, "team_update") == []


async def test_a_result_that_comes_late_or_wrong_changes_nothing(build, invited, bot_client, client, db_session, person):
    order, guest = await build(roles=FIVE), await person("Guest")
    slot = await invited(order, guest)
    path = f"/bot/assembly/delivery/{slot.id}"

    assert (await bot_client.post(path, json={"result": "lost"})).status_code == 422
    assert (await client.post(path, json={"result": "sent"})).status_code == 401
    assert (await bot_client.post(f"/bot/assembly/delivery/{uuid.uuid4()}", json={"result": "sent"})).status_code == 404
    await _ok(bot_client.post(f"/bot/assembly/decline/{slot.id}"))
    await _ok(bot_client.post(path, json={"result": "dm_closed"}))

    # Whoever answered got it, and it counts as an answer.
    assert (await _place(db_session, order, guest)).delivery == "sent"


@pytest.mark.parametrize("side", SIDES)
async def test_discord_reads_the_whole_invitation(side, build, invite, bot_client, booster_user, db_session, person):
    order, guest = await build(roles=FIVE, leads_as="tank"), await person("Guest")

    await _ok(invite(side, order, guest))

    group = await _ok(bot_client.get(f"/bot/orders/{order.order_number}/group"))
    slot = await _place(db_session, order, guest)
    assert next(b for b in group["boosters"] if b["id"] == str(slot.id)) == {
        "id": str(slot.id), "booster_id": str(guest.id), "discord_id": guest.discord_id, "discord_username": "Guest",
        "role": "healer", "plays": "healer", "status": "invited", "joined": False, "invited_by": "TestBooster",
        "delivery": None,
        "invitation_expires_at": slot.invitation_expires_at.isoformat(), "expiry_untold": False,
    }
    assert next(b["plays"] for b in group["boosters"] if b["role"] == "lead") == "tank"
    assert (group["customer_discord_id"], group["created_at"]) == ("900000000000100001", order.created_at.isoformat())
    assert group["order"] == {
        "service_name": "Mythic+ 10 Carry", "total_gold": 100000, "needs_price": False, "paid_with_balance": False,
        "required_boosters": 5, "notes": None, "character_name": "ExpiryTest", "character_realm": "Silvermoon",
        "region": "eu", "faction": "horde", "scheduled_for": None, "estimated_minutes": 30, "payout_per_booster": 13000,
        "role_breakdown": {
            "tank": {"required": 1, "filled": 1}, "healer": {"required": 1, "filled": 0},
            "mdps": {"required": 2, "filled": 0}, "rdps": {"required": 1, "filled": 0},
        },
    }


async def test_discord_reads_if_a_team_has_no_ticket(build, bot_client, db_session):
    """The bot can have been started again since Discord did not let it open the ticket. One that somebody closes by hand is still
    the ticket of its order."""
    order = await build(boosters=2)

    async def read() -> tuple:
        team = await _ok(bot_client.get(f"/bot/orders/{order.order_number}/group"))
        return team["discord_channel_id"], team["started_at"]

    assert await read() == (None, None)
    await _ok(bot_client.patch(f"/bot/orders/{order.order_number}", json={"discord_channel_id": "70"}))
    order.status, order.started_at = OrderStatus.IN_PROGRESS, order.created_at
    await db_session.commit()
    assert await read() == ("70", order.created_at.isoformat())


async def test_discord_reads_every_team_that_it_has_to_keep_up_to_date(build, bot_client, db_session):
    kept = [await build(boosters=2), await build(boosters=2, assembly_status=None), await build(boosters=2)]
    kept[1].assembly_status = AssemblyStatus.READY
    kept[2].status, kept[2].assembly_status = OrderStatus.IN_PROGRESS, AssemblyStatus.IN_PROGRESS
    cancelled, done = await build(boosters=2), await build(boosters=2)
    cancelled.status = OrderStatus.CANCELLED
    done.status, done.assembly_status = OrderStatus.COMPLETED, AssemblyStatus.COMPLETED
    await db_session.commit()

    teams = (await _ok(bot_client.get("/bot/assembly/teams")))["teams"]

    numbers = {team["order_number"] for team in teams}
    assert {order.order_number for order in kept} <= numbers
    assert not {cancelled.order_number, done.order_number} & numbers
    one = next(team for team in teams if team["order_number"] == kept[0].order_number)
    assert one == await _ok(bot_client.get(f"/bot/orders/{kept[0].order_number}/group"))


# ------------------------------------------------------------------- the leader, and the admins too


@pytest.mark.parametrize("side", SIDES)
async def test_an_admin_invites_and_the_invitation_says_who(
    side, build, invite, as_user, bot_client, db_session, admin_user, person,
):
    order, guest = await build(roles=FIVE), await person("Guest")

    await _ok(invite(side, order, guest, by=admin_user))

    slot = await _place(db_session, order, guest)
    assert slot.invited_by_id == admin_user.id
    listed, = await _ok(as_user(guest).get("/orders/assigned"))
    assert listed["invited_by"] == "TestAdmin"
    assert "TestAdmin invites you" in (await _bell(db_session, guest))[0][1]


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("who", ["a member", "another booster", "an admin without that permission"])
async def test_nobody_else_invites_or_removes(
    who, side, build, invite, invited, as_user, bot_client, db_session, person,
):
    order = await build(roles=FIVE)
    slot = await invited(order, await person("Guest"))
    other = await person("Admin", "admin", "booster", admin_permissions=["MANAGE_CATALOG"]) if "admin" in who \
        else await person("Other")
    if who == "a member":
        await _ok(bot_client.post(f"/bot/assembly/accept/{(await invited(order, other, 'rdps')).id}"))

    refused = await invite(side, order, await person("New"), "mdps", by=other)
    if side == "web":
        remove = await as_user(other).post(f"/orders/{order.id}/team/{slot.id}/remove")
    else:
        guest = await db_session.get(User, slot.booster_id)
        remove = await bot_client.post(f"/bot/orders/{order.order_number}/remove", json={
            "booster_discord_id": guest.discord_id, "removed_by_discord_id": other.discord_id,
        })

    reason = "Your admin account has no permission to manage orders. The owner of the website can give it to you in Users" if "admin" in who \
        else "Only the team leader or an admin can do this"
    for answer in (refused, remove):
        assert _refusal(answer) == (403, reason)
    assert len(await _slots(db_session, order)) == (3 if who == "a member" else 2)


@pytest.fixture
def do(as_user, bot_client, invite, person):
    """Somebody does something to a team on one of the two sides. Returns the answer."""
    async def send(what: str, side: str, order: Order, by: User, place: OrderBooster | None = None):
        web, bot = as_user(by), f"/bot/orders/{order.order_number}"
        if what == "invite":
            return await invite(side, order, await person("New"), "mdps", by=by)
        if what == "start":
            return await (web.post(f"/orders/{order.id}/team/start") if side == "web" else bot_client.post(
                f"{bot}/start", json={"lead_discord_id": by.discord_id},
            ))
        if what == "leave":
            return await (web.post(f"/orders/{order.id}/team/{place.id}/leave") if side == "web"
                          else bot_client.post(f"/bot/assembly/leave/{place.id}"))
        if what == "remove":
            return await (web.post(f"/orders/{order.id}/team/{place.id}/remove") if side == "web" else bot_client.post(
                f"{bot}/remove", json={"booster_discord_id": place.booster.discord_id, "removed_by_discord_id": by.discord_id},
            ))
        assert what == "stage"
        body = {"step": "preparing"}
        return await (web.patch(f"/orders/{order.id}/tracking", json=body) if side == "web" else bot_client.patch(
            f"{bot}/tracking", json={**body, "discord_id": by.discord_id},
        ))
    return send


NOT_ANY_MORE = {
    "lost the role": ({"roles": ["customer"], "role": UserRole.CUSTOMER}, "Booster or admin access required"),
    "suspended": ({"is_banned": True}, "Your account has been suspended"),
}


@pytest.mark.parametrize("why", NOT_ANY_MORE)
@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("what", ["invite", "remove", "start", "leave", "stage"])
async def test_whoever_cannot_boost_any_more_does_nothing_to_a_team(
    what, side, why, do, build, invited, bot_client, db_session, person,
):
    """On both sides, and with the same words: Discord has no session that stops them first."""
    leader, mate = await person("Leader"), await person("Mate")
    order = await build(boosters=2, leader=leader)
    slot = await _place(db_session, order, mate) if what == "invite" else await _ok(
        bot_client.post(f"/bot/orders/{order.order_number}/invite", json={
            "booster_discord_ids": [mate.discord_id], "invited_by_discord_id": leader.discord_id,
        })
    ) and await _place(db_session, order, mate)
    if slot:
        await _ok(bot_client.post(f"/bot/assembly/accept/{slot.id}"))
        slot = await _place(db_session, order, mate)
        await db_session.refresh(slot, ["booster"])
    if what == "stage":
        await _ok(do("start", "discord", order, leader))
    before = [(place.booster_id, place.status) for place in await _slots(db_session, order)], order.status, order.current_step
    changes, reason = NOT_ANY_MORE[why]
    who = mate if what == "leave" else leader
    kept = {name: getattr(who, name) for name in changes}
    for name, value in changes.items():
        setattr(who, name, value)
    await db_session.commit()

    assert _refusal(await do(what, side, order, who, slot)) == (403, reason)

    await db_session.refresh(order)
    assert before == (
        [(place.booster_id, place.status) for place in await _slots(db_session, order)], order.status, order.current_step,
    )
    for name, value in kept.items():
        setattr(who, name, value)
    await db_session.commit()
    await _ok(do(what, side, order, who, slot))


@pytest.mark.parametrize("side", SIDES)
async def test_only_the_leader_starts_the_team(side, do, build, invited, bot_client, booster_user, admin_user, db_session, person):
    order, mate = await build(boosters=2), await person("Mate")
    slot = await invited(order, mate)
    assert (await do("start", side, order, booster_user)).status_code in (400, 409)  # somebody is missing
    await _ok(bot_client.post(f"/bot/assembly/accept/{slot.id}"))

    for other in (mate, admin_user):
        assert _refusal(await do("start", side, order, other)) == (403, "Only the team leader can do this")

    await _ok(do("start", side, order, booster_user))


async def test_nobody_starts_or_moves_an_order_without_an_account(build, bot_client):
    order = await build(boosters=2)
    for method, path, body in (
        ("POST", "start", {"lead_discord_id": "nobody"}), ("PATCH", "tracking", {"step": "preparing", "discord_id": "nobody"}),
    ):
        answer = await bot_client.request(method, f"/bot/orders/{order.order_number}/{path}", json=body)
        assert _refusal(answer) == (
            403, "Your Discord account has no profile on the website. Sign in there once and try again",
        )


REFUSED_STAGES = {
    "somebody of the team": (403, "Only the team leader or an admin can move the stages of this order"),
    "another booster": (403, "You are not assigned to this order"),
    "whoever left it": (409, "This order has been reassigned to another booster. Your update cannot be applied."),
}


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("who", ["the leader", "an admin", *REFUSED_STAGES])
async def test_the_same_people_move_the_stages_on_both_sides(
    who, side, do, build, invited, as_user, bot_client, booster_user, admin_user, db_session, person, monkeypatch,
):
    """The customer reads who their booster is, and the history who moved it: which admin did it is only for the admins."""
    told = []

    async def answer(_transport, request):
        told.append((request.url.path, json.loads(request.content)))
        return httpx.Response(200, json={})

    monkeypatch.setattr(get_settings(), "bot_webhook_url", "http://bot.test")
    order, mate, gone = await build(boosters=2), await person("Mate"), await person("Gone")
    slot = await invited(order, gone)
    await _ok(bot_client.post(f"/bot/assembly/accept/{slot.id}"))
    await _ok(as_user(gone).post(f"/orders/{order.id}/team/{slot.id}/leave"))
    await _ok(bot_client.post(f"/bot/assembly/accept/{(await invited(order, mate)).id}"))
    await _ok(do("start", "web", order, booster_user))
    by = {"the leader": booster_user, "somebody of the team": mate, "an admin": admin_user, "whoever left it": gone}.get(who) \
        or await person("Other")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", answer)
    moved = await do("stage", side, order, by)

    await db_session.refresh(order)
    if who in REFUSED_STAGES:
        assert _refusal(moved) == REFUSED_STAGES[who]
        assert order.current_step.value == "waiting" and told == []
    else:
        assert moved.status_code == 200, moved.text
        assert order.current_step.value == "preparing"
        assert [(path, body["booster_name"], body["moved_by"]) for path, body in told] == [(
            "/webhook/tracking-update", booster_user.discord_username, None if who == "an admin" else by.discord_username,
        )]
        moved = await db_session.scalar(
            select(OrderTransitionHistory).where(
                OrderTransitionHistory.order_id == order.id, OrderTransitionHistory.to_value == "preparing",
            )
        )
        assert (moved.actor_id, moved.actor_type.value) == (by.id, "admin" if who == "an admin" else "booster")


@pytest.mark.parametrize("side", SIDES)
async def test_the_admins_read_who_leads_the_team_that_is_ready(
    side, build, invited, as_user, bot_client, booster_user, admin_user, db_session, person, do,
):
    """Also if an admin moved it: they are not its booster, and which one it was is only in the history."""
    order, mate = await build(boosters=2), await person("Mate")
    other = await person("Boss", "admin", role=UserRole.ADMIN, admin_permissions=ALL_PERMISSIONS)
    await _ok(bot_client.post(f"/bot/assembly/accept/{(await invited(order, mate)).id}"))
    await _ok(do("start", "web", order, booster_user))
    order.current_step = BoostStep.WRAPPING_UP
    await db_session.commit()

    body = {"step": "waiting_completion"}
    await _ok(as_user(other).patch(f"/orders/{order.id}/tracking", json=body) if side == "web" else bot_client.patch(
        f"/bot/orders/{order.order_number}/tracking", json={**body, "discord_id": other.discord_id},
    ))

    notice = await db_session.scalar(select(Notification.message).where(
        Notification.order_id == order.id, Notification.user_id == admin_user.id,
        Notification.type == NotificationType.ORDER_READY_FOR_COMPLETION,
    ))
    assert notice.endswith(f"Booster: {booster_user.discord_username}")


@pytest.mark.parametrize("why", NOT_ANY_MORE)
async def test_whoever_cannot_boost_any_more_posts_no_progress(why, build, bot_client, db_session, person):
    """Only in Discord: /booster progress."""
    booster = await person("Booster")
    order = await build(boosters=1, leader=booster)

    async def post():
        return await bot_client.post(f"/bot/orders/{order.order_number}/progress", json={
            "booster_discord_id": booster.discord_id, "message": "Half way", "progress_percent": 50,
        })

    async def posted() -> int:
        return await db_session.scalar(select(func.count(OrderProgress.id)).where(OrderProgress.order_id == order.id))

    await _ok(post())
    changes, reason = NOT_ANY_MORE[why]
    for name, value in changes.items():
        setattr(booster, name, value)
    await db_session.commit()

    assert _refusal(await post()) == (403, reason)
    assert await posted() == 1


async def test_an_admin_sees_the_team_and_who_can_be_invited(build, admin_client, as_user, person):
    order, guest = await build(roles=FIVE), await person("Guest")

    team = await _ok(admin_client.get(f"/orders/{order.id}/team", params={"search": "Guest"}))

    assert (team["leader"], team["manager"]) == (False, True)
    assert str(guest.id) in [c["id"] for c in team["candidates"]]
    # The leader starts the team, not whoever helps to build it.
    assert _refusal(await admin_client.post(f"/orders/{order.id}/team/start")) == (403, "Only the team leader can do this")
    outsider = await as_user(guest).get(f"/orders/{order.id}/team")
    assert _refusal(outsider) == (403, "Not a member of this team")
    # The page of the order asks for the permission of the orders, and so does its team: test_who_may_act
    other = await person("Reader", "admin", admin_permissions=["MANAGE_CATALOG"])
    assert _refusal(await as_user(other).get(f"/orders/{order.id}/team"))[1].startswith("Your admin account has no permission to manage orders")


@pytest.mark.parametrize("by", ["leader", "admin"])
@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("answered", [True, False], ids=["a member", "an invitation"])
async def test_a_removal_is_told_to_discord_and_can_be_undone(
    answered, side, by, build, invited, as_user, bot_client, db_session, discord, booster_user, admin_user, person,
):
    order, guest = await build(roles=FIVE), await person("Guest")
    slot = await invited(order, guest)
    first = str(slot.id)
    if answered:
        await _ok(bot_client.post(f"/bot/assembly/accept/{first}"))
    who = booster_user if by == "leader" else admin_user
    discord.clear()

    if side == "web":
        await _ok(as_user(who).post(f"/orders/{order.id}/team/{first}/remove"))
        assert discord == [{
            "order_number": order.order_number, "action": "remove", "discord_id": guest.discord_id, "member_id": first,
            "by": who.discord_id,
        }]
    else:
        answer = await _ok(bot_client.post(f"/bot/orders/{order.order_number}/remove", json={
            "booster_discord_id": guest.discord_id, "removed_by_discord_id": who.discord_id,
        }))
        # The bot asked for it: it does the rest without a notice.
        assert answer == {"order_booster_id": first, "was_member": answered} and discord == []

    # Discord still reads who it was, to take the ticket away from them.
    gone = await _place(db_session, order, guest)
    assert (str(gone.id), gone.status) == (first, OrderBoosterStatus.REASSIGNED)
    group = await _ok(bot_client.get(f"/bot/orders/{order.order_number}/group"))
    assert [b["status"] for b in group["boosters"] if b["id"] == first] == ["reassigned"]
    assert group["free_roles"] == {"healer": 1, "mdps": 2, "rdps": 1}
    team = await _ok(as_user(booster_user).get(f"/orders/{order.id}/team"))
    assert first not in [m["id"] for m in team["members"]]
    again = await invited(order, guest)
    assert str(again.id) != first and again.status == OrderBoosterStatus.INVITED


@pytest.mark.parametrize("before", ["declined", "removed", "out of time"])
async def test_a_refused_invitation_keeps_the_place_of_before(
    before, build, invite, invited, as_user, bot_client, db_session, booster_user, person,
):
    """/invite saves the others that it invites: the refused ones must be as they were."""
    order, guest = await build(roles=FIVE, leads_as="tank"), await person("Guest")
    slot = await invited(order, guest)
    if before == "out of time":
        await _run_out(db_session, slot)
    else:
        by, action = (guest, "decline") if before == "declined" else (booster_user, "remove")
        await _ok(as_user(by).post(f"/orders/{order.id}/team/{slot.id}/{action}"))
    was = slot.status

    refused, = (await _ok(invite("discord", order, guest, "tank")))["errors"]

    assert refused["error"].startswith("No place is left for a Tank")
    kept = await _place(db_session, order, guest)
    assert kept is not None and (kept.id, kept.status) == (slot.id, was)


async def test_discord_hears_of_everything_that_the_web_does_to_a_team(
    build, invited, as_user, discord, booster_user, person,
):
    order, guest = await build(boosters=2, roles={"tank": 1, "healer": 1}), await person("Guest")
    path = f"/orders/{order.id}/team"

    async def heard(by, action, slot=None):
        discord.clear()
        await _ok(as_user(by).post(f"{path}/{slot.id}/{action}" if slot else f"{path}/{action}"))
        about = {"discord_id": guest.discord_id, "member_id": str(slot.id), "by": by.discord_id} if slot else {}
        assert discord == [{"order_number": order.order_number, "action": action, **about}]

    slot = await invited(order, guest)
    assert discord == [{
        "order_number": order.order_number, "action": "invite", "discord_id": guest.discord_id, "member_id": str(slot.id),
    }]
    await heard(guest, "decline", slot)
    slot = await invited(order, guest)
    await heard(guest, "accept", slot)
    await heard(guest, "leave", slot)
    slot = await invited(order, guest)
    await heard(guest, "accept", slot)
    await heard(booster_user, "start")


async def test_only_somebody_of_the_team_can_be_removed(build, bot_client, booster_user, person):
    order = await build(roles=FIVE)

    async def remove(user, by=booster_user.discord_id):
        return _refusal(await bot_client.post(f"/bot/orders/{order.order_number}/remove", json={
            "booster_discord_id": user.discord_id, "removed_by_discord_id": by,
        }))

    assert await remove(await person("Stranger")) == (404, "They are not in this team")
    assert await remove(booster_user) == (409, "The leader cannot be taken out: an admin has to choose another leader")
    assert await remove(booster_user, by="nobody") == (
        403, "Your Discord account has no profile on the website. Sign in there once and try again",
    )


@pytest.mark.parametrize("who", ["leader", "admin"])
async def test_a_suspended_account_builds_no_team_from_discord(who, build, invite, bot_client, db_session, person):
    """On the web their session is over. The bot has none."""
    leader = await person("Leader")
    order, guest = await build(roles=FIVE, leader=leader), await person("Guest")
    by = leader if who == "leader" else await person("Admin", "admin", admin_permissions=ALL_PERMISSIONS)
    await _ok(invite("discord", order, guest, by=by))
    by.is_banned = True
    await db_session.commit()

    invites = await invite("discord", order, await person("Other"), "rdps", by=by)
    removes = await bot_client.post(f"/bot/orders/{order.order_number}/remove", json={
        "booster_discord_id": guest.discord_id, "removed_by_discord_id": by.discord_id,
    })

    for answer in (invites, removes):
        assert _refusal(answer) == (403, "Your account has been suspended")
    assert {place.booster_id for place in await _slots(db_session, order)} == {leader.id, guest.id}


@pytest.mark.parametrize("side", SIDES)
async def test_the_team_of_a_cancelled_order_takes_nobody(side, build, invite, db_session, person):
    order = await build(roles=FIVE)
    order.status = OrderStatus.CANCELLED
    await db_session.commit()

    assert _refusal(await invite(side, order, await person("Guest"))) == (409, "This team is closed")


async def test_whoever_finds_their_role_taken_reads_which_ones_are_free(build, invited, bot_client, db_session, person):
    order, guest = await build(roles=FIVE), await person("Guest")
    slot = await invited(order, guest)
    db_session.add(OrderBooster(
        order_id=order.id, booster_id=(await person("Other")).id, role=BoosterRole.HEALER,
        status=OrderBoosterStatus.ACCEPTED,
    ))
    await db_session.commit()

    assert _refusal(await bot_client.post(f"/bot/assembly/accept/{slot.id}")) == (
        409, "The role Healer is fully filled (1/1). Free roles: Melee DPS, Ranged DPS. Ask for another invitation",
    )


async def test_a_refusal_says_why(build, invite, db_session, customer_user, advertiser_user, person):
    """The customer and the advertiser of an order cannot boost it, whatever roles they have."""
    order = await build(roles=FIVE, advertiser_id=advertiser_user.id)
    for user in (customer_user, advertiser_user):
        account = await db_session.get(User, user.id)
        account.roles = [*account.roles, "booster"]
    await db_session.commit()

    for user, reason in (
        (customer_user, "The customer cannot boost their own order"),
        (advertiser_user, "The advertiser of this order cannot boost it"),
    ):
        assert _refusal(await invite("web", order, user)) == (409, reason)
        refused, = (await _ok(invite("discord", order, user)))["errors"]
        assert refused == {"discord_id": user.discord_id, "error": reason}


# ------------------------------------------------------------------- answering


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("change, reason", [
    ({"is_banned": True}, "Your account has been suspended"),
    ({"roles": ["customer"]}, "You need the Booster role to join a team"),
], ids=["banned", "without the role"])
async def test_who_cannot_boost_any_more_does_not_accept(
    change, reason, side, build, invited, as_user, bot_client, db_session, person,
):
    order, guest = await build(roles=FIVE), await person("Guest")
    slot = await invited(order, guest)
    for name, value in change.items():
        setattr(guest, name, value)
    await db_session.commit()

    if side == "web":  # the session of the web stops them before
        assert (await as_user(guest).post(f"/orders/{order.id}/team/{slot.id}/accept")).status_code in (401, 403)
    else:
        assert _refusal(await bot_client.post(f"/bot/assembly/accept/{slot.id}")) == (403, reason)

    assert (await _place(db_session, order, guest)).status == OrderBoosterStatus.INVITED


async def test_an_admin_who_is_not_a_booster_any_more_does_not_accept(build, invited, as_user, db_session, person):
    """Their session of the web is still good: the team refuses them."""
    order, guest = await build(roles=FIVE), await person("Guest")
    slot = await invited(order, guest)
    guest.roles, guest.role = ["customer", "admin"], UserRole.ADMIN
    await db_session.commit()

    refused = await as_user(guest).post(f"/orders/{order.id}/team/{slot.id}/accept")

    assert _refusal(refused) == (403, "You need the Booster role to join a team")


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("before, reason", [
    ("accept", "You already accepted this invitation"),
    ("decline", "This invitation is over: it was declined or its time ran out"),
    ("remove", "This invitation was withdrawn, or you are no longer in the team"),
])
async def test_a_late_answer_says_what_happened(
    before, reason, side, build, invited, as_user, bot_client, booster_user, person,
):
    order, guest = await build(roles=FIVE), await person("Guest")
    slot = await invited(order, guest)
    by = booster_user if before == "remove" else guest
    await _ok(as_user(by).post(f"/orders/{order.id}/team/{slot.id}/{before}"))

    for answer in ("accept", "decline"):
        late = await (
            as_user(guest).post(f"/orders/{order.id}/team/{slot.id}/{answer}") if side == "web"
            else bot_client.post(f"/bot/assembly/{answer}/{slot.id}")
        )
        assert late.status_code in (400, 409) and _refusal(late)[1] == reason


async def test_an_invitation_that_was_replaced_says_it(build, invited, as_user, bot_client, person):
    """Its place is gone from the database: a new one has a new id."""
    order, guest = await build(roles=FIVE), await person("Guest")
    first = await invited(order, guest)
    await _ok(bot_client.post(f"/bot/assembly/decline/{first.id}"))
    await invited(order, guest)

    late = await bot_client.post(f"/bot/assembly/accept/{first.id}")

    assert _refusal(late) == (404, "This invitation no longer exists. If there is a newer one, use that")


# ------------------------------------------------------------------- what counts for the acceptance rate


@pytest.mark.parametrize("delivery, answered, rate", [
    ("sent", False, 0.5), ("dm_closed", False, 1.0), ("not_mentioned", False, 1.0), ("not_in_server", False, 1.0),
    ("failed", False, 1.0),
    (None, False, 1.0),  # the bot was off
    ("dm_closed", True, 0.5),  # they saw it on the web and said no
])
async def test_an_invitation_that_never_arrived_does_not_lower_the_rate(
    delivery, answered, rate, build, invited, as_user, bot_client, db_session, person,
):
    guest = await person("Guest")
    taken = await invited(await build(roles=FIVE), guest)
    await _ok(bot_client.post(f"/bot/assembly/accept/{taken.id}"))
    order = await build(roles=FIVE)
    slot = await invited(order, guest)
    if delivery:
        await _ok(bot_client.post(f"/bot/assembly/delivery/{slot.id}", json={"result": delivery}))
    if answered:
        await _ok(as_user(guest).post(f"/orders/{order.id}/team/{slot.id}/decline"))
    else:
        await _run_out(db_session, slot)
        await main.expire_assignments(db_session)
    assert (await _place(db_session, order, guest)).status == OrderBoosterStatus.DECLINED

    # The four places that say it.
    assert (await _ok(as_user(guest).get("/orders/my-performance")))["acceptance_rate"] == rate
    assert (await get_booster_ob_stats(db_session, guest.id))["acceptance_rate"] == rate
    report = await analytics_service.get_all_booster_performance(db_session)
    assert next(row for row in report if row["id"] == str(guest.id))["acceptance_rate"] == rate


async def test_the_places_use_the_same_rate(
    build, invited, bot_client, db_session, as_user, person,
):
    """Two boosters with one team each. The message to one of them did not arrive the second time."""
    people = [await person("Unlucky"), await person("Slow")]
    for user, delivery in zip(people, ("dm_closed", "sent")):
        done = await build(roles=FIVE)
        slot = await invited(done, user)
        await _ok(bot_client.post(f"/bot/assembly/accept/{slot.id}"))
        slot = await _place(db_session, done, user)
        slot.status, slot.completed_at, user.total_completed = OrderBoosterStatus.COMPLETED, _now(), 1
        missed = await invited(await build(roles=FIVE), user)
        await _ok(bot_client.post(f"/bot/assembly/delivery/{missed.id}", json={"result": delivery}))
        await _run_out(db_session, missed)
    await main.expire_assignments(db_session)

    unlucky, slow = [
        (await _ok(as_user(user).get("/orders/my-performance/places")))["acceptance_rate"]["place"]
        for user in people
    ]

    assert unlucky < slow


# ------------------------------------------------------------------- the time runs out with the bot off


async def test_the_backend_ends_the_invitations_to_a_team(
    build, invited, db_session, discord, as_user, bot_client, booster_user, person,
):
    order, guest = await build(roles=FIVE), await person("Guest")
    late, waiting = await invited(order, guest), await invited(order, await person("Waiting"), "rdps")
    await _run_out(db_session, late)
    discord.clear()

    await main.expire_assignments(db_session)

    statuses = {slot.id: slot.status for slot in await _slots(db_session, order)}
    assert statuses[late.id] == OrderBoosterStatus.DECLINED and statuses[waiting.id] == OrderBoosterStatus.INVITED
    assert discord == [{
        "order_number": order.order_number, "action": "expire", "discord_id": guest.discord_id,
        "member_id": str(late.id),
    }]
    await db_session.refresh(order)
    assert order.booster_id == booster_user.id and order.assembly_status == AssemblyStatus.ASSEMBLING
    team = await _ok(as_user(booster_user).get(f"/orders/{order.id}/team"))
    assert len(team["members"]) == 2 and team["free"] == {"healer": 1, "mdps": 2}
    discord.clear()
    await main.expire_assignments(db_session)
    assert discord == []


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("who", ["the same person", "somebody else"])
async def test_an_invitation_past_its_time_holds_no_place(
    who, side, build, invite, invited, as_user, db_session, booster_user, person,
):
    """Its minute may not have come yet: the leader does not have to guess what to do first."""
    order, guest = await build(boosters=2, roles={"tank": 1, "healer": 1}), await person("Guest")
    late = await invited(order, guest)
    late_id = late.id
    await _run_out(db_session, late)
    team = await _ok(as_user(booster_user).get(f"/orders/{order.id}/team"))
    assert len(team["members"]) == 1 and team["free"] == {"healer": 1} and team["candidates"]
    new = guest if who == "the same person" else await person("New")

    answer = await _ok(invite(side, order, new))

    assert not answer.get("errors")
    slot = await _place(db_session, order, new)
    assert slot.status == OrderBoosterStatus.INVITED and slot.id != late_id


async def test_the_leader_is_told_in_discord_even_if_the_bot_was_off(build, invited, bot_client, client, db_session, person):
    """The team keeps it until the bot says that it told them."""
    order = await build(roles=FIVE)
    late, declined = await invited(order, await person("Late")), await invited(order, await person("No"), "rdps")
    await _ok(bot_client.post(f"/bot/assembly/decline/{declined.id}"))
    await _run_out(db_session, late)
    await main.expire_assignments(db_session)
    path = f"/bot/assembly/expiry-told/{late.id}"

    async def untold() -> list[str]:
        group = await _ok(bot_client.get(f"/bot/orders/{order.order_number}/group"))
        return [place["id"] for place in group["boosters"] if place["expiry_untold"]]

    assert await untold() == await untold() == [str(late.id)]
    assert (await client.post(path)).status_code == 401
    # A full team looks for nobody.
    order.assembly_status = AssemblyStatus.READY
    await db_session.commit()
    assert await untold() == []
    order.assembly_status = AssemblyStatus.ASSEMBLING
    await db_session.commit()

    await _ok(bot_client.post(path))

    assert await untold() == []


@pytest.mark.parametrize("end", ["time", "button"])
async def test_an_invitation_to_a_cancelled_order_is_not_a_refusal(
    end, build, invited, as_user, bot_client, db_session, person,
):
    """The order takes the invitation back when it is cancelled: what comes later changes nothing."""
    order, guest = await build(roles=FIVE), await person("Guest")
    slot = await invited(order, guest)
    await _ok(bot_client.post(f"/bot/assembly/delivery/{slot.id}", json={"result": "sent"}))
    await _ok(bot_client.patch(f"/bot/orders/{order.order_number}", json={"status": "cancelled"}))
    if end == "time":
        await _run_out(db_session, slot)
        await main.expire_assignments(db_session)
    else:
        late = await bot_client.post(f"/bot/assembly/decline/{slot.id}")
        assert _refusal(late) == (400, "This invitation was withdrawn, or you are no longer in the team")

    over = await _place(db_session, order, guest)
    assert (over.status, over.expiry_untold) == (OrderBoosterStatus.REASSIGNED, False)  # nor a place to fill
    assert (await _ok(as_user(guest).get("/orders/my-performance")))["acceptance_rate"] is None


# ------------------------------------------------------------------- busy in another order


@pytest.mark.parametrize("side", SIDES)
async def test_whoever_is_busy_can_be_invited_and_the_leader_knows(
    side, build, invite, invited, as_user, bot_client, db_session, customer_user, booster_user, test_service, person,
):
    busy, order = await person("Busy one"), await build(roles=FIVE)
    await person("Busy none")
    await _ok(bot_client.post(f"/bot/assembly/accept/{(await invited(await build(roles=FIVE), busy)).id}"))
    await invited(await build(roles=FIVE), busy)  # not accepted: they are not in it
    started, finished = (_new_order(customer_user.id, test_service.id, ends_in_seconds=None) for _ in range(2))
    for solo, status in ((started, OrderStatus.IN_PROGRESS), (finished, OrderStatus.COMPLETED)):
        solo.status, solo.booster_id = status, busy.id  # as Discord left them: without a place
    db_session.add_all([started, finished])
    await db_session.commit()

    team = await _ok(as_user(booster_user).get(f"/orders/{order.id}/team", params={"search": "Busy"}))
    answer = await _ok(invite(side, order, busy))

    assert {c["name"]: c["open_orders"] for c in team["candidates"]} == {"Busy one": 2, "Busy none": 0}
    if side == "discord":
        assert answer["invited"][0]["open_orders"] == 2


# ------------------------------------------------------------------- boosters without an account


def _member(discord_id: str, *roles: str, **user) -> dict:
    return {"user": {"id": discord_id, "username": f"user-{discord_id}", "avatar": None, **user}, "roles": list(roles)}


async def test_a_booster_of_the_server_without_an_account_gets_one(
    monkeypatch, build, invite, db_session, booster_user,
):
    from app.services import auth

    monkeypatch.setattr(auth.settings, "booster_role_id", "50")
    monkeypatch.setattr(auth.settings, "admin_role_id", "40")
    # Everybody who has an account keeps out of the way: the pass takes the roles of whoever is not in the list.
    known = {user.discord_id: _member(user.discord_id, *(["50"] if "booster" in user.roles else []))
             for user in await db_session.scalars(select(User))}
    new = {
        "701": _member("701", "50", avatar="abc"), "702": _member("702"),
        "703": _member("703", "50", bot=True), "704": _member("704", "40", "50"),
    }

    await main.sync_guild_roles(db_session, {**known, **new})
    await main.sync_guild_roles(db_session, {**known, **new})  # once each

    created = {user.discord_id: user for user in await db_session.scalars(
        select(User).where(User.discord_id.in_(new)).execution_options(populate_existing=True)
    )}
    assert created.keys() == {"701", "704"}
    ana = created["701"]
    assert (ana.discord_username, ana.roles, ana.role, ana.is_guild_member) == (
        "user-701", ["customer", "booster"], UserRole.BOOSTER, True,
    )
    assert ana.discord_avatar == "https://cdn.discordapp.com/avatars/701/abc.png"
    assert created["704"].roles == ["customer", "booster", "admin"]
    leader = await db_session.get(User, booster_user.id)
    assert "booster" in leader.roles
    order = await build(roles=FIVE)
    for side, discord_id, role in (("web", "701", "healer"), ("discord", "704", "rdps")):
        answer = await _ok(invite(side, order, created[discord_id], role))
        assert not answer.get("errors")


async def test_somebody_without_an_account_reads_what_to_do(build, bot_client, booster_user):
    order = await build(roles=FIVE)

    answer = await _ok(bot_client.post(f"/bot/orders/{order.order_number}/invite", json={
        "booster_discord_ids": ["705"], "invited_by_discord_id": booster_user.discord_id,
    }))

    assert answer["errors"] == [{"discord_id": "705", "error": (
        "Profile not found on the website. It is created a few minutes after they get the Booster role, "
        "or when they sign in there once"
    )}]


# ------------------------------------------------------------------- the migration

MIGRATION = MIGRATIONS / "058_team_invitations.py"


def _in_migration(name: str) -> str:
    source = MIGRATION.read_text(encoding="utf-8")
    return re.search(rf'^{name} = """(.+?)"""|^{name} = "(.+)"$', source, re.MULTILINE | re.DOTALL).group(1, 2)[0] \
        or re.search(rf'^{name} = "(.+)"$', source, re.MULTILINE).group(1)


async def test_the_migration_gives_each_leader_the_role_of_their_roll(build, invited, db_session, booster_user, person):
    order = await build(roles=FIVE, leads_as="rdps")
    guest = await person("Guest")
    await invited(order, guest)
    old = await build(boosters=2, leads_as=None)
    for statement in _in_migration("DROP_COLUMNS").split(";"):
        await db_session.execute(text(statement))

    for name in ("ADD_COLUMNS", "GIVE_ROLE_OF_THE_ROLL"):
        for statement in _in_migration(name).split(";"):
            await db_session.execute(text(statement))

    saved = {
        (row.order_id, row.booster_id): (row.game_role, row.invited_by_id, row.delivery, row.expiry_untold)
        for row in await db_session.execute(text("SELECT * FROM order_boosters"))
    }
    assert saved[order.id, booster_user.id] == ("rdps", None, None, False)
    assert saved[order.id, guest.id] == (None, None, None, False)
    assert saved[old.id, booster_user.id] == (None, None, None, False)


def test_the_migration_comes_after_the_last_one():
    assert _in_migration("down_revision") == "057_order_bundle"
    others = [f.read_text(encoding="utf-8") for f in MIGRATION.parent.glob("*.py") if f != MIGRATION]
    assert not any('down_revision = "057_order_bundle"' in other for other in others)
