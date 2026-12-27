"""Pins what the 15-second order check and the round sync it shares with the web's webhook do."""
import pytest

from roll_embed import empty_roll_state
from tests.fakes import FakeChannel, embed_fields, iso_in

ANA = {"discord_id": "111", "username": "Ana", "roll_value": 87}


@pytest.fixture
def open_round(make_order):
    """What GET /bot/orders/{number}/rolls answers for a round, open unless a test says otherwise."""
    def build(**changes) -> dict:
        return {**empty_roll_state(make_order()), "roll_count": len(changes.get("rolls", [])), **changes}
    return build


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
        "required_boosters": 1,
    }

    await booster_cog.check_orders_task.coro(booster_cog)

    assert fake_api.called("start_roll") == [(("WOW-0001",), {"duration_minutes": 60})]
    message = orders_channel.sent[0]
    assert message.content == "<@&50>"
    assert message.embeds[0].title == "Order Available: WOW-0001"
    assert embed_fields(message.embeds[0])["Your Earnings"] == "65,000g"
    assert message.embeds[0].footer.text == "Click your role below to roll for this order!"
    view = booster_cog._active_roll_views["WOW-0001"]
    assert view.message is message
    assert message.view is view
    assert "WOW-0001" in booster_cog.posted_orders
    assert fake_api.called("update_order") == []


@pytest.mark.parametrize("booster", [{}, {"booster_id": "b-1", "booster_discord_id": "111"}], ids=["for a roll", "assigned"])
async def test_a_confirmed_order_forgets_its_payment_ticket_and_no_other(
    booster_cog, fake_api, fake_guild, make_order, no_sleep, booster,
):
    """An admin can assign a booster while the ticket waits to be deleted, and then the order has another one."""
    payment = fake_guild.add_channel(FakeChannel(id=77, name="payment-1", category_id=30))
    fake_api.responses["list_orders"] = listing(confirmed=[make_order(status="confirmed", discord_channel_id="77", **booster)])

    await booster_cog.check_orders_task.coro(booster_cog)

    assert payment.sent[0].embed.title == "✅ Payment Confirmed!" and payment.deleted and 30 in no_sleep
    # The API leaves the ticket of the order as it is when it is not the one that was deleted.
    assert fake_api.called("update_order")[0] == (("WOW-0001", {"discord_channel_id": None, "deleted_channel_id": "77"}), {})


@pytest.mark.parametrize("paid", [True, False])
async def test_a_finished_order_forgets_its_ticket_when_everybody_is_paid(booster_cog, fake_api, fake_guild, make_order, paid):
    ticket = fake_guild.add_channel(FakeChannel(id=77, name="order-wow-0001", category_id=20))
    fake_api.responses["list_orders"] = listing(completed=[make_order(status="completed", discord_channel_id="77")])
    fake_api.responses["ended_tickets"] = lambda tickets: [
        {**ticket, "status": "completed", "notes": None, "payment_expired": False} for ticket in tickets if paid
    ]

    await booster_cog.check_stale_payout_tickets_task.coro(booster_cog)

    assert ticket.deleted == paid
    forgets = (("WOW-0001", {"discord_channel_id": None, "deleted_channel_id": "77"}), {})
    assert fake_api.called("update_order") == ([forgets] if paid else [])


@pytest.mark.parametrize("unavailable", [False, True])
async def test_a_ticket_is_only_missing_when_discord_shows_the_server(
    booster_cog, fake_api, fake_guild, make_order, unavailable,
):
    """While a server is unavailable the bot sees none of its channels, and they are still there."""
    fake_guild.unavailable = unavailable
    fake_api.responses["list_orders"] = listing(completed=[make_order(status="completed", discord_channel_id="77")])

    await booster_cog.check_stale_payout_tickets_task.coro(booster_cog)

    assert len(fake_api.called("update_order")) == (0 if unavailable else 1)


async def test_an_order_is_posted_only_once_per_bot_session(booster_cog, fake_api, orders_channel, make_order):
    order = make_order(status="confirmed")
    fake_api.responses["list_orders"] = listing(confirmed=[order])
    fake_api.responses["start_roll"] = {"roll_ends_at": "2030-01-01T01:00:00", "booster_earnings": 65000, "required_boosters": 1}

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


async def test_a_round_is_read_again_only_when_its_deadline_moved(
    booster_cog, fake_api, make_order, make_roll_view, open_round,
):
    """The first roll moves the deadline: that is how a web roll whose notice was lost is noticed."""
    order = make_order(roll_ends_at="2030-01-01T01:00:00")
    view = make_roll_view(order)
    fake_api.responses["list_orders"] = listing(rolling=[order])

    await booster_cog.check_orders_task.coro(booster_cog)
    assert fake_api.called("get_order_rolls") == []

    fake_api.responses["list_orders"] = listing(rolling=[make_order(roll_ends_at="2030-01-01T00:00:10")])
    fake_api.responses["get_order_rolls"] = open_round(rolls=[ANA], roll_ends_at="2030-01-01T00:00:10")
    await booster_cog.check_orders_task.coro(booster_cog)
    await booster_cog.check_orders_task.coro(booster_cog)

    assert len(fake_api.called("get_order_rolls")) == 1
    assert embed_fields(view.message.embed)["🎲 Current Rolls"] == "🥇 Ana: **87**"


async def test_a_round_that_fails_does_not_stop_the_others(booster_cog, fake_api, orders_channel, make_order):
    fake_api.responses["list_orders"] = listing(
        rolling=[make_order(order_number="WOW-0001"), make_order(order_number="WOW-0002")],
        confirmed=[make_order(order_number="WOW-0003", status="confirmed")],
    )
    fake_api.responses["start_roll"] = {"roll_ends_at": "2030-01-01T01:00:00", "booster_earnings": 65000, "required_boosters": 1}
    synced = []

    async def fail_the_first(number, order=None):
        synced.append(number)
        if number == "WOW-0001":
            raise RuntimeError("Discord said no")

    booster_cog.sync_roll = fail_the_first

    await booster_cog.check_orders_task.coro(booster_cog)

    assert synced == ["WOW-0001", "WOW-0002"]
    assert orders_channel.sent[0].embed.title == "Order Available: WOW-0003"


async def test_an_expired_solo_round_nobody_rolled_on_is_posted_again(
    booster_cog, fake_api, orders_channel, make_order, open_round,
):
    """The backend closed the round while the bot was showing it, and its notice was lost."""
    fake_api.responses["list_orders"] = listing(confirmed=[make_order(status="confirmed")])
    fake_api.responses["start_roll"] = {"roll_ends_at": iso_in(3600), "booster_earnings": 65000, "required_boosters": 1}
    await booster_cog.check_orders_task.coro(booster_cog)
    fake_api.responses["get_order_rolls"] = open_round(status="confirmed", closed=True, roll_ends_at=None)

    await booster_cog.check_orders_task.coro(booster_cog)

    # Closed without a winner, the order is confirmed again: the same check offers it.
    assert orders_channel.sent[0].embed.title == "⏰ Roll Expired: WOW-0001"
    assert orders_channel.sent[1].embed.title == "Order Available: WOW-0001"
    assert len(fake_api.called("start_roll")) == 2
    assert fake_api.called("end_roll") == []


@pytest.mark.parametrize("required_boosters", [1, 4])
async def test_sync_roll_publishes_an_open_round_with_the_rolls_the_api_knows(
    booster_cog, fake_api, orders_channel, make_order, open_round, no_sleep, required_boosters,
):
    fake_api.responses["get_order"] = make_order(required_boosters=required_boosters)
    fake_api.responses["get_order_rolls"] = open_round(rolls=[ANA], roll_ends_at="2030-01-01T01:00:00")

    await booster_cog.sync_roll("WOW-0001")

    # The round was opened on the web: Discord shows it, it does not open another.
    assert fake_api.called("start_roll") == []
    message, = orders_channel.sent
    assert booster_cog._active_roll_views["WOW-0001"] is message.view
    assert embed_fields(message.embed)["🎲 Current Rolls"] == "🥇 Ana: **87**"
    # The bot waits for nothing: the backend closes the round.
    assert no_sleep == [] and fake_api.called("end_roll") == []


async def test_sync_roll_does_not_publish_an_order_that_is_not_rolling(
    booster_cog, fake_api, orders_channel, make_order, open_round,
):
    fake_api.responses["get_order"] = make_order(status="confirmed")
    fake_api.responses["get_order_rolls"] = open_round(status="confirmed", closed=True, roll_ends_at=None)
    # Publishing a confirmed order opens a round: let it work, so that it would show.
    fake_api.responses["start_roll"] = {"roll_ends_at": "2030-01-01T01:00:00", "booster_earnings": 65000, "required_boosters": 1}

    await booster_cog.sync_roll("WOW-0001")

    assert fake_api.called("start_roll") == []
    assert orders_channel.sent == []
    assert booster_cog._active_roll_views == {}


async def test_sync_roll_changes_nothing_when_the_api_does_not_answer(booster_cog, fake_api, make_order, make_roll_view):
    view = make_roll_view(make_order())
    fake_api.responses["get_order_rolls"] = None

    assert await booster_cog.sync_roll("WOW-0001") is False

    assert view.message.edits == []
    assert booster_cog._active_roll_views["WOW-0001"] is view


@pytest.mark.parametrize("required_boosters", [1, 4])
async def test_sync_roll_closes_a_round_the_api_already_closed(
    booster_cog, fake_api, make_order, make_roll_view, open_round, required_boosters,
):
    view = make_roll_view(make_order(required_boosters=required_boosters))
    fake_api.responses["get_order_rolls"] = open_round(status="confirmed", closed=True, roll_ends_at=None)
    booster_cog.posted_orders.add("WOW-0001")

    await booster_cog.sync_roll("WOW-0001")

    # Forgotten, so the next check posts the order for a new round.
    assert "WOW-0001" not in booster_cog.posted_orders
    assert "WOW-0001" not in booster_cog._active_roll_views
    assert view.message.embed.title == "⏰ Roll Expired: WOW-0001"
    assert fake_api.called("end_roll") == []
