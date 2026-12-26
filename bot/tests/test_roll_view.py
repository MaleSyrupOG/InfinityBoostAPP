"""Pins what the roll view shows and does today (bot/cogs/tickets.py:513-849).

Later tasks change these rules on purpose: each change must first turn the
matching test red and then update it.
"""
import re
from types import SimpleNamespace

from tests.fakes import FakeMember, embed_fields, iso_in


class Followup:
    """The private answers a booster gets after submitting the role modal."""

    def __init__(self):
        self.sent: list[tuple] = []

    async def send(self, content=None, **kwargs):
        self.sent.append((content, kwargs))


async def test_embed_before_first_roll_invites_to_roll(make_order, make_roll_view):
    view = make_roll_view(make_order())

    await view.update_embed()

    edit = view.message.edits[-1]
    embed = edit["embed"]
    assert edit["view"] is view
    assert embed.title == "Order Available: WOW-0001"
    assert embed.description == (
        "A new order is ready for boosters! Click the button to roll. **Highest roll wins!**"
    )
    assert embed_fields(embed) == {
        "Service": "Mythic+ 10",
        "Region": "EU",
        "Total": "100,000g",
        "Character": "Thrall-Draenor",
    }
    assert embed.footer.text == "Click the button below to roll for this order!"


async def test_embed_after_first_roll_lists_rolls_and_promises_ten_seconds(make_order, make_roll_view):
    view = make_roll_view(make_order())
    view.rolls = [
        {"discord_id": "333", "username": "Ben", "roll_value": 12},
        {"discord_id": "111", "username": "Ana", "roll_value": 87},
    ]
    view.roll_started = True

    await view.update_embed()

    embed = view.message.edits[-1]["embed"]
    assert embed_fields(embed)["🎲 Current Rolls"] == "🥇 Ana: **87**\n🎲 Ben: **12**"
    assert embed.footer.text == "⏱️ Roll ends in 10 seconds from first roll! Highest roll wins!"


async def test_embed_with_timer_started_and_no_known_rolls_says_no_one_yet(make_order, make_roll_view):
    view = make_roll_view(make_order())
    view.roll_started = True

    await view.update_embed()

    assert embed_fields(view.message.edits[-1]["embed"])["🎲 Current Rolls"] == "No one yet"


async def test_team_embed_shows_the_leader_roll_line(make_order, make_roll_view):
    view = make_roll_view(make_order(required_boosters=4, booster_earnings=16250))

    await view.update_embed()

    assert embed_fields(view.message.edits[-1]["embed"])["Leader roll"] == "4 boosters · 16,250g each"


async def test_first_roll_is_announced_and_arms_the_close_at_the_deadline(
    make_order, make_roll_view, fake_api, fake_guild, orders_channel, booster_member, no_sleep,
):
    # Posted with the long deadline of a round nobody rolled on yet.
    view = make_roll_view(make_order(roll_ends_at=iso_in(3600)))
    fake_api.responses["roll_on_order"] = {
        "order_number": "WOW-0001",
        "your_roll": 87,
        "all_rolls": [{"discord_id": "111", "username": "Ana", "roll_value": 87}],
        "roll_ends_at": iso_in(45),
    }
    interaction = SimpleNamespace(
        user=booster_member, guild=fake_guild, channel=orders_channel, followup=Followup(),
    )

    await view.handle_roll(interaction, "Tank")

    assert fake_api.called("roll_on_order") == [(("WOW-0001", "111"), {"metadata": {"role": "Tank"}})]
    assert interaction.followup.sent == [("You rolled 87 as Tank!", {"ephemeral": True})]
    announced = re.fullmatch(
        r"🎲 \*\*Ana\*\* \(Tank\) rolled \*\*87\*\*! Timer started - (\d+) seconds remaining!",
        orders_channel.sent[0].content,
    )
    assert announced, orders_channel.sent[0].content
    assert 40 < int(announced[1]) <= 45
    assert len(orders_channel.sent) == 1
    assert embed_fields(view.message.edits[-1]["embed"])["🎲 Current Rolls"] == "🥇 Ana: **87**"
    assert fake_api.called("end_roll") == []

    await view.roll_task

    assert len(no_sleep) == 1
    assert 40 < no_sleep[0] <= 45
    assert fake_api.called("end_roll") == [(("WOW-0001",), {})]


async def test_roll_announcements_never_ping_whoever_the_booster_typed(
    make_order, make_roll_view, fake_api, fake_guild, orders_channel, booster_member,
):
    view = make_roll_view(make_order())
    rolls = []

    def roll(number, discord_id, metadata=None):
        rolls.append({"discord_id": discord_id, "username": discord_id, "roll_value": 50})
        return {"your_roll": 50, "all_rolls": list(rolls), "roll_ends_at": iso_in(45)}

    fake_api.responses["roll_on_order"] = roll
    for member in (booster_member, FakeMember(333, "Ben")):
        interaction = SimpleNamespace(
            user=member, guild=fake_guild, channel=orders_channel, followup=Followup(),
        )
        await view.handle_roll(interaction, "@everyone")

    first, later = orders_channel.sent
    assert "Timer started" in first.content
    assert later.content == "🎲 **Ben** (@everyone) rolled **50**! (2 boosters in the roll)"
    # An empty "parse" list is what tells Discord to ping nobody.
    assert [message.sent_with["allowed_mentions"].to_dict() for message in (first, later)] == [
        {"parse": []}, {"parse": []},
    ]


async def test_finish_roll_of_a_team_closes_through_the_api_and_opens_the_ticket_at_once(
    make_order, make_roll_view, fake_api, fake_guild, booster_cog, booster_member, customer_member, no_sleep,
):
    view = make_roll_view(make_order(required_boosters=4, booster_earnings=16250))
    fake_api.responses["end_roll"] = {
        "order_number": "WOW-0001",
        "winner": {"discord_id": "111", "username": "Ana", "roll_value": 87},
        "all_rolls": [
            {"discord_id": "111", "username": "Ana", "roll_value": 87},
            {"discord_id": "333", "username": "Ben", "roll_value": 12},
        ],
        "status": "confirmed",
        "required_boosters": 4,
        "assembly_status": "assembling",
        "pending_acceptance": False,
        "invitation_expires_at": None,
    }

    await view.finish_roll(fake_guild, 0)

    assert fake_api.called("end_roll") == [(("WOW-0001",), {})]
    assert "WOW-0001" not in booster_cog._active_roll_views
    assert all(child.disabled for child in view.children)

    # A team leader has nothing to accept: the ticket is where the group is recruited.
    assert [created["name"] for created in fake_guild.created] == ["order-wow-0001"]
    ticket = fake_guild.created[0]["channel"]
    assert fake_api.called("update_order") == [
        (("WOW-0001", {"discord_channel_id": str(ticket.id)}), {}),
    ]

    final = view.message.edits[-1]["embed"]
    assert final.title == "🎉 Order Assigned: WOW-0001"
    assert final.description == "**Ana** won with a roll of **87**!"
    assert embed_fields(final)["Winner"] == "<@111> (🎲 87)"
    assert embed_fields(final)["All Rolls"] == "🏆 Ana: **87**\n🎲 Ben: **12**"
    assert embed_fields(final)["Ticket"] == ticket.mention

    winner_dm = booster_member.dms[0]["embed"]
    assert winner_dm.title == "🎉 You won the roll!"
    assert winner_dm.description == "You have been assigned to order **WOW-0001**"
    assert embed_fields(winner_dm)["Your Earnings"] == "16,250g"

    customer_dm = customer_member.dms[0]["embed"]
    assert customer_dm.title == "Booster Assigned!"
    assert customer_dm.description == "**Ana** has been assigned to your order **WOW-0001**"

    # The announcement is removed 20 s later.
    assert 20 in no_sleep
    assert view.message.deleted is True


async def test_finish_roll_without_rolls_shows_roll_expired(make_order, make_roll_view, fake_api, fake_guild):
    view = make_roll_view(make_order())
    fake_api.responses["end_roll"] = {
        "order_number": "WOW-0001",
        "winner": None,
        "message": "No boosters rolled. Order returned to confirmed status.",
    }

    await view.finish_roll(fake_guild, 0)

    final = view.message.edits[-1]["embed"]
    assert final.title == "⏰ Roll Expired: WOW-0001"
    assert final.description == "No boosters rolled for this order."
    assert fake_guild.created == []
