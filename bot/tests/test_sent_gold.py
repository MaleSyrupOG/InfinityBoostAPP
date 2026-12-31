""""I Sent the Gold": the customer says it in their payment ticket, by the rules of the web.

Covers:
- Every message that asks for the gold has the button, and none where there is nothing to send, or nobody to send it to
- Only the customer of the order can use it, it asks once before it calls the admins, and it says what the API answers
- It works after a restart: all that it needs is in it
- The tickets that were open before the bot had it, or whose order got its price or its character later, get it in a message of
  its own, once
"""
from datetime import timedelta
from types import SimpleNamespace

import discord
import pytest

import views
import webhook_handlers
from cogs.admin import AdminCog
from cogs.orders import OrdersCog
from config import Config
from tests.fakes import FakeChannel, FakeMember, embed_fields, forbidden
from tests.test_same_actions import NUMBER, PAYMENT, SENT, click, hook, pay  # noqa: F401  fixtures

BUTTON = "I Sent the Gold"
WAITS = {**PAYMENT, "pay_to": None, "waits": True}


def buttons(message) -> list[str]:
    return [one.item.custom_id if isinstance(one, discord.ui.DynamicItem) else one.custom_id
            for row in message.components for one in row.children]


ID = f"payment:sent:{NUMBER}:222"


# ------------------------------------------------------------------------------------------------- where it is


async def test_the_payment_ticket_has_it(pay):  # noqa: F811
    first, _ = (await pay(payment_due_at="2026-12-27T17:30:00")).sent

    assert buttons(first) == [ID] and first.view.children[0].item.label == BUTTON
    fields = embed_fields(first.embed)
    page = "[your order page](https://app.test/lookup?order=WOW-0001)"
    assert f"3. Press **{BUTTON}** below, or on {page}" in fields["📋 How to Pay"]
    assert f"Already paid? Press **{BUTTON}** here, or on {page}, which always shows the current deadline." in fields["Pay Before"]


@pytest.mark.parametrize("payment, order", [
    (WAITS, {}), (PAYMENT, {"total_gold": 0}), (PAYMENT, {"total_gold": 0, "needs_price": True}), (None, {}),
], ids=["nobody receives it yet", "costs nothing", "no price", "the API does not say"])
async def test_it_is_not_there_when_there_is_nothing_to_send(payment, order, pay):  # noqa: F811
    channel = await pay(payment, **order)

    assert [buttons(message) for message in channel.sent] == [[], []]
    # What they read of it is the button of their page, which has the same name
    said = str([message.embed.to_dict() for message in channel.sent if message.embed])
    assert said.count(BUTTON) == said.count(f"Press **{BUTTON}** on [your order page]")


@pytest.fixture
def ticket(fake_guild) -> FakeChannel:
    channel = fake_guild.add_channel(FakeChannel(id=77, name="payment-wow-0001", category_id=30))
    channel.created_at -= timedelta(minutes=10)
    return channel


@pytest.mark.parametrize("name, has", [("payment-wow-0001", True), ("order-wow-0001", False)])
async def test_a_price_that_is_set_brings_it(name, has, ticket, fake_bot, fake_api, make_order, click):  # noqa: F811
    """In the ticket of its booster nobody pays, and there it links to the page."""
    ticket.name, ticket.category_id = name, 30 if has else 20
    fake_api.responses.update(
        get_order=make_order(status="pending", gold_paid=0, total_gold=0, discord_channel_id="77", payment_due_at="2026-12-27T17:30:00"),
        change_order={"success": True}, get_payment=PAYMENT,
    )

    await AdminCog.set_price.callback(AdminCog(fake_bot), click(FakeMember(888, "Boss")), NUMBER, 70000)

    said = ticket.sent[0]
    assert buttons(said) == ([ID] if has else [])
    assert f"Press **{BUTTON}** {'here, or on' if has else 'on'} [your order page]" in embed_fields(said.embed)["Pay Before"]


async def test_a_ticket_that_opens_again_has_it(hook, ticket, fake_bot, fake_api, booster_cog, make_order):  # noqa: F811
    fake_bot.cogs["OrdersCog"] = OrdersCog(fake_bot)
    fake_api.responses.update(
        get_order=make_order(status="pending", gold_paid=0, total_gold=70000, discord_channel_id="77"), get_payment=PAYMENT,
    )

    assert (await hook(
        webhook_handlers.handle_order_created, order_number=NUMBER, customer_discord_id="222", service_name="Mythic+ 10",
        total_gold=70000, character_name="Thrall", character_realm="Draenor", region="eu", again=True,
    ))[0] == 200

    assert [buttons(message) for message in ticket.sent] == [[ID]]


async def test_it_comes_with_the_character_that_was_missing(hook, ticket, fake_api, make_order):  # noqa: F811
    fake_api.responses.update(get_order=make_order(status="pending", discord_channel_id="77"), get_payment=PAYMENT)

    assert (await hook(webhook_handlers.handle_payment_details, order_number=NUMBER))[0] == 200

    assert [buttons(message) for message in ticket.sent] == [[ID]]


# ------------------------------------------------------------------------------------------------- who uses it


@pytest.fixture
def press(monkeypatch, fake_bot, click):  # noqa: F811
    """Press it, and then the button that it asks with. After a restart, it is made again from its id."""
    monkeypatch.setattr(views, "_bot", fake_bot)

    async def by(member, sure=True):
        found = views.PaymentSentButton.__discord_ui_compiled_template__.fullmatch(ID)
        button = await views.PaymentSentButton.from_custom_id(click(member), discord.ui.Button(custom_id=ID), found)
        use = click(member)
        await button.callback(use)
        asked = click.kwargs
        if not sure or "view" not in asked:
            return use.said, None
        yes, = asked["view"].children
        shown = []

        async def edit(**changes):
            shown.append(changes)
        again = SimpleNamespace(**{**vars(click(member)), "edit_original_response": edit})
        await yes.callback(again)
        return use.said, shown[-1]
    return by


async def test_the_customer_says_it(press, fake_api, customer_member):
    fake_api.responses["submit_payment"] = {"success": True}

    (asked,), after = await press(customer_member)

    assert asked == f"Have you made the trade for order **{NUMBER}** in the game? Say it only if you did."
    assert fake_api.called("submit_payment") == [((NUMBER, "222"), {})]
    assert after == {"content": "✅ The admins know that you sent it. One of them will check it and answer in this ticket.", "view": None}


async def test_nothing_is_said_until_they_are_sure(press, fake_api, customer_member):
    await press(customer_member, sure=False)

    assert fake_api.calls == []


async def test_it_is_not_for_anybody_else(press, fake_api):
    (said,), after = await press(FakeMember(888, "Boss", role_ids=(40,)))

    assert said == "Only the customer of this order can say it." and after is None and fake_api.calls == []


@pytest.mark.parametrize("answer, says", [
    ({"error": "You said it already. An admin is checking it."}, "You said it already. An admin is checking it."),
    (None, "The server does not answer. Try again, or press **I Sent the Gold** on [your order page](https://app.test/lookup?order=WOW-0001)."),
])
async def test_it_says_why_it_could_not_be_done(answer, says, press, fake_api, customer_member):
    fake_api.responses["submit_payment"] = answer

    _, after = await press(customer_member)

    assert after == {"content": says, "view": None}


def test_the_bot_knows_it_after_a_restart():
    """main.py gives discord.py every button that has to work then."""
    from pathlib import Path

    source = (Path(views.__file__).parent / "main.py").read_text(encoding="utf-8")
    assert "self.add_dynamic_items(PaymentSentButton)" in source


# -------------------------------------------------------------------------------- the tickets that were open already


@pytest.fixture
def one_pass(booster_cog, fake_api):
    async def run(*orders: dict) -> None:
        fake_api.responses["list_orders"] = list(orders)
        await booster_cog.check_payment_tickets_task.coro(booster_cog)
    return run


def waiting(make_order, **values) -> dict:
    return make_order(**{"status": "pending", "gold_paid": 0, "discord_channel_id": "77", "asks_for_gold": True, **values})


async def test_an_open_ticket_gets_it_once(one_pass, ticket, make_order, booster_cog, fake_bot, monkeypatch):
    await ticket.send(embed=discord.Embed(title="💰 Payment Required: WOW-0001"))  # as the bot wrote it before

    await one_pass(waiting(make_order))
    await one_pass(waiting(make_order))

    _, told = ticket.sent
    assert buttons(told) == [ID] and told.content is None  # nobody is called: they have nothing new to do
    assert told.embed.title == "Sent the Gold?" and told.embed.description == (
        "When you have made the trade for order **WOW-0001**, press the button: an admin will check it. "
        "[Your order page](https://app.test/lookup?order=WOW-0001) has it too, and says how to pay and until when."
    )

    booster_cog._with_button.clear()  # the bot restarts: it reads the ticket again
    await one_pass(waiting(make_order))
    assert len(ticket.sent) == 2


async def test_a_ticket_that_has_it_does_not_get_another(one_pass, pay, make_order, fake_guild):  # noqa: F811
    channel = await pay()
    channel.created_at -= timedelta(minutes=10)

    await one_pass(waiting(make_order, discord_channel_id=str(channel.id)))

    assert len(channel.sent) == 2


@pytest.mark.parametrize("why", ["there is nothing to send", "it has no ticket", "it is the one of its booster", "it is closing", "it has just opened"])
async def test_no_other_ticket_gets_it(why, one_pass, ticket, make_order, booster_cog):
    order = waiting(make_order)
    if why == "there is nothing to send":
        order["asks_for_gold"] = False
    elif why == "it has no ticket":
        ticket.deleted = True
    elif why == "it is closing":
        booster_cog._closing_payments.add(ticket.id)
    elif why == "it has just opened":  # its first message brings it
        ticket.created_at += timedelta(minutes=10)
    else:
        ticket.name, ticket.category_id = "order-wow-0001", 20

    await one_pass(order)

    assert ticket.sent == []


async def test_a_ticket_that_discord_refuses_does_not_stop_the_others(one_pass, ticket, fake_guild, make_order, monkeypatch):
    other = fake_guild.add_channel(FakeChannel(id=78, name="payment-wow-0002", category_id=30))
    other.created_at = ticket.created_at

    async def refuse(*args, **kwargs):
        raise forbidden()
    monkeypatch.setattr(ticket, "send", refuse)

    await one_pass(waiting(make_order), waiting(make_order, order_number="WOW-0002", discord_channel_id="78"))

    assert [buttons(message) for message in other.sent] == [["payment:sent:WOW-0002:222"]]
