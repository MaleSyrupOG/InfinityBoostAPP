"""What the companion (companion/companion_app.py) copies of the live orders, in the real addon: somebody pastes it in Quick Import, and invites
from the list of Live Orders. With the names that people have.
"""

from __future__ import annotations

import base64
import importlib.util
from pathlib import Path

import pytest

from tests.addon import Addon

COMPANION = Path(__file__).resolve().parents[2] / "companion" / "companion_app.py"  # in the container it is /companion (checks.yaml)
# As the API gives them to whoever is in the companion
ORDERS = [
    {"id": "o-1", "order_number": "WOW-0001", "service_name": "Palacio del Sueño", "character_name": "Zânkor", "character_realm": "Azjol-Nerub",
     "status": "in_progress", "total_gold": 80_000, "region": "eu"},
    {"id": "o-2", "order_number": "WOW-0002", "service": {"name": "Дворец Снов"}, "character_name": "Бориска", "character_realm": "Ревущий фьорд",
     "status": "pending", "gold_paid": 5_000, "region": "eu"},
]


@pytest.fixture(scope="module")
def companion():
    spec = importlib.util.spec_from_file_location("companion_app", COMPANION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def copied(companion) -> str:
    """What it leaves in the clipboard."""
    cache = companion.OrderCache()
    assert cache.update(ORDERS)
    return f"[IBLive:1]{cache.get_compact_payload()}"


def test_the_live_orders_have_the_names_as_they_are(copied):
    assert "Zânkor-Azjol-Nerub".encode() in base64.b64decode(copied.removeprefix("[IBLive:1]"))
    game = Addon()
    game.unlock()
    game.do("/ib quickimport")
    bar = game.IBQuickImport

    bar.importBox.Paste(bar.importBox, copied)
    bar.importBox.Run(bar.importBox, "OnEnterPressed")
    game.game.press(True)
    game.do("/ib orders")

    rows = game.IBLiveOrders.orderRows
    shown = [[rows[n].labels[column].GetText(rows[n].labels[column]) for column in (1, 2, 3)] for n in (1, 2)]
    assert shown == [["WOW-0001", "Palacio del Sueño", "Zânkor-Azjol-Nerub"], ["WOW-0002", "Дворец Снов", "Бориска-Ревущий фьорд"]]

    rows[1].Click(rows[1])
    game.IBGroupInviter.parseBtn.Click(game.IBGroupInviter.parseBtn)
    assert list(game.game.invited.values()) == ["Zânkor-AzjolNerub"]
