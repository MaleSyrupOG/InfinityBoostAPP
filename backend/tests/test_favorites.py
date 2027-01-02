""""Save as Favorite" of the page of an order, and ordering it again. Over HTTP, with the body that the web sends."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import func, select

from app.models.customer_experience import OrderFavorite
from app.models.order import Order
from app.models.service import OptionType, Service, ServiceCategory, ServiceOption

OPTIONS = {"Key Level": "12", "Extra Runs": 2}
CHARACTER = {"character_name": "Peón", "character_realm": "Quel'Thalas", "faction": "horde", "region": "us"}


@pytest.fixture
async def service(db_session):
    row = Service(
        id=uuid.uuid4(), name=f"Weekly key {uuid.uuid4().hex[:6]}", category=ServiceCategory.MYTHIC_PLUS,
        description="A key", price_eu=1000, price_us=2000, is_active=True,
        options=[
            ServiceOption(name="Key Level", option_type=OptionType.SELECT, sort_order=1, choices={"items": [
                {"value": "12", "label": "+12", "price_modifier": 1.5},
            ]}),
            ServiceOption(name="Extra Runs", option_type=OptionType.NUMBER, sort_order=2, price_per_unit=100),
        ],
    )
    db_session.add(row)
    await db_session.commit()
    return row


def _body(order: dict, name="My weekly key") -> dict:
    """What SaveAsFavorite.tsx sends for the order that the page shows. JSON leaves out what is undefined."""
    optional = {"character_class": order["character_class"], "selected_options": order["selected_options"]}
    return {
        "name": name,
        **{key: order[key] for key in ("service_id", "character_name", "character_realm", "faction", "region")},
        **{key: value for key, value in optional.items() if value},
    }


async def _saved(db_session) -> int:
    return await db_session.scalar(select(func.count(OrderFavorite.id)))


@pytest.mark.parametrize("more", [
    {"selected_options": OPTIONS, "character_class": "Druid"}, {},
], ids=["with everything", "with the least"])
async def test_an_order_is_saved_and_ordered_again(customer_client, db_session, service, more):
    created = await customer_client.post("/orders/", json={**CHARACTER, "service_id": str(service.id), **more})
    assert created.status_code == 200, created.text
    page = (await customer_client.get(f"/orders/lookup/{created.json()['order_number']}")).json()
    page = {"character_class": None, "selected_options": None, **page}  # the lookup leaves out what is empty
    body = _body(page)

    saved = await customer_client.post("/customer/favorites", json=body)

    assert saved.status_code == 200, saved.text
    assert body.items() <= saved.json().items()
    assert saved.json()["service_name"] == service.name
    listed = (await customer_client.get("/customer/favorites")).json()
    assert [row["id"] for row in listed] == [saved.json()["id"]]

    again = await customer_client.post("/orders/", json={
        **{key: value for key, value in body.items() if key != "name"}, "favorite_id": saved.json()["id"]})

    assert again.status_code == 200, again.text
    first, second = [
        await db_session.scalar(select(Order).where(Order.order_number == answer.json()["order_number"]))
        for answer in (created, again)
    ]
    same = ("service_id", "total_gold", "selected_options", "character_class", *CHARACTER)
    assert [getattr(second, field) for field in same] == [getattr(first, field) for field in same]
    assert (await customer_client.get("/customer/favorites")).json()[0]["times_used"] == 1


@pytest.mark.parametrize("wrong", [
    {"region": "mars"}, {"region": ""}, {"faction": "pandaren"}, {"faction": None},
    # The order window refuses these too.
    {"character_name": "Thr@ll"}, {"character_name": "x"}, {"character_realm": "<b>"}, {"character_class": "?"},
    {"service_id": "a key"}, {"selected_options": {"x" * 11000: None}},
], ids=lambda wrong: next(f"{key} {str(value)[:10]}" for key, value in wrong.items()))
async def test_what_could_not_be_ordered_is_not_saved(customer_client, db_session, service, wrong):
    body = {"name": "Mine", "service_id": str(service.id), **CHARACTER, **wrong}

    refused = await customer_client.post("/customer/favorites", json=body)

    assert refused.status_code == 422, refused.text
    assert next(iter(wrong)) in refused.json()["detail"][0]["loc"]
    assert await _saved(db_session) == 0


async def test_the_customer_reads_that_they_have_too_many(customer_client, db_session, customer_user, service):
    db_session.add_all(
        OrderFavorite(user_id=customer_user.id, service_id=service.id, name=str(n), **CHARACTER) for n in range(20)
    )
    await db_session.commit()

    refused = await customer_client.post(
        "/customer/favorites", json={"name": "One more", "service_id": str(service.id), **CHARACTER}
    )

    assert (refused.status_code, refused.json()["detail"]) == (400, "Maximum 20 favorites allowed")


async def test_the_order_window_counts_the_favorite_that_filled_it_in(customer_client, booster_client, db_session, customer_user, test_service):
    """Reorder opens that window with the favorite, and the card says how many times it was used and when."""
    favorite = OrderFavorite(user_id=customer_user.id, service_id=test_service.id, name="Mine", **CHARACTER)
    db_session.add(favorite)
    await db_session.commit()
    asked = {**CHARACTER, "service_id": str(test_service.id), "favorite_id": str(favorite.id), "order_id": str(uuid.uuid4())}

    async def used() -> tuple[int, bool]:
        mine, = (await customer_client.get("/customer/favorites")).json()
        return mine["times_used"], mine["last_used_at"] is not None

    assert await used() == (0, False)
    for _ in range(2):  # the second time the answer had been lost: it is the same order
        assert (made := await customer_client.post("/orders/", json=asked)).status_code == 200, made.text
    assert await used() == (1, True)

    # One of somebody else is not touched, and one that was deleted meanwhile stops no order
    for client, which in ((booster_client, favorite.id), (customer_client, uuid.uuid4())):
        other = await client.post("/orders/", json={**asked, "order_id": str(uuid.uuid4()), "favorite_id": str(which)})
        assert other.status_code == 200, other.text
    assert await used() == (1, True)
