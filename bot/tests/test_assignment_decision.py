"""The winner of a solo roll answers from the DM, and Discord shows every answer, wherever it was given."""
import asyncio
import json
from types import SimpleNamespace

import discord
import pytest

import webhook_handlers
from cogs.tickets import AssignmentDecisionView, order_number_from_dm
from config import Config
from roll_embed import build_released_embed, build_roll_embed, empty_roll_state, winner_in
from shared_api import SharedAPIClient
from tests.fakes import FakeChannel, FakeMessage, iso_in

NUMBER = "WOW-0001"
ANA = {"discord_id": "111", "username": "Ana", "roll_value": 87}

ACCEPTED = "✅ You accepted order **WOW-0001**. Your ticket is being created."
DECLINED = "↩️ You declined order **WOW-0001**. It goes back to the queue."
EXPIRED = "⌛ Your time to accept order **WOW-0001** ran out. It goes back to the queue."
OVER = "Order **WOW-0001** is no longer waiting for your answer."
NOTHING_TO_ANSWER = (
    "This order is no longer waiting for your answer: you already gave it, "
    "your time ran out, or it was given to another booster."
)


def round_state(**changes) -> dict:
    return {**empty_roll_state({"order_number": NUMBER}), "roll_ends_at": iso_in(3600), **changes}


def won(**changes) -> dict:
    return round_state(**{
        "status": "confirmed", "closed": True, "roll_ends_at": None, "rolls": [ANA], "winner": ANA,
        "booster": {"discord_id": "111", "username": "Ana"},
        "pending_acceptance": True, "invitation_expires_at": iso_in(1800), **changes,
    })


# What the API answers once the winner is gone: the rolls stay, with nobody on the order.
RELEASED = won(winner=None, booster=None, pending_acceptance=False, invitation_expires_at=None)


def list_orders(fake_api, confirmed=()):
    fake_api.responses["list_orders"] = lambda status=None, **kwargs: list(confirmed) if status == "confirmed" else []


async def check_orders(cog):
    """One pass of the 15-second order check."""
    await cog.check_orders_task.coro(cog)


async def cleaned(cog):
    """The channel once the 20-second deletions are done."""
    await asyncio.gather(*cog._cleanup_tasks)


def discord_down():
    return discord.HTTPException(SimpleNamespace(status=500, reason="Server Error"), "try again")


@pytest.fixture
def pending(make_order):
    """The order while its winner has not answered."""
    return make_order(
        status="confirmed", booster_id="b-1", booster_discord_id="111",
        pending_acceptance=True, invitation_expires_at=iso_in(1800),
    )


@pytest.fixture
def free(make_order):
    """The same order once the winner said no, or ran out of time."""
    return make_order(status="confirmed")


@pytest.fixture
def announced(booster_cog, orders_channel, booster_member, pending):
    """A closed round as the bot leaves it: the message of the channel and the DM with its buttons."""
    async def announce():
        channel_message = await orders_channel.send(embed=build_roll_embed(pending, won()))
        assert await booster_cog.send_pending_acceptance_dm(booster_member, pending) is True
        return channel_message, booster_member.dm_channel[-1]
    return announce


@pytest.fixture
def reopens(fake_api):
    """The API lets the bot open the next round."""
    fake_api.responses["start_roll"] = {"roll_ends_at": iso_in(3600), "booster_earnings": 65000, "required_boosters": 1}


# ------------------------------------------------------------------ the buttons


@pytest.fixture
def press(fake_api, booster_member):
    """Press a button of a DM, and the one of its question. Tells what the bot answered in private."""
    async def run(message, label):
        said, acknowledged, questions, asked = [], [], [], len(fake_api.calls)

        async def defer(**kwargs):
            # Before anything else: after 3 seconds Discord says that the interaction failed.
            assert len(fake_api.calls) == asked and said == []
            acknowledged.append(True)

        async def send(content=None, **kwargs):
            assert kwargs == {"ephemeral": True}
            said.append(content)

        async def ask(content, *, view, ephemeral):
            questions.append(view)

        async def take_off(view):
            return None

        interaction = SimpleNamespace(
            user=booster_member, message=message, edit_original_response=take_off,
            response=SimpleNamespace(defer=defer, send_message=ask), followup=SimpleNamespace(send=send),
        )
        button = next(b for b in AssignmentDecisionView(fake_api).children if b.label == label)
        await button.callback(interaction)
        assert len(questions) == (label == "Decline")  # what it says: test_asks_first.py
        for view in questions:
            await view.children[0].callback(interaction)
        assert acknowledged == [True]
        return said
    return run


async def test_the_buttons_survive_a_restart(booster_cog, fake_bot, fake_api):
    """They have fixed ids, and the order is read from the message."""
    await booster_cog.cog_load()

    view, = [view for view in fake_bot.views if isinstance(view, AssignmentDecisionView)]
    assert view.is_persistent()
    assert [child.custom_id for child in view.children] == ["assignment:accept", "assignment:decline"]


async def test_the_dm_says_which_order_it_is_about(announced):
    _, dm = await announced()

    assert order_number_from_dm(dm) == NUMBER
    assert order_number_from_dm(FakeMessage()) is None
    assert order_number_from_dm(FakeMessage(embed=discord.Embed(title="Something else"))) is None


@pytest.mark.parametrize("label, method, said", [
    ("Accept", "accept_assignment", ACCEPTED),
    ("Decline", "decline_assignment", DECLINED),
])
async def test_a_button_sends_the_answer_and_goes_away(label, method, said, announced, press, fake_api):
    _, dm = await announced()
    fake_api.responses[method] = {"success": True, "order_number": NUMBER, "status": "x"}

    assert await press(dm, label) == []

    assert [name for name, _, _ in fake_api.calls if name.endswith("_assignment")] == [method]
    assert fake_api.called(method) == [((NUMBER, "111"), {})]
    assert dm.edits == [{"content": said, "view": None}]


@pytest.mark.parametrize("refusal, said", [
    ("Assignment has expired", "Assignment has expired"),
    ("Your account has been suspended", "Your account has been suspended"),
    # What the API answers would not explain it: after an expiry or a decline the order has
    # no booster, and a second click finds nothing to answer.
    ("You are not the assigned booster", NOTHING_TO_ANSWER),
    ("No pending assignment found", NOTHING_TO_ANSWER),
])
async def test_a_late_button_says_why_and_goes_away(refusal, said, announced, press, fake_api):
    _, dm = await announced()
    fake_api.responses["accept_assignment"] = {"error": refusal}

    assert await press(dm, "Accept") == [said]

    assert dm.edits == [{"view": None}]


async def test_a_button_stays_when_the_api_does_not_answer(announced, press):
    _, dm = await announced()

    assert await press(dm, "Decline") == ["The server does not answer. Try again, or use the website."]

    assert dm.edits == []


async def test_a_button_on_a_message_without_its_order_asks_nothing(press, fake_api):
    message = FakeMessage(view=AssignmentDecisionView(fake_api))

    assert await press(message, "Accept") == ["This message is no longer linked to an order."]

    assert fake_api.calls == []


# --------------------------------------------- the answer was given somewhere else


@pytest.mark.parametrize("action, outcome, dm_says", [
    ("declined", "**Ana** declined the order.", DECLINED),
    ("expired", "**Ana** did not accept in time.", EXPIRED),
])
async def test_an_order_without_its_winner_is_offered_again(
    action, outcome, dm_says, booster_cog, fake_api, orders_channel, announced, free, reopens, no_sleep,
):
    channel_message, dm = await announced()
    booster_cog.posted_orders.add(NUMBER)
    booster_cog.accepted_orders.add(NUMBER)
    fake_api.responses["get_order"] = free

    assert await booster_cog.on_assignment_update(NUMBER, action, "111") is True

    assert channel_message.embed.title == "↩️ Back in the Queue: WOW-0001"
    assert channel_message.embed.description == outcome
    assert channel_message.embed.footer.text == "The order will be posted again for a new roll."
    assert channel_message.view is None
    assert dm.edits == [{"content": dm_says, "view": None}]
    assert NUMBER not in booster_cog.accepted_orders  # or the next winner would accept without a ticket

    list_orders(fake_api, confirmed=[free])
    await check_orders(booster_cog)
    await cleaned(booster_cog)
    assert channel_message.deleted is True and 20 in no_sleep
    assert [m.embed.title for m in orders_channel.sent if not m.deleted] == ["🎲 Order Available: WOW-0001"]
    assert len(fake_api.called("start_roll")) == 1


async def test_an_acceptance_on_the_web_takes_the_buttons_away(
    booster_cog, fake_api, announced, make_order, booster_member,
):
    _, dm = await announced()
    fake_api.responses["get_order"] = make_order(status="in_progress", booster_id="b-1", booster_discord_id="111")

    assert await booster_cog.on_assignment_update(NUMBER, "accepted", "111") is True

    assert dm.edits == [{"content": ACCEPTED, "view": None}]
    # The DM about the ticket is another message, and it stays as it was.
    assert [m.edits for m in booster_member.dm_channel[1:]] == [[]]


async def test_only_the_dms_about_that_order_lose_their_buttons(
    booster_cog, fake_api, announced, booster_member, make_order, free,
):
    """The same booster can be thinking about two orders, and may have won this one before."""
    _, first = await announced()
    other = make_order(order_number="WOW-0002", invitation_expires_at=iso_in(1800))
    await booster_cog.send_pending_acceptance_dm(booster_member, other)
    _, second = await announced()
    await booster_member.send("a plain message")
    fake_api.responses["get_order"] = free

    await booster_cog.on_assignment_update(NUMBER, "declined", "111")

    assert [len(m.edits) for m in booster_member.dm_channel] == [1, 0, 1, 0]
    assert first.view is None and second.view is None


@pytest.mark.parametrize("gone", ["left the server", "has no id", "DMs cannot be read"])
async def test_a_winner_who_cannot_be_reached_does_not_keep_the_order(
    gone, booster_cog, fake_api, fake_guild, booster_member, announced, free, monkeypatch,
):
    channel_message, _ = await announced()
    booster_cog.posted_orders.add(NUMBER)
    fake_api.responses["get_order"] = free
    if gone == "left the server":
        del fake_guild.members[111]
    if gone == "DMs cannot be read":
        async def fail(limit=None):
            raise discord_down()
            yield

        monkeypatch.setattr(booster_member, "history", fail)

    winner = None if gone == "has no id" else "111"
    assert await booster_cog.on_assignment_update(NUMBER, "declined", winner) is True

    name = "Ana" if gone == "DMs cannot be read" else "The winner"
    assert channel_message.embed.description == f"**{name}** declined the order."
    assert NUMBER not in booster_cog.posted_orders


async def test_a_winner_out_of_the_cache_is_looked_up(
    booster_cog, fake_api, fake_guild, announced, free, monkeypatch,
):
    channel_message, dm = await announced()
    fake_api.responses["get_order"] = free
    monkeypatch.setattr(fake_guild, "get_member", lambda member_id: None)

    assert await booster_cog.on_assignment_update(NUMBER, "declined", "111") is True

    assert channel_message.embed.description == "**Ana** declined the order."
    assert dm.edits == [{"content": DECLINED, "view": None}]


@pytest.mark.parametrize("failure", ["api", "guild", "channel"])
async def test_the_order_is_offered_again_even_if_the_answer_cannot_be_shown(
    failure, booster_cog, fake_api, fake_bot, orders_channel, announced, free, reopens, monkeypatch,
):
    await announced()
    booster_cog.posted_orders.add(NUMBER)

    async def unreadable(limit=None):
        raise discord_down()
        yield

    with monkeypatch.context() as broken:
        if failure != "api":
            fake_api.responses["get_order"] = free
        if failure == "guild":
            broken.setattr(fake_bot, "guild", SimpleNamespace(id=0))
        if failure == "channel":
            broken.setattr(orders_channel, "history", unreadable)
        shown = await booster_cog.on_assignment_update(NUMBER, "expired", "111")

    # Without an answer of the API or a server there is nothing to show it on. The webhook says so.
    assert shown is (failure == "channel")
    fake_api.responses["get_order"] = free
    list_orders(fake_api, confirmed=[free])
    await check_orders(booster_cog)
    assert orders_channel.sent[-1].embed.title == "🎲 Order Available: WOW-0001"


# --------------------------------------------------- notices that come late, or twice


async def test_a_late_notice_leaves_the_next_round_alone(
    booster_cog, fake_api, orders_channel, announced, make_order, free, reopens,
):
    """The order check saw it first and offered the order again."""
    old, _ = await announced()
    list_orders(fake_api, confirmed=[free])
    await check_orders(booster_cog)
    offer = orders_channel.sent[-1]
    fake_api.responses["get_order"] = make_order(status="rolling")

    assert await booster_cog.on_assignment_update(NUMBER, "declined", "111") is True
    await cleaned(booster_cog)

    assert offer.edits == [] and offer.deleted is False
    assert booster_cog._active_roll_views[NUMBER] is offer.view and not offer.view.is_finished()
    # The one that still said "Pending acceptance" does go.
    assert old.embed.title == "↩️ Back in the Queue: WOW-0001" and old.deleted is True


async def test_a_late_notice_does_not_answer_for_the_next_winner(booster_cog, fake_api, announced, pending):
    channel_message, dm = await announced()
    fake_api.responses["get_order"] = pending  # the next round is over too, and its winner is thinking

    assert await booster_cog.on_assignment_update(NUMBER, "declined", "111") is True

    assert channel_message.edits == [] and dm.edits == []


@pytest.mark.parametrize("notice", ["closure", "answer"])
async def test_a_repeated_notice_does_not_bring_the_winner_back(
    notice, booster_cog, fake_api, announced, booster_member, free,
):
    channel_message, dm = await announced()
    fake_api.responses["get_order"] = free
    fake_api.responses["get_order_rolls"] = RELEASED
    await booster_cog.on_assignment_update(NUMBER, "declined", "111")

    if notice == "closure":
        assert await booster_cog.apply_roll_state(won()) is True
    else:
        assert await booster_cog.on_assignment_update(NUMBER, "declined", "111") is True

    assert channel_message.embed.title == "↩️ Back in the Queue: WOW-0001"
    assert len(channel_message.edits) == 1 and len(dm.edits) == 1
    assert len(booster_member.dms) == 1
    assert NUMBER not in booster_cog.posted_orders


@pytest.mark.parametrize("answer", ["declined", "accepted"])
async def test_a_winner_who_answers_while_their_victory_is_being_shown(
    answer, booster_cog, fake_api, fake_guild, orders_channel, booster_member, make_order, make_roll_view,
    free, reopens, monkeypatch,
):
    """They were quicker on the web than the bot in Discord: the order check puts it right."""
    view = make_roll_view(make_order())
    view.message = await orders_channel.send(embed=build_roll_embed(make_order(), round_state(rolls=[ANA])), view=view)
    fake_api.responses["get_order_rolls"] = won()
    send, telling, go_on = booster_member.send, asyncio.Event(), asyncio.Event()

    async def slow_send(*args, **kwargs):
        telling.set()
        await go_on.wait()
        return await send(*args, **kwargs)

    monkeypatch.setattr(booster_member, "send", slow_send)
    closing = asyncio.create_task(booster_cog.apply_roll_state(won()))
    await telling.wait()
    if answer == "declined":
        fake_api.responses.update({"get_order": free, "get_order_rolls": RELEASED})
    else:
        fake_api.responses.update({
            "get_order": make_order(status="in_progress", booster_id="b-1", booster_discord_id="111"),
            "get_order_rolls": won(status="in_progress", pending_acceptance=False, invitation_expires_at=None),
        })
    noticing = asyncio.create_task(booster_cog.on_assignment_update(NUMBER, answer, "111"))
    if answer == "declined":
        await noticing  # An acceptance writes to the winner too, and has to wait
    go_on.set()
    await asyncio.gather(closing, noticing)
    victory = next(m for m in booster_member.dm_channel if m.embed.title == "🎲 You Won the Roll")
    assert victory.view is not None

    list_orders(fake_api, confirmed=[free] if answer == "declined" else [])
    await check_orders(booster_cog)
    await cleaned(booster_cog)

    assert victory.view is None and view.message.deleted is True
    if answer == "declined":
        assert view.message.embed.title == "↩️ Back in the Queue: WOW-0001"
        assert orders_channel.sent[-1].embed.title == "🎲 Order Available: WOW-0001"
    else:
        assert victory.content == ACCEPTED
        assert [created["name"] for created in fake_guild.created] == ["order-wow-0001"]


# ----------------------------------------------------------- when the notice is lost


async def test_the_order_check_offers_again_an_order_whose_winner_is_gone(
    booster_cog, fake_api, orders_channel, announced, pending, free, reopens,
):
    channel_message, dm = await announced()
    booster_cog.posted_orders.add(NUMBER)
    list_orders(fake_api, confirmed=[pending])
    await check_orders(booster_cog)

    list_orders(fake_api, confirmed=[free])
    fake_api.responses["get_order"] = free
    await check_orders(booster_cog)
    await check_orders(booster_cog)
    await cleaned(booster_cog)

    # Nobody told the bot if they declined or ran out of time.
    assert channel_message.embed.title == "↩️ Back in the Queue: WOW-0001"
    assert channel_message.embed.description == "**Ana** did not take the order."
    assert channel_message.deleted is True
    assert dm.edits == [{"content": OVER, "view": None}]
    assert [m.embed.title for m in orders_channel.sent if not m.deleted] == ["🎲 Order Available: WOW-0001"]
    assert len(fake_api.called("get_order")) == 1


@pytest.mark.parametrize("answer", ["declined", "accepted"])
async def test_a_restarted_bot_ends_the_win_that_was_answered_meanwhile(
    answer, booster_cog, fake_api, fake_guild, orders_channel, announced, make_order, free, reopens,
):
    """The channel is all it has: it said "Pending acceptance" for ever, next to the new offer."""
    channel_message, dm = await announced()
    if answer == "declined":
        list_orders(fake_api, confirmed=[free])
        now = make_order(status="rolling")  # the first check offers it again
    else:
        list_orders(fake_api)
        now = make_order(status="in_progress", booster_id="b-1", booster_discord_id="111")

    await check_orders(booster_cog)  # The API does not say yet how the order is
    assert channel_message.edits == []
    list_orders(fake_api)
    fake_api.responses["get_order"] = now
    await check_orders(booster_cog)
    await check_orders(booster_cog)
    await cleaned(booster_cog)

    title = "↩️ Back in the Queue" if answer == "declined" else "🎲 Roll Closed"
    assert channel_message.embed.title == f"{title}: WOW-0001" and channel_message.deleted is True
    assert dm.edits == [{"content": OVER, "view": None}]
    offers = ["🎲 Order Available: WOW-0001"] if answer == "declined" else []
    assert [m.embed.title for m in orders_channel.sent if not m.deleted] == offers
    # Its ticket is for the check of the orders in progress, which looks if it has one (test_one_ticket.py).
    assert fake_guild.created == []
    assert len(fake_api.called("get_order")) == 2


async def test_a_restarted_bot_still_opens_the_ticket_of_a_winner_who_answers_later(
    booster_cog, fake_api, fake_guild, announced, pending, make_order,
):
    channel_message, dm = await announced()
    list_orders(fake_api, confirmed=[pending])
    await check_orders(booster_cog)
    assert channel_message.edits == [] and dm.edits == []

    list_orders(fake_api)
    fake_api.responses["get_order"] = make_order(status="in_progress", booster_id="b-1", booster_discord_id="111")
    await check_orders(booster_cog)

    assert channel_message.embed.title == "🎯 Order Assigned: WOW-0001"
    assert dm.edits == [{"content": ACCEPTED, "view": None}]
    assert [created["name"] for created in fake_guild.created] == ["order-wow-0001"]


@pytest.mark.parametrize("change", [
    {"status": "cancelled"},
    {"status": "in_progress", "booster_discord_id": "333"},
    # GET /bot/orders/{number} only names the booster by their Discord id.
    {"status": "confirmed", "booster_discord_id": "333"},
], ids=["cancelled", "started with another", "given to another"])
async def test_a_winner_who_no_longer_has_to_answer_loses_the_buttons(
    change, booster_cog, fake_api, announced, pending, make_order,
):
    channel_message, dm = await announced()
    booster_cog.posted_orders.add(NUMBER)
    list_orders(fake_api, confirmed=[pending])
    await check_orders(booster_cog)

    list_orders(fake_api)
    fake_api.responses["get_order"] = make_order(**change)
    await check_orders(booster_cog)

    assert channel_message.embed.title == "🎲 Roll Closed: WOW-0001"
    assert dm.edits == [{"content": OVER, "view": None}]
    assert NUMBER in booster_cog.posted_orders  # nobody has to offer it again


async def test_an_order_sent_back_to_pending_is_offered_when_it_is_confirmed_again(
    booster_cog, fake_api, orders_channel, announced, pending, make_order, free, reopens,
):
    """The end of their time comes while nobody has paid, and the bot is told only once."""
    channel_message, dm = await announced()
    booster_cog.posted_orders.add(NUMBER)
    list_orders(fake_api, confirmed=[pending])
    await check_orders(booster_cog)

    list_orders(fake_api)
    fake_api.responses["get_order"] = make_order(status="pending", booster_discord_id="111")
    await check_orders(booster_cog)
    assert channel_message.embed.title == "🎲 Roll Closed: WOW-0001"
    assert dm.edits == [{"content": OVER, "view": None}]

    list_orders(fake_api, confirmed=[free])  # the notice of the expiry was lost
    await check_orders(booster_cog)
    await check_orders(booster_cog)
    await cleaned(booster_cog)

    assert [m.embed.title for m in orders_channel.sent if not m.deleted] == ["🎲 Order Available: WOW-0001"]
    assert len(fake_api.called("start_roll")) == 1


async def test_an_order_paid_again_does_not_ask_for_gold_while_its_winner_answers(
    booster_cog, fake_api, fake_guild, pending,
):
    """It was sent back to be paid while the winner had to answer: the ticket of that payment went on asking for it."""
    payment = fake_guild.add_channel(FakeChannel(id=77, name="payment-wow-0001", category_id=30))
    list_orders(fake_api, confirmed=[{**pending, "discord_channel_id": "77"}])

    for _ in range(2):
        await check_orders(booster_cog)
    await cleaned(booster_cog)

    told, = payment.sent
    assert told.embed.title == "✅ Payment Confirmed" and "has to accept" in told.embed.description and payment.deleted
    assert fake_api.called("start_roll") == fake_guild.created == []


# --------------------------------------------------------------- what the embed says


def test_the_message_of_a_win_says_who_has_to_answer(make_order):
    """After a restart the bot has nothing else to find their DM with."""
    unlinked = {**ANA, "discord_id": None}

    assert winner_in(build_roll_embed(make_order(), won())) == "111"
    assert winner_in(build_roll_embed(make_order(), won(winner=unlinked, rolls=[unlinked]))) is None
    assert winner_in(build_released_embed(NUMBER, "Ana", None)) is None


def test_the_released_embed_names_the_reason_it_knows():
    said = [build_released_embed(NUMBER, "Ana", action).description for action in ("declined", "expired", None)]

    assert said == [
        "**Ana** declined the order.", "**Ana** did not accept in time.", "**Ana** did not take the order.",
    ]


# ------------------------------------------------------- the webhook and the client


@pytest.fixture
def send(monkeypatch, fake_bot):
    """Post a notice to the webhook the way the backend does."""
    monkeypatch.setattr(webhook_handlers, "_bot", fake_bot)
    monkeypatch.setattr(Config, "BOT_API_KEY", "test-key")

    async def post(action):
        async def body():
            return {"order_number": NUMBER, "action": action, "booster_discord_id": "111"}

        response = await webhook_handlers.handle_assignment_update(
            SimpleNamespace(headers={"X-Bot-Key": "test-key"}, json=body)
        )
        return response.status, json.loads(response.body)

    return post


@pytest.mark.parametrize("action", ["declined", "expired"])
async def test_the_webhook_takes_every_answer(action, send, booster_cog, fake_api, announced, free):
    channel_message, _ = await announced()

    # The API does not say how the order is: a 200 would hide that nothing was shown.
    assert (await send(action))[0] == 503
    assert channel_message.edits == []

    fake_api.responses["get_order"] = free
    assert await send(action) == (200, {"success": True})
    assert channel_message.embed.title == "↩️ Back in the Queue: WOW-0001"


@pytest.fixture
def client():
    """The real client over a session that gives one answer to every request."""
    def build(status, payload):
        requests = []

        class Reply:
            async def __aenter__(self):
                return SimpleNamespace(status=status, json=self.json, text=self.text)

            async def __aexit__(self, *exc):
                return False

            async def json(self):
                return payload

            async def text(self):
                return str(payload)

        def record(method):
            def request(url, json=None):
                requests.append((method, url, json))
                return Reply()
            return request

        session = SimpleNamespace(post=record("POST"), patch=record("PATCH"))
        return SharedAPIClient(SimpleNamespace(api_client=SimpleNamespace(session=session))), requests

    return build


@pytest.mark.parametrize("answer", ["accept", "decline"])
async def test_the_client_sends_the_answer_and_brings_the_reason(answer, client):
    async def ask(status, payload):
        api, requests = client(status, payload)
        result = await getattr(api, f"{answer}_assignment")(NUMBER, "111")
        assert requests == [("POST", f"/bot/orders/WOW-0001/assignment/{answer}", {"discord_id": "111"})]
        return result

    assert await ask(200, {"success": True}) == {"success": True}
    for status in (400, 403, 404):
        assert await ask(status, {"detail": "The reason"}) == {"error": "The reason"}
    assert await ask(500, {}) is None


async def test_the_client_brings_the_reason_an_assignment_was_refused(client):
    async def ask(status, payload):
        api, requests = client(status, payload)
        result = await api.assign_booster(NUMBER, "111", "in_progress", 888)
        assert requests == [("PATCH", "/bot/orders/WOW-0001?admin_discord_id=888", {
            "booster_discord_id": "111", "status": "in_progress",
        })]
        return result

    assert await ask(200, {"success": True}) == {"success": True}
    for status in (400, 404, 409):
        assert await ask(status, {"detail": "The reason"}) == {"error": "The reason"}
    # What FastAPI answers to a malformed request is a list, not a text for the admin.
    assert await ask(422, {"detail": [{"loc": ["body"], "msg": "no"}]}) is None
    assert await ask(500, {}) is None
