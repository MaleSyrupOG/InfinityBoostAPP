"""After a run: Booster Pays, the reviews, the figures, and what a booster reads.

Covers:
- One line for each booster and run, once all of its seats are closed: one amount, one code and one receipt. Nobody is paid half of it
- An account that was suspended says so before anybody pays it
- Whoever finished it and was left out is paid too, and the platform puts it. No admin decides it of themselves
- A run is paid once everything that it owes is, also if one of its seats went back whole
- A run is one job in every figure, with the gold of all of its seats, and it does not touch the acceptance rate nor the time to answer
- The review of a customer counts for everybody who finished it, and a dispute names its leader and is read by all of them
- A booster never reads what a customer paid, in any route
"""

from __future__ import annotations

import json

import pytest
from fastapi.routing import APIRoute
from sqlalchemy import select

from app.main import app
from app.middleware import BoundedRateLimiter
from app.models.order import Order, OrderBooster
from app.models.transaction import Transaction, TransactionType
from app.models.user import User, UserRole
from app.permissions import MANAGE_ORDERS
from app.services.analytics_service import analytics_service
from app.services.badge_service import get_booster_ob_stats, get_category_counts
from app.services.recommendation_service import _get_booster_profile
from tests.test_friend_reward import account, web  # noqa: F401  fixtures
from tests.test_payment_deadline import _now
from tests.test_raid_boosters import accepts, ask, bea, booster, cruz, done, signs_up  # noqa: F401  fixtures
from tests.test_raid_night import (  # noqa: F401  most of them are fixtures
    _orders, ana, closes, crew, its_hour, night, reports, said_of, started,
)
from tests.test_raid_prices import new_raid, raid  # noqa: F401  fixtures
from tests.test_raid_runs import form, schedule  # noqa: F401  fixtures
from tests.test_raid_seats import (  # noqa: F401  most of them are fixtures
    BOTH, _order, at, buys, confirm, eva, leo, mia, reserved, seat_of, sent,
)
from tests.test_rates_and_rewards import saved  # noqa: F401  the tiers of a new database
from tests.test_team_invitations import pushes  # noqa: F401  a fixture
from tests.test_who_hears import emails, heard, told  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")
EARNS = 370_500  # each booster of the night, with six of eight bosses and without the item, when two of them finish it


@pytest.fixture
def closed(started, reports, closes):  # noqa: F811
    """The night is over: 900,000 and 300,000 stay, and Ana and Bea finished it."""
    async def do() -> None:
        await started()
        await reports(killed=6, item="not_given", gone=("Cruz",))
        assert (await closes()).status_code == 200
    return do


async def _line(admin_client, who: User) -> dict | None:
    queue = (await admin_client.get("/booster-payments/queue")).json()["queue"]
    return next((one for one in queue if one["booster_id"] == str(who.id)), None)


# ----------------------------------------------------------------------------------------- Booster Pays


async def test_a_run_is_one_line_one_code_and_one_receipt(closed, night, bea, admin_client, web, told, db_session):  # noqa: F811
    await closed()
    first, second = await _orders(db_session, night)

    line = await _line(admin_client, bea)

    assert (line["total_unpaid_gold"], line["order_count"], line["problem"]) == (EARNS, 1, None)
    assert [(one["order_number"], one["payout_amount"], set(one["order_ids"])) for one in line["unpaid_orders"]] == [
        (f"{night['name']} (2 seats)", EARNS, {str(first.id), str(second.id)})]
    opened = await admin_client.post("/booster-payments/initiate", json={
        "booster_id": str(bea.id), "amount": EARNS, "order_ids": line["unpaid_orders"][0]["order_ids"],
    })
    assert opened.status_code == 200, opened.text
    active = (await admin_client.get("/booster-payments/queue")).json()["active_payments"]
    assert [one["order_numbers"] for one in active] == [[f"{night['name']} (2 seats)"]]
    told.clear()
    assert (await admin_client.post(f"/booster-payments/{opened.json()['id']}/mark-sent")).status_code == 200
    said = told.of("payment-initiated")[0]
    assert (said["order_numbers"], said["team_orders"]) == ([f"{night['name']} (2 seats)"], [])  # no ticket of a team hears it
    got = await web(bea, "POST", "/booster-payments/confirm", json={"payment_code": opened.json()["payment_code"]})
    assert got.status_code == 200, got.text
    paid = await db_session.scalars(select(OrderBooster.payment_status).where(OrderBooster.booster_id == bea.id))
    assert {one.value for one in paid} == {"paid"} and await _line(admin_client, bea) is None
    ledger = await db_session.scalars(select(Transaction.gold_amount).where(
        Transaction.order_id.in_([first.id, second.id]), Transaction.type == TransactionType.PAYOUT))
    assert sorted(ledger) == [92_625, 277_875]


async def test_nobody_is_paid_half_of_a_run(closed, night, bea, admin_client, db_session):  # noqa: F811
    await closed()
    first, second = await _orders(db_session, night)

    refused = await admin_client.post("/booster-payments/initiate", json={
        "booster_id": str(bea.id), "amount": 277_875, "order_ids": [str(first.id)]})

    assert (refused.status_code, refused.json()["detail"]) == (409, f"{night['name']} is paid at once, with all of its seats: {EARNS:,}g")
    # And with a seat that is not closed yet there is nothing to pay
    second.status = "IN_PROGRESS"
    await db_session.commit()
    assert await _line(admin_client, bea) is None
    ids = [str(first.id), str(second.id)]
    assert (await admin_client.post("/booster-payments/initiate", json={"booster_id": str(bea.id), "amount": EARNS, "order_ids": ids})).status_code == 409


async def test_a_suspended_account_is_said_before_it_is_paid(started, night, reports, closes, bea, admin_user, done, admin_client, db_session):  # noqa: F811
    await started()
    await reports()
    bea.is_banned = True
    await db_session.commit()

    boosters = (await done("web", admin_user, "GET", night, "crew"))["closing"]["boosters"]
    assert {one["name"]: one["problem"] for one in boosters} == {"Ana": None, "Bea": "Their account is suspended", "Cruz": None}
    await closes()

    assert (await _line(admin_client, bea))["problem"] == "Their account is suspended"


@pytest.mark.parametrize("finished", [("Cruz",), ("Bea", "Cruz")], ids=["with another", "the leader alone"])
async def test_who_was_left_out_is_paid_too_by_the_platform(finished, started, night, reports, closes, ana, cruz, admin_client, booster_client, heard, told, db_session):  # noqa: F811
    """Everybody else earns the same, and it is one more line of Booster Pays."""
    await started()
    await reports(gone=finished)
    path = f"/admin/raids/{night['number']}/boosters/{cruz.id}/pay"
    assert (await admin_client.post(path)).status_code == 409  # it is not closed
    await closes()
    before = await _line(admin_client, ana)
    told.clear()

    assert (await booster_client.post(path)).status_code == 403
    page = await admin_client.post(path)

    assert page.status_code == 200, page.text
    assert {row["name"]: row["status"] for row in page.json()["table"]}["Cruz"] == "finished"
    # 65% of 1,800,000, less 5% of it, for two. Or all of it if only the leader finished it
    share = 555_750 if len(finished) == 1 else 1_111_500
    assert (await _line(admin_client, cruz))["total_unpaid_gold"] == share
    assert await _line(admin_client, ana) == before
    assert "You Finished" in (await heard(cruz))["bell"][-1]
    assert [body["message"] for _, body in told if body.get("title") == "Payouts to Send"] == [f"{night['name']} is completed. To pay: Cruz {share:,}g."]
    assert (await db_session.get(User, cruz.id, populate_existing=True)).total_completed == 1
    assert {order.required_boosters for order in await _orders(db_session, night)} == {4 - len(finished)}
    assert (await admin_client.post(path)).json()["detail"] == f"Cruz is paid for {night['name']} already"


async def test_an_admin_does_not_decide_that_they_are_paid_too(started, night, reports, closes, cruz, web, admin_client, db_session):  # noqa: F811
    cruz.role, cruz.roles, cruz.admin_permissions = UserRole.ADMIN, ["customer", "booster", "admin"], [MANAGE_ORDERS]
    await db_session.commit()
    await started()
    await reports(gone=("Cruz",))
    await closes()
    path = f"/admin/raids/{night['number']}/boosters/{cruz.id}/pay"

    refused = await web(cruz, "POST", path)

    assert (refused.status_code, refused.json()["detail"]) == (403, f"You were in {night['name']}, so another admin says that you finished it")
    assert await _line(admin_client, cruz) is None
    assert (await admin_client.post(path)).status_code == 200


@pytest.mark.parametrize("whole", [0, 1], ids=["the first seat", "the other one"])
async def test_a_run_with_a_seat_that_went_back_whole_is_paid(whole, started, night, reports, closes, bea, admin_client, web, db_session):  # noqa: F811
    """Its boosters earn nothing of that seat, so nobody confirms anything of it."""
    await started()
    await reports()
    orders = await _orders(db_session, night)
    assert (await closes(returns={str(orders[whole].id): orders[whole].total_gold})).status_code == 200
    line = await _line(admin_client, bea)

    async def how_it_is() -> tuple:
        row, = [one for one in (await admin_client.get("/admin/booster-earnings")).json()["orders"] if one["booster_id"] == str(bea.id)]
        entry, = (await web(bea, "GET", "/orders/my-earnings")).json()["recent_entries"]
        return row["payment_status"], row["payout_status"], entry["status"]

    assert await how_it_is() == ("unpaid", None, "pending")
    opened = (await admin_client.post("/booster-payments/initiate", json={
        "booster_id": str(bea.id), "amount": line["total_unpaid_gold"], "order_ids": line["unpaid_orders"][0]["order_ids"]})).json()
    assert await how_it_is() == ("unpaid", "pending", "pending")
    assert (await admin_client.post(f"/booster-payments/{opened['id']}/mark-sent")).status_code == 200
    got = await web(bea, "POST", "/booster-payments/confirm", json={"payment_code": opened["payment_code"]})
    assert got.status_code == 200, got.text

    assert await how_it_is() == ("paid", None, "confirmed")


async def test_a_run_where_everything_went_back_has_nothing_to_wait_for(started, night, reports, closes, bea, admin_client, web, db_session):  # noqa: F811
    await started()
    await reports()
    await closes(returns={str(order.id): order.total_gold for order in await _orders(db_session, night)})

    row, = [one for one in (await admin_client.get("/admin/booster-earnings")).json()["orders"] if one["booster_id"] == str(bea.id)]
    entry, = (await web(bea, "GET", "/orders/my-earnings")).json()["recent_entries"]

    assert (row["payment_status"], entry["status"], entry["gold_amount"]) == ("paid", "confirmed", 0)


async def test_a_seat_is_not_exported_alone(closed, night, bea, bot_client, admin_user, db_session):  # noqa: F811
    await closed()
    first = (await _orders(db_session, night))[0]

    seen = (await bot_client.get("/booster-payments/bot/to-send", params={
        "orders": [first.order_number], "admin_discord_id": admin_user.discord_id})).json()

    assert (seen["to_open"], seen["left_out"][0]["reason"]) == ([], f"it is a seat of {night['name']}: Booster Pays pays the whole run at once")


# --------------------------------------------------------------------------------------- reviews and disputes


async def test_a_review_counts_for_everybody_who_finished(closed, night, ana, bea, cruz, eva, leo, web, client, told, db_session):  # noqa: F811
    await closed()
    first, second = await _orders(db_session, night)

    for who, order, rating in ((eva, first, 5), (leo, second, 2)):
        answer = await web(who, "POST", "/customer/reviews", json={"order_id": str(order.id), "rating": rating})
        assert answer.status_code == 200, answer.text

    for who, average in ((ana, 3.5), (bea, 3.5), (cruz, None)):
        await db_session.refresh(who)
        assert who.average_rating == average
    assert {body["booster_discord_id"] for body in told.of("new-review")} == {ana.discord_id, bea.discord_id}
    assert {(body["order_number"], body["team"]) for body in told.of("new-review")} == {(night["name"], False)}  # nobody is a team here
    shown = (await client.get(f"/customer/boosters/{bea.id}/reviews")).json()
    assert (shown["total"], {one["team_size"] for one in shown["reviews"]}) == (2, {1})


async def test_who_finished_it_alone_has_its_review(started, night, reports, closes, ana, eva, web, db_session):  # noqa: F811
    await started()
    await reports(gone=("Bea", "Cruz"))
    await closes()
    first = (await _orders(db_session, night))[0]

    assert (await web(eva, "POST", "/customer/reviews", json={"order_id": str(first.id), "rating": 4})).status_code == 200

    await db_session.refresh(ana)
    assert ana.average_rating == 4


async def test_a_dispute_after_it_names_the_leader_and_the_others_read_it(closed, night, ana, bea, cruz, eva, web, told, db_session):  # noqa: F811
    await closed()
    first = (await _orders(db_session, night))[0]
    told.clear()

    made = await web(eva, "POST", "/operations/disputes", json={
        "order_id": str(first.id), "category": "service_quality", "subject": "Two bosses", "description": "Two bosses were left alive"})

    path = f"/operations/disputes/{made.json()['id']}"
    assert (await web(eva, "GET", path)).json()["booster"]["name"] == "Ana"
    assert set(told.of("dispute-created")[0]["booster_discord_ids"]) == {ana.discord_id, bea.discord_id}
    assert [(await web(who, "GET", path)).status_code for who in (ana, bea, cruz)] == [200, 200, 403]


# ----------------------------------------------------------------------------------------------- figures


async def test_a_run_is_one_job(closed, night, bea, web, bot_client, admin_client, db_session):  # noqa: F811
    before = (await web(bea, "GET", "/orders/my-performance")).json()
    assert (before["total_completions"], before["acceptance_rate"], before["avg_response_time_minutes"]) == (0, None, None)
    await closed()

    now = (await web(bea, "GET", "/orders/my-performance")).json()

    assert (now["total_completions"], now["acceptance_rate"], now["avg_response_time_minutes"]) == (1, None, None)
    assert [(one["order_number"], one["run_number"], one["rating"]) for one in now["recent_completions"]] == [(night["name"], night["number"], None)]
    earnings = (await web(bea, "GET", "/orders/my-earnings")).json()
    assert earnings["pending_earnings"] == EARNS
    assert [(one["order_number"], one["run_number"], one["gold_amount"], one["status"]) for one in earnings["recent_entries"]] == [
        (night["name"], night["number"], EARNS, "pending")]
    trends = (await web(bea, "GET", "/orders/my-performance/trends")).json()
    assert [(one["completions"], one["earnings"]) for one in trends["data"]] == [(1, EARNS)]
    assert await get_category_counts(db_session, bea.id) == {"RAID": 1}
    assert await get_booster_ob_stats(db_session, bea.id) == {"acceptance_rate": None, "avg_response_minutes": None}
    assert (await _get_booster_profile(db_session, bea.id))[:2] == ({"RAID": 1}, 1)
    top = next(one for one in await analytics_service.get_top_boosters(db_session, 50) if one["discord_id"] == bea.discord_id)
    assert (top["orders"], top["gold"]) == (1, EARNS)
    seen = (await bot_client.get(f"/bot/boosters/{bea.discord_id}")).json()
    assert (seen["completed_orders"], seen["total_completed"], seen["in_progress_orders"]) == (1, 1, 0)
    admin = (await admin_client.get(f"/analytics/booster-performance/{bea.id}/trends")).json()
    assert [(one["completions"], one["earnings"]) for one in admin["data"]] == [(1, EARNS)]
    pays = (await admin_client.get("/admin/booster-earnings")).json()
    assert [(one["order_number"], one["booster_earnings"], one["unpaid"]) for one in pays["orders"] if one["booster_id"] == str(bea.id)] == [
        (f"{night['name']} (2 seats)", EARNS, EARNS)]
    assert next(one["order_count"] for one in pays["booster_totals"] if one["booster_id"] == str(bea.id)) == 1


# --------------------------------------------------------------------------------- what a booster reads


async def test_a_booster_never_reads_what_a_customer_paid(crew, reserved, eva, leo, account, ana, bea, done, ask, admin_user, web, bot_client, client, db_session):  # noqa: F811
    """Each amount is of nobody else, so that it is found wherever it is. Every route that is read with a GET is asked, by who led it and
    by who played it, before it is closed and after."""
    run = await crew()
    rich = await account("Rich", loyalty_balance=123_457)
    orders = [await reserved(rich, run, "Shared loot", use_loyalty_balance=True), await reserved(leo, run, "VIP", "Voidheart")]
    paid = {str(gold) for order in orders for gold in (order.total_gold, order.booster_pay_base, order.balance_used) if gold}
    paid -= {"400000"}  # it is the price of a shared seat, which everybody reads before they buy it
    await its_hour(db_session, run)
    dispute = None

    async def looks() -> None:
        BoundedRateLimiter.get_instance().requests.clear()
        ids = {"order_id": orders[1].id, "order_number": orders[1].order_number, "number": run["number"], "dispute_id": dispute,
               "discord_id": None, "booster_id": bea.id}
        for route in app.routes:
            if not isinstance(route, APIRoute) or "GET" not in route.methods or "stream" in route.path or route.path.startswith(("/admin", "/seo", "/auth")):
                continue
            for who in (ana, bea):
                path = route.path
                for name, value in {**ids, "discord_id": who.discord_id}.items():
                    path = path.replace(f"{{{name}}}", str(value))
                if "{" in path:
                    continue
                if route.path.startswith("/bot/") or "/bot/" in route.path:
                    if "raids" not in route.path and "boosters/{discord_id}" not in route.path:
                        continue  # the others are of the bot, which shows them to nobody
                    answer = await bot_client.get(path, params={"discord_id": who.discord_id})
                else:
                    answer = await web(who, "GET", path)
                if answer.status_code == 200:
                    found = [gold for gold in paid if gold in answer.text or f"{int(gold):,}" in answer.text]
                    assert found == [], (route.path, who.discord_username, found, answer.text[:2000])

    await looks()
    page = await done("web", ana, "POST", run, "start", json={})
    await looks()
    page = await done("web", ana, "PUT", run, "report", json=said_of(page))
    await looks()
    assert (await ask("web", admin_user, "POST", run, "close", json={"version": page["version"], "returns": []})).status_code == 200
    made = await web(leo, "POST", "/operations/disputes", json={
        "order_id": str(orders[1].id), "category": "service_quality", "subject": "Two bosses", "description": "Two bosses were left alive"})
    dispute = made.json()["id"]
    await looks()
    # Everything goes back, and that is what they paid
    solved = await web(admin_user, "POST", f"/operations/disputes/{dispute}/resolve", json={
        "resolution_type": "full_refund", "resolution_notes": "They did not get anything of it"})
    assert solved.status_code == 200, solved.text
    await looks()
    for order in orders:  # nor do they open the order of a seat
        for who in (ana, bea):
            for path in (f"/orders/{order.id}", f"/orders/lookup/{order.order_number}", f"/transactions/order/{order.order_number}", f"/orders/{order.id}/assembly"):
                assert (await web(who, "GET", path)).status_code in (403, 404), path
            assert (await web(who, "GET", "/orders/", params={"booster_orders": True})).json()["total"] == 0
