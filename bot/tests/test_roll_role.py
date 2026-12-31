"""The role of a roll is chosen with one click: a button for each, and the role next to every name."""
import asyncio
from types import SimpleNamespace

import discord
import pytest

from cogs import tickets
from config import Config
from roll_embed import build_roll_embed, empty_roll_state, roll_lines
from shared_api import SharedAPIClient
from tests.fakes import FakeMember, FakeReply, embed_fields, iso_in

NUMBER = "WOW-0001"
BUTTONS = [
    ("order_roll:tank", "Tank"), ("order_roll:healer", "Healer"),
    ("order_roll:mdps", "Melee DPS"), ("order_roll:rdps", "Ranged DPS"),
]
ANA = {"discord_id": "111", "username": "Ana", "role": "mdps", "roll_value": 87}
BEN = {"discord_id": "333", "username": "Ben", "role": None, "roll_value": 12}  # rolled before there were roles
ALREADY = "You have already rolled on this order"


class Click:
    """The interaction of a click on a button, with what Discord was answered, in order."""

    def __init__(self, member, channel):
        self.user, self.channel = member, channel
        self.answers: list[tuple] = []
        self.response = SimpleNamespace(
            send_message=self._record("message"), defer=self._record("defer"), send_modal=self._record("modal"),
        )
        self.followup = SimpleNamespace(send=self._record("followup"))

    def _record(self, kind):
        async def answer(content=None, **kwargs):
            self.answers.append((kind, content, kwargs.get("ephemeral")))
        return answer

    @property
    def said(self) -> list[str]:
        return [content for _, content, _ in self.answers if content]


@pytest.fixture
def press(orders_channel):
    async def click(view, custom_id: str, member) -> Click:
        event = Click(member, orders_channel)
        button, = [child for child in view.children if child.custom_id == custom_id]
        await button.callback(event)
        return event
    return click


def accepts_one_roll(roll_value=87):
    """The API: one roll per person, whatever the role."""
    rolls = []

    def answer(number, discord_id, role):
        if any(roll["discord_id"] == discord_id for roll in rolls):
            return {"error": ALREADY}
        rolls.append({"discord_id": discord_id, "username": "Ana", "role": role, "roll_value": roll_value})
        return {"your_roll": roll_value, "all_rolls": list(rolls), "roll_ends_at": iso_in(10)}
    return answer


# ------------------------------------------------------------------- one click


async def test_the_round_offers_the_four_roles_in_one_row(make_order, make_roll_view):
    view = make_roll_view(make_order())

    assert [(button.custom_id, button.label) for button in view.children] == BUTTONS
    row, = view.to_components()  # as it is sent to Discord
    assert len(row["components"]) == 4
    assert view.is_persistent()


@pytest.mark.parametrize("custom_id, label", BUTTONS)
async def test_one_click_rolls_with_the_role_of_the_button(
    custom_id, label, press, make_order, make_roll_view, fake_api, orders_channel, booster_member,
):
    view = make_roll_view(make_order())
    fake_api.responses["roll_on_order"] = accepts_one_roll()

    event = await press(view, custom_id, booster_member)

    assert fake_api.called("roll_on_order") == [((NUMBER, "111", custom_id.split(":")[1]), {})]
    # Discord waits three seconds: it is answered before the API is asked, and only the booster reads it.
    assert event.answers == [("defer", None, True), ("followup", f"You rolled 87 as {label}.", True)]
    assert orders_channel.sent[0].content.startswith(f"🎲 **Ana** ({label}) rolled **87**. ")


async def test_the_click_is_answered_before_the_api_is_asked(make_order, make_roll_view, fake_api, booster_member):
    view, order_of_events = make_roll_view(make_order()), []

    async def slow_roll(*args):
        order_of_events.append("api")
        return {"error": "Roll period has ended"}

    fake_api.roll_on_order = slow_roll
    event = Click(booster_member, None)

    async def defer(**kwargs):
        order_of_events.append("defer")

    event.response.defer = defer
    await view.children[0].callback(event)

    assert order_of_events == ["defer", "api"]


async def test_two_clicks_at_once_are_one_roll(
    press, make_order, make_roll_view, fake_api, orders_channel, booster_member,
):
    view = make_roll_view(make_order())
    fake_api.responses["roll_on_order"] = accepts_one_roll()

    first, second = await asyncio.gather(
        press(view, "order_roll:tank", booster_member), press(view, "order_roll:healer", booster_member),
    )

    assert first.said == ["You rolled 87 as Tank."] and second.said == [ALREADY]
    assert len(orders_channel.sent) == 1


async def test_the_checks_before_the_click_stay(
    press, make_order, make_roll_view, fake_api, booster_member, monkeypatch,
):
    view = make_roll_view(make_order())
    view.state = {**view.state, "rolls": [ANA]}
    assert (await press(view, "order_roll:tank", booster_member)).answers == [
        ("message", "You have already rolled for this order.", True),
    ]
    monkeypatch.setattr(Config, "BOOSTER_ROLE_ID", 777)
    stranger = FakeMember(444, "Eve", [1])
    assert (await press(view, "order_roll:tank", stranger)).answers == [
        ("message", "You need the Booster role to roll for orders.", True),
    ]
    assert fake_api.called("roll_on_order") == []


# ------------------------------------------------------- what the API refuses


@pytest.fixture
def real_api():
    """The real client over a session that gives one answer."""
    def build(status, payload):
        requests = []

        def post(url, json=None):
            requests.append((url, json))
            return FakeReply(status, payload)

        return SharedAPIClient(SimpleNamespace(api_client=SimpleNamespace(
            session=SimpleNamespace(post=post),
        ))), requests
    return build


@pytest.mark.parametrize("status, reason", [
    (404, "Sign in once with Discord at http://web.test, then click your role again."),
    (403, "Only boosters can roll on orders. If you are one, sign in with Discord at http://web.test, then click your role again."),
    (403, "Not eligible for this roll"),
    (404, "Order not found"),
    (400, ALREADY),
])
async def test_the_booster_reads_why_the_api_refused(
    status, reason, real_api, press, make_order, make_roll_view, orders_channel, booster_member,
):
    view = make_roll_view(make_order())
    view.api, requests = real_api(status, {"detail": reason})

    event = await press(view, "order_roll:rdps", booster_member)

    assert requests == [(f"/bot/orders/{NUMBER}/roll", {"discord_id": "111", "role": "rdps"})]
    assert event.answers[-1] == ("followup", reason, True)
    assert orders_channel.sent == []


@pytest.mark.parametrize("status, payload", [(500, {}), (422, {"detail": [{"loc": ["body", "role"]}]})])
async def test_a_failure_is_not_shown_as_a_reason(
    status, payload, real_api, press, make_order, make_roll_view, booster_member,
):
    view = make_roll_view(make_order())
    view.api, _ = real_api(status, payload)

    assert (await press(view, "order_roll:tank", booster_member)).said == [
        "Your roll was not saved. The server does not answer. Try again, or use the website.",
    ]


# --------------------------------------------------------------- after a restart


async def test_old_and_new_buttons_are_answered_after_a_restart(press, fake_api, booster_member):
    view = tickets.StaleOrderRollView()

    # One view for the messages of both versions: Discord finds it by these ids.
    ids = [button.custom_id for button in view.children]
    assert sorted(ids) == sorted(["order_roll", *(custom_id for custom_id, _ in BUTTONS)])
    assert view.is_persistent()
    for custom_id in ids:
        event = await press(view, custom_id, booster_member)
        (kind, text, private), = event.answers
        assert (kind, private) == ("message", True) and "is not here any more" in text
    assert fake_api.calls == []


async def test_a_round_taken_up_again_changes_the_old_button_for_the_new_ones(
    press, booster_cog, fake_api, fake_bot, orders_channel, make_order, booster_member,
):
    order = make_order(roll_ends_at=iso_in(60))
    old = discord.ui.View(timeout=None)
    old.add_item(discord.ui.Button(label="🎲 Roll for Order", custom_id="order_roll"))
    message = await orders_channel.send(embed=build_roll_embed(order, empty_roll_state(order)), view=old)
    message.author = fake_bot.user
    state = {**empty_roll_state(order), "rolls": [BEN]}
    fake_api.responses.update({"get_order_rolls": state, "get_order": order, "roll_on_order": accepts_one_roll()})

    assert await booster_cog.sync_roll(NUMBER)

    assert [button.custom_id for button in message.view.children] == [custom_id for custom_id, _ in BUTTONS]
    assert (await press(message.view, "order_roll:healer", booster_member)).said == ["You rolled 87 as Healer."]


# ------------------------------------------------- the role next to the name


@pytest.mark.parametrize("closed, icon", [(False, "🥇"), (True, "🏆")])
def test_the_list_says_the_role_of_each_roll(closed, icon, make_order):
    state = {**empty_roll_state(make_order()), "closed": closed, "rolls": [ANA, BEN], "winner": ANA if closed else None}

    # Ben rolled before there were roles: nothing takes its place.
    assert roll_lines(state) == f"{icon} Ana (Melee DPS): **87**\n🎲 Ben: **12**"


@pytest.mark.parametrize("name", ["x" * 100, "@everyone **`_~|" * 3, "🦄" * 32], ids=["long", "marks", "emojis"])
def test_an_odd_name_with_the_longest_role_fits_in_a_field(name, make_order):
    rolls = [{"discord_id": str(i), "username": name, "role": "rdps", "roll_value": 100} for i in range(100)]
    state = {**empty_roll_state(make_order()), "rolls": rolls}

    text = embed_fields(build_roll_embed(make_order(), state))["🎲 Current Rolls"]

    assert len(text.encode("utf-16-le")) // 2 <= 1024  # the strictest way to count an emoji
    assert text.startswith(f"🥇 {name[:32]} (Ranged DPS): **100**\n")
    assert text.split("\n")[-1].startswith("… and ")


@pytest.mark.parametrize("winner, shown", [(ANA, "<@111> (🎲 87, Melee DPS)"), ({**ANA, "role": None}, "<@111> (🎲 87)")])
@pytest.mark.parametrize("required_boosters", [1, 4])
def test_the_closed_round_says_the_role_of_the_winner(winner, shown, required_boosters, make_order):
    order = make_order(required_boosters=required_boosters)
    state = {
        **empty_roll_state(order), "status": "confirmed", "closed": True, "rolls": [winner], "winner": winner,
        "booster": {"discord_id": "111", "username": "Ana"}, "pending_acceptance": required_boosters == 1,
        "invitation_expires_at": iso_in(1800) if required_boosters == 1 else None,
    }

    assert embed_fields(build_roll_embed(order, state))["Winner"] == shown


@pytest.mark.parametrize("round_read, name, mention", [
    ({"winner": ANA}, "**Ana** (Melee DPS)", "<@111> (Melee DPS)"),
    ({"winner": {**ANA, "role": None}}, "**Ana**", "<@111>"),
    ({"winner": BEN}, "**Ana**", "<@111>"),
    ({"winner": None}, "**Ana**", "<@111>"),
    (None, "**Ana**", "<@111>"),
], ids=["with role", "old roll", "somebody else won", "nobody won", "the API does not answer"])
async def test_the_ticket_of_an_accepted_order_says_the_role(
    round_read, name, mention, booster_cog, fake_api, fake_guild, orders_channel, booster_member, make_order,
):
    fake_api.responses["get_order"] = make_order(status="in_progress", booster_discord_id="111")
    fake_api.responses["get_order_rolls"] = round_read
    message = await orders_channel.send(embed=discord.Embed(title=f"🎲 Roll Won: {NUMBER}"))

    assert await booster_cog.on_assignment_update(NUMBER, "accepted", "111") is True
    await asyncio.gather(*booster_cog._cleanup_tasks)

    ticket = fake_guild.created[0]["channel"]
    assert embed_fields(ticket.sent[0].embed)["Booster"] == mention
    assert message.embed.description == f"{name} accepted the order."


async def test_the_ticket_of_a_team_says_the_role_of_its_leader(
    booster_cog, make_roll_view, fake_api, fake_guild, booster_member, make_order,
):
    order = make_order(required_boosters=4)
    make_roll_view(order)
    state = {
        **empty_roll_state(order), "status": "confirmed", "closed": True, "rolls": [ANA, BEN], "winner": ANA,
        "booster": {"discord_id": "111", "username": "Ana"},
    }
    fake_api.responses["get_order_rolls"] = state
    fake_api.responses["get_order"] = {**order, "status": "confirmed"}

    await booster_cog.apply_roll_state(state)

    ticket = fake_guild.created[0]["channel"]
    assert embed_fields(ticket.sent[0].embed)["Booster"] == "<@111> (Melee DPS)"
