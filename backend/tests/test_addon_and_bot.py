"""The texts of /order-export, /roster-export, /whisper-export and /macro-export in the real addon: whom it invites, to whom it whispers
and what it announces. With the names that people have, and with the realms as the game writes them after a name: without spaces and hyphens
(warcraft.wiki.gg/wiki/API_GetNormalizedRealmName).

bot/addon_codes.py writes the four of them. What each command puts in its text is in bot/tests/test_addon_exports.py and test_sales.py.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from tests.addon import Addon

REPOSITORY = Path(__file__).resolve().parents[2]  # in the container it is `/`, with the files that checks.yaml puts there
_spec = importlib.util.spec_from_file_location("addon_codes_of_the_bot", REPOSITORY / "bot" / "addon_codes.py")
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
addon_code = _module.addon_code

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
