"""The staff can create orders from a CSV file, and each one is an order like the rest.

Covers:
- The template: its example, its columns and who can read it
- An imported order: number, code, price, history, deadline, team and customer
- A row that is wrong says what to correct, and the others are created
- The files that people really have: encodings, separators, blank rows, quotes
- A file that cannot be read is refused whole
- What the log says of a row that could not be saved
- One message for the staff and one entry in the audit log
"""

from __future__ import annotations

import csv
import io
import threading
from datetime import timedelta

import pytest
from sqlalchemy import func, select, update

from app.models.audit import AuditAction, AuditLog
from app.models.game import Game
from app.models.order import ActorType, Order, OrderStatus, OrderTransitionHistory
from app.models.service import OptionType, Service, ServiceCategory, ServiceOption
from app.models.user import User
from app.services import order_import
from app.websocket import manager
from tests.test_new_order_notice import sockets  # noqa: F401  a fixture
from tests.test_order_price import _now, _sale, _uses
from tests.test_payment_deadline import _is_a_full_period

pytestmark = pytest.mark.asyncio(loop_scope="session")

IMPORT, TEMPLATE = "/admin/bulk-import/orders", "/admin/bulk-import/template"
NEW_CUSTOMER = "900000000000000777"
REQUIRED = ("service_name", "character_name", "character_realm", "region", "faction", "customer_discord_id")
COLUMNS = (*REQUIRED, "customer_name", "notes", "total_gold")
GOOD = {
    "service_name": "Mythic+ 10 Carry", "character_name": "Thrall", "character_realm": "Illidan",
    "region": "us", "faction": "horde", "customer_discord_id": NEW_CUSTOMER,
}


def _file(*rows: dict, columns=COLUMNS, separator=",") -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, columns, delimiter=separator, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


async def _send(client, content: str | bytes, name="orders.csv"):
    data = content.encode() if isinstance(content, str) else content
    return await client.post(IMPORT, files={"file": (name, data, "text/csv")})


async def _import(client, content: str | bytes, name="orders.csv") -> dict:
    response = await _send(client, content, name)
    assert response.status_code == 200, response.text
    return response.json()


async def _orders(db_session) -> list[Order]:
    """What was imported, in the order of the file."""
    return list(await db_session.scalars(
        select(Order).join(Order.customer).where(User.discord_id == NEW_CUSTOMER).order_by(Order.order_number)
        .execution_options(populate_existing=True)
    ))


def _names(orders) -> list[str]:
    return [order.character_name for order in orders]


def _service(name: str, **values) -> Service:
    return Service(**{
        "name": name, "category": ServiceCategory.MYTHIC_PLUS, "description": "One run.", "price_us": 45000, **values,
    })


# ------------------------------------------------------------------ the template


async def test_the_example_of_the_template_can_be_imported(admin_client, db_session):
    template = (await admin_client.get(TEMPLATE)).json()
    row = next(csv.DictReader(io.StringIO(template["example"])))
    db_session.add(_service(row["service_name"]))
    await db_session.commit()

    result = await _import(admin_client, template["example"])

    assert result == {"total_rows": 1, "successful": 1, "failed": 0, "errors": []}
    order = await db_session.scalar(select(Order).where(Order.character_name == row["character_name"]))
    assert order.total_gold == int(row["total_gold"])


async def test_the_template_names_the_columns_of_its_example(admin_client):
    template = (await admin_client.get(TEMPLATE)).json()

    names = [column["name"] for column in template["columns"]]
    assert names == next(csv.reader(io.StringIO(template["example"])))
    assert set(names) == set(COLUMNS)
    assert {column["name"] for column in template["columns"] if column["required"]} == set(REQUIRED)
    assert (template["max_rows"], template["max_mb"]) == (500, 1)


# ------------------------------------------------------------- an imported order


async def test_an_imported_order_is_like_the_rest(admin_client, db_session, admin_user, test_service):
    result = await _import(admin_client, _file({**GOOD, "notes": "Don't start before 20:00, please"}))

    assert result == {"total_rows": 1, "successful": 1, "failed": 0, "errors": []}
    [order] = await _orders(db_session)
    assert order.order_number.startswith("WOW-") and order.verification_code.startswith("PAY-")
    assert (order.service_id, order.total_gold, order.gold_paid) == (test_service.id, test_service.price_us, 0)
    assert (order.character_name, order.character_realm) == ("Thrall", "Illidan")
    assert (order.region.value, order.faction.value) == ("us", "horde")
    assert order.notes == "Don't start before 20:00, please"
    assert order.status == OrderStatus.PENDING and _is_a_full_period(order.payment_due_at)
    [step] = await db_session.scalars(
        select(OrderTransitionHistory).where(OrderTransitionHistory.order_id == order.id)
    )
    assert (step.from_value, step.to_value) == (None, "pending")
    assert (step.actor_type, step.actor_id) == (ActorType.ADMIN, admin_user.id)


async def test_each_row_has_its_own_number_and_code(admin_client, db_session):
    await _import(admin_client, _file(GOOD, {**GOOD, "character_name": "Jaina"}))

    first, second = await _orders(db_session)
    assert first.order_number != second.order_number
    assert first.verification_code != second.verification_code


async def test_the_row_can_bring_its_own_price(admin_client, db_session):
    # Without a price in the region the service cannot be bought there, but the staff can agree one.
    await _import(admin_client, _file({**GOOD, "total_gold": "70000"}, {**GOOD, "region": "kr", "total_gold": "80000"}))

    assert [order.total_gold for order in await _orders(db_session)] == [70000, 80000]


@pytest.fixture
async def on_sale(db_session, test_service):
    """Puts a sale of 20 % on the service of GOOD, which costs 45,000 in US."""
    async def add(**changes):
        sale = _sale(applies_to="services", service_ids=[str(test_service.id)], **changes)
        db_session.add(sale)
        await db_session.commit()
        return sale
    return add


@pytest.mark.parametrize("sale, price, uses", [
    ({}, 36000, 1),
    ({"discount_type": "flat", "discount_value": 5000}, 40000, 1),
    ({"discount_value": 100}, 0, 1),
    ({"max_uses": 2, "times_used": 2}, 45000, 2),  # used up
    ({"ends_at": _now() - timedelta(minutes=1)}, 45000, 0),
], ids=["percentage", "flat", "the whole price", "used up", "ended"])
async def test_without_a_price_the_order_has_the_one_of_now(sale, price, uses, admin_client, db_session, on_sale):
    sale = await on_sale(**sale)
    used = sale.times_used

    assert (await _import(admin_client, _file(GOOD)))["errors"] == []

    [order] = await _orders(db_session)
    assert (order.total_gold, order.flash_sale_id) == (price, sale.id if uses > used else None)
    assert await _uses(db_session, sale) == uses  # cancelling the order gives it back


async def test_a_price_in_the_row_is_the_one_that_was_agreed(admin_client, db_session, on_sale):
    sale = await on_sale()

    await _import(admin_client, _file({**GOOD, "total_gold": "44000"}))

    [order] = await _orders(db_session)
    assert (order.total_gold, order.flash_sale_id, await _uses(db_session, sale)) == (44000, None, 0)


async def test_a_limited_sale_is_for_one_unpaid_order_of_each_customer(admin_client, db_session, on_sale):
    """As in every other place where it is sold. The staff can still agree a price."""
    sale = await on_sale(max_uses=2)
    others = [{**GOOD, "character_name": name, "customer_discord_id": f"90000000000000088{n}"} for n, name in enumerate(("Anduin", "Baine"))]

    result = await _import(admin_client, _file(
        GOOD, {**GOOD, "character_name": "Jaina"}, *others, {**GOOD, "character_name": "Sylvanas", "total_gold": "45000"},
    ))

    first, agreed = await _orders(db_session)
    assert _names([first, agreed]) == ["Thrall", "Sylvanas"]
    assert result["errors"] == [{"row": 3, "error": (
        f"The order {first.order_number} of this customer already has the price of this sale and its payment is not "
        "confirmed yet. Write a price in total_gold, or import this row when it is"
    )}]
    prices = dict((await db_session.execute(
        select(Order.character_name, Order.total_gold).where(Order.character_name.in_(("Anduin", "Baine")))
    )).all())
    assert prices == {"Anduin": 36000, "Baine": 45000}  # the last use is gone, so the sale no longer applies
    assert await _uses(db_session, sale) == 2


async def test_a_service_with_options_to_choose_needs_its_price(admin_client, db_session):
    """The price depends on them, and the file cannot say them: nobody else sells it at its base price."""
    db_session.add(_service("Custom key", options=[ServiceOption(name="Key Level", option_type=OptionType.NUMBER, is_required=True)]))
    await db_session.commit()
    row = {**GOOD, "service_name": "Custom key"}

    result = await _import(admin_client, _file(row, {**row, "character_name": "Jaina", "total_gold": "60000"}))

    assert result["errors"] == [{"row": 2, "error": (
        "service_name: 'Custom key' has options to choose (Key Level), and its price depends on them. Write one in total_gold"
    )}]
    assert [order.total_gold for order in await _orders(db_session)] == [60000]


async def test_a_service_for_a_team_asks_for_its_team(admin_client, db_session):
    team = {"tank": 1, "healer": 1, "mdps": 1, "rdps": 1}
    db_session.add(_service("Team run", default_boosters_required=4, role_template=team))
    await db_session.commit()

    await _import(admin_client, _file({**GOOD, "service_name": "Team run"}))

    [order] = await _orders(db_session)
    assert (order.required_boosters, order.role_template_override) == (4, team)


async def test_a_real_name_of_the_game_can_be_imported(admin_client, db_session):
    result = await _import(admin_client, _file({**GOOD, "character_name": "Élan", "character_realm": "Aggra (Português)"}))

    assert result["errors"] == []
    [order] = await _orders(db_session)
    assert (order.character_name, order.character_realm) == ("Élan", "Aggra (Português)")


async def test_an_imported_order_is_in_the_list_of_its_game(admin_client, db_session):
    game = Game(name="Another game", slug="another-game")
    db_session.add(_service("Its service", game=game))
    await db_session.commit()

    await _import(admin_client, _file(GOOD, {**GOOD, "service_name": "Its service", "character_name": "Jaina"}))

    listed = (await admin_client.get("/orders/", params={"game_id": str(game.id)})).json()
    assert [order["character_name"] for order in listed["orders"]] == ["Jaina"]


@pytest.mark.parametrize("name, saved", [("JohnDoe", "JohnDoe"), ("", "Customer_0777")])
async def test_a_new_customer_is_created_once(name, saved, admin_client, db_session):
    row = {**GOOD, "customer_name": name}

    await _import(admin_client, _file(row, row))

    [customer] = await db_session.scalars(select(User).where(User.discord_id == NEW_CUSTOMER))
    assert (customer.discord_username, customer.role.value) == (saved, "customer")
    assert len(await _orders(db_session)) == 2


async def test_a_customer_who_exists_keeps_their_name(admin_client, db_session):
    known = User(discord_id=NEW_CUSTOMER, discord_username="Known")
    db_session.add(known)
    await db_session.commit()

    await _import(admin_client, _file({**GOOD, "customer_name": "Somebody"}))

    [order] = await _orders(db_session)
    await db_session.refresh(known)
    assert order.customer_id == known.id and known.discord_username == "Known"


async def test_an_id_that_ends_in_zeros_is_right_if_somebody_has_it(admin_client, db_session):
    """It looks like one that a spreadsheet rounded, but the order goes to a person."""
    known = User(discord_id="900000000000777000", discord_username="Known")
    db_session.add(known)
    await db_session.commit()

    result = await _import(admin_client, _file({**GOOD, "customer_discord_id": known.discord_id}))

    assert result["errors"] == []
    assert await db_session.scalar(select(func.count(Order.id)).where(Order.customer_id == known.id)) == 1


# ------------------------------------------------------------ a row that is wrong


async def test_a_bad_row_does_not_stop_the_others(admin_client, db_session):
    result = await _import(admin_client, _file(
        GOOD, {**GOOD, "region": "mars", "faction": ""}, {**GOOD, "character_name": "Jaina"},
    ))

    assert (result["total_rows"], result["successful"], result["failed"]) == (3, 2, 1)
    [error] = result["errors"]
    # The number that a spreadsheet shows, and everything that has to be corrected in it.
    assert error["row"] == 3
    assert "region: " in error["error"] and "eu, us, kr, tw" in error["error"] and "faction: " in error["error"]
    assert _names(await _orders(db_session)) == ["Thrall", "Jaina"]


@pytest.mark.parametrize("column, value, reason", [
    *((column, "", "empty") for column in REQUIRED),
    ("service_name", "Nobody sells this", "No active service"),
    ("service_name", "Retired", "No active service"),
    ("service_name", "Twice", "More than one"),
    ("region", "mars", "eu, us, kr, tw"),
    ("region", "kr", "no price"),
    ("faction", "pandaren", "alliance, horde"),
    ("customer_discord_id", "TestCustomer", "17 to 20 digits"),
    ("customer_discord_id", "123456789", "17 to 20 digits"),
    ("customer_discord_id", "1,23457E+17", "17 to 20 digits"),  # what a spreadsheet makes of a long number
    # The same number in a column that is not text: only its first 15 digits are left.
    *(("customer_discord_id", "123456789012345678901"[:15].ljust(digits, "0"), "zeros") for digits in (17, 18, 19, 20)),
    ("character_name", "Thr@ll", "letters"),
    ("character_name", "x" * 51, "2 to 50"),
    ("character_realm", "x", "2 to 50"),
    ("customer_name", "x" * 101, "too long"),
    ("notes", "[BUNDLE ORDER: Weekly pack]", "cannot say that this is a bundle"),
    ("notes", "x" * 2001, "too long"),
    ("notes", "one\x00two", "cannot be saved"),
    *(("total_gold", price, "whole number") for price in (
        "0", "-5", "12.5", "200.000", "1e6", "free", "1_000", "٣٠٠", "9" * 12, "9" * 5000,
    )),
], ids=lambda value: ascii(value)[:30])
async def test_what_a_row_cannot_say(column, value, reason, admin_client, db_session):
    db_session.add_all([_service("Retired", is_active=False), _service("Twice"), _service("Twice")])
    await db_session.commit()

    result = await _import(admin_client, _file({**GOOD, column: value}, {**GOOD, "character_name": "Jaina"}))

    [error] = result["errors"]
    assert error["row"] == 2
    where = "service_name" if reason == "no price" else column
    assert error["error"].startswith(f"{where}: ") and reason in error["error"]
    assert not any(word in error["error"] for word in ("invalid literal", "is not a valid", "limit (4300", "asyncpg", "SQL"))
    assert _names(await _orders(db_session)) == ["Jaina"]


async def test_a_row_the_database_refuses_does_not_stop_the_others(admin_client, db_session, monkeypatch):
    numbers = iter(["WOW-I1", "WOW-I1", "WOW-I3"])

    async def number(_db):
        return next(numbers)

    monkeypatch.setattr(order_import, "generate_order_number", number)

    result = await _import(admin_client, _file(*(
        {**GOOD, "character_name": name, "customer_discord_id": customer} for name, customer in (
            ("Thrall", NEW_CUSTOMER), ("Refused", "900000000000000778"), ("Jaina", NEW_CUSTOMER),
        )
    )))

    [error] = result["errors"]
    assert (error["row"], result["successful"]) == (3, 2)
    assert "could not be saved" in error["error"]
    assert not any(word in error["error"] for word in ("WOW-I1", "duplicate", "Integrity", "asyncpg", "SQL"))
    assert _names(await _orders(db_session)) == ["Thrall", "Jaina"]
    # Nothing of that row is left, and the session still works.
    assert await db_session.scalar(select(User).where(User.discord_id == "900000000000000778")) is None


async def test_the_log_says_which_row_could_not_be_saved_and_nothing_of_who(admin_client, monkeypatch, caplog):
    """The text of an error of the database carries the character and the Discord ID of the row."""
    async def number(_db):
        return "WOW-I1"

    monkeypatch.setattr(order_import, "generate_order_number", number)

    await _import(admin_client, _file(GOOD, {**GOOD, "character_name": "Jaina"}))

    [record] = [record for record in caplog.records if record.name == order_import.logger.name]
    assert record.getMessage() == "Row 3 of an import could not be saved: IntegrityError"
    assert record.exc_info is None


# ------------------------------------------------------ the files that people have


@pytest.mark.parametrize("separator", [",", ";"])
@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "latin-1", "cp1252"])
async def test_how_the_file_was_saved(encoding, separator, admin_client, db_session):
    note = "Mañana, a las 20:00; sin prisa" + ("" if encoding == "latin-1" else " – “ya”")
    db_session.add(_service("Mythic+ 10 · Año"))
    await db_session.commit()
    row = {**GOOD, "service_name": "MYTHIC+ 10 · AÑO", "character_name": "Peón", "region": "US", "faction": "Horde", "notes": note}

    result = await _import(admin_client, _file(row, separator=separator).encode(encoding), name="Pedidos.CSV")

    assert result["errors"] == []
    [order] = await _orders(db_session)
    assert (order.character_name, order.notes) == ("Peón", note)


@pytest.mark.parametrize("line_end", ["\n", "\r\n", "\r"])
async def test_the_first_row_says_which_separator_the_file_has(line_end, admin_client, db_session):
    """Not the texts below it, also in a file whose lines end the old way."""
    note = ", ".join("Slowly" for _ in range(20))

    result = await _import(admin_client, _file({**GOOD, "notes": note}, separator=";").replace("\r\n", line_end))

    assert result["errors"] == []
    [order] = await _orders(db_session)
    assert order.notes == note


@pytest.mark.parametrize("line_end", ["\n", "\r\n", "\r"])
async def test_blank_rows_are_not_orders_but_they_count_for_the_number(line_end, admin_client, db_session):
    text = _file({**GOOD, "notes": "Two\nlines"}, {**GOOD, "region": "mars"}).replace("\r\n", line_end)
    head, first, last = text.split(line_end)[0], text.split(line_end)[1:-2], text.split(line_end)[-2]
    text = line_end.join([head, "", *first, " , , ,,,,,,", ",,,,,,,,", last, "", ""])

    result = await _import(admin_client, text)

    assert (result["total_rows"], result["successful"]) == (2, 1)
    # As a spreadsheet counts them: a text of two lines is in one row.
    assert [error["row"] for error in result["errors"]] == [6]


async def test_the_columns_can_come_in_any_order_and_the_optional_ones_can_be_missing(admin_client, db_session):
    text = _file(GOOD, columns=REQUIRED[::-1])
    header, row = text.splitlines()

    # A spreadsheet can leave a separator at the end of the names, or of a row.
    result = await _import(admin_client, f"{header.replace('region', ' Region ')},\n{row},,\n")

    assert result["errors"] == []
    assert len(await _orders(db_session)) == 1


async def test_a_value_under_no_name_is_not_lost_without_a_word(admin_client, db_session):
    """The separator at the end of the names makes one more column, and the rest of a text would fall there."""
    names, row = _file({**GOOD, "notes": "Rush order"}, columns=(*REQUIRED, "notes")).splitlines()

    result = await _import(admin_client, "\n".join([f"{names},", f"{row}, please", names, f"{row},"]))

    assert result["successful"] == 1
    cut, again = result["errors"]
    assert cut["row"] == 2 and "more values" in cut["error"]
    assert again["row"] == 3 and "names of the columns" in again["error"]


@pytest.mark.parametrize("bad, reason", [
    (",".join(COLUMNS), "names of the columns"),
    ('Mythic+ 10 Carry,Thrall,Illidan,us,horde,900000000000000777,John,Rush order, please,70000', "more values"),
    ('Mythic+ 10 Carry,Thrall,Illidan,us,horde,900000000000000777,John,"Rush order,70000', "quote"),
    ('Mythic+ 10 Carry,Thrall,Illidan,us,horde,900000000000000777,John,"Rush" order,70000', "quote"),
    ("Mythic+ 10 Carry,Thrall", "faction: "),
], ids=["the header again", "a comma without quotes", "a quote never closed", "a text after its quotes", "cut short"])
@pytest.mark.parametrize("quoted", [True, False], ids=["quotes after it", "no quotes after it"])
async def test_a_row_that_is_written_wrong_does_not_take_the_next_ones(bad, reason, quoted, admin_client, db_session):
    header, before, after = _file(
        GOOD, {**GOOD, "character_name": "Jaina", "notes": "Slowly, please" if quoted else ""},
    ).splitlines()

    result = await _import(admin_client, "\n".join([header, before, bad, after]))

    assert (result["total_rows"], result["successful"]) == (3, 2)
    [error] = result["errors"]
    assert error["row"] == 3 and reason in error["error"]
    assert _names(await _orders(db_session)) == ["Thrall", "Jaina"]


# --------------------------------------------------------- a file that is refused


async def _refused(client, db_session, content, status=400, **kwargs) -> str:
    before = await db_session.scalar(select(func.count(Order.id)))
    response = await _send(client, content, **kwargs)
    assert response.status_code == status, response.text
    assert await db_session.scalar(select(func.count(Order.id))) == before
    return response.json()["detail"]


@pytest.mark.parametrize("missing", [("region",), ("faction", "customer_discord_id")])
async def test_without_a_required_column_nothing_is_imported(missing, admin_client, db_session):
    detail = await _refused(
        admin_client, db_session, _file(GOOD, columns=[column for column in COLUMNS if column not in missing])
    )

    assert [column for column in COLUMNS if column in detail] == [c for c in COLUMNS if c in missing]


@pytest.mark.parametrize("content", ["", "\n\n", '"service_name\n', "\x00\x01"])
async def test_a_file_without_columns_is_told_which_ones_it_needs(content, admin_client, db_session):
    detail = await _refused(admin_client, db_session, content)

    assert all(column in detail for column in REQUIRED)


async def test_a_column_that_comes_twice_is_refused(admin_client, db_session):
    """One of the two would be lost without a word."""
    header, row = _file(GOOD).splitlines()

    detail = await _refused(admin_client, db_session, f"{header},Region\n{row},eu\n")

    assert "region" in detail and "twice" in detail and "faction" not in detail


@pytest.mark.parametrize("value", ["", "70000"], ids=["empty", "with values"])
@pytest.mark.parametrize("names", [["Precio"], ["Precio", "priority"]], ids=["one", "two"])
async def test_a_column_that_the_import_does_not_know_is_refused(names, value, admin_client, db_session):
    """Without a word, the order would have the price of the service and not the one in "Precio"."""
    header, row = _file(GOOD).splitlines()

    detail = await _refused(
        admin_client, db_session, f"{','.join([header, *names])}\n{','.join([row, *(value for _ in names)])}\n"
    )

    assert detail == (
        f"Nothing was imported. These columns are not known: {', '.join(names)}. "
        f"The valid ones are: {', '.join(COLUMNS)}"
    )


async def test_a_name_that_is_written_wrong_is_told_next_to_the_one_that_is_missing(admin_client, db_session):
    detail = await _refused(admin_client, db_session, _file(GOOD).replace("faction", "Faccion", 1))

    assert detail.startswith(
        "Nothing was imported. These columns are missing from the first row: faction. "
        "These columns are not known: Faccion. The valid ones are: service_name, "
    )


@pytest.mark.parametrize("separator", [",", ";"])
async def test_empty_names_at_the_end_are_not_unknown_columns(separator, admin_client, db_session):
    """A spreadsheet writes them for the columns that somebody emptied."""
    lines = [line + separator * 2 for line in _file(GOOD, separator=separator).splitlines()]

    result = await _import(admin_client, "\r\n".join(lines))

    assert (result["successful"], result["errors"]) == (1, [])


async def test_a_file_of_something_else_does_not_get_all_of_itself_back(admin_client, db_session):
    detail = await _refused(admin_client, db_session, ",".join(f"{number} {'x' * 500}" for number in range(300)))

    assert "0 xxx" in detail and "and 280 more. The valid ones are" in detail
    assert len(detail) < 1500


async def test_a_file_has_a_limit_of_rows(admin_client, db_session, monkeypatch):
    detail = await _refused(admin_client, db_session, _file(*[GOOD] * 501))
    assert "500" in detail

    monkeypatch.setattr(order_import, "MAX_ROWS", 2)
    assert "2" in await _refused(admin_client, db_session, _file(GOOD, GOOD, GOOD))
    assert (await _import(admin_client, _file(GOOD, GOOD) + "\n,,\n"))["successful"] == 2


async def test_a_file_has_a_limit_of_size(admin_client, db_session):
    most = 1024 * 1024
    assert "1 MB" in await _refused(admin_client, db_session, b"x" * (most + 1), status=413)

    assert "columns are missing" in await _refused(admin_client, db_session, b"x" * most)


async def test_a_full_file_fits_in_the_limit(admin_client, db_session):
    row = {**GOOD, "customer_name": "x" * 100, "notes": "Slowly, please. " * 100, "total_gold": "999999999"}
    # Rows that are wrong create nothing: only the size matters here.
    text = _file(*[{**row, "region": "mars"}] * 500)
    assert len(text) > 800_000

    assert (await _import(admin_client, text))["total_rows"] == 500


async def test_the_file_is_read_outside_the_event_loop(admin_client, monkeypatch):
    """Nobody else would be answered while a big one is read."""
    read, threads = order_import.read_rows, []

    def reading(content):
        threads.append(threading.get_ident())
        return read(content)

    monkeypatch.setattr(order_import, "read_rows", reading)

    assert (await _import(admin_client, _file(GOOD)))["successful"] == 1
    assert len(threads) == 1 and threads[0] != threading.get_ident()


async def test_only_a_csv_is_read(admin_client, db_session):
    assert "CSV" in await _refused(admin_client, db_session, _file(GOOD), name="orders.xlsx")


# ------------------------------------------------------------------ who and what for


@pytest.mark.parametrize("permission, status", [("MANAGE_ORDERS", 200), ("VIEW_AUDIT_LOGS", 403)])
async def test_it_needs_the_permission_to_manage_orders(permission, status, admin_client, admin_user, db_session):
    await db_session.execute(update(User).where(User.id == admin_user.id).values(admin_permissions=[permission]))
    await db_session.commit()

    assert (await admin_client.get(TEMPLATE)).status_code == status
    assert (await _send(admin_client, _file(GOOD))).status_code == status
    assert len(await _orders(db_session)) == (status == 200)


async def test_the_staff_get_one_message_for_the_whole_file(admin_client, db_session, sockets):  # noqa: F811
    await _import(admin_client, _file(GOOD, {**GOOD, "region": "mars"}, GOOD))

    message = {"type": "new_order", "data": {"imported": 2}}
    assert sockets["admin"].sent == [message]
    assert sockets["booster"].sent == [message]
    assert sockets["customer"].sent == []


async def test_the_message_goes_after_the_orders_are_saved(admin_client, db_session, sockets, monkeypatch):  # noqa: F811
    """Each page asks the API for the orders when it arrives."""
    steps = []
    commit = db_session.commit

    async def committed():
        await commit()
        steps.append("saved")

    async def told(_message):
        steps.append("told")

    monkeypatch.setattr(db_session, "commit", committed)
    monkeypatch.setattr(sockets["admin"], "send_json", told)

    await _import(admin_client, _file(GOOD))

    assert steps[:2] == ["saved", "told"]


async def test_nobody_is_told_of_a_file_that_created_nothing(admin_client, db_session, sockets):  # noqa: F811
    result = await _import(admin_client, _file({**GOOD, "region": "mars"}))

    assert (result["successful"], result["failed"]) == (0, 1)
    assert sockets["admin"].sent == []


async def test_the_orders_survive_a_message_that_fails(admin_client, db_session, monkeypatch):
    async def fail(*_args, **_kwargs):
        raise RuntimeError("no connection")

    monkeypatch.setattr(manager, "broadcast", fail)

    assert (await _import(admin_client, _file(GOOD)))["successful"] == 1
    assert len(await _orders(db_session)) == 1


async def test_the_audit_log_has_the_import(admin_client, admin_user, db_session):
    await _import(admin_client, _file(GOOD, {**GOOD, "region": "mars"}))

    [entry] = await db_session.scalars(select(AuditLog).where(AuditLog.action == AuditAction.BULK_IMPORT))
    assert entry.user_id == admin_user.id
    assert entry.details == {"filename": "orders.csv", "total_rows": 2, "successful": 1, "failed": 1}
