"""What a customer reads on their own pages: My Orders with their rewards, the page of an order, their disputes, the bell and Settings.

Covers:
- Their completed orders are counted by one function: their tier, what is left for the next one, their milestones and /profile say the same
- An order says the gold that went back to its customer, whether it was cancelled or goes on, in the list, on its page and in /my-status,
  and also in the answer when they pay or cancel it, which their page shows. Not the gold that they paid again. Who does it or booked it does
  not read it
- The search of My Orders is of the number and of what was bought, and not of their own name
- A dispute names its order with what was bought, and the records of the time limits are only for the admins. An order says which dispute it has
  open, and all of the ones of somebody come in pages
- The bell can show all of the notices that somebody has, in one answer
- Nobody is asked if they want marketing emails: none is sent. What was saved of it stays in the database
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app.models.notification import Notification, NotificationType
from app.models.operations import Dispute, DisputeCategory, DisputeStatus
from app.models.order import CUSTOM_REQUEST, OrderStatus
from app.models.user import User, UserRole
from tests.test_dispute_refunds import paid_with, part, solve  # noqa: F401  fixtures
from tests.test_friend_reward import account, bought, web  # noqa: F401  fixtures
from tests.test_rates_and_rewards import saved  # noqa: F401  the tiers as the migrations save them

pytestmark = pytest.mark.asyncio(loop_scope="session")


# ------------------------------------------------------------------------------------------------ the rewards


@pytest.mark.parametrize("completed, left, next_tier", [(0, 5, "Silver"), (4, 1, "Silver"), (5, 10, "Gold"), (50, None, None)])
async def test_the_orders_are_counted_once_for_every_reward(completed, left, next_tier, account, bought, web, bot_client, saved):  # noqa: F811
    who = await account("Regular")
    for _ in range(completed):
        await bought(who, 200_000, status=OrderStatus.COMPLETED)
    await bought(who, 200_000, status=OrderStatus.CANCELLED)

    tier = (await web(who, "GET", "/customer/tier")).json()

    assert (tier["completed_orders"], tier["orders_left"], tier["next_tier_display"]) == (completed, left, next_tier)
    assert (tier["total_orders"], tier["total_gold_spent"]) == (completed + 1, completed * 200_000)
    milestones = (await web(who, "GET", "/customer/milestones")).json()
    assert {(one["order_threshold"], one["orders_remaining"]) for one in milestones["available_milestones"]} == {
        (one["order_threshold"], max(0, one["order_threshold"] - completed)) for one in milestones["available_milestones"]}
    profile = (await bot_client.get(f"/bot/users/{who.discord_id}/profile")).json()
    assert (profile["completed_orders"], profile["orders_left"], profile["total_orders"], profile["total_gold_spent"]) == (
        tier["completed_orders"], tier["orders_left"], tier["total_orders"], tier["total_gold_spent"])
    assert (await web(who, "GET", "/customer/stats")).status_code == 404  # nobody reads a second count


# ------------------------------------------------------------------------------------------ what went back


@pytest.fixture
def went_back(web, bot_client):  # noqa: F811
    """What each place that a customer reads says that came back of an order."""
    async def read(who: User, order) -> list[int]:
        def of(answer) -> dict:
            assert answer.status_code == 200, answer.text
            return answer.json()
        listed = of(await web(who, "GET", "/orders/", params={"my_orders": True}))["orders"]
        in_discord = of(await bot_client.get("/bot/orders", params={"customer_discord_id": who.discord_id}))["orders"]
        return [
            of(await web(who, "GET", f"/orders/lookup/{order.order_number}"))["given_back"],
            next(one for one in listed if one["order_number"] == order.order_number)["given_back"],
            of(await bot_client.get(f"/bot/orders/{order.order_number}"))["given_back"],
            next(one for one in in_discord if one["order_number"] == order.order_number)["given_back"],
        ]
    return read


async def _gives(admin_client, order, gold: int, kind: str = "refund") -> None:
    written = await admin_client.post("/transactions", json={
        "order_number": order.order_number, "type": kind, "gold_amount": gold, "character_received": "Friendly", "realm_received": "Silvermoon",
        "arrived_before": order.gold_paid,
        **({"payment_code": order.verification_code} if kind == "payment" else {}),
    })
    assert written.status_code in (200, 201), written.text


async def test_an_order_that_goes_on_says_the_gold_that_a_dispute_gave_back(paid_with, solve, went_back, admin_client):  # noqa: F811
    """Its page said "Gold Paid 40,000g" of 60,000g, as if they owed the rest."""
    leo, order = await paid_with(status=OrderStatus.IN_PROGRESS)
    assert (await solve(order, part(20_000))).status_code == 200
    assert await went_back(leo, order) == [0] * 4  # nobody has given it yet

    await _gives(admin_client, order, 15_000)
    await _gives(admin_client, order, 5_000)

    assert await went_back(leo, order) == [20_000] * 4


async def test_a_cancelled_order_says_it_too(paid_with, went_back, admin_client, web, db_session):  # noqa: F811
    leo, order = await paid_with(loyalty=0, affiliate=0, status=OrderStatus.CANCELLED)
    sent = await admin_client.post(f"/orders/{order.id}/refund/send", json={"amount": 60_000})
    assert sent.status_code == 200, sent.text
    assert await went_back(leo, order) == [0] * 4

    got = await web(leo, "POST", f"/orders/{order.id}/refund/confirm", json={"code": sent.json()["code"]})

    assert got.status_code == 200, got.text
    assert await went_back(leo, order) == [60_000] * 4


async def test_gold_that_was_given_back_and_paid_again_is_not_with_them(account, bought, went_back, admin_client):  # noqa: F811
    """A part of the payment went back before the order was paid whole: it goes on with all of its gold."""
    eva = await account("Eva")
    order = await bought(eva, 60_000, status=OrderStatus.PENDING, booster_id=None, gold_paid=40_000)

    await _gives(admin_client, order, 40_000)
    assert await went_back(eva, order) == [40_000] * 4
    await _gives(admin_client, order, 10_000, "payment")
    assert await went_back(eva, order) == [30_000] * 4
    await _gives(admin_client, order, 50_000, "payment")
    assert await went_back(eva, order) == [0] * 4

    await _gives(admin_client, order, 5_000)  # and now it is with them
    assert await went_back(eva, order) == [5_000] * 4


async def test_gold_that_arrives_for_a_cancelled_order_does_not_hide_what_went_back(paid_with, went_back, admin_client, web):  # noqa: F811
    """It is no payment: it goes back too."""
    leo, order = await paid_with(loyalty=0, affiliate=0, status=OrderStatus.CANCELLED)

    async def give(gold: int) -> None:
        code = (await admin_client.post(f"/orders/{order.id}/refund/send", json={"amount": gold})).json()["code"]
        assert (await web(leo, "POST", f"/orders/{order.id}/refund/confirm", json={"code": code})).status_code == 200

    await give(60_000)
    await _gives(admin_client, order, 7_000, "payment")
    assert await went_back(leo, order) == [60_000] * 4
    await give(7_000)
    assert await went_back(leo, order) == [67_000] * 4


async def test_what_they_do_on_their_page_does_not_take_away_what_went_back(account, bought, web, admin_client):  # noqa: F811
    """The page puts these answers over what it shows."""
    eva = await account("Eva")
    order = await bought(eva, 60_000, status=OrderStatus.PENDING, booster_id=None, gold_paid=30_000)
    await _gives(admin_client, order, 30_000)

    for action in ("submit-payment", "cancel"):
        answer = await web(eva, "POST", f"/orders/{order.id}/{action}")
        assert answer.status_code == 200, answer.text
        assert answer.json()["given_back"] == 30_000, action


async def test_who_does_an_order_does_not_read_what_went_back(paid_with, solve, admin_client, booster_client):  # noqa: F811
    leo, order = await paid_with(status=OrderStatus.IN_PROGRESS)
    await _gives(admin_client, order, 15_000)

    page = await booster_client.get(f"/orders/lookup/{order.order_number}")

    assert page.status_code == 200 and "given_back" not in page.json()
    listed = (await booster_client.get("/orders/", params={"booster_orders": True})).json()["orders"]
    assert [one["given_back"] for one in listed if one["order_number"] == order.order_number] == [None]
    # Nor if they ask for the two lists at once: they get their list of booster, as it always is
    both = (await booster_client.get("/orders/", params={"booster_orders": True, "my_orders": True})).json()["orders"]
    assert both == listed


# ---------------------------------------------------------------------------------------------- the search of their orders


async def test_their_own_name_is_not_looked_for_in_their_orders(account, bought, web, admin_client, db_session, test_service):  # noqa: F811
    """All of the orders are theirs: who is called "RaidLord" and wrote "raid" read all of them."""
    lord = await account("RaidLord")
    key = await bought(lord, status=OrderStatus.COMPLETED)
    raid = await bought(lord, status=OrderStatus.COMPLETED, service_id=None, notes=f"{CUSTOM_REQUEST}Heroic raid\n\nSaturday")

    async def found(text: str) -> list[str]:
        page = (await web(lord, "GET", "/orders/", params={"my_orders": True, "search": text})).json()
        assert page["total"] == len(page["orders"])
        return [one["order_number"] for one in page["orders"]]

    assert await found("raid") == [raid.order_number]
    assert await found(key.order_number.lower()) == [key.order_number]
    assert await found(test_service.name) == [key.order_number]
    # An admin looks for a customer in the orders of everybody
    of_admins = (await admin_client.get("/orders/", params={"search": "raidlord"})).json()["orders"]
    assert {one["order_number"] for one in of_admins} == {key.order_number, raid.order_number}


# ------------------------------------------------------------------------------------------------ their disputes


async def test_a_dispute_names_its_order_and_keeps_the_time_limits_for_the_admins(  # noqa: F811
    account, bought, web, admin_client, db_session, test_service,
):
    eva = await account("Eva")
    order = await bought(eva, status=OrderStatus.COMPLETED)
    breach = {"breach_type": "completion", "status": "breached", "expected_by": None, "time_over_minutes": 90, "created_at": None}
    dispute = Dispute(
        order_id=order.id, customer_id=eva.id, category=DisputeCategory.TIMING, subject="Late", description="It took two days",
        context_snapshot={"timeline": [], "sla_breaches": [breach], "payment_status": {}},
    )
    db_session.add(dispute)
    await db_session.commit()

    listed, = (await web(eva, "GET", "/operations/disputes/my")).json()["disputes"]
    theirs = (await web(eva, "GET", f"/operations/disputes/{dispute.id}")).json()
    of_admins = (await admin_client.get(f"/operations/disputes/{dispute.id}")).json()

    assert listed["service_name"] == theirs["service_name"] == of_admins["service_name"] == order.sold_as(test_service)
    assert "sla_breaches" not in theirs["context"] and of_admins["context"]["sla_breaches"] == [breach]


async def test_an_order_says_which_dispute_it_has_open(account, bought, web, admin_client, db_session):  # noqa: F811
    """My Orders offered to open another one. Nobody else reads it there, and one that is over opens nothing."""
    eva, bruno = await account("Eva"), await account("Bruno")
    order, other = await bought(eva, status=OrderStatus.COMPLETED), await bought(eva, status=OrderStatus.COMPLETED)
    of_somebody_else = await bought(bruno, status=OrderStatus.COMPLETED)

    async def read(who) -> dict[str, list]:
        listed = (await web(who, "GET", "/orders/", params={"my_orders": True})).json()["orders"]
        pages = {one["order_number"]: (await web(who, "GET", f"/orders/lookup/{one['order_number']}")).json() for one in listed}
        return {one["order_number"]: [one["open_dispute_id"], pages[one["order_number"]].get("open_dispute_id")] for one in listed}

    assert await read(eva) == {order.order_number: [None, None], other.order_number: [None, None]}
    opened = await web(eva, "POST", "/operations/disputes", json={
        "order_id": str(order.id), "category": "timing", "subject": "Late", "description": "It took two days"})
    assert opened.status_code == 200, opened.text
    dispute = opened.json()["id"]

    assert await read(eva) == {order.order_number: [dispute, dispute], other.order_number: [None, None]}
    assert await read(bruno) == {of_somebody_else.order_number: [None, None]}
    every = (await admin_client.get("/orders/", params={"page_size": 100})).json()["orders"]
    assert {one["open_dispute_id"] for one in every} == {None}  # the admins have their own page of them

    assert (await admin_client.post(f"/operations/disputes/{dispute}/resolve", json={
        "resolution_type": "no_action", "resolution_notes": "They have what they bought"})).status_code == 200
    assert await read(eva) == {order.order_number: [None, None], other.order_number: [None, None]}


async def test_a_dispute_that_an_admin_opened_for_them_is_offered_too(account, bought, web, admin_client):  # noqa: F811
    """They read it and add to it in My Disputes, as if they had opened it."""
    eva = await account("Eva")
    order = await bought(eva, status=OrderStatus.COMPLETED)
    opened = await admin_client.post("/operations/disputes", json={
        "order_id": str(order.id), "category": "timing", "subject": "Late", "description": "It took two days"})
    assert (await web(eva, "GET", f"/operations/disputes/{opened.json()['id']}")).status_code == 200

    listed, = (await web(eva, "GET", "/orders/", params={"my_orders": True})).json()["orders"]

    assert listed["open_dispute_id"] == opened.json()["id"]
    again = await web(eva, "POST", "/operations/disputes", json={
        "order_id": str(order.id), "category": "timing", "subject": "Late", "description": "It took two days"})
    assert (again.status_code, again.json()["detail"]) == (409, "You have a dispute open about this order already. Add to it in My Disputes.")


@pytest.mark.parametrize("opens", ["the customer", "an admin"])
async def test_the_page_of_an_order_tells_an_admin_which_dispute_it_has_open(opens, account, bought, web, admin_client, db_session):  # noqa: F811
    """Whoever manages the orders opens one for its customer there, or goes to the one that there is. Nobody else reads it with the order."""
    eva, bea = await account("Eva"), await account("Bea", role=UserRole.BOOSTER, roles=["customer", "booster"])
    order, other = await bought(eva, status=OrderStatus.IN_PROGRESS, booster_id=bea.id), await bought(eva, status=OrderStatus.COMPLETED)
    asks = {"json": {"order_id": str(order.id), "category": "timing", "subject": "Late", "description": "It took two days"}}

    async def read() -> list:
        return [(await admin_client.get(f"/orders/{one.id}")).json()["open_dispute_id"] for one in (order, other)]

    assert await read() == [None, None]
    made = await (web(eva, "POST", "/operations/disputes", **asks) if opens == "the customer" else admin_client.post("/operations/disputes", **asks))
    dispute = made.json()["id"]
    assert await read() == [dispute, None]
    for who in (eva, bea):
        assert "open_dispute_id" not in (await web(who, "GET", f"/orders/{order.id}")).json()

    solved = await admin_client.post(f"/operations/disputes/{dispute}/resolve", json={
        "resolution_type": "no_action", "resolution_notes": "They have what they bought"})
    assert solved.status_code == 200 and await read() == [None, None]


async def test_the_page_of_an_order_tells_an_admin_that_its_customer_is_gone(account, bought, admin_client, db_session):  # noqa: F811
    """A dispute that they open for one is told to nobody."""
    eva = await account("Eva")
    order = await bought(eva, status=OrderStatus.COMPLETED)

    async def is_gone() -> bool:
        return (await admin_client.get(f"/orders/{order.id}")).json()["customer_is_deleted"]

    assert await is_gone() is False
    eva.deleted_at = datetime(2026, 12, 30, 10)  # as the account that keeps its orders (services/accounts.py)
    await db_session.commit()
    assert await is_gone() is True


async def test_their_disputes_come_in_pages(account, bought, web, db_session):  # noqa: F811
    """It gave the last twenty, and did not say that there were more."""
    eva, at = await account("Eva"), datetime(2026, 12, 30, 10)
    order = await bought(eva, status=OrderStatus.COMPLETED)
    made = [Dispute(
        order_id=order.id, customer_id=eva.id, category=DisputeCategory.TIMING, subject=f"Number {n}", description="It took two days",
        status=DisputeStatus.CLOSED, created_at=at + timedelta(minutes=n // 2),
    ) for n in range(23)]
    db_session.add_all(made)
    await db_session.commit()

    async def page(**asked) -> dict:
        answer = await web(eva, "GET", "/operations/disputes/my", params=asked)
        assert answer.status_code == 200, answer.text
        return answer.json()

    first, second = await page(), await page(page=2)
    assert [(one["total"], one["page"], one["page_size"], len(one["disputes"])) for one in (first, second)] == [(23, 1, 20, 20), (23, 2, 20, 3)]
    assert first["disputes"][0]["subject"] == "Number 22" and second["disputes"][-1]["subject"] in ("Number 0", "Number 1")
    assert {one["id"] for one in first["disputes"] + second["disputes"]} == {str(one.id) for one in made}  # each one in one page
    assert (await page(status="open"))["total"] == 0
    for wrong in ({"page": 0}, {"page_size": 101}):
        assert (await web(eva, "GET", "/operations/disputes/my", params=wrong)).status_code == 422


# --------------------------------------------------------------------------------------- the bell and Settings


async def test_the_bell_can_show_every_notice_in_one_answer(account, web, db_session):  # noqa: F811
    eva = await account("Eva")
    db_session.add_all([
        Notification(user_id=eva.id, type=NotificationType.PROGRESS_UPDATE, title=f"Notice {n}", message="It goes on") for n in range(120)
    ])
    await db_session.commit()

    first = (await web(eva, "GET", "/notifications", params={"page_size": 10})).json()
    every = (await web(eva, "GET", "/notifications", params={"page_size": 1000})).json()

    assert (len(first["notifications"]), first["total"], len(every["notifications"])) == (10, 120, 120)
    assert len({one["id"] for one in every["notifications"]}) == 120
    assert (await web(eva, "GET", "/notifications", params={"page_size": 1001})).status_code == 422


async def test_notices_of_the_same_moment_are_in_one_page_each(account, web, db_session):  # noqa: F811
    """Each page is another query: without an order between them, one would be in two pages and another one in none."""
    eva, at = await account("Eva"), datetime(2026, 12, 30, 10)
    made = [Notification(user_id=eva.id, type=NotificationType.PROGRESS_UPDATE, title=f"Notice {n}", message="It goes on", created_at=at) for n in range(12)]
    db_session.add_all(made)
    await db_session.commit()

    pages = [(await web(eva, "GET", "/notifications", params={"page": page, "page_size": 6})).json()["notifications"] for page in (1, 2)]

    assert [one["id"] for page in pages for one in page] == sorted(str(one.id) for one in made)


async def test_nobody_is_asked_about_emails_that_are_not_sent(account, web, admin_client, db_session):  # noqa: F811
    eva = await account("Eva", email_marketing=True)

    for answer in (
        await web(eva, "PATCH", "/auth/me", json={"battle_tag": "Eva#1234", "email_marketing": False}),
        await admin_client.patch(f"/admin/users/{eva.id}", json={"battle_tag": "Eva#1234", "email_marketing": False}),
    ):
        assert answer.status_code == 200, answer.text
        assert answer.json()["battle_tag"] == "Eva#1234" and "email_marketing" not in answer.json()
    assert await db_session.scalar(select(User.email_marketing).where(User.id == eva.id)) is True
