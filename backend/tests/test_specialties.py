"""What a booster says that they boost: in Settings on the web, with /booster specialties in Discord, and what an admin corrects in Users.

Covers:
- Both sides save the same, and each one reads what the other said
- The profile, the account and the recommendation of a booster have it at once
- None of them is an answer too, and it is not the same as somebody who was never asked
- Only the words of the list, and only of who boosts
- An admin needs Manage Users, and what they change has its line in the Audit Log
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from sqlalchemy import select

from app.models.audit import AuditLog
from app.models.user import BOOSTER_SPECIALTIES, User, UserRole
from app.permissions import MANAGE_ORDERS
from app.services.booster_ranking import rank_boosters
from tests.test_friend_reward import account, web  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

SIDES = ("web", "discord")
REPOSITORY = Path(__file__).resolve().parents[2]  # in the container, the files that checks.yaml puts there


@pytest.fixture
async def zoe(account) -> User:  # noqa: F811
    """She boosts, and nobody has asked her what."""
    return await account("Zoë", role=UserRole.BOOSTER, roles=["customer", "booster"], is_available=True)


@pytest.fixture
def say(web, bot_client):  # noqa: F811
    async def by(side: str, who: User, *specialties: str):
        body = {"specialties": specialties}
        if side == "web":
            return await web(who, "PUT", "/booster/specialties", json=body)
        return await bot_client.put(f"/bot/boosters/{who.discord_id}/specialties", json=body)
    return by


@pytest.fixture
def said_in(web, bot_client, client):  # noqa: F811
    """What each place shows of somebody: their account, the command, and the profile that everybody can read."""
    async def look(who: User) -> tuple:
        account_, command, profile = (
            await web(who, "GET", "/auth/me"), await bot_client.get(f"/bot/boosters/{who.discord_id}/specialties"),
            await client.get(f"/customer/boosters/{who.id}"),
        )
        assert [one.status_code for one in (account_, command, profile)] == [200] * 3
        return account_.json()["said_specialties"], command.json()["specialties"], profile.json()["booster_specialties"]
    return look


async def _points(db_session, who: User, wanted: str) -> float:
    return next(one["points"]["specialty"] for one in await rank_boosters(db_session, {wanted}) if one["booster_id"] == str(who.id))


async def test_the_list_is_the_one_of_the_web():
    page = (REPOSITORY / "frontend" / "src" / "services" / "api" / "services.ts").read_text(encoding="utf-8")
    kinds = re.findall(r"^  (\w+): '", re.search(r"^export const CATEGORY_DISPLAY.*?^\}", page, re.S | re.M)[0], re.M)

    assert [one.lower() for one in kinds] == list(BOOSTER_SPECIALTIES) and len(kinds) == 5


@pytest.mark.parametrize("first, then", [SIDES, SIDES[::-1]])
async def test_both_sides_say_the_same(first, then, zoe, say, said_in, db_session):
    assert await said_in(zoe) == (None, None, [])  # nobody has asked them: their panel and the command do
    assert await _points(db_session, zoe, "raid") == 17.5

    answer = await say(first, zoe, "raid", "mythic_plus", "raid")

    assert (answer.status_code, answer.json()) == (200, {"specialties": ["mythic_plus", "raid"]})  # in the order of the list, once each
    assert await said_in(zoe) == (["mythic_plus", "raid"],) * 3
    assert [await _points(db_session, zoe, one) for one in ("raid", "pvp")] == [35, 0]

    assert (await say(then, zoe, "pvp")).json() == {"specialties": ["pvp"]}
    assert await said_in(zoe) == (["pvp"],) * 3


@pytest.mark.parametrize("side", SIDES)
async def test_none_of_them_is_an_answer(side, zoe, say, said_in, db_session):
    """They do not say it: nobody asks them again, and the recommendation does not take it as that they do nothing."""
    await say(side, zoe, "pvp")

    answer = await say(side, zoe)

    assert (answer.status_code, answer.json()) == (200, {"specialties": []})
    assert await said_in(zoe) == ([], [], [])
    assert await _points(db_session, zoe, "raid") == 17.5


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("words", [["cooking"], ["raid", "RAID"], ["gold"], ["raid"] * 6], ids=["no kind", "capitals", "no work", "too many"])
async def test_only_what_is_in_the_list_is_taken(side, words, zoe, say, said_in):
    await say(side, zoe, "pvp")

    assert (await say(side, zoe, *words)).status_code == 422
    assert await said_in(zoe) == (["pvp"],) * 3


@pytest.mark.parametrize("side", SIDES)
async def test_only_who_boosts_says_it(side, account, say, zoe, bot_client, db_session):  # noqa: F811
    customer = await account("Leo")
    refused = await say(side, customer, "raid")
    assert (refused.status_code, refused.json()["detail"]) == (403, "You are not a booster on the website. An admin gives you the role")

    zoe.is_banned = True
    await db_session.commit()
    refused = await say(side, zoe, "raid")
    assert (refused.status_code, refused.json()["detail"]) == (403, "Your account has been suspended")

    for one in (customer, zoe):
        await db_session.refresh(one)
        assert one.booster_specialties is None
        assert (await bot_client.get(f"/bot/boosters/{one.discord_id}/specialties")).status_code == 403


async def test_nobody_says_it_for_somebody_else(client, bot_client, zoe):
    body = {"json": {"specialties": ["raid"]}}
    assert (await client.put("/booster/specialties", **body)).status_code == 401
    for method, sent in (("GET", {}), ("PUT", body)):
        assert (await client.request(method, f"/bot/boosters/{zoe.discord_id}/specialties", **sent)).status_code == 401
        unknown = await bot_client.request(method, "/bot/boosters/900000000000999999/specialties", **sent)
        assert (unknown.status_code, "Sign in there once" in unknown.json()["detail"]) == (403, True)


# ------------------------------------------------------------------------------------------------ an admin corrects it


@pytest.fixture
def lines(db_session):
    async def read(who: User) -> list[tuple]:
        return [tuple(row) for row in await db_session.execute(
            select(AuditLog.action, AuditLog.user_name, AuditLog.resource_name, AuditLog.details)
            .where(AuditLog.resource_id == str(who.id)).order_by(AuditLog.created_at)
        )]
    return read


async def test_an_admin_corrects_it_and_it_is_written_down(zoe, say, said_in, lines, admin_client):
    await say("discord", zoe, "raid", "pvp")
    assert await lines(zoe) == []  # what they say of themselves is not of the admins

    async def correct(*specialties: str) -> list[str]:
        answer = await admin_client.patch(f"/admin/users/{zoe.id}", json={"specialties": specialties})
        assert answer.status_code == 200, answer.text
        return answer.json()["said_specialties"]

    assert await correct("raid") == ["raid"]
    assert await said_in(zoe) == (["raid"],) * 3
    line = ("booster_specialties_changed", "TestAdmin", "Zoë", {"before": ["Raids", "PvP"], "after": ["Raids"]})
    assert await lines(zoe) == [line]

    assert await correct("raid") == ["raid"]  # nothing changed
    assert await lines(zoe) == [line]

    assert await correct() == []
    assert (await lines(zoe))[1:] == [(*line[:3], {"before": ["Raids"], "after": []})]


async def test_an_admin_who_answers_for_somebody_who_was_never_asked_is_written_down(zoe, said_in, lines, admin_client):
    """None of them is an answer, and with it nobody asks them any more."""
    for _ in range(2):  # the second time nothing changes
        answer = await admin_client.patch(f"/admin/users/{zoe.id}", json={"specialties": []})
        assert (answer.status_code, answer.json()["said_specialties"]) == (200, [])

    assert await said_in(zoe) == ([], [], [])
    assert await lines(zoe) == [("booster_specialties_changed", "TestAdmin", "Zoë", {"before": None, "after": []})]


async def test_what_an_admin_does_not_send_stays(zoe, say, said_in, lines, admin_client):
    await say("web", zoe, "raid")

    assert (await admin_client.patch(f"/admin/users/{zoe.id}", json={"battle_tag": "Zoe#1234"})).status_code == 200
    assert (await admin_client.patch(f"/admin/users/{zoe.id}", json={"specialties": None})).status_code == 422
    assert (await admin_client.patch(f"/admin/users/{zoe.id}", json={"specialties": ["cooking"]})).status_code == 422

    assert await said_in(zoe) == (["raid"],) * 3 and await lines(zoe) == []


async def test_an_admin_says_it_only_of_who_boosts(account, admin_client, lines, db_session):  # noqa: F811
    leo = await account("Leo")
    refused = await admin_client.patch(f"/admin/users/{leo.id}", json={"specialties": ["raid"]})
    assert (refused.status_code, refused.json()["detail"]) == (400, "They are not a booster. Give them the Booster role first")
    await db_session.refresh(leo)
    assert leo.booster_specialties is None and await lines(leo) == []

    both = await admin_client.patch(f"/admin/users/{leo.id}", json={"roles": ["customer", "booster"], "specialties": ["raid"]})
    assert (both.status_code, both.json()["said_specialties"]) == (200, ["raid"])


async def test_an_admin_without_manage_users_does_not_correct_it(zoe, say, said_in, lines, account, web):  # noqa: F811
    await say("web", zoe, "raid")
    hugo = await account("Hugo", role=UserRole.ADMIN, roles=["customer", "admin"], admin_permissions=[MANAGE_ORDERS])

    assert (await web(hugo, "PATCH", f"/admin/users/{zoe.id}", json={"specialties": []})).status_code == 403
    assert await said_in(zoe) == (["raid"],) * 3 and await lines(zoe) == []
