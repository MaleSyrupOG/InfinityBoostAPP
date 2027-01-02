"""Centralized input validation utilities.

All user-facing validators live here to avoid duplication across schema files.
"""
import html
import json
import re
import unicodedata
from datetime import datetime, timezone
from functools import partial
from typing import Annotated
from urllib.parse import urlparse

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from pydantic import AfterValidator, Field
from starlette.datastructures import UploadFile
from starlette.requests import HTTPConnection

from app.wording import CATEGORY_NAMES
from app.wow_classes import class_key


OUT_OF_THE_CALENDAR = "This date is out of the calendar"


def to_utc(value: datetime) -> datetime:
    try:
        return value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo else value
    except OverflowError:  # the first day of the year 1 in Kiribati is a day before it in UTC
        raise ValueError(OUT_OF_THE_CALENDAR)


# A time that somebody sends to be stored: it can have a zone, and the database only takes UTC without one.
UtcDateTime = Annotated[datetime, AfterValidator(to_utc)]


# The largest price. It is also the limit of every other number that is saved without one of its own: a column of
# 32 bits holds little more than twice this.
MAX_NUMBER = 999_999_999


def _needs_text(value: str) -> str:
    if not value.strip():
        raise ValueError("It needs a name")
    return value


# What the catalogue calls a service or an option: as long as its column.
Name = Annotated[str, Field(max_length=100), AfterValidator(_needs_text)]
# The version of an order that somebody has on their screen. It is compared in the database.
OrderVersion = Annotated[int, Field(ge=0, le=MAX_NUMBER)]


def sanitize_string(value: str, max_length: int = 500) -> str:
    """Sanitize string input: HTML-escape and trim to max_length."""
    if not value:
        return value
    sanitized = html.escape(value.strip())
    return sanitized[:max_length]


# The codes that html.escape writes, with "&" the last one: its code is the beginning of the others.
_CODES = tuple((html.escape(char), char) for char in "<>\"'&")


def as_written(value):
    """What somebody wrote, before sanitize_string: for the pages and for Discord, which show the codes of HTML as they are. Also
    inside a list or a dict. The columns of app/models/written.py do it on their own.

    Only those codes: html.unescape reads "&region=eu" as one, and the bot saves the notes of its orders as they came.
    """
    if isinstance(value, str):
        for code, char in _CODES:
            value = value.replace(code, char)
        return value
    if isinstance(value, list):
        return [as_written(one) for one in value]
    if isinstance(value, dict):
        return {name: as_written(one) for name, one in value.items()}
    return value


def validate_wow_name(value: str, what: str = "name") -> str:
    """A name as the game writes it: the letters of any alphabet, because it sells in Europe, Korea and Taiwan too.

    `what` is how whoever reads the refusal calls it. A realm can have parentheses: Aggra (Português).
    """
    # An accent can come as a character of its own, and the game counts it with its letter.
    name = " ".join(unicodedata.normalize("NFC", value).split())
    allowed = r"[\w '()\-]+" if what == "realm" else r"[\w '\-]+"
    if not 2 <= len(name) <= 50 or not re.fullmatch(allowed, name):
        raise ValueError(f"The {what} must have 2 to 50 letters, digits, spaces, apostrophes or hyphens")
    if what != "realm" and name[0] in "-'":
        raise ValueError(f"The {what} must begin with a letter")
    return name


def validate_linked_name(value: str) -> str:
    """The name of a character that somebody links: the game has it exactly like this. An order takes more, because an admin reads it
    before anybody plays it, and this one goes by itself in the invites and in the mails of the addon."""
    name = unicodedata.normalize("NFC", value).strip()
    if not re.fullmatch(r"[^\W\d_]{2,12}", name):
        raise ValueError("The name of a character has 2 to 12 letters and nothing else. Its realm goes apart")
    return name


def is_in_the_game(name: str, realm: str) -> bool:
    """Can there be such a character? For what was saved before anybody looked at it."""
    try:
        return validate_linked_name(name) == name and bool(validate_wow_name(realm, "realm")) and realm.isprintable()
    except ValueError:
        return False


def validate_discord_id(value: str) -> str:
    """Validate a Discord snowflake ID: digits only, 17-20 characters."""
    stripped = value.strip()
    if not re.fullmatch(r"[0-9]{17,20}", stripped):
        raise ValueError("A Discord ID has 17 to 20 digits. In Discord, right-click the person and choose Copy User ID")
    return stripped


def refuse_bundle_mark(value: str, what: str = "notes") -> str:
    """Only the server writes [BUNDLE...] in the notes of an order, and the older ones are recognised by it.

    What was bought is never read from there: Order.sold_as has it from bundle_id.
    """
    # As it is seen: without what has no width of its own, such as an accent or an invisible space.
    seen = "".join(char for char in unicodedata.normalize("NFKD", value) if unicodedata.category(char) not in ("Mn", "Cf"))
    if re.search(r"\[(?:[^\w\[]|_)*bundle", seen, re.IGNORECASE):
        raise ValueError(f"The {what} cannot say that this is a bundle. A bundle is ordered on its own page")
    return value


# What every route that creates an order takes. With these types a new route has the same rules.
CharacterName = Annotated[str, AfterValidator(partial(validate_wow_name, what="character name"))]
LinkedName = Annotated[str, AfterValidator(validate_linked_name)]
RealmName = Annotated[str, AfterValidator(partial(validate_wow_name, what="realm"))]
ClassName = Annotated[str, AfterValidator(lambda value: value and class_key(value))]  # a form sends ""
DiscordId = Annotated[str, AfterValidator(validate_discord_id)]

# What each of these looks like. An account of before can have any text, so whoever reads one looks too (services/accounts.py).
# An address is one, for a mail server and in the line of a message: nothing in it makes two, nor another line
EMAIL = re.compile(r"""[^\s@,;:<>()\[\]\\"\x00-\x1f\x7f]+@(?:[^\W_](?:[\w-]*[^\W_])?\.)+[^\W_][\w-]*[^\W_]""")
BATTLE_TAG = re.compile(r"[^\W\d_]\w{1,11}#\d{4,8}")


def _looks_like(form: re.Pattern, refusal: str, value: str | None) -> str | None:
    """Empty is none: whoever empties it in Settings takes it off."""
    value = (value or "").strip() or None
    if value and not form.fullmatch(value):
        raise ValueError(refusal)
    return value


Email = Annotated[str | None, Field(max_length=254), AfterValidator(
    partial(_looks_like, EMAIL, "This is not an email address. It looks like name@example.com"))]
BattleTag = Annotated[str | None, Field(max_length=50), AfterValidator(
    partial(_looks_like, BATTLE_TAG, "This is not a Battle.net tag. It looks like Name#1234"))]
OrderNotes = Annotated[str, AfterValidator(refuse_bundle_mark)]


def refuse_out_of_order(steps: list[tuple[str, int]]) -> None:
    """Each tier, or milestone, asks for more completed orders than the one before. steps: the name and the orders of each.

    Raises ValueError with the reason, for the admin who changes them.
    """
    for (lower, fewer), (name, orders) in zip(steps, steps[1:]):
        if orders <= fewer:
            raise ValueError(f"{name} has to ask for more completed orders than {lower}: {orders} is not more than {fewer}")


def validate_url(value: str, allowed_domains: list[str] | None = None) -> str:
    """Validate a URL via urlparse and optional domain whitelist."""
    if not value:
        return value
    stripped = value.strip()
    parsed = urlparse(stripped)
    if parsed.scheme not in ("http", "https"):
        raise ValueError("URL must use http or https scheme")
    if not parsed.netloc:
        raise ValueError("URL must include a valid hostname")
    if allowed_domains:
        # Only the plain name of a site, with its port: a browser reads the same in it.
        hostname = (parsed.hostname or "") if re.fullmatch(r"[A-Za-z0-9.-]+(:\d+)?", parsed.netloc) else ""
        if not any(hostname == d or hostname.endswith(f".{d}") for d in allowed_domains):
            raise ValueError(f"URL domain must be one of: {', '.join(allowed_domains)}")
    return stripped


def only_what_was_chosen(options: dict | None) -> dict | None:
    """The options of an order that have a value: the ones of its service, which check_options looks at. A form also sends the others,
    without one, and nobody looks at their names."""
    return {name: value for name, value in (options or {}).items() if value is not None} or None


def validate_dict_size(value: dict | list | None, max_bytes: int = 10240) -> dict | list | None:
    """Validate that a dict's JSON serialization does not exceed max_bytes. Or a list's."""
    if value is None:
        return value
    serialized = json.dumps(value, separators=(",", ":"))
    if len(serialized.encode("utf-8")) > max_bytes:
        raise ValueError(f"Data too large (max {max_bytes} bytes)")
    return value


# What goes whole in a column of JSON, which has no size of its own. A list has a length too: its size is looked at once all of it is read.
SmallDict = Annotated[dict, AfterValidator(validate_dict_size)]
SmallTexts = Annotated[list[str], Field(max_length=500), AfterValidator(validate_dict_size)]


def _is_sold(category: str) -> str:
    if category not in CATEGORY_NAMES:
        raise ValueError("There is no kind of service with this name")
    return category


# The kind of a service (ServiceCategory) where it is saved as text: in a sale, in a rule of the time limits and in the list of a game
KindOfService = Annotated[str, Field(max_length=50), AfterValidator(_is_sold)]
KindsOfService = Annotated[SmallTexts, AfterValidator(lambda kinds: [_is_sold(one) for one in kinds])]


# A null character, and half of one that is written with two, such as an emoji that was cut.
_UNSAVABLE = re.compile("[\x00\ud800-\udfff]")


def _unsavable(sent: object) -> list[str] | None:
    """The names that lead to the first text that cannot be saved, in what somebody sent. None if all of it can."""
    # The way to each value is a link, (way to what holds it, name), so what is inside the same shares it. A list for
    # each value would take the size of the body times how deep it goes.
    left: list[tuple[tuple | None, object]] = [(None, sent)]
    while left:
        way, value = left.pop()
        if isinstance(value, str):
            found = _UNSAVABLE.search(value)
        elif isinstance(value, dict):
            found = any(map(_UNSAVABLE.search, value))
            left.extend(((way, name), inside) for name, inside in value.items())
        else:
            found = None
            if isinstance(value, UploadFile):
                left.append((way, value.filename))
            elif isinstance(value, (list, tuple)):
                left.extend((way, inside) for inside in value)
        if found:
            names = []
            while way:
                way, name = way
                names.append(name)
            return names[::-1]
    return None


async def refuse_unsavable_text(connection: HTTPConnection) -> None:
    """PostgreSQL has no way to save some characters, so no route takes them. It is a dependency of the whole app: a
    new field has the rule without asking for it.
    """
    if not isinstance(connection, Request):
        return  # the live connection saves nothing of what it is sent
    body: object = None
    # FastAPI has read it already, and gives it again. One that the route does not take is not read for this.
    if getattr(connection.scope.get("route"), "body_field", None):
        if "form" in connection.headers.get("content-type", ""):
            form = await connection.form()
            body = {name: form.getlist(name) for name in form}
        else:
            try:
                body = await connection.json()
            except (ValueError, RecursionError):  # broken, or with too many lists inside others
                pass  # its route says what is wrong with it
    parts = {
        "path": connection.path_params,
        "query": {name: connection.query_params.getlist(name) for name in connection.query_params},
        "body": body,
    }
    for part, sent in parts.items():
        names = _unsavable(sent)
        if names is not None:
            text = f"The text in {'.'.join(names)}" if names else "A text"
            raise RequestValidationError([{
                "type": "value_error", "loc": (part, *names),
                "msg": f"{text} has a character that cannot be saved. Write it again",
            }])
