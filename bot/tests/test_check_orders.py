"""Pins what the 15-second order check (bot/cogs/tickets.py:874-1049) and the
round sync it shares with the web's webhook (:1348-1373) do today."""
import pytest

from tests.fakes import embed_fields, iso_in


def listing(**by_status):
    """A list_orders answer that depends on the status filter."""
    def answer(status=None, **kwargs):
        return by_status.get(status, [])
    return answer


async def test_confirmed_solo_order_with_booster_is_moved_to_in_progress(
    booster_cog, fake_api, fake_guild, make_order, booster_member, customer_member,
):
    order = make_order(status="confirmed", booster_id="b-1", booster_discord_id="111")
    fake_api.responses["list_orders"] = listing(confirmed=[order])

    await booster_cog.check_orders_task.coro(booster_cog)

    # Assigned by hand, so there is no answer to wait for: the bot starts the order by itself.
    ticket = fake_guild.created[0]["channel"]
    assert fake_api.called("update_order") == [
        (("WOW-0001", {"status": "in_progress", "discord_channel_id": str(ticket.id)}), {}),
    ]
    assert booster_member.dms[0]["embed"].title == "🎯 Order Ready to Start!"
    assert embed_fields(booster_member.dms[0]["embed"])["Your Earnings"] == "65,000g"
    assert customer_member.dms[0]["embed"].title == "🚀 Your Boost is Starting!"
    assert "WOW-0001" in booster_cog.posted_orders
    assert fake_api.called("start_roll") == []


async def test_confirmed_team_order_with_a_leader_is_left_alone(booster_cog, fake_api, fake_guild, make_order):
    order = make_order(status="confirmed", required_boosters=4, booster_id="b-1", booster_discord_id="111")
    fake_api.responses["list_orders"] = listing(confirmed=[order])

    await booster_cog.check_orders_task.coro(booster_cog)

    # The leader is still recruiting: starting the order now would skip the team.
    assert fake_guild.created == []
    assert fake_api.called("update_order") == []
    assert fake_api.called("start_roll") == []


async def test_unassigned_confirmed_order_is_posted_for_roll(
    booster_cog, fake_api, orders_channel, make_order,
):
    order = make_order(status="confirmed")
    fake_api.responses["list_orders"] = listing(confirmed=[order])
    fake_api.responses["start_roll"] = {
        "order_number": "WOW-0001",
        "status": "rolling",
        "roll_ends_at": "2030-01-01T01:00:00",
        "service_name": "Mythic+ 10",
        "total_gold": 100000,
        "booster_earnings": 65000,
    }

    await booster_cog.check_orders_task.coro(booster_cog)

    assert fake_api.called("start_roll") == [(("WOW-0001",), {"duration_minutes": 60})]
    message = orders_channel.sent[0]
    assert message.content == "<@&50>"
    assert message.embeds[0].title == "Order Available: WOW-0001"
    assert embed_fields(message.embeds[0])["Your Earnings"] == "65,000g"
    assert message.embeds[0].footer.text == "Click the button below to roll for this order!"
    view = booster_cog._active_roll_views["WOW-0001"]
    assert view.message is message
    assert message.view is view
    assert "WOW-0001" in booster_cog.posted_orders
    assert fake_api.called("update_order") == []


async def test_an_order_is_posted_only_once_per_bot_session(booster_cog, fake_api, orders_channel, make_order):
    order = make_order(status="confirmed")
    fake_api.responses["list_orders"] = listing(confirmed=[order])
    fake_api.responses["start_roll"] = {"roll_ends_at": "2030-01-01T01:00:00", "booster_earnings": 65000}

    await booster_cog.check_orders_task.coro(booster_cog)
    await booster_cog.check_orders_task.coro(booster_cog)

    assert len(fake_api.called("start_roll")) == 1
    assert len(orders_channel.sent) == 1


async def test_solo_and_team_rounds_are_reattached(booster_cog, fake_api, make_order):
    solo = make_order(order_number="WOW-0001")
    team = make_order(order_number="WOW-0002", required_boosters=4)
    fake_api.responses["list_orders"] = listing(rolling=[solo, team])
    synced = []

    async def record(number, order=None):
        synced.append(number)

    booster_cog.sync_roll = record

    await booster_cog.check_orders_task.coro(booster_cog)

    assert synced == ["WOW-0001", "WOW-0002"]


async def test_a_round_already_counting_down_is_not_synced_again(
    booster_cog, fake_api, make_order, make_roll_view,
):
    order = make_order()
    make_roll_view(order).roll_started = True
    fake_api.responses["list_orders"] = listing(rolling=[order])

    await booster_cog.check_orders_task.coro(booster_cog)

    assert fake_api.called("get_order_rolls") == []


async def test_an_expired_solo_round_nobody_rolled_on_is_posted_again(
    booster_cog, fake_api, orders_channel, make_order,
):
    booster_cog.posted_orders.add("WOW-0001")
    fake_api.responses["list_orders"] = listing(rolling=[make_order()])
    fake_api.responses["get_order_rolls"] = {
        "order_number": "WOW-0001",
        "status": "rolling",
        "roll_ends_at": "2020-01-01T01:00:00",
        "rolls": [],
        "roll_count": 0,
    }
    fake_api.responses["end_roll"] = {"order_number": "WOW-0001", "winner": None}

    await booster_cog.check_orders_task.coro(booster_cog)
    await orders_channel.sent[0].view.roll_task

    assert fake_api.called("end_roll") == [(("WOW-0001",), {})]
    assert orders_channel.sent[0].embed.title == "⏰ Roll Expired: WOW-0001"
    assert fake_api.called("start_roll") == []

    # Closed without a winner, the order is confirmed again: the next check offers it.
    fake_api.responses["list_orders"] = listing(confirmed=[make_order(status="confirmed")])
    fake_api.responses["start_roll"] = {"roll_ends_at": iso_in(3600), "booster_earnings": 65000}

    await booster_cog.check_orders_task.coro(booster_cog)

    assert len(fake_api.called("start_roll")) == 1
    assert orders_channel.sent[1].embed.title == "Order Available: WOW-0001"


@pytest.mark.parametrize("required_boosters", [1, 4])
async def test_sync_roll_publishes_an_open_round_with_the_rolls_the_api_knows(
    booster_cog, fake_api, orders_channel, make_order, no_sleep, required_boosters,
):
    fake_api.responses["get_order"] = make_order(required_boosters=required_boosters)
    fake_api.responses["get_order_rolls"] = {
        "order_number": "WOW-0001",
        "status": "rolling",
        "roll_ends_at": "2030-01-01T01:00:00",
        "rolls": [{"discord_id": "111", "username": "Ana", "roll_value": 87}],
        "roll_count": 1,
    }

    await booster_cog.sync_roll("WOW-0001")

    # The round was opened on the web: Discord shows it, it does not open another.
    assert fake_api.called("start_roll") == []
    message = orders_channel.sent[0]
    view = message.view
    assert booster_cog._active_roll_views["WOW-0001"] is view
    assert view.order["roll_ends_at"] == "2030-01-01T01:00:00"
    assert embed_fields(message.embed)["🎲 Current Rolls"] == "🥇 Ana: **87**"

    assert view.roll_started is True
    await view.roll_task
    assert fake_api.called("end_roll") == [(("WOW-0001",), {})]
    # Solo or team, the round waits for the deadline the API stored.
    assert no_sleep[0] > 3600


async def test_sync_roll_leaves_an_open_round_waiting_for_its_first_roll(
    booster_cog, fake_api, orders_channel, make_order,
):
    fake_api.responses["get_order"] = make_order(required_boosters=4)
    fake_api.responses["get_order_rolls"] = {
        "order_number": "WOW-0001",
        "status": "rolling",
        "roll_ends_at": "2030-01-01T01:00:00",
        "rolls": [],
        "roll_count": 0,
    }

    await booster_cog.sync_roll("WOW-0001")

    view = orders_channel.sent[0].view
    assert view.roll_started is False
    assert view.roll_task is None


async def test_sync_roll_does_not_publish_an_order_that_is_not_rolling(
    booster_cog, fake_api, orders_channel, make_order,
):
    fake_api.responses["get_order"] = make_order(status="confirmed")
    # Publishing a confirmed order opens a round: let it work, so that it would show.
    fake_api.responses["start_roll"] = {"roll_ends_at": "2030-01-01T01:00:00", "booster_earnings": 65000}

    await booster_cog.sync_roll("WOW-0001")

    assert fake_api.called("start_roll") == []
    assert orders_channel.sent == []
    assert booster_cog._active_roll_views == {}


async def test_sync_roll_does_not_touch_a_round_the_api_already_closed(
    booster_cog, fake_api, make_order, make_roll_view,
):
    view = make_roll_view(make_order(required_boosters=4))
    fake_api.responses["get_order_rolls"] = {
        "order_number": "WOW-0001",
        "status": "confirmed",
        "roll_ends_at": None,
        "rolls": [{"discord_id": "111", "username": "Ana", "roll_value": 87}],
        "roll_count": 1,
    }

    await booster_cog.sync_roll("WOW-0001")

    assert view.roll_task is None
    assert view.message.edits == []


@pytest.mark.parametrize("required_boosters", [1, 4])
async def test_sync_roll_closes_an_expired_round_nobody_rolled_on(
    booster_cog, fake_api, orders_channel, make_order, no_sleep, required_boosters,
):
    fake_api.responses["get_order"] = make_order(required_boosters=required_boosters)
    fake_api.responses["get_order_rolls"] = {
        "order_number": "WOW-0001",
        "status": "rolling",
        "roll_ends_at": "2020-01-01T01:00:00",
        "rolls": [],
        "roll_count": 0,
    }
    fake_api.responses["end_roll"] = {
        "order_number": "WOW-0001",
        "winner": None,
        "message": "No boosters rolled. Order returned to confirmed status.",
    }
    booster_cog.posted_orders.add("WOW-0001")

    await booster_cog.sync_roll("WOW-0001")

    # Forgotten, so the next check posts the order for a new round.
    assert "WOW-0001" not in booster_cog.posted_orders
    message = orders_channel.sent[0]
    await message.view.roll_task
    assert no_sleep == [0]
    assert fake_api.called("end_roll") == [(("WOW-0001",), {})]
    assert message.embed.title == "⏰ Roll Expired: WOW-0001"
