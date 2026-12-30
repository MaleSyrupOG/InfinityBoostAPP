"""The texts of /order-export, /roster-export, /whisper-export and /macro-export in the real addon: whom it invites, to whom it whispers
and what it announces. With the names that people have.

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
