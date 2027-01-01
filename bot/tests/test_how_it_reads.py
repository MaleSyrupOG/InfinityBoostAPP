"""What Discord says is said once, in plain words, with where to go and with what whoever reads it needs.

Covers:
- A booster reads the side of the character, the notes, when it was asked for and that the gold is for each one, before they accept
- Whoever has just ordered reads how to pay, and not to wait
- No text promises what there is not: the categories are the ones that sell something now, and a warning says what to do
- The place of somebody in a team, the stage of an order and the code of a payment have one name
- A server that does not answer is said in one way, with what was not saved
- The lists say how each order goes, with the names of the pages
- A payout is confirmed with one name, and an advertiser is sent to their page
- A new price is one message, and what asks for something has the link of its page, with its name
"""
import importlib
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock

import aiohttp
import discord
import pytest
from discord import app_commands

import webhook_handlers
from cogs import orders
from cogs.admin import AdminCog
from cogs.advertiser import Advertiser
from cogs.applications import ApplicationsCog
from cogs.base import BaseCog
from cogs.characters import CharactersCog
from cogs.macro_export import MacroExportCog
from cogs.orders import OrdersCog, order_made
from cogs.payments import PaymentsCog
from cogs.raids import RaidsCog
from cogs.recruitment import RecruitmentCog, _build_invite_embed
from cogs.services import BUNDLES, ServiceCategoryView, ServicesCog
from cogs.tickets import BoosterCog, CannedResponsesView, StaleOrderRollView, TicketControlView, build_pending_dm_embed
from cogs.utilities import UtilitiesCog
from config import Config
from error_handler import setup_error_handler
from roll_embed import build_roll_embed, empty_roll_state, offered_in
from talk import NO_ANSWER
from tests.fakes import CATEGORIES, FakeChannel, FakeMember, embed_fields, fill, iso_in, not_found
from tests.test_commands_doc import every_command, helped  # noqa: F401
from tests.test_admin_commands import api as admin_api, boss, run  # noqa: F401  fixtures
from tests.test_notices import alerts, ask, stage, tell_admins, work  # noqa: F401
from tests.test_schedule import THRALL, backend, interact, open_form  # noqa: F401
from tests.test_team_invitations import LEAD, invited, place
from tests.test_team_money import CODE, DOWN, NUMBER, Click, api, pending, press, start_payout, tickets  # noqa: F401

NOON = "2099-12-28T12:00:00"
ASKED = {"faction": "alliance", "notes": "After the first boss, please", "scheduled_for": NOON}
NEEDS = {"Region": "EU Alliance", "Notes": "After the first boss, please"}
SERVER = "The server does not answer"


@pytest.fixture(autouse=True)
def no_loops(monkeypatch):
    monkeypatch.setattr(discord.ext.tasks.Loop, "start", lambda self, *args, **kwargs: None)


def links(embed: discord.Embed) -> list[tuple[str, str]]:
    """The links of the field that says where to go."""
    return re.findall(r"\[([^\]]+)\]\((https://app\.test[^)]*)\)", embed_fields(embed).get("On the Website", ""))


# ----------------------------------------------------------------------------------------- before a booster accepts


@pytest.fixture
def told_to_boosters(booster_cog, booster_member, make_order, fake_guild, fake_api, monkeypatch):
    """Every message that describes an order to whoever does it, or can."""
    async def build(**about) -> dict[str, discord.Embed]:
        order, sent = make_order(status="in_progress", booster_discord_id="111", invitation_expires_at=iso_in(1800), **ASKED, **about), {}
        booster_member.dms.clear()
        ticket = fake_guild.add_channel(FakeChannel(70, "order-wow-0001"))
        sent["the roll"] = build_roll_embed(order, empty_roll_state(order))
        sent["who won it"] = build_pending_dm_embed(order)
        await booster_cog._dm_ready(booster_member, order, "It is paid", ticket)
        sent["it starts"] = booster_member.dms[-1]["embed"]
        await booster_cog._announce_leader(order, booster_member, ticket)
        sent["the leader"] = booster_member.dms[-1]["embed"]
        await booster_cog.introduce_order_ticket(fake_guild, ticket, order, booster_member, 222)
        sent["the ticket"] = ticket.sent[0].embed
        sent["the invitation"] = _build_invite_embed({"order_number": NUMBER, "order": {
            **order, "payout_per_booster": order["booster_earnings"], "role_breakdown": None,
        }}, invited())
        return sent
    return build


async def test_a_booster_reads_what_they_need_before_they_accept(told_to_boosters):
    """Only the web said the side of the character, the notes and when it was asked for."""
    for where, embed in (await told_to_boosters()).items():
        fields = embed_fields(embed)
        assert fields["Region"] == "EU Alliance", where
        assert fields["Requested Time"].startswith("<t:"), where
        assert fields.get("Notes") == (None if where == "the roll" else NEEDS["Notes"]), where  # everybody reads that one


@pytest.mark.parametrize("notes, scheduled_for", [(None, None), ("", None)])
def test_what_nobody_wrote_is_not_there(notes, scheduled_for, make_order):
    fields = embed_fields(build_pending_dm_embed(make_order(notes=notes, scheduled_for=scheduled_for, invitation_expires_at=iso_in(60))))

    assert not {"Notes", "Requested Time"} & fields.keys()


@pytest.mark.parametrize("who", ["[Booked by advertiser: Ana [x]]", "[Booked by an admin]"])
@pytest.mark.parametrize("wrote", ["", "After the first boss, please"])
@pytest.mark.parametrize("asked", ["", "Custom Request: A raid\n", "Custom Request: A raid\n\n"], ids=["a service", "a request of the web", "one of Discord"])
def test_who_booked_an_order_is_no_note(asked, wrote, who, make_order):
    """The form of a booking writes it in front of what the customer asked for, also when they asked for nothing."""
    embed = build_pending_dm_embed(make_order(notes=f"{asked}{who}\n{wrote}", invitation_expires_at=iso_in(60)))

    assert "Booked by" not in str(embed.to_dict())
    if asked:
        assert embed.description.endswith("**Request**\nA raid" + (f"\n\n{wrote}" if wrote and asked.endswith("\n\n") else f"\n{wrote}" if wrote else ""))
    else:
        assert embed_fields(embed).get("Notes") == (wrote or None)


def test_the_request_of_a_custom_order_is_not_said_twice(make_order):
    embed = build_pending_dm_embed(make_order(notes="Custom Request: A raid\n\nEvenings", invitation_expires_at=iso_in(60)))

    assert "**Request**\nA raid\n\nEvenings" in embed.description and "Notes" not in embed_fields(embed)


async def test_the_gold_of_a_team_is_for_each_one(told_to_boosters):
    alone, team = await told_to_boosters(), await told_to_boosters(required_boosters=4)

    for sent, says in ((alone, "65,000g"), (team, "65,000g each")):
        assert {where: embed_fields(embed)["Your Payout"] for where, embed in sent.items() if "Your Payout" in embed_fields(embed)} == dict.fromkeys(
            ("the roll", "who won it", "it starts", "the leader", "the invitation"), says)


def test_once_somebody_rolled_the_gold_is_said_once(make_order):
    order = make_order(required_boosters=4, booster_earnings=16250)
    embed = build_roll_embed(order, {**empty_roll_state(order), "roll_ends_at": iso_in(60), "rolls": [
        {"discord_id": "111", "username": "Ana", "role": "tank", "roll_value": 90}]})

    assert embed_fields(embed)["Leader Roll"] == "The winner leads a team of 4 boosters"
    text = str(embed.to_dict())
    assert text.count("16,250g") == 1 and len(re.findall(r"[Hh]ighest roll", text)) == 1 and text.count("to roll") == 1


async def test_a_customer_reads_the_side_of_their_character(fake_bot, make_order):
    fields = embed_fields(OrdersCog(fake_bot).create_order_embed(make_order(**ASKED)))

    assert fields["Region"] == "EU Alliance"


@pytest.mark.parametrize("answers", [True, False], ids=["", "the API does not say how it is"])
@pytest.mark.parametrize("needs_price", [True, False])
async def test_the_payment_ticket_says_it_too(needs_price, answers, fake_bot, fake_api, fake_guild, customer_member, make_order):
    fake_guild.add_channel(FakeChannel(30, "Payments"))
    gold = 0 if needs_price else 5000
    fake_api.responses |= {
        "get_order": make_order(status="pending", needs_price=needs_price, total_gold=gold, gold_paid=0, **ASKED) if answers else None,
        "get_payment": None,
    }

    channel = await OrdersCog(fake_bot).create_payment_ticket(
        fake_guild, NUMBER, customer_member, "[CUSTOM] A raid" if needs_price else "Mythic+ 10", gold, "Thrall", "Draenor", "eu")

    fields = embed_fields(channel.sent[0].embed)
    assert fields["Region"] == ("EU Alliance" if answers else "EU")
    assert fields["Total"] == ("Price TBD" if needs_price else "5,000g") and "Price" not in fields


# --------------------------------------------------------------------------------------------- after ordering


@pytest.mark.parametrize("made, says", [
    ({"total_gold": 80000}, "Pay it in its ticket: it says which character gets the gold and until when."),
    ({"total_gold": 0, "needs_price": True}, "An admin writes its price in its ticket."),
    ({"total_gold": 0}, "The total is 0g: there is no gold to trade now."),
], ids=["to pay", "without a price", "free"])
async def test_the_next_step_is_the_true_one(made, says):
    """It said to wait, and the time to pay ran."""
    told = []

    async def tell(embed):
        told.append(embed_fields(embed)["Next Steps"])
    await order_made(SimpleNamespace(give_payment_ticket=AsyncMock()), None, "Mythic+ 10", {
        "character_name": "Thrall", "character_realm": "Draenor", "region": "eu", "faction": "horde",
    }, {"order_number": NUMBER, **made}, tell)

    assert told[0].startswith(says) and "ait for" not in told[0]


# --------------------------------------------------------------------------------------- what there is, and no more


def test_the_quick_replies_promise_only_what_there_is():
    said = {key: f"{reply['label']} {reply.get('message', '')}" for key, reply in CannedResponsesView.RESPONSES.items()}

    assert [key for key, text in said.items() if re.search(
        r"reviews channel|item level|attunement|\d+ minutes|\d+-\d+ hours|\bETA\b|\bM\+|chosen PvP|closed shortly", text)] == []
    assert "page of your order" in said["completed"] and said["eta"].startswith("Time ")


async def test_the_orders_channel_lists_what_is_sold_now(fake_bot, backend, fake_guild, monkeypatch):  # noqa: F811
    monkeypatch.setattr(Config, "CREATE_ORDER_CHANNEL_ID", 12)
    channel = fake_guild.add_channel(FakeChannel(12, "create-order"))
    fake_bot.guilds = [fake_guild]
    cog = OrdersCog(fake_bot)

    for answer in ((200, CATEGORIES), (500, {})):
        backend.answers["/services/categories"] = answer
        await cog.setup_create_order_embed()

    old, new = channel.sent
    assert old.deleted and embed_fields(old.embed) == {"What We Sell": "🔑 Mythic+\n⚔️ Raids"}  # nothing of Achievements
    assert embed_fields(new.embed) == {} and "Most customers" not in str(new.embed.to_dict())


async def test_the_orders_channel_follows_the_catalogue(fake_bot, backend, fake_guild, monkeypatch):  # noqa: F811
    """In the loop of the raid runs, which works without a channel for them: nobody has to restart the bot."""
    monkeypatch.setattr(Config, "CREATE_ORDER_CHANNEL_ID", 12)
    channel = fake_guild.add_channel(FakeChannel(12, "create-order"))
    fake_bot.guilds = [fake_guild]
    fake_bot.cogs["OrdersCog"] = cog = OrdersCog(fake_bot)
    runs, listed, now = RaidsCog(fake_bot), "/services/categories", [1000]
    monkeypatch.setattr(orders, "time", SimpleNamespace(monotonic=lambda: now[0]))

    async def turns(answer, times=4):
        backend.answers[listed] = answer
        for _ in range(times):
            now[0] += 15
            await runs.follow_runs_task.coro(runs)
        return embed_fields(message.embed).get("What We Sell"), len(message.edits)

    await runs.follow_runs_task.coro(runs)  # the bot has not written it yet
    backend.answers[listed] = (500, {})  # the API starts after the bot
    await cog.setup_create_order_embed()
    message, = channel.sent
    assert await turns((500, {})) == (None, 0)
    assert await turns((200, CATEGORIES)) == ("🔑 Mythic+\n⚔️ Raids", 1)
    before = len(backend.asked)
    assert await turns((200, CATEGORIES), times=8) == ("🔑 Mythic+\n⚔️ Raids", 1)  # the same: there is nothing to write
    assert [path for path, _ in backend.asked[before:]].count(listed) == 2  # one question in a minute, and not in each round
    assert await turns((500, {})) == ("🔑 Mythic+\n⚔️ Raids", 1)
    assert await turns((200, CATEGORIES[1:])) == ("⚔️ Raids", 2)
    assert await turns((200, [])) == (None, 3)
    assert len(channel.sent) == 1 and message.view.children[0].custom_id == "create_order_button"  # and its buttons stay

    edit = message.edit

    async def fails(**kwargs):  # once. The loop goes on, and a minute later it is written
        message.edit = edit
        raise discord.HTTPException(SimpleNamespace(status=503, reason="Service Unavailable"), "out")
    message.edit = fails
    assert await turns((200, CATEGORIES)) == (None, 3)
    assert await turns((200, CATEGORIES)) == ("🔑 Mythic+\n⚔️ Raids", 4)

    async def gone(**kwargs):  # somebody deleted it: it is back when the bot starts, as before, and until then nothing asks for it
        raise not_found()
    message.edit = gone
    await turns((200, CATEGORIES[1:]))
    before = len(backend.asked)
    await turns((200, CATEGORIES[1:]), times=8)
    assert len(channel.sent) == 1 and listed not in [path for path, _ in backend.asked[before:]]


@pytest.mark.parametrize("target", ["booster", "customer"])
async def test_a_message_to_recruit_names_what_is_sold_now(target, fake_bot, backend, interact):  # noqa: F811
    texts = []
    for answer in ((200, CATEGORIES), (500, {})):
        backend.answers["/services/categories"] = answer
        event = interact()
        await UtilitiesCog.recruit.callback(SimpleNamespace(api=fake_bot.shared_api), event, SimpleNamespace(value=target))
        texts.append(event.said[0])

    assert "- Mythic+, Raids\n" in texts[0] and "Achievements" not in texts[0]
    assert not re.search("Mythic|Raids|M\\+|1600", texts[1])


@pytest.mark.parametrize("bundles, offered", [([{"name": "Two keys"}], ["Mythic+", "Raids", "Bundles"]), ([], ["Mythic+", "Raids"])], ids=["with bundles", "without"])
async def test_the_catalogue_opens_no_empty_category(bundles, offered, fake_bot, backend, interact):  # noqa: F811
    backend.answers |= {"/services/categories": (200, CATEGORIES), "/marketing/bundles": (200, {"bundles": bundles})}
    fake_bot.api_client = SimpleNamespace(session=fake_bot.shared_api._session)
    event = interact()

    await ServicesCog.services.callback(ServicesCog(fake_bot), event)

    assert [option.label for option in event.said[-1]["view"].children[0].options] == offered


async def test_a_catalogue_with_nothing_says_what_to_do(fake_bot, backend, interact):  # noqa: F811
    """Discord refuses a menu without options."""
    backend.answers |= {
        "/services/categories": (200, [{**one, "service_count": 0} for one in CATEGORIES]), "/marketing/bundles": (200, {"bundles": []}),
    }
    fake_bot.api_client = SimpleNamespace(session=fake_bot.shared_api._session)
    event = interact()

    await ServicesCog.services.callback(ServicesCog(fake_bot), event)

    assert event.said == ["Nothing is sold here now. Ask for what you need with `/ticket`."]


async def test_a_warning_says_what_it_is_and_what_to_do(api, booster_member):  # noqa: F811
    """It named guidelines that there are not."""
    await ask(
        webhook_handlers.handle_dispute_resolved, order_number=NUMBER, dispute_id="d-1", booster_discord_id="111",
        resolution_type="booster_warning", resolution_notes="You left in the middle of the run",
    )

    embed = booster_member.dms[0]["embed"]
    assert embed.title == "⚠️ You Have a Warning"
    assert embed.description == (
        f"It comes from the dispute about order **{NUMBER}**.\n\nYou left in the middle of the run\n\n"
        "If you do not agree, tell us with `/ticket`."
    )
    assert not embed.fields and "guidelines" not in str(embed.to_dict())


async def test_a_dispute_names_its_category_as_the_web(fake_guild, api, monkeypatch):  # noqa: F811
    await ask(
        webhook_handlers.handle_dispute_created, dispute_id="d-1", customer_name="Carla", order_number=NUMBER, category="account_issue",
        subject="Late", description="Nobody came",
    )

    assert embed_fields(fake_guild.created[0]["channel"].sent[0].embed)["Category"] == "Account Issue"


# ------------------------------------------------------------------------------ a stage, a place, a code, an admin


async def test_a_new_stage_has_one_name(work, fake_api, api, tickets, customer_member):  # noqa: F811
    await stage(step_name="Final Stage", step_description="Almost done", step_order=4)

    in_the_ticket, private = tickets[0].sent[0].embed, customer_member.dms[0]["embed"]
    assert in_the_ticket.title == private.title == "🏁 New Stage: Final Stage"
    assert embed_fields(in_the_ticket) == {"Order": NUMBER}
    assert private.description == f"Order **{NUMBER}**\nAlmost done"
    assert links(private) == [("The page of the order", f"https://app.test/lookup?order={NUMBER}")] and private.footer.text is None

    fake_api.responses["move_stage"] = {"success": True}
    _, said = await work(BoosterCog.update_track, SimpleNamespace(value="final_stage"))
    assert said == [f"✅ Order **{NUMBER}** is at a new stage: **🏁 Final Stage**."]
    assert BoosterCog.update_track.description == "Say which stage your order is at"


def test_a_team_has_places(fake_bot):
    team = {
        "order_number": NUMBER, "status": "confirmed", "assembly_status": "assembling", "assembly_timeout_at": None, "required_boosters": 4,
        "filled_slots": 2, "free_roles": {}, "boosters": [place(LEAD, "111", "lead", "active")],
    }

    assert RecruitmentCog(fake_bot).build_group_embed(team).footer.text == "2 of 4 places taken"
    ready = RecruitmentCog(fake_bot).build_group_embed({**team, "assembly_status": "ready", "filled_slots": 4})
    assert ready.footer.text == "4 of 4 places taken. Leader: use /start to begin"


@pytest.mark.parametrize("button, what", [("add_user", "add somebody to a ticket"), ("canned_responses", "use the quick replies")])
async def test_a_button_says_which_role_it_needs(button, what, fake_bot, fake_guild):
    event = SimpleNamespace(user=FakeMember(9, "Somebody"), guild=fake_guild, channel=FakeChannel(77), response=AsyncMock())

    await getattr(TicketControlView(SimpleNamespace(bot=fake_bot)), button).callback(event)

    event.response.send_message.assert_awaited_once_with(f"You need the Booster role to {what}.", ephemeral=True)


# ---------------------------------------------------------------------------------------- when the server fails

STAGE = SimpleNamespace(value="preparing")
# Each one starts with the order that it is about
OF_AN_ORDER = {
    "my-status": (OrdersCog.check_status, (NUMBER,)), "booster track": (BoosterCog.update_track, (NUMBER, STAGE)),
    "booster progress": (BoosterCog.post_progress, (NUMBER, "Second boss down")), "admin assign": (AdminCog.assign_booster, (NUMBER, FakeMember(111, "Ana"))),
    "admin cancel": (AdminCog.cancel_order, (NUMBER,)), "admin complete": (AdminCog.complete_order, (NUMBER,)),
    "admin setprice": (AdminCog.set_price, (NUMBER, 5000)), "admin payout": (AdminCog.record_payout, (NUMBER, 5000, "Alt", "Draenor")),
}
READS = {
    **OF_AN_ORDER, "profile": (OrdersCog.view_profile, ()), "referral": (OrdersCog.get_referral_code, ()), "my-payouts": (OrdersCog.my_payouts, ()),
    "confirm-payout": (PaymentsCog.confirm_payout, (CODE,)), "earnings": (BoosterCog.view_earnings, ()), "available": (BoosterCog.toggle_available, ()),
    "hand-over": (Advertiser.hand_over, ()), "admin orders": (AdminCog.view_orders, ()), "applications": (ApplicationsCog.view_applications, ()),
    "my-character": (CharactersCog.my_character, ()), "services": (ServicesCog.services, ()), "report": (UtilitiesCog.manual_report, ()),
    "announce-prices": (MacroExportCog.announce_prices, ()),
}


@pytest.fixture
def use(fake_bot, fake_guild, monkeypatch):
    """Use a command with every role, and tell what whoever used it reads."""
    monkeypatch.setattr(Config, "ADVERTISER_ROLE_ID", 70)

    async def run_it(command, *args):
        click = Click(FakeMember(9, "Somebody", role_ids=(40, 50, 70)), FakeChannel(77), fake_guild)
        click.delete_original_response = click._nothing
        cog = getattr(importlib.import_module(command.callback.__module__), command.callback.__qualname__.partition(".")[0])(fake_bot)
        await command.callback(cog, click, *args)
        (said,) = click.said
        return said["content"]
    return run_it


@pytest.fixture
def down(use, fake_bot):
    """The same, and the API does not answer."""
    async def nothing(*args, **kwargs):
        return None

    class Silent:
        def __getattr__(self, name):
            return nothing

    def refuse(*args, **kwargs):
        raise aiohttp.ClientConnectionError("no route")

    fake_bot.shared_api = fake_bot.applications_api = Silent()
    fake_bot.api_client = SimpleNamespace(session=SimpleNamespace(get=refuse, post=refuse))
    return use


@pytest.mark.parametrize("name", READS)
async def test_a_server_that_does_not_answer_is_said_in_one_way(name, down):
    command, args = READS[name]

    assert await down(command, *args) == NO_ANSWER == "The server does not answer. Try again, or use the website."


@pytest.mark.parametrize("name", OF_AN_ORDER)
async def test_an_order_that_is_not_there_is_not_a_server_that_fails(name, use, fake_api):
    fake_api.responses["read_order"] = {"error": "Order not found"}
    command, args = OF_AN_ORDER[name]

    assert await use(command, *args) == "Order not found"


async def test_the_bundles_say_it_too(down, fake_bot):
    menu = await ServicesCog(fake_bot).category_menu(None)
    assert menu == NO_ANSWER

    view, shown = ServiceCategoryView(ServicesCog(fake_bot), [BUNDLES]), []

    async def edit(**message):
        shown.append(message["embed"].description)
    await view.category_select(SimpleNamespace(
        response=AsyncMock(), data={"values": [BUNDLES["slug"]]}, edit_original_response=edit,
    ))
    assert shown == [NO_ANSWER]


async def test_it_says_what_was_not_saved(down):
    assert await down(OrdersCog.apply_referral_code, "ANA-1") == f"The code was not used. {NO_ANSWER}"


ITS_PAGE = f"[the page of the order](https://app.test/lookup?order={NUMBER})"
LOST = {
    "booster track": ("move_stage", f"the stage of order **{NUMBER}** may be saved already. See {ITS_PAGE}"),
    "booster progress": ("post_progress", f"your progress update of order **{NUMBER}** may be posted already. See {ITS_PAGE}"),
    "booster complete": ("complete_order", f"order **{NUMBER}** may be completed already. See `/booster my-orders`"),
    "admin assign": ("assign_booster", f"order **{NUMBER}** may have its booster already. See `/admin orders`"),
    "admin cancel": ("change_order", f"order **{NUMBER}** may be cancelled already. See `/admin orders`"),
    "admin complete": ("change_order", f"order **{NUMBER}** may be completed already. See `/admin orders`"),
    "admin setprice": ("change_order", f"the price of order **{NUMBER}** may be saved already. See `/admin orders`"),
}


@pytest.mark.parametrize("name", LOST)
async def test_what_may_be_done_already_is_not_said_to_have_failed(name, use, fake_api, make_order):
    """Only the answer was lost: whoever posted a progress update again told the customer twice."""
    asks, says = LOST[name]
    fake_api.responses |= {"get_order": make_order(status="pending" if name == "admin setprice" else "in_progress"), asks: None}
    command, args = {**OF_AN_ORDER, "booster complete": (BoosterCog.complete_order, (NUMBER,))}[name]

    assert await use(command, *args) == f"{SERVER}, so {says} before you try again."
    assert len(fake_api.called(asks)) == 1


async def test_an_order_whose_answer_did_not_arrive_can_exist(open_form, backend, interact, monkeypatch):  # noqa: F811
    """It said that it had failed, and whoever tried again could have two."""
    form = await open_form(OrdersCog.create_order)
    backend.answers["/bot/orders"] = DOWN
    fill(form, **THRALL)
    event = interact()

    await form.on_submit(event)

    assert event.said == [f"{SERVER}, so your order may be made already. Look in `/my-orders` before you order it again."]


@pytest.mark.parametrize("cooldown", ["its cog", "the tree"])
async def test_who_goes_too_fast_reads_one_text(cooldown, fake_bot):
    said, handlers = [], []

    async def send(text, ephemeral):
        said.append((text, ephemeral))
    event = SimpleNamespace(response=SimpleNamespace(is_done=lambda: False, send_message=send))
    late = app_commands.CommandOnCooldown(app_commands.Cooldown(1, 30.0), 12.2)
    fake_bot.tree = SimpleNamespace(error=handlers.append)
    setup_error_handler(fake_bot)

    await (BaseCog().cog_app_command_error(event, late) if cooldown == "its cog" else handlers[0](event, late))

    assert said == [("Please wait 13 seconds before you use this command again.", True)]


# ------------------------------------------------------------------------------------------------ the lists


async def test_an_advertiser_reads_how_each_order_goes(fake_bot, fake_api, fake_guild, monkeypatch):
    monkeypatch.setattr(Config, "ADVERTISER_ROLE_ID", 70)
    order = {
        "service_name": "Mythic+ 10", "total_gold": 100000, "advertiser_cut": 15000, "commission_rate_display": "15%", "commission_state": "not_done",
        "commission_paid": 0, "hand_over": None,
    }
    fake_api.responses["get_advertiser_orders"] = [
        {**order, "order_number": "WOW-0001", "status": "pending"}, {**order, "order_number": "WOW-0002", "status": "rolling"},
        {**order, "order_number": "WOW-0003", "status": "pending", "total_gold": 0, "needs_price": True},
    ]
    click = Click(FakeMember(9, "Adam", role_ids=(70,)), guild=fake_guild)

    await Advertiser.my_ad_orders.callback(Advertiser(fake_bot), click)

    embed = click.said[0]["embed"]
    assert embed.title == "My Orders" and links(embed) == [("My Orders", "https://app.test/advertiser/orders")]
    assert [(field.name, field.value.splitlines()[1]) for field in embed.fields[:3]] == [
        ("⏳ WOW-0001", "Status: Pending Payment"), ("🎲 WOW-0002", "Status: Finding Booster"), ("⏳ WOW-0003", "Status: Pending")]
    assert [field.value.splitlines()[2].partition(" | ")[0] for field in embed.fields[:3]] == ["Total: 100,000g", "Total: 100,000g", "Total: Price TBD"]


async def test_a_booster_reads_how_far_their_team_is(booster_cog, fake_api, fake_guild, booster_member, make_order):
    team = {"required_boosters": 4, "pending_acceptance": False}
    fake_api.responses["get_booster_orders"] = [
        make_order(order_number="WOW-0001", status="confirmed", assembly_status="assembling", **team),
        make_order(order_number="WOW-0002", status="confirmed", assembly_status="ready", **team),
        make_order(order_number="WOW-0003", status="in_progress", assembly_status="in_progress", **team),
        make_order(order_number="WOW-0004", status="confirmed", assembly_status=None),
    ]
    click = Click(booster_member, guild=fake_guild)

    await BoosterCog.my_assigned_orders.callback(booster_cog, click)

    assert [(field.name.split()[0], field.value.splitlines()[-1]) for field in click.said[0]["embed"].fields] == [
        ("👥", "Status: Assembling"), ("👥", "Status: Ready"), ("🎮", "Status: In Progress"), ("✅", "Status: Confirmed")]
    assert "Your Payout: 65,000g each" in click.said[0]["embed"].fields[0].value


async def test_an_admin_reads_who_does_each_order(run, admin_api, make_order):  # noqa: F811
    admin_api.answers["get", "/bot/orders"] = (200, {"orders": [
        make_order(status="in_progress", customer_name="Leo", booster_names=["Ana", "Bea"]), make_order(status="pending", customer_name="Eva", booster_names=[]),
    ], "total": 2})

    (embed,), _ = await run(AdminCog.view_orders)

    first, second = [field.value.splitlines() for field in embed.fields[:2]]
    assert (first[-2:], second[-2:]) == (["Booster: Ana, Bea", "Status: In Progress"], ["Booster: Unassigned", "Status: Pending"])


async def test_the_lists_have_the_names_of_their_pages(fake_bot, fake_api, fake_guild, booster_cog, booster_member, make_order):
    fake_api.responses |= {"list_orders": [make_order(status="pending")], "get_booster_info": {
        "completed_orders": 0, "in_progress_orders": 0, "pending_earnings": 0, "on_its_way": 0, "confirmed_earnings": 0, "lifetime_earnings": 0,
        "recent_entries": [],
    }}
    titles = []
    for cog, command in ((OrdersCog(fake_bot), OrdersCog.my_orders), (booster_cog, BoosterCog.view_earnings)):
        click = Click(booster_member, guild=fake_guild)
        await command.callback(cog, click)
        titles.append((click.said[0]["embed"].title, click.said[0]["embed"].description))

    assert titles == [("My Orders", None), ("Earnings", None)]


EMPTY = {
    "my-orders": (OrdersCog.my_orders, "Use `/order` to create one."), "my-status": (OrdersCog.check_status, "Use `/order` to create one."),
    "my-payouts": (OrdersCog.my_payouts, "`/booster earnings`"), "booster my-orders": (BoosterCog.my_assigned_orders, "[Available Orders](https://app.test/booster/queue)"),
    "my-ad-orders": (Advertiser.my_ad_orders, "Use `/book-order` to create one."),
}


@pytest.mark.parametrize("name", EMPTY)
async def test_an_empty_answer_says_what_to_do(name, fake_bot, fake_api, fake_guild, monkeypatch):
    monkeypatch.setattr(Config, "ADVERTISER_ROLE_ID", 70)
    fake_api.responses |= {"get_booster_orders": [], "get_pending_payments": [], "get_advertiser_orders": []}
    command, what_now = EMPTY[name]
    click = Click(FakeMember(9, "Somebody", role_ids=(50, 70)), guild=fake_guild)
    cog = {"OrdersCog": OrdersCog, "BoosterCog": BoosterCog, "Advertiser": Advertiser}[command.callback.__qualname__.partition(".")[0]](fake_bot)

    await command.callback(cog, click)

    (said,) = click.said
    assert what_now in said["content"] and "embed" not in said and said["content"].count(".") <= 4


# -------------------------------------------------------------------------------------------- a payout


async def test_a_payout_is_confirmed_with_one_name(api, tickets, booster_member):  # noqa: F811
    await start_payout()
    api.answers["/booster-payments/bot/pending/111"] = pending()

    (written,), private = tickets[1].sent, booster_member.dms[0]
    assert [button.item.label for button in written.view.children] == ["Show My Payout"]
    shown, = (await press(written, booster_member, tickets[1])).said
    assert [button.item.label for button in shown["view"].children] == ["Confirm Payout", "Amount Is Wrong"]
    assert "**Confirm Payout**" in shown["embed"].description and "Confirm Payout" in embed_fields(private["embed"])
    assert links(private["embed"]) == [("Earnings", "https://app.test/booster/earnings")]


@pytest.mark.parametrize("answer, title, says", [
    ({"success": True, "amount": 30000, "orders_updated": 3}, "✅ Payout Confirmed", "You confirmed 30,000g, of 3 orders."),
    ({"success": True, "amount": 30000, "orders_updated": 1}, "✅ Payout Confirmed", "You confirmed 30,000g, of 1 order."),
    ({"success": False, "error": "No payout has this code"}, "Confirm Payout", "No payout has this code"),
    ({"success": False, "error": "An advertiser confirms theirs in Payouts, on the website", "url": "/advertiser/earnings"},
     "Confirm Payout", "An advertiser confirms theirs in Payouts, on the website"),
], ids=["three orders", "one", "refused", "of an advertiser"])
async def test_the_command_says_what_it_did(answer, title, says, fake_bot, fake_api, fake_guild, booster_member):
    fake_api.responses["confirm_booster_payment"] = answer
    click = Click(booster_member, guild=fake_guild)

    await PaymentsCog.confirm_payout.callback(PaymentsCog(fake_bot), click, CODE)

    embed = click.said[0]["embed"]
    assert (embed.title, embed.description) == (title, says)
    assert links(embed) == ([("Payouts", "https://app.test/advertiser/earnings")] if "url" in answer else [])


# ---------------------------------------------------------------------------------- once, and with where to go


async def test_a_new_price_is_one_message(run, admin_api, make_order):  # noqa: F811
    admin_api.answers |= {
        "/bot/orders/WOW-0001": (200, make_order(status="pending", total_gold=0, gold_paid=0, needs_price=True, discord_channel_id="77")),
        ("patch", "/bot/orders/WOW-0001"): (200, {"success": True}),
        ("get", "/bot/orders/WOW-0001/payment"): (200, {"order_number": NUMBER, "left": 30000, "pay_to": None, "code": "PAY-1", "waits": True}),
    }

    (answer,), in_the_ticket = await run(AdminCog.set_price, NUMBER, 30000)

    assert answer.description == f"The price of order **{NUMBER}** is **30,000g** now."  # and not that it has another one: it had none
    assert embed_fields(answer) == {"Service": "Mythic+ 10", "Previous Price": "Price TBD"}
    (message,) = in_the_ticket
    assert message.content == "<@222>" and message.embed.title == "💰 Price Set"
    assert message.embed.description == f"The price of order **{NUMBER}** is **30,000g** now."
    assert "proceed" not in str(message.embed.to_dict())


async def test_the_ticket_of_a_team_says_each_thing_once(booster_cog, booster_member, make_order, fake_guild, fake_bot, fake_api):
    fake_bot.cogs["RecruitmentCog"] = SimpleNamespace(update_group_embed=AsyncMock())
    order = make_order(status="confirmed", required_boosters=4, booster_discord_id="111")
    ticket = fake_guild.add_channel(FakeChannel(70, "order-wow-0001"))

    await booster_cog._open_lead_ticket(fake_guild, order, booster_member, "tank")

    text = "\n".join(f"{message.content} {message.embed.to_dict() if message.embed else ''}" for message in ticket.sent)
    assert "1/4" not in text and [text.count(f"/{command}") for command in ("invite", "remove", "start")] == [2, 1, 1]
    assert len(ticket.sent) == 2 and "slots" not in text


async def test_a_completed_order_is_said_and_thanked_once(api, customer_member):  # noqa: F811
    await ask(webhook_handlers.handle_order_complete, order_number=NUMBER, customer_discord_id="222", service_name="Mythic+ 10")

    embed = customer_member.dms[0]["embed"]
    text = f"{embed.title} {embed.description} {embed.footer.text or ''} " + " ".join(f"{field.name} {field.value}" for field in embed.fields)
    assert embed.title == "🏆 Order Completed" and len(re.findall("(?i)thank", text)) == 1
    assert len(re.findall("(?i)review", text)) <= 3 and "experience" not in text  # the name of the button, whom, and nothing else


async def test_the_ticket_of_a_completed_order_speaks_plainly(api, tickets, fake_bot, fake_guild):  # noqa: F811
    fake_bot.guilds = [fake_guild]
    await ask(webhook_handlers.handle_order_complete, order_number=NUMBER, customer_discord_id="222", service_name="M", discord_channel_id="70")

    embed = tickets[0].sent[0].embed
    assert embed.title == "🏆 Order Completed"
    assert embed.description == f"Order **{NUMBER}** is completed. Its customer does not read this ticket any more. It stays until everybody is paid, and then it is deleted."


async def test_what_asks_for_something_says_where(api, alerts, fake_guild, booster_member, customer_member):  # noqa: F811
    stuck = {"order_number": NUMBER, "order_id": "o-1", "status": "in_progress", "hours_stuck": 26.5, "reason": "Its stage has not changed"}
    await ask(webhook_handlers.handle_stuck_order, **stuck, booster_discord_id="111", booster_name="Ana", service_name="Mythic+ 10")
    await ask(webhook_handlers.handle_recovery_scan, flagged_count=2, breakdown={"rolling": 2}, message="2 orders have not moved for too long.")
    await ask(webhook_handlers.handle_payment_stale, booster_discord_id="111", admin_discord_id="222", amount=5, payment_code=CODE, hours_stale=30.5)
    await ask(webhook_handlers.handle_payment_flagged, admin_discord_id="222", amount=5, payment_code=CODE, reason="Less")
    await tell_admins()

    in_the_channel, private, theirs = [message.embed for message in alerts.sent], *(
        [dm["embed"] for dm in who.dms] for who in (booster_member, customer_member))
    order_page = ("The page of the order", "https://app.test/admin/orders/o-1")
    payouts = ("Booster Payouts", "https://app.test/admin/payments/booster")
    assert [links(embed) for embed in in_the_channel] == [[order_page], [("All Orders", "https://app.test/admin/orders")], [order_page]]
    assert [links(embed) for embed in private] == [
        [("My Orders", "https://app.test/booster/orders")], [("Earnings", "https://app.test/booster/earnings")]]
    assert [links(embed) for embed in theirs] == [[payouts], [payouts]]
    assert in_the_channel[0].title == f"⚠️ Order {NUMBER} Is Stuck" and embed_fields(in_the_channel[0])["Stuck For"] == "26h 30m"
    assert "Status" not in embed_fields(in_the_channel[0])  # its first sentence says it
    assert embed_fields(private[1])["Waiting"] == "30h 30m"
    assert private[1].color == discord.Color.yellow()


@pytest.mark.parametrize("status, reason, for_admins, for_booster", [
    ("in_progress", "Its stage has not changed, and nobody has posted a new update",
     "It has been **In Progress** for too long. Its stage has not changed, and nobody has posted a new update.",
     "There has been no news of it for 26h 30m. Say which stage it is at with `/booster track`, or how it goes with `/booster progress`. On the "
     "website you can move its stage too, or upload a screenshot."),
    ("confirmed", "Its booster has not started it", "It has been **Confirmed** for too long. Its booster has not started it.",
     "It has waited for 26h 30m to start. Start it on the website or, if you lead a team, with `/start` in its ticket once every place is taken."),
])
async def test_the_next_step_of_a_stuck_order_is_one_that_works(status, reason, for_admins, for_booster, api, alerts, booster_member):  # noqa: F811
    """What they post counts as news of an order that has started. One that has not started only waits for that."""
    await ask(
        webhook_handlers.handle_stuck_order, order_number=NUMBER, order_id="o-1", status=status, hours_stuck=26.5, booster_discord_id="111",
        booster_name="Ana", service_name="Mythic+ 10", reason=reason,
    )

    (written,), (private,) = alerts.sent, booster_member.dms
    assert (written.embed.description, private["embed"].description) == (for_admins, for_booster)
    assert links(private["embed"]) == [("My Orders", "https://app.test/booster/orders")] and embed_fields(private["embed"])["Service"] == "Mythic+ 10"


async def test_a_roll_from_before_a_restart_says_what_to_do():
    event = SimpleNamespace(response=AsyncMock())
    await StaleOrderRollView().roll(event)

    said = event.response.send_message.call_args.args[0]
    assert "Rolling" in said and "`/ticket`" in said and "pending" not in said


# --------------------------------------------------------------------------------------------- small words


def test_a_roll_has_one_look_from_its_offer_to_its_winner(make_order):
    order = make_order(invitation_expires_at=iso_in(60))
    won = {**empty_roll_state(order), "closed": True, "status": "in_progress", "pending_acceptance": True, "winner": {
        "discord_id": "111", "username": "Ana", "role": "tank", "roll_value": 90}}
    offer, in_the_channel, private = build_roll_embed(order, empty_roll_state(order)), build_roll_embed(order, won), build_pending_dm_embed(order)

    assert (offer.title, in_the_channel.title) == (f"🎲 Order Available: {NUMBER}", f"🎲 Roll Won: {NUMBER}")
    assert in_the_channel.color == private.color == discord.Color.green()
    # A message from before has no icon, and it still offers its order
    assert [offered_in(title) for title in (offer.title, f"Order Available: {NUMBER}", in_the_channel.title, "")] == [NUMBER, NUMBER, None, None]


@pytest.mark.parametrize("name", ["order", "my-orders", "profile", "schedule", "referral", "apply-referral", "ticket", "admin complete"])
async def test_a_command_says_the_same_in_its_list_and_in_help(name, helped):  # noqa: F811
    assert f"`/{name}` - {every_command()[name].description}\\n" in helped


@pytest.mark.parametrize("is_available, title, color", [
    (True, "🟢 You Are Available", discord.Color.green()), (False, "⚫ You Are Unavailable", discord.Color.greyple())])
async def test_whoever_takes_no_orders_reads_it_once_and_it_is_no_error(is_available, title, color, booster_cog, fake_api, fake_guild, booster_member):
    fake_api.responses["toggle_booster_availability"] = {"is_available": is_available}
    click = Click(booster_member, guild=fake_guild)

    await BoosterCog.toggle_available.callback(booster_cog, click)

    embed = click.said[0]["embed"]
    assert (embed.title, embed.color, embed.footer.text) == (title, color, None)
    assert "Your status" not in embed.description and "1h" in embed_fields(embed)["For How Long"]
    assert BoosterCog.toggle_available.description == "Say if you take orders now"


async def test_what_was_paid_is_not_what_the_booster_earns(run, admin_api, make_order):  # noqa: F811
    admin_api.answers |= {
        "/bot/orders/WOW-0001": (200, make_order(status="completed", booster_discord_id="111")),
        ("get", "/bot/transactions/WOW-0001"): (200, {"boosters_earn": 45000, "transactions": []}), ("post", "/bot/transactions"): (200, {"transaction_id": "t-1"}),
        "/bot/orders/WOW-0001/group": (200, {"boosters": []}),
    }

    said, _ = await run(AdminCog.record_payout, NUMBER, 30000, "Alt", "Draenor")

    fields = embed_fields(said[-1])
    assert (fields["Paid Now"], fields["Its Booster Earns"]) == ("30,000g", "45,000g")


def test_a_raid_and_an_invitation_last_as_the_web_says():
    from wording import lasted, lasts

    assert [lasts(minutes) for minutes in (0, 45, 60, 150)] == ["under 1 min", "~45 min", "~1h", "~2h 30m"]
    assert [lasted(minutes) for minutes in (0.5, 45, 60, 1590)] == ["under 1 min", "45 min", "1h", "26h 30m"]
    # The hours come with one decimal, and 4.1 * 60 is a little less than 246. As Math.round does it on the web
    assert [lasted(minutes) for minutes in (4.1 * 60, 2.5, 59.6)] == ["4h 6m", "3 min", "1h"]


def test_the_example_of_a_character_is_invented():
    """The same one in every command, with the code that the addon gives for it."""
    from addon_codes import TOKEN, code_of

    said = " ".join(
        parameter.description for command in (CharactersCog.link_character, CharactersCog.verify_character) for parameter in command.parameters)
    token = re.search(r"IBV-\S+?(?=\))", said)[0]
    name, realm, region, faction, code = TOKEN.match(token).groups()

    assert f"(e.g., {name})" in said and code == code_of(name, realm) and (region, faction) == ("EU", "Horde")
