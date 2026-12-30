"""The Group Inviter of the addon with more people than a party takes: the party becomes a raid, and the others are invited then.

Covers:
- The group of a run: four are invited, and once somebody accepts, the party is turned into a raid and the rest are invited
- An order of a party stays a party, and whoever leads does not invite themselves
- Somebody who says no leaves their place for another one, and a person who does not lead the party reads that its leader has to do it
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


def _import(addon: Addon, players: list[dict]) -> None:
    """/ib roster, with what /roster-export gives, and the button that invites."""
    addon.do("/ib roster")
    macros, inviter = addon.IBMacros, addon.IBGroupInviter
    box = macros.importMlBox.editBox
    box.SetText(box, coded("[IBRoster:1]", {"version": 1, "orders": ["RUN-12"], "players": players}))
    macros.ProcessImport(macros)
    inviter.parseBtn.Click(inviter.parseBtn)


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
