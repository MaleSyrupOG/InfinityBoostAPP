"""The roll message is painted by one pure function from the state the backend sends."""
from datetime import datetime, timezone

import discord
import pytest

from roll_embed import build_roll_embed, countdown, empty_roll_state, roll_lines, seconds_left
from tests.fakes import embed_fields

ANA = {"discord_id": "111", "username": "Ana", "roll_value": 87}
BEN = {"discord_id": "333", "username": "Ben", "roll_value": 12}
BOOSTER = {"discord_id": "111", "username": "Ana"}


@pytest.fixture
def state(make_order):
    def build(**changes) -> dict:
        return {**empty_roll_state(make_order()), **changes}
    return build


def closed(**changes) -> dict:
    return {"status": "confirmed", "closed": True, **changes}


def test_open_round_without_rolls_invites_to_roll(make_order, state):
    embed = build_roll_embed(make_order(), state())

    assert embed.title == "🎲 Order Available: WOW-0001"
    assert embed.description == "Click your role to roll. **Highest roll wins.**"
    assert embed_fields(embed) == {
        "Service": "Mythic+ 10", "Region": "EU Horde", "Your Payout": "65,000g", "Total": "100,000g", "Character": "Thrall-Draenor",
    }
    assert embed.footer.text is None  # the text says it


def test_open_team_round_says_what_the_roll_decides(make_order, state):
    order = make_order(required_boosters=4, booster_earnings=16250)

    waiting = build_roll_embed(order, state())
    rolled = build_roll_embed(order, state(rolls=[ANA]))

    assert waiting.description == (
        "Click your role to roll. Highest roll leads a team of **4**, and chooses the rest of it in My Orders or with `/invite`."
    )
    assert embed_fields(rolled)["Leader Roll"] == "The winner leads a team of 4 boosters"
    assert embed_fields(waiting)["Your Payout"] == embed_fields(rolled)["Your Payout"] == "16,250g each"


def test_open_round_with_rolls_shows_them_and_the_stored_deadline(make_order, state):
    embed = build_roll_embed(make_order(), state(rolls=[ANA, BEN], roll_ends_at="2026-12-26T10:00:10"))

    fields = embed_fields(embed)
    assert embed.description.endswith("**Highest roll wins.**")
    assert fields["Total"] == "100,000g"
    assert fields["🎲 Current Rolls"] == "🥇 Ana: **87**\n🎲 Ben: **12**"
    # Discord turns the mark into a countdown, and only outside the footer. No length is
    # promised: each environment configures its own.
    epoch = int(datetime(2026, 12, 26, 10, 0, 10, tzinfo=timezone.utc).timestamp())
    assert fields["Roll Timer"] == f"⏱️ It closes <t:{epoch}:R>"
    assert "10 seconds" not in str(embed.to_dict())


def test_solo_winner_is_pending_acceptance(make_order, state):
    embed = build_roll_embed(make_order(), state(**closed(
        rolls=[ANA, BEN], winner=ANA, booster=BOOSTER,
        pending_acceptance=True, invitation_expires_at="2026-12-26T10:30:10",
    )))

    assert embed.title == "🎲 Roll Won: WOW-0001"
    assert embed.description == "**Ana** won the roll with **87**, and has to accept the order."
    assert embed.color == discord.Color.green()
    assert embed_fields(embed) == {
        "Service": "Mythic+ 10",
        "Region": "EU Horde",
        "Winner": "<@111> (🎲 87)",
        # Until when, and not how long: the message can be painted well after the round closed.
        "Time to Accept": f"⏱️ Ends {countdown('2026-12-26T10:30:10')}",
        "All Rolls": "🏆 Ana: **87**\n🎲 Ben: **12**",
    }


def test_team_winner_is_the_leader(make_order, state):
    embed = build_roll_embed(make_order(required_boosters=4), state(**closed(
        rolls=[ANA, BEN], winner=ANA, booster=BOOSTER,
    )))

    assert embed.title == "🎯 Order Assigned: WOW-0001"
    assert embed.description == "**Ana** won with a roll of **87**, and leads the team."
    assert embed.color == discord.Color.teal()
    assert embed_fields(embed)["Winner"] == "<@111> (🎲 87)"


@pytest.mark.parametrize("change, title, description", [
    (closed(), "⏰ Roll Expired: WOW-0001", "No boosters rolled for this order."),
    (closed(status="in_progress", winner=ANA, rolls=[ANA], booster=BOOSTER),
     "🎯 Order Assigned: WOW-0001", "**Ana** accepted the order."),
    # Named by an admin while the roll was open: nobody won it.
    (closed(status="in_progress", booster=BOOSTER),
     "🎯 Order Assigned: WOW-0001", "**Ana** has been assigned to this order."),
    (closed(status="cancelled"), "🎲 Roll Closed: WOW-0001", "This order is no longer open for rolls."),
    # The winner and the booster stay on a cancelled order: neither of them is going to do it.
    (closed(status="cancelled", winner=ANA, rolls=[ANA], booster=BOOSTER),
     "🎲 Roll Closed: WOW-0001", "This order is no longer open for rolls."),
    (closed(status="cancelled", booster=BOOSTER),
     "🎲 Roll Closed: WOW-0001", "This order is no longer open for rolls."),
    # Somebody rolled, and whoever won said no before the bot heard of it.
    (closed(rolls=[ANA]), "🎲 Roll Closed: WOW-0001", "This order is no longer open for rolls."),
], ids=[
    "nobody rolled", "accepted", "assigned by hand", "cancelled", "cancelled after it was won",
    "cancelled after it was assigned", "declined",
])
def test_a_closed_round_says_how_it_ended(change, title, description, make_order, state):
    embed = build_roll_embed(make_order(), state(**change))

    assert (embed.title, embed.description) == (title, description)


@pytest.mark.parametrize("name", ["Ana", "x" * 100])
def test_a_long_list_of_rolls_fits_in_a_field(name, state):
    # Discord refuses a field over 1024 characters, and with it the whole edit.
    rolls = [{"discord_id": str(i), "username": name, "roll_value": 100 - i % 100} for i in range(200)]

    text = roll_lines(state(rolls=rolls))

    lines = text.split("\n")
    assert len(text.encode("utf-16-le")) // 2 <= 1024  # the strictest way to count an emoji
    assert lines[0] == f"🥇 {name[:32]}: **100**"
    assert lines[-1] == f"… and {200 - (len(lines) - 1)} more"
    assert len(lines) > 15


def test_every_roll_is_listed_when_they_fit(state):
    assert roll_lines(state()) == ""
    assert "more" not in roll_lines(state(rolls=[ANA, BEN]))


def test_seconds_left_never_goes_below_zero():
    now = datetime(2026, 12, 26, 10, 0, 0, tzinfo=timezone.utc)

    assert seconds_left("2026-12-26T10:00:10", now) == 10
    assert seconds_left("2026-12-26T09:59:00", now) == 0
    assert seconds_left(None, now) == 0
