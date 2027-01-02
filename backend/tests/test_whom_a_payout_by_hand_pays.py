"""A payout by hand of an old order that names no booster says whom it pays, on the web and in Discord.

Covers:
- It is refused without a booster, or with somebody who is not one or cannot be the one of this order, and who gets the gold hears it
- The ledger, the Audit Log, Transactions and /admin payments keep who it was
- Nobody pays themselves, as in every other payout, and the owner can
- An order that has its booster asks for nothing, and only says no to another one
- It is only of an order that is completed, and all of them together are not more than what its boosters earn
- A seat of a raid run is not one of these: the boosters of its run are paid apart
"""

from __future__ import annotations

import pytest
from sqlalchemy import func, select, text

from app.config import get_settings
from app.models.audit import AuditLog
from app.models.order import Order, OrderStatus
from app.models.transaction import Transaction
from app.models.user import User, UserRole
from app.permissions import MANAGE_PAYMENTS, NOBODY_PAYS_THEMSELVES
from app.services import order_notices
from tests.test_friend_reward import account, bought, web  # noqa: F401  fixtures
from tests.test_payment_deadline import _migration_sql
from tests.test_raid_boosters import booster  # noqa: F401  a fixture
from tests.test_raid_prices import buy, new_raid, raid  # noqa: F401  fixtures
from tests.test_raid_runs import form, schedule  # noqa: F401  fixtures
from tests.test_raid_seats import at, buys, confirm, leo, reserved, seat_of, sent  # noqa: F401  fixtures
from tests.test_rates_and_rewards import saved  # noqa: F401  the tiers of a new database
from tests.test_team_invitations import _ok, _refusal, as_user, person  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

BOTH = pytest.mark.parametrize("side", ["web", "discord"])
NOBODY = "This order names no booster: say which one this payout is for."
NOT_ONE = "Say a booster of the website: this payout is for whoever did the order."
NOT_OF_THIS = "Say who did the order: its customer and its advertiser cannot be its booster."


@pytest.fixture
async def old(bought, customer_user) -> Order:  # noqa: F811
    """Completed when an order did not have to name anybody."""
    return await bought(customer_user, 100_000, booster_id=None, status=OrderStatus.COMPLETED)


@pytest.fixture
async def boris(person) -> User:  # noqa: F811
    return await person("Boris")


@pytest.fixture
def pays(as_user, bot_client, admin_user):  # noqa: F811
    def send(side: str, order: Order, booster: User | str | None = None, who: User | None = None, gold: int = 65_000, before: int = 0):
        gold = {
            "order_number": order.order_number, "gold_amount": gold, "type": "payout", "character_received": "Someone", "realm_received": "Draenor",
            "arrived_before": before,
            **({"booster_discord_id": booster if isinstance(booster, str) else booster.discord_id} if booster else {}),
        }
        who = who or admin_user
        if side == "web":
            return as_user(who).post("/transactions", json=gold)
        return bot_client.post("/bot/transactions", json={**gold, "confirmed_by_discord_id": who.discord_id})
    return send


@pytest.fixture
def heard(monkeypatch) -> list:
    """What the bot is asked to tell."""
    told = []

    async def tell(what, body, **_):
        told.append((what, body["booster_discord_id"]))

    monkeypatch.setattr(order_notices, "tell_bot", tell)
    return told


async def _written(db_session, order: Order) -> list[Transaction]:
    return list(await db_session.scalars(select(Transaction).where(Transaction.order_id == order.id)))


@BOTH
async def test_it_is_refused_without_a_booster(side, pays, old, customer_user, heard, db_session):
    assert _refusal(await pays(side, old)) == (400, NOBODY)
    assert _refusal(await pays(side, old, customer_user)) == (400, NOT_ONE)
    assert _refusal(await pays(side, old, "900000000000999999")) == (400, NOT_ONE)
    assert (await _written(db_session, old), heard) == ([], [])


@BOTH
@pytest.mark.parametrize("which", ["customer_id", "advertiser_id"])
async def test_who_bought_it_or_brought_it_did_not_do_it(side, which, pays, old, boris, db_session):
    """They are boosters too, as when an admin assigns one."""
    setattr(old, which, boris.id)
    await db_session.commit()

    assert _refusal(await pays(side, old, boris)) == (400, NOT_OF_THIS)
    assert await _written(db_session, old) == []


@BOTH
async def test_who_gets_it_is_kept_and_hears_it(side, pays, old, boris, heard, admin_client, bot_client, db_session):
    await _ok(pays(side, old, boris))

    paid, = await _written(db_session, old)
    assert (paid.booster_id, paid.gold_amount, paid.character_received) == (boris.id, 65_000, "Someone")
    assert heard == [("booster-payout", boris.discord_id)]
    entry = await db_session.scalar(select(AuditLog).where(AuditLog.resource_id == str(paid.id)))
    assert (entry.action, entry.details["booster_name"]) == ("payout_made", "Boris")
    listed, = (await _ok(admin_client.get("/transactions", params={"order_id": str(old.id)})))["transactions"]
    in_discord, = (await _ok(bot_client.get(f"/bot/transactions/{old.order_number}")))["transactions"]
    assert [one["booster_discord_username"] for one in (listed, in_discord)] == ["Boris"] * 2


@BOTH
async def test_who_did_it_can_have_left_the_boosters(side, pays, old, person, db_session):  # noqa: F811
    gone = await person("Gone", "customer", role=UserRole.CUSTOMER, total_completed=3)

    await _ok(pays(side, old, gone))

    assert [paid.booster_id for paid in await _written(db_session, old)] == [gone.id]


@BOTH
async def test_nobody_names_themselves(side, pays, old, person, monkeypatch, db_session):  # noqa: F811
    goldie = await person(
        "Goldie", "booster", "admin", role=UserRole.ADMIN, admin_permissions=[MANAGE_PAYMENTS], discord_id="912345678901234567")

    assert _refusal(await pays(side, old, goldie, who=goldie)) == (403, NOBODY_PAYS_THEMSELVES)
    assert await _written(db_session, old) == []

    monkeypatch.setattr(get_settings(), "owner_discord_id", goldie.discord_id)
    await _ok(pays(side, old, goldie, who=goldie))


@BOTH
async def test_an_order_with_its_booster_asks_for_nothing(side, pays, bought, customer_user, booster_user, boris, heard, db_session):  # noqa: F811
    order = await bought(customer_user, 100_000, status=OrderStatus.COMPLETED)

    await _ok(pays(side, order, gold=40_000))
    await _ok(pays(side, order, booster_user, gold=25_000, before=40_000))
    assert _refusal(await pays(side, order, boris, before=65_000)) == (409, "This order has its booster, and a payout of it is theirs: TestBooster.")

    # The order says who it is, and the ledger as before
    assert [paid.booster_id for paid in await _written(db_session, order)] == [None, None]
    assert heard == [("booster-payout", booster_user.discord_id)] * 2


@BOTH
@pytest.mark.parametrize("status", [
    OrderStatus.PENDING, OrderStatus.CONFIRMED, OrderStatus.ROLLING, OrderStatus.IN_PROGRESS, OrderStatus.CANCELLED], ids=lambda one: one.value)
async def test_only_an_order_that_is_completed_is_paid(side, status, pays, bought, customer_user, boris, db_session):  # noqa: F811
    order = await bought(customer_user, 100_000, booster_id=None, status=status)

    refused = await pays(side, order, boris)

    why = "Use the customer refund flow for cancelled orders." if status == OrderStatus.CANCELLED else (
        f"Nobody is paid for this order yet: it is {status.value.replace('_', ' ')}. Its booster is paid once it is completed.")
    assert _refusal(refused) == (409, why)
    assert await _written(db_session, order) == []


@BOTH
async def test_all_of_them_are_what_its_booster_earns(side, pays, old, boris, db_session):
    most = "Its boosters earn 65,000g, and {}. A payout cannot be of more than that."

    assert _refusal(await pays(side, old, boris, gold=65_001)) == (409, most.format("nobody has written any down"))
    await _ok(pays(side, old, boris, gold=60_000))
    assert _refusal(await pays(side, old, boris, gold=5_001, before=60_000)) == (409, most.format("60,000g is written down already"))
    await _ok(pays(side, old, boris, gold=5_000, before=60_000))
    assert [paid.gold_amount for paid in await _written(db_session, old)] == [60_000, 5_000]


async def test_what_the_command_says_that_its_booster_earns_is_what_can_be_written(pays, bought, customer_user, booster_user, bot_client):  # noqa: F811
    """Of an old order that was paid in part with a balance too: its booster earns their part of all of it."""
    order = await bought(customer_user, 80_000, status=OrderStatus.COMPLETED, loyalty_balance_used=15_000, affiliate_balance_used=5_000)

    ledger = await _ok(bot_client.get(f"/bot/transactions/{order.order_number}"))

    assert ledger["boosters_earn"] == 65_000
    refused = await pays("discord", order, gold=ledger["boosters_earn"] + 1)
    assert _refusal(refused) == (409, "Its boosters earn 65,000g, and nobody has written any down. A payout cannot be of more than that.")
    await _ok(pays("discord", order, gold=ledger["boosters_earn"]))


async def test_an_old_team_without_its_places_is_paid_all_of_it(pays, bought, customer_user, boris, db_session):  # noqa: F811
    """What each one earns, for all of them: nobody knows who they were. The web writes it: the command is for one booster."""
    order = await bought(customer_user, 100_000, booster_id=None, status=OrderStatus.COMPLETED, required_boosters=2, loyalty_balance_used=20_000)

    await _ok(pays("web", order, boris, gold=78_000))

    assert _refusal(await pays("web", order, boris, gold=1, before=78_000))[0] == 409


@BOTH
async def test_a_seat_of_a_run_is_not_paid_like_this(side, pays, schedule, leo, reserved, boris, db_session):  # noqa: F811
    run = await schedule()
    order = await reserved(leo, run)

    assert _refusal(await pays(side, order, boris)) == (
        409, f"This order is a seat of {run['name']}. Booster Payouts pays its boosters, once the run is closed")
    assert await db_session.scalar(select(func.count(Transaction.id)).where(
        Transaction.order_id == order.id, Transaction.type == "PAYOUT")) == 0


async def test_the_migration_goes_back_and_forth(pays, old, boris, db_session):
    name = "080_who_a_payout_pays"
    await _ok(pays("web", old, boris))

    await db_session.execute(text(_migration_sql(name, "DOWNGRADE")))
    await db_session.execute(text(_migration_sql(name, "UPGRADE")))

    assert (await db_session.execute(text("SELECT gold_amount, booster_id FROM transactions"))).all() == [(65_000, None)]
    assert _migration_sql(name, "down_revision") == "079_raid_night"
