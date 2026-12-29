"""What the bot does with what people write: is it an order number, and how do others read it."""
import re

# The orders of a partner have a number of their own (partner_create_order in the backend)
_ORDER_NUMBER_RE = re.compile(r"^(?:[A-Z]{2,5}-\d{1,6}|PTR-[0-9A-F]{10})$")


def validate_order_number(value: str) -> str | None:
    """Validate and normalise an order number.

    Returns the uppercased order number if it matches the expected
    ``XX-NNNNNN`` pattern (2-5 uppercase letters, dash, 1-6 digits), or
    the one of the orders of a partner, or *None* if the value is invalid.
    """
    normalised = value.strip().upper()
    if _ORDER_NUMBER_RE.match(normalised):
        return normalised
    return None


def as_text(written: str, limit: int | None = None) -> str:
    """What somebody wrote, for a message that others read: whole, or as much as `limit` takes.

    In an embed, [text](address) is a link that shows only the text. Like this both are read. discord.utils.escape_markdown is
    not enough: with two in one line, it leaves the second one.
    """
    text = written.replace("](", r"]\(")
    return text if limit is None or len(text) <= limit else f"{text[:limit - 1]}…"


def linked_character(saved: dict, which: str = "character") -> str:
    """The character that somebody linked, or the one that gets their gold ("payment_character"), for a message. The API takes any
    text for them: only the character of an order has the rules of the game."""
    return as_text(f"{saved[f'{which}_name']}-{saved[f'{which}_realm']}")
