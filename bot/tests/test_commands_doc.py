"""docs/discord-bot-commands.md and /help name every command that there is, and none that there is not. The two guides of the
addon name some of them."""
import importlib
import inspect
import re
from pathlib import Path
from unittest.mock import AsyncMock

import discord
import pytest

from config import Config
from tests.fakes import FakeGuild, FakeMember

BOT = Path(__file__).resolve().parents[1]
DOCUMENT = (BOT.parent / "docs" / "discord-bot-commands.md").read_text(encoding="utf-8")  # checks.yaml puts it there

# checks.yaml puts them there too
ADDON = BOT.parent / "addon"
GUIDES = {name: (ADDON / name).read_text(encoding="utf-8") for name in ("DISCORD_GUIDE.md", "SETUP_GUIDE.md")}


def every_command() -> dict[str, discord.app_commands.Command]:
    """By its whole name, like "admin orders". The ones of the cogs are read without loading them."""
    from main import bot

    found = {command.qualified_name: command for command in bot.tree.walk_commands()}
    for path in (BOT / "cogs").glob("[a-z]*.py"):
        for _, cog in inspect.getmembers(importlib.import_module(f"cogs.{path.stem}"), inspect.isclass):
            for one in vars(cog).values():
                inside = one.walk_commands() if isinstance(one, discord.app_commands.Group) else [one]
                found |= {command.qualified_name: command for command in inside if isinstance(command, discord.app_commands.Command)}
    return found


@pytest.fixture
async def helped(monkeypatch) -> str:
    """What /help says to somebody with every role."""
    from main import help_command

    monkeypatch.setattr(Config, "ADVERTISER_ROLE_ID", 70)
    somebody, event = FakeMember(111, "Ana", role_ids=(40, 50, 70)), AsyncMock()
    event.guild, event.user = FakeGuild(members=(somebody,)), somebody
    await help_command.callback(event)
    embed = event.response.send_message.call_args.kwargs["embed"]
    assert len(embed) <= 6000 and all(len(field.value) <= 1024 for field in embed.fields)  # or Discord refuses it
    return str(embed.to_dict())


def _named(text: str) -> set[str]:
    return set(re.findall(r"`/([a-z\-]+(?: [a-z\-]+)?)`", text))


def test_the_document_has_the_commands_that_there_are():
    rows = [line.split("|")[1] for line in DOCUMENT.splitlines() if line.startswith("| `/")]

    assert _named(" ".join(rows)) == every_command().keys() and len(rows) > 40


async def test_help_has_them_too(helped):
    assert _named(helped) == every_command().keys() - {"help"}


@pytest.mark.parametrize("guide", GUIDES)
def test_a_guide_of_the_addon_names_no_command_that_is_gone(guide):
    named = set(re.findall(r"(?<![\w/._])/([a-z]+(?:-[a-z]+)*)\b(?!/)", GUIDES[guide])) - {"ib", "reload"}  # those are of the game

    known = every_command().keys() | {name.split()[0] for name in every_command()}  # /admin, of /admin arrived
    assert named - known == set() and len(named) > 10


def test_the_guides_name_the_version_that_there_is():
    toc = (ADDON / "InfinityBoostTools" / "InfinityBoostTools.toc").read_text(encoding="utf-8")
    version = re.search(r"^## Version: (.+)$", toc, re.M)[1]

    assert set(re.findall(r"(?:InfinityBoostTools-|InfinityBoost Tools |IB )v([\d.]+\d)", "".join(GUIDES.values()))) == {version}


def test_what_the_addon_exports_is_what_the_bot_takes():
    """Somebody copies the text with one of those commands and pastes it here."""
    addon = (ADDON / "InfinityBoostTools" / "InfinityBoostTools.lua").read_text(encoding="utf-8")
    exports = set(re.findall(r'cmd == "(\w+)" and args == "export"', addon))

    assert exports == {"stats", "tradelog"}
    for text in (*GUIDES.values(), " ".join(command.description for command in every_command().values())):
        assert set(re.findall(r"/ib (\w+) export", text)) == exports
