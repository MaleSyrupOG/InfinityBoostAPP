"""The texts that somebody copies from Discord to the addon of the game: Base64 of a JSON after a prefix.

It needs nothing of Discord: backend/tests/test_addon_and_bot.py takes it to the real files of the addon.
"""
import base64
import json


def addon_code(prefix: str, said: dict) -> str:
    """The names go as they are, as in backend/app/services/addon_codes.py: the addon does not read the codes of JSON for a letter
    with an accent."""
    text = json.dumps(said, separators=(",", ":"), ensure_ascii=False)
    return f"[{prefix}:1]{base64.b64encode(text.encode()).decode()}"
