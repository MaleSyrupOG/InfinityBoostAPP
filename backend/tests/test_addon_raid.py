"""What the addon does with the run of a raid: it invites more people than a party takes, and writes to several customers.

Covers:
- The group of a run: four are invited, and once somebody accepts, the party is turned into a raid and the rest are invited
- An order of a party stays a party, and whoever leads does not invite themselves
- Somebody who says no leaves their place for another one, and a person who does not lead the party reads that its leader has to do it
- /order-export and /whisper-export of a run, or of several orders: each customer is invited and reads their own message, from every window that
  takes the text. One of an older bot, with one customer, still works
- The text of a run of 28 people with accents fits in the small window too

The texts are the ones of bot/cogs/order_export.py, which bot/tests/test_addon_exports.py checks.
"""

from __future__ import annotations

import pytest

from tests.addon import Addon, coded

RUN = [{"name": f"Áccéntúatíon{n}", "realm": "Argent Dawn", "role": "dps"} for n in range(12)]


@pytest.fixture
def addon() -> Addon:
    made = Addon(name="Brunobank", realm="Ragnaros")
    made.unlock()
    return made


def _paste(addon: Addon, text: str, command: str = "/ib import") -> None:
    """In the window of that command, which reads it."""
    addon.do(command)
    macros = addon.IBMacros
    box = macros.importMlBox.editBox
    box.SetText(box, text)
    macros.ProcessImport(macros)


def _press(module, name: str) -> None:
    button = module[name]
    assert button.IsEnabled(button), f"{name} cannot be pressed"
    button.Click(button)


def _import(addon: Addon, players: list[dict]) -> None:
    """/ib roster, with what /roster-export gives, and the button that invites."""
    _paste(addon, coded("[IBRoster:1]", {"version": 1, "orders": ["RUN-12"], "players": players}), "/ib roster")
    _press(addon.IBGroupInviter, "parseBtn")


def _invited(addon: Addon) -> list[str]:
    return list(addon.game.invited.values())


def test_a_run_becomes_a_raid(addon):
    _import(addon, RUN)
    addon.wait(10)
    assert len(_invited(addon)) == 4 and not addon.game.raid  # nobody has accepted: a party takes four more

    addon.game.accepts(_invited(addon)[0])
    addon.wait(20)

    assert addon.game.raid is True and addon.game.converted == 1
    assert _invited(addon) == [f"Áccéntúatíon{n}-ArgentDawn" for n in range(12)]  # each one once
    for name in _invited(addon)[1:]:
        addon.game.accepts(name)
    addon.wait(5)
    stats = addon.IBGroupInviter.GetInviteStats(addon.IBGroupInviter)
    assert (stats.joined, stats.waiting) == (12, 0)


def test_a_party_stays_a_party(addon):
    """The leader is in the list too: they do not invite themselves, nor count twice."""
    _import(addon, [*RUN[:4], {"name": "Brunobank", "realm": "Ragnaros", "role": "tank"}])
    addon.wait(10)
    for name in _invited(addon):
        addon.game.accepts(name)
    addon.wait(10)

    assert len(_invited(addon)) == 4 and "Brunobank-Ragnaros" not in _invited(addon)
    assert (addon.game.raid, addon.game.converted) == (False, 0)


def test_somebody_who_says_no_leaves_their_place_for_another_one(addon):
    _import(addon, RUN)
    addon.wait(10)

    addon.game.refuses(_invited(addon)[0])
    addon.wait(5)

    assert len(_invited(addon)) == 5 and not addon.game.raid


def test_only_the_leader_turns_it_into_a_raid(addon):
    """They are in the party of somebody else: it stays full, and they read why."""
    addon.game.leads = False
    _import(addon, RUN)
    addon.wait(10)
    addon.game.accepts(_invited(addon)[0])
    addon.wait(30)

    assert addon.game.converted == 0 and len(_invited(addon)) == 4
    assert sum("leader of the party" in line for line in addon.game.said.values()) == 1  # and not each second


# --------------------------------------------------------------------------- /order-export and /whisper-export of a run

CUSTOMERS = [{"name": f"Ñandúcórr{letter}é", "realm": "Argent Dawn"} for letter in "abcdefgh"]
CREW = [{"name": f"Áccéntúatí{letter}n", "realm": "Twisting Nether", "role": "rdps"} for letter in "abcdefghijklmnopqrst"]
STARTS = "Hi! The Venomous Abyss Heroic is about to start. Please accept the group invite!"


def _target(who: dict, message: str = STARTS) -> dict:
    return {"name": f"{who['name']}-{who['realm']}", "realm": who["realm"], "message": message}


def _order(crew: list[dict], customers: list[dict], *, numbers=("RUN-12",), **more) -> str:
    """[IBOrder:1], as the bot writes it."""
    return coded("[IBOrder:1]", {
        "version": 1, "order_numbers": list(numbers), "all_invite_targets": [{"name": one["name"], "realm": one["realm"]} for one in (*crew, *customers)],
        "targets": [_target(one) for one in customers], "buyer": customers[0] if customers else None, "boosters": crew, "service": STARTS, "whisper_template": STARTS, **more,
    })


def _to_invite(addon: Addon) -> list[str]:
    box = addon.IBGroupInviter.nameInput.editBox
    return box.GetText(box).splitlines()


def _whispered(addon: Addon) -> list[tuple[str, str]]:
    """Press Start in the Buyer Whisperer, and wait for the last one: it writes one each second."""
    _press(addon.IBBuyerWhisperer, "whisperStartBtn")
    addon.wait(20)
    return [(one.to, one.text) for one in addon.game.whispers.values() if one.how == "WHISPER"]


EVERYBODY = [f"{one['name']}-{one['realm']}" for one in (*CREW, *CUSTOMERS)]
TOLD = [(f"{one['name']}-ArgentDawn", STARTS) for one in CUSTOMERS]


def test_a_run_invites_everybody_and_each_customer_reads_it(addon):
    _paste(addon, _order(CREW, CUSTOMERS), "/ib order")

    assert _to_invite(addon) == EVERYBODY and any("Loaded RUN-12: 28 people, 8 customers." in line for line in addon.said)
    assert _whispered(addon) == TOLD
    stats = addon.IBBuyerWhisperer.GetBuyerStats(addon.IBBuyerWhisperer)
    assert (stats.total, stats.sent) == (8, 8)


def test_the_whispers_alone(addon):
    _paste(addon, coded("[IBWhisper:1]", {"version": 1, "targets": [_target(one) for one in CUSTOMERS]}))

    assert _whispered(addon) == TOLD


def test_each_customer_of_several_orders_reads_about_their_own(addon):
    """Before this only the first one was invited, and read it."""
    text = _order(CREW[:2], CUSTOMERS[:2], numbers=("WOW-0001", "WOW-0002"), targets=[
        _target(who, f"Hi! Your {what} boost is ready.") for who, what in zip(CUSTOMERS, ("Mythic+ 10", "Arena 2v2"))])

    _paste(addon, text)

    assert _to_invite(addon) == [EVERYBODY[n] for n in (0, 1, 20, 21)]
    assert [said for _, said in _whispered(addon)] == ["Hi! Your Mythic+ 10 boost is ready.", "Hi! Your Arena 2v2 boost is ready."]


def test_an_order_that_nobody_does_yet_is_one_person(addon):
    _paste(addon, _order([], CUSTOMERS[:1], numbers=("WOW-0001",)), "/ib order")

    assert any("Loaded WOW-0001: 1 person, 1 customer." in line for line in addon.said), addon.said


def test_a_text_of_an_older_bot_has_one_message(addon):
    _paste(addon, _order(CREW[:1], CUSTOMERS[:1], numbers=("WOW-0001",), targets=None))

    assert _to_invite(addon) == [EVERYBODY[0], EVERYBODY[20]] and _whispered(addon) == TOLD[:1]


def test_a_run_without_customers_invites_its_boosters(addon):
    _paste(addon, _order(CREW, [], buyer=None, whisper_template=""))

    assert _to_invite(addon) == EVERYBODY[:20] and addon.IBBuyerWhisperer.whisperWindow is None


def test_the_order_queue_does_the_same(addon):
    queue = addon.IBOrderQueue
    addon.do("/ib queue")

    queue.AddToQueue(queue, _order(CREW, CUSTOMERS))
    _press(queue, "processBtn")

    assert "RUN-12" in queue.queueRows[1].labels[1].GetText(queue.queueRows[1].labels[1])
    assert any("Added order RUN-12" in line for line in addon.said)
    assert _to_invite(addon) == EVERYBODY and _whispered(addon) == TOLD


@pytest.mark.parametrize("kind", ["order", "whisper"])
def test_the_text_of_a_run_fits_in_the_small_window(kind, addon):
    """The Quick Import Bar has one line, and says what it reads before somebody presses Enter."""
    text = _order(CREW, CUSTOMERS) if kind == "order" else coded("[IBWhisper:1]", {"version": 1, "targets": [_target(one) for one in CUSTOMERS]})
    addon.do("/ib quickimport")
    quick = addon.IBQuickImport

    quick.importBox.Paste(quick.importBox, text)
    quick.importBox.Run(quick.importBox, "OnEnterPressed")
    addon.yes()

    assert _whispered(addon) == TOLD
    if kind == "order":
        assert len(text) > 4096 and _to_invite(addon) == EVERYBODY


def test_what_is_imported_with_the_window_open_can_be_invited(addon):
    """They had looked at the Group Inviter before: its button was off, because there was nobody to invite."""
    addon.do("/ib invite")

    _import(addon, RUN[:3])
    addon.wait(5)

    assert len(_invited(addon)) == 3
