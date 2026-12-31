"""The ticket of an order ends with the order: cancelled, or completed with every payout confirmed. Silence never closes it."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import discord
import pytest

import main
import views
from cogs.tickets import TicketsCog
from cogs.utilities import UtilitiesCog
from tests.fakes import FakeChannel, FakeMessage, embed_fields, forbidden

NUMBER = "WOW-0001"
ENDED = {"order_number": NUMBER, "status": "completed", "notes": None, "payment_expired": False}
CANCELLED = {**ENDED, "status": "cancelled"}


def forgets(channel, number=NUMBER) -> tuple:
    return (number, {"discord_channel_id": None, "deleted_channel_id": str(channel.id)}), {}


@pytest.fixture
def ticket(fake_guild):
    return fake_guild.add_channel(FakeChannel(id=77, name="order-wow-0001", category_id=20))


@pytest.fixture
def api_says(fake_api):
    """Which of the tickets that the bot asks about are over, by the id of their channel."""
    def say(**ended):
        def answer(tickets):
            return [{"channel_id": one["channel_id"], **ended[f"c{one['channel_id']}"]}
                    for one in tickets if f"c{one['channel_id']}" in ended]
        fake_api.responses["ended_tickets"] = answer
    return say


@pytest.fixture
def one_pass(booster_cog):
    async def run():
        await booster_cog.check_stale_payout_tickets_task.coro(booster_cog)
    return run


# ------------------------------------------------------------------------------------------ silence is nothing


@pytest.mark.parametrize("name, category", [
    ("order-wow-0001", 20), ("payment-wow-0001", 30), ("payment-wow-0001", 20), ("dispute-wow-0001", 20),
])
async def test_the_ticket_of_an_order_is_never_quiet(name, category, fake_bot, fake_guild, booster_member, one_pass):
    channel = fake_guild.add_channel(FakeChannel(id=77, name=name, category_id=category))
    channel.overwrites[booster_member] = discord.PermissionOverwrite(read_messages=True)
    channel.sent.append(FakeMessage(
        content="Tomorrow then", author=booster_member, created_at=datetime.now(timezone.utc) - timedelta(days=90),
    ))
    fake_bot.cogs["TicketsCog"] = TicketsCog(fake_bot)
    utilities = UtilitiesCog(fake_bot)

    await utilities.check_inactive_tickets.coro(utilities)
    await one_pass()

    assert len(channel.sent) == 1 and not channel.deleted


async def test_the_bot_has_no_other_cleanup_of_quiet_tickets():
    """One deleted at every start the tickets that were read-only and quiet, also with an open dispute."""
    assert not hasattr(main.WoWBoostBot, "_cleanup_archived_tickets")


# --------------------------------------------------------------------------- the ones that nobody closed in time


@pytest.mark.parametrize("ended, seconds, title", [
    (ENDED, 30, "🏆 Order Completed"), (CANCELLED, 60, "❌ Order Cancelled"),
])
async def test_a_ticket_left_open_is_closed_as_always(
    ended, seconds, title, ticket, api_says, one_pass, fake_api, no_sleep,
):
    """The bot was off when the order ended, and the list of the newest orders does not have it."""
    api_says(c77=ended)

    await one_pass()

    (notice,) = ticket.sent
    assert notice.embed.title == title and f"{seconds} seconds" in notice.embed.description
    assert "ayout" not in notice.embed.description  # an order of 0g ends here too, and nobody was paid
    assert ticket.deleted and no_sleep == [seconds]
    assert fake_api.called("update_order") == [forgets(ticket)]


async def test_the_bot_asks_about_the_tickets_that_it_sees(fake_guild, ticket, fake_api, one_pass):
    """By its name, because the order can lose the id, and by its id, because an admin can change the name."""
    for id, name, category in (
        (78, "payment-wow-0002", 30), (79, "waiting-for-thrall", 20), (80, "order-status", None), (81, "general", None),
    ):
        fake_guild.add_channel(FakeChannel(id=id, name=name, category_id=category))

    await one_pass()

    ((asked,), _), = fake_api.called("ended_tickets")
    assert [(one["channel_id"], one["order_number"]) for one in asked] == [
        ("77", NUMBER), ("78", "WOW-0002"), ("79", None),
    ]


async def test_a_cancelled_ticket_says_why(ticket, api_says, one_pass):
    api_says(c77={**CANCELLED, "cancel_reason": "The customer asked"})

    await one_pass()

    assert embed_fields(ticket.sent[0].embed)["Reason"] == "The customer asked"


async def test_an_order_that_goes_on_keeps_its_ticket(ticket, api_says, one_pass, fake_api, make_order):
    """The API leaves out the ones in progress, the ones with gold to pay and the ones with an open dispute."""
    api_says()
    fake_api.responses["list_orders"] = [make_order(status="completed", discord_channel_id="77")]

    await one_pass()

    assert ticket.sent == [] and not ticket.deleted and fake_api.called("update_order") == []


@pytest.mark.parametrize("answer", [None, []])
async def test_without_an_answer_nothing_is_closed(answer, ticket, one_pass, fake_api):
    fake_api.responses["ended_tickets"] = answer

    await one_pass()

    assert not ticket.deleted


async def test_all_of_them_close_at_once(fake_guild, api_says, one_pass, no_sleep):
    """After a week with the bot off, the last one does not wait for the minute of each of the others."""
    channels = [fake_guild.add_channel(FakeChannel(id=100 + n, name=f"order-wow-{n}", category_id=20)) for n in range(5)]
    api_says(**{f"c{100 + n}": {**CANCELLED, "order_number": f"WOW-{n}"} for n in range(5)})
    sent_before_any_was_deleted = []

    for channel in channels:
        async def delete(reason=None, channel=channel):
            sent_before_any_was_deleted.append(sum(len(one.sent) for one in channels))
            channel.deleted = True
        channel.delete = delete

    await one_pass()

    assert all(channel.deleted for channel in channels) and sent_before_any_was_deleted[0] == 5


async def test_a_read_only_ticket_is_deleted_too(ticket, api_says, one_pass, monkeypatch):
    """When everybody is paid on the web, nobody can write in it: the bot neither, if it is not an administrator."""
    api_says(c77=ENDED)

    async def refused(*args, **kwargs):
        raise forbidden()
    monkeypatch.setattr(ticket, "send", refused)

    await one_pass()

    assert ticket.deleted


async def test_a_ticket_that_cannot_be_deleted_is_tried_again_in_silence(ticket, api_says, one_pass, fake_api, monkeypatch):
    api_says(c77=ENDED)
    fails = [True, True, False]

    async def delete(reason=None):
        if fails.pop(0):
            raise forbidden()
        ticket.deleted = True
    monkeypatch.setattr(ticket, "delete", delete)

    for _ in range(3):
        await one_pass()

    assert ticket.deleted and len(ticket.sent) == 1
    assert fake_api.called("update_order") == [forgets(ticket)]  # and not before


# ------------------------------------------------------------------------------------- while Discord is not there


async def test_nothing_is_done_while_the_server_is_unavailable(
    booster_cog, ticket, api_says, one_pass, fake_guild, fake_api, make_order, customer_member,
):
    """Discord shows no channels then: an order must not be marked as handled with its ticket still open."""
    fake_guild.unavailable = True
    api_says(c77=CANCELLED)
    fake_api.responses["list_orders"] = [make_order(status="cancelled", discord_channel_id="77")]

    await one_pass()
    await booster_cog.check_cancellations_task.coro(booster_cog)

    assert not ticket.deleted and customer_member.dms == []
    assert fake_api.called("mark_cancellation_dm_sent") == fake_api.called("ended_tickets") == []

    fake_guild.unavailable = False
    await booster_cog.check_cancellations_task.coro(booster_cog)
    assert ticket.deleted and len(fake_api.called("mark_cancellation_dm_sent")) == 1


# ---------------------------------------------------------------------------------- together with what there was


async def test_a_cancelled_order_forgets_the_ticket_that_the_bot_deleted(booster_cog, ticket, fake_api, make_order, no_sleep):
    fake_api.responses["list_orders"] = [make_order(status="cancelled", discord_channel_id="77")]

    await booster_cog.check_cancellations_task.coro(booster_cog)

    assert ticket.deleted and 60 in no_sleep
    assert fake_api.called("update_order") == [forgets(ticket)]


async def test_a_cancelled_order_with_an_open_dispute_keeps_its_ticket(
    booster_cog, ticket, fake_api, make_order, customer_member,
):
    fake_api.responses["list_orders"] = [make_order(status="cancelled", discord_channel_id="77", open_dispute=True)]

    await booster_cog.check_cancellations_task.coro(booster_cog)

    assert ticket.sent == [] and not ticket.deleted
    assert len(customer_member.dms) == 1  # they hear it all the same


async def test_two_passes_do_not_close_the_same_ticket_twice(booster_cog, ticket, api_says, one_pass, fake_api, make_order, monkeypatch):
    """The check of the cancelled orders waits for a minute, and the other one runs meanwhile."""
    api_says(c77=CANCELLED)
    fake_api.responses["list_orders"] = lambda status=None, **_: (
        [make_order(status="cancelled", discord_channel_id="77")] if status == "cancelled" else []
    )
    import asyncio

    real, met = asyncio.sleep, []

    async def meanwhile(delay, *args):
        if delay == 60 and not met:
            met.append(True)
            await one_pass()
        await real(delay)
    monkeypatch.setattr(asyncio, "sleep", meanwhile)

    await booster_cog.check_cancellations_task.coro(booster_cog)

    assert met and len(ticket.sent) == 1 and ticket.deleted


@pytest.mark.parametrize("keeps", [False, True], ids=["nothing is left", "with an open dispute"])
async def test_the_button_of_the_last_payout_closes_it_in_the_same_way(
    keeps, booster_cog, ticket, api_says, fake_bot, fake_api, booster_member, monkeypatch, no_sleep,
):
    """It used to delete the ticket by itself, whatever the order still had open."""
    monkeypatch.setattr(views, "_bot", fake_bot)
    api_says(**({} if keeps else {"c77": ENDED}))

    class Session:
        def post(self, path, **kwargs):
            from tests.fakes import FakeReply
            return FakeReply(200, {"success": True, "amount": 65000, "all_confirmed": True, "team_orders": []})
    fake_bot.api_client = SimpleNamespace(session=Session())

    async def nothing(*args, **kwargs):
        return None
    click = SimpleNamespace(
        user=booster_member, channel=ticket, response=SimpleNamespace(defer=nothing),
        followup=SimpleNamespace(send=nothing), edit_original_response=nothing,
    )

    await views.PayoutConfirmButton("PAY-ABC123", "111").callback(click)
    for task in list(booster_cog._cleanup_tasks):
        await task

    assert ticket.deleted is not keeps
    assert [message.embed.title for message in ticket.sent][1:] == ([] if keeps else ["🏆 Order Completed"])
    assert fake_api.called("update_order") == ([] if keeps else [forgets(ticket)])


async def test_the_boosters_hear_it_also_if_the_customer_is_not_in_discord(booster_cog, fake_api, make_order, booster_member, customer_member):
    """An admin cancelled the order and deleted the account: its Discord ID is of nobody."""
    fake_api.responses["list_orders"] = [make_order(
        status="cancelled", customer_discord_id="123456789012345", booster_discord_id=str(booster_member.id), cancellation_dm_sent=False,
    )]

    await booster_cog.check_cancellations_task.coro(booster_cog)

    message, = booster_member.dms
    assert "WOW-0001" in message["embed"].description and customer_member.dms == []
    assert len(fake_api.called("mark_cancellation_dm_sent")) == 1
