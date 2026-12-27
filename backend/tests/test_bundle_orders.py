"""A bundle is only sold as the catalogue sells it: in its dates, within its limit and where it has a price."""

from __future__ import annotations

import asyncio
import uuid
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import delete, func, select

from app.database import get_db
from app.models.audit import AuditLog
from app.models.marketing import Bundle, BundleItem
from app.models.order import Order, OrderTransitionHistory
from app.models.service import Service, ServiceCategory
from app.models.user import User, UserRole
from app.routers.orders import crud
from app.services.marketing_service import marketing_service
from tests.conftest import make_token
from tests.test_order_price import CHARACTER, _now

HOUR = timedelta(hours=1)


def _new_bundle(*services: Service, **changes) -> Bundle:
    """starts_at and ends_at are how far they are from now."""
    dates = {name: _now() + changes.pop(name) for name in ("starts_at", "ends_at") if name in changes}
    return Bundle(**{
        "name": "Weekly pack", "description": "Two runs", "discount_type": "percentage", "discount_value": 10,
        "is_active": True, "price_eu": 500, "price_us": 400, "price_kr": 0, "price_tw": 0, "times_purchased": 0,
        "items": [BundleItem(service_id=service.id, quantity=1) for service in services], **changes, **dates,
    })


@pytest.fixture
async def on_sale(db_session):
    """Saves a bundle of two services with these changes. `retired` is for the second one."""
    async def add(*, retired=False, **changes) -> Bundle:
        services = [
            Service(
                id=uuid.uuid4(), name=f"Bundled {n}", category=ServiceCategory.MYTHIC_PLUS, description="A key",
                price_eu=300, price_us=300, is_active=not (retired and n == 2),
            ) for n in (1, 2)
        ]
        db_session.add_all(services)
        row = _new_bundle(*services, **changes)
        db_session.add(row)
        await db_session.commit()
        return row
    return add


async def _buy(client, bundle, region="eu"):
    return await client.post("/orders/", json={**CHARACTER, "bundle_id": str(bundle.id), "region": region})


async def _shown(client, bundle, region="eu") -> dict | None:
    """The bundle as the catalogue lists it, if it does."""
    listed = await client.get("/marketing/bundles", params={"region": region})
    assert listed.status_code == 200
    return next((row for row in listed.json()["bundles"] if row["id"] == str(bundle.id)), None)


async def _can_be_ordered(client, bundle) -> bool:
    """What its own page says."""
    page = await client.get(f"/marketing/bundles/{bundle.id}")
    return page.status_code == 200 and page.json()["is_available"]


@pytest.mark.parametrize("changes, reason", [
    ({"is_active": False}, "This bundle is not available"),
    ({"starts_at": HOUR}, "This bundle is not on sale yet"),
    ({"starts_at": -2 * HOUR, "ends_at": -HOUR}, "This bundle has ended"),
    ({"max_purchases": 2, "times_purchased": 2}, "This bundle is sold out"),
    ({"retired": True}, "This bundle includes a service that is not available"),
    ({"region": "kr"}, "This bundle is not available in KR"),
], ids=["inactive", "not started", "ended", "sold out", "a service is inactive", "no price in the region"])
async def test_a_bundle_that_is_not_for_sale_is_not_sold(changes, reason, customer_client, client, db_session, on_sale):
    region = changes.get("region", "eu")
    bundle = await on_sale(**{name: value for name, value in changes.items() if name != "region"})
    orders, purchases = await db_session.scalar(select(func.count(Order.id))), bundle.times_purchased

    refused = await _buy(customer_client, bundle, region)

    assert (refused.status_code, refused.json().get("detail")) == (400, reason)
    assert await db_session.scalar(select(func.count(Order.id))) == orders
    await db_session.refresh(bundle)
    assert bundle.times_purchased == purchases
    # The same that the catalogue says: it does not list it, or lists it without a price.
    shown = await _shown(client, bundle, region)
    assert shown["price"] == 0 if "region" in changes else shown is None
    assert await _can_be_ordered(client, bundle) == ("region" in changes)


async def test_a_bundle_is_sold_in_its_dates_until_its_limit(customer_client, admin_client, client, db_session, on_sale):
    bundle = await on_sale(starts_at=-HOUR, ends_at=HOUR, max_purchases=1)

    async def for_the_staff() -> bool:
        listed = (await admin_client.get("/marketing/bundles/all")).json()["bundles"]
        return next(row["is_available"] for row in listed if row["id"] == str(bundle.id))

    assert (await _shown(client, bundle))["is_available"] is True
    assert await _can_be_ordered(client, bundle) and await for_the_staff()

    bought = await _buy(customer_client, bundle, "us")

    assert (bought.status_code, bought.json()["total_gold"]) == (200, 400)
    await db_session.refresh(bundle)
    assert bundle.times_purchased == 1
    assert (await _buy(customer_client, bundle)).json()["detail"] == "This bundle is sold out"
    assert await _shown(client, bundle) is None
    assert not await _can_be_ordered(client, bundle) and not await for_the_staff()


# ------------------------------------------------------------------------ the last one, with real connections


@pytest.fixture
async def last_one(session_factory, test_service):
    """A bundle with one purchase left, and two customers. Saved for every connection, so it is deleted after."""
    bundle = _new_bundle(test_service, max_purchases=1)
    buyers = [
        User(
            id=uuid.uuid4(), discord_id=f"bundle_{uuid.uuid4().hex[:12]}", discord_username="Buyer",
            role=UserRole.CUSTOMER, roles=["customer"], is_guild_member=True,
        ) for _ in range(2)
    ]
    async with session_factory() as session:
        session.add_all([bundle, *buyers])
        await session.commit()
    ids = [buyer.id for buyer in buyers]
    try:
        yield bundle.id, buyers
    finally:
        async with session_factory() as session:
            orders = select(Order.id).where(Order.customer_id.in_(ids))
            await session.execute(delete(OrderTransitionHistory).where(OrderTransitionHistory.order_id.in_(orders)))
            await session.execute(delete(AuditLog).where(AuditLog.user_id.in_(ids)))
            await session.execute(delete(Order).where(Order.customer_id.in_(ids)))
            await session.execute(delete(User).where(User.id.in_(ids)))
            await session.execute(delete(Bundle).where(Bundle.id == bundle.id))
            await session.commit()


async def _purchases(session_factory, bundle_id) -> int:
    async with session_factory() as session:
        return await session.scalar(select(Bundle.times_purchased).where(Bundle.id == bundle_id))


async def test_two_customers_at_once_do_not_buy_the_last_one_twice(session_factory, test_app, last_one, monkeypatch):
    bundle_id, buyers = last_one

    async def own_session():
        async with session_factory() as session:
            yield session

    async def quiet(*_args, **_kwargs):
        return None

    # Both have read the bundle, with one left, before either of them takes it.
    both = asyncio.Barrier(2)
    purchase = marketing_service.purchase_bundle

    async def together(*args, **kwargs):
        await asyncio.wait_for(both.wait(), timeout=10)
        return await purchase(*args, **kwargs)

    monkeypatch.setattr(marketing_service, "purchase_bundle", together)
    monkeypatch.setattr(crud, "notify_bot_order_created", quiet)
    test_app.dependency_overrides[get_db] = own_session
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=test_app), base_url="http://localhost") as web:
        answers = await asyncio.gather(*(
            web.post(
                "/orders/", json={**CHARACTER, "bundle_id": str(bundle_id)},
                headers={"Authorization": f"Bearer {make_token(buyer.discord_id)}"},
            ) for buyer in buyers
        ))

    bought, refused = sorted(answers, key=lambda answer: answer.status_code)
    assert (bought.status_code, refused.status_code) == (200, 400)
    assert refused.json()["detail"] == "This bundle is sold out"
    assert await _purchases(session_factory, bundle_id) == 1
    async with session_factory() as session:
        owners = list(await session.scalars(select(Order.customer_id).where(Order.customer_id.in_([b.id for b in buyers]))))
    assert len(owners) == 1


@pytest.mark.parametrize("first, second", [("commit", "This bundle is sold out"), ("rollback", None)])
async def test_the_second_purchase_waits_for_the_first(session_factory, last_one, first, second):
    """An order that is refused after counting its purchase leaves the last one to whoever waits."""
    bundle_id, _ = last_one
    async with session_factory() as one, session_factory() as other:
        await marketing_service.purchase_bundle(one, bundle_id)
        waiting = asyncio.create_task(marketing_service.purchase_bundle(other, bundle_id))
        done, _ = await asyncio.wait({waiting}, timeout=0.5)
        assert not done
        await getattr(one, first)()

        if second:
            with pytest.raises(ValueError, match=second):
                await asyncio.wait_for(waiting, timeout=10)
        else:
            await asyncio.wait_for(waiting, timeout=10)
        await other.commit()

    assert await _purchases(session_factory, bundle_id) == 1
