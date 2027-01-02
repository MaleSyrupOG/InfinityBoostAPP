"""The codes that somebody carries between the app and the addon of the game (addon/InfinityBoostTools): Base64 of a JSON after a prefix.

| Code | Who makes it | What it has |
|---|---|---|
| [IBGold:1] | this module | `list` and `rows`: the mails to send, each one with its `id`, `to`, `gold` and `subject` |
| [IBSent:1] | the addon that sent them | `list`, `character` and `sent`: the `id` of each one, its `gold` and when (`at`) |
| [IBArrived:1] | the addon of an admin | `character` and `mails`: the `sender`, the `code` of the order, the `copper` and when it arrived (`at`) |

Only this module writes the first one and reads the other two: the web and the bot carry the text. The addon runs on the computer of
whoever uses it, so what comes back is what they say, and it does nothing that they could not do with a button. Times are seconds since
1970. tests/test_addon_and_api.py takes one of each kind to the real files of the addon and back.
"""
import base64
import binascii
import json
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Annotated, Literal, Sequence, TypeVar

from fastapi import HTTPException
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError

from app.models.order import Order
from app.validation import MAX_NUMBER

GOLD, SENT, ARRIVED = "[IBGold:1]", "[IBSent:1]", "[IBArrived:1]"

MOST = 50  # rows of a code. With them [IBSent:1] fits in what an option of a command of Discord takes, 6,000 characters
LONGEST = 20_000  # more than the longest one of 50 mails. Nothing longer is decoded
COPPER = 10_000  # what 1 gold is in the game
# What the game takes in a mail: a character has no more gold, and neither has the box where it is written. And in a subject. Both are
# in its own files, Blizzard_MoneyFrame/Mainline/MoneyInputFrame.xml and Blizzard_MailFrame/MailFrame.xml.
MOST_IN_A_MAIL = 9_999_999
SUBJECT = 64


# ------------------------------------------------------------------------------------------------------------ the ids


@dataclass(frozen=True)
class RowOf:
    """What a row of a list pays: a payout, or the gold of an order that its advertiser hands over."""
    kind: Literal["booster", "advertiser", "order"]
    payout: uuid.UUID | None = None
    order_number: str | None = None
    arrived: int = 0  # how much of the order an admin had when the list was made. With another part, what is left is another row

    def __str__(self) -> str:
        if self.kind == "order":
            return f"o:{self.order_number}:{self.arrived}"
        return f"{self.kind[0]}:{self.payout.hex}"


def row_of_order(order: Order) -> RowOf:
    return RowOf("order", order_number=order.order_number, arrived=order.gold_paid or 0)


def what_it_pays(row_id: str) -> RowOf | None:
    """None: no list has this id."""
    if found := re.fullmatch(r"([ab]):([0-9a-f]{32})", row_id):
        return RowOf("booster" if found[1] == "b" else "advertiser", payout=uuid.UUID(found[2]))
    if found := re.fullmatch(r"o:([A-Z0-9\-]{1,20}):([0-9]{1,10})", row_id):
        return RowOf("order", order_number=found[1], arrived=int(found[2]))
    return None


# ----------------------------------------------------------------------------------------------- to the addon


@dataclass
class Mail:
    """A mail to send."""
    of: RowOf
    to: str
    gold: int
    subject: str


def gold_code(mails: Sequence[Mail]) -> str:
    """[IBGold:1]. The names go as they are: the addon does not read the codes of JSON for a letter with an accent."""
    text = json.dumps({
        "list": uuid.uuid4().hex[:12],
        "rows": [{"id": str(mail.of), "to": mail.to, "gold": mail.gold, "subject": mail.subject} for mail in mails],
    }, separators=(",", ":"), ensure_ascii=False)
    return GOLD + base64.b64encode(text.encode()).decode()


def subject_of(numbers: Sequence[str]) -> str:
    """The orders that a payout pays, as many as a subject takes."""
    if not numbers:
        return "InfinityBoost"
    said = f"InfinityBoost {', '.join(numbers)}"
    shown = len(numbers)
    while len(said) > SUBJECT:
        shown -= 1
        said = f"InfinityBoost {', '.join(numbers[:shown])} +{len(numbers) - shown}"
    return said


# --------------------------------------------------------------------------------------------- from the addon


def _to_show(text: str) -> str:
    if not text.isprintable():
        raise ValueError("not a name")
    return text


Name = Annotated[str, Field(min_length=1, max_length=100), AfterValidator(_to_show)]
When = Annotated[int, Field(ge=1_000_000_000, le=9_999_999_999)]


class _Code(BaseModel):
    model_config = ConfigDict(strict=True)


class SentMail(_Code):
    id: str = Field(max_length=60)
    gold: int = Field(gt=0, le=MAX_NUMBER)
    at: When

    @property
    def went_out(self) -> datetime:
        return datetime.fromtimestamp(self.at, timezone.utc).replace(tzinfo=None)


class SentCode(_Code):
    list: Name
    character: Name
    sent: Annotated[list[SentMail], Field(min_length=1, max_length=MOST)]


class ArrivedMail(_Code):
    sender: Name
    code: str = Field(pattern=r"^PAY-[A-Z0-9]{1,16}$")
    copper: int = Field(gt=0, le=MAX_NUMBER * COPPER)
    at: When

    @property
    def arrived_at(self) -> datetime:
        return datetime.fromtimestamp(self.at, timezone.utc).replace(tzinfo=None)


class ArrivedCode(_Code):
    character: Name
    mails: Annotated[list[ArrivedMail], Field(min_length=1, max_length=MOST)]


# What each one is, for whoever pastes another
WHAT_IT_IS = {
    GOLD: "is the list that goes in the addon: paste it there, with /ib gold-list in the game, and bring back the code that it gives",
    SENT: "says which mails were sent: paste it in Paste the Addon Code, or use /gold-sent in Discord",
    ARRIVED: "says what arrived in a mailbox: an admin with Manage Payments pastes it in Paste What Arrived in Your Mail",
}
AGAIN = "Copy all of it again from the addon."
Read = TypeVar("Read", bound=_Code)


def _refused(why: str) -> HTTPException:
    return HTTPException(400, f"{why} {AGAIN}")


def _read(text: str, prefix: str, model: type[Read]) -> Read:
    """What somebody pasted, or a refusal that says what is wrong with it."""
    if len(text) > LONGEST:  # before anything of it is looked at
        raise _refused(f"This is too long to be a code of the addon, which has {LONGEST:,} characters at most.")
    text = "".join(text.split())  # what a chat adds when it breaks a long line
    if not text.startswith(prefix):
        for other, what in WHAT_IT_IS.items():
            if text.startswith(other):
                raise HTTPException(400, f"This code {what}.")
        raise _refused(f"This is not the code that goes here, which starts with {prefix}.")
    try:
        said = json.loads(base64.b64decode(text[len(prefix):], validate=True))
    except (binascii.Error, ValueError, RecursionError):  # not Base64, not text, not JSON, or lists inside lists for ever
        raise _refused("A part of this code is missing or changed.")
    try:
        return model.model_validate(said)
    except ValidationError as error:
        raise _refused(_what_is_wrong(error.errors()[0]))


def _what_is_wrong(error: dict) -> str:
    row = next((part + 1 for part in error["loc"] if isinstance(part, int)), None)
    names = [part for part in error["loc"] if isinstance(part, str)]
    if row is None and error["type"] == "too_short":
        return "This code has no mail in it."
    if row is None and error["type"] == "too_long":
        return f"This code has more than {MOST} mails."
    where = f"Mail {row} of this code" if row else "This code"
    return f"{where} has {names[-1]} missing or wrong." if names else f"{where} is not one of the addon."


def read_sent(text: str) -> SentCode:
    said = _read(text, SENT, SentCode)
    seen = set()
    for row, mail in enumerate(said.sent, 1):
        if mail.id in seen:
            raise _refused(f"Mail {row} of this code is in it twice.")
        seen.add(mail.id)
    return said


def read_arrived(text: str) -> ArrivedCode:
    """Two mails can be alike here: the same person can send the same gold twice."""
    return _read(text, ARRIVED, ArrivedCode)
