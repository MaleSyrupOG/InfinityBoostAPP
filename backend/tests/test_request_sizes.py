"""How much of a request the app reads, and for how long. It says no before it reads it.

Covers:
- What is written has one limit for every route, and a file has a larger one, only in the routes that take one and in the form that a file comes in
- A form says what ours say of themselves, and has inside what ours have: a file and a few short texts
- A file comes from somebody, whatever its size: who sends it is looked at before its first byte is read, and only some of them arrive at once
- An address has a number of requests that can be arriving at once, of any kind, which no page comes near
- What is sent has a time to arrive, and a picture from a slow phone gets here in it
- It counts what a request says that it brings and also what really comes, when it says nothing or comes in parts
- The largest thing that each form sends still gets in, and a file that is too large for its route hears it from that route
- What goes whole into one column has a limit of its own
- A list has one too, and a wrong value in each of its places is not a reason for each of them
"""

from __future__ import annotations

import asyncio
import encodings
import json
import re
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
import pytest_asyncio
from fastapi import params
from fastapi.routing import APIRoute
from pydantic import ValidationError
from starlette.requests import Request

from app import middleware, validation
from app.config import get_settings
from app.errors import MOST_REASONS
from app.main import app
from app.middleware import (
    ARRIVING_PER_ADDRESS, BODY_SECONDS, FILE_SECONDS, FILES_AT_ONCE, FILES_PER_ADDRESS, FILES_PER_PERSON, IN_A_FORM, MAX_BODY, MAX_FILE_BODY,
)
from app.models.booster_application import BoosterApplication
from app.models.marketing import Affiliate
from app.models.user import BOOSTER_SPECIALTIES
from app.routers import marketing
from app.schemas.game import GameCreate, GameUpdate
from app.services.screenshots import CAPTION_LENGTH
from app.services.auth import create_access_token, create_refresh_token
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
TOO_MANY = "Too many files are arriving at once. Wait a moment and send it again"
TOO_MANY_OF_ANY_KIND = "Too many requests are arriving from your network at once. Wait a moment and try again"
NOT_OURS = "We cannot read what was sent. Reload the page and send it again"
TOO_SLOW = "What you sent took too long to arrive. Look at your connection and send it again"
FORM = {"Content-Type": "multipart/form-data; boundary=x"}
HEAD = b'--x\r\nContent-Disposition: form-data; name="file"; filename="a.png"\r\nContent-Type: image/png\r\n\r\n'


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
async def test_a_file_that_is_too_large_is_refused_before_it_is_read(route, customer_client):
    parts = _Sent(20 * MB, HEAD)

    in_parts = await customer_client.post(_path(route), content=parts, headers=FORM)
    whole = await customer_client.post(_path(route), content=HEAD + b" " * MAX_FILE_BODY, headers=FORM)

    assert [(one.status_code, one.json()["detail"]) for one in (in_parts, whole)] == [(413, TOO_LARGE)] * 2
    assert parts.read <= MAX_FILE_BODY + 65536


@pytest.mark.parametrize("route", sorted(TAKES_A_FILE))
async def test_a_file_of_ten_mb_gets_to_its_route(route, client, customer_client, bot_client):
    """There it hears that there is no such order, or that it is not for them. Whoever does not say who they are does not get there."""
    picture = {"file": ("a.png", VALID_PNG + b"\0" * (10 * MB - len(VALID_PNG)), "image/png")}
    form = {"booster_discord_id": "1", "message": "Half way"} if route.startswith("/bot/") else None

    of_nobody = await client.post(_path(route), files=picture, data=form)
    of_somebody = await (bot_client if route.startswith("/bot/") else customer_client).post(_path(route), files=picture, data=form)

    assert (of_nobody.status_code, of_nobody.json()["detail"]) == (401, "Not authenticated"), of_nobody.text
    assert of_somebody.status_code in (403, 404), of_somebody.text


@pytest.mark.parametrize("route", sorted(TAKES_A_FILE))
@pytest.mark.parametrize("kind", ["application/json", "text/plain", "application/x-www-form-urlencoded", None])
async def test_only_a_file_is_as_large_as_a_file(kind, route, customer_client, looked_at):
    """In a route that takes one, what does not come in the form of a file has the limit of what is written."""
    answer = await customer_client.post(_path(route), content=b"[" + b"[]," * 200_000 + b"[]]", headers={"Content-Type": kind} if kind else {})

    assert (answer.status_code, answer.json()["detail"], looked_at) == (413, TOO_LONG, [])


# -------------------------------------------------------------------------------------------- what a form can be


@pytest.mark.parametrize("route", ["/auth/refresh", *sorted(TAKES_A_FILE)])
@pytest.mark.parametrize("says", [
    f"{FORM['Content-Type']}; charset=utf-8", "Multipart/Form-Data; CharSet=x; boundary=x", "multipart/form-data; boundary=" + "x" * 2000,
    "application/x-www-form-urlencoded; a=" + "x" * 2000, "application/json; a=" + "x" * 2000,
], ids=["a charset", "a charset in other letters", "a long one", "a long one of another form", "a long one of no form"])
async def test_a_request_says_what_it_brings_as_ours_do(says, route, customer_client, looked_at):
    """A browser and the bot say that it is a form and where its parts end, which is short. Anything else is answered before it is read, and
    nothing of it is kept."""
    parts, known = _Sent(MB, HEAD), len(encodings._cache)

    answer = await customer_client.post(_path(route), content=parts, headers={"Content-Type": says})

    assert (answer.status_code, answer.json()["detail"], parts.read) == (400, NOT_OURS, 0)
    assert looked_at == [] and len(encodings._cache) == known


def _in_a_form(route: APIRoute) -> tuple[list, list]:
    """The files and the texts that a route takes in a form. A file is a field of a form too, and one is enough for all to come in it."""
    fields = [field.field_info for field in route.dependant.body_params]
    if not any(isinstance(one, params.Form) for one in fields):
        return [], []
    return [one for one in fields if isinstance(one, params.File)], [one for one in fields if not isinstance(one, params.File)]


def test_a_form_has_room_for_what_each_route_asks_for_and_no_more():
    """A route that needs more files or more texts, or longer ones, says so in IN_A_FORM, which every form is read with, also one without a file."""
    forms = [_in_a_form(route) for route in app.routes if isinstance(route, APIRoute)]

    assert sum(bool(files) for files, _ in forms) == len(TAKES_A_FILE)
    assert (max(len(files) for files, _ in forms), max(len(texts) for _, texts in forms)) == (IN_A_FORM["max_files"], IN_A_FORM["max_fields"])
    for text in (text for _, texts in forms for text in texts):
        assert isinstance(text, params.Form)
        longest = 3 if text.annotation in (int, int | None) else next(one.max_length for one in text.metadata if hasattr(one, "max_length"))
        assert longest * 4 <= IN_A_FORM["max_part_size"]  # a letter has four bytes at most
    assert Request.form.__kwdefaults__ == IN_A_FORM


@pytest.mark.parametrize("more", [
    {"files": [("file", ("a.png", VALID_PNG, "image/png"))] * 2},
    {"data": {name: "1" for name in ("caption", "one", "two", "three")}},
    {"data": {"caption": "a" * 20_000}},
], ids=["two files", "four texts", "a long text"])
async def test_a_form_has_a_file_and_a_few_short_texts(more, customer_client, looked_at):
    sent = {"files": {"file": ("a.png", VALID_PNG, "image/png")}, **more}

    answer = await customer_client.post(f"/orders/{uuid.uuid4()}/screenshots", **sent)

    assert (answer.status_code, looked_at) == (400, []), answer.text


@pytest.mark.parametrize("route, texts", [
    ("/orders/{order_id}/screenshots", {"caption": "\U0001f409" * CAPTION_LENGTH}),
    ("/operations/disputes/{dispute_id}/evidence", {"description": "\U0001f409" * 500}),
    ("/bot/orders/{order_number}/progress/picture", {"booster_discord_id": "1" * 20, "message": "\U0001f409" * 500, "progress_percent": "100"}),
])
async def test_the_forms_of_the_web_and_of_the_bot_fit_with_all_that_can_be_written(route, texts, customer_client, bot_client):
    who = bot_client if route.startswith("/bot/") else customer_client

    answer = await who.post(_path(route), files={"file": ("a.png", VALID_PNG, "image/png")}, data=texts)
    too_long = await who.post(_path(route), files={"file": ("a.png", VALID_PNG, "image/png")}, data={name: text + "aa" for name, text in texts.items()})

    assert answer.status_code == 404, answer.text  # there is no such order, nor such a dispute
    assert too_long.status_code == 422, too_long.text  # and its route says by itself which one is too long


# ----------------------------------------------------------------------------------------------- whose file it is


def _headers(token: str = "", **others: str) -> dict:
    return {**FORM, **({"Authorization": f"Bearer {token}"} if token else {}), **others}


@pytest.mark.parametrize("says", [str(10 * MB), "1000", None], ids=["it says its size", "it is small", "it does not say it"])
@pytest.mark.parametrize("route", sorted(TAKES_A_FILE))
async def test_a_file_of_nobody_is_not_read(route, says, client, looked_at):
    """Not one byte of it: a session is good if we signed it, and it is still its time."""
    size = {"Content-Length": says} if says else {}
    others = [
        "", "x", create_access_token({"sub": "1"})[:-4] + "aaaa", create_access_token({"sub": "1"}, timedelta(minutes=-1)),
        await create_refresh_token("1"),
    ]
    for token in others:
        parts = _Sent(10 * MB, HEAD)
        answer = await client.post(_path(route), content=parts, headers=_headers(token, **size))
        assert (answer.status_code, answer.json()["error"]["type"], parts.read) == (401, "authentication_error", 0)
    parts = _Sent(10 * MB, HEAD)
    assert (await client.post(_path(route), content=parts, headers=_headers(**{"X-Bot-Key": "x"}, **size))).status_code == 401

    assert parts.read == 0 and looked_at == []


async def test_a_small_file_hears_the_rest_from_its_route(client, customer_client):
    picture = {"file": ("a.png", VALID_PNG, "image/png")}

    of_nobody, of_somebody = [await who.post(f"/orders/{uuid.uuid4()}/screenshots", files=picture) for who in (client, customer_client)]

    assert (of_nobody.status_code, of_nobody.json()["detail"]) == (401, "Not authenticated")
    assert (of_somebody.status_code, of_somebody.json()["detail"]) == (404, "Order not found")


# ------------------------------------------------------------------------------------------------- how many at once


class _Waiting:
    """Files that have begun to arrive, and wait for the rest."""

    def __init__(self, client):
        self.client, self.sent = client, []

    async def _parts(self, goes_on: asyncio.Event):
        yield HEAD + b" " * 65536
        await goes_on.wait()
        yield b"\r\n--x--\r\n"

    async def begin(self, how_many: int, *, path: str = "", **headers: str) -> None:
        inside = _inside()
        for _ in range(how_many):
            goes_on = asyncio.Event()
            self.sent.append((goes_on, asyncio.create_task(self.client.post(
                path or f"/orders/{uuid.uuid4()}/screenshots", content=self._parts(goes_on), headers={**FORM, **headers},
            ))))
        async with asyncio.timeout(10):
            while _inside() < inside + how_many:
                await asyncio.sleep(0.01)

    async def end(self) -> list[int]:
        """One after the other: they share the session of the database of the tests."""
        answers = []
        while self.sent:
            goes_on, answer = self.sent.pop()
            goes_on.set()
            answers.append((await answer).status_code)
        return answers


def _limit() -> middleware.BodyLimit:
    one = app.middleware_stack
    while not isinstance(one, middleware.BodyLimit):
        one = one.app
    return one


def _inside() -> int:
    """The large files that the app is taking now."""
    return _limit().files.total() if app.middleware_stack else 0


@pytest_asyncio.fixture(loop_scope="session")
async def waiting(customer_client):
    files = _Waiting(customer_client)
    yield files
    await files.end()
    assert _inside() == 0 and not _limit().files_of


async def _one_more(client, **headers) -> tuple[int, int]:
    """What the next one hears, and how much of it was read."""
    parts = _Sent(MB, HEAD)
    answer = await client.post(f"/orders/{uuid.uuid4()}/screenshots", content=parts, headers={**FORM, **headers})
    if answer.status_code == 429:
        assert answer.json()["detail"] == TOO_MANY and int(answer.headers["Retry-After"]) > 0
    return answer.status_code, parts.read


def _by(person: int | str) -> dict:
    """Somebody else who has signed in."""
    return {"Authorization": f"Bearer {create_access_token({'sub': str(person)})}"}


async def test_an_address_sends_a_few_files_at_once(waiting, customer_client):
    """The web sends them one after the other. The others of a house, or of a café, go on with everything that is no file."""
    for person in range(FILES_PER_ADDRESS):
        await waiting.begin(1, **_by(person))

    assert await _one_more(customer_client) == (429, 0)
    assert (await _one_more(customer_client, **{"X-Forwarded-For": "203.0.113.5"}))[0] == 422  # it gets to its route, and has no end
    assert (await customer_client.get("/auth/me")).status_code == 200
    assert (await customer_client.post("/services", json={})).status_code == 403
    small = await customer_client.post(f"/orders/{uuid.uuid4()}/screenshots", files={"file": ("a.png", VALID_PNG, "image/png")})
    assert (small.status_code, small.json()["detail"]) == (429, TOO_MANY)  # it is one of them too

    assert await waiting.end() == [404] * FILES_PER_ADDRESS
    assert (await _one_more(customer_client))[0] == 422  # and there is room again


async def test_a_person_sends_a_few_files_at_once_from_any_address(waiting, customer_client, customer_user):
    """Who they are is in their session, also in another one of theirs. Somebody else goes on."""
    for number in range(FILES_PER_PERSON):
        await waiting.begin(1, **{"X-Forwarded-For": f"203.0.113.{number}"})
    somewhere_else = {"X-Forwarded-For": "203.0.113.200"}

    assert await _one_more(customer_client, **somewhere_else) == (429, 0)
    assert await _one_more(customer_client, **somewhere_else, **_by(customer_user.discord_id)) == (429, 0)
    assert (await _one_more(customer_client, **somewhere_else, **_by(1)))[0] == 404  # it gets to its route: this account does not exist

    assert await waiting.end() == [404] * FILES_PER_PERSON
    assert (await _one_more(customer_client, **somewhere_else))[0] == 422


async def test_all_the_addresses_together_have_a_limit_too(waiting, customer_client, bot_client):
    """The memory is one for all of them, and each file counts once in it. The bot is one address for everybody who writes in Discord, so only
    this one counts for it."""
    picture = "/bot/orders/WOW-1/progress/picture"
    await waiting.begin(FILES_PER_ADDRESS + 1, path=picture, **{"X-Bot-Key": get_settings().bot_api_key})
    for number in range(FILES_AT_ONCE - FILES_PER_ADDRESS - 1):
        await waiting.begin(1, **{"X-Forwarded-For": f"203.0.113.{number}"}, **_by(number))

    assert await _one_more(customer_client, **{"X-Forwarded-For": "203.0.113.200"}) == (429, 0)
    parts = _Sent(MB, HEAD)
    assert ((await bot_client.post(picture, content=parts, headers=FORM)).status_code, parts.read) == (429, 0)


async def test_an_address_has_a_number_of_requests_arriving_at_once(client, customer_client, bot_client):
    """Of any kind, and also of nobody. The heaviest page of the web opens 14, and none of them brings anything. The bot writes for everybody in
    Discord from one address, so it is not one of them."""
    async def wait_for(how_many: int) -> None:
        async with asyncio.timeout(10):
            while _limit().arriving.total() != how_many:
                await asyncio.sleep(0.01)

    async def arrives(goes_on: asyncio.Event):
        yield b'{"a": '
        await goes_on.wait()
        yield b"1}"
    await client.get("/health")  # the stack is made for the first one that comes
    goes_on = asyncio.Event()
    waits = [asyncio.create_task(client.post("/services", content=arrives(goes_on), headers=IN_JSON)) for _ in range(ARRIVING_PER_ADDRESS)]
    await wait_for(ARRIVING_PER_ADDRESS)

    parts = _Sent(MB)
    late = await client.post("/services", content=parts, headers=IN_JSON)
    assert (late.status_code, late.json()["detail"], parts.read) == (429, TOO_MANY_OF_ANY_KIND, 0) and int(late.headers["Retry-After"]) > 0
    assert (await customer_client.post(f"/orders/{uuid.uuid4()}/screenshots", files={"file": ("a.png", VALID_PNG, "image/png")})).status_code == 429
    assert (await customer_client.get("/auth/me")).status_code == 200  # it brings nothing
    for who, more in ((client, {"X-Forwarded-For": "203.0.113.5"}), (bot_client, {})):
        assert (await who.post("/services", json={}, headers=more)).status_code in (401, 403)
    assert _limit().arriving.total() == ARRIVING_PER_ADDRESS and _inside() == 0

    goes_on.set()
    assert {(await one).status_code for one in waits} == {401} and not _limit().arriving
    assert (await client.post("/services", json={})).status_code == 401  # and there is room again


async def test_what_has_arrived_is_not_arriving_while_it_is_answered():
    """An answer can take its time, as the one of a payment that waits for another."""
    counts, heard = [], [{"type": "http.request", "body": b"{", "more_body": True}, {"type": "http.request", "body": b"}"}]

    async def route(scope, receive, send):
        for _ in range(2):
            counts.append(limit.arriving.total())
            await receive()
        counts.append(limit.arriving.total())

    async def receive():
        return heard.pop(0)
    limit = middleware.BodyLimit(route)
    scope = {"type": "http", "method": "POST", "path": "/", "app": app, "client": ("203.0.113.9", 1)}
    await limit({**scope, "headers": [(b"content-length", b"2")]}, receive, None)
    assert counts == [1, 1, 0]

    heard, counts[:] = [{"type": "http.request", "body": b""}] * 2, []
    for nothing in ([], [(b"content-length", b"0")]):
        heard = [{"type": "http.request", "body": b""}] * 2
        await limit({**scope, "headers": nothing}, receive, None)
    assert counts == [0] * 6


# ----------------------------------------------------------------------------------------------- how long it takes


async def _that_does_not_end(first: bytes):
    yield first
    await asyncio.Event().wait()


@pytest.mark.parametrize("route", sorted(TAKES_A_FILE))
async def test_a_file_that_does_not_arrive_leaves_its_place(route, customer_client, monkeypatch):
    monkeypatch.setattr(middleware, "FILE_SECONDS", 0.1)

    for _ in range(FILES_PER_ADDRESS + 1):
        answer = await asyncio.wait_for(customer_client.post(
            _path(route), content=_that_does_not_end(HEAD + b" " * MB), headers={**FORM, "Content-Length": str(10 * MB)},
        ), 10)
        assert (answer.status_code, answer.json()["detail"]) == (408, TOO_SLOW)
        assert (answer.headers["Connection"], answer.json()["error"]["type"], _inside()) == ("close", "bad_request", 0)


@pytest.mark.parametrize("path", ["/auth/refresh", "/orders/", "/bot/orders", "/partner/orders"])
async def test_what_is_written_has_less_time(path, client, monkeypatch):
    monkeypatch.setattr(middleware, "BODY_SECONDS", 0.1)

    answer = await asyncio.wait_for(client.post(path, content=_that_does_not_end(b'{"a": '), headers=IN_JSON), 10)

    assert (answer.status_code, answer.json()["detail"]) == (408, TOO_SLOW)


async def _that_drips(first: bytes):
    yield first
    while True:
        await asyncio.sleep(0.03)
        yield b" "


async def test_the_time_is_for_all_of_it_and_not_for_each_part(client, customer_client, monkeypatch):
    """One letter now and then would keep a place for ever."""
    for name in ("FILE_SECONDS", "BODY_SECONDS"):
        monkeypatch.setattr(middleware, name, 0.1)

    for who, path, first, kind in ((customer_client, f"/orders/{uuid.uuid4()}/screenshots", HEAD, FORM), (client, "/auth/refresh", b'{"a": ', IN_JSON)):
        answer = await asyncio.wait_for(who.post(path, content=_that_drips(first), headers=kind), 10)
        assert (answer.status_code, answer.json()["detail"], _inside()) == (408, TOO_SLOW, 0)


@pytest.mark.parametrize("is_person", [False, True], ids=["the bot", "a person"])
async def test_what_is_left_to_do_after_an_answer_holds_no_place(is_person):
    """Once it is saved, the bot is told of a picture, and Discord can take seconds."""
    places, heard = [], [{"type": "http.request", "body": HEAD}]

    async def route(scope, receive, send):
        await receive()
        places.append((limit.files.total(), limit.files_of.total()))
        await send({"type": "http.response.start", "status": 200, "headers": []})
        places.append((limit.files.total(), limit.files_of.total()))

    async def receive():
        return heard.pop(0)

    async def send(message):
        places.append(message["type"])
    limit, sends = middleware.BodyLimit(route), _by(7) if is_person else {"X-Bot-Key": get_settings().bot_api_key}
    await limit({
        "type": "http", "method": "POST", "path": "/bot/orders/WOW-1/progress/picture", "app": app, "client": ("203.0.113.9", 1),
        "headers": [(name.lower().encode(), value.encode()) for name, value in {**FORM, **sends}.items()],
    }, receive, send)

    assert places == [(1, int(is_person)), "http.response.start", (0, 0)] and not limit.files and not limit.files_of


async def test_an_answer_can_take_longer_than_what_was_sent(client, monkeypatch):
    """The time is for what arrives. Once all of it is here, whoever waits for the answer waits as long as it takes."""
    monkeypatch.setattr(middleware, "BODY_SECONDS", 0.1)
    said, heard = [], [{"type": "http.request", "body": b"{}", "more_body": True}, {"type": "http.request", "body": b""}, {"type": "http.disconnect"}]

    async def slow(scope, receive, send):
        said.extend([await receive(), await receive()])
        await asyncio.sleep(0.2)
        said.append(await receive())

    async def receive():
        return heard.pop(0)

    await middleware.BodyLimit(slow)({"type": "http", "method": "POST", "path": "/", "headers": [], "app": app}, receive, None)

    assert [one["type"] for one in said] == ["http.request", "http.request", "http.disconnect"]


def test_a_slow_phone_has_time_for_a_picture_of_ten_mb():
    """Where there is no 4G a phone sends some 0.4 Mbit/s, so a picture of 10 MB takes three minutes and a half. What somebody writes has the
    time that its limit needs at a quarter of that. Caddy waits as long as the API: with less it would cut what the API still takes, and a
    socket that says nothing for longer is of nobody."""
    megabits = 0.4
    assert MAX_FILE_BODY * 8 / (megabits * 1_000_000) < FILE_SECONDS <= 5 * 60
    assert MAX_BODY * 8 / (megabits / 4 * 1_000_000) < BODY_SECONDS <= 30

    proxy = (Path(__file__).resolve().parents[2] / "proxy" / "Caddyfile").read_text(encoding="utf-8")
    assert re.findall(r"read_body (\d+)m", proxy) == [str(FILE_SECONDS // 60)]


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
    (marketing.FlashSaleCreate, "service_ids", ["a" * 36] * 300),
    (marketing.FlashSaleUpdate, "service_ids", ["a" * 36] * 300),
    (GameCreate, "categories", ["a" * 11_000]), (GameCreate, "regions", ["e" * 50] * 300),
    (GameUpdate, "categories", ["a" * 11_000]), (GameUpdate, "regions", ["e" * 50] * 300),
], ids=lambda value: value if isinstance(value, str) else getattr(value, "__name__", ""))
def test_the_other_columns_that_somebody_fills_have_a_limit_too(model, field, value):
    with pytest.raises(ValidationError) as refused:
        model(**{field: value})

    assert "too large" in next(one["msg"] for one in refused.value.errors() if one["loc"] == (field,))
