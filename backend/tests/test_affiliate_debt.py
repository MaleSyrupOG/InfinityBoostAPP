"""The commission of an affiliate that is taken back after they spent it is owed, and it comes off the next ones, as with an advertiser.

Covers:
- What is not in their balance any more is saved as what they owe: nothing goes below zero, and nothing is lost on the way
- The next commissions pay it first, and so does the balance that comes back of an order of theirs: they never have a balance and a debt
- If all the gold of the order is in it again, because its return was a mistake, the commission comes back, once
- They read how much they owe, and an admin does in Users. And what comes back to them says how much of it paid that (also of a seat of a raid
  run: test_raid_seats_end.py and test_raid_returns.py)
- An admin of the payments forgives it with a reason, once, and nobody does it for themselves. The Audit Log keeps it, and they hear it
- With two connections at once
"""

from __future__ import annotations

import asyncio
import uuid

import pytest
from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import delete, select, text, update

from app.models.audit import AuditAction, AuditLog
from app.models.marketing import Affiliate, AffiliateEarning, AffiliateReferral
from app.models.notification import Notification
from app.models.operations import Dispute, DisputeCategory
from app.models.order import Order, OrderStatus
from app.models.user import User, UserRole
from app.permissions import MANAGE_ORDERS, MANAGE_PAYMENTS, MANAGE_USERS
from app.routers.admin import payments
from app.websocket import manager
from tests.test_commissions_at_once import COMMISSION, _at_once, brought as at_once  # noqa: F401  a fixture
from tests.test_dispute_refunds import FULL, paid_with, solve  # noqa: F401  fixtures
from tests.test_friend_reward import account, bought, together, web  # noqa: F401  fixtures
from tests.test_payment_deadline import _migration_sql
from tests.test_team_invitations import pages, pushes  # noqa: F401  fixtures
from tests.test_who_hears import emails, heard, hears, told  # noqa: F401  most of them are fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

MIGRATION = "091_affiliate_debt"


@pytest.fixture
async def boss(account) -> User:  # noqa: F811
    return await account("Boss")


@pytest.fixture
async def theirs(boss, db_session) -> Affiliate:
    """Of the lowest tier: 5% of each order."""
    db_session.add(row := Affiliate(user_id=boss.id, referral_code=uuid.uuid4().hex[:10].upper(), is_active=True))
    await db_session.commit()
    return row


@pytest.fixture
async def leo(account, theirs, db_session) -> User:  # noqa: F811
    """A customer that they brought."""
    who = await account("Leo")
    db_session.add(AffiliateReferral(affiliate_id=theirs.id, referred_user_id=who.id, referral_code_used=theirs.referral_code))
    await db_session.commit()
    return who


@pytest.fixture
def ends(leo, bought, admin_client):  # noqa: F811
    async def one(gold: int = 100_000) -> Order:
        order = await bought(leo, gold)
        assert (await admin_client.post(f"/orders/{order.id}/complete")).status_code == 200
        return order
    return one


@pytest.fixture
def spends(boss, bought, theirs, db_session):  # noqa: F811
    """They pay an order of theirs with it."""
    async def some(gold: int) -> Order:
        await db_session.refresh(theirs)
        theirs.available_balance -= gold
        await db_session.commit()
        return await bought(boss, 1_000, affiliate_balance_used=gold, status=OrderStatus.CONFIRMED)
    return some


@pytest.fixture
def has(theirs, db_session):
    """Their balance, what they owe and what they have earned in all."""
    async def read() -> tuple[int, int, int]:
        await db_session.refresh(theirs)
        return theirs.available_balance, theirs.owes, theirs.total_earnings
    return read


@pytest.fixture
def writes(admin_client, db_session):
    """An admin writes gold down in an order, given back or arrived."""
    async def line(order: Order, kind: str, gold: int, by=None) -> None:
        await db_session.refresh(order)
        written = await (by or admin_client).post("/transactions", json={
            "order_id": str(order.id), "type": kind, "gold_amount": gold, "arrived_before": order.gold_paid,
            "character_received": "Friendly", "realm_received": "Silvermoon", **({"payment_code": order.verification_code} if kind == "payment" else {}),
        })
        assert written.status_code in (200, 201), written.text
    return line


@pytest.fixture
def takes_back(writes, admin_client, db_session):
    """All the gold of an order goes back: an admin writes it down, or a dispute decides it."""
    async def do(order: Order, how: str = "by hand") -> None:
        if how == "by hand":
            return await writes(order, "refund", order.gold_paid)
        db_session.add(dispute := Dispute(
            order_id=order.id, customer_id=order.customer_id, category=DisputeCategory.TIMING, subject="Late", description="Nobody has come to do it"))
        await db_session.commit()
        solved = await admin_client.post(f"/operations/disputes/{dispute.id}/resolve", json={
            "resolution_type": "full_refund", "resolution_notes": "We looked at it together"})
        assert solved.status_code == 200, solved.text
    return do


# ------------------------------------------------------------------------------------------------- what is owed


@pytest.mark.parametrize("how", ["by hand", "a dispute"])
@pytest.mark.parametrize("spent, left, owes", [(0, 0, 0), (2_000, 0, 2_000), (5_000, 0, 5_000)], ids=["nothing", "a part", "all of it"])
async def test_what_was_spent_of_a_commission_is_owed(spent, left, owes, how, ends, spends, takes_back, has):
    order = await ends()
    assert await has() == (5_000, 0, 5_000)
    if spent:
        await spends(spent)

    await takes_back(order, how)

    assert await has() == (left, owes, 0)


async def test_the_balance_of_other_commissions_pays_it_first(ends, spends, takes_back, has):
    order, _ = await ends(), await ends(40_000)
    await spends(6_000)

    await takes_back(order)

    assert await has() == (0, 4_000, 2_000)  # 1,000g was left


async def test_the_next_commissions_pay_what_is_owed(ends, spends, takes_back, has, db_session, theirs):
    order = await ends()
    await spends(5_000)
    await takes_back(order)

    seen = []
    for gold in (60_000, 30_000, 100_000):
        await ends(gold)
        seen.append(await has())

    assert seen == [(0, 2_000, 3_000), (0, 500, 4_500), (4_500, 0, 9_500)]
    given = await db_session.scalars(select(AffiliateEarning.commission_gold).where(
        AffiliateEarning.affiliate_id == theirs.id, AffiliateEarning.status != "cancelled"))
    assert sum(given) - 5_000 == 4_500  # all that they earned, less what they spent


async def test_the_balance_that_comes_back_of_their_own_order_pays_it_too(ends, spends, takes_back, has, admin_client, db_session):
    order = await ends()
    own = await spends(5_000)
    await ends(40_000)
    await spends(2_000)
    await takes_back(order)
    assert await has() == (0, 5_000, 2_000)

    cancelled = await admin_client.post(f"/admin/orders/{own.id}/override-status", json={"status": "cancelled", "reason": "They changed their mind"})

    assert cancelled.status_code == 200, cancelled.text
    assert await has() == (0, 0, 2_000)
    said = await db_session.scalar(select(AuditLog.details).where(
        AuditLog.action == AuditAction.REFUND_ISSUED, AuditLog.resource_id == str(own.id)))
    assert (said["refunded_gold"], said["paid_what_they_owed"], said["new_affiliate_balance"]) == (5_000, 5_000, 0)


# ---------------------------------------------------------------------------------------------- it was a mistake


@pytest.mark.parametrize("spent", [0, 5_000], ids=["in their balance", "spent"])
async def test_it_comes_back_once_when_the_gold_is_in_the_order_again(spent, ends, spends, takes_back, writes, has, theirs, leo, db_session):
    order = await ends()
    if spent:
        await spends(spent)
    await takes_back(order)
    assert await has() == (0, spent, 0)

    seen = []
    for gold in (60_000, 40_000, 10_000):
        await writes(order, "payment", gold)
        seen.append(await has())

    assert seen == [(0, spent, 0)] + [(5_000 - spent, 0, 5_000)] * 2  # with a part of it, not yet
    assert list(await db_session.scalars(select(AffiliateEarning.status).where(AffiliateEarning.order_id == order.id))) == ["pending"]
    came = await db_session.scalar(select(AffiliateReferral).where(AffiliateReferral.referred_user_id == leo.id).execution_options(populate_existing=True))
    assert (came.has_purchased, came.total_purchases, came.total_gold_spent) == (True, 1, 100_000)
    assert (theirs.successful_referrals, theirs.total_gold_generated) == (1, 100_000)


async def test_and_it_can_be_taken_back_again(ends, takes_back, writes, has):
    order = await ends()
    for _ in range(2):
        await takes_back(order)
        assert await has() == (0, 0, 0)
        await writes(order, "payment", 100_000)
        assert await has() == (5_000, 0, 5_000)


async def test_what_the_next_ones_paid_of_it_comes_back_too(ends, spends, takes_back, writes, has):
    order = await ends()
    await spends(5_000)
    await takes_back(order)
    await ends(60_000)
    assert await has() == (0, 2_000, 3_000)

    await writes(order, "payment", 100_000)

    assert await has() == (3_000, 0, 8_000)


async def test_nobody_brings_back_their_own(ends, takes_back, writes, has, boss, client, db_session):  # noqa: F811
    """An admin has nothing for the customer of an order whose gold they wrote down themselves, as when it was completed."""
    from tests.conftest import make_token

    order = await ends()
    boss.role, boss.roles, boss.admin_permissions = UserRole.ADMIN, ["customer", "admin"], [MANAGE_ORDERS, MANAGE_PAYMENTS]
    await db_session.commit()
    await takes_back(order)

    class AsBoss:
        async def post(self, path, **sent):
            return await client.post(path, headers={"Authorization": f"Bearer {make_token(boss.discord_id)}"}, **sent)
    await writes(order, "payment", 100_000, by=AsBoss())

    assert await has() == (0, 0, 0)


async def test_gold_that_arrives_for_an_order_that_was_never_taken_back_adds_nothing(ends, writes, has):
    order = await ends()

    await writes(order, "payment", 10_000)

    assert await has() == (5_000, 0, 5_000)


# --------------------------------------------------------------------------------------------------- what they read


async def test_they_read_what_they_owe_and_an_admin_does_in_users(ends, spends, takes_back, boss, leo, web, admin_client):  # noqa: F811
    order = await ends()
    await spends(3_000)

    async def shown() -> tuple:
        mine = (await web(boss, "GET", "/marketing/affiliate/me")).json()["affiliate"]
        listed = {one["id"]: one["affiliate"] for one in (await admin_client.get("/admin/users", params={"page_size": 100})).json()}
        assert listed[str(leo.id)] is None  # they are no affiliate
        return (mine["available_balance"], mine["owes"]), listed[str(boss.id)]

    assert await shown() == ((2_000, 0), {"balance": 2_000, "owes": 0})
    await takes_back(order)
    assert await shown() == ((0, 3_000), {"balance": 0, "owes": 3_000})
    assert (await web(boss, "GET", "/marketing/affiliate/balance")).json() == {"has_balance": False, "balance": 0}


@pytest.mark.parametrize("owes, milestones, says", [
    (0, 25_000, "40,000g of balance is in your account again."),
    (4_000, 25_000, "36,000g of balance is in your account again, and 4,000g paid what you owed as an affiliate."),
    (20_000, 25_000, "25,000g of balance is in your account again, and 15,000g paid what you owed as an affiliate."),
    (15_000, 0, "15,000g of balance paid what you owed as an affiliate."),
], ids=["nothing", "a part of it", "more than it", "all that comes back"])
async def test_what_comes_back_says_how_much_of_it_paid_the_debt(owes, milestones, says, paid_with, solve, told, db_session):  # noqa: F811
    """It said that all of it was in their account."""
    who, order = await paid_with(loyalty=milestones)
    await db_session.execute(update(Affiliate).where(Affiliate.user_id == who.id).values(available_balance=0, owes=owes))
    await db_session.commit()

    assert (await solve(order, FULL)).status_code == 200

    heard = await db_session.scalar(select(Notification.message).where(Notification.user_id == who.id))
    in_discord, = told.of("dispute-resolved")
    assert heard.endswith(f" An admin gives you 60,000g in the game. {says}") and in_discord["for_customer"].endswith(says)


# ----------------------------------------------------------------------------------------------- it is forgiven

WHY = "We cancelled that order by mistake"


@pytest.fixture
def forgives(admin_client, boss):
    async def ask(owes: int = 5_000, reason: str = WHY, by=None, who=None):
        path, body = f"/admin/users/{(who or boss).id}/forgive-debt", {"owes": owes, "reason": reason}
        return await (by(path, body) if by else admin_client.post(path, json=body))
    return ask


@pytest.fixture
async def owing(ends, spends, takes_back) -> Order:
    """They owe 5,000g, of a commission that they had spent."""
    order = await ends()
    await spends(5_000)
    await takes_back(order)
    return order


async def test_an_admin_forgives_what_an_affiliate_owes(owing, forgives, ends, has, boss, admin_user, heard, told, pages, db_session):  # noqa: F811
    page = await pages(boss)
    told.clear()

    answer = await forgives()

    assert (answer.status_code, answer.json()) == (200, {"forgiven": 5_000}), answer.text
    assert await has() == (0, 0, 0)
    line = await db_session.scalar(select(AuditLog).where(AuditLog.action == AuditAction.DEBT_FORGIVEN))
    assert (line.user_id, line.resource_type, line.resource_id, line.resource_name, line.details) == (
        admin_user.id, "user", str(boss.id), "Boss", {"amount": 5_000, "reason": WHY})
    # They hear why, and not who did it. The next commission is all theirs
    says = f"An admin has forgiven the 5,000g that you owed as an affiliate, so you owe nothing now. Why: {WHY}."
    assert await heard(boss) == hears("Debt Forgiven")
    note = await db_session.scalar(select(Notification).where(Notification.user_id == boss.id))
    in_discord, = told.of("notification")
    assert (note.message, note.url, in_discord["message"], in_discord["url"]) == (says, "/affiliate", says, "/affiliate")
    assert admin_user.discord_username not in says
    assert [message["type"] for message in page.sent] == ["notification", "balance_update"]  # and their Affiliate page says it no more
    await ends()
    assert await has() == (5_000, 0, 5_000)


async def test_it_is_forgiven_also_if_their_open_pages_cannot_be_told(owing, forgives, has, monkeypatch):
    async def fails(*_):
        raise ConnectionError("Redis is gone")
    monkeypatch.setattr(manager, "send_personal", fails)

    assert (await forgives()).status_code == 200
    assert await has() == (0, 0, 0)


@pytest.mark.parametrize("ends_in", ["", ".", " . "])
async def test_the_reason_ends_in_one_full_stop(ends_in, owing, forgives, boss, db_session):
    assert (await forgives(reason=f"{WHY}{ends_in}")).status_code == 200

    assert (await db_session.scalar(select(Notification.message).where(Notification.user_id == boss.id))).endswith(f"Why: {WHY}.")


@pytest.mark.parametrize("reason", ["", "   ", "a" * 501], ids=["none", "only spaces", "too long"])
async def test_it_is_not_forgiven_without_a_reason(reason, owing, forgives, has):
    assert (await forgives(reason=reason)).status_code == 422

    assert await has() == (0, 5_000, 0)


async def test_what_is_forgiven_is_what_the_admin_looked_at(owing, forgives, ends, has, leo):
    """Another commission paid a part of it meanwhile, or another admin forgave it."""
    await ends(40_000)

    refused = await forgives()

    assert (refused.status_code, refused.json()["detail"]) == (409, "Boss owes 3,000g now, and not 5,000g. Look at it again before you forgive it.")
    assert await has() == (0, 3_000, 2_000)
    assert (await forgives(3_000)).status_code == 200
    for owes, who in ((3_000, None), (1_000, leo)):  # and somebody who is no affiliate owes nothing
        refused = await forgives(owes, who=who)
        assert (refused.status_code, refused.json()["detail"]) == (409, f"{who.discord_username if who else 'Boss'} owes nothing now.")
    assert await has() == (0, 0, 2_000)


@pytest.mark.parametrize("may, own, why", [
    ([MANAGE_USERS, MANAGE_ORDERS], False, "Your admin account has no permission to manage payments. The owner of the website can give it to you in Users"),
    ([MANAGE_PAYMENTS], True, "Nobody pays themselves: another admin with Manage Payments has to do it."),
], ids=["without the permission", "of their own"])
async def test_not_every_admin_forgives_it(may, own, why, owing, forgives, has, account, boss, web, db_session):  # noqa: F811
    who = boss if own else await account("Quinn")
    who.role, who.roles, who.admin_permissions = UserRole.ADMIN, ["customer", "admin"], may
    await db_session.commit()

    refused = await forgives(by=lambda path, body: web(who, "POST", path, json=body))

    assert (refused.status_code, refused.json()["detail"]) == (403, why)
    assert await has() == (0, 5_000, 0)


async def test_nobody_who_is_not_there_is_forgiven(forgives):
    class Nobody:
        id = uuid.uuid4()
    refused = await forgives(who=Nobody)
    assert (refused.status_code, refused.json()["detail"]) == (404, "User not found")


# --------------------------------------------------------------------------------------- two at the same moment


async def test_two_admins_who_forgive_it_at_once_forgive_it_once(session_factory, at_once, admin_user):  # noqa: F811
    async with session_factory() as before:
        await at_once.add(before, 0)
        await before.execute(text("UPDATE affiliates SET available_balance = 0 WHERE id = :id"), {"id": at_once.id})
        await at_once.take_back(before, 0)
        who = await before.scalar(select(Affiliate.user_id).where(Affiliate.id == at_once.id))
        await before.commit()

    async def forgive(session):
        try:
            asked = payments.ForgiveDebt(owes=COMMISSION, reason=WHY)
            return (await payments.forgive_debt(who, asked, BackgroundTasks(), admin_user, session, None)).forgiven
        except HTTPException as refused:
            await session.rollback()
            return refused.status_code

    try:
        async with session_factory() as holding, session_factory() as one, session_factory() as other:
            await holding.execute(select(Affiliate.id).where(Affiliate.id == at_once.id).with_for_update())
            both = [asyncio.create_task(forgive(session)) for session in (one, other)]
            done, _ = await asyncio.wait(both, timeout=1)
            assert not done
            await holding.rollback()
            assert sorted(await asyncio.wait_for(asyncio.gather(*both), timeout=20)) == [409, COMMISSION]
        assert await at_once.owes() == 0
    finally:
        async with session_factory() as after:
            await after.execute(delete(Notification).where(Notification.user_id == who))
            await after.execute(delete(AuditLog).where(AuditLog.action == AuditAction.DEBT_FORGIVEN))
            await after.commit()


@pytest.mark.parametrize("added_first", [True, False])
async def test_one_is_added_while_one_that_was_spent_is_taken_back(added_first, session_factory, at_once):  # noqa: F811
    async with session_factory() as before:
        await at_once.add(before, 0)
        await before.execute(text("UPDATE affiliates SET available_balance = 0 WHERE id = :id"), {"id": at_once.id})
        await before.commit()
    both = [lambda s: at_once.add(s, 1), lambda s: at_once.take_back(s, 0)]

    await _at_once(session_factory, *(both if added_first else both[::-1]), at_once.hold)

    assert (await at_once.account())[:2] == (0, COMMISSION)
    assert await at_once.owes() == 0


async def test_one_comes_back_once(session_factory, at_once):  # noqa: F811
    async with session_factory() as before:
        await at_once.add(before, 0)
        await at_once.take_back(before, 0)
        await before.commit()

    done = await _at_once(session_factory, *(lambda s: at_once.give_again(s, 0),) * 2, at_once.hold)

    assert done == [True, False]
    assert await at_once.account() == (COMMISSION, COMMISSION, 1)


# --------------------------------------------------------------------------------------------------- the migration


async def test_nobody_owes_anything_when_it_begins(theirs, has, db_session):
    for step in ("DOWNGRADE", "UPGRADE"):
        for statement in _migration_sql(MIGRATION, step):
            await db_session.execute(text(statement))

    assert await has() == (0, 0, 0)
    assert _migration_sql(MIGRATION, "down_revision") == "090_hidden_reviews"
