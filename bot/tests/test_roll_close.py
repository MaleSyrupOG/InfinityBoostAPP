"""A solo roll ends on Discord with a winner who still has to accept. The ticket waits for that answer."""
import asyncio
import json
from types import SimpleNamespace

import discord
import pytest

import webhook_handlers
from cogs.tickets import build_order_assigned_embed, build_pending_dm_embed
from config import Config
from tests.fakes import FakeMember, FakeMessage, embed_fields
from webhook_server import create_webhook_app

NUMBER = "WOW-0001"
WINNER = "111"


def pending_result():
    """What the API answers when it closes a solo round."""
    return {
        "order_number": NUMBER,
        "winner": {"discord_id": WINNER, "username": "Ana", "roll_value": 87},
        "all_rolls": [
            {"discord_id": WINNER, "username": "Ana", "roll_value": 87},
            {"discord_id": "333", "username": "Ben", "roll_value": 12},
        ],
        "status": "confirmed",
        "required_boosters": 1,
        "assembly_status": None,
        "pending_acceptance": True,
        "invitation_expires_at": "2026-12-26T10:30:00",
    }


@pytest.fixture
def pending(make_order):
    """The order while its winner has not answered."""
    return make_order(
        status="confirmed", booster_id="b-1", booster_discord_id=WINNER,
        pending_acceptance=True, invitation_expires_at="2026-12-26T10:30:00",
    )


@pytest.fixture
def accepted(make_order):
    """The same order once the winner accepted on the web."""
    return make_order(status="in_progress", booster_id="b-1", booster_discord_id=WINNER)


@pytest.fixture
def send(monkeypatch, fake_bot):
    """Post a payload to a webhook handler the way the backend does."""
    monkeypatch.setattr(webhook_handlers, "_bot", fake_bot)
    monkeypatch.setattr(Config, "BOT_API_KEY", "test-key")

    async def post(handler, key="test-key", **payload):
        async def body():
            return {"order_number": NUMBER, **payload}

        response = await handler(SimpleNamespace(headers={"X-Bot-Key": key}, json=body))
        return response.status, json.loads(response.body)

    return post


def list_confirmed(fake_api, *orders):
    fake_api.responses["list_orders"] = lambda status=None, **kwargs: list(orders) if status == "confirmed" else []


async def check_orders(cog):
    """One pass of the 15-second order check."""
    await cog.check_orders_task.coro(cog)


def discord_down():
    return discord.HTTPException(SimpleNamespace(status=500, reason="Server Error"), "try again")


# ------------------------------------------------------------------ closing


def test_pending_dm_tells_the_winner_to_accept(make_order):
    embed = build_pending_dm_embed(make_order())

    assert embed.title == "🎉 You won the roll!"
    assert embed.description == (
        "You won the roll for order **WOW-0001**. "
        "Accept it within 30 minutes or it goes back to the queue."
    )
    assert embed_fields(embed) == {
        "Service": "Mythic+ 10",
        "Your Earnings": "65,000g",
        "Character": "Thrall-Draenor",
        "Accept or decline": "[Open your assigned orders](https://app.test/booster/assigned)",
    }
    assert embed.footer.text == "Order WOW-0001"


async def test_solo_winner_is_announced_as_pending_acceptance(
    booster_cog, fake_api, fake_guild, make_order, make_roll_view, booster_member, customer_member, no_sleep,
):
    view = make_roll_view(make_order())
    announcement = FakeMessage(content="Ana rolled 87")
    view.roll_messages.append(announcement)
    fake_api.responses["end_roll"] = pending_result()

    await view.finish_roll(fake_guild, 0)
    await asyncio.gather(*booster_cog._cleanup_tasks)

    assert fake_guild.created == []
    assert fake_api.called("update_order") == []
    edit = view.message.edits[-1]
    assert all(child.disabled for child in edit["view"].children)
    embed = edit["embed"]
    assert embed.title == "🎲 Roll Won: WOW-0001"
    assert embed.description == "**Ana** won the roll with **87**. Pending acceptance."
    assert embed.footer.text == "The winner has 30 minutes to accept."
    assert embed_fields(embed) == {
        "Service": "Mythic+ 10",
        "Region": "EU",
        "Winner": "<@111> (🎲 87)",
        "All Rolls": "🏆 Ana: **87**\n🎲 Ben: **12**",
    }
    assert [dm["embed"].footer.text for dm in booster_member.dms] == ["Order WOW-0001"]
    # The customer has no booster yet.
    assert customer_member.dms == []
    # The roll message stays while the answer is missing; the "X rolled" lines go after 20 s.
    assert view.message.deleted is False
    assert announcement.deleted is True
    assert 20 in no_sleep


async def test_check_orders_leaves_a_pending_winner_alone(booster_cog, fake_api, fake_guild, pending):
    list_confirmed(fake_api, pending)

    await check_orders(booster_cog)

    assert fake_guild.created == []
    assert fake_api.called("update_order") == []
    assert fake_api.called("start_roll") == []
    assert NUMBER not in booster_cog.posted_orders


async def test_roll_closed_on_the_web_opens_no_ticket_for_a_pending_winner(
    send, booster_cog, fake_api, fake_guild, pending, booster_member,
):
    fake_api.responses["get_order"] = pending

    answer = await send(webhook_handlers.handle_roll_winner, winner_discord_id=WINNER, roll_value=87)

    assert answer == (200, {"success": True, "ticket_channel_id": None, "pending_acceptance": True})
    assert fake_guild.created == []
    assert fake_api.called("update_order") == []
    assert [dm["embed"].description for dm in booster_member.dms] == [build_pending_dm_embed(pending).description]


async def test_a_closing_notice_that_arrives_after_the_acceptance_opens_no_ticket(
    send, booster_cog, fake_api, fake_guild, accepted, booster_member,
):
    # The acceptance has its own notice. Both opening a ticket would leave two.
    fake_api.responses["get_order"] = accepted

    answer = await send(webhook_handlers.handle_roll_winner, winner_discord_id=WINNER, roll_value=87)

    assert answer == (200, {"success": True, "ticket_channel_id": None, "pending_acceptance": False})
    assert fake_guild.created == []
    assert booster_member.dms == []


async def test_roll_closed_on_the_web_opens_the_ticket_of_a_team_leader(
    send, booster_cog, fake_api, fake_guild, make_order, booster_member,
):
    fake_api.responses["get_order"] = make_order(status="confirmed", required_boosters=4)

    status, body = await send(webhook_handlers.handle_roll_winner, winner_discord_id=WINNER, roll_value=87)

    ticket = fake_guild.created[0]["channel"]
    assert (status, body["ticket_channel_id"]) == (200, str(ticket.id))
    assert booster_member.dms[0]["embed"].description == "You have been assigned to order **WOW-0001**"


# ---------------------------------------------------------------- accepting


async def test_find_roll_message_scans_the_orders_channel(booster_cog, orders_channel):
    # After a restart no view is left in memory: the channel is all there is.
    await orders_channel.send(embed=build_order_assigned_embed("WOW-0009", "Ben"))
    wanted = await orders_channel.send(embed=build_order_assigned_embed("WOW-0005", "Ana"))
    copied = await orders_channel.send(embed=build_order_assigned_embed("WOW-0005", "Ana"))
    copied.author = FakeMember(444, "Someone else")
    await orders_channel.send("a plain message")

    assert await booster_cog.find_roll_message("WOW-0005") is wanted
    assert await booster_cog.find_roll_message("WOW-0404") is None


async def test_accepted_assignment_opens_the_ticket_once(
    booster_cog, fake_api, fake_guild, orders_channel, accepted, booster_member, customer_member,
):
    fake_api.responses["get_order"] = accepted
    roll_message = await orders_channel.send(embed=discord.Embed(title="🎲 Roll Won: WOW-0001"))

    assert await booster_cog.on_assignment_update(NUMBER, "accepted", WINNER) is True
    assert await booster_cog.on_assignment_update(NUMBER, "accepted", WINNER) is True
    await asyncio.gather(*booster_cog._cleanup_tasks)

    assert [created["name"] for created in fake_guild.created] == ["order-wow-0001"]
    ticket = fake_guild.created[0]["channel"]
    assert fake_api.called("update_order") == [((NUMBER, {"discord_channel_id": str(ticket.id)}), {})]
    assert [dm["embed"].title for dm in booster_member.dms] == ["🎯 Order Ready to Start!"]
    dm = booster_member.dms[0]["embed"]
    assert dm.description == "You accepted order **WOW-0001**. It is now in progress."
    assert embed_fields(dm)["Your Earnings"] == "65,000g"
    assert embed_fields(dm)["Ticket"] == f"Go to {ticket.mention}"
    # The backend already writes to the customer when a booster accepts. The bot
    # only calls them into the ticket.
    assert customer_member.dms == []
    assert customer_member.mention in ticket.sent[-1].content

    assert roll_message.edits[-1]["view"] is None
    assert roll_message.embed.title == "🎉 Order Assigned: WOW-0001"
    assert roll_message.embed.description == "**Ana** accepted the order."
    assert embed_fields(roll_message.embed) == {"Ticket": ticket.mention}
    assert roll_message.deleted is True


async def test_two_notices_at_the_same_time_open_one_ticket(booster_cog, fake_api, fake_guild, accepted, monkeypatch):
    # The backend repeats the notice when the first answer takes too long.
    create = fake_guild.create_text_channel

    async def slow_create(**kwargs):
        await asyncio.sleep(1)
        return await create(**kwargs)

    monkeypatch.setattr(fake_guild, "create_text_channel", slow_create)
    fake_api.responses["get_order"] = accepted

    await asyncio.gather(*(booster_cog.on_assignment_update(NUMBER, "accepted", WINNER) for _ in range(2)))

    assert len(fake_guild.created) == 1


@pytest.mark.parametrize("linked", [True, False])
async def test_a_notice_repeated_after_a_restart_opens_no_second_ticket(
    linked, booster_cog, fake_api, fake_guild, orders_channel, accepted, booster_member, customer_member,
):
    ticket = await fake_guild.create_text_channel(name="order-wow-0001")
    fake_api.responses["get_order"] = {**accepted, "discord_channel_id": str(ticket.id) if linked else None}
    roll_message = await orders_channel.send(embed=discord.Embed(title="🎲 Roll Won: WOW-0001"))

    assert await booster_cog.on_assignment_update(NUMBER, "accepted", WINNER) is True

    assert len(fake_guild.created) == 1
    assert roll_message.embed.title == "🎉 Order Assigned: WOW-0001"
    # A ticket the order does not know about is an attempt that failed halfway: it is
    # finished now, and that includes calling the customer into it.
    assert fake_api.called("update_order") == (
        [] if linked else [((NUMBER, {"discord_channel_id": str(ticket.id)}), {})]
    )
    assert len(booster_member.dms) == (0 if linked else 1)
    assert [customer_member.mention in (message.content or "") for message in ticket.sent] == (
        [] if linked else [False, True]
    )


async def test_a_winner_who_is_not_in_the_server_gets_no_ticket(
    booster_cog, fake_api, fake_guild, orders_channel, accepted,
):
    del fake_guild.members[int(WINNER)]
    fake_api.responses["get_order"] = accepted
    roll_message = await orders_channel.send(embed=discord.Embed(title="🎲 Roll Won: WOW-0001"))

    # Asking again would not bring them in.
    assert await booster_cog.on_assignment_update(NUMBER, "accepted", WINNER) is True
    await asyncio.gather(*booster_cog._cleanup_tasks)

    assert fake_guild.created == []
    # They accepted all the same: the channel must not go on asking them to.
    assert roll_message.embed.title == "🎉 Order Assigned: WOW-0001"
    assert roll_message.embed.description == "**The winner** accepted the order."
    assert roll_message.deleted is True


@pytest.mark.parametrize("change", [{"status": "cancelled"}, {"booster_discord_id": "333"}])
async def test_a_late_notice_opens_nothing_once_the_order_moved_on(
    change, booster_cog, fake_api, fake_guild, accepted, booster_member,
):
    fake_api.responses["get_order"] = {**accepted, **change}

    assert await booster_cog.on_assignment_update(NUMBER, "accepted", WINNER) is True

    assert fake_guild.created == []
    assert booster_member.dms == []


@pytest.mark.parametrize("missing", ["guild", "order"])
async def test_a_notice_the_bot_could_not_attend_can_be_repeated(
    missing, booster_cog, fake_api, fake_bot, fake_guild, accepted, monkeypatch,
):
    if missing == "guild":
        fake_api.responses["get_order"] = accepted
        monkeypatch.setattr(fake_bot, "guild", SimpleNamespace(id=0))

    assert await booster_cog.on_assignment_update(NUMBER, "accepted", WINNER) is False

    fake_api.responses["get_order"] = accepted
    monkeypatch.setattr(fake_bot, "guild", fake_guild)
    assert await booster_cog.on_assignment_update(NUMBER, "accepted", WINNER) is True
    assert len(fake_guild.created) == 1


async def test_a_ticket_discord_refused_is_tried_again(booster_cog, fake_api, fake_guild, accepted, monkeypatch):
    fake_api.responses["get_order"] = accepted
    create = fake_guild.create_text_channel

    async def fail(**kwargs):
        raise discord_down()

    monkeypatch.setattr(fake_guild, "create_text_channel", fail)
    with pytest.raises(discord.HTTPException):
        await booster_cog.on_assignment_update(NUMBER, "accepted", WINNER)

    monkeypatch.setattr(fake_guild, "create_text_channel", create)
    assert await booster_cog.on_assignment_update(NUMBER, "accepted", WINNER) is True
    assert len(fake_guild.created) == 1


async def test_a_notice_still_being_attended_is_not_taken_for_done(
    booster_cog, fake_api, fake_guild, pending, accepted, monkeypatch,
):
    # discord.py insists for some 25 seconds before it gives up. The backend repeats
    # the notice, and the order check passes by, before that.
    list_confirmed(fake_api, pending)
    await check_orders(booster_cog)
    list_confirmed(fake_api)
    fake_api.responses["get_order"] = accepted
    create = fake_guild.create_text_channel
    insisting, given_up = asyncio.Event(), asyncio.Event()

    async def fail_in_the_end(**kwargs):
        insisting.set()
        await given_up.wait()
        raise discord_down()

    monkeypatch.setattr(fake_guild, "create_text_channel", fail_in_the_end)
    first = asyncio.create_task(booster_cog.on_assignment_update(NUMBER, "accepted", WINNER))
    await insisting.wait()
    repeated = await booster_cog.on_assignment_update(NUMBER, "accepted", WINNER)
    await check_orders(booster_cog)
    given_up.set()
    with pytest.raises(discord.HTTPException):
        await first
    assert repeated is False

    monkeypatch.setattr(fake_guild, "create_text_channel", create)
    await check_orders(booster_cog)
    await check_orders(booster_cog)

    assert [created["name"] for created in fake_guild.created] == ["order-wow-0001"]


async def test_a_roll_message_that_cannot_be_edited_does_not_undo_the_ticket(
    booster_cog, fake_api, fake_guild, accepted, monkeypatch,
):
    fake_api.responses["get_order"] = accepted

    async def fail(order_number):
        raise discord_down()

    monkeypatch.setattr(booster_cog, "find_roll_message", fail)

    assert await booster_cog.on_assignment_update(NUMBER, "accepted", WINNER) is True
    assert await booster_cog.on_assignment_update(NUMBER, "accepted", WINNER) is True
    assert len(fake_guild.created) == 1


# --------------------------------------------------------------- the webhook


def test_the_bot_serves_the_assignment_webhook():
    routes = {(route.method, route.resource.canonical): route.handler for route in create_webhook_app().router.routes()}

    assert routes[("POST", "/webhook/assignment-update")] is webhook_handlers.handle_assignment_update


async def test_assignment_webhook_dispatches_to_the_cog(send, booster_cog):
    seen = []

    async def on_assignment_update(order_number, action, booster_discord_id):
        seen.append((order_number, action, booster_discord_id))
        return True

    booster_cog.on_assignment_update = on_assignment_update
    handler = webhook_handlers.handle_assignment_update

    assert await send(handler, action="accepted", booster_discord_id=WINNER) == (200, {"success": True})
    assert (await send(handler, action="promoted", booster_discord_id=WINNER))[0] == 400
    assert (await send(handler, action="accepted", booster_discord_id="Ana"))[0] == 400
    assert (await send(handler, action="accepted", booster_discord_id=WINNER, key="wrong"))[0] == 401
    assert seen == [(NUMBER, "accepted", WINNER)]


@pytest.mark.parametrize("missing", ["guild", "cog", "order"])
async def test_assignment_webhook_asks_for_the_notice_again_when_it_cannot_attend_it(
    missing, send, booster_cog, fake_api, fake_bot, fake_guild, accepted, monkeypatch,
):
    if missing != "order":
        fake_api.responses["get_order"] = accepted
    if missing == "guild":
        monkeypatch.setattr(fake_bot, "get_guild", lambda guild_id: None)
    if missing == "cog":
        del fake_bot.cogs["BoosterCog"]

    # A 200 would tell the backend that the ticket is open.
    status, _ = await send(webhook_handlers.handle_assignment_update, action="accepted", booster_discord_id=WINNER)

    assert status == 503
    assert fake_guild.created == []


# ------------------------------------------------------- when the notice is lost


async def _seen_in_the_order_check(cog, fake_api, pending, **_):
    list_confirmed(fake_api, pending)
    await check_orders(cog)


async def _closed_by_the_bot(cog, fake_api, pending, make_roll_view, make_order, fake_guild, **_):
    fake_api.responses["end_roll"] = pending_result()
    await make_roll_view(make_order()).finish_roll(fake_guild, 0)


async def _closed_on_the_web(cog, fake_api, pending, send, **_):
    fake_api.responses["get_order"] = pending
    await send(webhook_handlers.handle_roll_winner, winner_discord_id=WINNER, roll_value=87)


@pytest.mark.parametrize("become_pending", [_seen_in_the_order_check, _closed_by_the_bot, _closed_on_the_web])
async def test_the_order_check_opens_the_ticket_of_a_lost_acceptance(
    become_pending, booster_cog, fake_api, fake_guild, pending, accepted, make_roll_view, make_order, send,
):
    await become_pending(
        booster_cog, fake_api, pending,
        make_roll_view=make_roll_view, make_order=make_order, fake_guild=fake_guild, send=send,
    )
    assert fake_guild.created == []

    list_confirmed(fake_api)
    fake_api.responses["get_order"] = accepted
    await check_orders(booster_cog)
    await check_orders(booster_cog)

    assert [created["name"] for created in fake_guild.created] == ["order-wow-0001"]


async def test_the_order_check_opens_no_ticket_it_was_not_waiting_for(booster_cog, fake_api, fake_guild, accepted):
    # Orders from before this process, or started by hand, are not the bot's to open.
    fake_api.responses["list_orders"] = lambda status=None, **kwargs: [accepted] if status == "in_progress" else []
    fake_api.responses["get_order"] = accepted

    await check_orders(booster_cog)

    assert fake_guild.created == []


async def test_a_winner_who_did_not_accept_gets_no_ticket(booster_cog, fake_api, fake_guild, pending, make_order):
    list_confirmed(fake_api, pending)
    await check_orders(booster_cog)

    list_confirmed(fake_api)
    fake_api.responses["get_order"] = make_order(status="confirmed")
    await check_orders(booster_cog)
    await check_orders(booster_cog)

    assert fake_guild.created == []
    assert len(fake_api.called("get_order")) == 1  # forgotten: it is no longer asked about


@pytest.mark.parametrize("change", [
    {"status": "cancelled"},
    {"status": "in_progress", "booster_id": "b-2", "booster_discord_id": "333"},
    {"status": "confirmed", "booster_id": "b-2", "booster_discord_id": "333", "pending_acceptance": False},
], ids=["cancelled", "started with another", "given to another"])
async def test_the_roll_message_stops_waiting_when_the_order_moves_on(
    change, booster_cog, fake_api, fake_guild, orders_channel, pending,
):
    list_confirmed(fake_api, pending)
    await check_orders(booster_cog)
    roll_message = await orders_channel.send(embed=discord.Embed(title="🎲 Roll Won: WOW-0001"))

    list_confirmed(fake_api)
    fake_api.responses["get_order"] = {**pending, "pending_acceptance": False, **change}
    await check_orders(booster_cog)
    await check_orders(booster_cog)
    await asyncio.gather(*booster_cog._cleanup_tasks)

    assert fake_guild.created == []
    assert len(roll_message.edits) == 1
    assert roll_message.view is None
    assert roll_message.embed.title == "🎲 Roll Closed: WOW-0001"
    assert roll_message.embed.description == "The winner no longer has to accept this order."
    assert roll_message.deleted is True


async def test_the_message_of_a_new_round_is_left_alone(booster_cog, fake_api, orders_channel, pending, make_order):
    list_confirmed(fake_api, pending)
    await check_orders(booster_cog)
    roll_message = await orders_channel.send(embed=discord.Embed(title="Order Available: WOW-0001"))

    list_confirmed(fake_api)
    fake_api.responses["get_order"] = make_order(status="rolling")
    await check_orders(booster_cog)

    assert roll_message.edits == []


async def test_an_acceptance_is_not_forgotten_while_it_cannot_be_attended(
    booster_cog, fake_api, fake_guild, pending, accepted, make_order, orders_channel, monkeypatch,
):
    list_confirmed(fake_api, pending)
    await check_orders(booster_cog)
    create = fake_guild.create_text_channel

    async def fail(**kwargs):
        raise discord_down()

    # The API does not answer, and then Discord does not. Neither stops the other orders.
    fake_api.responses["start_roll"] = {"roll_ends_at": "2030-01-01T01:00:00", "booster_earnings": 65000}
    list_confirmed(fake_api, make_order(order_number="WOW-0002", status="confirmed"))
    await check_orders(booster_cog)
    monkeypatch.setattr(fake_guild, "create_text_channel", fail)
    fake_api.responses["get_order"] = accepted
    list_confirmed(fake_api, make_order(order_number="WOW-0003", status="confirmed"))
    await check_orders(booster_cog)
    assert fake_guild.created == []
    assert [message.embed.title for message in orders_channel.sent] == [
        "Order Available: WOW-0002", "Order Available: WOW-0003",
    ]

    monkeypatch.setattr(fake_guild, "create_text_channel", create)
    await check_orders(booster_cog)

    assert [created["name"] for created in fake_guild.created] == ["order-wow-0001"]
