"""The Audit Log says from where somebody did something: their address, and not the one of the proxy or of the container of the bot."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from sqlalchemy import select

import app
from app.models.audit import AuditAction, AuditLog, asked_from
from app.models.order import OrderStatus
from app.models.user import UserRole
from app.permissions import ALL_PERMISSIONS
from tests.conftest import _utc_now_naive
from tests.test_friend_reward import account, bought  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

VISITOR = "203.0.113.7"
THROUGH_THE_PROXY = {"X-Forwarded-For": VISITOR}  # the client of the tests comes from 127.0.0.1, as a proxy of this server does


@pytest.fixture
def written(db_session):
    """The addresses that the log keeps of an action."""
    async def read(action: AuditAction) -> list[str | None]:
        return (await db_session.scalars(select(AuditLog.ip_address).where(AuditLog.action == action))).all()
    return read


async def test_the_gold_of_an_order_says_where_it_was_confirmed(account, bought, admin_client, written):  # noqa: F811
    order = await bought(
        await account("Buyer"), status=OrderStatus.PENDING, gold_paid=0, booster_id=None, started_at=None, payment_submitted_at=_utc_now_naive(),
    )

    answer = await admin_client.post(
        f"/admin/orders/{order.id}/confirm-payment", json={"payment_code": order.verification_code, "left": order.total_gold}, headers=THROUGH_THE_PROXY,
    )

    assert answer.status_code == 200, answer.text
    assert await written(AuditAction.PAYMENT_CONFIRMED) == [VISITOR]


async def test_so_does_what_is_done_with_an_account(account, admin_client, written, db_session):  # noqa: F811
    """These routes do not say the address: whatever is written in the log while a request is answered has it."""
    someone = await account("Someone")

    banned = await admin_client.post(f"/admin/users/{someone.id}/ban", headers=THROUGH_THE_PROXY)
    deleted = await admin_client.delete(f"/admin/users/{someone.id}", headers=THROUGH_THE_PROXY)

    assert (banned.status_code, deleted.status_code) == (200, 200), (banned.text, deleted.text)
    assert await written(AuditAction.USER_BANNED) == await written(AuditAction.USER_DELETED) == [VISITOR]


async def test_the_permissions_of_an_admin_too(account, web_owner, written):  # noqa: F811
    helper = await account("Helper", role=UserRole.ADMIN, roles=["customer", "admin"], admin_permissions=[])

    answer = await web_owner.patch(
        f"/admin/users/{helper.id}/permissions", json={"permissions": ALL_PERMISSIONS[:1]}, headers=THROUGH_THE_PROXY,
    )

    assert answer.status_code == 200, answer.text
    assert await written(AuditAction.ADMIN_SETTING_CHANGED) == [VISITOR]


@pytest.fixture
async def web_owner(account, admin_client, monkeypatch, admin_user):  # noqa: F811
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "owner_discord_id", admin_user.discord_id)
    return admin_client


async def test_a_command_of_discord_has_no_address(account, bought, bot_client, admin_client, written):  # noqa: F811
    """The one who asks is the container of the bot, and where whoever wrote it is only Discord knows."""
    order = await bought(await account("Buyer"), booster_id=None, status=OrderStatus.CANCELLED, started_at=None)

    in_discord = await bot_client.post(f"/bot/orders/{order.order_number}/refund/send", json={"amount": order.total_gold}, headers=THROUGH_THE_PROXY)

    assert in_discord.status_code == 200, in_discord.text
    rows = (await _all(written))
    assert rows and {*rows} == {None}


async def _all(written) -> list[str | None]:
    return [address for action in AuditAction for address in await written(action)]


async def test_what_the_app_does_by_itself_has_the_address_of_nobody(db_session, admin_user, written):
    """It can happen while the request of somebody is answered. Their address would stay there when their account is deleted."""
    asked = asked_from.set(VISITOR)
    try:
        db_session.add_all([
            AuditLog(action=AuditAction.REFERRAL_REWARD_PAID, user_name="System"), AuditLog(action=AuditAction.ORDER_ASSIGNED, user_id=admin_user.id),
        ])
        await db_session.flush()
    finally:
        asked_from.reset(asked)

    assert (await written(AuditAction.REFERRAL_REWARD_PAID), await written(AuditAction.ORDER_ASSIGNED)) == ([None], [VISITOR])


async def test_the_key_of_the_bot_does_not_hide_who_has_a_session(account, admin_client, written):  # noqa: F811
    someone = await account("Someone")

    answer = await admin_client.post(f"/admin/users/{someone.id}/ban", headers={**THROUGH_THE_PROXY, "X-Bot-Key": "anything"})

    assert answer.status_code == 200, answer.text
    assert await written(AuditAction.USER_BANNED) == [VISITOR]


async def test_one_function_says_whose_address_it_is():
    """The one of the connection is of whoever is in front of the API."""
    routers = Path(app.__file__).parent / "routers"
    found = {path.name for path in routers.rglob("*.py") if re.search(r"request\.client\b", path.read_text(encoding="utf-8"))}

    assert found == set()
