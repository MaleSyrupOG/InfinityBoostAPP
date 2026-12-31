"""The Audit Log in words, for whoever reads it: what was done, to what and by whom.

Covers:
- Each line says its action and its resource in words, and everything that the app writes has them
- The filters only have what the log has, by those words and in the order of the alphabet, and the search and the order go by them too
- A line about an order has what opens it, whichever way it was saved: with its id, with its number, or with what was bought next to it
- What the app does by itself is of System, and its details say why: the raid run, or the deadline
"""

from __future__ import annotations

import ast
import re
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import distinct, select

import app
from app import main
from app.models.audit import AuditAction, AuditLog
from app.models.booster_payment import BoosterPayment, PaymentStatus, _utc_now_naive
from app.services.audit_service import RESOURCE_NAMES, action_name, log_audit_event, resource_type_name
from tests.test_sla_alerts import bot, make_order, run  # noqa: F401  fixtures
from tests.test_team_invitations import _ok

pytestmark = pytest.mark.asyncio(loop_scope="session")

APP = Path(app.__file__).resolve().parent
LOGS = "/admin/audit-logs"
# (as it is saved, as it is read)
ACTIONS = [
    ("refund_issued", "Refund Issued"), ("raid_run_closed", "Raid Run Closed"), ("payout_sent", "Payout Sent"), ("sla_alert_sent", "Late Order Alert"),
    ("override_status", "Status Changed by Hand"), ("REFUND_ISSUED", "Refund Issued"), ("a_thing_of_before", "A Thing Of Before"),
]
RESOURCES = [
    ("order", "Order"), ("raid_run", "Raid run"), ("booster_payment", "Booster payout"), ("api_partner", "Partner"),
    ("customer_loyalty_tier_config", "Loyalty tier"), ("a_table_of_before", "A table of before"), (None, None),
]


@pytest.fixture
async def lines(db_session):
    """One line of each, in the order of the two lists."""
    made = [AuditLog(action=action, resource_type=what, resource_name=f"WORDS-{n}", details={}) for n, ((action, _), (what, _)) in enumerate(zip(ACTIONS, RESOURCES))]
    db_session.add_all(made)
    await db_session.commit()
    return made


async def test_each_line_says_what_was_done_and_to_what_in_words(lines, admin_client):
    read = {one["id"]: one for one in (await _ok(admin_client.get(LOGS, params={"search": "WORDS-"})))["logs"]}

    said = [read[str(one.id)] for one in lines]
    assert [(one["action"], one["action_name"]) for one in said] == ACTIONS
    assert [(one["resource_type"], one["resource_type_name"]) for one in said] == RESOURCES


async def test_the_filters_have_what_the_log_has_in_the_order_of_the_alphabet(lines, admin_client, db_session):
    """There were ninety, and the ones that nothing writes gave an empty list."""
    actions = (await _ok(admin_client.get(f"{LOGS}/actions")))["actions"]
    resources = (await _ok(admin_client.get(f"{LOGS}/resource-types")))["resource_types"]

    for listed, column, name in ((actions, AuditLog.action, action_name), (resources, AuditLog.resource_type, resource_type_name)):
        labels = [one["label"] for one in listed]
        assert labels == sorted(labels, key=str.lower) and len(set(labels)) == len(labels)
        there = {one.lower() for one in await db_session.scalars(select(distinct(column)).where(column.is_not(None)))}
        assert {one["value"] for one in listed} == there and all(one["label"] == name(one["value"]) for one in listed)
    assert "gift_card_created" not in {one["value"] for one in actions}

    # The two ways in which one was saved are one, and it finds both
    found = (await _ok(admin_client.get(LOGS, params={"action": "refund_issued", "search": "WORDS-"})))["logs"]
    assert {one["action"] for one in found} == {"refund_issued", "REFUND_ISSUED"}


async def test_a_line_is_found_and_put_in_order_by_what_it_says(lines, admin_client):
    async def found(looked_for: str) -> set[str]:
        return {one["resource_name"] for one in (await _ok(admin_client.get(LOGS, params={"search": looked_for})))["logs"] if "WORDS-" in one["resource_name"]}

    assert await found("late order") == {"WORDS-3"} and await found("changed by hand") == {"WORDS-4"}
    assert await found("booster payout") == {"WORDS-2"} and await found("Loyalty tier") == {"WORDS-4"}
    assert await found("sla_alert") == {"WORDS-3"} and await found("refund issued") == {"WORDS-0", "WORDS-5"}  # as before, too

    names = [one["action_name"] for one in (await _ok(admin_client.get(LOGS, params={"search": "WORDS-", "sort": "action"})))["logs"]]
    assert names == sorted(names, key=str.lower)


async def test_the_orders_that_the_lines_name_come_with_their_ids(admin_client, customer_client, db_session, make_order):  # noqa: F811
    """A payment is saved with the number of its order and not with its id, and an order that was made has its service next to its number: the
    page led to nothing from the first ones, and to nowhere from the others."""
    orders = [await make_order() for _ in range(3)]
    first, second, third = (one.order_number for one in orders)
    for name, of in ((first, "order"), (f"{second} - Mythic+ 10", "order"), (f"{third} - 50000g", "transaction"), ("WORDS-GONE", "order"), (None, "order")):
        db_session.add(AuditLog(
            action="order_updated", user_name="Boss", resource_type=of, resource_id=name and name.split(" ")[0], resource_name=name, details={"words": True},
        ))
    await db_session.commit()

    for number, order in zip((first, second, third), orders):
        assert (await _ok(admin_client.get(LOGS, params={"search": number})))["orders"] == {number: str(order.id)}
    assert (await _ok(admin_client.get(LOGS, params={"search": "WORDS-GONE"})))["orders"] == {}
    assert (await customer_client.get(LOGS)).status_code == 403


def test_everything_that_the_app_writes_has_its_words():
    names = [action_name(action.value) for action in AuditAction]
    assert len(set(names)) == len(names)
    assert [name for name in names if re.search(r"\b(Sla|Override|Admin Setting|Timeout|Stale|Bulk)\b", name)] == []  # words of the program

    written = {
        what for path in APP.rglob("*.py") for what in re.findall(r"""resource_type=f?["']([^"']+)["']""", path.read_text(encoding="utf-8"))
    }
    assert "{of.kind}_payment" in written and len(written) > 20
    assert {one for one in written if "{" not in one} - RESOURCE_NAMES.keys() == set()
    assert not [name for name in RESOURCE_NAMES.values() if "_" in name or "config" in name.lower()]


async def test_what_the_app_does_by_itself_is_of_the_system(admin_client, admin_user, db_session):
    """Half of the lines had no name, so the search did not find them. What is of a raid run or of a deadline: test_raid_seats_end.py and
    test_payment_deadline.py."""
    await log_audit_event(db_session, AuditAction.REVIEW_REMINDER_SENT, resource_type="order", resource_name="WORDS-SYSTEM")
    await log_audit_event(db_session, AuditAction.ORDER_COMPLETED, admin_user, resource_type="order", resource_name="WORDS-BOSS")
    await db_session.commit()

    read = (await _ok(admin_client.get(LOGS, params={"search": "system"})))["logs"]

    assert [(one["user_name"], one["user_role"]) for one in read if one["resource_name"].startswith("WORDS-")] == [("System", None)]


async def test_a_payout_that_waits_too_long_is_of_the_system_and_not_of_who_sent_it(  # noqa: F811
    run, monkeypatch, admin_client, admin_user, booster_user, db_session,
):
    """Whoever sent it did nothing then, and the filter by them had it."""
    told = []

    async def tell_bot(what, body):
        told.append((what, body["admin_discord_id"]))
    monkeypatch.setattr(main, "tell_bot", tell_bot)
    payout = BoosterPayment(
        booster_id=booster_user.id, admin_id=admin_user.id, amount=5_500, order_ids="[]", status=PaymentStatus.AWAITING_CONFIRMATION,
        sent_at=_utc_now_naive() - timedelta(days=30),
    )
    db_session.add(payout)
    await db_session.commit()

    await run(main.stale_payment_monitoring_task, rounds=2)

    line, = (await _ok(admin_client.get(LOGS, params={"action": "payout_stale_alert", "resource_id": str(payout.id)})))["logs"]
    assert (line["user_id"], line["user_name"], line["user_role"]) == (None, "System", None)
    assert (line["details"]["admin_name"], line["details"]["booster_name"]) == (admin_user.discord_username, booster_user.discord_username)
    assert told == [("payment-stale", admin_user.discord_id)]  # who is asked for it is the same


def test_every_line_says_who_did_it():
    """The ones that are not written with log_audit_event have to say it themselves."""
    nobody = [
        f"{path.name}:{node.lineno}" for path in sorted(APP.rglob("*.py")) for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "AuditLog" and "user_name" not in {one.arg for one in node.keywords}
    ]
    assert nobody == []
