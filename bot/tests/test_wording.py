"""How the bot writes a number for people: in one way each, wherever it is said, as the web and the backend do.

Covers:
- "1 order" and "2 orders", "15%" and "87.5%": one function each, and nobody writes them by hand
- An hour of the API, where Discord does not show it on the clock of who reads it
"""
import re
from datetime import datetime, timezone
from pathlib import Path

from wording import counted, in_utc, percent, said_in_utc

BOT = Path(__file__).resolve().parents[1]
SOURCES = {
    path.relative_to(BOT).as_posix(): path.read_text(encoding="utf-8") for path in BOT.rglob("*.py")
    if "tests" not in path.parts and path.name != "wording.py"
}
# A number and what it counts, always as many, as in backend/tests/test_wording.py: "{minutes} minutes", and not the "{seats} seats" of "3 of 8 seats",
# nor "1.5 hours"
COUNTED = r"(?<!\} of )\{(?![A-Z_]{2}|[^{}]* if |[^{}]*:\.?\d?[fg]\})[^{}]+\}(?:\*\*)? (?:[a-z]+ )?(?:orders|minutes|hours|days|seconds|payments|payouts|people|services|mails|errors|customers|applications)\b"


def _by_hand(pattern: str) -> list[tuple[str, str]]:
    return [(name, line.strip()) for name, text in SOURCES.items() for line in text.splitlines() if re.search(pattern, line)]


def test_one_is_one_and_the_others_are_many():
    assert [counted(number, "order") for number in (0, 1, 2, 1200)] == ["0 orders", "1 order", "2 orders", "1,200 orders"]
    assert [counted(number, "booster waits", "boosters wait") for number in (1, 3)] == ["1 booster waits", "3 boosters wait"]

    # "order{'s' if n != 1 else ''}" and "booster(s)"
    assert _by_hand(r"""[a-z]\{['"]s?(?: \w+)?['"] if |\{[^{}]*\} [a-z ]+\(s\)""") == []
    assert _by_hand(r"""['"]1 [a-z]""") == []  # "1 payment waits" if n == 1 else f"{n} payments wait"
    # The orders of a payout are only counted when they are more than five
    assert [(name, line) for name, line in _by_hand(COUNTED) if "{len(order_numbers)} orders" not in line] == []
    assert len(SOURCES) > 40 and "cogs/orders.py" in SOURCES


def test_a_percentage_has_the_decimals_that_it_needs():
    assert [percent(value) for value in (15, 87.5, 6.25, 0, 100, 33.33333)] == ["15%", "87.5%", "6.25%", "0%", "100%", "33.33%"]

    assert _by_hand(r"\}%") == []


def test_an_hour_can_be_said_in_utc():
    assert in_utc("Wrote it on <t:4071067200:f>, and left <t:4071067200:R>.") == "Wrote it on Jan 2, 2099, 20:00 UTC, and left Jan 2, 2099, 20:00 UTC."
    # What only looks like one stays as it was written
    for mark in ("<t:99999999999999:f>", "<t:253402300800:R>", f"<t:{'9' * 5000}:f>"):
        assert in_utc(f"Wrote it on {mark}") == f"Wrote it on {mark}"
    assert said_in_utc(datetime(2026, 12, 31, 14, tzinfo=timezone.utc)) == "Dec 31, 2026, 14:00 UTC"
    assert said_in_utc(datetime(2026, 12, 3, 9, 5, tzinfo=timezone.utc), with_year=False) == "Dec 3, 09:05 UTC"  # in a menu, where the year does not fit
    # One is written in another way: what a customer asked for, as the form of /schedule does
    assert sorted(name for name, _ in _by_hand(r":%d |:%H|:%b|\} UTC")) == ["roll_embed.py"]
