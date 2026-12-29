"""An application that arrives while Discord or the bot is out reaches the channel of the staff when they are back, once.

The page and the command answer that it was received, and before this it was only in the panel.
"""
import asyncio
import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import aiohttp
import discord
import pytest

import webhook_handlers
from cogs.applications import ApplicationsCog
from config import Config
from shared_api import ApplicationsAPIClient
from tests.fakes import FakeChannel, FakeMessage, FakeReply, embed_fields, forbidden
from tests.test_schedule import interact  # noqa: F401  a fixture
from tests.test_applications import RIO, an_advertiser_from_discord, faces, from_discord  # noqa: F401  fixtures

FIRST, SECOND = (f"00000000-0000-0000-0000-0000000000a{number}" for number in (1, 2))
COMMON = {"discord_username": "newcomer", "character_name": "Thrall", "character_realm": "Illidan", "region": "EU"}
WROTE = {
    "booster": {
        **COMMON, "specialties": ["raid"], "hours_per_week": 10, "raiderio_url": RIO, "warcraftlogs_url": None,
        "payment_preference": "trade", "experience_description": "Ten years of keys and raids",
    },
    "advertiser": {
        **COMMON, "experience_level": "some", "languages": ["English"], "availability": "10-20", "previous_communities": None,
        "why_join": "I know a lot of people who buy",
    },
}
SENT_AT = "2026-12-20T09:15:30.123456"  # UTC, as the API says it
CHANNELS = {"booster": ("BOOSTER_APPLICATIONS_CHANNEL_ID", 60), "advertiser": ("ADVERTISER_APPLICATIONS_CHANNEL_ID", 61)}
pytestmark = pytest.mark.parametrize("kind", ["booster", "advertiser"])


@pytest.fixture
def channel(kind, fake_guild, monkeypatch):
    setting, channel_id = CHANNELS[kind]
    monkeypatch.setattr(Config, setting, channel_id)
    monkeypatch.setattr(Config, "BOT_API_KEY", "test-key")
    return fake_guild.add_channel(FakeChannel(channel_id, "applications"))


@pytest.fixture
def api(kind, fake_bot, monkeypatch):
    """The API with the applications of this kind: `api.message` is where each one is, and `api.answered` the ones that somebody
    answered on the web. `api.fails` is what it does when it is told where one is."""
    state = SimpleNamespace(message={}, answered=set(), fails=None, asked=0)
    path = f"/bot/{kind}-applications"

    def get(url, **kwargs):
        assert url.endswith("-applications/waiting")
        if not url.startswith(path):
            return FakeReply(200, [])
        state.asked += 1
        return FakeReply(200, [
            {"application_id": app_id, "discord_id": f"33{number}", "created_at": SENT_AT, **WROTE[kind]}
            for number, (app_id, message) in enumerate(state.message.items()) if message is None and app_id not in state.answered
        ])

    def patch(url, json, **kwargs):
        app_id = url.removeprefix(f"{path}/").removesuffix("/message")
        if isinstance(state.fails, Exception):
            raise state.fails
        if state.fails:
            return FakeReply(state.fails, {"detail": "No"})
        if app_id not in state.message or app_id in state.answered:
            return FakeReply(409 if app_id in state.answered else 404, {"detail": "No"})
        state.message[app_id] = json["discord_message_id"]
        return FakeReply(200, {"success": True})

    def post(url, **kwargs):
        state.message[FIRST] = None
        return FakeReply(200, {"id": FIRST})

    fake_bot.api_client = SimpleNamespace(session=SimpleNamespace(get=get, patch=patch, post=post))
    fake_bot.applications_api = ApplicationsAPIClient(fake_bot)
    monkeypatch.setattr(webhook_handlers, "_bot", fake_bot)
    return state


@pytest.fixture
def restart(fake_bot, api):
    """The bot starts again: it remembers nothing."""
    def start() -> ApplicationsCog:
        fake_bot.cogs["ApplicationsCog"] = ApplicationsCog(fake_bot)
        return fake_bot.cogs["ApplicationsCog"]
    return start


@pytest.fixture
def cog(restart):
    return restart()


@pytest.fixture
def notice(kind, api):
    """What the backend sends when it saves one."""
    async def send(app_id: str = FIRST) -> int:
        api.message.setdefault(app_id, None)

        async def body():
            return {"application_id": app_id, "discord_id": "333", **WROTE[kind]}
        handle = webhook_handlers.handle_new_application if kind == "booster" else webhook_handlers.handle_new_advertiser_application
        answer = await handle(SimpleNamespace(headers={"X-Bot-Key": "test-key"}, json=body))
        assert ("error" in json.loads(answer.body)) is (answer.status != 200)
        return answer.status
    return send


def _shown(channel) -> list[str]:
    return [message.embed.footer.text.removeprefix("Application ID: ") for message in channel.sent if not message.deleted]


async def _pass(cog) -> None:
    await cog.follow_applications_task.coro(cog)


@pytest.mark.parametrize("out", ["the server is not there", "the server is unavailable"])
async def test_it_is_shown_when_discord_is_back(kind, out, cog, api, notice, channel, fake_bot, fake_guild, monkeypatch):
    with monkeypatch.context() as meanwhile:
        if out == "the server is unavailable":
            meanwhile.setattr(fake_guild, "unavailable", True)
        else:
            meanwhile.setattr(fake_bot, "get_guild", lambda _: None)
        assert await notice() == 503
        await _pass(cog)
        assert channel.sent == [] and api.asked == 0  # it would be taken as shown

    await _pass(cog)
    await _pass(cog)

    message, = channel.sent
    prefix = "app" if kind == "booster" else "advapp"
    assert message.embed.title == f"New {kind.title()} Application" and _shown(channel) == [FIRST]
    assert [button.custom_id for button in message.view.children] == [f"{prefix}:review:{what}:{FIRST}" for what in ("approve", "deny")]
    assert (WROTE[kind].get("why_join") or "Ten years of keys and raids") in message.embed.description
    assert embed_fields(message.embed)["Discord"] == "<@330>\n`330`"  # who gets the role, or hears that it was a no
    assert message.embed.timestamp == datetime(2026, 12, 20, 9, 15, 30, 123456, timezone.utc)  # when it was sent, not now
    assert api.message == {FIRST: str(message.id)}


async def test_the_one_that_is_there_is_not_repeated(kind, cog, api, notice, channel):
    assert await notice() == 200

    await _pass(cog)

    assert _shown(channel) == [FIRST] and api.message == {FIRST: str(channel.sent[0].id)}


@pytest.mark.parametrize("fails", [500, aiohttp.ClientConnectionError("no route")], ids=["an error", "no connection"])
@pytest.mark.parametrize("starts_again", [False, True], ids=["", "and the bot starts again"])
async def test_nor_the_one_that_the_api_did_not_hear_of(kind, fails, starts_again, cog, api, notice, channel, restart):
    """Its message was sent, and the API could not write down which one it is."""
    api.fails = fails
    assert await notice() == 200
    await _pass(cog)
    api.fails = None
    channel.sent.insert(0, SimpleNamespace(author=None, embeds=[], deleted=False, id=1))  # somebody of the staff talks there too

    await _pass(restart() if starts_again else cog)

    mine = [message for message in channel.sent if message.embeds]
    assert len(mine) == 1 and api.message == {FIRST: str(mine[0].id)}


async def test_the_notice_and_the_round_at_once_send_one(kind, cog, api, notice, channel, monkeypatch):
    send, real_sleep = channel.send, asyncio.sleep

    async def slow(*args, **kwargs):
        for _ in range(5):
            await real_sleep(0)
        return await send(*args, **kwargs)
    monkeypatch.setattr(channel, "send", slow)
    api.message[FIRST] = None  # it is saved before the notice goes out

    await asyncio.gather(_pass(cog), notice(), _pass(cog), notice())

    assert _shown(channel) == [FIRST]


@pytest.mark.parametrize("status", [404, 409], ids=["deleted", "answered"])
async def test_one_that_was_answered_meanwhile_does_not_stay(kind, status, cog, api, notice, channel):
    """Its buttons would do nothing, and nobody would take it away."""
    api.fails = status

    assert await notice() == 200

    assert len(channel.sent) == 1 and _shown(channel) == []


async def test_one_that_was_answered_before_the_api_heard_of_it(kind, cog, api, notice, channel):
    """It waits for nobody, so the list of the round does not have it, and the answer of the web did not know its message."""
    api.fails = 500
    assert await notice() == 200
    api.fails, api.answered = None, {FIRST}

    await _pass(cog)

    assert len(channel.sent) == 1 and _shown(channel) == []


async def test_nor_when_the_bot_started_again(kind, cog, api, notice, channel, restart):
    """It finds the message in the channel. The ones that nobody has answered stay there."""
    assert await notice(SECOND) == 200
    api.fails = 500
    assert await notice() == 200
    api.fails, api.answered = None, {FIRST}

    await _pass(restart())

    assert _shown(channel) == [SECOND]


async def test_the_ones_of_another_database_stay(kind, cog, api, notice, channel, restart):
    """The server had the bot before, and the website begins again: it knows none of them, and they are all that is left."""
    assert await notice() == 200
    api.message.clear()
    again = restart()

    await _pass(again)
    await _pass(again)

    assert _shown(channel) == [FIRST]


async def test_the_ones_of_the_others_stay_in_a_channel_for_both(kind, cog, api, notice, channel, restart, monkeypatch):
    """The API says of an advertiser that it is not there, if it is asked for a booster."""
    monkeypatch.setattr(Config, CHANNELS["advertiser" if kind == "booster" else "booster"][0], channel.id)
    assert await notice() == 200
    api.message[SECOND] = None

    await _pass(restart())
    await _pass(restart())

    assert _shown(channel) == [FIRST, SECOND]


async def test_a_message_that_discord_does_not_delete_is_deleted_later(kind, cog, api, notice, channel, monkeypatch):
    api.answered = {FIRST}
    out = discord.DiscordServerError(SimpleNamespace(status=503, reason="Service Unavailable"), "out")
    with monkeypatch.context() as meanwhile:
        meanwhile.setattr(FakeMessage, "delete", AsyncMock(side_effect=out))
        await notice()
        await _pass(cog)
    assert _shown(channel) == [FIRST]

    await _pass(cog)

    assert _shown(channel) == []


@pytest.mark.parametrize("answered", [False, True], ids=["", "and somebody answered it meanwhile"])
async def test_one_whose_answer_was_lost_is_not_sent_again(kind, answered, cog, api, channel, monkeypatch):
    """Discord took the message, and the connection was cut before it said so."""
    api.message[SECOND] = None
    await _pass(cog)  # it has looked in the channel by now
    api.message[FIRST] = None
    send = channel.send

    async def cut(**kwargs):
        await send(**kwargs)
        raise aiohttp.ServerDisconnectedError
    with monkeypatch.context() as meanwhile:
        meanwhile.setattr(channel, "send", cut)
        await _pass(cog)
    assert api.message[FIRST] is None
    api.answered = {FIRST} if answered else set()

    await _pass(cog)
    await _pass(cog)

    assert len(channel.sent) == 2 and _shown(channel) == ([SECOND] if answered else [SECOND, FIRST])
    assert api.message[FIRST] == (None if answered else str(channel.sent[1].id))


async def test_one_that_discord_refuses_does_not_stop_the_others(kind, cog, api, channel, monkeypatch):
    api.message |= {FIRST: None, SECOND: None}
    send = channel.send

    async def picky(**kwargs):
        if FIRST in kwargs["embed"].footer.text:
            raise forbidden()
        return await send(**kwargs)
    monkeypatch.setattr(channel, "send", picky)

    await _pass(cog)

    assert _shown(channel) == [SECOND] and api.message[FIRST] is None  # the next round tries it again


async def test_without_a_channel_nothing_is_asked(kind, cog, api, channel, monkeypatch):
    api.message[FIRST] = None
    monkeypatch.setattr(Config, CHANNELS[kind][0], 0)

    await _pass(cog)

    assert (api.asked, channel.sent) == (0, [])


async def test_an_api_that_does_not_answer_ends_nothing(kind, cog, api, channel, fake_bot, monkeypatch):
    def no_route(*args, **kwargs):
        raise aiohttp.ClientConnectionError("no route")
    monkeypatch.setattr(fake_bot.api_client.session, "get", no_route)

    await _pass(cog)

    assert channel.sent == []


async def test_the_round_begins_with_the_bot(kind, cog, monkeypatch):
    started = []
    monkeypatch.setattr(type(cog.follow_applications_task), "start", lambda task: started.append(task.coro.__name__))
    monkeypatch.setattr(type(cog.follow_applications_task), "cancel", lambda task: started.append("cancelled"))

    await cog.cog_load()
    await cog.cog_unload()

    assert started == ["follow_applications_task", "cancelled"]


@pytest.mark.parametrize("fails", ["the server is unavailable", "Discord refuses it"])
async def test_a_command_that_the_staff_could_not_read(kind, fails, cog, api, channel, request, fake_guild, monkeypatch):
    """The answer says that it was sent, and it was."""
    apply = request.getfixturevalue("from_discord" if kind == "booster" else "an_advertiser_from_discord")
    with monkeypatch.context() as meanwhile:
        if fails == "Discord refuses it":
            meanwhile.setattr(channel, "send", AsyncMock(side_effect=forbidden()))
        else:
            meanwhile.setattr(fake_guild, "unavailable", True)
        await apply()
    assert channel.sent == []

    await _pass(cog)

    assert _shown(channel) == [FIRST]
