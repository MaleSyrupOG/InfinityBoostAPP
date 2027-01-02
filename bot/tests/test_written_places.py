"""No text of the bot has what a person wrote as it came: a new place without as_text is found in the code (written_places.py).

Covers:
- Each way in which the code can bring such a text to a message: a field of the API, a form, a command, the name of somebody, a
  variable, a list, a function of the bot
- What it does not take for one: what is written as text already, numbers, ids, codes, tables of the bot, footers and menus
- A place of the bot that loses its as_text is found
"""
from pathlib import Path

import pytest

from tests.written_places import Code

BOT = Path(__file__).resolve().parents[1]
SOURCES = {
    path.relative_to(BOT).as_posix(): path.read_text(encoding="utf-8") for path in sorted(BOT.rglob("*.py")) if "tests" not in path.parts
}
KNOWN = "def known(o):\n return as_text(o['note'])\n"  # somewhere else, this field is written as text


def _shown(code: str) -> list[str]:
    return [function for _, function, _, _ in Code({"a.py": KNOWN + code}).shown()]


@pytest.mark.parametrize("code", [
    "def f(o):\n e.add_field(name='Note', value=o['note'])",
    "def f(o):\n e.add_field(name='Note', value=o.get('note', 'None')[:50].strip())",
    "async def f(o):\n await c.send(f'They say {o[\"note\"]}')",
    "def f(o):\n e = Embed(description='It says ' + (o['note'] or 'nothing'))",
    "def f(o):\n e.description += f'{o[\"note\"]}'",
    "def f(o):\n words, n = o['note'], 5\n if n:\n  Embed(title=words)",
    "def f(all):\n lines = []\n for o in all:\n  lines.append(f\"- {o['note']}\")\n Embed(description='\\n'.join(lines))",
    "def f(all):\n Embed(description=', '.join(o['note'] for o in all))",
    "def f(o):\n if (words := o['note']):\n  Embed(title=words)",
    "def f(o):\n Embed(title=o['note'] if o else as_text(o['note']))",
    "def f(o):\n try:\n  pass\n except ValueError:\n  Embed(title=o['note'])",
    "def make(o):\n return o['note']\ndef f(o):\n Embed(title=make(o))",
    "def g(o):\n words = o['note']\n def f():\n  Embed(title=words)\n return f",
    "def f(text):\n Embed(title=text)\ndef g(o):\n f(o['note'])",
    "def f(n, *, text):\n Embed(title=text)\ndef g(o):\n f(1, text=o['note'])",
    "class F:\n why = TextInput()\n def f(self):\n  Embed(title=self.why.value)",
    "class F:\n def g(self):\n  self.api.post({'words': self.why.value})\n def f(self, o):\n  Embed(title=o['words'])\n why = TextInput()",
    "@app_commands.command()\nasync def f(self, i, why: app_commands.Range[str, 1, 9]):\n Embed(title=why)",
    "async def f(m):\n await c.send(f'{m.display_name} is here')",
    "async def f(interaction):\n await c.send(str(interaction.user))",
    "async def f(interaction):\n await c.send(f'{interaction.user} is here')",
    "async def f(who: discord.User):\n await c.send(f'{who} is here')",
    "def f(o):\n says = {'late': {'boss': f\"{o['note']}\"}}\n Embed(title=says.get('late').get('boss'))",
    "def f(o):\n words = {'who': o['note']}\n Embed(title='{who} left'.format(**words))",
    "def f(o):\n about = {'who': o['note']}\n for n in (1, 2):\n  words = {**about, 'n': n}\n  Embed(title='{who} left'.format(**words))",
    "def f(all):\n names = {}\n for o in all:\n  names[o['id']] = o['note']\n for one in names:\n  Embed(title=f'{names[one]} left')",
])
def test_the_reader_sees_each_way_of_showing_it(code):
    assert _shown(code) == ["f"]


@pytest.mark.parametrize("code", [
    "def f(o):\n Embed(title=as_text(o['note']))",
    "def f(o):\n words = as_text(o['note'])\n Embed(title=words)",
    "def f(o):\n words = o['note']\n words = as_text(words)\n Embed(title=words)",
    "def f(o):\n Embed(title=', '.join(map(as_text, o['note'])))",
    "def f(o):\n Embed(title=f\"{len(o['note'])} words, {o['gold']:,}g\")",
    "def f(o):\n if o['note'] == 'x':\n  Embed(title='x')",
    "def f(o):\n Embed().set_footer(text=o['note'])",
    "def f(o):\n SelectOption(label=o['note'], description=o['note'])",
    "def f(o):\n logger.info(f\"{o['note']}\")",
    "def f(o):\n self.api.save({'note': o['note']})",
    "def f():\n told = WORDS['late']\n Embed(title=told.get('note'))",
    "class F:\n user_id = TextInput()\n def f(self):\n  Embed(title=self.user_id.value)",
    "async def f(interaction):\n await c.send(interaction.user.mention)",
    "def f(text):\n Embed(title=as_text(text))\ndef g(o):\n f(o['note'])",
    "def f(o):\n Embed(title=o['number'])",
    "def f(o):\n words = {'who': as_text(o['note'])}\n Embed(title='{who} left'.format(**words))",
    "def f(all):\n names = {}\n for o in all:\n  names[o['id']] = as_text(o['note'])\n Embed(title=f'{names[1]} left')",
])
def test_the_reader_leaves_everything_else(code):
    assert _shown(code) == []


def test_every_text_of_a_person_is_shown_as_text():
    """Give it to as_text (validation.py), or its links hide where they go."""
    assert len(SOURCES) > 30
    assert Code(SOURCES).shown() == []


def _without(source: str) -> list[str]:
    """The same code, each time without one of its as_text."""
    pieces = source.split("as_text(")
    return ["as_text(".join(pieces[:n]) + "str(" + "as_text(".join(pieces[n:]) for n in range(1, len(pieces))]


def test_a_place_that_forgets_it_is_found():
    """In the real code. With a field that only one place shows, nothing else says that people write it: its message is in
    test_written_text.py."""
    some = {file: SOURCES[file] for file in ("roll_embed.py", "gold.py", "cogs/admin.py", "cogs/tickets.py")}
    assert Code(some).shown() == []

    found = [bool(Code({**some, file: without}).shown()) for file in ("roll_embed.py", "gold.py") for without in _without(some[file])]

    assert len(found) > 10 and all(found)
