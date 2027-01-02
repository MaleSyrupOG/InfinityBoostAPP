"""What Discord says about the gold, the reviews and the disputes of a team: to everybody it concerns, and to nobody else.

The commands, the webhooks, the buttons and the API client are the real ones. Only Discord and the network are not.
"""
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import parse_qs, urlsplit

import aiohttp
import pytest

import looks
import views
import webhook_handlers
from cogs.admin import AdminCog
from cogs.orders import OrdersCog
from cogs.payments import PaymentsCog
from cogs.payout_export import PayoutExportCog
from config import Config
from shared_api import SharedAPIClient
from tests.fakes import FakeChannel, FakeMember, FakeReply, embed_fields, forbidden, iso_in
from tests.test_admin_commands import STATS
from tests.test_team_invitations import (  # noqa: F401  most of them are fixtures
    GUEST, MATE, backend, cog, discord_down, follow, guest, place, start, ticket, web,
)

NUMBER = "WOW-0001"
CODE, PAYMENT = "PAY-ABC123", "11111111-1111-4111-8111-111111111111"
DOWN = None


class Reply(FakeReply):
    def raise_for_status(self):
        assert self.status < 400


@pytest.fixture
def api(fake_bot, monkeypatch):
    """The real client over a session with one answer for each path. Keeps what was asked."""
    # The bot reads each order to find its ticket
    answers = {f"/bot/orders/{number}": (200, {
        "order_number": number, "discord_channel_id": None, "created_at": iso_in(-3600),
    }) for number in (NUMBER, "WOW-0002")}
    asked = []

    def verb(name):
        def request(url, json=None, params=None, **kwargs):
            parts = urlsplit(url)
            asked.append((name, parts.path, json, params or {key: value for key, value in parse_qs(parts.query).items()}))
            answer = answers.get(parts.path, (404, {"detail": "Not found"}))
            if answer is DOWN:
                raise aiohttp.ClientConnectionError("no route")
            return Reply(*answer)
        return request

    fake_bot.api_client = SimpleNamespace(session=SimpleNamespace(**{name: verb(name) for name in ("get", "post", "patch")}))
    fake_bot.shared_api = SharedAPIClient(fake_bot)
    monkeypatch.setattr(views, "_bot", fake_bot)
    monkeypatch.setattr(webhook_handlers, "_bot", fake_bot)
    monkeypatch.setattr(Config, "BOT_API_KEY", "test-key")
    return SimpleNamespace(answers=answers, asked=asked)


class Click:
    """An interaction of somebody: a command or a button. Keeps what they see, which nobody else does."""

    def __init__(self, user, channel=None, guild=None):
        self.user, self.channel, self.guild, self.said, self.edits = user, channel, guild, [], []
        self.response = SimpleNamespace(defer=self._nothing, send_message=self._send)
        self.followup = SimpleNamespace(send=self._send)

    async def _nothing(self, **kwargs):
        return None

    async def _send(self, content=None, **kwargs):
        assert kwargs["ephemeral"]
        self.said.append({"content": content, **kwargs})

    async def edit_original_response(self, **kwargs):
        self.edits.append(kwargs)


async def hook(handler, **payload):
    async def body():
        return payload

    response = await handler(SimpleNamespace(headers={"X-Bot-Key": "test-key"}, json=body))
    return response.status


# ------------------------------------------------------------------- /payout-export


@pytest.fixture
def export(api, fake_bot, fake_guild):
    """/payout-export as an admin, who says yes to what it opens. Tells the two messages: what it opens, and the list for the addon."""
    admin = fake_guild.add_member(FakeMember(888, "Boss", role_ids=(40,)))

    async def run(orders=NUMBER, to_open=(), left_out=(), answer=None):
        api.answers["/booster-payments/bot/to-send"] = (200, {"to_open": list(to_open), "open_already": [], "left_out": list(left_out)})
        api.answers["/booster-payments/bot/open"] = (200, answer or {
            "code": "[IBGold:1]abcd", "total": 5, "how": ["Paste it"], "left_out": [],
            "mails": [{"what": one["name"], "to": one["to"], "gold": one["amount"], "subject": NUMBER} for one in to_open]})
        return await _export(fake_bot, fake_guild, admin, orders)
    return run


async def _export(fake_bot, fake_guild, admin, orders):
    click = Click(admin, guild=fake_guild)
    await PayoutExportCog.payout_export.callback(PayoutExportCog(fake_bot), click, orders)
    if view := click.said[0].get("view"):
        await view.open.callback(click)
    return click.said


def to_open(number, booster, amount, name="Ana", to="Ana-Draenor"):
    return {
        "booster_id": booster, "discord_id": "111", "name": name, "to": to, "amount": amount, "order_ids": [f"id-of-{number}"],
        "orders": [{"order_number": number, "amount": amount}]}


async def test_the_payouts_are_opened_as_the_api_said(export, api):
    first, second = to_open(NUMBER, "b-1", 21666), to_open("WOW-0002", "b-2", 65000, "Bea")

    asks, gives = await export("wow-0001, WOW-0002,", to_open=[first, second])

    assert api.asked[0] == (
        "get", "/booster-payments/bot/to-send", None, {"orders": ["WOW-0001", "WOW-0002"], "admin_discord_id": ["888"]},
    )
    assert asks["embed"].description.startswith("This opens 2 payouts of 86,666g in all")
    assert api.asked[1] == ("post", "/booster-payments/bot/open", {"open_already": [], "items": [
        {"booster_id": one["booster_id"], "amount": one["amount"], "order_ids": one["order_ids"]} for one in (first, second)]},
        {"admin_discord_id": ["888"]})
    assert "[IBGold:1]abcd" in embed_fields(gives["embed"])["Code"]


@pytest.mark.parametrize("answer, reason", [
    (DOWN, "The server does not answer. Try again, or use the website."),
    ((409, {"detail": "Invalid payout allocation. Review the payout record before continuing."}),
     "Invalid payout allocation. Review the payout record before continuing."),
    ((403, {"detail": "Your admin account has no permission to manage payments"}),
     "Your admin account has no permission to manage payments"),
], ids=["no connection", "refused", "no permission"])
async def test_without_the_api_nobody_says_that_nothing_is_owed(answer, reason, export, api, fake_bot, fake_guild):
    api.answers["/booster-payments/bot/to-send"] = answer

    said, = await _export(fake_bot, fake_guild, fake_guild.get_member(888), NUMBER)

    assert said["content"] == f"Nothing was exported. {reason}"


# ------------------------------------------------------------------- /admin summary


async def _summary(fake_bot, fake_guild):
    click = Click(FakeMember(888, "Boss"), guild=fake_guild)
    await AdminCog.view_summary.callback(AdminCog(fake_bot), click)
    return embed_fields(click.said[0]["embed"])["Top Boosters"]


async def test_the_leaderboard_is_the_one_of_the_api(api, fake_bot, fake_guild):
    """The order of the list names only the leader, with all the gold of the order."""
    api.answers["/bot/stats/orders"] = STATS
    api.answers["/bot/stats/boosters"] = (200, {"boosters": [
        {"discord_id": "333", "discord_username": "Bea_", "orders": 2, "gold": 86666},
        {"discord_id": "111", "discord_username": "Ana", "orders": 1, "gold": 21666},
    ]})

    assert (await _summary(fake_bot, fake_guild)).split("\n") == [
        r"🥇 **Bea\_** - 2 orders (86,666g)", "🥈 **Ana** - 1 order (21,666g)",
    ]


@pytest.mark.parametrize("answer, text", [
    ((200, {"boosters": []}), "*No completed orders yet*"), (DOWN, "*The server does not answer. Try again, or use the website.*"),
])
async def test_an_empty_leaderboard_is_not_one_that_failed(answer, text, api, fake_bot, fake_guild):
    api.answers |= {"/bot/stats/orders": STATS, "/bot/stats/boosters": answer}

    assert await _summary(fake_bot, fake_guild) == text


# ------------------------------------------------------------------- the review


@pytest.mark.parametrize("team, text", [
    (True, "Tell us how the team did: what you write counts for everybody in it."),
    (False, "Tell us how your booster did."),
])
async def test_the_customer_rates_the_team(team, text, api, customer_member):
    assert await hook(
        webhook_handlers.handle_order_complete, order_number=NUMBER, customer_discord_id="222", service_name="Raid", team=team,
    ) == 200

    asked = customer_member.dms[0]
    assert asked["embed"].description.endswith(text) and [one.label for one in asked["view"].children] == [looks.LEAVE_A_REVIEW]


@pytest.mark.parametrize("team, text", [
    (True, "Your team has a review of order **WOW-0001**. It counts for each of you."),
    (False, "You have a review of order **WOW-0001**."),
])
async def test_a_member_reads_that_the_review_is_of_the_team(team, text, api, booster_member):
    assert await hook(
        webhook_handlers.handle_new_review, booster_discord_id="111", order_number=NUMBER, rating=4, team=team,
    ) == 200

    assert booster_member.dms[0]["embed"].description == text


# ------------------------------------------------------------------- the channel of a dispute


@pytest.fixture
def dispute(api, monkeypatch):
    monkeypatch.setattr(Config, "DISPUTE_CATEGORY_ID", None)

    async def created(*boosters, **more):
        return await hook(webhook_handlers.handle_dispute_created, **{
            "dispute_id": "d-1", "customer_discord_id": "222", "customer_name": "Customer", "order_number": NUMBER,
            "booster_discord_ids": list(boosters), "category": "behavior", "subject": "Rude", "description": "One of them",
            **more,
        })
    return created


async def test_the_whole_team_is_in_the_channel_of_its_dispute(dispute, fake_guild, booster_member, customer_member, guest):  # noqa: F811
    mate = fake_guild.add_member(FakeMember(444, "Cid"))

    assert await dispute("111", "333", "444", "555", "not-an-id") == 200  # one is not in the server, and one is nobody

    channel, = fake_guild.created
    for member in (booster_member, guest, mate, customer_member):
        assert channel["overwrites"][member].read_messages and channel["overwrites"][member].send_messages
    opened, called = channel["channel"].sent
    assert embed_fields(opened.embed)["Team"] == "<@111> (leader), <@333>, <@444>"
    assert "Booster" not in embed_fields(opened.embed)
    assert called.content.startswith("<@&40> <@222> <@111> <@333> <@444>")


async def test_a_dispute_with_one_booster_is_as_before(dispute, fake_guild, booster_member):
    assert await dispute("111") == 200

    channel, = fake_guild.created
    fields = embed_fields(channel["channel"].sent[0].embed)
    assert fields["Booster"] == "<@111>" and "Team" not in fields and booster_member in channel["overwrites"]


async def test_the_channel_of_a_team_of_forty_fits_in_discord(dispute, fake_guild):
    ids = [str(900000000000000000 + n) for n in range(40)]
    for discord_id in ids:
        fake_guild.add_member(FakeMember(int(discord_id), "Somebody"))

    assert await dispute(*ids) == 200

    channel, = fake_guild.created
    opened, called = channel["channel"].sent
    assert len(embed_fields(opened.embed)["Team"]) <= 1024 and len(called.content) <= 2000
    assert all(fake_guild.get_member(int(discord_id)) in channel["overwrites"] for discord_id in ids)


async def test_whoever_joins_the_team_later_reads_the_dispute_too(
    web, backend, guest, ticket, fake_guild, booster_member,  # noqa: F811
):
    """And whoever left stays as they were: the admins may want to hear them, and the backend does not open it to them."""
    channel = fake_guild.add_channel(FakeChannel(71, "dispute-wow-0001"))
    left = fake_guild.add_member(FakeMember(444, "Cid"))
    inside = channel.overwrites[left] = SimpleNamespace(read_messages=True, is_empty=lambda: False)
    backend.places += [place(GUEST, "333", "healer", "accepted"), place(MATE, "444", "mdps", "reassigned")]
    out = fake_guild.add_member(FakeMember(555, "Dan"))
    backend.places.append(place("d" * 8 + MATE[8:], "555", "rdps", "reassigned"))

    await web("accept")

    assert channel.overwrites_for(guest).read_messages and channel.overwrites_for(booster_member).read_messages
    assert channel.overwrites[left] is inside and out not in channel.overwrites


async def test_whoever_joins_while_the_channel_of_the_dispute_opens_reads_it_too(cog, backend, guest, ticket, fake_guild):  # noqa: F811
    """The channel opens with the team of the moment when the dispute was made."""
    backend.places.append(place(GUEST, "333", "healer", "accepted"))
    await follow(cog)

    channel = fake_guild.add_channel(FakeChannel(71, "dispute-wow-0001"))
    await follow(cog)

    assert channel.overwrites_for(guest).read_messages


@pytest.mark.parametrize("error, again", [(discord_down, True), (forbidden, False)], ids=["it can pass", "not allowed"])
async def test_the_channel_of_the_dispute_is_tried_again_as_the_ticket_is(
    error, again, cog, backend, guest, ticket, fake_guild, booster_member, monkeypatch,  # noqa: F811
):
    channel = fake_guild.add_channel(FakeChannel(71, "dispute-wow-0001"))
    backend.places.append(place(GUEST, "333", "healer", "accepted"))
    tries, real = [], channel.set_permissions

    async def set_permissions(target, **kwargs):
        tries.append(target)
        if target is guest and tries.count(guest) == 1:
            raise error()
        await real(target, **kwargs)

    monkeypatch.setattr(channel, "set_permissions", set_permissions)

    for _ in range(3):
        await follow(cog)

    assert tries.count(guest) == (2 if again else 1) and tries.count(booster_member) == 1
    assert bool(channel.overwrites_for(guest).read_messages) is again


# ------------------------------------------------------------------- the payout of each one


@pytest.fixture
def tickets(fake_guild):
    """The ticket of a team and the one of an order for one booster."""
    return tuple(fake_guild.add_channel(FakeChannel(id, name)) for id, name in ((70, "order-wow-0001"), (71, "order-wow-0002")))


def everything(channel) -> str:
    """All that somebody in a channel can read, with the ids that a button carries."""
    return " ".join(
        f"{message.content} {message.embed.to_dict() if message.embed else ''} "
        f"{[button.custom_id for row in message.components for button in row.children]}" for message in channel.sent
    )


async def start_payout(**more):
    return await hook(webhook_handlers.handle_payment_initiated, **{
        "booster_discord_id": "111", "amount": 86666, "payment_code": CODE, "admin_name": "Boss", "payment_id": PAYMENT,
        "order_numbers": [NUMBER, "WOW-0002"], **more,
    })


OF_THE_BOOSTER = ("86,666", "86666", CODE, "Vaultalt")
every_ticket = pytest.mark.parametrize("which", [0, 1], ids=["of a team", "of one booster"])


async def test_no_ticket_says_how_much_nor_the_code_nor_which_character(api, tickets, booster_member):
    """Everybody who is in it reads it."""
    assert await start_payout(character="Vaultalt-Draenor") == 200

    for channel, another in zip(tickets, ("WOW-0002", NUMBER)):
        posted, = channel.sent
        assert posted.content == "<@111>" and "gold of your payout has been sent" in posted.embed.description
        assert not any(secret in everything(channel) for secret in (*OF_THE_BOOSTER, another))
    private, = booster_member.dms
    fields = embed_fields(private["embed"])
    assert (fields["Amount"], fields["Sent To"], fields["Orders"]) == ("86,666g", "Vaultalt-Draenor", f"{NUMBER}, WOW-0002")
    assert CODE in str(private["embed"].to_dict())


async def press(message, user, channel) -> Click:
    click = Click(user, channel)
    click.message = message
    row, = message.components
    await row.children[0].callback(click)
    return click


def pending(**changes):
    return (200, {"pending": [{
        "id": PAYMENT, "amount": 86666, "status": "awaiting_confirmation", "payment_code": CODE,
        "order_numbers": [NUMBER, "WOW-0002"], **changes,
    }]})


@every_ticket
@pytest.mark.parametrize("character", ["Vaultalt-Draenor", None])
async def test_the_button_shows_the_payout_only_to_who_gets_it(character, which, api, tickets, booster_member, guest):  # noqa: F811
    """Their private messages can be closed, and it says the same: also which character has the gold, if it is known."""
    channel = tickets[which]
    booster_member.dm_error = forbidden()
    await start_payout()
    api.answers["/booster-payments/bot/pending/111"] = pending(character=character)

    other = await press(channel.sent[0], guest, channel)
    mine = await press(channel.sent[0], booster_member, channel)

    assert [said["content"] for said in other.said] == ["This payout is not yours."]
    shown, = mine.said
    fields = embed_fields(shown["embed"])
    assert (fields["Amount"], fields.get("Sent To"), fields["Payout Code"], fields["Orders"]) == ("86,666g", character, f"`{CODE}`", "WOW-0001, WOW-0002")
    assert len(channel.sent) == 1  # nothing else for the rest


@pytest.mark.parametrize("answer, text", [
    ((200, {"pending": []}), "This payout is not waiting for you any more."),
    (pending(status="expired", payment_code=None), "The code of this payout has expired. Ask an admin for a new one with `/ticket`."),
    (DOWN, "The server does not answer. Try again, or use the website."),
])
async def test_the_button_says_why_there_is_nothing_to_show(answer, text, api, tickets, booster_member):
    group, _ = tickets
    await start_payout()
    api.answers["/booster-payments/bot/pending/111"] = answer

    click = await press(group.sent[0], booster_member, group)

    assert [said["content"] for said in click.said] == [text]


async def test_my_payouts_says_which_code_has_expired(api, fake_bot, fake_guild, booster_member):
    api.answers["/booster-payments/bot/pending/111"] = (200, {"pending": [
        {"amount": 86666, "status": "expired", "payment_code": None, "created_at": "2026-12-27T10:00:00"},
        {"amount": 500, "status": "awaiting_confirmation", "payment_code": CODE, "created_at": "2026-12-27T10:00:00"},
    ]})
    click = Click(booster_member, guild=fake_guild)

    await OrdersCog.my_payouts.callback(OrdersCog(fake_bot), click)

    fields = embed_fields(click.said[0]["embed"])
    assert fields["86,666g"].split("\n")[0] == f"Status: {looks.PAYOUT['expired']}. Ask an admin for a new code with `/ticket`"
    assert fields["500g"].split("\n")[0] == f"Status: {looks.PAYOUT['awaiting_confirmation']}"


async def test_my_payouts_says_how_many_more_there_are(api, fake_bot, fake_guild, booster_member):
    """They were "more pending", which is not a state of a payout any more."""
    one = {"amount": 500, "status": "awaiting_confirmation", "payment_code": CODE, "created_at": "2026-12-27T10:00:00"}
    api.answers["/booster-payments/bot/pending/111"] = (200, {"pending": [one] * 7})
    click = Click(booster_member, guild=fake_guild)

    await OrdersCog.my_payouts.callback(OrdersCog(fake_bot), click)

    assert "*...and 2 more*" in [field.value for field in click.said[0]["embed"].fields]


@pytest.mark.parametrize("answer", [DOWN, (500, {"detail": "Internal error"})], ids=["no connection", "error"])
async def test_my_payouts_does_not_say_that_there_are_none_when_it_could_not_read_them(
    answer, api, fake_bot, fake_guild, booster_member,
):
    api.answers["/booster-payments/bot/pending/111"] = answer
    click = Click(booster_member, guild=fake_guild)

    await OrdersCog.my_payouts.callback(OrdersCog(fake_bot), click)

    assert [(said["content"], "embed" in said) for said in click.said] == [
        ("The server does not answer. Try again, or use the website.", False),
    ]


async def test_my_payouts_says_that_there_are_none(api, fake_bot, fake_guild, booster_member):
    api.answers["/booster-payments/bot/pending/111"] = (200, {"pending": []})
    click = Click(booster_member, guild=fake_guild)

    await OrdersCog.my_payouts.callback(OrdersCog(fake_bot), click)

    assert click.said[0]["content"].startswith("No payout waits for you.")


PAID = (200, {"success": True, "amount": 86666, "orders_updated": 1, "all_confirmed": True})


async def buttons_of_the_payout(api, channel, who) -> tuple:
    """The ones that they get when they press the one of the ticket: to confirm it, and to say that the amount is wrong."""
    api.answers["/booster-payments/bot/pending/111"] = pending()
    shown, = (await press(channel.sent[0], who, channel)).said
    return tuple(shown["view"].children)


REFUSALS = pytest.mark.parametrize(
    "error", [discord_down, forbidden, lambda: aiohttp.ClientConnectionError("no route")],
    ids=["down", "not allowed", "no connection"],
)


@pytest.mark.parametrize("broken", ["the private answer", "the ticket", "the button"])
@REFUSALS
async def test_a_confirmed_payout_is_told_whatever_discord_refuses(
    broken, error, api, fake_bot, fake_guild, tickets, booster_member, monkeypatch,
):
    """It is saved. They read that there was an error and to use /confirm-payout, which said that the code was wrong."""
    solo, closing = tickets[1], []
    fake_bot.cogs["BoosterCog"] = SimpleNamespace(close_ended_tickets_soon=closing.append)
    await start_payout()
    confirm, _ = await buttons_of_the_payout(api, solo, booster_member)
    api.answers["/booster-payments/bot/confirm"] = PAID
    click = Click(booster_member, solo)

    async def refuse(*args, **kwargs):
        raise error()

    what, name = {
        "the private answer": (click.followup, "send"), "the ticket": (solo, "send"),
        "the button": (click, "edit_original_response"),
    }[broken]
    monkeypatch.setattr(what, name, refuse)

    await confirm.callback(click)

    told = [said["content"] for said in click.said]
    assert told == ([] if broken == "the private answer" else ["Your payout is confirmed."])
    receipts = [message.embed.title for message in solo.sent[1:]]
    assert receipts == ([] if broken == "the ticket" else ["✅ Payout Confirmed"])
    assert [edit["view"].children[0].label for edit in click.edits] == (
        [] if broken == "the button" else ["Payout Confirmed"]
    )
    assert closing == [fake_guild]  # it was the last payout of the order: its ticket ends all the same


async def test_pressing_again_says_that_it_is_confirmed_and_repeats_nothing_in_the_ticket(
    api, fake_bot, fake_guild, tickets, booster_member,
):
    """Two quick presses, or Discord refused the first answer. The rest of the ticket already read the receipt."""
    solo, closing = tickets[1], []
    fake_bot.cogs["BoosterCog"] = SimpleNamespace(close_ended_tickets_soon=closing.append)
    await start_payout()
    confirm, _ = await buttons_of_the_payout(api, solo, booster_member)
    api.answers["/booster-payments/bot/confirm"] = (200, {**PAID[1], "already_confirmed": True})
    click = Click(booster_member, solo)

    await confirm.callback(click)

    assert [said["content"] for said in click.said] == ["Your payout is confirmed."]
    assert click.edits[0]["view"].children[0].disabled and len(solo.sent) == 1
    assert closing == [fake_guild]


@pytest.fixture
def confirm_payout(api, fake_bot, fake_guild, booster_member):
    """/confirm-payout. Discord refuses the first messages of the answer that the case says."""
    async def run(refused=0, error=discord_down) -> Click:
        click = Click(booster_member, guild=fake_guild)
        send, tries = click.followup.send, []

        async def followup(*args, **kwargs):
            tries.append(kwargs)
            if len(tries) <= refused:
                raise error()
            await send(*args, **kwargs)

        click.followup.send = followup
        await PaymentsCog.confirm_payout.callback(PaymentsCog(fake_bot), click, CODE)
        return click
    return run


@REFUSALS
async def test_the_command_says_that_it_is_confirmed_when_discord_refuses_the_first_answer(error, api, confirm_payout):
    api.answers["/booster-payments/bot/confirm"] = PAID

    click = await confirm_payout(1, error)

    assert [said["content"] for said in click.said] == ["You confirmed 86,666g, of 1 order."]


@REFUSALS
async def test_the_command_does_not_ask_to_try_again_what_is_done(error, api, confirm_payout):
    """An error that leaves the command makes the bot say "Something went wrong. Please try again."."""
    api.answers["/booster-payments/bot/confirm"] = PAID

    assert (await confirm_payout(2, error)).said == []


MISMATCH = "This payout no longer matches what is owed for its orders. An admin has to check it"


@pytest.mark.parametrize("answer, title, text", [
    (DOWN, None, "The server does not answer. Try again, or use the website."),
    ((500, {"detail": "Internal error"}), None, "The server does not answer. Try again, or use the website."),
    ((200, {"success": False, "error": "No payout has this code"}), "Confirm Payout", "No payout has this code"),
    ((409, {"detail": MISMATCH}), "Confirm Payout", MISMATCH),  # trying again later changes nothing
    (PAID, "✅ Payout Confirmed", "You confirmed 86,666g, of 1 order."),
], ids=["no connection", "error", "a wrong code", "refused with a reason", "confirmed"])
async def test_the_command_says_what_went_wrong(answer, title, text, api, confirm_payout):
    api.answers["/booster-payments/bot/confirm"] = answer

    said, = (await confirm_payout()).said
    assert ((said["embed"].title, said["embed"].description) if title else (None, said["content"])) == (title, text)


@every_ticket
@pytest.mark.parametrize("is_old", [False, True], ids=["from the button of the ticket", "from the one that a ticket of before has"])
async def test_the_receipt_says_that_they_have_it_and_not_how_much(is_old, which, api, tickets, booster_member):
    channel = tickets[which]
    await start_payout()
    button, _ = views.PayoutConfirmView(CODE, "111").children if is_old else await buttons_of_the_payout(api, channel, booster_member)
    api.answers["/booster-payments/bot/confirm"] = PAID
    click = Click(booster_member, channel)

    await button.callback(click)

    assert channel.sent[-1].embed.description == "<@111> has confirmed their payout."
    assert click.said[-1]["content"] == "Your payout is confirmed."
    assert click.edits[-1]["view"].children[0].disabled  # also where only they see the button
    assert not any(secret in everything(channel) for secret in OF_THE_BOOSTER)


async def test_a_receipt_of_the_web_does_not_either(api, tickets, booster_member):
    assert await hook(
        webhook_handlers.handle_payment_confirmed, booster_discord_id="111", amount=86666, payment_code=CODE,
        order_numbers=[NUMBER, "WOW-0002"],
    ) == 200

    for channel in tickets:
        assert channel.sent[0].embed.description == "<@111> has confirmed their payout."
        assert not any(secret in everything(channel) for secret in OF_THE_BOOSTER)
    assert embed_fields(booster_member.dms[0]["embed"])["Amount"] == "86,666g"


async def test_the_buttons_work_after_a_restart(monkeypatch):
    """Discord only gives back their id: the bot has to know the two kinds when it starts."""
    import main

    monkeypatch.setattr(main, "BackendAPIClient", lambda **kwargs: AsyncMock())
    starting = MagicMock(load_extension=AsyncMock())
    await type(main.bot).load_components(starting)

    known = {call.args[0] for call in starting.add_dynamic_items.call_args_list}
    assert {views.PayoutConfirmButton, views.PayoutShowButton} <= known
    assert re.fullmatch(views.PayoutShowButton.__discord_ui_compiled_template__, f"payout:show:{PAYMENT}:111")
