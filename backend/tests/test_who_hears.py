"""Who hears what, once and when it is true: the table of the coherence document, row by row.

Covers:
- Each event of an order, done in every way that there is: a page, a command of Discord, the bot by itself, a deadline. The
  customer, the booster, the one who leaves, the advertiser and the admins hear the same whoever did it
- What an order gives when it ends is told once each, and a notice that fails loses only itself
- No answer waits for Discord, for a phone or for the mail server
- What could not be saved is not told
- The payouts of the boosters and of the advertisers, and a payout with the wrong amount. Whoever gets one hears that its gold was sent in one
  way: how much, to which character and how they confirm it. Its code is only in their private messages of Discord
- The gold that an advertiser collects of their customer, from the permission until it is handed over, given back or paid back
- An order without a payment ticket, wherever it was made, a ban that Discord refuses, and a customer who is not in the server
- What only the admins hear is said in Discord too, once and in one place, and by one function
- Nothing of what the backend asks the bot is lost in silence, and no notice leads to a page that does not exist

What the bot says by itself is in bot/tests/test_notices.py.
"""

from __future__ import annotations

import asyncio
import json
import re
import threading
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import starlette.background
from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import delete, select, update

import app
from app import main
from app.config import get_settings
from app.models.advertiser_payment import AdvertiserPayment, AdvertiserPaymentStatus
from app.models.audit import AuditLog
from app.models.booster_character import BoosterCharacter
from app.models.booster_payment import BoosterPayment
from app.models.gold_receiver import GoldReceiver
from app.models.marketing import AdvertiserTier, TierConfig
from app.models.notification import Notification
from app.models.order import BoosterRole, BoostStep, Faction, Order, OrderBooster, OrderBoosterStatus, OrderStatus, Region
from app.models.transaction import Transaction, TransactionType
from app.models.user import User, UserRole
from app.routers import advertiser_payments, booster_payments
from app.routers.orders import _settlement
from app.services import collected_orders, email_service, notification_service, order_notices, push_service
from app.services.addon_codes import SENT
from app.services.character_service import set_payment_alt
from app.services.notification_service import order_page
from app.services.payment_deadline import overdue
from app.services.referral_service import use_friend_code
from app.services.refunds_to_give import refund_page
from app.wording import DISPUTE_ENDS, time_mark
from tests.test_addon_codes import NOW, made as coded
from tests.test_booster_payments import _create_completed_order_with_booster
from tests.test_disputes import VALID_PNG
from tests.test_rates_and_rewards import saved  # noqa: F401  the tiers and the milestones of a new database
from tests.test_roll_expiry import _new_order, _now, _roll, _rolling_order
from tests.test_team_invitations import (  # noqa: F401  most of them are fixtures
    _messages, _ok, _pushed, _refusal, as_user, build, invite, invited, pages, person, pushes,
)
from tests.test_team_recovery import ENDS, lead, team  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

BOT = "http://bot.test"
APP = Path(app.__file__).resolve().parent
REPOSITORY = Path(__file__).resolve().parents[2]  # in the container it is `/`, with these two files (checks.yaml)
SIDES = ("web", "discord")
PAYING = {"character_received": "Bank", "realm_received": "Draenor", "without_code": True}


# ------------------------------------------------------------------------------------------- what each one hears

# The notices that the bot knows how to show: the statuses of an order, and its list of the others.
LOOKS = {status.value for status in OrderStatus} | set(re.findall(
    r'^    "(\w+)": \("',
    re.search(r"^NOTICES = \{$(.*?)^\}$", (REPOSITORY / "bot" / "looks.py").read_text(encoding="utf-8"), re.S | re.M)[1], re.M,
))


def _pages_of_the_web() -> set[str]:
    """Every path of App.tsx, as a pattern."""
    known, parent = {"/"}, ""
    for line in (REPOSITORY / "frontend" / "src" / "App.tsx").read_text(encoding="utf-8").splitlines():
        if page := re.search(r'<Route path="([^"*]+)" (.*)$', line):
            path = f"{parent}/{page[1].strip('/')}".rstrip("/") or "/"
            known.add(re.sub(r":\w+", "[^/]+", path))
            if not page[2].rstrip().endswith("/>"):  # it has pages inside
                parent = path.rstrip("/")
        elif "</Route>" in line:
            parent = ""
    return known


PAGES = _pages_of_the_web()


def exists(link: str) -> bool:
    return any(re.fullmatch(page, re.split(r"[?#]", link)[0]) for page in PAGES)


@pytest.fixture
def told(monkeypatch):
    """What the bot is asked, in order: the route and the body.

    `told.refuses` are the routes that it answers with an error, or that it does not answer in time (None). `told.early` are
    the ones asked before the answer of the page or of the command was on its way. `told.meanwhile` is what happens while the
    backend gives a slow bot more time.
    """
    class Told(list):
        def __init__(self):
            super().__init__()
            self.refuses, self.early, self.answered, self.meanwhile = {}, [], False, None

        def of(self, *routes: str) -> list[dict]:
            return [body for route, body in self if route in routes]

        def clear(self) -> None:
            super().clear()
            self.early, self.answered = [], False

    messages = Told()

    async def answer(_transport, request):
        assert str(request.url).startswith(f"{BOT}/webhook/"), request.url
        assert request.headers["X-Bot-Key"] == get_settings().bot_api_key
        route, body = request.url.path.removeprefix("/webhook/"), json.loads(request.content)
        messages.append((route, body))
        if not messages.answered:
            messages.early.append(route)
        if route == "notification":  # any other status comes out blue and with a bell
            assert body["status"] in LOOKS, body
            assert not body["url"] or exists(body["url"]), body
        if route == "admin-notice":
            assert exists(body["url"]), body
        status = messages.refuses.get(route, 200)
        if status is None:
            raise httpx.ReadTimeout("It is still at it")
        return httpx.Response(status, json={"success": True, "channel_id": "777"}, request=request)

    run = starlette.background.BackgroundTasks.__call__

    async def after_the_answer(tasks):
        messages.answered = True
        await run(tasks)

    async def wait(seconds):
        assert seconds > 0
        if messages.meanwhile:
            await messages.meanwhile()

    monkeypatch.setattr(starlette.background.BackgroundTasks, "__call__", after_the_answer)
    monkeypatch.setattr(order_notices, "asyncio", SimpleNamespace(sleep=wait))
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", answer)
    monkeypatch.setattr(get_settings(), "bot_webhook_url", BOT)
    return messages


@pytest.fixture
def emails(monkeypatch):
    """Who gets an email, and its subject without the number of the order."""
    sent = []

    def send_email(*, to_email, subject, **_):
        sent.append((to_email, subject.split(" - ")[0]))
        return True

    monkeypatch.setattr(email_service, "send_email", send_email)
    return sent


async def _on_their_way() -> None:
    """The pushes and the emails go after the answer, on their own."""
    await _pushed()
    await asyncio.gather(*email_service.on_their_way)


# The messages of the bot that are for one person, and the field that says who. The others are about a ticket or a channel.
PRIVATE = {
    "notification": "discord_id", "order-complete": "customer_discord_id", "tracking-update": "customer_discord_id",
    "payment-initiated": "booster_discord_id", "advertiser-payout-sent": "discord_id", "booster-payout": "booster_discord_id",
    "payment-flagged": "admin_discord_id", "payout-confirmed-admin": "admin_discord_id",
}


@pytest.fixture
def heard(db_session, told, emails, pushes):  # noqa: F811
    """Everything that somebody heard, in the bell, in Discord and by email. What they did not is not there."""
    async def by(who: User) -> dict:
        await _on_their_way()
        assert [link for *_, link in pushes if not exists(link)] == []
        bell = await db_session.scalars(
            select(Notification.title).where(Notification.user_id == who.id).order_by(Notification.created_at)
        )
        everything = {
            "bell": list(bell),
            "discord": [body.get("title") or route for route, body in told if body.get(PRIVATE.get(route)) == who.discord_id],
            "email": [subject for address, subject in emails if address == who.email],
        }
        return {where: what for where, what in everything.items() if what}
    return by


def channel(told) -> list[tuple]:
    """What the admins read in Discord, all of them in the same place: the title, where it is and if it calls them."""
    return [(note["title"], "ticket" if note["ticket"] else "channel", note["call_admins"]) for note in told.of("admin-notice")]


def hears(title: str, *, discord: str | bool = True, email: str | None = None, bell: bool = True) -> dict:
    said = {"bell": [title] if bell else [], "discord": [title if discord is True else discord] if discord else [],
            "email": [email] if email else []}
    return {where: what for where, what in said.items() if what}


# ----------------------------------------------------------------------------------------------- the table


@dataclass
class Row:
    """An event, the ways of doing it and what each one hears. Whoever is not here hears nothing."""
    ways: dict[str, object]
    order: dict = field(default_factory=dict)
    customer: dict = field(default_factory=dict)
    booster: dict = field(default_factory=dict)
    former: dict = field(default_factory=dict)
    advertiser: dict = field(default_factory=dict)
    admin: dict = field(default_factory=dict)
    channel: tuple = ()  # what the admins read in Discord: channel(told)


def _seen(w, more: dict) -> dict:
    """What was written down before of the same."""
    return {"arrived_before": 0 if more.get("type") == "payout" else w.order.gold_paid or 0}


def _pay(where: str, gold: int = 100_000, **more):
    """Every way of writing down what the customer sent."""
    def do(w):
        if where == "discord":
            return w.bot.post("/bot/transactions", json={
                **PAYING, "order_number": w.number, "gold_amount": gold, "confirmed_by_discord_id": w.people.admin.discord_id,
                **_seen(w, more), **more,
            })
        return w.admin.post(where, json={**PAYING, "order_id": w.id, "gold_amount": gold, **{"type": "payment", **_seen(w, more), **more}})
    return do


def _status(status: str):
    return lambda w: w.admin.patch(f"/orders/{w.id}", json={"status": status})


def _override(status: str):
    return lambda w: w.admin.post(f"/admin/orders/{w.id}/override-status", json={"status": status, "reason": "By hand"})


def _in_discord(**changes):
    """A command of an admin."""
    return lambda w: w.bot.patch(f"/bot/orders/{w.number}", json=changes)


def _named_in_discord(status: str = "in_progress", who: str = "booster"):
    """/admin assign."""
    return lambda w: w.bot.patch(f"/bot/orders/{w.number}", json={
        "booster_discord_id": getattr(w.people, who).discord_id, "status": status,
    })


def _assign(w):
    return w.admin.post(f"/admin/orders/{w.id}/assign", params={"booster_id": str(w.people.booster.id)})


def _named_with_the_order(w):
    return w.admin.patch(f"/orders/{w.id}", json={"booster_id": str(w.people.booster.id), "status": "in_progress"})


def _reassign(w):
    return w.admin.post(f"/admin/orders/{w.id}/reassign", json={"new_booster_id": str(w.people.booster.id), "reason": "Shift"})


def _the_bot_starts_it(w):
    """Its own check of the confirmed orders: nobody typed a command."""
    return w.bot.patch(f"/bot/orders/{w.number}", json={"status": "in_progress"})


def _accept(side: str):
    def do(w):
        if side == "web":
            return w.as_user(w.people.booster).post(f"/orders/{w.id}/accept-assignment")
        return w.bot.post(
            f"/bot/orders/{w.number}/assignment/accept", json={"discord_id": w.people.booster.discord_id},
        )
    return do


async def _the_hour_comes(w):
    """The pass that goes through the orders that nobody has paid."""
    w.told.answered = True  # nobody waits for an answer
    await main.run_payment_deadlines(w.db)


def _ends(way: str):
    return lambda w: ENDS[way](w.order, w.admin, w.bot)


async def _too_late(w):
    w.told.answered = True  # nobody waits for an answer
    await w.db.execute(update(Order).where(Order.id == uuid.UUID(w.id)).values(payment_due_at=_now() - timedelta(minutes=1)))
    await w.db.commit()
    await main.run_payment_deadlines(w.db)


def _move(side: str, step: str = "preparing"):
    def do(w):
        if side == "web":
            return w.as_user(w.people.booster).patch(f"/orders/{w.id}/tracking", json={"step": step})
        return w.bot.patch(f"/bot/orders/{w.number}/tracking", json={
            "step": step, "discord_id": w.people.booster.discord_id,
        })
    return do


def _progress(picture: bool):
    def do(w):
        says = {"booster_discord_id": w.people.booster.discord_id, "message": "Second boss down", "progress_percent": 40}
        if picture:
            return w.bot.post(
                f"/bot/orders/{w.number}/progress/picture", data=says, files={"file": ("p.png", VALID_PNG, "image/png")},
            )
        return w.bot.post(f"/bot/orders/{w.number}/progress", json=says)
    return do


def _collected(what: str, **body):
    """What an admin decides about the gold that an advertiser collects."""
    return lambda w: w.admin.post(f"/admin/hand-overs/{w.number}", json={"what": what, "reason": "I looked at it"})


def _hand_over(where: str, gold: int = 85_000, given_by: str = "advertiser"):
    """Writing down the gold of an order that its advertiser collects."""
    return lambda w: _pay(where, gold, given_by=given_by, arrived_before=w.order.gold_paid)(w)


def _says(what: str, who: str = "advertiser"):
    """A button of the customer or of the advertiser, on the two sides."""
    person = lambda w: getattr(w.people, who)  # noqa: E731
    return {
        "web": lambda w: w.as_user(person(w)).post(f"/orders/{w.id}/{what}"),
        "discord": lambda w: w.bot.post(f"/bot/orders/{w.number}/{what}", json={"discord_id": person(w).discord_id}),
    }


def _pastes(where: str, who: str, what: str = "order"):
    """The code that the addon gives once it sent the mails: of the order, or of a payout that nobody waits for."""
    def do(w):
        one = f"o:{w.number}:{w.order.gold_paid or 0}" if what == "order" else f"b:{uuid.uuid4().hex}"
        code = coded(SENT, {"list": "0123456789ab", "character": "Adabank-Ragnaros", "sent": [{"id": one, "gold": 85_000, "at": NOW}]})
        person = getattr(w.people, who)
        return w.as_user(person).post("/addon/sent", json={"code": code}) if where == "web" else \
            w.bot.post("/bot/addon/sent", json={"discord_id": person.discord_id, "code": code})
    return do


def _arrived(where: str):
    """What the addon of an admin saw in their mail, and they said yes to."""
    def do(w):
        said = {"character": "Goldvault-Draenor", "mails": [{
            "sender": "Adabank-Ragnaros", "code": w.order.verification_code, "copper": 850_000_000, "at": NOW, "given_by": "advertiser",
            "arrived_before": w.order.gold_paid or 0,
        }]}
        return w.admin.post("/addon/arrived/write", json=said) if where == "web" else \
            w.bot.post("/bot/addon/arrived/write", params={"admin_discord_id": w.people.admin.discord_id}, json=said)
    return do


def _take_off(w):
    return w.admin.delete(f"/admin/gold-receivers/{w.bank.id}")


async def _without_the_role(w):
    w.people.advertiser.roles = ["customer"]
    await w.db.commit()
    await _the_hour_comes(w)


PENDING = {"status": OrderStatus.PENDING}
CONFIRMED = {"status": OrderStatus.CONFIRMED, "gold_paid": 100_000}
PLAYING = {"status": OrderStatus.IN_PROGRESS, "gold_paid": 100_000, "current_step": BoostStep.WAITING}
SAYS_PAID = {**PENDING, "payment_submitted_at": _now()}

# Its advertiser collects it: nobody has paid, they have the gold, they say that they handed it over, or an admin has it
TO_COLLECT = {
    **PENDING, "advertiser_collects": True, "pay_to_character": "Adabank", "pay_to_realm": "Ragnaros", "receivers": True,
    "payment_due_at": _now() + timedelta(hours=20),
}
WITH_THEM = {**TO_COLLECT, "payment_submitted_at": _now(), "collected_at": _now()}
HANDED_OVER = {**WITH_THEM, "handed_over_at": _now()}
ARRIVED = {**TO_COLLECT, "status": OrderStatus.CONFIRMED, "gold_paid": 100_000, "handed_over_at": _now(), "kept": 15_000}
ENDED = {"status": OrderStatus.CANCELLED}

ASSIGNED = {
    "customer": hears("Booster Assigned", email="Booster Assigned"), "booster": hears("New Order Assigned"),
}
CANCELLED = hears("Order Cancelled", discord=False, email="Order Cancelled")  # Discord hears it from the bot, with the reason
PAID = hears("Payment Confirmed", email="Payment Confirmed")
STARTED = hears("Order In Progress", email="Boost Started")

TABLE = {
    "the payment is confirmed": Row(
        order=SAYS_PAID, customer=PAID,
        ways={
            "Confirm Payment": lambda w: w.admin.post(f"/admin/orders/{w.id}/confirm-payment", json={"without_code": True, "left": w.order.total_gold}),
            "Record Payment": _pay("/transactions"),
            "/admin confirm": _pay("discord"), "the status": _status("confirmed"), "Override": _override("confirmed"),
            "the status in Discord": _in_discord(status="confirmed"),
        },
    ),
    "a part of the payment arrives": Row(
        order=PENDING, customer=hears("Payment Received"),
        ways={
            "Record Payment": _pay("/transactions", 30_000),
            "/admin confirm": _pay("discord", 30_000), "/admin confirm with another price": _pay("discord", 30_000, total_gold=90_000),
        },
    ),
    "gold arrives for a cancelled order": Row(
        order={"status": OrderStatus.CANCELLED}, customer=hears("Your Gold Will Be Returned"),
        ways={"Record Gold": _pay("/transactions", 30_000), "/admin confirm": _pay("discord", 30_000)},
    ),
    "the payment is refused": Row(
        order=SAYS_PAID, customer=hears("Payment Not Confirmed"),
        ways={"Reject Payment": lambda w: w.admin.post(
            f"/admin/orders/{w.id}/reject-payment", json={"reason": "No trade arrived"},
        )},
    ),
    "the customer says that they paid": Row(
        order=PENDING, admin=hears("Payment Marked as Sent", discord=False),
        channel=(("Payment Marked as Sent", "ticket", True),),
        ways={
            "I Have Paid": lambda w: w.as_user(w.people.customer).post(f"/orders/{w.id}/submit-payment"),
            "I Sent the Gold": lambda w: w.bot.post(
                f"/bot/orders/{w.number}/submit-payment", json={"discord_id": w.people.customer.discord_id},
            ),
        },
    ),
    "the customer of an order without a ticket says that they paid": Row(
        order={**PENDING, "discord_channel_id": None}, admin=hears("Payment Marked as Sent", discord=False),
        channel=(("Payment Marked as Sent", "channel", True),),
        ways={"I Have Paid": lambda w: w.as_user(w.people.customer).post(f"/orders/{w.id}/submit-payment")},
    ),
    "the hour of a scheduled order comes and nobody receives its gold": Row(
        order={**PENDING, "pay_to_character": None, "pay_to_realm": None, "scheduled_for": _now() - timedelta(minutes=1)},
        admin=hears("No Gold Receiver for a Scheduled Order", discord=False),
        channel=(("No Gold Receiver for a Scheduled Order", "channel", True),), ways={"the task": _the_hour_comes},
    ),
    "the price is set": Row(
        order={**PENDING, "total_gold": 0, "service_id": None},
        customer=hears("Price Set for Your Order", email="Price Set"),
        ways={"/admin setprice": _in_discord(total_gold=70_000)},
    ),
    "the price changes": Row(
        order=PENDING, customer=hears("Price Set for Your Order", email="Price Set"),
        ways={"/admin setprice": _in_discord(total_gold=70_000)},
    ),
    "an admin names the booster": Row(
        order=CONFIRMED, **ASSIGNED,
        ways={"Assign Booster": _assign, "the order": _named_with_the_order, "/admin assign": _named_in_discord()},
    ),
    "an admin names the booster over a roll": Row(
        order={"status": OrderStatus.ROLLING, "gold_paid": 100_000}, **ASSIGNED,
        ways={"Assign Booster": _assign, "the order": _named_with_the_order, "/admin assign": _named_in_discord("rolling")},
    ),
    "an admin names the booster before the payment": Row(
        order=PENDING, **ASSIGNED,
        ways={"Assign Booster": _assign, "/admin assign": _named_in_discord("pending")},
    ),
    "an admin confirms the payment and names the booster at once": Row(
        order=SAYS_PAID, booster=ASSIGNED["booster"],
        customer={where: ["Booster Assigned", "Payment Confirmed"] for where in ("bell", "discord", "email")},
        ways={
            "the order": lambda w: w.admin.patch(f"/orders/{w.id}", json={
                "booster_id": str(w.people.booster.id), "status": "confirmed"}),
            "the order in Discord": _named_in_discord("confirmed"),
        },
    ),
    "an admin changes the booster before the payment": Row(
        order={**PENDING, "has": "former"}, **ASSIGNED, former=hears("Order Reassigned"),
        ways={"Reassign": _reassign, "/admin assign": _named_in_discord("pending")},
    ),
    "an admin changes the booster": Row(
        order={**CONFIRMED, "has": "former"}, **ASSIGNED, former=hears("Order Reassigned"),
        ways={"Reassign": _reassign, "/admin assign": _named_in_discord()},
    ),
    "an admin changes the booster of an order that has started": Row(
        order={**PLAYING, "has": "former"}, **ASSIGNED, former=hears("Order Reassigned"),
        ways={"Reassign": _reassign, "/admin assign": _named_in_discord()},
    ),
    "an admin names the booster that it has already": Row(
        order={**PLAYING, "has": "booster"}, ways={"/admin assign": _named_in_discord()},
    ),
    "the winner of the roll accepts": Row(
        order={**CONFIRMED, "has": "booster", "place": OrderBoosterStatus.INVITED},
        customer=ASSIGNED["customer"], ways={side: _accept(side) for side in SIDES},
    ),
    "an admin names the winner who has not answered": Row(
        order={**CONFIRMED, "has": "booster", "place": OrderBoosterStatus.INVITED}, **ASSIGNED,
        ways={"/admin assign": _named_in_discord()},
    ),
    "whoever got it from another booster starts it": Row(
        order={**CONFIRMED, "has": "booster"}, customer=STARTED, ways={side: _accept(side) for side in SIDES},
    ),
    "an admin starts it by hand": Row(
        order={**CONFIRMED, "has": "booster"}, customer=STARTED, booster=hears("Order Started"),
        ways={"Override": _override("in_progress"), "the status": _status("in_progress"),
              "the status in Discord": lambda w: w.bot.patch(f"/bot/orders/{w.number}", json={
                  "status": "in_progress", "reason": "By hand"})},
    ),
    "the bot starts it, once it is paid": Row(
        # Its message has the ticket that it has just opened, so the backend leaves Discord to it.
        order={**CONFIRMED, "has": "booster"}, customer=STARTED, booster=hears("Order Started", discord=False),
        ways={"the check of the bot": _the_bot_starts_it},
    ),
    "it goes back before the start, with its booster": Row(  # the bot does not start it again: only they do
        order={**PLAYING, "has": "booster"}, booster=hears("Order Taken Back"), ways={"Override": _override("confirmed")},
    ),
    "it goes back to wait for its payment": Row(
        order={**CONFIRMED, "gold_paid": 0, "has": "booster"},
        customer=hears("Payment Needed Again", email="Payment Needed Again"), ways={"Override": _override("pending")},
    ),
    "the order is cancelled": Row(
        order=PENDING, customer=CANCELLED,
        ways={
            "the customer": lambda w: w.as_user(w.people.customer).post(f"/orders/{w.id}/cancel"),
            "Cancel": _status("cancelled"), "Override": _override("cancelled"),
            "/admin cancel": _in_discord(status="cancelled", reason="The raid is closed"), "the deadline": _too_late,
        },
    ),
    "an order with a booster is cancelled": Row(
        order={**CONFIRMED, "gold_paid": 0, "has": "booster"}, customer=CANCELLED,
        booster=hears("Order Cancelled", discord=False),
        ways={"Cancel": _status("cancelled"), "Override": _override("cancelled"),
              "/admin cancel": _in_discord(status="cancelled")},
    ),
    "an order that was paid is cancelled": Row(  # whoever pays hears it then, and not in the reminder of the next day
        order=CONFIRMED, customer=CANCELLED, admin=hears("Gold to Give Back", discord=False), channel=(("Gold to Give Back", "channel", True),),
        ways={"Cancel": _status("cancelled"), "Override": _override("cancelled"), "/admin cancel": _in_discord(status="cancelled")},
    ),
    "a part of an order was paid, and its customer cancels it": Row(
        order={**PENDING, "gold_paid": 30_000}, customer=CANCELLED,
        admin=hears("Gold to Give Back", discord=False), channel=(("Gold to Give Back", "channel", True),),
        ways={"the customer": lambda w: w.as_user(w.people.customer).post(f"/orders/{w.id}/cancel")},
    ),
    "the order moves to another stage": Row(
        order={**PLAYING, "has": "booster"}, customer=hears("", discord="tracking-update", bell=False),
        ways={side: _move(side) for side in SIDES},
    ),
    "the order is ready to be completed": Row(
        order={**PLAYING, "has": "booster", "current_step": BoostStep.WRAPPING_UP},
        customer=hears("", discord="tracking-update", bell=False), admin=hears("Order Ready for Completion", discord=False),
        channel=(("Order Ready for Completion", "channel", True),),
        ways={side: _move(side, "waiting_completion") for side in SIDES},
    ),
    "the order is completed": Row(  # and its booster and its advertiser have to be paid
        order={**PLAYING, "has": "booster"},
        customer=hears("Order Completed", discord="order-complete", email="Order Completed"),
        admin=hears("Payouts to Start", discord=False), channel=(("Payouts to Start", "channel", False),),
        ways={way: _ends(way) for way in ENDS},
    ),
    "an admin writes down a payout by hand": Row(  # of an order from before the places of the boosters
        order={"status": OrderStatus.COMPLETED, "gold_paid": 100_000, "has": "booster", "place": None},
        booster=hears("", discord="booster-payout", bell=False),
        ways={"Record Payment": _pay("/transactions", 65_000, type="payout"),
              "/admin payout": _pay("discord", 65_000, type="payout")},
    ),
    "the booster writes how it goes": Row(
        order={**PLAYING, "has": "booster"}, customer=hears("Progress Update"),
        ways={"/booster progress": _progress(False), "/booster progress with a picture": _progress(True)},
    ),
    # ------------------------------------------------------------------ an advertiser collects the gold of their customer
    "an admin lets an advertiser collect": Row(
        order={**PENDING, "receivers": False}, advertiser=hears("You Can Collect Gold"), admin=hears("Gold Receivers Changed"),
        ways={"Gold Receivers": lambda w: w.admin.post("/admin/gold-receivers", json={
            "region": "eu", "faction": "horde", "character_name": "Adabank", "character_realm": "Ragnaros",
            "advertiser_id": str(w.people.advertiser.id)})},
    ),
    "an admin takes it away": Row(
        order=TO_COLLECT, customer=hears("Another Character Receives Your Gold"), admin=hears("Gold Receivers Changed"),
        advertiser={
            "bell": ["An Admin Collects Your Order", "You Cannot Collect Gold Now"],
            "discord": ["An Admin Collects Your Order", "You Cannot Collect Gold Now"]},
        ways={"Gold Receivers": _take_off},
    ),
    "an advertiser may not collect any more": Row(
        order=TO_COLLECT, customer=hears("Another Character Receives Your Gold"), advertiser=hears("An Admin Collects Your Order"),
        ways={"their role": _without_the_role},
    ),
    "the customer pays an admin instead": Row(
        order=TO_COLLECT, customer=hears("Payment Received"), advertiser=hears("An Admin Collects Your Order"),
        ways={"Record Payment": _hand_over("/transactions", 30_000, "customer"), "/admin confirm": _hand_over("discord", 30_000, "customer")},
    ),
    "the customer had paid an admin, and the order is cancelled": Row(
        order={**TO_COLLECT, **ENDED}, customer=hears("Your Gold Will Be Returned"),
        ways={"Record Payment": _hand_over("/transactions", 30_000, "customer"), "/admin confirm": _hand_over("discord", 30_000, "customer")},
    ),
    "the customer says that they paid their advertiser": Row(  # and no admin has anything to do yet
        order=TO_COLLECT, advertiser=hears("Your Customer Paid"),
        ways={**_says("submit-payment", "customer"), "an admin": _collected("paid")},
    ),
    "the advertiser says that they have the gold": Row(
        order=TO_COLLECT, customer=hears("Your Advertiser Has the Gold"), ways=_says("submit-payment"),
    ),
    "the advertiser says that they handed it over": Row(
        order=WITH_THEM, admin=hears("Hand-over Marked as Sent", discord=False), channel=(("Hand-over Marked as Sent", "channel", True),),
        ways={**_says("handed-over"), "the code of the addon": _pastes("web", "advertiser"), "/gold-sent": _pastes("discord", "advertiser")},
    ),
    "an admin sent gold that no payout waits for": Row(
        admin=hears("Gold Out of Place", discord=False), channel=(("Gold Out of Place", "channel", True),),
        ways={"the code of the addon": _pastes("web", "admin", "payout"), "/gold-sent": _pastes("discord", "admin", "payout")},
    ),
    "the advertiser handed it over at once": Row(
        order=TO_COLLECT, customer=hears("Your Advertiser Has the Gold"), admin=hears("Hand-over Marked as Sent", discord=False),
        channel=(("Hand-over Marked as Sent", "channel", True),), ways=_says("handed-over"),
    ),
    "a part of a hand-over arrives": Row(
        order=HANDED_OVER, advertiser=hears("Hand-over Received"),
        ways={"Record Payment": _hand_over("/transactions", 30_000), "/admin confirm": _hand_over("discord", 30_000)},
    ),
    "a hand-over arrives": Row(
        order=HANDED_OVER, customer=PAID, advertiser=hears("Hand-over Received"),
        ways={"Record Payment": _hand_over("/transactions"), "/admin confirm": _hand_over("discord"),
              "what arrived in the mail": _arrived("web"), "/admin arrived": _arrived("discord")},
    ),
    "a hand-over did not arrive": Row(order=HANDED_OVER, advertiser=hears("Hand-over Not Found"), ways={"an admin": _collected("not_arrived")}),
    "a hand-over was written down by mistake": Row(
        order=ARRIVED, customer=hears("Payment Not Confirmed Yet"), advertiser=hears("Hand-over Corrected"), ways={"an admin": _collected("undo")},
    ),
    "nobody paid the advertiser": Row(
        order=WITH_THEM, customer=hears("Payment Not Confirmed"), advertiser=hears("Payment Not Confirmed"),
        ways={"an admin": _collected("not_paid")},
    ),
    "nobody paid the advertiser of a cancelled order": Row(
        order={**WITH_THEM, **ENDED}, customer=hears("Your Order Was Closed"), advertiser=hears("Order Closed"),
        ways={"an admin": _collected("not_paid")},
    ),
    "a collected order is cancelled": Row(
        order=TO_COLLECT, customer=CANCELLED, advertiser=hears("Order Cancelled"),
        ways={
            "the customer": lambda w: w.as_user(w.people.customer).post(f"/orders/{w.id}/cancel"), "Cancel": _status("cancelled"),
            "/admin cancel": _in_discord(status="cancelled"), "the deadline": _too_late,
        },
    ),
    "a collected order is cancelled with its gold": Row(
        order=WITH_THEM, customer=CANCELLED, advertiser=hears("Order Cancelled"),
        ways={"the customer": lambda w: w.as_user(w.people.customer).post(f"/orders/{w.id}/cancel"), "Override": _override("cancelled")},
    ),
    "a collected order is cancelled with a part of its gold here": Row(  # the rest is with its advertiser, and all of it goes back at once
        order={**HANDED_OVER, "gold_paid": 30_000}, customer=CANCELLED, advertiser=hears("Order Cancelled"), ways={"Override": _override("cancelled")},
    ),
    "a collected order is cancelled after its hand-over": Row(
        order=ARRIVED, customer=CANCELLED, advertiser=hears("Order Cancelled"),
        admin=hears("Gold to Give Back", discord=False), channel=(("Gold to Give Back", "channel", True),), ways={"Override": _override("cancelled")},
    ),
    "a part of the gold of a cancelled order arrives": Row(  # its customer hears it once, when all of it is there
        order={**HANDED_OVER, **ENDED}, advertiser=hears("Hand-over Received"),
        ways={"Record Payment": _hand_over("/transactions", 30_000), "/admin confirm": _hand_over("discord", 30_000)},
    ),
    "all the gold of a cancelled order arrives": Row(
        order={**HANDED_OVER, **ENDED}, customer=hears("Your Gold Will Be Returned"), advertiser=hears("Hand-over Received"),
        ways={"Record Payment": _hand_over("/transactions", 100_000), "/admin confirm": _hand_over("discord", 100_000)},
    ),
    "the gold of a cancelled order arrives without the commission": Row(
        order={**HANDED_OVER, **ENDED}, customer=hears("Your Gold Will Be Returned"), advertiser=hears("You Owe Gold"),
        ways={"Record Payment": _hand_over("/transactions"), "/admin confirm": _hand_over("discord")},
    ),
    "the platform gives back what an advertiser does not bring": Row(
        order={**WITH_THEM, **ENDED}, customer=hears("Your Gold Will Be Returned"), advertiser=hears("You Owe Gold"),
        admin=hears("Refund From the Platform", discord=False), channel=(("Refund From the Platform", "channel", False),),
        ways={"an admin": _collected("covered")},
    ),
    "the price of a collected order changes": Row(
        order=TO_COLLECT, customer=hears("Price Set for Your Order", email="Price Set"), advertiser=hears("New Price"),
        ways={"/admin setprice": _in_discord(total_gold=120_000)},
    ),
    "the price changes after the hand-over": Row(
        order=ARRIVED, customer=hears("Price Set for Your Order", email="Price Set"), advertiser=hears("New Price"),
        ways={"/admin setprice": _in_discord(total_gold=120_000)},
    ),
    "gold that goes back lowers a commission that was kept": Row(
        order={**ARRIVED, "status": OrderStatus.COMPLETED}, advertiser=hears("You Owe Gold"),
        ways={"Record Payment": _pay("/transactions", 30_000, type="refund"), "in Discord": _pay("discord", 30_000, type="refund")},
    ),
    "an advertiser pays gold back": Row(
        order={**ARRIVED, **ENDED}, advertiser=hears("Gold Paid Back"),
        ways={"Advertiser Payouts": lambda w: w.admin.post("/advertiser-payments/paid-back", json={
            "advertiser_id": str(w.people.advertiser.id), "amount": 5_000, "had": 15_000})},
    ),
}


@pytest.fixture
async def people(person, admin_user):  # noqa: F811
    async def account(name: str, *roles: str, **values) -> User:
        return await person(name, *roles, discord_id=f"9{uuid.uuid4().int % 10**17:017d}", **values)

    return SimpleNamespace(
        customer=await account("Carla", "customer", role=UserRole.CUSTOMER, email="carla@home.test"),
        booster=await account("Bruno", email="bruno@home.test"), former=await account("Fede", email="fede@home.test"),
        advertiser=await account("Ada", "advertiser", role=UserRole.ADVERTISER, email="ada@home.test"), admin=admin_user,
    )


@pytest.fixture
async def world(people, as_user, bot_client, db_session, test_service, told, emails, pushes, tmp_path, monkeypatch):  # noqa: F811
    """An order as the row says, and what is needed to do something to it. Nobody has heard anything yet."""
    from app.services import screenshots

    monkeypatch.setattr(screenshots, "UPLOAD_DIR", tmp_path)

    async def make(**values):
        has, place = values.pop("has", None), values.pop("place", OrderBoosterStatus.ACTIVE)
        receivers, kept, bank = values.pop("receivers", None), values.pop("kept", None), None
        if receivers is not None:  # the character of the platform, and the one of the advertiser if they collect
            place_ = {"region": Region.EU, "faction": Faction.HORDE}
            db_session.add(GoldReceiver(character_name="Goldvault", character_realm="Draenor", **place_))
            if receivers:
                bank = GoldReceiver(
                    character_name="Adabank", character_realm="Ragnaros", advertiser_id=people.advertiser.id, **place_)
                db_session.add(bank)
        order = _new_order(people.customer.id, test_service.id, ends_in_seconds=None)
        order.status, order.advertiser_id, order.discord_channel_id = OrderStatus.PENDING, people.advertiser.id, "4242"
        order.advertiser_commission_rate_bp = 1500
        order.pay_to_character, order.pay_to_realm = "Bankalt", "Draenor"  # it can be paid, so its time runs
        for name, value in values.items():
            setattr(order, name, value)
        if has:
            order.booster_id = getattr(people, has).id
        db_session.add(order)
        await db_session.flush()
        if kept:
            db_session.add_all([
                Transaction(
                    order_id=order.id, type=TransactionType.PAYMENT, gold_amount=order.gold_paid - kept, character_received="Goldvault",
                    realm_received="Draenor", paid_by_discord_id=people.advertiser.discord_id),
                Transaction(
                    order_id=order.id, type=TransactionType.PAYMENT, gold_amount=kept, character_received="Ada", realm_received="N/A",
                    notes=collected_orders.KEPT),
                AdvertiserPayment(
                    advertiser_id=people.advertiser.id, admin_id=people.admin.id, amount=kept, status="confirmed", kept_order_id=order.id,
                    order_ids=json.dumps([str(order.id)])),
            ])
        if has and place:
            invited = place == OrderBoosterStatus.INVITED
            db_session.add(OrderBooster(
                order_id=order.id, booster_id=order.booster_id, role=BoosterRole.LEAD, status=place, invited_at=_now(),
                accepted_at=None if invited else _now(), invitation_expires_at=_now() + timedelta(minutes=30) if invited else None,
            ))
        await db_session.commit()
        told.clear()
        emails.clear()
        return SimpleNamespace(
            order=order, id=str(order.id), number=order.order_number, people=people, as_user=as_user,
            admin=as_user(people.admin), bot=bot_client, db=db_session, told=told, bank=bank,
        )
    return make


async def _do(what, w):
    answer = await what(w)
    if answer is not None:
        assert answer.status_code == 200, answer.text
    return answer


@pytest.mark.parametrize("event, way", [(event, way) for event, row in TABLE.items() for way in row.ways])
async def test_each_one_hears_it_once_whoever_does_it(event, way, world, heard, pages, people, told):  # noqa: F811
    row = TABLE[event]
    w = await world(**row.order)
    opened = {name: await pages(who) for name, who in vars(people).items()}

    await _do(row.ways[way], w)

    for name, who in vars(people).items():
        expected = getattr(row, name)
        assert (name, await heard(who)) == (name, expected)
        # An open page shows what the bell keeps, and nothing else.
        shown = [notice["title"] for notice in _messages(opened[name], "notification")]
        assert (name, shown) == (name, expected.get("bell", []))
    assert tuple(channel(told)) == row.channel
    # A message of Discord can take ten seconds: nobody waits for it, nor does the row of the order.
    assert told.early == []


# ----------------------------------------------------------------------------------------- what the notices say


async def _pages_of(db_session, who: User) -> list[str | None]:
    """What each notice of their bell opens."""
    return list(await db_session.scalars(
        select(Notification.url).where(Notification.user_id == who.id).order_by(Notification.created_at)
    ))


async def _messages_of(db_session, who: User) -> list[str]:
    return list(await db_session.scalars(
        select(Notification.message).where(Notification.user_id == who.id).order_by(Notification.created_at)
    ))


@pytest.mark.parametrize("before, way, now", [
    (CONFIRMED, _assign, "It is in progress: follow it in My Orders."),
    (CONFIRMED, lambda w: w.admin.patch(f"/orders/{w.id}", json={"booster_id": str(w.people.booster.id)}),
     "It is in progress: follow it in My Orders."),
    (PENDING, _assign, "It starts when it is paid."),
])
async def test_the_booster_reads_what_to_do_with_the_order(before, way, now, world, people, db_session):
    w = await world(**before)

    await _do(way, w)

    assert await _messages_of(db_session, people.booster) == [
        f"You've been assigned to order {w.number} (Mythic+ 10 Carry). {now}",
    ]


async def test_a_part_of_a_payment_says_what_is_left(world, people, db_session, told):
    w = await world(**PENDING)

    await _do(_pay("discord", 30_000), w)
    await _do(_pay("/transactions", 20_000, total_gold=90_000), w)
    await _do(_pay("/transactions", 40_000), w)
    await _do(_pay("/transactions", 5_000), w)

    said = await _messages_of(db_session, people.customer)
    assert said == [
        f"We received 30,000g for order {w.number}. 70,000g of 100,000g is left to pay.",
        f"We received 20,000g for order {w.number}. 40,000g of 90,000g is left to pay.",
        f"Payment for order {w.number} has been confirmed. A booster will be assigned soon.",
        f"We received 5,000g for order {w.number}. It is paid in full.",
    ]
    assert [body["message"] for body in told.of("notification")] == said


async def test_gold_for_a_cancelled_order_says_that_it_comes_back(world, people, db_session, told, pages):  # noqa: F811
    """It read that it was paid in full, or how much was left to pay."""
    w = await world(status=OrderStatus.CANCELLED)
    page = await pages(people.customer)

    await _do(_pay("discord", 100_000), w)

    message = (
        f"100,000g arrived for order {w.number}, which is cancelled. An admin will give it back to you in the game, with a code to "
        "confirm that you have it."
    )
    assert await _messages_of(db_session, people.customer) == [message]
    private, = told.of("notification")
    assert (private["message"], private["url"]) == (message, order_page(w.number))
    assert w.id in [change.get("order_id") for change in _messages(page, "order_update")]  # its open page shows the refund


@pytest.mark.parametrize("paid, says", [
    (0, "100,000g is left to pay before {due}. If it does not arrive by then, the order is cancelled."),
    (30_000, "70,000g is left to pay."),  # nobody loses an order that they paid a part of
    (100_000, "An admin is looking at its payment."),
])
async def test_an_order_that_waits_for_its_payment_again_says_what_is_left_and_until_when(paid, says, world, people, db_session, told):
    w = await world(**{**CONFIRMED, "gold_paid": paid})

    await _do(_override("pending"), w)

    due = await db_session.scalar(select(Order.payment_due_at).where(Order.id == w.order.id))
    assert (due is not None) == (paid == 0)
    message = f"Order {w.number} waits for its payment again. " + says.format(due=due and time_mark(due))
    assert await _messages_of(db_session, people.customer) == [message]
    private, = told.of("notification")
    assert (private["message"], private["status"], private["url"]) == (message, "pending", order_page(w.number))


async def test_an_order_that_waits_for_its_payment_again_gets_its_ticket(world, people, told, heard):
    """The one where it was paid closed when it was confirmed, and what it has now can be the one of its booster."""
    w = await world(**{**CONFIRMED, "gold_paid": 30_000}, has="booster")

    await _do(_override("pending"), w)

    asked, = told.of("order-created")
    assert (asked["order_number"], asked["customer_discord_id"], asked["service_name"], asked["total_gold"], asked["again"]) == (
        w.number, people.customer.discord_id, "Mythic+ 10 Carry", 100_000, True,
    )
    assert told.early == []
    assert await heard(people.admin) == {}


@pytest.mark.parametrize("meanwhile, missing", [("nothing", True), ("it opened late", False)])
async def test_the_admins_check_the_ticket_of_that_payment_if_discord_does_not_answer(
    meanwhile, missing, world, people, told, heard, db_session,
):
    """The id that the order has can be the one of its booster, or the one of the payment, which was open all the time: only the bot
    knows it. So nobody reads that it did not open."""
    w = await world(**{**CONFIRMED, "gold_paid": 0}, has="booster")
    told.refuses["order-created"] = None

    async def late():
        if not missing:
            await w.db.execute(update(Order).where(Order.id == w.order.id).values(discord_channel_id="777"))
            await w.db.commit()
    told.meanwhile = late

    await _do(_override("pending"), w)

    assert await heard(people.admin) == (hears("Check the Payment Ticket", discord=False) if missing else {})
    assert channel(told) == ([("Check the Payment Ticket", "channel", True)] if missing else [])
    assert await _messages_of(db_session, people.admin) == ([
        f"Discord did not answer about the payment ticket of order {w.number}, which waits for its payment again. See if it is open: "
        "without it, Carla does not know where to pay. They may not be in the server, its category may be full (Discord takes 50 "
        "channels in each one), or the bot may be off or without permission."
    ] if missing else [])


NOBODY = {"pay_to_character": None, "pay_to_realm": None}


@pytest.mark.parametrize("event, way, order, says", [
    ("it goes back to wait for its payment", "Override", {}, (
        "Order {number} waits for its payment again. 100,000g is left to pay. An admin will tell you which character receives it, "
        "and your time to pay starts then.")),
    ("the payment is refused", "Reject Payment", {}, (
        "We could not confirm your payment for order {number}: No trade arrived. An admin will tell you which character receives "
        "the gold. Send it then, and press I Sent the Gold again.")),
    # They have paid a part, so somebody told them whom
    ("it goes back to wait for its payment", "Override", {"gold_paid": 30_000}, (
        "Order {number} waits for its payment again. 70,000g is left to pay.")),
    ("the price is set", "/admin setprice", {}, (
        "The price for your order {number} has been set to 70,000g. An admin will tell you which character receives the gold, "
        "and your time to pay starts then.")),
])
async def test_nobody_reads_a_date_while_there_is_nobody_to_pay(event, way, order, says, world, people, db_session, told):
    w = await world(**{**TABLE[event].order, **NOBODY, **order})

    await _do(TABLE[event].ways[way], w)

    message = says.format(number=w.number)
    assert await _messages_of(db_session, people.customer) == [message]
    assert [body["message"] for body in told.of("notification")] == [message]


@pytest.mark.parametrize("can_be_paid, says", [
    (True, "Please proceed with payment."),
    (False, "An admin will tell you which character receives the gold, and your time to pay starts then."),
])
async def test_the_email_of_a_price_says_the_same(can_be_paid, says, world, monkeypatch):
    """It asked to pay at once, also when nobody could receive the gold."""
    w = await world(**TABLE["the price is set"].order, **({} if can_be_paid else NOBODY))
    sent = []
    monkeypatch.setattr(email_service, "send_email", lambda *, html_content, **_: sent.append(html_content) or True)

    await _do(TABLE["the price is set"].ways["/admin setprice"], w)
    await _on_their_way()

    mail, = sent
    assert says in " ".join(mail.split()) and "complete the payment" not in mail.lower()


async def test_a_refused_payment_gets_the_character_that_was_added_meanwhile(world, people, db_session, told):
    """While it was marked as sent nobody looked for one, and its customer read to wait for an admin."""
    w = await world(**SAYS_PAID, **NOBODY)
    db_session.add(GoldReceiver(
        region=w.order.region, faction=w.order.faction, character_name="Bankalt", character_realm="Draenor",
    ))
    await db_session.commit()

    await _do(TABLE["the payment is refused"].ways["Reject Payment"], w)

    await db_session.refresh(w.order)
    assert w.order.pay_to_character == "Bankalt"
    assert await _messages_of(db_session, people.customer) == [
        f"We could not confirm your payment for order {w.number}: No trade arrived. Send it and press I Sent the Gold again before "
        f"{time_mark(w.order.payment_due_at)}."
    ]
    assert told.of("payment-details") == [{"order_number": w.number}]  # its ticket said to wait for an admin


@pytest.mark.parametrize("paid", [0, 30_000])
async def test_an_order_that_waits_for_its_payment_again_can_be_marked_as_sent_again(paid, world, people, db_session):
    """The mark of the first time was still there: nobody could pay it, and its deadline never came."""
    w = await world(**{**CONFIRMED, "gold_paid": paid}, payment_submitted_at=_now() - timedelta(days=1))

    await _do(_override("pending"), w)

    await db_session.refresh(w.order)
    assert w.order.payment_submitted_at is None
    if not paid:
        await db_session.execute(update(Order).where(Order.id == w.order.id).values(payment_due_at=_now() - timedelta(minutes=1)))
        assert await db_session.scalar(select(Order.id).where(Order.id == w.order.id, *overdue())) == w.order.id
    await _do(TABLE["the customer says that they paid"].ways["I Have Paid"], w)


async def test_a_paid_order_that_has_its_booster_does_not_look_for_one(world, people, db_session):
    w = await world(**SAYS_PAID, has="booster")

    await _do(TABLE["the payment is confirmed"].ways["Confirm Payment"], w)

    assert await _messages_of(db_session, people.customer) == [
        f"Payment for order {w.number} has been confirmed. Your booster will start soon.",
    ]


async def test_a_refused_payment_says_why_and_until_when_and_the_page_shows_it(world, people, db_session, told, pages):  # noqa: F811
    w = await world(**SAYS_PAID)
    page = await pages(people.customer)

    await _do(TABLE["the payment is refused"].ways["Reject Payment"], w)

    due = await db_session.scalar(select(Order.payment_due_at).where(Order.id == w.order.id))
    message, = await _messages_of(db_session, people.customer)
    assert message == (
        f"We could not confirm your payment for order {w.number}: No trade arrived. Send it and press I Sent the Gold again before "
        f"{time_mark(due)}."
    )
    private, = told.of("notification")
    assert (private["message"], private["status"]) == (message, "payment_rejected")
    assert w.id in [change.get("order_id") for change in _messages(page, "order_update")]


@pytest.mark.parametrize("price, paid, end", [
    (70_000, 0, " Please proceed with payment."), (90_000, 30_000, " You have paid 30,000g, and 60,000g is left to pay."),
    (100_000, 100_000, " It is paid in full."),
])
async def test_the_price_says_what_is_left_to_pay(price, paid, end, world, people, db_session):
    w = await world(status=OrderStatus.CONFIRMED if paid == 100_000 else OrderStatus.PENDING, total_gold=200_000, gold_paid=paid)

    await _do(_in_discord(total_gold=price), w)

    assert await _messages_of(db_session, people.customer) == [
        f"The price for your order {w.number} has been set to {price:,}g.{end}",
    ]


async def test_the_price_of_a_team_says_that_it_is_for_all_of_it(world, people, db_session):
    w = await world(**PENDING, required_boosters=5)

    await _do(_in_discord(total_gold=70_000), w)

    message, = await _messages_of(db_session, people.customer)
    assert "set to 70,000g. It pays the whole team of 5 boosters. Please proceed with payment." in message


async def test_the_ticket_calls_the_admins_when_the_customer_has_paid(world, told, people, db_session, person):  # noqa: F811
    helper = await person("Recruiter", "admin", role=UserRole.ADMIN, admin_permissions=["MANAGE_RECRUITMENT"])
    w = await world(**PENDING, gold_paid=30_000)

    await _do(TABLE["the customer says that they paid"].ways["I Have Paid"], w)

    note, = told.of("admin-notice")
    message = f"Carla says that they sent 70,000g for order {w.number}. Check it, and confirm or reject the payment."
    assert note == {
        "title": "Payment Marked as Sent", "message": message, "url": f"/admin/orders/{w.id}", "order_number": w.number,
        "call_admins": True, "ticket": {
            "channel_id": "4242",  # the customer reads it there too
            "message": f"The customer says that they sent 70,000g for order **{w.number}**. An admin will check it and answer here.",
        },
    }
    assert await _messages_of(db_session, people.admin) == [message]
    assert await _messages_of(db_session, helper) == []  # they cannot confirm it


async def test_nobody_reads_which_admin_did_it(world, told, people, db_session):
    """Not in the bell, nor in what the bot is asked to say. The history and the audit log of the admins have it."""
    done = [
        ("the payment is confirmed", "/admin confirm"), ("an admin changes the booster", "Reassign"),
        ("an admin starts it by hand", "Override"), ("the order is cancelled", "/admin cancel"),
    ]
    for event, way in done:
        await _do(TABLE[event].ways[way], await world(**TABLE[event].order))
    w = await world(**PLAYING, has="booster")
    await _ok(w.admin.patch(f"/orders/{w.id}/tracking", json={"step": "preparing"}))

    stage = told.of("tracking-update")[-1]
    assert (stage["booster_name"], stage["moved_by"]) == ("Bruno", None)
    everything = json.dumps(told) + str([await _messages_of(db_session, who) for who in vars(people).values()])
    assert people.admin.discord_username not in everything


@pytest.mark.parametrize("side", SIDES)
async def test_the_ticket_gets_the_stage_from_both_sides(side, world, told):
    w = await world(**PLAYING, has="booster")

    await _do(_move(side), w)

    stage, = told.of("tracking-update")
    assert (stage["channel_id"], stage["step_name"], stage["moved_by"]) == ("4242", "Preparing", "Bruno")


@pytest.mark.parametrize("side", SIDES)
async def test_only_who_can_complete_an_order_hears_that_it_is_ready(side, world, person, heard):  # noqa: F811
    """As with everything that needs an admin: it asks for the permission, and not for their main role."""
    async def admin(name: str, *roles: str, **values) -> User:
        return await person(name, *roles, "admin", role=UserRole.ADMIN, **values)
    orders = {"admin_permissions": ["MANAGE_ORDERS"]}
    both = await person("Both", "booster", "admin", role=UserRole.BOOSTER, **orders)
    clerk, recruiter = await admin("Clerk", **orders), await admin("Recruiter", admin_permissions=["MANAGE_RECRUITMENT"])
    former = await admin("Former", is_banned=True, **orders)
    w = await world(**{**PLAYING, "current_step": BoostStep.WRAPPING_UP}, has="booster")

    await _do(_move(side, "waiting_completion"), w)

    ready = hears("Order Ready for Completion", discord=False)
    assert [await heard(who) for who in (both, clerk, recruiter, former)] == [ready, ready, {}, {}]


@pytest.mark.parametrize("side", SIDES)
async def test_the_notice_of_an_order_that_is_ready_says_its_booster(side, world, told, people, db_session):
    """Also if an admin moved it there: which one is only in the history of the admins."""
    w = await world(**{**PLAYING, "current_step": BoostStep.WRAPPING_UP}, has="booster")

    if side == "web":
        await _ok(w.admin.patch(f"/orders/{w.id}/tracking", json={"step": "waiting_completion"}))
    else:
        await _ok(w.bot.patch(f"/bot/orders/{w.number}/tracking", json={
            "step": "waiting_completion", "discord_id": people.admin.discord_id,
        }))

    note, = told.of("admin-notice")
    assert note["message"].endswith(" is ready to be marked complete. Booster: Bruno")
    assert await _messages_of(db_session, people.admin) == [note["message"]]


async def test_an_open_page_shows_what_the_booster_writes(world, people, db_session, told, pages):  # noqa: F811
    w = await world(**PLAYING, has="booster")
    opened = [await pages(who) for who in (people.customer, people.booster, people.advertiser, people.admin)]

    await _do(_progress(False), w)

    assert [_messages(page, "progress_update") for page in opened] == [[{"order_id": w.id}]] * 4
    assert await _messages_of(db_session, people.customer) == [f"Order {w.number}: Second boss down (40%)"]


# ----------------------------------------------------------------------------------------- the leader of a team


async def _deadline(w):
    await w.db.execute(update(Order).where(Order.id == uuid.UUID(w.id)).values(roll_ends_at=_now() - timedelta(seconds=1)))
    await w.db.commit()
    await main.run_roll_expiry(w.db)
    for notice in list(main._roll_notices):
        await notice


@pytest.mark.parametrize("way, close", [
    ("the web", lambda w: w.admin.post(f"/orders/{w.id}/end-roll")),
    ("Discord", lambda w: w.bot.post(f"/bot/orders/{w.number}/end-roll")), ("its deadline", _deadline),
])
async def test_the_customer_hears_who_leads_their_team(
    way, close, people, as_user, bot_client, db_session, test_service, heard, told, emails, pushes,  # noqa: F811
):
    """The bot told it, and not to whoever has no leader in the server. In the bell of the web there was nothing."""
    order = await _rolling_order(
        db_session, people.customer.id, test_service.id, ends_in_seconds=60, required_boosters=3,
    )
    await _roll(db_session, order, people.booster, 90)
    w = SimpleNamespace(id=str(order.id), number=order.order_number, admin=as_user(people.admin), bot=bot_client, db=db_session)

    await _do(close, w)

    assert await heard(people.customer) == ASSIGNED["customer"]
    assert (await heard(people.booster))["bell"] == ["You Lead a Team"]
    # It is saved: the deadline has nothing else to save after it.
    await db_session.rollback()
    await db_session.refresh(people.customer)
    assert (await heard(people.customer))["bell"] == ["Booster Assigned"]


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("what, title, email", [
    ("start", "Order In Progress", "Boost Started"), ("lead", "Booster Assigned", "Booster Assigned"),
])
async def test_the_customer_hears_of_their_team_after_the_answer(
    what, title, email, side, team, lead, as_user, bot_client, booster_user, customer_user, person, db_session,  # noqa: F811
    told, emails,
):
    (await db_session.get(User, customer_user.id)).email = "customer@home.test"
    order, *_ = await team(playing=False)
    new = await person("New")
    told.clear()
    emails.clear()

    if what == "lead":
        await _ok(lead(side, order, new, "tank"))
    elif side == "web":
        await _ok(as_user(booster_user).post(f"/orders/{order.id}/team/start"))
    else:
        await _ok(bot_client.post(f"/bot/orders/{order.order_number}/start", json={"lead_discord_id": booster_user.discord_id}))

    private, = told.of("notification")
    assert (private["discord_id"], private["title"], told.early) == (customer_user.discord_id, title, [])
    await _on_their_way()
    assert emails == [("customer@home.test", email)]


# ----------------------------------------------------------------------------------- what an order gives at its end


@pytest.fixture
async def rich(world, people, saved, db_session, person):  # noqa: F811
    """The first order of somebody whom a friend brought: it gives a milestone and the reward for both, and with it the
    customer and the advertiser go up a tier."""
    from app.models.marketing import CustomerLoyaltyTier, CustomerLoyaltyTierConfig, CustomerMilestone, CustomerMilestoneConfig

    friend = await person("Friend", "customer", role=UserRole.CUSTOMER, discord_id=f"9{uuid.uuid4().int % 10**17:017d}")
    await use_friend_code(db_session, people.customer, friend.referral_code)
    await db_session.execute(update(CustomerMilestoneConfig).where(
        CustomerMilestoneConfig.milestone == CustomerMilestone.FIRST_ORDER,
    ).values(reward_type="bonus_gold", reward_value=500, label="First!", description="500g for you"))
    await db_session.execute(update(CustomerLoyaltyTierConfig).where(
        CustomerLoyaltyTierConfig.tier_level == CustomerLoyaltyTier.SILVER,
    ).values(min_completed_orders=1, discount_percentage=4, display_name="Regulars"))
    await db_session.execute(update(TierConfig).where(TierConfig.tier_level == AdvertiserTier.SILVER).values(
        min_orders_30d=1, min_completion_rate=0.0, commission_rate_bp=1717, display_name="Steel",
    ))
    # An advertiser booked it. Without them, the friend is paid for the customer: see who brings whom in test_who_brings.py.
    w = await world(**PLAYING, has="booster")
    w.friend = friend
    return w


@pytest.mark.parametrize("way", ENDS)
async def test_everything_that_an_order_gives_is_told_once(way, rich, people, admin_client, bot_client, heard, db_session, told):
    w = rich
    await db_session.execute(update(Order).where(Order.id == w.order.id).values(advertiser_id=None, advertiser_commission_rate_bp=None))
    await db_session.commit()

    await _ok(ENDS[way](w.order, admin_client, bot_client))

    first, *rest = (await heard(people.customer))["bell"]
    assert (first, sorted(rest)) == ("Order Completed", ["Milestone Achieved: First!", "You Are Regulars Now", "You got 10,000g"])
    in_discord = (await heard(people.customer))["discord"]
    assert sorted(in_discord) == ["Milestone Achieved: First!", "You Are Regulars Now", "You got 10,000g", "order-complete"]
    assert await heard(w.friend) == hears("You got 10,000g")
    assert "You are Regulars now, so your next orders cost 4% less." in await _messages_of(db_session, people.customer)
    assert {body["message"] for body in told.of("notification")} >= {"500g for you"}


@pytest.mark.parametrize("way", ENDS)
async def test_an_advertiser_hears_that_they_went_up(way, rich, people, admin_client, bot_client, heard, db_session):
    await _ok(ENDS[way](rich.order, admin_client, bot_client))

    assert await heard(people.advertiser) == hears("You Are Steel Now")
    assert await _messages_of(db_session, people.advertiser) == [
        "You are Steel now, so you earn 17.17% of the orders that you book from now on.",
    ]
    assert await _pages_of(db_session, people.advertiser) == [TIER_PROGRESS]  # and not the order, where nothing speaks of it


@pytest.mark.parametrize("body, tier", [
    ({"new_tier": "silver", "reason": "They buy a lot"}, "Regulars"), ({"new_tier": "bronze", "reason": "A mistake"}, None),
], ids=["another one", "the same one"])
async def test_a_customer_hears_it_when_an_admin_changes_their_tier(body, tier, rich, people, as_user, heard, db_session):  # noqa: F811
    """An advertiser heard it, and a customer only when an order took them up."""
    await _ok(as_user(people.admin).post(f"/admin/loyalty-tiers/override/{people.customer.id}", json=body))

    assert await heard(people.customer) == (hears(f"You Are {tier} Now") if tier else {})
    assert await _messages_of(db_session, people.customer) == (["You are Regulars now, so your next orders cost 4% less."] if tier else [])
    assert await _pages_of(db_session, people.customer) == (["/dashboard"] if tier else [])


@pytest.mark.parametrize("order, where", [(CONFIRMED, "Transactions"), (ARRIVED, "Advertiser Payouts")], ids=["paid here", "collected"])
async def test_the_gold_of_a_cancelled_order_opens_the_page_that_gives_it_back(order, where, world, people, told, db_session):
    """The one of an advertiser said Advertiser Payouts and opened Transactions, where that order has no button."""
    w = await world(**order)

    await _do(_override("cancelled"), w)

    message, = await _messages_of(db_session, people.admin)
    assert message == (
        f"100,000g of an order that is cancelled goes back to its customer: {w.number} (Carla) 100,000g. Give it back with its code: in {where} "
        f"on the website, or /admin refund {w.number} in Discord."
    )
    page = collected_orders.HAND_OVERS if where == "Advertiser Payouts" else refund_page(w.number)
    assert await _pages_of(db_session, people.admin) == [page] == [body["url"] for route, body in told if route == "admin-notice"]


TIER_PROGRESS = "/advertiser/tier/history"


async def test_an_advertiser_hears_the_tier_that_an_admin_gives_them(  # noqa: F811
    people, saved, admin_client, heard, told, pages, db_session,
):
    """Nothing said it, but for a pop-up if they had their panel open."""
    body, says = {"new_tier": "silver", "reason": "They sell a lot"}, "You are Steel now, so you earn 17.17% of"
    await db_session.execute(update(TierConfig).where(TierConfig.tier_level == AdvertiserTier.SILVER).values(commission_rate_bp=1717, display_name="Steel"))
    people.advertiser.advertiser_tier = AdvertiserTier.BRONZE
    await db_session.commit()
    page, title = await pages(people.advertiser), f"{' '.join(says.split()[:3]).title()} Now"

    await _ok(admin_client.post(f"/admin/tiers/override/{people.advertiser.id}", json=body))

    assert await heard(people.advertiser) == hears(title)
    assert await _messages_of(db_session, people.advertiser) == [f"{says} the orders that you book from now on."]
    assert await _pages_of(db_session, people.advertiser) == [TIER_PROGRESS] == [body["url"] for body in told.of("notification")]
    assert [notice["title"] for notice in _messages(page, "notification")] == [title] and told.early == []

    # The one that they have already is no news
    await _ok(admin_client.post(f"/admin/tiers/override/{people.advertiser.id}", json=body))
    assert await heard(people.advertiser) == hears(title)


@pytest.mark.parametrize("way", ENDS)
async def test_the_end_of_an_order_does_not_wait_for_discord(way, rich, admin_client, bot_client, told):
    """A milestone, a tier, a reward and the end of the order: four messages that can take ten seconds each."""
    await _ok(ENDS[way](rich.order, admin_client, bot_client))

    assert len(told) >= 4 and told.early == []


async def _fail(db, *_args):
    """After it has read something, as the real one: then the rollback makes the session forget what it has."""
    await db.scalar(select(User.id).limit(1))
    raise RuntimeError("No settings")


@pytest.mark.parametrize("way", ENDS)
async def test_a_notice_that_fails_loses_only_itself(
    way, rich, people, admin_client, bot_client, heard, db_session, monkeypatch,
):
    """The order is saved: the page read an error, and nobody heard of the reward."""
    await db_session.execute(update(Order).where(Order.id == rich.order.id).values(advertiser_id=None, advertiser_commission_rate_bp=None))
    await db_session.commit()

    monkeypatch.setattr(_settlement, "announce_earned", _fail)

    await _ok(ENDS[way](rich.order, admin_client, bot_client))

    assert (await heard(people.customer))["bell"] == ["Order Completed", "You got 10,000g"]
    assert await heard(rich.friend) == hears("You got 10,000g")


async def test_a_team_hears_the_end_although_another_notice_fails(
    team, admin_client, monkeypatch, told, pages, booster_user, pushes,  # noqa: F811
):
    order, *_ = await team()
    page = await pages(booster_user)
    told.clear()

    monkeypatch.setattr(_settlement, "announce_earned", _fail)

    await _ok(admin_client.post(f"/orders/{order.id}/complete"))

    assert told.of("team-update") == [{"order_number": order.order_number, "action": "completed"}]
    assert _messages(page, "team_update")


# ------------------------------------------------------------------------------------ what the answer does not wait for


@pytest.mark.parametrize("what", ["Assign Booster", "ready to complete"])
async def test_the_answer_waits_neither_for_a_phone_nor_for_the_mail_server(what, world, people, monkeypatch):
    """The mail server stopped the whole API, not only this answer."""
    phone, server, emails = asyncio.Event(), threading.Event(), []

    async def send_push_notification(**_push):
        await phone.wait()

    def send_email(*, to_email, **_email):
        emails.append((to_email, server.wait(3)))
        return True

    w = await world(**(CONFIRMED if what == "Assign Booster" else {**PLAYING, "current_step": BoostStep.WRAPPING_UP, "has": "booster"}))
    monkeypatch.setattr(push_service, "send_push_notification", send_push_notification)
    monkeypatch.setattr(email_service, "send_email", send_email)

    try:
        await asyncio.wait_for(_do(_assign if what == "Assign Booster" else _move("web", "waiting_completion"), w), timeout=10)
        assert push_service.on_their_way
    finally:  # or the next test waits for them
        phone.set()
        server.set()
        await _on_their_way()
    assert emails == ([("carla@home.test", True)] if what == "Assign Booster" else [])


async def test_a_mail_server_that_fails_breaks_nothing(world, people, monkeypatch, heard, caplog):
    def send_email(**_email):
        raise ConnectionRefusedError("The mail server is off")

    w = await world(**CONFIRMED)
    monkeypatch.setattr(email_service, "send_email", send_email)

    await _do(_assign, w)

    assert await heard(people.customer) == hears("Booster Assigned")
    assert "The mail server is off" in caplog.text


async def test_the_mail_server_has_a_time_limit(monkeypatch):
    asked = []

    class Server:
        def __init__(self, *_address, timeout=None):
            asked.append(timeout)
            raise email_service.smtplib.SMTPServerDisconnected("Not for a test")

    for name in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD"):
        monkeypatch.setattr(email_service, name, "mail.test")
    monkeypatch.setattr(email_service.smtplib, "SMTP", Server)

    assert email_service.send_email("carla@home.test", "Subject", "<p>Text</p>") is False
    assert asked == [email_service.TIMEOUT_SECONDS] and asked[0] <= 30


# ------------------------------------------------------------------------------------- what could not be saved


async def _dispute(w, **changes) -> str:
    opened = await _ok(w.as_user(w.people.customer).post("/operations/disputes", json={
        "order_id": w.id, "category": "timing", "subject": "Late", "description": "It has not finished yet", **changes,
    }))
    return opened["id"]


def _resolve(dispute: str, how: str = "no_action", notes: str = "They talked about it", **more):
    return lambda w: w.admin.post(f"/operations/disputes/{dispute}/resolve", json={
        "resolution_type": how, "resolution_notes": notes, **more,
    })


@pytest.mark.parametrize("what", ["cancel", "reassign", "dispute", "resolve", "complete"])
async def test_what_could_not_be_saved_is_not_told(what, world, rich, people, told, emails, pages, monkeypatch, db_session):  # noqa: F811
    w = await world(**(PENDING if what == "cancel" else PLAYING), **({} if what == "cancel" else {"has": "former"}))
    if what == "resolve":
        resolve = _resolve(await _dispute(w))
    do = {
        "cancel": lambda w: w.as_user(people.customer).post(f"/orders/{w.id}/cancel"), "reassign": _reassign,
        "dispute": lambda w: w.as_user(people.customer).post("/operations/disputes", json={
            "order_id": w.id, "category": "timing", "subject": "Late", "description": "It has not finished yet",
        }),
        "resolve": lambda w: resolve(w),
        "complete": lambda w: rich.admin.post(f"/orders/{rich.id}/complete"),
    }[what]
    opened = [await pages(who) for who in vars(people).values()]
    told.clear()

    async def commit():
        raise RuntimeError("The database is gone")

    monkeypatch.setattr(db_session, "commit", commit)
    with pytest.raises(RuntimeError, match="The database is gone"):
        await do(w)

    assert (told, emails, [page.sent for page in opened]) == ([], [], [[]] * len(opened))


# --------------------------------------------------------------------------------------------------- the disputes


async def test_the_end_of_a_dispute_says_the_gold_that_was_decided(world, told, db_session):
    """A full refund says no amount: the service writes down the whole price, and Discord did not say it."""
    w = await world(**PLAYING, has="booster")

    await _do(_resolve(await _dispute(w), "full_refund"), w)

    end, = told.of("dispute-resolved")
    assert (end["refund_amount"], end["order_number"], end["discord_channel_id"]) == (100_000, w.number, "777")


@pytest.mark.parametrize("how, booster_reads", [
    ("no_action", "Dispute Resolved"), ("partial_refund", "Dispute Resolved"), ("booster_warning", "You Have a Warning"),
])
async def test_both_sides_hear_the_end_of_a_dispute(how, booster_reads, world, told, people, heard, emails, db_session):
    """One message for the bot, with the two of them: it writes to the booster only if there is a penalty."""
    w = await world(**PLAYING, has="booster")
    dispute = await _dispute(w)
    assert [await heard(who) for who in vars(people).values()] == [{}] * 5  # opening it only opens its channel
    told.clear()

    await _do(_resolve(dispute, how, "They talked about it.", **({"refund_amount": 5_000} if how == "partial_refund" else {})), w)

    assert await heard(people.customer) == {"bell": [f"Dispute Resolved: {DISPUTE_ENDS[how]}"]}
    assert await heard(people.booster) == {"bell": [booster_reads]}
    for who in (people.customer, people.booster):  # it opens the dispute, and not the order
        assert await _pages_of(db_session, who) == [f"/disputes?dispute={dispute}"]
    assert told[0][1]["dispute_id"] == dispute
    assert [(body["customer_discord_id"], body["booster_discord_id"]) for body in told.of("dispute-resolved")] == [
        (people.customer.discord_id, people.booster.discord_id),
    ]
    said, = await _messages_of(db_session, people.booster)
    if booster_reads == "Dispute Resolved":
        assert said == f"The dispute about order {w.number} is resolved: {DISPUTE_ENDS[how]}."
    else:  # with why, and what they can do. The full stop of what an admin wrote is not said twice
        assert said == f"It comes from the dispute about order {w.number}: “They talked about it”. If you do not agree, tell us with /ticket in Discord."
    # Whoever pays hears that there is gold to give, once and in one place of Discord
    gives = how == "partial_refund"
    assert channel(told) == ([("Gold to Give Back", "channel", True)] if gives else []) and len(told) == 1 + gives
    assert await heard(people.admin) == (hears("Gold to Give Back", discord=False) if gives else {})
    assert (await heard(people.advertiser), emails) == ({}, [])


async def test_the_channel_of_a_dispute_is_saved(world, told, db_session):
    from app.models.operations import Dispute

    w = await world(**PLAYING, has="booster")

    opened = await _dispute(w)

    assert await db_session.scalar(select(Dispute.discord_channel_id).where(Dispute.id == uuid.UUID(opened))) == "777"


# --------------------------------------------------------------------------------------- the payouts of a booster

NOT_THEIRS = "No payout has this code. If an admin sent you a newer one, use that one"
NOT_SENT = "The gold of this payout has not been sent yet. You will get a message when it is on its way"


@pytest.fixture
async def payout(people, as_user, bot_client, db_session, test_service, told):  # noqa: F811
    """A payout that an admin has prepared, for an order of one booster and one of a team."""
    ids = people.customer.id, people.booster.id, test_service.id
    solo, first = await _create_completed_order_with_booster(db_session, *ids)
    team, second = await _create_completed_order_with_booster(db_session, *ids)
    team.required_boosters = 3
    await db_session.commit()
    admin = as_user(people.admin)
    prepared = await _ok(admin.post("/booster-payments/initiate", json={
        "booster_id": str(people.booster.id), "amount": first.payout_amount + second.payout_amount,
        "order_ids": [str(solo.id), str(team.id)],
    }))

    async def confirm(code: str | None = None, who: User = people.booster) -> dict:
        return await _ok(bot_client.post("/booster-payments/bot/confirm", params={
            "discord_id": who.discord_id, "payment_code": code or prepared["payment_code"],
        }))

    async def flag(reason: str, who: User = people.booster):
        return await bot_client.post("/booster-payments/bot/flag", json={
            "discord_id": who.discord_id, "payment_code": prepared["payment_code"], "reason": reason,
        })

    async def late() -> None:
        await db_session.execute(update(BoosterPayment).values(expires_at=_now() - timedelta(minutes=1)))
        await db_session.commit()

    return SimpleNamespace(
        id=prepared["id"], code=prepared["payment_code"], amount=prepared["amount"], numbers=[solo.order_number, team.order_number],
        team=team.order_number, admin=admin, confirm=confirm, flag=flag, late=late, path=f"/booster-payments/{prepared['id']}",
    )


async def test_the_booster_hears_of_a_payout_when_the_gold_was_sent(payout, told, people, heard, pages):  # noqa: F811
    page = await pages(people.booster)
    assert told == []  # an admin is preparing it, and it can still be cancelled

    await _ok(payout.admin.post(f"{payout.path}/mark-sent"))

    sent, = told.of("payment-initiated")
    assert (sent["booster_discord_id"], sent["payment_code"], sent["amount"], sent["payment_id"]) == (
        people.booster.discord_id, payout.code, payout.amount, payout.id,
    )
    assert (sorted(sent["order_numbers"]), sent["team_orders"]) == (sorted(payout.numbers), [payout.team])
    assert "admin_name" not in sent
    assert [message["type"] for message in page.sent] == ["notification", "payout_update"]


SENT_TO = {
    None: "", "the main one": " to Zugbank-Argent Dawn", "the one for payouts": " to Vaultalt-Draenor", "one that the game cannot have": "",
    "one in another region": "",
}
WHERE_IT_IS = {  # the code
    "booster": "It is in your private messages in Discord, and in the ticket of the order if it is still open.",
    "advertiser": "It is in your private messages in Discord.",
}


@pytest.mark.parametrize("character", SENT_TO, ids=str)
@pytest.mark.parametrize("kind", ["booster", "advertiser"])
async def test_who_gets_a_payout_hears_that_its_gold_was_sent(  # noqa: F811
    kind, character, payout, people, as_user, heard, told, pushes, emails, earned, db_session,
):
    """The two in the same way, once: how much, to which character and where they confirm it. The code says that the gold arrived, so it is only
    in Discord, for them alone."""
    who, page, name = (people.booster, "/booster/earnings", "Earnings") if kind == "booster" else (people.advertiser, "/advertiser/earnings", "Payouts")
    opened = {"id": payout.id, "payment_code": payout.code, "amount": payout.amount} if kind == "booster" else await _ok(payout.admin.post(
        "/advertiser-payments/initiate", json={"advertiser_id": str(who.id), "amount": 15_000, "order_ids": earned[:1]}))
    if character:
        db_session.add(BoosterCharacter(
            discord_id=who.discord_id, character_name="Zug 1" if character == "one that the game cannot have" else "Zugbank", character_realm="Argent Dawn",
            region="us" if character == "one in another region" else "eu", faction="horde", **({"payment_character_name": "Vaultalt", "payment_character_realm": "Draenor"} if character == "the one for payouts" else {}),
        ))
        await db_session.commit()
    before = (await heard(who)).get("bell", [])
    told.clear()

    sent = await payout.admin.post(f"/{kind}-payments/{opened['id']}/mark-sent")

    assert sent.status_code == 200, sent.text
    route = "payment-initiated" if kind == "booster" else "advertiser-payout-sent"
    assert await heard(who) == {"bell": [*before, "Payout Sent"], "discord": ["Payout Sent"]}
    note = (await db_session.scalars(select(Notification).where(Notification.user_id == who.id, Notification.title == "Payout Sent"))).one()
    assert (note.message, note.url) == (
        f"Your payout of {opened['amount']:,}g was sent{SENT_TO[character]}. Once you have the gold, confirm it in {name} with the code. "
        f"{WHERE_IT_IS[kind]}", page)
    in_discord, = told.of(route)
    orders = payout.numbers if kind == "booster" else [
        await db_session.scalar(select(Order.order_number).where(Order.id == uuid.UUID(earned[0])))]
    assert in_discord == {
        "title": "Payout Sent", "says": "The gold of your payout has been sent.", "amount": opened["amount"], "payment_code": opened["payment_code"],
        "character": SENT_TO[character].removeprefix(" to ") or None, "order_numbers": sorted(orders), **(
            {"booster_discord_id": who.discord_id, "payment_id": payout.id, "team_orders": [payout.team]} if kind == "booster"
            else {"discord_id": who.discord_id}),
    }
    everywhere = await db_session.scalars(select(Notification.message))
    others = [body for _, body in told if body is not in_discord]
    assert opened["payment_code"] not in json.dumps([*everywhere, others, pushes, emails], default=str)
    assert people.admin.discord_username not in note.message
    # Pressed again it says why not, and nobody hears it twice
    assert (await payout.admin.post(f"/{kind}-payments/{opened['id']}/mark-sent")).status_code == 400
    assert (await heard(who))["bell"].count("Payout Sent") == len(told.of(route)) == 1


async def test_a_payout_that_is_cancelled_was_never_told(payout, told):
    await _ok(payout.admin.post(f"{payout.path}/cancel"))

    assert told == []


async def test_several_payouts_at_once_are_told_when_each_one_is_sent(payout, told, people, db_session, test_service):
    order, place = await _create_completed_order_with_booster(
        db_session, people.customer.id, people.former.id, test_service.id,
    )
    await db_session.commit()

    batch = await _ok(payout.admin.post("/booster-payments/initiate-bulk", json={"items": [
        {"booster_id": str(people.former.id), "amount": place.payout_amount, "order_ids": [str(order.id)]},
    ]}))
    assert told == []
    await _ok(payout.admin.post(f"/booster-payments/{batch['results'][0]['payment_id']}/mark-sent"))

    assert [body["booster_discord_id"] for body in told.of("payment-initiated")] == [people.former.discord_id]


async def test_a_new_code_is_sent_again(payout, told, people, heard, db_session):  # noqa: F811
    await _ok(payout.admin.post(f"{payout.path}/mark-sent"))
    await payout.late()

    renewed = await _ok(payout.admin.post(f"{payout.path}/renew-code"))

    assert [body["payment_code"] for body in told.of("payment-initiated")] == [payout.code, renewed["payment_code"]]
    # The same as an advertiser hears then. The gold was sent once
    assert await heard(people.booster) == {where: ["Payout Sent", "New Payout Code"] for where in ("bell", "discord")}
    new_one = "Its code had run out, so it has a new one, and no other works. A mail can take an hour to arrive."
    assert (await _messages_of(db_session, people.booster))[-1] == (
        f"Your payout of {payout.amount:,}g was sent. {new_one} Once you have the gold, confirm it in Earnings with the code. {WHERE_IT_IS['booster']}")
    assert told.of("payment-initiated")[-1]["says"] == f"The gold of your payout has been sent. {new_one}"
    # The button of the first message is still there.
    assert await payout.confirm() == {"success": False, "error": NOT_THEIRS}
    assert (await payout.confirm(renewed["payment_code"]))["success"]


@pytest.mark.parametrize("changed", [False, True], ids=["the same character", "another one since then"])
@pytest.mark.parametrize("kind", ["booster", "advertiser"])
async def test_a_new_code_says_the_character_that_has_the_gold(kind, changed, payout, people, as_user, told, earned, db_session):  # noqa: F811
    """The gold is not in the character that they chose for their payouts after it was sent."""
    who = people.booster if kind == "booster" else people.advertiser
    path = payout.path if kind == "booster" else f"/advertiser-payments/{(await _ok(payout.admin.post(
        '/advertiser-payments/initiate', json={'advertiser_id': str(who.id), 'amount': 15_000, 'order_ids': earned[:1]})))['id']}"
    db_session.add(BoosterCharacter(
        discord_id=who.discord_id, character_name="Zugbank", character_realm="Argent Dawn", region="eu", faction="horde"))
    await db_session.commit()
    await _ok(payout.admin.post(f"{path}/mark-sent"))
    if changed:
        await set_payment_alt(db_session, who.discord_id, "Vaultalt", "Draenor")
    await db_session.execute(update(BoosterPayment if kind == "booster" else AdvertiserPayment).values(expires_at=_now() - timedelta(minutes=1)))
    await db_session.commit()

    await _ok(payout.admin.post(f"{path}/renew-code"))

    first, second = told.of("payment-initiated" if kind == "booster" else "advertiser-payout-sent")
    assert (first["character"], second["character"]) == ("Zugbank-Argent Dawn", None if changed else "Zugbank-Argent Dawn")
    says = (await _messages_of(db_session, who))[-1]
    assert says.startswith(f"Your payout of {second['amount']:,}g was sent{'' if changed else ' to Zugbank-Argent Dawn'}. Its code had run out")


@pytest.mark.parametrize("kind", ["booster", "advertiser"])
async def test_the_code_of_a_payout_goes_out_also_if_nothing_more_can_be_read(kind, payout, people, told, earned, db_session, monkeypatch):  # noqa: F811
    """The gold is marked as sent already: the admin reads that it is, and whoever gets it has their code. Which orders are of a team is not known
    then, so no ticket says it."""
    who = people.booster if kind == "booster" else people.advertiser
    opened = {"id": payout.id, "payment_code": payout.code} if kind == "booster" else await _ok(payout.admin.post(
        "/advertiser-payments/initiate", json={"advertiser_id": str(who.id), "amount": 15_000, "order_ids": earned[:1]}))
    told.clear()

    def gone(*_, **__):
        raise OSError("The database is gone")

    with monkeypatch.context() as broken:
        router = booster_payments if kind == "booster" else advertiser_payments
        tells = router.tell_sent

        async def after_it_was_saved(*asked, **more):
            for asks in ("get", "scalar", "scalars", "execute", "begin_nested", "commit"):
                broken.setattr(db_session, asks, gone)
            await tells(*asked, **more)
        broken.setattr(router, "tell_sent", after_it_was_saved)
        answer = await payout.admin.post(f"/{kind}-payments/{opened['id']}/mark-sent")

    assert (answer.status_code, answer.json()["message"]) == (200, "Payout marked as sent")
    sent, = told.of("payment-initiated" if kind == "booster" else "advertiser-payout-sent")
    assert (sent["payment_code"], sent["character"], sent["order_numbers"], sent.get("team_orders", [])) == (opened["payment_code"], None, [], [])


async def test_discord_says_why_a_payout_cannot_be_confirmed(payout, told, people):
    async def refusal(who: User = people.booster) -> str:
        answer = await payout.confirm(who=who)
        assert answer["success"] is False
        return answer["error"]

    assert await refusal(people.former) == NOT_THEIRS  # whoever it is not for does not learn that it exists
    assert await refusal() == NOT_SENT
    await _ok(payout.admin.post(f"{payout.path}/mark-sent"))
    await payout.late()
    assert await refusal(people.former) == NOT_THEIRS
    assert await refusal() == "The code of this payout has expired. Ask an admin for a new one"


async def test_a_cancelled_payout_says_so(payout):
    await _ok(payout.admin.post(f"{payout.path}/cancel"))

    assert (await payout.confirm())["error"] == "An admin cancelled this payout"


@pytest.mark.parametrize("side", SIDES)
async def test_a_wrong_amount_is_said_from_both_sides(side, payout, as_user, people, told, heard, db_session):  # noqa: F811
    """The admin who sent it hears it, and Booster Payouts shows it next to the payout with the reason."""
    async def flag(reason: str = "Expected 15,000g"):
        if side == "web":
            return await as_user(people.booster).post(f"{payout.path}/flag-amount", json={"reason": reason})
        return await payout.flag(reason)

    early = await flag()
    assert _refusal(early) == (400, NOT_SENT)
    await _ok(payout.admin.post(f"{payout.path}/mark-sent"))
    told.clear()

    await _ok(flag())

    assert await heard(people.admin) == {"discord": ["payment-flagged"]}
    alert, = told.of("payment-flagged")
    assert (alert["reason"], alert["amount"], alert["booster_name"]) == ("Expected 15,000g", payout.amount, "Bruno")
    assert _refusal(await flag("Again")) == (400, "You have already said that this amount is wrong. An admin is looking at it")
    active, = (await _ok(payout.admin.get("/booster-payments/queue")))["active_payments"]
    listed, = (await _ok(payout.admin.get("/booster-payments")))["payments"]
    assert active["wrong_amount"] == listed["wrong_amount"] == "Expected 15,000g"
    logged = (await db_session.scalars(select(AuditLog).where(AuditLog.action == "payout_amount_flagged"))).all()
    assert [(entry.user_id, entry.details["reason"]) for entry in logged] == [(people.booster.id, "Expected 15,000g")]


@pytest.mark.parametrize("side", SIDES)
async def test_a_confirmed_payout_is_told_to_the_admin_who_sent_it(side, payout, as_user, people, told, heard):  # noqa: F811
    await _ok(payout.admin.post(f"{payout.path}/mark-sent"))
    told.clear()

    if side == "web":
        await _ok(as_user(people.booster).post("/booster-payments/confirm", json={"payment_code": payout.code}))
    else:
        assert (await payout.confirm())["success"]

    assert await heard(people.admin) == {"discord": ["payout-confirmed-admin"]}
    # In Discord they have just pressed its button, and the bot answers them.
    assert [body["booster_discord_id"] for body in told.of("payment-confirmed")] == (
        [people.booster.discord_id] if side == "web" else []
    )


async def test_only_who_is_paid_says_that_the_amount_is_wrong(payout, people):
    await _ok(payout.admin.post(f"{payout.path}/mark-sent"))

    refused = await payout.flag("Mine is wrong", who=people.former)

    assert _refusal(refused) == (400, NOT_THEIRS)
    active, = (await _ok(payout.admin.get("/booster-payments/queue")))["active_payments"]
    assert active["wrong_amount"] is None


# ---------------------------------------------------------------------------------- the payouts of an advertiser


@pytest.fixture
async def earned(people, test_service, db_session) -> list[str]:
    """What their advertiser is paid for: three orders of 15,000g each."""
    orders = [_new_order(people.customer.id, test_service.id, ends_in_seconds=None) for _ in range(3)]
    for order in orders:
        order.status, order.total_gold, order.gold_paid = OrderStatus.COMPLETED, 100_000, 100_000
        order.advertiser_id, order.advertiser_commission_rate_bp = people.advertiser.id, 1500
    db_session.add_all(orders)
    await db_session.commit()
    return [str(order.id) for order in orders]


@pytest.mark.parametrize("bulk", [False, True], ids=["one", "several"])
async def test_an_advertiser_hears_when_their_payout_starts_and_when_it_is_confirmed(
    bulk, people, as_user, heard, told, db_session, earned,  # noqa: F811
):
    item = {"advertiser_id": str(people.advertiser.id), "amount": 12_000}
    if bulk:
        await _ok(as_user(people.admin).post("/advertiser-payments/initiate-bulk", json={"items": [item]}))
    else:
        await _ok(as_user(people.admin).post("/advertiser-payments/initiate", json=item))
    payment = await db_session.scalar(select(AdvertiserPayment).where(AdvertiserPayment.advertiser_id == people.advertiser.id))
    assert await heard(people.advertiser) == hears("Payout Started")
    assert await _messages_of(db_session, people.advertiser) == [
        "An admin has started a payout of 12,000g for you. You are told when its gold is sent, with the code to confirm it.",
    ]
    assert payment.payment_code not in json.dumps(told)  # it says that the gold arrived, and nobody has sent any

    await _ok(as_user(people.admin).post(f"/advertiser-payments/{payment.id}/mark-sent"))
    await _ok(as_user(people.advertiser).post("/advertiser-payments/confirm", json={"payment_code": payment.payment_code}))

    # The page that they confirmed it in says it already: the receipt is only for Discord.
    assert await heard(people.advertiser) == {
        "bell": ["Payout Started", "Payout Sent"], "discord": ["Payout Started", "Payout Sent", "Payout Confirmed"]}
    assert payment.payment_code not in json.dumps(told.of("notification"))
    assert people.admin.discord_username not in json.dumps(told)


async def test_an_advertiser_with_a_good_code_is_sent_to_their_page(people, as_user, bot_client, earned, db_session):  # noqa: F811
    """/confirm-payout is of the boosters. They read that no payout had their code. Nobody else reads whose it is."""
    await _ok(as_user(people.admin).post("/advertiser-payments/initiate", json={"advertiser_id": str(people.advertiser.id), "amount": 12_000}))
    payment = await db_session.scalar(select(AdvertiserPayment).where(AdvertiserPayment.advertiser_id == people.advertiser.id))

    said = {who.discord_username: await _ok(bot_client.post("/booster-payments/bot/confirm", params={
        "discord_id": who.discord_id, "payment_code": f" {payment.payment_code.lower()} ",
    })) for who in (people.advertiser, people.booster, people.customer)}

    assert said.pop(people.advertiser.discord_username) == {
        "success": False, "error": "An advertiser confirms theirs in Payouts, on the website", "url": "/advertiser/earnings",
    }
    assert all(one == {"success": False, "error": booster_payments.NO_PAYOUT} for one in said.values()) and len(said) == 2
    await db_session.refresh(payment)
    assert payment.status == AdvertiserPaymentStatus.PENDING


async def test_an_advertiser_hears_that_a_payout_was_cancelled(people, as_user, heard, told, db_session, earned):  # noqa: F811
    boss = as_user(people.admin)
    started = await _ok(boss.post("/advertiser-payments/initiate", json={"advertiser_id": str(people.advertiser.id), "amount": 12_000}))

    for _ in range(2):  # and pressing it twice says nothing new
        await _ok(boss.post(f"/advertiser-payments/{started['id']}/cancel"))

    assert await heard(people.advertiser) == {where: ["Payout Started", "Payout Cancelled"] for where in ("bell", "discord")}
    assert (await _messages_of(db_session, people.advertiser))[1] == (
        "The payout of 12,000g that an admin had started for you was cancelled. Its code does not work any more."
    )
    assert started["payment_code"] not in json.dumps(told) and people.admin.discord_username not in json.dumps(told)


async def test_a_payout_that_ran_out_is_not_cancelled_for_the_advertiser(people, as_user, heard, db_session, earned):  # noqa: F811
    boss = as_user(people.admin)
    started = await _ok(boss.post("/advertiser-payments/initiate", json={"advertiser_id": str(people.advertiser.id), "amount": 12_000}))
    await db_session.execute(update(AdvertiserPayment).where(AdvertiserPayment.id == uuid.UUID(started["id"])).values(
        status=AdvertiserPaymentStatus.EXPIRED.value,
    ))
    await db_session.commit()
    db_session.expire_all()

    await _ok(boss.post(f"/advertiser-payments/{started['id']}/cancel"))

    assert await heard(people.advertiser) == hears("Payout Started")


async def test_an_advertiser_hears_that_a_payout_was_replaced_once(people, as_user, heard, told, db_session, earned):  # noqa: F811
    boss = as_user(people.admin)

    def item(amount, *orders):
        return {"advertiser_id": str(people.advertiser.id), "amount": amount, "order_ids": orders}
    for amount, order in zip((12_000, 5_000, 4_000), earned):
        await _ok(boss.post("/advertiser-payments/initiate", json=item(amount, order)))
    told.clear()

    await _ok(boss.post("/advertiser-payments/initiate-bulk", json={"items": [item(17_000, *earned[:2])]}))

    assert [body["title"] for body in told.of("notification")] == ["Payout Replaced"]
    assert (await _messages_of(db_session, people.advertiser))[3:] == [
        "An admin has started a payout of 17,000g for you, in place of the ones of 12,000g and 5,000g. "
        "You are told when its gold is sent, with the code to confirm it.",
    ]
    assert (await heard(people.advertiser))["bell"] == ["Payout Started"] * 3 + ["Payout Replaced"]


@pytest.fixture
async def goldie(person) -> User:  # noqa: F811
    """Another admin of the payments."""
    return await person(
        "Goldie", "admin", role=UserRole.ADMIN, admin_permissions=["MANAGE_PAYMENTS"], discord_id=f"9{uuid.uuid4().int % 10**17:017d}")


@pytest.mark.parametrize("ran_out", [False, True], ids=["open", "it ran out"])
@pytest.mark.parametrize("bulk", [False, True], ids=["one", "several"])
async def test_who_opened_a_payout_hears_that_another_admin_took_its_place(
    bulk, ran_out, people, goldie, as_user, heard, told, db_session, earned, pushes,  # noqa: F811
):
    """They can have it in a list of the addon, and the advertiser would get that gold twice. The one that ran out was no longer theirs to
    send, and of their own the one who starts it knows already."""
    def item(amount, *orders):
        return {"advertiser_id": str(people.advertiser.id), "amount": amount, "order_ids": orders}
    await _ok(as_user(goldie).post("/advertiser-payments/initiate", json=item(12_000, earned[0])))
    if ran_out:
        (await db_session.scalar(select(AdvertiserPayment))).expires_at = _now() - timedelta(minutes=1)
        await db_session.commit()
    await _ok(as_user(people.admin).post("/advertiser-payments/initiate", json=item(5_000, earned[1])))
    assert await heard(goldie) == {}

    new = item(17_000, *earned[:2])
    path, body = ("initiate-bulk", {"items": [new]}) if bulk else ("initiate", new)
    await _ok(as_user(people.admin).post(f"/advertiser-payments/{path}", json=body))

    assert await heard(goldie) == ({} if ran_out else hears(DO_NOT_SEND))
    assert await heard(people.admin) == {}
    if not ran_out:
        text = (
            "The payout of 12,000g to Ada that you opened is cancelled: another admin has started one of 17,000g in its place. If you copied a "
            "list for the addon with it, do not send that list: copy another one.")
        assert await _messages_of(db_session, goldie) == [text]
        assert [one[1:] for one in pushes if one[0] == goldie.id] == [(DO_NOT_SEND, text, "/admin/payments/advertiser")]


async def test_each_payout_that_is_not_to_be_sent_stays_on_the_phone(people, goldie, as_user, told, earned, monkeypatch):  # noqa: F811
    """One start can take the place of several, and a phone shows only the last notice of the ones that share a tag."""
    tags = []

    async def send_push_notification(*, user_id, tag, **_):
        if user_id == goldie.id:
            tags.append(tag)
    monkeypatch.setattr(push_service, "send_push_notification", send_push_notification)

    def item(amount, *orders):
        return {"advertiser_id": str(people.advertiser.id), "amount": amount, "order_ids": orders}
    for amount, order in zip((12_000, 5_000), earned):
        await _ok(as_user(goldie).post("/advertiser-payments/initiate", json=item(amount, order)))

    await _ok(as_user(people.admin).post("/advertiser-payments/initiate-bulk", json={"items": [item(17_000, *earned[:2])]}))
    await _pushed()

    assert len(tags) == len(set(tags)) == 2


@pytest.mark.parametrize("bulk", [False, True], ids=["one", "several"])
async def test_a_payout_that_started_is_answered_also_if_nobody_can_be_told(
    bulk, people, goldie, as_user, told, db_session, earned, monkeypatch,  # noqa: F811
):
    """The database goes away after it was saved: whoever started it still reads its code, and Discord says what it can."""
    def item(amount, *orders):
        return {"advertiser_id": str(people.advertiser.id), "amount": amount, "order_ids": orders}
    await _ok(as_user(goldie).post("/advertiser-payments/initiate", json=item(12_000, earned[0])))
    boss = as_user(people.admin)
    told.clear()

    def gone(*_, **__):
        raise OSError("The database is gone")

    async def goes(*_):
        for asks in ("get", "scalar", "scalars", "execute", "begin_nested"):
            broken.setattr(db_session, asks, gone)
        gone()

    new = item(17_000, *earned[:2])
    with monkeypatch.context() as broken:
        broken.setattr(notification_service, "create_notification", goes)
        path, body = ("initiate-bulk", {"items": [new]}) if bulk else ("initiate", new)
        answer = await _ok(boss.post(f"/advertiser-payments/{path}", json=body))

    code = await db_session.scalar(select(AdvertiserPayment.payment_code).where(AdvertiserPayment.amount == 17_000))
    assert (answer["results"][0] if bulk else answer)["payment_code"] == code
    assert [(note["title"], note["discord_id"]) for note in told.of("notification")] == [
        ("Payout Replaced", people.advertiser.discord_id), (DO_NOT_SEND, goldie.discord_id)]


# ----------------------------------------------------- a payout whose code ran out while its gold was on its way


@pytest.fixture
def late(people, goldie, as_user, db_session, told):  # noqa: F811
    """The code of a payout ran out, and its gold was on its way. `opens` is what pays its orders. Then the code of the addon says that
    it was sent. Another admin can have opened it again meanwhile."""
    async def paste(kind: str, opens: dict, again: bool) -> SimpleNamespace:
        model = BoosterPayment if kind == "booster" else AdvertiserPayment
        payout = await db_session.scalar(select(model.id)) or (
            await _ok(as_user(people.admin).post(f"/{kind}-payments/initiate", json=opens)))["id"]
        await db_session.execute(update(model).values(expires_at=_now() - timedelta(minutes=1)))
        await db_session.commit()
        if again:
            await _ok(as_user(goldie).post(f"/{kind}-payments/initiate", json=opens))
        told.clear()
        code = coded(SENT, {"list": "0123456789ab", "character": "Bossbank-Draenor", "sent": [
            {"id": f"{kind[0]}:{uuid.UUID(str(payout)).hex}", "gold": opens["amount"], "at": NOW}]})
        said, = (await _ok(as_user(people.admin).post("/addon/sent", json={"code": code})))["rows"]
        assert said["outcome"] == "done", said
        assert told.early == []
        return SimpleNamespace(boss=goldie, payout=await db_session.get(model, payout, populate_existing=True))
    return paste


DO_NOT_SEND = "Do Not Send This Payout"


@pytest.mark.parametrize("again", [False, True], ids=["nobody opened another", "another admin did"])
async def test_an_advertiser_hears_that_their_payout_has_another_code(again, late, people, heard, told, db_session, earned, pushes):  # noqa: F811
    """The one of before does not work any more, and neither does the one of what was opened again."""
    opens = {"advertiser_id": str(people.advertiser.id), "amount": 12_000, "order_ids": earned[:1]}

    done = await late("advertiser", opens, again)

    assert (await heard(people.advertiser))["bell"] == ["Payout Started"] * (2 if again else 1) + ["New Payout Code"]
    in_place = ", in place of the one of 12,000g" if again else ""
    new_one = "Its code had run out, so it has a new one, and no other works. A mail can take an hour to arrive."
    text = (await _messages_of(db_session, people.advertiser))[-1]
    assert text == (
        f"Your payout of 12,000g was sent{in_place}. {new_one} Once you have the gold, confirm it in Payouts with the code. {WHERE_IT_IS['advertiser']}")
    in_discord, = [(route, body) for route, body in told if body.get("discord_id") == people.advertiser.discord_id]
    assert in_discord == ("advertiser-payout-sent", {**in_discord[1], "title": "New Payout Code", "payment_code": done.payout.payment_code,
                                                     "says": f"The gold of your payout has been sent{in_place}. {new_one}"})
    assert people.admin.discord_username not in text and done.payout.payment_code not in text
    assert await heard(done.boss) == (hears(DO_NOT_SEND) if again else {})
    assert await heard(people.admin) == {}  # who pasted it reads it there


@pytest.mark.parametrize("kind", ["booster", "advertiser"])
async def test_who_opened_a_payout_again_hears_not_to_send_it(kind, late, people, payout, heard, told, db_session, earned, pages, pushes):  # noqa: F811
    """Only they can have it in a list of the addon, and its gold went out already."""
    opens = {"advertiser_id": str(people.advertiser.id), "amount": 12_000, "order_ids": earned[:1]} if kind == "advertiser" else {
        "booster_id": str(people.booster.id), "amount": payout.amount,
        "order_ids": json.loads((await db_session.get(BoosterPayment, uuid.UUID(payout.id))).order_ids)}
    name = "Ada" if kind == "advertiser" else "Bruno"

    done = await late(kind, opens, True)

    assert await heard(done.boss) == hears(DO_NOT_SEND)
    text = (
        f"The payout of {opens['amount']:,}g to {name} that you opened is cancelled: its gold went out already, with another one. If you copied a "
        "list for the addon with it, do not send that list: copy another one.")
    assert await _messages_of(db_session, done.boss) == [text]
    assert [(title, body, link) for who, title, body, link in pushes if who == done.boss.id] == [(DO_NOT_SEND, text, f"/admin/payments/{kind}")]
    if kind == "booster":
        assert [body["payment_code"] for body in told.of("payment-initiated")] == [done.payout.payment_code]


@pytest.mark.parametrize("kind", ["booster", "advertiser"])
async def test_the_page_of_who_opened_it_again_is_read_again(kind, late, goldie, people, payout, db_session, earned, pages):  # noqa: F811
    opens = {"advertiser_id": str(people.advertiser.id), "amount": 12_000, "order_ids": earned[:1]} if kind == "advertiser" else {
        "booster_id": str(people.booster.id), "amount": payout.amount,
        "order_ids": json.loads((await db_session.get(BoosterPayment, uuid.UUID(payout.id))).order_ids)}
    page = await pages(goldie)

    await late(kind, opens, True)

    # Once when they opened the one of a booster, which other pages show too, and once now
    assert [message["type"] for message in page.sent] == ["payout_update"] * (kind == "booster") + ["notification", "payout_update"]


@asynccontextmanager
async def _sent_payout(session_factory, advertiser: User, admin: User, order: Order | None = None):
    """A payout that waits for its advertiser, saved for every session with its order. Yields its id and its code."""
    code = f"T{uuid.uuid4().hex[:8].upper()}"
    async with session_factory() as session:
        payment = AdvertiserPayment(
            advertiser_id=advertiser.id, admin_id=admin.id, amount=12_000, payment_code=code, sent_at=_now(),
            status=AdvertiserPaymentStatus.AWAITING_CONFIRMATION.value, expires_at=_now() + timedelta(hours=1),
            order_ids=json.dumps([str(order.id)]) if order else None,
        )
        session.add_all([payment, *([order] if order else ())])
        await session.commit()
        payment_id = payment.id
    try:
        yield payment_id, code
    finally:
        async with session_factory() as session:
            await session.execute(delete(AdvertiserPayment).where(AdvertiserPayment.advertiser_id == advertiser.id))
            await session.execute(delete(Order).where(Order.id == (order.id if order else None)))
            await session.commit()


async def test_a_payout_that_is_confirmed_at_that_moment_is_not_replaced(
    session_factory, advertiser_user, admin_user, customer_user, test_service,
):
    """The advertiser would hear that it was replaced after they confirmed it, and the same order would be paid again."""
    order = _new_order(customer_user.id, test_service.id, ends_in_seconds=None)
    order.status, order.advertiser_id = OrderStatus.COMPLETED, advertiser_user.id
    async with _sent_payout(session_factory, advertiser_user, admin_user, order) as (payment_id, code):
        async with session_factory() as advertiser, session_factory() as boss:
            await advertiser.scalar(select(AdvertiserPayment).where(AdvertiserPayment.id == payment_id).with_for_update())
            starting = asyncio.create_task(advertiser_payments.initiate_bulk_payments(
                advertiser_payments.BulkInitiateRequest(items=[advertiser_payments.InitiatePaymentRequest(
                    advertiser_id=advertiser_user.id, amount=17_000, order_ids=[order.id],
                )]), BackgroundTasks(), admin_user, boss, None,
            ))
            await asyncio.wait({starting}, timeout=1)
            await advertiser_payments.confirm_payment(
                advertiser_payments.ConfirmPaymentRequest(payment_code=code), BackgroundTasks(), advertiser_user, advertiser, None,
            )
            result, = (await asyncio.wait_for(starting, timeout=10)).results
            assert (result.success, result.error) == (False, f"{order.order_number} is already paid to this advertiser")
            said = await boss.scalars(select(Notification).where(Notification.user_id == advertiser_user.id))
            assert said.all() == []
        async with session_factory() as session:
            assert (await session.get(AdvertiserPayment, payment_id)).status == AdvertiserPaymentStatus.CONFIRMED.value


async def test_a_payout_confirmed_twice_at_once_is_confirmed_and_told_once(session_factory, customer_user, admin_user):
    """In two tabs: both were taken, and now each one has its message."""
    first, second = BackgroundTasks(), BackgroundTasks()

    def confirm(session, tasks):
        return advertiser_payments.confirm_payment(
            advertiser_payments.ConfirmPaymentRequest(payment_code=code), tasks, customer_user, session, None,
        )

    async with _sent_payout(session_factory, customer_user, admin_user) as (payment_id, code):
        async with session_factory() as one, session_factory() as other:
            held = await one.scalar(select(AdvertiserPayment).where(AdvertiserPayment.id == payment_id).with_for_update())
            waiting = asyncio.create_task(confirm(other, second))
            done, _ = await asyncio.wait({waiting}, timeout=1)
            assert not done
            assert held.status == AdvertiserPaymentStatus.AWAITING_CONFIRMATION.value
            await confirm(one, first)

            with pytest.raises(HTTPException) as refused:
                await asyncio.wait_for(waiting, timeout=10)
            assert refused.value.detail == "Payout already confirmed"
            await other.rollback()
        assert (len(first.tasks), len(second.tasks)) == (1, 0)


# ----------------------------------------------------------------------------------------- what Discord cannot do


async def _book(as_user, who: User, customer_id: str, service):  # noqa: F811
    return await as_user(who).post("/advertiser/orders", json={
        "customer_discord_id": customer_id, "service_id": str(service.id), "character_name": "Thrall",
        "character_realm": "Draenor", "faction": "horde", "region": "eu", "total_gold": 50_000,
    })


async def _buy(as_user, who: User, service):  # noqa: F811
    return await as_user(who).post("/orders/", json={
        "service_id": str(service.id), "character_name": "Thrall", "character_realm": "Draenor", "faction": "horde",
        "region": "eu",
    })


@pytest.mark.parametrize("who", ["the customer", "an advertiser"])
async def test_an_order_without_its_payment_ticket_is_told(who, people, as_user, heard, told, test_service, db_session):  # noqa: F811
    """The page says to look for a ticket that nobody opened, and the order would be cancelled for not being paid."""
    told.refuses = {"order-created": 400}

    if who == "the customer":
        booked = await _buy(as_user, people.customer, test_service)
    else:
        booked = await _book(as_user, people.advertiser, people.customer.discord_id, test_service)
    number = (await _ok(_answered(booked)))["order_number"]

    assert await heard(people.admin) == hears("No Payment Ticket", discord=False)
    assert channel(told) == [("No Payment Ticket", "channel", True)]
    assert await _messages_of(db_session, people.admin) == [_no_ticket(number)]
    assert (await heard(people.advertiser)) == (hears("No Payment Ticket") if who == "an advertiser" else {})
    assert await heard(people.customer) == {}


async def _answered(response):
    return response


def _no_ticket(number: str) -> str:
    return (
        f"Discord did not open the payment ticket of order {number}: talk to Carla, who does not know where to pay. They may "
        "not be in the server, its category may be full (Discord takes 50 channels in each one), or the bot may be off or without "
        "permission."
    )


@pytest.mark.parametrize("opened", [True, False])
async def test_a_slow_bot_can_open_the_ticket_after_the_backend_stops_waiting(
    opened, people, as_user, heard, told, test_service, db_session,  # noqa: F811
):
    """It goes on when nobody waits, and saves the channel at the end. Everybody read that there was no ticket."""
    told.refuses = {"order-created": None}

    async def it_ends():
        if opened:
            await db_session.execute(
                update(Order).where(Order.customer_id == people.customer.id).values(discord_channel_id="777")
            )
            await db_session.commit()

    told.meanwhile = it_ends

    await _ok(_book(as_user, people.advertiser, people.customer.discord_id, test_service))

    told_to_both = {} if opened else hears("No Payment Ticket", discord=False)
    assert await heard(people.admin) == told_to_both
    assert channel(told) == ([] if opened else [("No Payment Ticket", "channel", True)])
    assert await heard(people.advertiser) == ({} if opened else hears("No Payment Ticket"))


@pytest.mark.parametrize("who", ["the customer", "an advertiser"])
async def test_an_order_made_in_discord_without_its_ticket_is_told_too(
    who, people, bot_client, client, heard, told, db_session,
):
    """There the bot opens the ticket by itself, and says when it could not."""
    made = await _ok(bot_client.post("/bot/orders", json={
        "discord_id": people.customer.discord_id, "discord_username": "Carla", "character_name": "Thrall",
        "character_realm": "Draenor", "region": "eu", "faction": "horde", **(
            {"service_name": "[ADVERTISER] A raid", "total_gold": 50_000, "advertiser_discord_id": people.advertiser.discord_id}
            if who == "an advertiser" else {"service_name": "[CUSTOM] A raid", "total_gold": 0}
        ),
    }))
    number, told.answered = made["order_number"], False
    path = f"/bot/orders/{number}/no-ticket"
    assert (await client.post(path)).status_code in (401, 403, 422)  # only the bot knows it
    assert await heard(people.admin) == {}

    await _ok(bot_client.post(path))

    assert await heard(people.admin) == hears("No Payment Ticket", discord=False)
    assert channel(told) == [("No Payment Ticket", "channel", True)]
    assert await _messages_of(db_session, people.admin) == [_no_ticket(number)]
    assert await heard(people.advertiser) == (hears("No Payment Ticket") if who == "an advertiser" else {})
    assert (await heard(people.customer), told.early) == ({}, [])


async def test_only_an_order_that_exists_and_has_no_ticket_is_told(world, people, bot_client, heard):
    w = await world(**PENDING)  # it has its ticket

    await _ok(bot_client.post(f"/bot/orders/{w.number}/no-ticket"))

    assert (await bot_client.post("/bot/orders/WOW-NONE/no-ticket")).status_code == 404
    assert await heard(people.admin) == {}


@pytest.mark.parametrize("has_the_one_of_its_payment", [True, False])
async def test_the_ticket_of_a_booster_that_does_not_open_is_told_to_the_admins(
    has_the_one_of_its_payment, world, people, bot_client, heard, db_session, told,  # noqa: F811
):
    """Its category is full, or the bot has no permission: the order goes on, and nobody knew that they had nowhere to talk."""
    w = await world(**{**PLAYING, "has": "booster", "discord_channel_id": "4242" if has_the_one_of_its_payment else None})

    await _ok(bot_client.post(f"/bot/orders/{w.number}/no-ticket"))

    assert await heard(people.admin) == hears("No Order Ticket", discord=False)
    assert (channel(told), told.early) == ([("No Order Ticket", "channel", True)], [])
    assert await heard(people.advertiser) == await heard(people.customer) == await heard(people.booster) == {}
    message, = await _messages_of(db_session, people.admin)
    assert message == (
        f"Discord did not let the bot open the ticket of order {w.number}: Carla and Bruno have nowhere to talk. Its category may be "
        "full (Discord takes 50 channels in each one) or deleted, or the bot may be without permission. When that is solved it opens by "
        "itself, in some minutes."
    )


@pytest.mark.parametrize("answer", [200, 500, None], ids=["it opens", "refused", "no answer"])
async def test_a_dispute_without_its_ticket_is_told_to_the_admins(answer, world, people, heard, told, db_session):
    """That ticket is what calls them: without it nobody knew that somebody complained."""
    w = await world(**PLAYING)
    told.refuses = {"dispute-created": answer}

    dispute = await _dispute(w)

    assert await heard(people.admin) == ({} if answer == 200 else hears("No Dispute Ticket", discord=False))
    assert channel(told) == ([] if answer == 200 else [("No Dispute Ticket", "channel", True)])
    assert await heard(people.customer) == await heard(people.booster) == {}
    if answer != 200:
        message, = await _messages_of(db_session, people.admin)
        assert message.startswith(f"Carla opened a dispute about order {w.number}: Late. Discord did not open its ticket, or did not answer")
        page = f"/admin/orders/disputes?dispute={dispute}"
        assert await _pages_of(db_session, people.admin) == [page] == [body["url"] for route, body in told if route == "admin-notice"]


async def test_an_order_with_its_ticket_worries_nobody(people, as_user, heard, told, test_service):  # noqa: F811
    await _ok(_buy(as_user, people.customer, test_service))
    await _ok(_book(as_user, people.advertiser, people.customer.discord_id, test_service))

    assert len(told.of("order-created")) == 2
    assert await heard(people.admin) == await heard(people.advertiser) == {}


NOT_IN_THE_SERVER = (
    "The customer must be a member of our Discord server, where their payment ticket opens. Ask them to join it, and then "
    "create the order"
)


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("discord_says, taken", [(200, True), (404, False), (503, True)], ids=["member", "stranger", "no answer"])
async def test_an_advertiser_books_only_for_somebody_of_the_server(
    side, discord_says, taken, people, as_user, bot_client, test_service, monkeypatch, db_session,  # noqa: F811
):
    asked = []

    async def answer(_transport, request):
        if request.url.host == "discord.com":
            asked.append(request.url.path)
            return httpx.Response(discord_says, json={"roles": []}, request=request)
        return httpx.Response(200, json={}, request=request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", answer)
    settings = get_settings()
    monkeypatch.setattr(settings, "discord_bot_token", "a-token")
    monkeypatch.setattr(settings, "discord_guild_id", "55")
    stranger = "812345678901234567"

    if side == "web":
        booked = await _book(as_user, people.advertiser, stranger, test_service)
    else:
        booked = await bot_client.post("/bot/orders", json={
            "discord_id": stranger, "discord_username": "Customer_4567", "service_name": "[ADVERTISER] A raid", "character_name": "Thrall",
            "character_realm": "Draenor", "region": "eu", "faction": "horde", "total_gold": 50_000,
            "advertiser_discord_id": people.advertiser.discord_id,
        })

    assert asked == [f"/api/v10/guilds/55/members/{stranger}"]
    if taken:
        assert booked.status_code == 200, booked.text
    else:
        assert _refusal(booked) == (400, NOT_IN_THE_SERVER)
        assert await db_session.scalar(select(User.id).where(User.discord_id == stranger)) is None


@pytest.mark.parametrize("answer, done", [(200, True), (403, False)])
async def test_the_panel_knows_if_discord_did_it(answer, done, people, as_user, admin_client, told):  # noqa: F811
    told.refuses = {"user-ban": answer, "user-kick": answer}
    admin = as_user(people.admin)

    banned = await _ok(admin.post(f"/admin/users/{people.booster.id}/ban", params={"ban": True}))

    assert banned["discord"] is done
    assert banned["message"] == (
        "Bruno has been banned, here and in Discord" if done else "Bruno has been banned here. Discord did not do it"
    )

    deleted = await _ok(admin_client.delete(f"/admin/users/{people.former.id}"))

    assert deleted == {
        "message": "Fede has been removed, here and in Discord" if done else "Fede has been removed here. Discord did not do it",
        "discord": done,
    }
    assert [body["discord_id"] for body in told.of("user-ban", "user-kick")] == [people.booster.discord_id, people.former.discord_id]
    assert not [body for body in told.of("user-ban", "user-kick") if "discord_username" in body]  # the bot has no use for it


async def test_the_bell_has_no_link_to_an_order_that_they_cannot_open(world, people, as_user):  # noqa: F811
    """Whoever lost it read "Access denied" after View Order."""
    w = await world(**CONFIRMED, has="former")
    await _do(_reassign, w)

    async def links(who: User) -> dict:
        listed = (await _ok(as_user(who).get("/notifications")))["notifications"]
        return {entry["title"]: entry["order_number"] for entry in listed}

    assert await links(people.former) == {"Order Reassigned": None}
    assert await links(people.booster) == {"New Order Assigned": w.number}
    assert await links(people.customer) == {"Booster Assigned": w.number}
    # It is the rule of the page that the link opens.
    for who, status in ((people.former, 403), (people.booster, 200), (people.customer, 200), (people.admin, 200)):
        assert (await as_user(who).get(f"/orders/lookup/{w.number}")).status_code == status


# ---------------------------------------------------------------------------------------- nothing is lost in silence


async def test_what_the_bot_refuses_is_logged(told, caplog):
    from app.services.bot_webhook import tell_bot

    told.refuses = {"new-review": 404}

    assert await tell_bot("new-review", {"order_number": "WOW-1", "comment": "Secret text"}) is None
    assert await tell_bot("tracking-update", {"order_number": "WOW-1"}) == {"success": True, "channel_id": "777"}

    warning, = [record for record in caplog.records if record.name == "app.services.bot_webhook" and record.levelname == "WARNING"]
    assert "new-review" in warning.getMessage() and "404" in warning.getMessage()
    assert "Secret text" not in warning.getMessage()


async def test_a_bot_that_is_off_breaks_nothing(monkeypatch, caplog):
    from app.services.bot_webhook import tell_bot

    async def off(_transport, request):
        raise httpx.ConnectError("off")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", off)
    monkeypatch.setattr(get_settings(), "bot_webhook_url", BOT)

    assert await tell_bot("notification", {}) is None
    assert "notification" in caplog.text


def _source() -> dict[str, str]:
    return {path.relative_to(APP).as_posix(): path.read_text(encoding="utf-8") for path in APP.rglob("*.py")}


async def test_a_stage_of_an_order_is_not_a_notice():
    """The stages are in the same file of the bot, written like the notices: one sent with a stage would get the bell of the
    ones that nobody knows."""
    assert len(LOOKS) > len(OrderStatus) and LOOKS & {step.value for step in BoostStep} <= {status.value for status in OrderStatus}


async def test_everything_that_the_backend_asks_the_bot_goes_through_one_door():
    """The others looked at nothing: five messages went for a year to routes that the bot does not have."""
    alone = {name: len(found) for name, text in _source().items() if (found := re.findall(r'\}/webhook/|"X-Bot-Key":', text))}

    # main.py has the alerts of the orders that are late: they save the answer of the bot, and are sent again for hours.
    assert alone == {"services/bot_webhook.py": 2, "main.py": 2}


async def test_the_bot_has_every_route_that_the_backend_asks_for():
    served = set(re.findall(
        r'add_post\("/webhook/([\w-]+)"', (REPOSITORY / "bot" / "webhook_server.py").read_text(encoding="utf-8"),
    ))
    # The routes of the payouts say theirs to payout_notices.py
    asked = {name for text in _source().values() for name in re.findall(r'(?:tell_bot(?:\(|,)\s*|\bwebhook=)"([\w-]+)"', text)}
    asked |= {"sla-alert", "screenshot-uploaded", "screenshot-deleted"}  # in main.py, and tell_discord=… in the routes

    assert asked - served == set()
    assert served - asked == set()  # and the bot keeps none that nobody uses


async def test_only_one_function_tells_the_admins():
    """It says it in Discord too. Whoever asks for them in another place writes a notice that Discord does not have."""
    asks = {name for name, text in _source().items() if "admins_who_can" in text}

    assert asks == {"services/admin_notices.py"}


async def test_a_notice_for_the_admins_says_where_it_is_in_discord():
    """The one who writes it cannot forget: without it, it is not a call."""
    from app.permissions import MANAGE_ORDERS
    from app.services.admin_notices import tell_admins

    with pytest.raises(TypeError, match="discord"):
        await tell_admins(None, MANAGE_ORDERS, "Title", "Message", "/admin", tasks=None)


async def test_the_links_of_the_other_notices_lead_to_a_page_that_exists():
    """The ones that these tests send are looked at when they arrive: the ones of the orders opened /orders, which the web
    does not have."""
    assert not exists("/orders") and exists(order_page("WOW-1"))
    links = {
        re.sub(r"{[^}]+}", "x", link) for name, text in _source().items() if name.startswith(("services/", "routers/"))
        for link in re.findall(r'\burl=f?"(/[^"]*)"', text)
    }

    assert links and [link for link in links if not exists(link)] == []
