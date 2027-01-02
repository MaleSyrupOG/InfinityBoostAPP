"""The two guides of the addon (addon/SETUP_GUIDE.md and DISCORD_GUIDE.md) and its /ib help, next to the addon itself: the three name every
command that it takes and no other, and each window has the name that it shows. The commands of Discord that they name are in
bot/tests/test_commands_doc.py."""

from __future__ import annotations

import re

import pytest

from tests.addon import FOLDER
from tests.test_addon_windows import KEPT, WINDOWS, Person

GUIDES = {name: (FOLDER.parent / name).read_text(encoding="utf-8") for name in ("SETUP_GUIDE.md", "DISCORD_GUIDE.md")}
# Where each guide lists all of them: "| `/ib macro` | what it does |", and "/ib macro - what it does" or "→ what to do with it"
LISTED = {
    "SETUP_GUIDE.md": dict(re.findall(r"^\| `/ib ([^`<]+?)(?: <code>)?` \| (.+) \|$", GUIDES["SETUP_GUIDE.md"], re.M)),
    "DISCORD_GUIDE.md": dict(re.findall(r"^/ib ([a-z-]+(?: export)?) +[-→] (.+)$", GUIDES["DISCORD_GUIDE.md"], re.M)),
}


def _taken() -> set[str]:
    """Every command that the addon takes, with its short names: the ones that its code compares, and the ones of its two tables."""
    code = (FOLDER / "InfinityBoostTools.lua").read_text(encoding="utf-8")
    tables = re.findall(r"local (?:moduleDispatch|IMPORT_TITLES) = \{\n(.+?)\n *\}\n", code, re.S)
    assert len(tables) == 2
    names = [one or other for one, other in re.findall(r'^ *(?:(\w+)|\["([a-z-]+)"\]) += ', "\n".join(tables), re.M)]
    exports = [f"{name} export" for name in re.findall(r'cmd == "(\w+)" and args == "export"', code)]
    return {*names, *exports, *re.findall(r'cmd == "([a-z-]+)"', code)}


def _helped() -> dict[str, tuple[set[str], str]]:
    """What /ib help says: "/ib macro (m) - Macros"."""
    person = Person()
    said = len(person.said)
    person.do("/ib help")
    first, *lines = person.said[said:]
    found = [re.fullmatch(r"  /ib ([a-z-]+(?: export)?)(?: <code>)?(?: \(([a-z, ]+)\))? +- (.+)", line) for line in lines]
    assert first == "IB Commands:" and all(found), lines
    assert len({one[1] for one in found}) == len(found)
    return {one[1]: (set((one[2] or "").split(", ")) - {""}, one[3]) for one in found}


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


def test_the_help_has_every_command():
    helped = _helped()

    assert {name for main, (others, _) in helped.items() for name in (main, *others)} == _taken() and len(helped) > 25


@pytest.mark.parametrize("guide", GUIDES)
def test_the_guides_have_the_ones_of_the_help(guide):
    assert LISTED[guide].keys() == _helped().keys()


@pytest.mark.parametrize("guide", GUIDES)
def test_they_say_what_a_code_of_another_character_answers(guide):
    person = Person()
    person.tools.db.char.verified = False
    person.do("/ib unlock IBOK-a1b2c3-1798600000")

    assert "Unlock code does not match" in person.said[-1] and '**"Unlock code does not match"**' in GUIDES[guide]
    assert not person.tools.db.char.verified and "No pending verification" not in GUIDES[guide]


@pytest.mark.parametrize("guide", GUIDES)
def test_each_window_has_the_name_that_it_shows(guide):
    """In its list, in the title of its part if it has one, and in /ib help."""
    parts = dict(re.findall(r"^\W*\*\*([^*]+)\*\* — `/ib ([a-z-]+)`", GUIDES[guide], re.M))
    opened = {name: WINDOWS[name][0][0].removeprefix("/ib ") for name in KEPT if len(WINDOWS[name][0]) == 1}
    assert len(opened) > 15

    person, helped = Person(), _helped()
    for name, command in opened.items():
        title = re.sub(r"^(?:InfinityBoost|IB) ", "", person.says(person.open(name).titlePanel.label))
        assert title in LISTED[guide][command] and title in helped[command][1], command
        for part, its in parts.items():
            assert its != command or title in part, command
