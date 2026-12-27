"""Discord follows the backend's roll state: an open round is painted, a closed one ends once."""
import asyncio
import json
from types import SimpleNamespace

import discord
import pytest

import webhook_handlers
from config import Config
from roll_embed import countdown, empty_roll_state
from tests.fakes import FakeMessage, embed_fields, forbidden, iso_in
from webhook_server import create_webhook_app

NUMBER = "WOW-0001"
ANA = {"discord_id": "111", "username": "Ana", "roll_value": 87}
BEN = {"discord_id": "333", "username": "Ben", "roll_value": 12}
BOOSTER = {"discord_id": "111", "username": "Ana"}


def open_state(**changes) -> dict:
    return {
        **empty_roll_state({"order_number": NUMBER}), "roll_ends_at": "2030-01-01T01:00:00", **changes,
    }


def closed(**changes) -> dict:
    return open_state(**{"status": "confirmed", "closed": True, "roll_ends_at": None, **changes})


def won(**changes) -> dict:
    return closed(**{"rolls": [ANA, BEN], "winner": ANA, "booster": BOOSTER, **changes})


def pending(**changes) -> dict:
    return won(pending_acceptance=True, invitation_expires_at=iso_in(1800), **changes)


def assigned_by_hand(**changes) -> dict:
    return closed(**{"status": "in_progress", "booster": BOOSTER, **changes})


def list_orders(fake_api, rolling=(), confirmed=()):
    answers = {"rolling": list(rolling), "confirmed": list(confirmed)}
    fake_api.responses["list_orders"] = lambda status=None, **kwargs: answers.get(status, [])


def order_in(state) -> dict:
    """What the API says of the order itself in that state: both answers come from the same row."""
    return {
        "status": state["status"], "required_boosters": state["required_boosters"],
        "booster_discord_id": state["booster"]["discord_id"] if state["booster"] else None,
        "pending_acceptance": state["pending_acceptance"], "invitation_expires_at": state["invitation_expires_at"],
    }


async def check_orders(cog):
    """One pass of the 15-second order check."""
    await cog.check_orders_task.coro(cog)


async def tell(cog, state):
    """The backend sends a state, and answers the same when the bot asks for it."""
    cog.api.responses["get_order_rolls"] = state
    return await cog.apply_roll_state(state)


async def cleaned(cog):
    """The channel once the 20-second deletions are done."""
    await asyncio.gather(*cog._cleanup_tasks)


def discord_down():
    return discord.HTTPException(SimpleNamespace(status=500, reason="Server Error"), "try again")


@pytest.fixture
def offered(orders_channel, booster_cog, make_order):
    """A round published in the channel, with its live view or as a restart left it."""
    async def publish(with_view=True, **changes):
        order = make_order(**changes)
        async with booster_cog._publish_lock:
            message = await booster_cog.post_order_for_roll(booster_cog.bot.guild, order)
        if not with_view:
            booster_cog._active_roll_views.clear()
        return message
    return publish


# ---------------------------------------------------------------- open rounds


async def test_a_roll_made_on_the_web_updates_the_message(booster_cog, offered):
    message = await offered()

    await booster_cog.apply_roll_state(open_state(rolls=[ANA]))

    assert embed_fields(message.embed)["🎲 Current Rolls"] == "🥇 Ana: **87**"
    assert message.view is booster_cog._active_roll_views[NUMBER]


async def test_a_round_opened_on_the_web_is_published_with_its_rolls(
    booster_cog, fake_api, orders_channel, make_order,
):
    fake_api.responses["get_order"] = make_order()

    await booster_cog.apply_roll_state(open_state(rolls=[ANA]))

    message, = orders_channel.sent
    assert message.content == "<@&50>"
    assert embed_fields(message.embed)["🎲 Current Rolls"] == "🥇 Ana: **87**"
    assert message.edits == []
    assert fake_api.called("start_roll") == []


async def test_a_state_that_arrives_late_does_not_take_rolls_away(booster_cog, offered):
    message = await offered()
    await booster_cog.apply_roll_state(open_state(rolls=[ANA, BEN]))

    await booster_cog.apply_roll_state(open_state(rolls=[ANA]))
    assert "Ben" in embed_fields(message.embed)["🎲 Current Rolls"]

    # Another deadline is another moment of the round, or a new one: that one is shown.
    await booster_cog.apply_roll_state(open_state(rolls=[ANA], roll_ends_at="2030-01-01T02:00:00"))
    assert "Ben" not in embed_fields(message.embed)["🎲 Current Rolls"]


async def test_an_open_round_the_list_left_out_is_not_painted_again(booster_cog, fake_api, offered):
    """The list has a limit. What is missing from it is read again on every check, and may be just the same."""
    message = await offered()
    list_orders(fake_api)
    fake_api.responses["get_order_rolls"] = open_state(roll_ends_at=None)

    for _ in range(3):
        await check_orders(booster_cog)
    assert message.edits == []
    assert fake_api.called("list_orders")[0] == ((), {"status": "rolling", "limit": 200})

    fake_api.responses["get_order_rolls"] = open_state(roll_ends_at=None, rolls=[ANA])
    for _ in range(3):
        await check_orders(booster_cog)
    assert len(message.edits) == 1
    assert booster_cog._active_roll_views[NUMBER] is message.view


async def test_nothing_paints_a_round_as_open_after_it_closed(booster_cog, fake_api, offered, make_order):
    message = await offered()
    view = message.view
    fake_api.responses["get_order"] = make_order(status="confirmed")
    fake_api.responses["get_order_rolls"] = pending()
    editing, go_on = asyncio.Event(), asyncio.Event()
    edit = message.edit

    async def slow_edit(**kwargs):
        editing.set()
        await go_on.wait()
        return await edit(**kwargs)

    # The closure arrives while the last roll is still being painted.
    message.edit = slow_edit
    painting = asyncio.create_task(booster_cog.apply_roll_state(open_state(rolls=[ANA])))
    await editing.wait()
    closing = asyncio.create_task(booster_cog.apply_roll_state(pending()))
    late = asyncio.create_task(booster_cog.apply_roll_state(open_state(rolls=[ANA, BEN])))
    go_on.set()
    await asyncio.gather(painting, closing, late)

    assert message.embed.title == "🎲 Roll Won: WOW-0001"
    assert all(child.disabled for child in view.children) and view.is_finished()
    assert booster_cog._active_roll_views == {}


# -------------------------------------------------------------- closed rounds


async def test_a_solo_winner_is_asked_to_accept_once(
    booster_cog, fake_api, fake_guild, offered, booster_member, customer_member, make_order,
):
    message = await offered()
    view = message.view
    announcement = FakeMessage(content="Ana rolled 87")
    view.roll_messages.append(announcement)
    state = pending()

    await tell(booster_cog, state)
    # Repeated, with the order at hand: only the record of what was told stops it.
    fake_api.responses["get_order"] = make_order(status="confirmed", booster_id="b-1")
    await tell(booster_cog, state)
    await cleaned(booster_cog)

    assert message.embed.title == "🎲 Roll Won: WOW-0001"
    assert all(child.disabled for child in message.edits[-1]["view"].children)
    assert len(message.edits) == 1
    assert [dm["embed"].footer.text for dm in booster_member.dms] == ["Order WOW-0001"]
    # The time comes from this round: the order the message was made from does not know it.
    assert countdown(state["invitation_expires_at"]) in booster_member.dms[0]["embed"].description
    # Nobody has accepted: no ticket, and nothing for the customer.
    assert fake_guild.created == [] and customer_member.dms == []
    assert fake_api.called("update_order") == [] and fake_api.called("end_roll") == []
    # The message stays while the answer is missing. The "X rolled" lines go.
    assert message.deleted is False and announcement.deleted is True


async def test_a_winner_with_closed_dms_is_called_in_the_channel(
    booster_cog, orders_channel, offered, booster_member,
):
    await offered()
    booster_member.dm_error = forbidden()
    state = pending()

    await tell(booster_cog, state)

    ping = orders_channel.sent[-1]
    assert ping.content == (
        "<@111> You won the roll for order **WOW-0001**. Accept it before it goes back to the queue "
        f"{countdown(state['invitation_expires_at'])}: https://app.test/booster/assigned"
    )
    # An embed edited in place notifies nobody. The call goes away with the invitation.
    mentions = ping.sent_with["allowed_mentions"].to_dict()
    assert (mentions["parse"], mentions["users"]) == ([], [111])
    assert 1790 < ping.sent_with["delete_after"] <= 1800


async def test_a_team_leader_gets_the_ticket_once(
    booster_cog, fake_api, fake_guild, offered, booster_member, customer_member, make_order,
):
    message = await offered(required_boosters=4, booster_earnings=16250)
    state = won(required_boosters=4)

    await tell(booster_cog, state)
    fake_api.responses["get_order"] = make_order(status="confirmed", required_boosters=4)
    await tell(booster_cog, state)
    await cleaned(booster_cog)

    assert [created["name"] for created in fake_guild.created] == ["order-wow-0001"]
    ticket = fake_guild.created[0]["channel"]
    assert fake_api.called("update_order") == [((NUMBER, {"discord_channel_id": str(ticket.id)}), {})]
    assert message.embed.title == "🎉 Order Assigned: WOW-0001"
    assert message.embed.description == "**Ana** won with a roll of **87**!"
    assert embed_fields(message.embed)["All Rolls"] == "🏆 Ana: **87**\n🎲 Ben: **12**"
    assert embed_fields(message.embed)["Ticket"] == ticket.mention
    assert message.deleted is True

    leader_dm, = booster_member.dms
    assert leader_dm["embed"].title == "🎉 You won the roll!"
    assert leader_dm["embed"].description == "You have been assigned to order **WOW-0001**"
    assert embed_fields(leader_dm["embed"])["Your Earnings"] == "16,250g"
    assert "requires **4** boosters" in embed_fields(leader_dm["embed"])["Group Order"]
    assert embed_fields(leader_dm["embed"])["Ticket"] == f"Go to {ticket.mention}"
    customer_dm, = customer_member.dms
    assert customer_dm["embed"].title == "Booster Assigned!"
    assert customer_dm["embed"].description == "**Ana** has been assigned to your order **WOW-0001**"


@pytest.mark.parametrize("listed, now", [(1, 4), (4, 1)], ids=["a team now", "one booster now"])
async def test_the_boosters_corrected_before_the_roll_are_the_ones_that_count(
    listed, now, booster_cog, fake_api, fake_guild, orders_channel, booster_member, make_order,
):
    """The bot closes the payment ticket for half a minute between reading the order and opening its roll."""
    list_orders(fake_api, confirmed=[make_order(status="confirmed", required_boosters=listed)])
    fake_api.responses["start_roll"] = {"roll_ends_at": iso_in(3600), "booster_earnings": 16250, "required_boosters": now}

    await check_orders(booster_cog)
    offer = orders_channel.sent[0].embed.description
    await tell(booster_cog, won(required_boosters=4) if now > 1 else pending())

    assert ("leads a team of **4**" in offer) is (now > 1)
    # A leader gets the ticket to build the team. One booster has to accept first.
    assert [created["name"] for created in fake_guild.created] == (["order-wow-0001"] if now > 1 else [])
    dm, = booster_member.dms
    assert ("Group Order" in embed_fields(dm["embed"])) is (now > 1) and bool(dm.get("view")) is (now == 1)


async def test_the_group_is_presented_in_the_leader_ticket(booster_cog, fake_bot, fake_guild, offered):
    shown = []

    async def update_group_embed(number, channel):
        shown.append((number, channel.name))

    fake_bot.cogs["RecruitmentCog"] = SimpleNamespace(update_group_embed=update_group_embed)
    await offered(required_boosters=4)

    await tell(booster_cog, won(required_boosters=4))

    assert (NUMBER, "order-wow-0001") in shown
    ticket = fake_guild.created[0]["channel"]
    assert ticket.sent[-1].content.startswith("<@111> You are the lead booster for this group order.")


async def test_an_order_assigned_by_hand_ends_its_roll(
    booster_cog, fake_api, fake_guild, offered, booster_member, no_sleep,
):
    message = await offered()
    view = message.view
    await booster_cog.apply_roll_state(open_state(rolls=[BEN]))
    booster_cog.posted_orders.add(NUMBER)

    await tell(booster_cog, assigned_by_hand())
    await cleaned(booster_cog)

    assert message.embed.title == "🎉 Order Assigned: WOW-0001"
    assert message.embed.description == "**Ana** has been assigned to this order."
    assert all(child.disabled for child in message.edits[-1]["view"].children)
    assert view.is_finished()
    # Nobody won: no DM and no ticket. Whoever assigned the booster takes care of both.
    assert booster_member.dms == [] and fake_guild.created == []
    assert booster_cog._pending_winners == {}
    assert NUMBER in booster_cog.posted_orders
    assert message.deleted is True and 20 in no_sleep


@pytest.mark.parametrize("state, title", [
    (closed(), "⏰ Roll Expired: WOW-0001"),
    (closed(rolls=[ANA]), "🎲 Roll Closed: WOW-0001"),
], ids=["nobody rolled", "the winner said no"])
async def test_a_round_without_a_booster_is_offered_again(
    state, title, booster_cog, fake_api, orders_channel, offered, make_order,
):
    message = await offered()
    booster_cog.posted_orders.add(NUMBER)

    await tell(booster_cog, state)
    await cleaned(booster_cog)

    assert message.embed.title == title
    assert message.deleted is True

    list_orders(fake_api, confirmed=[make_order(status="confirmed")])
    fake_api.responses["start_roll"] = {"roll_ends_at": iso_in(3600), "booster_earnings": 65000, "required_boosters": 1}
    await check_orders(booster_cog)
    assert orders_channel.sent[-1].embed.title == "Order Available: WOW-0001"
    assert len(orders_channel.sent) == 2


async def test_a_closure_told_late_does_not_end_the_next_round(
    booster_cog, fake_api, orders_channel, offered, make_order,
):
    await offered()
    booster_cog.posted_orders.add(NUMBER)
    deadline = iso_in(3600)
    fake_api.responses["get_order_rolls"] = closed()
    fake_api.responses["start_roll"] = {"roll_ends_at": deadline, "booster_earnings": 65000, "required_boosters": 1}

    # The order check ends the round nobody rolled on, and opens the next one, before the notice comes.
    list_orders(fake_api, confirmed=[make_order(status="confirmed")])
    await check_orders(booster_cog)
    fake_api.responses["get_order_rolls"] = open_state(roll_ends_at=deadline)
    await booster_cog.apply_roll_state(closed())

    assert [message.embed.title for message in orders_channel.sent] == [
        "⏰ Roll Expired: WOW-0001", "Order Available: WOW-0001",
    ]
    assert booster_cog._active_roll_views[NUMBER] is orders_channel.sent[1].view


@pytest.mark.parametrize("late", [
    pending(), won(required_boosters=4), assigned_by_hand(),
], ids=["solo winner", "team leader", "assigned by hand"])
@pytest.mark.parametrize("told_before", [False, True])
async def test_a_late_or_repeated_winner_does_not_end_the_next_round(
    told_before, late, booster_cog, fake_api, fake_guild, orders_channel, offered, booster_member,
):
    """They declined, or an admin took the order back, and it was offered again before this notice came."""
    if told_before:
        await offered(required_boosters=late["required_boosters"])
        await tell(booster_cog, late)
        booster_cog._pending_winners.clear()  # the order check saw that they no longer have to answer
    message = await offered(required_boosters=late["required_boosters"])
    told, tickets = len(booster_member.dms), len(fake_guild.created)
    fake_api.responses["get_order_rolls"] = open_state(roll_ends_at=None)

    assert await booster_cog.apply_roll_state(late) is True
    await cleaned(booster_cog)

    assert message.embed.title == "Order Available: WOW-0001"
    assert message.edits == [] and message.deleted is False
    assert booster_cog._active_roll_views[NUMBER] is message.view and not message.view.is_finished()
    assert len(booster_member.dms) == told and len(fake_guild.created) == tickets
    assert booster_cog._pending_winners == {}


async def test_a_round_opened_while_a_late_closure_is_read_stays_open(
    booster_cog, fake_api, orders_channel, make_order,
):
    list_orders(fake_api, confirmed=[make_order(status="confirmed")])
    fake_api.responses["start_roll"] = {"roll_ends_at": iso_in(3600), "booster_earnings": 65000, "required_boosters": 1}
    asked, answered = asyncio.Event(), asyncio.Event()

    async def still_closed(number):
        asked.set()
        await answered.wait()
        return closed()

    fake_api.get_order_rolls = still_closed
    notice = asyncio.create_task(booster_cog.apply_roll_state(closed()))
    await asyncio.wait_for(asked.wait(), timeout=5)
    checking = asyncio.create_task(check_orders(booster_cog))
    for _ in range(20):
        await asyncio.sleep(0)  # until the order check waits for its turn to publish
    answered.set()
    await asyncio.gather(notice, checking)

    message, = orders_channel.sent
    assert message.embed.title == "Order Available: WOW-0001"
    assert booster_cog._active_roll_views[NUMBER] is message.view


async def test_a_closure_without_a_view_ends_the_message_in_the_channel(
    booster_cog, fake_api, offered, booster_member, make_order,
):
    message = await offered(with_view=False)
    fake_api.responses["get_order"] = make_order(status="confirmed", booster_id="b-1")

    await tell(booster_cog, pending())

    assert message.embed.title == "🎲 Roll Won: WOW-0001"
    assert message.edits[-1]["view"] is None
    assert len(booster_member.dms) == 1


async def test_a_message_that_no_longer_offers_the_order_is_left_alone(
    booster_cog, fake_api, orders_channel, booster_member, make_order,
):
    # The round was opened on the web and never reached the channel. What is there is
    # what an earlier round left, on its way out.
    old = await orders_channel.send(embed=discord.Embed(title="⏰ Roll Expired: WOW-0001"))
    fake_api.responses["get_order"] = make_order(status="confirmed", booster_id="b-1")

    await tell(booster_cog, pending())

    assert old.edits == []
    assert len(booster_member.dms) == 1


async def test_a_ticket_discord_refused_is_tried_again_by_the_order_check(
    booster_cog, fake_api, fake_guild, offered, booster_member, monkeypatch,
):
    message = await offered(required_boosters=4)
    state = won(required_boosters=4)
    create = fake_guild.create_text_channel

    async def fail(**kwargs):
        raise discord_down()

    monkeypatch.setattr(fake_guild, "create_text_channel", fail)
    with pytest.raises(discord.HTTPException):
        await tell(booster_cog, state)
    assert message.embed.title == "Order Available: WOW-0001"

    # Still down on the next pass, which does not stop the check. Then it works.
    list_orders(fake_api)
    await check_orders(booster_cog)
    monkeypatch.setattr(fake_guild, "create_text_channel", create)
    await check_orders(booster_cog)
    await check_orders(booster_cog)

    assert len(fake_guild.created) == 1
    assert len(booster_member.dms) == 1
    assert message.embed.title == "🎉 Order Assigned: WOW-0001"


async def test_a_closing_edit_that_failed_is_repeated_without_a_second_dm(
    booster_cog, fake_api, offered, booster_member,
):
    message = await offered()
    state = pending()
    edit = message.edit

    async def fail(**kwargs):
        raise discord_down()

    message.edit = fail
    with pytest.raises(discord.HTTPException):
        await tell(booster_cog, state)
    message.edit = edit

    list_orders(fake_api)
    await check_orders(booster_cog)

    assert message.embed.title == "🎲 Roll Won: WOW-0001"
    assert len(booster_member.dms) == 1
    assert booster_cog._active_roll_views == {}


# ------------------------------------------------- when a notice does not arrive


@pytest.mark.parametrize("state, title", [
    (pending(), "🎲 Roll Won: WOW-0001"),
    (assigned_by_hand(), "🎉 Order Assigned: WOW-0001"),
    (closed(), "⏰ Roll Expired: WOW-0001"),
    (closed(status="cancelled"), "🎲 Roll Closed: WOW-0001"),
], ids=["won", "assigned by hand", "nobody rolled", "cancelled"])
@pytest.mark.parametrize("restarted", [False, True])
async def test_the_order_check_closes_a_round_the_bot_still_offers(
    restarted, state, title, booster_cog, fake_api, offered, booster_member, make_order,
):
    message = await offered(with_view=not restarted)
    list_orders(fake_api)
    fake_api.responses["get_order_rolls"] = state
    fake_api.responses["get_order"] = make_order(**order_in(state))

    await check_orders(booster_cog)
    await check_orders(booster_cog)

    assert message.embed.title == title
    assert len(message.edits) == 1
    assert len(booster_member.dms) == (1 if state["pending_acceptance"] else 0)
    # Asked once: the round is over for this process too.
    assert len(fake_api.called("get_order_rolls")) == 1


@pytest.mark.parametrize("unanswered", ["get_order_rolls", "get_order"])
@pytest.mark.parametrize("required_boosters", [1, 4])
async def test_after_a_restart_a_closure_is_read_until_the_api_answers(
    required_boosters, unanswered, booster_cog, fake_api, fake_guild, offered, booster_member, make_order,
):
    """The message in the channel is the only trace of that round: one failed read must not lose it."""
    message = await offered(with_view=False, required_boosters=required_boosters)
    list_orders(fake_api)
    is_team = required_boosters > 1
    state = won(required_boosters=4) if is_team else pending()
    answers = {"get_order_rolls": state, "get_order": make_order(**order_in(state))}

    fake_api.responses.update({**answers, unanswered: None})
    await check_orders(booster_cog)
    assert message.edits == [] and booster_member.dms == []

    fake_api.responses.update(answers)
    for _ in range(3):
        await check_orders(booster_cog)

    assert message.embed.title == ("🎉 Order Assigned: WOW-0001" if is_team else "🎲 Roll Won: WOW-0001")
    assert len(booster_member.dms) == 1
    assert len(fake_guild.created) == (1 if is_team else 0)
    assert len(fake_api.called("get_order_rolls")) == 2  # not asked again once it was shown


async def test_a_round_that_closes_before_the_restarted_bot_could_read_it_is_not_lost(
    booster_cog, fake_api, offered, booster_member, make_order,
):
    message = await offered(with_view=False)
    list_orders(fake_api, rolling=[make_order()])
    await check_orders(booster_cog)

    list_orders(fake_api)
    fake_api.responses["get_order_rolls"] = pending()
    fake_api.responses["get_order"] = make_order(**order_in(pending()))
    await check_orders(booster_cog)

    assert message.embed.title == "🎲 Roll Won: WOW-0001"
    assert len(booster_member.dms) == 1


async def test_a_round_that_ends_while_the_restarted_bot_reads_it_is_read_again(
    booster_cog, fake_api, offered, booster_member, make_order,
):
    message = await offered(with_view=False)
    list_orders(fake_api)
    fake_api.responses["get_order_rolls"] = open_state()
    fake_api.responses["get_order"] = make_order(**order_in(pending()))  # asked a moment later
    await check_orders(booster_cog)

    fake_api.responses["get_order_rolls"] = pending()
    await check_orders(booster_cog)

    assert message.embed.title == "🎲 Roll Won: WOW-0001"
    assert len(booster_member.dms) == 1


async def test_an_order_is_not_offered_twice_while_its_last_round_cannot_be_read(
    booster_cog, fake_api, orders_channel, offered, make_order,
):
    await offered(with_view=False)
    list_orders(fake_api, confirmed=[make_order(status="confirmed")])
    fake_api.responses["start_roll"] = {"roll_ends_at": iso_in(3600), "booster_earnings": 65000, "required_boosters": 1}
    await check_orders(booster_cog)
    assert len(orders_channel.sent) == 1

    fake_api.responses["get_order_rolls"] = closed()
    fake_api.responses["get_order"] = make_order(status="confirmed")
    await check_orders(booster_cog)

    assert [message.embed.title for message in orders_channel.sent] == [
        "⏰ Roll Expired: WOW-0001", "Order Available: WOW-0001",
    ]


@pytest.mark.parametrize("restarted", [False, True])
@pytest.mark.parametrize("status, required_boosters, title", [
    ("in_progress", 4, "🎉 Order Assigned: WOW-0001"),
    ("completed", 4, "🎉 Order Assigned: WOW-0001"),
    ("cancelled", 4, "🎲 Roll Closed: WOW-0001"),
    ("completed", 1, "🎉 Order Assigned: WOW-0001"),
    ("cancelled", 1, "🎲 Roll Closed: WOW-0001"),
])
async def test_an_order_that_went_on_without_the_bot_is_not_announced_as_just_won(
    restarted, status, required_boosters, title,
    booster_cog, fake_api, fake_guild, offered, booster_member, customer_member, make_order,
):
    message = await offered(with_view=not restarted, required_boosters=required_boosters)
    list_orders(fake_api)
    fake_api.responses["get_order_rolls"] = won(status=status, required_boosters=required_boosters)
    fake_api.responses["get_order"] = make_order(
        status=status, required_boosters=required_boosters, booster_id="b-1", booster_discord_id="111",
    )

    await check_orders(booster_cog)
    await check_orders(booster_cog)

    assert message.embed.title == title
    assert len(message.edits) == 1
    assert fake_guild.created == []
    assert booster_member.dms == [] and customer_member.dms == []


async def test_a_lost_answer_after_a_lost_closure_still_opens_the_ticket(
    booster_cog, fake_api, fake_guild, offered, make_order,
):
    """The bot offered this order itself, so it knows that the ticket is missing."""
    message = await offered()
    list_orders(fake_api)
    fake_api.responses["get_order_rolls"] = won(status="in_progress")
    fake_api.responses["get_order"] = make_order(
        status="in_progress", booster_id="b-1", booster_discord_id="111",
    )

    await check_orders(booster_cog)
    await check_orders(booster_cog)

    assert [created["name"] for created in fake_guild.created] == ["order-wow-0001"]
    assert message.embed.title == "🎉 Order Assigned: WOW-0001"


async def test_a_restart_opens_the_ticket_of_a_leader_only_if_it_is_missing(
    booster_cog, fake_api, fake_guild, offered, booster_member, make_order,
):
    message = await offered(with_view=False, required_boosters=4)
    ticket = await fake_guild.create_text_channel(name="order-wow-0001")
    list_orders(fake_api)
    fake_api.responses["get_order_rolls"] = won(required_boosters=4)
    fake_api.responses["get_order"] = make_order(
        status="confirmed", required_boosters=4, discord_channel_id=str(ticket.id),
    )

    await check_orders(booster_cog)

    assert len(fake_guild.created) == 1
    assert booster_member.dms == []
    assert embed_fields(message.embed)["Ticket"] == ticket.mention


async def test_a_restart_only_looks_for_orders_the_channel_still_offers(
    booster_cog, fake_api, orders_channel, booster_member, fake_guild,
):
    await orders_channel.send(embed=discord.Embed(title="🎲 Roll Won: WOW-0002"))
    someone_else = await orders_channel.send(embed=discord.Embed(title="Order Available: WOW-0003"))
    someone_else.author = booster_member
    await orders_channel.send("a plain message")
    list_orders(fake_api)

    await check_orders(booster_cog)

    assert fake_api.called("get_order_rolls") == []


async def test_a_channel_that_cannot_be_read_does_not_stop_the_order_check(
    booster_cog, fake_api, orders_channel, offered, make_order, monkeypatch,
):
    left = await offered(with_view=False)
    history, deadline = orders_channel.history, iso_in(3600)

    async def fail(limit=None):
        raise discord_down()
        yield

    monkeypatch.setattr(orders_channel, "history", fail)
    list_orders(fake_api, confirmed=[make_order(order_number="WOW-0002", status="confirmed")])
    fake_api.responses["start_roll"] = {"roll_ends_at": deadline, "booster_earnings": 65000, "required_boosters": 1}
    fake_api.responses["get_order_rolls"] = assigned_by_hand()
    fake_api.responses["get_order"] = make_order(status="in_progress")
    await check_orders(booster_cog)
    assert orders_channel.sent[-1].embed.title == "Order Available: WOW-0002"
    assert left.edits == []

    # It is read as soon as it can be.
    monkeypatch.setattr(orders_channel, "history", history)
    list_orders(fake_api, rolling=[make_order(order_number="WOW-0002", roll_ends_at=deadline)])
    await check_orders(booster_cog)
    assert left.embed.title == "🎉 Order Assigned: WOW-0001"


async def test_an_order_the_backend_cannot_close_is_not_announced_again_and_again(
    booster_cog, fake_api, orders_channel, make_order,
):
    late = "2020-01-01T01:00:00"
    list_orders(fake_api, rolling=[make_order(roll_ends_at=late)])
    fake_api.responses["get_order_rolls"] = open_state(roll_ends_at=late, rolls=[ANA])

    for _ in range(4):
        await check_orders(booster_cog)

    # One message, one ping of the role.
    assert len(orders_channel.sent) == 1
    assert fake_api.called("end_roll") == []


async def test_a_roll_closed_by_an_admin_on_the_web_ends_well(
    send, booster_cog, fake_api, fake_guild, offered, booster_member,
):
    """The bot had its own countdown: when it ran out after this it wrote "Roll Failed" on the message."""
    message = await offered()
    await booster_cog.apply_roll_state(open_state(rolls=[ANA], roll_ends_at=iso_in(5)))
    state = pending()
    fake_api.responses["get_order_rolls"] = state
    list_orders(fake_api)

    answer = await send(state)
    await check_orders(booster_cog)
    await check_orders(booster_cog)

    assert answer == (200, {"success": True})
    assert fake_api.called("end_roll") == []
    assert [edit["embed"].title for edit in message.edits] == ["Order Available: WOW-0001", "🎲 Roll Won: WOW-0001"]
    assert len(booster_member.dms) == 1


# ---------------------------------------------------------------- the webhook


@pytest.fixture
def send(monkeypatch, fake_bot):
    """Post a body to a roll webhook the way the backend does. To roll-state unless the test says another."""
    monkeypatch.setattr(webhook_handlers, "_bot", fake_bot)
    monkeypatch.setattr(Config, "BOT_API_KEY", "test-key")

    async def post(body, key="test-key", handler=None):
        async def read():
            if isinstance(body, Exception):
                raise body
            return body

        handler = handler or webhook_handlers.handle_roll_state
        response = await handler(SimpleNamespace(headers={"X-Bot-Key": key}, json=read))
        return response.status, json.loads(response.body)

    return post


async def test_the_webhook_hands_the_state_to_the_cog(send, booster_cog):
    received = []

    async def record(state):
        received.append(state)

    booster_cog.apply_roll_state = record
    state = pending()

    assert await send(state) == (200, {"success": True})
    assert (await send(state, key="wrong"))[0] == 401
    no_status = {key: value for key, value in state.items() if key != "status"}
    for bad in ({"order_number": NUMBER}, no_status, [state], "text", json.JSONDecodeError("no", "", 0)):
        assert (await send(bad))[0] == 400
    assert received == [state]


@pytest.mark.parametrize("webhook", ["roll_state", "roll_started"])
@pytest.mark.parametrize("missing", ["guild", "cog"])
async def test_the_webhook_says_when_discord_is_not_there(
    missing, webhook, send, booster_cog, fake_bot, monkeypatch,
):
    if missing == "guild":
        monkeypatch.setattr(fake_bot, "get_guild", lambda guild_id: None)
    else:
        del fake_bot.cogs["BoosterCog"]

    # A 200 would hide that nobody saw the change.
    answer = await send(pending(), handler=getattr(webhook_handlers, f"handle_{webhook}"))
    assert answer == (503, {"error": "Discord is not available"})


@pytest.mark.parametrize("unanswered", ["get_order_rolls", "get_order"])
async def test_a_closure_nobody_saw_is_not_answered_as_shown(
    unanswered, send, fake_api, offered, booster_member, make_order,
):
    """The bot has no view of the round, and the API does not say how it is or what the order is."""
    message = await offered(with_view=False)
    fake_api.responses.update({"get_order_rolls": pending(), "get_order": make_order(status="confirmed")})
    fake_api.responses[unanswered] = None

    assert (await send(pending()))[0] == 503
    assert message.edits == [] and booster_member.dms == []


async def test_a_state_that_fails_is_not_answered_as_shown(send, booster_cog):
    async def fail(state):
        raise discord_down()

    booster_cog.apply_roll_state = booster_cog.sync_roll = fail

    assert (await send(pending()))[0] == 500
    assert (await send({"order_number": NUMBER}, handler=webhook_handlers.handle_roll_started))[0] == 500


async def test_a_round_the_web_opened_is_read_and_published(
    send, booster_cog, fake_api, orders_channel, make_order,
):
    # What the notice says is not used: by the time it comes, somebody may have rolled.
    notice = {
        "order_number": NUMBER, "roll_ends_at": "2030-01-01T02:00:00", "total_gold": 100000,
        "service_name": "Mythic+ 10",
    }
    started = webhook_handlers.handle_roll_started

    assert await send(notice, handler=started) == (503, {"error": "The order could not be read"})
    assert orders_channel.sent == []

    fake_api.responses["get_order"] = make_order()
    fake_api.responses["get_order_rolls"] = open_state(rolls=[ANA])
    assert await send(notice, handler=started) == (200, {"success": True})

    message, = orders_channel.sent
    assert message.embed.title == "Order Available: WOW-0001"
    assert embed_fields(message.embed)["🎲 Current Rolls"] == "🥇 Ana: **87**"
    assert fake_api.called("start_roll") == []

    assert (await send(notice, key="wrong", handler=started))[0] == 401
    for bad in ({}, [notice], json.JSONDecodeError("no", "", 0)):
        assert (await send(bad, handler=started))[0] == 400
    assert len(orders_channel.sent) == 1


def test_the_bot_serves_every_roll_webhook():
    routes = {
        route.resource.canonical: route.handler for route in create_webhook_app().router.routes()
        if route.method == "POST"
    }

    assert {path: routes.get(path) for path in (
        "/webhook/roll-started", "/webhook/roll-winner", "/webhook/roll-state",
        "/webhook/assignment-update", "/webhook/team-update",
    )} == {
        "/webhook/roll-started": webhook_handlers.handle_roll_started,
        "/webhook/roll-winner": None,  # a closure is one more state of the round
        "/webhook/roll-state": webhook_handlers.handle_roll_state,
        "/webhook/assignment-update": webhook_handlers.handle_assignment_update,
        "/webhook/team-update": webhook_handlers.handle_team_update,
    }
