"""What people write reaches others through the bot as they wrote it, with the address of each link in sight.

In an embed, [text](address) shows only the text, and whoever reads it does not see where it goes. The links of the bot itself
are still links. The names of people are here too: the one of Discord takes 32 characters, where two links fit.

test_written_places.py finds in the code a place that is not here.
"""
from types import SimpleNamespace

import discord
import pytest

import views
import webhook_handlers
from cogs.admin import AdminCog
from cogs.advertiser import Advertiser
from cogs.applications import _advertiser_guide
from cogs.characters import CharactersCog
from cogs.order_export import _listed
from cogs.orders import OrdersCog, add_custom_request
from cogs.recruitment import RecruitmentCog, _build_invite_embed, _build_member_line
from cogs.screenshots import _build_embed
from cogs.services import ServiceCategoryView
from cogs.tickets import BoosterCog, TicketsCog, cancellation_reason
from cogs.utilities import AuditLogger, UtilitiesCog
from config import Config
from roll_embed import build_released_embed, build_roll_embed, empty_roll_state
from service_prices import embed_price
from shared_api import SharedAPIClient
from tests.fakes import FakeChannel, FakeReply, embed_fields, iso_in, listed_service
from tests.test_applications import (  # noqa: F401  fixtures
    an_advertiser_from_the_web, from_the_web, interact, saved, staff_channel,
)
from tests.test_admin_commands import STATS
from tests.test_notices import ask, resolved, work  # noqa: F401
from tests.test_service_names import texts, world  # noqa: F401
from tests.test_team_invitations import MATE, backend, cog, guest, invited, place, start, ticket, web  # noqa: F401
from tests.test_team_money import NUMBER, Click, api, dispute, export, tickets, to_open  # noqa: F401
from tests.test_team_recovery import known, mate, said, told  # noqa: F401
from validation import as_text

HIDDEN = "[Raider.io](https://a.test) and [my logs](https://b.test)"  # two in one line: escape_markdown leaves the second one
SHOWN = r"[Raider.io]\(https://a.test) and [my logs]\(https://b.test)"


def written(embed: discord.Embed) -> str:
    """All that can be a link in it."""
    return "\n".join([embed.description or "", *(field.value for field in embed.fields)])


def assert_shown(embed: discord.Embed) -> None:
    text = written(embed)
    assert SHOWN in text and "](https://a.test" not in text and "](https://b.test" not in text, text


@pytest.mark.parametrize("text, limit, shown", [
    (HIDDEN, None, SHOWN),
    ("[a](<https://a.test>)\n[b](https://b.test)", None, "[a]\\(<https://a.test>)\n[b]\\(https://b.test)"),
    ("Look at https://a.test/x_y (page 2) [soon]", None, "Look at https://a.test/x_y (page 2) [soon]"),
    ("12345", 5, "12345"),
    ("123456", 5, "1234…"),
    ("[](" * 3, 5, "[]\\(…"),
], ids=["two in a line", "in two lines", "a plain address", "it fits", "it does not fit", "cut after it"])
def test_a_link_shows_where_it_goes(text, limit, shown):
    assert as_text(text, limit) == shown


@pytest.mark.parametrize("field", ["experience_description", "character_name", "character_realm", "raiderio_url"])
async def test_an_application_to_be_a_booster(field, from_the_web, saved, staff_channel):  # noqa: F811
    await from_the_web(**{field: HIDDEN})

    assert_shown(staff_channel.sent[0].embed)


@pytest.mark.parametrize("field", ["why_join", "previous_communities", "languages"])
async def test_an_application_to_be_an_advertiser(field, an_advertiser_from_the_web, saved, staff_channel):  # noqa: F811
    await an_advertiser_from_the_web(discord_id="333", **{field: [HIDDEN] if field == "languages" else HIDDEN})

    assert_shown(staff_channel.sent[0].embed)


def test_the_request_of_a_custom_order():
    embed = discord.Embed(description="A new order")

    add_custom_request(embed, {"notes": f"Custom Request: {HIDDEN}"})

    assert_shown(embed)


def test_why_an_order_was_cancelled():
    assert cancellation_reason({"cancel_reason": HIDDEN}) == SHOWN
    assert len(cancellation_reason({"cancel_reason": "[](" * 400})) == 1024  # what a field takes
    assert cancellation_reason({"cancel_reason": None}) is None


async def test_a_dispute(dispute, fake_guild):  # noqa: F811
    assert await dispute("111", description=HIDDEN) == 200

    assert_shown(fake_guild.created[0]["channel"].sent[0].embed)


async def test_a_long_dispute_keeps_the_link_of_the_bot(dispute, fake_guild):  # noqa: F811
    assert await dispute("111", description=f"{HIDDEN} " + "word " * 980) == 200

    embed = fake_guild.created[0]["channel"].sent[0].embed
    assert_shown(embed)
    assert len(embed.description) <= 4096 and "[Read the rest on the website](https://app.test/disputes?dispute=d-1)" in embed.description


async def test_how_a_dispute_ended(api, tickets, customer_member):  # noqa: F811
    await resolved(resolution_notes=HIDDEN)

    assert_shown(customer_member.dms[0]["embed"])


async def test_a_review(api, booster_member):  # noqa: F811
    for comment in (HIDDEN, "[](" * 400):
        await ask(webhook_handlers.handle_new_review, booster_discord_id="111", order_number=NUMBER, rating=4, comment=comment)

    first, long = [message["embed"] for message in booster_member.dms]
    assert_shown(first)
    assert len(embed_fields(long)["Comment"]) <= 1024  # with more, Discord refuses the whole message


async def test_a_booster_who_says_that_the_amount_is_wrong(api, customer_member):  # noqa: F811
    await ask(webhook_handlers.handle_payment_flagged, admin_discord_id="222", amount=5, payment_code="P-1", reason=HIDDEN)

    assert_shown(customer_member.dms[0]["embed"])
    assert "](https://app.test/admin/payments/booster)" in written(customer_member.dms[0]["embed"])


async def test_a_private_message_of_the_backend(api, customer_member):  # noqa: F811
    """It can carry what somebody wrote: why a payment was refused, or how an order goes."""
    await ask(
        webhook_handlers.handle_notification, discord_id="222", title="Order Update", message=HIDDEN, url="/lookup?order=WOW-0001",
    )

    assert_shown(customer_member.dms[0]["embed"])
    assert "[The page of the order](https://app.test/lookup?order=WOW-0001)" in written(customer_member.dms[0]["embed"])


@pytest.mark.parametrize("where", ["ticket", "channel"])
async def test_what_the_backend_tells_the_admins(where, api, tickets, fake_guild, monkeypatch):  # noqa: F811
    monkeypatch.setattr(Config, "SLA_ALERT_CHANNEL_ID", 60)
    alerts = fake_guild.add_channel(FakeChannel(60, "alerts"))

    await ask(
        webhook_handlers.handle_admin_notice, order_number=NUMBER, title="T", message=HIDDEN, url="/admin", call_admins=True,
        ticket={"channel_id": "70", "message": HIDDEN} if where == "ticket" else None,
    )

    embed = (tickets[0] if where == "ticket" else alerts).sent[0].embed
    assert_shown(embed)
    assert "](https://app.test/admin)" in written(embed)


async def test_how_an_order_goes(work, fake_api):  # noqa: F811
    fake_api.responses["post_progress"] = {"success": True}

    ticket, _ = await work(BoosterCog.post_progress, HIDDEN, 40)

    assert_shown(ticket.sent[0].embed)


@pytest.mark.parametrize("reason", [HIDDEN, "[](" * 400], ids=["links", "too long"])
async def test_why_somebody_opens_a_support_ticket(reason, fake_bot, fake_guild, customer_member):
    fake_guild.add_channel(FakeChannel(20, "tickets"))

    await TicketsCog.create_ticket.callback(TicketsCog(fake_bot), Click(customer_member, guild=fake_guild), reason)

    embed = fake_guild.created[0]["channel"].sent[0].embed
    assert "](https" not in written(embed) and len(embed_fields(embed)["Reason"]) <= 1024


TAGS = "I'd pay & wait: <script>alert('x')</script> <img src=x onerror=\"alert(1)\">"


async def test_what_looks_like_html_is_shown_as_it_is(from_the_web, saved, staff_channel, dispute, fake_guild, api, booster_member):  # noqa: F811
    """The API sends what somebody wrote without the codes of HTML, and Discord knows nothing of tags."""
    await from_the_web(experience_description=TAGS)
    assert await dispute("111", description=TAGS) == 200
    await ask(webhook_handlers.handle_new_review, booster_discord_id="111", order_number=NUMBER, rating=4, comment=TAGS)
    order = discord.Embed(description="A new order")
    add_custom_request(order, {"notes": f"Custom Request: {TAGS}"})

    embeds = [staff_channel.sent[0].embed, fake_guild.created[0]["channel"].sent[0].embed, booster_member.dms[-1]["embed"], order]
    assert [TAGS in written(embed) for embed in embeds] == [True] * 4


# ------------------------------------------------------------------------------------------------- one by one


async def test_the_caption_of_a_picture():
    """It goes to the ticket, or to the customer in private."""
    embed = _build_embed({"caption": HIDDEN, "order_number": NUMBER, "booster_name": "Ana"})

    assert_shown(embed)


async def test_the_subject_of_a_dispute(dispute, fake_guild):  # noqa: F811
    for subject in (HIDDEN, "[](" * 66):  # the API takes 200
        assert await dispute("111", subject=subject) == 200

    first, long = [made["channel"].sent[0].embed.title for made in fake_guild.created]
    assert SHOWN in first
    assert len(long) <= 256  # with more, Discord refuses the message, and the ticket is empty


async def test_why_an_admin_cancels_an_order(world):  # noqa: F811
    world.order()

    said = await world.use(AdminCog.cancel_order, AdminCog(world.bot), NUMBER, HIDDEN)

    assert_shown(said[0]["embed"])


async def test_what_the_api_answers_to_a_command():
    """It can name somebody, or say again what was written."""
    for detail in (HIDDEN, {"message": HIDDEN}, [{"type": "value_error", "msg": f"Value error, {HIDDEN}"}]):
        assert await SharedAPIClient._answer_or_reason(FakeReply(409, {"detail": detail})) == {"error": SHOWN}


TOO_LONG = [{"type": "string_too_long", "loc": ["body", "character_name"], "msg": "String should have at most 50 characters"}]


@pytest.mark.parametrize("detail, reads", [(HIDDEN, SHOWN), (TOO_LONG, None)], ids=["a reason", "a field that is too long"])
@pytest.mark.parametrize("command, args, failed", [
    (CharactersCog.link_character, ("n", "r", SimpleNamespace(value="EU"), SimpleNamespace(value="Horde")), "The character was not linked. The server does not answer. Try again, or use the website."),
    (CharactersCog.verify_character, ("IBV-Thrall-Draenor-EU-Horde-68c7bd6219",), "Your character was not verified. The server does not answer. Try again, or use the website."),
    (CharactersCog.set_payout_alt, ("n", "r"), "Your payout character was not saved. The server does not answer. Try again, or use the website."),
], ids=["link", "verify", "another one for the gold"])
async def test_why_a_character_is_refused(command, args, failed, detail, reads, world, caplog):  # noqa: F811
    """The API gives a list for a field that is wrong. It was taken for a text, and the command broke."""
    world.bot.api_client = SimpleNamespace(session=SimpleNamespace(post=lambda *args, **kwargs: FakeReply(422, {"detail": detail})))

    said = await world.use(command, CharactersCog(world.bot), *args)

    assert [message["content"] for message in said] == [reads or failed]
    assert "has no attribute" not in caplog.text


@pytest.mark.parametrize("status, answer, reads", [
    (200, {"success": False, "error": HIDDEN}, SHOWN), (409, {"detail": HIDDEN}, SHOWN), (422, {"detail": TOO_LONG}, "The server does not answer. Try again, or use the website."),
], ids=["it says no", "a reason", "a list"])
async def test_why_a_payout_is_not_confirmed(status, answer, reads, api, fake_bot, customer_member):  # noqa: F811
    api.answers["/booster-payments/bot/confirm"] = (status, answer)
    click = Click(customer_member)

    await views.PayoutConfirmButton("PAY-ABC123", str(customer_member.id)).callback(click)

    assert [message["content"] for message in click.said] == [f"{reads}"]


async def test_what_the_catalog_says():
    service = listed_service(name=HIDDEN, description=HIDDEN)
    bundle = {"name": HIDDEN, "description": HIDDEN, "price_eu": 5, "required_boosters": 1}

    for name, about in (ServiceCategoryView._written_service(service), ServiceCategoryView._written_bundle(None, bundle)):
        assert "](https" not in name + about and r"[Raider.io]\(" in about


async def test_the_name_of_a_tier(world):  # noqa: F811
    """An admin writes them. The API sends the one that somebody has with another key than the next one."""
    earns = {
        "total_orders": 0, "completed_orders": 0, "commissions": {"not_done": 0, "waiting": 0, "paid": 0}, "current_tier": NAME,
        "current_rate_display": "15%", "next_tier": {"name": NAME, "rate_display": "21%", "how_to_reach": "9 orders", "what_counts": "Orders of 10,000g or more count"},
    }
    world.api.responses.update(get_advertiser_earnings=earns, get_profile={
        "total_orders": 9, "completed_orders": 7, "orders_that_count": 7, "total_gold_spent": 9, "tier": NAME, "color": "#C0C0C0", "discount": 4,
        "next_tier": NAME, "orders_left": 1, "progress": 10.0, "what_counts": "Orders of 10,000g or more count",
    })

    guide = embed_fields(await _advertiser_guide(world.api, "111"))["Your Commission"].split("\n")
    await world.use(Advertiser.ad_earnings, Advertiser(world.bot))
    await world.use(OrdersCog.view_profile, OrdersCog(world.bot))
    rates, loyalty = [embed_fields(message["embed"]) for message in world.said]

    for text in (*guide, rates["Your Rate"], rates["Next Tier"], loyalty["Loyalty Tier"], loyalty["Next Tier"]):
        assert_named(text)


async def test_a_sale():
    sale = {"name": HIDDEN, "ends_at": iso_in(3600)}

    assert "](https" not in embed_price(listed_service(sale=sale))


NAME = "[a](http://b.c)[d](http://e.f)"  # 30 characters


def assert_named(*messages) -> None:
    read = texts(*messages)
    assert [text for text in read if r"[a]\(http://b.c)[d]\(http://e.f)" in text], read
    assert [text for text in read if "](http://" in text] == []


def _hook(handler, channel: int | None = None, **body):
    """What the backend tells the bot, and what is read of it in private or in a channel."""
    async def told(world):  # noqa: F811
        assert (await ask(handler, **{"order_number": NUMBER, **body}))[0] == 200
        return world.channel(channel) if channel else world.customer.dms
    return told


async def _dispute_of_somebody_who_left(world):  # noqa: F811
    await ask(
        webhook_handlers.handle_dispute_created, dispute_id="d-1", customer_discord_id="999", customer_name=NAME, booster_discord_ids=[],
        order_number=NUMBER, category="timing", subject="Late", description="Never started",
    )
    return world.guild.created[0]["channel"].sent[:1]


def _roll(**state):
    async def shown(world):  # noqa: F811
        order = world.order()
        return [build_roll_embed(order, {**empty_roll_state(order), **state})]
    return shown


def _command(command, cog, *args, **answers):
    """A command of whoever is called like this, with what the API answers."""
    async def said(world):  # noqa: F811
        world.order()
        world.api.responses.update(answers)
        world.event.user.display_name = NAME
        return await world.use(command, cog(world.bot), *args)
    return said


async def _assign(world):  # noqa: F811
    world.order(status="confirmed")
    world.booster.display_name = NAME
    return await world.use(AdminCog.assign_booster, AdminCog(world.bot), NUMBER, world.booster)


async def _roll_with_the_button(world):  # noqa: F811
    """Everybody reads it in the channel of the orders."""
    from cogs.tickets import OrderRollView

    world.event.user.display_name = NAME
    world.api.responses["roll_on_order"] = {"your_roll": 90, "all_rolls": [1, 2]}
    world.event.channel = world.guild.channels[70]
    view = OrderRollView(world.bot, world.order())
    await view.handle_roll(world.event, "tank")
    return world.channel(70)


async def _welcome(world):  # noqa: F811
    world.customer.display_name, world.customer.guild = NAME, SimpleNamespace(id=1, icon=None)
    world.api.responses["get_friend_reward"] = None
    await UtilitiesCog(world.bot).on_member_join(world.customer)
    return world.customer.dms


class Somebody:
    id, mention = 5, "<@5>"

    def __str__(self) -> str:
        return NAME


async def _in_the_audit_log(world):  # noqa: F811
    await AuditLogger(world.bot).log("Closed", Somebody(), "They wrote [here](http://a.test)", f"The ticket of {NAME}")
    return world.channel(60)


WON = {"discord_id": "111", "username": NAME, "roll_value": 90}
FRIENDS = {
    "reward": None, "how_it_works": "", "used": None, "total_referrals": 1, "total_reward": 0,
    "referrals": [{"username": NAME, "promise": "A part of it", "claimed": False}],
}
HOOKS = webhook_handlers
BOSS = {"admin_discord_id": "222", "booster_name": NAME, "amount": 5, "payment_code": "P-1"}
LATE = {"booster_name": NAME, "booster_discord_id": None}
NAMED = {
    "whoever uploaded a picture": lambda world: _now([_build_embed({"caption": "Boss", "order_number": NUMBER, "booster_name": NAME})]),
    "the customer of a dispute": _dispute_of_somebody_who_left,
    "the booster of a stage": _hook(
        HOOKS.handle_tracking_update, customer_discord_id="222", booster_name=NAME, step_name="Preparing", step_order=1, total_steps=7,
    ),
    "a payout that arrived": _hook(HOOKS.handle_payout_confirmed_admin, **BOSS),
    "a payout that is wrong": _hook(HOOKS.handle_payment_flagged, **BOSS),
    "a payout that waits": _hook(HOOKS.handle_payment_stale, **BOSS, hours_stale=30),
    "an order that begins late": _hook(
        HOOKS.handle_sla_alert, 60, **LATE, breach_type="start", alert_status="breached", title="Order Is Late", message=f"{NAME} has not started it",
    ),
    "an order that does not move": _hook(HOOKS.handle_stuck_order, 60, **LATE, status="in_progress", hours_stuck=9),
    "whoever rolls": _roll(rolls=[WON]),
    "whoever won": _roll(closed=True, winner={**WON, "discord_id": None}, rolls=[WON], pending_acceptance=True),
    "whoever accepted": _roll(closed=True, winner=WON, rolls=[WON], status="in_progress"),
    "whoever has it": _roll(closed=True, booster=WON),
    "whoever did not take it": lambda world: _now([build_released_embed(NUMBER, NAME, "declined")]),
    "whoever rolls with the button": _roll_with_the_button,
    "a member of a team": lambda world: _now([_build_member_line(2, place("p", None, "healer", "invited", discord_username=NAME))]),
    "whoever invites": lambda world: _now([_build_invite_embed(
        {"order_number": NUMBER, "order": {**world.order(), "payout_per_booster": 5}}, invited(invited_by=NAME),
    )]),
    "whoever is assigned": _assign,
    "the boosters who play most": _command(
        AdminCog.view_summary, AdminCog, order_stats=STATS[1],
        top_boosters=[{"discord_username": NAME, "orders": 1, "gold": 5}],
    ),
    "whoever joins the server": _welcome,
    "whoever is in the audit log": _in_the_audit_log,
    "a friend": _command(OrdersCog.get_referral_code, OrdersCog, get_referral=FRIENDS),
    "whoever reads their profile": _command(OrdersCog.view_profile, OrdersCog, get_profile={
        "total_orders": 9, "completed_orders": 7, "orders_that_count": 7, "total_gold_spent": 9, "tier": "Moon", "color": "#C0C0C0", "discount": 4,
        "next_tier": None, "orders_left": 0, "progress": 100.0, "what_counts": "Orders of 10,000g or more count",
    }),
    "the boosters without a character": lambda world: _now([_listed([NAME, "Ana"])]),
}


async def _now(messages: list) -> list:
    return messages


async def test_the_name_of_somebody_of_a_team(known, web, backend, ticket, mate, booster_member):  # noqa: F811
    """The customer reads it in the ticket too, and the leader in private."""
    mate.display_name, backend.places[2]["status"] = NAME, "declined"

    await web("decline", "444", MATE)

    assert_named(*said(ticket))
    assert_named(*told(booster_member))


async def test_the_names_of_whoever_is_not_in_the_list_of_payouts(export, api):  # noqa: F811
    asks, gives = await export(
        to_open=[to_open(NUMBER, "b-1", 5, NAME)], left_out=[{"order_number": "WOW-0002", "reason": "It is paid already", "boosters": [NAME]}],
        answer={"code": None, "mails": [], "total": 0, "how": [], "left_out": [{"what": NAME, "gold": 5, "why": "They have no character"}]},
    )

    for line in (*map(embed_fields(asks["embed"]).get, ("To Open", "Not Exported")), embed_fields(gives["embed"])["Not in the List"]):
        assert_named(line)


@pytest.mark.parametrize("where", NAMED)
async def test_the_name_of_somebody(where, world, monkeypatch):  # noqa: F811
    monkeypatch.setattr(Config, "AUDIT_LOG_CHANNEL_ID", 60)

    assert_named(*await NAMED[where](world))
