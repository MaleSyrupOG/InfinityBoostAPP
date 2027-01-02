"""An admin hides a review and shows it again.

Covers:
- A hidden one is not in Home nor in the profile of the booster, whose page can be in the cache or be read at that moment, and
  counts in no average: the one of each booster of the team, their figures, their trends and the ones of the page of the admins.
  Shown again, all of it is as it was
- Who wrote it reads it and changes it as before, and it stays hidden. The admins see that it is hidden, since when and who did it,
  also when the account of that admin is gone
- It asks for the permission of the page, leaves one line in the Audit Log each time that something changes, and is said once
  if two admins do it at the same time
- Whoever did the order, alone, in its team or in its raid run, leaves its review to another admin, and reads so in the list. The owner can
- The public lists do not say what the customer of a custom order asked for
- Going back to the version of before, what was hidden does not come out: it is private
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import delete, func, select, text

from app.config import get_settings
from app.models.audit import AuditLog
from app.models.customer import Review
from app.models.order import BoosterRole, Order, OrderBooster, OrderBoosterStatus, OrderStatus, Region, _utc_now_naive
from app.models.raid import RaidRun, RaidSignup
from app.models.user import User, UserRole
from app.permissions import MANAGE_ORDERS, MANAGE_PAYMENTS
from app.redis import redis_client
from tests.test_friend_reward import account, bought, together, web  # noqa: F401  fixtures
from tests.test_payment_deadline import _migration_sql
from tests.test_team_invitations import _ok

pytestmark = pytest.mark.asyncio(loop_scope="session")

MIGRATION = "090_hidden_reviews"


@pytest.fixture
async def buyer(account):  # noqa: F811
    return await account("Zoë")


@pytest.fixture
def boss(account):  # noqa: F811
    async def one(name: str = "Boss", *allowed: str) -> User:
        return await account(name, role=UserRole.ADMIN, roles=["customer", "admin"], admin_permissions=list(allowed or [MANAGE_ORDERS]))
    return one


@pytest.fixture
def wrote(bought, web):  # noqa: F811
    """A review of an order that ended."""
    async def write(buyer: User, rating: int = 1, comment: str | None = "Awful", survey: dict | None = None, **values) -> dict:
        order = await bought(buyer, status=OrderStatus.COMPLETED, **values)
        return await _ok(web(buyer, "POST", "/customer/reviews", json={
            "order_id": str(order.id), "rating": rating, "comment": comment, **(survey or {}),
        }))
    return write


@pytest.fixture
def put(web):  # noqa: F811
    async def change(who: User, review: dict, is_hidden: bool = True):
        return await web(who, "PUT", f"/admin/reviews/{review['id']}/hidden", json={"is_hidden": is_hidden})
    return change


async def _average(db_session, who) -> float | None:
    return await db_session.scalar(select(User.average_rating).where(User.id == who.id))


async def _lines(db_session, review: dict) -> list[AuditLog]:
    return list(await db_session.scalars(
        select(AuditLog).where(AuditLog.resource_type == "review", AuditLog.resource_id == review["id"]).order_by(AuditLog.created_at)
    ))


async def test_a_hidden_review_is_nowhere_in_public_and_comes_back(wrote, put, boss, buyer, client, web, booster_user, db_session):  # noqa: F811
    good, bad = await wrote(buyer, 5, "Fast and kind"), await wrote(buyer, 1)
    admin, page = await boss(), f"/customer/boosters/{booster_user.id}"

    async def public() -> tuple:
        home = {one["id"] for one in await _ok(client.get("/customer/reviews", params={"limit": 100}))} & {good["id"], bad["id"]}
        profile = await _ok(client.get(f"{page}/reviews"))
        figures = await _ok(web(booster_user, "GET", "/orders/my-performance"))
        return (
            home, {one["id"] for one in profile["reviews"]}, profile["total"], (await _ok(client.get(page)))["average_rating"],
            (figures["average_rating"], figures["review_count"]),
        )

    both, one = {good["id"], bad["id"]}, {good["id"]}
    assert await public() == (both, both, 2, 3.0, (3.0, 2))  # and the page of the booster is in the cache now

    assert (await put(admin, bad)).status_code == 200
    assert await public() == (one, one, 1, 5.0, (5.0, 1))

    assert (await put(admin, bad, False)).status_code == 200
    assert await public() == (both, both, 2, 3.0, (3.0, 2))


async def test_who_reads_the_profile_while_it_is_hidden_does_not_leave_it_there(wrote, put, boss, buyer, client, booster_user, monkeypatch):
    """They read it before, and keep their page for the ones who come after it was hidden."""
    bad, admin, profile = await wrote(buyer, 1), await boss(), f"/customer/boosters/{booster_user.id}/reviews"
    keep = redis_client.setex

    async def late(key, *rest):
        monkeypatch.setitem(vars(redis_client), "setex", keep)
        await _ok(put(admin, bad))
        return await keep(key, *rest)

    monkeypatch.setitem(vars(redis_client), "setex", late)
    assert (await _ok(client.get(profile)))["total"] == 1

    assert (await _ok(client.get(profile)))["total"] == 0


async def test_it_counts_in_no_trend(wrote, put, boss, buyer, web, booster_user, db_session):  # noqa: F811
    now, admin = _utc_now_naive(), await boss()
    *_, bad = written = [await wrote(buyer, stars) for stars in (4, 5, 1)]
    for review, days in zip(written, (10, 1, 1)):  # the first one is of the days before, which they are compared with
        db_session.add(OrderBooster(
            order_id=uuid.UUID(review["order_id"]), booster_id=booster_user.id, role=BoosterRole.LEAD,
            status=OrderBoosterStatus.COMPLETED, payout_amount=1000, completed_at=now - timedelta(days=days),
        ))
    await db_session.commit()
    days = {"start_date": (now - timedelta(days=6)).date().isoformat(), "end_date": now.date().isoformat(), "granularity": "month"}

    async def trends() -> tuple:
        mine = await _ok(web(booster_user, "GET", "/orders/my-performance/trends", params=days))
        theirs = await _ok(web(admin, "GET", f"/analytics/booster-performance/{booster_user.id}/trends", params=days))
        return [one["avg_rating"] for one in mine["data"]], [one["avg_rating"] for one in theirs["data"]], mine["comparison"]["rating_delta"]

    assert await trends() == ([3.0], [3.0], -25.0)

    await _ok(put(admin, bad))
    assert await trends() == ([5.0], [5.0], 25.0)

    await _ok(put(admin, bad, False))
    assert await trends() == ([3.0], [3.0], -25.0)


async def test_without_another_review_there_is_no_average(wrote, put, boss, buyer, booster_user, db_session):
    review = await wrote(buyer, 1)
    assert await _average(db_session, booster_user) == 1

    await _ok(put(await boss(), review))

    assert await _average(db_session, booster_user) is None


async def test_the_booster_does_not_read_its_stars_in_their_jobs(wrote, put, boss, buyer, web, booster_user):  # noqa: F811
    review = await wrote(buyer, 1)

    await _ok(put(await boss(), review))

    job, = (await _ok(web(booster_user, "GET", "/orders/my-completed")))["jobs"]
    assert job["rating"] is None


async def test_who_wrote_it_reads_it_and_changes_it_and_it_stays_hidden(wrote, put, boss, buyer, web, client, booster_user, db_session):  # noqa: F811
    review = await wrote(buyer, 1)
    await _ok(put(await boss(), review))

    read = await _ok(web(buyer, "GET", f"/customer/orders/{review['order_id']}/review"))
    changed = await _ok(web(buyer, "PUT", f"/customer/reviews/{review['id']}", json={"rating": 2, "comment": "Awful, truly", "is_public": True}))

    assert (read["id"], read["comment"], read["is_public"]) == (review["id"], "Awful", True)
    assert (changed["rating"], changed["comment"]) == (2, "Awful, truly")
    assert "hidden" not in read and "hidden" not in changed
    assert (await _ok(web(buyer, "GET", f"/customer/orders/{review['order_id']}/has-review")))["has_review"] is True
    assert (await _ok(client.get(f"/customer/boosters/{booster_user.id}/reviews")))["total"] == 0
    assert await _average(db_session, booster_user) is None


async def test_the_admins_see_that_it_is_hidden_and_who_did_it(wrote, put, boss, buyer, web):  # noqa: F811
    details = ("communication_rating", "speed_rating", "skill_rating")
    good = await wrote(buyer, 5, None, {**dict.fromkeys(details, 5), "would_recommend": True})
    bad = await wrote(buyer, 1, survey={**dict.fromkeys(details, 1), "would_recommend": False})
    admin, other = await boss("Áña"), await boss("Other")

    async def listed() -> tuple[dict, dict]:
        answer = await _ok(web(other, "GET", "/admin/reviews"))
        return {one["id"]: one["hidden"] for one in answer["reviews"]}, answer

    hidden, answer = await listed()
    assert hidden[bad["id"]] is None and hidden[good["id"]] is None
    everything = answer["stats"]

    said = await _ok(put(admin, bad))
    hidden, answer = await listed()

    assert said["hidden"] == hidden[bad["id"]] and hidden[bad["id"]]["by"] == "Áña" and hidden[bad["id"]]["at"]
    assert hidden[good["id"]] is None
    # The list has it, and the figures of the page are the ones that the website says
    stats = answer["stats"]
    assert (answer["total"], stats["total_reviews"]) == (everything["total_reviews"], everything["total_reviews"])
    assert stats["rating_distribution"]["1"] == everything["rating_distribution"]["1"] - 1
    assert stats["rating_distribution"]["5"] == everything["rating_distribution"]["5"]
    for figure in ("average_rating", "average_communication", "average_speed", "average_skill", "recommend_rate"):
        assert stats[figure] > everything[figure], figure


async def test_each_change_has_its_line_in_the_audit_log(wrote, put, boss, buyer, web, db_session):  # noqa: F811
    review, admin = await wrote(buyer, 1), await boss()
    order = (await _ok(web(admin, "GET", "/admin/reviews")))["reviews"][0]["order_number"]

    for is_hidden in (True, True, False, False):  # the second of each one changes nothing
        assert (await put(admin, review, is_hidden)).status_code == 200

    lines = await _lines(db_session, review)
    assert [(line.action, line.user_name, line.resource_name) for line in lines] == [("review_hidden", "Boss", order), ("review_shown", "Boss", order)]
    # Neither who wrote it nor what: both can ask for it to be deleted, and this line stays
    assert "Awful" not in str(lines[0].details) and "Zoë" not in str(lines[0].details)


async def test_it_keeps_who_hid_it_first(wrote, put, boss, buyer, db_session):
    review = await wrote(buyer, 1)
    await _ok(put(await boss("First"), review))

    again = await _ok(put(await boss("Second"), review))

    assert again["hidden"]["by"] == "First"


async def test_it_stays_hidden_when_the_account_of_who_did_it_is_deleted(wrote, put, boss, buyer, web, admin_client, db_session):  # noqa: F811
    """Only somebody who is no admin any more can be deleted."""
    review, former = await wrote(buyer, 1), await boss("Former")
    await _ok(put(former, review))
    former.role, former.roles, former.admin_permissions = UserRole.CUSTOMER, ["customer"], []
    await db_session.commit()

    await _ok(admin_client.delete(f"/admin/users/{former.id}"))

    db_session.expire_all()
    listed = (await _ok(admin_client.get("/admin/reviews")))["reviews"]
    assert next(one for one in listed if one["id"] == review["id"])["hidden"]["by"] == "Deleted user"


async def test_it_asks_for_the_permission_of_the_page(wrote, put, boss, buyer, booster_user, db_session):
    review = await wrote(buyer, 1)

    refused = await put(await boss("Clerk", MANAGE_PAYMENTS), review)
    assert (refused.status_code, refused.json()["detail"]) == (
        403, "Your admin account has no permission to manage orders. The owner of the website can give it to you in Users")
    for who in (buyer, booster_user):
        assert (await put(who, review)).status_code == 403
    assert await db_session.scalar(select(Review.hidden_at).where(Review.id == uuid.UUID(review["id"]))) is None
    assert await _lines(db_session, review) == []


ANOTHER_DOES_IT = "You did this order, or led it, so another admin hides its review or shows it again."


@pytest.mark.parametrize("how", ["alone", "in its team", "left it", "in its run", "led its run"])
async def test_nobody_hides_the_review_of_their_own_work(how, wrote, put, boss, buyer, web, monkeypatch, db_session):  # noqa: F811
    admin, other = await boss("Bea"), await boss("Other")
    admin.roles = ["customer", "admin", "booster"]
    review = await wrote(buyer, 1, **({"booster_id": admin.id} if how == "alone" else {}))
    order = await db_session.get(Order, uuid.UUID(review["order_id"]))
    if how in ("in its team", "left it"):
        order.required_boosters = 2
        db_session.add(OrderBooster(
            order_id=order.id, booster_id=admin.id, role=BoosterRole.MDPS, accepted_at=_utc_now_naive(),
            status=OrderBoosterStatus.COMPLETED if how == "in its team" else OrderBoosterStatus.REASSIGNED,
        ))
    elif how != "alone":
        now = _utc_now_naive()
        run = RaidRun(
            service_id=order.service_id, region=Region.EU, status="completed", start_at=now, cancel_until=now, sales_close_at=now, seats=5, boosters=10,
            leader_extra_bp=0, boosters_rate_bp=6500, created_by_id=other.id, leader_id=admin.id if how == "led its run" else None)
        db_session.add(run)
        await db_session.flush()
        order.raid_run_id = run.id
        if how == "in its run":
            db_session.add(RaidSignup(run_id=run.id, booster_id=admin.id, character_class="mage", spec="fire", status="finished"))
    await db_session.commit()

    async def listed(who: User) -> bool:
        return next(one for one in (await _ok(web(who, "GET", "/admin/reviews")))["reviews"] if one["id"] == review["id"])["is_about_them"]

    for is_hidden in (True, False):
        refused = await put(admin, review, is_hidden)
        assert (refused.status_code, refused.json()["detail"]) == (403, ANOTHER_DOES_IT)
    assert (await listed(admin), await listed(other)) == (True, False)
    assert await _lines(db_session, review) == []

    await _ok(put(other, review))
    monkeypatch.setattr(get_settings(), "owner_discord_id", admin.discord_id)
    assert not await listed(admin)
    await _ok(put(admin, review, False))


async def test_who_was_only_invited_can(wrote, put, boss, buyer, db_session):
    admin, review = await boss("Bea"), await wrote(buyer, 1)
    db_session.add(OrderBooster(
        order_id=uuid.UUID(review["order_id"]), booster_id=admin.id, role=BoosterRole.MDPS, status=OrderBoosterStatus.DECLINED))
    await db_session.commit()

    await _ok(put(admin, review))


async def test_a_review_that_is_not_there_is_not_found(put, boss):
    assert (await put(await boss(), {"id": str(uuid.uuid4())})).status_code == 404


async def test_two_admins_at_once_write_one_line(together, client, session_factory):  # noqa: F811
    """Each request has its own connection, as in the server."""
    from fastapi import BackgroundTasks

    from app.routers.admin.reviews import HideReview, set_hidden

    writer = await together.person("Writer")
    admins = [await together.person(name, role=UserRole.ADMIN, roles=["customer", "admin"], admin_permissions=[MANAGE_ORDERS]) for name in ("One", "Two")]
    order = await together.order(writer)
    async with session_factory() as session:
        session.add(review := Review(id=uuid.uuid4(), order_id=order.id, customer_id=writer.id, rating=1, comment="Awful"))
        await session.commit()
        review_id = review.id
    try:
        async def hide(admin):
            async with session_factory() as session:
                return await set_hidden(review_id, HideReview(is_hidden=True), await session.get(User, admin.id), session)

        said = await asyncio.gather(*(hide(admin) for admin in admins))
        async with session_factory() as session:
            lines = await session.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.resource_id == str(review_id)))
        assert lines == 1 and said[0]["hidden"]["by"] == said[1]["hidden"]["by"]
    finally:
        async with session_factory() as session:
            await session.execute(delete(AuditLog).where(AuditLog.resource_id == str(review_id)))
            await session.execute(delete(Review).where(Review.id == review_id))
            await session.commit()


async def test_the_public_lists_do_not_say_what_a_custom_order_asked_for(wrote, buyer, client, web, boss, booster_user):  # noqa: F811
    asked = "Custom Request: My friend Marindra needs a mount\n\nCall me"
    review = await wrote(buyer, 5, "Great", service_id=None, notes=asked)

    home = next(one for one in await _ok(client.get("/customer/reviews", params={"limit": 100})) if one["id"] == review["id"])
    profile, = (await _ok(client.get(f"/customer/boosters/{booster_user.id}/reviews")))["reviews"]

    assert home["service_name"] == profile["service_name"] == "Custom Order"
    # Who bought it and who runs it read it whole
    mine = await _ok(web(buyer, "GET", f"/customer/orders/{review['order_id']}/review"))
    theirs = next(one for one in (await _ok(web(await boss(), "GET", "/admin/reviews")))["reviews"] if one["id"] == review["id"])
    assert mine["service_name"] == theirs["service_name"] == "[Custom] My friend Marindra needs a mount"


async def test_going_back_leaves_a_hidden_one_private(db_session, wrote, put, boss, buyer):
    shown, hidden = await wrote(buyer, 3), await wrote(buyer, 1)
    await _ok(put(await boss(), hidden))

    for name in ("DOWNGRADE", "UPGRADE"):
        for statement in _migration_sql(MIGRATION, name):
            await db_session.execute(text(statement))

    for review, is_public in ((shown, True), (hidden, False)):
        kept = await db_session.execute(text("SELECT is_public, hidden_at, hidden_by_id FROM reviews WHERE id = :id"), {"id": uuid.UUID(review["id"])})
        assert tuple(kept.one()) == (is_public, None, None)
