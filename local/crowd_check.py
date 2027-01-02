"""How many people a real server takes at once, with everybody in it: who looks, who orders, who boosts, who sells and who manages.

    python3 local/crowd_check.py                        all of it: about half an hour, more the first time
    python3 local/crowd_check.py --only roll --roll 40  only a roll, with 40 boosters
    python3 local/crowd_check.py --help                 what each option is

It runs in Linux with Compose 2.24, as root or as somebody who can use Docker, in a computer that does nothing else meanwhile: if not, the numbers
are of the computer. It starts docker-compose.yml from nothing as local/server_check.py does, in a project of its own and with its limits, puts in
it the data of a year, sends the people and takes all of it away at the end, also if it is stopped in the middle. Discord is not called.

The server is the one that is going to be paid: every part of it runs in the processors 0 and 1, and what they may take of memory is 4 GB at most,
without swap. The people are in a container of their own that has all the other processors and not those two, so what it costs to be four hundred
people is not taken from the server. They come in through its proxy, with HTTPS. Each of them has an address, as if there was another proxy in
front that writes it (TRUSTED_PROXY_COUNT=2), a session made as the app makes it, a live connection, and the pauses of somebody who reads.

What each kind of person does, and how many there are of each, is in the tables below. What it says at the end is in a file too (--file).
(local/crowd.py is another thing: the names of the invented people of the demo.)
"""
import argparse
import asyncio
import json
import math
import os
import random
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import NamedTuple

WEB, API, LIVE = "https://boost.test", "https://api.boost.test", "wss://api.boost.test/ws/orders"

# What has to be true to say that it takes so many people well
MOST_SECONDS, MOST_OF_A_NOTICE = 0.5, 2.0  # of 95 of 100 answers, and of 95 of 100 notices until an open page has them. And nothing fails
MOST_LATE = 0.05  # seconds, of this program for its own things. With more, what it measures is of itself and not of the server


# --------------------------------------------------------------------------------------- what people do


class Ask(NamedTuple):
    """What an open page asks for. `key` is its name in the website, which is what a notice refreshes. `every`: seconds until it asks again by
    itself. 0: only when the page opens, or when a notice says that it changed. `alone`: the seconds without the live connection, if they are fewer
    (useAskEvery)."""
    key: str
    route: str
    every: int = 0
    alone: int = 0


_BELL = Ask("notifications-unread-count", "GET /notifications/unread-count", 30)
_ROLLS, _QUEUE = Ask("rolling-orders", "GET /orders/rolling/active", 60, 10), Ask("orders/queue", "GET /orders/queue", 60, 15)
_ASSIGNED = Ask("orders/assigned", "GET /orders/assigned", 60, 10)
_EARNED, _SALES = Ask("advertiser-earnings", "GET /advertiser/earnings"), Ask("flashSales", "GET /marketing/flash-sales")
_BOOSTERS = Ask("admin-boosters", "GET /admin/boosters?page=1&page_size=100")

# Each page of the website with what it asks for, as its code says it (useQuery in frontend/src/pages). A page asks for everything at once
PAGES = {
    "home": (
        Ask("flashSales", "GET /marketing/flash-sales?homepage_only=true", 60), Ask("reviews", "GET /customer/reviews?limit=20&with_text=true", 60),
        Ask("boosters", "GET /customer/boosters?available_only=false", 30),
    ),
    "shop": (
        Ask("games", "GET /games"), Ask("categories", "GET /services/categories?game_id={game}&region=eu"),
        Ask("services", "GET /services?game_id={game}&region=eu"), Ask("bundles", "GET /marketing/bundles?region=eu&game_id={game}"), _SALES,
    ),
    "service": (Ask("service", "GET /services/{service}"), Ask("flashSale", "GET /marketing/flash-sales/for-service/{service}?category={category}")),
    "order window": (
        Ask("service", "GET /services/{service}"), Ask("saved-characters", "GET /customer/characters"),
        Ask("affiliate-balance", "GET /marketing/affiliate/balance"), Ask("loyalty-balance", "GET /customer/loyalty-balance"),
    ),
    "raid runs": (Ask("raid-runs", "GET /raids", 30),),
    "raid run": (Ask("raid-run", "GET /raids/{run}", 30),),
    "seat": (Ask("raid-run", "GET /raids/{run}", 30), Ask("raid-seat", "GET /raids/{run}/seat"), Ask("saved-characters", "GET /customer/characters")),
    # My Orders of a customer, and the page of an order
    "my orders": (
        Ask("my-orders", "GET /orders/?my_orders=true&page=1&page_size=10"), Ask("customer-tier", "GET /customer/tier", 30),
        Ask("customer-milestones", "GET /customer/milestones"), Ask("loyalty-balance", "GET /customer/loyalty-balance"),
        Ask("referral", "GET /customer/referral"), Ask("favorites", "GET /customer/favorites"),
    ),
    "my order": (
        Ask("order-lookup", "GET /orders/lookup/{number}", 15), Ask("order-history", "GET /orders/{order}/history"),
        Ask("eta", "GET /orders/{order}/eta", 60), Ask("order-progress", "GET /customer/orders/{order}/progress"),
    ),
    "queue": (_ROLLS, _QUEUE, Ask("booster-recommended", "GET /orders/recommended", 30)),
    "an open roll": (_ROLLS, _QUEUE, Ask("booster-recommended", "GET /orders/recommended", 30), Ask("rolls", "GET /orders/{order}/rolls", 15, 5)),
    "their orders": (
        _ASSIGNED, Ask("booster-orders/confirmed", "GET /orders/?status=confirmed&booster_orders=true&page_size=100", 60, 30),
        Ask("booster-orders/in_progress", "GET /orders/?status=in_progress&booster_orders=true&page_size=100", 60, 30),
        Ask("booster-orders/completed", "GET /orders/my-completed?page=1&page_size=20", 60, 30),
    ),
    "earnings": (
        Ask("booster-earnings", "GET /orders/my-earnings", 60, 10), Ask("my-payments", "GET /booster-payments/my-payments", 60, 10),
        Ask("my-history", "GET /booster-payments/my-history?page=1&page_size=10", 60, 10),
    ),
    "performance": (
        Ask("my-performance", "GET /orders/my-performance", 30), Ask("my-trends", "GET /orders/my-performance/trends"),
        Ask("my-places", "GET /orders/my-performance/places", 300),
    ),
    "booked": (Ask("advertiser-orders", "GET /advertiser/orders?page=1&page_size=20"), _EARNED),
    "book": (Ask("services", "GET /services"), _SALES, Ask("bundles", "GET /marketing/bundles?region=eu"), _EARNED),
    "commissions": (Ask("advertiser-payments", "GET /advertiser-payments/my-payments", 10), _EARNED),
    "command center": (
        Ask("admin-stats", "GET /admin/stats?today={today}", 60, 30),
        Ask("sla-active", "GET /operations/sla/active?status_filter=warning,critical,breached"),
    ),
    "every order": (
        Ask("admin-orders", "GET /orders/?page=1&page_size=20"), _BOOSTERS, Ask("sla-active", "GET /operations/sla/active?limit=200&offset=0", 60),
    ),
    "one order": (Ask("order", "GET /orders/{order}"), Ask("order-history", "GET /orders/{order}/history")),
    # Nothing tells them of the payout that another admin starts or sends, so they ask often
    "payouts": (Ask("admin-booster-earnings", "GET /admin/booster-earnings?only=totals", 10), Ask("admin-payout-queue", "GET /booster-payments/queue", 10)),
    "gold with advertisers": (
        Ask("admin-hand-overs", "GET /admin/hand-overs", 60), Ask("admin-advertiser-earnings", "GET /admin/advertiser-earnings?only=totals"),
        Ask("admin-advertiser-payments", "GET /advertiser-payments/open"),
    ),
    "ledger": (
        Ask("admin-transactions", "GET /transactions?page=1&page_size=20"), Ask("admin-transaction-stats", "GET /transactions/stats/summary"),
        Ask("admin-transactions", "GET /admin/refunds", 60),
    ),
    "audit log": (
        Ask("audit-logs", "GET /admin/audit-logs?limit=50&offset=0"), Ask("audit-users", "GET /admin/audit-logs/users"),
        Ask("audit-actions", "GET /admin/audit-logs/actions"), Ask("audit-resource-types", "GET /admin/audit-logs/resource-types"),
    ),
}

# How many seconds somebody looks at a page before the next thing: between the first and the second, by chance
STAYS = {"queue": (15, 40), "my order": (15, 40), "command center": (15, 40), "payouts": (10, 30)}
ANY_OTHER_PAGE, AFTER_DOING = (5, 20), (2, 6)
COME_IN = 20  # seconds that it takes all of them to come: nobody opens the website at the same moment as everybody else


class Kind(NamedTuple):
    part: int  # of each hundred people
    day: tuple[str, ...]  # a page that they open, or something that they do (the methods of Person). At the end they begin again
    around: tuple[Ask, ...] = ()  # what the menu and the bell ask for, whatever page is open


# Who there is, as in a community of today (the owner said so on 2026-12-31): 70 % look or buy, 20 % boost, 7 % bring customers, 3 % manage
PEOPLE = {
    "visitor": Kind(40, ("home", "shop", "service", "raid runs", "raid run", "shop", "service")),
    "customer": Kind(
        30, ("home", "shop", "service", "order window", "order", "my order", "pay", "my order", "my order", "my orders", "review"),
        (_BELL, Ask("customer-discount-preview", "GET /customer/discount-preview")),
    ),
    "booster": Kind(
        20, ("queue", "roll", "queue", "roll", "their orders", "accept", "work", "work", "earnings", "collect", "performance"),
        # The menu reads the first three when it opens and when a notice says so, and the page that shows one of them repeats it
        (_BELL, *(ask._replace(every=0, alone=0) for ask in (_ROLLS, _QUEUE, _ASSIGNED)), Ask("booster-raids", "GET /booster/raids", 30)),
    ),
    "advertiser": Kind(
        7, ("booked", "book", "book_order", "booked", "hand_over", "commissions"),
        # Under the name of every page there is a bar with their tier and what they earned
        (_BELL, Ask("advertiser-payments", "GET /advertiser-payments/my-payments", 10), _EARNED, Ask("advertiser-tier", "GET /advertiser/tier", 30)),
    ),
    "admin": Kind(
        3, ("command center", "every order", "confirm", "confirm", "confirm", "payouts", "pay_booster", "gold with advertisers", "write_down", "ledger",
            "audit log"),
        (
            _BELL, Ask("admin-pending-orders", "GET /orders/?status=pending", 60, 10), Ask("dispute-stats", "GET /operations/disputes/stats", 60),
            Ask("admin-application-stats", "GET /admin/booster-applications/stats", 10),
            Ask("admin-advertiser-application-stats", "GET /admin/advertiser-applications/stats", 10), Ask("admin-owed", "GET /admin/owed", 30),
            Ask("gold-receivers", "GET /admin/gold-receivers", 60),
        ),
    ),
}

# What an open page reads again when it hears each notice (useWebSocket.ts). Of an order that changed or is rolled for the notice can say more, and
# then to_read() says it: these are for when it does not
_PAYOUTS = (
    "admin-owed", "admin-payout-queue", "admin-booster-earnings", "admin-advertiser-payments", "admin-transaction-stats", "admin-transactions",
    "admin-orders", "order", "booster-earnings", "booster-orders/confirmed", "booster-orders/in_progress", "booster-orders/completed", "my-payments",
    "my-history",
)
_BOOSTERS_ORDERS = ("booster-orders/confirmed", "booster-orders/in_progress", "booster-orders/completed")
_BOOKED = ("advertiser-orders", "advertiser-earnings", "advertiser-payments", "admin-owed", "admin-advertiser-earnings", "admin-advertiser-payments",
    "admin-hand-overs")
HEARS = {
    "order_update": (
        "admin-payout-queue", *_BOOSTERS_ORDERS, "booster-earnings", "admin-booster-earnings", "order-lookup", "admin-transaction-stats",
        "admin-transactions", "orders/queue", "orders/assigned", "my-orders", "admin-orders", "admin-stats", "admin-pending-orders", "rolling-orders",
        "order-history", "order", *_BOOKED,
    ),
    "rolling_update": ("order-lookup", "admin-orders", "orders/assigned", "rolling-orders", *_BOOSTERS_ORDERS, "rolls"),
    "booster_assigned": ("orders/queue", "orders/assigned", "my-orders", "rolling-orders", "rolls"),
    "step_update": ("order-lookup", "admin-orders", "eta", "order-history", "order"),
    "progress_update": ("order-progress",),
    "payout_update": _PAYOUTS,
    "balance_update": ("loyalty-balance", "affiliate-balance"),
    "raid_update": (
        "raid-run", "raid-seat", "order-lookup", "orders/queue", "orders/assigned", "my-orders", "admin-orders", "admin-pending-orders", "order", "raid-runs",
        "booster-raids",
    ),
    "milestone": ("customer-milestones", "notifications-unread-count", "loyalty-balance"),
    "sla_alert": ("sla-active",),
    "notification": ("notifications-unread-count",),
}
# What each word of `lists` changes, what every change of an order changes for the admins, and what is read of that order alone
LISTS = {
    "queue": ("orders/queue",), "rolls": ("rolling-orders",),
    "owed": ("admin-owed", "admin-payout-queue", "admin-booster-earnings", "admin-advertiser-earnings", "admin-advertiser-payments"),
}
EVERY_ORDER = ("admin-orders", "admin-stats", "admin-pending-orders", "admin-transactions", "admin-transaction-stats", "admin-hand-overs")
ONE_ORDER = ("order", "order-history", "order-lookup")
# How many seconds it waits before it reads, at most and by chance (liveRefresh.ts): for what is of whoever looks, for what all the pages hear at the
# same moment, and for all that it shows once a connection that was lost is back. Never more often than every two seconds
WAITS = {"own": 0, "shared": 1.5, "missed": 5}
ON_ITS_WAY = 3  # seconds that an answer can be on its way: what it says can be from before the page heard anything (WebSocketContext.tsx)


def to_read(kind: str, about: dict, there: str | None) -> tuple[tuple, tuple]:
    """What a page that shows the order `there` reads again when it hears this: at once, and a moment later."""
    lists, is_there = about.get("lists"), there is not None and there == str(about.get("order_id") or about.get("id"))
    named = [key for word in lists or () for key in LISTS.get(word, ())]
    if kind == "order_update" and lists is not None and not about.get("yours"):
        return (), (*named, *EVERY_ORDER, *(ONE_ORDER if is_there else ()))
    if kind == "rolling_update" and about.get("rolls") is not None:  # in the list only the number changes, but for the first one: see hear()
        return ("rolls",) if is_there else (), ()
    if kind == "rolling_update" and lists is not None:
        return ("rolls", "order-lookup") if is_there else (), (*named, "admin-orders")
    if kind == "new_order":
        return (), (*(LISTS["queue"] if about.get("status") in (None, "confirmed") else ()), "admin-orders", "admin-stats", "admin-pending-orders")
    return HEARS.get(kind, ()), ()


def how_many(people: int) -> dict[str, int]:
    """How many of each kind there are in so many people: their part, and one of each at least if they fit."""
    found = {name: int(people * kind.part / 100) for name, kind in PEOPLE.items()}
    if people >= len(PEOPLE):
        found = {name: max(1, number) for name, number in found.items()}
    by_part = sorted(PEOPLE, key=lambda name: -PEOPLE[name].part)
    while sum(found.values()) < people:  # whoever is furthest below their part
        name = max(by_part, key=lambda one: people * PEOPLE[one].part / 100 - found[one])
        found[name] += 1
    while sum(found.values()) > people:
        found[by_part[0]] -= 1
    return found


# ------------------------------------------------------------------------------------- how it is counted


def at(part: int, values: list):
    """What `part` of each 100 of these took at most: one of them, and the smallest that is enough. None if there are none."""
    return sorted(values)[math.ceil(len(values) * part / 100) - 1] if values else None


NO = (400, 403, 404, 409)  # the API says why something cannot be done now, as when somebody else did it a moment before
FAILED = "it failed"  # and nobody knows why


def failed(route: str, status: int) -> str | None:
    """What went wrong with an answer. None: nothing. An action that is refused with its reason was answered well, and a page is not refused."""
    if status < 400 and status or status in NO and not route.startswith("GET "):
        return None
    return str(status) if status else "no answer"


def by_route(answers: list[tuple[str, float, int]]) -> list[dict]:
    """What is said of each route: how many times it was asked, how long it took, what failed and what was refused. The slowest first."""
    routes = defaultdict(list)
    for route, seconds, status in answers:
        routes[route].append((seconds, status))
    rows = [{
        "route": route, "asked": len(some), "median": round(at(50, took := [seconds for seconds, _ in some]), 3), "95": round(at(95, took), 3),
        "slowest": round(max(took), 3), "failed": dict(Counter(why for _, status in some if (why := failed(route, status)))),
        "refused": sum(status >= 400 and not failed(route, status) for _, status in some),
    } for route, some in routes.items()]
    return sorted(rows, key=lambda row: -row["95"])


POOL = 12  # the most connections that the API opens: pool_size and max_overflow in backend/app/database.py


def what_fell(step: dict) -> list[str]:
    """The parts of the server that did not stay up. No page has to notice it: without the bot, it is Discord that says nothing."""
    empty = [name for name, part in step["parts"].items() if part["out of memory"]]
    again = [name for name, part in step["parts"].items() if part["died"] and name not in empty]
    return [f"{' and '.join(names)} {what}" for names, what in ((empty, "ran out of memory"), (again, "had to start again")) if names]


def what_is_ours(step: dict) -> list[str]:
    """What was of this program and not of the server: then its numbers do not say what the server takes."""
    broken, late = sum(step.get("broken", {}).values()), step["the people were late"]
    return [says for is_it, says in (
        (broken, f"this program failed in the middle of the day of {broken} of them"),
        (late > MOST_LATE, f"this program was late with its own things ({late:.2f} s)"),
    ) if is_it]


def what_is_short(step: dict) -> str:
    """What was nearest to its limit, and so what there is to look at first."""
    parts = step["parts"]
    near = [
        (step["processors"] / 2, "the two processors of the server"), (step["connections in use"] / POOL, "the connections of the database"),
        *((part["processors"] / part["of"], f"the processor of {name}") for name, part in parts.items()),
        *((part["memory"] / part["of_memory"], f"the memory of {name}") for name, part in parts.items()),
    ]
    most, what = max(near)
    return f"{what} ({most:.0%} of it)" if most >= 0.8 else f"nothing of the server was near its limit ({what}, {most:.0%}): look at the slowest questions"


def what_it_takes(steps: list[dict]) -> tuple[int, str]:
    """How many people it takes well, and why not more. One step that is not well ends it, whatever comes after."""
    well = 0
    for step in steps:
        wrong = [says for is_it, says in (
            (step["95"] is None or step["95"] > MOST_SECONDS, f"95 of 100 answers took {step['95'] or 0:.2f} s, and not {MOST_SECONDS} s"),
            (step["failed"], f"{step['failed']} requests failed"),
            ((step["notices"]["95"] or 0) > MOST_OF_A_NOTICE, f"a notice took {step['notices']['95'] or 0:.2f} s to get to the open pages"),
            (step["notices"]["never"], f"{step['notices']['never']} notices did not get to an open page"),
            (step["live connections lost"], f"{step['live connections lost']} live connections were lost"),
        ) if is_it]
        fell, ours = what_fell(step), what_is_ours(step)
        if wrong or fell or ours:
            first = "So this does not say what the server takes: look at this program first" if ours and not fell else (
                f"What is not enough: {' and '.join(fell) or what_is_short(step)}")
            return well, f"With {step['people']} people, {', and '.join([*wrong, *fell, *ours])}. {first}."
        well = step["people"]
    return well, f"All of them went well, and nobody tried with more. What was nearest to its limit: {what_is_short(steps[-1])}." if steps else ""


def _nodes(plan: dict):
    yield plan
    for one in plan.get("Plans", ()):
        yield from _nodes(one)


def whole_tables(plan: dict, lines: dict[str, int], few: int = 500) -> list[tuple[str, str]]:
    """The tables that a question reads from the first line to the last to find some of them, with what it looks for: an index may be missing.
    `lines`: how many each table has. One with a few is read whole because that is the fastest."""
    return [
        (node["Relation Name"], node["Filter"]) for node in _nodes(plan["Plan"])
        if node["Node Type"] == "Seq Scan" and node.get("Filter") and lines.get(node["Relation Name"], 0) > few
    ]


def plans_in(log: str) -> list[tuple[float, str, dict]]:
    """What auto_explain wrote in the log of the database: how many seconds each question took, its text in one line and its plan. Two of them that
    were written at the same moment can be mixed, and those are left out."""
    found = []
    for ms, written in re.findall(r"duration: ([\d.]+) ms  plan:\n((?:\t.*(?:\n|$))+)", log):
        try:
            plan = json.loads(re.sub(r"^\t", "", written, flags=re.M))
            found.append((float(ms) / 1000, " ".join(plan["Query Text"].split()), plan))
        except (ValueError, KeyError):
            continue
    return found


# ------------------------------------------------------------------ the data of a year (inside the backend)

A_YEAR = {"customer": 1000, "booster": 150, "advertiser": 30, "admin": 15}
ORDERS, RUNS = 5000, 60  # the seats of the runs are orders too
SEATS, BOOSTERS_OF_A_RUN = 8, 10
ROLES = ("tank", "healer", "mdps", "rdps")
REALM = "Silvermoon"


def discord_id(kind: str, number: int) -> str:
    return f"97{[*A_YEAR].index(kind)}{number:015}"


class Year:
    """What a community leaves in the database in a year, made with the models of the app: a column that is new and has to be written stops it here,
    and the figures that the app keeps apart (an average, a balance, what was paid) are added up as it does. The same each time, but for the ids.

    The orders come one after another, as they did, because what somebody has depends on the ones of before."""

    def __init__(self, db, factor: float, least: dict[str, int]):
        from app.models.order import _utc_now_naive
        self.db, self.now, self.chance = db, _utc_now_naive(), random.Random(2027)
        self.count = {kind: max(round(number * factor), least.get(kind, 1), 1) for kind, number in A_YEAR.items()}
        self.runs, self.orders = max(round(RUNS * factor), 1), max(round(ORDERS * factor), 1)
        self.rows, self.numbers = [], []
        # What each one has by now: how many orders that count, the gold of their balance and of what they brought, and their milestones
        self.counted, self.balance, self.brought, self.reached = Counter(), Counter(), Counter(), defaultdict(set)
        self.to_pay, self.to_commission, self.rewarded, self.led = defaultdict(list), defaultdict(list), [], {}

    def ago(self, days: float):
        from datetime import timedelta
        return self.now - timedelta(days=days)

    def after(self, moment, minutes: float):
        from datetime import timedelta
        return moment + timedelta(minutes=minutes)

    async def save(self, some: int = 0) -> None:
        """Once there are so many: the orders first, which the others are about. They are forgotten here, because a year does not fit in the
        memory of a container."""
        from app.models import Order
        if len(self.rows) <= some:
            return
        for which in (True, False):
            rows = [row for row in self.rows if isinstance(row, Order) is which]
            self.db.add_all(rows)
            await self.db.flush()
            for row in rows:
                self.db.expunge(row)
        self.rows = []

    def log(self, action, about: str, which: str, name: str, who, when, **details) -> None:
        from app.models import AuditLog
        self.rows.append(AuditLog(
            user_id=who and who.id, user_name=who.discord_username if who else "System", user_role=who.role.value if who else "system", action=action.value,
            resource_type=about, resource_id=which, resource_name=name, details=details, created_at=when,
        ))

    async def people(self) -> None:
        import uuid
        from app.models import BoosterCharacter, GoldReceiver, User, UserRole
        from app.models.customer import Referral, SavedCharacter
        from app.models.marketing import Affiliate, AffiliateReferral, AffiliateTier
        from app.models.order import Faction, Region
        from app.models.user import BOOSTER_SPECIALTIES
        from app.permissions import ALL_PERMISSIONS

        chance, begins = self.chance, self.ago(366)
        self.of = {kind: [User(
            id=uuid.uuid4(), discord_id=discord_id(kind, number), discord_username=f"{kind}{number}", role=UserRole(kind),
            roles=[*dict.fromkeys(("customer", kind))],
            is_guild_member=True, is_available=kind == "booster", has_seen_walkthrough=True, created_at=begins, updated_at=begins,
            admin_permissions=ALL_PERMISSIONS if kind == "admin" else None, wow_roles=["tank", "mdps"] if kind == "booster" else None,
            booster_specialties=",".join(chance.sample(BOOSTER_SPECIALTIES, 3)) if kind == "booster" else None,
        ) for number in range(count)] for kind, count in self.count.items()}
        everybody = [who for some in self.of.values() for who in some]
        self.db.add_all(everybody)
        await self.db.flush()
        self.rows += [
            *(SavedCharacter(user_id=who.id, name="Crowdling", realm=REALM, region="eu", faction="horde", character_class="mage",
                is_default=True) for who in self.of["customer"]),
            *(BoosterCharacter(discord_id=who.discord_id, character_name="Crowdling", character_realm=REALM, region="eu", faction="horde", verified=True)
              for who in (*self.of["booster"], *self.of["advertiser"])),
            *(GoldReceiver(region=region, faction=faction, character_name=f"Bank{region.value}{faction.value}", character_realm=REALM, created_at=begins)
              for region in (Region.EU, Region.US) for faction in Faction),
            *(GoldReceiver(region=Region.EU, faction=Faction.HORDE, character_name=f"Collects{number}", character_realm=REALM, advertiser_id=who.id,
                created_at=begins)
              for number, who in enumerate(self.of["advertiser"]) if number % 2 == 0),
        ]
        # The last ones of the customers: two of each hundred are affiliates, ten came with one of them, and five with a friend
        customers = self.of["customer"]
        some = lambda part: max(1, len(customers) * part // 100)  # noqa: E731
        self.affiliates = [Affiliate(
            id=uuid.uuid4(), user_id=who.id, created_at=begins, tier=AffiliateTier.BRONZE, total_referrals=0, successful_referrals=0, total_gold_generated=0,
            total_earnings=0, available_balance=0, owes=0,
        ) for who in customers[-some(2):]]
        self.db.add_all(self.affiliates)
        await self.db.flush()
        self.came_with, self.friends = {}, {}
        for who in customers[:some(10)]:
            affiliate = chance.choice(self.affiliates)
            affiliate.total_referrals += 1
            self.came_with[who.id] = affiliate, AffiliateReferral(
                id=uuid.uuid4(), affiliate_id=affiliate.id, referred_user_id=who.id, referral_code_used=affiliate.referral_code, created_at=begins,
                has_purchased=False, total_purchases=0, total_gold_spent=0,
            )
        for who in customers[some(10):some(10) + some(5)]:
            friend = chance.choice([one for one in customers if one is not who] or customers)
            if friend is not who:
                self.friends[who.id] = Referral(
                    id=uuid.uuid4(), referrer_id=friend.id, referred_id=who.id, referral_code=friend.referral_code, reward_rate_bp=1000, reward_limit=50_000,
                    reward_amount=0, reward_claimed=False, created_at=begins,
                )
        self.db.add_all([*(referral for _, referral in self.came_with.values()), *self.friends.values()])
        await self.db.flush()

    async def catalogue(self) -> None:
        import uuid
        from datetime import timedelta
        from sqlalchemy import select
        from app.models import RaidPrice, Service, ServiceCategory
        from app.models.game import Game
        from app.models.marketing import (
            Bundle, BundleItem, CustomerLoyaltyTierConfig, CustomerMilestoneConfig, FlashSale,
        )
        from app.services.raid_prices import price_from_list
        from app.services.tier_service import get_active_configs

        game = await self.db.scalar(select(Game).order_by(Game.created_at).limit(1))
        self.services, self.raids = [], []
        for number in range(24):
            price = self.chance.randrange(20, 400) * 1000
            category = [ServiceCategory.MYTHIC_PLUS, ServiceCategory.PVP, ServiceCategory.LEVELING, ServiceCategory.ACHIEVEMENT][number % 4]
            self.services.append(Service(
                id=uuid.uuid4(), name=f"Service {number}", description="Something that is sold.", category=category, game_id=game.id, price_eu=price, price_us=price,
                estimated_minutes=60, sort_order=number, default_boosters_required=4 if number % 8 == 0 else 1, created_at=self.ago(366),
            ))
        for number in range(3):
            raid = Service(
                id=uuid.uuid4(), name=f"Raid {number}", description="A raid, by the seat.", category=ServiceCategory.RAID, game_id=game.id, estimated_minutes=180,
                raid_max_players=40, sort_order=100 + number, created_at=self.ago(366), raid_prices=[
                    RaidPrice(kind=kind, name=name, description="", price_eu=price, price_us=price, sort_order=place, is_active=True)
                    for place, (kind, name, price) in enumerate((("seat", "VIP", 900_000), ("seat", "Shared loot", 300_000), ("item", "Trinket", 200_000)))
                ],
            )
            price_from_list(raid)
            self.raids.append(raid)
        bundles = [Bundle(
            id=uuid.uuid4(), name=f"Bundle {number}", description="Two things at once.", discount_type="percentage", discount_value=10,
            price_eu=150_000, price_us=150_000,
            game_id=game.id, items=[BundleItem(service_id=one.id, sort_order=place) for place, one in enumerate(self.services[number * 2 + 1:number * 2 + 3])],
        ) for number in range(2)]
        self.db.add_all([*self.services, *self.raids])
        await self.db.flush()
        self.db.add_all([*bundles, FlashSale(
            name="This week", discount_type="percentage", discount_value=10, applies_to="category", category=ServiceCategory.PVP.value, starts_at=self.ago(3),
            ends_at=self.now + timedelta(days=4),
        )])
        await self.db.flush()
        self.milestones = list(await self.db.scalars(select(CustomerMilestoneConfig).where(CustomerMilestoneConfig.is_active)))
        self.tiers = list(await self.db.scalars(select(CustomerLoyaltyTierConfig).where(CustomerLoyaltyTierConfig.is_active)))
        self.rate_bp = (await get_active_configs(self.db))[0].commission_rate_bp

    def moved(self, order, when, *steps) -> None:
        """Its history: how many minutes after the one before it changed, to what, and who did it."""
        from app.models.order import ActorType, BoostStep, OrderTransitionHistory, TransitionType
        before = {TransitionType.STATUS: None, TransitionType.STEP: None}
        for minutes, to, who in steps:
            kind = TransitionType.STEP if isinstance(to, BoostStep) else TransitionType.STATUS
            when = self.after(when, minutes)
            self.rows.append(OrderTransitionHistory(
                order_id=order.id, transition_type=kind, from_value=before[kind], to_value=to.value, actor_id=who and who.id, created_at=when,
                actor_type=ActorType(who.role.value) if who else ActorType.SYSTEM,
            ))
            before[kind] = to.value

    def new_order(self, when, customer, price: int, **more):
        """An order of this price, less what the tier of its customer takes off and what they pay with their balance."""
        import uuid
        from app.models import AuditAction, Order
        from app.models.order import Faction, Region
        from app.services.customer_tier_service import tier_of_orders
        from app.utils.code_generation import generate_payment_code

        off = {}
        if not more.get("advertiser_id") and (configs := self.tiers):
            tier = tier_of_orders(self.counted[customer.id], configs)
            percentage = next((one.discount_percentage for one in configs if one.tier_level == tier), 0)
            if gold := price * percentage // 100:
                off = {"loyalty_discount_percentage": percentage, "loyalty_tier_at_creation": tier.value, "loyalty_discount_gold": gold}
                price -= gold
        order = Order(
            id=uuid.uuid4(), order_number=self.numbers.pop(0), verification_code=generate_payment_code(), customer_id=customer.id, total_gold=price, gold_paid=0,
            character_name="Crowdling", character_realm=REALM, character_class="mage", faction=Faction.HORDE, region=Region.EU, created_at=when, updated_at=when,
            affiliate_balance_used=0, loyalty_balance_used=0, **{"required_boosters": 1, **off, **more},
        )
        self.rows.append(order)
        self.log(AuditAction.ORDER_CREATED, "order", order.order_number, order.order_number, customer, when, total_gold=price, region="eu")
        return order

    def paid(self, order, when) -> None:
        """An admin writes its gold down, and the line of the Audit Log that says it."""
        from app.models import AuditAction, Transaction, TransactionType
        admin = self.chance.choice(self.of["admin"])
        order.gold_paid, order.payment_submitted_at, order.payment_due_at = order.total_gold, self.after(when, -20), None
        self.rows.append(Transaction(
            order_id=order.id, type=TransactionType.PAYMENT, gold_amount=order.total_gold, character_received="Admin confirmation", realm_received="N/A",
            confirmed_by=admin.id, confirmed_at=when, created_at=when, notes="The payment of the customer was checked by an admin",
        ))
        self.log(AuditAction.PAYMENT_CONFIRMED, "order", order.order_number, order.order_number, admin, when, gold_amount=order.total_gold)

    def rolled(self, order, when) -> list:
        """Some boosters roll for it. All of them, the winner first."""
        import uuid
        from app.models.order import OrderRoll
        from app.services.roll_service import sort_rolls
        how_many_roll = min(len(self.of["booster"]), self.chance.randint(max(3, order.required_boosters), 8))
        boosters = {who.id: who for who in self.chance.sample(self.of["booster"], how_many_roll)}
        rolls = [OrderRoll(
            id=uuid.uuid4(), order_id=order.id, booster_id=who, roll_value=self.chance.randint(1, 100), role=self.chance.choice(ROLES),
            rolled_at=self.after(when, place / 60),
        ) for place, who in enumerate(boosters)]
        self.rows += rolls
        return [boosters[roll.booster_id] for roll in sort_rolls(rolls)]

    def place(self, order, who, role, when, ends, share: int) -> None:
        """A booster who did it, or does it. What they earned is paid once two weeks have passed."""
        from app.models.order import OrderBooster, OrderBoosterStatus, PaymentStatus
        is_paid = ends is not None and share > 0 and ends < self.ago(14)
        place = OrderBooster(
            order_id=order.id, booster_id=who.id, role=role, game_role="tank" if role.value == "lead" else None, payout_amount=share, invited_at=when,
            accepted_at=self.after(when, 3),
            completed_at=ends, status=OrderBoosterStatus.COMPLETED if ends else OrderBoosterStatus.ACTIVE,
            payment_status=PaymentStatus.PAID if is_paid else PaymentStatus.UNPAID,
        )
        self.rows.append(place)
        if is_paid:
            self.to_pay[who, ends.isocalendar()[:2]].append((order, share, ends))

    def told(self, who, order, kind, title: str, when) -> None:
        from app.models import Notification
        self.rows.append(Notification(
            user_id=who.id, order_id=order.id, type=kind, title=title, message=f"Order {order.order_number}", is_read=when < self.ago(7), created_at=when,
        ))

    def ended_well(self, order, customer, ends) -> None:
        """What a completed order gives: the milestones and the tier of its customer, the affiliate or the friend that brought them, and a review."""
        import uuid
        from app.models import AuditAction, NotificationType
        from app.models.customer import Review
        from app.models.marketing import AffiliateEarning, CustomerMilestoneAchievement, CustomerTierHistory, TierChangeTrigger
        from app.services.customer_tier_service import tier_of_orders
        from app.services.tier_service import SMALLEST_THAT_COUNTS

        if order.booster_pay_base >= SMALLEST_THAT_COUNTS:
            before = tier_of_orders(self.counted[customer.id], self.tiers)
            self.counted[customer.id] += 1
            if (after := tier_of_orders(self.counted[customer.id], self.tiers)) != before:
                self.rows.append(CustomerTierHistory(
                    user_id=customer.id, old_tier=before, new_tier=after, trigger=TierChangeTrigger.ORDER_COMPLETION, created_at=ends,
                ))
                customer.customer_loyalty_tier = after
            for one in self.milestones:
                if one.order_threshold <= self.counted[customer.id] and one.milestone not in self.reached[customer.id]:
                    self.reached[customer.id].add(one.milestone)
                    self.rows.append(CustomerMilestoneAchievement(
                        user_id=customer.id, milestone=one.milestone, order_id=order.id, reward_type=one.reward_type, reward_value=one.reward_value,
                        reward_applied=True, achieved_at=ends,
                    ))
                    self.balance[customer.id] += one.reward_value if one.reward_type == "bonus_gold" else 0
                    self.log(AuditAction.MILESTONE_ACHIEVED, "user", str(customer.id), customer.discord_username, None, ends, milestone=str(one.milestone))
        if order.advertiser_id:
            self.brought[order.advertiser_id] += order.total_gold
            if ends < self.ago(30):
                self.to_commission[order.advertiser_id, ends.strftime("%Y-%m")].append((order, ends))
        elif customer.id in self.came_with:
            affiliate, referral = self.came_with[customer.id]
            rate = affiliate.get_commission_rate()
            if gold := int(order.total_gold * rate / 100):
                self.rows.append(AffiliateEarning(
                    affiliate_id=affiliate.id, referral_id=referral.id, order_id=order.id, order_gold=order.total_gold, commission_rate=rate,
                    commission_gold=gold, created_at=ends,
                ))
                affiliate.total_gold_generated += order.total_gold
                affiliate.total_earnings += gold
                affiliate.credit(gold)
                affiliate.successful_referrals += not referral.has_purchased
                referral.first_purchase_at, referral.has_purchased = referral.first_purchase_at or ends, True
                referral.total_purchases += 1
                referral.total_gold_spent += order.total_gold
        elif (friend := self.friends.get(customer.id)) and not friend.reward_claimed:
            friend.reward_amount = min(order.total_gold * friend.reward_rate_bp // 10_000, friend.reward_limit)
            friend.reward_claimed = True
            self.rewarded.append((friend, order.id))
            for who in (friend.referrer_id, friend.referred_id):
                self.balance[who] += friend.reward_amount
        self.told(customer, order, NotificationType.ORDER_COMPLETED, "Order Completed", ends)
        if self.chance.random() < 0.6:
            self.rows.append(Review(
                id=uuid.uuid4(), order_id=order.id, customer_id=customer.id, booster_id=self.led[order.id], rating=self.chance.choice((3, 4, 5, 5, 5)),
                comment="They were on time and it went well.",
                created_at=self.after(ends, 60),
            ))
        else:
            self.log(AuditAction.REVIEW_REMINDER_SENT, "order", str(order.id), order.order_number, None, self.after(ends, 75))

    def order(self, when, how: str) -> None:
        """One of the catalogue. `how`: as it is now: completed, cancelled, refunded, doing it, paid, sent or unpaid."""
        from datetime import timedelta
        from app.models import AuditAction, NotificationType, OrderScreenshot
        from app.models.customer import OrderProgress
        from app.models.operations import Dispute, DisputeCategory, DisputeResolution, DisputeStatus
        from app.models.order import AssemblyStatus, BoosterRole, BoostStep, OrderStatus
        from app.services.assembly_service import share_to_lock

        chance, steps = self.chance, [*BoostStep]
        customer, service = self.of["customer"][int(len(self.of["customer"]) * chance.random() ** 2)], chance.choice(self.services)
        advertiser = chance.choice(self.of["advertiser"]) if chance.random() < 0.2 else None
        team = service.default_boosters_required if how in ("completed", "doing it") and len(self.of["booster"]) >= 4 else 1
        order = self.new_order(
            when, customer, service.price_eu, service_id=service.id, game_id=service.game_id, required_boosters=team,
            role_template_override=dict.fromkeys(ROLES, 1) if team > 1 else None,
            **({"advertiser_id": advertiser.id, "advertiser_commission_rate_bp": self.rate_bp} if advertiser else {}),
        )
        booked = advertiser or customer
        if how in ("completed", "doing it") and not advertiser and chance.random() < 0.3 and (balance := min(self.balance[customer.id], order.total_gold // 2)):
            order.total_gold, order.loyalty_balance_used = order.total_gold - balance, balance
            self.balance[customer.id] -= balance
        asked = (0, OrderStatus.PENDING, booked)
        if how in ("sent", "unpaid"):
            order.payment_submitted_at = self.after(when, 10) if how == "sent" else None
            return self.moved(order, when, asked)
        if how == "cancelled":
            order.status, order.payment_due_at, order.cancellation_dm_sent = OrderStatus.CANCELLED, None, True
            self.log(AuditAction.ORDER_CANCELLED, "order", str(order.id), order.order_number, None, self.after(when, 1440), reason="Payment deadline")
            return self.moved(order, when, asked, (1440, OrderStatus.CANCELLED, None))
        admin = chance.choice(self.of["admin"])
        self.paid(order, self.after(when, 40))
        self.told(customer, order, NotificationType.ORDER_CONFIRMED, "Order Confirmed", self.after(when, 40))
        if chance.random() < 0.03:  # an admin and its customer agree another price, and it is the one of before in the end
            self.log(AuditAction.ORDER_PRICE_SET, "order", str(order.id), order.order_number, admin, self.after(when, 30),
                old_total_gold=order.total_gold, new_total_gold=order.total_gold)
        confirmed = (40, OrderStatus.CONFIRMED, admin)
        if how == "refunded":
            return self.given_back(order, customer, admin, when, asked, confirmed)
        if how == "paid":
            order.status = OrderStatus.CONFIRMED
            return self.moved(order, when, asked, confirmed)
        winners = self.rolled(order, self.after(when, 41))
        order.booster_id = order.roll_winner_id = winners[0].id
        started, ends = self.after(when, 45), self.after(when, 45 + 15 * 7) if how == "completed" else None
        order.started_at, order.completed_at, order.updated_at = started, ends, ends or started
        order.assembly_status = {"completed": AssemblyStatus.COMPLETED, "doing it": AssemblyStatus.IN_PROGRESS}[how] if team > 1 else None
        for who, role in zip(winners, (BoosterRole.LEAD, *map(BoosterRole, ROLES[1:]))[:team]):
            self.place(order, who, role, self.after(when, 42), ends, share_to_lock(order))
            self.told(who, order, NotificationType.BOOSTER_ASSIGNED, "New Order", self.after(when, 42))
        self.told(customer, order, NotificationType.BOOSTER_ASSIGNED, "Booster Assigned", self.after(when, 45))
        self.led[order.id] = winners[0].id
        history = [asked, confirmed, (1, OrderStatus.ROLLING, None), (1, OrderStatus.CONFIRMED, None), (3, OrderStatus.IN_PROGRESS, winners[0]),
            (0, BoostStep.WAITING, None)]
        if how == "doing it":
            done = chance.randrange(1, len(steps) - 1)
            order.status, order.current_step, order.step_updated_at = OrderStatus.IN_PROGRESS, steps[done], self.now
            return self.moved(order, when, *history, *((2, step, winners[0]) for step in steps[1:done + 1]))
        order.status, order.current_step, order.step_updated_at = OrderStatus.COMPLETED, BoostStep.COMPLETED, ends
        self.moved(order, when, *history, *((15, step, winners[0]) for step in steps[1:-1]), (30, OrderStatus.COMPLETED, winners[0]),
            (0, BoostStep.COMPLETED, winners[0]))
        self.ended_well(order, customer, ends)
        self.rows += [OrderProgress(
            order_id=order.id, booster_id=winners[0].id, message="It goes well.", progress_percent=part, created_at=self.after(started, part),
        ) for part in (30, 70)]
        if chance.random() < 0.3:
            self.rows.append(OrderScreenshot(order_id=order.id, booster_id=winners[0].id, image_url="/uploads/screenshots/of-nobody.png",
                created_at=self.after(started, 50)))
        if chance.random() < 0.02:
            self.rows.append(Dispute(
                order_id=order.id, customer_id=customer.id, booster_id=winners[0].id, category=DisputeCategory.TIMING, subject="It took long",
                description="It took longer than it said.",
                status=DisputeStatus.RESOLVED, resolution_type=DisputeResolution.NO_ACTION, resolution_notes="They agreed.", assigned_to=admin.id, created_at=ends,
                resolved_at=ends + timedelta(days=1),
            ))

    def given_back(self, order, customer, admin, when, *before) -> None:
        """It was paid, its customer cancelled it and they have their gold again."""
        from app.models import AuditAction, Transaction, TransactionType
        from app.models.order import OrderStatus
        gone = self.after(when, 200)
        order.status, order.cancellation_dm_sent, order.payment_submitted_at = OrderStatus.CANCELLED, True, None
        order.refund_amount, order.refund_sent_at, order.refund_expires_at = order.gold_paid, gone, self.after(gone, 1440)
        order.refund_confirmed_at = self.after(gone, 30)
        self.rows.append(Transaction(
            order_id=order.id, type=TransactionType.REFUND, gold_amount=order.gold_paid, character_received="Crowdling", realm_received=REALM, confirmed_by=admin.id,
            confirmed_at=order.refund_confirmed_at, created_at=order.refund_confirmed_at,
        ))
        self.log(AuditAction.REFUND_CONFIRMED, "order", str(order.id), order.order_number, customer, order.refund_confirmed_at, amount=order.gold_paid)
        order.gold_paid = 0
        self.moved(order, when, *before, (100, OrderStatus.CANCELLED, customer))

    async def run(self, when, sold: int, is_over: bool) -> None:
        """A raid run with the seats that it sold, that was played and closed or that is still for sale."""
        import uuid
        from datetime import timedelta
        from app.config import get_settings
        from app.models import AuditAction, RaidRun, RaidRunPrice, RaidSeat, RaidSignup
        from app.models.order import BoosterRole, Faction, OrderStatus, Region
        from app.services.raid_pay import share_of
        from app.services.raid_runs import IS_OVER, moments

        raid, admin, day = self.chance.choice(self.raids), self.chance.choice(self.of["admin"]), timedelta(days=1)
        boosters = self.chance.sample(self.of["booster"], min(BOOSTERS_OF_A_RUN, len(self.of["booster"])))
        run = RaidRun(
            id=uuid.uuid4(), service_id=raid.id, region=Region.EU, start_at=when, cancel_until=when - day, sales_close_at=when - day / 12, seats=SEATS,
            boosters=len(boosters),
            leader_id=boosters[0].id, leader_extra_bp=1000, boosters_rate_bp=get_settings().booster_earnings_rate_bp, created_by_id=admin.id,
            created_at=min(when, self.now) - 10 * day,
            status="completed" if is_over else "scheduled", prices=[RaidRunPrice(
                id=uuid.uuid4(), raid_price_id=line.id, kind=line.kind, name=line.name, description="", price=line.price_eu,
                max_sold=1 if line.kind == "item" else None,
                sort_order=line.sort_order,
            ) for line in raid.raid_prices],
        )
        run.told = [*moments(run), IS_OVER] if is_over else []
        ends = when + day / 8
        if is_over:
            run.started_at, run.ended_at, run.bosses_killed, run.bosses_total, run.report_version = when, ends, 8, 8, 1
        self.db.add(run)
        await self.db.flush()
        self.log(AuditAction.RAID_RUN_SCHEDULED, "raid_run", run.name, run.name, admin, run.created_at, seats=run.seats)
        self.rows += [RaidSignup(
            run_id=run.id, booster_id=who.id, character_name="Crowdling", character_realm=REALM, faction=Faction.HORDE, character_class="paladin", spec="protection",
            status="finished" if is_over else "accepted", decided_by_id=admin.id, created_at=run.created_at,
        ) for who in boosters]
        for customer in self.chance.sample(self.of["customer"], sold):
            line, bought = run.prices[self.chance.random() < 0.7], min(when, self.now) - 3 * day
            order = self.new_order(bought, customer, line.price, service_id=raid.id, game_id=raid.game_id, raid_run_id=run.id)
            self.paid(order, self.after(bought, 40))
            self.rows.append(RaidSeat(order_id=order.id, run_price_id=line.id))
            order.status = OrderStatus.COMPLETED if is_over else OrderStatus.CONFIRMED
            history = [(0, OrderStatus.PENDING, customer), (40, OrderStatus.CONFIRMED, admin)]
            if is_over:
                order.started_at, order.completed_at, order.updated_at = when, ends, ends
                share = share_of(order.booster_pay_base, rate_bp=run.boosters_rate_bp, extra_bp=run.leader_extra_bp, boosters=len(boosters))
                for number, who in enumerate(boosters):
                    self.place(order, who, BoosterRole.MDPS if number else BoosterRole.LEAD, when, ends, share.share if number else share.leader)
                self.led[order.id] = boosters[0].id
                history += [(3 * 1440 - 40, OrderStatus.IN_PROGRESS, None), (180, OrderStatus.COMPLETED, admin)]
                self.ended_well(order, customer, ends)
            self.moved(order, bought, *history)

    async def payouts(self) -> None:
        """What was earned two weeks ago or before is paid: to each booster once a week, and to each advertiser once a month."""
        import uuid
        from datetime import timedelta
        from app.models import (
            AdvertiserPayment, AdvertiserPaymentStatus, AuditAction, BoosterPayment, PaymentStatus, Transaction, TransactionType,
        )
        from app.services.commission_service import calculate_commission
        for (who, _), places in self.to_pay.items():
            admin, when = self.chance.choice(self.of["admin"]), max(ends for *_, ends in places) + timedelta(days=2)
            payment = BoosterPayment(
                id=uuid.uuid4(), booster_id=who.id, admin_id=admin.id, amount=sum(share for _, share, _ in places), status=PaymentStatus.CONFIRMED, created_at=when,
                sent_at=self.after(when, 5), confirmed_at=self.after(when, 60), expires_at=self.after(when, 1440),
                order_ids=json.dumps([str(order.id) for order, *_ in places]),
            )
            self.rows += [payment, *(Transaction(
                order_id=order.id, type=TransactionType.PAYOUT, gold_amount=share, booster_id=who.id, character_received="Booster Payout", realm_received="N/A",
                created_at=payment.confirmed_at, notes=f"Booster payout {payment.id}",
            ) for order, share, _ in places)]
            for action, by, moment in (
                (AuditAction.PAYOUT_INITIATED, admin, when), (AuditAction.PAYOUT_SENT, admin, payment.sent_at),
                (AuditAction.PAYOUT_CONFIRMED, who, payment.confirmed_at),
            ):
                self.log(action, "booster_payment", str(payment.id), who.discord_username, by, moment, amount=payment.amount)
            await self.save(2000)
        for (who, _), orders in self.to_commission.items():
            when = max(ends for _, ends in orders) + timedelta(days=2)
            self.rows.append(AdvertiserPayment(
                advertiser_id=who, admin_id=self.chance.choice(self.of["admin"]).id,
                amount=sum(calculate_commission(order.total_gold, self.rate_bp) for order, _ in orders),
                status=AdvertiserPaymentStatus.CONFIRMED.value, created_at=when, sent_at=when, confirmed_at=self.after(when, 60), expires_at=self.after(when, 1440),
                order_ids=json.dumps([str(order.id) for order, _ in orders]),
            ))
        await self.save()

    async def figures(self) -> None:
        """What the accounts keep apart, once everything is there. What is counted from the orders and the reviews, the app counts it."""
        from sqlalchemy import update
        from app.models import User
        from app.services.booster_stats import average_again, completed_jobs
        for who in self.of["customer"]:
            who.loyalty_balance = self.balance[who.id]
        for who in self.of["advertiser"]:
            who.total_advertised_gold = self.brought[who.id]
        for friend, order_id in self.rewarded:
            friend.reward_order_id = order_id
        await self.db.flush()
        boosters = [who.id for who in self.of["booster"]]
        await average_again(self.db, boosters)
        await self.db.flush()
        await self.db.execute(
            update(User).where(User.id.in_(boosters)).values(total_completed=completed_jobs(User.id).correlate(User).scalar_subquery()),
            execution_options={"synchronize_session": False},
        )

    async def signed_in(self) -> None:
        """Most of the lines of an Audit Log: each time that somebody signed in."""
        from app.models import AuditAction
        for kind, some in self.of.items():
            for who in some:
                for _ in range(10 if kind == "customer" else 50):
                    self.log(AuditAction.USER_LOGIN, "user", str(who.id), who.discord_username, who, self.ago(self.chance.uniform(0, 365)))
                await self.save(2000)

    async def write(self) -> dict[str, int]:
        from sqlalchemy import text
        await self.people()
        await self.catalogue()
        over, coming = [min(SEATS - number % 3, self.count["customer"]) for number in range(self.runs)], [min(2, self.count["customer"])] * max(self.runs // 10, 2)
        # How each one is now: a few of them are of today, and the others ended
        open_now = {"doing it": 0.01, "paid": 0.002, "sent": 0.006, "unpaid": 0.006}
        now = [how for how, part in open_now.items() for _ in range(max(1, round(self.orders * part)))]
        ended = max(4, self.orders - len(now) - sum(over) - sum(coming))
        most = ended + len(now) + sum(over) + sum(coming)
        taken = await self.db.scalars(text("SELECT nextval('order_number_seq') FROM generate_series(1, :most)"), {"most": most})
        self.numbers = [f"WOW-{number:04}" for number in taken]
        # More of them each month, and the last ones two days ago. There is always one of each, and one that nobody has paid its booster for yet
        ends = ["cancelled", "refunded", *self.chance.choices(("completed", "cancelled", "refunded"), (92, 5, 3), k=ended - 3)]
        moments = [(365 * (1 - self.chance.random() ** 0.7) + 2, how) for how in ends]
        moments.append((3, "completed"))
        moments += [(3 + 360 * (number + 0.5) / len(over), sold) for number, sold in enumerate(over)]
        for days, what in sorted(moments, key=lambda one: -one[0]):
            await self.run(self.ago(days), what, True) if isinstance(what, int) else self.order(self.ago(days), what)
            await self.save(2000)
        for number, sold in enumerate(coming):
            await self.run(self.ago(-2 - number), sold, False)
        for how in now:
            self.order(self.ago(self.chance.uniform(0.05, 0.2)), how)
        await self.save()
        await self.payouts()
        await self.signed_in()
        await self.save()
        await self.figures()
        await self.db.flush()
        return {f"{kind}s": len(some) for kind, some in self.of.items()} | {"orders": most, "raid runs": len(over) + len(coming)}


async def fill_year(db, factor: float, least: dict[str, int] | None = None) -> dict[str, int]:
    """A year, or this part of it, in a database that has its tables and the settings of its migrations. `least`: how many people of a kind there
    have to be. Whoever calls it commits."""
    return await Year(db, factor, least or {}).write()


# ------------------------------------------------------------------------------------------ its figures


def figures_that_differ() -> dict:
    """What can be wrong, in words, with the question that finds it. An average is the one of its reviews, a balance is what its movements add up
    to, and nobody has a seat that is not there, is paid twice or wins a roll that another one won.

    Two things are not looked at, because nobody does them here: a dispute or a raid run that give a part of a balance back, and a debt that is
    forgiven."""
    from sqlalchemy import and_, cast, func, or_, select
    from sqlalchemy.dialects.postgresql import JSONB, UUID
    from sqlalchemy.orm import aliased
    from app.models import BoosterPayment, PaymentStatus, RaidRun, RaidRunPrice, RaidSeat, Transaction, TransactionType, User
    from app.models.customer import Referral
    from app.models.marketing import Affiliate, AffiliateEarning, AffiliatePayout, CustomerMilestoneAchievement
    from app.models.order import FORMER_BOOSTER_STATUSES, BoosterRole, Order, OrderBooster, OrderBoosterStatus, OrderRoll, OrderStatus
    from app.models.order import PaymentStatus as Paid
    from app.models.raid import TAKES_A_SEAT
    from app.services.booster_stats import completed_jobs, review_credits

    def total(column, *which):
        """The sum of a column, for each row of the question around it."""
        return func.coalesce(select(func.sum(column)).where(*which).scalar_subquery(), 0)

    def used(column, who):
        """The balance that paid a part of their orders. A cancelled one gave it back."""
        return total(column, Order.customer_id == who, Order.status != OrderStatus.CANCELLED)

    def gold(kind):
        return total(Transaction.gold_amount, Transaction.order_id == Order.id, Transaction.type == kind)

    def differs(one, two) -> tuple:
        """The two figures, and the condition that they are not the same."""
        return (one, two), one != two

    credits, prize, earning, other = review_credits(), CustomerMilestoneAchievement, AffiliateEarning, aliased(OrderRoll)
    average = select(func.avg(credits.c.rating)).where(credits.c.booster_id == User.id).scalar_subquery()
    balance = (
        total(prize.reward_value, prize.user_id == User.id, prize.reward_applied, prize.reward_type == "bonus_gold")
        + total(Referral.reward_amount, Referral.referrer_id == User.id) + total(Referral.reward_amount, Referral.referred_id == User.id)
        - used(Order.loyalty_balance_used, User.id)
    )
    of_affiliate = (
        total(earning.commission_gold, earning.affiliate_id == Affiliate.id, earning.status != "cancelled")
        - used(Order.affiliate_balance_used, Affiliate.user_id) - total(AffiliatePayout.amount, AffiliatePayout.affiliate_id == Affiliate.id)
    )
    brought = total(Order.total_gold, Order.advertiser_id == User.id, Order.status == OrderStatus.COMPLETED)
    completed = completed_jobs(User.id).correlate(User).scalar_subquery()
    price = Order.total_gold + Order.affiliate_balance_used + Order.loyalty_balance_used  # Order.booster_pay_base
    holds, seats, places = OrderBooster.status.not_in(FORMER_BOOSTER_STATUSES), func.count(Order.id), func.count(OrderBooster.id)
    taken = Order.status.in_(TAKES_A_SEAT)

    completions, which_completions = differs(User.total_completed, completed)
    customers, which_customers = differs(User.loyalty_balance, balance)
    affiliates, which_affiliates = differs(Affiliate.available_balance - Affiliate.owes, of_affiliate)
    advertisers, which_advertisers = differs(User.total_advertised_gold, brought)
    lines, which_lines = differs(Order.gold_paid, gold(TransactionType.PAYMENT) - gold(TransactionType.REFUND))
    questions = {
        "the average of a booster is not the one of their reviews": select(User.discord_username, User.average_rating, average)
        .where(func.abs(func.coalesce(User.average_rating, 0) - func.coalesce(average, 0)) > 0.000001),
        "how many orders a booster completed is not how many there are": select(User.discord_username, *completions)
        .where(User.roles.contains(["booster"]), which_completions),
        "the balance of a customer is not what its movements add up to": select(User.discord_username, *customers).where(which_customers),
        "the balance of an affiliate is not what its movements add up to": select(Affiliate.id, *affiliates).where(which_affiliates),
        "the gold that an advertiser brought is not the one of their orders": select(User.discord_username, *advertisers).where(which_advertisers),
        "a raid run has more seats than places": select(RaidRun.number, RaidRun.seats, seats).join(Order, Order.raid_run_id == RaidRun.id)
        .where(taken).group_by(RaidRun.id).having(seats > RaidRun.seats),
        "a raid run sold more of something than it has": select(RaidRunPrice.name, RaidRunPrice.max_sold, seats)
        .join(RaidSeat, or_(RaidSeat.run_price_id == RaidRunPrice.id, RaidSeat.item_id == RaidRunPrice.id)).join(Order, Order.id == RaidSeat.order_id)
        .where(taken).group_by(RaidRunPrice.id).having(seats > RaidRunPrice.max_sold),
        "the gold of an order is not the one of its lines": select(Order.order_number, *lines).where(which_lines),
        "an order was paid twice": select(Order.order_number, Order.total_gold, Order.gold_paid)
        .where(Order.gold_paid > Order.total_gold, Order.status != OrderStatus.CANCELLED),
        "an order is confirmed or somebody does it, and nobody paid it": select(Order.order_number, Order.total_gold, Order.gold_paid)
        .where(Order.gold_paid < Order.total_gold, Order.status.not_in((OrderStatus.PENDING, OrderStatus.CANCELLED))),
        "an order has two winners": select(Order.order_number, places).join(OrderBooster, OrderBooster.order_id == Order.id)
        .where(Order.raid_run_id.is_(None), OrderBooster.role == BoosterRole.LEAD, holds).group_by(Order.id).having(places > 1),
        "somebody has two numbers in the same roll": select(OrderRoll.order_id, OrderRoll.booster_id, func.count())
        .group_by(OrderRoll.order_id, OrderRoll.booster_id).having(func.count() > 1),
        "the winner of a roll does not have its highest number": select(Order.order_number, OrderRoll.roll_value, other.roll_value)
        .join(OrderRoll, and_(OrderRoll.order_id == Order.id, OrderRoll.booster_id == Order.roll_winner_id)).join(other, other.order_id == Order.id)
        .where(other.roll_value > OrderRoll.roll_value),
        "the boosters of an order earn more than it costs": select(Order.order_number, price, func.sum(OrderBooster.payout_amount))
        .join(OrderBooster, OrderBooster.order_id == Order.id).where(holds).group_by(Order.id).having(func.sum(OrderBooster.payout_amount) > price),
    }
    # What each payout that is open or was confirmed pays: one line for each of its orders
    live = (PaymentStatus.PENDING, PaymentStatus.AWAITING_CONFIRMATION, PaymentStatus.CONFIRMED)
    pays = select(
        BoosterPayment.id, BoosterPayment.booster_id, BoosterPayment.amount, BoosterPayment.status,
        func.jsonb_array_elements_text(cast(BoosterPayment.order_ids, JSONB)).label("order_id"),
    ).where(BoosterPayment.status.in_(live)).subquery("pays")
    its_place = and_(OrderBooster.booster_id == pays.c.booster_id, OrderBooster.order_id == cast(pays.c.order_id, UUID))
    owed = func.coalesce(func.sum(OrderBooster.payout_amount), 0)
    return questions | {
        "what a payout pays is not what its orders owe": select(pays.c.id, pays.c.amount, owed).outerjoin(OrderBooster, its_place)
        .group_by(pays.c.id, pays.c.amount).having(owed != pays.c.amount),
        "an order is paid in two payouts of the same booster": select(pays.c.booster_id, pays.c.order_id, func.count())
        .group_by(pays.c.booster_id, pays.c.order_id).having(func.count() > 1),
        "a place is paid, and there is no payout of it that somebody confirmed, or the other way round": select(
            OrderBooster.order_id, OrderBooster.booster_id, OrderBooster.payment_status)
        .outerjoin(pays, and_(its_place, pays.c.status == PaymentStatus.CONFIRMED))
        .where(OrderBooster.status == OrderBoosterStatus.COMPLETED, OrderBooster.payout_amount > 0,
               (OrderBooster.payment_status == Paid.PAID) != pays.c.id.is_not(None)),
    }


async def wrong_figures(db) -> list[str]:
    """What does not add up: nothing, before the crowd and after it."""
    from sqlalchemy import text
    await db.execute(text("SET LOCAL jit = off"))  # with so many questions inside others, it takes longer to compile one than to answer it
    found = []
    for what, question in figures_that_differ().items():
        if rows := (await db.execute(question)).all():
            found.append(f"{what}: {len(rows)}, as {' · '.join(str(value) for value in rows[0])}")
    return found


async def sessions(wanted: dict[str, int]) -> list[dict]:
    """Somebody of each kind for each place, with a session made as the app makes it. The app does not ask Discord for their roles, as in demo.py."""
    from sqlalchemy import select
    from app.config import get_settings
    from app.database import async_session
    from app.models import User
    from app.redis import redis_client
    from app.services.auth import create_access_token, create_refresh_token

    found = []
    async with async_session() as db:
        for kind, number in wanted.items():
            ids = [discord_id(kind, one) for one in range(number)]
            people = {who.discord_id: who.id for who in await db.scalars(select(User).where(User.discord_id.in_(ids)))}
            assert len(people) == number, f"The year has {len(people)} of {kind}, and {number} are needed"
            for one in ids:
                await redis_client.setex(f"role_sync:{one}", get_settings().refresh_token_expire_days * 86400, "1")
                found.append({
                    "kind": kind, "discord_id": one, "id": str(people[one]), "token": create_access_token({"sub": one}), "refresh": await create_refresh_token(one),
                })
    return found


# --------------------------------------------------------------------- the people (in their own container)


class Notices:
    """What was done to an order, and how long it was until each open page that has to hear it did. From the click of whoever did it.

    A notice says its order and not who did it, so one that was lost can be taken for the next one of the same kind about the same order, if that
    one comes in time: `never` is never more than what was lost, and it can be less."""
    LATE = 10  # seconds. After them it is one that did not get there

    def __init__(self):
        self.waiting: dict[tuple[str, str], list[tuple[float, set]]] = defaultdict(list)
        self.took: list[float] = []

    def said(self, kind: str, order: str, pages: set) -> tuple:
        one = time.monotonic(), set(pages)
        self.waiting[kind, order].append(one)
        return kind, order, one

    def was_not(self, one: tuple) -> None:
        kind, order, said = one
        self.waiting[kind, order] = [other for other in self.waiting[kind, order] if other is not said]

    def heard(self, page, kind: str, order: str) -> None:
        now = time.monotonic()
        for since, pages in self.waiting.get((kind, order), ()):
            if page in pages and now - since <= self.LATE:
                pages.discard(page)
                self.took.append(now - since)
                return

    def gone(self, page) -> None:
        for some in self.waiting.values():
            for _, pages in some:
                pages.discard(page)

    def summary(self) -> dict:
        now = time.monotonic()
        never = Counter(f"{kind} to {page.kind}" for (kind, _), some in self.waiting.items() for since, pages in some if now - since > self.LATE for page in pages)
        return {
            "heard": len(self.took), "median": at(50, self.took), "95": at(95, self.took), "slowest": max(self.took, default=None), "never": sum(never.values()),
            "which": dict(never),
        }


class Crowd:
    """Everybody who is in the website now, what they were answered and what they heard."""

    def __init__(self, people: list[dict]):
        import ssl
        self.trusts = ssl.create_default_context()
        self.trusts.check_hostname, self.trusts.verify_mode = False, ssl.CERT_NONE  # the certificates of the proxy are of nobody
        self.answers: dict[str, list] = defaultdict(list)  # of each group: who goes on with their day, and who does the same at once
        self.notices, self.did, self.why = Notices(), Counter(), Counter()
        self.connected: set[Person] = set()
        self.lost, self.late = 0, [0.0]
        self.codes: dict[str, str] = {}  # of a payout: whom it is for hears it in the game
        self.owners: dict[str, Person] = {}  # of each order that somebody of here made
        # For whoever presses at once: the first roll of anybody else would start the seconds that it has, and it could be over when they press
        self.kept: set[str] = set()
        self.today = time.strftime("%Y-%m-%dT00:00:00")
        self.hurry = 1.0  # what is taken of each pause
        self.people = [Person(self, number, who) for number, who in enumerate(people)]

    def of(self, kind: str) -> list["Person"]:
        return [one for one in self.people if one.kind == kind]

    async def watch_the_clock(self) -> None:
        """How late this program is for its own things: with too many people for it, the numbers would be of it and not of the server."""
        while True:
            before = time.monotonic()
            await asyncio.sleep(0.1)
            self.late.append(time.monotonic() - before - 0.1)

    def failures(self, *groups: str) -> int:
        return sum(bool(failed(route, status)) for group in groups for route, _, status in self.answers[group])

    def summary(self) -> dict:
        everything = [answer for some in self.answers.values() for answer in some]
        took = [seconds for _, seconds, _ in everything]
        return {
            "asked": len(everything), "median": at(50, took), "95": at(95, took), "failed": self.failures(*self.answers),
            "routes": {group: by_route(some) for group, some in self.answers.items()}, "notices": self.notices.summary(), "did": dict(self.did),
            "groups": {group: {
                "asked": len(some), "95": at(95, [seconds for _, seconds, _ in some]), "failed": self.failures(group),
            } for group, some in self.answers.items()},
            "why": dict(self.why),
            "live connections lost": self.lost, "the people were late": round(at(99, self.late), 3),
        }


class Person:
    """Somebody with the website open in their browser."""

    def __init__(self, crowd: Crowd, number: int, who: dict):
        import httpx
        self.crowd, self.kind, self.who, self.group = crowd, who["kind"], who, who.get("group", "the crowd")
        # Of the addresses that are kept to try networks with (RFC 2544), which are of nobody
        address = {"X-Forwarded-For": f"198.18.{number // 250}.{number % 250 + 1}"}
        self.token = who.get("token")
        self.browser = httpx.AsyncClient(
            verify=crowd.trusts, timeout=30, headers={**address, "Origin": WEB, "User-Agent": "Mozilla/5.0 (crowd)"},
            limits=httpx.Limits(max_connections=12, keepalive_expiry=120),
        )
        self.address, self.tasks, self.asks, self.open_now = address, [], {}, ""
        self.known, self.last = {"today": crowd.today}, {}
        self.allowed_until: dict[tuple, float] = {}
        # Of each of WAITS: the routes that wait to be read, when it read the last time, and the wait itself
        self.stale, self.refreshed, self.refreshing = defaultdict(set), dict.fromkeys(WAITS, 0.0), {}
        self.reading = Counter()  # how many requests of each key are on their way
        self.read_at: dict[str, float] = {}  # when each route was answered
        self.taken_at = -math.inf  # when the server took their live connection, the first time
        self.rolled: set[str] = set()
        self.renewing = asyncio.Lock()
        self.refused: dict[tuple[str, str | None], str] = {}  # why, the last time that they tried each thing with each order
        self.ends: dict[str, float] = {}  # when they heard that each order is confirmed, as it is once its roll ends

    # ---- what a browser does

    async def _answer(self, method: str, url: str, **more):
        import httpx
        began = time.monotonic()
        try:
            answer = await self.browser.request(method, url, **more)
            return answer, time.monotonic() - began
        except httpx.HTTPError as error:
            self.crowd.why[type(error).__name__] += 1
            return None, time.monotonic() - began

    async def send(self, route: str, body=None, **where):
        """One request to the API, counted by its route. Its answer, or None if it was not a good one."""
        method, path = route.split(" ", 1)
        url = API + path.format(**self.known | where)
        if self.token or method != "GET":  # the website and the API have two names, so the browser asks first if it may. It keeps the answer
            if self.allowed_until.get((method, url), 0) < time.monotonic():
                self.allowed_until[method, url] = time.monotonic() + 600
                answer, seconds = await self._answer("OPTIONS", url, headers={
                    "Access-Control-Request-Method": method, "Access-Control-Request-Headers": "authorization,content-type",
                })
                self._count("OPTIONS, before any of them", seconds, answer)
        for is_again in (False, True):
            headers = {"Authorization": f"Bearer {token}"} if (token := self.token) else {}
            answer, seconds = await self._answer(method, url, headers=headers, **({"json": body} if body is not None else {}))
            if answer is None or answer.status_code != 401 or is_again or not await self.renew(token):
                break
        self._count(route, seconds, answer)
        if answer is None or answer.status_code >= 400:
            reason = FAILED
            if answer is not None:
                said = self._reason(answer)
                self.crowd.why[f"{route} {answer.status_code} {said}"] += 1
                reason = FAILED if failed(route, answer.status_code) else said
            self.refused[route, where.get("order")] = reason
            return None
        return answer.json() if "json" in answer.headers.get("content-type", "") else answer.text

    @staticmethod
    def _reason(answer) -> str:
        """Without the numbers and the names of each one, so that the same reason is counted once."""
        try:
            said = str(answer.json().get("detail", ""))
        except ValueError:
            said = answer.text
        return re.sub(r"\d+", "N", said)[:120]

    def _count(self, route: str, seconds: float, answer) -> None:
        self.crowd.answers[self.group].append((route, seconds, answer.status_code if answer is not None else 0))

    async def renew(self, old: str | None) -> bool:
        """A session lasts fifteen minutes, and the website asks for another one with what it keeps, which is for one use: once, however many
        things the page was asking for with the `old` one."""
        async with self.renewing:
            if self.token != old:
                return True
            answer, seconds = await self._answer("POST", f"{API}/auth/refresh", json={"refresh_token": self.who.get("refresh")})
            self._count("POST /auth/refresh", seconds, answer)
            if answer is None or answer.status_code != 200:
                return False
            self.token, self.who["refresh"] = answer.json()["access_token"], answer.json()["refresh_token"]
            return True

    async def arrive(self) -> None:
        """They open the website: its page, the files that it names and, whoever has a session, who they are and their live connection."""
        page, seconds = await self._answer("GET", WEB + "/")
        self._count("GET the website", seconds, page)
        for file in re.findall(r'(?:src|href)="(/assets/[^"]+)"', page.text if page is not None else ""):
            answer, seconds = await self._answer("GET", WEB + file)
            self._count("GET a file of the website", seconds, answer)
        if self.token:
            await self.renew(self.token)
            await self.send("GET /auth/me")
            self.tasks.append(asyncio.create_task(self.listen()))
        await self.send("GET /config")
        for ask in PEOPLE[self.kind].around:
            self._keep(ask)
        await asyncio.gather(*(self._read(ask) for ask in PEOPLE[self.kind].around))

    async def leave(self) -> None:
        for task in (*self.tasks, *(task for _, task in self.asks.values()), *self.refreshing.values()):
            task.cancel()
        self.crowd.notices.gone(self)
        await self.browser.aclose()

    # ---- an open page

    async def _read(self, ask: Ask) -> bool:
        """False if it is of a game, an order or a run that they have not seen yet."""
        if not set(re.findall(r"{(\w+)}", ask.route)) <= self.known.keys():
            return False
        self.reading[ask.key] += 1
        try:
            self.last[ask.key] = await self.send(ask.route)
        finally:
            self.reading[ask.key] -= 1
        self.read_at[ask.route] = time.monotonic()
        return True

    async def _again(self, ask: Ask) -> None:
        alone = ask.alone or ask.every
        while ask.every:
            for _ in range(ask.every // alone):
                await asyncio.sleep(alone)
                # Nothing else says it, or nobody told them what changed since they read it
                if self not in self.crowd.connected or self.read_at.get(ask.route, 0) < self.taken_at + ON_ITS_WAY:
                    break
            await self._read(ask)

    def _keep(self, ask: Ask) -> None:
        """The page shows it: it asks again by itself, and a notice refreshes it. If the menu has it too, whichever asks more often does."""
        if there := self.asks.get(ask.route):
            if not ask.every or 0 < there[0].every <= ask.every:
                return
            there[1].cancel()
        self.asks[ask.route] = ask, asyncio.create_task(self._again(ask))

    async def open(self, page: str) -> None:
        """Another page in place of the one of before. What the menu shows goes on, and what the page shows is read again when it opens."""
        menu, asks = PEOPLE[self.kind].around, PAGES[page]
        for ask in [ask for ask, _ in self.asks.values() if ask not in menu]:
            self.asks.pop(ask.route)[1].cancel()
        self.open_now = page
        for ask in (*menu, *asks):
            self._keep(ask)
        read = await asyncio.gather(*(self._read(ask) for ask in asks))
        self._choose(page)
        if late := [ask for ask, is_read in zip(asks, read) if not is_read]:  # the shop asks which games there are, and then what is sold of one
            await asyncio.gather(*(self._read(ask) for ask in late))
            self._choose(page)

    def _choose(self, page: str) -> None:
        """What they look at next, of what this page shows."""
        if page == "shop" or page == "book":
            games, services = self.last.get("games"), [one for one in self.last.get("services") or () if not one["raid_max_players"] and one["default_boosters_required"] == 1]
            if games:
                self.known["game"] = games[0]["id"]
            if services:
                one = random.choice(services)
                self.known |= {"service": one["id"], "category": one["category"], "game": one["game_id"]}
        elif page == "raid runs" and (runs := self.last.get("raid-runs")):
            self.known["run"] = random.choice(runs)["number"]

    async def _refresh(self, turn: str) -> None:
        last = self.refreshed["own"] if turn == "own" else max(self.refreshed.values())
        await asyncio.sleep(max(0.1, random.random() * WAITS[turn], last + 2 - time.monotonic()))
        self.refreshed[turn], routes = time.monotonic(), self.stale.pop(turn)
        for others in self.stale.values():  # it is the same question
            others -= routes
        del self.refreshing[turn]
        await asyncio.gather(*(self._read(self.asks[route][0]) for route in routes if route in self.asks))

    def _wants(self, turn: str, keys) -> None:
        if routes := {route for route, (ask, _) in self.asks.items() if ask.key in keys}:
            self.stale[turn] |= routes
            if turn not in self.refreshing:
                self.refreshing[turn] = asyncio.create_task(self._refresh(turn))

    def comes_back(self) -> None:
        """Their live connection was lost, and nobody knows what it did not say: all that a notice can change is read again."""
        self._wants("missed", {key for keys in (*HEARS.values(), *LISTS.values(), EVERY_ORDER) for key in keys})

    def hear(self, message: dict) -> None:
        kind, about = message["type"], message.get("data") or {}
        order, status = about.get("order_id") or about.get("id"), about.get("status")
        if order and status != "rolling":  # that one is of the bot, which opened the roll: nobody of here did it
            self.crowd.notices.heard(self, kind, str(order))
        if kind == "order_update" and status == "confirmed":
            self.ends[str(order)] = time.monotonic()
        at_once, later = to_read(kind, about, self.known.get("order"))
        if kind == "rolling_update" and about.get("rolls") is not None:
            if about.get("lists") or not any(one["id"] == str(order) and one["roll_count"] for one in self.last.get("rolling-orders") or ()):
                # The first roll brings its end near, and only the list says it. Whoever looks at that one reads it at once
                at_once, later = (at_once + LISTS["rolls"], ()) if at_once else ((), LISTS["rolls"])
            elif self.reading["rolling-orders"]:
                later = LISTS["rolls"]  # the answer that is on its way can be from before it
        self._wants("own", at_once)
        self._wants("shared", later)

    async def listen(self) -> None:
        """The live connection of the page, as in smoke.py. One that is lost is opened again a moment later, and later each time, up to a minute."""
        from websockets.asyncio.client import connect
        from websockets.exceptions import WebSocketException
        times = 0
        while True:
            try:
                async with connect(LIVE, ssl=self.crowd.trusts, additional_headers=self.address, origin=WEB, open_timeout=30) as page:
                    await page.send(json.dumps({"type": "auth", "token": self.token}))
                    async for text in page:
                        message = json.loads(text)
                        if message["type"] == "connected":
                            self.crowd.connected.add(self)
                            if times:
                                self.comes_back()
                            else:
                                self.taken_at = time.monotonic()
                            times = 0
                        else:
                            self.hear(message)
                self.crowd.lost += 1
            except (OSError, WebSocketException) as error:
                self.crowd.lost += 1
                self.crowd.why[f"live: {type(error).__name__}"] += 1
            finally:
                self.crowd.connected.discard(self)
                self.crowd.notices.gone(self)
            await asyncio.sleep(min(2 ** times, 60) * (0.5 + random.random() / 2))
            times += 1

    # ---- what they do

    async def does(self, kind: str, order: str, route: str, body=None, *, hear: set | None = None, tells_its_customer: bool = True, **where):
        """Something that the others have to hear: whoever works here and, if its customer is here, they too."""
        pages = {one for one in self.crowd.connected if one.kind != "customer"} if hear is None else hear & self.crowd.connected
        if tells_its_customer and kind in ("order_update", "step_update") and (owner := self.crowd.owners.get(order)) in self.crowd.connected:
            pages.add(owner)
        said = self.crowd.notices.said(kind, order, pages)
        answer = await self.send(route, body, order=order, **where)
        if answer is None:
            self.crowd.notices.was_not(said)
        else:
            self.crowd.did[route] += 1
        return answer

    async def price(self) -> int | None:
        found = await self.send("POST /services/{service}/price", {"region": "eu"}) if "service" in self.known else None
        return found and found["total_gold"]

    async def order(self) -> None:
        if not (price := await self.price()):
            return
        name = _new_id()
        made = await self.does("new_order", name, "POST /orders/", {
            "service_id": self.known["service"], "character_name": "Crowdling", "character_realm": REALM, "character_class": "mage", "region": "eu",
            "faction": "horde",
            "expected_price": price, "order_id": name,
        })
        if made:
            self.crowd.owners[name] = self
            self.known |= {"order": name, "number": made["order_number"]}

    async def pay(self) -> None:
        """They say that they sent the gold: of what they have just ordered, or of what an advertiser booked for them."""
        waiting = [one["id"] for one in (await self.send("GET /orders/?my_orders=true&page=1&page_size=10") or {"orders": ()})["orders"] if (
            one["status"] == "pending" and one["total_gold"] and not one.get("payment_submitted_at") and not one.get("collected_by"))]
        for order in waiting[:2]:
            await self.does("order_update", order, "POST /orders/{order}/submit-payment")

    async def review(self) -> None:
        done = [one["id"] for one in (self.last.get("my-orders") or {"orders": ()})["orders"] if one["status"] == "completed"]
        for order in random.sample(done, len(done)):
            has = await self.send("GET /customer/orders/{order}/has-review", order=order)
            if has and not has["has_review"]:
                if await self.send("POST /customer/reviews", {"order_id": order, "rating": random.choice((4, 5)), "comment": "It went well."}):
                    self.crowd.did["POST /customer/reviews"] += 1
                return

    async def roll(self) -> None:
        open_now = [one for one in self.last.get("rolling-orders") or () if not one.get("cannot_roll") and one["id"] not in self.rolled | self.crowd.kept]
        if not open_now:
            return
        one = random.choice(open_now)
        self.rolled.add(one["id"])
        self.known["order"] = one["id"]
        await self.open("an open roll")
        await asyncio.sleep(random.uniform(1, 3) * self.crowd.hurry)
        await self.does("rolling_update", one["id"], "POST /orders/{order}/roll", {"role": random.choice([*(one.get("role_template_override") or ROLES)])})

    async def accept(self) -> None:
        for one in self.last.get("orders/assigned") or ():
            if one["required_boosters"] == 1:  # who is invited to a team has another button
                # Its customer hears that they have a booster in a notice of their own
                await self.does("order_update", one["id"], "POST /orders/{order}/accept-assignment", tells_its_customer=False)

    async def work(self) -> None:
        """The next stage of an order of theirs, or its end."""
        mine = [one for one in (self.last.get("booster-orders/in_progress") or {"orders": ()})["orders"] if one.get("booster_id") == self.who["id"]]
        if not mine:
            return
        steps, one = ("waiting", "preparing", "in_progress", "final_stage", "wrapping_up", "waiting_completion"), random.choice(mine)
        now = (await self.send("GET /orders/{order}/tracking", order=one["id"]) or {}).get("current_step") or steps[0]
        if now == steps[-1]:
            await self.does("order_update", one["id"], "POST /orders/{order}/complete")
        elif now in steps:
            step = steps[steps.index(now) + 1]
            await self.does("step_update", one["id"], "PATCH /orders/{order}/tracking", {"step": step})

    async def collect(self) -> None:
        if code := self.crowd.codes.pop(self.who["id"], None):
            if await self.send("POST /booster-payments/confirm", {"payment_code": code}):
                self.crowd.did["POST /booster-payments/confirm"] += 1

    async def book_order(self) -> None:
        """For a customer who is here, if there is one. Half of the times they collect the gold themselves, if an admin lets them."""
        if not (price := await self.price()):
            return
        name, customers = _new_id(), self.crowd.of("customer")
        collects = bool((self.last.get("advertiser-earnings") or {}).get("collects_in")) and random.random() < 0.5
        made = await self.does("new_order", name, "POST /advertiser/orders", {
            "customer_discord_id": random.choice(customers).who["discord_id"] if customers else discord_id("customer", 0), "service_id": self.known["service"],
            "character_name": "Crowdling", "character_realm": REALM, "character_class": "mage", "faction": "horde", "region": "eu", "total_gold": price,
            "expected_price": price,
            "advertiser_collects": collects, "order_id": name,
        })
        if made:
            self.known |= {"order": name, "number": made["order_number"]}

    async def hand_over(self) -> None:
        """The gold of an order that they collect: first they say that they have it, and the next time that they handed it over."""
        for one in (self.last.get("advertiser-orders") or {"orders": ()})["orders"]:
            state = (one.get("hand_over") or {}).get("state")
            if state == "to_collect":
                await self.does("order_update", one["id"], "POST /orders/{order}/submit-payment", {"paid_advertiser": True})
            elif state == "to_hand_over":
                await self.does("order_update", one["id"], "POST /orders/{order}/handed-over")

    async def confirm(self) -> None:
        """A customer says that they sent the gold, and it is there: one of the ones that wait, which another admin can take at the same time."""
        sent = [one for one in (await self.send("GET /orders/?status=pending&page=1&page_size=100") or {"orders": ()})["orders"]
                if one.get("payment_submitted_at") and not one.get("collected_by")]
        if sent:
            self.known["order"] = random.choice(sent)["id"]
            await self.open("one order")
            await self.confirm_it(self.known["order"])

    async def confirm_it(self, order: str, give_back: bool = False):
        """With the code that came with the gold, as the page of the order shows it."""
        one = await self.send("GET /orders/{order}", order=order)
        if one and one["status"] == "pending":
            return await self.does("order_update", order, "POST /admin/orders/{order}/confirm-payment", {
                "payment_code": one["verification_code"], "left": one["total_gold"] - one["gold_paid"], "give_back": give_back,
            })
        return None

    async def pay_booster(self) -> None:
        """A job of somebody who waits for their gold: its payout is opened and sent. If they are here, they will say that it arrived."""
        queue = (await self.send("GET /booster-payments/queue") or {"queue": ()})["queue"]
        here = {one.who["id"] for one in self.crowd.of("booster")}
        if not queue:
            return
        one = random.choice([who for who in queue if who["booster_id"] in here] or queue)
        job = random.choice(one["unpaid_orders"])
        opened = await self.send("POST /booster-payments/initiate", {"booster_id": one["booster_id"], "amount": job["payout_amount"], "order_ids": job["order_ids"]})
        if opened and await self.send("POST /booster-payments/{payment}/mark-sent", payment=opened["id"]):
            self.crowd.codes[one["booster_id"]] = opened["payment_code"]
            self.crowd.did["POST /booster-payments/{payment}/mark-sent"] += 1

    async def write_down(self) -> None:
        """What an advertiser says that they handed over, less their commission."""
        for one in (self.last.get("admin-hand-overs") or {"orders": ()})["orders"]:
            gold = one["hand_over"]
            if gold["state"] == "handed_over" and not one.get("another_writes"):
                await self.does("order_update", one["id"], "POST /transactions", {
                    "order_id": one["id"], "type": "payment", "gold_amount": gold["price"] - gold["keep"] - gold["arrived"], "character_received": "Bankeuhorde",
                    "realm_received": REALM, "given_by": "advertiser", "arrived_before": one["gold_paid"], "payment_code": gold["code"],
                })
                return

    async def lives(self, until: float) -> None:
        """Their day, from when they come until all of them have to go."""
        day = PEOPLE[self.kind].day
        await asyncio.sleep(random.uniform(0, min(COME_IN, (until - time.monotonic()) / 4)))
        await self.arrive()
        while True:
            for does in day:
                await (self.open(does) if does in PAGES else getattr(self, does)())
                left = until - time.monotonic()
                if left <= 0:
                    return
                stays = random.uniform(*(STAYS.get(does, ANY_OTHER_PAGE) if does in PAGES else AFTER_DOING))
                await asyncio.sleep(min(left, stays * self.crowd.hurry))


def _new_id() -> str:
    import uuid
    return str(uuid.uuid4())


# ---- what many do at the same moment, while the others go on


async def _until(what, seconds: float, every: float = 0.5):
    """What `what` gives once it gives something. None if it did not in this time."""
    ends = time.monotonic() + seconds
    while not (found := await what()) and time.monotonic() < ends:
        await asyncio.sleep(every)
    return found


async def _surely(ask, times: int = 4, every: float = 1):
    """What a page reads. One that did not answer is asked again: that it failed is counted, and it does not say that what it reads is wrong."""
    for left in reversed(range(times)):
        if (found := await ask()) is not None or not left:
            return found
        await asyncio.sleep(every)


async def _come(people: list[Person]) -> None:
    async def comes(one: Person) -> None:
        await asyncio.sleep(random.uniform(0, 3))
        await one.arrive()
    await asyncio.gather(*(comes(one) for one in people))
    await _until(lambda: _is_true(all(one in one.crowd.connected for one in people)), 30)


async def _is_true(what: bool) -> bool:
    return what


ROLL = "POST /orders/{order}/roll"
IT_WAS_OVER = ("The roll has ended", "Order is not open for rolling")  # what the API says to whoever rolls after the end (roll_service.add_roll)


def wrong_in_a_roll(told: dict[str, str], lists: list[list | None], order: dict | None, won: dict[str, bool | None], deaf: int) -> tuple[list, list]:
    """What is wrong after a roll, and what only came too late for some, which says how fast the server is. Of each booster who pressed: what they
    were `told` (nothing: they have a number), the list that they read and if they read that they `won`. None: that page did not answer. `order`: as
    it is now. `deaf`: how many did not hear the end."""
    wrong, slow, read = [], [], next((one for one in lists if one is not None), None)
    of = lambda *said: sum(one in said for one in told.values())  # noqa: E731
    if late := of(*IT_WAS_OVER):
        slow.append(f"{late} of {len(told)} pressed in time, and it was over when the server got to them")
    if lost := of(FAILED):
        slow.append(f"{lost} of {len(told)} had no answer when they pressed")
    if other := Counter(said for said in told.values() if said and said not in (*IT_WAS_OVER, FAILED)):
        wrong.append(f"{sum(other.values())} could not roll: {', '.join(other)}")
    if deaf:
        wrong.append(f"{deaf} did not hear the end")
    if silent := sum(page is None for page in (*lists, order, *won.values())):
        slow.append(f"{silent} pages did not say how it ended")
    if read is None or order is None:
        return wrong, slow
    who, final = [line["booster_id"] for line in read], order["booster_id"]
    if missing := {one for one, said in told.items() if not said} - set(who):
        wrong.append(f"{len(missing)} were given a number that is not in the list")
    if more := {one for one, said in told.items() if said and said != FAILED} & set(who):
        wrong.append(f"{len(more)} are in the list, and they were told that they could not roll")
    if len(who) != len(set(who)):
        wrong.append("somebody is twice in the list")
    if any(one is not None and one != read for one in lists):
        wrong.append("not everybody reads the same list")
    if read and (final != who[0] or read[0]["roll_value"] != max(line["roll_value"] for line in read)):
        wrong.append("the order is not of whoever had the highest number")
    if any(has is not None and has != (one == final) for one, has in won.items()):
        wrong.append(f"{sum(map(bool, won.values()))} boosters read that they won it, which is not what the order says")
    return wrong, slow


def _why(crowd: Crowd, *routes: str) -> str:
    """What was answered to those that did not go well."""
    return "; ".join(one for one in crowd.why if one.startswith(routes)) or "there was no answer"


async def a_roll(crowd: Crowd, people: dict[str, list[Person]], rolls: int) -> dict:
    """So many boosters press at once, in one roll or in several that are open at the same time. Each of them has one number, one wins each roll,
    and all of them hear and read the same end."""
    boosters, customer, admin = people["booster"], people["customer"][0], people["admin"][0]
    await _come([*boosters, customer, admin])
    orders, they = [], {"rolls": rolls, "boosters": len(boosters)}

    async def orders_one() -> str | None:
        customer.known.pop("order", None)  # one of before is not what they roll for
        await customer.open("shop")
        await customer.order()
        return customer.known.get("order")

    for _ in range(rolls):
        if not (order := await _surely(orders_one)):
            return they | {"not seen": f"their customer could not order: {_why(crowd, 'GET /games', 'GET /services', 'POST /services/', 'POST /orders/ ')}"}
        orders.append(order)
        crowd.kept.add(order)
        await customer.does("order_update", order, "POST /orders/{order}/submit-payment")
        await admin.confirm_it(order)

    async def status(order: str) -> str | None:
        return (await admin.send("GET /orders/{order}", order=order) or {}).get("status")

    async def is_open(order: str) -> bool:
        return await status(order) == "rolling"

    for order in orders:  # the bot opens them
        if not await _until(lambda: is_open(order), 60):
            why = f"the roll of an order did not open in a minute: {await status(order)}"
            return they | ({"not seen": why} if crowd.failures("at once") else {"wrong": [why]})

    async def looks(one: Person) -> None:
        one.known["order"] = orders[0]
        await one.open("an open roll")
    await asyncio.gather(*(looks(one) for one in boosters))

    began, pressed, told = time.monotonic(), [], defaultdict(dict)

    async def presses(one: Person, order: str) -> None:
        pressed.append(time.monotonic() - began)
        has = await one.does("rolling_update", order, ROLL, {"role": "mdps"})
        told[order][one.who["id"]] = "" if has else one.refused[ROLL, order]

    await asyncio.gather(*(presses(one, order) for one in boosters for order in orders))
    answered = time.monotonic() - began

    async def is_over(order: str) -> bool:
        return await status(order) not in (None, "rolling")  # None: it did not answer, which does not say that it is over

    wrong, slow = [], []
    for order in orders:
        if not await _until(lambda: is_over(order), 60):
            (wrong if await status(order) == "rolling" else slow).append("a roll did not end in a minute")
    ended = time.monotonic() - began

    def heard(order: str) -> list[float]:
        return sorted(one.ends[order] for one in boosters if one.ends.get(order, 0) > began)  # before, it was its payment

    await _until(lambda: _is_true(all(len(heard(order)) == len(boosters) for order in orders)), Notices.LATE)
    await asyncio.sleep(3)  # what the pages heard, they have read it by now

    async def has_won(one: Person, order: str) -> bool | None:
        lines = await _surely(lambda: one.send("GET /orders/assigned"))
        return None if lines is None else any(line["id"] == order for line in lines)

    for order in orders:
        found = wrong_in_a_roll(
            told[order], await asyncio.gather(*(_surely(lambda one=one: one.send("GET /orders/{order}/rolls", order=order)) for one in boosters)),
            await _surely(lambda: admin.send("GET /orders/{order}", order=order)),
            dict(zip((one.who["id"] for one in boosters), await asyncio.gather(*(has_won(one, order) for one in boosters)))),
            len(boosters) - len(heard(order)),
        )
        wrong, slow = wrong + found[0], slow + found[1]
    return they | {
        "pressed in": round(max(pressed), 3), "answered in": round(answered, 3), "ended in": round(ended, 3),
        # From the first page that heard the end until 95 of 100 had
        "the end was heard in": round(at(95, [when - heard(order)[0] for order in orders for when in heard(order)]) or 0, 3),
        "wrong": wrong, "slow": slow,
    }


def wrong_in_a_run(seats: int, many: int, ordered: int, pages: list[str | None], left: int | None, failures: int) -> tuple[list, list]:
    """What is wrong after so many wanted the seats of a run, and what is only that the server did not answer all of them. `pages`: what each of
    them reads of their seat, nothing if they have none, and None if the page did not answer. `left`: the seats that the page of the run says that
    are left. `failures`: how many of their requests had no good answer. With none, everybody who could have a seat has it."""
    wrong, slow, have = [], [], Counter(pages)
    fewer = slow if failures else wrong
    if ordered < min(seats, many):
        fewer.append(f"only {ordered} could order a seat")
    if have["confirmed"] > seats:
        wrong.append(f"{have['confirmed']} have a seat, and there are {seats}")
    silent = have[None] + (left is None)
    if have["confirmed"] + have[None] < min(seats, ordered):
        fewer.append(f"{have['confirmed']} have a seat, of {seats} that there are and {ordered} who ordered one")
    if not silent and left != seats - have["confirmed"]:
        wrong.append(f"{have['confirmed']} have a seat, and the page says that {left} are left of {seats}")
    if have["pending"]:
        fewer.append(f"{have['pending']} payments were left without an answer")
    if silent:
        slow.append(f"{silent} pages did not say who has a seat")
    return wrong, slow


async def a_run(crowd: Crowd, people: dict[str, list[Person]], seats: int) -> dict:
    """A raid run that opens, and many who want its seats at once. All of them order one, and then all of them say that they sent the gold, which is
    the worst that can be. The admins look at the payments at the same time: so many have a seat as there are, and the gold of the others goes back."""
    from datetime import datetime, timedelta, timezone
    customers, admins = people["customer"], people["admin"]
    await _come([*customers, *admins])
    they = {"seats": seats, "customers": len(customers)}
    if not (form := await _surely(lambda: admins[0].send("GET /admin/raids/form"))):
        return they | {"not seen": f"the page that schedules a run did not open: {_why(crowd, 'GET /admin/raids/form')}"}
    raid = form["raids"][0]
    run = await admins[0].send("POST /admin/raids", {
        "service_id": raid["id"], "region": "eu", "start_at": (datetime.now(timezone.utc) + timedelta(days=5)).isoformat(), "seats": seats, "boosters": 10,
        "sells": [{"raid_price_id": line["id"], "price": line["price_eu"]} for line in raid["raid_prices"] if line["kind"] == "seat"],
    })
    if not run:
        return they | {"not seen": f"the run could not be scheduled: {_why(crowd, 'POST /admin/raids')}"}

    async def looks(one: Person) -> None:
        one.known["run"] = run["number"]
        await one.open("seat")
    await asyncio.gather(*(looks(one) for one in customers))
    began, sent = time.monotonic(), asyncio.Queue()
    admins_only = {one for one in crowd.people if one.kind == "admin"}

    async def buys(one: Person) -> str | None:
        lines = [line for line in (one.last.get("raid-run") or {"sells": ()})["sells"] if line["kind"] == "seat"]
        if not lines:  # the page did not open
            return None
        line = random.choice(lines)
        price = await one.send("POST /raids/{run}/seat/price", {"price_id": line["id"]})
        if not price:
            return None
        name = _new_id()
        made = await one.does("new_order", name, "POST /raids/{run}/seat", {
            "price_id": line["id"], "character_name": "Crowdling", "character_realm": REALM, "character_class": "mage", "faction": "horde",
            "expected_price": price["price"], "expected_to_pay": price["to_pay"], "order_id": name,
        }, hear=admins_only)
        if not made:
            return None
        crowd.owners[name] = one
        return name

    async def pays(one: Person, order: str) -> None:
        if await one.does("order_update", order, "POST /orders/{order}/submit-payment"):
            await sent.put(order)

    async def checks(one: Person) -> None:
        while (order := await sent.get()) is not None:
            if not await one.confirm_it(order):  # no seat is left for it
                await one.confirm_it(order, give_back=True)

    orders = await asyncio.gather(*(buys(one) for one in customers))
    ordered = time.monotonic() - began
    checking = [asyncio.create_task(checks(one)) for one in admins]
    await asyncio.gather(*(pays(one, order) for one, order in zip(customers, orders) if order))
    for _ in admins:
        await sent.put(None)
    await asyncio.gather(*checking)
    ended = time.monotonic() - began
    failures = crowd.failures("at once")
    read = await asyncio.gather(*(_surely(lambda one=one: one.send("GET /raids/{run}/seat")) for one in customers))
    pages = [page and (page["seat"]["status"] if page["seat"] else "") for page in read]
    bought = sum(order is not None for order in orders)
    left = (await _surely(lambda: customers[0].send("GET /raids/{run}")) or {}).get("seats_left")
    wrong, slow = wrong_in_a_run(seats, len(customers), bought, pages, left, failures)
    return they | {
        "ordered": bought, "have a seat": pages.count("confirmed"), "ordered in": round(ordered, 3),
        "ended in": round(ended, 3), "wrong": wrong, "slow": slow,
    }


async def crowd_of(asked: dict) -> dict:
    """`asked`: who they are, for how many seconds, and what some of them do at once while the others go on."""
    import logging
    import traceback
    logging.getLogger("httpx").setLevel(logging.WARNING)
    crowd = Crowd(asked["people"])
    crowd.hurry = asked.get("hurry", 1.0)
    clock = asyncio.create_task(crowd.watch_the_clock())
    others = [one for one in crowd.people if one.group == "the crowd"]
    ends = time.monotonic() + asked["seconds"]
    going_on = [asyncio.create_task(one.lives(ends)) for one in others]
    moment, errors = None, []
    if what := asked.get("at once"):
        await asyncio.sleep(asked.get("after", 0))
        some = defaultdict(list)
        for one in crowd.people:
            if one.group != "the crowd":
                some[one.kind].append(one)
        try:
            moment = await {"roll": a_roll, "run": a_run}[what[0]](crowd, some, what[1])
        except Exception as error:  # the others go on, and what they found is not lost
            moment = {"not seen": "this program failed in the middle of it"}
            errors.append(error)
    errors += await asyncio.gather(*going_on, return_exceptions=True)
    await asyncio.sleep(Notices.LATE + 0.5)  # what was said at the end has its time too, and everybody is still connected
    found = crowd.summary() | {"at once": moment}
    if broken := Counter("".join(traceback.format_exception(error))[-1500:] for error in errors if isinstance(error, BaseException)):
        found["broken"] = broken
    clock.cancel()
    await asyncio.gather(*(one.leave() for one in crowd.people))
    return found


# -------------------------------------------------------------------------------------- inside a container


async def year(factor: float, least: dict[str, int]) -> dict[str, int]:
    from app.database import async_session
    async with async_session() as db:
        made = await fill_year(db, factor, least)
        await db.commit()
    return made


async def figures() -> list[str]:
    from app.database import async_session
    async with async_session() as db:
        return await wrong_figures(db)


INSIDE = {"year": year, "figures": figures, "sessions": sessions, "crowd_of": crowd_of}


# ------------------------------------------------------------------------------------------ on the server

PROJECT = os.environ.get("CROWD_CHECK_PROJECT", "infinityboost-crowd-check")
OF_THE_SERVER = "0,1"  # the processors of the server. The people have the others
ALL_ITS_MEMORY = 4 * 1024 ** 3
SLOW = "200ms"  # a question that takes this or more leaves its plan in the log
MEASURE = """
LOAD 'auto_explain';
ALTER SYSTEM SET shared_preload_libraries = 'pg_stat_statements', 'auto_explain';
ALTER SYSTEM SET auto_explain.log_format = 'json';
"""
NO_SWAP = "2 processors and 4 GB, without swap"
WITH_SWAP = "2 processors and 4 GB. This computer does not let forbid the swap, and a part that has no memory left is slow here instead of stopping"


def bytes_of(said: str) -> float:
    """What docker stats says of a memory: "12.5MiB"."""
    number, unit = re.fullmatch(r"([\d.]+)([A-Za-z]+)", said).groups()
    return float(number) * {"B": 1, "KiB": 2 ** 10, "MiB": 2 ** 20, "GiB": 2 ** 30}[unit]


def without_values(question: str) -> str:
    """Two questions that only look for another thing, or for more of them, are the same one."""
    said = " ".join(re.sub(r"\$\d+|'[^']*'|\b\d+\b", "?", question).split())
    return re.sub(r"(\?(?:::\w+)?)(?:, \1)+", r"\1", said)


def in_words(plan: dict, deep: int = 0) -> str:
    """A plan as EXPLAIN writes it, without its numbers of cost."""
    about = [plan["Node Type"], *(f"{word} {plan[name]}" for word, name in (("on", "Relation Name"), ("with", "Index Name")) if name in plan)]
    looks = [f"{name}: {plan[name]}" for name in ("Index Cond", "Hash Cond", "Filter", "Sort Key") if name in plan]
    lines = ["  " * deep + " ".join(about) + f", about {plan.get('Plan Rows', 0)} lines" + (f" ({'; '.join(looks)})" if looks else "")]
    return "\n".join([*lines, *(in_words(one, deep + 1) for one in plan.get("Plans", ()))])


class Stopped(SystemExit):
    """Somebody asked it to stop. What goes on without a part of the server does not go on after this."""


class Measured:
    """The server while it is measured: what it has for each part, what each part takes, and what its database is asked."""

    def __init__(self, server):
        self.server, self.limits = server, {}
        self.seen: dict[str, dict] = {}  # a plan of each question
        (server.files / "measure.sql").write_text(MEASURE)
        (server.files / "measure.sql").chmod(0o644)
        (server.files / "people").mkdir()
        # The addresses of the people are what another proxy, in front of this one, would write
        proxy = server.files / "Caddyfile"
        text = proxy.read_text()
        assert "\tservers {\n" in text
        proxy.write_text(text.replace("\tservers {\n", "\tservers {\n\t\ttrusted_proxies static private_ranges\n"))
        processors = os.cpu_count() or 1
        if processors < 4:
            raise SystemExit(f"This computer has {processors} processors: two are for the server, and the people need two more at least")
        server.env |= {"TRUSTED_PROXY_COUNT": "2", "CROWD_PROCESSORS": f"2-{processors - 1}"}

    def start(self) -> None:
        """Everything of the server in its two processors since it starts, and without more memory than its limit, as where there is no swap."""
        server = self.server
        server.compose("down", "-v", "--remove-orphans")  # what another one left, if it was killed
        server.compose("create", "--build")
        parts = json.loads(server.run("docker", "inspect", *server.compose("ps", "-aq").split()))
        for part in parts:
            name, has = part["Config"]["Labels"]["com.docker.compose.service"], part["HostConfig"]
            assert has["Memory"], f"{name} has no limit of memory"
            server.run("docker", "update", "--cpuset-cpus", OF_THE_SERVER, "--memory", str(has["Memory"]), "--memory-swap", str(has["Memory"]), part["Id"])
            self.limits[name] = {"id": part["Id"], "of": min(2, (has["NanoCpus"] or 2e9) / 1e9), "of_memory": round(has["Memory"] / 2 ** 20)}
        del self.limits["migrate"]  # it ends before the others start
        total = sum(part["of_memory"] for part in self.limits.values()) * 2 ** 20
        assert total <= ALL_ITS_MEMORY, f"All the parts can take {total / 2 ** 30:.1f} GB, and the server has 4"
        try:
            server.compose("up", "-d", "--wait")
        except SystemExit as error:  # Compose only says which one did not start
            raise SystemExit(f"{error}\n{server.compose('logs', '--tail', '20')[-5000:]}")
        self.ask("CREATE EXTENSION pg_stat_statements")

    def raise_again(self, fell: list[str]) -> None:
        """Every part that fell starts again, as whoever looks after a server would do, and what comes next begins with all of them. Docker starts
        some by itself, and then it does not forbid them the swap."""
        from server_check import say
        say(f"{' and '.join(fell)} fell in this step, and what comes next has to begin well: started again")
        self.server.compose("restart", *fell)
        self.server.compose("up", "-d", "--wait", "--no-recreate")
        self.is_without_swap()

    def is_without_swap(self) -> bool:
        """Docker does not forbid the swap where it does not find how, as in WSL: it only warns. There is a file for it all the same, which root
        can write."""
        if self.server.run("docker", "info", "--format", "{{.SwapLimit}}").strip() == "true":
            return True
        try:
            for part in json.loads(self.server.run("docker", "inspect", *(one["id"] for one in self.limits.values()))):
                group = Path(f"/proc/{part['State']['Pid']}/cgroup").read_text().strip().removeprefix("0::")
                Path(f"/sys/fs/cgroup{group}/memory.swap.max").write_text("0")
        except OSError:
            return False
        return True

    # ---- its database

    def ask(self, *questions: str) -> str:
        return self.server.compose("exec", "-T", "db", "psql", "-U", "postgres", "-d", "wow_pos", "-AtXq",
            *(one for question in questions for one in ("-c", question))).strip()

    def rows(self, question: str) -> list:
        return json.loads(self.ask(f"SELECT coalesce(json_agg(row_to_json(one)), '[]') FROM ({question}) one"))

    def write_plans_from(self, how_long: str) -> None:
        self.ask(f"ALTER SYSTEM SET auto_explain.log_min_duration = '{how_long}'", "SELECT pg_reload_conf()")

    def plans(self, since: float) -> list[tuple[float, str, dict]]:
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(since))
        return plans_in(self.server.compose("logs", "--no-log-prefix", "--since", stamp, "db"))

    def slowest(self, since: float, some: int = 15) -> list[dict]:
        """What took most of the time of the database, and how it looked for it: the last time that it was slow or, if it never was, at the
        beginning, when all the plans were written."""
        self.seen |= {without_values(question): plan for _, question, plan in sorted(self.plans(since), key=lambda one: one[0])}
        rows = self.rows(f"""
            SELECT query AS question, calls AS times, round(mean_exec_time::numeric, 2) AS mean_ms, round(max_exec_time::numeric, 1) AS slowest_ms,
                round((total_exec_time / 1000)::numeric, 2) AS seconds, rows AS lines
            FROM pg_stat_statements JOIN pg_roles ON pg_roles.oid = userid WHERE rolname = 'app_user' ORDER BY total_exec_time DESC LIMIT {some}""")
        for row in rows:
            row["question"] = " ".join(row["question"].split())
            if plan := self.seen.get(without_values(row["question"])):
                row["plan"] = in_words(plan["Plan"])
        return rows

    def read_whole(self, since: float) -> list[dict]:
        """The questions that looked for something in a whole table since then: where an index may be missing."""
        lines = {row["relname"]: row["reltuples"] for row in self.rows(
            "SELECT relname, reltuples::bigint FROM pg_class WHERE relkind = 'r' AND relnamespace = 'public'::regnamespace")}
        found = defaultdict(list)
        for seconds, question, plan in self.plans(since):
            for table, what in whole_tables(plan, lines):
                found[table, without_values(what)].append((seconds, question))
        return sorted(({
            "table": table, "lines": lines[table], "looks for": what, "times": len(some), "slowest_ms": round(max(some)[0] * 1000, 1),
            "question": max(some)[1][:1500],
        } for (table, what), some in found.items()), key=lambda row: -row["times"])

    # ---- its people

    def python(self, what: str, *said):
        """In a container like the one of the API, and not in that one: what this takes of memory is not the server's."""
        out = self.server.compose("run", "--rm", "--no-deps", "-T", "backend", "python", "crowd_check.py", what, *(json.dumps(one) for one in said))
        return json.loads(out.splitlines()[-1])

    def send(self, wanted: dict[str, int], seconds: float, at_once: dict[str, int] | None = None, **more) -> dict:
        """So many people go on with their day for so long, and the ones of `at_once` do the same at the same moment."""
        at_once, began = at_once or {}, time.time()
        everybody = self.python("sessions", {kind: number for kind in A_YEAR if (number := wanted.get(kind, 0) + at_once.get(kind, 0))})
        seen = Counter()
        for who in everybody:
            seen[who["kind"]] += 1
            who["group"] = "the crowd" if seen[who["kind"]] <= wanted.get(who["kind"], 0) else "at once"
        everybody += [{"kind": "visitor"}] * wanted.get("visitor", 0)
        asked = self.server.files / "people" / "asked.json"
        asked.write_text(json.dumps({"people": everybody, "seconds": seconds, **more}))
        asked.chmod(0o644)
        asked.parent.chmod(0o755)
        self.ask("SELECT pg_stat_statements_reset()")
        watch = Watch(self)
        watch.start()
        try:
            found = json.loads(self.server.compose("run", "--rm", "-T", "--no-deps", "crowd").splitlines()[-1])
        finally:
            watch.over.set()
            watch.join(30)
        found = {"people": len(everybody), "who": wanted, **found, **watch.summary(), "questions": []}
        try:
            if fell := [name for name, part in found["parts"].items() if part["died"] or part["out of memory"]]:
                self.raise_again(fell)  # also before its questions are read: it can be the database
            found["questions"] = self.slowest(began)
        except Stopped:
            raise
        except SystemExit as error:  # how it fell is what there is to know, and the next one tries again
            print(f"It did not start again: {str(error)[:2000]}", file=sys.stderr)
        return found


class Watch(threading.Thread):
    """While the people are in: what each part takes, and how many connections the API has."""

    def __init__(self, measured: Measured):
        super().__init__(daemon=True)
        self.measured, self.over = measured, threading.Event()
        self.processors, self.memory, self.connections, self.used, self.wait = defaultdict(list), defaultdict(list), [], [], []
        self.before, self.empty = self._starts(), set()

    def _starts(self) -> dict[str, tuple]:
        """How many times each part started, when the last one was, and if it is there."""
        ids = {part["id"]: name for name, part in self.measured.limits.items()}
        return {ids[one["Id"]]: (one["RestartCount"], one["State"]["StartedAt"], one["State"]["Running"]) for one in json.loads(self.measured.server.run("docker", "inspect", *ids))}

    def run(self) -> None:
        """Docker says that one ran out of memory when it happens, and forgets it once it has started again."""
        command = ["docker", "events", "--filter", "event=oom", "--format", "{{.Actor.ID}}"]
        with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as out_of_memory:
            try:
                self._looks()
            finally:
                out_of_memory.terminate()
                self.empty = {*out_of_memory.stdout.read().split()}

    def _looks(self) -> None:
        names = {part["id"][:12]: name for name, part in self.measured.limits.items()}
        while not self.over.is_set():
            try:
                for line in self.measured.server.run("docker", "stats", "--no-stream", "--format", "{{json .}}", *names).splitlines():
                    part = json.loads(line)
                    name = names[part["ID"][:12]]
                    self.processors[name].append(float(part["CPUPerc"].rstrip("%")) / 100)
                    self.memory[name].append(bytes_of(part["MemUsage"].split(" / ")[0]) / 2 ** 20)
                total, used, wait = self.measured.ask(
                    "SELECT concat_ws(' ', count(*), count(*) FILTER (WHERE state <> 'idle'), count(*) FILTER (WHERE wait_event_type = 'Lock')) "
                    "FROM pg_stat_activity WHERE usename = 'app_user'").split()
                self.connections.append(int(total))
                self.used.append(int(used))
                self.wait.append(int(wait))
            except (SystemExit, KeyError, ValueError) as error:  # a part that is starting again says nothing, and that is told apart (died)
                print(f"Nothing was read of the server this time: {str(error)[:200]}", file=sys.stderr)
                time.sleep(1)

    def summary(self) -> dict:
        now, mean = self._starts(), lambda some: round(sum(some) / len(some), 3) if some else 0
        return {
            "processors": round(sum(mean(some) for some in self.processors.values()), 3), "connections": max(self.connections, default=0),
            "connections in use": mean(self.used),  # the API keeps open the ones that it has opened once
            "wait for a lock": max(self.wait, default=0),
            "parts": {name: {
                "processors": mean(self.processors[name]), "most": round(max(self.processors[name], default=0), 3), "of": part["of"],
                "memory": round(max(self.memory[name], default=0)), "of_memory": part["of_memory"], "died": now[name] != self.before[name] or not now[name][-1],
                "out of memory": part["id"] in self.empty,
            } for name, part in self.measured.limits.items()},
        }


def told(step: dict) -> str:
    """A step in some lines, for whoever looks at it while it runs."""
    notices, parts = step["notices"], step["parts"]
    ms = lambda seconds: "-" if seconds is None else f"{seconds * 1000:.0f} ms"  # noqa: E731
    return "\n".join([
        f"  {step['people']} people asked {step['asked']} times: half of them {ms(step['median'])}, 95 of 100 {ms(step['95'])}, and {step['failed']} failed",
        f"  {notices['heard']} notices got to an open page: half of them in {ms(notices['median'])}, 95 of 100 in {ms(notices['95'])}, and {notices['never']} did not {notices['which'] or ''}",
        f"  what they did: {', '.join(f'{number} {route}' for route, number in sorted(step['did'].items()))}",
        f"  the server took {step['processors']:.2f} of its 2 processors, and {step['connections']} connections of the database, {step['connections in use']:.1f} of them in use",
        "  " + ", ".join(f"{name} {part['processors']:.2f}/{part['of']:g} and {part['memory']}/{part['of_memory']} MB" for name, part in parts.items()),
        *(f"  LOOK AT THIS: {one}" for one in (*what_fell(step), *what_is_ours(step))),
        *(f"  {row['95'] * 1000:>6.0f} ms  {row['route']}{'' if group == 'the crowd' else ', at once'}" for group, row in sorted(
            ((group, row) for group, some in step["routes"].items() for row in some), key=lambda one: -one[1]["95"])[:10]),
        *(f"  failed: {row['route']} {row['failed']}" for some in step["routes"].values() for row in some if row["failed"]),
        *(f"  {number} of them ended with: {error}" for error, number in step.get("broken", {}).items()),
    ])


def measure(asked: argparse.Namespace, files: Path, found: dict) -> None:
    from server_check import Server, say

    server = Server(files, PROJECT, ("local/crowd_check.yaml",))
    measured, does = Measured(server), set(asked.only or ("steps", "roll", "run"))
    beside, most = how_many(asked.beside), how_many(max(asked.people))
    admins = max(1, asked.run // 20)  # as many more as there are in a crowd of that size
    least = {"customer": max(most["customer"], beside["customer"] + asked.run), "booster": max(most["booster"], beside["booster"] + asked.roll),
             "advertiser": max(most["advertiser"], 1), "admin": max(most["admin"], beside["admin"] + admins)}

    def check_figures(when: str) -> None:
        found[f"figures {when}"] = wrong = measured.python("figures")
        say(f"the figures {when}: " + ("all of them are right" if not wrong else "WRONG\n  " + "\n  ".join(wrong)))

    say("from nothing: the images are made, and every part starts in the processors 0 and 1")
    with server.raised(measured.start):
        if not measured.is_without_swap():
            found["the server"] = WITH_SWAP
            say(WITH_SWAP)
        say("every part answers. The data of a year")
        found["the year"] = measured.python("year", asked.year, least)
        measured.ask("VACUUM ANALYZE")
        say(f"there are {', '.join(f'{number} {what}' for what, number in found['the year'].items())}")
        check_figures("before")

        if does == {"data"}:
            return
        say("one of each kind does everything once, in a hurry, to see what each page asks the database")
        began = time.time()
        measured.write_plans_from("0")
        found["one of each"] = measured.send(dict.fromkeys(PEOPLE, 1), asked.alone, hurry=0.2)
        found["tables read whole"] = measured.read_whole(began)
        measured.write_plans_from(SLOW)
        say(told(found["one of each"]))
        for row in found["tables read whole"]:
            say(f"  {row['table']} ({row['lines']} lines) was read whole {row['times']} times, looking for {row['looks for'][:150]}")
        known, others = map(int, measured.ask("SELECT count(*) FILTER (WHERE ip_address LIKE '198.18.%') || ' ' || count(*) FILTER (WHERE ip_address NOT LIKE '198.18.%') FROM audit_logs").split())
        if others:
            raise SystemExit(f"The API does not know the people by their own addresses: {known} lines of the Audit Log have one, and {others} have another")
        if not known:
            raise SystemExit("Nobody did anything that the Audit Log writes, so it is not known if the API knows each one by their own address: give them more seconds with --alone")

        if "steps" in does:
            found["steps"] = []
            for people in asked.people:
                say(f"{people} people for {asked.minutes:g} minutes")
                found["steps"].append(measured.send(how_many(people), asked.minutes * 60))
                say(told(found["steps"][-1]))
        if "roll" in does:
            found["rolls"] = []
            for rolls in (1, 3):
                say(f"{asked.roll} boosters press at once in {rolls} roll{'s' * (rolls > 1)}, and {asked.beside} people go on")
                found["rolls"].append(measured.send(beside, 90, {"booster": asked.roll, "customer": 1, "admin": 1}, **{"at once": ["roll", rolls], "after": 15}))
                say(f"{told(found['rolls'][-1])}\n  {found['rolls'][-1]['at once']}")
        if "run" in does:
            say(f"{asked.run} customers want the {asked.seats} seats of a run at once, and {asked.beside} people go on")
            found["the run"] = measured.send(beside, 90, {"customer": asked.run, "admin": admins}, **{"at once": ["run", asked.seats], "after": 15})
            say(f"{told(found['the run'])}\n  {found['the run']['at once']}")
        check_figures("after")


def in_plain_words(found: dict) -> list[str]:
    """What the owner wants to know of all of it."""
    says = []
    if steps := found.get("steps"):
        well, why = what_it_takes(steps)
        says += [f"The server takes {well} people at once well." if well else "The server does not take well the fewest people that were tried.", why]
    for what, some in (("roll", found.get("rolls", [])), ("run", [found["the run"]] if "the run" in found else [])):
        for one in some:
            wrong, slow, not_seen = (one["at once"].get(name) for name in ("wrong", "slow", "not seen"))
            others, more = one["groups"].get("the crowd"), [*what_fell(one), *what_is_ours(one)]
            says.append(f"The {what} of many at once ({', '.join(f'{name}: {value}' for name, value in one['at once'].items() if name not in ('wrong', 'slow', 'not seen'))}): "
                        + (f"NOT SEEN: {not_seen}." if not_seen else f"WRONG: {'; '.join(wrong)}." if wrong else "all of it was right.")
                        + (f" The server was slow for so many: {'; '.join(slow)}." if slow else "")
                        + (f" Meanwhile, of the others, 95 of 100 answers took {others['95']:.2f} s and {others['failed']} requests failed." if others else "")
                        + (f" And {', and '.join(more)}." if more else ""))
    wrong = found["figures before"] + found.get("figures after", [])
    says.append("Every figure adds up." if not wrong else f"WRONG FIGURES: {'; '.join(wrong)}.")
    return says


def is_right(says: list[str]) -> bool:
    """Nobody got what was of somebody else, however many there were. How fast it was is another thing, and what could not begin says nothing."""
    return not any(word in one for one in says for word in ("WRONG", "NOT SEEN"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], epilog="What each kind of person does is in the tables of this file.")
    numbers = lambda said: [int(one) for one in said.split(",")]  # noqa: E731
    parser.add_argument("--people", type=numbers, default="25,50,100,200,400", help="how many there are in each step (%(default)s)")
    parser.add_argument("--minutes", type=float, default=3, help="how long each step is (%(default)s)")
    parser.add_argument("--roll", type=int, default=100, help="how many boosters press at once in the same roll (%(default)s)")
    parser.add_argument("--run", type=int, default=60, help="how many customers want a seat of the same run at once (%(default)s)")
    parser.add_argument("--seats", type=int, default=20, help="how many seats that run has (%(default)s)")
    parser.add_argument("--beside", type=int, default=50, help="how many people go on with their day during the roll and the run (%(default)s)")
    parser.add_argument("--year", type=float, default=1, help="how much of the data of a year there is: 0.1 is a tenth of it (%(default)s)")
    parser.add_argument("--alone", type=int, default=120, help="seconds that one of each kind has at the beginning, to see what each page asks (%(default)s)")
    parser.add_argument("--only", type=lambda said: said.split(","), help="steps, roll, run or some of them with commas. data: nobody comes, only the year and its figures")
    parser.add_argument("--file", type=Path, default=Path("crowd-check.json"), help="where all of what it found is written (%(default)s)")
    asked = parser.parse_args()
    if unknown := set(asked.only or ()) - {"steps", "roll", "run", "data"}:
        parser.error(f"--only does not know {', '.join(sorted(unknown))}")

    def stop(*_) -> None:
        for one in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            signal.signal(one, signal.SIG_IGN)  # it only has to be asked once: what is left is to take it away
        raise Stopped("Stopped. All of it was taken away")

    for one in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(one, stop)
    found = {"when": time.strftime("%Y-%m-%d %H:%M"), "the server": NO_SWAP, "asked": vars(asked) | {"file": str(asked.file)}}
    try:
        with tempfile.TemporaryDirectory(prefix="crowd-check-") as folder:
            measure(asked, Path(folder), found)
        found["in plain words"] = in_plain_words(found)
    finally:  # half an hour of numbers is not lost for what comes after them
        asked.file.write_text(json.dumps(found, indent=1, ensure_ascii=False), encoding="utf-8")
    print("\n".join(["", *found["in plain words"], f"All of it is in {asked.file}"]))
    raise SystemExit(not is_right(found["in plain words"]))


if __name__ == "__main__":
    if sys.argv[1:] and sys.argv[1] in INSIDE:
        said = [json.loads(Path(one).read_text()) if one.startswith("/") else json.loads(one) for one in sys.argv[2:]]
        print(json.dumps(asyncio.run(INSIDE[sys.argv[1]](*said))))
    else:
        main()
