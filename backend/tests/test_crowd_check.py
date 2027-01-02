"""The pieces of local/crowd_check.py that need no server: who is in the crowd, how its answers are counted, the data of a year and the check of
its figures. The crowd itself is run by hand (local/README.md)."""
import asyncio
import importlib.util
import inspect
import json
import re
import signal
import sys
import types
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import func, select, text, update
from starlette.routing import Match

from app.models import AdvertiserPayment, AuditLog, BoosterPayment, RaidRun, Transaction, User
from app.models.customer import Review
from app.models.marketing import Affiliate, CustomerLoyaltyTierConfig, CustomerMilestoneConfig
from app.models.order import BoosterRole, Order, OrderBooster, OrderRoll, OrderStatus, PaymentStatus
from app.models.raid import RaidRunPrice
from app.services import roll_service
from tests.conftest import make_token

FILE = Path(__file__).resolve().parents[2] / "local" / "crowd_check.py"
_spec = importlib.util.spec_from_file_location("crowd_check", FILE)
crowd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(crowd)


# ------------------------------------------------------------------------------------------- who is in it


def test_the_parts_of_the_people_add_up_to_all_of_them():
    assert sum(kind.part for kind in crowd.PEOPLE.values()) == 100


@pytest.mark.parametrize("people", [5, 7, 10, 25, 50, 100, 200, 400])
def test_a_crowd_has_as_many_as_it_says_and_some_of_each_kind(people):
    how_many = crowd.how_many(people)
    assert sum(how_many.values()) == people and min(how_many.values()) >= 1, how_many
    if people >= 100:
        assert all(abs(how_many[name] - people * kind.part / 100) <= 1 for name, kind in crowd.PEOPLE.items()), how_many


def test_with_fewer_than_one_of_each_the_ones_that_are_more_go_first():
    assert [name for name, number in crowd.how_many(2).items() if number] == ["visitor", "customer"]


def test_each_thing_that_somebody_does_is_a_page_or_something_that_a_person_can_do():
    for name, kind in crowd.PEOPLE.items():
        for does in kind.day:
            assert does in crowd.PAGES or callable(getattr(crowd.Person, does, None)), (name, does)


def test_a_notice_only_refreshes_what_some_page_asks_for():
    asked = {ask.key for asks in (*crowd.PAGES.values(), *(kind.around for kind in crowd.PEOPLE.values())) for ask in asks}
    assert {key for keys in (*crowd.HEARS.values(), *crowd.LISTS.values(), crowd.EVERY_ORDER, crowd.ONE_ORDER) for key in keys} <= asked


def test_every_page_of_an_advertiser_has_their_bar():
    assert {"GET /advertiser/earnings", "GET /advertiser/tier"} <= {ask.route for ask in crowd.PEOPLE["advertiser"].around}


OF_ALL = {"admin-orders", "admin-stats", "admin-pending-orders", "admin-transactions", "admin-transaction-stats", "admin-hand-overs"}


@pytest.mark.parametrize("kind, about, at_once, later", [
    ("order_update", {"lists": []}, set(), OF_ALL), ("order_update", {"lists": ["queue"]}, set(), {"orders/queue", *OF_ALL}),
    ("order_update", {"lists": ["queue", "rolls", "a word of tomorrow"]}, set(), {"orders/queue", "rolling-orders", *OF_ALL}),
    ("order_update", {"lists": ["owed"]}, set(),
     {"admin-owed", "admin-payout-queue", "admin-booster-earnings", "admin-advertiser-earnings", "admin-advertiser-payments", *OF_ALL}),
    ("order_update", {"order_id": "7", "lists": []}, set(), {"order", "order-history", "order-lookup", *OF_ALL}),
    ("order_update", {"lists": [], "yours": True}, {*crowd.HEARS["order_update"]}, set()),
    ("order_update", {}, {*crowd.HEARS["order_update"]}, set()),  # an API of before, or a place that does not know
    ("rolling_update", {"rolls": 3}, set(), set()), ("rolling_update", {"order_id": "7", "rolls": 3}, {"rolls"}, set()),
    ("rolling_update", {"order_id": "7", "lists": ["queue", "rolls"]}, {"rolls", "order-lookup"}, {"orders/queue", "rolling-orders", "admin-orders"}),
    ("rolling_update", {}, {*crowd.HEARS["rolling_update"]}, set()),
    ("new_order", {"status": "pending"}, set(), {"admin-orders", "admin-stats", "admin-pending-orders"}),
    ("new_order", {"status": "confirmed"}, set(), {"orders/queue", "admin-orders", "admin-stats", "admin-pending-orders"}),
    ("new_order", {"imported": 12}, set(), {"orders/queue", "admin-orders", "admin-stats", "admin-pending-orders"}),
    ("progress_update", {"order_id": "9"}, {"order-progress"}, set()), ("connected", {}, set(), set()),
])
def test_what_an_open_page_reads_when_it_hears_something(kind, about, at_once, later):
    """As useWebSocket.ts: what is of whoever looks at once, and what is of everybody a moment later. The page shows the order 7."""
    now, after = crowd.to_read(kind, {"order_id": "9", **about}, "7")
    assert ({*now}, {*after}) == (at_once, later)


def _has(route: str) -> bool:
    """If the API answers it with a route that has the same words. /orders/queue would also be an order whose id is "queue"."""
    from app.main import app

    method, path = route.split("?")[0].split(" ", 1)
    scope = {"type": "http", "method": method, "path": re.sub(r"\{\w+\}", "1", path)}
    answers = next((one.path for one in app.routes if one.matches(scope)[0] is Match.FULL), "")
    return re.sub(r"\{\w+\}", "{}", answers) == re.sub(r"\{\w+\}", "{}", path)


def test_the_api_has_every_route_that_the_crowd_asks_for():
    """One that changes its name would only be seen as a failure of the server, hours later."""
    routes = {*re.findall(r'"((?:GET|POST|PUT|PATCH) /[^"]*)"', FILE.read_text(encoding="utf-8"))}
    assert len(routes) > 60
    assert [route for route in routes if not _has(route)] == []
    assert not _has("GET /orders/the-queue") and not _has("GET /services/sections"), "the API takes that word for an id"


# ------------------------------------------------------------------------------------- how it is counted


@pytest.mark.parametrize("values, part, is_it", [
    ([*range(1, 101)], 95, 95), ([*range(100, 0, -1)], 95, 95), ([*range(1, 101)], 50, 50), ([*range(1, 21)], 95, 19), ([3.0], 95, 3.0),
    ([1, 2], 50, 1), ([1, 2], 95, 2), ([], 95, None),
])
def test_95_of_100(values, part, is_it):
    """So many of each hundred took that or less: one of the answers, and never one between two."""
    assert crowd.at(part, values) == is_it


def test_each_route_says_how_many_how_long_and_what_failed():
    answers = [("GET /games", ms / 1000, 200) for ms in range(1, 101)] + [("POST /orders/{order}/roll", 0.2, 400), ("GET /games", 9, 503), ("GET /games", 30, 0)]
    roll, games = crowd.by_route(answers)  # the slowest first
    assert (games["route"], games["asked"], games["failed"]) == ("GET /games", 102, {"503": 1, "no answer": 1})
    assert (games["median"], games["95"], games["slowest"]) == (0.051, 0.097, 30)
    assert (roll["failed"], roll["refused"]) == ({}, 1), "an API that says no to an action answers well"


def test_a_page_that_the_api_refuses_has_failed():
    assert crowd.failed("GET /orders/{order}", 404) == "404" and crowd.failed("POST /orders/", 429) == "429"
    assert crowd.failed("POST /orders/", 422) == "422", "the crowd asked for something that cannot be"
    assert crowd.failed("POST /orders/{order}/roll", 400) is None and crowd.failed("GET /games", 200) is None


def _step(people, **more):
    return {
        "people": people, "95": 0.1, "failed": 0, "notices": {"95": 0.2, "never": 0}, "live connections lost": 0, "processors": 0.5,
        "connections": crowd.POOL, "connections in use": 2.5,  # once a burst has opened them all, they stay open
        "the people were late": 0.01, "parts": _part("backend"), **more,
    }


def _part(name, **more):
    return {name: {"processors": 0.3, "of": 1.0, "memory": 200, "of_memory": 512, "died": False, "out of memory": False, **more}}


def test_it_says_how_many_it_takes_well_and_what_is_not_enough():
    well, why = crowd.what_it_takes([_step(25), _step(50), _step(100, parts=_part("backend", processors=0.98), **{"95": 0.8}), _step(200)])
    assert well == 50, "what comes after the first one that is not well does not count"
    assert "100" in why and "0.80 s" in why and "processor of backend" in why


@pytest.mark.parametrize("more, says", [
    ({"failed": 3}, "3 requests failed"), ({"notices": {"95": 2.5, "never": 0}}, "2.50 s"), ({"notices": {"95": 0.1, "never": 4}}, "4 notices"),
    ({"live connections lost": 2}, "2 live connections"),
    # No page notices it: the bot is of Discord
    ({"parts": _part("bot", died=True)}, "What is not enough: bot had to start again"),
    ({"parts": _part("bot", died=True, **{"out of memory": True})}, "What is not enough: bot ran out of memory"),
])
def test_it_is_not_well_with_what_fails_or_comes_late(more, says):
    well, why = crowd.what_it_takes([_step(25, **more)])
    assert well == 0 and says in why


@pytest.mark.parametrize("more, says", [({"broken": {"Traceback": 2, "Another": 1}}, "the day of 3 of them"), ({"the people were late": 0.7}, "0.70 s")])
@pytest.mark.parametrize("slow", [{}, {"95": 0.9}])
def test_what_was_of_the_program_says_nothing_of_the_server(more, says, slow):
    well, why = crowd.what_it_takes([_step(25), _step(50, **more, **slow)])
    assert well == 25 and says in why and "look at this program first" in why and "not enough" not in why


@pytest.mark.parametrize("more, says", [
    ({"processors": 1.95}, "the two processors"), ({"connections in use": 11.8}, "connections of the database"),
    ({"parts": _part("redis", memory=500)}, "memory of redis"), ({}, "nothing of the server was near its limit"),
])
def test_what_is_not_enough_is_what_is_nearest_to_its_limit(more, says):
    assert says in crowd.what_it_takes([_step(25, **{"95": 1}, **more)])[1]


def test_when_all_of_them_go_well_it_says_that_nobody_tried_more():
    well, why = crowd.what_it_takes([_step(25), _step(50)])
    assert well == 50 and "nobody tried with more" in why


@pytest.mark.parametrize("wrong, figures, is_right", [([], [], True), (["an order has two winners: 1"], [], False), ([], ["an order was paid twice: 1"], False)])
def test_what_was_wrong_is_said_at_the_end(wrong, figures, is_right):
    found = {"rolls": [_moment(wrong=wrong)], "figures before": [], "figures after": figures}
    says = crowd.in_plain_words(found)
    assert crowd.is_right(says) is is_right and all(one in " ".join(says) for one in (*wrong, *figures))


def _moment(wrong=(), slow=(), **more):
    return _step(55, groups={"the crowd": {"asked": 300, "95": 0.31, "failed": 2}}, **{"at once": {"boosters": 5, "wrong": wrong, "slow": slow}}, **more)


def test_a_moment_says_who_was_too_late_and_how_the_others_were_meanwhile():
    """That it is slow is not that it is wrong."""
    one = _moment(slow=["3 of 5 pressed in time, and it was over when the server got to them"], parts=_part("bot", died=True))
    says = crowd.in_plain_words({"rolls": [one], "the run": _moment(), "figures before": [], "figures after": []})
    roll, run, _ = says
    assert "3 of 5 pressed in time" in roll and "bot had to start again" in roll and "slow" not in run
    assert all("of the others, 95 of 100 answers took 0.31 s and 2 requests failed" in one for one in (roll, run))
    assert crowd.is_right(says)


def test_what_could_not_be_done_is_not_right_nor_wrong():
    """Nobody knows how a roll that did not begin would have ended."""
    one = _step(55, groups={}, **{"at once": {"boosters": 5, "not seen": "its customer could not order"}})
    roll, _ = crowd.in_plain_words({"rolls": [one], "figures before": [], "figures after": []})
    assert "NOT SEEN: its customer could not order" in roll and "WRONG" not in roll and "right" not in roll
    assert not crowd.is_right([roll])


# --------------------------------------------------------------------------- what is true after a roll and a run


LIST = [{"booster_id": "b", "roll_value": 90}, {"booster_id": "a", "roll_value": 40}, {"booster_id": "c", "roll_value": 7}]


def _roll(**other):
    """Three press, and it goes as it has to but for what is told here."""
    good = {"told": dict.fromkeys("abc", ""), "lists": [LIST] * 3, "order": {"booster_id": "b"}, "won": {"a": False, "b": True, "c": False}, "deaf": 0}
    return crowd.wrong_in_a_roll(**good | other)


def test_a_roll_that_went_well():
    assert _roll() == ([], [])


@pytest.mark.parametrize("other, says", [
    ({"told": {"a": "", "b": "", "c": "You are not in the server"}, "lists": [LIST[:2]] * 3}, "1 could not roll: You are not in the server"),
    ({"lists": [LIST[:2]] * 3}, "1 were given a number that is not in the list"),
    ({"told": {"a": "", "b": "", "c": "The roll has ended"}}, "1 are in the list, and they were told"),
    ({"lists": [[*LIST, LIST[2]]] * 3}, "twice in the list"),
    ({"lists": [LIST, LIST, [LIST[0], LIST[2], LIST[1]]]}, "not everybody reads the same list"),
    ({"order": {"booster_id": "a"}, "won": {"a": True, "b": False, "c": False}}, "highest number"),
    ({"lists": [[LIST[1], LIST[0], LIST[2]]] * 3, "order": {"booster_id": "a"}, "won": {"a": True, "b": False, "c": False}}, "highest number"),
    ({"won": {"a": True, "b": True, "c": False}}, "2 boosters read that they won it"),
    ({"won": {"a": False, "b": False, "c": False}}, "0 boosters read that they won it"),
    ({"deaf": 1}, "1 did not hear the end"),
])
def test_what_is_wrong_after_a_roll_is_found(other, says):
    wrong, _ = _roll(**other)
    assert len(wrong) == 1 and says in wrong[0], wrong


@pytest.mark.parametrize("other, says", [
    ({"told": {"a": "", "b": "", "c": "The roll has ended"}, "lists": [LIST[:2]] * 3}, "1 of 3 pressed in time"),
    ({"told": {"a": "", "b": "", "c": crowd.FAILED}}, "1 of 3 had no answer"),
    ({"told": {"a": "", "b": "", "c": crowd.FAILED}, "lists": [LIST[:2]] * 3}, "1 of 3 had no answer"),
    ({"lists": [None, LIST, LIST]}, "1 pages did not say"), ({"lists": [None] * 3}, "3 pages did not say"), ({"order": None}, "1 pages did not say"),
    ({"won": {"a": False, "b": None, "c": False}}, "1 pages did not say"),
])
def test_a_server_that_is_slow_for_a_roll_is_not_one_that_is_wrong(other, says):
    wrong, slow = _roll(**other)
    assert wrong == [] and len(slow) == 1 and says in slow[0], (wrong, slow)


def test_the_api_says_it_with_these_words_to_whoever_rolls_after_the_end():
    source = inspect.getsource(roll_service.add_roll)
    assert all(f'"{one}"' in source for one in crowd.IT_WAS_OVER)


def _run(**other):
    """Four want the two seats of a run."""
    good = {"seats": 2, "many": 4, "ordered": 4, "pages": ["confirmed", "", "confirmed", ""], "left": 0, "failures": 0}
    return crowd.wrong_in_a_run(**good | other)


def test_a_run_that_went_well():
    assert _run() == ([], [])
    assert _run(many=1, ordered=1, pages=["confirmed"], left=1) == ([], []), "nobody wanted the other seat"


@pytest.mark.parametrize("other, says", [
    ({"ordered": 1, "pages": ["confirmed", "", "", ""], "left": 1}, "only 1 could order a seat"),
    ({"pages": ["confirmed"] * 3 + [""], "left": -1}, "3 have a seat, and there are 2"),
    ({"pages": ["confirmed", "", "", ""], "left": 1}, "1 have a seat, of 2"),
    ({"left": 1}, "the page says that 1 are left"),
    ({"pages": ["confirmed", "pending", "confirmed", ""]}, "1 payments were left without an answer"),
])
def test_what_is_wrong_after_a_run_is_found(other, says):
    wrong, slow = _run(**other)
    assert len(wrong) == 1 and says in wrong[0] and not slow, (wrong, slow)


@pytest.mark.parametrize("other, says", [
    ({"failures": 3, "ordered": 1, "pages": ["confirmed", "", "", ""], "left": 1}, "only 1 could order"),
    ({"failures": 1, "pages": ["confirmed", "pending", "", ""], "left": 1}, "1 have a seat, of 2"),
    ({"pages": ["confirmed", None, "", ""]}, "1 pages did not say"), ({"left": None}, "1 pages did not say"),
])
def test_a_server_that_did_not_answer_all_of_a_run_is_not_one_that_is_wrong(other, says):
    wrong, slow = _run(**other)
    assert wrong == [] and says in slow[0], (wrong, slow)


def test_more_seats_than_there_are_is_wrong_however_slow_it_is():
    assert _run(failures=9, pages=["confirmed"] * 3 + [None], left=None)[0]


# ------------------------------------------------------------------------------------- what an open page does


class Page:
    def __init__(self, kind):
        self.kind = kind


def test_a_notice_is_timed_until_each_page_that_has_to_hear_it():
    notices, one, other, gone = crowd.Notices(), *map(Page, ("booster", "admin", "advertiser"))
    notices.said("order_update", "1", {one, other, gone})
    taken_back = notices.said("order_update", "2", {one})
    notices.was_not(taken_back)  # the API said no: there is nothing to hear
    notices.gone(gone)  # their connection was lost, which is counted apart
    for page, kind, order in ((one, "order_update", "1"), (one, "order_update", "1"), (other, "step_update", "1"), (other, "order_update", "3")):
        notices.heard(page, kind, order)
    found = notices.summary()
    assert (found["heard"], found["never"]) == (1, 0), "the other one still has time"
    assert 0 <= found["95"] < 1

    (since, pages), = notices.waiting["order_update", "1"]
    notices.waiting["order_update", "1"] = [(since - notices.LATE - 1, pages)]
    notices.heard(other, "order_update", "1")  # of something else: that one did not come in time
    found = notices.summary()
    assert (found["heard"], found["never"], found["which"]) == (1, 1, {"order_update to admin": 1})


@pytest_asyncio.fixture(loop_scope="session")
async def booster():
    """One with an open page and no server: what they ask for is in `asked`, and the answers are in `says`."""
    one, = crowd.Crowd([{"kind": "booster", "id": "me", "discord_id": "1", "token": "old", "refresh": "once"}]).people
    one.asked, one.says = [], {}

    async def send(route, body=None, **where):
        one.asked.append(route)
        return one.says.get(route, [])
    one.really_sends, one.send = one.send, send
    yield one
    await one.leave()


@pytest.mark.asyncio(loop_scope="session")
async def test_an_open_page_reads_again_what_a_notice_says_once_for_many(booster):
    await booster.open("an open roll")
    booster.asked.clear()
    booster.crowd.notices.said("order_update", "7", {booster})
    booster.hear({"type": "order_update", "data": {"id": "7", "status": "rolling"}})  # the bot opened it, and nobody waits for that
    assert booster.crowd.notices.took == []
    for _ in range(3):
        booster.hear({"type": "order_update", "data": {"id": "7", "status": "confirmed"}})
    assert len(booster.crowd.notices.took) == 1 and "7" in booster.ends
    await _settles(booster)
    assert sorted(booster.asked) == ["GET /orders/assigned", "GET /orders/queue", "GET /orders/rolling/active"]


async def _settles(page) -> None:
    while page.refreshing:
        await asyncio.gather(*page.refreshing.values())


@pytest.mark.asyncio(loop_scope="session")
async def test_what_is_of_everybody_waits_and_what_is_theirs_reads_it_too(booster, monkeypatch):
    monkeypatch.setattr(crowd.random, "random", lambda: 0.2)
    await booster.open("an open roll")
    booster.asked.clear()
    for lists in (["queue"], [], ["queue", "rolls"]):
        booster.hear({"type": "order_update", "data": {"order_id": "9", "lists": lists}})
    await asyncio.sleep(0.15)
    assert booster.asked == [], "a third of a second, by chance"
    await _settles(booster)
    assert sorted(booster.asked) == ["GET /orders/queue", "GET /orders/rolling/active"]

    booster.asked.clear()
    booster.hear({"type": "order_update", "data": {"order_id": "9", "lists": ["queue"]}})  # two seconds since the last time
    booster.hear({"type": "order_update", "data": {"order_id": "1", "lists": [], "yours": True}})
    await asyncio.sleep(0.15)
    assert sorted(booster.asked) == ["GET /orders/assigned", "GET /orders/queue", "GET /orders/rolling/active"]
    await _settles(booster)
    assert len(booster.asked) == 3, "the queue is read once"


@pytest.mark.asyncio(loop_scope="session")
async def test_a_list_of_rolls_that_was_on_its_way_when_somebody_rolled_is_read_again(booster, monkeypatch):
    monkeypatch.setattr(crowd.random, "random", lambda: 0.0)
    booster.says["GET /orders/rolling/active"] = [{"id": "9", "roll_count": 2}]
    await booster.open("queue")
    booster.asked.clear()
    somebody_rolled = {"type": "rolling_update", "data": {"order_id": "9", "rolls": 3}}
    booster.hear(somebody_rolled)
    await _settles(booster)
    assert booster.asked == [], "the list only says how many, and the notice says it"
    booster.reading["rolling-orders"] += 1
    booster.hear(somebody_rolled)
    await _settles(booster)
    assert booster.asked == ["GET /orders/rolling/active"]


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("before, says", [
    ([{"id": "9", "roll_count": 0}], {}), ([], {}), (None, {}), ([{"id": "9", "roll_count": 3}], {"lists": ["rolls"]}),
])
async def test_the_first_roll_brings_the_end_near_and_only_the_list_has_it(booster, monkeypatch, before, says):
    """Whoever looks at that roll reads it at once, and the others a moment later. Also a page that does not have it, whose list failed, or that still
    has the rolls of the round before: the notice says that the list has changed."""
    monkeypatch.setattr(crowd.random, "random", lambda: 0.2)
    booster.says["GET /orders/rolling/active"] = before
    await booster.open("an open roll")
    booster.last["rolling-orders"] = before
    booster.asked.clear()
    somebody_rolled = {"type": "rolling_update", "data": {"order_id": "9", "rolls": 1, **says}}
    booster.hear(somebody_rolled)
    await asyncio.sleep(0.15)
    assert booster.asked == []
    await _settles(booster)
    assert booster.asked == ["GET /orders/rolling/active"]

    booster.asked.clear()
    booster.known["order"] = "9"
    booster.hear(somebody_rolled)
    await asyncio.sleep(0.15)
    assert sorted(booster.asked) == ["GET /orders/rolling/active", "GET /orders/{order}/rolls"]


@pytest.mark.asyncio(loop_scope="session")
async def test_a_page_asks_by_itself_once_a_minute_while_it_hears_the_notices_and_more_often_without_them(booster, monkeypatch):
    slept = []

    async def sleep(seconds):
        slept.append(seconds)
        if len(slept) > 12:
            raise asyncio.CancelledError
    monkeypatch.setattr(crowd.asyncio, "sleep", sleep)
    ask = next(ask for ask in crowd.PAGES["queue"] if ask.key == "rolling-orders")
    for is_connected, times in ((True, 2), (False, 12)):
        slept.clear()
        booster.asked.clear()
        booster.crowd.connected = {booster} if is_connected else set()
        with pytest.raises(asyncio.CancelledError):
            await booster._again(ask)
        assert {*slept} == {10} and len(booster.asked) == times, (is_connected, slept)


@pytest.mark.asyncio(loop_scope="session")
async def test_what_a_page_read_before_the_server_took_it_is_read_again_soon(booster, monkeypatch):
    slept, read, reads = [], [], booster._read

    async def sleep(seconds):
        slept.append(seconds)
        if len(slept) > 12:
            raise asyncio.CancelledError

    async def counted(ask):
        read.append(sum(slept))
        return await reads(ask)
    ask = next(ask for ask in crowd.PAGES["queue"] if ask.key == "rolling-orders")
    await booster._read(ask)
    booster.crowd.connected, booster.taken_at = {booster}, crowd.time.monotonic()
    monkeypatch.setattr(crowd.asyncio, "sleep", sleep)
    monkeypatch.setattr(crowd, "ON_ITS_WAY", 0)
    monkeypatch.setattr(booster, "_read", counted)
    with pytest.raises(asyncio.CancelledError):
        await booster._again(ask)
    assert read == [10, 70], "after ten seconds, and then once a minute"


def test_the_payouts_are_asked_for_often_also_with_the_live_connection():
    """One that another admin sends is not told to this one (BoosterPaysTab.tsx)."""
    assert {ask.every for ask in crowd.PAGES["payouts"]} == {10}


@pytest.mark.asyncio(loop_scope="session")
async def test_a_page_whose_connection_comes_back_reads_all_that_it_shows(booster, monkeypatch):
    monkeypatch.setattr(crowd.random, "random", lambda: 0.1)
    await booster.open("earnings")
    booster.asked.clear()
    booster.comes_back()
    await asyncio.sleep(0.3)
    assert booster.asked == [], "half a second, by chance: all of them come back at the same moment"
    await _settles(booster)
    assert {"GET /orders/my-earnings", "GET /orders/queue", "GET /booster-payments/my-payments", "GET /notifications/unread-count"} <= {*booster.asked}


@pytest.mark.asyncio(loop_scope="session")
async def test_the_page_that_shows_a_list_repeats_it_and_the_menu_does_not(booster):
    """As the website does: of these three lists, the menu only shows how many there are."""
    every = lambda: {route: ask.every for route, (ask, _) in booster.asks.items()}  # noqa: E731
    lists = {"GET /orders/rolling/active", "GET /orders/queue", "GET /orders/assigned"}
    await booster.open("earnings")
    assert {every()[route] for route in lists} == {0} and every()["GET /booster/raids"] == 30
    booster.asked.clear()
    await booster.open("queue")
    assert (every()["GET /orders/rolling/active"], every()["GET /orders/queue"], every()["GET /orders/assigned"]) == (60, 60, 0)
    assert "GET /orders/queue" in booster.asked, "a page that opens reads what it shows, also what the menu has"
    await booster.open("earnings")
    assert {every()[route] for route in lists} == {0} and "GET /orders/recommended" not in every()


@pytest.mark.asyncio(loop_scope="session")
async def test_nobody_rolls_for_an_order_that_is_kept_for_the_ones_who_press_at_once(booster):
    """The first roll starts the seconds that it has."""
    booster.crowd.hurry, booster.last["rolling-orders"] = 0, [{"id": "kept"}, {"id": "free"}]
    booster.crowd.kept.add("kept")
    await booster.roll()
    await booster.roll()
    assert booster.rolled == {"free"} and booster.asked.count(crowd.ROLL) == 1


@pytest.mark.asyncio(loop_scope="session")
async def test_a_session_that_is_over_is_renewed_once_for_all_that_a_page_asks(booster, monkeypatch):
    """What renews it is for one use, as in the API."""
    renewed = []

    async def answers(method, url, headers=None, json=None, **_):
        await asyncio.sleep(0)
        if url.endswith("/auth/refresh"):
            renewed.append(json["refresh_token"])
            is_good = json["refresh_token"] == "once" and renewed.count("once") == 1
            return httpx.Response(200 if is_good else 401, json={"access_token": "new", "refresh_token": "another"}), 0.01
        return httpx.Response(200 if method == "OPTIONS" or headers["Authorization"] == "Bearer new" else 401, json={"detail": "It is over"}), 0.01
    monkeypatch.setattr(booster, "_answer", answers)
    found = await asyncio.gather(*(booster.really_sends("GET /orders/queue") for _ in range(7)))
    assert None not in found and renewed == ["once"] and booster.crowd.failures("the crowd") == 0


@pytest.mark.asyncio(loop_scope="session")
async def test_why_an_order_could_not_be_rolled_for_is_kept(booster, monkeypatch):
    for answer, why in ((httpx.Response(400, json={"detail": "The roll has ended"}), "The roll has ended"), (httpx.Response(503), crowd.FAILED), (None, crowd.FAILED)):
        async def answers(method, url, **_):
            return answer, 0.01
        monkeypatch.setattr(booster, "_answer", answers)
        assert await booster.really_sends(crowd.ROLL, {"role": "mdps"}, order="7") is None
        assert booster.refused[crowd.ROLL, "7"] == why


@pytest.mark.asyncio(loop_scope="session")
async def test_a_page_that_did_not_answer_is_asked_again():
    answers = [None, None, []]

    async def reads():
        return answers.pop(0)
    assert await crowd._surely(reads, every=0) == []
    answers[:] = [None] * 5
    assert await crowd._surely(reads, every=0) is None and len(answers) == 1


# ------------------------------------------------------------------------- what cannot begin, and a part that falls


@pytest_asyncio.fixture(loop_scope="session")
async def some(monkeypatch):
    """Who rolls, who buys and who confirms, with a server that answers nothing good."""
    everybody = crowd.Crowd([{"kind": kind, "id": kind, "discord_id": "1", "token": "one", "group": "at once"} for kind in ("booster", "customer", "admin")])

    async def come(people):
        pass

    async def answers(method, url, **_):
        return httpx.Response(502), 0.01
    real = asyncio.sleep

    async def sleep(seconds):
        await real(0)
    monkeypatch.setattr(crowd, "_come", come)
    monkeypatch.setattr(crowd.asyncio, "sleep", sleep)
    for one in everybody.people:
        monkeypatch.setattr(one, "_answer", answers)
    yield everybody, {one.kind: [one] for one in everybody.people}
    for one in everybody.people:
        await one.leave()


@pytest.mark.asyncio(loop_scope="session")
async def test_a_roll_without_an_order_and_a_run_without_its_form_were_not_seen(some):
    everybody, people = some
    roll, run = await crowd.a_roll(everybody, people, 1), await crowd.a_run(everybody, people, 2)
    assert "could not order" in roll["not seen"] and "502" in roll["not seen"] and "wrong" not in roll
    assert "502" in run["not seen"] and "wrong" not in run
    assert len([route for route, _, status in everybody.answers["at once"] if route == "GET /admin/raids/form" and status == 502]) == 4, "it is asked again"


@pytest.mark.asyncio(loop_scope="session")
async def test_an_error_of_this_program_in_a_roll_is_of_this_program(monkeypatch):
    async def breaks(*_):
        raise KeyError("order")
    monkeypatch.setattr(crowd, "a_roll", breaks)
    monkeypatch.setattr(crowd.Notices, "LATE", -0.5)
    found = await crowd.crowd_of({"people": [], "seconds": 0, "at once": ["roll", 1]})
    assert "not seen" in found["at once"] and "wrong" not in found["at once"]
    (error, times), = found["broken"].items()
    assert "KeyError: 'order'" in error and times == 1


class Docker:
    """The server of local/server_check.py, which writes down what it is asked for."""

    def __init__(self, files):
        self.files, self.env, self.asked = files, {}, []
        (files / "Caddyfile").write_text("{\n\tservers {\n\t}\n}\n")

    def compose(self, *command, **_):
        self.asked.append(" ".join(command))
        return json.dumps({"asked": 3}) if "crowd" in command else ""


@pytest.mark.parametrize("parts, falls", [
    (_part("backend") | _part("proxy", died=True, **{"out of memory": True}) | _part("bot", died=True), ["proxy", "bot"]),
    (_part("db", **{"out of memory": True}), ["db"]), (_part("backend"), []),
])
def test_a_part_that_falls_is_raised_before_what_comes_next(tmp_path, monkeypatch, capsys, parts, falls):
    """If not, all that comes after is of a server without it. It starts with swap again, where this program is who forbids it."""
    server, said = Docker(tmp_path), []
    monkeypatch.setattr(crowd.os, "cpu_count", lambda: 8)
    monkeypatch.setitem(sys.modules, "server_check", types.SimpleNamespace(say=print))
    measured = crowd.Measured(server)
    monkeypatch.setattr(crowd, "Watch", lambda _: types.SimpleNamespace(
        start=lambda: None, over=asyncio.Event(), join=lambda _: None, summary=lambda: {"parts": parts}))
    monkeypatch.setattr(measured, "python", lambda *_: [])
    monkeypatch.setattr(measured, "ask", lambda *_: "")
    monkeypatch.setattr(measured, "is_without_swap", lambda: said.append("swap") or True)
    monkeypatch.setattr(measured, "slowest", lambda _: said.append("questions") or [])
    found = measured.send({"visitor": 2}, 1)
    assert found["asked"] == 3 and found["parts"] == parts
    raised = [one for one in server.asked if not one.startswith("run")]
    assert raised == ([f"restart {' '.join(falls)}", "up -d --wait --no-recreate"] if falls else []), raised
    assert said == [*["swap"] * bool(falls), "questions"], "the database can be the one that fell"
    told = capsys.readouterr().out
    assert all(one in told for one in falls)


def test_how_a_part_fell_is_known_also_when_it_does_not_start_again(tmp_path, monkeypatch):
    """It was down before this step and it is down after it: the next one tries again."""
    server, parts = Docker(tmp_path), {"a": "db", "b": "bot", "c": "proxy"}
    states = {"a": ("one", True), "b": ("one", True), "c": ("one", False)}
    server.run = lambda *_: json.dumps([{"Id": one, "RestartCount": 0, "State": dict(zip(("StartedAt", "Running"), states[one]))} for one in parts])
    monkeypatch.setattr(crowd.os, "cpu_count", lambda: 8)
    measured = crowd.Measured(server)
    measured.limits = {name: {"id": one, "of": 1, "of_memory": 64} for one, name in parts.items()}
    watch = crowd.Watch(measured)
    states["b"] = ("another", True)
    found = watch.summary()
    assert {name: part["died"] for name, part in found["parts"].items()} == {"db": False, "bot": True, "proxy": True}

    def does_not(_):
        raise SystemExit("unhealthy")
    monkeypatch.setattr(crowd, "Watch", lambda _: types.SimpleNamespace(start=lambda: None, over=asyncio.Event(), join=lambda _: None, summary=lambda: found))
    monkeypatch.setattr(measured, "python", lambda *_: [])
    monkeypatch.setattr(measured, "ask", lambda *_: "")
    monkeypatch.setattr(measured, "raise_again", does_not)
    step = measured.send({"visitor": 2}, 1)
    assert step["parts"] == found["parts"] and step["questions"] == []


def test_who_stops_it_stops_it_also_between_two_steps(tmp_path, monkeypatch):
    """What did not start again is said, and it goes on. Ctrl+C at that moment ends with the same exception."""
    monkeypatch.setattr(crowd.os, "cpu_count", lambda: 8)
    handlers, measured = {}, crowd.Measured(Docker(tmp_path))
    monkeypatch.setattr(crowd.signal, "signal", handlers.__setitem__)
    monkeypatch.setattr(sys, "argv", ["crowd_check.py", "--file", str(tmp_path / "found.json")])
    monkeypatch.setattr(crowd, "Watch", lambda _: types.SimpleNamespace(
        start=lambda: None, over=asyncio.Event(), join=lambda _: None, summary=lambda: {"parts": _part("backend")}))
    monkeypatch.setattr(measured, "python", lambda *_: [])
    monkeypatch.setattr(measured, "ask", lambda *_: "")
    monkeypatch.setattr(measured, "slowest", lambda _: handlers[signal.SIGINT]())
    went_on = []
    monkeypatch.setattr(crowd, "measure", lambda *_: went_on.append(measured.send({"visitor": 2}, 1)))
    with pytest.raises(SystemExit, match="Stopped"):
        crowd.main()
    assert went_on == []


PLAN = {"Plan": {"Node Type": "Nested Loop", "Plans": [
    {"Node Type": "Index Scan", "Relation Name": "orders", "Index Name": "orders_pkey"},
    {"Node Type": "Gather", "Plans": [{"Node Type": "Seq Scan", "Relation Name": "audit_logs", "Filter": "((resource_id)::text = '1'::text)"}]},
    {"Node Type": "Seq Scan", "Relation Name": "games", "Filter": "is_active"}, {"Node Type": "Seq Scan", "Relation Name": "order_rolls"},
]}}


def test_a_question_that_looks_for_something_in_a_whole_table_is_found():
    """Not one of a table with a few lines, nor one that wants all of them."""
    assert crowd.whole_tables(PLAN, {"orders": 5000, "audit_logs": 50_000, "games": 3, "order_rolls": 20_000}) == [
        ("audit_logs", "((resource_id)::text = '1'::text)")]


def test_two_questions_that_only_look_for_another_thing_are_the_same_one():
    one = "SELECT id FROM orders WHERE status = 'PENDING' AND id IN ($1::UUID, $2::UUID, $3::UUID)\n LIMIT 20"
    assert crowd.without_values(one) == crowd.without_values("SELECT id FROM orders WHERE status = $1 AND id IN ($2::UUID) LIMIT $3")
    assert crowd.without_values(one) != crowd.without_values("SELECT id FROM orders WHERE status = $1 LIMIT $2")


def test_the_plans_are_read_from_the_log_of_the_database():
    log = "\n".join([
        "2027-01-01 10:00:00 UTC [12] LOG:  checkpoint starting: time",
        "2027-01-01 10:00:00 UTC [40] LOG:  duration: 312.5 ms  plan:",
        *("\t" + line for line in json.dumps({"Query Text": "SELECT 1\n  FROM audit_logs", **PLAN}, indent=2).split("\n")),
        "2027-01-01 10:00:00 UTC [41] LOG:  duration: 3.5 ms  plan:", "\t{ cut in the middl",
        "2027-01-01 10:00:01 UTC [12] LOG:  checkpoint complete",
    ])
    (seconds, question, plan), = crowd.plans_in(log)
    assert (seconds, question) == (0.3125, "SELECT 1 FROM audit_logs") and plan["Plan"] == PLAN["Plan"]


# ------------------------------------------------------------------------------------- the data of a year


@pytest_asyncio.fixture(loop_scope="session")
async def year(db_session):
    """A hundredth of a year, in a database that has the settings that a real one gets from its migrations."""
    db_session.add_all([
        *(CustomerMilestoneConfig(milestone=name, label=name, order_threshold=orders, reward_type="bonus_gold" if gold else "recognition", reward_value=gold)
          for name, orders, gold in (("first_order", 1, 0), ("fifth_order", 2, 500), ("tenth_order", 4, 1000))),
        *(CustomerLoyaltyTierConfig(tier_level=name, display_name=name, min_completed_orders=orders, discount_percentage=off, color="#CD7F32", sort_order=place)
          for place, (name, orders, off) in enumerate((("bronze", 0, 0), ("silver", 3, 5), ("gold", 9, 10)))),
    ])
    made = await crowd.fill_year(db_session, 0.01, {"admin": 2, "booster": 12, "advertiser": 2})
    return db_session, made


@pytest.mark.asyncio(loop_scope="session")
async def test_a_year_has_some_of_everything_and_its_figures_are_right(year):
    db, made = year
    assert made["orders"] == 50 and made["boosters"] == 12 and made["raid runs"] >= 1, made
    assert await crowd.wrong_figures(db) == []
    for status in OrderStatus:
        if status != OrderStatus.ROLLING:  # the bot opens the rolls
            assert await db.scalar(select(func.count()).where(Order.status == status)), status
    for model in (Review, OrderRoll, Transaction, BoosterPayment, AdvertiserPayment, AuditLog, Affiliate):
        assert await db.scalar(select(func.count()).select_from(model)), model
    assert await db.scalar(select(func.sum(User.loyalty_balance))) and await db.scalar(select(func.sum(Affiliate.available_balance)))
    # The next order of the app takes the next number
    assert await db.scalar(text("SELECT nextval('order_number_seq')")) > int((await db.scalar(select(func.max(Order.order_number))))[4:])


async def _one(db, *which):
    return (await db.scalars(select(Order).where(*which).limit(1))).one()


async def _another_average(db):
    who = await db.scalar(select(User.id).where(User.average_rating.is_not(None)).limit(1))
    await db.execute(update(User).where(User.id == who).values(average_rating=1.23))


async def _an_average_of_nobody(db):
    who = await db.scalar(select(Review.booster_id).limit(1))
    await db.execute(update(User).where(User.id == who).values(average_rating=None))


async def _one_order_more(db):
    who = await db.scalar(select(User.id).where(User.total_completed > 0).limit(1))
    await db.execute(update(User).where(User.id == who).values(total_completed=User.total_completed + 1))


async def _gold_from_nowhere(db):
    await db.execute(update(User).where(User.discord_id == crowd.discord_id("customer", 0)).values(loyalty_balance=User.loyalty_balance + 1))


async def _an_affiliate_with_more(db):
    await db.execute(update(Affiliate).values(available_balance=Affiliate.available_balance + 1))


async def _an_advertiser_with_more(db):
    await db.execute(update(User).where(User.total_advertised_gold > 0).values(total_advertised_gold=User.total_advertised_gold - 1))


async def _a_seat_too_many(db):
    run = await db.scalar(select(Order.raid_run_id).where(Order.raid_run_id.is_not(None), Order.status == OrderStatus.COMPLETED).limit(1))
    await db.execute(update(RaidRun).where(RaidRun.id == run).values(seats=1))


async def _paid_twice(db):
    order = await _one(db, Order.status == OrderStatus.COMPLETED, Order.gold_paid > 0)
    order.gold_paid *= 2
    db.add(Transaction(order_id=order.id, type="PAYMENT", gold_amount=order.total_gold, character_received="Bank", realm_received="Silvermoon"))


async def _gold_without_its_line(db):
    order = await _one(db, Order.status == OrderStatus.COMPLETED, Order.gold_paid > 0)
    await db.execute(update(Transaction).where(Transaction.order_id == order.id, Transaction.type == "PAYMENT").values(gold_amount=1))


async def _paid_and_it_waits_for_its_gold(db):
    order = await _one(db, Order.status == OrderStatus.IN_PROGRESS, Order.gold_paid > 0)
    await db.execute(text("DELETE FROM transactions WHERE order_id = :one AND type = 'PAYMENT'"), {"one": order.id})
    order.gold_paid = 0


async def _two_winners(db):
    order = await _one(db, Order.roll_winner_id.is_not(None), Order.required_boosters == 1)
    other = await db.scalar(select(User.id).where(User.roles.contains(["booster"]), User.id != order.booster_id).limit(1))
    db.add(OrderBooster(order_id=order.id, booster_id=other, role=BoosterRole.LEAD, status="COMPLETED"))


async def _a_winner_with_a_lower_number(db):
    order = await _one(db, Order.roll_winner_id.is_not(None))
    await db.execute(update(OrderRoll).where(OrderRoll.order_id == order.id, OrderRoll.booster_id == order.roll_winner_id).values(roll_value=0))


async def _two_numbers_for_one(db):
    roll = (await db.scalars(select(OrderRoll).limit(1))).one()
    db.add(OrderRoll(order_id=roll.order_id, booster_id=roll.booster_id, roll_value=1))


async def _a_payout_of_more(db):
    await db.execute(update(BoosterPayment).values(amount=BoosterPayment.amount + 1))


async def _the_same_place_in_two_payouts(db):
    paid = (await db.scalars(select(BoosterPayment).limit(1))).one()
    db.add(BoosterPayment(booster_id=paid.booster_id, admin_id=paid.admin_id, amount=paid.amount, status=paid.status, order_ids=paid.order_ids))


async def _a_place_paid_by_nobody(db):
    await db.execute(update(OrderBooster).where(OrderBooster.status == "COMPLETED").values(payment_status=PaymentStatus.PAID))


async def _a_place_that_was_paid_and_is_owed_again(db):
    await db.execute(update(OrderBooster).where(OrderBooster.payment_status == PaymentStatus.PAID).values(payment_status=PaymentStatus.UNPAID))


async def _more_sold_than_there_is(db):
    await db.execute(update(RaidRunPrice).where(RaidRunPrice.kind == "seat").values(max_sold=1))


async def _a_booster_who_earns_more_than_it_costs(db):
    order = await _one(db, Order.status == OrderStatus.COMPLETED, Order.raid_run_id.is_(None))
    await db.execute(update(OrderBooster).where(OrderBooster.order_id == order.id).values(payout_amount=order.booster_pay_base + 1))


BROKEN = [
    (_another_average, "the average of a booster"), (_an_average_of_nobody, "the average of a booster"), (_one_order_more, "how many orders a booster completed"),
    (_gold_from_nowhere, "the balance of a customer"), (_an_affiliate_with_more, "the balance of an affiliate"),
    (_an_advertiser_with_more, "the gold that an advertiser brought"), (_a_seat_too_many, "more seats than places"), (_paid_twice, "paid twice"),
    (_gold_without_its_line, "the gold of an order"), (_paid_and_it_waits_for_its_gold, "somebody does it, and nobody paid it"),
    (_two_winners, "two winners"), (_a_winner_with_a_lower_number, "the winner of a roll"), (_two_numbers_for_one, "two numbers in the same roll"),
    (_a_payout_of_more, "what a payout pays"), (_the_same_place_in_two_payouts, "paid in two payouts"), (_a_place_paid_by_nobody, "no payout of it"),
    (_a_place_that_was_paid_and_is_owed_again, "no payout of it"), (_more_sold_than_there_is, "sold more of something than it has"),
    (_a_booster_who_earns_more_than_it_costs, "earn more than it costs"),
]


def test_each_figure_that_is_looked_at_is_broken_once_here():
    assert [what for what in crowd.figures_that_differ() if not any(says in what for _, says in BROKEN)] == []


@pytest.mark.asyncio(loop_scope="session")
async def test_a_figure_that_is_broken_is_found(year):
    """One after another, over the same year."""
    db, _ = year
    for breaks, says in BROKEN:
        before = await db.begin_nested()
        await breaks(db)
        await db.flush()
        found = await crowd.wrong_figures(db)
        assert any(says in one for one in found), (breaks.__name__, found)
        await before.rollback()
        db.expire_all()
    assert await crowd.wrong_figures(db) == [], "each one was put back"


# ------------------------------------------------------------------------------------------- what they do


class OneAtATime(httpx.AsyncBaseTransport):
    """The app, for pages that ask for everything at once: the session of a test is one."""

    def __init__(self, app):
        self.app, self.turn = httpx.ASGITransport(app=app), asyncio.Lock()

    async def handle_async_request(self, request):
        async with self.turn:
            return await self.app.handle_async_request(request)


@pytest.mark.asyncio(loop_scope="session")
async def test_what_each_one_does_gets_to_its_end(year, test_app, bot_client, monkeypatch):
    """An order from the shop to its review and its payout, and another one that an advertiser books, collects and hands over: with what the people
    of the crowd do, and nothing else but the bot that opens the roll."""
    db, _ = year
    monkeypatch.setattr(crowd.random, "random", lambda: 0.0)  # whoever can collect what they book, does
    kinds = ("customer", "booster", "advertiser", "admin")
    ids = dict((await db.execute(select(User.discord_id, User.id))).all())
    everybody = crowd.Crowd([{
        "kind": kind, "discord_id": (who := crowd.discord_id(kind, 0)), "id": str(ids[who]), "token": make_token(who),
    } for kind in kinds])
    everybody.hurry, turns = 0, OneAtATime(test_app)
    for one in everybody.people:
        one.browser = httpx.AsyncClient(transport=turns, headers=one.address | {"X-Forwarded-Proto": "https"})
    customer, booster, advertiser, admin = everybody.people

    async def status(order: str) -> str:
        return (await admin.send("GET /orders/{order}", order=order))["status"]

    try:
        await customer.open("shop")
        await customer.open("order window")
        await customer.order()
        order, number = customer.known["order"], customer.known["number"]
        await customer.open("my order")
        await customer.pay()
        await admin.confirm_it(order)
        assert await status(order) == "confirmed"
        assert (await bot_client.post(f"/bot/orders/{number}/start-roll", json={"roll_duration_minutes": 60})).status_code == 200
        await booster.open("queue")
        await booster.roll()
        await admin.send("POST /orders/{order}/end-roll", order=order)
        await booster.open("their orders")
        await booster.accept()
        assert await status(order) == "in_progress"
        for _ in range(60):  # they can have others of the year, and each time they choose one
            await booster.open("their orders")
            await booster.work()
            if await status(order) == "completed":
                break
        assert await status(order) == "completed"
        await customer.open("my orders")
        await customer.review()
        await admin.pay_booster()
        await booster.collect()

        await advertiser.open("booked")
        await advertiser.open("book")
        await advertiser.book_order()
        booked = advertiser.known["order"]
        for page in ("booked", "booked"):  # first they say that they have the gold, and then that they handed it over
            await advertiser.open(page)
            await advertiser.hand_over()
        await admin.open("gold with advertisers")
        await admin.write_down()
        assert await status(booked) == "confirmed"
        await admin.confirm()  # one of the year, whose customer says that they sent it
    finally:
        for one in everybody.people:
            await one.leave()
    done = {*everybody.did}
    assert done == {
        "POST /orders/", "POST /orders/{order}/submit-payment", "POST /admin/orders/{order}/confirm-payment", "POST /orders/{order}/roll",
        "POST /orders/{order}/accept-assignment", "PATCH /orders/{order}/tracking", "POST /orders/{order}/complete", "POST /customer/reviews",
        "POST /booster-payments/{payment}/mark-sent", "POST /booster-payments/confirm", "POST /advertiser/orders", "POST /orders/{order}/handed-over",
        "POST /transactions",
    }, everybody.why
    assert not [(route, status) for some in everybody.answers.values() for route, _, status in some if crowd.failed(route, status) and not route.startswith("OPTIONS")]
    assert await crowd.wrong_figures(db) == []


# --------------------------------------------------------------------------- what the year showed in the database


@pytest.mark.parametrize("index, question", [
    # Each roll asks who changed the price or the team of its order, while the others wait for that order
    ("ix_audit_logs_resource_id", "SELECT user_id, details FROM audit_logs WHERE action = 'order_price_set' AND resource_id = '1' ORDER BY created_at"),
    # The bell of every page that is open, each half minute
    ("ix_notifications_user_id", "SELECT count(*) FROM notifications WHERE user_id = '00000000-0000-0000-0000-000000000000' AND is_read = false"),
    # Each page of an order that is open, when its booster writes how it goes
    ("ix_order_progress_order_id", "SELECT message FROM order_progress WHERE order_id = '00000000-0000-0000-0000-000000000000' ORDER BY created_at"),
])
@pytest.mark.asyncio(loop_scope="session")
async def test_what_is_asked_often_does_not_read_a_whole_table(db_session, index, question):
    await db_session.execute(text("SET LOCAL enable_seqscan = off"))  # the table of a test is so small that it is always read whole
    plan = "\n".join(await db_session.scalars(text(f"EXPLAIN {question}")))
    assert index in plan, plan
