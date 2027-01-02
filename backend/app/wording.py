"""How a number, an hour and a category are written for people, once for the whole backend.

The web has the same in utils/format.ts, and the bot in wording.py.
"""
import re
from datetime import datetime, timezone

# The kinds of service, as the web calls them (CATEGORY_DISPLAY in services/api/services.ts)
CATEGORY_NAMES = {
    "MYTHIC_PLUS": "Mythic+", "RAID": "Raids", "PVP": "PvP", "LEVELING": "Leveling", "ACHIEVEMENT": "Achievements",
}

# The states of a payout, for whoever sends it and whoever gets it, as the web (status.ts) and Discord (looks.py) call them
PAYOUT_STATES = {
    "pending": "Code Ready", "awaiting_confirmation": "Awaiting Confirmation", "confirmed": "Confirmed", "expired": "Expired", "cancelled": "Cancelled",
}

# How a dispute ended, as its page (`resolution` in status.ts) and Discord (looks.py) call it
DISPUTE_ENDS = {
    "full_refund": "Full Refund", "partial_refund": "Partial Refund", "redo_service": "Redo Service", "booster_warning": "Booster Warning",
    "booster_suspended": "Booster Suspended", "no_action": "No Action Needed", "customer_banned": "Customer Banned",
}


def category_name(category: str) -> str:
    """The name of a kind of service, also of one that is not sold any more, and of what a booster says that they boost (Specialty)."""
    category = str(getattr(category, "value", category)).upper()
    return CATEGORY_NAMES.get(category) or category.replace("_", " ").title()


def counted(number: int, one: str, many: str | None = None) -> str:
    """"1 order" and "2 orders". `many` is for what does not only take an s: "payout is" and "payouts are"."""
    return f"{number:,} {one if number == 1 else many or f'{one}s'}"


def percent(value: float) -> str:
    """"15%" and "87.5%"."""
    return f"{round(value, 2):g}%"


def lasted(minutes: float) -> str:
    """How long something took: "45 min", "2h 30m" and "under 1 min". The web has the same for what is only expected, with a "~" (formatDuration)."""
    if minutes < 1:
        return "under 1 min"
    hours, rest = divmod(int(minutes + 0.5), 60)  # half a minute is one more, as Math.round does it on the web
    if not hours:
        return f"{rest} min"
    return f"{hours}h {rest}m" if rest else f"{hours}h"


def time_mark(at: datetime) -> str:
    """A time in the text of a notice. Discord shows it on the clock of whoever reads it, and so does the web (showTimes in
    utils/format.ts). A phone and an email get it in UTC (in_utc)."""
    return f"<t:{int(at.replace(tzinfo=timezone.utc).timestamp())}:f>"


def _utc(mark: re.Match[str]) -> str:
    """"Dec 31, 2026, 14:00 UTC", with the day as the web writes it."""
    try:
        at = datetime.fromtimestamp(int(mark[1]), timezone.utc)
        return f"{at:%b} {at.day}, {at:%Y, %H:%M} UTC"
    except (ValueError, OverflowError, OSError):  # no calendar has it: somebody wrote it, and it stays as they did
        return mark[0]


def in_utc(text: str) -> str:
    """The notification of a phone, or an email, cannot say a time on the clock of who reads it (time_mark)."""
    return re.sub(r"<t:(\d+):\w>", _utc, text)
