"""An application to be a booster or an advertiser is answered once: on the web or with the buttons of Discord."""

from __future__ import annotations

import asyncio
import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select

from app.models.advertiser_application import AdvertiserApplication
from app.models.booster_application import BoosterApplication
from app.models.user import User
from app.permissions import ALL_PERMISSIONS
from app.routers import advertiser_applications, booster_applications
from app.services import applications
from app.websocket import manager
from tests.test_friend_reward import account, web  # noqa: F401  fixtures
from tests.test_team_invitations import as_user, pages, person  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

WHO = {"discord_id": "900000000000100077", "discord_username": "Applicant"}
COMMON = {
    "character_name": "Thrall", "character_realm": "Illidan", "region": "EU", "experience_description": "Ten years of keys and raids", "hours_per_week": 10,
}
PARTS = {
    "booster": {"specialties": ["raid"], "raiderio_url": None, "warcraftlogs_url": None},
    "advertiser": {"languages": ["English"], "previous_communities": None, "why_join": "I know a lot of people who buy"},
}


def asks(*kinds: str, **changes) -> dict:
    """What the form sends to apply for these, on the web and in Discord."""
    return {**COMMON, **{kind: PARTS[kind] for kind in kinds}, **changes}


@pytest.fixture(params=["booster", "advertiser"])
async def application(request, session_factory):
    """Saved for every connection, so it is deleted after. With the routes that answer it."""
    if request.param == "booster":
        routes, review = booster_applications, booster_applications.BoosterApplicationReview
        saved = BoosterApplication(id=uuid.uuid4(), **WHO, **COMMON, **PARTS["booster"])
    else:
        routes, review = advertiser_applications, advertiser_applications.AdvertiserApplicationReview
        saved = AdvertiserApplication(id=uuid.uuid4(), **WHO, **COMMON, **PARTS["advertiser"])
    model, app_id = type(saved), saved.id
    async with session_factory() as session:
        session.add(saved)
        await session.commit()
    try:
        yield model, app_id, routes, review
    finally:
        async with session_factory() as session:
            await session.execute(delete(model).where(model.id == app_id))
            await session.commit()


@pytest.mark.parametrize("where", ["web", "Discord"])
async def test_a_second_answer_waits_for_the_first_one_and_is_refused(where, application, session_factory, admin_user):
    """Two admins at once, one in each place: both were saved, and the applicant heard yes and no."""
    model, app_id, routes, review = application
    approved = (advertiser_applications.AdvertiserApplicationStatus if model is AdvertiserApplication
                else booster_applications.BoosterApplicationStatus).APPROVED
    async with session_factory() as first, session_factory() as second:
        held = await first.scalar(select(model).where(model.id == app_id).with_for_update())
        held.status = approved
        await first.flush()

        no = review(approved=False)
        answer = asyncio.create_task(
            routes.review_application(app_id, no, admin_user, second) if where == "web"
            else routes.review_bot_application(app_id, no, admin_user.discord_id, second, True)
        )
        done, _ = await asyncio.wait({answer}, timeout=1)
        assert not done
        await first.commit()

        with pytest.raises(HTTPException) as refused:
            await asyncio.wait_for(answer, timeout=10)
        assert refused.value.detail == "Application has already been reviewed"
        await second.rollback()
        assert await first.scalar(select(model.status).where(model.id == app_id)) == approved


@pytest.fixture(params=PARTS)
def kind(request):
    return request.param


@pytest.fixture
def applied(kind, bot_client):
    """An application that waits for its answer, and what the buttons of Discord do with it."""
    async def send(name: str) -> str:
        sent = await bot_client.post("/bot/applications", json={**asks(kind), **WHO, "discord_id": name})
        assert sent.status_code == 200, sent.text
        return sent.json()[kind]["application_id"]
    return send


async def test_the_staff_reads_in_discord_all_that_the_applicant_wrote(kind, web, account, monkeypatch):  # noqa: F811
    """Without why they want to join, or what they have done, the message of the web was not enough to answer it."""
    applicant = await account("Applicant")
    common = {**COMMON, "character_realm": "Mal'Ganis", "experience_description": "I've led raids & keys, all <10 deaths"}
    part = {
        **PARTS[kind],
        **({"raiderio_url": "https://raider.io/characters/eu/malganis/Thrall?a=1&b=2"} if kind == "booster"
           else {"previous_communities": "Gallywix & Dawn", "languages": ["English", "Gaeilge (it's Irish)"],
                 "why_join": "I'm the one who sells & I don't want to stop"}),
    }
    wrote = {"discord_id": applicant.discord_id, "discord_username": "Applicant", **common, **part}
    told = []

    async def tell_bot(what, body, **_):
        told.append((what, body))
    monkeypatch.setattr(applications, "tell_bot", tell_bot)

    sent = await web(applicant, "POST", "/applications", json={**common, kind: part})

    assert sent.status_code == 200, sent.text
    made = sent.json()[kind]
    (what, body), = told
    assert what == ("new-application" if kind == "booster" else "new-advertiser-application")
    assert body["application_id"] == made["id"] and {key: body[key] for key in wrote} == wrote
    assert body["created_at"] == made["created_at"]  # it can be shown much later


async def test_the_bot_reads_the_ones_that_have_no_message(
    kind, applied, client, web, account, bot_client, admin_client, monkeypatch,  # noqa: F811
):
    """Discord was out when they came, and the staff would only have them in the panel. The oldest one first."""
    told = []

    async def tell_bot(what, body, **_):
        told.append(body)
    monkeypatch.setattr(applications, "tell_bot", tell_bot)
    path = f"/bot/{kind}-applications"
    lost = await web(await account("Applicant"), "POST", "/applications", json=asks(kind, character_realm="Mal'Ganis"))
    lost_id = lost.json()[kind]["id"]
    shown, answered, waits = [await applied(f"90000000000010008{number}") for number in (1, 2, 3)]
    assert (await bot_client.patch(f"{path}/{shown}/message", json={"discord_message_id": "5001"})).status_code == 200
    assert (await admin_client.patch(f"/admin/{kind}-applications/{answered}/review", json={"approved": False})).status_code == 200

    waiting = await bot_client.get(f"{path}/waiting")

    assert waiting.status_code == 200, waiting.text
    ours = [one for one in waiting.json() if one["application_id"] in (lost_id, shown, answered, waits)]
    assert [one["application_id"] for one in ours] == [lost_id, waits]
    assert ours[0] == told[0] and ours[0]["character_realm"] == "Mal'Ganis"  # what the notice said
    assert (await client.get(f"{path}/waiting")).status_code == 401  # only the bot


async def test_a_message_that_comes_after_the_answer_is_not_kept(kind, applied, bot_client, admin_client):
    """Somebody answered it on the web while the bot was writing it: the bot takes it back."""
    app_id = await applied("900000000000100084")
    await admin_client.patch(f"/admin/{kind}-applications/{app_id}/review", json={"approved": False})

    refused = await bot_client.patch(f"/bot/{kind}-applications/{app_id}/message", json={"discord_message_id": "5001"})

    assert (refused.status_code, refused.json()["detail"]) == (409, "Application has already been reviewed")
    seen = await admin_client.get(f"/admin/{kind}-applications/{app_id}")
    assert seen.json()["discord_message_id"] is None


NO_PERMISSION = "Your admin account has no permission to manage recruitment. The owner of the website can give it to you in Users"
NOT_AN_ADMIN = (
    "Only an admin with permission to manage recruitment can do this. The role is given in the Discord server, and the permission in Users, on the website"
)


@pytest.mark.parametrize("roles, values, reason", [
    (["admin"], {"admin_permissions": ALL_PERMISSIONS}, None),
    (["admin"], {"admin_permissions": ["MANAGE_RECRUITMENT"]}, None),
    (["admin"], {"admin_permissions": ["MANAGE_ORDERS"]}, NO_PERMISSION),
    (["admin"], {"admin_permissions": None}, NO_PERMISSION),
    (["booster"], {"admin_permissions": ["MANAGE_RECRUITMENT"]}, NOT_AN_ADMIN),
    (["admin"], {"admin_permissions": ALL_PERMISSIONS, "is_banned": True}, "Your account has been suspended"),
], ids=["all of them", "recruitment", "only orders", "none", "not an admin", "suspended"])
async def test_the_buttons_need_the_permission_of_the_web(
    roles, values, reason, kind, applied, person, bot_client, as_user, db_session,  # noqa: F811
):
    who = await person("Boss", *roles, **values)
    here, there = await applied("900000000000100078"), await applied("900000000000100079")

    in_discord = await bot_client.patch(
        f"/bot/{kind}-applications/{here}/review", params={"admin_discord_id": who.discord_id}, json={"approved": True},
    )
    on_the_web = await as_user(who).patch(f"/admin/{kind}-applications/{there}/review", json={"approved": True})

    assert (in_discord.status_code, in_discord.json().get("detail")) == ((403, reason) if reason else (200, None))
    assert (on_the_web.status_code == 200) is (reason is None)
    model = BoosterApplication if kind == "booster" else AdvertiserApplication
    saved = await db_session.get(model, uuid.UUID(here), populate_existing=True)
    given = await db_session.scalar(select(User).where(User.discord_id == "900000000000100078"))
    if reason:
        assert (saved.status, saved.reviewed_by, given) == ("pending", None, None)
    else:
        assert (saved.status, saved.reviewed_by) == ("approved", who.id) and kind in given.roles


async def test_an_answer_needs_an_account_on_the_web(kind, applied, bot_client, client):
    """The role of Discord is not enough: nobody would know who answered."""
    path, answer = f"/bot/{kind}-applications/{await applied('900000000000100080')}/review", {"approved": True}

    refused = await bot_client.patch(path, params={"admin_discord_id": "900000000000999999"}, json=answer)

    assert refused.status_code == 403 and "has no profile on the website" in refused.json()["detail"]
    alone = await client.patch(path, headers={"X-Bot-Key": bot_client.headers["X-Bot-Key"]}, json=answer)
    assert alone.status_code == 422  # it has to say who answers


@pytest.mark.parametrize("where", ["web", "Discord"])
async def test_the_open_page_of_whoever_is_approved_hears_of_the_orders_at_once(where, kind, applied, admin_client, bot_client, admin_user, account, pages):  # noqa: F811
    who = await account("Applicant")
    page, path, answer = await pages(who), f"-applications/{await applied(who.discord_id)}/review", {"approved": True}
    await manager.notify_new_order({"id": "o-1"})
    assert page.sent == []

    done = await (admin_client.patch(f"/admin/{kind}{path}", json=answer) if where == "web"
                  else bot_client.patch(f"/bot/{kind}{path}", params={"admin_discord_id": admin_user.discord_id}, json=answer))
    await manager.notify_new_order({"id": "o-1"})

    assert done.status_code == 200, done.text
    assert page.sent == [{"type": "new_order", "data": {"id": "o-1"}}]


@pytest.mark.parametrize("where", ["web", "Discord"])
async def test_who_was_suspended_after_they_applied_is_not_approved(where, kind, applied, admin_client, bot_client, admin_user, account, db_session):  # noqa: F811
    """It would give them the role. The application waits, and it can still be rejected."""
    who = await account("Applicant")
    app_id = await applied(who.discord_id)
    who.is_banned = True
    await db_session.commit()

    async def answers(approved: bool):
        if where == "web":
            return await admin_client.patch(f"/admin/{kind}-applications/{app_id}/review", json={"approved": approved})
        return await bot_client.patch(
            f"/bot/{kind}-applications/{app_id}/review", params={"admin_discord_id": admin_user.discord_id}, json={"approved": approved})

    refused = await answers(True)

    assert (refused.status_code, refused.json()["detail"]) == (
        409, "Their account is suspended, so they cannot be approved. You can reject the application.")
    model = BoosterApplication if kind == "booster" else AdvertiserApplication
    saved = await db_session.get(model, uuid.UUID(app_id), populate_existing=True)
    await db_session.refresh(who)
    assert (saved.status, saved.reviewed_by, who.roles) == ("pending", None, ["customer"])

    assert (await answers(False)).status_code == 200
    await db_session.refresh(saved)
    assert saved.status == "rejected"


@pytest.mark.parametrize("approved", [True, False], ids=["approved", "rejected"])
async def test_the_panel_says_who_answered_and_when(approved, kind, applied, admin_client):
    app_id = await applied("900000000000100085")
    path = f"/admin/{kind}-applications"

    async def read() -> list[dict]:
        listed = next(one for one in (await admin_client.get(path)).json() if one["id"] == app_id)
        return [listed, (await admin_client.get(f"{path}/{app_id}")).json()]

    assert [(one["reviewed_by_name"], one["reviewed_at"]) for one in await read()] == [(None, None)] * 2
    assert (await admin_client.patch(f"{path}/{app_id}/review", json={"approved": approved, "admin_notes": "Seen"})).status_code == 200

    for one in await read():
        assert (one["reviewed_by_name"], one["admin_notes"], one["status"]) == ("TestAdmin", "Seen", "approved" if approved else "rejected")
        assert one["reviewed_at"]
    again = await admin_client.patch(f"{path}/{app_id}/review", json={"approved": not approved})
    assert again.status_code == 400  # so the panel offers no other answer
