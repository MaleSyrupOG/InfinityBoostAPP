"""The classes of the game are in one list, and everything that asks for a class reads it.

Covers:
- The 13 classes and the 40 specializations, one by one, with their armour and their role
- The web and the bot get that same list from the API
- A class is saved with its key, however somebody writes it, and one that the game does not have is refused
"""

from __future__ import annotations

import pytest

from app import wow_classes
from app.schemas.user import ROLE_LABELS
from tests.test_payment_deadline import CHARACTER, clients  # noqa: F401  `clients` is a fixture

pytestmark = pytest.mark.asyncio(loop_scope="session")

# Written again here, by the names of the game, from warcraft.wiki.gg/wiki/Specialization (29 December 2026). Demon Hunter, Hunter
# and Evoker were also looked up on worldofwarcraft.blizzard.com. T: tank. H: healer. M: melee. R: ranged.
GAME = {
    "Warrior": ("plate", "Arms M, Fury M, Protection T"),
    "Paladin": ("plate", "Holy H, Protection T, Retribution M"),
    "Hunter": ("mail", "Beast Mastery R, Marksmanship R, Survival M"),
    "Rogue": ("leather", "Assassination M, Outlaw M, Subtlety M"),
    "Priest": ("cloth", "Discipline H, Holy H, Shadow R"),
    "Death Knight": ("plate", "Blood T, Frost M, Unholy M"),
    "Shaman": ("mail", "Elemental R, Enhancement M, Restoration H"),
    "Mage": ("cloth", "Arcane R, Fire R, Frost R"),
    "Warlock": ("cloth", "Affliction R, Demonology R, Destruction R"),
    "Monk": ("leather", "Brewmaster T, Mistweaver H, Windwalker M"),
    "Druid": ("leather", "Balance R, Feral M, Guardian T, Restoration H"),
    "Demon Hunter": ("leather", "Devourer R, Havoc M, Vengeance T"),
    "Evoker": ("mail", "Augmentation R, Devastation R, Preservation H"),
}
ROLES = {"T": "tank", "H": "healer", "M": "mdps", "R": "rdps"}


def test_the_list_is_the_one_of_the_game():
    listed = {one.name: (one.armor, {spec.name: spec.role for spec in one.specs}) for one in wow_classes.CLASSES.values()}

    assert listed == {
        name: (armor, {spec[:-2]: ROLES[spec[-1]] for spec in specs.split(", ")}) for name, (armor, specs) in GAME.items()
    }
    assert len(listed) == 13
    assert sum(len(one.specs) for one in wow_classes.CLASSES.values()) == 40
    assert {spec.role for one in wow_classes.CLASSES.values() for spec in one.specs} == set(ROLE_LABELS)


def test_what_no_armour_can_do():
    """The leader of a run of one armour needs somebody else for these: the design counts on it."""
    can = {armor: set() for armor in wow_classes.ARMORS}
    for one in wow_classes.CLASSES.values():
        can[one.armor] |= {spec.role for spec in one.specs}

    assert {armor: set(ROLE_LABELS) - roles for armor, roles in can.items()} == {
        "plate": {"rdps"}, "mail": {"tank"}, "leather": set(), "cloth": {"tank", "mdps"},
    }


async def test_the_web_and_the_bot_read_it_from_the_api(client):
    listed = (await client.get("/config/classes")).json()

    assert [one["name"] for one in listed] == sorted(GAME)
    mage = next(one for one in listed if one["key"] == "mage")
    assert mage == {"key": "mage", "name": "Mage", "armor": "cloth", "specs": [
        {"key": "arcane", "name": "Arcane", "role": "rdps"}, {"key": "fire", "name": "Fire", "role": "rdps"},
        {"key": "frost", "name": "Frost", "role": "rdps"},
    ]}
    assert {"key": "beast_mastery", "name": "Beast Mastery", "role": "rdps"} in next(
        one for one in listed if one["key"] == "hunter"
    )["specs"]


@pytest.mark.parametrize("written", ["Death Knight", "death_knight", "death-knight", "DEATHKNIGHT", " death knight "])
async def test_a_class_is_saved_with_its_key(clients, test_service, written):  # noqa: F811
    """The web sends the key and a partner the name: before, one class was two in the orders."""
    order = await clients.customer.post("/orders/", json={
        **CHARACTER, "service_id": str(test_service.id), "character_class": written,
    })
    saved = await clients.customer.post("/customer/characters", json={
        "name": "Arthas", "realm": "Draenor", "region": "eu", "faction": "horde", "character_class": written,
    })

    assert (order.status_code, saved.status_code) == (200, 200), order.text + saved.text
    page = (await clients.customer.get(f"/orders/{order.json()['id']}")).json()
    assert page["character_class"] == saved.json()["character_class"] == "death_knight"


async def test_a_class_that_the_game_does_not_have_is_refused(clients, test_service):  # noqa: F811
    body = {**CHARACTER, "service_id": str(test_service.id), "character_class": "Bard"}
    ways = [
        await clients.customer.post("/orders/", json=body),
        await clients.customer.post("/customer/favorites", json={**body, "name": "Weekly"}),
        await clients.customer.post("/customer/characters", json={
            "name": "Arthas", "realm": "Draenor", "region": "eu", "faction": "horde", "character_class": "Bard",
        }),
    ]

    for refused in ways:
        assert refused.status_code == 422
        assert "This is not a class of the game. Choose one: Death Knight, Demon Hunter, Druid" in refused.text
