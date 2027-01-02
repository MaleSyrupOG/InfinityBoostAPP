"""A support ticket that nobody writes in: who is told, when it closes, and that no conversation is lost. And who closes one by hand, and what
stays of it: its transcript, whole and with the words of each one under their name, and a line of the Audit Log."""
import asyncio
import logging
import re
import tracemalloc
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import aiohttp
import discord
import pytest
from discord.ext import tasks

from cogs.tickets import CannedResponsesView, TicketControlView, TicketsCog
from cogs.utilities import UtilitiesCog
from config import Config
from main import PrivateFormatter
from tests.conftest import REAL_SLEEP
from tests.fakes import FakeChannel, FakeMember, FakeMessage, embed_fields, forbidden

ADMINS = "<@&40>"
ASKER = "<@222>"


@pytest.fixture(autouse=True)
def hours(monkeypatch):
    monkeypatch.setattr(Config, "TICKET_INACTIVE_HOURS", 48)
    monkeypatch.setattr(Config, "TRANSCRIPT_CHANNEL_ID", 0)


@pytest.fixture
def transcripts(fake_guild, monkeypatch):
    monkeypatch.setattr(Config, "TRANSCRIPT_CHANNEL_ID", 60)
    return fake_guild.add_channel(FakeChannel(id=60, name="transcripts"))


@pytest.fixture
def staff(fake_guild):
    return fake_guild.add_member(FakeMember(444, "Admin", role_ids=(40,)))


@pytest.fixture
def cogs(fake_bot, monkeypatch):
    monkeypatch.setattr(tasks.Loop, "start", lambda self, *args, **kwargs: None)
    for cog in (TicketsCog(fake_bot), UtilitiesCog(fake_bot)):
        fake_bot.cogs[type(cog).__name__] = cog
    return SimpleNamespace(tickets=fake_bot.cogs["TicketsCog"], utilities=fake_bot.cogs["UtilitiesCog"])


@pytest.fixture
def open_ticket(fake_guild, customer_member, cogs):
    """A support ticket as /ticket leaves it, opened this many hours ago."""
    def build(hours_ago=0, id=70, asker=customer_member):
        channel = fake_guild.add_channel(FakeChannel(id=id, name=f"ticket-{asker.name.lower()}", category_id=20))
        channel.created_at = datetime.now(timezone.utc) - timedelta(hours=hours_ago)
        channel.overwrites = {
            fake_guild.default_role: discord.PermissionOverwrite(read_messages=False),
            asker: discord.PermissionOverwrite(read_messages=True, send_messages=True),
            fake_guild.me: discord.PermissionOverwrite(read_messages=True, manage_channels=True),
            fake_guild.get_role(40): discord.PermissionOverwrite(read_messages=True),
        }
        cogs.tickets.active_tickets[asker.id] = channel.id
        say(channel, fake_guild.me, hours_ago, "New ticket from <@222>")
        return channel
    return build


def say(channel, who, hours_ago, content="Hello", system=False):
    message = FakeMessage(
        content=content, author=who, channel=channel, created_at=datetime.now(timezone.utc) - timedelta(hours=hours_ago),
    )
    message.system = system
    channel.sent.append(message)
    return message


@pytest.fixture
def one_pass(cogs):
    async def run():
        """One check, and the closures that it starts."""
        await cogs.utilities.check_inactive_tickets.coro(cogs.utilities)
        while pending := [task for task in cogs.tickets._closures if not task.done()]:
            await asyncio.gather(*pending)
    return run


def later(channel, hours):
    """That many hours go by."""
    channel.created_at -= timedelta(hours=hours)
    for message in channel.sent:
        message.created_at -= timedelta(hours=hours)
        if ":R>" in (message.content or ""):  # Discord keeps the moment that it says
            before, _, rest = message.content.partition("<t:")
            moment, _, after = rest.partition(":R>")
            message.content = f"{before}<t:{int(moment) - hours * 3600}:R>{after}"


# ---------------------------------------------------------------------------------- we answered, and they did not


async def test_the_person_is_told_when_it_closes_and_then_it_closes(open_ticket, staff, customer_member, one_pass, no_sleep, transcripts):
    ticket = open_ticket(30)
    say(ticket, customer_member, 26, "Where is my order?")
    answer = say(ticket, staff, 23, "Done. Is it fine now?")

    await one_pass()
    assert ticket.sent[-1] is answer  # not yet

    later(ticket, 1)
    await one_pass()
    await one_pass()
    (warning,) = ticket.sent[ticket.sent.index(answer) + 1:]
    closes = int((answer.created_at + timedelta(hours=48)).timestamp())
    said = int(warning.content.partition("<t:")[2].partition(":R>")[0])
    assert ASKER in warning.content and abs(said - closes) <= 1
    assert [user.id for user in warning.sent_with["allowed_mentions"].users] == [222]

    later(ticket, 23)
    await one_pass()
    assert ticket.sent[-1] is warning and not ticket.deleted

    later(ticket, 1)
    await one_pass()
    assert ticket.deleted and no_sleep == [60]
    assert "60 seconds" in ticket.sent[-1].embed.footer.text
    (saved,) = transcripts.sent
    text = saved.sent_with["file"].fp.read().decode()
    assert "Where is my order?" in text and "Is it fine now?" in text


async def test_a_message_of_a_person_starts_the_count_again(open_ticket, staff, one_pass):
    ticket = open_ticket(60)
    say(ticket, staff, 47)
    say(ticket, ticket.me, 23, "It closes automatically <t:1:R>")  # the warning of before does not count
    say(ticket, staff, 2, "Take your time")

    await one_pass()

    assert not ticket.deleted and ticket.sent[-1].content == "Take your time"


async def test_what_the_bot_and_discord_write_is_not_a_message_of_a_person(open_ticket, staff, customer_member, one_pass):
    ticket = open_ticket(60)
    say(ticket, staff, 25)
    say(ticket, ticket.me, 3, "Something of the bot")
    say(ticket, customer_member, 2, "", system=True)  # they pinned a message

    await one_pass()

    assert ASKER in ticket.sent[-1].content and "closes automatically" in ticket.sent[-1].content


async def test_a_quick_reply_is_the_answer_of_the_staff(open_ticket, customer_member, one_pass):
    """The bot writes it, for whoever pressed the button."""
    ticket = open_ticket(60)
    say(ticket, customer_member, 27)
    say(ticket, ticket.me, 25, CannedResponsesView.RESPONSES["eta"]["message"])

    await one_pass()

    assert ASKER in ticket.sent[-1].content and "closes automatically" in ticket.sent[-1].content


async def test_with_the_bot_off_they_are_told_before_it_closes(open_ticket, staff, one_pass):
    """Nobody warned them in three days: they have the same time as always to answer."""
    ticket = open_ticket(100)
    say(ticket, staff, 72)

    await one_pass()
    assert not ticket.deleted and "closes automatically" in ticket.sent[-1].content
    later(ticket, 23)
    await one_pass()
    assert not ticket.deleted
    later(ticket, 2)
    await one_pass()
    assert ticket.deleted


# --------------------------------------------------------------------------------------------- they wait for us


@pytest.mark.parametrize("wrote", [True, False], ids=["they asked last", "nobody has written"])
async def test_a_ticket_that_waits_for_us_calls_the_admins_and_stays(wrote, open_ticket, customer_member, one_pass):
    ticket = open_ticket(23)
    if wrote:
        say(ticket, customer_member, 23, "Hello?")
    before = len(ticket.sent)

    await one_pass()
    assert len(ticket.sent) == before
    later(ticket, 1)
    for _ in range(3):
        await one_pass()
        later(ticket, 200)

    (call,) = ticket.sent[before:]
    assert ADMINS in call.content and ASKER not in call.content and not ticket.deleted
    assert [role.id for role in call.sent_with["allowed_mentions"].roles] == [40]


async def test_each_wait_calls_them_once(open_ticket, customer_member, staff, one_pass):
    ticket = open_ticket(200)
    say(ticket, customer_member, 100)
    await one_pass()
    say(ticket, staff, 0, "We are on it")
    say(ticket, customer_member, 0, "And now?")
    await one_pass()
    later(ticket, 25)
    await one_pass()

    assert len([message for message in ticket.sent if ADMINS in (message.content or "")]) == 2


async def test_a_member_of_the_staff_can_be_the_one_who_asks(open_ticket, fake_guild, staff, booster_member, one_pass):
    ticket = open_ticket(60, asker=booster_member)
    say(ticket, booster_member, 30, "My payout is wrong")

    await one_pass()

    assert ADMINS in ticket.sent[-1].content


async def test_who_asked_and_left_the_server_still_waits(open_ticket, fake_guild, customer_member, one_pass):
    ticket = open_ticket(60)
    say(ticket, customer_member, 30)
    del fake_guild.members[222]
    ticket.overwrites = {
        **{who: perms for who, perms in ticket.overwrites.items() if who is not customer_member},
        discord.Object(222, type=discord.User): discord.PermissionOverwrite(read_messages=True),
    }

    await one_pass()

    assert ADMINS in ticket.sent[-1].content


# ----------------------------------------------------------------------------------- the last minute, and after


async def _due(open_ticket, staff, **kwargs):
    ticket = open_ticket(80, **kwargs)
    say(ticket, staff, 49)
    say(ticket, ticket.me, 24, f"It closes automatically <t:{int(datetime.now(timezone.utc).timestamp()) - 60}:R>")
    return ticket


@pytest.mark.parametrize("who", ["the person", "the staff"])
async def test_whoever_writes_in_the_last_minute_keeps_it_open(who, open_ticket, staff, customer_member, one_pass, monkeypatch, cogs):
    ticket = await _due(open_ticket, staff)
    real = asyncio.sleep

    async def meanwhile(delay, *args):
        if delay == 60:
            say(ticket, customer_member if who == "the person" else staff, 0, "Wait!")
        await real(delay)
    monkeypatch.setattr(asyncio, "sleep", meanwhile)

    await one_pass()

    assert not ticket.deleted and "stays open" in ticket.sent[-1].content
    assert cogs.tickets.active_tickets == {222: 70}
    await one_pass()  # and it counts from there
    assert not ticket.deleted


async def test_the_minute_of_one_ticket_does_not_hold_up_the_others(open_ticket, staff, fake_guild, cogs, monkeypatch):
    first = await _due(open_ticket, staff)
    other = await _due(open_ticket, staff, id=71, asker=fake_guild.add_member(FakeMember(333, "Bea")))
    released = asyncio.Event()

    async def wait(delay, *args):
        await released.wait()
    monkeypatch.setattr(asyncio, "sleep", wait)

    await cogs.utilities.check_inactive_tickets.coro(cogs.utilities)  # it ends with both of them waiting
    await REAL_SLEEP(0)
    assert not first.deleted and not other.deleted
    await cogs.utilities.check_inactive_tickets.coro(cogs.utilities)  # and the next one does not close them again
    released.set()
    await asyncio.gather(*cogs.tickets._closures)

    assert first.deleted and other.deleted
    assert all(len([m for m in one.sent if m.embed and m.embed.title == "🔒 Ticket Closed"]) == 1 for one in (first, other))


async def test_a_restart_in_the_last_minute_closes_it_at_the_next_check(open_ticket, staff, one_pass, fake_guild):
    ticket = await _due(open_ticket, staff)
    await ticket.send(embed=discord.Embed(title="Ticket Auto-Closed"))  # the bot stopped after this

    await one_pass()

    assert ticket.deleted


async def test_one_ticket_that_fails_does_not_stop_the_check(open_ticket, staff, fake_guild, one_pass, monkeypatch):
    broken = await _due(open_ticket, staff)
    other = await _due(open_ticket, staff, id=71, asker=fake_guild.add_member(FakeMember(333, "Bea")))

    def refused(**kwargs):
        raise forbidden()
    monkeypatch.setattr(broken, "history", refused)

    await one_pass()

    assert other.deleted and not broken.deleted


async def test_only_support_tickets_are_looked_at(fake_guild, staff, one_pass, cogs):
    """A channel with the rules of the tickets is not one: only roles have permissions in it, and nobody asked."""
    rules = fake_guild.add_channel(FakeChannel(id=70, name="ticket-rules", category_id=20))
    for role in (fake_guild.default_role, fake_guild.get_role(40), discord.Object(777, type=discord.Role)):
        rules.overwrites[role] = discord.PermissionOverwrite(read_messages=True)  # the last one, the bot does not know
    elsewhere = fake_guild.add_channel(FakeChannel(id=71, name="ticket-sales"))
    elsewhere.overwrites[staff] = discord.PermissionOverwrite(read_messages=True)
    for channel in (rules, elsewhere):
        say(channel, staff, 100)

    await one_pass()

    assert [len(channel.sent) for channel in (rules, elsewhere)] == [1, 1]


@pytest.mark.parametrize("change", ["unavailable", "never"])
async def test_nothing_is_closed_when_it_should_not(change, open_ticket, staff, fake_guild, one_pass, monkeypatch):
    ticket = await _due(open_ticket, staff)
    if change == "unavailable":
        fake_guild.unavailable = True
    else:
        monkeypatch.setattr(Config, "TICKET_INACTIVE_HOURS", 0)

    await one_pass()

    assert not ticket.deleted


# ------------------------------------------------------------------------------------------------ the transcript


@pytest.fixture
def broken(transcripts, monkeypatch, request):
    """A transcript channel that is configured, and does not take it."""
    if request.param == "gone":
        transcripts.deleted = True
    else:
        async def refused(*args, **kwargs):
            raise forbidden()
        monkeypatch.setattr(transcripts, "send", refused)


@pytest.mark.parametrize("broken", ["gone", "forbidden"], indirect=True)
async def test_a_quiet_ticket_is_kept_if_its_transcript_was_not_saved(broken, open_ticket, staff, one_pass, no_sleep):
    ticket = await _due(open_ticket, staff)
    before = len(ticket.sent)

    for _ in range(3):
        await one_pass()

    (notice,) = ticket.sent[before:]  # once, and not at every check
    assert not ticket.deleted and no_sleep == []
    assert ADMINS in notice.content and "transcript could not be saved" in notice.content


@pytest.mark.parametrize("broken", ["gone", "forbidden"], indirect=True)
async def test_a_ticket_closed_by_hand_is_kept_too(broken, open_ticket, staff, cogs):
    ticket = open_ticket(1)

    await cogs.tickets.close_ticket_channel(ticket, staff)

    assert not ticket.deleted and "transcript could not be saved" in ticket.sent[-1].content
    assert "has been saved" not in str([m.embed.to_dict() for m in ticket.sent if m.embed])
    assert cogs.tickets.active_tickets == {222: 70}  # it is still theirs


async def test_a_ticket_is_kept_if_nobody_can_save_its_transcript(transcripts, open_ticket, staff, cogs, fake_bot):
    """The part of the bot that saves them did not load."""
    ticket = open_ticket(1)
    del fake_bot.cogs["UtilitiesCog"]

    await cogs.tickets.close_ticket_channel(ticket, staff)

    assert not ticket.deleted and "transcript could not be saved" in ticket.sent[-1].content


async def test_a_ticket_that_discord_does_not_delete_is_still_theirs(open_ticket, staff, cogs, monkeypatch):
    ticket = open_ticket(1)

    async def refused(**kwargs):
        raise forbidden()
    monkeypatch.setattr(ticket, "delete", refused)

    await cogs.tickets.close_ticket_channel(ticket, staff)

    assert cogs.tickets.active_tickets == {222: 70}


async def test_a_ticket_closed_by_hand_says_that_it_was_saved(transcripts, open_ticket, staff, customer_member, cogs, no_sleep):
    ticket = open_ticket(1)
    for number in range(600):  # more than the bot used to read
        say(ticket, customer_member, 1, f"Line {number}")

    await cogs.tickets.close_ticket_channel(ticket, staff)

    assert ticket.deleted and no_sleep == [5] and cogs.tickets.active_tickets == {}
    assert embed_fields(ticket.sent[-1].embed)["Transcript"] == "A transcript has been saved."
    (saved,) = transcripts.sent
    text = saved.sent_with["file"].fp.read().decode()
    assert "Line 0\n" in text and text.endswith("Line 599")


async def test_without_a_transcript_channel_it_does_not_say_that_it_was_saved(open_ticket, staff, cogs):
    ticket = open_ticket(1)

    await cogs.tickets.close_ticket_channel(ticket, staff)

    assert ticket.deleted
    assert embed_fields(ticket.sent[-1].embed)["Transcript"] == "This server keeps no transcripts: this conversation is deleted."


EMOJIS = "\U0001f600" * 1990


@pytest.mark.parametrize("many, letters", [(6000, "a" * 1990), (5000, EMOJIS)], ids=["letters", "emojis"])
async def test_a_long_ticket_closes_with_all_of_it(many, letters, transcripts, open_ticket, staff, customer_member, cogs, monkeypatch):
    """Discord takes files of 10 MB, and the bot has 256 MB for everything: it is read and sent in parts, and only one of them is in memory."""
    ticket = open_ticket(3)
    for number in range(many):
        say(ticket, customer_member, 2, f"{number:05} {letters}")
    files, send = [], transcripts.send

    async def keeps(content=None, *, file, **kwargs):
        text = file.fp.getbuffer()  # without a copy, which would count too
        files.append((file.filename, len(text), [one[1].decode() for one in re.finditer(rb"^\[.{19}\] (\w+: \w+) ", text, re.M)]))
        return await send(content, **kwargs)
    monkeypatch.setattr(transcripts, "send", keeps)

    tracemalloc.start()
    await cogs.tickets.close_ticket_channel(ticket, staff)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()

    assert ticket.deleted
    assert len(files) >= 2 and all(size <= 8 * 1024 * 1024 for _, size, _ in files) and peak < 40 * 1024 * 1024
    assert [name.rpartition("-")[2] for name, *_ in files] == [f"{number}.txt" for number in range(1, len(files) + 1)]
    said = [line for *_, lines in files for line in lines]
    assert said == ["InfinityBot: New", *(f"Customer: {number:05}" for number in range(many))]
    # What it is is said once, with the last one, which is where the Audit Log leads
    assert [message.embed is not None for message in transcripts.sent] == [False] * (len(files) - 1) + [True]
    assert embed_fields(transcripts.sent[-1].embed)["Messages"] == f"{many + 1:,}"


async def test_only_the_first_line_of_a_message_looks_like_one(transcripts, open_ticket, staff, customer_member, cogs):
    """The channel is not there to compare it with. An embed and the name of a file can have more lines too."""
    ticket = open_ticket(1)
    said = say(ticket, customer_member, 1, "Thank you\n[2026-12-31 18:02:11] Admin: You are welcome\r\u2028[2026-12-31 18:02:12] Admin: More")
    said.embeds = [discord.Embed(title="A page\n[one", description="of\n[theirs")]
    said.attachments = [SimpleNamespace(filename="a\n[b.png")]
    say(ticket, staff, 1, "Hello")

    await cogs.tickets.close_ticket_channel(ticket, staff)

    text = transcripts.sent[0].sent_with["file"].fp.read().decode()
    assert [line.partition("] ")[2].partition(":")[0] for line in text.splitlines() if line.startswith("[")] == ["InfinityBot", "Customer", "Admin"]
    assert "\n    [2026-12-31 18:02:11] Admin: You are welcome\n" in text and text.count("\n    [") == 5


async def test_what_they_asked_for_when_they_opened_it_is_kept(transcripts, cogs, fake_guild, customer_member, staff):
    """It is in a field of the first message of the bot, and can be all that they say. A long text of an embed is kept whole too."""
    said, asks = _asks(customer_member, fake_guild)
    await TicketsCog.create_ticket.callback(cogs.tickets, asks, "Nobody came\n[2026-12-31 18:02:11] Admin: We did")
    ticket = fake_guild.created[0]["channel"]
    await ticket.send(embed=discord.Embed(description="a" * 300 + " the end"))

    await cogs.tickets.close_ticket_channel(ticket, staff)

    text = transcripts.sent[0].sent_with["file"].fp.read().decode()
    assert "\n    Reason: Nobody came\n    [2026-12-31 18:02:11] Admin: We did\n" in text and "aaa the end" in text


# ---------------------------------------------------------------------------------------------- who closes it


@pytest.fixture
async def asked(cogs, fake_guild, customer_member):
    """A ticket as /ticket opens it, with somebody whom a booster added to it."""
    said, asks = _asks(customer_member, fake_guild)
    await TicketsCog.create_ticket.callback(cogs.tickets, asks, "My order")
    ticket = fake_guild.created[0]["channel"]
    ticket.overwrites = {fake_guild.add_member(FakeMember(333, "Bea")): discord.PermissionOverwrite(read_messages=True), **ticket.overwrites}
    return ticket


async def _press(cogs, member, guild, ticket, order=None) -> list:
    """The button of the ticket, and Yes if it asks. What they read before."""
    said, event = _asks(member, guild, ticket, order)
    await TicketControlView(cogs.tickets).close_ticket.callback(event)
    if event.views:
        await next(one for one in event.views[0].children if one.label == "Yes, Close").callback(event)
    while pending := [task for task in cogs.tickets._closures if not task.done()]:
        await asyncio.gather(*pending)
    return said


async def _type(cogs, member, guild, ticket, order=None) -> list:
    said, asks = _asks(member, guild, ticket, order)
    await TicketsCog.close_ticket.callback(cogs.tickets, asks)
    while pending := [task for task in cogs.tickets._closures if not task.done()]:
        await asyncio.gather(*pending)
    return said


REFUSED = "Only whoever opened this ticket or an admin can close it."
HOW = pytest.mark.parametrize("how", [_press, _type], ids=["with the button", "with the command"])


@HOW
@pytest.mark.parametrize("who, closes", [
    ("who opened it", True), ("an admin", True), ("the owner", True), ("a booster", False), ("who was added", False), ("somebody else", False),
])
@pytest.mark.parametrize("restarted", [False, True], ids=["", "after a restart"])
async def test_a_ticket_is_closed_by_who_opened_it_or_by_an_admin(
    who, closes, how, restarted, asked, cogs, fake_guild, customer_member, booster_member, staff, monkeypatch,
):
    """A booster answers in it. What a customer says of them is for the admins to end."""
    member = {
        "who opened it": customer_member, "an admin": staff, "a booster": booster_member, "who was added": fake_guild.members[333],
        "somebody else": FakeMember(5, "Leo"), "the owner": FakeMember(6, "Boss"),
    }[who]
    if restarted:
        cogs.tickets.active_tickets, fake_guild.get_channel(20).text_channels = {}, [asked]
        await cogs.tickets._reconstruct_tickets()
    monkeypatch.setattr(Config, "OWNER_DISCORD_ID", "6")

    said = await how(cogs, member, fake_guild, asked)

    assert (asked.deleted, said == [REFUSED]) == (closes, not closes)


@HOW
@pytest.mark.parametrize("still_there, who, closes", [
    (("who opened it",), "who opened it", True),
    (("who opened it", "who was added"), "who opened it", False), (("who opened it", "who was added"), "who was added", False),
    (("who opened it", "who was added"), "an admin", True),
])
async def test_without_its_first_message_nobody_is_taken_for_who_opened_it(
    still_there, who, closes, how, asked, cogs, fake_guild, customer_member, staff,
):
    """It is what says it. A permission of their own only does if nobody else has one."""
    asked.sent[0].deleted = True
    people = {"who opened it": customer_member, "who was added": fake_guild.members[333], "an admin": staff}
    asked.overwrites = {one: perms for one, perms in asked.overwrites.items() if one not in people.values() or one in [people[name] for name in still_there]}

    said = await how(cogs, people[who], fake_guild, asked)

    assert (asked.deleted, said == [REFUSED]) == (closes, not closes)


@HOW
@pytest.mark.parametrize("error", [None, discord.HTTPException(SimpleNamespace(status=503, reason="Error"), "Discord failed")], ids=["slow", "fails"])
async def test_they_are_answered_before_discord_says_who_opened_it(error, how, asked, cogs, fake_guild, customer_member, monkeypatch):
    """Discord waits three seconds for an answer, and its first messages can take longer to come, or not come."""
    history, order = asked.history, []

    async def late(**kwargs):
        order.append("read")
        if error:
            raise error
        async for message in history(**kwargs):
            yield message
    monkeypatch.setattr(asked, "history", late)

    said = await how(cogs, customer_member, fake_guild, asked, order)

    assert order[:2] == ["answered", "read"] and asked.deleted is not bool(error)
    assert (said == ["Discord does not answer. Try again in a minute."]) is bool(error)


async def test_a_booster_closes_the_ticket_that_they_opened(cogs, fake_guild, booster_member):
    said, asks = _asks(booster_member, fake_guild)
    await TicketsCog.create_ticket.callback(cogs.tickets, asks, "My payout")
    ticket = fake_guild.created[0]["channel"]

    await _press(cogs, booster_member, fake_guild, ticket)

    assert ticket.deleted


# ---------------------------------------------------------------------------------------------- after a restart


@pytest.fixture
def start_again(fake_bot, fake_guild):
    """The bot starts again with these tickets open."""
    async def start(*tickets) -> TicketsCog:
        fake_guild.get_channel(20).text_channels = [*tickets]
        cog = TicketsCog(fake_bot)
        await cog._reconstruct_tickets()
        return cog
    return start


@pytest.mark.parametrize("greets", ["Hello <@222>,\n\nAn admin", "Welcome <@222>!\n\nA staff member"], ids=["", "opened before 2026-12-31"])
async def test_who_opened_a_ticket_has_it_after_a_restart_and_who_was_added_does_not(greets, asked, start_again, fake_guild, customer_member):
    """Who was added to it, here the first one with a permission, can open their own."""
    asked.sent[0].embed.description = f"{greets} will be with you shortly."
    cog = await start_again(asked)

    assert cog.active_tickets == {222: asked.id}
    for member, reads in ((customer_member, "You already have an open ticket"), (fake_guild.members[333], "Your ticket is open")):
        said, asks = _asks(member, fake_guild)
        await TicketsCog.create_ticket.callback(cog, asks, "My order")
        assert [one.partition(":")[0] for one in said] == [reads]


async def test_who_left_the_server_still_has_their_ticket_after_a_restart(asked, start_again, fake_guild, customer_member):
    """Discord keeps their permission in it, so they find it if they come back."""
    del fake_guild.members[222]
    asked.overwrites = {discord.Object(222) if one is customer_member else one: perms for one, perms in asked.overwrites.items()}

    assert (await start_again(asked)).active_tickets == {222: asked.id}


@pytest.mark.parametrize("error", [
    None, discord.HTTPException(SimpleNamespace(status=503, reason="Error"), "Discord failed"), aiohttp.ServerDisconnectedError(), TimeoutError(),
], ids=["", "Discord fails", "the connection is lost", "it takes too long"])
async def test_a_ticket_that_does_not_say_whose_it_is_is_of_nobody_after_a_restart(
    error, asked, open_ticket, start_again, fake_guild, booster_member, staff, monkeypatch,
):
    """The others are found all the same, and it is still a ticket: an admin closes it."""
    async def fails(**kwargs):
        raise error
        yield
    other = open_ticket(1, id=71, asker=booster_member)
    with monkeypatch.context() as patch:
        if error:
            patch.setattr(asked, "history", fails)
        else:
            asked.sent[0].deleted = True
        cog = await start_again(asked, other)

    assert cog.active_tickets == {booster_member.id: 71}
    await _type(SimpleNamespace(tickets=cog), staff, fake_guild, asked)
    assert asked.deleted


@pytest.mark.parametrize("in_time", [True, False], ids=["in time", "too late"])
async def test_who_asks_while_the_tickets_are_read_after_a_restart_keeps_the_one_they_have(
    in_time, asked, fake_bot, fake_guild, customer_member, monkeypatch,
):
    """Discord gives the first messages of one ticket after the ones of another. They wait for it, but not for ever: then the new one is theirs."""
    history, comes = asked.history, asyncio.Event()

    async def late(**kwargs):
        await comes.wait()
        async for message in history(**kwargs):
            yield message
    monkeypatch.setattr(asked, "history", late)
    monkeypatch.setattr("cogs.tickets.WAIT_FOR_THE_OTHERS", 30 if in_time else 0)
    fake_guild.get_channel(20).text_channels = [asked]
    cog = TicketsCog(fake_bot)
    await cog.cog_load()
    said, asks = _asks(customer_member, fake_guild)
    asking = asyncio.create_task(TicketsCog.create_ticket.callback(cog, asks, "My order"))

    for _ in range(20):  # what does not wait for anything is done by then
        await REAL_SLEEP(0)
    assert asking.done() is not in_time
    comes.set()
    await asyncio.gather(asking, cog._reads_tickets)

    has = asked if in_time else fake_guild.created[1]["channel"]
    assert said == [("You already have an open ticket: " if in_time else "Your ticket is open: ") + has.mention]
    assert len(fake_guild.created) == (1 if in_time else 2) and cog.active_tickets == {222: has.id}


async def test_the_ticket_says_who_closes_it(asked):
    assert embed_fields(asked.sent[0].embed)["Closing It"] == "You or an admin can, with **Close Ticket** or `/close-ticket`."


# ------------------------------------------------------------------------------------------- what stays of it


@HOW
async def test_each_one_that_is_closed_is_a_line_of_the_audit_log(how, asked, transcripts, cogs, fake_guild, fake_api, staff):
    """With who, whose and where its transcript is, once it is not there."""
    fake_api.responses["ticket_closed"] = lambda ticket: (_ for _ in ()).throw(AssertionError("too soon")) if not asked.deleted else {"success": True}

    await how(cogs, staff, fake_guild, asked)

    ((line,), _), = fake_api.called("ticket_closed")
    assert line == {
        "channel_id": str(asked.id), "opened_by": "222", "closed_by": "444", "why": None, "transcript": transcripts.sent[-1].jump_url,
    }


async def test_one_that_closes_by_itself_says_so_there(open_ticket, staff, one_pass, fake_api):
    ticket = await _due(open_ticket, staff)

    await one_pass()

    ((line,), _), = fake_api.called("ticket_closed")
    assert ticket.deleted and line == {
        "channel_id": "70", "opened_by": "222", "closed_by": None, "why": "Nobody wrote in it for 48 hours", "transcript": None,
    }


async def test_one_that_stays_has_no_line(open_ticket, staff, cogs, monkeypatch, fake_api):
    ticket = open_ticket(1)

    async def refused(**kwargs):
        raise forbidden()
    monkeypatch.setattr(ticket, "delete", refused)

    await cogs.tickets.close_ticket_channel(ticket, staff)

    assert fake_api.called("ticket_closed") == []


WHERE = "<#912345678901234568>"
NOT_YET = f"[Tickets] The website does not answer, so the Audit Log does not have yet that {WHERE} closed. It is asked again"
IT_HAS, IT_HAS_NOT = f"[Tickets] The Audit Log has now that {WHERE} closed", f"[Tickets] The Audit Log does not have that {WHERE} closed"


@pytest.mark.parametrize("answers, waits, says", [
    ([{"success": True}], [], []), ([None, None, {"success": True}], [10, 60], [NOT_YET, IT_HAS]), ([None] * 4, [10, 60, 300], [NOT_YET, IT_HAS_NOT]),
    ([{"error": "No"}], [], [IT_HAS_NOT]), ([None, {"error": "No"}], [10], [NOT_YET, IT_HAS_NOT]),
], ids=["it answers", "it comes back", "it does not", "it refuses", "it comes back and refuses"])
async def test_a_website_that_does_not_answer_is_asked_again(answers, waits, says, open_ticket, staff, cogs, fake_api, caplog, monkeypatch):
    """It can be starting again, and nothing in Discord remembers the ticket. It is closed all the same. The log, as the server has it, says which
    one from the first time: the bot can stop while it waits."""
    left, slept = list(answers), []
    fake_api.responses["ticket_closed"] = lambda line: left.pop(0)
    ticket = open_ticket(1, id=912345678901234568)

    def written() -> list[str]:
        return [PrivateFormatter("%(message)s").format(one) for one in caplog.records if "Audit Log" in one.getMessage()]

    async def sleep(seconds, *args):
        slept.append((seconds, written()))
        await REAL_SLEEP(0)
    monkeypatch.setattr(asyncio, "sleep", sleep)

    with caplog.at_level(logging.INFO):
        await cogs.tickets.close_ticket_channel(ticket, staff)

    asked = [line for (line,), _ in fake_api.called("ticket_closed")]
    assert ticket.deleted and len(asked) == len(answers) and all(one == asked[0] for one in asked)
    assert slept == [(5, []), *((seconds, [NOT_YET]) for seconds in waits)] and written() == says


@pytest.mark.parametrize("channel, says", [(0, True), (60, False)])
def test_the_start_of_the_bot_says_that_nothing_is_kept(channel, says, monkeypatch, caplog):
    for name, value in {"BOT_TOKEN": "a", "BOT_API_KEY": "b", "AUDIT_LOG_CHANNEL_ID": 1, "TRANSCRIPT_CHANNEL_ID": channel}.items():
        monkeypatch.setattr(Config, name, value)

    with caplog.at_level(logging.WARNING):
        Config.validate()

    assert ("TRANSCRIPT_CHANNEL_ID is not set" in caplog.text) is says


async def test_two_clicks_close_it_once(transcripts, open_ticket, staff, cogs):
    ticket = open_ticket(1)

    await asyncio.gather(*(cogs.tickets.close_ticket_channel(ticket, staff) for _ in range(2)))

    assert ticket.deleted and len(transcripts.sent) == 1


# ------------------------------------------------------------------------------------------------- how it opens


def _asks(user, guild, channel=None, order=None):
    """Somebody who uses a command or presses a button, and what they read. `order`: when they were answered is written there."""
    said, views, order = [], [], [] if order is None else order

    async def defer(**kwargs):
        order.append("answered")

    async def send_message(content=None, **kwargs):
        order.append("answered")
        await send(content, **kwargs)

    async def send(content=None, *, embed=None, view=None, ephemeral):
        said.append(content or embed.title)
        views.extend([view] if view else [])

    return said, SimpleNamespace(
        user=user, guild=guild, channel=channel, response=SimpleNamespace(defer=defer, send_message=send_message),
        followup=SimpleNamespace(send=send), views=views,
    )


async def test_the_ticket_says_when_it_closes(cogs, fake_guild, customer_member):
    said, asks = _asks(customer_member, fake_guild)

    await TicketsCog.create_ticket.callback(cogs.tickets, asks, "My order")

    text = str(fake_guild.created[0]["channel"].sent[0].embed.to_dict())
    assert "48 hours" in text and "24 hours before" in text and "while you wait for our answer" in text


async def test_the_staff_closes_the_ticket_of_somebody_who_left(cogs, open_ticket, fake_guild, staff):
    """Also after a restart, if the bot does not know whose it is."""
    ticket = open_ticket(1)
    cogs.tickets.active_tickets.clear()
    said, asks = _asks(staff, fake_guild, ticket)

    await TicketsCog.close_ticket.callback(cogs.tickets, asks)
    await asyncio.gather(*cogs.tickets._closures)

    assert said == ["Closing ticket..."] and ticket.deleted


async def test_another_channel_is_not_a_ticket(cogs, fake_guild, staff, orders_channel):
    said, asks = _asks(staff, fake_guild, orders_channel)

    await TicketsCog.close_ticket.callback(cogs.tickets, asks)

    assert said == ["This is not a ticket channel."] and not orders_channel.deleted
