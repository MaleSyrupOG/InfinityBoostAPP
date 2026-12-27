"""The price shown is the price charged: the sale and the options are worked out once, by the API."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import delete, func, select

from app import database
from app.models.customer_experience import OrderFavorite
from app.models.marketing import Affiliate, CustomerLoyaltyTier, CustomerLoyaltyTierConfig, FlashSale
from app.models.order import Order
from app.models.service import OptionType, Service, ServiceCategory, ServiceOption
from app.models.user import User

CHARACTER = {"character_name": "Saleschar", "character_realm": "Silvermoon", "faction": "horde", "region": "eu"}
OPTIONS = {"Key Level": "12", "Extra Runs": 2, "Stream": True}


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _sale(**changes) -> FlashSale:
    return FlashSale(**{
        "name": "Weekend", "discount_type": "percentage", "discount_value": 20, "applies_to": "all",
        "starts_at": _now() - timedelta(hours=1), "ends_at": _now() + timedelta(hours=1),
        "is_active": True, "times_used": 0, **changes,
    })


@pytest_asyncio.fixture(loop_scope="session")
async def service(db_session):
    row = Service(
        id=uuid.uuid4(), name=f"Priced {uuid.uuid4().hex[:6]}", category=ServiceCategory.MYTHIC_PLUS,
        description="A key", price_eu=1000, price_us=2000, is_active=True,
        options=[
            ServiceOption(name="Key Level", option_type=OptionType.SELECT, sort_order=1, choices={"items": [
                {"value": "10", "label": "+10", "price_modifier": 1.0},
                {"value": "12", "label": "+12", "price_modifier": 1.5},
            ]}),
            ServiceOption(name="Extra Runs", option_type=OptionType.NUMBER, sort_order=2,
                          min_value=1, max_value=5, price_per_unit=100),
            ServiceOption(name="Stream", option_type=OptionType.BOOLEAN, sort_order=3, boolean_price=50),
        ],
    )
    db_session.add(row)
    await db_session.commit()
    return row


@pytest_asyncio.fixture(loop_scope="session")
async def silver_customer(db_session, customer_user):
    """The customer has a loyalty tier that takes 3 % off."""
    customer = await db_session.get(User, customer_user.id)
    customer.customer_loyalty_tier = CustomerLoyaltyTier.SILVER.value
    if not await db_session.scalar(select(func.count()).select_from(CustomerLoyaltyTierConfig)):
        db_session.add(CustomerLoyaltyTierConfig(
            tier_level=CustomerLoyaltyTier.SILVER, display_name="Silver", min_completed_orders=5,
            discount_percentage=3, color="#C0C0C0", sort_order=2,
        ))
    await db_session.commit()
    return customer


@pytest_asyncio.fixture(loop_scope="session")
async def running(db_session):
    """Puts a sale in the catalog."""
    async def add(**changes) -> FlashSale:
        sale = _sale(**changes)
        db_session.add(sale)
        await db_session.commit()
        return sale
    return add


async def _quote(client, service, options=None, region="eu"):
    return await client.post(f"/services/{service.id}/price", json={"region": region, "selected_options": options})


async def _order(client, service, options=None, **more):
    return await client.post("/orders/", json={
        **CHARACTER, "service_id": str(service.id), "selected_options": options, **more,
    })


async def _uses(db_session, sale) -> int:
    return await db_session.scalar(select(FlashSale.times_used).where(FlashSale.id == sale.id))


@pytest.mark.parametrize("sale, options, total, full", [
    (None, None, 1000, 1000),
    (None, OPTIONS, 1750, 1750),  # 1000 x 1.5, two runs at 100 and the stream at 50
    ({}, None, 800, 1000),
    ({}, OPTIONS, 1450, 1750),  # the sale is on the service: the extras cost what the page says
    ({"discount_value": 7}, None, 930, 1000),  # 1000 * (1 - 0.07) is 929.99 with decimals
    ({"discount_type": "flat", "discount_value": 300}, None, 700, 1000),
    # a choice multiplies the reduced price, so 300 less on the service is 450 less on the order
    ({"discount_type": "flat", "discount_value": 300}, {"Key Level": "12"}, 1050, 1500),
    ({"discount_type": "flat", "discount_value": 5000}, None, 0, 1000),
    ({"discount_type": "flat", "discount_value": 5000}, {"Stream": True}, 50, 1050),
])
async def test_what_the_window_shows_is_what_the_order_costs(
    client, customer_client, service, running, sale, options, total, full
):
    if sale is not None:
        await running(**sale)

    quote = (await _quote(client, service, options)).json()
    order = await _order(customer_client, service, options, expected_price=quote["total_gold"])

    assert order.status_code == 200, order.text
    assert quote == {"total_gold": total, "full_price": full, "sale_name": None if sale is None else "Weekend"}
    assert order.json()["total_gold"] == total


@pytest.mark.parametrize("limits, applies", [
    ({}, True),
    ({"applies_to": "category", "category": "MYTHIC_PLUS"}, True),
    ({"applies_to": "category", "category": "RAID"}, False),
    ({"applies_to": "services", "service_ids": ["this"]}, True),
    ({"applies_to": "services", "service_ids": [str(uuid.uuid4())]}, False),
    ({"starts_at": _now() + timedelta(hours=1), "ends_at": _now() + timedelta(hours=2)}, False),
    ({"starts_at": _now() - timedelta(hours=2), "ends_at": _now() - timedelta(hours=1)}, False),
    ({"is_active": False}, False),
    ({"max_uses": 3, "times_used": 2}, True),
    ({"max_uses": 3, "times_used": 3}, False),
], ids=str)
async def test_a_sale_keeps_its_limits_and_counts_each_order(
    client, customer_client, db_session, service, running, limits, applies
):
    if limits.get("service_ids") == ["this"]:
        limits = {**limits, "service_ids": [str(service.id)]}
    sale = await running(**limits)
    used = await _uses(db_session, sale)

    quote = await _quote(client, service)
    assert await _uses(db_session, sale) == used  # looking at a price does not use the sale
    order = await _order(customer_client, service)

    price = 800 if applies else 1000
    assert (quote.json()["total_gold"], order.json()["total_gold"]) == (price, price)
    assert await _uses(db_session, sale) == used + applies


async def test_an_order_at_a_price_nobody_saw_is_refused(customer_client, db_session, customer_user, service, running):
    """The sale ended, or its last use went to somebody else, while the window was open."""
    sale = await running(max_uses=1, times_used=1)

    refused = await _order(customer_client, service, expected_price=800)

    assert refused.status_code == 409
    assert "1,000" in refused.json()["detail"]
    assert await db_session.scalar(select(func.count()).select_from(Order).where(Order.service_id == service.id)) == 0
    assert await _uses(db_session, sale) == 1


async def test_loyalty_and_then_the_balances_come_after_the_sale(customer_client, db_session, silver_customer, service, running):
    await running()
    silver_customer.loyalty_balance = 200
    db_session.add(Affiliate(
        user_id=silver_customer.id, referral_code=f"S{uuid.uuid4().hex[:7]}".upper(), available_balance=100
    ))
    await db_session.commit()

    order = await _order(
        customer_client, service, expected_price=800, use_affiliate_balance=True, use_loyalty_balance=True
    )

    assert order.status_code == 200, order.text
    assert order.json()["total_gold"] == 476  # 800 less 3 % is 776, and then 100 and 200 of balance


async def test_a_favourite_costs_what_its_options_cost(customer_client, db_session, customer_user, service, running):
    sale = await running()
    favorite = OrderFavorite(
        user_id=customer_user.id, service_id=service.id, name="Weekly", selected_options=OPTIONS, **CHARACTER
    )
    db_session.add(favorite)
    await db_session.commit()

    order = await customer_client.post(f"/customer/favorites/{favorite.id}/reorder")

    assert order.status_code == 200, order.text
    assert order.json()["total_gold"] == 1450
    assert await _uses(db_session, sale) == 1


async def test_a_favourite_has_the_loyalty_discount_of_the_order_window(
    customer_client, db_session, silver_customer, service, running
):
    await running()
    favorite = OrderFavorite(
        user_id=silver_customer.id, service_id=service.id, name="Weekly", selected_options=OPTIONS, **CHARACTER
    )
    db_session.add(favorite)
    await db_session.commit()

    from_window = (await _order(customer_client, service, OPTIONS)).json()
    from_favourite = (await customer_client.post(f"/customer/favorites/{favorite.id}/reorder")).json()

    assert from_favourite["total_gold"] == from_window["total_gold"] == 1407  # 1450 less 3 %, rounded down to 43
    saved = await db_session.get(Order, uuid.UUID(from_favourite["order_id"]))
    assert (saved.loyalty_discount_percentage, saved.loyalty_tier_at_creation, saved.loyalty_discount_gold) == (3, "silver", 43)


async def test_a_favourite_with_an_option_that_no_longer_fits_says_so(
    customer_client, db_session, customer_user, service
):
    favorite = OrderFavorite(
        user_id=customer_user.id, service_id=service.id, name="Old", selected_options={"Extra Runs": 9}, **CHARACTER
    )
    db_session.add(favorite)
    await db_session.commit()

    refused = await customer_client.post(f"/customer/favorites/{favorite.id}/reorder")

    assert refused.status_code == 400 and "exceeds maximum" in refused.json()["detail"]


async def test_the_price_of_what_cannot_be_ordered(client, db_session, service):
    too_many = await _quote(client, service, {"Extra Runs": 9})
    assert too_many.status_code == 400 and "exceeds maximum" in too_many.json()["detail"]
    for not_a_number in ([1], {"a": 1}, "many"):
        answer = await _quote(client, service, {"Extra Runs": not_a_number})
        assert (answer.status_code, answer.json()["detail"]) == (
            400, "Value for option 'Extra Runs' must be a whole number from 0 to 5"
        )
    assert (await client.post(f"/services/{uuid.uuid4()}/price", json={"region": "eu"})).status_code == 404
    assert (await _quote(client, service, region="xx")).status_code == 422

    service.is_active = False
    await db_session.commit()
    assert (await _quote(client, service)).status_code == 400


# ------------------------------------------------------------- the use and its order, together or not at all


@pytest.mark.parametrize("refusal, status", [
    ({"expected_price": 50000}, 409),  # the sale started while the window was open
    ({"reorder_from_id": str(uuid.uuid4())}, 404),
])
async def test_a_refused_order_gives_its_use_back(
    customer_client, test_app, session_factory, test_service, monkeypatch, refusal, status
):
    """The use is counted before these refusals. Only the rollback of the real get_db takes it back."""
    monkeypatch.setattr(database, "async_session", session_factory)
    test_app.dependency_overrides.pop(database.get_db)
    sale = _sale(applies_to="services", service_ids=[str(test_service.id)], max_uses=1)
    async with session_factory() as session:
        session.add(sale)
        await session.commit()
    try:
        refused = await _order(customer_client, test_service, **refusal)

        assert refused.status_code == status, refused.text
        async with session_factory() as session:
            assert await _uses(session, sale) == 0
    finally:
        async with session_factory() as session:
            await session.execute(delete(FlashSale).where(FlashSale.id == sale.id))
            await session.commit()


@pytest.mark.parametrize("first, second", [("commit", 1000), ("rollback", 800)])
async def test_the_last_use_goes_to_one_of_two_purchases(session_factory, test_service, first, second):
    """Real connections: the second waits for the first and then sees what it left."""
    from app.services.order_service import charge_order_total
    from sqlalchemy.orm import selectinload

    sale = _sale(applies_to="services", service_ids=[str(test_service.id)], max_uses=1)
    async with session_factory() as session:
        session.add(sale)
        await session.commit()
    sale_id = sale.id
    try:
        async with session_factory() as one, session_factory() as other:
            catalog = select(Service).options(selectinload(Service.options)).where(Service.id == test_service.id)
            mine, theirs = (await one.execute(catalog)).scalar_one(), (await other.execute(catalog)).scalar_one()

            assert (await charge_order_total(one, mine, "eu", None, customer_id=uuid.uuid4())).total == 40000
            waiting = asyncio.create_task(charge_order_total(other, theirs, "eu", None, customer_id=uuid.uuid4()))
            done, _ = await asyncio.wait({waiting}, timeout=0.5)
            assert not done
            await getattr(one, first)()

            price = await asyncio.wait_for(waiting, timeout=10)
            assert price.total == second * 50
            await other.commit()
        async with session_factory() as session:
            assert (await session.get(FlashSale, sale_id)).times_used == 1
    finally:
        async with session_factory() as session:
            await session.execute(delete(FlashSale).where(FlashSale.id == sale_id))
            await session.commit()
