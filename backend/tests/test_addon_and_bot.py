"""The texts of /order-export, /roster-export, /whisper-export and /macro-export in the real addon: whom it invites, to whom it whispers
and what it announces. And the code that unlocks it, of /verify-character and of /admin-link. With the names that people have, and with
the realms as the game writes them after a name: without spaces and hyphens (warcraft.wiki.gg/wiki/API_GetNormalizedRealmName).

bot/addon_codes.py writes all of them. What each command puts in its text is in bot/tests/test_addon_exports.py and test_sales.py.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from tests.addon import Addon
from tests.test_addon_windows import Person

REPOSITORY = Path(__file__).resolve().parents[2]  # in the container it is `/`, with the files that checks.yaml puts there
_spec = importlib.util.spec_from_file_location("addon_codes_of_the_bot", REPOSITORY / "bot" / "addon_codes.py")
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
addon_code, code_of, TOKEN = _module.addon_code, _module.code_of, _module.TOKEN

BUYER = {"name": "Zânkor", "realm": "Argent Dawn"}
BOOSTER = {"name": "Бориска", "realm": "Ревущий фьорд"}
FULL = ["Zânkor-ArgentDawn", "Бориска-Ревущийфьорд"]
READY = "Hi! Your {} boost is ready. Please accept the group invite!"
SERVICES = ("Palacio del Sueño", "Дворец Снов")


@pytest.fixture
def game() -> Addon:
    one = Addon()
    one.unlock()
    return one


def _pastes(game: Addon, prefix: str, said: dict) -> None:
    """/ib import, paste and press Import."""
    game.do("/ib import")
    macros = game.IBMacros
    macros.importMlBox.editBox.Paste(macros.importMlBox.editBox, addon_code(prefix, said))
    macros.ProcessImport(macros)
    assert macros.importErrorLabel.GetText(macros.importErrorLabel) == ""


def _invited(game: Addon) -> list[str]:
    """Whom it invites when somebody presses Parse & Invite in the window that opened."""
    button = game.IBGroupInviter.parseBtn
    button.Click(button)
    game.wait()
    return list(game.game.invited.values())


def _whispered(game: Addon) -> list[tuple[str, str]]:
    button = game.IBBuyerWhisperer.whisperStartBtn
    button.Click(button)
    game.wait()
    return [(one.to, one.text) for one in game.game.chat.values() if one.where == "WHISPER"]


def test_an_order_invites_and_whispers(game):
    text = READY.format(SERVICES[0])

    _pastes(game, "IBOrder", {
        "version": 1, "order_numbers": ["WOW-0001"], "buyer": BUYER, "boosters": [BOOSTER], "all_invite_targets": [BUYER, BOOSTER],
        "service": text, "whisper_template": text,
    })

    assert _invited(game) == FULL
    assert _whispered(game) == [(FULL[0], text)]


def test_a_roster_invites(game):
    _pastes(game, "IBRoster", {"version": 1, "orders": ["WOW-0001"], "players": [{**BUYER, "role": "tank"}, {**BOOSTER, "role": "dps"}]})

    assert _invited(game) == FULL


ORDER = {"version": 1, "order_numbers": ["WOW-0001"], "buyer": BUYER, "boosters": [BOOSTER], "service": "Raid", "whisper_template": "Hi!"}
ROSTER = {"version": 1, "orders": ["WOW-0001"], "players": [{**BUYER, "role": "tank"}, {**BOOSTER, "role": "dps"}]}


@pytest.mark.parametrize("closes_it", [False, True], ids=["it is open", "it was closed"])
@pytest.mark.parametrize("prefix, said", [("IBOrder", ORDER), ("IBRoster", ROSTER)])
def test_with_the_window_of_before(prefix, said, closes_it, game):
    """Somebody had opened the Group Inviter, and nothing was written in it."""
    game.do("/ib invite")
    if closes_it:
        game.do("/ib invite")

    _pastes(game, prefix, said)

    assert _invited(game) == FULL


def test_one_order_after_the_other(game):
    """The second one is there while the people of the first one still come."""
    _pastes(game, "IBOrder", ORDER)
    assert _invited(game) == FULL
    _pastes(game, "IBRoster", {**ROSTER, "players": [{"name": "Ana", "realm": "Ragnaros"}]})
    button = game.IBGroupInviter.parseBtn
    assert not button.IsEnabled(button)

    game.game.accepts(FULL[0])
    game.game.refuses(FULL[1])

    assert _invited(game) == [*FULL, "Ana-Ragnaros"]


HYPHEN, APOSTROPHE = {"name": "Zânkor", "realm": "Azjol-Nerub"}, {"name": "Ølaf", "realm": "Kel'Thuzad"}
AS_THE_GAME = ["Zânkor-AzjolNerub", "Ølaf-Kel'Thuzad"]


def test_a_realm_with_a_hyphen_or_an_apostrophe(game):
    _pastes(game, "IBOrder", {**ORDER, "buyer": HYPHEN, "boosters": [APOSTROPHE]})

    assert _invited(game) == AS_THE_GAME
    assert _whispered(game) == [(AS_THE_GAME[0], "Hi!")]
    for name in AS_THE_GAME:
        game.game.accepts(name)
    stats = game.IBGroupInviter.GetInviteStats(game.IBGroupInviter)
    assert (stats.joined, stats.total) == (2, 2)


def test_whoever_is_in_one_of_those_realms():
    """A name without a realm is of theirs, and they do not invite themselves."""
    game = Addon(realm="Azjol-Nerub")
    game.unlock()
    game.do("/ib invite")
    inviter = game.IBGroupInviter
    inviter.nameInput.editBox.Paste(inviter.nameInput.editBox, "Ana\nBrunobank\nØlaf - Kel'Thuzad")
    game.do("/ib whisper")
    whisperer = game.IBBuyerWhisperer
    whisperer.whisperInputBox.editBox.Paste(whisperer.whisperInputBox.editBox, "Ana:Hi!\nZânkor-Azjol-Nerub:Hi!")

    assert _invited(game) == ["Ana-AzjolNerub", "Ølaf-Kel'Thuzad"]
    assert _whispered(game) == [("Ana-AzjolNerub", "Hi!"), ("Zânkor-AzjolNerub", "Hi!")]


def test_the_whispers(game):
    _pastes(game, "IBWhisper", {"version": 1, "targets": [
        {"name": f"{who['name']}-{who['realm']}", "realm": who["realm"], "message": READY.format(service)}
        for who, service in zip((BUYER, BOOSTER), SERVICES)]})

    assert _whispered(game) == [(who, READY.format(service)) for who, service in zip(FULL, SERVICES)]


def test_the_prices(game):
    _pastes(game, "IBDiscord", {"version": 1, "source": "discord", "macros": [{
        "macrotext": f"WTS [Raid] {service}! EU: from 400k | Whisper ..pname..!", "localvars": "local pname = UnitName('player')",
        "channel": "Trade", "channels": ["Trade", "Services"], "defaultCD": 60, "tags": ["pricelist", "raid"],
    } for service in SERVICES]})
    macros = game.IBMacros
    append = macros.importConfirmDialog.buttons.cancel
    append.Click(append)

    said = [macros.DryRunPreview(macros, macro.localvars, macro.macrotext) for macro in macros.GetAllMacros(macros).values()]
    assert said == [(f"WTS [Raid] {service}! EU: from 400k | Whisper Brunobank!", None) for service in SERVICES]


# ----------------------------------------------------------------------------------------------------------- it is unlocked


def _says(game: Addon) -> str:
    return game.said[-1]


def _token(person: Person) -> str:
    """What somebody copies from /ib verify."""
    person.do("/ib verify")
    return person.says(person.tools._copyEditBox).removeprefix("/verify-character ")


def _locked(saved: str = "", **who) -> Person:
    person = Person(saved, **who)
    person.tools.db.char.verified = False
    return person


# The character, and how an admin writes it by hand in /admin-link
WHO = [
    ("Thrall", "Draenor", "Thrall", "Draenor"), ("Zânkor", "Argent Dawn", "zânkor", "argent dawn"),
    ("Бориска", "Ревущий фьорд", "бориска", "ревущий фьорд"), ("Ёжик", "Гордунни", "ёжик", "ГОРДУННИ"),
    ("Zânkor", "Azjol-Nerub", "ZÂNKOR", "azjol nerub"), ("Ølaf", "Kel'Thuzad", "ølaf", "KelThuzad"),
    ("Ølaf", "Kel'Thuzad", "Ølaf", "Kel’Thuzad"), ("Élan", "Aggra (Português)", "élan", "Aggra Português"),
    ("Œdipe", "Confrérie du Thorium", "œdipe", "CONFRÉRIE DU THORIUM"),
]


@pytest.mark.parametrize("name, realm, written, its_realm", WHO)
def test_the_token_of_the_addon_is_the_one_that_the_bot_reads(name, realm, written, its_realm):
    person = _locked(name=name, realm=realm)
    token = _token(person)

    assert TOKEN.match(token).groups() == (name, realm, "EU", "Horde", code_of(name, realm))
    assert _token(person) == token
    assert _token(_locked(name=name, realm=realm)) == token  # on another computer too


@pytest.mark.parametrize("name, realm, written, its_realm", WHO)
def test_the_code_of_an_admin_unlocks_it(name, realm, written, its_realm):
    """Also without /ib verify before it."""
    person = _locked(name=name, realm=realm)

    person.do(f"/ib unlock IBOK-{code_of(written, its_realm)}-1798600000")

    assert _says(person) == f"IB Addon unlocked for {name}-{realm}. All features enabled!" and person.tools.db.char.verified is True


def test_the_addon_and_the_bot_know_the_same_capitals():
    """Lua knows the ones from A to Z only, so the addon has the rest written down. With one more or less, a code would open nothing."""
    tools = Person().tools
    for letter in filter(str.isalnum, map(chr, [*range(0x250), *range(0x400, 0x530)])):  # with accents, and Cyrillic
        assert tools.CodeOf(tools, "Ana", letter) == code_of("Ana", letter), letter


def test_each_character_has_a_code_of_its_own():
    everybody = [
        ("Thrall", "Draenor"), ("Thrall", "Ragnaros"), ("Thralls", "Draenor"), ("Thrlal", "Draenor"), ("Zânkor", "Draenor"), ("Zankor", "Draenor"),
    ]
    codes = {code_of(*who) for who in everybody}
    assert len(codes) == len(everybody) and all(len(code) == 10 for code in codes)

    person = _locked(name="Thrall", realm="Draenor")
    for who in everybody[1:5]:
        person.do(f"/ib unlock IBOK-{code_of(*who)}-1798600000")
        assert "Unlock code does not match" in _says(person) and "/ib verify" in _says(person)
    assert person.tools.db.char.verified is False
    person.do(f"/ib unlock IBOK-{code_of(*everybody[0])}-1798600000")
    assert person.tools.db.char.verified is True


def test_who_resets_it_unlocks_it_again():
    person = Person()
    person.open("IBSettingsWindow")

    person.push("IBSettingsWindow", "Reset & Re-verify")

    assert person.tools.db.char.verified is False
    token = person.says(person.tools._copyEditBox).removeprefix("/verify-character ")
    person.do(f"/ib unlock IBOK-{TOKEN.match(token)[5]}-1798600000")
    assert person.tools.db.char.verified is True


def test_who_changed_the_name_unlocks_the_new_one():
    """The game gives them what they had saved, with the old name in it."""
    before = Person(name="Thrall", realm="Draenor")
    person = _locked(before.leave(), name="Zânkor", realm="Draenor")

    person.do(f"/ib unlock IBOK-{code_of('Thrall', 'Draenor')}-1798600000")
    assert person.tools.db.char.verified is False
    person.do(f"/ib unlock IBOK-{code_of('Zânkor', 'Draenor')}-1798600000")

    assert person.tools.db.char.verifiedCharacter == "Zânkor-Draenor"


def test_a_code_that_an_older_version_waits_for_still_works():
    """It made one by chance, and Discord had answered when somebody updated."""
    person = _locked("""InfinityBoostToolsDB = { char = { ["Brunobank - Ragnaros"] = {
        verifyToken = "IBV-Brunobank-Ragnaros-EU-Horde-3fa9c02b71", _verifyCode = "3fa9c02b71" } } }""")

    person.do("/ib unlock IBOK-3FA9C02B71-1798600000")

    assert person.tools.db.char.verified is True
