"""The admin reads whose the gold is before they write it down, and gives back in Discord the gold of a cancelled order.

Covers:
- /admin confirm shows the character, the service, the gold and the code of the order, and asks for the code that came with it
- With the code in the command it is written down at once, and the API says if it is the one of another order
- What they read of the order goes with the gold, and if some is written down already it asks if this is other gold: a command that is sent
  again because its answer was lost would write the same gold twice. So does /admin payout
- Gold that came without a code is confirmed only if the admin says so
- The gold of a cancelled order is written down as it is, and not as a payment
- /admin refund gives the code of the return, once, or another one for a code that was lost
- A window does it once: not twice for two presses, nor again when nobody knows if it was done
"""
import asyncio
from types import SimpleNamespace

import pytest

from cogs.admin import AdminCog
from tests.fakes import FakeMember, embed_fields, not_found

NUMBER = "WOW-0001"
GOLD = {
    "order_number": NUMBER, "status": "pending", "service_name": "[Custom] [here](https://bad.test)", "character_name": "Thrall",
    "character_realm": "Draenor", "total_gold": 70000, "gold_paid": 20000, "left": 50000, "is_sent": True, "code": "PAY-ABC123",
    "refund": None, "customer_discord_id": "222",
}
SAVED = {
    "transaction_id": "t-12345678", "order_status": "confirmed", "gold_paid": 70000, "total_gold": 70000, "fully_paid": True,
}
LATE = {**SAVED, "order_status": "cancelled", "gold_paid": 50000, "fully_paid": False}


@pytest.fixture
def window(fake_bot, fake_api):
    """An admin uses a command. `said` is what they read and `view` what they can press then."""
    async def use(command, *args, **kwargs):
        shown = SimpleNamespace(said=[], view=None, private=[], closed=0)

        async def defer(ephemeral=False, **_):
            shown.private.append(ephemeral)

        async def send(content=None, embed=None, view=None, ephemeral=False):
            shown.said.append(content or embed)
            shown.view = view or shown.view
            shown.private.append(ephemeral)

        async def edit(**changes):
            shown.closed += 1
            assert changes == {"view": None}

        async def send_modal(form):
            shown.form = form

        event = SimpleNamespace(
            user=FakeMember(888, "Boss"), response=SimpleNamespace(defer=defer, send_modal=send_modal, send_message=send),
            followup=SimpleNamespace(send=send), edit_original_response=edit,
        )
        shown.event = event
        await command.callback(AdminCog(fake_bot), event, *args, **kwargs)
        return shown
    return use


def button(shown, label: str):
    return next(one for one in shown.view.children if one.label == label)


@pytest.fixture
def confirm(window, fake_api):
    fake_api.responses.update(get_gold=GOLD, create_transaction=SAVED)
    return lambda **more: window(AdminCog.confirm_payment, NUMBER, 50000, "Bank", "Draenor", **more)


async def test_the_window_says_whose_the_gold_is(confirm, fake_api):
    shown = await confirm()

    fields = embed_fields(shown.said[0])
    assert fields["Character"] == "Thrall-Draenor" and fields["Payment Code"] == "`PAY-ABC123`"
    assert fields["Service"] == r"[Custom] [here]\(https://bad.test)"
    assert fields["Gold"] == "50,000g arrived. 50,000g of 70,000g is left to pay"
    assert [one.label for one in shown.view.children] == ["Write the Code", "It Came Without a Code"]
    assert fake_api.called("get_gold") == [((NUMBER, 888), {})] and fake_api.called("create_transaction") == []
    assert all(shown.private)  # the code is for the admin


async def _write(shown, code: str) -> None:
    await button(shown, "Write the Code").callback(shown.event)
    shown.form.code._value = code
    await shown.form.on_submit(shown.event)


@pytest.mark.parametrize("how", ["in the window", "in the command"])
async def test_the_code_is_written_as_it_was_pasted_and_the_api_looks_at_it(how, confirm, fake_api):
    if how == "in the command":
        fake_api.responses["get_gold"] = {**GOLD, "gold_paid": 0}
        shown = await confirm(code=" pay-abc123 ")
    else:
        shown = await confirm()
        await _write(shown, " pay-abc123 ")

    (sent,), _ = fake_api.called("create_transaction")[0]
    assert (sent["payment_code"], sent["without_code"], sent["gold_amount"], sent["paid_by_discord_id"]) == (" pay-abc123 ", False, 50000, "222")
    told = shown.said[-1]
    assert told.title == "Payment Recorded" and "paid in full" in told.description
    assert embed_fields(told)["Character"] == "Thrall-Draenor" and embed_fields(told)["Payment Code"] == "It is the one of the order"
    assert shown.closed == (how == "in the window")  # nobody writes the same gold twice with the window


async def test_with_gold_in_the_order_the_command_asks_if_this_is_other_gold(confirm, fake_api):
    """The code came with the command, so nothing else would be asked."""
    shown = await confirm(code="PAY-ABC123")

    assert fake_api.called("create_transaction") == [] and all(shown.private)
    asks = shown.said[0]
    assert asks.title == f"Is This Other Gold? {NUMBER}" and "20,000g of this order is written down already" in asks.description
    assert embed_fields(asks)["Gold"] == "50,000g arrived. 50,000g of 70,000g is left to pay"
    assert [one.label for one in shown.view.children] == ["It Is Other Gold: Write It Down"]

    await button(shown, "It Is Other Gold: Write It Down").callback(shown.event)

    (sent,), _ = fake_api.called("create_transaction")[0]
    assert (sent["payment_code"], sent["arrived_before"]) == ("PAY-ABC123", 20000)
    assert shown.said[-1].title == "Payment Recorded" and shown.closed == 1


async def test_what_they_read_goes_with_the_gold(confirm, fake_api):
    shown = await confirm()
    assert embed_fields(shown.said[0])["Written Down Already"] == "20,000g"

    await _write(shown, "PAY-ABC123")

    (sent,), _ = fake_api.called("create_transaction")[0]
    assert sent["arrived_before"] == 20000


@pytest.fixture
def pays(window, fake_api, make_order):
    def use(*before: int):
        fake_api.responses.update(
            get_order=make_order(order_number=NUMBER, status="completed", booster_discord_id="333", booster_earnings=52000), get_group=None,
            create_transaction={"transaction_id": "t-12345678"}, get_transactions={"order_number": NUMBER, "boosters_earn": 65000, "transactions": [
                {"type": "payment", "gold_amount": 100000}, *({"type": "payout", "gold_amount": gold} for gold in before)]})
        return window(AdminCog.record_payout, NUMBER, 25000, "Alt", "Draenor")
    return use


async def test_a_payout_says_what_was_paid_by_hand_before(pays, fake_api):
    shown = await pays()

    (sent,), _ = fake_api.called("create_transaction")[0]
    assert (sent["type"], sent["arrived_before"]) == ("payout", 0) and shown.said[0].title == "✅ Payout Written Down"
    assert embed_fields(shown.said[0])["Its Booster Earns"] == "65,000g"  # what the API takes, and not what the order says of itself


async def test_with_a_payout_in_the_order_it_asks_if_this_is_another(pays, fake_api):
    shown = await pays(30000, 10000)

    assert fake_api.called("create_transaction") == [] and all(shown.private)
    assert shown.said[0].title == f"Is This Other Gold? {NUMBER}" and "40,000g of this order is written down already" in shown.said[0].description
    assert embed_fields(shown.said[0])["Gold"] == "25,000g paid to its booster"  # what is too much, the API says

    await button(shown, "It Is Other Gold: Write It Down").callback(shown.event)

    (sent,), _ = fake_api.called("create_transaction")[0]
    assert sent["arrived_before"] == 40000 and shown.said[-1].title == "✅ Payout Written Down"


async def test_a_payout_that_is_refused_can_be_sent_again(pays, fake_api):
    shown = await pays(30000)
    fake_api.responses["create_transaction"] = {"error": "Its boosters earn 65,000g, and 50,000g is written down already."}

    await button(shown, "It Is Other Gold: Write It Down").callback(shown.event)

    assert shown.said[-1] == "Its boosters earn 65,000g, and 50,000g is written down already." and shown.closed == 0


AGAIN = "Use the command again: it says what the order has now."
MEANWHILE = "5,000g of this order was written down a moment ago. Look at it again before you write more."


@pytest.mark.parametrize("which", ["payment", "payout"])
async def test_a_window_with_what_the_order_does_not_have_any_more_closes(which, confirm, pays, fake_api):
    """It would send the same number each time, and be refused each time."""
    shown = await confirm(code="PAY-ABC123") if which == "payment" else await pays(30000)
    fake_api.responses["create_transaction"] = {"error": MEANWHILE}

    await button(shown, "It Is Other Gold: Write It Down").callback(shown.event)

    assert shown.said[-1] == f"{MEANWHILE} {AGAIN}" and shown.closed == 1
    await button(shown, "It Is Other Gold: Write It Down").callback(shown.event)
    assert len(fake_api.called("create_transaction")) == 1


async def test_and_so_does_the_one_that_asks_for_the_code(confirm, fake_api):
    fake_api.responses["create_transaction"] = {"error": MEANWHILE}
    shown = await confirm()

    await _write(shown, "PAY-ABC123")

    assert shown.said[-1] == f"{MEANWHILE} {AGAIN}" and shown.closed == 1


async def test_gold_without_a_code_is_confirmed_only_if_the_admin_says_so(confirm, fake_api):
    shown = await confirm()

    await button(shown, "It Came Without a Code").callback(shown.event)

    (sent,), _ = fake_api.called("create_transaction")[0]
    assert (sent["payment_code"], sent["without_code"]) == (None, True)
    assert embed_fields(shown.said[-1])["Payment Code"] == "It came without one. The history of the order says it"


async def test_the_code_of_another_order_is_refused_and_they_can_write_it_again(confirm, fake_api):
    why = f"This is not the code of order {NUMBER}: the gold is of another one."
    fake_api.responses["create_transaction"] = {"error": why}
    shown = await confirm()

    await _write(shown, "PAY-0THER0")
    assert shown.said[-1] == why and shown.closed == 0

    fake_api.responses["create_transaction"] = SAVED
    await _write(shown, "PAY-ABC123")
    assert shown.said[-1].title == "Payment Recorded"


async def test_the_payments_of_an_order_say_which_gold_had_no_code(window, fake_api):
    paid = {"type": "payment", "gold_amount": 5000, "character_received": "Bank", "realm_received": "Draenor", "payment_method": "trade"}
    fake_api.responses["get_transactions"] = {"order_number": NUMBER, "gold_paid": 10000, "total_gold": 70000, "transactions": [
        {**paid, "notes": "Confirmed by Boss · The gold came without the payment code"}, {**paid, "notes": "Confirmed by Boss"}, {**paid, "notes": None},
    ]}

    shown = await window(AdminCog.view_payments, NUMBER)

    assert ["Without a code" in field.value for field in shown.said[0].fields] == [True, False, False]


async def test_the_gold_of_a_cancelled_order_is_not_a_payment(confirm, fake_api):
    fake_api.responses.update(get_gold={**GOLD, "status": "cancelled", "gold_paid": 0}, create_transaction=LATE)

    shown = await confirm()
    assert "This order is cancelled, and stays so" in shown.said[0].description
    assert embed_fields(shown.said[0])["Gold"] == "50,000g arrived. It will be given back"
    await _write(shown, "PAY-ABC123")

    told = shown.said[-1]
    assert told.title == "Gold Written Down" and "/admin refund" in told.description
    assert "boosting" not in str(told.to_dict()) and "Total Paid" not in embed_fields(told)
    assert embed_fields(told)["To Give Back"] == "50,000g"


async def test_the_gold_of_a_cancelled_order_can_come_without_a_code_too(confirm, fake_api):
    fake_api.responses.update(get_gold={**GOLD, "status": "cancelled", "gold_paid": 0}, create_transaction=LATE)

    shown = await confirm()
    await button(shown, "It Came Without a Code").callback(shown.event)

    assert embed_fields(shown.said[-1])["Payment Code"] == "It came without one. `/admin payments` says it"  # it is confirmed nowhere


@pytest.mark.parametrize("answer, says", [({"error": "Order not found"}, "Order not found"), (None, "The server does not answer. Try again, or use the website.")])
@pytest.mark.parametrize("command", ["confirm", "refund"])
async def test_without_the_order_nothing_is_asked(command, answer, says, window, fake_api):
    fake_api.responses["get_gold"] = answer

    shown = await (window(AdminCog.confirm_payment, NUMBER, 5, "Bank", "Draenor") if command == "confirm"
                   else window(AdminCog.refund_order, NUMBER))

    assert shown.said == [says] and shown.view is None and [name for name, *_ in fake_api.calls] == ["get_gold"]


# ------------------------------------------------------------------------------------------------ giving it back


def _refund(status: str) -> dict:
    return {**GOLD, "status": "cancelled", "gold_paid": 50000, "refund": {"status": status, "amount": 50000}}


@pytest.mark.parametrize("status, label, again, says", [
    ("pending", "I Returned 50,000g", False, "Trade the gold back in the game first"),
    ("awaiting_confirmation", "Replace the Code", True, "Do not send the gold again"),
    ("expired", "Replace the Code", True, "Do not send the gold again"),
])
async def test_the_admin_gets_the_code_of_the_return(status, label, again, says, window, fake_api):
    fake_api.responses.update(get_gold=_refund(status), send_refund={"refund": {}, "code": "REF-0123456789AB"})

    shown = await window(AdminCog.refund_order, " wow-0001 ")

    fields = embed_fields(shown.said[0])
    assert says in shown.said[0].description and (fields["Character"], fields["Gold"]) == ("Thrall-Draenor", "50,000g")
    assert fake_api.called("send_refund") == []
    await button(shown, label).callback(shown.event)

    assert fake_api.called("send_refund") == [((NUMBER, 50000, again, 888), {})]
    assert "`REF-0123456789AB`" in shown.said[-1] and "/my-status" in shown.said[-1] and shown.closed == 1
    assert all(shown.private)


async def test_a_return_that_the_api_refuses_says_why(window, fake_api):
    fake_api.responses.update(get_gold=_refund("pending"), send_refund={"error": "Refund status has changed. Refresh before continuing."})

    shown = await window(AdminCog.refund_order, NUMBER)
    await button(shown, "I Returned 50,000g").callback(shown.event)

    assert shown.said[-1] == "Refund status has changed. Refresh before continuing."


# --------------------------------------------------------------------------------------------------- only once


@pytest.fixture
def at_once(window, fake_api):
    """Presses the button of a window twice before the API answers."""
    async def press(command, label, method, answer, *args):
        shown = await window(command, NUMBER, *args)
        arrived, go_on = asyncio.Event(), asyncio.Event()

        async def slow(*sent):
            fake_api.calls.append((method, sent, {}))
            arrived.set()
            await go_on.wait()
            return answer
        setattr(fake_api, method, slow)

        first = asyncio.create_task(button(shown, label).callback(shown.event))
        await arrived.wait()
        second = asyncio.create_task(button(shown, label).callback(shown.event))
        await asyncio.wait([second], timeout=0.2)
        in_the_middle = shown.said[-1]
        go_on.set()
        await asyncio.gather(first, second)
        await button(shown, label).callback(shown.event)  # and once more when it is over
        return shown, in_the_middle
    return press


WAIT = "It is done, or on its way. Wait for the answer."


async def test_two_presses_write_the_gold_down_once(at_once, fake_api):
    """The gold was in the order twice, and for a cancelled one the admin gave it back twice."""
    fake_api.responses["get_gold"] = GOLD

    shown, meanwhile = await at_once(
        AdminCog.confirm_payment, "It Came Without a Code", "create_transaction", SAVED, 50000, "Bank", "Draenor",
    )

    assert len(fake_api.called("create_transaction")) == 1 and shown.closed == 1
    assert [meanwhile, shown.said[-1]] == [WAIT, WAIT]


async def test_two_presses_give_one_code(at_once, fake_api):
    """There were two on the screen, and only the last one worked."""
    fake_api.responses["get_gold"] = _refund("expired")

    shown, meanwhile = await at_once(AdminCog.refund_order, "Replace the Code", "send_refund", {"refund": {}, "code": "REF-0123456789AB"})

    assert len(fake_api.called("send_refund")) == 1 and [meanwhile, shown.said[-1]] == [WAIT, WAIT]
    assert len([said for said in shown.said if "REF-" in str(said)]) == 1


@pytest.mark.parametrize("command", ["confirm", "refund"])
async def test_without_an_answer_the_window_closes_and_says_where_to_look(command, confirm, window, fake_api):
    """It can be saved already: pressed again, the gold would be there twice."""
    if command == "confirm":
        fake_api.responses["create_transaction"] = None
        shown, label, look = await confirm(), "It Came Without a Code", f"See `/admin payments` of order **{NUMBER}** before you try again."
    else:
        fake_api.responses["get_gold"] = _refund("pending")
        shown, label, look = await window(AdminCog.refund_order, NUMBER), "I Returned 50,000g", "See how the order is with `/admin refund` before you try again."

    await button(shown, label).callback(shown.event)

    assert shown.said[-1].endswith(look) and shown.closed == 1 and shown.view.is_finished()


async def test_a_window_that_they_dismissed_is_closed_all_the_same(confirm, fake_api):
    shown = await confirm()

    async def gone(**_):
        raise not_found()
    shown.event.edit_original_response = gone

    await button(shown, "It Came Without a Code").callback(shown.event)

    assert shown.said[-1].title == "Payment Recorded" and shown.view.is_finished()


@pytest.mark.parametrize("gold, says", [
    (GOLD, "Only the gold of a cancelled order is given back here, and this one is not cancelled. The gold that a dispute gave back is written "
           f"down in Refunds to Send, in [Transactions](https://app.test/admin/payments/transactions?refund={NUMBER}) on the website."),
    ({**GOLD, "status": "cancelled", "gold_paid": 0}, "This order has no gold to give back. If some arrived, write it down with `/admin confirm`."),
    (_refund("refunded"), "The customer has confirmed already that they have their gold."),
])
async def test_it_says_when_there_is_nothing_to_give_back(gold, says, window, fake_api):
    fake_api.responses["get_gold"] = gold

    shown = await window(AdminCog.refund_order, NUMBER)

    assert shown.said == [says] and shown.view is None
