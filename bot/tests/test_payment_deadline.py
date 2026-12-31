"""The backend owns the payment deadline (decision D3): the bot shows it, and tells the customer once when it passed."""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from discord.ext import tasks

from cogs.admin import AdminCog
from cogs.orders import OrdersCog
from cogs.utilities import UtilitiesCog
from config import Config
from tests.fakes import FakeChannel, embed_fields

NUMBER = "WOW-0001"
CANCELLED_BY_ITSELF = "The payment did not arrive in time."
DUE = "2026-12-27T17:30:00.123456"
# Discord shows both marks in the time zone of whoever reads them. They do not work in a footer.
MOMENT = int(datetime(2026, 12, 27, 17, 30, tzinfo=timezone.utc).timestamp())
PAY_BEFORE = (
    f"<t:{MOMENT}:f> (<t:{MOMENT}:R>)\n"
    "If no payment has arrived by then, and you have not said that you sent it, the order is cancelled automatically.\n"
    "Already paid? Press **I Sent the Gold** on [your order page](https://app.test/lookup?order=WOW-0001), "
    "which always shows the current deadline."
)


# ----------------------------------------------------------- the bot has no deadline


async def test_the_bot_does_not_cancel_unpaid_orders_any_more(fake_bot, monkeypatch):
    started = []
    monkeypatch.setattr(tasks.Loop, "start", lambda self, *args, **kwargs: started.append(self.coro.__name__))

    UtilitiesCog(fake_bot)

    assert sorted(started) == ["check_inactive_tickets", "update_order_status_channel"]
    assert not hasattr(Config, "PAYMENT_DEADLINE_HOURS")


# --------------------------------------------------------------- the payment ticket


@pytest.fixture
def open_ticket(fake_bot, fake_api, fake_guild, customer_member, make_order):
    """Open the payment ticket of an order as the API reads it. Tells its first message."""
    async def run(total_gold=100000, **order):
        fake_guild.add_channel(FakeChannel(id=Config.WFPAYMENT_CATEGORY_ID, name="Payments"))
        fake_api.responses["get_order"] = make_order(status="pending", gold_paid=0, total_gold=total_gold, **order)
        channel = await OrdersCog(fake_bot).create_payment_ticket(
            guild=fake_guild, order_number=NUMBER, customer=customer_member, service_name="Mythic+ 10",
            total_gold=total_gold, character_name="Thrall", character_realm="Draenor", region="eu",
        )
        assert channel is fake_guild.created[0]["channel"]
        return channel.sent[0].embed
    return run


async def test_the_ticket_says_until_when_the_order_can_be_paid(open_ticket):
    embed = await open_ticket(payment_due_at=DUE)

    assert embed_fields(embed)["Pay Before"] == PAY_BEFORE
    assert embed.footer.text is None


@pytest.mark.parametrize("boosters, team", [(5, "5 boosters · the total is for the whole team"), (1, None)])
async def test_the_ticket_says_that_a_team_does_it(boosters, team, open_ticket):
    """For an order made on the web, this is what the customer reads in Discord before paying."""
    assert embed_fields(await open_ticket(required_boosters=boosters)).get("Team") == team


@pytest.mark.parametrize("order", [
    {"payment_due_at": None},
    {"payment_due_at": None, "total_gold": 0, "needs_price": True},  # a custom order: it waits for a price
], ids=["no deadline", "no price"])
async def test_the_ticket_promises_nothing_without_a_deadline(order, open_ticket):
    embed = await open_ticket(**order)

    assert "Pay Before" not in embed_fields(embed)
    assert "cancelled" not in str(embed.to_dict())


async def test_the_ticket_opens_if_the_order_cannot_be_read(open_ticket, fake_api, make_order):
    # get_order answers None when the API fails: the instructions still arrive.
    answers = fake_api.responses

    class Unreadable(dict):
        def __setitem__(self, name, value):
            super().__setitem__(name, None if name == "get_order" else value)

    fake_api.responses = Unreadable(answers)

    embed = await open_ticket()

    assert "Pay Before" not in embed_fields(embed) and "📋 How to Pay" in embed_fields(embed)


@pytest.fixture
def set_price(fake_bot, fake_api, fake_guild, make_order):
    """/admin setprice on an order that has a ticket. Tells what the ticket says."""
    ticket = fake_guild.add_channel(FakeChannel(id=77, name="payment-wow-0001"))

    async def run(boosters=1, **saved):
        order = make_order(
            status="pending", gold_paid=0, total_gold=0, discord_channel_id="77", payment_due_at=None,
            required_boosters=boosters,
        )
        fake_api.responses["get_order"] = lambda number: order

        def change_order(number, changes, admin_id):
            order.update(changes, **saved)  # the backend starts the period with the first price
            return {"success": True}

        async def reply(*args, **kwargs):
            return None

        fake_api.responses["change_order"] = change_order
        interaction = SimpleNamespace(
            guild=fake_guild, user=SimpleNamespace(id=888), response=SimpleNamespace(defer=reply), followup=SimpleNamespace(send=reply),
        )
        await AdminCog.set_price.callback(AdminCog(fake_bot), interaction, NUMBER, 90000)
        return embed_fields(ticket.sent[0].embed)
    return run


async def test_the_first_price_tells_the_ticket_until_when(set_price):
    """The ticket of a custom order opened without a deadline: it starts here."""
    fields = await set_price(payment_due_at=DUE)

    assert "📋 How to Pay" in fields and fields["Pay Before"] == PAY_BEFORE


@pytest.mark.parametrize("saved", [
    {"payment_due_at": None},
    {"payment_due_at": DUE, "gold_paid": 1000},
    {"payment_due_at": DUE, "status": "confirmed"},
], ids=["no deadline", "partly paid", "confirmed"])
async def test_a_price_promises_nothing_to_who_is_not_cancelled(saved, set_price):
    fields = await set_price(**saved)

    assert "📋 How to Pay" in fields and "Pay Before" not in fields


@pytest.mark.parametrize("boosters, team", [(5, "5 boosters · the total is for the whole team"), (1, None)])
async def test_a_price_says_that_a_team_does_it(boosters, team, set_price, customer_member):
    """An admin says how many boosters a custom order needs when they set its price, not before. The backend says it in private
    (test_who_hears.py)."""
    fields = await set_price(boosters)

    assert fields.get("Team") == team and customer_member.dms == []


# ------------------------------------------------------- one direct message, with the reason


@pytest.fixture
def cancelled(booster_cog, fake_api, fake_guild, make_order):
    """One pass of the cancellation check over an order that has a payment ticket."""
    ticket = fake_guild.add_channel(FakeChannel(id=77, name="payment-wow-0001"))

    async def run(**changes):
        order = make_order(status="cancelled", gold_paid=0, discord_channel_id="77", **{
            "notes": "Please play after 20:00", "cancellation_dm_sent": False, "payment_expired": False, **changes,
        })
        fake_api.responses["list_orders"] = [order]
        await booster_cog.check_cancellations_task.coro(booster_cog)
        return ticket
    return run


async def test_the_customer_is_told_once_that_the_payment_did_not_arrive(cancelled, fake_api, customer_member):
    ticket = await cancelled(payment_expired=True)
    await cancelled(payment_expired=True)

    message, = customer_member.dms
    fields = embed_fields(message["embed"])
    assert message["embed"].title == "Order Cancelled" and NUMBER in message["embed"].description
    assert fields["Reason"] == CANCELLED_BY_ITSELF
    assert "Order again" in fields["Browse Services"] and "https://app.test/services" in fields["Browse Services"]
    # The ticket says the same before it goes away.
    notice, = ticket.sent
    assert embed_fields(notice.embed)["Reason"] == CANCELLED_BY_ITSELF
    assert ticket.deleted
    assert len(fake_api.called("mark_cancellation_dm_sent")) == 1


async def test_a_restarted_bot_does_not_tell_it_again(cancelled, booster_cog, fake_api, customer_member):
    assert not booster_cog.processed_cancellations  # a new process remembers nothing: the order does

    ticket = await cancelled(payment_expired=True, cancellation_dm_sent=True)

    assert customer_member.dms == [] and ticket.sent == [] and not ticket.deleted
    assert fake_api.called("mark_cancellation_dm_sent") == []


@pytest.mark.parametrize("reason", ["The customer asked", None])
async def test_another_cancellation_is_told_as_before(reason, cancelled, customer_member):
    """The API reads it in the history of the order, also when it was cancelled on the web. The notes are not about it."""
    ticket = await cancelled(notes="Please play after 20:00", cancel_reason=reason)

    message, = customer_member.dms
    assert embed_fields(message["embed"]).get("Reason") == reason
    assert embed_fields(ticket.sent[0].embed).get("Reason") == reason
