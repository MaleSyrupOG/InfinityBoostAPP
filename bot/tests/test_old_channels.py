"""A channel with the name of a ticket that is older than the order is of another one: the bot does nothing with it.

A server can have the tickets of an older copy of the app, whose numbers were the same. The id of a channel says when it was
made. Covers every place that looks for a channel by its name, or for an order by the name of a channel:
- Nobody of the new order gets into the old ticket, in an order for one booster or in a team, and its own ticket opens
- The old payment ticket is not closed, and nothing about the gold or a team is written in an old channel. The pictures are in
  test_screenshots.py
- The commands of a team and the quick reply do not take the old channel for the ticket of the new order
- An order that already saved the old channel as its ticket gets its own, and the old one stays as it was
"""
from datetime import datetime, timezone
from types import SimpleNamespace

import discord
import pytest

import webhook_handlers
from cogs import tickets
from cogs.tickets import order_of_ticket
from config import Config
from tests.fakes import FakeChannel, FakeMember
from tests.test_one_ticket import READS, ago, bea, check, done, order, readers  # noqa: F401  fixtures
from tests.test_team_invitations import (  # noqa: F401  most of them are fixtures
    DOWN, GUEST, admin, backend, cog, follow, guest, place, start, web,
)
from tests.test_team_money import api, start_payout, tickets as payout_tickets  # noqa: F401  fixtures
from tests.test_team_recovery import late  # noqa: F401  fixture
from ticket_access import is_of, order_ticket

NUMBER = "WOW-0001"
LONG_AGO = datetime(2025, 3, 1, tzinfo=timezone.utc)
STRANGER = FakeMember(777, "Somebody of before")


@pytest.fixture
def old(fake_guild):
    """A ticket of the other copy of the app, with this name."""
    def build(name="order-wow-0001", id=60, category_id=20) -> FakeChannel:
        channel = fake_guild.add_channel(FakeChannel(id=id, name=name, category_id=category_id))
        channel.created_at = LONG_AGO
        channel.overwrites = {STRANGER: READS}
        return channel
    return build


def untouched(channel) -> bool:
    return not channel.deleted and channel.sent == [] and channel.permissions == [] and readers(channel) == {777}


# ------------------------------------------------------------------------------------------------ the rule


@pytest.mark.parametrize("made, is_its", [
    (LONG_AGO, False), (datetime(2026, 12, 1, 9, 50, tzinfo=timezone.utc), False),
    (datetime(2026, 12, 1, 9, 58, tzinfo=timezone.utc), True),  # the clocks of Discord and of the API differ a little
    (datetime(2026, 12, 1, 12, tzinfo=timezone.utc), True),
])
def test_the_id_of_a_channel_says_if_it_can_be_of_the_order(made, is_its):
    """With a real channel of discord.py: the date is in its id."""
    channel = discord.Object(discord.utils.time_snowflake(made))

    assert is_of(channel, "2026-12-01T10:00:00") is is_its


@pytest.mark.parametrize("name, number", [
    ("order-wow-0001", "WOW-0001"), ("payment-wow-0001", "WOW-0001"), ("payment-ptr-0a1b2c3d4e", "PTR-0A1B2C3D4E"),
    ("order-rules", None), ("payment-ptr-rules", None), ("dispute-wow-0001", None),
])
def test_the_name_of_a_ticket_says_its_order(name, number):
    """The orders of a partner have letters in their number, and their tickets were of nobody."""
    assert order_of_ticket(name) == number


def test_an_order_that_does_not_say_when_it_was_made_has_no_channel_by_name(old, fake_guild):
    fake_guild.add_channel(FakeChannel(id=61, name="order-wow-0001"))

    assert order_ticket(fake_guild, {"order_number": NUMBER, "discord_channel_id": None, "created_at": None}) is None


def test_the_ticket_of_the_order_is_found_next_to_the_old_one(old, fake_guild):
    old()
    new = fake_guild.add_channel(FakeChannel(id=61, name="order-wow-0001"))

    assert order_ticket(fake_guild, {"order_number": NUMBER, "discord_channel_id": None, "created_at": ago(hours=1)}) is new


# ------------------------------------------------------------------------------- an order for one booster


@pytest.mark.parametrize("saved", [None, "60"], ids=["by its name", "by the id that the order saved"])
async def test_nobody_gets_into_the_old_ticket_and_the_new_one_opens(saved, old, order, booster_cog, fake_guild):  # noqa: F811
    before = old()
    now = order(discord_channel_id=saved)

    await check(booster_cog, 2)

    assert untouched(before)
    created, = fake_guild.created
    assert readers(created["channel"]) == {111, 222} and now["discord_channel_id"] == str(created["channel"].id)


async def test_whoever_had_the_order_is_not_looked_for_in_the_old_one(old, order, booster_cog, bea):  # noqa: F811
    before = old()
    before.overwrites[bea] = READS  # they were in that one too
    order(former_boosters=["333"])

    await check(booster_cog, 2)

    assert before.permissions == [] and readers(before) == {333, 777}


@pytest.mark.parametrize("saved", [None, "60"])
async def test_the_old_payment_ticket_is_not_closed(saved, old, order, booster_cog, fake_api):  # noqa: F811
    before = old("payment-wow-0001", category_id=30)
    now = order(status="confirmed", booster_id=None, booster_discord_id=None, started_at=None, discord_channel_id=saved)

    await check(booster_cog)
    await done(booster_cog)

    assert untouched(before) and now["discord_channel_id"] == saved


async def test_an_order_that_is_cancelled_does_not_take_the_old_ticket_with_it(old, order, booster_cog, customer_member):  # noqa: F811
    """The order saved it when it was found by its name."""
    before = old()
    order(status="cancelled", discord_channel_id="60")

    await booster_cog.check_cancellations_task.coro(booster_cog)

    assert untouched(before) and len(customer_member.dms) == 1


# ------------------------------------------------------------------------------------------------- a team


async def test_a_team_does_not_use_the_old_ticket_nor_the_old_dispute(old, cog, backend, guest):  # noqa: F811
    channels = old(), old("dispute-wow-0001", id=61)
    backend.places.append(place(GUEST, "333", "healer", "accepted"))

    await follow(cog)

    assert all(untouched(channel) for channel in channels)


async def test_a_late_team_is_not_told_in_the_old_ticket(old, late, monkeypatch, fake_guild):  # noqa: F811
    before = old()
    monkeypatch.setattr(Config, "SLA_ALERT_CHANNEL_ID", 62)
    alerts = fake_guild.add_channel(FakeChannel(id=62, name="alerts"))

    await late()

    assert untouched(before) and len(alerts.sent) == 1


THE_ORDER, NO_ORDER = object(), (404, {"detail": "Order not found"})


@pytest.mark.parametrize("first, says", [
    (THE_ORDER, "This command can only be used in an order ticket channel."),
    (NO_ORDER, "This command can only be used in an order ticket channel."),  # the new database has not come to this number
    (DOWN, "Could not reach the server. Try again or use the website."),
    ((500, {"detail": "Internal error"}), "Could not reach the server. Try again or use the website."),
], ids=["another order has its number", "no order has its number", "the API does not answer at first", "the API fails at first"])
@pytest.mark.parametrize("name", ["invite", "remove", "leader", "start", "leave"])
async def test_a_command_of_a_team_does_nothing_in_the_old_ticket(
    name, first, says, old, cog, backend, fake_guild, admin, guest,  # noqa: F811
):
    """It would act on the new order, and tell about it to whoever reads the old channel."""
    before, said = old(), []
    if first is not THE_ORDER:  # and it has the order right after: what is read then says nothing of this channel
        reads = iter([first])
        backend.answers[f"/bot/orders/{NUMBER}/group"] = lambda: next(reads, (200, backend.state()))

    async def nothing(*args, **kwargs):
        return None

    async def send(content=None, **kwargs):
        said.append(content)
    use = SimpleNamespace(
        channel=before, guild=fake_guild, user=admin, response=SimpleNamespace(defer=nothing), followup=SimpleNamespace(send=send),
    )
    more = {"invite": ("<@333> healer",), "remove": (guest,), "leader": (guest, None)}.get(name, ())

    await getattr(type(cog), name).callback(cog, use, *more)

    assert said == [says]
    assert untouched(before) and [method for method, *_ in backend.asked] == ["get"]


# ---------------------------------------------------------------------------------- what is written in a ticket


@pytest.mark.parametrize("is_old", [True, False])
async def test_a_payout_is_told_only_in_the_ticket_of_the_order(is_old, api, payout_tickets, booster_member):  # noqa: F811
    for channel in payout_tickets:
        channel.created_at = LONG_AGO if is_old else channel.created_at

    assert await start_payout() == 200
    assert await _receipt() == 200

    assert [len(channel.sent) for channel in payout_tickets] == ([0, 0] if is_old else [2, 2])
    assert len(booster_member.dms) == 2  # and in private, always


async def _receipt() -> int:
    async def body():
        return {
            "booster_discord_id": "111", "amount": 86666, "payment_code": "PAY-ABC123", "order_numbers": [NUMBER, "WOW-0002"],
            "team_orders": [NUMBER],
        }
    return (await webhook_handlers.handle_payment_confirmed(
        SimpleNamespace(headers={"X-Bot-Key": "test-key"}, json=body)
    )).status


async def test_the_quick_reply_in_the_old_ticket_is_not_about_the_new_order(old, fake_api, make_order):
    before = old("payment-wow-0001")
    fake_api.responses.update(get_order=make_order(status="pending"), get_payment={"left": 70000, "pay_to": None})

    assert await tickets.payment_info(fake_api, before) is None

    assert fake_api.called("get_payment") == []
    assert fake_api.called("list_orders") == [((), {"status": "pending", "customer_discord_id": "777"})]
