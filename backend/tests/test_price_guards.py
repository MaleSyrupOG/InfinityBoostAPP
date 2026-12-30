"""What a customer sends cannot lower a price, empty a limited sale or create orders without a limit."""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import delete, func, select, text, update

from app import database, main
from app.config import get_settings
from app.models.audit import AuditLog
from app.models.customer_experience import OrderFavorite
from app.models.marketing import Bundle, BundleItem, FlashSale
from app.models.notification import Notification
from app.models.order import Order, OrderStatus
from app.models.service import OptionType, Service, ServiceCategory, ServiceOption
from app.models.user import User
from app.routers.orders import crud
from app.routers.orders._settlement import settle_cancellation
from app.services.order_service import charge_order_total
from tests.test_order_price import CHARACTER, _now, _order, _quote, _sale, _uses

MIGRATION = Path(__file__).parent.parent / "alembic" / "versions" / "055_order_flash_sale.py"


@pytest_asyncio.fixture(loop_scope="session")
async def catalogue(db_session):
    """Saves a service with these options, as they are: the API would refuse some of them."""
    async def add(*options: ServiceOption) -> Service:
        row = Service(
            id=uuid.uuid4(), name=f"Guarded {uuid.uuid4().hex[:6]}", category=ServiceCategory.MYTHIC_PLUS,
            description="A key", price_eu=1000, price_us=2000, is_active=True, options=list(options),
        )
        db_session.add(row)
        await db_session.commit()
        return row
    return add


@pytest_asyncio.fixture(loop_scope="session")
async def limited(db_session):
    async def add(**changes) -> FlashSale:
        sale = _sale(**{"max_uses": 1, **changes})
        db_session.add(sale)
        await db_session.commit()
        return sale
    return add


def _runs(**limits) -> ServiceOption:
    return ServiceOption(name="Runs", option_type=OptionType.NUMBER, sort_order=1, **limits)


async def _favourite(db_session, user, service, options=None) -> OrderFavorite:
    row = OrderFavorite(
        user_id=user.id, service_id=service.id, name="Mine", selected_options=options, **CHARACTER
    )
    db_session.add(row)
    await db_session.commit()
    return row


async def _orders_of(db_session, service) -> int:
    return await db_session.scalar(select(func.count()).select_from(Order).where(Order.service_id == service.id))


# ------------------------------------------------------------------------------------- quantities


@pytest.mark.parametrize("unit", [100, None])
@pytest.mark.parametrize("quantity", [
    -1, -5, "-5", 2.5, 2.0, True, False, "many", "2.5", "1_0", " 2", "", 10**30, "9" * 30, [1], {"a": 1},
])
async def test_what_is_not_a_quantity_is_refused(customer_client, db_session, catalogue, quantity, unit):
    """The service sets no limits here: the rule does not depend on them, nor on the option costing gold."""
    service = await catalogue(_runs(price_per_unit=unit))

    for answer in (
        await _quote(customer_client, service, {"Runs": quantity}),
        await _order(customer_client, service, {"Runs": quantity}),
    ):
        assert answer.status_code == 400, answer.text
        assert "'Runs'" in answer.json()["detail"]
    assert await _orders_of(db_session, service) == 0


@pytest.mark.parametrize("quantity, total", [(0, 1000), (3, 1300), ("3", 1300), (None, 1000)])
async def test_a_right_quantity_costs_what_it_says(customer_client, catalogue, quantity, total):
    service = await catalogue(_runs(price_per_unit=100))

    assert (await _quote(customer_client, service, {"Runs": quantity})).json()["total_gold"] == total
    assert (await _order(customer_client, service, {"Runs": quantity})).json()["total_gold"] == total


@pytest.mark.parametrize("limits, most", [({}, 1_000_000), ({"max_value": 5_000_000}, 5_000_000)])
async def test_the_general_maximum_is_for_a_service_that_sets_none(customer_client, catalogue, limits, most):
    """A service that sells gold can sell more than a million."""
    service = await catalogue(_runs(price_per_unit=1, **limits))

    assert (await _order(customer_client, service, {"Runs": most})).json()["total_gold"] == 1000 + most
    assert (await _quote(customer_client, service, {"Runs": str(most)})).json()["total_gold"] == 1000 + most
    refused = await _order(customer_client, service, {"Runs": most + 1})
    assert refused.status_code == 400 and f"{most:,}" in refused.json()["detail"]


async def test_an_option_without_a_price_has_its_limits_too(customer_client, catalogue):
    service = await catalogue(_runs(min_value=2, max_value=4))

    assert [(await _quote(customer_client, service, {"Runs": n})).status_code for n in (1, 2, 4, 5)] == [
        400, 200, 200, 400,
    ]


@pytest.mark.parametrize("saved, wanted, status", [
    ({"min_value": -10, "price_per_unit": 100}, -5, 400),
    ({"min_value": -10, "price_per_unit": 100}, 2, 200),
    ({"min_value": 5, "max_value": 2, "price_per_unit": 100}, 3, 400),
    ({"price_per_unit": -100}, 2, 400),  # units that take gold off
])
async def test_a_service_saved_with_bad_limits_stays_in_the_catalogue(client, catalogue, saved, wanted, status):
    from app.routers.services import invalidate_services_cache
    service = await catalogue(_runs(**saved))
    await invalidate_services_cache()

    page = await client.get(f"/services/{service.id}")
    listed = await client.get("/services", params={"search": service.name})

    assert (page.status_code, listed.status_code) == (200, 200), page.text
    assert str(service.id) in [row["id"] for row in listed.json()]
    assert (await _quote(client, service)).json()["total_gold"] == 1000
    assert (await _quote(client, service, {"Runs": wanted})).status_code == status
    await invalidate_services_cache()


# ------------------------------------------------------------------------------ required options


@pytest.mark.parametrize("missing", [None, {}, {"Runs": None}, {"Runs": 0}, {"Runs": "0"}])
async def test_required_units_cannot_be_left_out(customer_client, db_session, customer_user, catalogue, missing):
    """The price answers before the customer has chosen; the order does not take what the window would not."""
    service = await catalogue(_runs(price_per_unit=100, is_required=True))
    favourite = await _favourite(db_session, customer_user, service, missing)

    assert (await _quote(customer_client, service, missing)).json()["total_gold"] == 1000
    for answer in (
        await _order(customer_client, service, missing),
        await customer_client.post(f"/customer/favorites/{favourite.id}/reorder"),
    ):
        assert answer.status_code == 400 and "'Runs' is required" in answer.json()["detail"], answer.text
    assert await _orders_of(db_session, service) == 0
    assert (await _order(customer_client, service, {"Runs": 1})).json()["total_gold"] == 1100


@pytest.mark.parametrize("option_type, missing, right", [
    (OptionType.SELECT, "", "0"), (OptionType.BOOLEAN, False, True),
])
async def test_a_required_choice_or_box_cannot_be_left_out(customer_client, catalogue, option_type, missing, right):
    service = await catalogue(ServiceOption(
        name="Asked", option_type=option_type, is_required=True, boolean_price=50,
        choices={"items": [{"value": "0", "label": "None", "price_modifier": 1.05}]},
    ))

    for options in (None, {"Asked": missing}):
        answer = await _order(customer_client, service, options)
        assert answer.status_code == 400 and "'Asked' is required" in answer.json()["detail"]
    assert (await _order(customer_client, service, {"Asked": right})).json()["total_gold"] == 1050


# ---------------------------------------------------------------------- choices that do not exist


@pytest_asyncio.fixture(loop_scope="session")
async def with_choices(catalogue):
    return await catalogue(
        ServiceOption(name="Key Level", option_type=OptionType.SELECT, sort_order=1, choices={"items": [
            {"value": "10", "label": "+10", "price_modifier": 1.0},
            {"value": "12", "label": "+12", "price_modifier": 1.5},
        ]}),
        ServiceOption(name="Stream", option_type=OptionType.BOOLEAN, sort_order=2, boolean_price=50),
        ServiceOption(name="Empty", option_type=OptionType.SELECT, sort_order=3),
    )


@pytest.mark.parametrize("options, named", [
    ({"Key Level": "99"}, "Key Level"),
    ({"Key Level": True}, "Key Level"),
    ({"Key Level": ["12"]}, "Key Level"),
    ({"Stream": "yes"}, "Stream"),
    ({"Stream": 1}, "Stream"),
    ({"Empty": "all"}, "Empty"),
    ({"Free Loot": "all"}, "Free Loot"),  # the service has no such option
])
async def test_a_choice_that_does_not_exist_is_refused_everywhere(
    customer_client, db_session, customer_user, with_choices, options, named
):
    favourite = await _favourite(db_session, customer_user, with_choices, options)

    for answer in (
        await _quote(customer_client, with_choices, options),
        await _order(customer_client, with_choices, options),
        await customer_client.post(f"/customer/favorites/{favourite.id}/reorder"),
    ):
        assert answer.status_code == 400, answer.text
        assert f"'{named}'" in answer.json()["detail"]
    # The last answer is of the favourite, which cannot be edited.
    assert answer.json()["detail"].endswith("Please order it again from its page.")
    saved = await customer_client.post("/customer/favorites", json={
        **CHARACTER, "service_id": str(with_choices.id), "name": "New", "selected_options": options,
    })
    assert saved.status_code == 400 and f"'{named}'" in saved.json()["detail"], saved.text
    assert await _orders_of(db_session, with_choices) == 0


@pytest.mark.parametrize("options, total", [
    ({"Key Level": "12"}, 1500), ({"Key Level": 12}, 1500), ({"Stream": True}, 1050), ({"Stream": False}, 1000),
    ({"Key Level": ""}, 1000),  # what the form sends after a choice is cleared
])
async def test_a_choice_that_exists_is_accepted(customer_client, with_choices, options, total):
    assert (await _order(customer_client, with_choices, options)).json()["total_gold"] == total


@pytest.mark.parametrize("choices", [
    {"items": [{"value": 10, "label": "+10", "price_modifier": 1.5}]},  # the browser sends every choice as text
    [{"value": "10", "label": "+10", "price_modifier": 1.5}],  # as the import saved the template before
], ids=["numbers", "plain list"])
async def test_choices_saved_in_another_shape_are_sold(customer_client, catalogue, choices):
    from app.routers.services import invalidate_services_cache
    service = await catalogue(ServiceOption(name="Key Level", option_type=OptionType.SELECT, choices=choices))
    await invalidate_services_cache()

    page = await customer_client.get(f"/services/{service.id}")
    listed = await customer_client.get("/services", params={"search": service.name})

    assert page.json()["options"][0]["choices"]["items"][0]["label"] == "+10"
    assert [row["id"] for row in listed.json()] == [str(service.id)]
    assert (await _quote(customer_client, service, {"Key Level": "10"})).json()["total_gold"] == 1500
    assert (await _order(customer_client, service, {"Key Level": "10"})).json()["total_gold"] == 1500
    await invalidate_services_cache()


# ---------------------------------------------------------------------- orders that sell no options


async def _bundle(db_session, *services) -> Bundle:
    row = Bundle(
        name="Starter", description="Two runs", discount_type="percentage", discount_value=10, is_active=True,
        price_eu=500, price_us=500, price_kr=500, price_tw=500,
        items=[BundleItem(service_id=service.id, quantity=1) for service in services],
    )
    db_session.add(row)
    await db_session.commit()
    return row


async def test_a_bundle_cannot_name_another_service_or_options(customer_client, db_session, catalogue):
    """It was the price of the bundle for the service the booster reads."""
    first, second, expensive = await catalogue(), await catalogue(), await catalogue()
    second.default_boosters_required = 3
    bundle = await _bundle(db_session, first, second)

    async def buy(**more):
        return await customer_client.post("/orders/", json={**CHARACTER, "bundle_id": str(bundle.id), **more})

    other = await buy(service_id=str(expensive.id))
    options = await buy(selected_options={"Free Loot": "all"})
    assert (other.status_code, options.status_code) == (400, 400)
    assert "does not include" in other.json()["detail"] and "options" in options.json()["detail"]
    await db_session.refresh(bundle)
    assert bundle.times_purchased == 0

    bought = [(await buy(**more)).json() for more in ({}, {"service_id": str(second.id)})]
    assert [(order["service_id"], order["total_gold"]) for order in bought] == [
        (str(first.id), 500), (str(second.id), 500),
    ]
    assert await db_session.scalar(select(Order.required_boosters).where(Order.service_id == second.id)) == 3


async def test_a_custom_order_has_no_options(customer_client):
    custom = {**CHARACTER, "notes": "A quote, please"}

    refused = await customer_client.post("/orders/", json={**custom, "selected_options": {"Free Loot": "all"}})

    assert refused.status_code == 400 and "options" in refused.json()["detail"]
    assert (await customer_client.post("/orders/", json=custom)).status_code == 200


async def test_an_administrator_cannot_name_an_option_that_does_not_exist(admin_client, db_session, with_choices):
    """The administrator sets the price and may leave out what is required, but the booster reads the rest."""
    with_choices.options[0].is_required = True
    await db_session.commit()

    async def create(options):
        return await admin_client.post("/admin/orders", json={
            **CHARACTER, "service_id": str(with_choices.id), "customer_discord_id": "100000000000000077",
            "total_gold": 700, "selected_options": options,
        })

    refused = await create({"Free Loot": "all"})
    assert refused.status_code == 400 and "'Free Loot'" in refused.json()["detail"]
    assert [(await create(options)).status_code for options in (None, {"Key Level": "12"})] == [200, 200]


# ------------------------------------------------------------------- saving and importing a service


BAD_LIMITS = [
    {"min_value": -1}, {"max_value": -1}, {"min_value": 5, "max_value": 2}, {"price_per_unit": -100},
    {"min_value": 1_000_001},  # no order can have so many if the service sets no maximum
    {"max_value": 2**31}, {"price_per_unit": 10**19}, {"boolean_price": 10**19},  # too large for the database
]


def _payload(option: dict) -> dict:
    return {
        "name": f"Saved {uuid.uuid4().hex[:6]}", "category": "MYTHIC_PLUS", "description": "A key",
        "price_eu": 1000, "price_us": 1000,
        "options": [{"name": "Runs", "option_type": "number", **option}],
    }


async def _import(client, *services: dict, update: bool = False):
    file = {"file": ("services.json", json.dumps({"services": services}).encode(), "application/json")}
    return (await client.post("/services/import/json", params={"update_existing": update}, files=file)).json()


async def _saved(db_session, name) -> list[tuple]:
    """The options of a service, or None if it does not exist."""
    service_id = await db_session.scalar(select(Service.id).where(Service.name == name))
    if service_id is None:
        return None
    rows = await db_session.execute(
        select(ServiceOption.name, ServiceOption.min_value, ServiceOption.max_value, ServiceOption.price_per_unit)
        .where(ServiceOption.service_id == service_id)
    )
    return [tuple(row) for row in rows]


@pytest.mark.parametrize("limits", BAD_LIMITS)
async def test_a_service_is_not_saved_or_imported_with_bad_limits(admin_client, db_session, limits):
    bad, good = _payload(limits), _payload({"min_value": 1, "max_value": 5, "price_per_unit": 100})
    assert (await admin_client.post("/services", json=bad)).status_code == 422
    created = await admin_client.post("/services", json=good)
    assert created.status_code == 200, created.text
    added = await admin_client.post(f"/services/{created.json()['id']}/options", json=bad["options"][0])
    assert added.status_code == 422

    new = await _import(admin_client, bad)
    replaced = await _import(admin_client, {**bad, "name": good["name"], "price_eu": 7}, update=True)

    assert (new["created"], len(new["errors"])) == (0, 1)
    assert (replaced["updated"], len(replaced["errors"])) == (0, 1)
    assert await _saved(db_session, bad["name"]) is None
    assert await _saved(db_session, good["name"]) == [("Runs", 1, 5, 100)]
    assert await db_session.scalar(select(Service.price_eu).where(Service.name == good["name"])) == 1000


@pytest.mark.parametrize("option, field", [
    ({"name": "x" * 101}, "name"),
    ({"option_type": "select", "choices": ["10", "12"]}, "choices"),
    ({"option_type": "select", "choices": {"items": [{"label": "+10"}]}}, "choices"),
], ids=["a name that does not fit", "plain texts", "a choice without a value"])
async def test_an_option_that_could_not_be_saved_or_priced_is_refused_with_its_reason(admin_client, option, field):
    service_id = (await admin_client.post("/services", json=_payload({}))).json()["id"]

    for answer, where in (
        (await admin_client.post("/services", json=_payload(option)), ["body", "options", 0, field]),
        (await admin_client.post(f"/services/{service_id}/options", json=_payload(option)["options"][0]), ["body", field]),
    ):
        assert answer.status_code == 422, answer.text
        [problem] = answer.json()["detail"]
        assert problem["loc"] == where and problem["msg"]


async def test_a_name_of_a_service_that_does_not_fit_is_refused(admin_client):
    service_id = (await admin_client.post("/services", json=_payload({}))).json()["id"]
    named = {"name": "x" * 101}

    for answer in (
        await admin_client.post("/services", json={**_payload({}), **named}),
        await admin_client.put(f"/services/{service_id}", json=named),
    ):
        assert answer.status_code == 422, answer.text
        assert answer.json()["detail"][0]["msg"] == "String should have at most 100 characters"
    assert (await admin_client.put(f"/services/{service_id}", json={"name": "x" * 100})).status_code == 200


@pytest.mark.parametrize("name", ["", "   "])
async def test_a_service_and_its_options_need_a_name(admin_client, db_session, name):
    """Nobody could find it in the catalogue, nor say which option they chose."""
    saved = _payload({})
    service_id = (await admin_client.post("/services", json=saved)).json()["id"]
    without = {**_payload({}), "name": name}
    services = await db_session.scalar(select(func.count(Service.id)))

    for answer in (
        await admin_client.post("/services", json=without),
        await admin_client.put(f"/services/{service_id}", json={"name": name}),
        await admin_client.post("/services", json=_payload({"name": name})),
        await admin_client.post(f"/services/{service_id}/options", json=_payload({"name": name})["options"][0]),
    ):
        assert (answer.status_code, answer.json()["detail"][0]["msg"]) == (422, "Value error, It needs a name")
    imported = await _import(admin_client, without, {**_payload({"name": name}), "name": "Mythic+ 20"})

    assert [row["error"].rpartition("name: ")[2] for row in imported["errors"]] == ["It needs a name"] * 2
    assert await db_session.scalar(select(func.count(Service.id))) == services


async def test_a_service_can_have_limits_over_the_general_maximum(admin_client):
    wide = _payload({"min_value": 2_000_000, "max_value": 5_000_000})

    assert (await admin_client.post("/services", json=wide)).status_code == 200


@pytest.mark.parametrize("change, reason", [
    ({"price_eu": -1}, "price_eu: "),
    ({"estimated_minutes": 0}, "estimated_minutes: "),
    ({"options": [{"name": "Runs", "option_type": "number", "min_value": -1}]}, "Option 'Runs', min_value: "),
    ({"options": [{"name": "Runs", "option_type": "number", "min_value": 5, "max_value": 2}]},
     "Option 'Runs': The maximum cannot be below the minimum"),
    ({"options": [{"option_type": "number"}]}, "Option 1, name: "),
])
async def test_an_import_says_what_to_correct(admin_client, client, db_session, change, reason):
    """One service that breaks the rules of the catalogue would take all of it down."""
    good = _payload({"min_value": 1})
    assert (await _import(admin_client, good))["created"] == 1

    new = await _import(admin_client, {**good, "name": f"New {uuid.uuid4().hex[:6]}", **change})
    replaced = await _import(admin_client, {**good, "description": "Changed", **change}, update=True)

    assert [row["error"][:len(reason)] for row in new["errors"] + replaced["errors"]] == [reason] * 2
    assert (new["created"], replaced["updated"]) == (0, 0)
    assert await db_session.scalar(select(Service.description).where(Service.name == good["name"])) == "A key"
    assert (await client.get("/services", params={"search": good["name"]})).status_code == 200


async def test_an_import_changes_only_what_the_file_says(admin_client, db_session):
    good = _payload({"min_value": 1})
    await _import(admin_client, good)

    result = await _import(
        admin_client, {"name": good["name"].upper(), "category": "RAID", "description": "New"}, update=True
    )

    assert (result["updated"], result["errors"]) == (1, [])
    saved = await db_session.scalar(
        select(Service).where(Service.name == good["name"]).execution_options(populate_existing=True)
    )
    assert (saved.category, saved.description, saved.price_eu) == (ServiceCategory.RAID, "New", 1000)
    assert await _saved(db_session, good["name"]) == [("Runs", 1, None, None)]


async def test_a_bad_row_leaves_nothing_behind_when_another_is_imported(admin_client, db_session):
    """The import saves everything together at the end: a refused row must not go with the good ones."""
    bad, good = _payload({"min_value": -1}), _payload({"min_value": 0, "max_value": 0})

    result = await _import(admin_client, bad, good)

    assert (result["created"], len(result["errors"])) == (1, 1)
    assert await _saved(db_session, bad["name"]) is None
    assert await _saved(db_session, good["name"]) == [("Runs", 0, 0, None)]


async def test_the_template_can_be_imported_and_ordered(admin_client, client, db_session):
    """It writes the choices as a plain list, which the catalogue and the price could not read."""
    template = (await admin_client.get("/services/import/template")).json()["services"][0]
    template["name"] = f"Template {uuid.uuid4().hex[:6]}"

    assert (await _import(admin_client, template))["created"] == 1

    service = await db_session.scalar(select(Service).where(Service.name == template["name"]))
    assert (await client.get(f"/services/{service.id}")).status_code == 200
    assert (await _quote(client, service, {"Key Level": "12"})).json()["total_gold"] == 150000


# ----------------------------------------------------------------- the use of a sale is given back


async def _by_the_customer(clients, db_session, order):
    return await clients["customer"].post(f"/orders/{order.id}/cancel")


async def _by_the_status(clients, db_session, order):
    return await clients["admin"].patch(f"/orders/{order.id}", json={"status": "cancelled"})


async def _by_the_override(clients, db_session, order, status="cancelled"):
    return await clients["admin"].post(
        f"/admin/orders/{order.id}/override-status", json={"status": status, "reason": "Asked by the customer"}
    )


async def _by_discord(clients, db_session, order):
    return await clients["customer"].patch(
        f"/bot/orders/{order.order_number}", json={"status": "cancelled"}, params={"admin_discord_id": "900000000000100003"},
        headers={"X-Bot-Key": get_settings().bot_api_key},
    )


async def _by_the_deadline(clients, db_session, order):
    order.payment_due_at, order.pay_to_character = _now() - timedelta(minutes=1), "Bankalt"
    await db_session.commit()
    assert order.order_number in [n["order_number"] for n in await main.cancel_unpaid_orders(db_session)]


@pytest_asyncio.fixture(loop_scope="session")
async def clients(customer_client, admin_client):
    return {"customer": customer_client, "admin": admin_client}


async def _bought(client, db_session, service) -> Order:
    answer = await _order(client, service)
    assert answer.status_code == 200, answer.text
    return await db_session.get(Order, uuid.UUID(answer.json()["id"]))


@pytest.mark.parametrize("cancel, paid", [
    (_by_the_customer, False), (_by_the_status, False), (_by_the_override, False), (_by_discord, False),
    (_by_the_deadline, False),
    (_by_the_status, True), (_by_the_override, True), (_by_discord, True),
])
async def test_every_cancellation_gives_the_use_back(clients, db_session, catalogue, limited, cancel, paid):
    service, sale = await catalogue(), await limited()
    order = await _bought(clients["customer"], db_session, service)
    assert (order.total_gold, order.flash_sale_id, await _uses(db_session, sale)) == (800, sale.id, 1)
    if paid:
        order.status, order.gold_paid = OrderStatus.CONFIRMED, order.total_gold
        await db_session.commit()

    answer = await cancel(clients, db_session, order)

    assert answer is None or answer.status_code == 200, answer.text
    await db_session.refresh(order)
    assert (order.status, order.total_gold) == (OrderStatus.CANCELLED, 800)
    assert await _uses(db_session, sale) == 0
    assert (await _quote(clients["customer"], service)).json()["total_gold"] == 800


async def test_a_favourite_remembers_its_sale_too(clients, db_session, customer_user, catalogue, limited):
    service, sale = await catalogue(), await limited()
    favourite = await _favourite(db_session, customer_user, service)
    answer = await clients["customer"].post(f"/customer/favorites/{favourite.id}/reorder")
    order = await db_session.get(Order, uuid.UUID(answer.json()["order_id"]))
    assert (order.flash_sale_id, await _uses(db_session, sale)) == (sale.id, 1)

    await _by_the_customer(clients, db_session, order)

    assert await _uses(db_session, sale) == 0


async def test_an_order_without_a_sale_gives_nothing_back(clients, db_session, catalogue, limited):
    service = await catalogue()
    order = await _bought(clients["customer"], db_session, service)
    sale = await limited(times_used=1, max_uses=5)

    await _by_the_customer(clients, db_session, order)

    assert (order.flash_sale_id, await _uses(db_session, sale)) == (None, 1)


async def test_the_uses_never_go_below_zero(clients, db_session, catalogue, limited):
    service, sale = await catalogue(), await limited()
    order = await _bought(clients["customer"], db_session, service)
    await db_session.refresh(sale)
    sale.times_used = 0
    await db_session.commit()

    assert (await _by_the_customer(clients, db_session, order)).status_code == 200

    assert await _uses(db_session, sale) == 0


async def test_an_order_whose_sale_was_deleted_can_be_cancelled(clients, db_session, catalogue, limited):
    service, sale = await catalogue(), await limited()
    order = await _bought(clients["customer"], db_session, service)
    assert (await clients["admin"].delete(f"/marketing/flash-sales/{sale.id}")).status_code == 200
    await db_session.refresh(order)
    assert order.flash_sale_id is None

    assert (await _by_the_customer(clients, db_session, order)).status_code == 200


async def _remove(session_factory, sale) -> None:
    """What a test with real connections saved: the next ones share this database."""
    async with session_factory() as session:
        orders = select(Order.id).where(Order.flash_sale_id == sale.id)
        await session.execute(delete(Notification).where(Notification.order_id.in_(orders)))
        await session.execute(delete(AuditLog))
        await session.execute(delete(Order).where(Order.flash_sale_id == sale.id))
        await session.execute(delete(FlashSale).where(FlashSale.id == sale.id))
        await session.commit()


async def test_two_cancellations_at_once_give_one_use_back(
    customer_client, test_app, session_factory, test_service, monkeypatch
):
    """Real connections. Another customer has the second use: it must still be counted."""
    monkeypatch.setattr(database, "async_session", session_factory)
    test_app.dependency_overrides.pop(database.get_db)
    sale = _sale(applies_to="services", service_ids=[str(test_service.id)], max_uses=2, times_used=1)
    async with session_factory() as session:
        session.add(sale)
        await session.commit()
    try:
        order_id = (await _order(customer_client, test_service)).json()["id"]
        async with session_factory() as session:
            assert await _uses(session, sale) == 2

        answers = await asyncio.gather(*(customer_client.post(f"/orders/{order_id}/cancel") for _ in range(2)))

        assert sorted(answer.status_code for answer in answers) == [200, 400]
        async with session_factory() as session:
            assert await _uses(session, sale) == 1
    finally:
        await _remove(session_factory, sale)


async def test_a_cancelled_order_stays_cancelled_and_its_use_free(clients, db_session, catalogue, limited):
    """Not even an administrator opens it again, so its use never has to be taken back."""
    service, sale = await catalogue(), await limited()
    order = await _bought(clients["customer"], db_session, service)
    await _by_the_customer(clients, db_session, order)

    for status in ("pending", "confirmed", "completed"):
        assert (await _by_the_override(clients, db_session, order, status)).status_code == 400
    await _by_the_status(clients, db_session, order)  # already cancelled: it is not settled twice

    assert await _uses(db_session, sale) == 0


# ---------------------------------------------------------- one unpaid order of a sale per customer


@pytest.mark.parametrize("again", ["window", "favourite"])
async def test_a_second_unpaid_order_of_a_limited_sale_is_refused(
    clients, booster_client, db_session, customer_user, catalogue, limited, again
):
    service, sale = await catalogue(), await limited(max_uses=5)
    first = await _bought(clients["customer"], db_session, service)
    favourite = await _favourite(db_session, customer_user, service)

    async def order_again():
        if again == "window":
            return await _order(clients["customer"], service)
        return await clients["customer"].post(f"/customer/favorites/{favourite.id}/reorder")

    refused = await order_again()

    assert refused.status_code == 400 and first.order_number in refused.json()["detail"], refused.text
    assert await _orders_of(db_session, service) == 1
    assert (await _bought(booster_client, db_session, service)).total_gold == 800  # it is one per customer

    first.status, first.gold_paid = OrderStatus.CONFIRMED, first.total_gold
    await db_session.commit()
    assert (await order_again()).json()["total_gold"] == 800


async def test_a_cancelled_order_does_not_block_the_next(clients, db_session, catalogue, limited):
    service, _ = await catalogue(), await limited(max_uses=5)
    first = await _bought(clients["customer"], db_session, service)
    await _by_the_customer(clients, db_session, first)

    assert (await _bought(clients["customer"], db_session, service)).total_gold == 800


async def test_a_sale_without_a_limit_has_no_such_rule(clients, db_session, catalogue, limited):
    service, sale = await catalogue(), await limited(max_uses=None)

    for _ in range(2):
        assert (await _bought(clients["customer"], db_session, service)).total_gold == 800
    assert await _uses(db_session, sale) == 2


async def test_two_orders_at_once_take_one_use(customer_client, test_app, session_factory, test_service, monkeypatch):
    """Real connections: the second waits for the sale and then sees the order of the first."""
    monkeypatch.setattr(database, "async_session", session_factory)
    test_app.dependency_overrides.pop(database.get_db)
    sale = _sale(applies_to="services", service_ids=[str(test_service.id)], max_uses=5)
    async with session_factory() as session:
        session.add(sale)
        await session.commit()
    try:
        answers = await asyncio.gather(*(_order(customer_client, test_service) for _ in range(2)))

        assert sorted(answer.status_code for answer in answers) == [200, 400]
        async with session_factory() as session:
            assert await _uses(session, sale) == 1
    finally:
        await _remove(session_factory, sale)


# ------------------------------------------------------------- one customer, two requests at once


@pytest_asyncio.fixture(loop_scope="session")
async def at_once(test_app, session_factory, customer_user, test_service, monkeypatch):
    """Real connections, a sale without a limit and a customer with some balance."""
    monkeypatch.setattr(database, "async_session", session_factory)
    test_app.dependency_overrides.pop(database.get_db)
    balance = update(User).where(User.id == customer_user.id)
    sale = _sale(applies_to="services", service_ids=[str(test_service.id)])
    async with session_factory() as session:
        session.add(sale)
        await session.execute(balance.values(loyalty_balance=100))
        await session.commit()
    yield
    async with session_factory() as session:
        await session.execute(balance.values(loyalty_balance=0))
        await session.commit()
    await _remove(session_factory, sale)


async def test_a_purchase_and_a_cancellation_do_not_block_each_other(
    customer_client, test_service, at_once, monkeypatch
):
    """The purchase has the sale and asks for the balance. The cancellation has written in the history
    who cancels, which locks that user, and waits for the sale."""
    order_id = (await _order(customer_client, test_service)).json()["id"]
    cancelling = []

    async def charge_while_it_cancels(*args, **kwargs):
        price = await charge_order_total(*args, **kwargs)
        cancelling.append(asyncio.create_task(customer_client.post(f"/orders/{order_id}/cancel")))
        done, _ = await asyncio.wait(cancelling, timeout=0.5)
        assert not done
        return price

    monkeypatch.setattr(crud, "charge_order_total", charge_while_it_cancels)
    try:
        bought = await _order(customer_client, test_service, use_loyalty_balance=True)
        assert (bought.status_code, bought.json()["total_gold"]) == (200, 39_900)
        assert (await cancelling[0]).status_code == 200
    finally:
        await asyncio.gather(*cancelling, return_exceptions=True)


async def test_two_orders_of_one_customer_can_be_cancelled_at_once(
    customer_client, session_factory, customer_user, test_service, at_once, monkeypatch
):
    """Both have written in the history before either gives the balance back."""
    orders = [(await _order(customer_client, test_service)).json()["id"] for _ in range(2)]
    async with session_factory() as session:
        await session.execute(update(Order).where(Order.id.in_(orders)).values(loyalty_balance_used=10, flash_sale_id=None))
        await session.commit()
    ready = asyncio.Barrier(2)

    async def settle_together(db, *args):
        await db.flush()
        await ready.wait()
        await settle_cancellation(db, *args)

    monkeypatch.setattr(crud, "settle_cancellation", settle_together)
    try:
        answers = await asyncio.gather(
            *(customer_client.post(f"/orders/{order}/cancel") for order in orders), return_exceptions=True
        )
        assert [getattr(answer, "status_code", answer) for answer in answers] == [200, 200]
        async with session_factory() as session:
            assert await session.scalar(select(User.loyalty_balance).where(User.id == customer_user.id)) == 120
    finally:
        async with session_factory() as session:
            await session.execute(delete(Notification).where(Notification.order_id.in_(orders)))
            await session.execute(delete(Order).where(Order.id.in_(orders)))
            await session.commit()


# ----------------------------------------------------------------------------------- the migration


def _in_migration(name: str) -> str:
    return re.search(rf'^{name} = "(.+)"$', MIGRATION.read_text(encoding="utf-8"), re.MULTILINE).group(1)


async def test_the_migration_adds_the_sale_to_the_orders_that_exist(clients, db_session, catalogue, limited):
    service, sale = await catalogue(), await limited()
    order = await _bought(clients["customer"], db_session, service)
    stored = text("SELECT flash_sale_id FROM orders WHERE id = :id").bindparams(id=order.id)
    await db_session.execute(text(_in_migration("DROP_SALE")))

    await db_session.execute(text(_in_migration("ADD_SALE")))

    assert await db_session.scalar(stored) is None
    await db_session.execute(text("UPDATE orders SET flash_sale_id = :sale WHERE id = :id"), {
        "sale": sale.id, "id": order.id,
    })
    await db_session.execute(text("DELETE FROM flash_sales WHERE id = :sale"), {"sale": sale.id})
    assert await db_session.scalar(stored) is None


def test_the_migration_comes_after_the_last_one():
    assert _in_migration("down_revision") == "054_order_roll_role"
    others = [f.read_text(encoding="utf-8") for f in MIGRATION.parent.glob("*.py") if f != MIGRATION]
    assert not any('down_revision = "054_order_roll_role"' in other for other in others)


# ------------------------------------------------------------------------------------- the limiter


async def test_the_window_and_the_favourites_share_one_limit(customer_client):
    async def from_window():
        return (await customer_client.post("/orders/", json={**CHARACTER, "service_id": str(uuid.uuid4())})).status_code

    async def from_favourite():
        return (await customer_client.post(f"/customer/favorites/{uuid.uuid4()}/reorder")).status_code

    used = [await from_window(), await from_favourite(), await from_window(), await from_favourite(), await from_window()]

    assert used == [404] * 5
    assert (await from_window(), await from_favourite()) == (429, 429)


async def test_an_advertiser_has_a_limit_of_their_own(advertiser_client, customer_client):
    """They book for many customers, but each order opens a ticket for somebody who may not know about it."""
    async def book():
        return (await advertiser_client.post("/advertiser/orders", json={
            **CHARACTER, "customer_discord_id": "100000000000000088", "service_name": "A key", "total_gold": 500,
        })).status_code

    assert [await book() for _ in range(11)] == [200] * 10 + [429]
    window = await customer_client.post("/orders/", json={**CHARACTER, "service_id": str(uuid.uuid4())})
    assert window.status_code == 404
