"""The owner of the website uses every command and button of the admins, whatever roles they have in the server.

What they can do is in their account, and the API gives them every permission. The bot only has to open the door: a role that
they lost, or a wrong ADMIN_ROLE_ID, would leave them out.
"""
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import pytest
from discord import app_commands

import main
from cogs import applications, tickets
from config import Config
from tests.fakes import FakeChannel, FakeMember
from tests.test_commands_doc import every_command
from tests.test_who_can_use import PEOPLE, ROLES, use  # noqa: F401  a fixture

APPLICATION = "00000000-0000-0000-0000-000000000001"
HIDDEN = {name for name, command in every_command().items() if (command.root_parent or command).default_permissions}
BOT = Path(main.__file__).resolve().parent


@pytest.fixture(autouse=True)
def owner(monkeypatch) -> int:
    """Their ID. Another one each time: a command makes whoever has just used it wait. The server has no role for the admins,
    because ADMIN_ROLE_ID is wrong."""
    who = next(PEOPLE)
    monkeypatch.setattr(Config, "OWNER_DISCORD_ID", str(who))
    monkeypatch.setattr(Config, "ADMIN_ROLE_ID", 999)
    monkeypatch.setattr(Config, "ADVERTISER_ROLE_ID", 70)
    return who


@pytest.mark.parametrize("is_in_the_list", [True, False], ids=["", "and the bot has not read its members"])
@pytest.mark.parametrize("name", ROLES)
async def test_the_owner_uses_every_command_that_asks_for_a_role(name, is_in_the_list, use, owner):  # noqa: F811
    said, _ = await use(name, FakeMember(owner, "Owner"), is_in_the_list)

    assert said and not re.search(r"You need the|role required|[Oo]nly (an )?admin|permission to use|Please wait|cooldown", str(said)), said


@pytest.mark.parametrize("is_in_the_list", [True, False], ids=["", "and the bot has not read its members"])
@pytest.mark.parametrize("name", sorted(HIDDEN))
async def test_and_every_one_that_is_hidden_from_the_rest(name, is_in_the_list, fake_guild, owner):
    async def may(who: int) -> bool:
        member = FakeMember(who, "Member")
        if is_in_the_list:
            fake_guild.add_member(member)
        command = every_command()[name]
        event = SimpleNamespace(
            user=member, guild=fake_guild, permissions=discord.Permissions.none(), command=command, created_at=discord.utils.utcnow(),
        )
        try:
            return await command._check_can_run(event)
        except app_commands.CheckFailure as error:
            assert not isinstance(error, app_commands.CommandOnCooldown)
            return False

    assert (await may(owner), await may(next(PEOPLE))) == (True, False)


@pytest.fixture
def click(fake_guild, fake_bot):
    """Somebody presses a button. Whether they were sent away, and what they read."""
    async def press(button, who: int, *args) -> tuple[bool, str]:
        event = SimpleNamespace(
            user=fake_guild.add_member(FakeMember(who, "Member")), guild=fake_guild, client=fake_bot, channel=FakeChannel(77, "ticket-1"),
            response=AsyncMock(), followup=AsyncMock(),
        )
        await button(event, *args)
        said = str(event.response.send_message.call_args or "")
        return bool(re.search(r"[Oo]nly staff|don't have permission|Only boosters", said)), said
    return press


@pytest.mark.parametrize("kind", [applications.AppReviewButton, applications.AdvAppReviewButton])
async def test_the_owner_answers_an_application(kind, click, owner):
    button = kind("approve", APPLICATION)

    assert ((await click(button.callback, owner))[0], (await click(button.callback, next(PEOPLE)))[0]) == (False, True)


@pytest.mark.parametrize("name", ["close_ticket", "add_user", "canned_responses"])
async def test_the_owner_uses_the_buttons_of_a_ticket(name, click, fake_bot, owner):
    view = tickets.TicketControlView(SimpleNamespace(bot=fake_bot))
    button = getattr(view, name).callback

    assert ((await click(button, owner))[0], (await click(button, next(PEOPLE)))[0]) == (False, True)


@pytest.mark.parametrize("boosters, who_can", [(1, True), (3, False)])
async def test_the_owner_rolls_as_an_admin_does(boosters, who_can, click, make_roll_view, make_order, owner):
    """For an order of one booster. A team is only for the boosters."""
    view = make_roll_view(make_order(required_boosters=boosters))

    assert ((await click(view.roll, owner, "tank"))[0], (await click(view.roll, next(PEOPLE), "tank"))[0]) == (not who_can, True)


@pytest.mark.parametrize("reads", [True, False], ids=["the owner", "somebody else"])
async def test_the_owner_reads_the_commands_of_the_admins_in_the_help(reads, fake_guild, owner):
    member = fake_guild.add_member(FakeMember(owner if reads else next(PEOPLE), "Member"))
    event = SimpleNamespace(user=member, guild=fake_guild, response=AsyncMock())

    await main.help_command.callback(event)

    embed = event.response.send_message.call_args.kwargs["embed"]
    assert ("Admin Commands" in [field.name for field in embed.fields]) is reads


@pytest.mark.parametrize("written", ["", "0", "Owner"])
async def test_without_the_setting_nobody_is_the_owner(written, use, monkeypatch, owner):  # noqa: F811
    monkeypatch.setattr(Config, "OWNER_DISCORD_ID", written)

    said, _ = await use("payout-export", FakeMember(owner, "Owner"))

    assert "Admin role required" in str(said)


def test_only_one_place_asks_who_is_an_admin():
    """Another one would forget the owner."""
    asks = re.compile(r"(==|!=|\bin\b)[^#\n]*Config\.ADMIN_ROLE_ID|allowed_roles\.add\(Config\.ADMIN_ROLE_ID")
    found = [
        f"{path.relative_to(BOT).as_posix()}:{number}" for path in sorted(BOT.rglob("*.py")) if "tests" not in path.parts
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1) if asks.search(line)
    ]

    assert len(found) == 1 and found[0].startswith("cogs/base.py:"), found
