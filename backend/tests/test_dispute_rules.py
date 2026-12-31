"""Whose a dispute is, and what an admin can answer to it.

Covers:
- A dispute that an admin opens for a customer is one of theirs: they hear that it was opened, read it in My Disputes, where they can add files, and
  its ticket in Discord is for them. Who opened it is only for the admins, as their notes are
- A dispute suspends nobody: that is not an answer any more, and an old one still says it. A warning leads to that booster in Users
- Nobody chooses a priority: the ones that are not solved go first, the newest before the others
"""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.models.notification import Notification
from app.models.operations import Dispute, DisputeCategory, DisputeMessage, DisputeResolution, DisputeStatus
from app.models.order import Order, OrderStatus
from app.models.user import User
from tests.test_dispute_refunds import FULL, NOTES, balances, paid_with, solve  # noqa: F401  fixtures
from tests.test_disputes import VALID_PNG
from tests.test_friend_reward import account, bought, web  # noqa: F401  fixtures
from tests.test_payment_deadline import _now
from tests.test_who_hears import told  # noqa: F401  a fixture

pytestmark = pytest.mark.asyncio(loop_scope="session")

ABOUT = {"category": "timing", "subject": "It is late", "description": "Nobody has come to do it"}


@pytest.fixture
def for_them(admin_client):
    """An admin opens one for the customer of an order."""
    async def make(order: Order) -> str:
        opened = await admin_client.post("/operations/disputes", json={"order_id": str(order.id), **ABOUT})
        assert opened.status_code == 200, opened.text
        return opened.json()["id"]
    return make


@pytest.fixture
def bell(db_session):
    async def of(who: User) -> list[tuple[str, str, str | None]]:
        rows = await db_session.execute(
            select(Notification.title, Notification.message, Notification.url).where(Notification.user_id == who.id).order_by(Notification.created_at))
        return [tuple(row) for row in rows]
    return of


# ------------------------------------------------------------------------------------ one that an admin opens


async def test_the_customer_hears_that_it_was_opened_reads_it_and_answers_it(paid_with, for_them, bell, web, told, admin_user, admin_client):  # noqa: F811
    leo, order = await paid_with()

    dispute = await for_them(order)

    assert await bell(leo) == [(
        "Dispute Opened", f"An admin opened a dispute for you about order {order.order_number}: It is late. Read it in My Disputes, where "
        "you can add pictures or files, and answer in its Discord ticket.", f"/disputes?dispute={dispute}",
    )]
    mine, = (await web(leo, "GET", "/operations/disputes/my")).json()["disputes"]
    assert (mine["id"], mine["subject"], mine["can_open"]) == (dispute, "It is late", True)
    page = (await web(leo, "GET", f"/operations/disputes/{dispute}")).json()
    assert (page["customer"]["id"], page["customer"]["name"]) == (str(leo.id), "Leo")
    sent = await web(leo, "POST", f"/operations/disputes/{dispute}/evidence", files={"file": ("a.png", VALID_PNG, "image/png")})
    assert sent.status_code == 200, sent.text
    # It is not one of the admin's own
    assert (await admin_client.get("/operations/disputes/my")).json()["disputes"] == []


async def test_its_ticket_in_discord_is_for_the_customer(paid_with, for_them, told, admin_user):  # noqa: F811
    leo, order = await paid_with()

    await for_them(order)

    opened, = told.of("dispute-created")
    assert (opened["customer_discord_id"], opened["customer_name"]) == (leo.discord_id, "Leo")
    assert admin_user.discord_id not in str(opened)
    assert told.of("notification") == []  # its ticket calls them already


async def test_without_its_ticket_they_hear_it_in_a_private_message(paid_with, for_them, bell, told):  # noqa: F811
    leo, order = await paid_with()
    told.refuses = {"dispute-created": 500}

    dispute = await for_them(order)

    says = f"An admin opened a dispute for you about order {order.order_number}: It is late. Read it in My Disputes, where you can add " \
        "pictures or files. Its Discord ticket could not be opened, so an admin will write to you."
    assert await bell(leo) == [("Dispute Opened", says, f"/disputes?dispute={dispute}")]
    private, = told.of("notification")
    assert (private["discord_id"], private["title"], private["message"], private["url"]) == (
        leo.discord_id, "Dispute Opened", says, f"/disputes?dispute={dispute}")
    staff, = told.of("admin-notice")
    assert staff["message"].startswith(f"TestAdmin opened a dispute for Leo about order {order.order_number}: It is late. Discord did not open its ticket")


async def test_only_the_admins_read_who_opened_it_and_their_notes(paid_with, for_them, web, admin_client, admin_user, booster_user, db_session):  # noqa: F811
    leo, order = await paid_with()
    dispute = await for_them(order)
    db_session.add(DisputeMessage(dispute_id=uuid.UUID(dispute), author_id=admin_user.id, message="He says it every week", is_internal=True))
    await db_session.commit()

    page = (await admin_client.get(f"/operations/disputes/{dispute}")).json()
    listed, = (await admin_client.get("/operations/disputes")).json()["disputes"]
    assert page["opened_by"] == listed["opened_by"] == {"id": str(admin_user.id), "name": "TestAdmin"}
    assert (page["customer"]["name"], listed["customer_id"], listed["customer_name"]) == ("Leo", str(leo.id), "Leo")
    assert [one["message"] for one in page["messages"]] == ["He says it every week"]

    for who in (leo, booster_user):
        read = (await web(who, "GET", f"/operations/disputes/{dispute}")).json()
        assert read["opened_by"] is None and read["messages"] == []
        assert str(admin_user.id) not in str(read) and "TestAdmin" not in str(read)


async def test_one_that_the_customer_opened_was_opened_by_nobody_else(paid_with, web, admin_client, bell, told):  # noqa: F811
    leo, order = await paid_with()

    opened = await web(leo, "POST", "/operations/disputes", json={"order_id": str(order.id), **ABOUT})

    assert opened.status_code == 200, opened.text
    assert (await admin_client.get(f"/operations/disputes/{opened.json()['id']}")).json()["opened_by"] is None
    assert await bell(leo) == []  # they know it


async def test_they_hear_the_end_as_of_one_of_theirs(paid_with, for_them, bell, told, admin_client, admin_user):  # noqa: F811
    leo, order = await paid_with()
    dispute = await for_them(order)
    told.clear()

    await admin_client.post(f"/operations/disputes/{dispute}/resolve", json={"resolution_type": "no_action", "resolution_notes": NOTES})

    page = f"/disputes?dispute={dispute}"
    assert (await bell(leo))[-1] == ("Dispute Resolved: No Action Needed", f"Your dispute for order {order.order_number} has been resolved.", page)
    assert (await bell(admin_user))[-1] == (
        "Dispute Resolved: No Action Needed", f"The dispute that you opened for order {order.order_number} has been resolved.", page)
    end, = told.of("dispute-resolved")
    assert end["customer_discord_id"] == leo.discord_id and "customer_page" not in end


# ---------------------------------------------------------------------------------------------- the answers


@pytest.mark.parametrize("answer, instead", [
    ("booster_suspended", "Answer it with a warning, and ban the booster in Users"), ("customer_banned", "Answer it, and ban the customer in Users"),
])
async def test_a_dispute_bans_nobody(answer, instead, paid_with, solve, booster_user, db_session):  # noqa: F811
    _, order = await paid_with()

    refused = await solve(order, {"resolution_type": answer})

    assert refused.status_code == 422
    assert f"A dispute bans nobody. {instead}" in refused.text
    dispute = await db_session.scalar(select(Dispute).where(Dispute.order_id == order.id).execution_options(populate_existing=True))
    warnings = await db_session.scalar(select(User.warning_count).where(User.id == booster_user.id))
    assert (dispute.status, dispute.resolution_type, warnings) == (DisputeStatus.OPEN, None, 0)


@pytest.mark.parametrize("answer", [DisputeResolution.BOOSTER_SUSPENDED, DisputeResolution.CUSTOMER_BANNED])
async def test_an_old_one_still_says_what_it_said(answer, paid_with, web, admin_client, db_session):  # noqa: F811
    leo, order = await paid_with()
    db_session.add(old := Dispute(
        order_id=order.id, customer_id=leo.id, category=DisputeCategory.BEHAVIOR, subject="Rude", description="They were rude to me",
        status=DisputeStatus.RESOLVED, resolution_type=answer, resolution_notes=NOTES, resolved_at=_now(),
    ))
    await db_session.commit()

    mine, = (await web(leo, "GET", "/operations/disputes/my")).json()["disputes"]
    page = (await admin_client.get(f"/operations/disputes/{old.id}")).json()

    assert mine["resolution_type"] == page["resolution"]["type"] == answer.value


async def test_the_notice_of_a_third_warning_opens_that_booster_in_users(paid_with, for_them, admin_client, booster_user, told, db_session):  # noqa: F811
    await db_session.execute(update(User).where(User.id == booster_user.id).values(warning_count=2))
    await db_session.commit()
    _, order = await paid_with()
    dispute = await for_them(order)

    solved = await admin_client.post(
        f"/operations/disputes/{dispute}/resolve", json={"resolution_type": "booster_warning", "resolution_notes": NOTES})

    assert solved.status_code == 200, solved.text
    notice = next(one for one in told.of("admin-notice") if one["title"].startswith("Booster Warning Threshold"))
    assert notice["url"] == f"/admin/people/users?user={booster_user.id}"


# --------------------------------------------------------------------------------------------- no priority


async def test_nobody_chooses_a_priority_nor_reads_one(paid_with, web, admin_client, told, db_session):  # noqa: F811
    leo, order = await paid_with()
    opened = await web(leo, "POST", "/operations/disputes", json={"order_id": str(order.id), **ABOUT, "priority": 3})
    assert opened.status_code == 200, opened.text

    answers = [
        (await web(leo, "GET", "/operations/disputes/my")).json()["disputes"][0], (await admin_client.get("/operations/disputes")).json()["disputes"][0],
        (await admin_client.get(f"/operations/disputes/{opened.json()['id']}")).json(), told.of("dispute-created")[0],
    ]

    assert [one for one in answers if "priority" in one] == []
    assert await db_session.scalar(select(Dispute.priority).where(Dispute.order_id == order.id)) == 1


async def test_the_newest_of_the_ones_to_solve_goes_first(paid_with, admin_client, db_session):  # noqa: F811
    leo, order = await paid_with(status=OrderStatus.IN_PROGRESS)
    db_session.add_all(Dispute(
        order_id=order.id, customer_id=leo.id, category=DisputeCategory.OTHER, subject=subject, description="It is not done", priority=priority,
        status=status, created_at=_now() - timedelta(days=days),
    ) for subject, priority, status, days in (
        ("old and high", 3, DisputeStatus.OPEN, 3), ("new", 1, DisputeStatus.OPEN, 1), ("solved", 3, DisputeStatus.RESOLVED, 0),
    ))
    await db_session.commit()

    listed = (await admin_client.get("/operations/disputes")).json()["disputes"]

    assert [one["subject"] for one in listed] == ["new", "old and high", "solved"]
