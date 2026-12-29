"""Pins what the 15-second order check and the round sync it shares with the web's webhook do."""
import asyncio

import pytest

from roll_embed import empty_roll_state
from tests.fakes import FakeChannel, FakeMember, embed_fields, forbidden, iso_in, not_found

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
    fake_api.responses["get_order"] = {**order, "status": "in_progress"}

    await booster_cog.check_orders_task.coro(booster_cog)

    # Assigned by hand, so there is no answer to wait for: the bot starts the order by itself, and then opens its ticket.
    ticket = fake_guild.created[0]["channel"]
    assert fake_api.called("update_order") == [
        (("WOW-0001", {"status": "in_progress"}), {}), (("WOW-0001", {"discord_channel_id": str(ticket.id)}), {}),
    ]
    assert booster_member.dms[0]["embed"].title == "🎯 Order Ready to Start!"
    assert embed_fields(booster_member.dms[0]["embed"])["Your Payout"] == "65,000g"
    assert customer_member.dms == []  # the backend tells the customer
    assert "WOW-0001" in booster_cog.posted_orders
    assert fake_api.called("start_roll") == []


@pytest.fixture
def outage(fake_guild):
    """Discord shows nothing of the server for a while. With `end`, it is back."""
    channels = dict(fake_guild.channels)
    fake_guild.unavailable = True
    fake_guild.channels.clear()  # as when the bot starts then: the tickets are there, and it does not see them

    def end():
        fake_guild.unavailable = False
        fake_guild.channels.update(channels)
    return end


async def test_a_paid_order_waits_for_the_end_of_an_outage(
    outage, booster_cog, fake_api, fake_guild, make_order, booster_member, orders_channel,
):
    """It was started, with its booster told, and its ticket had nowhere to open: nothing tried it again soon."""
    mine = make_order(status="confirmed", booster_id="b-1", booster_discord_id="111")
    free = make_order(status="confirmed", order_number="WOW-0002")
    fake_api.responses["list_orders"] = listing(confirmed=[mine, free])
    fake_api.responses["get_order"] = {**mine, "status": "in_progress"}
    fake_api.responses["start_roll"] = {"roll_ends_at": "2030-01-01T01:00:00", "booster_earnings": 1, "required_boosters": 1}

    await booster_cog.check_orders_task.coro(booster_cog)

    assert booster_cog.posted_orders == set() and booster_member.dms == []
    assert fake_api.called("update_order") == fake_api.called("start_roll") == []

    outage()
    await booster_cog.check_orders_task.coro(booster_cog)

    assert [one["name"] for one in fake_guild.created] == ["order-wow-0001"] and len(booster_member.dms) == 1
    assert booster_cog.posted_orders == {"WOW-0001", "WOW-0002"} and len(orders_channel.sent) == 1


async def test_an_answer_that_comes_in_an_outage_is_attended_after_it(
    outage, booster_cog, fake_api, fake_guild, make_order, booster_member,
):
    fake_api.responses["get_order"] = make_order(status="in_progress", booster_id="b-1", booster_discord_id="111")

    assert await booster_cog.on_assignment_update("WOW-0001", "accepted", "111") is False  # the backend sends it again
    assert booster_cog.accepted_orders == set() and booster_member.dms == []

    outage()
    assert await booster_cog.on_assignment_update("WOW-0001", "accepted", "111") is True
    assert [one["name"] for one in fake_guild.created] == ["order-wow-0001"]


async def test_the_leader_of_a_team_gets_the_ticket_after_an_outage(
    outage, booster_cog, fake_api, fake_guild, make_order, open_round, booster_member,
):
    """The round was marked as told, and its leader never had where to build the team."""
    fake_api.responses["get_order"] = make_order(status="confirmed", required_boosters=4, booster_id="b-1", booster_discord_id="111")
    over = open_round(status="confirmed", closed=True, winner={**ANA, "role": "tank"}, booster=ANA, rolls=[ANA])
    fake_api.responses["get_order_rolls"] = over

    assert await booster_cog.apply_roll_state(over) is False and booster_member.dms == []

    outage()
    assert await booster_cog.apply_roll_state(over) is True
    assert [one["name"] for one in fake_guild.created] == ["order-wow-0001"] and len(booster_member.dms) == 1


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
    assert embed_fields(message.embeds[0])["Your Payout"] == "65,000g"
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
    order = make_order(status="confirmed", discord_channel_id="77", **booster)
    fake_api.responses["list_orders"] = listing(confirmed=[order])
    fake_api.responses["get_order"] = {**order, "status": "in_progress"} if booster else None

    await booster_cog.check_orders_task.coro(booster_cog)
    await asyncio.gather(*booster_cog._cleanup_tasks)

    assert payment.sent[0].embed.title == "✅ Payment Confirmed!" and payment.deleted and 30 in no_sleep
    # The API leaves the ticket of the order as it is when it is not the one that was deleted.
    assert (("WOW-0001", {"discord_channel_id": None, "deleted_channel_id": "77"}), {}) in fake_api.called("update_order")


BEA_HAS_IT = {"booster_id": "b-2", "booster_discord_id": "333"}


@pytest.fixture
def meanwhile(fake_api, fake_guild, make_order):
    """A paid order whose payment ticket closes in this pass, and what the API says of it after the wait."""
    def set_up(now: dict | None, **others) -> FakeChannel:
        fake_guild.add_member(FakeMember(333, "Bea"))
        payment = fake_guild.add_channel(FakeChannel(id=77, name="payment-1", category_id=30))
        order = make_order(status="confirmed", discord_channel_id="77")
        fake_api.responses["list_orders"] = listing(confirmed=[order, *others.get("after", [])])
        fake_api.responses["get_order"] = lambda number: now and {**order, "order_number": number, **now}
        fake_api.responses["start_roll"] = {
            "roll_ends_at": "2030-01-01T01:00:00", "booster_earnings": 65000, "required_boosters": 1,
        }
        return payment
    return set_up


@pytest.mark.parametrize("now", [
    {"status": "in_progress", **BEA_HAS_IT},  # an admin gave it to her, and that opens its own ticket
    {"status": "cancelled"},
    None,
], ids=["assigned", "cancelled", "the API does not answer"])
async def test_an_order_that_changed_while_its_payment_ticket_closed_is_left_for_the_next_pass(
    booster_cog, fake_api, fake_guild, orders_channel, booster_member, meanwhile, now,
):
    """It went on with what it had read before the wait, and offered an order that somebody had. One that has its booster
    does not wait: the API starts it, or not, with how it is at that moment (test_one_ticket.py)."""
    payment = meanwhile(now)

    await booster_cog.check_orders_task.coro(booster_cog)

    assert payment.deleted and fake_guild.created == [] and booster_member.dms == [] and orders_channel.sent == []
    assert fake_api.called("start_roll") == []
    # Only that its payment ticket is gone
    assert [change for (_, change), _ in fake_api.called("update_order")] == [
        {"discord_channel_id": None, "deleted_channel_id": "77"},
    ]
    assert "WOW-0001" not in booster_cog.posted_orders


@pytest.mark.parametrize("error", [forbidden, not_found])
async def test_the_order_is_read_again_also_when_its_payment_ticket_cannot_be_deleted(
    booster_cog, fake_guild, orders_channel, booster_member, meanwhile, monkeypatch, error,
):
    """The wait was the same: somebody deleted the channel meanwhile, or Discord does not let the bot do it."""
    payment = meanwhile({"status": "in_progress", **BEA_HAS_IT})

    async def delete(reason=None):
        raise error()
    monkeypatch.setattr(payment, "delete", delete)

    await booster_cog.check_orders_task.coro(booster_cog)

    assert payment.sent and fake_guild.created == [] and booster_member.dms == [] and orders_channel.sent == []


async def test_an_order_that_is_being_assigned_after_the_wait_is_left_alone(booster_cog, fake_guild, orders_channel, meanwhile):
    """/admin assign has begun, and the API does not know it yet. The command opens the ticket."""
    meanwhile({"status": "confirmed"})

    async with booster_cog.opening_ticket("WOW-0001"):
        await booster_cog.check_orders_task.coro(booster_cog)

    assert fake_guild.created == [] and orders_channel.sent == []


async def test_an_order_that_is_the_same_after_the_wait_goes_on(booster_cog, fake_api, orders_channel, meanwhile):
    meanwhile({"discord_channel_id": None})

    await booster_cog.check_orders_task.coro(booster_cog)

    assert [message.embed.title for message in orders_channel.sent] == ["Order Available: WOW-0001"]


async def test_the_orders_that_come_after_a_wait_are_read_again_too(
    booster_cog, fake_api, orders_channel, make_order, meanwhile,
):
    """The list is from before the wait for all of them."""
    second = make_order(order_number="WOW-0002", status="confirmed")
    meanwhile({"status": "in_progress", **BEA_HAS_IT}, after=[second])

    await booster_cog.check_orders_task.coro(booster_cog)

    assert orders_channel.sent == [] and fake_api.called("start_roll") == []
    assert fake_api.called("get_order") == [(("WOW-0001",), {}), (("WOW-0002",), {})]


async def test_an_order_is_not_read_twice_without_a_wait(booster_cog, fake_api, orders_channel, make_order):
    fake_api.responses["list_orders"] = listing(confirmed=[make_order(status="confirmed")])
    fake_api.responses["start_roll"] = {"roll_ends_at": "2030-01-01T01:00:00", "booster_earnings": 65000, "required_boosters": 1}

    await booster_cog.check_orders_task.coro(booster_cog)

    assert len(orders_channel.sent) == 1 and fake_api.called("get_order") == []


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
