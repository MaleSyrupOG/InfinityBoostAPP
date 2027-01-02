"""One form to be a booster, an advertiser or both, on the web and in Discord.

Covers:
- What both ask is asked once and is in each application. Each one reaches the staff, and is answered on its own
- Both are saved or none is: if one cannot be sent, the reason says which, and that nothing was sent
- How each one is: it can be sent, it waits, it was refused, or they have the role. The same on both sides, and only for them
- Two that are sent at the same moment are one, and two that are answered at the same moment give the two roles
- What the form does not take says which question it is
- The staff knows who asked for both, and opens one application from the other
- What was answered with the questions of before is still there to read
"""

from __future__ import annotations

import asyncio
import inspect
import re
import uuid
from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, event, select, text

from app.models.advertiser_application import AdvertiserApplication
from app.models.booster_application import BoosterApplication
from app.models.user import User
from app.routers import advertiser_applications, booster_applications
from app.schemas import application as form_rules
from app.schemas.application import AdvertiserPart, ApplicationForm, BoosterPart
from app.services import applications
from tests.test_application_reviews import COMMON, PARTS, asks
from tests.test_friend_reward import account, web  # noqa: F401  fixtures
from tests.test_payment_deadline import _migration_sql
from tests.test_same_words import REPOSITORY

pytestmark = pytest.mark.asyncio(loop_scope="session")

MODELS = {"booster": BoosterApplication, "advertiser": AdvertiserApplication}
OTHER = {"booster": "advertiser", "advertiser": "booster"}
BOTH = ("booster", "advertiser")
NOTICES = {"booster": "new-application", "advertiser": "new-advertiser-application"}
OPEN = {"state": "open", "applied_at": None, "answered_at": None}
SIDES = pytest.mark.parametrize("side", ["web", "Discord"])
KINDS = pytest.mark.parametrize("kind", BOTH)


@pytest.fixture
def told(monkeypatch):
    """What the bot is told of the applications of the web."""
    messages = []

    async def tell_bot(what, body, **_):
        messages.append((what, body))
    monkeypatch.setattr(applications, "tell_bot", tell_bot)
    return messages


@pytest.fixture
def apply(web, bot_client):  # noqa: F811
    """Somebody sends the form, on one of the two sides."""
    async def send(side: str, who: User, *kinds: str, **changes):
        body = asks(*kinds, **changes)
        if side == "web":
            return await web(who, "POST", "/applications", json=body)
        return await bot_client.post("/bot/applications", json={**body, "discord_id": who.discord_id, "discord_username": who.discord_username})
    return send


@pytest.fixture
def states(web, bot_client):  # noqa: F811
    async def ask(side: str, who: User) -> dict:
        answer = await (web(who, "GET", "/applications/mine") if side == "web" else bot_client.get(f"/bot/applications/of/{who.discord_id}"))
        assert answer.status_code == 200, answer.text
        return answer.json()
    return ask


async def _saved(db_session, who: User) -> dict[str, list]:
    return {
        kind: list(await db_session.scalars(select(model).where(model.discord_id == who.discord_id).order_by(model.created_at)))
        for kind, model in MODELS.items()
    }


async def _answer(admin_client, kind: str, one, approved: bool) -> None:
    done = await admin_client.patch(f"/admin/{kind}-applications/{one.id}/review", json={"approved": approved})
    assert done.status_code == 200, done.text


# ------------------------------------------------------------------------------------------------------- what is sent


@SIDES
@pytest.mark.parametrize("kinds", [("booster",), ("advertiser",), BOTH], ids=["booster", "advertiser", "both"])
async def test_each_application_has_what_was_asked_once_and_its_part(kinds, side, apply, account, told, db_session):  # noqa: F811
    ana = await account("Ana")

    sent = await apply(side, ana, *kinds)

    assert sent.status_code == 200, sent.text
    saved = await _saved(db_session, ana)
    assert {kind: len(rows) for kind, rows in saved.items()} == {kind: int(kind in kinds) for kind in MODELS}
    for kind in kinds:
        one = saved[kind][0]
        wrote = {**COMMON, **PARTS[kind]}
        assert {name: getattr(one, name) for name in wrote} == wrote
        assert (one.discord_username, one.status, one.reviewed_by) == ("Ana", "pending", None)
    # The staff reads each one as it was sent: the web tells the bot, and the command shows what it gets back
    shown = {what: body for what, body in told} if side == "web" else {NOTICES[kind]: one for kind, one in sent.json().items() if one}
    assert {what: body["application_id"] for what, body in shown.items()} == {NOTICES[kind]: str(saved[kind][0].id) for kind in kinds}
    for kind in kinds:
        body = shown[NOTICES[kind]]
        assert {name: body[name] for name in {**COMMON, **PARTS[kind]}} == {**COMMON, **PARTS[kind]}
        assert (body["discord_id"], body["discord_username"], body["created_at"]) == (ana.discord_id, "Ana", saved[kind][0].created_at.isoformat())
    assert side == "web" or told == []


@SIDES
async def test_a_form_for_nothing_is_refused(side, apply, account, db_session):  # noqa: F811
    ana = await account("Ana")

    refused = await apply(side, ana)

    assert refused.status_code == 422
    assert refused.json()["detail"][0]["msg"] == "Value error, Say if you want to be a booster, an advertiser or both"
    assert await _saved(db_session, ana) == {"booster": [], "advertiser": []}


@SIDES
@KINDS
@pytest.mark.parametrize("why", ["waiting", "role"])
async def test_both_are_saved_or_none_is(why, kind, side, apply, account, told, db_session):  # noqa: F811
    """`kind` is the one that cannot be sent."""
    ana = await account("Ana", **({"roles": ["customer", kind]} if why == "role" else {}))
    if why == "waiting":
        assert (await apply(side, ana, kind)).status_code == 200
    told.clear()
    before = {name: len(rows) for name, rows in (await _saved(db_session, ana)).items()}

    refused = await apply(side, ana, *BOTH)

    a = {"booster": "a booster", "advertiser": "an advertiser"}
    reason = f"Your {kind} application waits for an answer already" if why == "waiting" else f"You are {a[kind]} already"
    assert (refused.status_code, refused.json()["detail"]) == (
        400, f"{reason}. Nothing was sent: you can still apply only as {a[OTHER[kind]]}",
    )
    assert {name: len(rows) for name, rows in (await _saved(db_session, ana)).items()} == before and told == []

    assert (await apply(side, ana, OTHER[kind])).status_code == 200  # the other alone, because they say so


@SIDES
async def test_with_none_of_the_two_to_send_it_says_both(side, apply, account):  # noqa: F811
    ana = await account("Ana", roles=["customer", "booster"])
    assert (await apply(side, ana, "advertiser")).status_code == 200

    refused = await apply(side, ana, *BOTH)

    assert refused.json()["detail"] == "You are a booster already. Your advertiser application waits for an answer already"


@KINDS
async def test_the_first_one_is_not_saved_if_the_database_refuses_the_second(kind, account, session_factory):  # noqa: F811
    """In a session of its own, because it is the one that is undone."""
    form = ApplicationForm.model_validate(asks(*BOTH))
    who = {"discord_id": "900000000000100066", "discord_username": "Ana"}

    def refuse(*_):
        raise RuntimeError("no")
    event.listen(MODELS[kind], "before_insert", refuse)
    try:
        async with session_factory() as session:
            with pytest.raises(RuntimeError):
                await applications.apply(session, **who, form=form)
    finally:
        event.remove(MODELS[kind], "before_insert", refuse)

    async with session_factory() as session:
        for model in MODELS.values():
            assert await session.scalar(select(model.id).where(model.discord_id == who["discord_id"])) is None


async def test_two_that_are_sent_at_the_same_moment_are_one(session_factory):
    """From the web and from Discord, or with two presses: both looked before the other one was saved."""
    form, who = ApplicationForm.model_validate(asks(*BOTH)), {"discord_id": "900000000000100067", "discord_username": "Ana"}

    async def send():
        async with session_factory() as session:
            return await applications.apply(session, **who, form=form)
    try:
        answers = await asyncio.gather(*(send() for _ in range(4)), return_exceptions=True)

        assert sorted(type(one) is dict for one in answers) == [False, False, False, True], answers
        assert all(isinstance(one, HTTPException) and one.status_code == 400 for one in answers if type(one) is not dict)
        async with session_factory() as session:
            for model in MODELS.values():
                assert len(list(await session.scalars(select(model).where(model.discord_id == who["discord_id"])))) == 1
    finally:
        async with session_factory() as session:
            for model in MODELS.values():
                await session.execute(delete(model).where(model.discord_id == who["discord_id"]))
            await session.commit()


@pytest.fixture
async def saved_for_all(session_factory):
    """Who applies, for every connection, with an account or without one. What they leave is deleted after."""
    who = {"discord_id": "900000000000100069", "discord_username": "Ana"}

    async def save(has_account: bool = True) -> dict:
        if has_account:
            async with session_factory() as session:
                session.add(User(**who, roles=["customer"]))
                await session.commit()
        return who
    yield save
    async with session_factory() as session:
        for model in (*MODELS.values(), User):
            await session.execute(delete(model).where(model.discord_id == who["discord_id"]))
        await session.commit()


@SIDES
@pytest.mark.parametrize("has_account", [True, False], ids=["with an account", "without one"])
async def test_two_that_are_answered_at_the_same_moment_give_the_two_roles(has_account, side, saved_for_all, session_factory, admin_user, monkeypatch):
    """The two of one form reach the staff together, in two channels, and two admins can say yes at once."""
    async def tell_bot(*_, **__):
        return None
    routes = {"booster": booster_applications, "advertiser": advertiser_applications}
    for one in routes.values():
        monkeypatch.setattr(one, "tell_bot", tell_bot)
    who = await saved_for_all(has_account)
    async with session_factory() as session:
        sent = await applications.apply(session, **who, form=ApplicationForm.model_validate(asks(*BOTH)))

    async def say_yes(kind: str) -> None:
        yes = {"booster": booster_applications.BoosterApplicationReview, "advertiser": advertiser_applications.AdvertiserApplicationReview}[kind](approved=True)
        async with session_factory() as session:
            if side == "web":
                await routes[kind].review_application(sent[kind].id, yes, admin_user, session)
            else:
                await routes[kind].review_bot_application(sent[kind].id, yes, admin_user.discord_id, session, True)
    await asyncio.gather(*map(say_yes, BOTH))

    async with session_factory() as session:
        given = await session.scalar(select(User).where(User.discord_id == who["discord_id"]))
        assert sorted(given.roles) == ["advertiser", "booster", "customer"]
        assert {one["state"] for one in (await applications.states_of(session, who["discord_id"])).values()} == {"has_role"}


async def test_what_changed_while_it_was_being_sent_counts(saved_for_all, session_factory):
    """The web reads the account when the form comes, and the staff can say yes before it is saved."""
    who, form = await saved_for_all(), ApplicationForm.model_validate(asks("booster"))
    async with session_factory() as session, session_factory() as of_the_staff:
        as_it_was = await session.scalar(select(User).where(User.discord_id == who["discord_id"]))
        (await of_the_staff.scalar(select(User).where(User.discord_id == who["discord_id"]))).roles = ["customer", "booster"]
        await of_the_staff.commit()
        assert as_it_was.roles == ["customer"]

        with pytest.raises(HTTPException) as refused:
            await applications.apply(session, **who, form=form)
        assert refused.value.detail == "You are a booster already"


@SIDES
async def test_a_suspended_account_does_not_apply_on_any_side(side, apply, account, db_session):  # noqa: F811
    ana = await account("Ana", is_banned=True)

    refused = await apply(side, ana, *BOTH)

    assert (refused.status_code, refused.json()["detail"]) == (403, "Your account has been suspended")
    assert await _saved(db_session, ana) == {"booster": [], "advertiser": []}


@SIDES
@pytest.mark.parametrize("changes, where, reason", [
    ({"character_name": "  "}, "character_name", "Main Character is required"),
    ({"character_realm": ""}, "character_realm", "Realm is required"),
    ({"region": ""}, "region", "Region must be EU, US, KR, or TW"),
    ({"experience_description": "x" * 19 + " " * 9}, "experience_description", "Experience takes 20 characters or more"),
    ({"experience_description": "x" * 1001}, "experience_description", "Experience takes 1,000 characters at most"),
    ({"hours_per_week": 0}, "hours_per_week", "Hours a Week is a number from 1 to 168"),
    ({"hours_per_week": 169}, "hours_per_week", "Hours a Week is a number from 1 to 168"),
    ({"booster": {"specialties": []}}, "specialties", "Specialties is required"),
    ({"booster": {"specialties": ["raid", "fishing"]}}, "specialties", "Invalid specialty: fishing"),
    ({"booster": {"raiderio_url": "https://evil.test/raider.io"}}, "raiderio_url", "URL domain must be one of: raider.io"),
    ({"booster": {"warcraftlogs_url": "https://raider.io/x"}}, "warcraftlogs_url", "URL domain must be one of: warcraftlogs.com"),
    ({"advertiser": {"languages": ["  "]}}, "languages", "Languages is required"),
    ({"advertiser": {"languages": ["English", "x" * 193]}}, "languages", "Languages takes 200 characters at most"),
    ({"advertiser": {"why_join": "Gold"}}, "why_join", "Why You Want to Join takes 20 characters or more"),
    ({"advertiser": {"previous_communities": "x" * 301}}, "previous_communities", "Communities takes 300 characters at most"),
], ids=lambda value: value if isinstance(value, str) and " " not in value else "")
async def test_what_the_form_does_not_take_says_which_question_it_is(changes, where, reason, side, apply, account, db_session):  # noqa: F811
    """With one wrong answer in the part of one, none of the two is saved."""
    ana = await account("Ana")
    common = {name: value for name, value in changes.items() if name not in BOTH}
    parts = {kind: {**PARTS[kind], **changes.get(kind, {})} for kind in BOTH}

    refused = await apply(side, ana, *BOTH, **common, **parts)

    assert refused.status_code == 422, refused.text
    (wrong,) = refused.json()["detail"]
    assert (wrong["loc"][-1], wrong["msg"]) == (where, f"Value error, {reason}")
    assert await _saved(db_session, ana) == {"booster": [], "advertiser": []}


def test_the_two_save_what_both_ask_in_the_same_way():
    """The rules of the form look at one of the two tables (test_saved_values.py)."""
    for name in COMMON:
        one, other = (model.__table__.columns[name] for model in MODELS.values())
        assert (repr(one.type), one.nullable) == (repr(other.type), other.nullable), name


def test_the_refusals_call_each_question_as_the_form_does():
    page = (REPOSITORY / "frontend" / "src" / "utils" / "applications.ts").read_text(encoding="utf-8")
    form = {**ApplicationForm.model_fields, **BoosterPart.model_fields, **AdvertiserPart.model_fields}
    named = {name: label for name, label in re.findall(r"^  (\w+): '([^']+)',$", page, re.M) if name in form and name not in BOTH}

    assert named.keys() == form.keys() - set(BOTH)  # the form asks for everything, and for nothing else
    said = inspect.getsource(form_rules)
    for name in ("character_name", "character_realm", "experience_description", "hours_per_week", "specialties", "languages", "previous_communities", "why_join"):
        assert f'"{named[name]}' in said, name
    assert re.findall(r"^export const (?:SHORTEST|LONGEST) = (\d+)$", page, re.M) == [str(form_rules.SHORTEST), str(form_rules.LONGEST)]


@SIDES
async def test_a_link_can_be_without_https_and_nothing_is_cut(side, apply, account, db_session):  # noqa: F811
    """As it is copied from the browser. And an apostrophe is saved with more characters than it has."""
    ana, wrote = await account("Ana"), "I've led raids & keys. It's what I'm good at. " * 21
    assert len(wrote.strip()) < 1000 < len(wrote.replace("'", "&#x27;"))
    # As many as the box takes, however long each one is
    languages = [*"English Spanish French German Italian Portuguese Polish Czech Dutch Swedish Danish".split(), "Gaeilge (it's Irish, and I'm learning it since May)"]
    assert len(languages) == 12 and len(",".join(languages)) < 200

    sent = await apply(side, ana, *BOTH, experience_description=wrote, booster={
        "specialties": ["raid"], "raiderio_url": " raider.io/characters/eu/illidan/Thrall ", "warcraftlogs_url": "",
    }, advertiser={**PARTS["advertiser"], "languages": languages})

    assert sent.status_code == 200, sent.text
    saved = await _saved(db_session, ana)
    assert (saved["booster"][0].raiderio_url, saved["booster"][0].warcraftlogs_url) == ("https://raider.io/characters/eu/illidan/Thrall", None)
    assert {rows[0].experience_description for rows in saved.values()} == {wrote.strip()}
    assert saved["advertiser"][0].languages == languages


# ----------------------------------------------------------------------------------------------------- how each one is


@SIDES
@KINDS
async def test_how_an_application_is_on_both_sides(kind, side, apply, states, account, admin_client, db_session):  # noqa: F811
    ana, other = await account("Ana"), OTHER[kind]
    assert await states(side, ana) == {"booster": OPEN, "advertiser": OPEN}

    await apply(side, ana, kind)
    (first,) = (await _saved(db_session, ana))[kind]
    sent_at = first.created_at.isoformat()
    assert await states(side, ana) == {kind: {"state": "waiting", "applied_at": sent_at, "answered_at": None}, other: OPEN}

    await _answer(admin_client, kind, first, False)
    said = (await states(side, ana))[kind]
    assert (said["state"], said["applied_at"], bool(said["answered_at"])) == ("refused", sent_at, True)

    # They can ask again at once
    assert (await apply(side, ana, kind)).status_code == 200
    assert (await states(side, ana))[kind]["state"] == "waiting"
    second = (await _saved(db_session, ana))[kind][-1]
    await _answer(admin_client, kind, second, True)
    assert await states(side, ana) == {kind: {"state": "has_role", "applied_at": None, "answered_at": None}, other: OPEN}

    # Whoever lost the role can ask for it again
    ana.roles = ["customer"]
    await db_session.commit()
    assert (await states(side, ana))[kind] == OPEN
    assert (await apply(side, ana, kind)).status_code == 200


@SIDES
@KINDS
async def test_one_that_waits_counts_before_a_newer_one_that_was_refused(kind, side, apply, states, account, db_session):  # noqa: F811
    """There can be two of before, when nothing stopped a second one, and the staff can have answered only the last one."""
    ana = await account("Ana")
    await apply(side, ana, kind)
    (waits,) = (await _saved(db_session, ana))[kind]
    db_session.add(MODELS[kind](
        discord_id=ana.discord_id, discord_username="Ana", **COMMON, **PARTS[kind], status=applications.STATUSES[kind].REJECTED,
        created_at=waits.created_at + timedelta(hours=1),
    ))
    await db_session.commit()

    assert (await states(side, ana))[kind] == {"state": "waiting", "applied_at": waits.created_at.isoformat(), "answered_at": None}
    assert (await apply(side, ana, kind)).status_code == 400


@KINDS
async def test_whoever_got_the_role_by_hand_has_it(kind, states, account, apply):  # noqa: F811
    """There is no application, or it still waits: the role is what counts."""
    ana = await account("Ana")
    await apply("web", ana, OTHER[kind])
    ana.roles = ["customer", kind, OTHER[kind]]

    for side in ("web", "Discord"):
        assert {name: one["state"] for name, one in (await states(side, ana)).items()} == {"booster": "has_role", "advertiser": "has_role"}


async def test_in_discord_somebody_can_apply_without_an_account(bot_client, client):
    who = {"discord_id": "900000000000100068", "discord_username": "Nobody yet"}
    path = f"/bot/applications/of/{who['discord_id']}"
    assert (await bot_client.get(path)).json() == {"booster": OPEN, "advertiser": OPEN}

    assert (await bot_client.post("/bot/applications", json={**asks(*BOTH), **who})).status_code == 200

    assert {one["state"] for one in (await bot_client.get(path)).json().values()} == {"waiting"}
    assert (await client.get(path)).status_code == 401 and (await client.get("/applications/mine")).status_code == 401  # only the bot, and only their own


async def test_each_one_is_answered_on_its_own(apply, states, account, admin_client, db_session):  # noqa: F811
    ana = await account("Ana")
    await apply("web", ana, *BOTH)
    saved = await _saved(db_session, ana)

    await _answer(admin_client, "booster", saved["booster"][0], True)

    assert {kind: one["state"] for kind, one in (await states("web", ana)).items()} == {"booster": "has_role", "advertiser": "waiting"}
    await db_session.refresh(ana)
    assert ana.roles == ["customer", "booster"]
    await _answer(admin_client, "advertiser", saved["advertiser"][0], False)
    assert {kind: one["state"] for kind, one in (await states("web", ana)).items()} == {"booster": "has_role", "advertiser": "refused"}


# ----------------------------------------------------------------------------------------------- what the staff reads


async def test_the_staff_knows_who_asked_for_both(apply, account, admin_client, bot_client, db_session):  # noqa: F811
    ana, bea = await account("Ana"), await account("Bea")
    await apply("web", ana, *BOTH)
    await apply("Discord", bea, "booster")
    saved, of_bea = await _saved(db_session, ana), await _saved(db_session, bea)

    def other(kind: str, status: str) -> dict:
        return {"id": str(saved[kind][-1].id), "status": status}

    async def read(kind: str, **asked) -> dict:
        listed = (await admin_client.get(f"/admin/{kind}-applications", params=asked)).json()
        in_discord = (await bot_client.get("/bot/applications", params=asked)).json()[f"{kind}s"]["applications"]
        assert in_discord == listed[:10]
        for one in listed:
            assert (await admin_client.get(f"/admin/{kind}-applications/{one['id']}")).json() == one
        return {one["id"]: one["other"] for one in listed}

    of_the_boosters = await read("booster")
    assert of_the_boosters[str(saved["booster"][0].id)] == other("advertiser", "pending")
    assert of_the_boosters[str(of_bea["booster"][0].id)] is None
    assert (await read("advertiser"))[str(saved["advertiser"][0].id)] == other("booster", "pending")

    # The last one of the other kind, and how it is, also when the filter leaves it out
    await _answer(admin_client, "advertiser", saved["advertiser"][0], False)
    await apply("web", ana, "advertiser")
    saved = await _saved(db_session, ana)
    await _answer(admin_client, "advertiser", saved["advertiser"][-1], True)
    assert (await read("booster", status="pending"))[str(saved["booster"][0].id)] == other("advertiser", "approved")
    assert (await read("advertiser", status="rejected"))[str(saved["advertiser"][0].id)] == other("booster", "pending")


# ------------------------------------------------------------------------------------------ the questions of before


async def test_what_was_answered_before_is_still_there(db_session):
    """The advertisers chose their experience and their hours in a list, and the boosters how they wanted to be paid, which nothing read. It is in
    words now, after what they wrote, and nobody chose a number that they did not say."""
    revision = "087_one_application_form"
    for statement in _migration_sql(revision, "DOWNGRADE"):
        await db_session.execute(text(statement))
    at, who = datetime(2026, 1, 1), "discord_id, discord_username, character_name, character_realm, region, created_at, updated_at"
    said = "'9', 'Ana', 'Thrall', 'Illidan', 'EU', :at, :at"
    ids = {}
    for level, hours in (("none", "5-10"), ("some", "10-20"), ("experienced", "20-30"), ("veteran", "30+")):
        ids[level] = uuid.uuid4()
        await db_session.execute(text(
            f"INSERT INTO advertiser_applications (id, {who}, experience_level, availability, languages, why_join, status) "
            f"VALUES (:id, {said}, :level, :hours, '[]', 'To sell', 'pending')"
        ), {"id": ids[level], "at": at, "level": level, "hours": hours})
    for paid in ("TRADE", "MAIL", "AUCTION"):
        ids[paid] = uuid.uuid4()
        await db_session.execute(text(
            f"INSERT INTO booster_applications (id, {who}, experience_description, specialties, hours_per_week, payment_preference, status) "
            f"VALUES (:id, {said}, 'Ten years', '[]', 10, :paid, 'PENDING')"
        ), {"id": ids[paid], "at": at, "paid": paid})

    for statement in _migration_sql(revision, "UPGRADE"):
        await db_session.execute(text(statement))

    async def read(model, name):
        return (await db_session.execute(select(model.experience_description, model.hours_per_week).where(model.id == ids[name]))).one()
    assert [tuple(await read(AdvertiserApplication, level)) for level in ("none", "some", "experienced", "veteran")] == [
        ("No prior experience. 5-10 hours a week", 5), ("Some experience (1-6 months). 10-20 hours a week", 10),
        ("Experienced (6+ months). 20-30 hours a week", 20), ("Veteran (2+ years). 30+ hours a week", 30),
    ]
    assert [tuple(await read(BoosterApplication, paid)) for paid in ("TRADE", "MAIL", "AUCTION")] == [
        ("Ten years", 10), ("Ten years\n\nPreferred payout: In-game Mail", 10), ("Ten years\n\nPreferred payout: Auction House", 10),
    ]
    assert await db_session.scalar(text("SELECT count(*) FROM pg_type WHERE typname = 'paymentpreference'")) == 0

    # Going back, what was chosen in a list is chosen again. A text that is in none is kept, also if it begins as one of them
    free = {"free": ("Ten years of selling raids", 12), "begins as one": ("No prior experience. But I sold a lot of raids in my guild", 40)}
    for name, (wrote, hours) in free.items():
        ids[name] = uuid.uuid4()
        await db_session.execute(text(
            f"INSERT INTO advertiser_applications (id, {who}, experience_description, hours_per_week, languages, why_join, status) "
            f"VALUES (:id, {said}, :wrote, :hours, '[]', 'To sell', 'pending')"
        ), {"id": ids[name], "at": at, "wrote": wrote, "hours": hours})
    for statement in _migration_sql(revision, "DOWNGRADE"):
        await db_session.execute(text(statement))
    rows = {row.id: tuple(row[1:]) for row in await db_session.execute(text("SELECT id, experience_level, availability, why_join FROM advertiser_applications"))}
    assert {name: rows[ids[name]] for name in ("none", "some", "experienced", "veteran", *free)} == {
        "none": ("none", "5-10", "To sell"), "some": ("some", "10-20", "To sell"), "experienced": ("experienced", "20-30", "To sell"),
        "veteran": ("veteran", "30+", "To sell"), "free": ("some", "10-20", f"To sell\n\nExperience: {free['free'][0]}"),
        "begins as one": ("some", "30+", f"To sell\n\nExperience: {free['begins as one'][0]}"),
    }
    for statement in _migration_sql(revision, "UPGRADE"):
        await db_session.execute(text(statement))
