"""Banning somebody and deleting an account: one way of each, with its rules, its reason and its entry in the audit log.

Covers:
- An account that something of the database points at is not deleted, and the refusal says what it is: it used to be an error,
  or to take the advertiser off their orders, whose commission nobody was owed any more
- Each table that points at an account is in one of the lists: a new one cannot be forgotten
- The one who only signed in is deleted, and the audit log keeps their name. An order of that same moment is waited for
- Somebody is banned with the ban, and not by editing their account
"""

from __future__ import annotations

import asyncio
import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select

from app.database import Base
from app.models.audit import AuditAction, AuditLog
from app.models.customer import SavedCharacter
from app.models.marketing import Affiliate, AffiliateReferral
from app.models.order import BoosterRole, Order, OrderBooster, OrderBoosterStatus, OrderStatus
from app.models.user import User, UserRole
from app.permissions import ALL_PERMISSIONS
from app.routers.admin import users
from app.services import accounts
from tests.test_friend_reward import account, bought, web  # noqa: F401  fixtures
from tests.test_roll_expiry import _new_order

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _delete(admin_client, who: User) -> tuple[int, str]:
    answer = await admin_client.delete(f"/admin/users/{who.id}")
    return answer.status_code, answer.json().get("detail") or answer.json()["message"]


# --------------------------------------------------------------------------------------------- deleting


async def test_an_advertiser_who_booked_orders_is_not_deleted(admin_client, account, bought, customer_user, db_session):  # noqa: F811
    """Their orders lost them, and what they were owed left Advertiser Pays."""
    seller = await account("Seller", role=UserRole.ADVERTISER, roles=["customer", "advertiser"])
    order = await bought(customer_user, advertiser_id=seller.id, advertiser_commission_rate_bp=2000)

    assert await _delete(admin_client, seller) == (
        400, "Cannot delete an advertiser who booked orders: they would lose their commission. Ban them instead.",
    )

    await db_session.refresh(order)
    assert order.advertiser_id == seller.id


async def test_whoever_came_with_the_code_of_an_affiliate_is_not_deleted(admin_client, account, db_session):  # noqa: F811
    owner, guest = await account("Owner"), await account("Guest")
    affiliate = Affiliate(user_id=owner.id, referral_code=f"AFF{uuid.uuid4().hex[:6].upper()}")
    db_session.add(affiliate)
    await db_session.flush()
    db_session.add(AffiliateReferral(affiliate_id=affiliate.id, referred_user_id=guest.id, referral_code_used="AFF"))
    await db_session.commit()

    assert await _delete(admin_client, guest) == (
        400, "Cannot delete a user who came with the code of an affiliate. Ban them instead.",
    )
    assert await _delete(admin_client, owner) == (400, "Cannot delete a user who is an affiliate. Ban them instead.")


async def test_whoever_was_in_a_team_is_not_deleted(admin_client, account, bought, customer_user, db_session):  # noqa: F811
    """Not its leader, so the order itself does not name them."""
    mate = await account("Mate", role=UserRole.BOOSTER, roles=["customer", "booster"])
    order = await bought(customer_user, required_boosters=2)
    db_session.add(OrderBooster(
        order_id=order.id, booster_id=mate.id, role=BoosterRole.HEALER, status=OrderBoosterStatus.DECLINED,
    ))
    await db_session.commit()

    assert await _delete(admin_client, mate) == (400, "Cannot delete user with order history. Ban them instead.")


async def test_the_reason_is_never_an_error(admin_client, account, db_session):  # noqa: F811
    keeper = await account("Keeper")
    db_session.add(SavedCharacter(user_id=keeper.id, name="Thrall", realm="Draenor", region="eu", faction="horde"))
    await db_session.commit()

    assert await _delete(admin_client, keeper) == (
        400, "Cannot delete a user who has saved characters. Ban them instead.",
    )


async def test_every_table_that_points_at_an_account_says_what_it_is():
    """A new one goes in one of the two lists of accounts.py."""
    pointing = {
        f"{table.name}.{key.parent.name}" for table in Base.metadata.sorted_tables for key in table.foreign_keys
        if key.column.table.name == "users" and key.ondelete is None
    }
    assert pointing == {*accounts.KEEPS, *accounts.GOES_WITH_THEM, *accounts.STAYS_WITHOUT_THEM}


async def test_whoever_only_signed_in_is_deleted_and_the_log_keeps_their_name(admin_client, account, db_session):  # noqa: F811
    guest = await account("Guest")
    entry = AuditLog(user_id=guest.id, user_name="Guest", action=AuditAction.USER_LOGIN, resource_type="user")
    db_session.add(entry)
    await db_session.commit()

    status, text = await _delete(admin_client, guest)

    assert (status, text.startswith("Guest has been removed")) == (200, True), text
    await db_session.refresh(entry)
    assert (entry.user_id, entry.user_name) == (None, "Guest")
    assert await db_session.scalar(select(User.id).where(User.id == guest.id)) is None


@pytest.mark.parametrize("names_them", ["customer_id", "advertiser_id"])
async def test_an_order_of_that_moment_keeps_its_people(names_them, session_factory, customer_user, admin_user, test_service):
    """It was made between the check and the deletion: it lost its advertiser without a word, or the deletion was an error."""
    guest_id = uuid.uuid4()
    order = _new_order(customer_user.id, test_service.id, ends_in_seconds=None)
    setattr(order, names_them, guest_id)
    async with session_factory() as session:
        session.add(User(
            id=guest_id, discord_id=f"9{uuid.uuid4().int % 10**17:017d}", discord_username="Guest", role=UserRole.CUSTOMER,
            roles=["customer"],
        ))
        await session.commit()
    try:
        async with session_factory() as ordering, session_factory() as deleting:
            ordering.add(order)
            await ordering.flush()
            gone = asyncio.create_task(users.delete_user(guest_id, admin_user, deleting))
            done, _ = await asyncio.wait({gone}, timeout=1)
            assert not done
            await ordering.commit()
            with pytest.raises(HTTPException) as refused:
                await asyncio.wait_for(gone, timeout=10)
            await deleting.rollback()
        assert refused.value.detail == accounts.KEEPS[f"orders.{names_them}"]
        async with session_factory() as session:
            assert getattr(await session.get(Order, order.id), names_them) == guest_id
    finally:
        async with session_factory() as session:
            await session.execute(delete(Order).where(Order.id == order.id))
            await session.execute(delete(User).where(User.id == guest_id))
            await session.commit()


async def test_deleting_somebody_leaves_who_did_it(admin_client, admin_user, account, db_session):  # noqa: F811
    guest = await account("Guest")

    await _delete(admin_client, guest)

    entry = await db_session.scalar(select(AuditLog).where(AuditLog.resource_id == str(guest.id)))
    assert (entry.action, entry.user_id, entry.resource_name) == ("user_deleted", admin_user.id, "Guest")


# ----------------------------------------------------------------------------------------------- banning


@pytest.mark.parametrize("change", [
    {"is_banned": True}, {"is_banned": False}, {"ban_reason": "Because"}, {"is_banned": None}, {"is_banned": True, "battle_tag": "A#1"},
], ids=str)
async def test_nobody_is_banned_by_editing_their_account(change, admin_client, account, db_session):  # noqa: F811
    """It banned an admin, or oneself, and it told neither Discord nor the audit log."""
    who = await account("Boss", role=UserRole.ADMIN, roles=["customer", "admin"], admin_permissions=ALL_PERMISSIONS)

    refused = await admin_client.patch(f"/admin/users/{who.id}", json=change)

    assert refused.status_code == 422, refused.text
    assert "Somebody is banned with Ban User" in str(refused.json()["detail"])
    await db_session.refresh(who)
    assert (who.is_banned, who.ban_reason, who.battle_tag) == (False, None, None)


async def test_a_ban_is_in_the_audit_log(admin_client, admin_user, account, db_session):  # noqa: F811
    guest = await account("Guest")

    for ban, reason in ((True, "Sold the gold"), (False, None)):
        answer = await admin_client.post(f"/admin/users/{guest.id}/ban", params={"ban": ban, **({"reason": reason} if reason else {})})
        assert answer.status_code == 200, answer.text

    entries = (await db_session.scalars(
        select(AuditLog).where(AuditLog.resource_id == str(guest.id)).order_by(AuditLog.created_at)
    )).all()
    assert [(one.action, one.user_id, one.resource_name, one.details) for one in entries] == [
        ("user_banned", admin_user.id, "Guest", {"reason": "Sold the gold"}),
        ("user_unbanned", admin_user.id, "Guest", {"reason": None}),
    ]


async def test_an_order_history_still_says_it_first(admin_client, account, bought):  # noqa: F811
    buyer = await account("Buyer")
    await bought(buyer, status=OrderStatus.CANCELLED)

    assert await _delete(admin_client, buyer) == (400, "Cannot delete user with order history. Ban them instead.")
