"""The panels send dates with a zone. The API keeps them in UTC without one, like every other time it stores."""

from __future__ import annotations

import uuid
from datetime import datetime

import pytest
from sqlalchemy import select

from app.models.audit import AuditAction, AuditLog
from app.models.marketing import Bundle, FlashSale, SeasonalEvent
from app.models.operations import BoosterShift
from tests.test_bundles import _create_test_service
from tests.test_flash_sales import _flash_sale_payload

# Eight in the evening in Madrid, the day before and the day of each change of hour.
MADRID = [
    ("2027-03-27T20:00:00+01:00", "2027-03-27T19:00:00"),
    ("2027-03-28T20:00:00+02:00", "2027-03-28T18:00:00"),
    ("2027-10-30T20:00:00+02:00", "2027-10-30T18:00:00"),
    ("2027-10-31T20:00:00+01:00", "2027-10-31T19:00:00"),
    ("2027-06-01T18:00:00.000Z", "2027-06-01T18:00:00"),  # as the browser writes it
    ("2027-06-01T18:00:00", "2027-06-01T18:00:00"),  # as the API gives it back
]
LATER = "2027-12-31T23:00:00+01:00", "2027-12-31T22:00:00"
NAMES = {"name": "Dated", "description": "With dates"}


async def _sale(admin, start, edit=None):
    dates = {"starts_at": start, "ends_at": LATER[0]}
    if edit:
        return await admin.put(f"/marketing/flash-sales/{edit}", json=dates)
    return await admin.post("/marketing/flash-sales", json=_flash_sale_payload(**dates))


async def _bundle(admin, start, edit=None):
    dates = {"starts_at": start, "ends_at": LATER[0]}
    if edit:
        return await admin.put(f"/marketing/bundles/{edit}", json=dates)
    service = await _create_test_service(admin, name="Dated run")
    return await admin.post("/marketing/bundles", json={
        **NAMES, "discount_type": "flat", "discount_value": 1, "service_items": [{"service_id": service["id"]}], **dates,
    })


async def _event(admin, start):  # nothing edits one
    return await admin.post("/marketing/events", json={
        **NAMES, "theme": "winter", "starts_at": start, "ends_at": LATER[0],
    })


async def _shift(admin, start, edit=None):
    dates = {"start_time": start, "end_time": LATER[0]}
    if edit:
        return await admin.patch(f"/operations/shifts/{edit}", json=dates)
    return await admin.post("/operations/shifts", json=dates)


@pytest.mark.parametrize("sent, kept", MADRID)
@pytest.mark.parametrize("save, model", [
    (_sale, FlashSale), (_bundle, Bundle), (_event, SeasonalEvent), (_shift, BoosterShift),
], ids=["sale", "bundle", "event", "shift"])
async def test_a_date_with_a_zone_is_kept_in_utc(admin_client, db_session, save, model, sent, kept):
    async def stored() -> list[str]:
        row = await db_session.get(model, row_id, populate_existing=True)
        times = (row.start_time, row.end_time) if model is BoosterShift else (row.starts_at, row.ends_at)
        return [time.isoformat() for time in times]

    created = await save(admin_client, sent)
    assert created.status_code == 200, created.text
    row_id = uuid.UUID(created.json().get("id") or created.json()["flash_sale"]["id"])
    assert await stored() == [kept, LATER[1]]

    if save is not _event:
        await save(admin_client, "2027-01-01T00:00:00", row_id)
        edited = await save(admin_client, sent, row_id)
        assert edited.status_code == 200, edited.text
        assert await stored() == [kept, LATER[1]]


async def test_saving_a_sale_with_its_own_dates_changes_nothing(admin_client, db_session):
    """What the form does when nobody touches the dates: it sends back what the API gave, to the second."""
    sale = (await admin_client.post("/marketing/flash-sales", json=_flash_sale_payload(
        starts_at="2027-10-31T00:30:15Z", ends_at="2027-10-31T01:30:45.500000Z",
    ))).json()["flash_sale"]

    saved = await admin_client.put(f"/marketing/flash-sales/{sale['id']}", json={
        "name": "Another name", "starts_at": sale["starts_at"], "ends_at": sale["ends_at"],
    })

    after = saved.json()["flash_sale"]
    assert [after[key] for key in ("starts_at", "ends_at")] == [sale["starts_at"], sale["ends_at"]] == [
        "2027-10-31T00:30:15", "2027-10-31T01:30:45.500000",
    ]
    details = await db_session.scalar(select(AuditLog.details).where(
        AuditLog.resource_id == sale["id"], AuditLog.action == AuditAction.FLASH_SALE_UPDATED,
    ))
    assert list(details["changes"]) == ["name"]


@pytest.mark.parametrize("change, reason", [
    ({"ends_at": "2027-05-01T10:00:00Z"}, "must end after it starts"),
    ({"ends_at": "2027-05-01T12:00:00+02:00"}, "must end after it starts"),  # the same moment, in another zone
    ({"starts_at": "2027-05-03T00:00:00Z"}, "must end after it starts"),
    ({"discount_value": 101}, "cannot exceed 100"),
    ({"discount_type": "percentage", "discount_value": 500}, "cannot exceed 100"),
    # What does not fit in its column was an internal error, which tells the admin nothing.
    ({"name": "N" * 101}, "at most 100 characters"),
    ({"discount_type": "flat", "discount_value": 3_000_000_000}, "less than or equal to 999999999"),
    ({"max_uses": 3_000_000_000}, "less than or equal to 999999999"),
    ({"homepage_priority": 3_000_000_000}, "less than or equal to 999999999"),
])
async def test_a_sale_that_makes_no_sense_is_refused(admin_client, change, reason):
    dates = {"starts_at": "2027-05-01T10:00:00Z", "ends_at": "2027-05-02T10:00:00Z"}
    created = await admin_client.post("/marketing/flash-sales", json=_flash_sale_payload(**{**dates, **change}))
    assert created.status_code == 422 and reason in created.text

    sale = (await admin_client.post("/marketing/flash-sales", json=_flash_sale_payload(**dates))).json()["flash_sale"]
    # Only what changes: the rest of the sale counts too.
    edited = await admin_client.put(f"/marketing/flash-sales/{sale['id']}", json=change)
    assert edited.status_code == 422 and reason in edited.text


@pytest.mark.parametrize("wrong", [
    {"discount_value": 500},
    {"starts_at": datetime(2027, 5, 2, 10), "ends_at": datetime(2027, 5, 1, 10)},
], ids=["500 %", "it ends before it starts"])
async def test_a_wrong_sale_from_before_these_rules_can_be_disabled(admin_client, db_session, wrong):
    """The panel sends the whole sale, also when only its status changes."""
    sale = FlashSale(**{
        "name": "Old", "discount_type": "percentage", "discount_value": 10, "applies_to": "all",
        "starts_at": datetime(2027, 5, 1, 10), "ends_at": datetime(2027, 5, 2, 10), **wrong,
    })
    db_session.add(sale)
    await db_session.commit()
    edit = f"/marketing/flash-sales/{sale.id}"
    whole = {
        "name": sale.name, "discount_type": sale.discount_type, "discount_value": sale.discount_value,
        "applies_to": sale.applies_to, "starts_at": sale.starts_at.isoformat(), "ends_at": sale.ends_at.isoformat(),
    }

    for change in ({"is_active": False}, {**whole, "is_active": False}):
        sale.is_active = True
        await db_session.commit()
        saved = await admin_client.put(edit, json=change)
        assert saved.status_code == 200, saved.text
        assert saved.json()["flash_sale"]["is_active"] is False

    still_wrong = {**whole, **({"discount_value": 400} if "discount_value" in wrong else {"ends_at": "2027-05-01T11:00:00"})}
    assert (await admin_client.put(edit, json=still_wrong)).status_code == 422


async def test_a_sale_can_change_from_gold_to_a_percentage_only_if_it_fits(admin_client):
    sale = (await admin_client.post("/marketing/flash-sales", json=_flash_sale_payload(
        discount_type="flat", discount_value=5000,
    ))).json()["flash_sale"]
    edit = f"/marketing/flash-sales/{sale['id']}"

    assert (await admin_client.put(edit, json={"discount_type": "percentage"})).status_code == 422
    assert (await admin_client.put(edit, json={"discount_type": "percentage", "discount_value": 50})).status_code == 200


async def test_zero_uses_means_without_a_limit_as_the_form_says(admin_client, client):
    """It was kept as a limit of zero: the panel called the sale active and no price had it."""
    free = (await admin_client.post("/marketing/flash-sales", json=_flash_sale_payload(max_uses=0))).json()["flash_sale"]
    edit = f"/marketing/flash-sales/{free['id']}"

    async def applies() -> bool:
        return free["id"] in [sale["id"] for sale in (await client.get("/marketing/flash-sales")).json()["flash_sales"]]

    assert free["max_uses"] is None and await applies()
    assert (await admin_client.put(edit, json={"max_uses": 5})).json()["flash_sale"]["max_uses"] == 5
    assert (await admin_client.put(edit, json={"name": "Same limit"})).json()["flash_sale"]["max_uses"] == 5
    assert (await admin_client.put(edit, json={"max_uses": 0})).json()["flash_sale"]["max_uses"] is None
    assert await applies()
