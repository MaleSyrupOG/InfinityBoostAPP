"""What people write reaches others through the bot as they wrote it, with the address of each link in sight.

In an embed, [text](address) shows only the text, and whoever reads it does not see where it goes. The links of the bot itself
are still links.
"""
import discord
import pytest

import webhook_handlers
from cogs.orders import add_custom_request
from cogs.tickets import BoosterCog, TicketsCog, cancellation_reason
from tests.fakes import FakeChannel, embed_fields
from tests.test_applications import (  # noqa: F401  fixtures
    an_advertiser_from_the_web, from_the_web, interact, saved, staff_channel,
)
from tests.test_notices import ask, resolved, work  # noqa: F401
from tests.test_team_money import NUMBER, Click, api, dispute, tickets  # noqa: F401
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
    assert len(embed.description) <= 4096 and "[Read the rest on the website](https://app.test/disputes)" in embed.description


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
    assert "[View on website](https://app.test/lookup?order=WOW-0001)" in written(customer_member.dms[0]["embed"])


async def test_a_message_of_the_backend_in_a_ticket(api, tickets):  # noqa: F811
    await ask(webhook_handlers.handle_ticket_message, order_number=NUMBER, channel_id="70", title="T", message=HIDDEN)

    assert_shown(tickets[0].sent[0].embed)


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
