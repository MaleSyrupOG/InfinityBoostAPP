"""The channel of an order in Discord. The bot saves it, and takes it off when it deletes the channel."""

import pytest

from app.models.operations import Dispute, DisputeStatus
from app.models.order import BoosterRole, OrderBooster, OrderBoosterStatus, OrderStatus, PaymentStatus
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
    assert await saved({"notes": "Another change says nothing of the ticket"}) == CHANNEL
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
        answer = await _ok(bot_client.post("/bot/tickets/ended", json={"tickets": [
            {"channel_id": channel.removeprefix("c"), "order_number": number} for channel, number in channels.items()
        ]}))
        return {f"c{ticket['channel_id']}": ticket["status"] for ticket in answer["tickets"]}
    return ask


OPEN = [status for status in DisputeStatus if status not in (DisputeStatus.RESOLVED, DisputeStatus.CLOSED)]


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
    found_by, status, paid, dispute, says, solo, ended, db_session, customer_user, booster_user,  # noqa: F811
):
    place = {"payout_amount": 65000, "payment_status": paid} if paid else {}
    order = await solo(booster_user, order_status=status, **place)
    if found_by == "its id":
        order.discord_channel_id = "77"
    if dispute:
        db_session.add(Dispute(
            order_id=order.id, customer_id=customer_user.id, category="TIMING", subject="Late", description="Very",
            status=dispute,
        ))
    await db_session.commit()

    # Its name says nothing when somebody changed it, and its id nothing when the order lost it.
    assert await ended(c77=None if found_by == "its id" else order.order_number) == ({"c77": says} if says else {})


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
    order.notes = "Cancelled: The customer asked"
    await db_session.commit()

    (ticket,) = (await _ok(bot_client.post("/bot/tickets/ended", json={"tickets": [
        {"channel_id": "77", "order_number": order.order_number.lower()},
    ]})))["tickets"]

    assert ticket == {
        "channel_id": "77", "order_number": order.order_number, "status": "cancelled",
        "notes": "Cancelled: The customer asked", "payment_expired": False,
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
