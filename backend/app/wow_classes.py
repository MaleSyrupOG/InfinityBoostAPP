"""The classes of the game with their specializations. This is the only list: the web and the bot read it with GET /config/classes.

The armour comes from the class and the role from the specialization, so nobody can say that they tank with a Fire Mage. A
specialization is always saved with its class: Frost, Holy, Protection and Restoration are the name of two of them.

Checked one by one on 29 December 2026 with warcraft.wiki.gg (Class and Specialization). Demon Hunter, Hunter and Evoker, also with
their pages on worldofwarcraft.blizzard.com. Survival fights in melee, and Devourer from afar, with spells.
"""
import re
from dataclasses import dataclass
from typing import Literal, get_args

Armor = Literal["plate", "mail", "leather", "cloth"]
ARMORS: tuple[str, ...] = get_args(Armor)


@dataclass(frozen=True)
class Spec:
    key: str
    name: str
    role: str  # a GameRole (schemas/user.py)


@dataclass(frozen=True)
class WowClass:
    key: str  # what is saved: "death_knight"
    name: str
    armor: str
    specs: tuple[Spec, ...]


# Each role has the names of its specializations.
_GAME = {
    "Death Knight": ("plate", {"tank": "Blood", "mdps": "Frost, Unholy"}),
    "Demon Hunter": ("leather", {"rdps": "Devourer", "mdps": "Havoc", "tank": "Vengeance"}),
    "Druid": ("leather", {"rdps": "Balance", "mdps": "Feral", "tank": "Guardian", "healer": "Restoration"}),
    "Evoker": ("mail", {"rdps": "Augmentation, Devastation", "healer": "Preservation"}),
    "Hunter": ("mail", {"rdps": "Beast Mastery, Marksmanship", "mdps": "Survival"}),
    "Mage": ("cloth", {"rdps": "Arcane, Fire, Frost"}),
    "Monk": ("leather", {"tank": "Brewmaster", "healer": "Mistweaver", "mdps": "Windwalker"}),
    "Paladin": ("plate", {"healer": "Holy", "tank": "Protection", "mdps": "Retribution"}),
    "Priest": ("cloth", {"healer": "Discipline, Holy", "rdps": "Shadow"}),
    "Rogue": ("leather", {"mdps": "Assassination, Outlaw, Subtlety"}),
    "Shaman": ("mail", {"rdps": "Elemental", "mdps": "Enhancement", "healer": "Restoration"}),
    "Warlock": ("cloth", {"rdps": "Affliction, Demonology, Destruction"}),
    "Warrior": ("plate", {"mdps": "Arms, Fury", "tank": "Protection"}),
}


def _key(name: str) -> str:
    return name.lower().replace(" ", "_")


CLASSES: dict[str, WowClass] = {
    _key(name): WowClass(_key(name), name, armor, tuple(
        Spec(_key(spec), spec, role) for role, specs in roles.items() for spec in specs.split(", ")
    )) for name, (armor, roles) in _GAME.items()
}
_WITHOUT_SPACES = {key.replace("_", ""): key for key in CLASSES}


def class_key(written: str) -> str:
    """The key of a class, however it is written: a partner sends "Death Knight", the web its key and the game "DEATHKNIGHT".

    Raises ValueError with the ones that there are.
    """
    key = _WITHOUT_SPACES.get(re.sub(r"[\s_-]", "", written.lower()))
    if key is None:
        names = ", ".join(one.name for one in CLASSES.values())
        raise ValueError(f"This is not a class of the game. Choose one: {names}")
    return key


def role_of(character_class: str, spec: str) -> str:
    """What somebody does in a run: a GameRole. Both are keys."""
    return next(one.role for one in CLASSES[character_class].specs if one.key == spec)


def plays(character_class: str, spec: str) -> str:
    """How it is read: "Fire Mage". Both are keys."""
    has = CLASSES[character_class]
    return f"{next(one.name for one in has.specs if one.key == spec)} {has.name}"


def check_spec(character_class: str, spec: str) -> None:
    """Raises ValueError unless the class has this specialization. Both are keys."""
    has = CLASSES[character_class]
    if spec not in {one.key for one in has.specs}:
        raise ValueError(f"The class {has.name} has no such specialization. Choose one: {', '.join(one.name for one in has.specs)}")
