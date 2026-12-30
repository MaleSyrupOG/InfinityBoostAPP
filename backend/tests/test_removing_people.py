"""Banning somebody and deleting an account: one way of each, with its rules, its reason and its entry in the audit log.

Covers:
- Somebody who is owed gold is not deleted, and the refusal says it: it used to take the advertiser off their orders, whose commission
  nobody was owed any more
- The one who only signed in is deleted. An order of that same moment is waited for. What goes and what stays is in test_deleted_people.py
- Somebody is banned with the ban, and not by editing their account
"""

from __future__ import annotations

import asyncio
import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select

from app.models.audit import AuditAction, AuditLog
from app.models.order import Order, OrderStatus
from app.models.user import User, UserRole
from app.permissions import ALL_PERMISSIONS
from app.routers.admin import users
from tests.test_friend_reward import account, bought, web  # noqa: F401  fixtures
from tests.test_roll_expiry import _new_order

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _delete(admin_client, who: User) -> tuple[int, str]:
    answer = await admin_client.delete(f"/admin/users/{who.id}")
    return answer.status_code, answer.json().get("detail") or answer.json()["message"]


# --------------------------------------------------------------------------------------------- deleting


async def test_an_advertiser_who_is_owed_gold_is_not_deleted(admin_client, account, bought, customer_user, db_session):  # noqa: F811
    """Their orders lost them, and what they were owed left Advertiser Payouts."""
    seller = await account("Seller", role=UserRole.ADVERTISER, roles=["customer", "advertiser"])
    order = await bought(customer_user, 100_000, status=OrderStatus.COMPLETED, booster_id=None, advertiser_id=seller.id, advertiser_commission_rate_bp=2000)

    assert await _delete(admin_client, seller) == (
        409, "This account cannot be deleted yet. 20,000g of their commissions is not paid.",
    )

    await db_session.refresh(order)
    assert order.advertiser_id == seller.id


async def test_whoever_only_signed_in_is_deleted(admin_client, account, db_session):  # noqa: F811
    """What they did is still in the Audit Log, and not who they were (test_deleted_people.py has the ones with a history)."""
    guest = await account("Guest")
    entry = AuditLog(user_id=guest.id, user_name="Guest", action=AuditAction.USER_LOGIN, resource_type="user")
    db_session.add(entry)
    await db_session.commit()

    status, text = await _delete(admin_client, guest)

    assert (status, text.startswith("Guest has been removed")) == (200, True), text
    await db_session.refresh(entry)
    assert (entry.user_id, entry.user_name) == (None, "Deleted user")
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
        assert refused.value.detail == f"This account cannot be deleted yet. An order is not over: {order.order_number}."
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
    assert (entry.action, entry.user_id, entry.resource_name) == ("user_deleted", admin_user.id, "Deleted user")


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
