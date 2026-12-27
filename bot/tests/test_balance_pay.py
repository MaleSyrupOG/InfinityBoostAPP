"""A customer can pay with gold the platform owes them. Discord says the pay the API gives, never its own sum."""
from types import SimpleNamespace

import pytest

from cogs.admin import AdminCog
from cogs.payout_export import PayoutExportCog
from cogs.recruitment import _build_invite_embed
from cogs.tickets import BoosterCog
from cogs.utilities import UtilitiesCog
from config import Config
from roll_embed import build_roll_embed, empty_roll_state, order_price


def _field(embed, name):
    return next(field.value for field in embed.fields if field.name == name)


@pytest.mark.parametrize("total", [60000, 0])
async def test_the_booster_named_before_the_payment_is_told_the_whole_pay(
    total, booster_cog, booster_member, fake_api, make_order,
):
    order = make_order(
        status="confirmed", booster_id="b-1", booster_discord_id="111", total_gold=total, gold_paid=total,
    )
    fake_api.responses["list_orders"] = lambda **query: [order] if query.get("status") == "confirmed" else []
    await booster_cog.check_orders_task.coro(booster_cog)
    ready = next(m["embed"] for m in booster_member.dms if m["embed"].title.endswith("Order Ready to Start!"))
    assert _field(ready, "Your Earnings") == "65,000g"


async def test_the_payout_list_takes_each_share_from_the_api(monkeypatch, make_order):
    """The mail of the addon pays what was settled: it does not divide the total again."""
    cog = PayoutExportCog(SimpleNamespace(get_cog=lambda name: None))
    order = make_order(status="completed", total_gold=0, required_boosters=2, booster_earnings=32500)
    team = [{"discord_id": "111"}, {"discord_id": "333"}]
    sent, exported = [], []

    async def answer(value):
        return value

    async def send(*args, **kwargs):
        sent.append(kwargs.get("embed"))

    monkeypatch.setattr(cog, "_fetch_order", lambda number: answer(order))
    monkeypatch.setattr(cog, "_fetch_boosters", lambda number: answer(team))
    monkeypatch.setattr(cog, "_get_payout_character", lambda discord_id: answer(
        {"character_name": f"Char{discord_id}", "character_realm": "Draenor"}
    ))
    monkeypatch.setattr("cogs.payout_export._encode", lambda prefix, payload: exported.append(payload) or "code")
    member = SimpleNamespace(roles=[], guild_permissions=SimpleNamespace(administrator=True))
    interaction = SimpleNamespace(
        guild=SimpleNamespace(get_member=lambda _: member), user=SimpleNamespace(id=1),
        response=SimpleNamespace(defer=send), followup=SimpleNamespace(send=send),
    )
    await cog.payout_export.callback(cog, interaction, "WOW-0001")

    assert [p["amount"] for p in exported[0]["payouts"]] == [32500, 32500]
    assert _field(sent[-1], "Booster Cut") == "65,000g"
    assert _field(sent[-1], "Gold from Customers") == "0g"  # the balance paid the rest of the price


PRICES = pytest.mark.parametrize("order, text", [
    ({"total_gold": 0, "needs_price": True, "paid_with_balance": False}, "Price TBD"),
    ({"total_gold": 0, "needs_price": False, "paid_with_balance": True}, "Paid with balance"),
    ({"total_gold": 0, "needs_price": False, "paid_with_balance": False}, "0g"),  # a sale took it all off
    ({"total_gold": 60000, "needs_price": False, "paid_with_balance": False}, "60,000g"),
], ids=["no price", "balance", "free", "a price"])


@PRICES
def test_a_price_of_zero_says_why(order, text):
    assert order_price(order) == text


@PRICES
@pytest.mark.parametrize("cog", [BoosterCog, AdminCog], ids=["after a roll", "/admin assign"])
async def test_the_ticket_of_the_job_says_the_price(
    cog, order, text, fake_bot, fake_guild, booster_cog, booster_member, make_order,
):
    opener = booster_cog if cog is BoosterCog else AdminCog(fake_bot)
    channel = await opener.create_order_ticket(fake_guild, make_order(**order), booster_member, 222)
    assert _field(channel.sent[0].embed, "Total") == text


@PRICES
async def test_the_list_of_the_staff_says_the_price(order, text, fake_bot, fake_api, make_order):
    said = []

    async def answer(**kwargs):
        said.append(kwargs.get("embed"))

    fake_api.responses["list_orders"] = [make_order(customer_name="Ana", **order)]
    await AdminCog.view_orders.callback(AdminCog(fake_bot), SimpleNamespace(
        response=SimpleNamespace(defer=answer), followup=SimpleNamespace(send=answer),
    ))
    assert f"Total: {text}\n" in said[-1].fields[0].value


@PRICES
@pytest.mark.parametrize("status", ["pending", "confirmed"])
async def test_the_status_board_says_the_price(
    status, order, text, fake_bot, fake_api, orders_channel, make_order, monkeypatch,
):
    monkeypatch.setattr("discord.ext.tasks.Loop.start", lambda self: None)
    monkeypatch.setattr(Config, "ORDER_STATUS_CHANNEL_ID", orders_channel.id)
    fake_api.responses["list_orders"] = [make_order(status=status, **order)]
    board = []

    async def edit(embed):
        board.append(embed)

    async def fetch_message(message_id):
        return SimpleNamespace(edit=edit)

    monkeypatch.setattr(orders_channel, "fetch_message", fetch_message, raising=False)
    cog = UtilitiesCog(fake_bot)
    cog.order_status_message_id = 1
    await cog.update_order_status_channel.coro(cog)
    assert f"({text})" in board[0].fields[0 if status == "pending" else 1].value


@PRICES
def test_the_invitation_to_a_team_says_the_price(order, text):
    embed = _build_invite_embed("WOW-0001", {"role": "healer", "payout_per_booster": 16250}, order)
    assert _field(embed, "Total") == text and _field(embed, "Estimated Payout") == "16,250 gold"


def test_an_invitation_without_the_order_is_still_sent():
    """The web sends it even if the API does not answer with the order."""
    assert _field(_build_invite_embed("WOW-0001", {"role": "healer"}, {}), "Total") == "N/A"


def test_the_roll_message_of_an_order_paid_with_balance(make_order):
    order = make_order(total_gold=0, gold_paid=0, needs_price=False, paid_with_balance=True)
    state = empty_roll_state(order)
    assert _field(build_roll_embed(order, state), "Your Earnings") == "65,000g"
    state["rolls"] = [{"discord_id": "111", "username": "Ana", "role": "tank", "roll_value": 90}]
    assert _field(build_roll_embed(order, state), "Total") == "Paid with balance"
