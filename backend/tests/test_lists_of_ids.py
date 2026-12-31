"""A request with a list of ids: how many it can have, and what the ones that nobody has cost.

Covers:
- A list that is too long is refused in words that the web and Discord show as they are, with its name and the limit of the page that sends it
- The ids that do not exist are looked for together: one of them costs as many questions to the database as all that fit
- The gold of several payouts that nobody has is one line of the Audit Log and one notice, and each payout is told once, whatever else the
  next code has. If it cannot be told, the other mails of the code go on
"""

from __future__ import annotations

import asyncio
import uuid

import pytest
from sqlalchemy import event, func, select

from app.models.audit import AuditAction, AuditLog
from app.models.service import MAX_BOOSTERS
from app.services.addon_codes import MOST, RowOf
from app.services.gold_by_mail import MOST_OPENED
from tests.test_addon_codes import NOW
from tests.test_advertiser_collects import account, us  # noqa: F401  fixtures
from tests.test_application_reviews import COMMON, PARTS
from tests.test_booster_payments import owes  # noqa: F401  a fixture
from tests.test_friend_reward import bought  # noqa: F401  a fixture
from tests.test_gold_by_mail import paste, paste_apart, says, sent, to_send  # noqa: F401  most of them are fixtures
from tests.test_team_invitations import FIVE, _ok, as_user, build, person  # noqa: F401  fixtures
from tests.test_who_hears import told  # noqa: F401  a fixture

pytestmark = pytest.mark.asyncio(loop_scope="session")


def _ids(many: int) -> list[str]:
    return [str(uuid.uuid4()) for _ in range(many)]


@pytest.fixture
async def questions(db_engine):
    """How many times the database is asked for something while this is done."""
    async def count(doing) -> tuple[int, object]:
        asked = []

        def record(conn, cursor, statement, *rest):
            asked.append(statement)
        event.listen(db_engine.sync_engine, "before_cursor_execute", record)
        try:
            answer = await doing()
        finally:
            event.remove(db_engine.sync_engine, "before_cursor_execute", record)
        return len(asked), answer
    return count


# ------------------------------------------------------------------------------------------------------ how many


def _payouts(who: str, many: int) -> dict:
    return {"items": [{f"{who}_id": one, "amount": 5, "order_ids": [one]} for one in _ids(many)]}


@pytest.mark.parametrize("method, path, sent_with, what, most", [
    ("POST", "/booster-payments/initiate-bulk", lambda many: {"json": _payouts("booster", many)}, "items", 20),
    ("POST", "/advertiser-payments/initiate-bulk", lambda many: {"json": _payouts("advertiser", many)}, "items", 20),
    ("GET", "/addon/payouts/booster", lambda many: {"params": {"ids": _ids(many)}}, "ids", 20),
    ("GET", "/addon/payouts/advertiser", lambda many: {"params": {"ids": _ids(many)}}, "ids", 20),
    ("POST", "/booster-payments/initiate", lambda many: {"json": {"booster_id": _ids(1)[0], "amount": 5, "order_ids": _ids(many)}}, "order ids", 5000),
])
async def test_a_list_that_is_too_long_is_refused_in_plain_words(method, path, sent_with, what, most, admin_client):
    refused = await admin_client.request(method, path, **sent_with(most + 1))

    assert refused.status_code == 422, refused.text[:300]
    (reason,) = refused.json()["detail"]
    # What both show of one of our own rules, without the name of the field
    assert (reason["type"], reason["msg"]) == ("value_error", f"Value error, Too many {what}: {most + 1:,}, and {most:,} is the most")
    assert (await admin_client.request(method, path, **sent_with(most))).status_code in (200, 404)


async def test_the_command_that_exports_reads_it_too(bot_client, admin_user):
    numbers = [f"WOW-{number}" for number in range(1001)]

    refused = await bot_client.get("/booster-payments/bot/to-send", params={"orders": numbers, "admin_discord_id": admin_user.discord_id})

    assert (refused.status_code, refused.json()["detail"][0]["msg"]) == (422, "Value error, Too many orders: 1,001, and 1,000 is the most")


async def test_a_form_says_which_of_its_lists_it_is(customer_client):
    """Nobody can send a form in parts, and it has several."""
    refused = await customer_client.post("/applications", json={**COMMON, "advertiser": {**PARTS["advertiser"], "languages": ["English"] * 51}})

    reasons = {".".join(one["loc"]): one["msg"] for one in refused.json()["detail"]}
    assert (refused.status_code, reasons) == (422, {"body.advertiser.languages": "Value error, Too many languages: 51, and 50 is the most"})


def test_the_pages_say_the_same_number():
    assert MOST_OPENED == 20  # "Select up to 20 boosters per batch", in PayoutQueue.tsx, and the same of the advertisers in AdvertiserPaysTab.tsx


# ---------------------------------------------------------------------------------------------- what nobody has


@pytest.mark.parametrize("who", ["booster", "advertiser"])
async def test_the_payouts_of_nobody_are_looked_for_together(who, admin_client, questions):
    def open_them(many: int):
        return lambda: _ok(admin_client.post(f"/{who}-payments/initiate-bulk", json=_payouts(who, many)))
    one, _ = await questions(open_them(1))

    many, answer = await questions(open_them(20))

    assert many <= one
    assert [(row["success"], row["error"]) for row in answer["results"]] == [(False, f"{who.capitalize()} not found")] * 20


async def test_the_ones_that_there_are_go_on(admin_client, booster_user, owes):  # noqa: F811
    good = await owes(booster_user, 9_000)
    items = _payouts("booster", 2)["items"]

    answer = await _ok(admin_client.post("/booster-payments/initiate-bulk", json={"items": [items[0], good, items[1]]}))

    assert [row["success"] for row in answer["results"]] == [False, True, False]


@pytest.mark.parametrize("what, why", [
    (lambda: f"o:WOW-{uuid.uuid4().hex[:8].upper()}:0", "You booked no order with this number."),
    (lambda: str(RowOf("booster", payout=uuid.uuid4())), None), (lambda: str(RowOf("advertiser", payout=uuid.uuid4())), None),
    (lambda: f"x:{uuid.uuid4()}", "No list has this mail."),
], ids=["orders", "payouts of boosters", "payouts of advertisers", "nonsense"])
async def test_the_mails_of_nobody_are_looked_for_together(what, why, says, us, questions):  # noqa: F811
    def paste_them(many: int):
        return lambda: says(us.goldie, sent(*((what(), 5) for _ in range(many))))
    one, _ = await questions(paste_them(1))

    many, rows = await questions(paste_them(MOST))

    assert many <= one and len(rows) == MOST
    assert {row for row in rows} == {("refused", why or "Its gold was sent, and this payout was cancelled. The admins with Manage Payments know it.")}


async def test_somebody_who_pays_nobody_asks_for_none_of_them(says, us, questions):  # noqa: F811
    def paste_them(many: int):
        return lambda: says(us.bruno, sent(*((RowOf("booster", payout=uuid.uuid4()), 5) for _ in range(many))))
    one, _ = await questions(paste_them(1))

    many, rows = await questions(paste_them(MOST))

    assert many <= one and all("Only an admin with permission to manage payments can do this." in why for _, why in rows)


async def test_the_gold_of_payouts_that_nobody_has_is_said_in_one_line(says, us, told, db_session):  # noqa: F811
    code = sent(*((RowOf("booster", payout=uuid.uuid4()), gold) for gold in (5_000, 7_000, 9_000)))

    first = await says(us.goldie, code)
    second = await says(us.goldie, code)

    line, = await db_session.scalars(select(AuditLog).where(AuditLog.action == AuditAction.GOLD_OUT_OF_PLACE))
    assert (line.user_id, line.details["amount"]) == (us.goldie.id, 21_000)
    notice, = told.of("admin-notice")
    assert notice["message"].startswith("Goldie sent 21,000g to Somebody, and these 3 payouts were cancelled.")
    assert first == second and [outcome for outcome, _ in first] == ["refused"] * 3


@pytest.mark.parametrize("first, then", [(["a"], ["a", "b"]), (["a", "b"], ["a", "b", "c"]), (["a", "b", "c"], ["c"])], ids=["one more", "one more of several", "one of them"])
async def test_each_payout_that_nobody_has_is_told_once(first, then, says, us, told, db_session):  # noqa: F811
    """The code of the addon has every mail of its list that was sent, so the next one that is pasted has the ones of before too."""
    gold = {"a": 5_000, "b": 7_000, "c": 9_000}
    rows = {one: (RowOf("booster", payout=uuid.uuid4()), gold[one]) for one in gold}

    for code in (first, then, then):
        assert [outcome for outcome, _ in await says(us.goldie, sent(*(rows[one] for one in code)))] == ["refused"] * len(code)

    new = [one for one in then if one not in first]
    amounts = [sum(gold[one] for one in code) for code in (first, new) if code]
    assert [notice["message"].split(" to ")[0] for notice in told.of("admin-notice")] == [f"Goldie sent {amount:,}g" for amount in amounts]
    lines = (await db_session.scalars(select(AuditLog).where(AuditLog.action == AuditAction.GOLD_OUT_OF_PLACE).order_by(AuditLog.created_at))).all()
    assert [line.details["amount"] for line in lines] == amounts


async def test_two_codes_with_the_same_payout_at_once_tell_it_once(paste_apart, session_factory, told):  # noqa: F811
    """One has it with another one before it, and the other with another one after it: neither waits for ever, and its gold is counted once."""
    low, middle, high = sorted(uuid.uuid4() for _ in range(3))

    async with session_factory() as holding:
        await holding.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(f"gold out of place {middle}", 0))))
        tasks = [asyncio.create_task(paste_apart(*((RowOf("booster", payout=one), gold) for one, gold in code))) for code in (
            [(low, 1_000), (middle, 5_000)], [(high, 2_000), (middle, 5_000)])]
        done, _ = await asyncio.wait(tasks, timeout=1)
        assert not done
        await holding.rollback()
    outcomes = await asyncio.wait_for(asyncio.gather(*tasks), timeout=20)

    assert outcomes == [["refused"] * 2] * 2
    amounts = [int(notice["message"].split(" sent ")[1].split("g to ")[0].replace(",", "")) for notice in told.of("admin-notice")]
    assert len(amounts) == 2 and sum(amounts) == 8_000


async def test_if_it_cannot_be_told_the_others_go_on(to_send, says, us, told, monkeypatch):  # noqa: F811
    """And pasting the code again tells it."""
    _, good = await to_send("booster")
    code = sent((RowOf("booster", payout=uuid.uuid4()), 5_000), (good, 10_000))

    async def breaks(*_args, **_more):
        raise RuntimeError("The database went away")
    with monkeypatch.context() as broken:
        broken.setattr("app.routers.addon.log_audit_event", breaks)
        rows = await says(us.goldie, code)

    assert rows[0] == ("refused", "It could not be written down. Paste the code again.") and rows[1][0] == "done"
    assert told.of("admin-notice") == []
    assert [outcome for outcome, _ in await says(us.goldie, code)] == ["refused", "already"]
    assert [notice["title"] for notice in told.of("admin-notice")] == ["Gold Out of Place"]


async def test_the_codes_that_no_order_has_are_looked_for_together(admin_client, questions):
    def write(many: int):
        mails = [{
            "sender": "Ana-Draenor", "code": f"PAY-{uuid.uuid4().hex[:10].upper()}", "copper": 50_000, "at": NOW, "given_by": "customer", "arrived_before": 0,
        } for _ in range(many)]
        return lambda: _ok(admin_client.post("/addon/arrived/write", json={"character": "Bank-Draenor", "mails": mails}))
    one, _ = await questions(write(1))

    many, answer = await questions(write(MOST))

    assert many <= one
    assert {(row["outcome"], row["says"]) for row in answer["rows"]} == {("refused", "No order has this code.")}


async def test_who_has_no_account_is_looked_for_with_the_others(build, bot_client, booster_user, questions):  # noqa: F811
    order = await build(roles=FIVE, leads_as="tank")

    def invite(many: int):
        return lambda: _ok(bot_client.post(f"/bot/orders/{order.order_number}/invite", json={
            "booster_discord_ids": [f"9{number:017}" for number in range(many)], "invited_by_discord_id": booster_user.discord_id,
        }))
    one, _ = await questions(invite(1))

    many, answer = await questions(invite(MAX_BOOSTERS))

    assert many <= one and len(answer["errors"]) == MAX_BOOSTERS and answer["invited"] == []
