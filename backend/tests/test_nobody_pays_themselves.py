"""An admin of the payments who is a booster or an advertiser too waits for another admin to be paid.

Covers:
- They cannot open a payout to themselves, nor mark one as sent, whoever opened it: as a booster and as an advertiser
- In a list of several theirs is left out, and it says so. The others go on
- Nor write down by hand a payout of an order that they did, on the web and in Discord
- The owner of the website can: they may be the only admin
- Payouts of before stay as they are: whoever got one still says that they have the gold

The lists for the addon and /payout-export have the same rule (test_gold_by_mail.py).
"""

from __future__ import annotations

import json
import uuid

import pytest
from sqlalchemy import select

from app.config import get_settings
from app.models.advertiser_payment import AdvertiserPayment
from app.models.booster_character import BoosterCharacter
from app.models.booster_payment import BoosterPayment, PaymentStatus
from app.models.marketing import AdvertiserTier
from app.models.order import OrderStatus
from app.models.transaction import Transaction
from app.models.user import User, UserRole
from app.permissions import MANAGE_PAYMENTS
from tests.test_booster_payments import owes  # noqa: F401  fixture
from tests.test_friend_reward import bought  # noqa: F401  fixture
from tests.test_team_invitations import _ok, _refusal, as_user, person  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

WHY = "Nobody pays themselves: another admin of the payments has to do it."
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
                "realm_received": "Draenor"}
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

    assert _refusal(await by_hand(side, goldie, hers)) == (403, WHY)
    assert _refusal(await by_hand(side, goldie, of_nobody, "goldiebank")) == (403, WHY)
    await _ok(by_hand(side, goldie, of_boris))
    assert list(await db_session.scalars(select(Transaction.order_id))) == [of_boris.id]
