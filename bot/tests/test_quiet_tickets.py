"""A support ticket that nobody writes in: who is told, when it closes, and that no conversation is lost."""
import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import discord
import pytest
from discord.ext import tasks

from cogs.tickets import CannedResponsesView, TicketsCog
from cogs.utilities import UtilitiesCog
from config import Config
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
    assert all(len([m for m in one.sent if m.embed and m.embed.title == "Ticket Auto-Closed"]) == 1 for one in (first, other))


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


async def test_two_clicks_close_it_once(transcripts, open_ticket, staff, cogs):
    ticket = open_ticket(1)

    await asyncio.gather(*(cogs.tickets.close_ticket_channel(ticket, staff) for _ in range(2)))

    assert ticket.deleted and len(transcripts.sent) == 1


# ------------------------------------------------------------------------------------------------- how it opens


def _asks(user, guild, channel=None):
    said = []

    async def defer(**kwargs):
        return None

    async def send(content=None, **kwargs):
        said.append(content)

    return said, SimpleNamespace(
        user=user, guild=guild, channel=channel, response=SimpleNamespace(defer=defer, send_message=send),
        followup=SimpleNamespace(send=send),
    )


async def test_the_ticket_says_when_it_closes(cogs, fake_guild, customer_member):
    said, asks = _asks(customer_member, fake_guild)

    await TicketsCog.create_ticket.callback(cogs.tickets, asks, "My order")

    text = str(fake_guild.created[0]["channel"].sent[0].embed.to_dict())
    assert "48 hours" in text and "24 hours before" in text and "while you wait for our answer" in text


async def test_the_staff_closes_the_ticket_of_somebody_who_left(cogs, open_ticket, fake_guild, staff):
    """After a restart the bot only knows the tickets of whoever is still in the server."""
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
