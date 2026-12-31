"""How the bot writes a number for people, once for all of its messages. The backend has the same in app/wording.py, and the web in utils/format.ts."""
import re
from datetime import datetime, timezone


def counted(number: int, one: str, many: str | None = None) -> str:
    """"1 order" and "2 orders". `many` is for what does not only take an s: "booster waits" and "boosters wait"."""
    return f"{number:,} {one if number == 1 else many or f'{one}s'}"


def percent(value: float) -> str:
    """"15%" and "87.5%"."""
    return f"{round(value, 2):g}%"


def said_in_utc(at: datetime, *, with_year: bool = True) -> str:
    """"Dec 31, 2026, 14:00 UTC", with the day as the web writes it. The year is only left out where it does not fit."""
    return f"{at:%b} {at.day}, {f'{at.year}, ' if with_year else ''}{at:%H:%M} UTC"


def _utc(mark: re.Match[str]) -> str:
    try:
        return said_in_utc(datetime.fromtimestamp(int(mark[1]), timezone.utc))
    except (ValueError, OverflowError, OSError):  # no calendar has it: somebody wrote it, and it stays as they did
        return mark[0]


def in_utc(text: str) -> str:
    """An hour of the API is a mark that Discord shows on the clock of who reads it. A menu and a file show the mark itself."""
    return re.sub(r"<t:(\d+):\w>", _utc, text)
