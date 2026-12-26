"""The roll button: it sends the roll to the backend and announces it. The message follows the round's state."""
import re
from types import SimpleNamespace

import pytest

from tests.fakes import FakeMember, iso_in


class Followup:
    """The private answers a booster gets after submitting the role modal."""

    def __init__(self):
        self.sent: list[tuple] = []

    async def send(self, content=None, **kwargs):
        self.sent.append((content, kwargs))


@pytest.fixture
def interaction(fake_guild, orders_channel):
    def build(member) -> SimpleNamespace:
        return SimpleNamespace(user=member, guild=fake_guild, channel=orders_channel, followup=Followup())
    return build


async def test_the_view_keeps_no_countdown_of_its_own(make_order, make_roll_view):
    view = make_roll_view(make_order())

    # The backend closes the round, also when the bot is not there to do it.
    for gone in ("arm_timer", "finish_roll", "roll_task", "roll_started"):
        assert not hasattr(view, gone)


async def test_first_roll_is_announced_with_the_deadline_the_backend_stored(
    make_order, make_roll_view, fake_api, orders_channel, booster_member, interaction, no_sleep,
):
    # Posted with the long deadline of a round nobody rolled on yet.
    view = make_roll_view(make_order(roll_ends_at=iso_in(3600)))
    fake_api.responses["roll_on_order"] = {
        "order_number": "WOW-0001",
        "your_roll": 87,
        "all_rolls": [{"discord_id": "111", "username": "Ana", "roll_value": 87}],
        "roll_ends_at": iso_in(45),
    }
    event = interaction(booster_member)

    await view.handle_roll(event, "Tank")

    assert fake_api.called("roll_on_order") == [(("WOW-0001", "111"), {"metadata": {"role": "Tank"}})]
    assert event.followup.sent == [("You rolled 87 as Tank!", {"ephemeral": True})]
    announced = re.fullmatch(
        r"🎲 \*\*Ana\*\* \(Tank\) rolled \*\*87\*\*! Timer started - (\d+) seconds remaining!",
        orders_channel.sent[0].content,
    )
    assert announced, orders_channel.sent[0].content
    assert 40 < int(announced[1]) <= 45
    assert len(orders_channel.sent) == 1
    # The backend sends the state of the round for this roll too: painting it here would be a second source.
    assert view.message.edits == []
    # Nothing waits here for the deadline.
    assert no_sleep == [] and fake_api.called("end_roll") == []


async def test_whoever_rolled_can_roll_again_in_the_next_round(
    make_order, make_roll_view, fake_api, booster_cog, booster_member, interaction,
):
    """A round that ends and opens again before the bot reads it goes on in the same message."""
    view = make_roll_view(make_order())
    ana = {"discord_id": "111", "username": "Ana", "roll_value": 87}
    fake_api.responses["roll_on_order"] = {"your_roll": 87, "all_rolls": [ana], "roll_ends_at": iso_in(45)}
    shown = []

    async def press():
        async def send_message(content, **kwargs):
            shown.append(content)

        async def send_modal(modal):
            shown.append(type(modal).__name__)

        event = interaction(booster_member)
        event.response = SimpleNamespace(send_message=send_message, send_modal=send_modal)
        await view.roll_button.callback(event)

    await view.handle_roll(interaction(booster_member), "Tank")
    await booster_cog.apply_roll_state({**view.state, "rolls": [ana], "roll_ends_at": iso_in(45)})
    await press()
    await booster_cog.apply_roll_state({**view.state, "rolls": [], "roll_ends_at": iso_in(3600)})
    await press()

    assert shown == ["You have already rolled for this order!", "BoosterRollModal"]


async def test_roll_announcements_never_ping_whoever_the_booster_typed(
    make_order, make_roll_view, fake_api, orders_channel, booster_member, interaction,
):
    view = make_roll_view(make_order())
    rolls = []

    def roll(number, discord_id, metadata=None):
        rolls.append({"discord_id": discord_id, "username": discord_id, "roll_value": 50})
        return {"your_roll": 50, "all_rolls": list(rolls), "roll_ends_at": iso_in(45)}

    fake_api.responses["roll_on_order"] = roll
    for member in (booster_member, FakeMember(333, "Ben")):
        await view.handle_roll(interaction(member), "@everyone")

    first, later = orders_channel.sent
    assert "Timer started" in first.content
    assert later.content == "🎲 **Ben** (@everyone) rolled **50**! (2 boosters in the roll)"
    # An empty "parse" list is what tells Discord to ping nobody.
    assert [message.sent_with["allowed_mentions"].to_dict() for message in (first, later)] == [
        {"parse": []}, {"parse": []},
    ]


@pytest.mark.parametrize("answer, shown", [
    ({"error": "Roll period has ended"}, "Roll period has ended"),
    (None, "Failed to register roll. Please try again."),
])
async def test_a_refused_roll_is_only_told_to_the_booster(
    answer, shown, make_order, make_roll_view, fake_api, orders_channel, booster_member, interaction,
):
    view = make_roll_view(make_order())
    fake_api.responses["roll_on_order"] = answer
    event = interaction(booster_member)

    await view.handle_roll(event, "Tank")

    assert event.followup.sent == [(shown, {"ephemeral": True})]
    assert orders_channel.sent == [] and view.message.edits == []


async def test_a_roll_announced_after_the_close_leaves_nothing_behind(
    make_order, make_roll_view, fake_api, orders_channel, booster_cog, booster_member, interaction,
):
    """The round can close between the roll and its announcement: both are messages Discord takes a while to send."""
    view = make_roll_view(make_order())
    roll = {"discord_id": "111", "username": "Ana", "roll_value": 87}
    fake_api.responses["get_order"] = make_order(status="confirmed")
    fake_api.responses["roll_on_order"] = {"your_roll": 87, "all_rolls": [roll], "roll_ends_at": iso_in(1)}
    event = interaction(booster_member)

    over = {
        "order_number": "WOW-0001", "status": "confirmed", "closed": True, "required_boosters": 1,
        "roll_ends_at": None, "rolls": [roll], "winner": roll,
        "booster": {"discord_id": "111", "username": "Ana"},
        "pending_acceptance": True, "invitation_expires_at": iso_in(1800),
    }
    fake_api.responses["get_order_rolls"] = over

    async def close_first(content=None, **kwargs):
        await booster_cog.apply_roll_state(over)

    event.followup.send = close_first
    await view.handle_roll(event, "Tank")
    for task in list(booster_cog._cleanup_tasks):
        await task

    assert view.message.embed.title == "🎲 Roll Won: WOW-0001"
    assert orders_channel.sent[-1].content.startswith("🎲 **Ana** (Tank) rolled **87**!")
    assert orders_channel.sent[-1].deleted is True
