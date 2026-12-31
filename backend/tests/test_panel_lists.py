"""What the admins see first: each number of Command Center, and the list that it opens.

Covers:
- Who waits for their gold: the people of the daily reminder, in Command Center, in the menu and in the page of each payout
- The orders that are late or about to be, with the filter of All Orders, and the disputes that nobody has settled
- The lists with pages: what is looked for, the order and the total are of all of them, and no page repeats a row nor skips one
- The average of the reviews counts all of them, and a list that is cut says how many there are
- The figures of the last 7 days, compared with the 7 days before and with the same thing, and the day of whoever looks
- The applications of the boosters and of the advertisers, for Discord
"""

from __future__ import annotations

import uuid
from datetime import datetime, time, timedelta

import pytest
from sqlalchemy import select

from app.models.advertiser_application import AdvertiserApplication
from app.models.advertiser_payment import AdvertiserPayment, AdvertiserPaymentStatus
from app.models.audit import AuditLog
from app.models.booster_application import BoosterApplication, BoosterApplicationStatus
from app.models.booster_payment import BoosterPayment, PaymentStatus
from app.models.customer import Referral, Review
from app.models.marketing import (
    AdvertiserTier, Affiliate, AffiliateEarning, AffiliateReferral, Bundle, CustomerMilestoneAchievement,
)
from app.models.operations import Dispute, DisputeCategory, DisputeStatus, SLABreach, SLABreachStatus
from app.models.order import Order, OrderStatus
from app.models.raid import RaidRun
from app.models.transaction import Transaction, TransactionType
from app.models.user import User, UserRole
from app.permissions import ALL_PERMISSIONS, MANAGE_ORDERS, MANAGE_PAYMENTS
from app.services import order_service, owed_gold
from app.services.order_service import get_order_stats
from tests.test_booster_payments import _create_completed_order_with_booster
from tests.test_advertiser_collects import account  # noqa: F401  fixtures, this one, the last one and the next
from tests.test_friend_reward import web  # noqa: F401
from tests.test_payment_deadline import _new_order, _now
from tests.test_sla import _ensure_single_global_sla_config
from tests.test_team_invitations import person  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="session")

LONG = "Ángela-Sofía de los Ríos y Peñaranda III"


async def _ok(answer) -> dict | list:
    answer = await answer
    assert answer.status_code == 200, answer.text
    return answer.json()


async def _pages(client, path: str, rows: str, size: int = 2, **asked) -> tuple[list[dict], set[int]]:
    """All the pages of a list, one after another, and the totals that they said."""
    found, totals = [], set()
    for page in range(1, 50):
        where = {"limit": size, "offset": (page - 1) * size} if "audit" in path else {"page": page, "page_size": size}
        answer = await _ok(client.get(path, params={**asked, **where}))
        totals.add(answer["total"])
        if not answer[rows]:
            return found, totals
        found += answer[rows]
    raise AssertionError("It never ends")


@pytest.fixture
def add(db_session):
    async def save(*rows):
        db_session.add_all(rows)
        await db_session.commit()
        return rows if len(rows) > 1 else rows[0]
    return save


# --------------------------------------------------------------------------------------------- who waits for gold


@pytest.fixture
async def owed(db_session, account, customer_user, test_service, admin_user, add):  # noqa: F811
    """Ana waits, Bea too but her payout is only prepared, and Cid has the gold and has to say so. Bruno waits as the advertiser of an
    order, Dora has only had her payout prepared, and Eva was sent hers."""
    ana, bea, cid = [await account(name) for name in ("Ana", "Bea", "Cid")]
    for who, gold in ((ana, 10_000), (ana, 5_000), (bea, 20_000), (cid, 40_000)):
        order, _ = await _create_completed_order_with_booster(db_session, customer_user.id, who.id, test_service.id, payout_amount=gold)
        order.completed_at = order.completed_at - timedelta(minutes=10)
        if who is not ana:
            await add(BoosterPayment(
                booster_id=who.id, admin_id=admin_user.id, amount=gold, order_ids=f'["{order.id}"]', expires_at=_now() + timedelta(hours=1),
                **({"status": PaymentStatus.AWAITING_CONFIRMATION, "sent_at": _now()} if who is cid else {"status": PaymentStatus.PENDING}),
            ))
    advertisers = {}
    for name in ("Bruno", "Dora", "Eva"):
        who = advertisers[name] = await account(name, "advertiser", role=UserRole.ADVERTISER, advertiser_tier=AdvertiserTier.SILVER)
        order = await add(_new_order(
            customer_user.id, test_service.id, status=OrderStatus.COMPLETED, gold_paid=100_000, advertiser_id=who.id,
            advertiser_commission_rate_bp=2000, completed_at=_now() - timedelta(minutes=5),
        ))
        if name != "Bruno":
            await add(AdvertiserPayment(
                advertiser_id=who.id, admin_id=admin_user.id, amount=20_000, order_ids=f'["{order.id}"]', expires_at=_now() + timedelta(hours=1),
                **({"status": AdvertiserPaymentStatus.AWAITING_CONFIRMATION.value, "sent_at": _now()} if name == "Eva"
                   else {"status": AdvertiserPaymentStatus.PENDING.value}),
            ))
    # Eva brought another one since then: that one waits
    await add(_new_order(
        customer_user.id, test_service.id, status=OrderStatus.COMPLETED, gold_paid=10_000, advertiser_id=advertisers["Eva"].id,
        advertiser_commission_rate_bp=2000, completed_at=_now() - timedelta(minutes=1), order_number="WOW-EVA2",
    ))
    return {"Ana": ana, "Bea": bea, "Cid": cid, **advertisers}


def _mine(owed: dict, people: list[dict]) -> list[tuple[str, int]]:
    """Only the ones of this test."""
    ids = {str(who.id) for who in owed.values()}
    return [(one["name"], one["gold"]) for one in people if one["id"] in ids]


async def test_who_waits_is_who_the_reminder_names(owed, admin_client, db_session):
    said = await _ok(admin_client.get("/admin/owed"))

    assert sorted(_mine(owed, said["boosters"]["waiting"])) == [("Ana", 15_000), ("Bea", 20_000)]
    assert sorted(_mine(owed, said["advertisers"]["waiting"])) == [("Bruno", 20_000), ("Dora", 20_000), ("Eva", 2_000)]
    # Whoever has waited most goes first
    for kind in ("boosters", "advertisers"):
        times = [one["since"] for one in said[kind]["waiting"]]
        assert times == sorted(times)

    # The reminder says the same people, a day later
    tomorrow = _now() + timedelta(days=1)
    for kind, find in (("boosters", owed_gold._boosters), ("advertisers", owed_gold._advertisers)):
        reminded = [(one.name.removesuffix(" (advertiser)"), one.gold) for one in await find(db_session, tomorrow)]
        assert sorted(reminded) == sorted((one["name"], one["gold"]) for one in said[kind]["waiting"])


async def test_the_payouts_that_were_started_are_a_line_of_it(owed, admin_client):
    said = await _ok(admin_client.get("/admin/owed"))
    page = await _ok(admin_client.get("/booster-payments/queue"))

    started = said["boosters"]["started"]
    assert started == {
        "payouts": len(page["active_payments"]), "gold": sum(one["amount"] for one in page["active_payments"]),
        "to_send": len([one for one in page["active_payments"] if not one["sent_at"]]),
    }
    assert {one["booster_name"]: one["amount"] for one in page["active_payments"]} == {"Bea": 20_000, "Cid": 40_000}
    assert said["advertisers"]["started"] == {"payouts": 2, "gold": 40_000, "to_send": 1}


async def test_the_page_of_each_payout_has_the_same_people_as_the_card(owed, admin_client):
    """The page of the advertisers counted who had been sent their gold until they said so: it could not have as many as the card."""
    said = await _ok(admin_client.get("/admin/owed"))
    queue = await _ok(admin_client.get("/booster-payments/queue"))
    earnings = await _ok(admin_client.get("/admin/advertiser-earnings"))

    in_the_page = {one["booster_id"] for one in queue["queue"]} | {one["booster_id"] for one in queue["active_payments"] if not one["sent_at"]}
    assert in_the_page == {one["id"] for one in said["boosters"]["waiting"]}

    waiting = {one["id"]: one["waiting"] for one in earnings["advertisers"] if one["waiting"]}
    assert waiting == {one["id"]: one["gold"] for one in said["advertisers"]["waiting"]}


async def test_what_was_sent_is_not_asked_for_again(owed, admin_client):
    """Eva was offered all that she had not confirmed, with the order of the payout that was on its way, and the API refused it."""
    eva, = [one for one in (await _ok(admin_client.get("/admin/advertiser-earnings")))["advertisers"] if one["discord_username"] == "Eva"]

    assert (eva["unpaid"], eva["waiting"], len(eva["waiting_order_ids"])) == (22_000, 2_000, 1)
    started = await _ok(admin_client.post("/advertiser-payments/initiate", json={
        "advertiser_id": eva["id"], "amount": eva["waiting"], "order_ids": eva["waiting_order_ids"],
    }))
    assert started["amount"] == 2_000


@pytest.mark.parametrize("state", ["awaiting_confirmation", "expired"])
async def test_what_was_sent_is_open_until_they_say_so_also_if_its_code_ran_out(state, account, customer_user, test_service, admin_user, admin_client, db_session, add):  # noqa: F811
    """The one of an advertiser was in no number: not among the ones who wait, since it was sent, and not among the open ones either."""
    before = await _ok(admin_client.get("/admin/owed"))
    ran_out, done = {"sent_at": _now() - timedelta(days=2), "expires_at": _now() - timedelta(days=1)}, {"admin_id": admin_user.id, "amount": 20_000}
    ana = await account("Ana")
    of_ana, _ = await _create_completed_order_with_booster(db_session, customer_user.id, ana.id, test_service.id, payout_amount=20_000)
    eva = await account("Eva", "advertiser", role=UserRole.ADVERTISER, advertiser_tier=AdvertiserTier.SILVER)
    of_eva, drafted = [await add(_new_order(
        customer_user.id, test_service.id, status=OrderStatus.COMPLETED, gold_paid=100_000, advertiser_id=eva.id, advertiser_commission_rate_bp=2000,
        completed_at=_now() - timedelta(days=3),
    )) for _ in range(2)]
    await add(
        BoosterPayment(booster_id=ana.id, order_ids=f'["{of_ana.id}"]', status=PaymentStatus(state), **done, **ran_out),
        AdvertiserPayment(advertiser_id=eva.id, order_ids=f'["{of_eva.id}"]', status=state, **done, **ran_out),
        # Nobody sent this one before its code ran out: it is as if there was none, and she waits for that gold
        AdvertiserPayment(advertiser_id=eva.id, order_ids=f'["{drafted.id}"]', status="pending", **done, **{**ran_out, "sent_at": None}),
    )

    said = await _ok(admin_client.get("/admin/owed"))

    for kind in ("boosters", "advertisers"):
        now, was = said[kind]["started"], before[kind]["started"]
        assert {one: now[one] - was[one] for one in now} == {"payouts": 1, "gold": 20_000, "to_send": 0}, kind
    assert _mine({"Ana": ana}, said["boosters"]["waiting"]) == [] and _mine({"Eva": eva}, said["advertisers"]["waiting"]) == [("Eva", 20_000)]


async def test_who_waits_is_for_who_manages_the_payments(customer_client, booster_client, account, web):  # noqa: F811
    for client in (customer_client, booster_client):
        assert (await client.get("/admin/owed")).status_code == 403
    for granted, answer in (([one for one in ALL_PERMISSIONS if one != MANAGE_PAYMENTS], 403), ([MANAGE_PAYMENTS], 200)):
        clerk = await account("Clerk", "admin", role=UserRole.ADMIN, admin_permissions=granted)
        assert (await web(clerk, "GET", "/admin/owed")).status_code == answer


# --------------------------------------------------------------------------------------------- the orders


@pytest.fixture
async def orders(db_session, account, test_service, add):  # noqa: F811
    """Five orders of two customers, each one sold in another way."""
    angela, leo = await account(LONG, "customer", role=UserRole.CUSTOMER), await account("Leo_50%", "customer", role=UserRole.CUSTOMER)
    bundle = await add(Bundle(name="Weekly Tyrant Pack", description="Three", discount_type="flat", discount_value=1, price_eu=1000))
    at = datetime(2020, 1, 1)
    made = await add(
        _new_order(angela.id, test_service.id, order_number="WOW-LIST1", created_at=at, status=OrderStatus.COMPLETED),
        _new_order(angela.id, None, order_number="WOW-LIST2", created_at=at, notes=f"Custom Request: [CUSTOM] Zeppelin {'tour ' * 20}\n\nAt night"),
        _new_order(leo.id, None, order_number="WOW-LIST3", created_at=at, status=OrderStatus.CONFIRMED),
        _new_order(leo.id, test_service.id, order_number="WOW-LIST4", created_at=at + timedelta(days=1), bundle_id=bundle.id),
        _new_order(leo.id, None, order_number="WOW-LIST5", created_at=at + timedelta(days=2), notes="Custom Request: [ADVERTISER] A key"),
    )
    return {order.order_number: order for order in made}


def _numbers(rows: list[dict]) -> list[str]:
    return [one["order_number"] for one in rows]


async def test_the_search_of_the_orders_looks_at_all_of_them(orders, admin_client, test_service):
    """It only saw the page that had come: the newest hundred."""
    for looked_for, found in {
        "list3": ["WOW-LIST3"], "  ÁNGELA-sofía ": ["WOW-LIST2", "WOW-LIST1"], "zeppelin": ["WOW-LIST2"], "tyrant": ["WOW-LIST4"], "WOW-LIST": 5,
        "Leo_50%": 3, "50%": 3, "LeoX50": [], "%": 3,  # what is written means itself, and is no pattern
    }.items():
        answer = await _ok(admin_client.get("/orders/", params={"search": looked_for, "page_size": 1, "date_to": "2020-02-01"}))
        assert answer["total"] == (found if isinstance(found, int) else len(found)), looked_for
        if not isinstance(found, int):
            rows, totals = await _pages(admin_client, "/orders/", "orders", 1, search=looked_for, date_to="2020-02-01")
            assert sorted(_numbers(rows)) == sorted(found) and totals == {len(found)}, looked_for

    # The name of the first service of a bundle is not in the list, so nobody looks for it
    rows, _ = await _pages(admin_client, "/orders/", "orders", search=test_service.name, date_to="2020-02-01")
    assert _numbers(rows) == ["WOW-LIST1"]


async def test_what_is_searched_is_what_the_list_says_that_was_bought(orders, admin_client, admin_user, customer_user, test_service, db_session, add):
    then = datetime(2020, 1, 3)
    run = await add(RaidRun(
        service_id=test_service.id, region="EU", start_at=then, cancel_until=then, sales_close_at=then, seats=8, boosters=20, leader_extra_bp=0, boosters_rate_bp=6500,
        created_by_id=admin_user.id,
    ))
    await add(_new_order(customer_user.id, test_service.id, order_number="WOW-LIST6", created_at=then, raid_run_id=run.id))
    rows, _ = await _pages(admin_client, "/orders/", "orders", date_to="2020-02-01")
    said = dict((await db_session.execute(select(Order.order_number, order_service.sold_as_column()).where(Order.order_number.like("WOW-LIST%")))).all())

    assert said == {one["order_number"]: one["service_name"] for one in rows}
    assert (said["WOW-LIST3"], said["WOW-LIST4"], said["WOW-LIST5"]) == ("Custom Order", "[BUNDLE] Weekly Tyrant Pack", "[Custom] A key")
    assert said["WOW-LIST6"] == f"{test_service.name} · RUN-{run.number}"
    found, _ = await _pages(admin_client, "/orders/", "orders", search=f"run-{run.number}", date_to="2020-02-01")
    assert _numbers(found) == ["WOW-LIST6"]


@pytest.mark.parametrize("sort, field", [
    ("order_number", "order_number"), ("customer_discord_username", "customer_discord_username"), ("service_name", "service_name"),
    ("created_at", "created_at"), ("status", "status"),
])
async def test_the_order_of_the_list_is_the_one_of_all_the_pages(sort, field, orders, admin_client):
    up, _ = await _pages(admin_client, "/orders/", "orders", sort=sort, date_to="2020-02-01")
    down, _ = await _pages(admin_client, "/orders/", "orders", sort=sort, direction="desc", date_to="2020-02-01")

    assert len({one["id"] for one in up}) == len(up) == 5  # three were made at the same moment
    assert [one["id"] for one in down] == [one["id"] for one in reversed(up)]
    stages = ["pending", "confirmed", "completed"]
    values = [stages.index(one[field]) if sort == "status" else one[field].lower() for one in up]
    assert values[0] <= values[-1] and (sort == "service_name" or values == sorted(values))


async def test_the_pages_of_the_orders_end(orders, admin_client):
    assert (await admin_client.get("/orders/", params={"sort": "verification_code"})).status_code == 422
    beyond = await _ok(admin_client.get("/orders/", params={"page": 40, "page_size": 100, "search": "WOW-LIST"}))
    assert (beyond["orders"], beyond["total"]) == ([], 5)


async def test_the_search_only_finds_the_orders_of_whoever_looks(orders, customer_client):
    assert (await _ok(customer_client.get("/orders/", params={"search": "WOW-LIST"})))["total"] == 0


@pytest.fixture
async def late(db_session, customer_user, test_service, add):
    """An hour to find a booster: a warning from minute 45, critical from minute 54."""
    await _ensure_single_global_sla_config(db_session, max_assignment_time=60, max_start_time=120)
    made = {}
    for name, minutes in (("fine", 5), ("warning", 48), ("critical", 57), ("breached", 90), ("worse", 400)):
        made[name] = await add(_new_order(
            customer_user.id, test_service.id, order_number=f"WOW-SLA-{name.upper()}", status=OrderStatus.CONFIRMED, created_at=_now() - timedelta(minutes=minutes),
        ))
    await add(_new_order(customer_user.id, test_service.id, order_number="WOW-SLA-UNPAID", created_at=_now() - timedelta(days=2)))
    return made


async def test_the_late_orders_of_the_list_are_the_ones_that_the_card_counts(late, admin_client, customer_client, account, web):  # noqa: F811
    card = await _ok(admin_client.get("/operations/sla/active", params={"status_filter": "warning,critical,breached", "limit": 1}))
    rows, totals = await _pages(admin_client, "/orders/", "orders", sla="late")

    assert totals == {card["total"]} and len(rows) == card["total"]
    mine = {number for number in _numbers(rows) if number.startswith("WOW-SLA-")}
    assert mine == {"WOW-SLA-WARNING", "WOW-SLA-CRITICAL", "WOW-SLA-BREACHED", "WOW-SLA-WORSE"}
    # How many there are of each kind is of all of them too, and not of the ones that came
    assert sum(card["by_status"].values()) == card["total"] and len(card["orders"]) == 1
    assert card["by_status"]["breached"] >= 2 and card["by_status"]["warning"] >= 1 and card["by_status"]["critical"] >= 1

    both, _ = await _pages(admin_client, "/orders/", "orders", sla="late", status="pending")
    assert both == []
    clerk = await account("Clerk", "admin", role=UserRole.ADMIN, admin_permissions=[one for one in ALL_PERMISSIONS if one != MANAGE_ORDERS])
    for refused in (await customer_client.get("/orders/", params={"sla": "late"}), await web(clerk, "GET", "/orders/", params={"sla": "late"})):
        assert refused.status_code == 403


# ------------------------------------------------------------------------------------- the other lists with pages


async def test_the_transactions_are_searched_and_put_in_order_over_all_the_pages(orders, admin_client, admin_user, account, add):  # noqa: F811
    zoe = await account("Zoë Bankalt", "admin", role=UserRole.ADMIN)
    at = datetime(2020, 3, 1)
    await add(*(Transaction(
        order_id=orders[number].id, type=kind, gold_amount=gold, character_received="Bank", realm_received="Draenor", confirmed_by=who.id, created_at=at,
    ) for number, kind, gold, who in (
        ("WOW-LIST1", TransactionType.PAYMENT, 300, zoe), ("WOW-LIST2", TransactionType.REFUND, 100, zoe), ("WOW-LIST3", TransactionType.PAYMENT, 200, admin_user),
    )))

    for looked_for, gold in {"list2": [100], "BANKALT": [100, 300], "refund": [100], "WOW-LIST": [100, 200, 300], "nobody": []}.items():
        rows, totals = await _pages(admin_client, "/transactions", "transactions", 1, search=looked_for)
        mine = sorted(one["gold_amount"] for one in rows if (one["order_number"] or "").startswith("WOW-LIST"))
        assert mine == gold and totals == {len(rows)}, looked_for
    for sort, first in (("gold_amount", 100), ("order_number", 300), ("created_at", None), ("type", None)):
        up, _ = await _pages(admin_client, "/transactions", "transactions", sort=sort, search="WOW-LIST")
        down, _ = await _pages(admin_client, "/transactions", "transactions", sort=sort, direction="desc", search="WOW-LIST")
        assert len({one["id"] for one in up}) == 3 and [one["id"] for one in down] == [one["id"] for one in reversed(up)]
        assert first is None or up[0]["gold_amount"] == first
    assert (await admin_client.get("/transactions", params={"sort": "notes"})).status_code == 422


async def test_the_audit_log_is_searched_over_all_the_pages_and_says_who_is_in_it(admin_client, admin_user, account, add, db_session):  # noqa: F811
    who = await account("Quinn_the 1st", "admin", role=UserRole.ADMIN)
    at = datetime(2020, 4, 1)
    await add(*(AuditLog(
        user_id=user and user.id, user_name=name, action=action, resource_type="panel lists", resource_name=what, created_at=at,
    ) for user, name, action, what in (
        (who, "Quinn the old", "order_cancelled", "WOW-LIST1"), (who, "Quinn_the 1st", "order_completed", "WOW-LIST2"),
        (admin_user, admin_user.discord_username, "order_cancelled", "WOW-LIST3"), (None, None, "payout_made", "100% of it"),
    )))
    (await db_session.scalar(select(AuditLog).where(AuditLog.resource_name == "WOW-LIST2"))).created_at = at + timedelta(days=1)
    await db_session.commit()

    async def found(looked_for: str) -> set:
        rows, totals = await _pages(admin_client, "/admin/audit-logs", "logs", 1, search=looked_for, resource_type="panel lists")
        assert totals == {len(rows)}
        return {one["resource_name"] for one in rows}

    assert await found("order cancelled") == await found("ORDER_cancelled") == {"WOW-LIST1", "WOW-LIST3"}  # as the list writes it, or as it is saved
    assert await found("quinn_") == {"WOW-LIST2"}
    assert await found("100%") == {"100% of it"}
    assert await found("panel") == {"WOW-LIST1", "WOW-LIST2", "WOW-LIST3", "100% of it"}

    for sort in ("created_at", "user_name", "action", "resource_name"):
        up, _ = await _pages(admin_client, "/admin/audit-logs", "logs", sort=sort, resource_type="panel lists")
        down, _ = await _pages(admin_client, "/admin/audit-logs", "logs", sort=sort, direction="desc", resource_type="panel lists")
        assert len({one["id"] for one in up}) == 4 and [one["id"] for one in down] == [one["id"] for one in reversed(up)]

    # Everybody who did something is in the filter, once and with their last name, also if their page has not come
    people = (await _ok(admin_client.get("/admin/audit-logs/users")))["users"]
    assert [one["name"] for one in people if one["id"] == str(who.id)] == ["Quinn_the 1st"]
    assert len({one["id"] for one in people}) == len(people) and [one["name"].lower() for one in people] == sorted(one["name"].lower() for one in people)


async def test_only_who_reads_the_audit_log_reads_who_is_in_it(customer_client):
    assert (await customer_client.get("/admin/audit-logs/users")).status_code == 403


async def test_the_average_of_the_reviews_counts_all_of_them(admin_client, customer_user, booster_user, test_service, db_session, add):
    """It was the one of the fifty that came, and so was how many there are."""
    before = (await _ok(admin_client.get("/admin/reviews")))["stats"]
    assert before["total_reviews"] == 0
    # Nothing has been said yet: a zero is what the worst booster would have
    assert [before[one] for one in ("average_rating", "average_communication", "average_speed", "average_skill", "recommend_rate")] == [None] * 5

    given = [(5, 4, True), (5, None, True), (4, 2, None), (1, None, False)]
    for n, (rating, speed, recommends) in enumerate(given):
        order = await add(_new_order(customer_user.id, test_service.id, status=OrderStatus.COMPLETED, order_number=f"WOW-REV{n}"))
        await add(Review(
            order_id=order.id, customer_id=customer_user.id, booster_id=booster_user.id, rating=rating, speed_rating=speed, would_recommend=recommends,
            created_at=datetime(2020, 5, 1),
        ))

    rows, totals = await _pages(admin_client, "/admin/reviews", "reviews", 3)
    assert len({one["id"] for one in rows}) == 4 and totals == {4}
    for page in (1, 2):
        stats = (await _ok(admin_client.get("/admin/reviews", params={"page": page, "page_size": 3})))["stats"]
        assert stats == {
            "total_reviews": 4, "average_rating": 3.75, "average_communication": None, "average_speed": 3.0, "average_skill": None,
            "recommend_rate": 66.7, "rating_distribution": {"1": 1, "2": 0, "3": 0, "4": 1, "5": 2},
        }


async def test_what_is_read_whole_has_everybody_once(admin_client, add):
    """Users, Applications and who can take an order read all of their pages: the page looks for somebody in all of them."""
    at = datetime(2020, 6, 1)
    await add(*(
        User(discord_id=f"90000000000000{n}", discord_username=f"Same moment {n}", role=UserRole.BOOSTER, roles=["customer", "booster"], created_at=at)
        for n in (103, 101, 106, 100, 104, 102, 105)
    ))
    await add(*(BoosterApplication(
        discord_id="900000000000000778", discord_username=f"Same moment {n}", character_name="A", character_realm="B", region="EU", experience_description="Years",
        hours_per_week=1, created_at=at,
    ) for n in range(7)))

    for path in ("/admin/users", "/admin/booster-applications", "/admin/boosters"):
        names = []
        for page in range(1, 100):
            rows = await _ok(admin_client.get(path, params={"page": page, "page_size": 2}))
            names += [one["discord_username"] for one in rows if one["discord_username"].startswith("Same moment")]
            if len(rows) < 2:
                break
        assert len(names) == len(set(names)) == 7, path
    assert names == sorted(names)  # the boosters are a menu to choose from


# ------------------------------------------------------------------------------------- the lists that are cut


async def test_the_disputes_that_nobody_has_settled_are_as_many_as_the_card_says(admin_client, orders, customer_user, booster_user, add):
    await add(*(Dispute(
        order_id=orders["WOW-LIST1"].id, customer_id=customer_user.id, booster_id=booster_user.id, category=DisputeCategory.TIMING, subject=status.value,
        description="It was late", status=status,
    ) for status in DisputeStatus))

    stats = await _ok(admin_client.get("/operations/disputes/stats"))
    listed = await _ok(admin_client.get("/operations/disputes", params={"status": "unresolved", "limit": 1}))
    whole = await _ok(admin_client.get("/operations/disputes", params={"status": "unresolved"}))
    everything = await _ok(admin_client.get("/operations/disputes", params={"limit": 1}))

    assert listed["total"] == whole["total"] == len(whole["disputes"]) == stats["open"] and len(listed["disputes"]) == 1
    assert {one["status"] for one in whole["disputes"]} == {"open", "under_review", "awaiting_response", "escalated"}
    assert everything["total"] == stats["total"]
    assert (await _ok(admin_client.get("/operations/disputes", params={"status": "closed"})))["total"] == 1


async def test_the_breaches_say_how_many_there_are(admin_client, orders, add):
    before = (await _ok(admin_client.get("/operations/sla/breaches")))["total"]
    await add(*(SLABreach(order_id=order.id, breach_type="start", status=SLABreachStatus.BREACHED, expected_by=_now()) for order in orders.values()))

    listed = await _ok(admin_client.get("/operations/sla/breaches", params={"limit": 2}))

    assert (len(listed["breaches"]), listed["total"]) == (2, before + 5)


# ------------------------------------------------------------------------------------- the last 7 days


async def test_each_figure_of_the_week_is_compared_with_itself(db_session, account, test_service, add):  # noqa: F811
    """The arrow of the earnings of the platform compared the gold of the customers, and the one of the orders only the completed ones."""
    was = await get_order_stats(db_session)
    ana = await account("Ana", "customer", role=UserRole.CUSTOMER)
    days = lambda n: _now() - timedelta(days=n)  # noqa: E731
    paid = {"status": OrderStatus.COMPLETED, "gold_paid": 100_000, "payment_due_at": None}
    this, last, _ = await add(
        # It was made before the week, and ended in it: the gold is of this one
        _new_order(ana.id, test_service.id, created_at=days(9), completed_at=days(1), **paid),
        _new_order(ana.id, test_service.id, created_at=days(10), completed_at=days(8), **paid),
        _new_order(ana.id, test_service.id, created_at=days(2)),
    )
    friend, affiliate = await account("Leo", "customer", role=UserRole.CUSTOMER), await account("Aff", "customer", role=UserRole.CUSTOMER)
    by = await add(Affiliate(user_id=affiliate.id))
    brought = await add(AffiliateReferral(affiliate_id=by.id, referred_user_id=ana.id, referral_code_used="A"))
    await add(
        AffiliateEarning(affiliate_id=by.id, referral_id=brought.id, order_id=last.id, order_gold=100_000, commission_rate=1000, commission_gold=1_000, created_at=days(8)),
        CustomerMilestoneAchievement(
            user_id=ana.id, milestone="first_order", order_id=this.id, reward_type="bonus_gold", reward_value=500, reward_applied=True, achieved_at=days(1),
        ),
        # Each of the two got it when the order of the friend was completed, a long time after they used the code
        Referral(
            referrer_id=ana.id, referred_id=friend.id, referral_code="X", reward_rate_bp=500, reward_limit=5000, reward_claimed=True, reward_amount=2_000,
            reward_order_id=this.id, created_at=days(300),
        ),
    )

    now = await get_order_stats(db_session)

    week, earlier = now["last_7_days"], was["last_7_days"]
    assert week["orders"]["now"] - earlier["orders"]["now"] == 1 and week["orders"]["before"] - earlier["orders"]["before"] == 2
    kept = (now["total_gold_earned"] - was["total_gold_earned"] + 1_000 + 500 + 4_000) // 2  # of each of the two orders
    assert kept > 0
    assert week["earnings"]["now"] - earlier["earnings"]["now"] == kept - 500 - 4_000
    assert week["earnings"]["before"] - earlier["earnings"]["before"] == kept - 1_000


async def test_the_figures_of_two_weeks_are_never_more_than_the_ones_of_always(admin_client):
    stats = await _ok(admin_client.get("/admin/stats"))
    week = stats["last_7_days"]

    assert week["orders"]["now"] + week["orders"]["before"] <= stats["total_orders"]
    assert set(week) == {"orders", "earnings"} and all(set(one) == {"now", "before"} for one in week.values())


async def test_today_is_the_day_of_who_looks(admin_client, customer_user, test_service, add):
    """In the evening of America it was already the next day in the panel."""
    midnight = datetime.combine(_now().date(), time.min)
    was = {begins: (await _ok(admin_client.get("/admin/stats", params={"today": begins})))["orders_today"] for begins in (
        f"{(midnight - timedelta(hours=5)).isoformat()}Z", f"{midnight.isoformat()}Z",
    )}
    alone = (await _ok(admin_client.get("/admin/stats")))["orders_today"]
    await add(_new_order(customer_user.id, test_service.id, created_at=midnight - timedelta(hours=1)))

    here, utc = [(await _ok(admin_client.get("/admin/stats", params={"today": begins})))["orders_today"] - count for begins, count in was.items()]

    assert (here, utc) == (1, 0)
    assert (await _ok(admin_client.get("/admin/stats")))["orders_today"] == alone  # without it, the day of UTC
    assert (await admin_client.get("/admin/stats", params={"today": "soon"})).status_code == 422


# ------------------------------------------------------------------------------------- the applications, for Discord


async def test_discord_reads_the_applications_of_both(bot_client, admin_client, add):
    """The command only knew the ones of the boosters."""
    who = {"discord_id": "900000000000000777", "character_name": "Thrall", "character_realm": "Illidan", "region": "EU"}
    at = datetime(2040, 1, 1)
    await add(
        *(BoosterApplication(
            **who, discord_username=f"Booster {n}", experience_description="Ten years", specialties=["raid"], hours_per_week=10, created_at=at + timedelta(minutes=n),
        ) for n in range(12)),
        BoosterApplication(
            **who, discord_username="An old one", experience_description="Ten years", hours_per_week=1, status=BoosterApplicationStatus.REJECTED, created_at=at,
        ),
        AdvertiserApplication(
            **who, discord_username=LONG, experience_description="Ten years", hours_per_week=5, why_join="I know them all", languages=["English"], created_at=at + timedelta(days=1),
        ),
    )

    for asked in ({}, {"status": "pending"}, {"status": "rejected"}):
        said = await _ok(bot_client.get("/bot/applications", params=asked))
        for kind in ("booster", "advertiser"):
            listed = await _ok(admin_client.get(f"/admin/{kind}-applications", params={**asked, "page_size": 100}))
            assert said[f"{kind}s"] == {"total": len(listed), "applications": listed[:10]}
    pending = await _ok(bot_client.get("/bot/applications", params={"status": "pending"}))
    for kind in ("booster", "advertiser"):  # the number of the tab, and the one of the menu
        assert await _ok(admin_client.get(f"/admin/{kind}-applications/stats")) == {"pending": pending[f"{kind}s"]["total"]}
    assert pending["boosters"]["total"] >= 12 and len(pending["boosters"]["applications"]) == 10
    assert pending["advertisers"]["applications"][0]["discord_username"] == LONG
    assert (await bot_client.get("/bot/applications", params={"status": "lost"})).status_code == 422
