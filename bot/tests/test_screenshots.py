"""A picture of an order in Discord: the webhook and the API client are the real ones, over a small API on this machine."""
import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

import discord
import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from discord.ext import tasks

import webhook_handlers
from api_client import BackendAPIClient
from cogs.screenshots import ScreenshotsCog
from cogs.tickets import BoosterCog
from config import Config
from shared_api import SharedAPIClient
from tests.fakes import FakeChannel, embed_fields, forbidden, iso_in, not_found
from webhook_server import create_webhook_app

NUMBER = "WOW-0001"
PICTURE = b"\x89PNG\r\n\x1a\n" + b"x" * 100
LINK = "/uploads/screenshots/boss.png?expires=1&signature=secret"
KEY = {"X-Bot-Key": "test-key"}
MB = 1024 * 1024


class Backend:
    """What the API of the web answers about the pictures (backend/tests/test_screenshots.py has the real one)."""

    def __init__(self) -> None:
        self.new, self.deleted, self.said, self.fails = {}, {}, [], []
        self.content, self.posted, self.refusal = PICTURE, [], None
        self.too_late = False  # the pictures of the web are of more than a day ago: none is new for Discord
        app = web.Application(client_max_size=20 * MB)
        app.router.add_get("/bot/screenshots", self.waiting)
        app.router.add_get("/uploads/screenshots/boss.png", self.file)
        app.router.add_post("/bot/screenshots/{id}/message", self.shown)
        app.router.add_delete("/bot/screenshots/{id}/message", self.message_deleted)
        app.router.add_get(f"/bot/orders/{NUMBER}", self.order)
        app.router.add_post(f"/bot/orders/{NUMBER}/progress", self.progress)
        app.router.add_post(f"/bot/orders/{NUMBER}/progress/picture", self.progress)
        self.app = app

    def add(self, id="s-1", **changes):
        self.new[id] = {
            "id": id, "order_number": NUMBER, "image_url": LINK, "caption": "Last boss", "booster_name": "Ana",
            "customer_discord_id": "222", "discord_channel_id": "70", "order_created_at": iso_in(-3600), **changes,
        }

    def _answer(self, what, answer):
        if what in self.fails:
            return web.json_response({"detail": "Internal error"}, status=500)
        return web.json_response(answer)

    async def waiting(self, request):
        new = [] if self.too_late else list(self.new.values())
        return self._answer("list", {"new": new, "deleted": list(self.deleted.values())})

    async def file(self, request):
        if "file" in self.fails:
            return web.Response(status=500)
        if "link" in self.fails:
            return web.json_response({"detail": "This link has ended"}, status=403)
        if dict(request.query) != {"expires": "1", "signature": "secret"} or self.content is None:
            return web.json_response({"detail": "Not found"}, status=404)
        return web.Response(body=self.content, content_type="image/png")

    async def shown(self, request):
        id, where = request.match_info["id"], await request.json()
        self.said.append((id, where["channel_id"], where["message_id"]))
        if "shown" not in self.fails and id not in self.new:
            return web.json_response({"detail": "Screenshot not found"}, status=404)
        answer = self._answer("shown", {"success": True})
        if answer.status == 200:
            del self.new[id]
        return answer

    async def message_deleted(self, request):
        self.deleted.pop(request.match_info["id"])
        return web.json_response({"success": True})

    async def order(self, request):
        return web.json_response({
            "order_number": NUMBER, "status": "in_progress", "customer_discord_id": "222", "discord_channel_id": "70",
            "created_at": iso_in(-3600),
        })

    async def progress(self, request):
        if request.path.endswith("picture"):
            form = await request.post()
            file = form["file"]
            body = {**{name: value for name, value in form.items() if name != "file"}, "file": (file.filename, file.file.read())}
        else:
            body = await request.json()
        self.posted.append((request.path, body))
        if self.refusal:
            return web.json_response({"detail": self.refusal[1]}, status=self.refusal[0])
        return web.json_response({"success": True})


@pytest.fixture
async def backend(fake_bot):
    """The small API, with the real client of the bot connected to it."""
    api = Backend()
    server = TestServer(api.app)
    await server.start_server()
    client = BackendAPIClient(str(server.make_url("/")), "test-key")
    await client.start()
    fake_bot.api_client, fake_bot.shared_api = client, SharedAPIClient(fake_bot)
    yield api
    await client.close()
    await server.close()


@pytest.fixture
def cog(fake_bot, backend, monkeypatch):
    monkeypatch.setattr(tasks.Loop, "start", lambda self, *args, **kwargs: None)
    fake_bot.cogs["ScreenshotsCog"] = ScreenshotsCog(fake_bot)
    return fake_bot.cogs["ScreenshotsCog"]


@pytest.fixture
async def hook(fake_bot, monkeypatch):
    """Send a notice to the real webhook server, and wait for what it starts. Tells the status of its answer."""
    monkeypatch.setattr(webhook_handlers, "_bot", fake_bot)
    monkeypatch.setattr(Config, "BOT_API_KEY", "test-key")
    client = TestClient(TestServer(create_webhook_app()))
    await client.start_server()

    async def send(path="screenshot-uploaded", headers=KEY):
        answer = await client.post(f"/webhook/{path}", json={"order_number": NUMBER}, headers=headers)
        cog = fake_bot.cogs.get("ScreenshotsCog")
        while pending := [task for task in cog.pending if not task.done()] if cog else []:
            await asyncio.gather(*pending)
        return answer.status
    yield send
    await client.close()


@pytest.fixture
def ticket(fake_guild, customer_member, booster_member):
    channel = fake_guild.add_channel(FakeChannel(id=70, name="order-wow-0001", category_id=20))
    for member in (customer_member, booster_member):
        channel.overwrites[member] = discord.PermissionOverwrite(read_messages=True)
    return channel


def _file(sent) -> tuple[str, bytes]:
    file = sent["file"]
    file.fp.seek(0)
    return file.filename, file.fp.read()


# --------------------------------------------------------------------------------------------- where it is shown


async def test_the_picture_goes_to_the_ticket_and_the_customer_is_called(backend, cog, hook, ticket, customer_member):
    backend.add()

    assert await hook() == 200

    (message,) = ticket.sent
    name, content = _file(message.sent_with)
    assert content == PICTURE and message.embed.image.url == f"attachment://{name}"
    assert "Last boss" in message.embed.description and embed_fields(message.embed) == {"Order": NUMBER, "Uploaded By": "Ana"}
    assert message.content == customer_member.mention
    assert [user.id for user in message.sent_with["allowed_mentions"].users] == [222]
    assert customer_member.dms == []  # never both
    assert backend.said == [("s-1", "70", str(message.id))]


async def test_the_old_ticket_of_another_order_with_the_same_number_is_not_this_one(backend, cog, hook, ticket, customer_member):
    """test_old_channels.py: the date of a channel is in its id."""
    ticket.created_at = datetime(2025, 3, 1, tzinfo=timezone.utc)
    backend.add(discord_channel_id=None)

    assert await hook() == 200

    assert ticket.sent == [] and len(customer_member.dms) == 1


async def test_the_words_of_a_booster_call_nobody(backend, cog, hook, ticket):
    backend.add(caption="@everyone <@&40> look", booster_name="@everyone")

    await hook()

    allowed = ticket.sent[0].sent_with["allowed_mentions"]
    assert "@everyone" not in ticket.sent[0].content and not allowed.everyone and not allowed.roles


@pytest.mark.parametrize("why", ["no ticket", "it was completed", "they are not in the server"])
async def test_without_a_ticket_with_the_customer_they_get_it_in_private(
    why, backend, cog, hook, ticket, fake_guild, fake_bot, customer_member,
):
    if why == "no ticket":
        ticket.deleted = True
    elif why == "it was completed":  # the ticket goes on with the boosters and the admins
        del ticket.overwrites[customer_member]
    else:
        fake_bot.users[222] = fake_guild.members.pop(222)
    backend.add()

    assert await hook() == 200

    (private,) = customer_member.dms
    assert _file(private)[1] == PICTURE and NUMBER in embed_fields(private["embed"])["Order"]
    assert ticket.sent == []
    assert backend.said == [("s-1", str(customer_member.dm_id), str(customer_member.dm_channel[0].id))]


async def test_a_customer_who_reads_every_ticket_is_in_it(backend, cog, hook, ticket, customer_member):
    """By a role, or as an administrator."""
    del ticket.overwrites[customer_member]
    customer_member.guild_permissions.administrator = True
    backend.add()

    await hook()

    assert len(ticket.sent) == 1 and customer_member.dms == []


async def test_the_ticket_is_found_by_its_name(backend, cog, hook, ticket):
    backend.add(discord_channel_id=None)

    await hook()

    assert len(ticket.sent) == 1


@pytest.mark.parametrize("why", ["closed messages", "no account"])
async def test_a_picture_for_nobody_is_not_tried_again(why, backend, cog, hook, fake_guild, customer_member):
    if why == "closed messages":
        customer_member.dm_error = forbidden()
    else:
        del fake_guild.members[222]
    backend.add()

    await hook()

    assert backend.said == [("s-1", None, None)] and backend.new == {}


async def test_a_ticket_where_the_bot_cannot_write_does_not_lose_it(backend, cog, hook, ticket, customer_member, monkeypatch):
    async def refused(*args, **kwargs):
        raise forbidden()
    monkeypatch.setattr(ticket, "send", refused)
    backend.add()

    await hook()

    assert len(customer_member.dms) == 1


# ------------------------------------------------------------------------------------------------- how big it is


@pytest.mark.parametrize("why", ["the server", "Discord says so", "the file is gone"])
async def test_a_picture_that_cannot_be_shown_is_a_link_to_the_order(why, backend, cog, hook, ticket, fake_guild, monkeypatch):
    if why == "the server":
        fake_guild.filesize_limit = 50
    elif why == "the file is gone":
        backend.content = None
    else:
        send = ticket.send

        async def too_large(content=None, **kwargs):
            if "file" in kwargs:
                raise discord.HTTPException(SimpleNamespace(status=413, reason="Payload Too Large"), "Request entity too large")
            return await send(content, **kwargs)
        monkeypatch.setattr(ticket, "send", too_large)
    backend.add()

    await hook()

    (message,) = ticket.sent
    assert "file" not in message.sent_with and message.embed.image.url is None
    assert f"https://app.test/lookup?order={NUMBER}" in message.embed.description and "Last boss" in message.embed.description
    assert "secret" not in str(message.embed.to_dict())  # the link of the file ends, and is not for a channel
    assert backend.said == [("s-1", "70", str(message.id))]


async def test_a_ticket_with_a_boost_takes_more(backend, cog, hook, ticket, fake_guild):
    fake_guild.filesize_limit, backend.content = 50 * MB, b"x" * (10 * MB)
    backend.add()

    await hook()

    assert len(_file(ticket.sent[0].sent_with)[1]) == 10 * MB


# ------------------------------------------------------------------------------------------------ once, and always


async def test_the_bot_catches_up_with_what_it_missed(backend, cog, ticket):
    """It was off, or the notice did not arrive."""
    backend.add("s-1")
    backend.add("s-2", caption=None)

    await cog.follow_screenshots_task.coro(cog)
    await cog.follow_screenshots_task.coro(cog)

    assert len(ticket.sent) == 2 and [id for id, *_ in backend.said] == ["s-1", "s-2"]


async def test_two_notices_at_once_show_it_once(backend, cog, hook, ticket):
    backend.add()

    assert await asyncio.gather(hook(), hook(), hook()) == [200] * 3

    assert len(ticket.sent) == 1


async def test_it_is_not_sent_again_because_the_api_did_not_hear_where(backend, cog, hook, ticket):
    backend.add()
    backend.fails = ["shown"]
    await hook()
    assert len(ticket.sent) == 1 and backend.new

    backend.fails = []
    await cog.follow_screenshots_task.coro(cog)

    assert len(ticket.sent) == 1 and backend.new == {} and backend.said[-1] == ("s-1", "70", str(ticket.sent[0].id))


@pytest.mark.parametrize("fails", ["list", "file", "link"])
async def test_what_the_api_does_not_give_now_is_shown_later(fails, backend, cog, hook, ticket, customer_member):
    backend.add()
    backend.fails = [fails]
    await hook()
    assert ticket.sent == [] and customer_member.dms == [] and backend.said == []

    backend.fails = []
    await cog.follow_screenshots_task.coro(cog)

    assert len(ticket.sent) == 1


async def test_a_picture_that_fails_does_not_stop_the_others(backend, cog, hook, ticket, monkeypatch):
    send = ticket.send

    async def first_fails(content=None, **kwargs):
        if "First" in kwargs["embed"].description:
            raise discord.HTTPException(SimpleNamespace(status=500, reason="Error"), "Discord failed")
        return await send(content, **kwargs)
    monkeypatch.setattr(ticket, "send", first_fails)
    backend.add("s-1", caption="First")
    backend.add("s-2", caption="Second")

    await hook()

    assert [id for id, *_ in backend.said] == ["s-2"] and "s-1" in backend.new


@pytest.mark.parametrize("why", ["no server", "unavailable", "no cog"])
async def test_the_backend_hears_that_nobody_attends_it(why, backend, cog, hook, fake_bot, fake_guild, ticket, customer_member):
    backend.add()
    if why == "no server":
        fake_bot.get_guild = lambda id: None
    elif why == "unavailable":  # it shows no tickets now: the picture is not for the private messages
        fake_guild.unavailable = True
    else:
        fake_bot.cogs.clear()

    assert await hook() == 503

    assert ticket.sent == [] and customer_member.dms == []


async def test_a_stranger_starts_nothing(backend, cog, hook, ticket):
    backend.add()

    assert await hook(headers={"X-Bot-Key": "wrong"}) == 401

    assert ticket.sent == []


# --------------------------------------------------------------------------------------------- deleted on the web


@pytest.mark.parametrize("where", ["the ticket", "the private messages"])
async def test_its_message_goes_with_it(where, backend, cog, hook, ticket, customer_member):
    if where == "the private messages":
        del ticket.overwrites[customer_member]
    backend.add()
    await hook()
    message = (ticket.sent or customer_member.dm_channel)[0]
    id, channel_id, message_id = backend.said[0]
    backend.deleted[id] = {"id": id, "channel_id": channel_id, "message_id": message_id}

    assert await hook("screenshot-deleted") == 200

    assert message.deleted and backend.deleted == {}


async def test_deleted_while_the_bot_was_sending_it(backend, cog, hook, ticket, monkeypatch):
    backend.add()
    send = ticket.send

    async def meanwhile(*args, **kwargs):
        backend.new.clear()
        return await send(*args, **kwargs)
    monkeypatch.setattr(ticket, "send", meanwhile)

    await hook()

    assert ticket.sent[0].deleted


@pytest.mark.parametrize("why", ["the API did not hear where it was", "Discord did not delete its message"])
async def test_deleted_on_the_web_while_something_failed(why, backend, cog, hook, ticket, monkeypatch):
    """No list has it any more: only the bot knows that it left a message."""
    backend.add()
    if why == "the API did not hear where it was":
        backend.fails = ["shown"]
        await hook()
        backend.fails = []
    else:
        send = ticket.send

        async def meanwhile(*args, **kwargs):
            backend.new.clear()
            message = await send(*args, **kwargs)
            delete = message.delete

            async def fails_once():
                message.delete = delete
                raise discord.HTTPException(SimpleNamespace(status=500, reason="Error"), "Discord failed")
            message.delete = fails_once
            return message
        monkeypatch.setattr(ticket, "send", meanwhile)
        await hook()
    (message,) = ticket.sent
    assert not message.deleted
    backend.new.clear()

    await cog.follow_screenshots_task.coro(cog)
    said = len(backend.said)
    await cog.follow_screenshots_task.coro(cog)

    assert message.deleted and len(backend.said) == said  # and then it is forgotten


async def test_a_picture_that_is_not_new_any_more_keeps_its_message(backend, cog, hook, ticket):
    """The API did not answer for a day. The picture is still on the web, and now it hears where its message is."""
    backend.add()
    backend.fails = ["shown"]
    await hook()
    backend.fails, backend.too_late = [], True

    await cog.follow_screenshots_task.coro(cog)
    await cog.follow_screenshots_task.coro(cog)

    (message,) = ticket.sent
    assert not message.deleted and backend.new == {}
    assert backend.said == [("s-1", "70", str(message.id))] * 2


@pytest.mark.parametrize("error, again", [
    (not_found(), False), (forbidden(), False),
    (discord.HTTPException(SimpleNamespace(status=500, reason="Error"), "Discord failed"), True),
], ids=["it was gone", "the bot lost the channel", "Discord failed"])
async def test_a_message_that_is_not_deleted_now(error, again, backend, cog, hook, fake_bot, monkeypatch):
    async def fail():
        raise error
    monkeypatch.setattr(fake_bot, "get_partial_messageable", lambda id: SimpleNamespace(
        get_partial_message=lambda id: SimpleNamespace(delete=fail),
    ))
    backend.deleted["s-1"] = {"id": "s-1", "channel_id": "70", "message_id": "5"}

    await hook("screenshot-deleted")

    assert bool(backend.deleted) is again


# ------------------------------------------------------------------------------------------------- /booster progress


@pytest.fixture
def progress(backend, booster_cog, fake_bot, fake_guild, booster_member, ticket):
    booster_cog.api = fake_bot.shared_api
    said = []

    async def run(picture=None, percent=50):
        async def defer(**kwargs):
            return None

        async def send(content=None, **kwargs):
            assert kwargs["ephemeral"]
            said.append(content)
        interaction = SimpleNamespace(
            user=booster_member, guild=fake_guild, response=SimpleNamespace(defer=defer), followup=SimpleNamespace(send=send),
        )
        await BoosterCog.post_progress.callback(booster_cog, interaction, NUMBER, "Half way", percent, picture)
        return said[-1]
    return run


def attachment(content=PICTURE, size=None, error=None):
    async def read():
        if error:
            raise error
        return content
    return SimpleNamespace(filename="boss.png", size=size or len(content), read=read)


async def test_the_picture_of_an_update_reaches_the_api(progress, backend, ticket):
    assert await progress(attachment()) == f"Your progress update of order **{NUMBER}** is posted."

    (path, body), = backend.posted
    assert path == f"/bot/orders/{NUMBER}/progress/picture"
    assert body == {"booster_discord_id": "111", "message": "Half way", "progress_percent": "50", "file": ("boss.png", PICTURE)}
    # The picture comes to the ticket by the same way as the ones of the web, so the update does not carry it.
    assert [("file" in message.sent_with, message.embed.title) for message in ticket.sent] == [(False, "📊 Progress Update")]


async def test_without_a_percentage_it_is_left_out(progress, backend):
    await progress(attachment(), percent=None)

    assert "progress_percent" not in backend.posted[0][1]


async def test_an_update_without_a_picture_is_as_before(progress, backend):
    await progress()

    assert backend.posted == [(f"/bot/orders/{NUMBER}/progress", {
        "booster_discord_id": "111", "message": "Half way", "progress_percent": 50,
    })]


@pytest.mark.parametrize("refusal", [
    (400, "Invalid image format"), (400, "Maximum 20 screenshots per order"),
    (403, "Only the boosters of this order or an admin can upload screenshots"),
    (413, "Image exceeds maximum allowed size of 10 MB"),
    (429, "Too many files are arriving at once. Wait a moment and send it again"),  # and not that it may be posted already
])
async def test_a_refused_picture_says_why_and_posts_nothing(refusal, progress, backend, ticket, customer_member):
    backend.refusal = refusal

    assert await progress(attachment()) == refusal[1]

    assert ticket.sent == [] and customer_member.dms == []


async def test_a_picture_that_is_too_big_is_not_even_read(progress, backend, ticket):
    said = await progress(attachment(size=10 * MB + 1, error=AssertionError("It was read")))

    assert said == "The picture is too big: 10 MB at most." and backend.posted == [] and ticket.sent == []


async def test_a_picture_that_discord_does_not_give(progress, backend, ticket):
    assert "Try again" in await progress(attachment(error=not_found()))

    assert backend.posted == [] and ticket.sent == []


async def test_the_bot_loads_the_cog():
    from unittest.mock import AsyncMock, MagicMock, patch

    import main

    starting = MagicMock(load_extension=AsyncMock())
    with patch.object(main, "BackendAPIClient", lambda **kwargs: AsyncMock()):
        await type(main.bot).load_components(starting)

    assert "cogs.screenshots" in [call.args[0] for call in starting.load_extension.call_args_list]
