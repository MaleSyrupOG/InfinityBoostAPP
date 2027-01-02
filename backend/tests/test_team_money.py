"""What a team earns, how it is rated and who answers for it: everybody who finished the order counts, and nobody else.

Covers:
- What /payout-export sends: what Booster Payouts owes with the saved shares, and what is left out and why
- Exported, reserved and paid add up to what is owed, and nobody is exported twice, with real transactions
- The payout of a member of a team is private: its ticket gets neither the amount nor the code
- The review of a team counts for each one who finished it, now and in the reviews of before
- A dispute shows the whole team to the admins, and the team reads it
- The leaderboard, the workload and the time to answer
"""

from __future__ import annotations

import asyncio
import re
from collections import Counter
from datetime import timedelta
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import delete, func, select, text

from app.config import get_settings
from app.database import get_db
from app.models.audit import AuditLog
from app.models.booster_character import BoosterCharacter
from app.models.booster_payment import BoosterPayment
from app.models.customer import Review
from app.models.notification import Notification
from app.models.operations import Dispute
from app.models.order import (
    BoosterRole, Order, OrderBooster, OrderBoosterStatus, OrderStatus, PaymentStatus,
)
from app.models.transaction import Transaction, TransactionType
from app.models.user import User, UserRole
from app.permissions import ALL_PERMISSIONS
from app.routers import booster_payments, customer
from app.services import booster_payouts
from app.services.analytics_service import analytics_service
from app.services.badge_service import get_booster_ob_stats
from app.services.recommendation_service import _get_booster_profile
from tests.conftest import make_token
from tests.test_bundle_orders import told  # noqa: F401
from tests.test_disputes import VALID_PNG
from tests.test_payment_deadline import MIGRATIONS
from tests.test_roll_expiry import _new_order, _now, _slots
from tests.test_team_invitations import (  # noqa: F401  most of them are fixtures
    _ok, _place, _refusal, as_user, build, fresh_places, invite, invited, person,
)
from tests.test_team_recovery import _override, lead, take_out, team  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="session")

SHARE = 21666  # 65% of 100,000g among three
EXPORT = "/booster-payments/bot/to-send"
COMPLETED, REASSIGNED = OrderBoosterStatus.COMPLETED, OrderBoosterStatus.REASSIGNED


@pytest.fixture
def finish(admin_client):
    async def end(order: Order) -> Order:
        await _ok(admin_client.post(f"/orders/{order.id}/complete"))
        return order
    return end


@pytest.fixture
def finished(team, finish):  # noqa: F811
    """A team of three that did its order: the leader, the healer and the melee."""
    async def make(**values):
        order, *members = await team(**values)
        return await finish(order), *members
    return make


@pytest.fixture
def solo(db_session, customer_user, test_service):
    """An order for one booster, with the place that the case needs."""
    async def make(booster: User | None = None, order_status=OrderStatus.COMPLETED, **place) -> Order:
        order = _new_order(customer_user.id, test_service.id, ends_in_seconds=None)
        order.status = order_status
        order.completed_at = _now() if order_status == OrderStatus.COMPLETED else None
        order.booster_id = booster.id if booster else None
        db_session.add(order)
        await db_session.flush()
        if place:
            db_session.add(OrderBooster(**{
                "order_id": order.id, "booster_id": booster.id, "role": BoosterRole.LEAD, "status": COMPLETED,
                "completed_at": _now(), **place,
            }))
        await db_session.commit()
        return order
    return make


def _characters(*people: User) -> list[BoosterCharacter]:
    """Without one, nobody can mail them anything (test_gold_by_mail.py)."""
    return [BoosterCharacter(
        discord_id=one.discord_id, character_name="Bank", character_realm="Draenor", region="eu", faction="horde",
    ) for one in people]


@pytest.fixture
def exported(bot_client, admin_user, db_session):
    """What /payout-export is told to pay for these orders. Everybody has a character."""
    async def ask(*orders: Order | str) -> dict:
        linked = select(BoosterCharacter.discord_id)
        db_session.add_all(_characters(*await db_session.scalars(select(User).where(User.discord_id.not_in(linked)))))
        await db_session.commit()
        numbers = [order if isinstance(order, str) else order.order_number for order in orders]
        return await _ok(bot_client.get(EXPORT, params={"orders": numbers, "admin_discord_id": admin_user.discord_id}))
    return ask


def _due(answer: dict) -> dict[tuple[str, str], int]:
    """(order, booster) -> gold, of the payouts that it would open. It fails if somebody is twice."""
    rows = [((order["order_number"], one["discord_id"]), order["amount"]) for one in answer["to_open"] for order in one["orders"]]
    assert all(one["amount"] == sum(order["amount"] for order in one["orders"]) for one in answer["to_open"])
    assert len(dict(rows)) == len(rows), rows
    return dict(rows)


def _left_out(answer: dict) -> list[tuple]:
    return [(row["order_number"], row["reason"], sorted(row["boosters"])) for row in answer["left_out"]]


@pytest.fixture
def pay(admin_client, as_user):  # noqa: F811
    """A payout in Booster Payouts, as far as the case needs: open, sent or confirmed by who gets it."""
    async def make(booster: User, *orders: Order, until: str = "confirmed", amount: int = SHARE) -> dict:
        payment = await _ok(admin_client.post("/booster-payments/initiate", json={
            "booster_id": str(booster.id), "amount": amount, "order_ids": [str(order.id) for order in orders],
        }))
        if until != "open":
            await _ok(admin_client.post(f"/booster-payments/{payment['id']}/mark-sent"))
        if until == "confirmed":
            await _ok(as_user(booster).post(
                "/booster-payments/confirm", json={"payment_code": payment["payment_code"]},
            ))
        return payment
    return make


# ------------------------------------------------------------------- what /payout-export sends


async def test_the_export_has_the_saved_share_of_each_one(finished, exported, booster_user, monkeypatch):
    order, healer, mdps = await finished()
    monkeypatch.setattr(get_settings(), "booster_earnings_rate_bp", 9000)  # another rate since: what is owed does not move

    answer = await exported(order)

    number = order.order_number
    assert _due(answer) == {(number, user.discord_id): SHARE for user in (booster_user, healer, mdps)}
    assert {one["name"] for one in answer["to_open"]} == {user.discord_username for user in (booster_user, healer, mdps)}
    assert answer["left_out"] == []


async def test_who_was_replaced_is_not_exported_and_who_came_has_the_whole_share(
    team, take_out, invited, finish, exported, as_user, bot_client, booster_user, person,  # noqa: F811
):
    order, healer, mdps = await team()
    await _ok(take_out("web", order, healer))
    other = await person("Other")
    await _ok(bot_client.post(f"/bot/assembly/accept/{(await invited(order, other)).id}"))
    await _ok(as_user(booster_user).post(f"/orders/{order.id}/team/start"))
    await finish(order)

    answer = await exported(order)

    assert _due(answer) == {
        (order.order_number, user.discord_id): SHARE for user in (booster_user, other, mdps)
    }
    assert answer["left_out"] == []  # nothing is owed to them, so there is nothing to explain


@pytest.mark.parametrize("until, reason", [
    ("sent", "sent, and not confirmed yet"), ("confirmed", "already paid"),
])
async def test_whoever_is_paid_or_was_sent_it_is_named_and_not_exported(
    until, reason, finished, exported, pay, booster_user,
):
    order, healer, mdps = await finished()
    await pay(healer, order, until=until)

    answer = await exported(order)

    number = order.order_number
    assert _due(answer) == {(number, user.discord_id): SHARE for user in (booster_user, mdps)}
    assert _left_out(answer) == [(number, reason, [healer.discord_username])]


async def test_a_payout_that_was_cancelled_is_exported_again(finished, exported, pay, admin_client):
    order, healer, _ = await finished()
    payment = await pay(healer, order, until="open")
    await _ok(admin_client.post(f"/booster-payments/{payment['id']}/cancel"))

    assert (order.order_number, healer.discord_id) in _due(await exported(order))


async def test_an_order_that_is_not_finished_says_so(team, build, invited, exported, person, db_session):  # noqa: F811
    plays, *_ = await team()
    building = await build(boosters=5)
    await invited(building, await person("Guest"))
    cancelled = await build(boosters=2)
    cancelled.status = OrderStatus.CANCELLED
    await db_session.commit()

    answer = await exported(plays, building, cancelled, "WOW-NONE")

    assert answer["to_open"] == [] and answer["open_already"] == []
    assert _left_out(answer) == [
        (plays.order_number, "not completed yet", []), (building.order_number, "not completed yet", []),
        (cancelled.order_number, "cancelled", []), ("WOW-NONE", "not found", []),
    ]


async def test_what_booster_pays_does_not_know_is_paid_by_hand(solo, exported, booster_user, db_session):
    """Only an order from before the places of the boosters."""
    old, settled, without_share = await solo(booster_user), await solo(booster_user), await solo(
        booster_user, payout_amount=None,
    )
    db_session.add(Transaction(
        order_id=settled.id, type=TransactionType.PAYOUT, gold_amount=65000, character_received="Alt",
        realm_received="Silvermoon",
    ))
    await db_session.commit()

    answer = await exported(old, settled, without_share)

    assert answer["to_open"] == []
    assert _left_out(answer) == [
        (old.order_number, "not in Booster Payouts: pay it by hand", []),
        (settled.order_number, "already paid by hand", []),
        (without_share.order_number, "no share saved in Booster Payouts", [booster_user.discord_username]),
    ]


async def test_nobody_is_told_to_pay_by_hand_what_cannot_be(solo, exported, admin_client, booster_user, booster2_user, db_session):
    """Whoever won it declined, and Discord named somebody else without a place, as it used to do."""
    order = await solo(booster_user, status=OrderBoosterStatus.DECLINED)
    order.booster_id = booster2_user.id
    await db_session.commit()

    assert _left_out(await exported(order)) == [(order.order_number, "nobody has a share of it in Booster Payouts", [])]
    by_hand = await admin_client.post("/transactions", json={
        "order_id": str(order.id), "type": "payout", "gold_amount": 65000, "arrived_before": 0, "character_received": "Alt",
        "realm_received": "Silvermoon",
    })
    assert by_hand.status_code == 409


async def test_an_order_written_twice_is_sent_once(finished, exported):
    order, *_ = await finished()

    answer = await exported(order, f" {order.order_number.lower()} ", order)

    assert len(_due(answer)) == 3


async def test_only_the_bot_reads_what_is_owed(admin_client, admin_user):
    asked = {"orders": ["WOW-1"], "admin_discord_id": admin_user.discord_id}
    assert (await admin_client.get(EXPORT, params=asked)).status_code == 401


NO_PERMISSION = "Your admin account has no permission to manage payments. The owner of the website can give it to you in Users"
NOT_AN_ADMIN = "Only an admin with permission to manage payments can do this. The role is given in the Discord server, and the permission in Users, on the website"


@pytest.mark.parametrize("roles, values, reason", [
    (["admin"], {"admin_permissions": ALL_PERMISSIONS}, None),
    (["admin"], {"admin_permissions": ["MANAGE_ORDERS", "MANAGE_PAYMENTS"]}, None),
    (["admin"], {"admin_permissions": ["MANAGE_ORDERS"]}, NO_PERMISSION),
    (["admin"], {"admin_permissions": None}, NO_PERMISSION),
    # A permission without the role is nothing, and neither is the one of a suspended account: as on the web.
    (["booster"], {"admin_permissions": ["MANAGE_PAYMENTS"]}, NOT_AN_ADMIN),
    (["admin"], {"admin_permissions": ALL_PERMISSIONS, "is_banned": True}, "Your account has been suspended"),
], ids=["all of them", "payments", "only orders", "none", "not an admin", "suspended"])
async def test_the_export_needs_the_permission_of_booster_pays(roles, values, reason, person, bot_client, as_user):  # noqa: F811
    who = await person("Boss", *roles, **values)

    answer = await bot_client.get(EXPORT, params={"orders": ["WOW-1"], "admin_discord_id": who.discord_id})

    assert (answer.status_code, answer.json().get("detail")) == ((403, reason) if reason else (200, None))
    assert ((await as_user(who).get("/booster-payments/queue")).status_code == 200) is (reason is None)


async def test_the_export_needs_an_account_on_the_web(bot_client, client):
    """The role of Discord is not enough: nobody gave that person any permission."""
    asked = {"orders": ["WOW-1"], "admin_discord_id": "900000000000999999"}

    assert _refusal(await bot_client.get(EXPORT, params=asked))[0] == 403
    alone = await client.get(EXPORT, headers={"X-Bot-Key": bot_client.headers["X-Bot-Key"]}, params={"orders": ["WOW-1"]})
    assert alone.status_code == 422  # it has to say who asks


# ------------------------------------------------------------------- the same with real transactions


@pytest.fixture
async def books(session_factory, test_app, test_service, admin_user):
    """A team of four and an order of its leader, finished and saved for real. Each request has its own connection. The leader has the
    last id: whoever locks the team gets to them after the others."""
    names = ("Lead", "Ana", "Bea", "Cid", "Customer")
    people = [User(
        id=one, discord_id=f"books_{name}_{_now().timestamp()}", discord_username=name, role=UserRole.BOOSTER,
        roles=["customer", "booster"], is_guild_member=True,
    ) for name, one in zip(names, sorted((uuid4() for _ in names), reverse=True))]
    async with session_factory() as session:
        session.add_all(people)
        await session.flush()
        *boosters, buyer = people
        group, alone = (
            _new_order(buyer.id, test_service.id, ends_in_seconds=None, required_boosters=size) for size in (4, 1)
        )
        for order, places, share in ((group, boosters, 16250), (alone, boosters[:1], 65000)):
            order.status, order.booster_id, order.completed_at = OrderStatus.COMPLETED, boosters[0].id, _now()
            session.add(order)
            await session.flush()
            session.add_all(OrderBooster(
                order_id=order.id, booster_id=user.id, status=COMPLETED, payout_amount=share, completed_at=_now(),
                role=BoosterRole.LEAD if user is boosters[0] else BoosterRole.MDPS,
            ) for user in places)
        session.add_all(_characters(*boosters))
        await session.commit()
    ids, orders = [user.id for user in people], [group.id, alone.id]

    async def own_session():
        async with session_factory() as session:
            yield session

    before = test_app.dependency_overrides[get_db]
    test_app.dependency_overrides[get_db] = own_session
    bot = {"X-Bot-Key": get_settings().bot_api_key}
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=test_app), base_url="http://localhost") as web:
            yield Books(web, bot, session_factory, admin_user, [group, alone], boosters)
    finally:
        test_app.dependency_overrides[get_db] = before
        async with session_factory() as session:
            payments = [str(one) for one in await session.scalars(
                select(BoosterPayment.id).where(BoosterPayment.booster_id.in_(ids))
            )]
            await session.execute(delete(AuditLog).where(
                AuditLog.resource_id.in_([*payments, *map(str, orders)]) | AuditLog.user_id.in_(ids)
            ))
            await session.execute(delete(BoosterPayment).where(BoosterPayment.booster_id.in_(ids)))
            await session.execute(delete(Notification).where(Notification.user_id.in_(ids)))
            await session.execute(delete(Review).where(Review.order_id.in_(orders)))
            await session.execute(delete(Order).where(Order.id.in_(orders)))
            await session.execute(delete(BoosterCharacter).where(BoosterCharacter.discord_id.in_([one.discord_id for one in boosters])))
            await session.execute(delete(User).where(User.id.in_(ids)))
            await session.commit()


class Books:
    """What the bot and an admin do with those orders, and how the database is after it."""

    def __init__(self, web, bot, sessions, admin, orders, boosters):
        self.web, self.bot, self.sessions, self.orders, self.boosters = web, bot, sessions, orders, boosters
        self.admin, self.admin_discord_id = self.signed(admin), admin.discord_id

    @staticmethod
    def signed(user: User) -> dict:
        return {"Authorization": "Bearer " + make_token(user.discord_id)}

    async def exported(self) -> dict[tuple[str, str], int]:
        numbers = [order.order_number for order in self.orders]
        asked = {"orders": numbers, "admin_discord_id": self.admin_discord_id}
        return _due(await _ok(self.web.get(EXPORT, params=asked, headers=self.bot)))

    async def queue(self) -> dict[tuple[str, str], int]:
        """The same from the queue of Booster Payouts."""
        rows = (await _ok(self.web.get("/booster-payments/queue", headers=self.admin)))["queue"]
        ours = {order.order_number for order in self.orders}
        return {
            (order["order_number"], row["booster_discord_id"]): order["payout_amount"]
            for row in rows for order in row["unpaid_orders"] if order["order_number"] in ours
        }

    async def start(self, booster: User, amount: int, *orders: Order) -> dict:
        return await _ok(self.web.post("/booster-payments/initiate", headers=self.admin, json={
            "booster_id": str(booster.id), "amount": amount, "order_ids": [str(order.id) for order in orders],
        }))

    async def sent(self, payment: dict) -> dict:
        await _ok(self.web.post(f"/booster-payments/{payment['id']}/mark-sent", headers=self.admin))
        return payment

    async def confirm(self, booster: User, payment: dict) -> None:
        await _ok(self.web.post(
            "/booster-payments/confirm", json={"payment_code": payment["payment_code"]}, headers=self.signed(booster),
        ))

    async def owed_in_all(self) -> int:
        """Every share that was saved when the orders ended, paid or not."""
        async with self.sessions() as session:
            return await session.scalar(select(func.sum(OrderBooster.payout_amount)).where(
                OrderBooster.order_id.in_([order.id for order in self.orders]), OrderBooster.status == COMPLETED,
            ))

    async def paid_and_reserved(self) -> tuple[int, int]:
        async with self.sessions() as session:
            paid = await session.scalar(select(func.coalesce(func.sum(Transaction.gold_amount), 0)).where(
                Transaction.order_id.in_([order.id for order in self.orders]), Transaction.type == TransactionType.PAYOUT,
            ))
            open_now = [payment for payment in await booster_payouts.open_payouts(session)
                        if payment.booster_id in {user.id for user in self.boosters}]
        return paid, sum(payment.amount for payment in open_now)


async def test_exported_reserved_and_paid_are_what_is_owed(books):
    group, alone = books.orders
    leader, ana, bea, cid = books.boosters
    owed = await books.owed_in_all()
    assert owed == 4 * 16250 + 65000 and sum((await books.exported()).values()) == owed

    draft = await books.start(leader, 81250, group, alone)  # one payout for the two orders
    await books.sent(await books.start(ana, 16250, group))
    await books.confirm(bea, await books.sent(await books.start(bea, 16250, group)))

    left = await books.exported()
    assert left == {(group.order_number, cid.discord_id): 16250} == await books.queue()
    assert await books.paid_and_reserved() == (16250, 81250 + 16250)
    assert sum(left.values()) + sum(await books.paid_and_reserved()) == owed

    await _ok(books.web.post(f"/booster-payments/{draft['id']}/cancel", headers=books.admin))
    left = await books.exported()
    assert set(left) == {
        (group.order_number, cid.discord_id), (group.order_number, leader.discord_id),
        (alone.order_number, leader.discord_id),
    }
    assert sum(left.values()) + sum(await books.paid_and_reserved()) == owed

    # What was exported is what Booster Payouts takes for each one, and then there is nothing left to export.
    by_id, by_number = {user.discord_id: user for user in books.boosters}, {o.order_number: o for o in books.orders}
    for discord_id in {discord_id for _, discord_id in left}:
        mine = {number: gold for (number, who), gold in left.items() if who == discord_id}
        await books.start(by_id[discord_id], sum(mine.values()), *(by_number[number] for number in mine))
    assert await books.exported() == {} == await books.queue()
    assert sum(await books.paid_and_reserved()) == owed


@pytest.mark.parametrize("when", ["before", "after"])
@pytest.mark.parametrize("reader", ["exported", "queue"])
async def test_a_payout_confirmed_while_they_are_read_is_not_owed_again(reader, when, books, monkeypatch):
    """Two reads, one for what is reserved and one for who is paid: a receipt between them is seen by one or the other."""
    group, _ = books.orders
    ana = books.boosters[1]
    payment = await books.sent(await books.start(ana, 16250, group))
    read, done = booster_payouts.open_payouts, []

    async def meanwhile(*args, **kwargs):
        if done:
            return await read(*args, **kwargs)
        done.append(True)
        if when == "before":
            await books.confirm(ana, payment)
        found = await read(*args, **kwargs)
        if when == "after":
            await books.confirm(ana, payment)
        return found

    monkeypatch.setattr(booster_payouts, "open_payouts", meanwhile)
    monkeypatch.setattr(booster_payments, "open_payouts", meanwhile)

    owed = await getattr(books, reader)()

    assert done and (group.order_number, ana.discord_id) not in owed
    assert len(owed) == 4  # the other three of the team, and the order of the leader


# ------------------------------------------------------------------- the payout of each one is private


async def test_the_tickets_of_all_of_its_orders_are_private_also_while_the_app_is_updated(finished, solo, pay, told, booster_user, bot_client):  # noqa: F811
    """The bot of the version before goes on for a moment, and it reads in team_orders which ones are."""
    order, *_ = await finished()
    alone = await solo(booster_user, payout_amount=65000)
    another, *_ = await finished()

    first = await pay(booster_user, order, alone, until="sent", amount=SHARE + 65000)
    answer = await _ok(bot_client.post("/booster-payments/bot/confirm", params={
        "discord_id": booster_user.discord_id, "payment_code": first["payment_code"],
    }))
    await pay(booster_user, another)

    sent, confirmed = [[sorted(body["team_orders"]) for path, body in told if path == one] for one in ("payment-initiated", "payment-confirmed")]
    both = sorted([order.order_number, alone.order_number])
    assert sent == [both, [another.order_number]] and sorted(answer["team_orders"]) == both
    assert confirmed == [[another.order_number]]  # on the web


@pytest.mark.parametrize("where", ["Discord", "the web"])
async def test_a_payout_confirmed_twice_says_that_it_is_confirmed(
    where, finished, solo, pay, told, booster_user, booster2_user, bot_client, db_session,  # noqa: F811
):
    """Discord failed and told them nothing, so they press again. They read "Invalid request" about their own gold."""
    order, *_ = await finished()
    alone = await solo(booster_user, payout_amount=65000)
    payment = await pay(
        booster_user, order, alone, until="sent" if where == "Discord" else "confirmed", amount=SHARE + 65000,
    )

    async def confirm(who: User) -> dict:
        return await _ok(bot_client.post("/booster-payments/bot/confirm", params={
            "discord_id": who.discord_id, "payment_code": payment["payment_code"],
        }))

    async def written() -> tuple[int, int]:
        return (
            await db_session.scalar(select(func.count(Transaction.id)).where(
                Transaction.order_id.in_([order.id, alone.id]), Transaction.type == TransactionType.PAYOUT,
            )),
            await db_session.scalar(select(func.count(AuditLog.id)).where(AuditLog.resource_id == payment["id"])),
        )

    if where == "Discord":
        assert not (await confirm(booster_user))["already_confirmed"]
    before, notices = await written(), len(told)
    assert before[0] == 2

    again = await confirm(booster_user)

    assert (again["success"], again["already_confirmed"]) == (True, True)
    assert (again["amount"], again["orders_updated"], again["all_confirmed"]) == (SHARE + 65000, 2, False)
    assert (await written(), len(told)) == (before, notices)  # nothing else is written, and nobody hears it again
    not_theirs = "No payout has this code. If an admin sent you a newer one, use that one"
    assert await confirm(booster2_user) == {"success": False, "error": not_theirs}


async def test_discord_hears_that_it_was_confirmed_on_the_web(finished, pay, told, booster_user):  # noqa: F811
    order, *_ = await finished()

    await pay(booster_user, order)

    confirmed, = [body for path, body in told if path == "payment-confirmed"]
    assert confirmed["order_numbers"] == [order.order_number]


async def test_whoever_is_paid_can_ask_for_their_own_code(finished, pay, bot_client, booster_user):
    """With their private messages closed, the ticket only has a button, and Discord answers it to them alone."""
    order, healer, _ = await finished()
    payment = await pay(booster_user, order, until="sent")

    mine, = (await _ok(bot_client.get(f"/booster-payments/bot/pending/{booster_user.discord_id}")))["pending"]
    others = (await _ok(bot_client.get(f"/booster-payments/bot/pending/{healer.discord_id}")))["pending"]

    assert (mine["id"], mine["amount"], mine["payment_code"]) == (payment["id"], SHARE, payment["payment_code"])
    assert mine["order_numbers"] == [order.order_number]
    assert others == []


@pytest.mark.parametrize("region, character", [("eu", "Zugbank-Argent Dawn"), ("us", None)], ids=["where the order is", "in another region"])
async def test_there_they_read_which_character_has_the_gold_too(region, character, finished, pay, bot_client, booster_user, db_session):
    """As their private message says it: whoever has those closed looks for the gold too. Of one that nobody has sent there is none."""
    order, healer, _ = await finished()
    db_session.add_all([BoosterCharacter(
        discord_id=who.discord_id, character_name="Zugbank", character_realm="Argent Dawn", region=region, faction="horde") for who in (booster_user, healer)])
    await db_session.commit()
    await pay(booster_user, order, until="sent")
    await pay(healer, order, until="open")

    waits = [(await _ok(bot_client.get(f"/booster-payments/bot/pending/{who.discord_id}")))["pending"] for who in (booster_user, healer)]

    assert [[one["character"] for one in theirs] for theirs in waits] == [[character], [None]]


@pytest.mark.parametrize("tried", [False, True])
async def test_a_payout_that_was_sent_still_waits_when_its_code_runs_out(
    tried, finished, pay, bot_client, admin_client, as_user, booster_user, db_session,  # noqa: F811
):
    """The gold is on its way: they only need a new code. The status changes when somebody tries the old one."""
    order, healer, _ = await finished()
    sent, draft = await pay(booster_user, order, until="sent"), await pay(healer, order, until="open")
    for payment in (sent, draft):
        (await db_session.get(BoosterPayment, payment["id"])).expires_at = _now() - timedelta(minutes=1)
    await db_session.commit()
    if tried:
        late = await as_user(booster_user).post("/booster-payments/confirm", json={"payment_code": sent["payment_code"]})
        assert late.status_code == 400

    async def waits(user: User) -> list[tuple]:
        answer = await _ok(bot_client.get(f"/booster-payments/bot/pending/{user.discord_id}"))
        return [(row["id"], row["status"], row["payment_code"]) for row in answer["pending"]]

    assert await waits(booster_user) == [(sent["id"], "expired", None)]
    assert await waits(healer) == []  # nobody sent that one: it is owed again
    renewed = await _ok(admin_client.post(f"/booster-payments/{sent['id']}/renew-code"))
    assert await waits(booster_user) == [(sent["id"], "awaiting_confirmation", renewed["payment_code"])]


# ------------------------------------------------------------------- the review of a team


async def _review(client, order: Order, rating: int = 4) -> dict:
    return await _ok(client.post("/customer/reviews", json={"order_id": str(order.id), "rating": rating}))


async def _ratings(db_session, *users: User) -> list[float | None]:
    rows = dict((await db_session.execute(
        select(User.id, User.average_rating).where(User.id.in_([user.id for user in users]))
    )).all())
    return [rows[user.id] for user in users]


@pytest.fixture
async def replaced(team, take_out, invited, finish, as_user, bot_client, booster_user, person):  # noqa: F811
    """A finished team whose healer was replaced: the order, who left, who came and who was there all along."""
    order, healer, mdps = await team()
    await _ok(take_out("web", order, healer))
    other = await person("Other")
    await _ok(bot_client.post(f"/bot/assembly/accept/{(await invited(order, other)).id}"))
    await _ok(as_user(booster_user).post(f"/orders/{order.id}/team/start"))
    return await finish(order), healer, other, mdps


async def test_a_review_counts_for_everybody_who_finished(
    replaced, customer_client, client, as_user, db_session, told, booster_user,  # noqa: F811
):
    order, left, other, mdps = replaced
    assert (await _ok(client.get(f"/customer/boosters/{mdps.id}/reviews")))["total"] == 0  # kept in the cache

    written = await _review(customer_client, order)

    assert await _ratings(db_session, booster_user, other, mdps, left) == [4, 4, 4, None]
    assert (written["team_size"], written["booster_name"]) == (3, booster_user.discord_username)
    for user, sees in ((mdps, True), (other, True), (left, False)):
        mine = await _ok(as_user(user).get("/orders/my-performance"))
        assert (mine["average_rating"], mine["review_count"]) == ((4.0, 1) if sees else (None, 0))
        assert [entry["rating"] for entry in (await _ok(as_user(user).get("/orders/my-completed")))["jobs"]] == ([4] if sees else [])
        page = await _ok(client.get(f"/customer/boosters/{user.id}/reviews"))
        assert [(row["order_id"], row["team_size"]) for row in page["reviews"]] == ([(str(order.id), 3)] if sees else [])
        profile = await _ok(client.get(f"/customer/boosters/{user.id}"))
        assert profile["average_rating"] == (4.0 if sees else None)
    heard = [body for path, body in told if path == "new-review"]
    assert Counter(body["booster_discord_id"] for body in heard) == Counter(
        [booster_user.discord_id, other.discord_id, mdps.discord_id]
    )
    assert all(body["team"] is True for body in heard)


async def test_changing_a_review_changes_it_for_all_of_them(finished, customer_client, client, db_session, booster_user):
    order, healer, mdps = await finished()
    written = await _review(customer_client, order, 5)
    await _ok(client.get(f"/customer/boosters/{healer.id}/reviews"))

    changed = await _ok(customer_client.put(f"/customer/reviews/{written['id']}", json={"rating": 2}))

    assert changed["team_size"] == 3
    assert await _ratings(db_session, booster_user, healer, mdps) == [2, 2, 2]
    page = await _ok(client.get(f"/customer/boosters/{healer.id}/reviews"))
    assert [row["rating"] for row in page["reviews"]] == [2]


async def test_the_average_joins_what_they_did_alone_and_in_a_team(
    finished, solo, customer_client, as_user, admin_client, db_session,
):
    order, healer, _ = await finished()
    alone, old = await solo(healer, payout_amount=65000), await solo(healer)  # the last one has no place, as before
    for each, rating in ((order, 2), (alone, 5), (old, 5)):
        assert (await _review(customer_client, each, rating))["team_size"] == each.required_boosters

    assert await _ratings(db_session, healer) == [4]
    mine = await _ok(as_user(healer).get("/orders/my-performance"))
    assert (mine["average_rating"], mine["review_count"]) == (4.0, 3)
    for trends in (
        await _ok(as_user(healer).get("/orders/my-performance/trends")),
        await _ok(admin_client.get(f"/analytics/booster-performance/{healer.id}/trends")),
    ):
        assert [point["avg_rating"] for point in trends["data"]] == [3.5]  # of the orders with a place
    ranking = await _ok(as_user(healer).get("/orders/my-performance/places"))
    assert ranking["rating"] == {"place": 1, "of": 3}  # the other two only have the review of the team
    # Also the one without a place says what it got
    assert sorted(entry["rating"] for entry in (await _ok(as_user(healer).get("/orders/my-completed")))["jobs"]) == [2, 5, 5]


async def test_the_review_of_one_booster_is_of_whoever_did_the_order(
    solo, customer_client, client, as_user, admin_client, db_session, booster_user, person,  # noqa: F811
):
    """Discord used to name somebody else and to leave the one they replaced with their place, which ended with it."""
    order, other = await solo(booster_user, payout_amount=65000), await person("Other")
    order.booster_id = other.id
    await db_session.commit()

    await _review(customer_client, order, 5)

    assert await _ratings(db_session, booster_user, other) == [None, 5]
    for user, reviews in ((other, 1), (booster_user, 0)):
        assert (await _ok(as_user(user).get("/orders/my-performance")))["review_count"] == reviews
        assert (await _ok(client.get(f"/customer/boosters/{user.id}/reviews")))["total"] == reviews
    mine = await _ok(as_user(booster_user).get("/orders/my-completed"))
    assert [entry["rating"] for entry in mine["jobs"]] == [None]
    for trends in (
        await _ok(as_user(booster_user).get("/orders/my-performance/trends")),
        await _ok(admin_client.get(f"/analytics/booster-performance/{booster_user.id}/trends")),
    ):
        assert [point["avg_rating"] for point in trends["data"]] == [None]


@pytest.mark.parametrize("boosters", [3, 1])
async def test_the_customer_is_asked_about_what_they_had(
    boosters, team, solo, finish, told, db_session, booster_user,  # noqa: F811
):
    if boosters == 3:
        order, *_ = await team()
    else:
        order = await solo(booster_user, OrderStatus.IN_PROGRESS, status=OrderBoosterStatus.ACTIVE)

    await finish(order)

    asked, = [body for path, body in told if path == "order-complete"]
    assert asked["team"] is (boosters == 3)


async def test_two_reviews_at_once_count_both(books, session_factory, monkeypatch):
    """The leader did the two orders: whoever writes last does not forget the other one."""
    leader, both, refresh = books.boosters[0], asyncio.Barrier(2), customer.refresh_average_ratings
    async with session_factory() as session:
        buyer = await session.get(User, books.orders[0].customer_id)

    async def together(*args, **kwargs):
        await asyncio.wait_for(both.wait(), timeout=10)
        return await refresh(*args, **kwargs)

    monkeypatch.setattr(customer, "refresh_average_ratings", together)
    answers = await asyncio.gather(*(
        books.web.post("/customer/reviews", json={"order_id": str(order.id), "rating": rating}, headers=books.signed(buyer))
        for order, rating in zip(books.orders, (1, 5))
    ))

    assert [answer.status_code for answer in answers] == [200, 200]
    async with session_factory() as session:
        assert await _ratings(session, *books.boosters[:2]) == [3, 1]


# How PostgreSQL looks for a few people among many. With so few as here it would do it in another way
AMONG_MANY = text(
    "SELECT set_config('enable_' || one, 'off', true) FROM unnest(ARRAY['hashjoin', 'mergejoin', 'seqscan', 'material', 'memoize']) one"
)


async def test_a_review_that_waits_for_another_one_counts_for_who_it_waited_for(books, session_factory, monkeypatch):
    """The one of the team comes while the one of its leader is being saved. After the wait, their average was left as the other one left it."""
    leader, (_, alone), refresh, has_the_leader = books.boosters[0], books.orders, customer.refresh_average_ratings, asyncio.Event()
    async with session_factory() as session:
        buyer = await session.get(User, alone.customer_id)

    async def one_after_the_other(db, review):
        if review.order_id != alone.id:
            await asyncio.wait_for(has_the_leader.wait(), timeout=10)
            await db.execute(AMONG_MANY)
            return await refresh(db, review)
        boosters = await refresh(db, review)
        has_the_leader.set()
        async with session_factory() as session, asyncio.timeout(10):
            while not await session.scalar(text("SELECT count(*) FROM pg_locks WHERE NOT granted")):
                await asyncio.sleep(0.01)
        return boosters

    monkeypatch.setattr(customer, "refresh_average_ratings", one_after_the_other)
    answers = await asyncio.gather(*(
        books.web.post("/customer/reviews", json={"order_id": str(order.id), "rating": rating}, headers=books.signed(buyer))
        for order, rating in zip(books.orders, (1, 5))
    ))

    assert [answer.status_code for answer in answers] == [200, 200]
    async with session_factory() as session:
        assert await _ratings(session, leader, *books.boosters[1:]) == [3, 1, 1, 1]


MIGRATION = MIGRATIONS / "060_team_reviews.py"


def _sql(name: str) -> str:
    source = MIGRATION.read_text(encoding="utf-8")
    return re.search(rf'^{name} = """(.+?)"""', source, re.MULTILINE | re.DOTALL).group(1)


async def test_the_migration_gives_the_reviews_of_before_to_the_whole_team(
    replaced, solo, db_session, customer_user, booster_user, person,
):
    order, left, other, mdps = replaced
    alone, stranger = await solo(mdps, payout_amount=65000), await person("Stranger")
    untouched, handed_over = await solo(stranger, payout_amount=65000), await solo(other, payout_amount=65000)
    handed_over.booster_id = mdps.id  # as Discord did it: the place stayed with whoever was replaced
    for each, rating, named in (
        (order, 2, booster_user), (alone, 5, mdps), (untouched, 5, stranger), (handed_over, 5, mdps),
    ):
        db_session.add(Review(order_id=each.id, customer_id=customer_user.id, booster_id=named.id, rating=rating))
    users = await db_session.scalars(select(User).where(User.id.in_([u.id for u in (booster_user, left, other, mdps, stranger)])))
    old = {booster_user.id: 2.0, mdps.id: 5.0, stranger.id: 1.5, left.id: None, other.id: None}  # as it was kept
    for user in users:
        user.average_rating = old[user.id]
    await db_session.commit()

    await db_session.execute(text(_sql("COUNT_FOR_THE_TEAM")))
    assert await _ratings(db_session, booster_user, other, mdps, left) == [2, 2, 4, None]
    assert await _ratings(db_session, stranger) == [1.5]  # no team of theirs has a review

    await db_session.execute(text(_sql("COUNT_FOR_THE_LEADER")))
    assert await _ratings(db_session, booster_user, other, mdps, left) == [2, None, 5, None]


async def test_the_migration_comes_after_the_last_one():
    source = MIGRATION.read_text(encoding="utf-8")
    assert re.search(r'^down_revision = "059_team_recovery"$', source, re.MULTILINE)
    others = [f.read_text(encoding="utf-8") for f in MIGRATION.parent.glob("*.py") if f != MIGRATION]
    assert not any('down_revision = "059_team_recovery"' in other for other in others)


# ------------------------------------------------------------------- a dispute


@pytest.fixture
def dispute(customer_client, db_session):
    async def open_one(order: Order) -> Dispute:
        made = await _ok(customer_client.post("/operations/disputes", json={
            "order_id": str(order.id), "category": "behavior", "subject": "One of them", "description": "Was rude to me",
        }))
        return await db_session.get(Dispute, made["id"])
    return open_one


async def test_an_admin_sees_the_whole_team_and_who_left(
    replaced, invite, dispute, admin_client, customer_client, person, booster_user,  # noqa: F811
):
    order, left, other, mdps = replaced
    opened = await dispute(order)

    listed = next(
        row for row in (await _ok(admin_client.get("/operations/disputes")))["disputes"] if row["id"] == str(opened.id)
    )
    page = await _ok(admin_client.get(f"/operations/disputes/{opened.id}"))

    assert listed["team"] == page["team"]
    assert [(row["name"], row["plays"], row["state"]) for row in page["team"]] == [
        (booster_user.discord_username, "tank", "leader"), *sorted([
            (mdps.discord_username, "mdps", "member"), (other.discord_username, "healer", "member"),
        ]), (left.discord_username, "healer", "former"),
    ]
    kept = {row["booster_name"]: row["status"] for row in page["context"]["multi_booster_status"]}
    assert kept[left.discord_username] == "reassigned" and kept[other.discord_username] == "completed"
    # The customer reads no names but the one of the leader, as before.
    seen = await _ok(customer_client.get(f"/operations/disputes/{opened.id}"))
    assert seen["team"] is None and not any(
        user.discord_username in str(seen) for user in (left, other, mdps)
    )


@pytest.mark.parametrize("last", ["waits", "declined", "withdrawn"])
async def test_whoever_left_is_still_named_if_they_are_invited_again(
    last, team, take_out, invited, dispute, admin_client, as_user, bot_client,  # noqa: F811
):
    """The new invitation takes the place of the old one, and they had been in the team all the same."""
    order, healer, mdps = await team()
    await _ok(take_out("web", order, healer))
    await _ok(bot_client.post(f"/bot/assembly/decline/{(await invited(order, healer)).id}"))
    again = await invited(order, healer)
    if last == "declined":
        await _ok(bot_client.post(f"/bot/assembly/decline/{again.id}"))
    elif last == "withdrawn":
        await _ok(take_out("web", order, healer))
    opened = await dispute(order)

    page = await _ok(admin_client.get(f"/operations/disputes/{opened.id}"))

    assert [(row["name"], row["state"]) for row in page["team"][1:]] == [
        (mdps.discord_username, "member"), (healer.discord_username, "former"),
    ]
    assert (await as_user(healer).get(f"/operations/disputes/{opened.id}")).status_code == 403


async def test_whoever_was_only_invited_is_not_of_the_team(build, invited, dispute, admin_client, as_user, person):  # noqa: F811
    order, guest = await build(boosters=3), await person("Guest")
    await invited(order, guest)
    opened = await dispute(order)

    page = await _ok(admin_client.get(f"/operations/disputes/{opened.id}"))

    assert [row["state"] for row in page["team"]] == ["leader"]
    assert (await as_user(guest).get(f"/operations/disputes/{opened.id}")).status_code == 403


async def test_the_team_reads_the_dispute_and_answers_it(
    replaced, dispute, as_user, person, booster_user, admin_client, db_session,  # noqa: F811
):
    order, left, other, mdps = replaced
    opened, stranger = await dispute(order), await person("Stranger")
    path = f"/operations/disputes/{opened.id}"

    for user, takes_part in ((booster_user, True), (mdps, True), (other, True), (left, False), (stranger, False)):
        mine = (await _ok(as_user(user).get("/operations/disputes/my")))["disputes"]
        assert [row["id"] for row in mine] == ([str(opened.id)] if takes_part else []), user.discord_username
        assert (await as_user(user).get(path)).status_code == (200 if takes_part else 403), user.discord_username
        evidence = await as_user(user).post(f"{path}/evidence", files={"file": ("a.png", VALID_PNG, "image/png")})
        assert evidence.status_code == (200 if takes_part else 403), user.discord_username
    db_session.expire(opened, ["evidence"])  # every real request reads it again
    page = await _ok(admin_client.get(path))
    assert len(page["evidence"]) == 3


async def test_the_channel_of_the_dispute_is_for_the_team_of_now(replaced, solo, dispute, told, booster_user):  # noqa: F811
    order, left, other, mdps = replaced
    alone = await solo(mdps, payout_amount=65000)

    await dispute(order)
    await dispute(alone)

    group, single = [body for path, body in told if path == "dispute-created"]
    assert group["booster_discord_ids"][0] == booster_user.discord_id  # the leader first
    assert sorted(group["booster_discord_ids"][1:]) == sorted([other.discord_id, mdps.discord_id])
    assert single["booster_discord_ids"] == [mdps.discord_id]


async def test_a_dispute_follows_the_team_and_whoever_led_it_when_it_was_opened(
    team, lead, dispute, as_user, admin_client, booster_user,  # noqa: F811
):
    """It is about them, and a warning would be theirs. The other ones who leave do not read it any more."""
    order, healer, mdps = await team()
    opened = await dispute(order)

    await _ok(lead("web", order, healer))

    page = await _ok(admin_client.get(f"/operations/disputes/{opened.id}"))
    assert [(row["name"], row["state"]) for row in page["team"]] == [
        (healer.discord_username, "leader"), (mdps.discord_username, "member"), (booster_user.discord_username, "former"),
    ]
    for user, opens in ((healer, True), (mdps, True), (booster_user, False)):  # whoever left reads it, and does not open the order
        assert (await _ok(as_user(user).get(f"/operations/disputes/{opened.id}")))["can_open"] is opens
        assert (await as_user(user).get(f"/orders/lookup/{order.order_number}")).status_code == (200 if opens else 403)


async def test_a_dispute_says_who_led_the_team_before(team, lead, dispute, admin_client, as_user, booster_user):  # noqa: F811
    order, healer, _ = await team()
    await _ok(lead("web", order, healer))
    opened = await dispute(order)

    changed, = (await _ok(admin_client.get(f"/operations/disputes/{opened.id}")))["context"]["reassignment_history"]
    seen, = (await _ok(as_user(healer).get(f"/operations/disputes/{opened.id}")))["context"]["reassignment_history"]

    assert (changed["old_booster_name"], changed["new_booster_name"]) == (
        booster_user.discord_username, healer.discord_username,
    )
    assert "old_booster_name" not in seen and booster_user.discord_username not in str(seen)


async def test_the_booster_of_a_solo_order_still_reads_theirs_and_only_them(
    solo, dispute, as_user, admin_client, booster_user, booster2_user, db_session,  # noqa: F811
):
    """Whoever takes the order over after it was opened has nothing to do with it."""
    order = await solo(booster_user, OrderStatus.IN_PROGRESS, status=OrderBoosterStatus.ACTIVE)
    opened = await dispute(order)
    order.booster_id = booster2_user.id
    await db_session.commit()

    assert (await _ok(admin_client.get(f"/operations/disputes/{opened.id}")))["team"] is None
    assert (await as_user(booster_user).get(f"/operations/disputes/{opened.id}")).status_code == 200
    assert (await as_user(booster2_user).get(f"/operations/disputes/{opened.id}")).status_code == 403


# ------------------------------------------------------------------- the figures


async def test_the_leaderboard_counts_the_share_of_each_one(replaced, solo, bot_client, booster_user):
    order, left, other, mdps = replaced
    await solo(mdps, payout_amount=65000)
    await solo(mdps)  # finished before there were places: it is counted with the share that it had

    rows = (await _ok(bot_client.get("/bot/stats/boosters", params={"limit": 50})))["boosters"]

    ours = {row["discord_id"]: (row["orders"], row["gold"]) for row in rows}
    assert ours[booster_user.discord_id] == ours[other.discord_id] == (1, SHARE)
    assert ours[mdps.discord_id] == (3, SHARE + 65000 + 65000)
    assert left.discord_id not in ours
    assert rows == sorted(rows, key=lambda row: (-row["orders"], -row["gold"]))
    first = await _ok(bot_client.get("/bot/stats/boosters", params={"limit": 1}))
    assert first["boosters"] == rows[:1] and rows[0]["discord_username"] == mdps.discord_username


async def _workload(admin_client, booster: User, order: Order) -> tuple:
    listed = (await _ok(admin_client.get(
        f"/operations/booster-recommendations/{order.id}", params={"limit": 20},
    )))["recommendations"]
    row = next(row for row in listed if row["booster_id"] == str(booster.id))
    return row["current_orders"], row["score"]


async def test_the_workload_counts_the_teams_they_are_in(
    team, build, invited, take_out, finish, solo, admin_client, person, db_session,  # noqa: F811
):
    looking = await solo(order_status=OrderStatus.CONFIRMED)
    free, idle = await person("Free"), await _workload(admin_client, await person("Idle"), looking)
    order, healer, mdps = await team()
    await invited(await build(boosters=3), free)

    busy = await _workload(admin_client, mdps, looking)

    assert idle[0] == 0 and busy == (1, idle[1] - 4)  # 20% of the score is how free they are
    assert await _workload(admin_client, free, looking) == idle  # who was only invited is not busy
    await _ok(take_out("web", order, healer))
    assert await _workload(admin_client, healer, looking) == idle
    await _override(admin_client, order, "cancelled")
    assert await _workload(admin_client, mdps, looking) == idle


@pytest.fixture
def times(as_user, admin_client, db_session):  # noqa: F811
    """The time that a booster takes to answer, as each screen and score reads it."""
    async def read(user: User) -> set:
        mine = await _ok(as_user(user).get("/orders/my-performance"))
        trends = [
            await _ok(as_user(user).get("/orders/my-performance/trends")),
            await _ok(admin_client.get(f"/analytics/booster-performance/{user.id}/trends")),
        ]
        report = next(
            row for row in await analytics_service.get_all_booster_performance(db_session) if row["id"] == str(user.id)
        )
        return {
            mine["avg_response_time_minutes"], report["avg_response_minutes"],
            (await get_booster_ob_stats(db_session, user.id))["avg_response_minutes"],
            (await _get_booster_profile(db_session, user.id))[3],
            *(point.get("avg_response_time_minutes", point.get("avg_response_minutes"))
              for each in trends for point in each["data"]),
        }
    return read


async def _given_by(
    way: str, order: Order, booster: User, db_session, admin_client, bot_client, as_user, invited_before: bool,  # noqa: F811
):
    """An admin gives a solo order to somebody, who answers nothing. If it does not start with that, they start it."""
    if invited_before:
        db_session.add(OrderBooster(
            order_id=order.id, booster_id=booster.id, role=BoosterRole.LEAD, invited_at=_now() - timedelta(hours=3),
            status=OrderBoosterStatus.INVITED if way == "the winner is started" else OrderBoosterStatus.DECLINED,
            invitation_expires_at=_now() + timedelta(minutes=5),
        ))
        await db_session.commit()
    if way == "assign":
        await _ok(admin_client.post(f"/admin/orders/{order.id}/assign", params={"booster_id": str(booster.id)}))
    elif way == "reassign":
        await _ok(admin_client.post(f"/admin/orders/{order.id}/reassign", json={
            "new_booster_id": str(booster.id), "reason": "Somebody else",
        }))
    elif way == "assign before it is paid":
        order.status = OrderStatus.PENDING
        await db_session.commit()
        await _ok(admin_client.post(f"/admin/orders/{order.id}/assign", params={"booster_id": str(booster.id)}))
        await _override(admin_client, order, "confirmed")
        await _starts_later(order, booster, db_session, as_user)
    else:
        await _ok(bot_client.patch(f"/bot/orders/{order.order_number}", json={
            "booster_discord_id": booster.discord_id, "status": "in_progress",
        }))


async def _starts_later(order: Order, booster: User, db_session, as_user) -> None:  # noqa: F811
    """They had it for three hours when they press Start Order."""
    place = await _place(db_session, order, booster)
    place.invited_at -= timedelta(hours=3)
    place.accepted_at -= timedelta(hours=3)
    await db_session.commit()
    await _ok(as_user(booster).post(f"/orders/{order.id}/accept-assignment"))


@pytest.mark.parametrize("invited_before", [False, True])
@pytest.mark.parametrize("way", ["assign", "assign before it is paid", "reassign", "the winner is started"])
async def test_an_order_that_an_admin_gives_is_not_an_answer(
    way, invited_before, solo, finish, times, admin_client, bot_client, as_user, person, booster2_user, db_session,  # noqa: F811
):
    booster = await person("Given")
    order = await solo(booster2_user if way == "reassign" else None, OrderStatus.CONFIRMED)

    await _given_by(way, order, booster, db_session, admin_client, bot_client, as_user, invited_before)
    await finish(order)

    place = await _place(db_session, order, booster)
    assert place.status == COMPLETED
    assert await times(booster) == {None}


async def test_leading_a_team_is_not_an_answer_and_accepting_is(
    finished, times, as_user, db_session, booster_user, person, build, invited, bot_client, finish,  # noqa: F811
):
    order, healer, _ = await finished()
    place = await _place(db_session, order, healer)
    place.invited_at = place.accepted_at - timedelta(minutes=10)
    await db_session.commit()

    assert await times(booster_user) == {None}
    assert await times(healer) == {10.0}
    ranking = await _ok(as_user(booster_user).get("/orders/my-performance/places"))
    assert ranking["response_time"] is None and ranking["completions"] is not None

    second = await build(boosters=2, leader=healer)  # and leading another one does not make them faster
    await _ok(bot_client.post(f"/bot/assembly/accept/{(await invited_by(as_user, second, healer, await person('Mate'), db_session)).id}"))
    await _ok(as_user(healer).post(f"/orders/{second.id}/team/start"))
    await finish(second)
    assert await times(healer) == {10.0}


async def invited_by(as_user, order: Order, leader: User, guest: User, db_session) -> OrderBooster:  # noqa: F811
    await _ok(as_user(leader).post(
        f"/orders/{order.id}/team/invite", json={"booster_id": str(guest.id), "role": "healer"},
    ))
    return await _place(db_session, order, guest)


async def test_a_lone_booster_without_answers_has_no_ranking_for_them(solo, as_user, person, db_session):  # noqa: F811
    only = await person("Only")
    moment = _now()
    await solo(only, payout_amount=65000, invited_at=moment, accepted_at=moment)
    only.total_completed = 1
    await db_session.commit()

    ranking = await _ok(as_user(only).get("/orders/my-performance/places"))

    assert (ranking["completions"], ranking["response_time"]) == ({"place": 1, "of": 1}, None)
