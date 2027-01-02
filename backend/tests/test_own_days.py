"""The days of a filter are the ones of whoever looks: the page sends when each one begins and ends, and the API compares with that.

Covers:
- The trends of a booster, the orders of a customer, the payouts of a booster and the audit log, all with the same rule
- A caller that sends only a date has the whole day of UTC, as always
- The weeks and the months of the trends are theirs too
- A date at the edge of the calendar is a refusal of the form, whatever its zone is
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

import pytest

from app.models.audit import AuditAction, AuditLog
from app.models.booster_payment import BoosterPayment, PaymentStatus
from tests.test_flash_sales import _flash_sale_payload
from tests.test_performance_trends import _create_completed_order, _make_booster
from tests.test_roll_expiry import _new_order
from tests.test_team_invitations import _ok, as_user  # noqa: F401  a fixture

pytestmark = pytest.mark.asyncio(loop_scope="session")

# The 10th of December, for each of them: when it begins and when the next day does, as the browser writes it
MADRID = ("2026-12-09T23:00:00.000Z", "2026-12-10T23:00:00.000Z")
LOS_ANGELES = ("2026-12-10T08:00:00.000Z", "2026-12-11T08:00:00.000Z")
LONDON = ("2026-12-10T00:00:00.000Z", "2026-12-11T00:00:00.000Z")  # a moment too, and not a whole day more
UTC = ("2026-12-10", "2026-12-10")
# When something happened, and in which of those days it is
MOMENTS = {
    "half past midnight in Madrid": datetime(2026, 12, 9, 23, 30), "the last minute of UTC": datetime(2026, 12, 10, 23, 59, 59, 999999),
    "an evening in Los Angeles": datetime(2026, 12, 11, 3), "two days before": datetime(2026, 12, 8, 12),
}
INSIDE = [
    (UTC, {"the last minute of UTC"}), (LONDON, {"the last minute of UTC"}), (MADRID, {"half past midnight in Madrid"}),
    (LOS_ANGELES, {"the last minute of UTC", "an evening in Los Angeles"}),
]
WHOSE = pytest.mark.parametrize("day, inside", INSIDE, ids=["only a date", "London", "Madrid", "Los Angeles"])


@pytest.fixture
async def orders(db_session, customer_user, test_service):
    """An order of each moment. Tells which ones an answer has."""
    made = {}
    for name, moment in MOMENTS.items():
        order = _new_order(customer_user.id, test_service.id, ends_in_seconds=None)
        order.created_at = moment
        made[order.order_number] = name
        db_session.add(order)
    await db_session.commit()
    return lambda answer: {made[one["order_number"]] for one in answer["orders"] if one["order_number"] in made}


@WHOSE
async def test_the_orders_of_a_customer(day, inside, orders, customer_client):
    asked = {"my_orders": True, "date_from": day[0], "date_to": day[1]}

    answer = await _ok(customer_client.get("/orders/", params=asked))

    assert orders(answer) == inside and answer["total"] == len(inside)


@WHOSE
async def test_the_payouts_of_a_booster(day, inside, booster_client, booster_user, admin_user, db_session):
    for number, moment in enumerate(MOMENTS.values()):
        db_session.add(BoosterPayment(
            booster_id=booster_user.id, admin_id=admin_user.id, amount=1000 + number, status=PaymentStatus.CONFIRMED,
            payment_code=f"PAY-{uuid.uuid4().hex[:8].upper()}", created_at=moment,
        ))
    await db_session.commit()

    answer = await _ok(booster_client.get("/booster-payments/my-history", params={"from_date": day[0], "to_date": day[1]}))

    assert {[*MOMENTS][one["amount"] - 1000] for one in answer["payments"]} == inside


@WHOSE
async def test_the_audit_log(day, inside, admin_client, db_session):
    """The last day of the filter was left out: it was compared with its first moment."""
    for name, moment in MOMENTS.items():
        db_session.add(AuditLog(action=AuditAction.BULK_IMPORT, resource_type="own days", resource_name=name, created_at=moment))
    await db_session.commit()

    answer = await _ok(admin_client.get(
        "/admin/audit-logs", params={"resource_type": "own days", "start_date": day[0], "end_date": day[1]},
    ))

    assert {one["resource_name"] for one in answer["logs"]} == inside and answer["total"] == len(inside)


@pytest.fixture
async def busy(db_session, customer_user, test_service):
    """A booster who completed an order at each moment."""
    booster = await _make_booster(db_session)
    for moment in MOMENTS.values():
        await _create_completed_order(
            db_session, customer_user.id, booster.id, test_service.id, completed_at=moment, invited_at=moment - timedelta(minutes=5),
            accepted_at=moment - timedelta(minutes=2),
        )
    await db_session.commit()
    return booster


@pytest.fixture(params=["theirs", "for the admins"])
def trends(request, busy, as_user, admin_client):  # noqa: F811
    """The two routes: the page of the booster, and the panel of the admins."""
    async def read(**asked) -> dict:
        if request.param == "theirs":
            return await _ok(as_user(busy).get("/orders/my-performance/trends", params=asked))
        return await _ok(admin_client.get(f"/analytics/booster-performance/{busy.id}/trends", params=asked))
    return read


@WHOSE
async def test_the_trends_of_a_booster(day, inside, trends):
    answer = await trends(start_date=day[0], end_date=day[1])

    assert sum(point["completions"] for point in answer["data"]) == len(inside)


@pytest.mark.parametrize("zone, start, end, months", [
    ("Europe/Madrid", "2026-12-31T23:00:00.000Z", "2027-01-31T23:00:00.000Z", {"2027-01-01": 1}),
    (None, "2027-01-01", "2027-01-31", {}), (None, "2026-12-01", "2026-12-31", {"2026-12-01": 1}),
    # A name that the browsers still use, and one that nobody knows
    ("Asia/Calcutta", "2026-12-31T18:30:00.000Z", "2027-01-31T18:30:00.000Z", {"2027-01-01": 1}),
    ("Mars/Olympus", "2026-12-31T23:00:00.000Z", "2027-01-31T23:00:00.000Z", {"2026-12-01": 1}),
], ids=["Madrid", "only dates", "only dates, the month before", "an old name", "a wrong name"])
@pytest.mark.parametrize("side", ["theirs", "for the admins"])
async def test_the_months_of_the_trends_are_theirs(
    side, zone, start, end, months, db_session, customer_user, test_service, as_user, admin_client,  # noqa: F811
):
    """Half past midnight of the 1st of January in Madrid. A point of December would be out of the days that they asked for."""
    booster = await _make_booster(db_session)
    at = datetime(2026, 12, 31, 23, 30)
    await _create_completed_order(
        db_session, customer_user.id, booster.id, test_service.id, completed_at=at, invited_at=at - timedelta(minutes=5), accepted_at=at,
    )
    await db_session.commit()
    who, path = (as_user(booster), "/orders/my-performance/trends") if side == "theirs" else (
        admin_client, f"/analytics/booster-performance/{booster.id}/trends")

    answer = await _ok(who.get(path, params={
        "start_date": start, "end_date": end, "granularity": "month", **({"time_zone": zone} if zone else {}),
    }))

    assert {point["period"]: point["completions"] for point in answer["data"]} == months
    if zone != "Mars/Olympus":
        assert (answer["start_date"], answer["end_date"]) == (("2027-01-01", "2027-01-31") if start > "2026-12-30" else (start, end))


async def test_the_trends_without_days_are_of_the_last_twelve_weeks(trends):
    answer = await trends()

    first, last = [datetime.fromisoformat(answer[name]) for name in ("start_date", "end_date")]
    assert last - first == timedelta(weeks=12)


@pytest.mark.parametrize("start, end", [("0002-12-10", "2026-12-10"), (None, "0001-01-02")], ids=["from the year 2", "until the year 1"])
async def test_a_year_that_is_being_written_is_no_error(start, end, trends):
    """With the keyboard it is 2, 20 and 202 before it is 2026, and the page asks for each of them."""
    answer = await trends(**({"start_date": start} if start else {}), end_date=end)

    assert sum(point["completions"] for point in answer["data"]) == (3 if start else 0)


@pytest.mark.parametrize("wrong", ["0001-01-01T00:00:00+14:00", "9999-12-31T23:00:00-05:00", "9999-12-31", "yesterday"])
async def test_a_day_out_of_the_calendar_is_refused(wrong, admin_client, customer_client, booster_client):
    """It was an internal error."""
    answers = [
        await customer_client.get("/orders/", params={"my_orders": True, "date_to": wrong}),
        await booster_client.get("/booster-payments/my-history", params={"to_date": wrong}),
        await booster_client.get("/orders/my-performance/trends", params={"end_date": wrong}),
        await admin_client.get("/admin/audit-logs", params={"end_date": wrong}),
    ]

    assert [answer.status_code for answer in answers] == [422] * 4


@pytest.mark.parametrize("asked", [
    {"end_date": "0001-01-01T00:00:00"}, {"end_date": "0001-01-01T14:00:00+14:00"},
    {"start_date": "0001-01-01T03:00:00", "time_zone": "America/New_York"},
    {"start_date": "2026-12-10", "end_date": "9999-12-31T23:00:00", "time_zone": "Pacific/Kiritimati"},
], ids=["no day before it", "no day before it, with a zone", "a day before the first one", "a day after the last one"])
async def test_a_day_that_the_trends_cannot_say_is_refused(asked, busy, booster_client, admin_client):
    """The type of the date takes it, and it is out of the calendar for whoever looks."""
    answers = [
        await booster_client.get("/orders/my-performance/trends", params=asked),
        await admin_client.get(f"/analytics/booster-performance/{busy.id}/trends", params=asked),
    ]

    assert [(answer.status_code, answer.json()["detail"]) for answer in answers] == [(422, "This date is out of the calendar")] * 2


@pytest.mark.parametrize("start, end", [("9999-12-30", "2026-12-10"), ("0001-01-01", "0001-01-01T10:00:00")], ids=["backwards", "some hours"])
async def test_days_at_the_edge_of_the_calendar_have_nothing_before(start, end, trends):
    """The figures are compared with the days before, and there can be none."""
    answer = await trends(start_date=start, end_date=end)

    assert answer["data"] == []


@pytest.mark.parametrize("wrong", ["0001-01-01T00:00:00+14:00", "9999-12-31T23:00:00-05:00"])
async def test_a_date_of_a_form_out_of_the_calendar_is_refused(wrong, admin_client):
    """With its zone it is a day that no calendar has. `UtcDateTime` is the type of every date that is saved."""
    refused = await admin_client.post("/marketing/flash-sales", json=_flash_sale_payload(starts_at=wrong, ends_at="2027-01-01T00:00:00Z"))

    assert refused.status_code == 422 and "calendar" in refused.text
