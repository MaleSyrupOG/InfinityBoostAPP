"""The pictures of the progress of an order: who opens them, where they appear and what Discord has to show.

Covers:
- An uploaded file that is not for everybody opens with a link signed by the API, and with nothing else
- Who gets the link of a screenshot, and of the evidence of a dispute
- What can be uploaded, from the web and with /booster progress, and that Discord cannot stop it
- Whoever has the order open hears of a new picture, and of one that was deleted
- What the bot is asked to show and to delete, once
"""

from __future__ import annotations

import asyncio
import io
import logging
import re
import uuid
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from fastapi import BackgroundTasks, UploadFile
from sqlalchemy import func, select

from app.config import get_settings
from app.models.customer import OrderProgress
from app.models.customer_experience import OrderScreenshot
from app.routers.customer_experience import upload_order_screenshot
from app.services import private_files, screenshots
from tests.conftest import make_token
from tests.test_bundle_orders import told  # noqa: F401
from tests.test_disputes import VALID_PNG
from tests.test_roll_expiry import _now
from tests.test_team_invitations import (  # noqa: F401  most of them are fixtures
    _ok, _refusal, as_user, build, fresh_places, invite, invited, pages, person,
)
from tests.test_team_recovery import apart, take_out, team  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="session")

VALID_PDF = b"%PDF-1.4\n%%EOF\n"
MB = 1024 * 1024


def _png(size: int = 0) -> dict:
    return {"file": ("boss.png", VALID_PNG + b"\0" * max(0, size - len(VALID_PNG)), "image/png")}


@pytest.fixture
def upload(as_user):  # noqa: F811
    async def send(order, user, files=None, caption=None, status=200):
        return await _ok(as_user(user).post(
            f"/orders/{order.id}/screenshots", files=files or _png(), data={"caption": caption} if caption else None,
        ), status)
    return send


@pytest.fixture
def listed(as_user):  # noqa: F811
    async def read(order, user) -> list[dict]:
        return await _ok(as_user(user).get(f"/orders/{order.id}/screenshots"))
    return read


async def _count(session, order_id) -> int:
    return await session.scalar(select(func.count(OrderScreenshot.id)).where(OrderScreenshot.order_id == order_id))


async def _saved(db_session, order) -> int:
    return await _count(db_session, order.id)


# ------------------------------------------------------------------------------------------- who opens a file


@pytest.mark.parametrize("who, sees", [
    ("the customer", True), ("the leader", True), ("a member", True), ("the advertiser", True), ("an admin", True),
    ("an admin of something else", False), ("whoever was taken out", False), ("somebody invited", False),
    ("another booster", False), ("another advertiser", False),
])
async def test_who_sees_a_screenshot(
    who, sees, team, invited, take_out, upload, client, as_user, person, db_session,  # noqa: F811
    booster_user, customer_user, admin_user, advertiser_user,
):
    order, healer, mdps = await team(playing=False)
    order.advertiser_id = advertiser_user.id
    await db_session.commit()
    await _ok(take_out("web", order, healer))
    guest = await person("Guest")
    await invited(order, guest)
    await upload(order, booster_user, caption="First boss")
    user = {
        "the customer": customer_user, "the leader": booster_user, "a member": mdps, "the advertiser": advertiser_user,
        "an admin": admin_user, "whoever was taken out": healer, "somebody invited": guest,
    }.get(who) or await person("Other", *{
        "an admin of something else": ["admin"], "another advertiser": ["advertiser"],
    }.get(who, ["booster"]), admin_permissions=["MANAGE_CATALOG"])

    answer = await as_user(user).get(f"/orders/{order.id}/screenshots")

    assert answer.status_code == (200 if sees else 403), answer.text
    if sees:
        (picture,) = answer.json()
        assert (picture["caption"], picture["booster_name"]) == ("First boss", booster_user.discord_username)
        file = await client.get(picture["image_url"])  # without a session, as an <img> asks for it
        assert (file.status_code, file.content, file.headers["content-type"]) == (200, VALID_PNG, "image/png")
        assert "no-store" in file.headers["cache-control"]
        assert file.headers["cross-origin-resource-policy"] == "cross-origin"  # the web is on another address


@pytest.fixture
def private_link(team, upload, dispute_with, booster_user, customer_user):  # noqa: F811
    """A link that works, of each kind of file."""
    async def make(kind: str) -> str:
        order, *_ = await team()
        if kind == "screenshot":
            return (await upload(order, booster_user))["image_url"]
        return (await dispute_with(order, _png()))["evidence"][0]["file_url"]
    return make


@pytest.fixture
def dispute_with(customer_client):
    """A dispute as its page shows it, with these files as evidence."""
    async def make(order, *files) -> dict:
        opened = await _ok(customer_client.post("/operations/disputes", json={
            "order_id": str(order.id), "category": "behavior", "subject": "One of them", "description": "Was rude to me",
        }))
        path = f"/operations/disputes/{opened['id']}"
        for file in files:
            added = await _ok(customer_client.post(f"{path}/evidence", files=file))
            assert (await customer_client.get(added["file_url"], headers={"Authorization": ""})).status_code == 200
        return await _ok(customer_client.get(path))
    return make


@pytest.mark.parametrize("kind", ["screenshot", "evidence"])
async def test_nothing_but_its_link_opens_a_file(kind, private_link, client, admin_client):
    link = await private_link(kind)
    path, _, query = link.partition("?")
    expires, signature = re.fullmatch(r"expires=(\d+)&signature=([0-9a-f]{64})", query).groups()
    another = str(Path(path).with_name(f"{uuid.uuid4()}.png")).replace("\\", "/")

    assert (await client.get(link)).status_code == 200
    for wrong in (
        path, f"{path}?expires={expires}", f"{path}?expires={expires}&signature=", f"{path}?signature={signature}",
        f"{path}?expires={int(expires) + 300}&signature={signature}", f"{path}?expires=soon&signature={signature}",
        f"{path}?expires={expires}&signature={signature[:-1]}{'0' if signature[-1] != '0' else '1'}",
        f"{path}?expires={expires}&signature=clé", f"{another}?{query}",
    ):
        for asks in (client, admin_client):  # an open session is not enough either
            refused = await asks.get(wrong)
            assert refused.status_code == 403, wrong
            assert "no-store" in refused.headers["cache-control"]


async def test_the_link_of_a_file_is_not_the_link_of_another_kind(private_link, client):
    path, _, query = (await private_link("screenshot")).partition("?")

    assert (await client.get(f"{path.replace('screenshots', 'disputes')}?{query}")).status_code == 403


async def test_a_link_ends_soon_and_the_page_gets_another(
    team, upload, listed, client, booster_user, customer_user, monkeypatch,  # noqa: F811
):
    """Whoever leaves the order loses what they had open. Until then the same picture keeps its address."""
    order, *_ = await team()
    await upload(order, booster_user)
    now = 1_800_000_000
    monkeypatch.setattr(private_files.time, "time", lambda: now)
    (first,) = await listed(order, customer_user)
    now += 60
    assert (await listed(order, customer_user))[0]["image_url"] == first["image_url"]

    now += 4 * 60
    assert (await client.get(first["image_url"])).status_code == 200  # five minutes, at least
    now += 5 * 60
    assert (await client.get(first["image_url"])).status_code == 403  # and ten at most
    (again,) = await listed(order, customer_user)
    assert again["image_url"] != first["image_url"]
    assert (await client.get(again["image_url"])).status_code == 200


async def test_a_file_that_is_gone_is_not_found(team, upload, client, booster_user):  # noqa: F811
    order, *_ = await team()
    link = (await upload(order, booster_user))["image_url"]
    (screenshots.UPLOAD_DIR / Path(link.partition("?")[0]).name).unlink()

    assert (await client.get(link)).status_code == 404


async def test_the_evidence_opens_for_who_reads_the_dispute(
    team, dispute_with, as_user, client, person, booster_user, admin_user,  # noqa: F811
):
    order, healer, mdps = await team()
    page = await dispute_with(order, _png(), {"file": ("log.pdf", VALID_PDF, "application/pdf")})
    path = f"/operations/disputes/{page['id']}"

    for user in (booster_user, healer, mdps, admin_user):
        evidence = (await _ok(as_user(user).get(path)))["evidence"]
        files = [await client.get(one["file_url"]) for one in evidence]
        assert [(file.content, file.headers["content-type"]) for file in files] == [
            (VALID_PNG, "image/png"), (VALID_PDF, "application/pdf"),
        ]
    assert (await as_user(await person("Stranger")).get(path)).status_code == 403


async def test_the_signature_reaches_no_log(private_link):
    link = await private_link("screenshot")
    signature = link.rpartition("=")[2]
    out = io.StringIO()
    handler = logging.StreamHandler(out)
    server, root = logging.getLogger("uvicorn.access"), logging.getLogger()
    server.addHandler(handler)
    kept = root.handlers[:]
    level = server.level, root.level
    try:
        from app.logging_config import setup_logging

        setup_logging()
        root.handlers[0].setStream(out)
        server.setLevel(logging.INFO)
        # As uvicorn does it, and as anybody who logs an address would.
        server.info('%s - "%s %s HTTP/%s" %d', "10.0.0.1:1234", "GET", link, "1.1", 200)
        logging.getLogger("app.anything").warning("Could not read %s", link)
        logging.getLogger("app.anything").warning(f"Could not read {link}")
    finally:
        server.removeHandler(handler)
        root.handlers[:] = kept
        server.level, root.level = level

    assert signature not in out.getvalue()
    assert out.getvalue().count(link.partition("?")[0]) >= 3 and "10.0.0.1:1234" in out.getvalue()


# ----------------------------------------------------------------------------------------- what can be uploaded


@pytest.mark.parametrize("files, status, reason", [
    (_png(6 * MB), 200, None),
    (_png(10 * MB), 200, None),
    (_png(10 * MB + 1), 413, "Image exceeds maximum allowed size of 10 MB"),
    ({"file": ("boss.png", b"not a picture", "image/png")}, 400, "Invalid image format"),
    ({"file": ("boss.png", VALID_PDF, "image/png")}, 400, "Invalid image format"),
], ids=["6 MB", "10 MB", "more than 10 MB", "a text", "a PDF"])
@pytest.mark.parametrize("side", ["web", "discord"])
async def test_what_a_picture_can_be(
    side, files, status, reason, team, as_user, bot_client, db_session, booster_user,  # noqa: F811
):
    order, *_ = await team()

    if side == "web":
        answer = await as_user(booster_user).post(f"/orders/{order.id}/screenshots", files=files)
    else:
        answer = await bot_client.post(f"/bot/orders/{order.order_number}/progress/picture", files=files, data={
            "booster_discord_id": booster_user.discord_id, "message": "Half way",
        })

    assert answer.status_code == status, answer.text
    assert reason is None or _refusal(answer) == (status, reason)
    assert await _saved(db_session, order) == (1 if status == 200 else 0)
    # A refused picture leaves nothing of the update behind: whoever sent it does it again.
    updates = await db_session.scalar(select(func.count(OrderProgress.id)).where(OrderProgress.order_id == order.id))
    assert updates == (1 if (side, status) == ("discord", 200) else 0)


async def test_an_order_has_twenty_at_most(team, upload, as_user, bot_client, db_session, booster_user):  # noqa: F811
    order, *_ = await team()
    db_session.add_all([
        OrderScreenshot(order_id=order.id, booster_id=booster_user.id, image_url=f"/uploads/screenshots/{number}.png")
        for number in range(19)
    ])
    await db_session.commit()
    await upload(order, booster_user)

    web = await as_user(booster_user).post(f"/orders/{order.id}/screenshots", files=_png())
    discord = await bot_client.post(f"/bot/orders/{order.order_number}/progress/picture", files=_png(), data={
        "booster_discord_id": booster_user.discord_id, "message": "One more",
    })

    assert _refusal(web) == _refusal(discord) == (400, "Maximum 20 screenshots per order")
    assert await _saved(db_session, order) == 20


@pytest.mark.parametrize("who, status", [
    ("the leader", 200), ("a member", 200), ("an admin", 200), ("an admin of something else", 403),
    ("whoever was taken out", 403), ("the customer", 403), ("another booster", 403), ("a suspended booster", 403),
])
async def test_who_adds_a_picture_from_discord(
    who, status, team, take_out, bot_client, db_session, person, booster_user, customer_user, admin_user,  # noqa: F811
):
    order, healer, mdps = await team()
    if who == "whoever was taken out":
        await _ok(take_out("web", order, healer))
    if who == "a suspended booster":
        mdps.is_banned = True
        await db_session.commit()
    user = {
        "the leader": booster_user, "a member": mdps, "an admin": admin_user, "whoever was taken out": healer,
        "the customer": customer_user, "a suspended booster": mdps,
    }.get(who) or await person(
        "Other", "admin" if "admin" in who else "booster", admin_permissions=["MANAGE_CATALOG"],
    )

    answer = await bot_client.post(f"/bot/orders/{order.order_number}/progress/picture", files=_png(), data={
        "booster_discord_id": user.discord_id, "message": "Half way", "progress_percent": "50",
    })

    assert answer.status_code == status, answer.text
    assert await _saved(db_session, order) == (1 if status == 200 else 0)


async def test_a_picture_from_discord_is_on_the_web(
    team, bot_client, client, listed, db_session, booster_user, customer_user,  # noqa: F811
):
    order, *_ = await team()
    message = "Half way. " * 30  # an update is longer than a caption

    await _ok(bot_client.post(f"/bot/orders/{order.order_number}/progress/picture", files=_png(), data={
        "booster_discord_id": booster_user.discord_id, "message": message, "progress_percent": "50",
    }))

    (picture,) = await listed(order, customer_user)
    assert message.startswith(picture["caption"]) and 200 < len(picture["caption"]) <= 255
    assert picture["booster_name"] == booster_user.discord_username
    assert (await client.get(picture["image_url"])).content == VALID_PNG
    update = await db_session.scalar(select(OrderProgress).where(OrderProgress.order_id == order.id))
    assert (update.message, update.progress_percent) == (message, 50)


async def test_only_the_bot_sends_pictures_from_discord(team, client, admin_client, booster_user):  # noqa: F811
    order, *_ = await team()
    asked = [
        ("POST", f"/bot/orders/{order.order_number}/progress/picture"), ("GET", "/bot/screenshots"),
        ("POST", f"/bot/screenshots/{uuid.uuid4()}/message"), ("DELETE", f"/bot/screenshots/{uuid.uuid4()}/message"),
    ]
    for method, path in asked:
        for asks in (client, admin_client):
            assert (await asks.request(method, path)).status_code in (401, 422), path


async def test_the_upload_does_not_wait_for_discord(team, told, db_session, booster_user):  # noqa: F811
    order, *_ = await team()
    after_the_answer = BackgroundTasks()

    answer = await upload_order_screenshot(
        order.id, after_the_answer, UploadFile(io.BytesIO(VALID_PNG), filename="boss.png"), None, booster_user, db_session,
    )

    assert answer.image_url and _notices(told) == []
    await after_the_answer()
    assert _notices(told) == ["screenshot-uploaded"]


async def test_the_upload_does_not_fail_with_discord(team, upload, listed, booster_user, monkeypatch):  # noqa: F811
    order, *_ = await team()
    asked = []

    async def off(_transport, request):
        asked.append(request.url.path)
        raise httpx.ConnectError("The bot is off")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", off)
    monkeypatch.setattr(get_settings(), "bot_webhook_url", "http://bot.test")

    await upload(order, booster_user)

    assert asked == ["/webhook/screenshot-uploaded"]
    assert len(await listed(order, booster_user)) == 1


# --------------------------------------------------------------------------------------------- live, and deleted


async def test_who_has_the_order_open_hears_of_every_picture(
    team, upload, client, pages, person, db_session, booster_user, customer_user, admin_user, advertiser_user,  # noqa: F811
):
    order, healer, mdps = await team()
    order.advertiser_id = advertiser_user.id
    await db_session.commit()
    stranger = await person("Stranger")
    open_pages = [await pages(user) for user in (customer_user, booster_user, healer, mdps, advertiser_user, admin_user)]
    not_theirs = await pages(stranger)
    notice = {"type": "screenshots_update", "data": {"order_id": str(order.id)}}

    picture = await upload(order, mdps)
    for page in open_pages:
        assert [message for message in page.sent if message["type"] == "screenshots_update"] == [notice]
    await _ok(_delete(client, order, picture, mdps))

    for page in open_pages:
        assert [message for message in page.sent if message["type"] == "screenshots_update"] == [notice] * 2
    assert notice not in not_theirs.sent


def _delete(client, order, picture, user):
    return client.delete(
        f"/orders/{order.id}/screenshots/{picture['id']}",
        headers={"Authorization": "Bearer " + make_token(user.discord_id)},
    )


async def test_an_admin_of_something_else_changes_no_picture(team, upload, client, person, db_session, booster_user):  # noqa: F811
    """They cannot see the pictures of an order. Their own ones are still theirs, from when they were in it."""
    order, *_ = await team()
    of_the_order = await upload(order, booster_user)
    other = await person("Other", "admin", admin_permissions=["MANAGE_CATALOG"])

    await upload(order, other, status=403)
    assert (await _delete(client, order, of_the_order, other)).status_code == 403
    assert await _saved(db_session, order) == 1

    picture = await db_session.get(OrderScreenshot, uuid.UUID(of_the_order["id"]))
    assert not screenshots.may_delete(picture, other)
    picture.booster_id = other.id
    assert screenshots.may_delete(picture, other)


async def test_who_deletes_a_picture(team, upload, listed, client, booster_user, customer_user, admin_user):  # noqa: F811
    order, healer, mdps = await team()
    first, second = await upload(order, mdps), await upload(order, mdps)

    for user in (booster_user, healer, customer_user):
        assert not any(picture["can_delete"] for picture in await listed(order, user))
        assert (await _delete(client, order, first, user)).status_code == 403
    for user, picture in ((mdps, first), (admin_user, second)):
        assert all(one["can_delete"] for one in await listed(order, user))
        await _ok(_delete(client, order, picture, user))
        assert (await client.get(picture["image_url"])).status_code == 404  # its file goes too

    assert await listed(order, customer_user) == []


async def test_the_list_of_orders_says_how_many_there_are(
    team, upload, client, as_user, bot_client, booster_user, customer_user,  # noqa: F811
):
    order, *_ = await team()
    kept, deleted = await upload(order, booster_user), await upload(order, booster_user)
    await _ok(bot_client.post(f"/bot/screenshots/{deleted['id']}/message", json={"channel_id": "7", "message_id": "8"}))
    await _ok(_delete(client, order, deleted, booster_user))

    mine = (await _ok(as_user(customer_user).get("/orders/?my_orders=true")))["orders"]

    assert next(one for one in mine if one["id"] == str(order.id))["screenshot_count"] == 1


# --------------------------------------------------------------------------------------------- what Discord shows


def _notices(told) -> list[str]:  # noqa: F811
    return [path for path, _ in told if path.startswith("screenshot")]


@pytest.fixture
def for_discord(bot_client):
    async def read() -> tuple[list[dict], list[dict]]:
        waiting = await _ok(bot_client.get("/bot/screenshots"))
        return waiting["new"], waiting["deleted"]
    return read


async def test_the_bot_shows_a_picture_once_and_deletes_it_with_the_one_of_the_web(
    team, upload, for_discord, bot_client, client, listed, told, db_session, booster_user, customer_user,  # noqa: F811
):
    order, *_ = await team()
    order.discord_channel_id = "900000000000000123"
    await db_session.commit()
    picture = await upload(order, booster_user, caption="Last boss")
    message = f"/bot/screenshots/{picture['id']}/message"

    (new,), deleted = await for_discord()
    assert (await client.get(new.pop("image_url"))).content == VALID_PNG
    assert new == {
        "id": picture["id"], "order_number": order.order_number, "caption": "Last boss",
        "booster_name": booster_user.discord_username, "customer_discord_id": customer_user.discord_id,
        "discord_channel_id": "900000000000000123", "order_created_at": order.created_at.isoformat(),
    }
    assert deleted == []

    await _ok(bot_client.post(message, json={"channel_id": "900000000000000123", "message_id": "900000000000000456"}))
    assert await for_discord() == ([], [])

    await _ok(_delete(client, order, picture, booster_user))
    assert await listed(order, customer_user) == []
    where = {"id": picture["id"], "channel_id": "900000000000000123", "message_id": "900000000000000456"}
    assert await for_discord() == ([], [where])  # also if the bot was off

    await _ok(bot_client.delete(message))
    assert await for_discord() == ([], [])
    assert await _saved(db_session, order) == 0
    assert _notices(told) == ["screenshot-uploaded", "screenshot-deleted"]


async def test_a_picture_deleted_while_the_bot_sent_it(
    team, upload, for_discord, bot_client, client, db_session, booster_user,  # noqa: F811
):
    """The bot hears that it is not there any more, and deletes the message that it has just sent."""
    order, *_ = await team()
    picture = await upload(order, booster_user)

    await _ok(_delete(client, order, picture, booster_user))
    told = await bot_client.post(f"/bot/screenshots/{picture['id']}/message", json={"channel_id": "7", "message_id": "8"})

    assert _refusal(told) == (404, "Screenshot not found")
    assert await for_discord() == ([], []) and await _saved(db_session, order) == 0


async def test_a_picture_that_nobody_can_be_shown_is_not_asked_for_again(
    team, upload, for_discord, bot_client, client, told, db_session, booster_user,  # noqa: F811
):
    order, *_ = await team()
    picture = await upload(order, booster_user)

    await _ok(bot_client.post(f"/bot/screenshots/{picture['id']}/message", json={"channel_id": None, "message_id": None}))
    assert await for_discord() == ([], [])

    await _ok(_delete(client, order, picture, booster_user))  # there is no message to delete
    assert await for_discord() == ([], []) and await _saved(db_session, order) == 0
    assert _notices(told) == ["screenshot-uploaded"]


async def test_the_old_pictures_are_not_sent_to_discord(team, for_discord, db_session, booster_user):  # noqa: F811
    """Those of before Discord showed them, and those of a day in which the bot was off."""
    order, *_ = await team()
    db_session.add_all([
        OrderScreenshot(order_id=order.id, booster_id=booster_user.id, image_url="/uploads/screenshots/a.png"),
        OrderScreenshot(
            order_id=order.id, booster_id=booster_user.id, image_url="/uploads/screenshots/b.png", discord_due=True,
            created_at=_now() - timedelta(days=1, minutes=1),
        ),
    ])
    await db_session.commit()

    assert await for_discord() == ([], [])


# ------------------------------------------------------------------- two at once, with their own connections


async def test_two_at_once_are_not_both_the_last_one(apart, session_factory, monkeypatch):  # noqa: F811
    order_id, people, web = apart
    count = screenshots.count_screenshots

    async def slowly(*args):
        """Time enough for the other one to count too, if nothing stops it."""
        counted = await count(*args)
        await asyncio.sleep(0.3)
        return counted
    monkeypatch.setattr(screenshots, "count_screenshots", slowly)
    async with session_factory() as session:
        session.add_all([
            OrderScreenshot(order_id=order_id, booster_id=people[0].id, image_url=f"/uploads/screenshots/{number}.png")
            for number in range(19)
        ])
        await session.commit()

    answers = await asyncio.gather(*(web.post(
        f"/orders/{order_id}/screenshots", files=_png(),
        headers={"Authorization": "Bearer " + make_token(user.discord_id)},
    ) for user in people))

    assert sorted(answer.status_code for answer in answers) == [200, 400]
    async with session_factory() as session:
        assert await _count(session, order_id) == 20


async def test_a_picture_deleted_while_the_bot_says_where_it_is(apart, session_factory):  # noqa: F811
    """Whoever comes first, the bot hears that it has to delete its message."""
    order_id, people, web = apart
    bot = {"X-Bot-Key": get_settings().bot_api_key}
    session_of = {"Authorization": "Bearer " + make_token(people[0].discord_id)}
    for _ in range(5):
        picture = await _ok(web.post(f"/orders/{order_id}/screenshots", files=_png(), headers=session_of))
        path = f"/bot/screenshots/{picture['id']}/message"

        deleted, said = await asyncio.gather(
            web.delete(f"/orders/{order_id}/screenshots/{picture['id']}", headers=session_of),
            web.post(path, json={"channel_id": "7", "message_id": "8"}, headers=bot),
        )

        assert deleted.status_code == 200 and said.status_code in (200, 404)
        waiting = (await _ok(web.get("/bot/screenshots", headers=bot)))["deleted"]
        assert [one["id"] for one in waiting] == ([picture["id"]] if said.status_code == 200 else [])
        await _ok(web.delete(path, headers=bot))
    async with session_factory() as session:
        assert await _count(session, order_id) == 0
