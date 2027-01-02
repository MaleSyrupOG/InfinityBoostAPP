"""Orders from a CSV file: how the file is read, what each row has to say and the order it becomes.

A row that is wrong is reported and the others go on. The route is in routers/audit.py.
"""
import csv
import io
import logging
import re
from collections import defaultdict
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from enum import Enum
from functools import partial
from itertools import zip_longest
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.order import ActorType, Faction, Order, OrderStatus, Region, TransitionType
from app.models.service import Service
from app.models.user import User
from app.services.order_service import (
    charge_order_total, find_or_create_customer, generate_order_number, refuse_booking_for_oneself, required_options, team_for,
    unique_verification_code,
)
from app.services.raid_prices import only_in_runs
from app.services.state_machine import record_transition
from app.validation import refuse_bundle_mark, validate_discord_id, validate_wow_name

logger = logging.getLogger(__name__)

MAX_ROWS = 500
MAX_MB = 1  # 500 rows with a long note each

COLUMNS = [
    {"name": "service_name", "required": True, "description": "Name of an active service, as in the catalog"},
    {"name": "character_name", "required": True, "description": "Without its realm, as it is written in the game"},
    {"name": "character_realm", "required": True, "description": "Its whole name, like Argent Dawn"},
    {"name": "region", "required": True, "description": "eu, us, kr or tw"},
    {"name": "faction", "required": True, "description": "alliance or horde"},
    {"name": "customer_discord_id", "required": True,
     "description": "Customer's Discord ID, 17 to 20 digits. In a spreadsheet, set this column to text"},
    {"name": "customer_name", "required": False, "description": "Name for a customer who is new here"},
    {"name": "notes", "required": False, "description": "Anything else the booster should know"},
    {"name": "total_gold", "required": False,
     "description": "Only digits. Empty: what the service costs now in the region, with its sale"},
]
NAMES = [column["name"] for column in COLUMNS]
REQUIRED = [column["name"] for column in COLUMNS if column["required"]]
EXAMPLE = (
    ",".join(NAMES)
    + "\nMythic+ 10 Key,Thrall,Illidan,us,horde,123456789012345678,JohnDoe,Rush order,200000"
)


class ImportFileError(Exception):
    """The file cannot be imported. The text is for whoever chose it."""


class _Refused(Exception):
    """This customer cannot have this order now. The text is for whoever chose the file."""


@dataclass
class ImportRow:
    number: int  # as a spreadsheet counts them: the names of the columns are usually in row 1
    values: dict[str, str] = field(default_factory=dict)
    error: str | None = None


def _decode(content: bytes) -> str:
    # A spreadsheet saves UTF-8 with a BOM, or the Windows version of Latin-1.
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return content.decode("latin-1")


def _records(text: str, separator: str) -> Iterator[tuple[int, list[str] | None]]:
    """The number and the cells of each row. No cells: its quotes are wrong.

    A quote that is never closed takes the rest of the file into its cell, so the reading starts
    again on the next line: only that one is lost.
    """
    lines = list(io.StringIO(text, newline=""))
    number = at = 0
    while at < len(lines):
        # Not lines[at:]: a copy for each wrong row of a big file would stop the whole server for seconds.
        rest = map(lines.__getitem__, range(at, len(lines)))
        start, reader = at, csv.reader(rest, delimiter=separator, strict=True)
        try:
            for cells in reader:
                number, at = number + 1, start + reader.line_num
                yield number, cells
        except csv.Error:
            number, at = number + 1, at + 1
            yield number, None


def _some(names: list[str]) -> str:
    """The names in one text. Not all of a file that is something else."""
    shown = [name if len(name) <= 40 else f"{name[:39]}…" for name in names[:20]]
    return ", ".join(shown) + (f" and {len(names) - 20} more" if len(names) > 20 else "")


def read_rows(content: bytes) -> list[ImportRow]:
    """The rows of the file that say something. Raises ImportFileError if it cannot be imported at all."""
    text = _decode(content)
    first_line = next((line for line in io.StringIO(text, newline="") if line.strip()), "")
    separator = ";" if first_line.count(";") > first_line.count(",") else ","
    records = (
        (number, cells) for number, cells in _records(text, separator)
        if cells is None or any(cell.strip() for cell in cells)
    )

    _, header = next(records, (0, None))
    written = [name.strip() for name in header or []]
    names = [name.lower() for name in written]
    problems = []
    missing = [name for name in REQUIRED if name not in names]
    if missing:
        problems.append(f"These columns are missing from the first row: {', '.join(missing)}")
    # Not one without a name: a spreadsheet leaves it at the end. _read_row looks at what is under it.
    unknown = [name for name in dict.fromkeys(written) if name and name.lower() not in NAMES]
    if unknown:
        problems.append(f"These columns are not known: {_some(unknown)}. The valid ones are: {', '.join(NAMES)}")
    twice = [name for name in NAMES if names.count(name) > 1]
    if twice:
        problems.append(f"These columns are in the file twice: {', '.join(twice)}")
    if problems:
        raise ImportFileError(f"Nothing was imported. {'. '.join(problems)}")

    rows = []
    for number, cells in records:
        if len(rows) == MAX_ROWS:
            raise ImportFileError(
                f"Nothing was imported. A file can have {MAX_ROWS} orders at most: split it into several files"
            )
        rows.append(_read_row(number, names, cells, separator))
    return rows


def _read_row(number: int, names: list[str], cells: list[str] | None, separator: str) -> ImportRow:
    if cells is None:
        return ImportRow(number, error="A text in this row opens with a quote that is not closed, or is far too long")
    cells = [cell.strip() for cell in cells]
    if [cell.lower() for cell in cells if cell] == [name for name in names if name]:
        return ImportRow(number, error="This row has the names of the columns again: remove it")
    # The names can end with a separator too: what is under no name would be lost without a word.
    if any(cell and not name for name, cell in zip_longest(names, cells, fillvalue="")):
        return ImportRow(number, error=(
            f'This row has more values than columns. A text with a "{separator}" inside needs quotes around it'
        ))
    return ImportRow(number, dict(zip(names, cells)))


# ------------------------------------------------ what a cell can say: each one raises ValueError with what to correct


def _one_of(options: type[Enum]) -> Callable[[str], Enum]:
    def parse(value: str) -> Enum:
        try:
            return options(value.lower())
        except ValueError:
            raise ValueError(f"Use one of these: {', '.join(option.value for option in options)}") from None
    return parse


def _discord_id(value: str) -> str:
    try:
        return validate_discord_id(value)
    except ValueError:
        raise ValueError(
            "Use the 17 to 20 digits of a Discord ID. In a spreadsheet, set this column to text first"
        ) from None


def _text(longest: int) -> Callable[[str], str]:
    def parse(value: str) -> str:
        if len(value) > longest:
            raise ValueError(f"It is too long (max {longest} characters)")
        if "\x00" in value:
            raise ValueError("It has a character that cannot be saved: write it again")
        return value
    return parse


def _notes(value: str) -> str:
    return refuse_bundle_mark(_text(2000)(value))


def _gold(value: str) -> int:
    # int() would also take "1_000" and the digits of other alphabets. The limit is the one of an order made by hand.
    if not re.fullmatch(r"[0-9]{1,9}", value) or int(value) == 0:
        raise ValueError("Use a whole number from 1 to 999999999, only with digits")
    return int(value)


@dataclass
class _NewOrder:
    service: Service
    character_name: str
    character_realm: str
    region: Region
    faction: Faction
    customer_discord_id: str
    customer_name: str | None
    notes: str | None
    total_gold: int | None  # none: what the service costs when the order is created


def _check_row(values: dict[str, str], services: dict[str, list[Service]], known_round_ids: set[str]) -> _NewOrder:
    """Raises ValueError with everything there is to correct in the row, not only the first thing."""
    problems = []

    def read(column: str, parse: Callable):
        value = values.get(column)
        if value:
            try:
                return parse(value)
            except ValueError as problem:
                problems.append(f"{column}: {problem}")
        elif column in REQUIRED:
            problems.append(f"{column}: It is empty")
        return None

    def find_service(name: str) -> Service:
        found = services.get(name.lower(), [])
        if not found:
            raise ValueError(f"No active service is called '{name[:100]}'")
        if len(found) > 1:
            raise ValueError(f"More than one active service is called '{found[0].name}': create this order by hand")
        if why := only_in_runs(found[0]):
            raise ValueError(why)
        return found[0]

    def customer_id(value: str) -> str:
        discord_id = _discord_id(value)
        # A spreadsheet keeps 15 digits of a number and makes the others zeros: the order would go to nobody.
        if not discord_id[15:].strip("0") and discord_id not in known_round_ids:
            raise ValueError(
                "It ends in zeros, like a number that a spreadsheet rounded. Set this column to text and write the "
                "ID again. If it is right, create this order by hand"
            )
        return discord_id

    order = _NewOrder(
        service=read("service_name", find_service),
        character_name=read("character_name", validate_wow_name),
        character_realm=read("character_realm", partial(validate_wow_name, what="realm")),
        region=read("region", _one_of(Region)),
        faction=read("faction", _one_of(Faction)),
        customer_discord_id=read("customer_discord_id", customer_id),
        customer_name=read("customer_name", _text(100)),
        notes=read("notes", _notes),
        total_gold=read("total_gold", _gold),
    )
    if not values.get("total_gold") and order.service and order.region:
        why = None
        if order.service.get_price(order.region.value) <= 0:
            why = f"has no price in {order.region.value}"
        elif to_choose := required_options(order.service):
            why = f"has options to choose ({', '.join(to_choose)}), and its price depends on them"
        if why:
            problems.append(f"service_name: '{order.service.name}' {why}. Write one in total_gold")
    if problems:
        raise ValueError(". ".join(problems))
    return order


# ------------------------------------------------------------------------------------- the orders


async def _create_order(db: AsyncSession, new: _NewOrder, admin_id: UUID, admin_discord_id: str) -> None:
    """An order that waits for its payment, like one bought on the web. Its deadline is a default of the column.

    Raises _Refused if it is for whoever imports it, if the account is suspended, or if the row has no price and the customer
    cannot have the one of now.
    """
    try:
        refuse_booking_for_oneself(admin_discord_id, new.customer_discord_id)
        customer = await find_or_create_customer(db, new.customer_discord_id, new.customer_name)
    except HTTPException as refusal:
        raise _Refused(f"customer_discord_id: {refusal.detail}") from None
    team = team_for(new.service)
    total_gold, sale = new.total_gold, None
    if total_gold is None:
        try:
            price = await charge_order_total(
                db, new.service, new.region.value, None, customer_id=customer.id, by_import=True,
            )
        except ValueError as problem:
            raise _Refused(str(problem)) from None
        total_gold, sale = price.total, price.sale
    order = Order(
        order_number=await generate_order_number(db),
        verification_code=await unique_verification_code(db),
        customer_id=customer.id,
        service_id=new.service.id,
        game_id=new.service.game_id,
        status=OrderStatus.PENDING,
        total_gold=total_gold,
        flash_sale_id=sale.id if sale else None,
        character_name=new.character_name,
        character_realm=new.character_realm,
        faction=new.faction,
        region=new.region,
        notes=new.notes,
        required_boosters=team.boosters,
        role_template_override=team.roles,
    )
    db.add(order)
    await db.flush()
    await record_transition(
        db=db,
        order_id=order.id,
        transition_type=TransitionType.STATUS,
        from_value=None,
        to_value=OrderStatus.PENDING.value,
        actor_type=ActorType.ADMIN,
        actor_id=admin_id,
    )


async def import_orders(db: AsyncSession, rows: list[ImportRow], admin: User) -> tuple[int, list[dict]]:
    """How many orders were created, and the rows that were not with the reason. Whoever calls it commits."""
    admin_id, admin_discord_id = admin.id, admin.discord_id
    # Two games can sell a service with the same name.
    services: dict[str, list[Service]] = defaultdict(list)
    for service in await db.scalars(
        select(Service).options(selectinload(Service.options)).where(Service.is_active.is_(True))
    ):
        services[service.name.strip().lower()].append(service)
    known_round_ids = set(await db.scalars(select(User.discord_id).where(User.discord_id.endswith("00"))))

    created, errors = 0, []
    for row in rows:
        try:
            if row.error:
                raise ValueError(row.error)
            new = _check_row(row.values, services, known_round_ids)
        except ValueError as problem:
            errors.append({"row": row.number, "error": str(problem)})
            continue
        try:
            async with db.begin_nested():
                await _create_order(db, new, admin_id, admin_discord_id)
        except _Refused as problem:
            errors.append({"row": row.number, "error": str(problem)})
        except Exception as error:  # Intentionally broad: whatever happened to this row, the others go on
            # Without its text: an error of the database carries the character and the Discord ID.
            logger.warning("Row %d of an import could not be saved: %s", row.number, type(error).__name__)
            errors.append({"row": row.number, "error": "It could not be saved. Try it again, or create this order by hand"})
        else:
            created += 1
    return created, errors
