"""The lists that the admins read in pages: what they look for and the order that they want are of all the rows, and not of the ones
that came. Each route says which columns can do it.
"""
from typing import Annotated, Literal, Mapping

from fastapi import Query
from sqlalchemy import Select, or_

Search = Annotated[str | None, Query(max_length=100, description="Only the rows that have this text somewhere in what the list looks at")]
Direction = Annotated[Literal["asc", "desc"], Query(description="Of `sort`. Without it, the newest go first")]


def has_text(search: str, *columns):
    """Condition: one of these has that text, whatever its capitals. What was written means itself: "50%" is no pattern."""
    return or_(*(column.icontains(search.strip(), autoescape=True) for column in columns))


def in_order(query: Select, by: Mapping[str, object], sort: str | None, direction: str, newest, row_id) -> Select:
    """`by`: the column of each name that the route takes. The id comes last, so that two rows that are the same for the order
    do not change places between two pages: one would be in both, and the other in none."""
    order = [newest.desc(), row_id.desc()] if sort is None else [by[sort], newest, row_id]
    if sort and direction == "desc":
        order = [column.desc() for column in order]
    return query.order_by(*order)
