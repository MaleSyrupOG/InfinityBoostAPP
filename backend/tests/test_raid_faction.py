"""Alliance and Horde in the run of a raid: who can go in it, and how somebody of the other faction gets in the group of its leader.

Covers:
- A run takes both, or only one. It does not change to one that leaves somebody of it out, and the refusal says who
- In a run of one nobody of the other buys a seat, signs up, gets a spot or leads it, on the web and in Discord
- A booster says their faction with their character. Who signed up before anybody asked for it says it when they want, and nothing else of
  what their leader accepted
- A customer whom the leader may not be able to invite reads how they get in, before they pay, in their order and in the reminder. What they
  read is true too when nobody leads the run, or when its leader has not said their faction
- Who answers the boosters sees who may not be invited, and nobody else is marked
"""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.models.audit import AuditLog
from app.models.booster_character import BoosterCharacter
from app.models.notification import Notification
from app.models.order import Faction, OrderStatus
from app.models.raid import RaidRun, RaidSignup
from app.models.user import User
from app.services import email_service, raid_notices, raid_runs
from app.services.notification_service import notify_payment_again
from tests.test_raid_boosters import (  # noqa: F401  most of them are fixtures
    MAGE, PALADIN, PRIEST, _status, accepts, ask, bea, booster, cruz, done, signs_up,
)
from tests.test_raid_notices import _forget
from tests.test_raid_prices import buy, new_raid, raid  # noqa: F401  fixtures
from tests.test_raid_runs import _leads, _row, _why, account, ana, edit, form, schedule, web  # noqa: F401  fixtures
from tests.test_raid_seats import at, buys, confirm, eva, leo, mia, reserved, seat_of, sent  # noqa: F401  fixtures
from tests.test_rates_and_rewards import saved  # noqa: F401  the tiers of a new database
from tests.test_team_invitations import pushes  # noqa: F401  a fixture
from tests.test_who_hears import _on_their_way, told  # noqa: F401  told is a fixture

pytestmark = pytest.mark.asyncio(loop_scope="session")

BOTH = pytest.mark.parametrize("side", ("web", "discord"))
HOW = "the game may not let them invite you: they put the raid in the Group Finder and you apply to it, or you become BattleTag friends."
OF_THE_OTHER = f"Its leader plays Alliance and you Horde, so {HOW}"
NOT_SAID = f"Its leader has not said their faction yet. If it is not yours, {HOW}"
NOBODY_LEADS = f"It has no leader yet. If theirs is not your faction, {HOW}"
MARK = "Plays Horde and the leader Alliance: they may have to come in by the Group Finder"


@pytest.fixture
def linked(db_session):
    """They linked a character in Discord or in the game."""
    async def link(who: User, faction: str, **more) -> None:
        db_session.add(BoosterCharacter(**{
            "discord_id": who.discord_id, "character_name": "Linked", "character_realm": "Draenor", "region": "eu", "faction": faction, **more,
        }))
        await db_session.commit()
    return link


async def _signup(db_session, run: dict, who: User) -> RaidSignup:
    return await db_session.scalar(
        select(RaidSignup).join(RaidRun, RaidRun.id == RaidSignup.run_id).where(RaidRun.number == run["number"], RaidSignup.booster_id == who.id)
        .execution_options(populate_existing=True)
    )


async def _from_before(db_session, run: dict, who: User) -> None:
    """They signed up before anybody asked for their faction."""
    (await _signup(db_session, run, who)).faction = None
    await db_session.commit()


# --------------------------------------------------------------------------------------- which one a run takes


async def test_a_run_takes_both_unless_somebody_chooses(schedule, form, admin_client, client):
    run, horde = await schedule(), await schedule(faction="horde")

    assert (run["faction"], horde["faction"]) == ("both", "horde")
    for one in (run, horde):  # anybody reads it, and the form of the admins
        assert (await client.get(f"/raids/{one['number']}")).json()["faction"] == one["faction"]
        listed = (await admin_client.get("/admin/raids")).json()["runs"]
        assert next(row for row in listed if row["number"] == one["number"])["faction"] == one["faction"]
    status, why = _why(await admin_client.post("/admin/raids", json=form(faction="neutral")))
    assert status == 422 and "'both', 'alliance' or 'horde'" in why


async def test_the_database_takes_no_other_word(schedule, db_session):
    run = await schedule()

    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            await db_session.execute(update(RaidRun).where(RaidRun.number == run["number"]).values(faction="neutral"))


async def test_the_change_is_in_the_audit_log(schedule, edit, db_session):
    run = await schedule()

    answer = await edit(run, faction="alliance")

    assert answer.status_code == 200 and answer.json()["faction"] == "alliance", answer.text
    written = await db_session.scalar(select(AuditLog).where(AuditLog.resource_id == run["name"], AuditLog.action == "raid_run_updated"))
    assert written.details["changes"] == {"faction": {"old": "both", "new": "alliance"}}


async def test_it_does_not_change_to_one_that_leaves_somebody_out(
    schedule, edit, buy, signs_up, accepts, admin_user, ana, bea, cruz, eva, leo, mia, db_session,  # noqa: F811
):
    """Who has not paid and who waits for an answer are in it too. The refusal says all of them, and the other faction can still be chosen."""
    run = await schedule()
    row = await _row(db_session, run)
    await buy(row, customer_id=eva.id, faction=Faction.ALLIANCE)
    await buy(row, "Shared loot", customer_id=leo.id, faction=Faction.ALLIANCE, status=OrderStatus.PENDING)
    await signs_up(bea, run, faction="alliance")
    await signs_up(cruz, run, plays=PRIEST, faction="alliance")
    await accepts(admin_user, run, cruz)

    status, why = _why(await edit(run, faction="horde"))

    assert (status, why) == (409, f"Eva, Leo, Bea and Cruz play Alliance in {run['name']}, so it cannot be only for the Horde")
    assert (await _row(db_session, run)).faction == "both"
    assert (await edit(run, faction="alliance")).status_code == 200


async def test_many_of_them_are_counted(schedule, edit, buy, account, db_session):  # noqa: F811
    run = await schedule()
    row = await _row(db_session, run)
    for n in range(8):
        await buy(row, "Shared loot", customer_id=(await account(f"Customer{n}")).id, faction=Faction.HORDE)

    _, why = _why(await edit(run, faction="alliance"))

    assert why == f"Customer0, Customer1, Customer2, Customer3, Customer4 and 3 more play Horde in {run['name']}, so it cannot be only for the Alliance"


@pytest.mark.parametrize("who", ["cancelled", "withdrew", "said nothing", "goes with the edit"])
async def test_whoever_is_not_left_out_does_not_stop_it(who, schedule, edit, buy, signs_up, done, ana, bea, eva, linked, db_session):  # noqa: F811
    run = await schedule(leader=_leads(ana) if who == "goes with the edit" else None)
    changes = {}
    if who == "cancelled":
        await buy(await _row(db_session, run), customer_id=eva.id, faction=Faction.ALLIANCE, status=OrderStatus.CANCELLED)
    elif who == "goes with the edit":  # the leader of before leaves the run in the same step
        await signs_up(ana, run, plays=PALADIN, faction="alliance")
        run["version"], changes = 2, {"leader": _leads(bea)}
    else:
        await signs_up(bea, run, faction="alliance")
        if who == "withdrew":
            await done("web", bea, "POST", run, "withdraw")
        else:
            await _from_before(db_session, run, bea)

    answer = await edit(run, faction="horde", **changes)

    assert answer.status_code == 200, answer.text


async def test_a_leader_who_stays_is_not_left_out(schedule, edit, signs_up, ana, bea):  # noqa: F811
    """As the leader, or as a booster of the run after somebody else leads it."""
    run = await schedule(leader=_leads(ana))
    await signs_up(ana, run, plays=PALADIN, faction="alliance")
    run["version"] = 2

    for changes in ({}, {"leader": _leads(bea), "keep_leader": True}):
        assert _why(await edit(run, faction="horde", **changes)) == (
            409, f"Ana plays Alliance in {run['name']}, so it cannot be only for the Horde")


# -------------------------------------------------------------------------------------------- a run of one


ONLY = "This run is only for the Horde"


@BOTH
async def test_nobody_of_the_other_buys_a_seat(side, schedule, seat_of, eva, leo):  # noqa: F811
    run = await schedule(faction="horde")

    assert _why(await seat_of(eva, run, side=side, faction="alliance")) == (409, ONLY)
    assert (await seat_of(leo, run, side=side, faction="horde")).status_code == 200


@BOTH
async def test_nobody_of_the_other_signs_up(side, schedule, ask, signs_up, bea, cruz, db_session):  # noqa: F811
    run = await schedule(faction="horde")

    assert _why(await ask(side, bea, "PUT", run, "signup", json={**MAGE, "faction": "alliance"})) == (409, ONLY)
    await signs_up(cruz, run, side, faction="horde")
    assert _why(await ask(side, cruz, "PUT", run, "signup", json={**MAGE, "faction": "alliance"})) == (409, ONLY)

    assert await _status(db_session, run) == {"Cruz": "applied"} and (await _signup(db_session, run, cruz)).faction == Faction.HORDE


@BOTH
async def test_somebody_who_was_out_does_not_get_in_either(side, schedule, edit, ask, signs_up, admin_user, bea, db_session):  # noqa: F811
    """They were declined before it was only for the other one."""
    run = await schedule()
    await signs_up(bea, run, faction="alliance")
    assert (await ask(side, admin_user, "POST", run, f"boosters/{bea.id}/decline")).status_code == 200
    assert (await edit(run, faction="horde")).status_code == 200

    assert _why(await ask(side, admin_user, "POST", run, f"boosters/{bea.id}/accept", json={})) == (409, f"{ONLY}, and Bea plays Alliance")


@BOTH
async def test_nobody_of_the_other_is_named_its_leader(side, admin_client, form, schedule, edit, ask, admin_user, ana, bea, cruz, linked):  # noqa: F811
    """By the character that they linked, when they have not signed up. Of who has said nothing nobody knows it."""
    await linked(ana, "alliance")
    await linked(bea, "horde")
    refused = (409, f"{ONLY}, and Ana plays Alliance")

    assert _why(await admin_client.post("/admin/raids", json=form(faction="horde", leader=_leads(ana)))) == refused
    run = await schedule(faction="horde")
    assert _why(await edit(run, faction="horde", leader=_leads(ana))) == refused
    plays = {"character_class": "paladin", "spec": "holy"}
    assert _why(await ask(side, admin_user, "POST", run, "leader", json={"user_id": str(ana.id), **plays})) == refused
    for who in (bea, cruz):
        answer = await ask(side, admin_user, "POST", run, "leader", json={"user_id": str(who.id), **plays})
        assert answer.status_code == 200 and answer.json()["leader"] == who.discord_username, answer.text


async def test_the_linked_character_of_another_region_says_nothing(schedule, ana, linked, db_session):  # noqa: F811
    await linked(ana, "alliance", region="us")

    run = await schedule(faction="horde", leader=_leads(ana))

    assert (await _signup(db_session, run, ana)).faction is None


async def test_what_was_signed_up_with_counts_more_than_what_is_linked(schedule, signs_up, ask, admin_user, bea, linked):  # noqa: F811
    await linked(bea, "alliance")
    run = await schedule(faction="horde")
    await signs_up(bea, run, faction="horde")

    assert (await ask("web", admin_user, "POST", run, "leader", json={"user_id": str(bea.id)})).status_code == 200


@pytest.mark.parametrize("faction, says", [("both", "The Raid"), ("horde", "The Raid, only Horde")])
async def test_what_they_are_told_says_it(faction, says, schedule, new_raid, ana, reserved, account, told, db_session, monkeypatch):  # noqa: F811
    """In the bell, in Discord and in the emails, each time that something names the run."""
    raid, mailed = await new_raid(name="The Raid"), []  # noqa: F811
    eva = await account("Eva", email="eva@example.com")
    monkeypatch.setattr(email_service, "send_email", lambda **mail: mailed.append(mail["html_content"]))
    listed = [{"raid_price_id": row["id"], "price": 5} for row in raid["raid_prices"][:2]]
    run = await schedule(service_id=raid["id"], sells=listed, faction=faction, leader=_leads(ana))

    await reserved(eva, run)

    await asyncio.gather(*email_service.on_their_way)
    said = {row.title: row.message for row in await db_session.scalars(select(Notification))}
    assert f"You lead {run['name']} ({says}) as" in said[f"You Lead {run['name']}"]
    assert f"Your seat in {run['name']} ({says}) is reserved" in said["Seat Reserved"]
    assert any(f"Your seat in {run['name']} ({says}) is reserved" in mail for mail in mailed)


# ------------------------------------------------------------------------------------- what a booster says


@BOTH
async def test_a_booster_says_the_faction_of_their_character(side, schedule, ask, signs_up, done, bea, ana, linked, db_session):  # noqa: F811
    """The form comes with the one of the character that they linked, if they linked one."""
    await linked(bea, "alliance")
    run = await schedule(leader=_leads(ana))

    page = await done(side, bea, "GET", run, "crew")
    assert (page["my_character"], page["me"]) == ({"name": "Linked", "realm": "Draenor", "faction": "alliance"}, None)
    without = await ask(side, bea, "PUT", run, "signup", json={name: value for name, value in MAGE.items() if name != "faction"})
    assert without.status_code == 422

    page = await signs_up(bea, run, side, faction="alliance")
    assert page["me"]["faction"] == "alliance"
    assert (await signs_up(bea, run, side, faction="horde"))["me"]["faction"] == "horde"


@BOTH
async def test_what_an_admin_linked_does_not_say_their_faction(side, schedule, ask, done, ana, bot_client, client, db_session):  # noqa: F811
    """/admin-link wrote Horde when the admin left it out, and those cannot be told apart. So nobody is refused for it and the leader is asked."""
    linked = await bot_client.post("/bot/characters/admin-link", json={
        "discord_id": ana.discord_id, "character_name": "Cruzada", "character_realm": "Draenor", "region": "EU", "faction": "Horde"})
    assert (linked.status_code, linked.json()["faction"], linked.json()["known_faction"]) == (200, "horde", None), linked.text

    run = await schedule(faction="alliance", leader=_leads(ana))

    page = await done(side, ana, "GET", run, "crew")
    assert page["my_character"] == {"name": "Cruzada", "realm": "Draenor", "faction": None}
    assert (page["me"]["character_name"], page["me"]["faction"], page["run"]["leader_faction"]) == ("Cruzada", None, None)
    both = await schedule(leader=_leads(ana))
    assert (await client.get(f"/raids/{both['number']}")).json()["gets_in"] == {"alliance": NOT_SAID, "horde": NOT_SAID}


@pytest.mark.parametrize("faction, known", [("Alliance", "alliance"), ("Horde", "horde"), ("Neutral", None)])
async def test_the_bot_reads_the_one_that_they_said(faction, known, bot_client, bea):  # noqa: F811
    """The exports for the addon have it (bot/cogs/order_export.py). The token of a Pandaren who has not chosen says another word."""
    answer = await bot_client.post("/bot/characters/verify", json={
        "discord_id": bea.discord_id, "character_name": "Beasalva", "character_realm": "Draenor", "region": "EU", "faction": faction})

    assert (answer.status_code, answer.json()["known_faction"]) == (200, known), answer.text
    assert (await bot_client.get(f"/bot/characters/{bea.discord_id}")).json()["known_faction"] == known


@pytest.mark.parametrize("written, read", [("Alliance", Faction.ALLIANCE), ("HORDE", Faction.HORDE), ("", None), ("neutral", None)])
async def test_a_linked_character_without_a_right_faction_breaks_nothing(written, read, schedule, ana, done, linked, db_session):  # noqa: F811
    await linked(ana, written)

    run = await schedule(leader=_leads(ana))

    assert (await _signup(db_session, run, ana)).faction == read
    assert (await done("web", ana, "GET", run, "crew"))["my_character"]["faction"] == (read.value if read else None)


@BOTH
async def test_everybody_reads_the_faction_of_the_leader(
    side, schedule, done, signs_up, accepts, ana, bea, client, bot_client, admin_user, db_session,  # noqa: F811
):
    """Once they have said it. Nobody who is outside reads who they are."""
    run = await schedule(leader=_leads(ana))

    async def reads() -> list:
        page = await done(side, bea, "GET", run, "crew")
        public = (await client.get(f"/raids/{run['number']}")).json()
        assert "Ana" not in str(public)
        return [page["run"]["leader_faction"], public["leader_faction"]]

    assert await reads() == [None, None]
    await signs_up(ana, run, side, plays=PALADIN, faction="alliance")
    assert await reads() == ["alliance", "alliance"]

    await signs_up(bea, run, side)
    await accepts(ana, run, bea, side)
    listed = next(one for one in (await bot_client.get("/bot/raids")).json() if one["number"] == run["number"])
    assert [(one["name"], one["faction"]) for one in listed["channel"]["crew"]] == [("Ana", "alliance"), ("Bea", "horde")]


@BOTH
async def test_who_signed_up_before_says_it_and_nothing_else_of_what_they_play(
    side, schedule, ask, done, signs_up, accepts, ana, bea, db_session,  # noqa: F811
):
    """They have a spot already: what they play is of their leader. Only they know their faction, and they say it once."""
    run = await schedule(leader=_leads(ana), roles=None)
    await signs_up(bea, run, side)
    await accepts(ana, run, bea, side)
    taken = f"You have a spot in {run['name']} already. Its leader can change what you play"
    assert (await done(side, bea, "GET", run, "crew"))["cannot_sign_up"] == taken
    await _from_before(db_session, run, bea)

    page = await done(side, bea, "GET", run, "crew")
    assert (page["cannot_sign_up"], page["me"]["faction"], page["me"]["status"]) == (None, None, "accepted")
    assert _why(await ask(side, bea, "PUT", run, "signup", json={**MAGE, "spec": "frost"})) == (409, taken)
    assert _why(await ask(side, bea, "PUT", run, "signup", json=PRIEST)) == (409, taken)
    page = await signs_up(bea, run, side, faction="alliance")

    assert (page["me"]["faction"], page["me"]["status"], page["cannot_sign_up"]) == ("alliance", "accepted", taken)


# ------------------------------------------------------------------------- how somebody of the other gets in


@BOTH
async def test_a_customer_reads_how_they_get_in_before_they_pay(side, schedule, edit, done, signs_up, at, admin_user, ana, bea, eva):  # noqa: F811
    """What is true now, for each faction that they can choose. Whom the leader invites reads nothing of it."""
    run = await schedule()

    async def reads() -> dict:
        page = (await at(side, eva, "GET", run)).json()
        assert "Ana" not in str(page) and "Bea" not in str(page)
        return page["run"]["gets_in"]

    assert await reads() == {"alliance": NOBODY_LEADS, "horde": NOBODY_LEADS}
    await done(side, admin_user, "POST", run, "leader", json={"user_id": str(ana.id), "character_class": "paladin", "spec": "protection"})
    assert await reads() == {"alliance": NOT_SAID, "horde": NOT_SAID}
    await signs_up(ana, run, side, plays=PALADIN, faction="alliance")
    assert await reads() == {"horde": OF_THE_OTHER}
    await signs_up(bea, run, side, faction="horde")
    await done(side, admin_user, "POST", run, "leader", json={"user_id": str(bea.id), "keep": True})
    assert await reads() == {"alliance": OF_THE_OTHER.replace("Alliance", "X").replace("Horde", "Alliance").replace("X", "Horde")}


@pytest.mark.parametrize("leads", ["nobody", "somebody", "somebody who said it"])
async def test_in_a_run_of_one_there_is_nothing_to_say(leads, schedule, signs_up, at, ana, eva):  # noqa: F811
    run = await schedule(faction="alliance", leader=None if leads == "nobody" else _leads(ana))
    if leads == "somebody who said it":
        await signs_up(ana, run, plays=PALADIN, faction="alliance")

    assert (await at("web", eva, "GET", run)).json()["run"]["gets_in"] == {}


@BOTH
async def test_their_order_says_it_until_the_run_is_over(side, schedule, signs_up, reserved, at, web, ana, eva, leo, admin_client, db_session):  # noqa: F811
    run = await schedule(leader=_leads(ana))
    await signs_up(ana, run, plays=PALADIN, faction="alliance")
    order = await reserved(eva, run, "VIP", faction="horde")
    await reserved(leo, run, faction="alliance")

    async def reads(who: User) -> str | None:
        return (await at(side, who, "GET", run)).json()["seat"]["gets_in"]

    assert [await reads(eva), await reads(leo)] == [OF_THE_OTHER, None]
    assert (await web(eva, "GET", f"/orders/lookup/{order.order_number}")).json()["seat"]["gets_in"] == OF_THE_OTHER
    await db_session.execute(update(RaidRun).where(RaidRun.number == run["number"]).values(status="completed"))
    await db_session.commit()
    assert await reads(eva) is None


async def test_who_cancelled_reads_nothing_of_how_they_get_in(schedule, signs_up, reserved, at, web, ana, eva):  # noqa: F811
    run = await schedule(leader=_leads(ana))
    await signs_up(ana, run, plays=PALADIN, faction="alliance")
    order = await reserved(eva, run, "VIP", faction="horde")

    assert (await at("web", eva, "POST", run, "seat/cancel")).status_code == 200

    seat = (await web(eva, "GET", f"/orders/lookup/{order.order_number}")).json()["seat"]
    assert (seat["run_status"], seat["leader"], seat.get("gets_in")) == ("scheduled", "Ana", None)


async def test_what_a_customer_is_told_says_it_too(
    schedule, signs_up, reserved, ana, eva, leo, told, db_session, pushes, monkeypatch,  # noqa: F811
):
    """When their seat is reserved and an hour before. The one whom the leader invites reads who does it."""
    run = await schedule(leader=_leads(ana))
    await signs_up(ana, run, plays=PALADIN, faction="alliance")
    await reserved(eva, run, "VIP", faction="horde")
    await reserved(leo, run, faction="alliance")
    invited = "Ana leads it, and Cruzada-Argent Dawn invites you in the game."

    async def read(title: str) -> dict[str, str]:
        rows = await db_session.execute(
            select(User.discord_username, Notification.message).join(User, User.id == Notification.user_id).where(Notification.title == title))
        return dict(rows.all())

    said = await read("Seat Reserved")
    assert f"Ana leads it. {OF_THE_OTHER} " in said["Eva"] and "invites you in the game" not in said["Eva"]
    assert invited in said["Leo"] and "Group Finder" not in said["Leo"]

    await _forget(db_session, told)
    row = await _row(db_session, run)
    row.start_at = row.sales_close_at = raid_runs._utc_now_naive() + raid_runs.REMINDED / 2
    row.cancel_until = raid_runs._utc_now_naive()
    await db_session.commit()
    await raid_notices.run_raid_notices(db_session)

    said = await read(f"{run['name']} Starts Soon")
    assert f"Ana leads it. {OF_THE_OTHER} " in said["Eva"] and "invites you in the game" not in said["Eva"]
    assert invited in said["Leo"] and "Group Finder" not in said["Leo"]
    assert "Group Finder" not in said["Ana"]


@pytest.mark.parametrize("faction, called", [("horde", "(The Raid, only Horde)"), ("both", "(The Raid)")])
async def test_every_email_of_a_seat_names_its_run_in_the_same_words(  # noqa: F811
    faction, called, schedule, new_raid, reserved, bot_client, eva, db_session, monkeypatch,
):
    """The ones about the gold of an order said the raid and the number, and not the faction."""
    emails = []
    monkeypatch.setattr(email_service, "send_email", lambda **mail: emails.append(mail) or True)
    raid = await new_raid(name="The Raid")  # noqa: F811
    run = await schedule(
        service_id=raid["id"], sells=[{"raid_price_id": row["id"], "price": 5} for row in raid["raid_prices"][:2]], faction=faction)
    order = await reserved(eva, run, faction="horde")
    eva.email, eva.email_order_updates = "eva@example.test", True
    order.status, order.gold_paid = OrderStatus.PENDING, 0
    await db_session.commit()
    await notify_payment_again(db_session, order)
    assert (await bot_client.patch(f"/bot/orders/{order.order_number}", json={"total_gold": order.total_gold + 1})).status_code == 200
    await _on_their_way()

    written = {mail["subject"].partition(" - ")[0]: mail["html_content"] for mail in emails}
    assert set(written) == {"Payment Needed Again", "Price Set"}
    assert all(f"{run['name']} {called}" in html and " · RUN-" not in html for html in written.values()), written


async def test_who_is_told_before_anybody_leads_it(schedule, reserved, eva, told, db_session):  # noqa: F811
    run = await schedule()

    await reserved(eva, run)

    said = await db_session.scalar(select(Notification.message).where(Notification.title == "Seat Reserved"))
    assert NOBODY_LEADS in said and said.count("no leader yet") == 1


# ---------------------------------------------------------------------------------------- who leads sees it


@BOTH
async def test_who_leads_sees_who_may_not_be_invited(
    side, schedule, signs_up, accepts, done, reserved, ana, bea, cruz, eva, leo, admin_user, db_session,  # noqa: F811
):
    run = await schedule(leader=_leads(ana), roles=None)
    await signs_up(ana, run, plays=PALADIN, faction="alliance")
    await signs_up(bea, run, faction="horde")
    await signs_up(cruz, run, plays=PRIEST, faction="alliance")
    await accepts(ana, run, cruz)
    await reserved(eva, run, "VIP", faction="horde")
    await reserved(leo, run, faction="alliance", character_name="Leónidas")

    async def marked(who: User) -> tuple:
        page = await done(side, who, "GET", run, "crew")
        table = {one["name"]: one["other_faction"] for one in page["table"]} if page["table"] else None
        return table, [(one["character_name"], one["faction"], one["other_faction"]) for one in page["customers"]]

    for who in (ana, admin_user):
        assert await marked(who) == (
            {"Ana": None, "Bea": MARK, "Cruz": None}, [("Áccéntúatíon", "horde", MARK), ("Leónidas", "alliance", None)])
    # Who only goes reads the faction of each one, which the addon needs, and no mark
    assert await marked(cruz) == (None, [("Áccéntúatíon", "horde", None), ("Leónidas", "alliance", None)])

    await _from_before(db_session, run, ana)
    assert (await marked(admin_user))[0] == {"Ana": None, "Bea": None, "Cruz": None}  # nobody knows it of the leader
    await done(side, ana, "POST", run, "withdraw")
    assert (await marked(admin_user))[0] == {"Ana": None, "Bea": None, "Cruz": None}


async def test_nobody_is_marked_once_it_is_played(schedule, signs_up, accepts, done, ana, bea, db_session):  # noqa: F811
    run = await schedule(leader=_leads(ana))
    await signs_up(ana, run, plays=PALADIN, faction="alliance")
    await signs_up(bea, run, faction="horde")
    await accepts(ana, run, bea)

    marks = []
    for status in ("in_progress", "reported"):  # while it is played somebody can still take the place of another one
        await db_session.execute(update(RaidRun).where(RaidRun.number == run["number"]).values(
            status=status, report_version=int(status == "reported"), bosses_killed=1, bosses_total=1))
        await db_session.commit()
        marks.append({one["name"]: one["other_faction"] for one in (await done("web", ana, "GET", run, "crew"))["table"]}["Bea"])
    assert marks == [MARK, None]
