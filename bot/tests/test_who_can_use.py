"""Who sees each command, and what somebody reads who cannot use it.

Discord hides a command with the permissions of the server, which boosters and advertisers do not have: a command that is for
them is shown to everybody, and it looks itself at who uses it. Only the ones of the admins are hidden.
"""
import importlib
import re
from datetime import datetime, timezone
from itertools import count
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import pytest
from discord import app_commands

from cogs.tickets import TicketControlView
from config import Config
from error_handler import setup_error_handler
from main import help_command
from tests.fakes import FakeChannel, FakeMember, FakeReply
from tests.test_commands_doc import GUIDES, every_command

# Each one is for whoever uses it, and does or shows only what is theirs.
EVERYBODY = {
    "order", "schedule", "my-status", "my-orders", "profile", "referral", "apply-referral", "services", "raids", "ticket", "recruit",
    "apply-booster", "apply-advertiser", "help", "ping", "confirm-payout", "hand-over", "gold-sent",
    "link-character", "verify-character", "my-character", "set-payout-alt",
    "close-ticket",  # whoever opened it, or an admin: test_quiet_tickets.py
}
# Only in the ticket of a team, and for who is in it: the team says who they are (test_team_invitations.py).
OF_A_TEAM = {"invite", "remove", "start", "leave"}
# The ones that look at a role, and the role that they ask for. An admin can use all of them.
BOOSTER, ADVERTISER, ADMIN = ("Booster",), ("Advertiser",), ("dmin",)
ROLES = {
    **dict.fromkeys(("booster available", "booster my-orders", "booster track", "booster complete", "booster progress"), BOOSTER),
    **dict.fromkeys(("booster specialties", "booster earnings", "my-payouts"), BOOSTER),
    **dict.fromkeys(("book-order", "my-ad-orders", "ad-earnings", "macro-export"), ADVERTISER),
    **dict.fromkeys(("order-export", "roster-export", "whisper-export", "report-session", "log-trades"), (*BOOSTER, *ADVERTISER)),
    **dict.fromkeys(("payout-export", "announce-prices", "admin-link", "leader"), ADMIN),
}
SENT_AWAY = re.compile(r"You need the|role required|[Oo]nly (an )?admin|permission to use|Please wait|cooldown")
PEOPLE = count(3001)  # each one somebody else: a command makes whoever has just used it wait
ROLE_IDS = {"BOOSTER_ROLE_ID": 50, "ADVERTISER_ROLE_ID": 70, "ADMIN_ROLE_ID": 40}


def _hidden(command: app_commands.Command) -> discord.Permissions | None:
    """The permissions of the server that Discord asks for to show it. Those of a group are for everything in it."""
    return (command.root_parent or command).default_permissions


def test_a_command_is_hidden_only_if_it_is_for_the_admins():
    commands = every_command()
    hidden = {name for name, command in commands.items() if _hidden(command)}

    assert not EVERYBODY & OF_A_TEAM and not (EVERYBODY | OF_A_TEAM) & ROLES.keys()
    assert commands.keys() == EVERYBODY | OF_A_TEAM | ROLES.keys() | hidden
    assert not hidden & (EVERYBODY | OF_A_TEAM | ROLES.keys())
    assert {name for name in hidden if not name.startswith("admin ")} == {"applications", "report"}
    assert all(_hidden(commands[name]) == discord.Permissions(administrator=True) for name in hidden)


WHO = {"Everyone": None, "Boosters, advertisers and admins": (*BOOSTER, *ADVERTISER), "Advertisers and admins": ADVERTISER, "Admins": ADMIN}


def test_the_guide_of_the_addon_says_who_can_use_each_one():
    rows = re.findall(r"^\| `/([a-z\-]+)[^`]*` \| ([^|]+) \|", GUIDES["SETUP_GUIDE.md"], re.MULTILINE)
    said = {name: WHO[who] for name, who in rows if name != "ib"}  # the ones of the game have another table

    assert said == {name: ROLES.get(name) for name in said}
    assert len(said) > 10 and said.keys() <= ROLES.keys() | EVERYBODY


def test_the_other_guide_says_it_too():
    lists = dict(re.findall(r"^\*\*([^*]+):\*\* (`/.*)$", GUIDES["DISCORD_GUIDE.md"], re.MULTILINE))

    assert lists.keys() == WHO.keys()
    for who, names in lists.items():
        assert {ROLES.get(name) for name in re.findall(r"`/([a-z\-]+)", names)} == {WHO[who]}, who


@pytest.fixture
def use(fake_bot, fake_api, fake_guild, booster_cog, monkeypatch):
    """Use a command as Discord runs it: its checks, what it does and the errors that nobody else attends. What was read, and
    whether everybody could read it."""
    asked = []

    def get(url, **kwargs):
        asked.append(url)
        return FakeReply(404, {})
    fake_bot.api_client = SimpleNamespace(session=SimpleNamespace(get=get, post=get, patch=get))
    fake_bot.applications_api = fake_api
    fake_api.responses |= {"get_booster_orders": [], "fetch_services": []}
    handlers = []
    fake_bot.tree = SimpleNamespace(error=handlers.append)
    setup_error_handler(fake_bot)
    channel = fake_guild.add_channel(FakeChannel(77, "ticket-somebody", category_id=99))

    async def run(name: str, member: FakeMember, is_in_the_list: bool = True) -> tuple[list[tuple[str, bool]], list]:
        if is_in_the_list:
            fake_guild.add_member(member)
        said, command = [], every_command()[name]
        waits = []

        async def defer(ephemeral=False, **kwargs):
            waits.append(ephemeral)

        async def send(content=None, ephemeral=False, **kwargs):
            said.append((content or str(kwargs["embed"].to_dict()), ephemeral))

        async def send_modal(form):
            said.append((form.title, True))

        event = SimpleNamespace(
            user=member, guild=fake_guild, guild_id=1, channel=channel, client=fake_bot, command=command,
            created_at=datetime.now(timezone.utc), followup=SimpleNamespace(send=send),
            response=SimpleNamespace(defer=defer, send_message=send, send_modal=send_modal, is_done=lambda: bool(waits or said)),
        )
        cog = getattr(importlib.import_module(command.callback.__module__), command.callback.__qualname__.partition(".")[0])(fake_bot)
        needed = [
            FakeMember(222, "Customer") if parameter.type is discord.AppCommandOptionType.user else "WOW-0001"
            for parameter in command.parameters if parameter.required
        ]
        try:
            if not await command._check_can_run(event):
                raise app_commands.CheckFailure
            await command.callback(cog, event, *needed)
        except app_commands.AppCommandError as error:
            try:
                await cog.cog_app_command_error(event, error)
            except app_commands.AppCommandError:
                pass  # its cog does not attend it: discord.py goes on with the other one, as always
            await handlers[0](event, error)
        return said, [*asked, *fake_api.calls]
    return run


@pytest.mark.parametrize("roles_are_set", [True, False], ids=["with the roles", "without the roles in the settings"])
@pytest.mark.parametrize("name", ROLES)
async def test_whoever_has_not_the_role_reads_which_one_it_is(name, roles_are_set, use, monkeypatch):
    """Only they read it, and nothing is asked or done. A server that did not say its roles opens the command to nobody."""
    for setting, role_id in ROLE_IDS.items():
        monkeypatch.setattr(Config, setting, role_id if roles_are_set else 0)
    somebody = FakeMember(next(PEOPLE), "Somebody", role_ids=() if roles_are_set else tuple(ROLE_IDS.values()))

    (said, private), *more = (result := await use(name, somebody))[0]

    assert private and not more and result[1] == []
    assert all(role in said for role in ROLES[name]), said


IN_THE_LIST = pytest.mark.parametrize("is_in_the_list", [True, False], ids=["", "and the bot has not read its members"])
OPENS = {"Booster": "BOOSTER_ROLE_ID", "Advertiser": "ADVERTISER_ROLE_ID", "dmin": "ADMIN_ROLE_ID"}


@IN_THE_LIST
@pytest.mark.parametrize("name, role", [
    *((name, role) for name, roles in ROLES.items() for role in roles), *((name, "dmin") for name in ROLES if ROLES[name] != ADMIN),
])
async def test_whoever_has_it_can_use_the_command(name, role, is_in_the_list, use, monkeypatch):
    """Discord says the roles of whoever uses a command in each one, also after a restart or an outage."""
    for setting, role_id in ROLE_IDS.items():
        monkeypatch.setattr(Config, setting, role_id)

    said, _ = await use(name, FakeMember(next(PEOPLE), "Somebody", role_ids=(ROLE_IDS[OPENS[role]],)), is_in_the_list)

    assert said and not SENT_AWAY.search(str(said)), said


@IN_THE_LIST
@pytest.mark.parametrize("who", ["with the role of the admins", "an administrator of the server"])
@pytest.mark.parametrize("name", sorted(name for name, command in every_command().items() if _hidden(command)))
async def test_an_admin_opens_the_hidden_ones(name, who, is_in_the_list, fake_guild, monkeypatch):
    """After a restart, or an outage, they read that they had no permission."""
    monkeypatch.setattr(Config, "ADMIN_ROLE_ID", ROLE_IDS["ADMIN_ROLE_ID"])
    boss, nobody = FakeMember(next(PEOPLE), "Boss", role_ids=(40,)), FakeMember(next(PEOPLE), "Nobody")
    if who == "an administrator of the server":
        boss.roles, boss.guild_permissions.administrator = [], True

    opened = [await _opens(name, member, fake_guild, is_in_the_list) for member in (boss, nobody)]

    # /report writes in the channel, for everybody: only for the administrators
    assert opened == [name != "report" or boss.guild_permissions.administrator, False]


async def _opens(name: str, member: FakeMember, guild, is_in_the_list: bool) -> bool:
    if is_in_the_list:
        guild.add_member(member)
    command = every_command()[name]
    try:
        return await command._check_can_run(SimpleNamespace(
            user=member, guild=guild, command=command, created_at=datetime.now(timezone.utc),
            permissions=discord.Permissions(administrator=member.guild_permissions.administrator),
        ))
    except app_commands.CheckFailure as error:
        assert not isinstance(error, app_commands.CommandOnCooldown)
        return False


@IN_THE_LIST
@pytest.mark.parametrize("who, opens", [
    ("an admin", True), ("a booster", True), ("an administrator of the server", True), ("an advertiser", False), ("a customer", False),
])
@pytest.mark.parametrize("name", ["add_user", "canned_responses"])
async def test_the_buttons_of_a_support_ticket(name, who, opens, is_in_the_list, fake_bot, fake_guild, monkeypatch):
    monkeypatch.setattr(Config, "ADVERTISER_ROLE_ID", ROLE_IDS["ADVERTISER_ROLE_ID"])
    member = FakeMember(next(PEOPLE), "Somebody", role_ids={"an admin": (40,), "a booster": (50,), "an advertiser": (70,)}.get(who, ()))
    member.guild_permissions.administrator = who == "an administrator of the server"
    if is_in_the_list:
        fake_guild.add_member(member)
    event = SimpleNamespace(
        user=member, guild=fake_guild, client=fake_bot, channel=FakeChannel(77, "ticket-1"), response=AsyncMock(), followup=AsyncMock(),
    )

    await getattr(TicketControlView(SimpleNamespace(bot=fake_bot)), name).callback(event)

    said = str(event.response.send_message.call_args)
    assert ("You need the Booster role" in said) is not opens and event.response.method_calls


async def test_whoever_repeats_a_command_too_soon_reads_only_that(use, monkeypatch):
    """A command that has to wait was also told as one that they have no permission for."""
    member = FakeMember(next(PEOPLE), "In a hurry", role_ids=(50,))
    answers = [(await use("booster available", member))[0] for _ in range(3)]

    (last, private), = answers[-1]
    assert private and last.startswith("Please wait ")


@IN_THE_LIST
@pytest.mark.parametrize("role, sees", [(50, True), (70, True), (40, True), (None, False)], ids=["booster", "advertiser", "admin", "customer"])
async def test_the_help_says_the_reports_to_who_can_send_them(role, sees, is_in_the_list, fake_guild, monkeypatch):
    monkeypatch.setattr(Config, "ADVERTISER_ROLE_ID", ROLE_IDS["ADVERTISER_ROLE_ID"])
    member = FakeMember(next(PEOPLE), "Somebody", role_ids=(role,) if role else ())
    if is_in_the_list:
        fake_guild.add_member(member)
    event = SimpleNamespace(user=member, guild=fake_guild, response=AsyncMock())

    await help_command.callback(event)

    text = str(event.response.send_message.call_args.kwargs["embed"].to_dict())
    assert [f"`/{name}`" in text for name in ("report-session", "log-trades", "order-export")] == [sees] * 3
    assert ("`/booster track`" in text, "`/book-order`" in text) == (role in (40, 50), role in (40, 70))
