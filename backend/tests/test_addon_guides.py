"""The two guides of the addon (addon/SETUP_GUIDE.md and DISCORD_GUIDE.md) next to the addon itself: the addon knows each command that they
name, none of /ib help is missing, and each window has the name that it shows. The commands of Discord that they name are in
bot/tests/test_commands_doc.py."""

from __future__ import annotations

import re

import pytest

from tests.addon import FOLDER
from tests.test_addon_windows import KEPT, WINDOWS, Person

GUIDES = {name: (FOLDER.parent / name).read_text(encoding="utf-8") for name in ("SETUP_GUIDE.md", "DISCORD_GUIDE.md")}
# Where each guide lists all of them: "| `/ib macro` | what it does |", and "/ib macro - what it does"
LISTED = {
    "SETUP_GUIDE.md": dict(re.findall(r"^\| `/ib ([^`]+)` \| (.+) \|$", GUIDES["SETUP_GUIDE.md"], re.M)),
    "DISCORD_GUIDE.md": dict(re.findall(r"^/ib ([a-z-]+(?: <code>)?) +- (.+)$", GUIDES["DISCORD_GUIDE.md"], re.M)),
}


@pytest.mark.parametrize("guide", GUIDES)
def test_the_addon_knows_each_command_that_it_names(guide):
    commands = set(re.findall(r"/ib ([a-z-]+(?: export)?)\b", GUIDES[guide]))
    assert len(commands) > 25

    person = Person()
    for command in commands:
        person.do(f"/ib {command}")
    person.do("/ib nothing")

    refused = [line for line in person.said if "Unknown command" in line or "future update" in line]
    assert refused == ["IB Unknown command: nothing. Type /ib help for a list of commands."]


@pytest.mark.parametrize("guide", GUIDES)
def test_none_of_the_help_is_missing(guide):
    person = Person()
    said = len(person.said)
    person.do("/ib help")
    helped = set(re.findall(r"^  /ib ([a-z-]+)", "\n".join(person.said[said:]), re.M))

    assert len(helped) > 20 and helped - {command.split()[0] for command in LISTED[guide]} == set()


@pytest.mark.parametrize("guide", GUIDES)
def test_they_say_what_a_code_that_is_not_the_one_of_verify_answers(guide):
    """The message of /admin-link has one, and whoever gets it tries it."""
    person = Person()
    person.tools.db.char.verified = False
    for answer in ("No pending verification", "Unlock code does not match"):
        person.do("/ib unlock IBOK-a1b2c3-1798600000")
        assert answer in person.said[-1] and f'**"{answer}"**' in GUIDES[guide]
        person.do("/ib verify")
    assert not person.tools.db.char.verified


@pytest.mark.parametrize("guide", GUIDES)
def test_each_window_has_the_name_that_it_shows(guide):
    """In its list, and in the title of its part if it has one."""
    parts = dict(re.findall(r"^\W*\*\*([^*]+)\*\* — `/ib ([a-z-]+)`", GUIDES[guide], re.M))
    opened = {name: WINDOWS[name][0][0].removeprefix("/ib ") for name in KEPT if len(WINDOWS[name][0]) == 1}
    assert len(opened) > 15

    person = Person()
    for name, command in opened.items():
        title = re.sub(r"^(?:InfinityBoost|IB) ", "", person.says(person.open(name).titlePanel.label))
        assert title in LISTED[guide][command], command
        for part, its in parts.items():
            assert its != command or title in part, command
