"""The same thing has the same name, colour and time in every message of Discord, and they are the ones of the web.

The names and the colours are one table (test_looks.py). Here are the messages that use it.

Covers:
- An order: its status and its stage for the customer, its team, its price and its times, in the clock of each reader
- A booster reads what they earn before and after the first roll, and "Payout" in every message of a payout
- Who is approved gets one welcome, from the web or from Discord, with the figures of the API
- /services has the categories of the web, with exact prices, and the forms ask for the faction
- The figures of the admins count every status, and say what is the value of the orders and what the platform keeps
"""
import re
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import pytest

import looks
import webhook_handlers
from cogs.admin import AdminCog
from cogs.applications import SPECIALTIES, ApplicationsCog
from cogs.characters import CharactersCog
from cogs.orders import CreateOrderView, CustomOrderModal, OrderModalWithService, OrdersCog, customer_look, order_made
from cogs.services import ServicesCog
from cogs.tickets import BoosterCog
from cogs.utilities import UtilitiesCog
from config import Config
from roll_embed import build_roll_embed, empty_roll_state
from tests.fakes import CATEGORIES, FakeChannel, FakeMember, FakeRole, embed_fields, listed_service
from tests.test_admin_commands import boss, run  # noqa: F401  fixtures
from tests.test_admin_commands import api as admin_api  # noqa: F401
from tests.test_applications import (  # noqa: F401  fixtures
    an_advertiser_from_discord, answer, faces, from_discord, saved, staff_channel,
)
from tests.test_commands_doc import every_command
from tests.test_notices import ask
from tests.test_schedule import THRALL, asked_for, backend, interact, open_form, send_form, tickets_opened  # noqa: F401
from tests.test_team_money import CODE, NUMBER, Click, api, pending, press, start_payout, tickets  # noqa: F401

NOON = "2099-12-28T12:00:00"
THRALL_AS_SENT = {"character_name": "Thrall", "character_realm": "Draenor", "region": "eu"}
NOON_AT = int(datetime(2099, 12, 28, 12, tzinfo=timezone.utc).timestamp())


@pytest.fixture(autouse=True)
def no_loops(monkeypatch):
    monkeypatch.setattr(discord.ext.tasks.Loop, "start", lambda self, *args, **kwargs: None)


@pytest.fixture
def status_of(fake_bot):
    """/my-status of an order."""
    return lambda order: OrdersCog(fake_bot).create_order_embed(order)


# ------------------------------------------------------------------------------------------------ an order


@pytest.mark.parametrize("status, step, reads, color", [
    ("pending", None, "⏳ Pending Payment", discord.Color.yellow()),
    ("confirmed", None, "✅ Payment Confirmed", discord.Color.blue()),
    ("rolling", None, "🎲 Finding Booster", discord.Color.purple()),
    ("in_progress", None, "⏳ Waiting to Start", discord.Color.orange()),
    ("in_progress", "preparing", "⚙️ Preparing", discord.Color.orange()),
    ("in_progress", "in_progress", "🎮 Boosting", discord.Color.orange()),
    ("completed", "waiting_completion", "🏆 Completed", discord.Color.green()),
    ("cancelled", "preparing", "❌ Cancelled", discord.Color.red()),
])
async def test_the_customer_reads_the_words_of_the_web(status, step, reads, color, status_of, make_order):
    """While a booster was looked for it said "Rolling", each stage had the gear of Preparing, and green was "paid"."""
    order = make_order(status=status, current_step=step)
    embed = status_of(order)

    assert (embed_fields(embed)["Status"], embed.color) == (reads, color)
    assert " ".join(customer_look(order)) == reads


async def test_my_status_says_what_went_back_as_the_page_of_the_order(status_of, make_order):
    """A dispute gave back a part of an order that goes on: only the web could say it."""
    given = embed_fields(status_of(make_order(status="in_progress", given_back=20_000)))
    # The one of a cancelled order has its receipt, which says how much
    receipt = embed_fields(status_of(make_order(status="cancelled", given_back=80_000, refund={"status": "refunded", "amount": 80_000})))

    # And one that a dispute had given back in part goes back in two times: the rest says the same before it is confirmed and after that
    rest = [embed_fields(status_of(make_order(status="cancelled", given_back=gold, refund={"status": status, "amount": 60_000})))
            for status, gold in (("pending", 20_000), ("refunded", 80_000))]

    assert given["Given Back"] == "20,000g" and (receipt["Refund"], "Given Back" in receipt) == ("80,000g", False)
    assert [(one["Refund"], one["Given Back"]) for one in rest] == [("60,000g", "20,000g")] * 2
    late = embed_fields(status_of(make_order(status="cancelled", refund={"status": "expired", "amount": 60_000})))
    assert (late["Status"], late["Refund"]) == ("❌ Cancelled · Code Expired", "60,000g · Ask an admin for another code with `/ticket`.")
    assert "Given Back" not in embed_fields(status_of(make_order(status="in_progress", given_back=0)))


@pytest.mark.parametrize("total_gold, reads, next_steps", [
    (80000, "⏳ Pending Payment", "Pay it in its ticket: it says which character gets the gold and until when."),
    (0, "⏳ Pending", "The total is 0g: there is no gold to trade now. An admin will review your order."),
])
async def test_an_order_that_was_just_made_asks_only_for_what_there_is_to_pay(total_gold, reads, next_steps):
    """A sale can take the whole price off."""
    made = []

    async def tell(embed):
        made.append(embed_fields(embed))
    cog = SimpleNamespace(give_payment_ticket=AsyncMock())

    await order_made(cog, None, "Mythic+ 10", THRALL_AS_SENT, {"order_number": NUMBER, "total_gold": total_gold}, tell)

    assert made[0]["Status"] == reads and made[0]["Next Steps"].startswith(next_steps)
    assert cog.give_payment_ticket.await_count == 1


@pytest.mark.parametrize("status, assembly, reads", [
    ("rolling", None, "2/5 boosters\nAna, Bea\nFinding a team leader"),
    ("confirmed", "assembling", "2/5 boosters\nAna, Bea\nThe leader is recruiting the team."),
    ("confirmed", "ready", "2/5 boosters\nAna, Bea\nTeam ready to start"),
    *((status, "in_progress", "2/5 boosters\nAna, Bea") for status in ("in_progress", "completed")),
    ("pending", "assembling", "2/5 boosters\nAna, Bea"),  # nobody builds it before it is paid
])
async def test_a_team_says_the_sentences_of_the_web(status, assembly, reads, status_of, make_order):
    """OrderLookup.tsx. It said "Assembling", and it went on after the start."""
    fields = embed_fields(status_of(make_order(
        status=status, required_boosters=5, filled_slots=2, assembly_status=assembly, booster_names=["Ana", "Bea"],
    )))

    assert fields["Team"] == reads and not {"Group", "Booster"} & fields.keys()


@pytest.mark.parametrize("order, booster, team", [
    ({"booster_names": ["Ana"], "booster_id": "b-1", "booster_discord_id": "111"}, "Ana", None),
    ({"booster_names": []}, "Not assigned yet", None),
    # The winner of a roll can still say no: the API does not name them, and the page of the order does not either
    ({"booster_names": [], "booster_id": "b-1", "booster_discord_id": "111", "pending_acceptance": True}, "Not assigned yet", None),
    ({"booster_names": [], "required_boosters": 5, "filled_slots": 0}, None, "0/5 boosters\nNot assigned yet\nThe leader is recruiting the team."),
    # Nobody does an order that was cancelled
    ({"booster_names": [], "status": "cancelled", "booster_id": "b-1", "booster_discord_id": "111"}, None, None),
    ({"booster_names": [], "status": "cancelled", "required_boosters": 5, "filled_slots": 2}, None, None),
], ids=["a booster", "nobody yet", "a winner who has not answered", "a team without anybody", "cancelled", "a cancelled team"])
async def test_it_names_who_does_the_order_as_its_page_does(order, booster, team, status_of, make_order):
    """It said "Assigned", also of a cancelled order and of who had not accepted it."""
    fields = embed_fields(status_of(make_order(**{"status": "confirmed", "assembly_status": "assembling", **order})))

    assert (fields.get("Booster"), fields.get("Team")) == (booster, team)


async def test_the_names_of_a_big_team_fit_in_the_message(status_of, make_order):
    team = [f"[{number:02d}](https://bad.test)-ÁñÁñÁñ" for number in range(40)]

    shown = embed_fields(status_of(make_order(status="in_progress", required_boosters=40, filled_slots=40, booster_names=team)))["Team"]

    assert len(shown) <= 1024 and shown.startswith("40/40 boosters\n[00]") and "](https" not in shown


async def test_the_times_are_in_the_clock_of_the_reader(status_of, make_order, fake_bot, admin_api, run, monkeypatch):  # noqa: F811
    embed = status_of(make_order(scheduled_for=NOON, created_at=NOON))
    # The form of /schedule asks for it in UTC, so that one is there too
    assert embed_fields(embed)["Requested Time"] == f"<t:{NOON_AT}:f> (Dec 28, 2099, 12:00 UTC)"
    assert embed_fields(embed)["Created"] == f"<t:{NOON_AT}:f>" and not embed.footer.text  # a footer shows no local time

    admin_api.answers["get", f"/bot/transactions/{NUMBER}"] = (200, {"gold_paid": 5, "total_gold": 5, "transactions": [{
        "gold_amount": 5, "type": "payment", "character_received": "Bank", "realm_received": "Draenor",
        "payment_method": "trade", "confirmed_at": NOON,
    }]})
    (payments,), _ = await run(AdminCog.view_payments, NUMBER)
    assert payments.fields[0].name == "#1 - 5g (Payment)"
    assert payments.fields[0].value == f"To: Bank-Draenor\nMethod: Trade | Date: <t:{NOON_AT}:D>"


async def test_the_other_dates_too(fake_bot, interact, api, booster_member, fake_guild):  # noqa: F811
    said = []

    async def send_message(content=None, *, embed, ephemeral):
        said.append(embed_fields(embed))

    event = interact()
    event.followup.send = AsyncMock(side_effect=lambda *, embed, view, ephemeral: said.append(embed_fields(embed)))
    fake_bot.applications_api = SimpleNamespace(applications_of=AsyncMock(return_value={
        "booster": {"state": "waiting", "applied_at": NOON, "answered_at": None}, "advertiser": {"state": "has_role"},
    }))
    await ApplicationsCog.apply_booster.callback(ApplicationsCog(fake_bot), event)
    assert said[-1]["Your booster application waits for an answer"].startswith(f"You sent it on <t:{NOON_AT}:D>.")

    api.answers["/bot/characters/111"] = (200, {
        "verified": True, "character_name": "Thrall", "character_realm": "Draenor", "region": "eu", "faction": "horde",
        "linked_by": "addon", "verified_at": NOON, "payment_character_name": None,
    })
    click = Click(booster_member, guild=fake_guild)
    await CharactersCog.my_character.callback(CharactersCog(fake_bot), click)
    fields = embed_fields(click.said[0]["embed"])
    assert (fields["Verified At"], fields["Payout Character"]) == (f"<t:{NOON_AT}:f>", "The same one")


async def test_a_stage_is_explained_under_its_name(api, customer_member):  # noqa: F811
    """The explanation was in a field called "Status"."""
    assert (await ask(
        webhook_handlers.handle_tracking_update, customer_discord_id="222", order_number=NUMBER, service_name="Mythic+ 10",
        step_name="Preparing", step_description="Getting character/account ready", step_order=2, total_steps=7,
        booster_name="Ana",
    ))[0] == 200

    said = customer_member.dms[0]["embed"]
    assert said.title == "⚙️ New Stage: Preparing" and said.description.endswith("\nGetting character/account ready")
    assert "Progress (2/7)" in embed_fields(said) and "Status" not in embed_fields(said)


async def test_the_welcome_names_the_buttons_that_there_are(fake_bot, fake_guild, fake_api):
    fake_guild.icon, new = None, FakeMember(5, "New")
    new.guild = fake_guild

    await UtilitiesCog(fake_bot).on_member_join(new)

    text = embed_fields(new.dms[0]["embed"])["Getting Started"]
    assert all(f"**{button.label}**" in text for button in CreateOrderView(OrdersCog(fake_bot)).children)
    # Nobody keeps those hours, and an order waits for an admin to confirm its payment. The web does not promise it either
    assert not re.search("24/7|fast|as soon as", str(new.dms[0]["embed"].to_dict()), re.IGNORECASE)


@pytest.mark.parametrize("guild, bot", [(999, False), (1, True)], ids=["another server", "a bot"])
async def test_the_welcome_is_for_the_people_of_this_server(guild, bot, fake_bot, fake_api):
    """The commands are only there."""
    new = FakeMember(5, "New")
    new.guild, new.bot = SimpleNamespace(id=guild, icon=None), bot

    await UtilitiesCog(fake_bot).on_member_join(new)

    assert new.dms == []


# ------------------------------------------------------------------------------------------------ a booster


def test_what_they_earn_does_not_go_away_with_the_first_roll(make_order):
    """The price of the customer took its place."""
    order = make_order()
    before = embed_fields(build_roll_embed(order, empty_roll_state(order)))
    after = embed_fields(build_roll_embed(order, {**empty_roll_state(order), "rolls": [
        {"discord_id": "111", "username": "Ana", "role": "tank", "roll_value": 90},
    ]}))

    # The two figures of the queue of the web
    for fields in (before, after):
        assert (fields["Your Payout"], fields["Total"]) == ("65,000g", "100,000g")


async def test_the_list_of_their_orders_has_the_name_of_its_page(booster_cog, fake_api, fake_guild, booster_member, make_order):
    """It was "Your Assigned Orders", which was the title of the page before."""
    fake_api.responses["get_booster_orders"] = [make_order(status="in_progress")]
    click = Click(booster_member, guild=fake_guild)
    await BoosterCog.my_assigned_orders.callback(booster_cog, click)

    assert click.said[-1]["embed"].title == "My Orders"


async def test_the_order_that_waits_for_their_answer_is_the_first_one_and_says_so(booster_cog, fake_api, fake_guild, booster_member, make_order):
    """As the first group of My Orders on the web. It was "Confirmed", as one that they had accepted."""
    fake_api.responses["get_booster_orders"] = [
        *(make_order(order_number=f"WOW-{n:04}", status="completed", pending_acceptance=False) for n in range(10)),
        make_order(order_number="WOW-0010", status="confirmed", pending_acceptance=False),
        make_order(order_number="WOW-0011", status="confirmed", pending_acceptance=True),
    ]
    click = Click(booster_member, guild=fake_guild)
    await BoosterCog.my_assigned_orders.callback(booster_cog, click)

    said = [(field.name, field.value.splitlines()[-1]) for field in click.said[-1]["embed"].fields]
    assert said[0] == ("⏳ WOW-0011", "Status: Waiting for your answer")
    assert said[1:] == [(f"🏆 WOW-{n:04}", "Status: Completed") for n in range(9)]


async def test_a_booster_without_orders_reads_it(booster_cog, fake_api, fake_guild, booster_member):
    fake_api.responses["get_booster_orders"] = []
    click = Click(booster_member, guild=fake_guild)
    await BoosterCog.my_assigned_orders.callback(booster_cog, click)

    assert click.said[-1]["content"].startswith("You have no orders yet. Look in the orders channel")


@pytest.mark.parametrize("on_its_way, says", [(5000, "8,125g\n5,000g of it is on its way"), (0, "8,125g")])
async def test_what_a_booster_earned_has_the_names_of_the_web(on_its_way, says, booster_cog, fake_api, fake_guild, booster_member):
    """It said "Pending" and "Confirmed", which are the states of a payout, and it had no total."""
    fake_api.responses["get_booster_info"] = {
        "completed_orders": 2, "in_progress_orders": 1, "pending_earnings": 8125, "on_its_way": on_its_way, "confirmed_earnings": 65000,
        "lifetime_earnings": 73125, "recent_entries": [
            {"order_number": "WOW-0002", "service_name": "Heroic Raid", "gold_amount": 8125, "status": "pending"},
            {"order_number": "WOW-0001", "service_name": "Mythic+ 10", "gold_amount": 65000, "status": "confirmed"},
        ],
    }
    click = Click(booster_member, guild=fake_guild)
    await BoosterCog.view_earnings.callback(booster_cog, click)

    # Discord puts three in a row: the ones of the gold are together, as on the web
    assert [(field.name, field.value) for field in click.said[-1]["embed"].fields] == [
        ("Not paid yet", says), ("Paid", "65,000g"), ("Total", "73,125g"), ("Completed Orders", "2"), ("Orders In Progress", "1"),
        ("Recently Completed", "WOW-0002 · Heroic Raid · 8,125g (Not paid yet)\nWOW-0001 · Mythic+ 10 · 65,000g (Paid)"),
    ]


async def test_every_message_of_a_payout_calls_it_a_payout(api, tickets, fake_bot, booster_member, customer_member, fake_guild):  # noqa: F811
    """It was "Payment Confirmed!", the title that a customer reads when they have paid, and its code had two names."""
    paid = {"booster_discord_id": "111", "amount": 86666, "payment_code": CODE, "order_numbers": [NUMBER]}
    await start_payout()
    await ask(webhook_handlers.handle_payment_confirmed, **paid)
    await ask(webhook_handlers.handle_payment_stale, **paid, admin_discord_id="222", hours_stale=30)
    await ask(webhook_handlers.handle_payment_flagged, **paid, admin_discord_id="222", reason="Less")
    await ask(webhook_handlers.handle_payout_confirmed_admin, **paid, admin_discord_id="222")
    api.answers["/booster-payments/bot/pending/111"] = pending()
    click = Click(booster_member, guild=fake_guild)
    await OrdersCog.my_payouts.callback(OrdersCog(fake_bot), click)
    click.said += (await press(tickets[0].sent[0], booster_member, tickets[0])).said

    messages = [*booster_member.dms, *customer_member.dms, *click.said, *(m.sent_with for channel in tickets for m in channel.sent)]
    texts = [re.sub(r"\(https://\S+\)", "", str(message["embed"].to_dict())) for message in messages]
    labels = [button.item.label for message in messages for button in getattr(message.get("view"), "children", ())]

    assert len(texts) >= 7 and [text for text in texts if re.search(r"\bpayments?\b", text, re.I)] == []
    assert [text for text in texts if CODE in text and "Payout Code" not in text] == []
    assert "Confirm Payout" in labels
    stale = next(message["embed"] for message in booster_member.dms if "Awaiting" in message["embed"].title)
    assert "[Earnings](https://app.test/booster/earnings)" in embed_fields(stale)["On the Website"]


async def test_my_payouts_promises_what_it_shows(api, fake_bot, booster_member, fake_guild):  # noqa: F811
    """It said that it had the confirmed ones too. The totals are in the other command, and it says so."""
    api.answers["/booster-payments/bot/pending/111"] = pending()
    click = Click(booster_member, guild=fake_guild)

    await OrdersCog.my_payouts.callback(OrdersCog(fake_bot), click)

    assert OrdersCog.my_payouts.description == "View the payouts that wait for you to confirm them"
    assert "`/booster earnings`" in click.said[0]["embed"].description


# ------------------------------------------------------------------------------- whoever is approved, or asks to be one

EARNS = {
    "total_orders": 0, "completed_orders": 0, "commissions": {"not_done": 0, "waiting": 0, "paid": 0}, "current_tier": "Bronze",
    "current_rate_display": "17.5%",
    "next_tier": {"name": "Silver", "rate_display": "21%", "how_to_reach": "9 completed orders in 30 days", "what_counts": "Orders of 10,000g or more count"},
}


@pytest.fixture
def approved(fake_bot, fake_guild, customer_member, monkeypatch, request, saved, staff_channel, answer):  # noqa: F811
    """Somebody is approved in Discord, and then on the web. What they are told each time, and the roles they got."""
    given = []

    async def add_roles(*roles, reason):
        given.extend(role.name for role in roles)

    customer_member.add_roles = add_roles
    fake_guild.roles[70] = FakeRole(70, "Advertiser")
    for name, value in (("ADVERTISER_ROLE_ID", 70), ("BOT_API_KEY", "test-key")):
        monkeypatch.setattr(Config, name, value)
    monkeypatch.setattr(webhook_handlers, "_bot", fake_bot)

    async def run_both(advertiser: bool, figures) -> list[dict]:
        fake_bot.shared_api.responses |= {
            "get_advertiser_earnings": figures and EARNS, "get_booster_rate": "61%" if figures else "",
        }
        await request.getfixturevalue("an_advertiser_from_discord" if advertiser else "from_discord")()
        await answer(staff_channel.sent[-1], 0)
        handler = webhook_handlers.handle_advertiser_application_result if advertiser else webhook_handlers.handle_application_result
        assert await ask(handler, discord_id="222", approved=True) == (200, {"success": True, "delivered": True})
        assert given == ["Advertiser" if advertiser else "Booster"] * 2
        return [dm["embed"].to_dict() for dm in customer_member.dms]
    return run_both


@pytest.mark.parametrize("figures", [True, False], ids=["with figures", "the API does not say them"])
async def test_an_advertiser_gets_one_welcome_wherever_they_were_approved(approved, figures):
    """From the web it named a command that does not exist, and promised gold for every order of whoever they bring. They are
    paid for the orders that they book."""
    in_discord, on_the_web = await approved(True, figures)

    assert in_discord == on_the_web
    text = str(on_the_web)
    assert "`/book-order`" in text and "`/ad-earnings`" in text and "/advertiser earnings" not in text
    assert "that you book" in text and "refer" not in text
    assert ("17.5%" in text and "Silver (21%): 9 completed orders in 30 days. Orders of 10,000g or more count for your tier, and a smaller one pays you "
            "the same rate" in text) is figures
    assert "https://app.test/advertiser/orders" in text


@pytest.mark.parametrize("figures", [True, False], ids=["with figures", "the API does not say them"])
async def test_a_booster_gets_one_welcome_wherever_they_were_approved(approved, figures):
    in_discord, on_the_web = await approved(False, figures)

    assert in_discord == on_the_web
    assert ("61% of the price" in str(on_the_web)) is figures and "None" not in str(on_the_web)
    assert "`/booster earnings`" in str(on_the_web) and "https://app.test/booster/queue" in str(on_the_web)


@pytest.mark.parametrize("advertiser", [True, False], ids=["advertiser", "booster"])
async def test_the_welcomes_name_only_commands_that_exist(approved, advertiser):
    named = set(re.findall(r"`/([a-z\- ]+?)`", str((await approved(advertiser, True))[-1])))

    assert named and named <= every_command().keys()


@pytest.mark.parametrize("config, says", [
    ({"booster_earnings_rate": 0.57}, "57% of the price of every order"), ({}, "A part of the price of every order"),
], ids=["with the rate", "an older API"])
async def test_the_recruiting_message_has_the_rate_and_the_links_of_now(config, says, fake_bot, backend, interact, monkeypatch):  # noqa: F811
    monkeypatch.setattr(Config, "DISCORD_INVITE_URL", "https://discord.gg/test")
    backend.answers["/config"] = (200, config)
    texts = {}
    for target in ("booster", "advertiser", "customer"):
        event = interact()
        await UtilitiesCog.recruit.callback(SimpleNamespace(api=fake_bot.shared_api), event, SimpleNamespace(value=target))
        texts[target], = event.said

    assert says in texts["booster"] and "65%" not in texts["booster"]
    for target, page in (("booster", "/join-team?as=booster"), ("advertiser", "/join-team?as=advertiser"), ("customer", "/services")):
        assert f"https://app.test{page}\n" in texts[target] and "Discord: https://discord.gg/test" in texts[target]


# ---------------------------------------------------------------------------------------- what is sold, and where


@pytest.fixture
def open_catalogue(fake_bot, backend, interact):  # noqa: F811
    """/services, until its menu of categories."""
    async def run_it(categories=(200, CATEGORIES), games=1):
        backend.answers["/games"] = (200, [{"id": f"g-{n}", "name": f"Game {n}", "description": ""} for n in range(games)])
        backend.answers["/marketing/bundles"] = (200, {"bundles": [{"name": "Pack"}]})
        backend.answers["/services/categories"] = lambda asked: backend.asked.append(asked) or categories
        fake_bot.api_client = SimpleNamespace(session=fake_bot.shared_api._session)
        event, edited = interact(data={"values": ["g-1"]}), []

        async def edit(**kwargs):
            edited.append(kwargs)

        async def defer(**kwargs):
            backend.asked.append("defer")

        event.response.edit_message = event.edit_original_response = edit
        event.response.defer = defer
        await ServicesCog.services.callback(ServicesCog(fake_bot), event)
        shown = event.said[-1]
        if games > 1:
            await shown["view"].children[0].callback(event)
            shown = edited.pop()
        return shown, event, edited
    return run_it


@pytest.mark.parametrize("games", [0, 1, 2])
async def test_the_catalogue_has_the_categories_of_the_web(open_catalogue, backend, games):  # noqa: F811
    """Achievements were not there, and Mythic+ had another name here and another one in /order."""
    shown, event, edited = await open_catalogue(games=games)
    menu = shown["view"].children[0]

    assert [(option.label, option.value, str(option.emoji)) for option in menu.options] == [
        ("Mythic+", "MYTHIC_PLUS", "🔑"), ("Raids", "RAID", "⚔️"),  # Achievements has nothing now
        ("Bundles", "BUNDLES", "📦"),
    ]
    assert [{}, {"game_id": "g-0"}, {"game_id": "g-1"}][games] in backend.asked
    event.data = {"values": ["RAID"]}
    await menu.callback(event)
    assert edited[-1]["embed"].title == "⚔️ Raids"


@pytest.mark.parametrize("games", [1, 2])
async def test_a_catalogue_that_cannot_be_read_says_so(open_catalogue, backend, games):  # noqa: F811
    shown, *_ = await open_catalogue(categories=(500, {}), games=games)

    said = "The server does not answer. Try again, or use the website."
    assert shown == (said if games == 1 else {"content": said, "embed": None, "view": None})
    # Discord waits three seconds for the first answer, and the API can take more
    assert [one for one in backend.asked if isinstance(one, str) or one == {"game_id": f"g-{games - 1}"}] == [
        *["defer"] * games, {"game_id": f"g-{games - 1}"},
    ]


@pytest.fixture
def ordered_from(open_form, backend, interact, fake_bot):  # noqa: F811
    """Each form where a customer says where they play, filled. Tells what the API is asked for."""
    async def order(how: str, place: str) -> dict:
        backend.answers["/bot/orders"] = (200, {"order_number": NUMBER, "total_gold": 100000})
        texts = {**THRALL, "place": place}
        if how == "custom":
            form = CustomOrderModal(OrdersCog(fake_bot))
            texts |= {"service_description": "A raid", "additional_info": ""}
        else:
            form = await open_form(OrdersCog.schedule_boost if how == "schedule" else OrdersCog.create_order)
            texts |= {"schedule_time": "2090-01-01 20:00"} if how == "schedule" else {}
        await send_form(form, interact(), **texts)
        return asked_for(backend)
    return order


@pytest.mark.parametrize("how", ["order", "schedule", "custom"])
@pytest.mark.parametrize("place", ["eu:alliance", "us:horde"])
async def test_a_customer_of_the_alliance_is_not_saved_as_horde(how, place, ordered_from, tickets_opened):  # noqa: F811
    """Nobody asked for the faction, and the booster got ready for the wrong side."""
    order = await ordered_from(how, place)

    assert (order["region"], order["faction"]) == tuple(place.split(":"))


@pytest.mark.parametrize("form", [CustomOrderModal, OrderModalWithService])
async def test_the_form_asks_for_the_region_and_the_faction_in_one_list(form, fake_bot):
    """/schedule has its five boxes, the most that Discord takes. Nothing is chosen before: a default would be the old fault."""
    more = (listed_service(),) if form is OrderModalWithService else ()
    built = form(SimpleNamespace(api=None, schedule_max_days=60), *more, **({"scheduled": True} if more else {}))
    sent = built.to_dict()["components"]
    place = next(part["component"] for part in sent if part["type"] == discord.ComponentType.label.value)

    assert len(sent) == 5 and place["required"] is True
    assert [option["label"] for option in place["options"]] == [
        f"{region} {faction}" for region in ("EU", "US", "KR", "TW") for faction in ("Alliance", "Horde")
    ]
    assert not any(option.get("default") for option in place["options"])


# --------------------------------------------------------------------------------------------------- the admins

COUNTS = {"pending": 700, "confirmed": 20, "rolling": 4, "in_progress": 30, "completed": 1000, "cancelled": 246}
STATS = {"counts": COUNTS, "completed_gold": 9_000_000, "gold_received": 9_500_000, "platform_earnings": 1_800_000, "completion_rate": 80.3}


@pytest.mark.parametrize("command", [AdminCog.view_stats, AdminCog.view_summary, UtilitiesCog.manual_report], ids=lambda one: one.name)
async def test_the_figures_have_every_status_and_every_order(command, run, admin_api):  # noqa: F811
    """They were counted from the last 500 orders, without the ones that roll. And the value of the orders was called what was
    earned, next to a page where that is what is left after paying."""
    admin_api.answers["get", "/bot/stats/orders"] = (200, STATS)
    admin_api.answers["get", "/bot/stats/boosters"] = (200, {"boosters": []})

    (shown,), _ = await run(command)

    fields = embed_fields(shown)
    assert "week" not in command.description.lower() and fields["Total Orders"] == "2,000"
    assert {name: fields[name] for name in fields if name in {look.name for look in looks.ORDER.values()}} == {
        look.name: f"{look.icon} {COUNTS[status]:,}" for status, look in looks.ORDER.items()
    }
    assert fields["Value of Completed Orders"] == "9,000,000g"
    # The whole channel reads /report
    assert (fields.get("Gold Received"), fields.get("Platform Earnings")) == (
        (None, None) if command is UtilitiesCog.manual_report else ("9,500,000g", "1,800,000g")
    )
    if command is AdminCog.view_summary:
        assert fields["Completion Rate"] == "80.3%"  # the one of Revenue & Trends, and not one that is worked out here
        assert re.fullmatch(r"All time, as of <t:\d+:f>", shown.description)  # that page has a period, and this has not
    assert [one.path for one in admin_api.asked if one.path == "/bot/orders"] == []


async def test_the_list_of_the_orders_can_be_of_the_ones_that_roll(run, admin_api, make_order):  # noqa: F811
    admin_api.answers["get", "/bot/orders"] = (200, {"orders": [make_order(status="rolling", customer_name="Leo")], "total": 1})

    (shown,), _ = await run(AdminCog.view_orders, "rolling")

    assert (shown.title, shown.fields[0].name) == ("Orders (Rolling)", f"🎲 {NUMBER}")
    choices = AdminCog.view_orders._params["status"].choices
    assert [(choice.name, choice.value) for choice in choices] == [(look.name, status) for status, look in looks.ORDER.items()]


async def test_the_board_of_the_orders_counts_all_of_them(fake_bot, backend, orders_channel, make_order, monkeypatch):  # noqa: F811
    """It was made from the last 100 orders of any status, and the ones that roll were in no list."""
    monkeypatch.setattr(Config, "ORDER_STATUS_CHANNEL_ID", orders_channel.id)
    kept = {
        "pending": ([make_order(order_number=f"WOW-{n:04}", status="pending") for n in range(5)], 1200),
        "rolling": ([make_order()], 1), "completed": ([make_order(status="completed")] * 5, 90),
    }

    def listed(_):
        orders, total = kept.get(backend.params[-1]["status"], ([], 0))
        return 200, {"orders": orders, "total": total}

    backend.answers["/bot/orders"] = listed
    cog = UtilitiesCog(fake_bot)

    await cog.update_order_status_channel.coro(cog)

    fields = embed_fields(orders_channel.sent[-1].embed)
    assert list(fields) == [
        "⏳ Pending (1,200)", "✅ Confirmed (0)", "🎲 Rolling (1)", "🎮 In Progress (0)", "🏆 Recently Completed",
    ]
    assert fields["⏳ Pending (1,200)"].endswith("*...and 1,195 more*") and NUMBER in fields["🎲 Rolling (1)"]
    assert fields["✅ Confirmed (0)"] == "*None*" and "more" not in fields["🏆 Recently Completed"]
    # Twice a minute: only what it shows, and not every order of each status
    assert [asked["limit"] for asked in backend.params] == [5] * 5


async def test_no_message_shows_a_word_of_the_program(api, fake_guild, run, admin_api, monkeypatch):  # noqa: F811
    monkeypatch.setattr(Config, "SLA_ALERT_CHANNEL_ID", 60)
    alerts = fake_guild.add_channel(FakeChannel(60, "alerts"))
    await ask(webhook_handlers.handle_stuck_order, order_number=NUMBER, status="in_progress", hours_stuck=30, service_name="M+", reason="Its stage has not changed")
    await ask(webhook_handlers.handle_recovery_scan, flagged_count=3, breakdown={"in_progress": 2, "rolling": 1}, message="3 orders have not moved")

    stuck, scan = [message.embed for message in alerts.sent]
    assert "**In Progress** for too long. Its stage has not changed." in stuck.description
    assert embed_fields(scan) == {"In Progress": "2", "Rolling": "1", "On the Website": "[All Orders](https://app.test/admin/orders)"}


async def test_the_applications_say_what_somebody_does_with_its_name(run, admin_api):  # noqa: F811
    admin_api.answers["get", "/bot/applications"] = (200, {"boosters": {"total": 1, "applications": [{
        "discord_username": "Leo", "status": "pending", "specialties": ["mythic_plus", "pvp"], "character_name": "Thrall",
        "character_realm": "Draenor", "region": "EU", "hours_per_week": 10, "created_at": "2026-12-30T10:00:00",
    }]}, "advertisers": {"total": 0, "applications": []}})

    (shown,), _ = await run(ApplicationsCog.view_applications, "pending")

    assert shown.title == "Applications (Pending)"
    names = [SPECIALTIES[one][0] for one in ("mythic_plus", "pvp")]
    assert shown.fields[0].value.endswith("Specialties: " + ", ".join(names))
