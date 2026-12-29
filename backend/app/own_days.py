"""The days of a filter, which begin and end when they do for whoever looks.

The page sends the moment when its first day begins and the one when its last day ends, which is when the next one begins, and
every route compares with those two in the same way: from the first one, and before the second. A caller that sends only a date
has the whole day of UTC.
"""
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from functools import partial
from typing import Annotated

from fastapi import HTTPException
from pydantic import AfterValidator, BeforeValidator
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.validation import OUT_OF_THE_CALENDAR, to_utc

_A_DATE = re.compile(r"\d{4}-\d\d-\d\d")


def _moment(days: int, value: object) -> object:
    """A date is the moment when its day begins, or when it ends with `days` 1. Anything else is a moment already."""
    if not isinstance(value, str) or not _A_DATE.fullmatch(value):
        return value
    try:
        return datetime.combine(date.fromisoformat(value) + timedelta(days=days), time.min)
    except OverflowError:
        raise ValueError(OUT_OF_THE_CALENDAR)


# What a filter sends for its first day and for its last one: compare them with >= and <
FirstDay = Annotated[datetime, BeforeValidator(partial(_moment, 0)), AfterValidator(to_utc)]
LastDay = Annotated[datetime, BeforeValidator(partial(_moment, 1)), AfterValidator(to_utc)]


def so_long_before(moment: datetime, span: timedelta) -> datetime:
    """Or the first moment of the calendar: a year that somebody is writing is 2 before it is 2026. Days that end before they begin
    have nothing before them."""
    span = max(span, timedelta(0))
    return moment - span if moment - datetime.min > span else datetime.min


@dataclass
class Days:
    """Some days in a row, for a chart that puts them in weeks or in months: those are the ones of whoever looks too."""
    begin: datetime
    end: datetime
    zone: str
    first: date
    last: date

    def at_theirs(self, column):
        """A time of the database, on their clock."""
        return func.timezone(self.zone, func.timezone("UTC", column))


async def days_of(db: AsyncSession, begin: datetime | None, end: datetime | None, zone: str | None) -> Days:
    """The days that a chart asks for. Without them, the last twelve weeks. A day that no calendar has for whoever looks is refused, as
    the types above do."""
    if end is None:
        end = datetime.combine(datetime.now(timezone.utc).date() + timedelta(days=1), time.min)
    if begin is None:
        begin = so_long_before(end, timedelta(weeks=12, days=1))
    if end == datetime.min:
        raise HTTPException(422, OUT_OF_THE_CALENDAR)
    last = end - timedelta(microseconds=1)
    # The database knows the names that the browsers still use, and Python does not. With one that nobody knows, UTC.
    for name in (zone, "UTC") if zone else ("UTC",):
        try:
            async with db.begin_nested():
                theirs = (await db.execute(select(*(
                    func.date(func.timezone(name, func.timezone("UTC", moment))) for moment in (begin, last)
                )))).one()
            return Days(begin, end, name, *theirs)
        except DBAPIError:
            continue
        except ValueError:  # the database has a day before the year 1, and another after 9999
            raise HTTPException(422, OUT_OF_THE_CALENDAR)
    raise ValueError("The database does not know UTC")
