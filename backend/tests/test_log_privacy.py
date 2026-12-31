"""An error of the database carries the values of what it could not save. None of them reaches a log. Neither does an address of the
internet, the name or the Discord ID of somebody, what goes after the "?" of a request, nor whose page it was in what the monitoring counts.
To look for them takes as long as the text is, whatever it says, and the path of a request is written with a length.
"""

from __future__ import annotations

import ast
import io
import json
import logging
import re
import time
from contextlib import contextmanager
from pathlib import Path

import pytest
from sqlalchemy import insert
from sqlalchemy.exc import DBAPIError

import app
from app import database
from app.logging_config import LONGEST_PATH, PII_PATTERNS, _redact, setup_logging
from app.main import sync_guild_roles
from app.metrics import REQUEST_COUNT, REQUEST_DURATION
from app.models.user import User
from tests.conftest import make_token

BUYER = {"discord_id": "900000000000000555", "discord_username": "Secret\nBuyer"}  # a text can have two lines
TOO_LARGE = 987654321987
VALUES = (BUYER["discord_id"], "Secret", "Buyer", "900000000000100001", str(TOO_LARGE))


@contextmanager
def _application_log(debug: bool = False):
    """What the application writes, with its own handler instead of the one of the tests."""
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    try:
        setup_logging(debug=debug)
        out = io.StringIO()
        root.handlers[0].setStream(out)
        yield out
    finally:
        root.handlers[:] = handlers
        root.setLevel(level)


async def _error_of(**values) -> DBAPIError:
    """A real error, with the engine of the application."""
    try:
        async with database.engine.begin() as connection:
            await connection.execute(insert(User).values(**values))
    except DBAPIError as error:
        return error
    finally:
        await database.engine.dispose()
    raise AssertionError("The database took it")


@pytest.mark.parametrize("debug", [False, True], ids=["production", "debug"])
@pytest.mark.parametrize("values, useful", [
    ({"discord_id": "900000000000100001"}, "ix_users_discord_id"),  # Key (discord_id)=(...) already exists
    ({"role": None}, '"role"'),  # Failing row contains (...)
    ({"warning_count": TOO_LARGE}, "invalid input for query argument"),  # the driver refuses it before it is sent
], ids=["somebody has it", "a value is missing", "it does not fit"])
async def test_an_error_of_the_database_is_logged_without_its_values(values, useful, debug, customer_user):
    error = await _error_of(**{**BUYER, **values})

    with _application_log(debug) as out:
        logging.getLogger("app.anything").error("It failed: %s", error, exc_info=error)
        text = out.getvalue()
        logging.getLogger("app.anything").error(error)  # the error itself as the message

    assert [value for value in VALUES if value in out.getvalue()] == []
    assert "INSERT INTO users" in out.getvalue().removeprefix(text)
    # What whoever reads it needs is still there: what failed, where and why.
    entry = text if debug else json.loads(text)["exception"]
    assert useful in entry and "INSERT INTO users" in entry
    assert "Traceback" in entry and "_error_of" in entry and type(error).__name__ in entry


async def test_the_server_writes_the_same_error_without_its_values(customer_user):
    """Uvicorn logs what no route caught with a handler of its own, which the application does not see."""
    error = await _error_of(**{**BUYER, "discord_id": customer_user.discord_id})
    server, out = logging.getLogger("uvicorn.error"), io.StringIO()
    handler = logging.StreamHandler(out)
    server.addHandler(handler)
    try:
        with _application_log():
            server.error("Exception in ASGI application\n", exc_info=error)
            server.info("Uvicorn running on %s://%s:%d", "http", "0.0.0.0", 8000)
    finally:
        server.removeHandler(handler)

    text = out.getvalue()
    assert [value for value in VALUES if value in text] == []
    assert "Traceback" in text and "ix_users_discord_id" in text


# ------------------------------------------------------------------------------- the address of who asks


@pytest.mark.parametrize("address", [
    "203.0.113.7", "2001:db8:85a3::8a2e:370:7334", "2001:0DB8:85A3:0000:0000:8A2E:0370:7334", "2001:db8::", "fe80::1", "::1",
    "::ffff:203.0.113.7", "2001:db8:1:2:3:4:5:6",
])
@pytest.mark.parametrize("written", ["from IP {}", "from IP {}, port 443", "[{}]:443 closed", "It was {}.", "ip={}:", "{}", "ip:{}", "{}:52344 - GET"])
async def test_no_address_reaches_a_log(address, written):
    with _application_log(debug=True) as out:
        logging.getLogger("app.anything").warning(written.replace("{}", "%s"), address)
        logging.getLogger("app.anything").warning("%s", written.format(address))
        logging.getLogger("app.anything").warning(written.format(address))

    assert address not in out.getvalue()
    assert out.getvalue().count("[REDACTED_IP]") == 3
    assert "::ffff" not in out.getvalue()


@pytest.mark.parametrize("text", [
    "It started at 12:34:56", "2026-12-30T13:08:11", "aa:bb:cc:dd:ee:ff", "std::vector", "a :: b", "[SLA] 3:1", "face: be", "{'a': 1}",
    "the keys booster:reviews:abc:1", "http://localhost:8000/orders", "at:12:34:56", "og:booster:12",
])
async def test_what_only_looks_like_an_address_stays(text):
    with _application_log(debug=True) as out:
        logging.getLogger("app.anything").warning("%s", text)

    assert text in out.getvalue()


# ------------------------------------------------------------------------------- how long it takes


LONG = 50_000
ASKED = "invalid input for query argument $1"
# What each pattern has the most to look at in: again and again, after what it begins with
PIECES = (
    "a", "f", "1", "a.", "a@", "a@b", "@a", "a#", f"{'a' * 32}#", ":", "a:", "1:", " 1::", "1.", " ", "\n    |", "DETAIL: ", f"{ASKED} ", "Bearer ",
    "password ", "token=", "token='",
)
STARTS = ("", ASKED, "DETAIL: ", "Bearer", "password", "token='", "a@", "::")


@pytest.mark.parametrize("pattern, instead", PII_PATTERNS, ids=lambda value: value.pattern[:25] if hasattr(value, "pattern") else "")
def test_a_long_text_takes_as_long_as_it_is(pattern, instead):
    slow = {}
    for text in (start + (piece * LONG)[:LONG] for start in STARTS for piece in PIECES):
        start = time.process_time()
        pattern.sub(instead, text)
        if (took := time.process_time() - start) > 0.5:
            slow[f"{text[:20]}...{text[-10:]}"] = round(took, 1)
            break  # one is enough, and the others would take as long

    assert slow == {}


@pytest.mark.parametrize("text, left", [
    ("Mail to ana.b+c-d_e@mail.example.com failed", "Mail to [REDACTED_EMAIL] failed"),
    ("<a@b.example>, a@b.example_x@d.example", "<[REDACTED_EMAIL]>, [REDACTED_EMAIL][REDACTED_EMAIL]"),
    ("a@b@c.example and x+a@b.example+c@d.example", "a@[REDACTED_EMAIL] and [REDACTED_EMAIL][REDACTED_EMAIL]"),
    (f"{'a' * 200}@b.example", "[REDACTED_EMAIL]"),
    (f"a@{'b' * 100}.example", "[REDACTED_EMAIL]"),
    (f"{ASKED}0: 'Ana' (too long)\nnext", f"{ASKED}0: [REDACTED]\nnext"),
    (f"{ASKED} in element #5 of executemany() sequence: 'Ana'", f"{ASKED} in element #5 of executemany() sequence: [REDACTED]"),
    (f"{ASKED} {ASKED}: 'Ana'", f"{ASKED} {ASKED}: [REDACTED]"),
    (f"{ASKED} has no value", f"{ASKED} has no value"),
], ids=lambda value: value[:40])
def test_what_is_hidden_wherever_it_starts(text, left):
    assert _redact(text) == left


async def test_a_path_is_written_with_a_length(client, customer_user):
    """In the log of the audit and in the one of the server. Whoever reads it sees that there was more."""
    out = io.StringIO()
    handler = logging.StreamHandler(out)
    audit = logging.getLogger("audit")
    audit.addHandler(handler)
    try:
        assert (await client.get("/auth/" + "a" * 5000, headers={"Authorization": f"Bearer {make_token(customer_user.discord_id)}"})).status_code == 404
        await client.get("/auth/me")
    finally:
        audit.removeHandler(handler)
    long, short = out.getvalue().splitlines()
    assert "/auth/" + "a" * (LONGEST_PATH - 6) + "… |" in long and len(long) < LONGEST_PATH + 200
    assert "GET /auth/me |" in short

    with _request_log() as (write, out):
        write("/orders/" + "a" * 5000)
        write("/uploads/disputes/a.png?expires=1&signature=secret")
    long, short = out.getvalue().splitlines()
    assert "a…" in long and len(long) < LONGEST_PATH + 100
    assert "/uploads/disputes/a.png?[REDACTED] HTTP" in short


async def test_the_path_of_a_live_connection_is_written_with_a_length():
    """The server writes them in another log, next to its errors and the address that it listens on."""
    server, out = logging.getLogger("uvicorn.error"), io.StringIO()
    handler = logging.StreamHandler(out)
    server.addHandler(handler)
    try:
        with _application_log():
            server.info('%s - "WebSocket %s" [accepted]', "10.0.0.1:1", "/ws/" + "a" * 7000)
            server.info("Uvicorn running on %s://%s:%d (Press CTRL+C to quit)", "http", "0.0.0.0", 8000)
    finally:
        server.removeHandler(handler)
    long, listens = out.getvalue().splitlines()
    assert long == '10.0.0.1:1 - "WebSocket /ws/' + "a" * (LONGEST_PATH - 4) + '…" [accepted]'
    assert listens == "Uvicorn running on http://0.0.0.0:8000 (Press CTRL+C to quit)"


async def test_only_what_is_counted_of_the_refused_connections_is_left_out():
    """websocket.py counts the ones of its own path. One that comes to another path is of something that is set wrong, and it is seen."""
    server, out = logging.getLogger("uvicorn.error"), io.StringIO()
    handler = logging.StreamHandler(out)
    server.addHandler(handler)
    try:
        with _application_log():
            for path in ("/ws/orders", "/ws/orders?x=1", "/orders", "/api/ws/orders"):
                server.info('%s - "WebSocket %s" 403', "10.0.0.1:1", path)
                server.info("connection rejected (%d %s)", 403, "Forbidden")
                server.info("connection closed")
    finally:
        server.removeHandler(handler)
    assert out.getvalue().splitlines() == [f'10.0.0.1:1 - "WebSocket {path}" 403' for path in ("/orders", "/api/ws/orders")]


# ------------------------------------------------------------------------------- the requests


@contextmanager
def _request_log():
    """What Uvicorn writes of each request, as it does it."""
    server, out = logging.getLogger("uvicorn.access"), io.StringIO()
    handler = logging.StreamHandler(out)
    server.addHandler(handler)
    level, server.level = server.level, logging.INFO
    try:
        with _application_log():
            yield lambda path, status=200: server.info('%s - "%s %s HTTP/%s" %d', "172.18.0.1:52344", "POST", path, "1.1", status), out
    finally:
        server.level = level
        server.removeHandler(handler)


@pytest.mark.parametrize("path, stays", [
    ("/auth/discord?code=s3cret&redirect_uri=https%3A%2F%2Fweb.test&state=s3cret", "/auth/discord?[REDACTED] "),
    ("/admin/users/5f6e/ban?ban=true&reason=He%20said%20s3cret", "/admin/users/5f6e/ban?[REDACTED] "),
    ("/admin/orders?page=2&search=s3cret", "/admin/orders?[REDACTED] "),
    ("/uploads/disputes/a.png?expires=17&signature=s3cret", "/uploads/disputes/a.png?[REDACTED] "),
    ("/push/subscribe?endpoint=https://push.test/s3cret?and=s3cret", "/push/subscribe?[REDACTED] "),
    ("/bot/users/900000000000777001/profile", "/bot/users/[REDACTED_ID]/profile "),
    ("/orders/0b5a1c1e-7c1d-4a52-9a39-111111111111", "/orders/0b5a1c1e-7c1d-4a52-9a39-111111111111 "),
])
async def test_a_request_is_written_without_what_was_asked_with_it(path, stays):
    """A code to sign in, what somebody searched, why somebody was banned: whatever goes after the "?", also what comes later."""
    with _request_log() as (write, out):
        write(path)

    assert f'"POST {stays}HTTP/1.1" 200' in out.getvalue()
    assert "s3cret" not in out.getvalue() and "900000000000777001" not in out.getvalue()


async def test_the_id_of_somebody_reaches_no_log():
    """It says who they are to everybody in Discord. The one of their account is of this website only, and stays."""
    with _application_log(debug=True) as out:
        for write in (lambda who: ("Could not tell %s", who), lambda who: (f"User: {who} | IP",), lambda who: ("%s", ValueError(f"id={who}"))):
            logging.getLogger("app.anything").warning(*write("912345678901234567"))
        logging.getLogger("app.anything").warning("%s took %d g, order WOW-0021", "0b5a1c1e-7c1d-4a52-9a39-111111111111", 987654321987)

    assert "912345678901234567" not in out.getvalue() and out.getvalue().count("[REDACTED_ID]") == 3
    assert "0b5a1c1e-7c1d-4a52-9a39-111111111111 took 987654321987 g, order WOW-0021" in out.getvalue()


async def test_a_role_that_changed_is_written_without_a_name(db_session, booster_user):
    server = {booster_user.discord_id: {"user": {"id": booster_user.discord_id, "username": "x"}, "roles": []}}

    with _application_log() as out:
        await sync_guild_roles(db_session, server)

    assert f"Updated {booster_user.id}: " in out.getvalue()
    assert booster_user.discord_username not in out.getvalue() and booster_user.discord_id not in out.getvalue()


# What says who somebody is, and the title of a notice, which can say it. The names of the services, the runs and the roles are of nobody
OF_SOMEBODY = re.compile(r"\b(discord_username|username|display_name|email|to_email|battle_tag|character_name|character_realm|payment_character_\w+|title)\b")
NOT_IN_THE_LOG = {"user.email", "updates.email", "to_email"}  # PII_PATTERNS takes the emails out


def test_no_line_of_the_log_has_the_name_of_somebody():
    found = []
    for path in Path(app.__file__).parent.rglob("*.py"):
        for call in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(call, ast.Call) and re.fullmatch(r"(audit_)?logger\.\w+", ast.unparse(call.func)):
                said = " ".join(ast.unparse(one) for one in call.args[isinstance(call.args[0], ast.Constant):])  # without its own words
                for name in NOT_IN_THE_LOG:
                    said = said.replace(name, "")
                found += [f"{path.name}:{call.lineno}"] if OF_SOMEBODY.search(said) else []

    assert found == []


# ------------------------------------------------------------------------------- what the monitoring keeps


def _counted(metric) -> set[str]:
    return {sample.labels["endpoint"] for family in metric.collect() for sample in family.samples}


async def test_the_monitoring_keeps_the_route_and_not_who_it_was_for(client, bot_client, customer_client, admin_client, customer_user):
    """The path of a request can have the Discord ID of somebody, the number of their order or its code."""
    secret = "900000000000777001"
    for metric in (REQUEST_COUNT, REQUEST_DURATION):
        metric.clear()

    await bot_client.get(f"/bot/users/{secret}/profile")
    await bot_client.get(f"/bot/orders/WOW-{secret}/payment")
    await admin_client.delete(f"/admin/users/{customer_user.id}x")
    await client.get(f"/nothing-here/{secret}")
    await client.get(f"/uploads/services/{secret}.png")
    assert (await customer_client.get("/auth/me")).status_code == 200

    for metric in (REQUEST_COUNT, REQUEST_DURATION):
        endpoints = _counted(metric)
        assert not [one for one in endpoints if secret in one or str(customer_user.id) in one]
        assert {"/auth/me", "/bot/orders/{order_number}/payment", "/admin/users/{user_id}", "/uploads/services", "no route"} <= endpoints
