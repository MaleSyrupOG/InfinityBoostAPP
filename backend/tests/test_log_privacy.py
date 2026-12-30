"""An error of the database carries the values of what it could not save. None of them reaches a log. Neither does an address of the
internet, nor whose page it was in what the monitoring counts.
"""

from __future__ import annotations

import io
import json
import logging
from contextlib import contextmanager

import pytest
from sqlalchemy import insert
from sqlalchemy.exc import DBAPIError

from app import database
from app.logging_config import setup_logging
from app.metrics import REQUEST_COUNT, REQUEST_DURATION
from app.models.user import User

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
