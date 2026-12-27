"""An error of the database carries the values of what it could not save. None of them reaches a log."""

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
from app.models.user import User

BUYER = {"discord_id": "900000000000000555", "discord_username": "Secret\nBuyer"}  # a text can have two lines
TOO_LARGE = 987654321987
VALUES = (BUYER["discord_id"], "Secret", "Buyer", "test_customer_100001", str(TOO_LARGE))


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
    ({"discord_id": "test_customer_100001"}, "ix_users_discord_id"),  # Key (discord_id)=(...) already exists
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
