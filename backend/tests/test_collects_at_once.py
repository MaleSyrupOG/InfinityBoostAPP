"""What happens at the same moment to the gold that an advertiser collects, with a connection for each one, as in production.

Covers:
- Two admins who write down the same hand-over, one on the web and one in Discord: it is there once
- The hand-over and the customer who cancels, the platform that gives the gold back, the refund, the booster who starts
- Whoever says that it was paid at the last second, and whoever loses the permission at that moment
- Several orders that go to an admin when somebody holds one of them: the customers of the others hear it, and that one goes later
- Gold that is paid back twice, with a payout, and while its order is completed

Each pair goes in the two orders. The one that comes second waits for the first, and reads what it left.
"""

from __future__ import annotations

import asyncio
import uuid
from contextlib import asynccontextmanager
from datetime import timedelta
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import delete, or_, select, update

from app import main
from app.config import get_settings
from app.database import get_db
from app.models.advertiser_payment import AdvertiserPayment
from app.models.audit import AuditLog
from app.models.gold_receiver import GoldReceiver
from app.models.marketing import AdvertiserTier
from app.models.notification import Notification
from app.models.order import BoosterRole, Faction, Order, OrderBooster, OrderBoosterStatus, OrderStatus, OrderTransitionHistory, Region
from app.models.transaction import Transaction
from app.models.user import User, UserRole
from app.routers import advertiser_payments
from app.routers.orders import _settlement
from app.services import collected_notices, collected_orders, state_machine
from tests.conftest import make_token
from tests.test_roll_expiry import _new_order, _now
from tests.test_team_invitations import _ok, _refusal

pytestmark = pytest.mark.asyncio(loop_scope="session")

PAYING = {"character_received": "Goldvault", "realm_received": "Draenor", "type": "payment"}
EU_HORDE = {"region": Region.EU, "faction": Faction.HORDE}


@pytest.fixture
async def apart(session_factory, test_app, admin_user, test_service):
    """An order of Bruno that Ana has not paid yet. Every request has its own connection."""
    names = {name: uuid.uuid4() for name in ("ana", "bruno", "boris")}
    roles = {"ana": ["customer"], "bruno": ["customer", "advertiser"], "boris": ["customer", "booster"]}
    order = _new_order(names["ana"], test_service.id, ends_in_seconds=None)
    order.status, order.advertiser_id, order.advertiser_commission_rate_bp = OrderStatus.PENDING, names["bruno"], 2000
    order.advertiser_collects, order.pay_to_character, order.pay_to_realm = True, "Brunobank", "Ragnaros"
    order_id, number, code, bank = order.id, order.order_number, order.verification_code, uuid.uuid4()
    async with session_factory() as session:
        people = {name: User(
            id=one, discord_id=f"9{uuid.uuid4().int % 10**17:017d}", discord_username=name.capitalize(), roles=roles[name],
            role=UserRole(roles[name][-1]), advertiser_tier=AdvertiserTier.SILVER, is_guild_member=True, is_available=True,
        ) for name, one in names.items()}
        session.add_all(people.values())
        await session.flush()
        session.add_all([
            order, GoldReceiver(character_name="Goldvault", character_realm="Draenor", **EU_HORDE),
            GoldReceiver(id=bank, character_name="Brunobank", character_realm="Ragnaros", advertiser_id=names["bruno"], **EU_HORDE),
        ])
        await session.commit()

    async def own_session():
        async with session_factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    test_app.dependency_overrides[get_db] = own_session

    def client(**headers) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=test_app), base_url="http://localhost", headers=headers)

    signed = {name: client(Authorization=f"Bearer {make_token(one.discord_id)}") for name, one in {**people, "admin": admin_user}.items()}

    class Apart(SimpleNamespace):
        async def set(self, **values) -> None:
            async with session_factory() as session:
                await session.execute(update(Order).where(Order.id == order_id).values(**values))
                await session.commit()

        async def read(self) -> Order:
            async with session_factory() as session:
                return await session.get(Order, order_id)

        async def ledger(self) -> list[tuple]:
            async with session_factory() as session:
                return [(kind.value, gold, "N/A" == realm) for kind, gold, realm in await session.execute(
                    select(Transaction.type, Transaction.gold_amount, Transaction.realm_received).where(Transaction.order_id == order_id)
                    .order_by(Transaction.created_at))]

        async def payouts(self) -> list[int]:
            async with session_factory() as session:
                return list(await session.scalars(select(AdvertiserPayment.amount).where(
                    AdvertiserPayment.advertiser_id == names["bruno"], AdvertiserPayment.status == "confirmed").order_by(AdvertiserPayment.created_at)))

        async def add(self, *rows) -> None:
            async with session_factory() as session:
                session.add_all(rows)
                await session.commit()

        async def another(self) -> tuple[uuid.UUID, str]:
            """A second order of the two of them, made after the first one. Nobody has paid it either."""
            other = _new_order(names["ana"], test_service.id, ends_in_seconds=None)
            other.status, other.advertiser_id, other.advertiser_commission_rate_bp = OrderStatus.PENDING, names["bruno"], 2000
            other.advertiser_collects, other.pay_to_character, other.pay_to_realm = True, "Brunobank", "Ragnaros"
            other.created_at = _now() + timedelta(minutes=1)
            made = other.id, other.order_number
            await self.add(other)
            return made

        async def heard(self, name: str) -> list[tuple[str, uuid.UUID | None]]:
            async with session_factory() as session:
                return [tuple(row) for row in await session.execute(
                    select(Notification.title, Notification.order_id).where(Notification.user_id == names[name]).order_by(Notification.created_at)
                )]

        @asynccontextmanager
        async def held(self, one: uuid.UUID = order_id):
            """Somebody else is changing that order."""
            async with session_factory() as holding:
                await holding.execute(select(Order.id).where(Order.id == one).with_for_update())
                yield
                await holding.rollback()

        async def minute(self) -> None:
            """The pass that goes through the orders that nobody has paid."""
            async with session_factory() as session:
                await main.run_payment_deadlines(session)

        async def while_it_changes(self, module, name: str, monkeypatch, first, second) -> tuple:
            """`first` stops inside `name`, with the row locked. `second` starts then, and waits for it."""
            original, inside, goes_on = getattr(module, name), asyncio.Event(), asyncio.Event()

            async def slow(*args, **kwargs):
                inside.set()
                await goes_on.wait()
                return await original(*args, **kwargs)

            monkeypatch.setattr(module, name, slow)
            one = asyncio.create_task(first())
            await asyncio.wait_for(inside.wait(), timeout=10)
            two = asyncio.create_task(second())
            done, _ = await asyncio.wait([two], timeout=0.6)
            goes_on.set()
            answers = await asyncio.wait_for(asyncio.gather(one, two), timeout=20)
            assert not done, "it did not wait for the row"
            return tuple(answers)

        def write(self, side: str, gold: int, given_by: str = "advertiser", before: int = 0):
            sent = {**PAYING, "gold_amount": gold, "payment_code": code, "given_by": given_by, "arrived_before": before, "order_number": number}
            if side == "web":
                return signed["admin"].post("/transactions", json=sent)
            return self.bot.post("/bot/transactions", json={**sent, "confirmed_by_discord_id": admin_user.discord_id})

        def decide(self, what: str):
            return signed["admin"].post(f"/admin/hand-overs/{number}", json={"what": what, "reason": "I looked"})

        async def one_after_the_other(self, first, second, *, whose: str = "order") -> tuple:
            """The two of them wait for the same row, in this order, and then it is free."""
            table, one = (Order, order_id) if whose == "order" else (User, names["bruno"])
            async with session_factory() as holding:
                await holding.execute(select(table.id).where(table.id == one).with_for_update(key_share=whose != "order"))
                tasks = []
                for do in (first, second):
                    tasks.append(asyncio.create_task(do()))
                    done, _ = await asyncio.wait(tasks, timeout=0.6)
                    assert not done, [task.exception() or task.result().text for task in done]
                await holding.rollback()
            return tuple(await asyncio.wait_for(asyncio.gather(*tasks), timeout=20))

    yield Apart(
        id=order_id, number=number, people=people, admin_user=admin_user, bank=bank, bot=client(**{"X-Bot-Key": get_settings().bot_api_key}),
        **signed,
    )
    for one in signed.values():
        await one.aclose()
    async with session_factory() as session:
        orders = list(await session.scalars(select(Order.id).where(Order.advertiser_id == names["bruno"])))
        await session.execute(delete(AuditLog))  # all of it: an event of gold that was undone names a row that is not there any more
        await session.execute(delete(Notification).where(or_(Notification.order_id.in_(orders), Notification.user_id.in_(names.values()))))
        await session.execute(delete(Notification).where(Notification.user_id == admin_user.id))
        for table in (AdvertiserPayment, ):
            await session.execute(delete(table).where(table.advertiser_id == names["bruno"]))
        for table in (Transaction, OrderBooster, OrderTransitionHistory):
            await session.execute(delete(table).where(table.order_id.in_(orders)))
        await session.execute(delete(Order).where(Order.id.in_(orders)))
        await session.execute(delete(GoldReceiver))
        await session.execute(delete(User).where(User.id.in_(names.values())))
        await session.commit()


@pytest.mark.parametrize("gold, ledger, payouts, status", [
    (80_000, [("payment", 80_000, False), ("payment", 20_000, True)], [20_000], OrderStatus.CONFIRMED),
    (40_000, [("payment", 40_000, False)], [], OrderStatus.PENDING),
], ids=["all of it", "a part"])
@pytest.mark.parametrize("sides", [("web", "discord"), ("discord", "web")], ids="-".join)
async def test_two_admins_who_write_down_the_same_gold(sides, gold, ledger, payouts, status, apart):
    first, second = await apart.one_after_the_other(*(lambda side=side: apart.write(side, gold) for side in sides))

    assert first.status_code == 200, first.text
    code, says = _refusal(second)
    assert code == 409 and "was written down a moment ago. Look at it again before you write more." in says
    order = await apart.read()
    assert (order.status, order.gold_paid) == (status, sum(gold for _, gold, _ in ledger))
    assert (await apart.ledger(), await apart.payouts()) == (ledger, payouts)


@pytest.mark.parametrize("first", ["the hand-over", "the customer"])
async def test_a_customer_who_cancels_while_it_is_handed_over(first, apart):
    """Confirmed, or cancelled with all of the gold to give back. Never with a part of it, and never both."""
    await apart.set(payment_submitted_at=_now())
    ways = [lambda: apart.write("web", 80_000), lambda: apart.ana.post(f"/orders/{apart.id}/cancel")]

    answers = await apart.one_after_the_other(*(ways if first == "the hand-over" else ways[::-1]))

    order = await apart.read()
    if first == "the hand-over":
        assert [one.status_code for one in answers] == [200, 400]
        assert (order.status, order.gold_paid, order.refund) == (OrderStatus.CONFIRMED, 100_000, None)
    else:
        assert [one.status_code for one in answers] == [200, 200], [one.text for one in answers]
        assert (order.status, order.refund["amount"]) == (OrderStatus.CANCELLED, 100_000)
    assert await apart.payouts() == [20_000]


@pytest.mark.parametrize("first", ["hand-over", "covered"])
async def test_the_platform_does_not_give_back_what_is_being_handed_over(first, apart):
    await apart.set(payment_submitted_at=_now(), status=OrderStatus.CANCELLED)
    ways = [lambda: apart.write("discord", 80_000), lambda: apart.decide("covered")]

    answers = await apart.one_after_the_other(*(ways if first == "hand-over" else ways[::-1]))

    assert [one.status_code for one in answers] == [200, 409], [one.text for one in answers]
    assert (await apart.read()).gold_paid == 100_000
    assert await apart.payouts() == [20_000 if first == "hand-over" else 100_000]


@pytest.mark.parametrize("first", ["refund", "undo"])
async def test_what_is_given_back_is_not_undone(first, apart):
    await apart.set(payment_submitted_at=_now(), status=OrderStatus.CANCELLED)
    await _ok(apart.write("web", 80_000))
    ways = [lambda: apart.admin.post(f"/orders/{apart.id}/refund/send", json={"amount": 100_000}), lambda: apart.decide("undo")]

    answers = await apart.one_after_the_other(*(ways if first == "refund" else ways[::-1]))

    assert [one.status_code for one in answers] == [200, 409], [one.text for one in answers]
    order = await apart.read()
    assert (order.refund_sent_at is not None, order.gold_paid) == ((True, 100_000) if first == "refund" else (False, 0))


@pytest.mark.parametrize("first", ["the booster", "undo"])
async def test_an_order_does_not_start_with_gold_that_was_taken_off(first, apart):
    await _ok(apart.write("web", 80_000))
    boris = apart.people["boris"].id
    await apart.add(OrderBooster(
        order_id=apart.id, booster_id=boris, role=BoosterRole.LEAD, status=OrderBoosterStatus.INVITED, invited_at=_now(),
        invitation_expires_at=_now() + timedelta(minutes=30),
    ))
    await apart.set(booster_id=boris)
    ways = [lambda: apart.boris.post(f"/orders/{apart.id}/accept-assignment"), lambda: apart.decide("undo")]

    starts, undone = (await apart.one_after_the_other(*(ways if first == "the booster" else ways[::-1])))[::1 if first == "the booster" else -1]

    order = await apart.read()
    if first == "the booster":
        assert (starts.status_code, undone.status_code) == (200, 409), (starts.text, undone.text)
        assert (order.status, order.gold_paid) == (OrderStatus.IN_PROGRESS, 100_000)
    else:
        assert undone.status_code == 200 and starts.status_code in (400, 409), (starts.text, undone.text)
        assert (order.status, order.gold_paid, await apart.ledger(), await apart.payouts()) == (OrderStatus.PENDING, 0, [], [])


def _says(apart):
    """The customer says that she paid her advertiser, on a page that told her to."""
    return apart.ana.post(f"/orders/{apart.id}/submit-payment", json={"paid_advertiser": True})


@pytest.mark.parametrize("first", ["the advertiser", "the deadline"])
async def test_the_gold_that_is_said_at_the_last_second(first, apart, monkeypatch):
    """Whoever comes first, the order says that its gold is with him: also if it was cancelled a moment before."""
    await apart.set(payment_due_at=_now() - timedelta(minutes=1))

    def says():
        return apart.bruno.post(f"/orders/{apart.id}/submit-payment")

    if first == "the advertiser":
        async with apart.held():
            saying = asyncio.create_task(says())
            await apart.minute()  # it leaves alone an order that somebody is changing
            assert not saying.done()
        await _ok(saying)
        await apart.minute()  # and then one whose gold is with somebody
    else:
        _, answer = await apart.while_it_changes(_settlement, "settle_cancellation", monkeypatch, apart.minute, says)
        assert answer.status_code == 200, answer.text

    order = await apart.read()
    assert order.status == (OrderStatus.PENDING if first == "the advertiser" else OrderStatus.CANCELLED)
    assert order.gold_with_advertiser and not order.gold_paid


@pytest.mark.parametrize("first", ["the customer", "the admin"])
async def test_a_customer_who_paid_whom_may_not_collect_any_more(first, apart, monkeypatch):
    """Her page said to pay him. The order is not one that nobody paid, and no admin looks for gold that is with him."""
    def takes():
        return apart.admin.delete(f"/admin/gold-receivers/{apart.bank}")

    if first == "the customer":
        async with apart.held():
            saying = asyncio.create_task(_says(apart))
            await _ok(takes())
            assert not saying.done() and (await apart.read()).advertiser_collects
        await _ok(saying)
        await apart.minute()
    else:
        answers = await apart.while_it_changes(collected_orders, "stop_collecting", monkeypatch, takes, lambda: _says(apart))
        assert [one.status_code for one in answers] == [200, 200], [one.text for one in answers]

    order = await apart.read()
    assert order.gold_with_advertiser and order.status == OrderStatus.PENDING
    assert (order.stopped_collecting_at is None) == (first == "the customer")


async def test_an_order_that_was_paid_since_it_was_listed_stays_with_its_advertiser(apart, monkeypatch):
    """The pass reads which ones nobody has paid, and she says it before that one is locked."""
    async def may_collect(*_):
        await _ok(_says(apart))
        return False

    monkeypatch.setattr(collected_orders, "may_collect", may_collect)
    await _ok(apart.admin.delete(f"/admin/gold-receivers/{apart.bank}"))

    order = await apart.read()
    assert order.gold_with_advertiser and order.stopped_collecting_at is None


MOVED = "Another Character Receives Your Gold"
WAYS = {
    "every minute": lambda apart: apart.minute(),
    "it is removed": lambda apart: _ok(apart.admin.delete(f"/admin/gold-receivers/{apart.bank}")),
    "it is turned off": lambda apart: _ok(apart.admin.patch(f"/admin/gold-receivers/{apart.bank}", json={"is_active": False})),
}


@pytest.mark.parametrize("busy", ["the last one", "the only one"])
@pytest.mark.parametrize("way", WAYS)
async def test_the_orders_that_went_to_an_admin_are_told_when_somebody_holds_another_one(way, busy, apart, session_factory):
    """They are saved already, and no other pass finds them again."""
    held, _ = await apart.another() if busy == "the last one" else (apart.id, None)
    if way == "every minute":
        async with session_factory() as session:
            await session.execute(update(GoldReceiver).where(GoldReceiver.id == apart.bank).values(is_active=False))
            await session.commit()

    async with apart.held(held):
        await WAYS[way](apart)

    moved = [apart.id] if busy == "the last one" else []
    assert await apart.heard("ana") == [(MOVED, one) for one in moved]
    his = [("An Admin Collects Your Order", one) for one in moved]
    assert await apart.heard("bruno") == his + ([] if way == "every minute" else [("You Cannot Collect Gold Now", None)])

    await apart.minute()  # nobody holds it now
    assert await apart.heard("ana") == [(MOVED, one) for one in [*moved, held]]


async def test_a_notice_that_fails_does_not_stop_the_others(apart, monkeypatch):
    other, _ = await apart.another()
    people = collected_notices._people

    async def fails_once(db, order):
        if order.id == apart.id:
            await db.execute(select(Order.id).where(Order.id == order.id))
            raise RuntimeError("it failed")
        return await people(db, order)

    monkeypatch.setattr(collected_notices, "_people", fails_once)

    await WAYS["it is turned off"](apart)

    assert await apart.heard("ana") == [(MOVED, other)]


async def test_the_same_gold_is_not_paid_back_twice(apart):
    await _ok(apart.write("web", 80_000))
    pays = lambda: apart.admin.post(  # noqa: E731
        "/advertiser-payments/paid-back", json={"advertiser_id": str(apart.people["bruno"].id), "amount": 15_000, "had": 20_000})

    first, second = await apart.one_after_the_other(pays, pays, whose="advertiser")

    assert first.status_code == 200, first.text
    assert _refusal(second) == (409, "Bruno has had 5,000g in all now, and not 20,000g. Look at it again before you write more.")
    assert await apart.payouts() == [20_000, -15_000]


@pytest.mark.parametrize("first", ["paid back", "the payout"])
async def test_gold_that_is_paid_back_while_a_payout_starts(first, apart):
    """Its order is completed, so what he brings is owed to him again. The payout counts it if it was written down before."""
    await _ok(apart.write("web", 80_000))
    await apart.set(status=OrderStatus.COMPLETED, completed_at=_now())
    bruno = str(apart.people["bruno"].id)
    ways = [
        lambda: apart.admin.post("/advertiser-payments/paid-back", json={"advertiser_id": bruno, "amount": 20_000, "had": 20_000}),
        lambda: apart.admin.post("/advertiser-payments/initiate", json={"advertiser_id": bruno, "amount": 20_000}),
    ]

    answers = await apart.one_after_the_other(*(ways if first == "paid back" else ways[::-1]), whose="advertiser")

    assert [one.status_code for one in answers] == ([200, 200] if first == "paid back" else [409, 200]), [one.text for one in answers]
    assert await apart.payouts() == [20_000, -20_000]


@pytest.mark.parametrize("first", ["paid back", "the payout"])
async def test_no_payout_starts_with_what_is_paid_back_of_an_order_that_goes_on(first, apart):
    await _ok(apart.write("web", 80_000))
    ways = [lambda: _pays_back(apart), lambda: apart.admin.post(
        "/advertiser-payments/initiate", json={"advertiser_id": str(apart.people["bruno"].id), "amount": 20_000})]

    answers = await apart.one_after_the_other(*(ways if first == "paid back" else ways[::-1]), whose="advertiser")

    assert [one.status_code for one in answers] == ([200, 409] if first == "paid back" else [409, 200]), [one.text for one in answers]
    assert await apart.payouts() == [20_000, -20_000]


def _pays_back(apart):
    return apart.admin.post("/advertiser-payments/paid-back", json={"advertiser_id": str(apart.people["bruno"].id), "amount": 20_000, "had": 20_000})


@pytest.mark.parametrize("first", ["the end", "paid back"])
async def test_gold_that_is_paid_back_while_its_order_is_completed(first, apart, monkeypatch):
    """Each of the two needs the order and its advertiser, and takes the order first. Both are saved, and he is owed the whole
    commission once."""
    await _ok(apart.write("web", 80_000))
    await apart.set(status=OrderStatus.IN_PROGRESS, booster_id=apart.people["boris"].id)

    def ends():
        return apart.admin.post(f"/orders/{apart.id}/complete")

    if first == "the end":  # it has the order, and is about to ask for its advertiser
        answers = await apart.while_it_changes(state_machine, "_lock_accounts", monkeypatch, ends, lambda: _pays_back(apart))
    else:  # it has its advertiser, and is about to write down of which order it is
        answers = await apart.while_it_changes(advertiser_payments, "_new_code", monkeypatch, lambda: _pays_back(apart), ends)

    assert [one.status_code for one in answers] == [200, 200], [one.text for one in answers]
    assert await apart.payouts() == [20_000, -20_000]
    earned = await _ok(apart.bruno.get("/advertiser/earnings"))
    assert (earned["unpaid"], earned["owes"]) == (20_000, 0)
