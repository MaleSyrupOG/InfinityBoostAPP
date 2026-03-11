"""Input validation helpers for the Discord bot."""
import re

_ORDER_NUMBER_RE = re.compile(r"^[A-Z]{2,5}-\d{1,6}$")


def validate_order_number(value: str) -> str | None:
    """Validate and normalise an order number.

    Returns the uppercased order number if it matches the expected
    ``XX-NNNNNN`` pattern (2-5 uppercase letters, dash, 1-6 digits),
    or *None* if the value is invalid.
    """
    normalised = value.strip().upper()
    if _ORDER_NUMBER_RE.match(normalised):
        return normalised
    return None
