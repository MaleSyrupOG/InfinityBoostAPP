"""How the backend writes a number and an hour for people: in one way each, wherever it is said.

Covers:
- "1 order" and "2 orders", "15%" and "87.5%": one function each, and nobody writes them by hand
- An hour goes as Discord writes it, so each one reads it on their clock. A phone and an email get it in UTC, and they say so
- How long something took is written as on the web
- What only looks like one stays as it was written, and nobody misses their notice
"""
import asyncio
import re
from datetime import datetime
from pathlib import Path

import pytest
from fastapi import BackgroundTasks
from sqlalchemy import select

import app
from app.models.notification import Notification
from app.models.user import UserRole
from app.permissions import MANAGE_ORDERS
from app.services import email_service, push_service
from app.services.admin_notices import Discord, tell_admins
from app.wording import counted, in_utc, lasted, percent, time_mark
from tests.test_friend_reward import account  # noqa: F401  a fixture

APP = Path(app.__file__).resolve().parent
SOURCES = {
    path.relative_to(APP).as_posix(): path.read_text(encoding="utf-8") for path in APP.rglob("*.py") if path.name != "wording.py"
}
# A number and what it counts, always as many: "{minutes} minutes". Not the "{seats} seats" of "3 of 8 seats", nor a limit, as {MAX_ROWS}. The
# boosters of a team and the seats of a run are left out: where they are said, there are more than one
COUNTED = r"(?<!\} of )\{(?![A-Z_]{2}|[^{}]* if )[^{}]+\} (?:[a-z]+ )?(?:orders|minutes|hours|days|seconds|payments|payouts|people|services|mails|warnings|errors|customers)\b"
# What is only said when it is more than one
NEVER_ONE = (
    "{len(each)} orders", "{len(numbers)} custom orders", "{warned.warning_count} warnings", "{minutes} more minutes", "{full[0].seats + full[0].boosters} people",
    "are {people} people",
)
AT = datetime(2099, 1, 2, 20, 0)
MARK = "<t:4071067200:f>"


def _by_hand(pattern: str) -> list[tuple[str, str]]:
    return [(name, line.strip()) for name, text in SOURCES.items() for line in text.splitlines() if re.search(pattern, line)]


def test_one_is_one_and_the_others_are_many():
    assert [counted(number, "order") for number in (0, 1, 2, 1200)] == ["0 orders", "1 order", "2 orders", "1,200 orders"]
    assert [counted(number, "entry", "entries") for number in (1, 3)] == ["1 entry", "3 entries"]

    # "order{'s' if n != 1 else ''}", "seat(s)" and "'' if n == 1 else 's'"
    assert _by_hand(r"""[a-z]\{['"]s?['"] if |\{[^{}]*\} [a-z ]+\(s\)""") == []
    assert _by_hand(r"""['"]1 [a-z]""") == []  # "1 seat that is" if n == 1 else f"{n} seats that are"
    assert [(name, line) for name, line in _by_hand(COUNTED) if not any(one in line for one in NEVER_ONE)] == []
    assert len(SOURCES) > 140 and "models/order.py" in SOURCES  # files of the same name are all here


def test_a_percentage_has_the_decimals_that_it_needs():
    assert [percent(value) for value in (15, 87.5, 6.25, 0, 100, 33.33333)] == ["15%", "87.5%", "6.25%", "0%", "100%", "33.33%"]

    # Not the ones of a search: ilike(f"{text}%")
    assert [found for found in _by_hand(r"\}%|:\.\d%\}") if not re.search(r'ilike|"%\{', found[1])] == []


def test_an_hour_is_written_once_for_everybody():
    assert time_mark(AT) == MARK
    assert in_utc(f"It starts {MARK}, and it ends {time_mark(AT.replace(hour=22))}.") == "It starts Jan 2, 2099, 20:00 UTC, and it ends Jan 2, 2099, 22:00 UTC."

    assert _by_hand(r""":%d |:%H|\} UTC""") == []


def test_a_time_that_has_passed_is_written_as_on_the_web():
    """formatDuration, of utils/format.ts, without the "~" of what is only expected."""
    assert [lasted(minutes) for minutes in (0, 1, 45, 60, 95, 1570)] == ["under 1 min", "1 min", "45 min", "1h", "1h 35m", "26h 10m"]
    assert [lasted(minutes) for minutes in (0.5, 4.1 * 60, 2.5, 59.6)] == ["under 1 min", "4h 6m", "3 min", "1h"]  # as Math.round does it on the web


async def test_a_phone_and_an_email_say_the_hour_in_utc(monkeypatch):
    """Neither of them can write a time on the clock of who reads it."""
    pushed, mailed = [], []

    async def push(notice):
        pushed.append(notice["body"])

    monkeypatch.setattr(push_service, "_push", push)
    push_service.push_soon(user_id=None, title="Hi", body=f"Before {MARK}.")
    email_service.mail_soon(lambda **message: mailed.append(message), order_number="WOW-1", todo=f"Pay before {MARK}.", total_gold=5)
    await asyncio.gather(*push_service.on_their_way, *email_service.on_their_way)

    assert pushed == ["Before Jan 2, 2099, 20:00 UTC."]
    assert mailed == [{"order_number": "WOW-1", "todo": "Pay before Jan 2, 2099, 20:00 UTC.", "total_gold": 5}]


NO_DATE = ("<t:99999999999999:f>", "<t:253402300800:R>", f"<t:{'9' * 5000}:f>")


@pytest.mark.parametrize("mark", NO_DATE, ids=["far away", "the year 10000", "too long for a number"])
async def test_a_time_that_is_no_date_stays_as_it_was_written(mark, monkeypatch):
    """Somebody can write one, and whoever has to read the rest of it does."""
    assert in_utc(f"Before {mark}, or {MARK}.") == f"Before {mark}, or Jan 2, 2099, 20:00 UTC."

    pushed, mailed = [], []

    async def push(notice):
        pushed.append(notice["body"])
    monkeypatch.setattr(push_service, "_push", push)
    push_service.push_soon(user_id=None, title="Hi", body=mark)
    email_service.mail_soon(lambda **message: mailed.append(message), todo=mark)
    await asyncio.gather(*push_service.on_their_way, *email_service.on_their_way)
    assert (pushed, mailed) == ([mark], [{"todo": mark}])


async def test_every_admin_hears_of_it(db_session, admin_user, account, monkeypatch):  # noqa: F811
    """And so does their channel, which is told after them."""
    other = await account("Second", role=UserRole.ADMIN, roles=["customer", "admin"], admin_permissions=[MANAGE_ORDERS])
    tasks = BackgroundTasks()

    await tell_admins(db_session, MANAGE_ORDERS, "Somebody Does Not Agree", f"It ended {NO_DATE[0]}", "/admin", tasks=tasks, discord=Discord.CHANNEL)

    told = await db_session.scalars(select(Notification.user_id).where(Notification.message == f"It ended {NO_DATE[0]}"))
    assert {admin_user.id, other.id} <= set(told)
    assert len(tasks.tasks) == 1
