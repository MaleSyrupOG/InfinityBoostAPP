"""An admin of the payments who is a booster or an advertiser too waits for another admin to be paid.

Covers:
- They cannot open a payout to themselves, nor mark one as sent, whoever opened it: as a booster and as an advertiser
- In a list of several theirs is left out, and it says so. The others go on
- Nor cancel one, nor make another code for it: it would be owed to them again
- One that was sent is only cancelled by who says that its gold never arrived, and the Audit Log keeps who did it
- Nor write down by hand a payout of an order that they did, on the web and in Discord
- The owner of the website can: they may be the only admin
- Payouts of before stay as they are: whoever got one still says that they have the gold

The lists for the addon and /payout-export have the same rule (test_gold_by_mail.py).
"""

from __future__ import annotations

import json
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.config import get_settings
from app.models.advertiser_payment import AdvertiserPayment
from app.models.audit import AuditLog
from app.models.booster_character import BoosterCharacter
from app.models.booster_payment import BoosterPayment, PaymentStatus
from app.models.marketing import AdvertiserTier
from app.models.notification import Notification
from app.models.order import OrderStatus, Region
from app.models.transaction import Transaction
from app.models.user import User, UserRole
from app.permissions import MANAGE_PAYMENTS
from tests.test_booster_payments import owes  # noqa: F401  fixture
from tests.test_friend_reward import bought  # noqa: F401  fixture
from tests.test_team_invitations import _ok, _refusal, as_user, person  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

WHY = "Nobody pays themselves: another admin with Manage Payments has to do it."
SIDES = ("booster", "advertiser")


@pytest.fixture
async def goldie(person) -> User:  # noqa: F811
    """She manages the payments, plays and brings customers."""
    return await person(
        "Goldie", "booster", "advertiser", "admin", role=UserRole.ADMIN, admin_permissions=[MANAGE_PAYMENTS],
        advertiser_tier=AdvertiserTier.BRONZE,
    )


@pytest.fixture
def is_owed(owes, bought, customer_user):  # noqa: F811
    """What the panel sends to pay this person 10,000g as a booster, or 15,000g as an advertiser."""
    async def add(side: str, who: User) -> dict:
        if side == "booster":
            return await owes(who, 10_000)
        order = await bought(
            customer_user, 100_000, advertiser_id=who.id, advertiser_commission_rate_bp=1500, status=OrderStatus.COMPLETED,
        )
        return {"advertiser_id": str(who.id), "amount": 15_000, "order_ids": [str(order.id)]}
    return add


def _model(side: str):
    return BoosterPayment if side == "booster" else AdvertiserPayment


@pytest.mark.parametrize("side", SIDES)
async def test_a_payout_to_oneself_waits_for_another_admin(side, goldie, is_owed, as_user, admin_client, db_session):  # noqa: F811
    asked, base = await is_owed(side, goldie), f"/{side}-payments"

    assert _refusal(await as_user(goldie).post(f"{base}/initiate", json=asked)) == (403, WHY)
    assert await db_session.scalar(select(_model(side).id)) is None

    opened = await _ok(admin_client.post(f"{base}/initiate", json=asked))
    assert _refusal(await as_user(goldie).post(f"{base}/{opened['id']}/mark-sent")) == (403, WHY)
    assert (await db_session.get(_model(side), uuid.UUID(opened["id"]))).sent_at is None
    await _ok(admin_client.post(f"{base}/{opened['id']}/mark-sent"))


@pytest.mark.parametrize("side", SIDES)
async def test_in_a_list_only_theirs_is_left_out(side, goldie, person, is_owed, as_user):  # noqa: F811
    other = await person("Boris", "booster", "advertiser", advertiser_tier=AdvertiserTier.BRONZE)
    items = [await is_owed(side, goldie), await is_owed(side, other)]

    answer = await _ok(as_user(goldie).post(f"/{side}-payments/initiate-bulk", json={"items": items}))

    assert [(one["success"], one["error"]) for one in answer["results"]] == [(False, WHY), (True, None)]


@pytest.mark.parametrize("side", SIDES)
async def test_the_owner_can_pay_themselves(side, goldie, is_owed, as_user, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "owner_discord_id", "912345678901234567")
    goldie.discord_id = "912345678901234567"

    opened = await _ok(as_user(goldie).post(f"/{side}-payments/initiate", json=await is_owed(side, goldie)))

    await _ok(as_user(goldie).post(f"/{side}-payments/{opened['id']}/mark-sent"))


@pytest.mark.parametrize("side", SIDES)
async def test_a_payout_to_oneself_is_cancelled_by_another_admin(side, goldie, is_owed, as_user, admin_client, monkeypatch, db_session):  # noqa: F811
    asked, base = await is_owed(side, goldie), f"/{side}-payments"
    opened = await _ok(admin_client.post(f"{base}/initiate", json=asked))

    assert _refusal(await as_user(goldie).post(f"{base}/{opened['id']}/cancel")) == (403, WHY)

    payout = await db_session.get(_model(side), uuid.UUID(opened["id"]))
    assert payout.status == "pending"
    await _ok(admin_client.post(f"{base}/{opened['id']}/cancel"))
    again = await _ok(admin_client.post(f"{base}/initiate", json=asked))
    monkeypatch.setattr(get_settings(), "owner_discord_id", "912345678901234567")
    goldie.discord_id = "912345678901234567"
    await _ok(as_user(goldie).post(f"{base}/{again['id']}/cancel"))


@pytest.mark.parametrize("side", SIDES)
async def test_nor_do_they_make_another_code_for_it(side, goldie, is_owed, as_user, db_session):  # noqa: F811
    """She had opened it when she could."""
    asked = await is_owed(side, goldie)
    payment = _model(side)(**{f"{side}_id": goldie.id}, admin_id=goldie.id, amount=asked["amount"], order_ids=json.dumps(asked["order_ids"]))
    payment.status = PaymentStatus.PENDING if side == "booster" else "pending"
    db_session.add(payment)
    payment.mark_as_sent()
    payment.expires_at = payment.sent_at - timedelta(hours=1)
    await db_session.commit()

    assert _refusal(await as_user(goldie).post(f"/{side}-payments/{payment.id}/renew-code")) == (403, WHY)


async def test_a_payout_that_was_sent_is_cancelled_by_who_says_that_it_never_arrived(
    goldie, is_owed, person, as_user, admin_client, admin_user, db_session,
):  # noqa: F811
    asked = await is_owed("advertiser", goldie)
    opened = await _ok(admin_client.post("/advertiser-payments/initiate", json=asked))
    path = f"/advertiser-payments/{opened['id']}"
    await _ok(admin_client.post(f"{path}/mark-sent"))
    other = await person("Olga", "admin", role=UserRole.ADMIN, admin_permissions=[MANAGE_PAYMENTS])

    for answer in (await admin_client.post(f"{path}/cancel"), await admin_client.post(f"{path}/cancel", json={"never_arrived": False})):
        assert _refusal(answer) == (409, "Its gold is marked as sent. Say that it never arrived to cancel it, or it could be paid twice.")
    assert _refusal(await as_user(goldie).post(f"{path}/cancel", json={"never_arrived": True})) == (403, WHY)

    await _ok(as_user(other).post(f"{path}/cancel", json={"never_arrived": True}))

    entry, = await db_session.scalars(select(AuditLog).where(AuditLog.resource_id == opened["id"], AuditLog.action == "payout_cancelled"))
    assert (entry.user_name, entry.resource_name, entry.details) == (
        "Olga", "Goldie", {"advertiser_name": "Goldie", "amount": 15_000, "was_sent": True, "reason": "never_arrived"})
    # Whoever had opened it does not find it by themselves
    told = await db_session.scalar(select(Notification).where(Notification.user_id == admin_user.id))
    assert told.title == "Do Not Send This Payout" and "15,000g to Goldie" in told.message and "never arrived" in told.message


async def test_one_that_was_not_sent_is_cancelled_as_before(goldie, is_owed, admin_client, db_session):
    opened = await _ok(admin_client.post("/advertiser-payments/initiate", json=await is_owed("advertiser", goldie)))

    await _ok(admin_client.post(f"/advertiser-payments/{opened['id']}/cancel"))

    entry, = await db_session.scalars(select(AuditLog).where(AuditLog.resource_id == opened["id"], AuditLog.action == "payout_cancelled"))
    assert entry.details == {"advertiser_name": "Goldie", "amount": 15_000, "was_sent": False, "reason": "admin_cancelled"}
    # Who cancels their own knows it
    assert await db_session.scalar(select(Notification.id).where(Notification.title == "Do Not Send This Payout")) is None


async def test_one_of_before_stays_as_it_is(goldie, is_owed, as_user, db_session):  # noqa: F811
    """She opened it and sent it when she could."""
    asked = await is_owed("booster", goldie)
    db_session.add(payment := BoosterPayment(
        booster_id=goldie.id, admin_id=goldie.id, amount=10_000, order_ids=json.dumps(asked["order_ids"]), status=PaymentStatus.PENDING,
    ))
    payment.mark_as_sent()
    await db_session.commit()

    await _ok(as_user(goldie).post("/booster-payments/confirm", json={"payment_code": payment.payment_code}))

    assert payment.status == PaymentStatus.CONFIRMED


# ------------------------------------------------------------------------------------------------------- by hand


@pytest.fixture
def by_hand(as_user, bot_client):  # noqa: F811
    async def send(side: str, who: User, order, character: str = "Someone"):
        gold = {"order_number": order.order_number, "gold_amount": 5_000, "type": "payout", "character_received": character,
                "realm_received": "Draenor", "arrived_before": 0}
        if side == "web":
            return await as_user(who).post("/transactions", json=gold)
        return await bot_client.post("/bot/transactions", json={**gold, "confirmed_by_discord_id": who.discord_id})
    return send


@pytest.mark.parametrize("side", ["web", "discord"])
async def test_a_payout_by_hand_of_ones_own_order_too(side, by_hand, goldie, person, bought, customer_user, db_session):  # noqa: F811
    boris = await person("Boris")
    done = {"status": OrderStatus.COMPLETED}
    hers = await bought(customer_user, 100_000, booster_id=goldie.id, **done)
    # Nobody has it, but its gold goes to her character
    db_session.add(BoosterCharacter(
        discord_id=goldie.discord_id, character_name="Goldiebank", character_realm="Draenor", region="eu", faction="horde",
    ))
    of_nobody = await bought(customer_user, 100_000, **done)
    of_boris = await bought(customer_user, 100_000, booster_id=boris.id, **done)
    in_america = await bought(customer_user, 100_000, booster_id=boris.id, region=Region.US, **done)

    assert _refusal(await by_hand(side, goldie, hers)) == (403, WHY)
    assert _refusal(await by_hand(side, goldie, of_nobody, "goldiebank")) == (403, WHY)
    assert _refusal(await by_hand(side, goldie, of_boris, "goldiebank")) == (403, WHY)
    await _ok(by_hand(side, goldie, of_boris))
    await _ok(by_hand(side, goldie, in_america, "goldiebank"))  # there it is the character of somebody else
    assert set(await db_session.scalars(select(Transaction.order_id))) == {of_boris.id, in_america.id}
