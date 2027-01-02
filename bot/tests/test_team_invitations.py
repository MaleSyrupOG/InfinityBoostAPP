"""An invitation made on the web reaches Discord, the backend hears how it ended, and what was missed is repaired.

The webhook, the cog, the buttons and the API client are the real ones. Only Discord and the network are not.
"""
import json
import re
from types import SimpleNamespace

import aiohttp
import discord
import pytest

import webhook_handlers
from cogs.recruitment import InvitationButton, RecruitmentCog
from cogs.tickets import OrderRollView
from config import Config
from discord.ext import tasks
from roll_embed import countdown
from shared_api import SharedAPIClient
from tests.fakes import FakeChannel, FakeMember, FakeReply, embed_fields, forbidden, iso_in

NUMBER = "WOW-0001"
LEAD, GUEST, MATE = (f"{n}{n}{n}{n}{n}{n}{n}{n}-1111-4111-8111-111111111111" for n in "abc")
DOWN = None
MY_ORDERS = "https://app.test/booster/orders"


def place(id, discord_id, role, status, **changes) -> dict:
    """A place of the team as team_state sends it (backend/app/services/team_sync.py)."""
    return {
        "id": id, "booster_id": f"b-{discord_id}", "discord_id": discord_id, "discord_username": f"user-{discord_id}",
        "role": role, "plays": role, "status": status, "invited_by": None, "delivery": None,
        "invitation_expires_at": None, "expiry_untold": False, **changes,
    }


def invited(id=GUEST, discord_id="333", role="healer", **changes) -> dict:
    return {**place(id, discord_id, role, "invited"), "invited_by": "Ana", "invitation_expires_at": iso_in(1800), **changes}


def discord_down():
    return discord.HTTPException(SimpleNamespace(status=500, reason="Server Error"), "try again")


class Backend:
    """The API that the real client talks to. It keeps one team, and what it was asked."""

    def __init__(self) -> None:
        self.places = [place(LEAD, "111", "lead", "active", plays="tank")]
        self.joined: set[str] = set()  # the places of whoever accepted at some moment
        self.team = {
            "order_number": NUMBER, "status": "confirmed", "required_boosters": 5, "assembly_status": "assembling",
            "assembly_timeout_at": None, "filled_slots": 1, "created_at": iso_in(-3600), "discord_channel_id": "70", "started_at": None,
            "remaining_slots": 4, "is_ready": False, "customer_discord_id": "222",
            "role_template_override": {"tank": 1, "healer": 1, "mdps": 2, "rdps": 1},
            "free_roles": {"healer": 1, "mdps": 2, "rdps": 1},
            "order": {
                "service_name": "Heroic Raid", "total_gold": 100000, "needs_price": False, "paid_with_balance": False,
                "required_boosters": 5, "notes": None, "character_name": "Thrall", "character_realm": "Draenor",
                "region": "eu", "faction": "horde", "scheduled_for": None, "estimated_minutes": 90, "payout_per_booster": 13000,
                "role_breakdown": {"tank": {"required": 1, "filled": 1}, "healer": {"required": 1, "filled": 0}},
            },
        }
        self.answers: dict[str, tuple | None] = {}
        self.asked: list[tuple] = []

    def _answer(self, method, path, body):
        self.asked.append((method, path, body))
        if path in self.answers:
            answer = self.answers[path]
            return answer() if callable(answer) else answer
        if path == "/bot/assembly/teams":
            return 200, {"teams": [self.state()]}
        if path == f"/bot/orders/{NUMBER}/group":
            return 200, self.state()
        if path.startswith("/bot/permission?permission=MANAGE_ORDERS&"):
            return 200, {"allowed": True}
        delivery = re.fullmatch(r"/bot/assembly/delivery/(.+)", path)
        if delivery:
            for each in self.places:
                if each["id"] == delivery[1]:
                    each["delivery"] = body["result"]
            return 200, {"delivery": body["result"]}
        told = re.fullmatch(r"/bot/assembly/expiry-told/(.+)", path)
        if told:
            for each in self.places:
                if each["id"] == told[1]:
                    each["expiry_untold"] = False
            return 200, {"success": True}
        raise AssertionError(f"The API has no {method} {path}")

    def state(self):
        self.joined |= {each["id"] for each in self.places if each["status"] in ("accepted", "active")}
        places = [{"joined": each["id"] in self.joined, **each} for each in self.places]
        return json.loads(json.dumps({**self.team, "boosters": places}))  # what travels, not the same objects

    @property
    def session(self):
        def request(method):
            def send(path, json=None, **kwargs):
                answer = self._answer(method, path, json)
                if answer is DOWN:
                    raise aiohttp.ClientConnectionError("no route")
                return FakeReply(*answer)
            return send
        return SimpleNamespace(get=request("get"), post=request("post"))

    @property
    def deliveries(self) -> list[tuple[str, str]]:
        return [(path.rsplit("/", 1)[1], body["result"]) for _, path, body in self.asked if "/delivery/" in path]


@pytest.fixture
def backend(fake_bot):
    api = Backend()
    fake_bot.shared_api = SharedAPIClient(SimpleNamespace(api_client=SimpleNamespace(session=api.session)))
    return api


@pytest.fixture
def start(fake_bot, backend, monkeypatch):
    """The bot starts, or starts again: a cog that remembers nothing."""
    monkeypatch.setattr(tasks.Loop, "start", lambda self, *args, **kwargs: None)

    def new() -> RecruitmentCog:
        fake_bot.cogs["RecruitmentCog"] = cog = RecruitmentCog(fake_bot)
        return cog
    return new


@pytest.fixture
def cog(start):
    return start()


@pytest.fixture
def guest(fake_guild):
    return fake_guild.add_member(FakeMember(333, "Bea", role_ids=(50,)))


@pytest.fixture
def ticket(fake_guild, booster_member, customer_member):
    """The ticket of the order as the bot opens it: the leader, the customer and the admins are in it."""
    channel = fake_guild.add_channel(FakeChannel(id=70, name="order-wow-0001"))
    for target in (booster_member, customer_member, fake_guild.get_role(40)):
        channel.overwrites[target] = discord.PermissionOverwrite(read_messages=True, send_messages=True)
    return channel


@pytest.fixture
def web(fake_bot, cog, monkeypatch):
    """A change made on the web: the backend posts it to the webhook. Tells the status of the answer."""
    monkeypatch.setattr(webhook_handlers, "_bot", fake_bot)
    monkeypatch.setattr(Config, "BOT_API_KEY", "test-key")

    async def post(action, discord_id="333", member_id=GUEST, **more):
        async def body():
            about = {"discord_id": discord_id, "member_id": member_id} if member_id else {}
            return {"order_number": NUMBER, "action": action, **about, **more}

        return (await webhook_handlers.handle_team_update(
            SimpleNamespace(headers={"X-Bot-Key": "test-key"}, json=body)
        )).status
    return post


async def follow(cog):
    """One pass of the 15-second check of the teams."""
    await cog.follow_teams_task.coro(cog)


def buttons(message) -> list[str]:
    return [child.custom_id for row in message.components for child in row.children]


# ------------------------------------------------------------------- from the web to the private message


async def test_an_invitation_of_the_web_arrives(web, backend, guest, ticket):
    backend.places.append(invited())

    assert await web("invite") == 200

    message, = guest.dm_channel
    assert message.embed.title == "👥 Team Invitation — Healer"
    expires = backend.places[1]["invitation_expires_at"]
    assert message.embed.description == (
        f"**Ana** invites you to join order **WOW-0001**.\nExpires {countdown(expires)}"
    )
    assert embed_fields(message.embed) == {
        "Service": "Heroic Raid", "Character": "Thrall-Draenor", "Region": "EU Horde", "Your Role": "⚕️ Healer",
        "Your Payout": "13,000g each", "Total": "100,000g", "Expected Duration": "~1h 30m",
        "Team": "Tank: 1/1 | Healer: 0/1", "On the Website": f"Accept or decline in [My Orders]({MY_ORDERS})",
    }
    assert buttons(message) == [f"invite:accept:{GUEST}:333", f"invite:decline:{GUEST}:333"]
    assert backend.deliveries == [(GUEST, "sent")]
    assert "Bea" not in str(ticket.permissions)  # the ticket is for whoever accepts


async def test_the_same_notice_twice_is_one_message(web, backend, cog, guest):
    backend.places.append(invited())

    await web("invite")
    await web("invite")
    await follow(cog)

    assert len(guest.dm_channel) == 1 and backend.deliveries == [(GUEST, "sent")]


@pytest.mark.parametrize("what, result", [
    ("dm_closed", "dm_closed"), ("not_in_server", "not_in_server"), ("discord_down", "failed"),
])
async def test_the_backend_hears_how_the_message_ended(what, result, web, backend, guest, fake_guild, orders_channel):
    backend.places.append(invited())
    if what == "not_in_server":
        del fake_guild.members[guest.id]
    else:
        guest.dm_error = forbidden() if what == "dm_closed" else discord_down()

    assert await web("invite") == 200  # the notice was attended: the result says the rest

    assert backend.deliveries == [(GUEST, result)]
    if what != "dm_closed":
        assert orders_channel.sent == []
        return
    # As with whoever wins a solo roll: a mention, for as long as they can answer.
    called, = orders_channel.sent
    expires = backend.places[1]["invitation_expires_at"]
    assert called.content == (
        f"<@333> **Ana** invites you to order **WOW-0001** as Healer. Accept or decline before it expires "
        f"{countdown(expires)}: {MY_ORDERS}"
    )
    assert called.sent_with["allowed_mentions"].users == [guest]
    assert 1795 <= called.sent_with["delete_after"] <= 1800


@pytest.mark.parametrize("channel", ["none", "closed to the bot"])
async def test_nobody_says_that_they_were_mentioned_if_they_were_not(
    channel, web, backend, cog, guest, orders_channel, monkeypatch, command, booster_member,
):
    backend.places.append(invited())
    guest.dm_error, tries = forbidden(), []

    async def send(*args, **kwargs):
        tries.append(args)
        raise forbidden()

    monkeypatch.setattr(orders_channel, "send", send)
    if channel == "none":
        monkeypatch.setattr(Config, "ORDER_CHANNEL_ID", None)
    backend.answers[f"/bot/orders/{NUMBER}/invite"] = an_answer((GUEST, "333", "healer", 0))

    said, = await command("invite", booster_member, "<@333> healer")
    await follow(cog)

    assert backend.deliveries == [(GUEST, "not_mentioned")]
    assert len(tries) == (0 if channel == "none" else 1)
    assert said.split("\n")[1:] == [
        "Private messages closed: <@333>. I could not mention them either: "
        "tell them to answer in [My Orders](https://app.test/booster/orders) on the website.",
    ]


async def test_a_mention_that_failed_for_a_moment_is_tried_again(web, backend, cog, guest, orders_channel, monkeypatch):
    backend.places.append(invited())
    guest.dm_error, real, tries = forbidden(), orders_channel.send, []

    async def send(*args, **kwargs):
        tries.append(args)
        if len(tries) == 1:
            raise discord_down()
        return await real(*args, **kwargs)

    monkeypatch.setattr(orders_channel, "send", send)

    await web("invite")
    for _ in range(3):
        await follow(cog)

    assert backend.deliveries == [(GUEST, "failed"), (GUEST, "dm_closed")]
    assert len(orders_channel.sent) == 1


async def test_a_team_that_cannot_be_read_is_not_taken_as_done(web, backend, cog, guest):
    backend.places.append(invited())
    backend.answers[f"/bot/orders/{NUMBER}/group"] = DOWN

    with pytest.raises(RuntimeError):
        await web("invite")
    assert guest.dm_channel == []

    del backend.answers[f"/bot/orders/{NUMBER}/group"]
    await follow(cog)
    assert len(guest.dm_channel) == 1


async def test_an_old_notice_does_not_invite_whoever_is_out(web, backend, guest):
    backend.places.append(invited(status="reassigned"))

    assert await web("invite") == 200

    assert guest.dm_channel == [] and backend.deliveries == []


# ------------------------------------------------------------------- what the bot missed


@pytest.mark.parametrize("before, sends", [
    (None, True), ("failed", True), ("sent", False), ("dm_closed", False),
])
async def test_an_invitation_made_with_the_bot_off_is_sent_when_it_starts(before, sends, cog, backend, guest):
    backend.places.append(invited(delivery=before))

    for _ in range(3):
        await follow(cog)

    assert len(guest.dm_channel) == (1 if sends else 0)
    assert backend.deliveries == ([(GUEST, "sent")] if sends else [])


async def test_a_message_that_is_there_is_not_sent_again(start, backend, guest):
    """The bot stopped between sending it and saying so."""
    backend.places.append(invited())
    await follow(start())
    backend.places[1]["delivery"] = None

    await follow(start())

    assert len(guest.dm_channel) == 1 and backend.deliveries == [(GUEST, "sent")] * 2


async def test_a_result_that_did_not_reach_the_backend_is_said_again_without_calling_twice(
    cog, backend, guest, orders_channel,
):
    backend.places.append(invited())
    guest.dm_error = forbidden()
    backend.answers[f"/bot/assembly/delivery/{GUEST}"] = DOWN
    await follow(cog)
    del backend.answers[f"/bot/assembly/delivery/{GUEST}"]

    await follow(cog)
    await follow(cog)

    assert len(orders_channel.sent) == 1
    assert backend.places[1]["delivery"] == "dm_closed"


async def test_an_invitation_past_its_time_is_not_sent_and_holds_no_place(cog, backend, guest, ticket):
    """The backend ends it within a minute. Until then it is only a name in the list."""
    backend.places.append(invited(invitation_expires_at=iso_in(-5)))

    await follow(cog)

    assert guest.dm_channel == [] and backend.deliveries == []
    assert "user-333" not in ticket.sent[-1].embed.description
    assert "**2.** Free · Healer" in ticket.sent[-1].embed.description


async def test_whoever_joins_the_server_later_gets_it(cog, backend, fake_guild, monkeypatch):
    backend.places.append(invited())
    await follow(cog)
    assert backend.deliveries == [(GUEST, "not_in_server")]
    asked = []

    async def fetch_member(member_id):
        asked.append(member_id)

    monkeypatch.setattr(fake_guild, "fetch_member", fetch_member)
    await follow(cog)
    assert asked == []  # the bot hears of whoever joins: it does not have to ask on every pass

    guest = fake_guild.add_member(FakeMember(333, "Bea"))
    await follow(cog)

    assert len(guest.dm_channel) == 1 and backend.deliveries[1:] == [(GUEST, "sent")]


async def test_a_quiet_team_costs_one_request(cog, backend, guest, ticket):
    backend.places.append(invited(delivery="sent"))
    await follow(cog)
    backend.asked.clear()

    await follow(cog)

    assert [path for _, path, _ in backend.asked] == ["/bot/assembly/teams"]


async def test_one_team_that_fails_does_not_stop_the_rest(cog, backend, guest, monkeypatch):
    backend.places.append(invited())
    broken = {**backend.state(), "order_number": "WOW-0009"}
    backend.answers["/bot/assembly/teams"] = (200, {"teams": [broken, backend.state()]})
    backend.answers["/bot/orders/WOW-0009/group"] = (200, {"nothing": "useful"})

    await follow(cog)

    assert len(guest.dm_channel) == 1


async def test_the_ticket_follows_the_team(cog, backend, guest, ticket, fake_guild, booster_member, customer_member):
    """They answered or left on the web, and the bot was off."""
    gone = fake_guild.add_member(FakeMember(444, "Gone"))
    helper = fake_guild.add_member(FakeMember(555, "Helper"))
    for member in (gone, helper):  # an admin added the helper by hand
        await ticket.set_permissions(member, read_messages=True)
    backend.places += [
        place(GUEST, "333", "healer", "accepted"), place(MATE, "444", "rdps", "reassigned"),
        place("d" * 36, "999999", "mdps", "accepted"),  # not in the server any more
    ]
    before = {target: ticket.overwrites[target] for target in (booster_member, customer_member, helper, fake_guild.get_role(40))}

    await follow(cog)

    assert ticket.overwrites_for(guest).read_messages and ticket.overwrites_for(guest).send_messages
    assert gone not in ticket.overwrites
    assert {target: ticket.overwrites.get(target) for target in before} == before

    # An admin lets them in again by hand, and the team changes: the bot does not argue.
    await ticket.set_permissions(gone, read_messages=True)
    backend.places[1]["status"] = "active"
    await follow(cog)
    assert gone in ticket.overwrites


@pytest.mark.parametrize("status", ["invited", "declined"])
async def test_whoever_was_removed_and_invited_again_loses_the_ticket_until_they_accept(
    status, web, cog, backend, guest, ticket,
):
    """The new invitation takes the place of the old one: nothing else says that they were removed."""
    await ticket.set_permissions(guest, read_messages=True)
    backend.places.append(invited(MATE, status=status))

    await follow(cog)
    assert guest not in ticket.overwrites

    # They come in like anybody else, and lose it again if they are removed.
    backend.places[1]["status"] = "accepted"
    await web("accept", member_id=MATE)
    assert ticket.overwrites_for(guest).read_messages
    backend.places[1]["status"] = "reassigned"
    await web("remove", member_id=MATE)
    assert guest not in ticket.overwrites


async def test_the_ticket_that_opens_later_lets_in_whoever_is_in_the_team(cog, backend, guest, fake_guild):
    backend.places.append(place(GUEST, "333", "healer", "accepted"))
    await follow(cog)

    channel = fake_guild.add_channel(FakeChannel(id=70, name="order-wow-0001"))
    await follow(cog)

    assert channel.overwrites_for(guest).read_messages


@pytest.mark.parametrize("error, again", [(discord_down, True), (forbidden, False)], ids=["it can pass", "not allowed"])
async def test_a_ticket_that_could_not_be_changed_is_tried_again(
    error, again, cog, backend, guest, ticket, monkeypatch,
):
    backend.places.append(place(GUEST, "333", "healer", "accepted"))
    tries, real = [], ticket.set_permissions

    async def set_permissions(target, **kwargs):
        tries.append(target)
        if len(tries) == 1:
            raise error()
        await real(target, **kwargs)

    monkeypatch.setattr(ticket, "set_permissions", set_permissions)

    for _ in range(3):
        await follow(cog)

    assert len(tries) == (2 if again else 1)
    assert bool(ticket.overwrites_for(guest).read_messages) is again


# ------------------------------------------------------------------- somebody who is not in the server


@pytest.fixture
def gone(fake_bot, ticket):
    """They were in the team and left the server. Discord keeps their permission, and shows it with only their id."""
    fake_bot.users[444] = FakeMember(444, "Gone")
    ticket.overwrites[discord.Object(444, type=discord.User)] = discord.PermissionOverwrite(read_messages=True)

    def reads() -> bool:
        return bool(ticket.overwrites_for(discord.Object(444)).read_messages)
    return reads


@pytest.mark.parametrize("status", ["reassigned", "declined", "invited"])
async def test_whoever_left_the_server_loses_the_ticket_too(status, cog, backend, ticket, gone, fake_guild):
    """They would read it again if they came back."""
    backend.places.append(invited(MATE, "444", status=status))

    await follow(cog)

    assert not gone()
    # An admin lets them in again by hand when they are back: the bot does not argue.
    back = fake_guild.add_member(FakeMember(444, "Gone"))
    await ticket.set_permissions(back, read_messages=True)
    backend.places[0]["status"] = "accepted"
    await follow(cog)
    assert gone()


@pytest.mark.parametrize("where", ["looking for them", "taking it away"])
@pytest.mark.parametrize("error", [discord_down, forbidden], ids=["it can pass", "not allowed"])
async def test_it_is_only_done_when_the_permission_is_gone(error, where, cog, backend, ticket, gone, fake_bot, monkeypatch):
    backend.places.append(place(MATE, "444", "rdps", "reassigned"))
    what, name = (fake_bot, "fetch_user") if where == "looking for them" else (ticket, "set_permissions")

    async def fail(*args, **kwargs):
        raise error()

    with monkeypatch.context() as broken:
        broken.setattr(what, name, fail)
        await follow(cog)
        assert gone()

    if error is forbidden:  # it would fail on every pass: the next change of the team tries again
        backend.places[0]["status"] = "accepted"
    await follow(cog)

    assert not gone()


async def test_an_account_that_no_longer_exists_does_not_stop_the_others(cog, backend, ticket, gone, guest, fake_bot):
    fake_bot.users.clear()
    await ticket.set_permissions(guest, read_messages=True)
    backend.places += [place(MATE, "444", "rdps", "reassigned"), place(GUEST, "333", "healer", "reassigned")]

    await follow(cog)

    assert guest not in ticket.overwrites


# ------------------------------------------------------------------- the message says how it ended


ENDS = [
    ("accept", "accepted", "✅ You accepted this invitation on the website. The order is in My Orders."),
    ("decline", "declined", "↩️ You declined this invitation on the website."),
    ("remove", "reassigned", "🚫 This invitation was withdrawn."),
    ("expire", "declined", "⌛ Your time to answer this invitation ran out."),
]


@pytest.mark.parametrize("restarted", [False, True])
@pytest.mark.parametrize("action, status, text", ENDS, ids=[end[0] for end in ENDS])
async def test_the_buttons_go_away_and_the_message_says_why(
    action, status, text, restarted, web, start, backend, guest, ticket,
):
    backend.places.append(invited())
    await web("invite")
    backend.places[1]["status"] = status
    if restarted:
        start()

    assert await web(action) == 200

    message, = guest.dm_channel
    assert (message.content, message.view) == (text, None)


@pytest.mark.parametrize("status, text", [
    ("accepted", ENDS[0][2]), ("reassigned", ENDS[2][2]),
    ("declined", "This invitation is over: it was declined or its time ran out."),
])
@pytest.mark.parametrize("restarted", [False, True])
@pytest.mark.parametrize("team", ["assembling", "in_progress"])
async def test_an_end_that_nobody_told_is_seen_by_the_check(team, restarted, status, text, start, backend, guest):
    backend.places.append(invited())
    await follow(cog := start())
    backend.places[1]["status"] = status
    backend.team["assembly_status"] = team  # the leader started it on the web

    await follow(start() if restarted else cog)

    message, = guest.dm_channel
    assert (message.content, message.view) == (text, None)


async def test_a_restart_does_not_look_for_messages_of_days_ago(start, backend, guest, monkeypatch):
    """Discord limits how many private channels the bot opens, and every restart would open one for each booster."""
    backend.places.append(place(GUEST, "333", "healer", "active", invitation_expires_at=iso_in(-2 * 86400)))
    backend.team["assembly_status"] = "in_progress"
    looked, real = [], guest.history

    def history(limit):
        looked.append(limit)
        return real(limit)

    monkeypatch.setattr(guest, "history", history)

    await follow(start())

    assert looked == []


async def test_a_newer_invitation_takes_the_buttons_of_the_old_one(web, backend, guest):
    backend.places.append(invited())
    await web("invite")
    backend.places[1] = invited(MATE, role="rdps")

    await web("invite", member_id=MATE)

    old, new = guest.dm_channel
    assert (old.content, old.view) == ("There is a newer invitation to this order.", None)
    assert buttons(new)[0] == f"invite:accept:{MATE}:333"


@pytest.mark.parametrize("bot", ["hears it", "misses it", "is off", "cannot say that it told them"])
async def test_the_leader_hears_once_of_an_invitation_that_expired(
    bot, web, cog, start, backend, guest, ticket, booster_member,
):
    backend.places.append(invited())
    await web("invite")
    backend.places[1] |= {"status": "declined", "expiry_untold": True}
    if bot == "cannot say that it told them":
        backend.answers[f"/bot/assembly/expiry-told/{GUEST}"] = DOWN

    if bot == "hears it":
        await web("expire")
    elif bot == "is off":
        cog = start()
    for _ in range(2):
        await follow(cog)
    backend.answers.clear()
    await follow(cog)
    await follow(start())

    assert [message.content for message in ticket.sent].count("Invitation to **user-333** has expired.") == 1
    told, = booster_member.dms
    assert told["content"] == (
        "Invitation to **user-333** for order **WOW-0001** has expired. Use `/invite` to invite a replacement."
    )
    assert len(guest.dm_channel) == 1  # theirs says it already
    assert not backend.places[1]["expiry_untold"]


@pytest.mark.parametrize("error, tries", [(discord_down, 2), (forbidden, 1)], ids=["it can pass", "not allowed"])
async def test_an_expiry_that_the_ticket_did_not_take(error, tries, cog, backend, ticket, booster_member, monkeypatch):
    """Tried again only if that can help, and the leader is told once."""
    backend.places.append(invited(status="declined", expiry_untold=True))
    real, asked = ticket.send, []

    async def send(content=None, **kwargs):
        if content:
            asked.append(content)
            if len(asked) == 1:
                raise error()
        return await real(content, **kwargs)

    monkeypatch.setattr(ticket, "send", send)

    for _ in range(3):
        await follow(cog)

    assert len(asked) == tries and len(booster_member.dms) == 1
    assert not backend.places[1]["expiry_untold"]


# ------------------------------------------------------------------- the buttons


@pytest.fixture
def press(fake_bot, cog, web, backend, guest):
    """Somebody presses a button of their invitation, and the one of its question. Tells what they read in private."""
    async def run(action, message, answer, by=None):
        said, questions = [], []
        backend.answers[f"/bot/assembly/{action}/{GUEST}"] = answer

        async def send(content=None, **kwargs):
            assert kwargs == {"ephemeral": True}
            said.append(content)

        async def defer(**kwargs):
            assert said == []

        async def ask(content, *, view, ephemeral):
            questions.append(view)

        async def take_off(view):
            return None

        event = SimpleNamespace(
            user=by or guest, client=fake_bot, message=message, response=SimpleNamespace(defer=defer, send_message=ask),
            followup=SimpleNamespace(send=send), edit_original_response=take_off,
        )
        await InvitationButton(action, GUEST, "333").callback(event)
        assert len(questions) == (action == "decline")  # what it says: test_asks_first.py
        for view in questions:
            await view.children[0].callback(event)
        return said
    return run


@pytest.fixture
async def message(web, backend, guest):
    backend.places.append(invited())
    await web("invite")
    return guest.dm_channel[-1]


@pytest.mark.parametrize("action", ["accept", "decline"])
@pytest.mark.parametrize("answer", [DOWN, (500, {"detail": "Internal server error"}), (429, {"detail": "Slow down"})],
                         ids=["no connection", "error", "too many requests"])
async def test_a_momentary_failure_keeps_the_buttons(answer, action, press, message):
    said = await press(action, message, answer)

    assert said == ["The server does not answer. Try again, or use the website."]
    assert len(buttons(message)) == 2 and message.edits == []


@pytest.mark.parametrize("action", ["accept", "decline"])
@pytest.mark.parametrize("status, detail, reason", [
    (409, {"message": "You already accepted this invitation", "order_number": NUMBER}, "You already accepted this invitation"),
    (403, {"message": "Your account has been suspended", "order_number": NUMBER}, "Your account has been suspended"),
    (404, "This invitation no longer exists. If there is a newer one, use that",
     "This invitation no longer exists. If there is a newer one, use that"),
])
async def test_a_refusal_says_the_real_reason(status, detail, reason, action, press, message):
    said = await press(action, message, (status, {"detail": detail}))

    assert said == [reason]
    assert (message.content, message.view) == (reason, None)


async def test_accepting_in_discord_opens_the_ticket(press, message, backend, guest, ticket):
    backend.places[1]["status"] = "accepted"
    backend.team["assembly_status"] = "ready"

    said = await press("accept", message, (200, {
        "order_booster_id": GUEST, "order_number": NUMBER, "role": "healer", "filled_slots": 5, "required_boosters": 5,
        "group_ready": True,
    }))

    assert said == ["You have accepted the invitation."]
    assert message.view is None and message.embed.title == "Accepted — ⚕️ Healer"
    assert message.content is None  # they accepted here, not on the website
    assert ticket.overwrites_for(guest).read_messages
    posted = [m.content or m.embed.title for m in ticket.sent]
    assert "<@333> has accepted the invitation and joined the team." in posted and "👥 Team Ready" in posted


@pytest.mark.parametrize("action, status", [("accept", "accepted"), ("decline", "declined")])
async def test_the_check_in_the_middle_of_an_answer_does_not_say_that_it_was_on_the_website(
    action, status, press, message, backend, cog, monkeypatch,
):
    name = f"{action}_invitation"
    real = getattr(cog.api, name)

    async def ask(member_id):
        answer = await real(member_id)
        backend.places[1]["status"] = status
        await follow(cog)  # the API has it already, and the message still shows its buttons
        return answer

    monkeypatch.setattr(cog.api, name, ask)

    await press(action, message, (200, {"order_number": NUMBER, "role": "healer", "filled_slots": 2, "required_boosters": 5}))

    assert (message.content, message.view) == (None, None)
    assert message.embed.footer.text == f"You {status} this invitation"


async def test_declining_in_discord_tells_the_leader(press, message, backend, ticket, booster_member):
    backend.places[1]["status"] = "declined"

    said = await press("decline", message, (200, {"order_number": NUMBER, "status": "declined"}))

    assert said == ["You have declined the invitation."]
    assert message.view is None and message.embed.title == "Declined — Healer"
    assert "Bea declined the invitation for order **WOW-0001**" in booster_member.dms[0]["content"]


async def test_only_whoever_was_invited_answers(press, message, booster_member, backend):
    said = await press("accept", message, (200, {}), by=booster_member)

    assert said == ["This invitation is not for you."] and len(buttons(message)) == 2
    assert not [path for _, path, _ in backend.asked if "/accept/" in path]


# ------------------------------------------------------------------- the commands


@pytest.fixture
def command(cog, fake_guild, ticket):
    """Run a command in the ticket. Tells what whoever wrote it reads."""
    async def run(name, member, *args, channel=ticket):
        said = []

        async def defer(**kwargs):
            assert kwargs == {"ephemeral": True}

        async def send(content=None, **kwargs):
            assert kwargs["ephemeral"]
            said.append(content if content is not None else kwargs["embed"])

        await getattr(RecruitmentCog, name).callback(cog, SimpleNamespace(
            user=member, guild=fake_guild, channel=channel, response=SimpleNamespace(defer=defer),
            followup=SimpleNamespace(send=send),
        ), *args)
        return said
    return run


@pytest.fixture
def admin(fake_guild):
    return fake_guild.add_member(FakeMember(888, "Boss", role_ids=(40,)))


def an_answer(*people, errors=()):
    return 200, {"errors": list(errors), "invited": [
        {"order_booster_id": id, "discord_id": discord_id, "role": role, "open_orders": busy}
        for id, discord_id, role, busy in people
    ]}


@pytest.mark.parametrize("who", ["leader", "admin"])
async def test_the_leader_and_the_admins_invite(who, command, backend, guest, booster_member, admin, ticket):
    by = booster_member if who == "leader" else admin
    backend.answers[f"/bot/orders/{NUMBER}/invite"] = an_answer((GUEST, "333", "healer", 0))
    backend.places.append(invited(invited_by=by.name))

    said, = await command("invite", by, "<@333> healer")

    asked = next(body for _, path, body in backend.asked if path.endswith("/invite"))
    assert asked == {
        "booster_discord_ids": ["333"], "roles": {"333": "healer"}, "invited_by_discord_id": str(by.id),
    }
    assert said == "Invited: <@333> as Healer"
    assert guest.dm_channel[0].embed.description.startswith(f"**{by.name}** invites you")
    assert "Invitations sent to: <@333>. Waiting for responses..." in [m.content for m in ticket.sent]


async def test_whoever_invites_reads_what_went_wrong(command, backend, booster_member, fake_guild):
    closed = fake_guild.add_member(FakeMember(333, "Bea", dm_error=forbidden()))
    broken = fake_guild.add_member(FakeMember(444, "Cid", dm_error=discord_down()))
    ids = [GUEST, MATE, "d" * 36]
    backend.answers[f"/bot/orders/{NUMBER}/invite"] = an_answer(
        (ids[0], "333", "healer", 2), (ids[1], "444", "mdps", 1), (ids[2], "777", "rdps", 0),
        errors=[{"discord_id": "222", "error": "The customer cannot boost their own order"}],
    )
    backend.places += [invited(id, who, role) for id, who, role in zip(ids, ("333", "444", "777"), ("healer", "mdps", "rdps"))]

    said, = await command("invite", booster_member, "<@333> <@444> <@777> <@222>")

    assert said.split("\n") == [
        "Invited: <@333> as Healer, <@444> as Melee DPS, <@777> as Ranged DPS",
        "Also in another order now: <@333> (2), <@444> (1)",
        "Private messages closed: <@333>. I mentioned them in the orders channel, and they can answer in [My Orders](https://app.test/booster/orders) on the website.",
        "Not in this server: <@777>. They get the invitation when they join.",
        "Not sent yet: <@444>. I will try again, and they can answer in [My Orders](https://app.test/booster/orders) on the website.",
        "Not invited:",
        "<@222>: The customer cannot boost their own order",
    ]
    assert closed.dm_channel == broken.dm_channel == []


async def test_a_whole_team_invited_at_once_loses_no_line(command, backend, booster_member):
    """Discord takes 2,000 characters in a message."""
    ids = [10**18 + n for n in range(39)]
    people = [(f"{n:08}-1111-4111-8111-111111111111", str(id), "rdps", 1) for n, id in enumerate(ids[:20])]
    refused = [{"discord_id": str(id), "error": "E" * 130} for id in ids[20:]]
    backend.answers[f"/bot/orders/{NUMBER}/invite"] = an_answer(*people, errors=refused)
    backend.places += [invited(id, who, role) for id, who, role, _ in people]  # nobody is in the server

    said = await command("invite", booster_member, " ".join(f"<@{id}>" for id in ids))

    assert len(said) > 1 and all(len(page) <= 2000 for page in said)
    lines = "\n".join(said).split("\n")
    assert lines[0].startswith("Invited: ") and lines[0].count("<@") == 20
    assert lines[1].startswith("Also in another order now: ") and lines[2].startswith("Not in this server: ")
    assert lines[4:] == [f"<@{each['discord_id']}>: {each['error']}" for each in refused]


@pytest.mark.parametrize("name, args", [("invite", ("<@333>",)), ("invite", ()), ("remove", ("guest",))])
async def test_nobody_else_builds_the_team(name, args, command, backend, guest):
    args = [guest if arg == "guest" else arg for arg in args]
    backend.places.append(place(GUEST, "333", "healer", "accepted"))

    said = await command(name, guest, *args)

    assert said == ["Only the team leader or an admin can do this."]
    assert [method for method, _, _ in backend.asked] == ["get"]


@pytest.mark.parametrize("answer, reason", [
    ((400, {"detail": "This team is not accepting invitations"}), "This team is not accepting invitations"),
    (DOWN, "The server does not answer. Try again, or use the website."),
])
@pytest.mark.parametrize("name", ["invite", "remove"])
async def test_a_command_says_the_reason_of_the_api(name, answer, reason, command, backend, guest, booster_member):
    backend.answers[f"/bot/orders/{NUMBER}/{name}"] = answer

    assert await command(name, booster_member, "<@333>" if name == "invite" else guest) == [reason]


@pytest.mark.parametrize("name", ["invite", "remove"])
async def test_the_leader_is_not_taken_for_somebody_else_when_the_api_is_down(
    name, command, backend, guest, booster_member,
):
    backend.answers[f"/bot/orders/{NUMBER}/group"] = DOWN

    assert await command(name, booster_member, "<@333>" if name == "invite" else guest) == [
        "The server does not answer. Try again, or use the website."
    ]


@pytest.mark.parametrize("was_member", [True, False])
@pytest.mark.parametrize("who", ["leader", "admin"])
async def test_a_removal_takes_the_ticket_or_the_buttons(
    who, was_member, command, web, backend, guest, booster_member, admin, ticket,
):
    backend.places.append(invited())
    await web("invite")
    if was_member:
        backend.places[1]["status"] = "accepted"
        await web("accept")
        assert guest in ticket.overwrites
    backend.answers[f"/bot/orders/{NUMBER}/remove"] = (200, {"order_booster_id": GUEST, "was_member": was_member})
    backend.places[1]["status"] = "reassigned"
    by = booster_member if who == "leader" else admin

    said = await command("remove", by, guest)

    asked = next(body for _, path, body in backend.asked if path.endswith("/remove"))
    assert asked == {"booster_discord_id": "333", "removed_by_discord_id": str(by.id)}
    assert guest not in ticket.overwrites and guest.dm_channel[0].view is None
    line = "Bea was removed from the team." if was_member else "The invitation of Bea was withdrawn."
    assert said == [line] and line in [m.content for m in ticket.sent]


async def test_the_list_of_boosters_offers_who_is_free(command, backend, booster_member, guest, fake_guild):
    out = fake_guild.add_member(FakeMember(444, "Out", role_ids=(50,)))
    fake_guild.get_role(50).members = [booster_member, guest, out]
    for member in (booster_member, guest, out):
        member.bot, member.status = False, discord.Status.online
    backend.places += [invited(), place(MATE, "444", "rdps", "reassigned")]  # who left can come back

    page, = await command("invite", booster_member)

    assert embed_fields(page) == {"Boosters (1)": "🟢 <@444> (Out)"}

    fake_guild.get_role(50).members = []
    said, = await command("invite", booster_member)
    assert said == (
        "Nobody else has the Booster role, and only they can be invited."
    )


# ------------------------------------------------------------------- the message of the team


async def test_the_team_message_names_the_roles_that_are_missing(cog, backend, ticket):
    backend.places += [
        place(GUEST, "333", "healer", "accepted"), invited(MATE, "444", "mdps"), place("d" * 36, "555", "rdps", "reassigned"),
    ]
    backend.team["free_roles"] = {"mdps": 1, "rdps": 1}

    await follow(cog)

    page = ticket.sent[-1].embed
    assert page.title == "Team - WOW-0001"
    assert page.description.split("\n") == [
        "Status: **Assembling**",
        "",
        "**1.** <@111> · Leader · Tank · Active",
        "**2.** <@333> · Healer · Accepted",
        "**3.** user-444 · Melee DPS · Invited",
        "**4.** Free · Melee DPS",
        "**5.** Free · Ranged DPS",
    ]


@pytest.mark.parametrize("title", ["Team - WOW-0001", "Group Assembly - WOW-0001"], ids=["now", "from before"])
async def test_the_message_of_a_team_is_found_by_its_title(title, start, ticket):
    """The messages that were there when it was called a group go on being the one of their team."""
    message = await ticket.send(embed=discord.Embed(title=title))

    await follow(start())

    assert ticket.sent == [message] and message.embed.title == "Team - WOW-0001"


@pytest.mark.parametrize("team, posted", [("in_progress", 0), ("assembling", 1)])
async def test_a_restart_does_not_repeat_the_message_of_a_team_that_plays(team, posted, start, backend, ticket):
    """Theirs is far up in a long ticket, that the customer reads too."""
    backend.team["assembly_status"] = team
    await ticket.send(embed=discord.Embed(title="Group Assembly - WOW-0001"))
    for n in range(60):
        await ticket.send(f"message {n}")

    await follow(start())

    assert len(ticket.sent) == 61 + posted


async def test_a_restart_brings_the_message_of_a_team_that_plays_up_to_date(start, backend, ticket):
    await follow(start())
    backend.team["assembly_status"] = "in_progress"

    await follow(start())

    page, = ticket.sent
    assert page.embed.description.startswith("Status: **In Progress**")


async def test_the_largest_team_fits_in_its_message(cog, backend, ticket):
    backend.team |= {"required_boosters": 40, "role_template_override": None, "free_roles": None}
    backend.places += [
        invited(f"{n:08}-1111-4111-8111-111111111111", str(10**18 + n), "mdps", discord_username="N" * 32, delivery="sent")
        for n in range(20)
    ]

    await follow(cog)

    page = ticket.sent[-1].embed
    assert len(page) <= 6000 and len(page.description) <= 4096 and not page.fields
    assert page.description.endswith("**40.** Free")


# ------------------------------------------------------------------- the roll of a team


@pytest.mark.parametrize("roles, offered", [
    ({"healer": 1, "mdps": 2}, ["Healer", "Melee DPS"]), (None, ["Tank", "Healer", "Melee DPS", "Ranged DPS"]),
], ids=["the ones it needs", "any combination"])
async def test_the_roll_offers_the_roles_of_the_team(roles, offered, fake_bot, make_order):
    view = OrderRollView(fake_bot, make_order(required_boosters=3, role_template_override=roles))

    assert [child.label for child in view.children] == offered


# ------------------------------------------------------------------- /start and /leave


ROLE = "You are not a booster on the website. An admin gives you the role"


async def test_the_leader_starts_the_team(command, backend, booster_member, ticket):
    backend.answers[f"/bot/orders/{NUMBER}/start"] = (200, {"status": "in_progress"})

    assert await command("start", booster_member) == ["The boost has started."]

    assert ("post", f"/bot/orders/{NUMBER}/start", {"lead_discord_id": "111"}) in backend.asked
    assert "🎮 Boost Started" in [m.embed.title for m in ticket.sent if m.embed]


@pytest.mark.parametrize("answer, reason", [
    ((403, {"detail": ROLE}), ROLE), ((400, {"detail": "Order must be in READY state"}), "Order must be in READY state"),
    (DOWN, "The server does not answer. Try again, or use the website."),
])
async def test_start_says_the_reason_of_the_api(answer, reason, command, backend, booster_member, ticket):
    backend.answers[f"/bot/orders/{NUMBER}/start"] = answer

    assert await command("start", booster_member) == [reason]
    assert ticket.sent == []


async def test_only_the_leader_is_asked_about(command, backend, guest):
    backend.places.append(place(GUEST, "333", "healer", "accepted"))

    assert await command("start", guest) == ["Only the team leader can start the boost."]


async def test_whoever_leaves_loses_the_ticket(command, web, backend, guest, booster_member, ticket):
    backend.places.append(place(GUEST, "333", "healer", "accepted"))
    await web("accept")
    assert guest in ticket.overwrites

    def left():
        backend.places[1]["status"] = "reassigned"
        return 200, {"order_number": NUMBER}

    backend.answers[f"/bot/assembly/leave/{GUEST}"] = left

    assert await command("leave", guest) == ["You have left the team."]

    assert guest not in ticket.overwrites
    assert "Bea has left the team." in [m.content for m in ticket.sent]
    assert "Bea has left the team for order **WOW-0001**" in booster_member.dms[-1]["content"]


@pytest.mark.parametrize("answer, reason", [
    ((403, {"detail": ROLE}), ROLE), ((400, {"detail": "Cannot leave after order started"}), "Cannot leave after order started"),
    (DOWN, "The server does not answer. Try again, or use the website."),
])
async def test_leave_says_the_reason_of_the_api(answer, reason, command, web, backend, guest, ticket):
    backend.places.append(place(GUEST, "333", "healer", "accepted"))
    await web("accept")
    backend.answers[f"/bot/assembly/leave/{GUEST}"] = answer

    assert await command("leave", guest) == [reason]
    assert guest in ticket.overwrites
