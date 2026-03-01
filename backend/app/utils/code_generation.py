"""Shared code generation utilities for payment and verification codes."""
import secrets
import string


def generate_payment_code() -> str:
    """Generate a unique payment code like PAY-XXXXXX.

    Uses cryptographically secure random selection.
    Excludes visually confusing characters: O, 0, I, 1, L.
    """
    chars = string.ascii_uppercase + string.digits
    chars = chars.replace('O', '').replace('0', '').replace('I', '').replace('1', '').replace('L', '')
    code = ''.join(secrets.choice(chars) for _ in range(6))
    return f"PAY-{code}"
