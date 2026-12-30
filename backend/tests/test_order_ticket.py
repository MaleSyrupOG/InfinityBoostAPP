"""The channel of an order in Discord. The bot saves it, and takes it off when it deletes the channel."""

from datetime import datetime, timedelta, timezone

import pytest

from app.models.operations import Dispute, DisputeStatus
from app.models.order import (
    ActorType, BoosterRole, OrderBooster, OrderBoosterStatus, OrderStatus, OrderTransitionHistory, PaymentStatus, TransitionType,
)
from app.models.transaction import Transaction, TransactionType
from tests.conftest import channel_id
from tests.test_order_price import _order
from tests.test_team_invitations import _ok
from tests.test_team_money import solo  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="session")

CHANNEL = "900000000000000123"


async def test_the_bot_takes_off_the_ticket_that_it_deleted(bot_client, customer_client, test_service):
    """Without it, every pass of the bot looked for a channel that is not there."""
    number = (await _order(customer_client, test_service)).json()["order_number"]
    path = f"/bot/orders/{number}"

    async def saved(change: dict) -> str | None:
        answer = await bot_client.patch(path, json=change)
        assert answer.status_code == 200, answer.text
        return (await bot_client.get(path)).json()["discord_channel_id"]

    assert await saved({"discord_channel_id": CHANNEL}) == CHANNEL
    assert await saved({"total_gold": 60000}) == CHANNEL  # another change says nothing of the ticket
    assert await saved({"discord_channel_id": None}) is None


async def test_an_order_keeps_the_ticket_it_got_while_the_bot_deleted_another(bot_client, customer_client, test_service):
    """The bot warns and waits before it deletes the ticket of a payment. An admin can assign a booster meanwhile."""
    path = f"/bot/orders/{(await _order(customer_client, test_service)).json()['order_number']}"
    of_the_payment, of_the_booster = CHANNEL, "900000000000000124"

    async def after(change: dict) -> str | None:
        answer = await bot_client.patch(path, json=change)
        assert answer.status_code == 200, answer.text
        return (await bot_client.get(path)).json()["discord_channel_id"]

    await after({"discord_channel_id": of_the_payment})
    await after({"discord_channel_id": of_the_booster})
    assert await after({"discord_channel_id": None, "deleted_channel_id": of_the_payment}) == of_the_booster
    assert await after({"discord_channel_id": None, "deleted_channel_id": of_the_booster}) is None
    assert await after({"discord_channel_id": None, "deleted_channel_id": of_the_booster}) is None


# ------------------------------------------------------------------- the tickets that are still open


@pytest.fixture
def ended(bot_client):
    """Which of these channels are the ticket of an order that ended, and how it ended."""
    async def ask(**channels: str | None) -> dict[str, str]:
        ids = {channel: channel_id(number=int(channel.removeprefix("c"))) for channel in channels}
        answer = await _ok(bot_client.post("/bot/tickets/ended", json={"tickets": [
            {"channel_id": ids[channel], "order_number": number} for channel, number in channels.items()
        ]}))
        names = {made: channel for channel, made in ids.items()}
        return {names[ticket["channel_id"]]: ticket["status"] for ticket in answer["tickets"]}
    return ask


OPEN = [status for status in DisputeStatus if status not in (DisputeStatus.RESOLVED, DisputeStatus.CLOSED)]


@pytest.mark.parametrize("before_the_order, found_by, over", [
    (timedelta(days=200), "its name", False), (timedelta(hours=1), "its name", False),
    (timedelta(minutes=1), "its name", True),  # the clocks of Discord and of the server
    (timedelta(days=200), "its id", False),  # the bot found it by its name once, and saved it as the one of the order
    (timedelta(minutes=1), "its id", True),
])
async def test_an_older_channel_with_the_same_name_is_not_its_ticket(
    before_the_order, found_by, over, solo, bot_client, db_session, booster_user,  # noqa: F811
):
    """The numbers of the orders start again with a new database, and a server can keep the tickets of the old one."""
    order = await solo(booster_user, order_status=OrderStatus.CANCELLED)
    channel = channel_id(datetime.now(timezone.utc).replace(tzinfo=None) - order.created_at + before_the_order)
    if found_by == "its id":
        order.discord_channel_id = channel
        await db_session.commit()

    answer = await _ok(bot_client.post("/bot/tickets/ended", json={"tickets": [
        {"channel_id": channel, "order_number": order.order_number},
    ]}))

    assert [ticket["channel_id"] for ticket in answer["tickets"]] == ([channel] if over else [])


@pytest.mark.parametrize("found_by", ["its id", "its name"])
@pytest.mark.parametrize("status, paid, dispute, says", [
    (OrderStatus.CANCELLED, None, None, "cancelled"),
    (OrderStatus.CANCELLED, None, DisputeStatus.RESOLVED, "cancelled"),
    (OrderStatus.COMPLETED, PaymentStatus.PAID, None, "completed"),
    (OrderStatus.COMPLETED, PaymentStatus.PAID, DisputeStatus.CLOSED, "completed"),
    (OrderStatus.COMPLETED, PaymentStatus.UNPAID, None, None),
    (OrderStatus.COMPLETED, None, None, None),  # an old order without the places of its boosters: nobody confirmed it
    (OrderStatus.IN_PROGRESS, None, None, None),
    (OrderStatus.CONFIRMED, None, None, None),
    (OrderStatus.PENDING, None, None, None),
    *[(OrderStatus.CANCELLED, None, dispute, None) for dispute in OPEN],
    *[(OrderStatus.COMPLETED, PaymentStatus.PAID, dispute, None) for dispute in OPEN],
])
async def test_which_tickets_are_over(
    found_by, status, paid, dispute, says, solo, bot_client, db_session, customer_user, booster_user,  # noqa: F811
):
    place = {"payout_amount": 65000, "payment_status": paid} if paid else {}
    order = await solo(booster_user, order_status=status, **place)
    if dispute:
        db_session.add(Dispute(
            order_id=order.id, customer_id=customer_user.id, category="TIMING", subject="Late", description="Very",
            status=dispute,
        ))
    # Its name says nothing when somebody changed it, and its id nothing when the order lost it.
    channel, name = channel_id(), order.order_number
    if found_by == "its id":
        order.discord_channel_id, name = channel, None
    await db_session.commit()

    answer = await _ok(bot_client.post("/bot/tickets/ended", json={"tickets": [
        {"channel_id": channel, "order_number": name},
    ]}))

    assert [ticket["status"] for ticket in answer["tickets"]] == ([says] if says else [])


@pytest.mark.parametrize("changes, place, over", [
    ({"total_gold": 0}, {"payout_amount": None}, True),
    ({"total_gold": 0}, {"payout_amount": 0}, True),
    ({"total_gold": 0}, {}, True),  # nobody has a place in it: there is still nothing to pay
    # The balance of the customer paid it, and the boosters are paid on the whole price.
    ({"total_gold": 0, "loyalty_balance_used": 100000}, {"payout_amount": 65000}, False),
    ({"total_gold": 0, "affiliate_balance_used": 100000}, {}, False),
    ({"total_gold": 100000}, {"payout_amount": None}, False),  # no share was saved: an admin pays it by hand
], ids=["no share", "a share of 0", "no place", "paid with balance", "paid with balance, no place", "a share to pay by hand"])
async def test_an_order_that_owes_nothing_is_over(changes, place, over, solo, ended, db_session, booster_user):  # noqa: F811
    """A sale can take the whole price off. Nobody has anything to confirm, so its ticket would stay for ever."""
    order = await solo(booster_user, **place)
    for field, value in changes.items():
        setattr(order, field, value)
    await db_session.commit()

    assert await ended(c5=order.order_number) == ({"c5": "completed"} if over else {})


WITH_BALANCE = {"total_gold": 40000, "affiliate_balance_used": 50000, "loyalty_balance_used": 10000}  # it costs the same


@pytest.mark.parametrize("place, price, by_hand, over", [
    ({}, {}, [65000], True),
    ({}, {}, [30000, 35000], True),
    ({}, {}, [30000], False),  # the rest of it is still to be paid
    ({}, WITH_BALANCE, [26000], False),  # the share of the gold that arrived: the booster is paid for the whole price
    ({}, WITH_BALANCE, [65000], True),
    ({}, {"total_gold": 0, "loyalty_balance_used": 100000}, [1], False),
    ({"payout_amount": 65000}, {}, [65000], False),  # Booster Payouts owes it, and only its booster confirms it
], ids=[
    "paid", "paid in two times", "a part of it", "a part, with balance", "paid, with balance", "a part, only balance", "with a place",
])
async def test_an_order_that_was_paid_by_hand_is_over(
    place, price, by_hand, over, solo, ended, db_session, booster_user,  # noqa: F811
):
    """An order of before has no places, so nobody can confirm its payout: what the admins wrote down says it."""
    order = await solo(booster_user, **place)
    for field, value in price.items():
        setattr(order, field, value)
    db_session.add_all(
        Transaction(order_id=order.id, type=kind, gold_amount=gold, character_received="Alt", realm_received="Draenor")
        for kind, gold in [(TransactionType.PAYMENT, 100000), *((TransactionType.PAYOUT, gold) for gold in by_hand)]
    )
    await db_session.commit()

    assert await ended(c5=order.order_number) == ({"c5": "completed"} if over else {})


async def test_an_order_that_owes_nothing_ends_only_when_it_is_completed(solo, ended, db_session, booster_user):  # noqa: F811
    order = await solo(booster_user, order_status=OrderStatus.IN_PROGRESS)
    order.total_gold = 0
    await db_session.commit()

    assert await ended(c5=order.order_number) == {}


async def test_a_team_is_over_when_everybody_is_paid(solo, ended, db_session, booster_user, booster2_user):  # noqa: F811
    order = await solo(booster_user, payout_amount=30000, payment_status=PaymentStatus.PAID)
    mate = OrderBooster(
        order_id=order.id, booster_id=booster2_user.id, role=BoosterRole.HEALER, status=OrderBoosterStatus.COMPLETED,
        payout_amount=30000, payment_status=PaymentStatus.UNPAID,
    )
    db_session.add(mate)
    await db_session.commit()

    assert await ended(c77=order.order_number) == {}
    mate.payment_status = PaymentStatus.PAID
    await db_session.commit()
    assert await ended(c77=order.order_number, c78=order.order_number) == {"c77": "completed", "c78": "completed"}


async def test_old_tickets_are_found_among_the_ones_of_no_order(solo, ended, bot_client, booster_user):  # noqa: F811
    """The bot asks for every ticket it sees, not for the newest orders."""
    orders = [await solo(booster_user, order_status=OrderStatus.CANCELLED) for _ in range(3)]

    answer = await ended(c1=orders[0].order_number, c2="WOW-999999", c3=None, c4=orders[2].order_number)

    assert answer == {"c1": "cancelled", "c4": "cancelled"}
    assert await ended() == {}


async def test_a_cancelled_ticket_says_why(solo, bot_client, db_session, booster_user):  # noqa: F811
    order = await solo(booster_user, order_status=OrderStatus.CANCELLED)
    db_session.add(OrderTransitionHistory(
        order_id=order.id, transition_type=TransitionType.STATUS, from_value="pending", to_value="cancelled",
        actor_type=ActorType.ADMIN, reason="The customer asked",
    ))
    await db_session.commit()
    channel = channel_id()

    (ticket,) = (await _ok(bot_client.post("/bot/tickets/ended", json={"tickets": [
        {"channel_id": channel, "order_number": order.order_number.lower()},
    ]})))["tickets"]

    assert ticket == {
        "channel_id": channel, "order_number": order.order_number, "status": "cancelled",
        "cancel_reason": "The customer asked", "payment_expired": False,
    }


async def test_the_list_of_the_bot_says_who_has_an_open_dispute(solo, bot_client, db_session, customer_user, booster_user):  # noqa: F811
    quiet, disputed = [await solo(booster_user, order_status=OrderStatus.CANCELLED) for _ in range(2)]
    db_session.add(Dispute(
        order_id=disputed.id, customer_id=customer_user.id, category="TIMING", subject="Late", description="Very",
        status=DisputeStatus.UNDER_REVIEW,
    ))
    await db_session.commit()

    listed = {
        order["order_number"]: order["open_dispute"]
        for order in (await _ok(bot_client.get("/bot/orders?status=cancelled")))["orders"]
    }

    assert (listed[quiet.order_number], listed[disputed.order_number]) == (False, True)
