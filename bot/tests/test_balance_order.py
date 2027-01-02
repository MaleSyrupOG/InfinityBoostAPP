"""Paying with balance in Discord: the customer chooses it, reads what is left to pay and confirms it. The API works it out."""
import asyncio
from types import SimpleNamespace

import aiohttp
import pytest

from cogs.orders import OrdersCog
from talk import NO_ANSWER
from tests.conftest import REAL_SLEEP
from tests.fakes import FakeChannel, embed_fields, not_found, wallet
from tests.test_loyalty import tickets  # noqa: F401  a fixture
from tests.test_schedule import (  # noqa: F401  fixtures
    BROKEN, MALFORMED, THRALL, UNREACHABLE, backend, interact, open_form, send_form,
)

SUSPENDED = (403, {"detail": "Your account has been suspended"})
LESS = (409, {"detail": "What is left to pay has changed: 100,000g - 10,000g affiliate balance = 90,000g. "
                        "Nothing was ordered. Please check it and order again."})
UNSURE = (
    "The answer did not arrive, so your order may already exist. Press the button to see it. If it was not created, the "
    "button creates it with these figures. It is created only once, and your balance is used only once. If you do not "
    "want it any more, dismiss this message and check `/my-orders`."
)
COVERED = "Your balance covers this order, so there is no gold to send. It is confirmed and goes to our boosters now."
every_command = pytest.mark.parametrize("command", [OrdersCog.create_order, OrdersCog.schedule_boost])


class Click:
    """Somebody presses a button of the message that only they see."""

    def __init__(self, guild):
        self.guild, self.said, self.shown, self.deferred = guild, [], [], 0
        self.user = SimpleNamespace(id=222, name="Customer", mention="<@222>")
        self.response = SimpleNamespace(defer=self._defer, edit_message=self._edit)
        self.followup = SimpleNamespace(send=self._send)
        self.edit_original_response = self._edit

    async def _defer(self, **kwargs):
        self.deferred += 1

    async def _edit(self, **message):
        # As Discord gets it: the same view is changed again later.
        view = message.get("view")
        self.shown.append({**message, "buttons": [(b.label, b.disabled) for b in view.children] if view else []})

    async def _send(self, content=None, **kwargs):
        assert kwargs["ephemeral"]
        self.said.append(content)


@pytest.fixture
def review(open_form, backend, interact, fake_guild):  # noqa: F811
    """Send the form as a customer with this balance: the message to confirm, and how to press its buttons."""
    async def run(quote, command=OrdersCog.create_order):
        backend.answers["/bot/quote"] = quote
        form, event = await open_form(command), interact()
        when = {"schedule_time": "2090-01-01 20:00"} if form.schedule_time else {}
        (message,) = await send_form(form, event, **THRALL, **when)
        view = message["view"]

        async def press(start):
            (button,) = [button for button in view.children if button.label.startswith(start)]
            click = Click(fake_guild)
            await button.callback(click)
            return click

        return SimpleNamespace(message=message, view=view, press=press, labels=lambda: [b.label for b in view.children])
    return run


def _ordered(backend) -> list[dict]:  # noqa: F811
    return [order for path, order in backend.asked if path == "/bot/orders"]


def _made(**changes) -> tuple[int, dict]:
    return 200, {
        "order_number": "WOW-0001", "status": "pending", "total_gold": 35000, "paid_with_balance": False,
        "loyalty_discount_gold": 5000, "loyalty_discount_display": "Gold discount (5%)",
        "affiliate_balance_used": 40000, "loyalty_balance_used": 20000, "required_boosters": 1, **changes,
    }


# -------------------------------------------------------------------------------------- the choice


@every_command
async def test_who_has_no_balance_orders_as_before(open_form, backend, interact, tickets, command):  # noqa: F811
    form = await open_form(command)
    when = {"schedule_time": "2090-01-01 20:00"} if form.schedule_time else {}
    backend.answers["/bot/orders"] = (200, {"order_number": "WOW-0001", "total_gold": 100000})

    message, _ = await send_form(form, interact(), **THRALL, **when)

    assert message["embed"].title == "📦 Order Created" and "view" not in message
    (order,) = _ordered(backend)
    assert not {"affiliate_balance", "loyalty_balance", "expected_to_pay"} & order.keys()
    assert tickets == [("WOW-0001", 100000)]


@every_command
async def test_who_has_balance_reads_how_much_and_nothing_is_ordered_yet(review, backend, tickets, command):  # noqa: F811
    asked = await review(wallet(40000, 20000, discount=5000), command)

    assert asked.labels() == [
        "Use My Affiliate Balance (40,000g)", "Use My Milestone Balance (20,000g)", "Order for 95,000g", "Cancel",
    ]
    embed = asked.message["embed"]
    assert embed.title == "Review Your Order" and "Nothing is ordered" in embed.description
    assert embed_fields(embed) == {
        "Service": "Mythic+ 10", "Character": "Thrall-Draenor (EU Horde)",
        **({"Requested Time": "<t:3786984000:f> (Jan 1, 2090, 20:00 UTC)"} if command is OrdersCog.schedule_boost else {}),
        "Price": "100,000g", "Gold Discount (5%)": "-5,000g", "You Pay": "95,000g",
    }
    assert (_ordered(backend), tickets) == ([], [])


@pytest.mark.parametrize("affiliate, milestones, label", [
    (40000, 0, "Use My Affiliate Balance (40,000g)"), (0, 20000, "Use My Milestone Balance (20,000g)"),
])
async def test_only_the_balance_that_there_is_can_be_chosen(review, affiliate, milestones, label):
    assert (await review(wallet(affiliate, milestones))).labels() == [label, "Order for 100,000g", "Cancel"]


async def test_each_balance_is_chosen_on_its_own_and_the_api_works_it_out(review, backend, tickets):  # noqa: F811
    asked = await review(wallet(40000, 20000, discount=5000))

    (shown,) = (await asked.press("Use My Affiliate")).shown
    assert [label for label, _ in shown["buttons"]] == [
        "Using My Affiliate Balance (40,000g)", "Use My Milestone Balance (20,000g)", "Order for 55,000g", "Cancel",
    ]
    fields = embed_fields(shown["embed"])
    assert (fields["Affiliate Balance"], fields["You Pay"]) == ("-40,000g", "55,000g")
    assert "Milestone Balance" not in fields and "Total" not in fields

    (shown,) = (await asked.press("Use My Milestone")).shown
    fields = embed_fields(shown["embed"])
    assert (fields["Affiliate Balance"], fields["Milestone Balance"]) == ("-40,000g", "-20,000g")
    assert (fields["Price"], fields["You Pay"]) == ("100,000g", "35,000g")

    (shown,) = (await asked.press("Using My Affiliate")).shown
    fields = embed_fields(shown["embed"])
    assert "Affiliate Balance" not in fields and fields["You Pay"] == "75,000g"
    assert [path for path, _ in backend.asked].count("/bot/quote") == 4  # it keeps no figure: it asks each time
    assert (_ordered(backend), tickets) == ([], [])


async def test_what_was_spent_on_the_web_meanwhile_is_read_at_the_next_press(review, backend):  # noqa: F811
    asked = await review(wallet(40000, 20000))
    backend.answers["/bot/quote"] = wallet(0, 20000)

    (shown,) = (await asked.press("Use My Affiliate")).shown

    assert [label for label, _ in shown["buttons"]] == ["Use My Milestone Balance (20,000g)", "Order for 100,000g", "Cancel"]


async def test_a_choice_that_the_api_does_not_answer_changes_nothing(review, backend):  # noqa: F811
    asked = await review(wallet(40000))
    backend.answers["/bot/quote"] = UNREACHABLE

    click = await asked.press("Use My Affiliate")

    assert click.said == [NO_ANSWER]
    assert asked.labels() == ["Use My Affiliate Balance (40,000g)", "Order for 100,000g", "Cancel"]


@pytest.mark.parametrize("answer, said", [
    (SUSPENDED, "Your account has been suspended"), (BROKEN, NO_ANSWER), (MALFORMED, NO_ANSWER), (UNREACHABLE, NO_ANSWER),
], ids=["suspended", "error", "malformed", "no connection"])
async def test_nothing_is_ordered_if_the_balance_cannot_be_read(
    open_form, backend, interact, tickets, answer, said,  # noqa: F811
):
    """They would pay the whole price without knowing that they could use it."""
    form = await open_form(OrdersCog.create_order)
    backend.answers["/bot/quote"] = answer

    assert await send_form(form, interact(), **THRALL) == [said]
    assert (_ordered(backend), tickets) == ([], [])


async def test_who_cancels_orders_nothing(review, backend, tickets):  # noqa: F811
    asked = await review(wallet(40000))

    (shown,) = (await asked.press("Cancel")).shown

    assert (shown["content"], shown["embed"], shown["view"]) == (
        "Nothing was ordered, and your balance is as it was.", None, None
    )
    assert asked.view.is_finished()
    assert (_ordered(backend), tickets) == ([], [])


# --------------------------------------------------------------------------------------- the order


@every_command
async def test_the_order_takes_what_they_confirmed_and_asks_for_what_is_left(review, backend, tickets, command):  # noqa: F811
    asked = await review(wallet(40000, 20000, discount=5000), command)
    await asked.press("Use My Affiliate")
    await asked.press("Use My Milestone")
    backend.answers["/bot/orders"] = _made(scheduled_for="2090-01-01T20:00:00" if command is OrdersCog.schedule_boost else None)

    click = await asked.press("Order for 35,000g")

    (order,) = _ordered(backend)
    assert (order["total_gold"], order["affiliate_balance"], order["loyalty_balance"], order["expected_to_pay"]) == (
        100000, 40000, 20000, 35000
    )
    assert len(order["order_id"]) == 36 and order["discord_id"] == "222"
    assert order.get("scheduled_for") == ("2090-01-01T20:00:00+00:00" if command is OrdersCog.schedule_boost else None)
    waiting, done = click.shown
    assert all(disabled for _, disabled in waiting["buttons"])
    assert (done["embed"].title, done["view"], done["content"]) == ("📦 Order Created", None, None)
    fields = embed_fields(done["embed"])
    assert {name: fields[name] for name in ("Price", "Gold Discount (5%)", "Affiliate Balance", "Milestone Balance", "Total")} == {
        "Price": "100,000g", "Gold Discount (5%)": "-5,000g", "Affiliate Balance": "-40,000g",
        "Milestone Balance": "-20,000g", "Total": "35,000g",
    }
    assert fields["Status"] == "⏳ Pending Payment"
    assert tickets == [("WOW-0001", 35000)]


async def test_who_has_balance_can_keep_it(review, backend, tickets):  # noqa: F811
    asked = await review(wallet(40000, 20000))
    backend.answers["/bot/orders"] = _made(
        total_gold=100000, affiliate_balance_used=0, loyalty_balance_used=0, loyalty_discount_gold=None,
    )

    click = await asked.press("Order for 100,000g")

    (order,) = _ordered(backend)
    assert (order["affiliate_balance"], order["loyalty_balance"], order["expected_to_pay"]) == (0, 0, 100000)
    assert embed_fields(click.shown[-1]["embed"])["Total"] == "100,000g"
    assert tickets == [("WOW-0001", 100000)]


async def test_nothing_left_to_pay_has_no_ticket_and_says_that_it_is_paid(review, backend, tickets):  # noqa: F811
    asked = await review(wallet(150000))
    await asked.press("Use My Affiliate")
    backend.answers["/bot/orders"] = _made(
        status="confirmed", total_gold=0, paid_with_balance=True, affiliate_balance_used=100000, loyalty_balance_used=0,
        loyalty_discount_gold=None,
    )

    click = await asked.press("Order With Your Balance")

    fields = embed_fields(click.shown[-1]["embed"])
    assert (fields["Status"], fields["Total"]) == ("✅ Paid with balance", "0g")
    assert fields["Next Steps"] == f"{COVERED} Check your order with `/my-status WOW-0001`."
    assert (tickets, click.said) == ([], [])


async def test_a_refusal_shows_the_new_figures_to_confirm_again(review, backend, tickets):  # noqa: F811
    asked = await review(wallet(40000))
    await asked.press("Use My Affiliate")
    backend.answers |= {"/bot/orders": LESS, "/bot/quote": wallet(10000)}

    shown = (await asked.press("Order for 60,000g")).shown[-1]

    assert shown["content"] == LESS[1]["detail"]
    assert embed_fields(shown["embed"])["You Pay"] == "90,000g"
    assert shown["buttons"] == [
        ("Using My Affiliate Balance (10,000g)", False), ("Order for 90,000g", False), ("Cancel", False),
    ]
    assert tickets == []

    backend.answers["/bot/orders"] = _made(total_gold=90000, affiliate_balance_used=10000, loyalty_balance_used=0)
    await asked.press("Order for 90,000g")
    assert [(order["affiliate_balance"], order["expected_to_pay"]) for order in _ordered(backend)] == [
        (40000, 60000), (10000, 90000)
    ]
    assert tickets == [("WOW-0001", 90000)]


async def test_a_refusal_without_new_figures_ends_there(review, backend, tickets):  # noqa: F811
    """The service is not for sale any more, for example: there is nothing to confirm."""
    asked = await review(wallet(40000))
    gone = (400, {"detail": "Service is not available"})
    backend.answers |= {"/bot/orders": gone, "/bot/quote": gone}

    shown = (await asked.press("Order for")).shown[-1]

    assert (shown["content"], shown["embed"], shown["view"]) == ("Service is not available", None, None)
    assert tickets == []


@pytest.mark.parametrize("status, reason", [
    (422, [{"type": "value_error", "msg": "Value error, Names have no numbers"}]),
    (422, "Provide a time within the next 45 days"),
    (400, "Your order WOW-0007 already has the price of this sale and its payment is not confirmed yet."),
], ids=["the name", "the date", "the sale"])
async def test_a_refusal_that_no_figure_changes_ends_there(review, backend, tickets, status, reason):  # noqa: F811
    """Nothing of what they can choose here is wrong, so the same button would be refused every time."""
    asked = await review(wallet(40000))
    await asked.press("Use My Affiliate")
    backend.answers["/bot/orders"] = (status, {"detail": reason})

    shown = (await asked.press("Order for 60,000g")).shown[-1]

    said = reason if isinstance(reason, str) else "Names have no numbers"
    assert (shown["content"], shown["embed"], shown["view"]) == (said, None, None)
    assert asked.view.is_finished() and tickets == []


# --------------------------------------------------------------------------------------------- once


@pytest.mark.parametrize("lost", [UNREACHABLE, BROKEN], ids=["no answer", "error"])
async def test_a_lost_answer_is_asked_again_as_the_same_order(review, backend, tickets, lost):  # noqa: F811
    asked = await review(wallet(40000))
    await asked.press("Use My Affiliate")
    backend.answers["/bot/orders"] = lost

    shown = (await asked.press("Order for 60,000g")).shown[-1]

    # The order may exist: neither another choice nor "nothing was ordered" would be true.
    assert (shown["content"], shown["buttons"]) == (UNSURE, [("Finish or See My Order", False)])
    assert tickets == []

    backend.answers["/bot/orders"] = _made(total_gold=60000, loyalty_balance_used=0)
    click = await asked.press("Finish or See My Order")
    first, second = _ordered(backend)
    assert first == second
    assert click.shown[-1]["embed"].title == "📦 Order Created" and tickets == [("WOW-0001", 60000)]


async def test_a_message_that_they_dismissed_does_not_lose_the_ticket(review, backend, tickets, fake_guild):  # noqa: F811
    """Only they see it, and they can take it away while the API answers. The order exists: it has to be paid."""
    asked = await review(wallet(40000))
    backend.answers["/bot/orders"] = _made(total_gold=95000, affiliate_balance_used=0, loyalty_balance_used=0)
    click = Click(fake_guild)
    said = []

    async def gone(**message):
        raise not_found()

    async def send(content=None, **kwargs):
        assert kwargs["ephemeral"]
        said.append(content or kwargs["embed"].title)

    click.edit_original_response, click.followup.send = gone, send
    confirm = next(button for button in asked.view.children if button.label.startswith("Order for"))
    await confirm.callback(click)

    assert (said, tickets) == (
        ["📦 Order Created", "A payment ticket has been created for you: <#77>"], [("WOW-0001", 95000)],
    )


@pytest.mark.parametrize("failure", [not_found(), aiohttp.ClientConnectionError("no route")], ids=["refused", "no connection"])
@pytest.mark.parametrize("balance", [0, 40000], ids=["without balance", "with balance"])
async def test_an_answer_that_nobody_can_read_does_not_lose_the_ticket(
    open_form, backend, interact, tickets, fake_guild, failure, balance,  # noqa: F811
):
    """The order exists and can have taken their balance: its ticket is how they and the staff know about it."""
    backend.answers |= {"/bot/quote": wallet(balance), "/bot/orders": _made()}
    form, event = await open_form(OrdersCog.create_order), interact()

    async def fails(*args, **kwargs):
        raise failure

    if balance:
        (message,) = await send_form(form, event, **THRALL)
        click = Click(fake_guild)
        click.edit_original_response = click.followup.send = fails
        confirm = next(button for button in message["view"].children if button.label.startswith("Order for"))
        await confirm.callback(click)
    else:
        event.followup.send = fails
        await send_form(form, event, **THRALL)

    assert tickets == [("WOW-0001", 35000)]


async def test_an_order_cancelled_before_its_answer_arrived_opens_no_ticket(review, backend, tickets):  # noqa: F811
    asked = await review(wallet(40000))
    backend.answers["/bot/orders"] = UNREACHABLE
    await asked.press("Order for")
    backend.answers["/bot/orders"] = _made(status="cancelled")

    shown = (await asked.press("Finish or See My Order")).shown[-1]

    assert shown["content"] == "Your order **WOW-0001** was created, and it is cancelled now. Order again if you want another one."
    assert (shown["embed"], shown["view"], tickets) == (None, None, [])


async def test_a_double_press_orders_once(review, backend, tickets, fake_guild, monkeypatch):  # noqa: F811
    """Discord delivers both before the first one has an answer."""
    asked = await review(wallet(40000))
    backend.answers["/bot/orders"] = _made()
    client, answered = asked.view.cog.api, asyncio.Event()
    create = client.create_order

    async def slow(order):
        await answered.wait()
        return await create(order)

    monkeypatch.setattr(client, "create_order", slow)
    confirm = next(button for button in asked.view.children if button.label.startswith("Order for"))
    first, second = Click(fake_guild), Click(fake_guild)
    presses = [asyncio.create_task(confirm.callback(click)) for click in (first, second)]
    while not second.deferred:
        await REAL_SLEEP(0)
    answered.set()
    await asyncio.gather(*presses)
    third = Click(fake_guild)
    await confirm.callback(third)

    assert len(_ordered(backend)) == 1 and tickets == [("WOW-0001", 35000)]
    assert (second.shown, third.shown, third.deferred) == ([], [], 1)


# --------------------------------------------------------------------------------- the payment ticket


async def _ticket(fake_bot, fake_guild, customer_member, order, total):
    fake_guild.add_channel(FakeChannel(id=30, name="Payments"))
    fake_bot.shared_api.responses["get_order"] = order
    channel = await OrdersCog(fake_bot).create_payment_ticket(
        guild=fake_guild, order_number="WOW-0001", customer=customer_member, service_name="Mythic+ 10",
        total_gold=total, character_name="Thrall", character_realm="Draenor", region="eu",
    )
    return embed_fields(channel.sent[0].embed)


async def test_the_ticket_says_what_the_balance_paid_and_asks_for_the_rest(
    fake_bot, fake_guild, customer_member, make_order,
):
    """Also the one of an order of the web, which the staff sees with the rest of the price missing."""
    order = make_order(status="pending", total_gold=35000, affiliate_balance_used=40000, loyalty_balance_used=20000,
                       loyalty_discount_gold=5000, loyalty_discount_display="Gold discount (5%)")

    fields = await _ticket(fake_bot, fake_guild, customer_member, order, 35000)

    assert (fields["Price"], fields["Affiliate Balance"], fields["Milestone Balance"], fields["Total"]) == (
        "100,000g", "-40,000g", "-20,000g", "35,000g"
    )
    assert "You Pay" not in fields  # it is an order already, as on its page


async def test_the_ticket_without_balance_is_as_before(fake_bot, fake_guild, customer_member, make_order):
    fields = await _ticket(
        fake_bot, fake_guild, customer_member, make_order(status="pending", loyalty_discount_gold=5000), 95000,
    )
    assert fields["Total"] == "95,000g" and not {"Price", "You Pay"} & fields.keys()
