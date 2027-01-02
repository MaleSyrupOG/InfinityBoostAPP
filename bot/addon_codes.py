"""The texts that somebody copies from Discord to the addon of the game: Base64 of a JSON after a prefix, and the code that unlocks it.

It needs nothing of Discord: backend/tests/test_addon_and_bot.py takes it to the real files of the addon.
"""
import base64
import json
import re

# What /ib verify gives: IBV-Name-Realm-Region-Faction-Code. A name has no hyphen, and a realm can have one: Azjol-Nerub. The code has 10
# letters, and 6 in the first versions of the addon: more than those are taken too, so that a longer one is not refused some day.
TOKEN = re.compile(r"^IBV-([^-]+)-(.+)-([^-]+)-([^-]+)-([0-9a-fA-F]{6,16})$")

# The capitals that the addon knows (SmallLetters): A to Z, the ones with an accent and the Cyrillic ones. No other, or the codes are not the same
CAPITALS = re.compile("[A-ZÀ-ÖØ-ÞЀ-Я]")


def addon_code(prefix: str, said: dict) -> str:
    """The names go as they are, as in backend/app/services/addon_codes.py: the addon does not read the codes of JSON for a letter
    with an accent."""
    text = json.dumps(said, separators=(",", ":"), ensure_ascii=False)
    return f"[{prefix}:1]{base64.b64encode(text.encode()).decode()}"


def code_of(name: str, realm: str) -> str:
    """The code that unlocks the addon for that character. The addon makes the same one (IBTools:CodeOf), so an admin can give it without its
    token. They write both by hand: a name has one capital in the game, and the spaces, the signs and the capitals of a realm do not count."""
    letters = re.sub(r"[\W_]", "", realm)
    code = 0
    for byte in CAPITALS.sub(lambda letter: letter[0].lower(), f"{name.strip().capitalize()}-{letters}").encode():
        code = (code * 257 + byte) % 2**40
    return f"{code:010x}"
