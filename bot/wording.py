"""How the bot writes a number for people, once for all of its messages. The backend has the same in app/wording.py, and the web in utils/format.ts."""
import re
from datetime import datetime, timezone


def counted(number: int, one: str, many: str | None = None) -> str:
    """"1 order" and "2 orders". `many` is for what does not only take an s: "booster waits" and "boosters wait"."""
    return f"{number:,} {one if number == 1 else many or f'{one}s'}"


def percent(value: float) -> str:
    """"15%" and "87.5%"."""
    return f"{round(value, 2):g}%"


def region_and_faction(region: str, faction: str) -> str:
    """Where a character plays, as the web writes it: "EU Horde"."""
    return f"{region.upper()} {faction.capitalize()}"


def payout_each(gold: int, boosters: int) -> str:
    """What a booster gets for an order. In a team it is what each one gets, and not a total that they share: the web says it like this too
    (payoutEach). Nothing means that nobody has said its price yet."""
    return f"{gold:,}g" + (" each" if boosters > 1 else "") if gold else "TBD"


def lasted(minutes: float) -> str:
    """How long something took: "45 min", "2h 30m" and "under 1 min"."""
    if minutes < 1:
        return "under 1 min"
    hours, rest = divmod(int(minutes + 0.5), 60)  # half a minute is one more, as Math.round does it on the web
    if not hours:
        return f"{rest} min"
    return f"{hours}h {rest}m" if rest else f"{hours}h"


def lasts(minutes: float) -> str:
    """About how long something lasts: "~2h 30m"."""
    return lasted(minutes) if minutes < 1 else f"~{lasted(minutes)}"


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
