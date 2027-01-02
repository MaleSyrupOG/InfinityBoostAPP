"""What each one reads of the gold that an advertiser collects, and the reminder of the ones who are late.

Covers:
- The advertiser reads what to hand over, to whom, with which code and until when. The customer, where their gold is, and never what
  the advertiser keeps
- Whoever hears that somebody else is paid now reads what to do if they had paid already
- The debt is said with the sum of all of their orders
- The daily reminder: after a day and not before, once a day, also after a restart, with what each one says of that gold. The
  advertiser hears it too until they say that they handed it over
- The customers who wait for their gold, of any cancelled order

Which events there are, and who hears each one, is the table of test_who_hears.py.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from fastapi import BackgroundTasks
from sqlalchemy import func, select

from app.models.audit import AuditAction, AuditLog
from app.models.order import AssemblyStatus, Order, OrderStatus, OrderTransitionHistory
from app.models.transaction import Transaction, TransactionType
from app.services import email_service, owed_gold
from app.wording import time_mark
from tests.test_roll_expiry import _now
from tests.test_team_invitations import _pushed, as_user, pages, person, pushes  # noqa: F401  fixtures
from tests.test_who_hears import (  # noqa: F401  most of them are fixtures
    ARRIVED, ENDED, HANDED_OVER, PLAYING, TO_COLLECT, WITH_THEM, _collected, _do, _hand_over, _in_discord, _messages_of, _on_their_way, _pay,
    _says, _status, _take_off, emails, people, told, world,
)

pytestmark = pytest.mark.asyncio(loop_scope="session")


def _when(at: datetime) -> str:
    return time_mark(at)


@pytest.fixture
def reads(db_session, people):  # noqa: F811
    """The last thing that somebody was told in the bell."""
    async def last(name: str) -> str:
        return (await _messages_of(db_session, getattr(people, name)))[-1]
    return last


# ------------------------------------------------------------------------------------------------- the texts


async def test_the_advertiser_reads_what_to_hand_over(world, reads, told):  # noqa: F811
    w = await world(**TO_COLLECT)

    await _do(_says("submit-payment", "customer")["web"], w)

    before = _when(w.order.payment_submitted_at + timedelta(hours=24))
    assert await reads("advertiser") == (
        f"Carla says that they paid you for order {w.number}. Hand over 85,000g before {before}. Trade it to Goldvault-Draenor (EU Horde) and "
        f"whisper the code {w.order.verification_code}, or mail it with the code as the subject. You keep 15,000g: it is your commission. "
        "If they did not pay you, tell an admin with /ticket in Discord.")
    private, = told.of("notification")
    assert (private["status"], private["url"]) == ("hand_over", f"/lookup?order={w.number}")


async def test_of_a_cancelled_order_they_hand_over_everything(world, reads):  # noqa: F811
    w = await world(**{**TO_COLLECT, **ENDED})

    await _do(_collected("paid"), w)

    text = await reads("advertiser")
    assert text.startswith(f"An admin wrote down that Carla paid you for order {w.number}. It was cancelled, so its customer gets everything "
                           "back. Hand over all 100,000g before ")
    assert "If you keep your 15,000g, you owe them, and they come off your next commissions." in text


async def test_without_a_character_an_admin_says_it(world, reads, db_session):  # noqa: F811
    from app.models.gold_receiver import OF_THE_PLATFORM, GoldReceiver

    w = await world(**TO_COLLECT)
    await db_session.delete(await db_session.scalar(select(GoldReceiver).where(OF_THE_PLATFORM)))
    await db_session.commit()

    await _do(_says("submit-payment", "customer")["web"], w)

    assert "An admin will tell you which character receives it." in await reads("advertiser")


@pytest.mark.parametrize("order, then", [
    (TO_COLLECT, "It starts when an admin has the gold."),
    ({**TO_COLLECT, **ENDED}, "An admin gives it back to you when Ada hands it over."),
])
async def test_the_customer_reads_that_the_gold_is_with_their_advertiser(order, then, world, reads):  # noqa: F811
    w = await world(**order)

    await _do(_says("submit-payment")["web"], w)

    assert await reads("customer") == (
        f"Ada says that you paid them 100,000g for order {w.number}. {then} If you did not pay them, tell us with /ticket in Discord.")


@pytest.mark.parametrize("has_one", [True, False])
async def test_whoever_was_told_to_pay_them_reads_whom_to_pay_now(has_one, world, reads, told, db_session):  # noqa: F811
    from app.models.gold_receiver import OF_THE_PLATFORM, GoldReceiver

    w = await world(**TO_COLLECT)
    if not has_one:
        await db_session.delete(await db_session.scalar(select(GoldReceiver).where(OF_THE_PLATFORM)))
        await db_session.commit()

    await _do(_take_off, w)

    paid = "If you had already paid Ada, do not pay again: say it on the page of your order."
    assert await reads("customer") == (
        f"Order {w.number} is paid to Goldvault-Draenor now, and not to Adabank-Ragnaros. {paid}" if has_one else
        f"Do not pay Adabank-Ragnaros for order {w.number}. An admin will tell you which character receives the gold. {paid}")
    # And its ticket, which goes on saying the old one: also if nobody can be paid now
    assert told.of("payment-details") == [{"order_number": w.number, "not_to": "Adabank-Ragnaros"}]
    first, second = (await _messages_of(db_session, w.people.advertiser))[-2:]
    assert first == f"Do not take the gold of {w.number}. Your commission is paid when it is completed."
    assert second.startswith("An admin took Adabank-Ragnaros off the characters that collect the gold of EU Horde.")


async def test_a_change_that_leaves_them_the_same_character_says_nothing(world, told, db_session):  # noqa: F811
    """Another one was added: the first one still counts."""
    w = await world(**TO_COLLECT)

    await _do(lambda w: w.admin.post("/admin/gold-receivers", json={
        "region": "eu", "faction": "horde", "character_name": "Newbank", "character_realm": "Ragnaros",
        "advertiser_id": str(w.people.advertiser.id)}), w)

    assert await _messages_of(db_session, w.people.advertiser) == [] and await _messages_of(db_session, w.people.customer) == []
    assert await _messages_of(db_session, w.people.admin) == [
        "An admin added Newbank-Ragnaros to the characters that receive the gold of EU Horde, as the one of Ada. The customers of Ada there can "
        "pay Adabank-Ragnaros now, and Ada hands the gold over to an admin."]


async def test_the_customer_who_pays_an_admin_reads_whom_to_pay_the_rest(world, reads):  # noqa: F811
    w = await world(**TO_COLLECT)

    await _do(_hand_over("/transactions", 30_000, "customer"), w)

    assert await reads("customer") == (
        f"We received 30,000g for order {w.number}. 70,000g of 100,000g is left to pay. Pay the rest to Goldvault-Draenor, and not to Ada.")


async def test_the_ticket_says_whom_to_pay_the_rest(world, told):  # noqa: F811
    """It said the character of their advertiser."""
    w = await world(**TO_COLLECT)

    await _do(_hand_over("discord", 30_000, "customer"), w)

    assert told.of("payment-details") == [{"order_number": w.number, "not_to": "Ada"}]


@pytest.mark.parametrize("order, gold", [(TO_COLLECT, 100_000), ({**TO_COLLECT, **ENDED}, 30_000), ({**TO_COLLECT, "discord_channel_id": None}, 30_000)],
                         ids=["it is paid", "it is cancelled", "it has no ticket"])
async def test_it_says_nothing_when_nothing_is_left_to_pay_there(order, gold, world, told):  # noqa: F811
    w = await world(**order)

    await _do(_hand_over("discord", gold, "customer"), w)

    assert told.of("payment-details") == []


@pytest.mark.parametrize("what, is_told", [
    (_says("submit-payment", "customer")["web"], True), (_says("submit-payment", "customer")["discord"], True), (_collected("paid"), True),
    (_says("submit-payment")["web"], False), (_says("handed-over")["discord"], False),
], ids=["on her page", "in the ticket", "an admin", "its advertiser", "its advertiser, who handed it over"])
async def test_the_ticket_says_that_the_gold_is_with_their_advertiser(what, is_told, world, told):  # noqa: F811
    """When its customer says that they paid, or an admin does. No admin is called: they have nothing to do yet."""
    w = await world(**TO_COLLECT)

    await _do(what, w)

    assert told.of("payment-details") == ([{"order_number": w.number}] if is_told else [])
    assert [one for one in told.of("admin-notice") if one["ticket"]] == []


async def test_what_the_ticket_says_waits_for_nobody(world, told):  # noqa: F811
    w = await world(**TO_COLLECT)
    told.refuses["payment-details"] = 400

    await _do(_says("submit-payment", "customer")["web"], w)

    assert told.early == [] and len(told.of("payment-details")) == 1


@pytest.mark.parametrize("order, what, titles", [
    (TO_COLLECT, _says("submit-payment", "customer")["web"], {"advertiser": "Your Customer Paid"}),
    (TO_COLLECT, _says("submit-payment")["web"], {"customer": "Your Advertiser Has the Gold"}),
    (TO_COLLECT, _take_off, {"customer": "Another Character Receives Your Gold", "advertiser": "An Admin Collects Your Order"}),
    ({**HANDED_OVER, **ENDED}, _hand_over("/transactions"), {"customer": "Your Gold Will Be Returned", "advertiser": "You Owe Gold"}),
    (HANDED_OVER, _collected("not_arrived"), {"advertiser": "Hand-over Not Found"}),
], ids=["she paid", "he has it", "moved", "it comes back", "not found"])
async def test_what_is_said_of_an_order_reaches_their_phone(order, what, titles, world, pushes, people):  # noqa: F811
    """As what they read of it already: that it changes for its customer, and that its ticket did not open for its advertiser."""
    w = await world(**order)
    pushes.clear()

    await _do(what, w)
    await _pushed()

    sent = {(name, title, url) for name in ("customer", "advertiser") for who, title, _, url in pushes if who == getattr(people, name).id}
    assert sent == {(name, title, f"/lookup?order={w.number}") for name, title in titles.items()}


@pytest.mark.parametrize("gold, says", [
    (30_000, "An admin has 30,000g more of order {number}. 55,000g is left to hand over. Trade it to Goldvault-Draenor (EU Horde) and whisper the "
             "code {code}, or mail it with the code as the subject."),
    (85_000, "An admin has the 85,000g of order {number}. Your commission of 15,000g is paid: you kept it."),
    (90_000, "An admin has the 90,000g of order {number}. You kept 10,000g of your commission, and the other 5,000g is paid to you when the order "
             "is completed."),
    (100_000, "An admin has the 100,000g of order {number}. Your commission of 15,000g is paid to you when the order is completed."),
])
async def test_the_advertiser_reads_what_arrived(gold, says, world, reads, db_session, people):  # noqa: F811
    w = await world(**HANDED_OVER)

    await _do(_hand_over("discord", gold), w)

    assert await reads("advertiser") == says.format(number=w.number, code=w.order.verification_code)
    customer = await _messages_of(db_session, people.customer)
    assert customer == ([f"Payment for order {w.number} has been confirmed. A booster will be assigned soon."] if gold >= 85_000 else [])


async def test_the_customer_of_a_cancelled_order_hears_once_that_all_of_it_comes_back(world, reads, db_session, people):  # noqa: F811
    w = await world(**{**HANDED_OVER, **ENDED})

    await _do(_hand_over("/transactions", 50_000), w)
    await _do(_hand_over("/transactions", 35_000), w)

    assert await _messages_of(db_session, people.customer) == [
        f"An admin has your 100,000g of order {w.number}, which is cancelled. They will give it back to you in the game, with a code to confirm "
        "that you have it."]
    assert await reads("advertiser") == (
        f"Order {w.number}: An admin has the 85,000g. It was cancelled, and its customer gets everything back. The 15,000g that you kept count "
        "as gold that was already paid to you. You owe 15,000g in all. It comes off your next commissions. To pay it back now, trade or mail it "
        "to Goldvault-Draenor, and tell an admin.")


async def test_gold_of_the_customer_for_a_cancelled_order_is_no_news_for_the_advertiser(world, reads, db_session, people):  # noqa: F811
    """They know that it was cancelled, and there is no commission to wait for."""
    w = await world(**{**TO_COLLECT, **ENDED})

    await _do(_hand_over("/transactions", 30_000, "customer"), w)

    assert await _messages_of(db_session, people.advertiser) == []
    assert (await reads("customer")).startswith(f"30,000g arrived for order {w.number}, which is cancelled.")


async def test_the_debt_is_the_one_of_all_their_orders(world, reads):  # noqa: F811
    first = await world(**{**ARRIVED, **ENDED})
    second = await world(**{**HANDED_OVER, **ENDED, "receivers": None})

    await _do(_hand_over("/transactions", 85_000), second)

    assert "You owe 30,000g in all." in await reads("advertiser") and first.number not in await reads("advertiser")


async def test_an_admin_who_does_not_find_it_says_why(world, reads):  # noqa: F811
    w = await world(**HANDED_OVER)

    await _do(_collected("not_arrived"), w)

    assert (await reads("advertiser")).startswith(
        f"An admin did not find the 85,000g of order {w.number}: I looked at it. Hand over 85,000g before ")


async def test_the_team_of_an_order_that_was_not_handed_over_waits_again(world, told, db_session, people):  # noqa: F811
    w = await world(**{**ARRIVED, "has": "booster", "required_boosters": 2, "assembly_status": AssemblyStatus.ASSEMBLING})

    await _do(_collected("undo"), w)

    assert await _messages_of(db_session, people.booster) == [f"Order {w.number} waits for its payment. Its team goes on when it is paid."]
    assert [(body["order_number"], body["action"]) for body in told.of("team-update")] == [(w.number, "back")]


async def test_nobody_paid(world, reads, told):  # noqa: F811
    w = await world(**WITH_THEM)

    await _do(_collected("not_paid"), w)

    due = w.order.payment_due_at
    assert await reads("customer") == (
        f"We could not confirm your payment for order {w.number}: I looked at it. Send it to Adabank-Ragnaros and press I Sent the Gold again before "
        f"{time_mark(due)}.")
    assert await reads("advertiser") == (
        f"An admin looked at the payment of order {w.number}: I looked at it. Carla has to pay it again. If they pay you, say it on the page of the "
        "order: collect 100,000g with Adabank-Ragnaros.")


@pytest.mark.parametrize("order", [
    {}, {"stopped_collecting_at": _now(), "pay_to_character": None, "pay_to_realm": None}, {"discord_channel_id": None},
], ids=["its ticket is open", "an admin collects it now", "it had been confirmed before"])
async def test_an_order_that_nobody_paid_is_asked_for_again_in_its_ticket(order, world, told):  # noqa: F811
    """Its ticket says that they had paid, or it was deleted when the order was confirmed: the bot writes in it, or opens another."""
    w = await world(**{**WITH_THEM, **order})

    await _do(_collected("not_paid"), w)

    asked, = told.of("order-created")
    assert (asked["order_number"], asked["again"], asked["total_gold"]) == (w.number, True, 100_000)
    assert asked["customer_discord_id"] == w.people.customer.discord_id and told.of("payment-details") == []


async def test_a_cancelled_order_that_nobody_paid_is_not_asked_for(world, told):  # noqa: F811
    w = await world(**{**WITH_THEM, **ENDED})

    await _do(_collected("not_paid"), w)

    assert told.of("order-created", "payment-details") == []


async def test_an_order_that_an_admin_closed_says_what_to_do_if_it_is_wrong(world, reads):  # noqa: F811
    w = await world(**{**WITH_THEM, **ENDED})

    await _do(_collected("not_paid"), w)

    assert await reads("customer") == (
        f"An admin closed {w.number}: I looked at it. If you paid and do not have your 100,000g back, tell us with /ticket in Discord.")


async def test_the_other_admins_hear_who_gave_back_the_gold_of_the_platform(world, reads):  # noqa: F811
    w = await world(**{**WITH_THEM, **ENDED})

    await _do(_collected("covered"), w)

    assert await reads("admin") == (
        f"TestAdmin gives 100,000g of order {w.number} back to Carla from the gold of the platform. Ada did not hand it over, and owes it. Why: I "
        "looked at it.")


async def test_the_admins_hear_what_to_look_for(world, reads, told):  # noqa: F811
    w = await world(**WITH_THEM)

    await _do(_says("handed-over")["discord"], w)

    note, = told.of("admin-notice")
    assert note["message"] == await reads("admin") == (
        f"Ada says that they handed over 85,000g of order {w.number} to Goldvault-Draenor. Look for it in the trades and in the mail, and write it "
        "down in Advertiser Payouts.")
    # The customer reads the ticket, and the link of an order is the page of its customer
    assert (note["ticket"], note["order_number"], note["url"]) == (None, None, "/admin/payments/advertiser#gold-with-advertisers")


@pytest.mark.parametrize("order, price, customer, advertiser", [
    (TO_COLLECT, 120_000, "The price for your order {number} has been set to 120,000g. Please proceed with payment.",
     "The price of order {number} is 120,000g now. Collect 120,000g, keep 18,000g and hand over 102,000g."),
    (ARRIVED, 120_000, "The price for your order {number} has been set to 120,000g. You have paid 100,000g. Pay the other 20,000g to "
                       "Goldvault-Draenor, and not to Ada.",
     "The price of order {number} is 120,000g now. Carla pays the other 20,000g to Goldvault-Draenor. Do not take it."),
])
async def test_another_price_says_whom_to_pay(order, price, customer, advertiser, world, reads):  # noqa: F811
    paid_to_the_platform = {"pay_to_character": "Goldvault", "pay_to_realm": "Draenor"} if order is ARRIVED else {}
    w = await world(**{**order, **paid_to_the_platform})

    await _do(_in_discord(total_gold=price), w)

    assert await reads("customer") == customer.format(number=w.number)
    assert await reads("advertiser") == advertiser.format(number=w.number)


HAS_IT = ("Ada has your 100,000g. They hand it to an admin, and an admin gives it back to you in the game, with a code to confirm that you have "
          "it. If it takes more than a day, tell us with /ticket in Discord.")


@pytest.mark.parametrize("order, note, advertiser", [
    (TO_COLLECT, "Had you already paid Ada? Say it on the page of your order.", "It was cancelled. Do not take its gold."),
    (WITH_THEM, HAS_IT, "It was cancelled, so its customer gets everything back. Hand over all 100,000g before {before}. Trade it to "
                        "Goldvault-Draenor (EU Horde) and whisper the code {code}, or mail it with the code as the subject. If you keep your "
                        "15,000g, you owe them, and they come off your next commissions."),
    # They have sent it already: nobody asks them for all of it again
    (HANDED_OVER, HAS_IT, "It was cancelled, so there is no commission. An admin is checking what you handed over. If you kept your 15,000g, "
                          "hand them over too, or you owe them and they come off your next commissions."),
    (ARRIVED, None, "It was cancelled, and its customer gets everything back. The 15,000g that you kept count as gold that was already paid to "
                    "you. You owe 15,000g in all. It comes off your next commissions. To pay it back now, trade or mail it to "
                    "Goldvault-Draenor, and tell an admin."),
], ids=["nobody paid", "he has it", "he says that he handed it over", "an admin has it"])
async def test_a_cancellation_says_where_the_gold_is(order, note, advertiser, world, reads, monkeypatch, people):  # noqa: F811
    mails = []
    monkeypatch.setattr(email_service, "send_email", lambda *, html_content, **_: mails.append(html_content) or True)
    w = await world(**order)

    await _do(_status("cancelled"), w)
    await _on_their_way()

    said = f"Your order {w.number} has been cancelled."
    assert await reads("customer") == (f"{said} {note}" if note else said)
    mail, = mails
    assert (note is None) == ("Ada" not in mail) and (note is None or note in mail)
    before = _when(w.order.payment_submitted_at + timedelta(hours=24)) if w.order.payment_submitted_at else None
    assert await reads("advertiser") == f"Order {w.number}: {advertiser.format(before=before, code=w.order.verification_code)}"


async def test_gold_that_goes_back_says_why_they_owe(world, reads):  # noqa: F811
    w = await world(**{**ARRIVED, "status": OrderStatus.COMPLETED})

    await _do(_pay("/transactions", 30_000, type="refund"), w)

    assert (await reads("advertiser")).startswith(
        f"Order {w.number}: 30,000g went back to its customer, so your commission is 10,500g now, and you had kept 15,000g. You owe 4,500g in all.")


@pytest.mark.parametrize("owed, owes", [(False, "1,500g"), (True, "16,500g")], ids=["nothing else", "for another order too"])
async def test_gold_that_went_back_before_the_end_is_owed_when_the_order_is_completed(owed, owes, world, db_session, people):  # noqa: F811
    """Until then what they kept is the commission that they are going to earn. It is said once."""
    if owed:
        await world(**{**ARRIVED, **ENDED})
    w = await world(**{**ARRIVED, **PLAYING, "has": "booster", "kept": 15_000, "receivers": None if owed else True})
    await _do(_pay("/transactions", 10_000, type="refund", total_gold=90_000), w)
    assert await _messages_of(db_session, people.advertiser) == []

    await _do(lambda w: w.admin.post(f"/orders/{w.id}/complete"), w)

    assert await _messages_of(db_session, people.advertiser) == [
        f"Order {w.number}: Some of its gold went back to its customer, so your commission is 13,500g, and you had kept 15,000g. You owe {owes} in "
        "all. It comes off your next commissions. To pay it back now, trade or mail it to Goldvault-Draenor, and tell an admin."]


async def test_the_end_of_an_order_says_nothing_of_the_debt_of_another_one(world, db_session, people):  # noqa: F811
    await world(**{**ARRIVED, **ENDED})  # they owe 15,000g
    w = await world(**{**ARRIVED, **PLAYING, "has": "booster", "kept": 15_000, "receivers": None})

    await _do(lambda w: w.admin.post(f"/orders/{w.id}/complete"), w)

    assert await _messages_of(db_session, people.advertiser) == []


@pytest.mark.parametrize("gold, says", [
    (5_000, "An admin has the 5,000g that you paid back. You owe 10,000g in all. It comes off your next commissions."),
    (15_000, "An admin has the 15,000g that you paid back. You owe nothing now."),
])
async def test_gold_that_is_paid_back_says_what_is_left(gold, says, world, reads):  # noqa: F811
    w = await world(**{**ARRIVED, **ENDED})

    await _do(lambda w: w.admin.post("/advertiser-payments/paid-back", json={"advertiser_id": str(w.people.advertiser.id), "amount": gold, "had": 15_000}), w)

    assert (await reads("advertiser")).startswith(says)


async def test_a_commission_that_is_paid_back_says_when_it_is_paid(world, reads):  # noqa: F811
    """Its order goes on: until it is completed there is no commission."""
    w = await world(**ARRIVED)

    await _do(lambda w: w.admin.post("/advertiser-payments/paid-back", json={"advertiser_id": str(w.people.advertiser.id), "amount": 15_000, "had": 15_000}), w)

    assert await reads("advertiser") == (
        f"An admin has the 15,000g that you paid back. You owe nothing now. The 15,000g that you had kept of {w.number} is paid to you when it is "
        "completed.")


async def test_a_ticket_that_did_not_open_says_whom_the_customer_pays(world, reads, told):  # noqa: F811
    w = await world(**{**TO_COLLECT, "discord_channel_id": None})

    await _do(lambda w: w.bot.post(f"/bot/orders/{w.number}/no-ticket"), w)

    assert await reads("advertiser") == (
        f"Discord did not open the payment ticket of order {w.number}: tell Carla to pay 100,000g to Adabank-Ragnaros. The steps are on the page of "
        "their order.")


async def test_nobody_reads_what_an_advertiser_keeps_but_them_and_the_admins(world, told, people, db_session, pages):  # noqa: F811
    """In the bell, in Discord, in the open pages and in the ticket."""
    w = await world(**TO_COLLECT)
    page = await pages(people.customer)

    for step in (_says("submit-payment")["web"], _says("handed-over")["web"], _hand_over("/transactions", 85_000), _status("cancelled")):
        await _do(step, w)
        await db_session.refresh(w.order)

    said = [*await _messages_of(db_session, people.customer), *(str(message) for message in page.sent)]
    said += [str(body) for route, body in told if body.get("discord_id") == people.customer.discord_id]
    assert said and not any(gold in text for text in said for gold in ("15,000", "85,000", "15000", "85000"))


# ---------------------------------------------------------------------------------------------- once a day

NOON = (_now() + timedelta(days=1)).replace(hour=12, minute=0, second=0, microsecond=0)


async def _remind(db_session, now: datetime = NOON) -> None:
    tasks = BackgroundTasks()
    await owed_gold.remind_owed(db_session, tasks, now)
    await tasks()


def _since(hours: float) -> datetime:
    return NOON - timedelta(hours=hours)


def _line(at: datetime) -> str:
    return f"since {time_mark(at)}"


LATE_TITLE = "Gold Not Handed Over"


@pytest.mark.parametrize("values, how, reminded", [
    ({}, "", True), ({"collected_at": None}, " · only the customer says so", True),
    ({"handed_over_at": _now()}, " · says it was handed over", False),
    (ENDED, " · cancelled: all of it goes back to Carla", True),
    ({**ENDED, "handed_over_at": _now()}, " · says it was handed over, cancelled: all of it goes back to Carla", False),
], ids=["has it", "only she says so", "handed over", "cancelled", "both"])
async def test_the_gold_that_is_not_handed_over_is_in_the_reminder(values, how, reminded, world, told, people, db_session):  # noqa: F811
    w = await world(**{**WITH_THEM, "payment_submitted_at": _since(50), **values})
    await world(**{**WITH_THEM, "payment_submitted_at": _since(23), "receivers": None})  # it has not been a day

    await _remind(db_session)

    note, = told.of("admin-notice")
    gold = 100_000 if "status" in values and values["status"] == OrderStatus.CANCELLED else 85_000
    assert note == {
        "title": LATE_TITLE, "url": "/admin/payments/advertiser#gold-with-advertisers", "order_number": None, "call_admins": True, "ticket": None,
        "message": f"Gold that advertisers have not handed over for more than 24 hours: {gold:,}g in all.\n"
                   f"Ada · {gold:,}g of {w.number} · {_line(_since(50))}{how}",
    }
    said = await _messages_of(db_session, people.advertiser)
    assert len(said) == (1 if reminded else 0)
    if reminded:
        assert said[0].startswith(f"Order {w.number}: ") and f"{gold:,}g " in said[0] and w.order.verification_code in said[0]
        assert ("Carla says that they paid you." in said[0]) == (values == {"collected_at": None})


async def test_it_is_said_once_a_day_and_again_after_a_day(world, told, people, db_session):  # noqa: F811
    await world(**{**WITH_THEM, "payment_submitted_at": _since(30)})

    for now in (NOON, NOON + timedelta(minutes=15), NOON.replace(hour=23)):  # a restart reads the audit log
        await _remind(db_session, now)
    assert len(told.of("admin-notice")) == 1 and len(await _messages_of(db_session, people.advertiser)) == 1

    await _remind(db_session, NOON + timedelta(days=1))
    assert len(told.of("admin-notice")) == 2 and len(await _messages_of(db_session, people.advertiser)) == 2


async def test_nobody_is_late_before_a_day(world, told, people, db_session):  # noqa: F811
    await world(**{**WITH_THEM, "payment_submitted_at": _since(23)})

    await _remind(db_session)

    assert told.of("admin-notice") == [] and await _messages_of(db_session, people.advertiser) == []
    assert await db_session.scalar(select(func.count()).where(AuditLog.action == AuditAction.PAYOUT_REMINDER_SENT)) == 0


@pytest.fixture
def cancelled(world, db_session):  # noqa: F811
    """An order whose customer waits for their gold. `gold` arrived some hours before NOON, and it was cancelled some hours before."""
    async def make(ended: float, arrived: float, **values) -> Order:
        w = await world(**{**ENDED, "gold_paid": 100_000, **values})
        db_session.add_all([
            OrderTransitionHistory(
                order_id=w.order.id, transition_type="status", from_value="confirmed", to_value="cancelled", actor_type="admin",
                created_at=_since(ended)),
            Transaction(
                order_id=w.order.id, type=TransactionType.PAYMENT, gold_amount=100_000, character_received="Goldvault", realm_received="Draenor",
                created_at=_since(arrived)),
        ])
        await db_session.commit()
        return w.order
    return make


@pytest.mark.parametrize("ended, arrived, since", [(30, 60, 30), (60, 30, 30), (60, 10, None), (10, 60, None)])
async def test_a_customer_who_waits_for_their_gold_is_in_the_reminder_too(ended, arrived, since, cancelled, told, db_session):  # noqa: F811
    """Since it was cancelled, or since the last of it arrived: whatever came later."""
    order = await cancelled(ended, arrived)

    await _remind(db_session)

    notes = told.of("admin-notice")
    assert len(notes) == (1 if since else 0)
    if since:
        assert notes[0]["message"].splitlines()[1] == (
            f"Carla · 100,000g as the refund of {order.order_number} · {_line(_since(since))} · /admin refund {order.order_number}")
        assert (notes[0]["title"], notes[0]["url"]) == ("Payouts Are Waiting", f"/admin/payments/transactions?refund={order.order_number}")


@pytest.mark.parametrize("values", [
    {"refund_sent_at": _now(), "refund_amount": 100_000, "refund_expires_at": _now()}, {"gold_paid": 0, "refund_confirmed_at": _now()},
], ids=["it was sent", "they have it"])
async def test_a_customer_whose_gold_was_sent_is_not(values, cancelled, told, db_session):  # noqa: F811
    await cancelled(60, 60, **values)

    await _remind(db_session)

    assert told.of("admin-notice") == []


async def test_everybody_is_in_one_message(cancelled, world, told, people, db_session):  # noqa: F811
    refund = await cancelled(40, 40, **{**TO_COLLECT, **ENDED, "gold_paid": 100_000, "handed_over_at": _now()})
    late = await world(**{**WITH_THEM, "payment_submitted_at": _since(30), "receivers": None})

    await _remind(db_session)

    note, = told.of("admin-notice")
    assert (note["title"], note["url"]) == ("Payouts Are Waiting", "/admin/payments/advertiser#gold-with-advertisers")
    assert note["message"] == (
        "1 person has waited for their gold for more than 24 hours: 100,000g in all.\n"
        f"Carla · 100,000g as the refund of {refund.order_number} · {_line(_since(40))} · /admin refund {refund.order_number}\n"
        "Gold that advertisers have not handed over for more than 24 hours: 85,000g in all.\n"
        f"Ada · 85,000g of {late.number} · {_line(_since(30))}")
    entry = await db_session.scalar(select(AuditLog).where(AuditLog.action == AuditAction.PAYOUT_REMINDER_SENT))
    assert entry.details == {"people": 1, "gold": 100_000, "with_advertisers": 85_000}


# ------------------------------------------------------------------------------- who has to be paid when it ends


@pytest.mark.parametrize("kept, owed", [(15_000, None), (10_000, "5,000g"), (None, "15,000g")])
async def test_the_end_of_an_order_owes_what_was_not_kept(kept, owed, world, told, people):  # noqa: F811
    values = {**ARRIVED, **PLAYING, "has": "booster", "kept": kept}
    w = await world(**values)

    await _do(lambda w: w.admin.post(f"/orders/{w.id}/complete"), w)

    note, = [one for one in told.of("admin-notice") if one["title"] == "Payouts to Start"]
    assert note["message"] == f"Order {w.number} is completed. To pay: Bruno 65,000g" + (f", and Ada {owed} as its advertiser." if owed else ".")


async def test_a_debt_of_before_is_not_left_to_pay(world, told, people):  # noqa: F811
    """The next payout takes it off by itself."""
    await world(**{**ARRIVED, **ENDED})  # he owes 15,000g
    w = await world(**{**PLAYING, "has": "booster"})

    await _do(lambda w: w.admin.post(f"/orders/{w.id}/complete"), w)

    note, = [one for one in told.of("admin-notice") if one["title"] == "Payouts to Start"]
    assert note["message"] == f"Order {w.number} is completed. To pay: Bruno 65,000g."
