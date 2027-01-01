"""A push only goes to the push service of a browser, and to a few browsers of each person: the last ones.

The library that sends it is the real one: only the network is not.
"""

from __future__ import annotations

import base64
import uuid
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import func, select

from app.config import get_settings
from app.models.notification import PushSubscription
from app.routers.push import MOST_BROWSERS
from app.services import push_service

pytestmark = pytest.mark.asyncio(loop_scope="session")

CHROME = "https://fcm.googleapis.com/fcm/send/abc:APA91b-x_y"
FIREFOX = "https://updates.push.services.mozilla.com/wpush/v2/gAAAA"
EDGE = "https://wns2-par02p.notify.windows.com/w/?token=BQYAAAD%2Bx"
SAFARI = "https://web.push.apple.com/QGuQyavXutnMH"


def _encoded(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()


def _a_key() -> ec.EllipticCurvePrivateKey:
    return ec.generate_private_key(ec.SECP256R1())


KEYS = {
    "p256dh_key": _encoded(_a_key().public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint,
    )),
    "auth_key": _encoded(b"0123456789abcdef"),
}


async def _subscribe(client, endpoint):
    return await client.post("/push/subscribe", json={"endpoint": endpoint, **KEYS})


@pytest.mark.parametrize("key, said", [("a-public-key", "a-public-key"), ("", None)])
async def test_an_installation_without_keys_says_so_and_it_is_no_failure(key, said, client, monkeypatch):
    """Every page of somebody signed in asks for it, and an error would count for the alarms."""
    monkeypatch.setattr(get_settings(), "vapid_public_key", key)

    answer = await client.get("/push/vapid-public-key")

    assert (answer.status_code, answer.json()) == (200, {"publicKey": said})


@pytest.mark.parametrize("endpoint", [
    CHROME, FIREFOX, EDGE, SAFARI, "https://fcm.googleapis.com/wp/abc", "https://jmt17.google.com/fcm/send/abc",
    "https://android.googleapis.com/gcm/send/abc", "https://fcm.googleapis.com:443/fcm/send/abc",
])
async def test_the_browsers_can_subscribe(endpoint, customer_client):
    saved = await _subscribe(customer_client, endpoint)

    assert (saved.status_code, saved.json().get("endpoint")) == (200, endpoint)


@pytest.mark.parametrize("endpoint", [
    "", "fcm.googleapis.com/fcm/send/abc", "http://fcm.googleapis.com/fcm/send/abc", "file:///etc/passwd",
    "http://169.254.169.254/latest/meta-data", "https://localhost/x", "https://db:5432/", "https://10.0.0.1/x",
    "https://push.test/abc", "https://fcm.googleapis.com.evil.test/x", "https://evilfcm.googleapis.com/x",
    "https://evil.test/fcm.googleapis.com", "https://notify.windows.com.evil.test/x", "https://evilnotify.windows.com/x",
    # What a browser never sends, and one library reads as one host and another library as another.
    "https://evil.test\\@fcm.googleapis.com/x", "https://user:pass@fcm.googleapis.com/x", "https://fcm.googleapis.com@evil.test/x",
    "https://evil.test#@fcm.googleapis.com/x", "https://evil.test?.push.apple.com/x", "https://fcm.googleapis.com:8443/x",
    "https://fcm.googleapis.com\\.evil.test/x", " https://fcm.googleapis.com/x", "https://fcm.googleapis.com/x\nHost: evil.test",
    "https://evil.test/.push.apple.com/x", "https://.push.apple.com/x", "https://fcm.googleapis.com",
], ids=ascii)
async def test_nothing_else_can(endpoint, customer_client, db_session):
    refused = await _subscribe(customer_client, endpoint)

    assert refused.status_code == 422, refused.text
    assert "push service" in refused.json()["detail"][0]["msg"]
    assert await db_session.scalar(select(func.count()).select_from(PushSubscription)) == 0


async def test_an_address_is_of_the_browser_that_has_its_keys(customer_client, booster_client, customer_user, booster_user, db_session):
    """Two people can use one browser, which sends the same keys. With others it is another one, and whoever had it keeps their notices."""
    async def whose() -> tuple:
        row = await db_session.scalar(select(PushSubscription).where(PushSubscription.endpoint == CHROME).execution_options(populate_existing=True))
        return row.user_id, row.auth_key, row.p256dh_key
    theirs = {"p256dh_key": _encoded(b"another key"), "auth_key": _encoded(b"another secret")}
    assert (await _subscribe(customer_client, CHROME)).status_code == 200

    for keys in (theirs, {**KEYS, "auth_key": theirs["auth_key"]}, {**KEYS, "p256dh_key": theirs["p256dh_key"]}):
        refused = await booster_client.post("/push/subscribe", json={"endpoint": CHROME, **keys})
        assert (refused.status_code, refused.json()["detail"]) == (409, "The notices of this address are of somebody else")
        assert await whose() == (customer_user.id, KEYS["auth_key"], KEYS["p256dh_key"])

    assert (await _subscribe(booster_client, CHROME)).status_code == 200
    assert await whose() == (booster_user.id, KEYS["auth_key"], KEYS["p256dh_key"])
    # Their own browser can have new ones
    assert (await booster_client.post("/push/subscribe", json={"endpoint": CHROME, **theirs})).status_code == 200
    assert await whose() == (booster_user.id, theirs["auth_key"], theirs["p256dh_key"])


@pytest.fixture
def network(monkeypatch):
    """What each address answers. Keeps the ones that were asked."""
    asked, answers = [], {}

    def send(self, request, **kwargs):
        asked.append(request.url)
        response = requests.Response()
        response.request, response.url, response.connection = request, request.url, self
        response.status_code, headers = answers.get(request.url, (201, {}))
        response.headers = requests.structures.CaseInsensitiveDict(headers)
        response.raw = SimpleNamespace(_original_response=None)
        response._content = b""
        return response

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)
    monkeypatch.setattr(push_service, "VAPID_PRIVATE_KEY", _encoded(_a_key().private_numbers().private_value.to_bytes(32, "big")))
    monkeypatch.setattr(push_service, "VAPID_PUBLIC_KEY", "public")
    return asked, answers


@pytest.fixture
def saved(db_session, customer_user):
    """Subscriptions as they are in the database, whatever they say."""
    async def add(*endpoints):
        db_session.add_all([PushSubscription(
            id=uuid.uuid4(), user_id=customer_user.id, endpoint=endpoint, **KEYS,
        ) for endpoint in endpoints])
        await db_session.commit()
    return add


async def _left(db_session) -> set[str]:
    return set(await db_session.scalars(select(PushSubscription.endpoint)))


async def test_a_push_is_sent_to_each_browser(network, saved, db_session, customer_user):
    asked, _ = network
    await saved(CHROME, EDGE)

    result = await push_service.send_push_notification(db_session, customer_user.id, "Title", "Body")

    assert (result["sent"], result["failed"]) == (2, 0)
    assert set(asked) == {CHROME, EDGE} == await _left(db_session)


async def test_one_saved_before_the_rule_is_deleted_and_nobody_asks_it(network, saved, db_session, customer_user):
    asked, _ = network
    await saved("http://169.254.169.254/latest/meta-data", CHROME, "https://evil.test\\@fcm.googleapis.com/x")

    result = await push_service.send_push_notification(db_session, customer_user.id, "Title", "Body")

    assert asked == [CHROME]
    assert (result["sent"], await _left(db_session)) == (1, {CHROME})


@pytest.mark.parametrize("code, kept", [(404, False), (410, False), (429, True), (500, True)])
async def test_a_subscription_that_ended_is_deleted(code, kept, network, saved, db_session, customer_user):
    _, answers = network
    answers[FIREFOX] = code, {}
    await saved(FIREFOX, CHROME)

    result = await push_service.send_push_notification(db_session, customer_user.id, "Title", "Body")

    assert (result["sent"], result["failed"]) == (1, 1)
    assert await _left(db_session) == ({FIREFOX, CHROME} if kept else {CHROME})


@pytest.mark.parametrize("code", [301, 302, 303, 307, 308])
async def test_a_push_does_not_follow_a_redirect(code, network, saved, db_session, customer_user):
    asked, answers = network
    answers[CHROME] = code, {"Location": "http://169.254.169.254/latest/meta-data"}
    await saved(CHROME)

    result = await push_service.send_push_notification(db_session, customer_user.id, "Title", "Body")

    assert asked == [CHROME]
    assert (result["sent"], result["failed"]) == (0, 1)


# --------------------------------------------------------------------------------------------- how many of each person


@pytest.fixture
def of_before(db_session):
    """Browsers that somebody has had for days, the first one the oldest."""
    async def add(user, *endpoints):
        db_session.add_all([PushSubscription(
            id=uuid.uuid4(), user_id=user.id, endpoint=endpoint, created_at=datetime(2026, 1, 1) + timedelta(days=day), **KEYS,
        ) for day, endpoint in enumerate(endpoints)])
        await db_session.commit()
    return add


async def test_a_new_browser_takes_the_place_of_the_oldest_one(of_before, customer_client, customer_user, booster_user, db_session):
    theirs = [f"{CHROME}{n}" for n in range(MOST_BROWSERS)]
    await of_before(customer_user, *theirs)
    await of_before(booster_user, FIREFOX)

    assert (await _subscribe(customer_client, EDGE)).status_code == 200

    assert MOST_BROWSERS == 10
    assert await _left(db_session) == {*theirs[1:], EDGE, FIREFOX}


async def test_the_browser_that_says_it_again_stays(of_before, customer_client, customer_user, db_session):
    """Also if it is the oldest one: it is here now."""
    theirs = [f"{CHROME}{n}" for n in range(MOST_BROWSERS + 2)]
    await of_before(customer_user, *theirs)

    assert (await _subscribe(customer_client, theirs[0])).status_code == 200

    assert await _left(db_session) == {theirs[0], *theirs[3:]}
