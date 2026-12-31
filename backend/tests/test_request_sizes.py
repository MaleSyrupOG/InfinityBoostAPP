"""How much of a request the app reads. It says no before it reads it, and before it asks who sends it.

Covers:
- What is written has one limit for every route, and a file has a larger one, only in the routes that take one
- It counts what a request says that it brings and also what really comes, when it says nothing or comes in parts
- The largest thing that each form sends still gets in, and a file that is too large for its route hears it from that route
- What goes whole into one column has a limit of its own
- A list has one too, and a wrong value in each of its places is not a reason for each of them
"""

from __future__ import annotations

import json
import uuid

import pytest
from fastapi import params
from fastapi.routing import APIRoute
from pydantic import ValidationError

from app import validation
from app.errors import MOST_REASONS
from app.main import app
from app.middleware import MAX_BODY, MAX_FILE_BODY
from app.models.booster_application import BoosterApplication
from app.models.marketing import Affiliate
from app.models.user import BOOSTER_SPECIALTIES
from app.routers import marketing
from app.schemas.game import GameCreate, GameUpdate
from tests.test_disputes import VALID_PNG
from tests.test_request_bodies import APPLICATION

MB = 1024 * 1024
TOO_LONG = "What you sent is too long. Make it shorter and send it again"
TOO_LARGE = "This file is too large. Choose a smaller one"
TAKES_A_FILE = {
    "/operations/disputes/{dispute_id}/evidence", "/orders/{order_id}/screenshots", "/bot/orders/{order_number}/progress/picture",
    "/services/{service_id}/image", "/services/import/json", "/games/{game_id}/image", "/marketing/bundles/{bundle_id}/image",
    "/admin/bulk-import/orders",
}
IN_JSON = {"Content-Type": "application/json"}


def _path(route: str) -> str:
    return "/".join("WOW-1" if part == "{order_number}" else str(uuid.uuid4()) if part.startswith("{") else part for part in route.split("/"))


class _Sent:
    """A body that comes in parts, and how much of it was read. Without a length: whoever reads it finds it out."""

    def __init__(self, size: int, starts: bytes = b""):
        self.left, self.starts, self.read = size, starts, 0

    async def __aiter__(self):
        while self.left > 0:
            part, self.starts = self.starts + b" " * (65536 - len(self.starts)), b""
            self.left -= len(part)
            self.read += len(part)
            yield part


@pytest.fixture
def looked_at(monkeypatch) -> list:
    """The bodies that were read whole and looked at."""
    seen = []
    look = validation._unsavable

    def note(sent):
        seen.append(sent)
        return look(sent)
    monkeypatch.setattr(validation, "_unsavable", note)
    return seen


@pytest.mark.parametrize("path", ["/auth/refresh", "/orders/", "/bot/orders", "/partner/orders", "/services"])
async def test_a_text_that_is_too_long_is_refused_before_it_is_read(path, client, looked_at):
    """Nobody has said who they are."""
    whole = await client.post(path, content=b'{"a": "' + b"a" * MAX_BODY + b'"}', headers=IN_JSON)
    parts = _Sent(4 * MB)
    in_parts = await client.post(path, content=parts, headers=IN_JSON)

    assert [(one.status_code, one.json()["detail"]) for one in (whole, in_parts)] == [(413, TOO_LONG)] * 2
    assert whole.json()["error"] == {"type": "bad_request", "message": TOO_LONG}
    assert parts.read <= MAX_BODY + 65536
    assert looked_at == []
    assert whole.headers["x-content-type-options"] == "nosniff"  # it goes out like every other answer


async def test_a_length_that_is_not_true_does_not_get_more_in(client):
    parts = _Sent(4 * MB)

    answer = await client.post("/auth/refresh", content=parts, headers={**IN_JSON, "Content-Length": "10"})

    assert (answer.status_code, parts.read <= MAX_BODY + 65536) == (413, True)


async def test_what_is_not_too_long_is_read(client):
    """Up to the limit, whole or in parts: what is wrong with it is said by its route."""
    whole = json.dumps({"refresh_token": "a" * (MAX_BODY - 100)}).encode()
    parts = _Sent(MAX_BODY, b'{"refresh_token": "of nobody"}')

    answers = [await client.post("/auth/refresh", content=content, headers=IN_JSON) for content in (whole, parts)]

    assert [one.status_code for one in answers] == [422, 401] and parts.read == MAX_BODY


def test_the_routes_that_take_a_file_are_these():
    """A new one has to say what is the most that it takes: read its file in parts, and refuse the rest."""
    routes = [route for route in app.routes if isinstance(route, APIRoute)]

    assert {
        route.path for route in routes if any(isinstance(field.field_info, params.File) for field in route.dependant.body_params)
    } == TAKES_A_FILE
    assert MAX_BODY < MB and MAX_FILE_BODY > 10 * MB  # a file of 10 MB, and what goes around it


@pytest.mark.parametrize("route", sorted(TAKES_A_FILE))
async def test_a_file_that_is_too_large_is_refused_before_it_is_read(route, client):
    head = b'--x\r\nContent-Disposition: form-data; name="file"; filename="a.png"\r\nContent-Type: image/png\r\n\r\n'
    form = {"Content-Type": "multipart/form-data; boundary=x"}
    parts = _Sent(20 * MB, head)

    in_parts = await client.post(_path(route), content=parts, headers=form)
    whole = await client.post(_path(route), content=head + b" " * MAX_FILE_BODY, headers=form)

    assert [(one.status_code, one.json()["detail"]) for one in (in_parts, whole)] == [(413, TOO_LARGE)] * 2
    assert parts.read <= MAX_FILE_BODY + 65536


@pytest.mark.parametrize("route", sorted(TAKES_A_FILE))
async def test_a_file_of_ten_mb_gets_to_its_route(route, client):
    """There it hears that nobody said who they are."""
    answer = await client.post(_path(route), files={"file": ("a.png", VALID_PNG + b"\0" * (10 * MB - len(VALID_PNG)), "image/png")})

    assert answer.status_code == 401, answer.text


async def test_a_route_that_takes_no_file_does_not_read_one(client):
    answer = await client.post("/auth/refresh", files={"file": ("a.png", b"\0" * MB, "image/png")})

    assert (answer.status_code, answer.json()["detail"]) == (413, TOO_LONG)


# ------------------------------------------------------------------------------------------- what goes in one column


async def test_an_application_names_each_specialty_once(customer_client, db_session):
    def with_these(specialties: list[str]) -> dict:
        return {**APPLICATION, "booster": {**APPLICATION["booster"], "specialties": specialties}}

    refused = await customer_client.post("/applications", json=with_these(["raid"] * (len(BOOSTER_SPECIALTIES) + 1)))
    assert refused.status_code == 422, refused.text

    sent = await customer_client.post("/applications", json=with_these(list(BOOSTER_SPECIALTIES)))
    assert (sent.status_code, sent.json().get("booster", {}).get("specialties")) == (200, list(BOOSTER_SPECIALTIES)), sent.text
    assert (await db_session.get(BoosterApplication, uuid.UUID(sent.json()["booster"]["id"]))).specialties == list(BOOSTER_SPECIALTIES)


async def test_the_networks_of_an_affiliate_fit_in_ten_kb(customer_client, db_session):
    refused = await customer_client.post("/marketing/affiliate/enroll", json={"social_media": {"x": "a" * 11_000}})
    assert refused.status_code == 422 and "too large" in refused.json()["detail"][0]["msg"], refused.text

    enrolled = await customer_client.post("/marketing/affiliate/enroll", json={"social_media": {"x": "infinity"}})
    assert enrolled.status_code == 200, enrolled.text
    assert (await db_session.get(Affiliate, uuid.UUID(enrolled.json()["id"]))).social_media == {"x": "infinity"}


# ----------------------------------------------------------------------------------- a reason for each wrong value


async def test_a_list_full_of_wrong_values_is_refused_at_once(customer_client):
    """It is not read to its end, and the answer says one thing."""
    answer = await customer_client.patch("/auth/me", json={"wow_roles": [1] * 80_000})

    assert answer.status_code == 422, answer.text[:200]
    assert [one["loc"] for one in answer.json()["detail"]] == [["body", "wow_roles"]] and len(answer.content) < 1000


async def test_only_the_first_reasons_are_written(admin_client):
    """This route refuses each name that it does not know, and they can be thousands."""
    answer = await admin_client.post(f"/orders/{uuid.uuid4()}/refund/send", json={f"a{number}": 1 for number in range(5000)})

    assert answer.status_code == 422, answer.text[:200]
    said = answer.json()
    assert len(said["detail"]) == len(said["error"]["fields"]) == MOST_REASONS
    assert said["error"]["fields"][-1]["field"] == said["detail"][-1]["loc"][-1] == f"a{MOST_REASONS - 2}"  # after the gold, which is missing


def _without_a_length(schema: dict, named: dict, way: str, inside: tuple = ()) -> list[str]:
    """Where a list of what somebody sends can have any length. `inside`: what is being looked at, which can have itself in it."""
    if name := schema.get("$ref", "").rpartition("/")[2]:
        return [] if name in inside else _without_a_length(named[name], named, way, (*inside, name))
    parts = [(way, part) for part in (*schema.get("anyOf", ()), *schema.get("oneOf", ()), *schema.get("allOf", ()))]
    parts += [(f"{way}.{name}", part) for name, part in schema.get("properties", {}).items()]
    parts += [(f"{way}[]", part) for part in (schema.get("items"), schema.get("additionalProperties")) if isinstance(part, dict)]
    is_open = schema.get("type") == "array" and "maxItems" not in schema
    return [way] * is_open + [found for name, part in parts for found in _without_a_length(part, named, name, inside)]


def test_every_list_that_somebody_sends_has_a_length():
    """Of any route, also inside something else. Write it in the field, with max_length: a validator looks at the list once all of it is read."""
    api = app.openapi()
    named = api["components"]["schemas"]
    found = {
        f"{method.upper()} {path}": lists for path, methods in api["paths"].items() for method, route in methods.items()
        if (lists := [
            one for sent in route.get("requestBody", {}).get("content", {}).values() for one in _without_a_length(sent["schema"], named, "body")
        ])
    }

    assert found == {}


@pytest.mark.parametrize("model, field, value", [
    (marketing.BundleItemCreate, "preset_options", {"a": "b" * 11_000}),
    (marketing.EventCreate, "theme_colors", {"a": "b" * 11_000}),
    (marketing.FlashSaleCreate, "service_ids", ["a" * 36] * 300),
    (marketing.FlashSaleUpdate, "service_ids", ["a" * 36] * 300),
    (GameCreate, "categories", ["a" * 11_000]), (GameCreate, "regions", ["e" * 50] * 300),
    (GameUpdate, "categories", ["a" * 11_000]), (GameUpdate, "regions", ["e" * 50] * 300),
], ids=lambda value: value if isinstance(value, str) else getattr(value, "__name__", ""))
def test_the_other_columns_that_somebody_fills_have_a_limit_too(model, field, value):
    with pytest.raises(ValidationError) as refused:
        model(**{field: value})

    assert "too large" in next(one["msg"] for one in refused.value.errors() if one["loc"] == (field,))
