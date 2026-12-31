"""A body in JSON says an id, a date or one of a list of values with a text. A strict model only takes the Python
object, so it refuses every request: "Save as Favorite" and the booster applications never worked."""

from __future__ import annotations

import enum
import re
import tracemalloc
import typing
import uuid
from datetime import date
from pathlib import Path

import pytest
from fastapi.routing import APIRoute
from pydantic import BaseModel

import app as package
from app.main import app
from app.models.booster_application import BoosterApplication
from app.validation import _unsavable, refuse_unsavable_text
from tests.test_disputes import VALID_PNG
from tests.test_order_price import CHARACTER


def _types(annotation) -> typing.Iterator[type]:
    """The types inside an annotation: those of a list, a union or an optional field."""
    parts = typing.get_args(annotation)
    if parts:
        for part in parts:
            yield from _types(part)
    elif isinstance(annotation, type):
        yield annotation


def _models(annotation) -> typing.Iterator[type[BaseModel]]:
    for found in _types(annotation):
        if issubclass(found, BaseModel):
            yield found
            for field in found.model_fields.values():
                yield from _models(field.annotation)


def test_no_body_refuses_what_json_can_say():
    bodies = {
        model
        for route in app.routes if isinstance(route, APIRoute)
        for body in route.dependant.body_params
        for model in _models(body.field_info.annotation)
    }
    assert len(bodies) > 40  # it does look at them

    refused = sorted(
        f"{model.__name__}.{name}"
        for model in bodies if model.model_config.get("strict")
        for name, field in model.model_fields.items()
        if any(issubclass(found, (uuid.UUID, date, enum.Enum)) for found in _types(field.annotation))
    )
    assert refused == []


def test_every_schema_is_used():
    """One that nothing uses looks like a rule of the API, and is none."""
    folder = Path(package.__file__).resolve().parent
    code = {path: path.read_text(encoding="utf-8") for path in folder.rglob("*.py")}
    names = [name for path, text in code.items() if path.parent.name == "schemas" for name in re.findall(r"^class (\w+)", text, re.M)]
    written = re.findall(r"\w+", "\n".join(code.values()))

    assert len(names) > 100
    assert [name for name in names if written.count(name) == 1] == []


APPLICATION = {  # what ApplicationForm.tsx and bot/apply_form.py send
    "discord_id": "900000000000000321", "discord_username": "newbooster", "character_name": "Thrall",
    "character_realm": "Illidan", "region": "EU", "experience_description": "Ten years of keys and raids", "hours_per_week": 10,
    "booster": {"specialties": ["mythic_plus", "raid"], "raiderio_url": None, "warcraftlogs_url": None}, "advertiser": None,
}


@pytest.mark.parametrize("path", ["/applications", "/bot/applications"])
async def test_somebody_can_apply_to_be_a_booster(path, customer_client, customer_user, bot_client, db_session):
    in_discord = path.startswith("/bot")
    sent = await (bot_client if in_discord else customer_client).post(path, json=APPLICATION)

    assert sent.status_code == 200, sent.text
    made = sent.json()["booster"]
    saved = await db_session.get(BoosterApplication, uuid.UUID(made["application_id" if in_discord else "id"]))
    assert (saved.discord_id, saved.hours_per_week, saved.status) == (
        APPLICATION["discord_id"] if in_discord else customer_user.discord_id, 10, "pending",
    )


# ---------------------------------------------------------------------- what the database cannot save


def _why(field: str | None) -> str:
    return f"{f'The text in {field}' if field else 'A text'} has a character that cannot be saved. Write it again"


ORDER = "/orders/00000000-0000-0000-0000-000000000001"


@pytest.mark.parametrize("method, path, sent, field", [
    ("POST", "/orders/", {"json": {**CHARACTER, "notes": "Hello\x00"}}, "notes"),
    ("POST", "/orders/", {"json": {**CHARACTER, "selected_options": {"Key Level": ["\x00"]}}}, "selected_options.Key Level"),
    ("POST", "/orders/", {"json": {**CHARACTER, "selected_options": {"\x00": 1}}}, "selected_options"),
    ("POST", "/services", {"json": {
        "name": "Raid", "category": "RAID", "description": "One", "options": [{"name": "\x00", "option_type": "boolean"}],
    }}, "options.name"),
    ("POST", "/orders/", {"content": rb'{"notes": "\ud83d"}', "headers": {"content-type": "application/json"}}, "notes"),
    ("POST", "/orders/", {"json": ["\x00"]}, None),
    ("GET", "/services", {"params": {"search": "raid\x00"}}, "search"),
    ("GET", "/orders/lookup/WOW-%00", {}, "order_number"),
    ("POST", f"{ORDER}/screenshots", {"files": {"file": ("a.png", VALID_PNG, "image/png")}, "data": {"caption": "\x00"}}, "caption"),
    ("POST", "/bot/orders/WOW-1/progress/picture", {
        "files": {"file": ("a.png", VALID_PNG, "image/png")}, "data": {"message": "\x00", "booster_discord_id": "1"},
    }, "message"),
], ids=["a text", "in a list", "the name of a key", "in an object of a list", "half an emoji", "alone", "a search", "the address",
        "with a file", "in a form"])
async def test_a_null_character_is_refused_wherever_it_comes(admin_client, method, path, sent, field):
    """PostgreSQL has no way to save it, nor half of a character: each of these was an error that said nothing."""
    refused = await admin_client.request(method, path, **sent)

    assert refused.status_code == 422, refused.text
    (reason,) = refused.json()["detail"]
    assert (reason["type"], reason["msg"]) == ("value_error", _why(field))
    assert "\\u0000" not in refused.text


async def test_the_rest_of_the_alphabet_is_not_refused(admin_client):
    made = await admin_client.post("/orders/", json={**CHARACTER, "notes": "Señor \U0001f409 \t 한국 \\u0000"})

    assert made.status_code == 200 and "한국 \\u0000" in made.json()["notes"]


@pytest.mark.parametrize("sent, kind", [
    (b"{", "application/json"), (b"\xff\x00", "application/octet-stream"), (b"notes=Hello", "application/x-www-form-urlencoded"),
    (b'{"notes": "\\ud83d"}', "application/json"), (b"[" * 200000, "text/plain"),
], ids=["broken", "bytes", "a form", "half an emoji", "too deep"])
async def test_a_body_that_cannot_be_read_is_refused(admin_client, sent, kind):
    """The refusal repeated what it was sent, and some of it cannot be written in JSON: that was an error too."""
    refused = await admin_client.post("/orders/", content=sent, headers={"content-type": kind})

    assert refused.status_code == 422, refused.text
    assert refused.json()["detail"] and all("input" not in reason for reason in refused.json()["detail"])


def test_looking_for_them_takes_no_more_memory_than_what_was_sent():
    """Every value keeps the names that lead to it. With a list of its own for each one, this body of 300 KB took 100 MB."""
    sent: dict = {f"key {number}": 1 for number in range(20_000)}
    for _ in range(600):
        sent = {"in": sent}

    tracemalloc.start()
    try:
        assert _unsavable(sent) is None
        _, most = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert most < 10_000_000


def test_the_refusal_names_the_whole_way_to_the_text():
    assert _unsavable({"first": 1, "options": [{"name": "Key"}, {"values": {"Key Level": ["+10", "\x00"]}}]}) == [
        "options", "values", "Key Level",
    ]


def test_every_route_has_the_rule():
    """One for all of them: a new route or field does not have to remember it."""
    without = [
        route.path for route in app.routes if isinstance(route, APIRoute)
        if refuse_unsavable_text not in [dependency.call for dependency in route.dependant.dependencies]
    ]
    assert without == []
