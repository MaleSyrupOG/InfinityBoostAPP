"""What changes in a team is said in Discord once, with the same words wherever it was done, and a team can recover.

As in test_team_invitations.py, the webhook, the cogs, the commands and the API client are the real ones.
"""
import asyncio
from datetime import timedelta
from types import SimpleNamespace

import discord
import pytest

import webhook_handlers
from cogs.admin import AdminCog
from cogs.recruitment import RecruitmentCog
from cogs.tickets import BoosterCog
from config import Config
from roll_embed import countdown
from tests.fakes import FakeChannel, FakeMember, embed_fields, forbidden, iso_in
from tests.test_team_invitations import (  # noqa: F401  most of them are fixtures
    DOWN, GUEST, MATE, NUMBER, admin, backend, cog, command, discord_down, follow, guest, invited, place, start,
    ticket, web,
)
from tests.test_who_does_what import _interaction

READY = "Every place is taken. The leader can now use `/start` to begin the boost."
OUT = "You are out of the team for order **WOW-0001**, so you are not paid for it."


def said(ticket) -> list[str]:  # noqa: F811
    """What was written in the ticket, without the message of the team."""
    return [
        message.content or message.embed.title for message in ticket.sent
        if not (message.embed and message.embed.title.startswith("Team - "))
    ]


def told(member) -> list[str]:
    return [message["content"] for message in member.dms if message["content"]]


@pytest.fixture
def mate(fake_guild):
    return fake_guild.add_member(FakeMember(444, "Cid", role_ids=(50,)))


@pytest.fixture
async def known(web, backend, guest, mate, ticket, booster_member):  # noqa: F811
    """A team of three that the bot has read: the leader, Bea who accepted, and Cid who did not answer yet."""
    backend.team |= {"required_boosters": 3, "role_template_override": None, "free_roles": None}
    backend.places += [place(GUEST, "333", "healer", "accepted"), invited(MATE, "444", "rdps", delivery="sent")]
    await web("accept")
    for member in (guest, mate, booster_member):
        member.dms.clear()
    ticket.sent.clear()


# ------------------------------------------------------------------- what is done on the web is said in the ticket


ANSWERS = [
    ("accept", "accepted", "<@444> has accepted the invitation and joined the team.",
     "Cid accepted the invitation for order **WOW-0001**."),
    ("decline", "declined", "Cid has declined the invitation.",
     "Cid declined the invitation for order **WOW-0001**. You can invite a replacement with `/invite`."),
]


@pytest.mark.parametrize("notice", ["arrives", "twice", "is lost", "after a restart"])
@pytest.mark.parametrize("action, status, line, dm", ANSWERS, ids=["accept", "decline"])
async def test_an_answer_of_the_web_is_said_in_the_ticket_and_to_the_leader(
    action, status, line, dm, notice, known, web, start, cog, backend, ticket, booster_member,  # noqa: F811
):
    backend.places[2]["status"] = status
    backend.places[2]["delivery"] = "sent"
    if notice == "after a restart":
        cog = start()  # it remembers nothing: only the notice knows what happened

    if notice != "is lost":
        for _ in range(2 if notice == "twice" else 1):
            assert await web(action, "444", MATE) == 200
    for _ in range(2):
        await follow(cog)

    assert said(ticket) == [line]
    assert told(booster_member) == [dm]


async def test_a_departure_of_the_web_is_said_too(known, web, backend, ticket, guest, booster_member):  # noqa: F811
    backend.places[1]["status"] = "reassigned"

    await web("leave", by="333")

    assert said(ticket) == ["Bea has left the team."]
    assert told(booster_member) == [
        "Bea has left the team for order **WOW-0001**. You can invite a replacement with `/invite`."
    ]
    assert told(guest) == []  # they did it
    assert guest not in ticket.overwrites


@pytest.mark.parametrize("by, leader_reads", [
    ("111", []),  # the leader did it
    ("888", ["An admin took Bea out of the team for order **WOW-0001**. You can invite a replacement with `/invite`."]),
])
async def test_whoever_is_taken_out_on_the_web_is_told(
    by, leader_reads, known, web, backend, ticket, guest, booster_member,  # noqa: F811
):
    backend.places[1]["status"] = "reassigned"

    await web("remove", by=by)

    assert said(ticket) == ["Bea was removed from the team."]
    assert told(guest) == [OUT]
    assert told(booster_member) == leader_reads


async def test_an_invitation_that_is_withdrawn_is_not_a_departure(known, web, backend, ticket, mate, booster_member):  # noqa: F811
    backend.places[2]["status"] = "reassigned"

    await web("remove", "444", MATE, by="888")

    assert said(ticket) == ["The invitation of Cid was withdrawn."]
    assert told(mate) == [] and told(booster_member) == []


async def test_somebody_who_is_out_without_a_notice_is_said(known, cog, backend, ticket, guest, booster_member):  # noqa: F811
    """Nobody knows if they left or were taken out."""
    backend.places[1]["status"] = "reassigned"

    await follow(cog)
    assert guest not in ticket.overwrites  # at once. What is said waits for the notice, which can be on its way
    assert said(ticket) == [] and told(guest) == [] and told(booster_member) == []
    for _ in range(2):
        await follow(cog)

    assert said(ticket) == ["Bea is not in the team any more."]
    assert told(guest) == [OUT]
    assert told(booster_member) == [
        "Bea is not in the team for order **WOW-0001** any more. You can invite a replacement with `/invite`."
    ]


@pytest.mark.parametrize("by, leader_reads", [("111", 0), ("888", 1)], ids=["the leader", "an admin"])
async def test_a_notice_that_comes_after_the_check_says_who_did_it(
    by, leader_reads, known, web, cog, backend, ticket, guest, booster_member,  # noqa: F811
):
    """The web tells everybody before it tells Discord, and the check of the teams can read it first."""
    backend.places[1]["status"] = "reassigned"
    await follow(cog)

    await web("remove", by=by)
    for _ in range(3):
        await follow(cog)

    assert said(ticket) == ["Bea was removed from the team."]
    assert told(guest) == [OUT] and len(told(booster_member)) == leader_reads


async def test_an_invitation_of_the_web_is_said(known, web, backend, ticket):  # noqa: F811
    backend.places.append(invited("d" * 36, "555", "mdps"))

    await web("invite", "555", "d" * 36)

    assert said(ticket) == ["Invitations sent to: <@555>. Waiting for responses..."]


async def test_the_last_answer_says_that_the_group_is_ready(known, web, backend, ticket, booster_member):  # noqa: F811
    backend.places[2]["status"] = "accepted"
    backend.team |= {"assembly_status": "ready", "filled_slots": 3}

    await web("accept", "444", MATE)

    assert said(ticket) == [ANSWERS[0][2], "👥 Team Ready"]
    assert ticket.sent[-1].embed.description == READY
    assert told(booster_member) == [
        "Cid accepted the invitation for order **WOW-0001**. The team is complete: start it with `/start` in its ticket."
    ]


@pytest.mark.parametrize("notice", ["arrives", "is lost"])
async def test_a_start_of_the_web_is_said(notice, known, web, cog, backend, ticket):  # noqa: F811
    backend.places[1]["status"], backend.places[2:] = "active", []
    backend.team |= {"status": "in_progress", "assembly_status": "in_progress"}

    if notice == "arrives":
        await web("start", member_id=None)
    await follow(cog)

    assert said(ticket) == ["🎮 Boost Started"]


async def test_a_ticket_that_cannot_be_written_does_not_stop_the_rest(
    known, web, backend, ticket, guest, booster_member, monkeypatch,  # noqa: F811
):
    async def send(*args, **kwargs):
        raise forbidden()

    monkeypatch.setattr(ticket, "send", send)
    guest.dm_error = forbidden()
    backend.places[1]["status"] = "reassigned"

    assert await web("remove", by="888") == 200

    assert guest not in ticket.overwrites and len(told(booster_member)) == 1


# ------------------------------------------------------------------- another leader


@pytest.fixture
def changes_hands(backend, mate):  # noqa: F811
    """What the API has after an admin gave the team to Cid, who had not answered yet."""
    def change(**team):
        backend.places[0]["status"] = "reassigned"
        backend.places[2] |= {"role": "lead", "plays": "rdps", "status": "active"}
        backend.team |= {"assembly_status": "assembling", **team}
    return change


@pytest.mark.parametrize("notice", ["arrives", "is lost"])
async def test_the_ticket_changes_hands_with_the_leader(
    notice, known, changes_hands, web, cog, backend, ticket, mate, guest, booster_member,  # noqa: F811
):
    mate.dm_channel.clear()
    await cog.api.report_delivery(MATE, "failed")
    await follow(cog)  # Cid gets the message with the buttons
    question, = mate.dm_channel
    mate.dms.clear()
    changes_hands()

    if notice == "arrives":
        await web("lead", "444", MATE, by="888")
    await follow(cog)

    assert ticket.overwrites_for(mate).read_messages and booster_member not in ticket.overwrites
    assert guest in ticket.overwrites
    assert said(ticket) == ["<@444> leads this team now."]
    assert told(mate) == [
        "You lead the team for order **WOW-0001** now. Use `/invite` in its ticket to complete it, and `/start` when "
        "every place is taken."
    ]
    assert told(booster_member) == [OUT]
    # They have nothing to accept any more.
    assert (question.content, question.view) == ("👑 You lead this team now. The order is in My Orders.", None)


async def test_the_new_leader_is_the_one_who_hears_the_answers(
    known, changes_hands, web, backend, ticket, guest, mate, booster_member,  # noqa: F811
):
    changes_hands()
    await web("lead", "444", MATE, by="888")
    for member in (mate, booster_member):
        member.dms.clear()
    backend.places[1]["status"] = "reassigned"

    await web("leave", by="333")

    assert len(told(mate)) == 1 and told(booster_member) == []


async def test_a_leader_without_a_ticket_gets_one(
    web, cog, backend, fake_guild, fake_bot, mate, make_order, monkeypatch,  # noqa: F811
):
    """Whoever won the roll was not in the server, so nobody had opened it."""
    del fake_guild.members[111]
    booster_cog = fake_bot.cogs["BoosterCog"] = BoosterCog(fake_bot)
    backend.places += [place(MATE, "444", "lead", "active", plays="rdps")]
    backend.places[0]["status"] = "reassigned"
    backend.answers[f"/bot/orders/{NUMBER}"] = (200, make_order(status="confirmed", required_boosters=5))
    monkeypatch.setattr(booster_cog.api, "update_order", lambda *args: _done())

    await web("lead", "444", MATE, by="888")
    await follow(cog)

    opened, = fake_guild.created
    assert opened["name"] == "order-wow-0001" and mate in opened["overwrites"]
    assert "Booster <@444> has been assigned as **Leader** of its team." in str(opened["channel"].sent[0].embed.to_dict())


async def _done():
    return True


@pytest.fixture
def paid_again(fake_api, fake_guild, booster_cog, make_order):
    """An admin sent the order of a team back to be paid, and it is paid now. The API keeps the last ticket that it was told, and
    forgets it only if it is the one that was deleted (update_bot_order)."""
    playing = fake_guild.add_channel(FakeChannel(id=70, name="order-wow-0001", category_id=20))
    payment = fake_guild.add_channel(FakeChannel(id=77, name="payment-wow-0001", category_id=30))
    order = make_order(required_boosters=5, booster_id="b-1", booster_discord_id="111", discord_channel_id="77")

    def save(number, change):
        assert number == NUMBER and change.keys() <= {"discord_channel_id", "deleted_channel_id"}
        if change.get("deleted_channel_id") in (None, order["discord_channel_id"]):
            order["discord_channel_id"] = change["discord_channel_id"]
        return True

    async def check(status):
        order["status"] = status
        fake_api.responses |= {"list_orders": lambda status=None, **_: [dict(order)] if status == order["status"] else [], "update_order": save}
        for _ in range(2):
            await booster_cog.check_orders_task.coro(booster_cog)
        await asyncio.gather(*booster_cog._cleanup_tasks)
        return order
    return SimpleNamespace(check=check, playing=playing, payment=payment)


@pytest.mark.parametrize("status", ["confirmed", "in_progress"], ids=["it builds its team", "it started at once"])
async def test_the_payment_ticket_of_a_team_closes_when_it_is_paid_again(status, paid_again, fake_api):
    """Its team has its own ticket, and nobody offers the order again."""
    await paid_again.check(status)

    told, = paid_again.payment.sent
    assert told.embed.title == "✅ Payment Confirmed" and "Your team goes on with your order." in told.embed.description
    assert paid_again.payment.deleted and paid_again.playing.sent == [] and not paid_again.playing.deleted
    assert fake_api.called("start_roll") == []


@pytest.mark.parametrize("closed", [False, True], ids=["with the ticket of the payment", "somebody deleted that one"])
async def test_a_team_that_is_paid_again_has_its_own_ticket_again(closed, paid_again, fake_bot, fake_api, customer_member, monkeypatch):
    """The order knew only the ticket where it was paid, and then none: its customer stayed in the one of the team at the end."""
    paid_again.payment.deleted = closed
    order = await paid_again.check("confirmed")

    assert order["discord_channel_id"] == "70"
    calls = len(fake_api.called("update_order"))
    await paid_again.check("in_progress")
    assert len(fake_api.called("update_order")) == calls  # nothing is left to do

    await paid_again.playing.set_permissions(customer_member, read_messages=True)
    monkeypatch.setattr(webhook_handlers, "_bot", fake_bot)
    monkeypatch.setattr(Config, "BOT_API_KEY", "test-key")
    monkeypatch.setattr(fake_bot, "guilds", [fake_bot.guild], raising=False)

    async def body():  # send_order_complete_notification
        return {"order_number": NUMBER, "customer_discord_id": "222", "service_name": "A raid", "team": True,
                "discord_channel_id": order["discord_channel_id"]}
    answer = await webhook_handlers.handle_order_complete(SimpleNamespace(headers={"X-Bot-Key": "test-key"}, json=body))

    assert answer.status == 200 and customer_member not in paid_again.playing.overwrites
    assert "Order Completed" in paid_again.playing.sent[-1].embed.title


@pytest.fixture
def no_ticket(cog, backend, fake_guild, fake_bot, mate, make_order, monkeypatch):  # noqa: F811
    """An admin gave the team to Cid. Whoever won the roll was not in the server, so it has no ticket."""
    del fake_guild.members[111]
    booster_cog = fake_bot.cogs["BoosterCog"] = BoosterCog(fake_bot)
    monkeypatch.setattr(booster_cog.api, "update_order", lambda *args: _done())
    backend.answers[f"/bot/orders/{NUMBER}"] = (200, make_order(status="confirmed", required_boosters=5))

    def change():
        backend.places += [place(MATE, "444", "lead", "active", plays="rdps")]
        backend.places[0]["status"] = "reassigned"
    return change


@pytest.mark.parametrize("what", ["the bot was off", "the API failed", "Discord failed", "an outage of Discord", "they join later"])
async def test_the_ticket_of_a_new_leader_opens_when_it_can(
    what, no_ticket, start, web, cog, backend, fake_guild, monkeypatch,  # noqa: F811
):
    await follow(cog)
    no_ticket()
    order, real, member = backend.answers[f"/bot/orders/{NUMBER}"], fake_guild.create_text_channel, fake_guild.members[444]

    async def fail(**kwargs):
        raise discord_down()

    if what == "the bot was off":
        cog = start()
    elif what == "the API failed":
        backend.answers[f"/bot/orders/{NUMBER}"] = DOWN
    elif what == "Discord failed":
        monkeypatch.setattr(fake_guild, "create_text_channel", fail)
    elif what == "an outage of Discord":
        fake_guild.unavailable, category = True, fake_guild.channels.pop(20)
    else:
        del fake_guild.members[444]
    if what != "the bot was off":
        assert await web("lead", "444", MATE, by="888") == (503 if what == "an outage of Discord" else 200)
        await follow(cog)
        assert fake_guild.created == []
    backend.answers[f"/bot/orders/{NUMBER}"] = order
    monkeypatch.setattr(fake_guild, "create_text_channel", real)
    fake_guild.members[444] = member
    if what == "an outage of Discord":
        fake_guild.unavailable, fake_guild.channels[20] = False, category

    for _ in range(3):
        await follow(cog)

    opened, = fake_guild.created
    assert member in opened["overwrites"]


@pytest.mark.parametrize("why", ["an admin closed it", "Discord does not allow it"])
async def test_a_ticket_is_not_opened_again_and_again(why, no_ticket, web, cog, fake_guild, monkeypatch):  # noqa: F811
    tries, real = [], fake_guild.create_text_channel

    async def create_text_channel(**kwargs):
        tries.append(kwargs["name"])
        if why == "Discord does not allow it":
            raise forbidden()
        return await real(**kwargs)

    monkeypatch.setattr(fake_guild, "create_text_channel", create_text_channel)
    no_ticket()
    await web("lead", "444", MATE, by="888")
    await follow(cog)
    for opened in fake_guild.created:
        opened["channel"].deleted = True

    for _ in range(3):
        await follow(cog)

    assert tries == ["order-wow-0001"]


@pytest.mark.parametrize("who", ["chosen by an admin", "won the roll"])
async def test_the_ticket_of_a_team_opens_when_the_bot_has_the_permission(
    who, no_ticket, web, cog, backend, fake_bot, fake_guild, booster_member, monkeypatch,  # noqa: F811
):
    """Nobody tried again: the leader had nowhere to invite from."""
    allowed, real, now = [], fake_guild.create_text_channel, discord.utils.utcnow()

    async def create_text_channel(**kwargs):
        if not allowed:
            raise forbidden()
        return await real(**kwargs)

    monkeypatch.setattr(fake_guild, "create_text_channel", create_text_channel)
    monkeypatch.setattr(discord.utils, "utcnow", lambda: now)
    if who == "won the roll":
        fake_guild.members[111] = booster_member
        order = {**backend.answers[f"/bot/orders/{NUMBER}"][1], "booster_id": "b-1", "booster_discord_id": "111"}
        assert await fake_bot.cogs["BoosterCog"]._open_lead_ticket(fake_guild, order, booster_member, None) is None
    else:
        no_ticket()
        await web("lead", "444", MATE, by="888")
    for _ in range(3):
        await follow(cog)
    allowed.append(True)
    await follow(cog)
    assert fake_guild.created == []  # it is not time yet

    now += timedelta(minutes=11)
    for _ in range(3):
        await follow(cog)

    assert [one["name"] for one in fake_guild.created] == ["order-wow-0001"]


@pytest.fixture
def refused_once(backend, booster_cog, fake_api, fake_bot, fake_guild, start, make_order, monkeypatch):  # noqa: F811
    """Ana won the roll of a team, and Discord did not let the bot open its ticket. Then the bot starts again."""
    world = SimpleNamespace(allowed=False, tries=0, now=discord.utils.utcnow())
    real = fake_guild.create_text_channel

    async def create_text_channel(**kwargs):
        world.tries += 1
        if not world.allowed:
            raise forbidden()
        return await real(**kwargs)

    def save(number, change):
        backend.team["discord_channel_id"] = change["discord_channel_id"]
        return True

    monkeypatch.setattr(fake_guild, "create_text_channel", create_text_channel)
    monkeypatch.setattr(discord.utils, "utcnow", lambda: world.now)
    order = make_order(status="confirmed", required_boosters=5, booster_id="b-1", booster_discord_id="111")
    backend.answers[f"/bot/orders/{NUMBER}"] = (200, order)
    backend.team["discord_channel_id"] = None
    fake_api.responses.update(update_order=save, no_ticket={"success": True})
    booster_cog.api = fake_api

    def restart(**team):
        backend.team |= team
        world.booster_cog = fake_bot.cogs["BoosterCog"] = BoosterCog(fake_bot)
        world.booster_cog.api, world.booster_cog._left_open = fake_api, set()
        return start()
    world.restart, world.order = restart, order
    return world


async def test_a_restart_does_not_forget_a_team_whose_ticket_could_not_be_opened(
    refused_once, booster_cog, fake_guild, booster_member,
):
    """It was only in the memory of the bot. The API knows that its order has a booster, and no ticket."""
    assert await booster_cog._open_lead_ticket(fake_guild, refused_once.order, booster_member, None) is None
    cog = refused_once.restart()
    refused_once.tries = 0

    for _ in range(5):
        await follow(cog)
    assert refused_once.tries == 1  # it would fail in every check
    refused_once.allowed = True
    refused_once.now += timedelta(minutes=11)
    for _ in range(3):
        await follow(cog)

    opened, = fake_guild.created
    assert (opened["name"], refused_once.tries) == ("order-wow-0001", 2) and booster_member in opened["overwrites"]
    opened["channel"].deleted = True  # an admin closes it
    for restarted in (cog, refused_once.restart()):
        for _ in range(3):
            await follow(restarted)
    assert refused_once.tries == 2


@pytest.mark.parametrize("team, opens", [
    ({"discord_channel_id": "70"}, False),
    ({"status": "in_progress", "assembly_status": "in_progress", "started_at": iso_in(-3600)}, True),
    ({"status": "in_progress", "assembly_status": "in_progress", "started_at": iso_in(-8 * 24 * 3600)}, False),
], ids=["an admin closed it", "it plays since today", "it plays since long ago"])
async def test_what_the_api_says_decides_if_a_ticket_is_missing(team, opens, refused_once, fake_guild):
    refused_once.allowed = True
    cog = refused_once.restart(**team)

    for _ in range(3):
        await follow(cog)

    assert len(fake_guild.created) == opens


async def test_the_end_of_a_roll_opens_the_ticket_and_tells_the_leader_first(refused_once, fake_guild):
    """The message of the roll is still in the channel: whoever ends it there opens the ticket, and says that they won."""
    refused_once.allowed = True
    cog = refused_once.restart()
    refused_once.booster_cog._left_open.add(NUMBER)

    for _ in range(3):
        await follow(cog)
    assert fake_guild.created == []
    refused_once.booster_cog._left_open.clear()  # it ended, and the bot could not open it
    for _ in range(2):
        await follow(cog)

    assert len(fake_guild.created) == 1


NEXT = "dddddddd-1111-4111-8111-111111111111"
MINE = "[My Orders](https://app.test/booster/orders)"


@pytest.mark.parametrize("what, how", [
    ("it opens", "Build it in its ticket."),
    ("Discord does not allow it", f"Your ticket is on its way. Until then, invite your team in {MINE}."),
    ("this server has none", f"Invite your team in {MINE}."),
])
async def test_the_winner_reads_where_to_invite(what, how, refused_once, booster_cog, fake_guild, booster_member, monkeypatch):
    """It said to use the ticket also when there was none."""
    refused_once.allowed = what == "it opens"
    if what == "this server has none":
        monkeypatch.setattr(Config, "TICKET_CATEGORY_ID", 0)

    await booster_cog._open_lead_ticket(fake_guild, refused_once.order, booster_member, None)

    said = booster_member.dms[-1]["embed"]
    assert said.description == f"You lead the team of order **{NUMBER}**, of **5** boosters. {how}"
    assert ("Ticket" in embed_fields(said)) is (what == "it opens")


async def test_a_leader_without_a_ticket_reads_where_to_invite_too(
    refused_once, changes_hands, web, cog, backend, mate, guest,  # noqa: F811
):
    """Chosen by an admin, and when somebody leaves their team."""
    backend.places += [place(GUEST, "333", "healer", "accepted"), place(MATE, "444", "rdps", "accepted")]
    await follow(cog)
    mate.dms.clear()
    changes_hands()
    await web("lead", "444", MATE, by="888")
    backend.places[1]["status"] = "reassigned"
    await web("leave", by="333")
    backend.places.append(invited(NEXT, "555", expiry_untold=True, status="declined"))
    await follow(cog)

    assert told(mate) == [
        f"You lead the team for order **WOW-0001** now. Your ticket is on its way. Until then, invite your team in {MINE}.",
        f"Bea has left the team for order **WOW-0001**. You can invite a replacement in {MINE}.",
        f"Invitation to **user-555** for order **WOW-0001** has expired. You can invite a replacement in {MINE}.",
    ]


NOW_LEADS = "You lead the team for order **WOW-0001** now, and every place is taken: "


@pytest.mark.parametrize("what, reads", [
    ("the last one accepts", "Cid accepted the invitation for order **WOW-0001**. The team is complete: "),
    ("an admin gives it to somebody", NOW_LEADS),
    ("it can start with fewer", "The team for order **WOW-0001** can start with 2 boosters, and the gold is split among them. "),
    ("it goes back complete", "Order **WOW-0001** is back to its team, and every place is taken: "),
    ("it goes back", "Order **WOW-0001** is back to building its team. When every place is taken, "),
])
async def test_a_leader_without_a_ticket_reads_where_to_start(
    what, reads, refused_once, changes_hands, web, cog, backend, booster_member, mate, guest,  # noqa: F811
):
    """Of a team that is complete, or has to be again. It said to use /start in a ticket that there was not."""
    plays = {"status": "in_progress", "assembly_status": "in_progress"}
    backend.team |= {"required_boosters": 3, **(plays if what.startswith("it goes back") else {})}
    answered = {"the last one accepts": "invited", "it can start with fewer": "invited"}.get(what, "accepted")
    backend.places += [place(GUEST, "333", "healer", "accepted"), place(MATE, "444", "rdps", answered, delivery="sent")]
    await follow(cog)
    for member in (booster_member, mate):
        member.dms.clear()

    ready = {"assembly_status": "ready", "filled_slots": 3}
    if what == "the last one accepts":
        backend.places[2]["status"] = "accepted"
        backend.team |= ready
        await web("accept", "444", MATE)
    elif what == "an admin gives it to somebody":
        changes_hands(**ready)
        await web("lead", "444", MATE, by="888")
    elif what == "it can start with fewer":
        backend.places[2]["status"] = "reassigned"
        backend.team |= {**ready, "required_boosters": 2, "filled_slots": 2}
        await web("fewer", member_id=None)
    else:
        backend.team |= {"status": "confirmed", **(ready if what.endswith("complete") else {"assembly_status": "assembling"})}
        await web("back", member_id=None)

    how = {"it can start with fewer": "Start it", "it goes back": "start it again"}.get(what, "start it")
    assert told(mate if reads == NOW_LEADS else booster_member) == [f"{reads}{how} in {MINE}."]


@pytest.mark.parametrize("who", ["a new leader", "a member"])
async def test_whoever_joins_the_server_later_reads_the_ticket(
    who, known, changes_hands, web, cog, backend, ticket, mate, fake_guild,  # noqa: F811
):
    del fake_guild.members[444]
    if who == "a new leader":
        changes_hands()
        await web("lead", "444", MATE, by="888")
    else:
        backend.places[2]["status"] = "accepted"
        await web("accept", "444", MATE)
    await follow(cog)
    backend.asked.clear()
    await follow(cog)
    assert [path for _, path, _ in backend.asked] == ["/bot/assembly/teams"]  # nothing to do until they join
    assert mate not in ticket.overwrites

    fake_guild.add_member(mate)
    for _ in range(2):
        await follow(cog)

    assert ticket.overwrites_for(mate).read_messages
    assert len([who for who, _ in ticket.permissions if who is mate]) == 1


@pytest.mark.parametrize("role", [None, "tank"])
async def test_an_admin_changes_the_leader_in_discord(
    role, known, changes_hands, command, backend, ticket, mate, admin, booster_member,  # noqa: F811
):
    def answer():
        changes_hands()
        return 200, {"order_booster_id": MATE, "assembly_status": "assembling"}

    backend.answers[f"/bot/orders/{NUMBER}/leader"] = answer
    choice = SimpleNamespace(value=role) if role else None

    assert await command("leader", admin, mate, choice) == ["Cid leads the team now."]

    asked = next(body for _, path, body in backend.asked if path.endswith("/leader"))
    assert asked == {"booster_discord_id": "444", "role": role, "changed_by_discord_id": "888"}
    assert said(ticket) == ["<@444> leads this team now."]
    assert booster_member not in ticket.overwrites


async def test_only_an_admin_changes_it(known, command, backend, mate, booster_member):  # noqa: F811
    backend.asked.clear()

    assert await command("leader", booster_member, mate, None) == ["You need the Admin role to choose another leader."]

    assert backend.asked == []


@pytest.mark.parametrize("answer, reason", [
    ((409, {"detail": "No place is left for a Tank. Free roles: Healer"}), "No place is left for a Tank. Free roles: Healer"),
    (DOWN, "The server does not answer. Try again, or use the website."),
])
async def test_a_refusal_to_change_it_says_why(answer, reason, known, command, backend, mate, admin):  # noqa: F811
    backend.answers[f"/bot/orders/{NUMBER}/leader"] = answer

    assert await command("leader", admin, mate, None) == [reason]


# ------------------------------------------------------------------- after the start


async def test_an_order_that_goes_back_to_its_team_says_so(
    known, web, backend, ticket, guest, booster_member,  # noqa: F811
):
    backend.places[1]["status"], backend.places[2:] = "active", []
    backend.team |= {"status": "in_progress", "assembly_status": "in_progress", "required_boosters": 2}
    await web("start", member_id=None)
    ticket.sent.clear()
    backend.places[1]["status"] = "reassigned"
    backend.team |= {"status": "confirmed", "assembly_status": "assembling"}

    await web("remove", by="888")

    assert said(ticket) == [
        "Bea was removed from the team.",
        "This order is back to building its team. It starts again when every place is taken.",
    ]
    assert told(guest) == [OUT]
    assert len(told(booster_member)) == 1  # one message, not one for each line


async def test_a_team_that_goes_back_complete_tells_its_leader(known, web, backend, ticket, booster_member):  # noqa: F811
    backend.places[1]["status"], backend.places[2:] = "active", []
    backend.team |= {"status": "in_progress", "assembly_status": "in_progress", "required_boosters": 2}
    await web("start", member_id=None)
    ticket.sent.clear()
    backend.places[1]["status"] = "accepted"
    backend.team |= {"status": "confirmed", "assembly_status": "ready"}

    await web("back", member_id=None)

    assert said(ticket) == [
        "This order is back to its team, and every place is taken. The leader can now use `/start` to begin the boost."
    ]
    assert told(booster_member) == [
        "Order **WOW-0001** is back to its team, and every place is taken: start it with `/start` in its ticket."
    ]


async def test_a_complete_team_that_changes_hands_waits_for_nobody(
    known, web, backend, ticket, mate, booster_member,  # noqa: F811
):
    """Somebody from outside takes the place of the leader of a team that plays."""
    backend.places[1]["status"], backend.places[2:] = "active", []
    backend.team |= {"status": "in_progress", "assembly_status": "in_progress", "required_boosters": 2}
    await web("start", member_id=None)
    ticket.sent.clear()
    backend.places[0]["status"], backend.places[1]["status"] = "reassigned", "accepted"
    backend.places.append(place(MATE, "444", "lead", "active", plays="tank"))
    backend.team |= {"status": "confirmed", "assembly_status": "ready"}

    await web("lead", "444", MATE, by="888")

    assert said(ticket) == [
        "<@444> leads this team now.",
        "This order is back to its team, and every place is taken. The leader can now use `/start` to begin the boost.",
    ]
    assert told(mate) == [
        "You lead the team for order **WOW-0001** now, and every place is taken: start it with `/start` in its ticket."
    ]


@pytest.mark.parametrize("notice", ["arrives", "is lost", "after a restart"])
async def test_a_team_hears_that_its_order_waits_for_a_payment_and_that_it_came(
    notice, web, start, cog, backend, ticket, booster_member,  # noqa: F811
):
    await follow(cog)
    ticket.sent.clear()

    async def pass_by():
        if notice != "is lost":
            await web("back", member_id=None)
        for _ in range(2):
            await follow(cog)

    backend.team |= {"status": "pending"}
    backend.answers["/bot/assembly/teams"] = (200, {"teams": []})
    if notice == "after a restart":
        cog = start()
    await pass_by()

    assert said(ticket) == ["This order waits for its payment. Its team goes on when it is paid."]
    assert told(booster_member) == ["Order **WOW-0001** waits for its payment. Its team goes on when it is paid."]
    ticket.sent.clear()
    booster_member.dms.clear()
    backend.team |= {"status": "confirmed", "assembly_timeout_at": iso_in(3600)}
    del backend.answers["/bot/assembly/teams"]

    await pass_by()

    assert said(ticket) == ["This order is back to building its team. It starts again when every place is taken."]
    assert len(told(booster_member)) == 1


# ------------------------------------------------------------------- the time to build the team


async def test_the_message_of_the_team_shows_its_time(cog, backend, ticket):  # noqa: F811
    until = iso_in(1200)
    backend.team["assembly_timeout_at"] = until

    await follow(cog)

    assert ticket.sent[-1].embed.description.split("\n")[:2] == ["Status: **Assembling**", f"Time limit: {countdown(until)}"]


async def test_more_time_is_said(known, web, backend, ticket, booster_member):  # noqa: F811
    backend.team["assembly_timeout_at"] = until = iso_in(3600)

    await web("time", member_id=None)

    assert said(ticket) == [f"The team has more time to be complete. It ends {countdown(until)}."]
    assert told(booster_member) == [
        f"The team for order **WOW-0001** has more time to be complete. It ends {countdown(until)}."
    ]


async def test_starting_with_fewer_is_said(known, web, backend, ticket, mate, booster_member):  # noqa: F811
    backend.places[2]["status"] = "reassigned"
    backend.team |= {"required_boosters": 2, "assembly_status": "ready", "filled_slots": 2}

    await web("fewer", member_id=None)

    assert said(ticket) == [
        "The invitation of Cid was withdrawn.",
        "The team can start with 2 boosters. The leader can now use `/start` to begin the boost.",
    ]
    assert told(booster_member) == [
        "The team for order **WOW-0001** can start with 2 boosters, and the gold is split among them. "
        "Start it with `/start` in its ticket."
    ]


@pytest.fixture
def late(cog, backend, monkeypatch):  # noqa: F811
    """One pass of the check of the hour, over a team whose time ran out. The API stops listing it once it is told."""
    listed = [{
        "order_id": "o-1", "order_number": NUMBER, "service_name": "Heroic Raid", "required_boosters": 5, "filled_slots": 3,
        "role_breakdown": {"mdps": {"required": 2, "filled": 1}}, "assembly_timeout_at": iso_in(-60),
        "customer_discord_id": "222", "leader_discord_id": "111", "created_at": iso_in(-3600),
    }]

    def told_it():
        listed.clear()
        return 200, {"success": True}

    backend.answers["/bot/assembly/timed-out"] = lambda: (200, {"timed_out": list(listed)})
    backend.answers["/bot/assembly/timeout-notify/o-1"] = told_it

    async def run(**changes):
        for item in listed:
            item.update(changes)
        await cog.check_assembly_timeout_task.coro(cog)
    return run


@pytest.mark.parametrize("filled, choices", [
    (3, "**Give More Time**, **Change Leader** or **Start With Fewer**"),
    (1, "**Give More Time** or **Change Leader**"),
])
async def test_the_leader_and_the_admins_are_called_when_the_time_runs_out(
    filled, choices, late, ticket, booster_member,  # noqa: F811
):
    for _ in range(3):
        await late(filled_slots=filled)

    call, = ticket.sent
    assert call.content == "<@111> <@&40>"
    assert call.embed.title == "⏰ The Team Is Not Complete"
    fields = embed_fields(call.embed)
    assert fields["Team"] == f"{filled} of 5 places taken" and fields["Roles"] == "**Melee DPS**: 1/2"
    assert fields["What an Admin Can Do"] == f"{choices}. `/leader` also changes the leader from here."
    assert fields["On the Website"] == "[The page of the order](https://app.test/admin/orders/o-1)"
    assert told(booster_member) == [
        f"The time to complete the team for order **WOW-0001** ran out with {filled} of 5 boosters. "
        "An admin decides how it goes on."
    ]


async def test_without_a_ticket_the_admins_are_called_in_their_channel(late, fake_guild, booster_member, monkeypatch):  # noqa: F811
    monkeypatch.setattr(Config, "SLA_ALERT_CHANNEL_ID", 60)
    alerts = fake_guild.add_channel(FakeChannel(id=60, name="alerts"))

    await late()

    call, = alerts.sent
    assert call.content == "<@111> <@&40>" and "`/leader`" not in embed_fields(call.embed)["What an Admin Can Do"]
    assert len(told(booster_member)) == 1


@pytest.mark.parametrize("error, tries", [(discord_down, 2), (forbidden, 1)], ids=["it can pass", "not allowed"])
async def test_a_call_that_failed_is_tried_again_if_that_can_help(error, tries, late, ticket, booster_member, monkeypatch):  # noqa: F811
    real, asked = ticket.send, []

    async def send(*args, **kwargs):
        asked.append(args)
        if len(asked) == 1:
            raise error()
        return await real(*args, **kwargs)

    monkeypatch.setattr(ticket, "send", send)

    for _ in range(3):
        await late()

    assert len(asked) == tries
    assert len(told(booster_member)) == 1


async def test_it_is_called_once_even_if_the_api_did_not_hear_it(late, backend, ticket, booster_member):  # noqa: F811
    heard = backend.answers["/bot/assembly/timeout-notify/o-1"]
    backend.answers["/bot/assembly/timeout-notify/o-1"] = DOWN
    await late()
    backend.answers["/bot/assembly/timeout-notify/o-1"] = heard

    for _ in range(2):
        await late()

    assert len(ticket.sent) == 1 and len(told(booster_member)) == 1
    # Another time that runs out is another call.
    backend.answers["/bot/assembly/timed-out"] = (200, {"timed_out": [{
        "order_id": "o-1", "order_number": NUMBER, "service_name": "Heroic Raid", "required_boosters": 5, "filled_slots": 3,
        "role_breakdown": {}, "assembly_timeout_at": iso_in(-1), "customer_discord_id": "222", "leader_discord_id": "111",
        "created_at": iso_in(-3600),
    }]})
    await late()
    assert len(ticket.sent) == 2


# ------------------------------------------------------------------- the order is cancelled


@pytest.fixture
def cancelled(cog, fake_bot, backend, make_order, monkeypatch):  # noqa: F811
    """The check of the cancelled orders, over one with a team that the API has closed already."""
    booster_cog = BoosterCog(fake_bot)
    marked = []

    async def run():
        backend.team |= {"status": "cancelled", "assembly_status": None}
        for each in backend.places:
            if each["status"] == "invited":
                each["status"] = "reassigned"
        order = make_order(
            status="cancelled", required_boosters=3, booster_discord_id="111", discord_channel_id="70", notes=None,
            cancellation_dm_sent=bool(marked), payment_expired=False,
        )

        async def list_orders(**kwargs):
            return [order]

        async def mark_cancellation_dm_sent(order_id):
            marked.append(order_id)
            return True

        monkeypatch.setattr(booster_cog.api, "list_orders", list_orders)
        monkeypatch.setattr(booster_cog.api, "mark_cancellation_dm_sent", mark_cancellation_dm_sent)
        await booster_cog.check_cancellations_task.coro(booster_cog)
        return marked
    return run


@pytest.mark.parametrize("bot", ["hears it", "misses it", "is off"])
async def test_everybody_in_a_cancelled_team_is_told_and_the_invitations_end(
    bot, web, cog, start, cancelled, backend, ticket, guest, mate, booster_member, customer_member,  # noqa: F811
):
    backend.places += [invited(), place(MATE, "444", "rdps", "accepted")]
    await web("invite")
    question, = guest.dm_channel
    for member in (guest, mate, booster_member, customer_member):
        member.dms.clear()
    ticket.sent.clear()
    if bot == "is off":
        start()

    if bot == "hears it":
        backend.team |= {"status": "cancelled", "assembly_status": None}
        backend.places[1]["status"] = "reassigned"
        await web("cancel", member_id=None)
        assert question.view is None  # at once
    marked = await cancelled()
    await cancelled()

    assert (question.content, question.view) == ("🚫 This order was cancelled.", None)
    for member in (booster_member, mate, customer_member):
        message, = member.dms
        assert message["embed"].title == "❌ Order Cancelled" and NUMBER in message["embed"].description
    assert guest.dms == [] and len(marked) == 1
    # The invitations that end with the order are not news for the ticket.
    assert said(ticket) == ["❌ Order Cancelled"]


async def _command_of_an_admin(name, fake_bot, admin, fake_guild, **options) -> None:  # noqa: F811
    """The API does what the command asks for."""
    told = []

    async def answer(content=None, embed=None, **kwargs):
        told.append(content or embed and embed.title)

    async def change_order(*args):
        return {"success": True}

    fake_bot.shared_api.change_order = change_order
    await getattr(AdminCog, name).callback(AdminCog(fake_bot), SimpleNamespace(
        user=admin, guild=fake_guild, response=SimpleNamespace(defer=answer), followup=SimpleNamespace(send=answer),
    ), NUMBER, **options)
    assert told == [None, {"cancel_order": "❌ Order Cancelled", "complete_order": "🏆 Order Completed"}[name]]


async def test_a_team_cancelled_with_the_command_is_told_once(
    cancelled, fake_bot, fake_guild, backend, make_order, ticket, admin, mate, booster_member, customer_member,  # noqa: F811
):
    """The check of the cancelled orders tells everybody and closes the ticket, as when it is done on the web."""
    backend.places.append(place(MATE, "444", "rdps", "accepted"))
    backend.answers[f"/bot/orders/{NUMBER}"] = (200, make_order(
        status="in_progress", required_boosters=3, booster_discord_id="111", discord_channel_id="70",
    ))

    await _command_of_an_admin("cancel_order", fake_bot, admin, fake_guild, reason="The raid is full")
    for _ in range(2):
        await cancelled()

    for member in (booster_member, mate, customer_member):
        assert [message["embed"].title for message in member.dms] == ["❌ Order Cancelled"]
    assert said(ticket) == ["❌ Order Cancelled"]


async def test_the_command_that_completes_an_order_leaves_the_rest_to_its_notice(
    fake_bot, fake_guild, backend, make_order, ticket, admin, customer_member,  # noqa: F811
):
    """The notice asks the customer for their opinion, and keeps the ticket open for the payouts."""
    backend.answers[f"/bot/orders/{NUMBER}"] = (200, make_order(
        status="in_progress", required_boosters=3, booster_discord_id="111", discord_channel_id="70",
    ))

    await _command_of_an_admin("complete_order", fake_bot, admin, fake_guild)

    assert customer_member.dms == [] and ticket.sent == [] and not ticket.deleted


async def test_a_cancelled_team_that_could_not_be_read_is_told_later(cancelled, backend, mate):  # noqa: F811
    backend.places.append(place(MATE, "444", "rdps", "accepted"))
    backend.answers[f"/bot/orders/{NUMBER}/group"] = DOWN
    assert await cancelled() == [] and mate.dms == []

    del backend.answers[f"/bot/orders/{NUMBER}/group"]
    assert len(await cancelled()) == 1 and len(mate.dms) == 1


@pytest.mark.parametrize("status, shown", [("cancelled", "Cancelled"), ("pending", "Pending")])
async def test_a_team_that_nobody_builds_any_more_is_read_a_last_time(
    status, shown, web, cog, backend, guest, ticket,  # noqa: F811
):
    """Nobody told it, and the list of the teams does not have it any more."""
    backend.places.append(invited())
    await web("invite")
    backend.places[1]["status"] = "reassigned"
    backend.team |= {"status": status, "assembly_status": None if status == "cancelled" else "assembling"}
    backend.answers["/bot/assembly/teams"] = (200, {"teams": []})

    await follow(cog)
    backend.asked.clear()
    await follow(cog)

    assert guest.dm_channel[0].view is None
    page = next(message for message in ticket.sent if message.embed)
    assert page.embed.description.startswith(f"Status: **{shown}**")
    assert [path for _, path, _ in backend.asked] == ["/bot/assembly/teams"]


# ------------------------------------------------------------------- the progress of the order


@pytest.fixture
def progress(booster_cog, fake_bot, fake_guild, backend, make_order, ticket, monkeypatch):  # noqa: F811
    booster_cog.api = fake_bot.shared_api
    order = make_order(status="in_progress", required_boosters=3, booster_discord_id="111", discord_channel_id="70")
    backend.answers[f"/bot/orders/{NUMBER}"] = (200, order)

    async def run(user):
        heard = []
        await BoosterCog.post_progress.callback(booster_cog, _interaction(user, fake_guild, heard), NUMBER, "Half way", 50)
        return heard
    return run


async def test_anybody_in_the_team_posts_how_it_goes(progress, backend, guest, ticket):  # noqa: F811
    """The API decides who is in it: the bot does not say no before asking."""
    backend.answers[f"/bot/orders/{NUMBER}/progress"] = (200, {"success": True})

    assert await progress(guest) == [f"Your progress update of order **{NUMBER}** is posted."]

    assert backend.asked[-1][2]["booster_discord_id"] == "333"
    assert said(ticket) == ["📊 Progress Update"]


async def test_whoever_is_not_in_it_reads_why(progress, backend, guest, ticket):  # noqa: F811
    backend.answers[f"/bot/orders/{NUMBER}/progress"] = (403, {"detail": "Not assigned to this order"})

    assert await progress(guest) == ["Not assigned to this order"]

    assert ticket.sent == []


def test_the_command_offers_the_roles_of_the_web():
    choices = {choice.value: choice.name for choice in RecruitmentCog.leader.get_parameter("role").choices}
    assert choices == {"tank": "Tank", "healer": "Healer", "mdps": "Melee DPS", "rdps": "Ranged DPS"}
