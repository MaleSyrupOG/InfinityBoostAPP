"""What the bot says by itself, and what it leaves to the backend, which tells each one once whoever did it.

Covers:
- No command writes in private to the customer or the booster what the backend tells them already
- The private messages of the backend: the look of each one, where it leads, and what happens when Discord refuses it
- An order made in Discord whose payment ticket cannot be opened is told to the backend
- The ticket shows the stages of both sides
- What the backend tells the admins is once in Discord: in the ticket where the customer paid, or in the channel of their alerts
- A payout: its messages come when the gold was sent, say why it cannot be confirmed, and take that the amount is wrong. An advertiser has the
  one of a booster, only in private and with the page where they confirm it
- A long text of a dispute does not lose its message, nor leaves its channel for ever

Who hears what of each event is in backend/tests/test_who_hears.py.
"""
import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import pytest

import looks
import webhook_handlers
from cogs.admin import AdminCog
from cogs.advertiser import BookOrderModal
from cogs.orders import CustomOrderModal, OrdersCog
from cogs.payments import PaymentsCog
from cogs.tickets import BoosterCog
from tests.fakes import FakeChannel, embed_fields, fill, forbidden
from tests.test_admin_commands import COMMANDS, boss, run  # noqa: F401  fixtures
from tests.test_admin_commands import api as admin_api  # noqa: F401
from tests.test_check_orders import listing
from tests.test_gold_windows import GOLD
from tests.test_schedule import backend, interact, open_form  # noqa: F401  fixtures
from tests.test_team_invitations import guest  # noqa: F401
from tests.test_team_money import (  # noqa: F401  most of them are fixtures
    CODE, DOWN, NUMBER, Click, api, buttons_of_the_payout, dispute, everything, pending, press, start_payout, tickets,
)

PRESENT = {"order_number": NUMBER, "status": "in_progress"}


async def ask(handler, **body) -> tuple[int, dict]:
    """What the backend sends to a webhook of the bot, and what it answers."""
    async def read():
        return body

    answer = await handler(SimpleNamespace(headers={"X-Bot-Key": "test-key"}, json=read))
    return answer.status, json.loads(answer.body)


# --------------------------------------------------------------------- what the bot leaves to the backend


DONE = {
    "assign": (AdminCog.assign_booster, ("patch", "/bot/orders/WOW-0001"), {"success": True, **PRESENT}),
    "confirm, whole": (AdminCog.confirm_payment, ("post", "/bot/transactions"), {
        "transaction_id": "t-12345678", "gold_paid": 5000, "total_gold": 5000, "fully_paid": True, "order_status": "confirmed",
    }),
    "confirm, a part": (AdminCog.confirm_payment, ("post", "/bot/transactions"), {
        "transaction_id": "t-12345678", "gold_paid": 5000, "total_gold": 9000, "fully_paid": False, "order_status": "pending",
    }),
    "setprice": (AdminCog.set_price, ("patch", "/bot/orders/WOW-0001"), {"success": True, **PRESENT}),
    "payout": (AdminCog.record_payout, ("post", "/bot/transactions"), {"transaction_id": "t-12345678"}),
    "cancel": (AdminCog.cancel_order, ("patch", "/bot/orders/WOW-0001"), {"success": True, **PRESENT}),
    "complete": (AdminCog.complete_order, ("patch", "/bot/orders/WOW-0001"), {"success": True, **PRESENT}),
}


@pytest.mark.parametrize("what", DONE)
async def test_no_command_of_an_admin_repeats_the_message_of_the_backend(
    what, admin_api, run, fake_guild, make_order, booster_member, customer_member,  # noqa: F811
):
    command, asked, answer = DONE[what]
    status = "pending" if what in ("setprice", "confirm, whole", "confirm, a part") else "in_progress"
    admin_api.answers["/bot/orders/WOW-0001"] = (200, make_order(
        status=status, booster_discord_id="111", discord_channel_id="77",
    ))
    admin_api.answers[asked] = (200, answer)
    admin_api.answers["get", "/bot/orders/WOW-0001/gold"] = (200, {**GOLD, "gold_paid": 0, "status": status})
    admin_api.answers["get", "/bot/transactions/WOW-0001"] = (200, {"order_number": NUMBER, "boosters_earn": 65000, "transactions": []})
    args = COMMANDS[command][0]

    said, in_the_ticket = await run(command, *((NUMBER, booster_member) if what == "assign" else args))

    assert len(said) == 1 and isinstance(said[0], discord.Embed)  # the admin reads that it is done
    assert booster_member.dms == customer_member.dms == []
    # The ticket is where the customer pays: the new price is there too, and it calls them.
    assert bool(in_the_ticket) is (what == "setprice")


@pytest.fixture
def work(fake_bot, fake_api, fake_guild, booster_cog, booster_member, make_order):
    """A booster uses one of their commands for an order that has its ticket. Tells what the ticket reads."""
    ticket = fake_guild.add_channel(FakeChannel(70, "order-wow-0001"))
    fake_api.responses["get_order"] = make_order(status="in_progress", discord_channel_id="70", booster_discord_id="111")

    async def use(command, *args, **kwargs):
        click = Click(booster_member, guild=fake_guild)
        await command.callback(booster_cog, click, NUMBER, *args, **kwargs)
        return ticket, [said["content"] for said in click.said]
    return use


async def test_a_stage_moved_in_discord_is_written_by_its_notice(work, fake_api, customer_member):
    """/booster track wrote it, and a stage moved on the web was not in the ticket."""
    fake_api.responses["move_stage"] = {"success": True}

    ticket, said = await work(BoosterCog.update_track, SimpleNamespace(value="preparing"))

    assert ticket.sent == [] and customer_member.dms == []
    assert "is at a new stage: **⚙️ Preparing**" in said[0]


async def test_what_a_booster_writes_is_in_the_ticket_and_the_backend_tells_the_customer(work, fake_api, customer_member):
    fake_api.responses["post_progress"] = {"success": True}

    ticket, _ = await work(BoosterCog.post_progress, "Second boss down", 40)

    written, = ticket.sent
    assert written.embed.description == "Second boss down" and customer_member.dms == []


async def test_an_order_paid_after_its_booster_was_named_starts_with_one_message(
    booster_cog, fake_api, make_order, booster_member, customer_member,
):
    """The booster gets the ticket that the bot has just opened, and the backend tells the customer that it starts."""
    order = make_order(status="confirmed", booster_id="b-1", booster_discord_id="111")
    fake_api.responses["list_orders"] = listing(confirmed=[order])
    fake_api.responses["get_order"] = {**order, "status": "in_progress"}

    await booster_cog.check_orders_task.coro(booster_cog)

    assert [dm["embed"].title for dm in booster_member.dms] == ["🎯 Order Ready to Start"]
    assert "Ticket" in embed_fields(booster_member.dms[0]["embed"]) and customer_member.dms == []


# ------------------------------------------------------------------------- the private messages of the backend


async def notify(status: str, **more) -> tuple[int, dict]:
    return await ask(webhook_handlers.handle_notification, **{
        "discord_id": "222", "title": "Something", "message": "It happened", "order_number": NUMBER, "status": status,
        "service_name": "Mythic+ 10", "url": "/lookup?order=WOW-0001", **more,
    })


@pytest.mark.parametrize("status", ["confirmed", "in_progress"])
async def test_a_change_of_the_order_has_the_look_of_its_status(status, api, customer_member):  # noqa: F811
    assert await notify(status) == (200, {"success": True, "delivered": True})

    embed = customer_member.dms[0]["embed"]
    assert (embed.title, embed.color) == (f"{looks.ORDER[status].icon} Something", looks.ORDER[status].color)


async def test_a_refused_payment_stands_out(api, customer_member):  # noqa: F811
    await notify("payment_rejected")

    assert customer_member.dms[0]["embed"].color == discord.Color.red()


@pytest.mark.parametrize("status", sorted(looks.NOTICES))
async def test_every_other_notice_has_its_own_icon(status, api, customer_member):  # noqa: F811
    await notify(status)

    icon, color = looks.NOTICES[status]
    embed = customer_member.dms[0]["embed"]
    assert (embed.title, embed.color) == (f"{icon} Something", color) and icon != "\U0001f514"


async def test_a_notice_leads_to_its_page(api, customer_member):  # noqa: F811
    await notify("confirmed")
    await notify("referral_reward", order_number=None, service_name=None, url=None)

    first, second = [embed_fields(dm["embed"]) for dm in customer_member.dms]
    assert first == {
        "Order": NUMBER, "Service": "Mythic+ 10", "On the Website": "[The page of the order](https://app.test/lookup?order=WOW-0001)",
    }
    assert second == {}


async def test_a_payout_by_hand_says_all_of_it_and_leads_nowhere(api, booster_member):  # noqa: F811
    """No page of theirs has it, and whoever has left the boosters since could not open one."""
    await ask(webhook_handlers.handle_booster_payout, booster_discord_id="111", order_number=NUMBER, gold_amount=5000,
              character_received="Alt", realm_received="Draenor", service_name="Mythic+ 10")

    sent, = booster_member.dms
    assert NUMBER in sent["embed"].description
    assert embed_fields(sent["embed"]) == {"Amount": "5,000g", "Sent To": "Alt-Draenor", "Service": "Mythic+ 10"}


@pytest.mark.parametrize("arrives", [True, False])
async def test_the_backend_knows_what_discord_did_not_deliver(  # noqa: F811
    arrives, api, customer_member, booster_member, fake_guild, monkeypatch,
):
    """It answered `success` alone, and the backend wrote down that they had been told."""
    monkeypatch.setattr(webhook_handlers.Config, "SLA_ALERT_CHANNEL_ID", 60)
    fake_guild.add_channel(FakeChannel(60, "alerts"))
    customer_member.add_roles = AsyncMock()
    customer_member.dm_error = booster_member.dm_error = None if arrives else forbidden()
    late = {"order_number": NUMBER, "booster_discord_id": "111", "booster_name": "Ana", "service_name": "M+"}
    says = {"title": f"Order {NUMBER} Is Almost Late", "message": "Ana has not started it after 1h", "for_booster": "You have not started it"}

    answers = [
        await notify("confirmed"),
        await ask(webhook_handlers.handle_order_complete, order_number=NUMBER, customer_discord_id="222", service_name="M+"),
        await ask(webhook_handlers.handle_booster_payout, booster_discord_id="111", order_number=NUMBER, gold_amount=5,
                  character_received="Alt", realm_received="Draenor"),
        await ask(webhook_handlers.handle_payment_initiated, booster_discord_id="111", amount=5, payment_code=CODE,
                  payment_id="p-1", order_numbers=[]),
        await ask(webhook_handlers.handle_advertiser_payout_sent, discord_id="111", amount=5, payment_code=CODE),
        await ask(webhook_handlers.handle_payment_confirmed, booster_discord_id="111", amount=5, payment_code=CODE),
        await ask(webhook_handlers.handle_payout_confirmed_admin, admin_discord_id="222", amount=5, payment_code=CODE),
        await ask(webhook_handlers.handle_payment_flagged, admin_discord_id="222", amount=5, payment_code=CODE, reason="Less"),
        await ask(webhook_handlers.handle_new_review, booster_discord_id="111", order_number=NUMBER, rating=4),
        await ask(webhook_handlers.handle_payment_stale, booster_discord_id="111", amount=5, payment_code=CODE, hours_stale=30),
        await ask(webhook_handlers.handle_sla_alert, **late, **says, breach_type="start", alert_status="warning"),
        await ask(webhook_handlers.handle_stuck_order, **late, status="in_progress", hours_stuck=30),
        await ask(webhook_handlers.handle_review_reminder, customer_discord_id="222", order_number=NUMBER, service_name="M+"),
        *[await ask(result, discord_id="222", approved=approved) for approved in (True, False) for result in (
            webhook_handlers.handle_application_result, webhook_handlers.handle_advertiser_application_result,
        )],
    ]

    assert answers == [(200, {"success": True, "delivered": arrives})] * 17
    assert bool(customer_member.dms and booster_member.dms) is arrives


async def test_an_alert_that_only_one_of_the_two_gets_was_not_delivered(api, customer_member, booster_member):  # noqa: F811
    booster_member.dm_error = forbidden()

    status, answer = await ask(
        webhook_handlers.handle_payment_stale, booster_discord_id="111", admin_discord_id="222", amount=5, payment_code=CODE,
        hours_stale=30,
    )

    assert (status, answer["delivered"], len(customer_member.dms)) == (200, False, 1)


# --------------------------------------------------------------------------------------------- an order without its ticket


@pytest.fixture
def ordered(open_form, backend, interact, fake_bot, fake_guild):  # noqa: F811
    """Order in each way that there is in Discord. Tells what the bot said to the backend after it."""
    async def order(how: str) -> list[tuple]:
        backend.answers["/bot/orders"] = (200, {
            "order_number": NUMBER, "total_gold": 50000, "status": "pending", "id": "o-1", "advertiser_cut": 7500,
            "commission_rate_display": "15%",
        })
        backend.answers[f"/bot/orders/{NUMBER}/no-ticket"] = (200, {"success": True})
        event, texts = interact(), {
            "character": "Thrall", "realm": "Draenor", "place": "eu:horde",
            "service_description": "A raid", "additional_info": "", "customer_discord_id": "222",
            "character_info": "Thrall - Draenor (EU/Horde)", "total_gold": "50000", "notes": "",
        }
        if how == "/order":
            form = await open_form(OrdersCog.create_order)
        elif how == "/book-order":
            form = BookOrderModal(SimpleNamespace(api=fake_bot.shared_api, bot=fake_bot))
            fake_bot.cogs["OrdersCog"] = OrdersCog(fake_bot)
        else:
            form = CustomOrderModal(OrdersCog(fake_bot))
        fill(form, **{name: value for name, value in texts.items() if isinstance(getattr(form, name, None), discord.ui.Item)})
        await form.on_submit(event)
        paths = [path for path, _ in backend.asked]
        assert "/bot/orders" in paths, event.said
        return paths[paths.index("/bot/orders") + 1:]
    return order


@pytest.mark.parametrize("why", ["Discord refuses it", "it breaks", "it opens"])
@pytest.mark.parametrize("how", ["/order", "/book-order", "a custom request"])
async def test_an_order_of_discord_without_its_ticket_is_told_to_the_backend(how, why, ordered, monkeypatch):
    """The backend asks for the ticket of an order of the web, and knows it. Here it was only in the log of the bot."""
    async def create_payment_ticket(self, **order):
        if why == "it breaks":
            raise KeyError("needs_price")
        return FakeChannel(77, "payment-wow-0001") if why == "it opens" else None

    monkeypatch.setattr(OrdersCog, "create_payment_ticket", create_payment_ticket)

    told = [path for path in await ordered(how) if path.endswith("/no-ticket")]

    assert told == ([] if why == "it opens" else [f"/bot/orders/{NUMBER}/no-ticket"])


# --------------------------------------------------------------------------------------------- the ticket


async def stage(**more) -> tuple[int, dict]:
    return await ask(webhook_handlers.handle_tracking_update, **{
        "customer_discord_id": "222", "order_number": NUMBER, "service_name": "Mythic+ 10", "step_name": "Preparing",
        "step_description": "Getting ready", "step_order": 2, "total_steps": 7, "booster_name": "Ana", "channel_id": "70",
        "moved_by": "Ana", **more,
    })


@pytest.mark.parametrize("moved_by, footer", [("Ana", "By Ana"), (None, "By an admin")])
async def test_the_ticket_shows_the_stage(moved_by, footer, api, tickets, customer_member):  # noqa: F811
    assert await stage(moved_by=moved_by) == (200, {"success": True, "delivered": True})

    written, = tickets[0].sent
    assert written.embed.title == "⚙️ New Stage: Preparing" and embed_fields(written.embed) == {"Order": NUMBER}
    assert written.embed.footer.text == footer
    assert customer_member.dms[0]["embed"].description.endswith("\nGetting ready")


@pytest.mark.parametrize("why", ["closed messages", "nobody to tell"])
async def test_the_ticket_shows_it_also_when_the_customer_cannot_be_told(why, api, tickets, customer_member):  # noqa: F811
    customer_member.dm_error = forbidden() if why == "closed messages" else None

    status, _ = await stage(**({} if why == "closed messages" else {"customer_discord_id": None}))

    assert status == 200 and len(tickets[0].sent) == 1


async def test_a_ticket_that_is_gone_does_not_lose_the_message(api, customer_member):  # noqa: F811
    assert (await stage(channel_id="999"))[0] == 200
    assert len(customer_member.dms) == 1


# --------------------------------------------------------------------------------------------- what the admins read


@pytest.fixture
def alerts(fake_guild, monkeypatch):
    """The channel of their alerts."""
    monkeypatch.setattr(webhook_handlers.Config, "SLA_ALERT_CHANNEL_ID", 60)
    return fake_guild.add_channel(FakeChannel(60, "alerts"))


async def tell_admins(**more) -> tuple[int, dict]:
    return await ask(webhook_handlers.handle_admin_notice, **{
        "title": "Payment Marked as Sent", "message": "Carla says that they sent 5,000g", "url": "/admin/orders/o-1",
        "order_number": NUMBER, "call_admins": True, "ticket": None, **more,
    })


IN_THE_TICKET = {"channel_id": "70", "message": "The customer says that they sent 5,000g"}


async def test_the_channel_of_the_admins_has_the_notice_and_its_page(api, alerts):  # noqa: F811
    assert await tell_admins() == (200, {"success": True, "delivered": True})

    written, = alerts.sent
    assert (written.content, written.embed.title, written.embed.description) == (
        "<@&40>", "Payment Marked as Sent", "Carla says that they sent 5,000g",
    )
    assert embed_fields(written.embed) == {
        "Order": NUMBER, "On the Website": "[The page of the order](https://app.test/admin/orders/o-1)",
    }


async def test_a_notice_that_nobody_waits_for_calls_nobody(api, alerts):  # noqa: F811
    await tell_admins(call_admins=False, order_number=None)

    written, = alerts.sent
    assert written.content is None and "Order" not in embed_fields(written.embed)


async def test_nobody_can_be_mentioned_from_inside_a_notice(api, alerts):  # noqa: F811
    """The subject of a dispute, or a name, is what somebody wrote."""
    await tell_admins(title="@everyone <@222>", message="@everyone <@222> <@&50>")

    written, = alerts.sent
    allowed = written.sent_with["allowed_mentions"].to_dict()
    assert written.content == "<@&40>" and "everyone" not in allowed["parse"] and "users" not in allowed["parse"]


async def test_the_payment_ticket_calls_the_admins(api, tickets, alerts):  # noqa: F811
    """Its customer reads it too. And it is not said again in the channel."""
    assert await tell_admins(ticket=IN_THE_TICKET) == (200, {"success": True, "delivered": True})

    written, = tickets[0].sent
    assert written.content == "<@&40>" and alerts.sent == []
    assert (written.embed.title, written.embed.description) == ("Payment Marked as Sent", "The customer says that they sent 5,000g")
    assert embed_fields(written.embed) == {
        "Order": NUMBER, "On the Website": "For the admins: [The page of the order](https://app.test/admin/orders/o-1)",
    }


@pytest.mark.parametrize("why", ["it is gone", "Discord refuses it"])
async def test_a_notice_whose_ticket_does_not_take_it_is_in_the_channel(why, api, tickets, alerts, monkeypatch):  # noqa: F811
    async def refuse(*args, **kwargs):
        raise forbidden()
    if why == "it is gone":
        tickets[0].deleted = True
    else:
        monkeypatch.setattr(tickets[0], "send", refuse)

    assert await tell_admins(ticket=IN_THE_TICKET) == (200, {"success": True, "delivered": True})

    written, = alerts.sent
    assert written.embed.description == "Carla says that they sent 5,000g"


@pytest.mark.parametrize("why", ["no channel", "no permission"])
async def test_a_notice_that_discord_does_not_take_says_so(why, api, alerts, monkeypatch):  # noqa: F811
    async def refuse(*args, **kwargs):
        raise forbidden()
    monkeypatch.setattr(alerts, "send", refuse)
    if why == "no channel":
        monkeypatch.setattr(webhook_handlers.Config, "SLA_ALERT_CHANNEL_ID", 0)

    assert await tell_admins() == (200, {"success": True, "delivered": False})


async def test_a_notice_for_the_admins_waits_for_a_server_that_is_not_there(api, tickets, alerts, fake_guild):  # noqa: F811
    """In an outage of Discord the bot sees no channel, and they are still there: it is no notice that nobody can read."""
    fake_guild.unavailable = True

    assert (await tell_admins(ticket=IN_THE_TICKET))[0] == 503
    assert tickets[0].sent == alerts.sent == []


async def test_every_alert_is_in_the_channel_of_the_audit_log_without_one_of_its_own(api, fake_guild, monkeypatch):  # noqa: F811
    """As `.env.example` says. The ones of the late orders went nowhere."""
    monkeypatch.setattr(webhook_handlers.Config, "SLA_ALERT_CHANNEL_ID", 0)
    monkeypatch.setattr(webhook_handlers.Config, "AUDIT_LOG_CHANNEL_ID", 61)
    audit = fake_guild.add_channel(FakeChannel(61, "audit"))
    late = {"order_number": NUMBER, "booster_name": "Ana", "service_name": "M+"}

    await tell_admins()
    await ask(webhook_handlers.handle_sla_alert, **late, title="Order Is Late", message="Nobody has taken it", breach_type="assignment", alert_status="warning")
    await ask(webhook_handlers.handle_stuck_order, **late, status="in_progress", hours_stuck=30)
    await ask(webhook_handlers.handle_recovery_scan, flagged_count=3, breakdown={"in_progress": 3}, message="3 orders have not moved")

    assert len(audit.sent) == 4


LATE = {"title": f"Order {NUMBER} Is Late", "service_name": "[BUNDLE] A pack", "breach_type": "start", "alert_status": "breached",
        "order_id": "o-1"}


@pytest.mark.parametrize("status, icon, color", [("warning", "⏰", discord.Color.yellow()), ("critical", "⚠️", discord.Color.orange()), ("breached", "🚨", discord.Color.red())])
async def test_an_order_that_is_late_is_told_in_the_words_of_the_bell(status, icon, color, api, fake_guild, booster_member, monkeypatch):  # noqa: F811
    """It was "SLA BREACHED", said the order and the time twice, and asked the booster to maintain their rating, which it does not change."""
    monkeypatch.setattr(webhook_handlers.Config, "SLA_ALERT_CHANNEL_ID", 60)
    alerts = fake_guild.add_channel(FakeChannel(60, "alerts"))

    answered = await ask(
        webhook_handlers.handle_sla_alert, **{**LATE, "alert_status": status}, order_number=NUMBER, booster_discord_id="111", booster_name="Ana",
        message="Ana has not started it after 2h 5m, and the limit is 2h.", for_booster="You have not started it after 2h 5m, and the limit is 2h.",
    )

    (private,), (public,) = booster_member.dms, alerts.sent
    assert answered == (200, {"success": True, "delivered": True})
    assert [(one.title, one.color) for one in (private["embed"], public.embed)] == [(f"{icon} Order {NUMBER} Is Late", color)] * 2
    assert private["embed"].description == "You have not started it after 2h 5m, and the limit is 2h."
    assert public.embed.description == "Ana has not started it after 2h 5m, and the limit is 2h."
    assert embed_fields(private["embed"]) == {
        "Service": "[BUNDLE] A pack", "On the Website": f"[My Orders]({webhook_handlers.Config.FRONTEND_URL}/booster/orders)"}
    assert embed_fields(public.embed) == {
        "Service": "[BUNDLE] A pack", "Booster": "Ana", "On the Website": "[The page of the order](https://app.test/admin/orders/o-1)"}
    for embed in (private["embed"], public.embed):
        assert embed.footer.text is None and "SLA" not in str(embed.to_dict())


async def test_an_order_that_nobody_has_is_only_told_to_the_admins(api, fake_guild, monkeypatch):  # noqa: F811
    monkeypatch.setattr(webhook_handlers.Config, "SLA_ALERT_CHANNEL_ID", 60)
    alerts = fake_guild.add_channel(FakeChannel(60, "alerts"))

    await ask(webhook_handlers.handle_sla_alert, **{**LATE, "breach_type": "assignment"}, order_number=NUMBER, booster_discord_id=None, booster_name=None,
              message="Nobody has taken it after 2h, and the limit is 1h.", for_booster=None)

    (public,) = alerts.sent
    assert "Booster" not in embed_fields(public.embed) and public.embed.description == "Nobody has taken it after 2h, and the limit is 1h."


async def test_the_ticket_says_that_it_will_be_deleted(api, tickets, fake_bot, fake_guild):  # noqa: F811
    """It said archived, and it is deleted."""
    fake_bot.guilds = [fake_guild]
    await ask(webhook_handlers.handle_order_complete, order_number=NUMBER, customer_discord_id="222", service_name="M+",
              discord_channel_id="70")

    said = tickets[0].sent[0].embed.description
    assert "and then it is deleted" in said and "archived" not in said


# --------------------------------------------------------------------------------------------- the payouts


async def test_a_payout_is_told_as_sent_and_not_who_sent_it(api, tickets, booster_member):  # noqa: F811
    group, solo = tickets
    await start_payout()

    private, = booster_member.dms
    for text in (str(private["embed"].to_dict()), everything(solo), everything(group)):
        assert "Payout Sent" in text and "Initiated" not in text and "Boss" not in text


SAYS = "The gold of your payout has been sent, in place of the one of 12,000g. Its code had run out, so it has a new one, and no other works."


@pytest.mark.parametrize("character", ["Vaultalt-Draenor", None])
@pytest.mark.parametrize("kind", ["booster", "advertiser"])
async def test_who_gets_a_payout_reads_how_much_which_character_and_how_to_confirm_it(kind, character, api, tickets, booster_member):  # noqa: F811
    """The same for the two. The ticket of an order is of its customer too, so the code of its advertiser is not there."""
    sent = {"title": "New Payout Code", "says": SAYS, "amount": 86_666, "payment_code": CODE, "character": character, "order_numbers": [NUMBER, "WOW-0002"]}
    if kind == "booster":
        assert await start_payout(**sent) == 200
    else:
        assert await ask(webhook_handlers.handle_advertiser_payout_sent, discord_id="111", **sent) == (200, {"success": True, "delivered": True})

    private, = booster_member.dms
    embed = private["embed"]
    assert (embed.title, embed.description, embed.color) == ("💰 New Payout Code", SAYS, looks.NOTICES["payout_started"][1])
    how, page = (f"use `/confirm-payout {CODE}`, or confirm it on the website.", "[Earnings](https://app.test/booster/earnings)") if kind == "booster" \
        else ("write this code in Payouts, on the website.", "[Payouts](https://app.test/advertiser/earnings)")
    assert list(embed_fields(embed).items()) == [
        ("Amount", "86,666g"), *([("Sent To", character)] if character else []), ("Payout Code", f"`{CODE}`"), ("Orders", f"{NUMBER}, WOW-0002"),
        ("Confirm Payout", f"Once you have the gold, {how}"), ("On the Website", page),
    ]
    if kind == "advertiser":
        assert [channel.sent for channel in tickets] == [[], []] and api.asked == []


@pytest.mark.parametrize("body, status", [({"discord_id": ""}, 400), ({"discord_id": "everybody"}, 400), ({"discord_id": "111", "amount": None}, 500)])
async def test_the_payout_of_an_advertiser_goes_to_nobody_else(body, status, api, booster_member):  # noqa: F811
    answer = await ask(webhook_handlers.handle_advertiser_payout_sent, **{"amount": 5, "payment_code": CODE, **body})

    assert answer[0] == status and booster_member.dms == []


NOT_SENT = "The gold of this payout has not been sent yet. You will get a message when it is on its way"


async def test_the_button_and_the_command_say_why_a_payout_cannot_be_confirmed(
    api, tickets, booster_member, fake_bot, fake_guild,  # noqa: F811
):
    """The command blamed the code, also when it was right."""
    await start_payout()
    confirm, _ = await buttons_of_the_payout(api, tickets[1], booster_member)
    api.answers["/booster-payments/bot/confirm"] = (200, {"success": False, "error": NOT_SENT})

    clicked = Click(booster_member, tickets[1])
    await confirm.callback(clicked)
    typed = Click(booster_member, guild=fake_guild)
    await PaymentsCog.confirm_payout.callback(PaymentsCog(fake_bot), typed, CODE)

    assert clicked.said[0]["content"] == f"{NOT_SENT}"
    assert typed.said[0]["embed"].description == NOT_SENT


async def test_a_payout_that_is_not_sent_yet_has_nothing_to_confirm(api, tickets, booster_member):  # noqa: F811
    await start_payout()
    api.answers["/booster-payments/bot/pending/111"] = pending(status="pending")

    click = await press(tickets[0].sent[0], booster_member, tickets[0])

    assert [(said["content"], "view" in said) for said in click.said] == [(
        "An admin is preparing this payout. You confirm it once the gold has been sent.", False,
    )]


@pytest.fixture
def wrong(api, tickets, booster_member):  # noqa: F811
    """Press "Amount Is Wrong" in what the ticket shows to the booster, and write why. Tells what the booster reads."""
    async def say(who=booster_member, reason="I got 80,000g"):
        await start_payout()
        solo, modals, said = tickets[1], [], []
        _, button = await buttons_of_the_payout(api, solo, booster_member)

        async def send_modal(modal):
            modals.append(modal)

        async def send(content=None, **kwargs):
            assert kwargs.get("ephemeral")
            said.append(content)

        async def defer(**kwargs):
            pass

        click = SimpleNamespace(
            user=who, channel=solo, response=SimpleNamespace(send_modal=send_modal, send_message=send, defer=defer),
            followup=SimpleNamespace(send=send),
        )
        await button.callback(click)
        for modal in modals:
            modal.reason._value = reason
            await modal.on_submit(click)
        return said
    return say


async def test_a_booster_says_in_discord_that_the_amount_is_wrong(wrong, api):  # noqa: F811
    api.answers["/booster-payments/bot/flag"] = (200, {"message": "The amount is marked as wrong"})

    assert await wrong() == ["An admin will look at it. Confirm the payout when the gold is right."]

    assert [body for method, path, body, _ in api.asked if path == "/booster-payments/bot/flag"] == [
        {"discord_id": "111", "payment_code": CODE, "reason": "I got 80,000g"},
    ]


@pytest.mark.parametrize("answer, text", [
    ((400, {"detail": "You have already said that this amount is wrong. An admin is looking at it"}),
     "You have already said that this amount is wrong. An admin is looking at it"),
    (DOWN, "The admins do not know it yet. The server does not answer. Try again, or use the website."),
])
async def test_a_wrong_amount_that_is_not_taken_says_why(answer, text, wrong, api):  # noqa: F811
    api.answers["/booster-payments/bot/flag"] = answer

    assert await wrong() == [text]


async def test_only_who_is_paid_can_say_it(wrong, api, guest):  # noqa: F811
    assert await wrong(who=guest) == ["This payout is not yours."]
    assert [path for _, path, _, _ in api.asked if "flag" in path] == []


async def test_the_admin_reads_what_can_be_done_with_a_wrong_amount(api, customer_member):  # noqa: F811
    """It said to cancel the payout, and once the gold was sent the web does not let anybody do it."""
    await ask(webhook_handlers.handle_payment_flagged, admin_discord_id="222", booster_name="Ana", amount=86666,
              payment_code=CODE, reason="I got 80,000g")

    said = customer_member.dms[0]["embed"]
    assert embed_fields(said)["Reason"] == "I got 80,000g" and "cannot be cancelled any more" in said.description
    assert "Talk to the booster" in said.description


# -------------------------------------------------------------------------------------------- the disputes


LONG = "Everything went wrong. " * 217 + "The end."  # 4999 characters: the API takes 5000


async def resolved(**more) -> tuple[int, dict]:
    return await ask(webhook_handlers.handle_dispute_resolved, **{
        "dispute_id": "d-1", "discord_channel_id": "70", "customer_discord_id": "222", "booster_discord_id": "111", "order_number": NUMBER,
        "resolution_type": "booster_warning", "resolution_notes": LONG, "refund_amount": 5000, **more,
    })


async def finish(channel) -> None:
    """Whatever the bot left for later."""
    for _ in range(5):
        await asyncio.sleep(0)


def fits(embed: discord.Embed) -> bool:
    """What Discord takes: a longer text loses the whole message."""
    return len(embed.description or "") <= 4096 and all(len(field.value) <= 1024 for field in embed.fields) and len(embed) <= 6000


async def test_a_long_explanation_reaches_everybody_and_the_channel_closes(  # noqa: F811
    api, tickets, customer_member, booster_member,
):
    assert await resolved() == (200, {"success": True, "delivered": True})
    await finish(tickets[0])

    for embed in (customer_member.dms[0]["embed"], booster_member.dms[0]["embed"], tickets[0].sent[0].embed):
        assert fits(embed) and "Everything went wrong." in str(embed.to_dict())
        assert "https://app.test/disputes?dispute=d-1" in str(embed.to_dict())  # with the rest
    assert embed_fields(customer_member.dms[0]["embed"])["Refund Amount"] == "5,000g"
    assert tickets[0].deleted


async def test_what_goes_back_of_a_seat_is_only_for_its_customer(api, tickets, customer_member):  # noqa: F811
    """The boosters of its run read the channel, and not what each customer paid."""
    says = "50,000g goes back to you when RUN-12 is closed."

    await resolved(resolution_type="partial_refund", resolution_notes="We looked at it", refund_amount=None, for_customer=says)
    await finish(tickets[0])

    assert embed_fields(customer_member.dms[0]["embed"]) == {"Resolution": "Partial Refund", "Refund": says}
    assert "50,000" not in str(tickets[0].sent[0].embed.to_dict())


async def test_the_customer_reads_once_what_goes_back_and_how(api, tickets, customer_member):  # noqa: F811
    """The channel has the whole amount. With what it goes back is for who paid it."""
    says = "100,000g goes back to you. A dispute decided it. An admin gives you 60,000g in the game. 40,000g of balance is in your account again."

    await resolved(resolution_type="full_refund", resolution_notes="We looked at it", refund_amount=100_000, for_customer=says)
    await finish(tickets[0])

    assert embed_fields(customer_member.dms[0]["embed"]) == {"Resolution": "Full Refund", "Refund": says}
    assert embed_fields(tickets[0].sent[0].embed)["Refund Amount"] == "100,000g"
    assert "balance" not in str(tickets[0].sent[0].embed.to_dict())


async def test_a_warning_says_what_it_is_and_no_suspension(api, tickets, booster_member):  # noqa: F811
    """A dispute suspends nobody. Whoever is suspended is so in Users, and the ban says it."""
    await resolved(resolution_notes="They came late")
    await finish(tickets[0])

    theirs = booster_member.dms[0]["embed"]
    assert theirs.title == "⚠️ You Have a Warning" and "They came late" in theirs.description and "uspen" not in str(theirs.to_dict())


async def test_the_channel_of_a_dispute_says_no_priority(dispute, fake_guild):  # noqa: F811
    """Nobody chooses it."""
    assert await dispute("111") == 200

    opened, _ = fake_guild.created[0]["channel"].sent
    assert "Priority" not in embed_fields(opened.embed) and opened.embed.color == discord.Color.blue()


async def test_the_channel_closes_also_when_discord_refuses_its_message(api, tickets, monkeypatch):  # noqa: F811
    async def refuse(*args, **kwargs):
        raise forbidden()

    monkeypatch.setattr(tickets[0], "send", refuse)

    await resolved(resolution_notes="Short")
    await finish(tickets[0])

    assert tickets[0].deleted


async def test_the_end_of_a_dispute_opens_it_on_the_web(api, tickets, customer_member, booster_member):  # noqa: F811
    """Its channel is deleted, so this message is what they keep. A short explanation is whole, and there is no rest to read."""
    await resolved(resolution_notes="They talked about it")
    await finish(tickets[0])

    for embed in (customer_member.dms[0]["embed"], booster_member.dms[0]["embed"], tickets[0].sent[0].embed):
        assert embed.url == "https://app.test/disputes?dispute=d-1"
        assert "They talked about it" in embed.description and "Read the rest" not in embed.description
    assert tickets[0].sent[-1].embed.description == "This dispute has been resolved by an admin.\n\nThey talked about it"


async def test_a_long_dispute_opens_its_channel_with_its_message(dispute, fake_guild):  # noqa: F811
    """The channel was created empty, and the backend did not know which one it was."""
    assert await dispute("111", description=LONG) == 200

    channel, = fake_guild.created
    opened, _ = channel["channel"].sent
    assert fits(opened.embed) and "https://app.test/disputes?dispute=d-1" in opened.embed.description


async def test_the_channel_of_a_dispute_opens_it_on_the_web(dispute, fake_guild):  # noqa: F811
    """For whoever is in it, and for the admins who settle it: the page of each one is behind the same address."""
    assert await dispute("111") == 200

    channel, = fake_guild.created
    opened, _ = channel["channel"].sent
    assert opened.embed.url == "https://app.test/disputes?dispute=d-1"
