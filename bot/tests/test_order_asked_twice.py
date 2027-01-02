"""The answer to an order can be lost: the customer orders it again, and there is one order.

The bot names what was asked for before it asks, as the page of the web does (useOrderId), and the API gives the order that it made with
that name (backend/tests/test_order_asked_twice.py).
"""
import asyncio
from types import SimpleNamespace

import pytest

import shared_api
from cogs.advertiser import BookOrderModal
from cogs.orders import CustomOrderModal, OrdersCog
from tests.fakes import FakeReply, embed_fields, listed_service, wallet
from tests.test_loyalty import tickets  # noqa: F401  a fixture
from tests.test_schedule import (  # noqa: F401  fixtures
    BROKEN, MALFORMED, MAY_BE_BOOKED, MAY_EXIST, THRALL, UNREACHABLE, backend, interact, open_form, send_form,
)

BOOKED = {"customer_discord_id": "222", "service_description": "A raid", "total_gold": "50000", "character_info": "Thrall - Draenor (EU/Horde)"}
FORMS = {
    "/order": THRALL, "/schedule": {**THRALL, "schedule_time": "2090-01-01 20:00"}, "Custom Order": {**THRALL, "service_description": "A raid"},
    "/book-order": BOOKED,
}
every_form = pytest.mark.parametrize("which", FORMS)


@pytest.fixture
def send(open_form, fake_bot, interact, tickets):  # noqa: F811
    """Order from the start, with a new form each time. Tells what they read."""
    fake_bot.cogs["OrdersCog"] = OrdersCog(fake_bot)  # it opens the ticket of a booking

    async def run(which: str, who: int = 222, **changes):
        if which.startswith("/book"):
            form = BookOrderModal(SimpleNamespace(api=fake_bot.shared_api, bot=fake_bot))
        elif which == "Custom Order":
            form = CustomOrderModal(OrdersCog(fake_bot))
        else:
            form = await open_form(OrdersCog.schedule_boost if which == "/schedule" else OrdersCog.create_order)
        event = interact()
        event.user.id = who
        return await send_form(form, event, **{**FORMS[which], **changes})
    return run


@pytest.fixture
def names(backend):  # noqa: F811
    """The id of each order that the API was asked for."""
    return lambda: [order["order_id"] for path, order in backend.asked if path == "/bot/orders"]


def _made(**changes) -> tuple[int, dict]:
    return 200, {
        "order_number": "WOW-0001", "status": "pending", "total_gold": 100000, "advertiser_cut": 5000, "commission_rate_display": "10%", **changes,
    }


@every_form
@pytest.mark.parametrize("lost", [UNREACHABLE, BROKEN, MALFORMED], ids=["no answer", "error", "malformed"])
async def test_an_order_whose_answer_was_lost_is_the_same_one_when_it_is_ordered_again(lost, which, send, names, backend):  # noqa: F811
    backend.answers["/bot/orders"] = lost
    assert await send(which) == [MAY_BE_BOOKED if which == "/book-order" else MAY_EXIST]
    backend.answers["/bot/orders"] = _made()

    await send(which)
    first, again = names()
    assert first == again and len(first) == 36

    await send(which)  # it was answered: whoever orders the same now wants another one
    assert names()[-1] != first


@every_form
async def test_one_that_is_sent_twice_at_once_has_one_ticket(which, send, names, backend, tickets, fake_bot):  # noqa: F811
    """The API gives the same order to both, and each one would open a ticket of it."""
    asked, answered, session = asyncio.Event(), asyncio.Event(), fake_bot.shared_api._session
    ask = session.post

    class Slow(FakeReply):
        async def __aenter__(self):
            asked.set()
            await answered.wait()
            return self

    def slowly(url, **kwargs):
        ask(url, **kwargs)
        return Slow(*_made())
    backend.answers["/bot/orders"], session.post = _made(), slowly

    first, second = asyncio.create_task(send(which)), asyncio.create_task(send(which))
    await asked.wait()
    answered.set()

    assert (await first)[0]["embed"].title in ("📦 Order Created", "✨ Custom Order Created", "📦 Order Booked")
    assert await second == ["You sent this order already, and it is being made. Wait for its answer before you send it again."]
    assert len(names()) == 1 and tickets == [("WOW-0001", 100000)]


async def test_a_booking_that_was_made_before_asks_for_what_it_costs_now(send, backend, tickets):  # noqa: F811
    """An admin can have changed its price since then: the ticket and the advertiser say one total, the one of that order."""
    backend.answers["/bot/orders"] = _made(total_gold=70000)

    (message,) = await send("/book-order", total_gold="50000")

    assert embed_fields(message["embed"])["Total"] == "70,000g"
    assert tickets == [("WOW-0001", 70000)]


async def test_so_is_one_with_balance_that_they_dismissed(send, names, backend):  # noqa: F811
    """They have less balance now, because the order took it: the figures are read again, and what they asked for is the same."""
    confirm = lambda message: next(button for button in message["view"].children if button.label.startswith("Order"))  # noqa: E731

    async def nothing(*args, **kwargs):
        return None
    event = SimpleNamespace(guild=None, response=SimpleNamespace(edit_message=nothing), followup=SimpleNamespace(send=nothing), edit_original_response=nothing)
    backend.answers |= {"/bot/quote": wallet(150000), "/bot/orders": UNREACHABLE}
    (asked,) = await send("/order")
    await confirm(asked).callback(event)
    backend.answers |= {"/bot/quote": wallet(50000), "/bot/orders": _made()}

    (asked,) = await send("/order")
    await confirm(asked).callback(event)

    first, again = names()
    assert first == again


@pytest.mark.parametrize("which, change", [
    ("/order", {"character": "Jaina"}), ("/order", {"place": "us:horde"}), ("/order", {"notes": "After 20:00"}), ("/order", {"who": 333}),
    ("/schedule", {"schedule_time": "2090-01-02 20:00"}), ("Custom Order", {"service_description": "Two raids"}), ("/book-order", {"total_gold": "60000"}),
], ids=lambda value: next(iter(value)) if isinstance(value, dict) else value)
async def test_another_order_has_another_name(which, change, send, names, backend):  # noqa: F811
    backend.answers["/bot/orders"] = UNREACHABLE
    await send(which)

    await send(which, **change)
    await send(which)

    first, other, again = names()
    assert first == again != other


async def test_what_they_write_with_other_capitals_or_a_new_price_is_the_same_order(send, names, backend):  # noqa: F811
    """The order can have been the last one of a sale: the price that they read now is another one."""
    backend.answers["/bot/orders"] = UNREACHABLE
    await send("/order")
    backend.answers["/bot/services"] = (200, [listed_service(price_eu=120000, full_price_eu=120000)])

    await send("/order", character=" thrall", realm="draenor")

    first, again = names()
    assert first == again


async def test_a_day_later_it_is_another_order(send, names, backend, monkeypatch):  # noqa: F811
    backend.answers["/bot/orders"] = UNREACHABLE
    await send("/order")
    monkeypatch.setattr(shared_api, "KEPT_FOR", -1)

    await send("/order")

    first, later = names()
    assert first != later


@every_form
@pytest.mark.parametrize("status, now", [
    ("confirmed", "confirmed"), ("rolling", "rolling"), ("in_progress", "in progress"), ("completed", "completed"), ("cancelled", "cancelled"),
])
async def test_an_order_that_has_gone_on_is_not_given_as_a_new_one(status, now, which, send, backend, tickets):  # noqa: F811
    """Somebody paid it or cancelled it meanwhile. Its ticket would ask for its gold again."""
    backend.answers["/bot/orders"] = _made(status=status)

    (said,) = await send(which)

    whose, again = ("The", "Book it") if which == "/book-order" else ("Your", "Order")
    assert said == f"{whose} order **WOW-0001** was created, and it is {now} now. {again} again if you want another one."
    assert tickets == []


async def test_a_custom_order_can_have_its_price_when_they_ask_again(send, backend, tickets):  # noqa: F811
    backend.answers["/bot/orders"] = _made(total_gold=70000)

    message, _ = await send("Custom Order")

    fields = embed_fields(message["embed"])
    assert fields["Total"] == "70,000g" and fields["Next Steps"].startswith("Pay it in its ticket")
    assert tickets == [("WOW-0001", 70000)]
