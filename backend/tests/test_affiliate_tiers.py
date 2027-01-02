"""An affiliate goes up to the tier that their referrals reached, from any other, and never down. The page of the affiliates says what each
one gives and asks for, and nothing else: there is no other advantage."""

from __future__ import annotations

import uuid
from itertools import combinations

import pytest

from app.models.marketing import AFFILIATE_TIERS, Affiliate, AffiliateReferral, AffiliateTier
from app.models.order import Faction, Order, OrderStatus, Region
from app.services.marketing_service import marketing_service
from app.utils.code_generation import generate_payment_code

TIERS = list(AffiliateTier)


@pytest.fixture
def commission(db_session, booster_user, customer_user):
    """The commission of an order for an affiliate of a tier who has what another one asks for."""
    async def pay(tier: AffiliateTier, reached: AffiliateTier) -> tuple[AffiliateTier, int]:
        affiliate = Affiliate(
            id=uuid.uuid4(), user_id=booster_user.id, referral_code=uuid.uuid4().hex[:10].upper(), tier=tier, is_active=True,
            successful_referrals=AFFILIATE_TIERS[reached]["min_referrals"],
            total_gold_generated=AFFILIATE_TIERS[reached]["min_total_gold"],
            total_earnings=0, available_balance=0,
        )
        order = Order(
            id=uuid.uuid4(), order_number=f"WOW-F{uuid.uuid4().hex[:8].upper()}", customer_id=customer_user.id,
            status=OrderStatus.COMPLETED, total_gold=100_000, gold_paid=100_000, character_name="Thrall", character_realm="Draenor",
            faction=Faction.HORDE, region=Region.EU, verification_code=generate_payment_code(),
        )
        db_session.add_all([affiliate, order])
        await db_session.flush()
        db_session.add(AffiliateReferral(
            affiliate_id=affiliate.id, referred_user_id=customer_user.id, referral_code_used="CODE", has_purchased=True,
            total_purchases=1, total_gold_spent=1,
        ))
        await db_session.flush()
        earning = await marketing_service.process_affiliate_commission(db_session, order.id, customer_user.id, 100_000)
        return affiliate.tier, earning.commission_gold
    return pay


@pytest.mark.parametrize("tier, reached", list(combinations(TIERS, 2)), ids=lambda tier: tier.value)
async def test_an_affiliate_goes_up_from_any_tier_to_any_higher_one(commission, tier, reached):
    now, paid = await commission(tier, reached)

    assert now is reached
    assert paid == 1000 * AFFILIATE_TIERS[tier]["commission_rate"]  # this order still has the rate of before


@pytest.mark.parametrize("reached, tier", [*combinations(TIERS, 2), *zip(TIERS, TIERS)], ids=lambda tier: tier.value)
async def test_an_affiliate_never_goes_down(commission, tier, reached):
    """A cancelled order takes its gold and its referral off what they reached."""
    now, _ = await commission(tier, reached)

    assert now is tier


async def test_the_page_reads_what_each_tier_gives_and_asks_for(client):
    tiers = (await client.get("/marketing/affiliate/tiers")).json()["tiers"]

    assert [(tier["name"], tier["commission_rate"], tier["min_referrals"], tier["min_total_gold"]) for tier in tiers] == [
        ("Bronze", 5, 0, 0), ("Silver", 7, 10, 500_000), ("Gold", 10, 25, 2_000_000), ("Platinum", 12, 50, 5_000_000), ("Diamond", 15, 100, 15_000_000),
    ]
    assert {key for tier in tiers for key in tier} == {"tier", "name", "commission_rate", "min_referrals", "min_total_gold", "color"}


async def test_what_an_affiliate_earned_is_in_their_balance_at_once(booster_client, commission):
    """Nobody confirms it and no gold is sent, so the page has one number for what they earned and one for what is left."""
    await commission(AffiliateTier.BRONZE, AffiliateTier.BRONZE)
    mine = (await booster_client.get("/marketing/affiliate/me")).json()

    assert (mine["affiliate"]["total_earnings"], mine["affiliate"]["available_balance"]) == (5000, 5000)
    assert not {"pending_earnings", "confirmed_earnings"} & mine.keys()
