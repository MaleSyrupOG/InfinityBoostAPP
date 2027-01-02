"""Who reads a ticket, and what of it. Taking somebody out works by their id: whoever left the server would read it again on the way back."""
from pathlib import Path
from types import SimpleNamespace

import discord
import pytest

import webhook_handlers
from config import Config
from ticket_access import GUEST, MANAGES, READS as OPENS, take_out
from tests.fakes import FakeChannel, FakeMember, forbidden, not_found

NUMBER = "WOW-0001"
READS = str(discord.Permissions(read_messages=True).value)


def test_whoever_reads_a_ticket_reads_what_was_said_before_too():
    """The bot writes how to pay as it opens it, and some come in later. A server can keep what was written before from @everyone, and a channel with
    permissions of its own takes none of its category. FakeGuild looks at each ticket that is opened, and this at who is let in afterwards."""
    for gives in (OPENS, GUEST, MANAGES):
        assert discord.PermissionOverwrite(**gives).read_message_history and discord.PermissionOverwrite(**gives).read_messages
    bot = Path(webhook_handlers.__file__).parent
    by_hand = [path.name for path in (*bot.glob("*.py"), *bot.glob("cogs/*.py")) if "read_messages=True" in path.read_text(encoding="utf-8")]
    assert by_hand == [], "ticket_access.py says what each one can do"


# ------------------------------------------------------------- with the channel and the user of discord.py


class Http:
    """The requests that discord.py would send."""

    def __init__(self, error=None) -> None:
        self.error, self.deleted = error, []

    async def delete_channel_permissions(self, channel_id, target, *, reason=None):
        self.deleted.append((channel_id, target, reason))
        if self.error:
            raise self.error


@pytest.fixture
def real():
    """A ticket with the permission of 444, who is not in the server, and a bot that can still look them up."""
    def build(error=None, known=True):
        http = Http(error)
        state = SimpleNamespace(http=http)
        guild = SimpleNamespace(id=1, get_role=lambda id: None, get_member=lambda id: None)
        channel = discord.TextChannel(state=state, guild=guild, data={
            "id": "70", "type": 0, "name": "order-wow-0001", "position": 0,
            "permission_overwrites": [{"id": "444", "type": 1, "allow": READS, "deny": "0"}],
        })
        user = discord.User(state=state, data={
            "id": "444", "username": "gone", "discriminator": "0", "avatar": None, "global_name": None,
        })

        async def fetch_user(id):
            if not known:
                raise not_found()
            assert id == 444
            return user

        return SimpleNamespace(fetch_user=fetch_user), channel, http
    return build


async def test_the_permission_of_somebody_who_left_is_deleted(real):
    bot, channel, http = real()

    await take_out(bot, channel, "444", reason="Order completed")

    assert http.deleted == [(70, 444, "Order completed")]


async def test_a_bare_id_is_not_enough_for_discord_py(real):
    """Why take_out looks for the user: this would be simpler."""
    _, channel, _ = real()

    with pytest.raises(ValueError):
        await channel.set_permissions(discord.Object(444), overwrite=None)


async def test_nobody_is_asked_about_who_has_no_permission(real):
    bot, channel, http = real()

    await take_out(bot, channel, 555)

    assert http.deleted == []


@pytest.mark.parametrize("error, known", [(not_found(), True), (None, False)], ids=["it was gone", "no such account"])
async def test_what_is_gone_already_is_done(error, known, real):
    bot, channel, _ = real(error, known)

    await take_out(bot, channel, 444)


async def test_whoever_calls_hears_that_it_is_still_there(real):
    bot, channel, _ = real(forbidden())

    with pytest.raises(discord.Forbidden):
        await take_out(bot, channel, 444)


# ------------------------------------------------------------------------- the tickets of finished orders


@pytest.fixture
def ticket(fake_bot, fake_guild, booster_member, monkeypatch):
    monkeypatch.setattr(webhook_handlers, "_bot", fake_bot)
    monkeypatch.setattr(Config, "BOT_API_KEY", "test-key")
    fake_bot.guilds = [fake_guild]
    channel = fake_guild.add_channel(FakeChannel(id=70, name="order-wow-0001"))
    channel.overwrites[booster_member] = discord.PermissionOverwrite(read_messages=True, send_messages=True)
    return channel


@pytest.fixture
def gone(fake_bot, fake_guild, ticket):
    """The customer left the server: they have no member, and their permission has only their id."""
    del fake_guild.members[222]
    fake_bot.users[222] = FakeMember(222, "Customer")
    ticket.overwrites[discord.Object(222, type=discord.User)] = discord.PermissionOverwrite(
        read_messages=True, send_messages=True,
    )

    def reads() -> bool:
        return bool(ticket.overwrites_for(discord.Object(222)).read_messages)
    return reads


async def _hook(handler, **body) -> int:
    async def read():
        return body

    return (await handler(SimpleNamespace(headers={"X-Bot-Key": "test-key"}, json=read))).status


async def _complete() -> int:
    return await _hook(
        webhook_handlers.handle_order_complete, order_number=NUMBER, customer_discord_id="222",
        service_name="Mythic+ 10", discord_channel_id="70",
    )


async def test_the_customer_is_taken_out_when_the_order_is_completed(ticket, customer_member, booster_member):
    ticket.overwrites[customer_member] = discord.PermissionOverwrite(read_messages=True)

    assert await _complete() == 200

    assert customer_member not in ticket.overwrites and booster_member in ticket.overwrites
    assert "Its customer does not read this ticket any more." in ticket.sent[0].embed.description


async def test_also_if_they_left_the_server(ticket, gone):
    assert await _complete() == 200

    assert not gone()
    assert "Its customer does not read this ticket any more." in ticket.sent[0].embed.description


async def test_the_ticket_does_not_say_what_did_not_happen(ticket, gone, monkeypatch):
    async def fail(*args, **kwargs):
        raise forbidden()

    monkeypatch.setattr(ticket, "set_permissions", fail)

    assert await _complete() == 200

    said = ticket.sent[0].embed.description
    assert gone() and "Customer access has been removed" not in said
    assert "an admin has to remove them" in said
