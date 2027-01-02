"""The role somebody rolls with: required, stored, and said wherever a roll is, on the web and in Discord."""
import ast
from pathlib import Path
from typing import get_args

import pytest
from sqlalchemy import event, select, text

from app.config import get_settings
from app.models.order import BoosterRole, OrderRoll
from app.schemas.user import GameRole
from app.services import roll_service
from tests.test_roll_expiry import _roll, _rolling_order

MIGRATION = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "054_order_roll_role.py"
ROUTES = ("web", "bot")
ROLES = ("tank", "healer", "mdps", "rdps")


@pytest.fixture
def press(booster_client, bot_client, booster_user):
    """The same booster rolls on the web or in Discord. `body` is what comes next to who they are."""
    async def request(route: str, order, body: dict):
        if route == "web":
            return await booster_client.post(f"/orders/{order.id}/roll", json=body)
        return await bot_client.post(
            f"/bot/orders/{order.order_number}/roll", json={"discord_id": booster_user.discord_id, **body},
        )
    return request


async def _stored(db_session, order) -> list[str | None]:
    return list(await db_session.scalars(select(OrderRoll.role).where(OrderRoll.order_id == order.id)))


@pytest.mark.parametrize("required_boosters", [1, 4], ids=["solo", "team leader"])
@pytest.mark.parametrize("body", [
    {}, {"role": None}, {"role": ""}, {"role": "lead"}, {"role": "dps"}, {"role": "Tank"}, {"role": 1},
    {"metadata": {"role": "tank"}},
], ids=["missing", "null", "empty", "lead", "dps", "label", "number", "old metadata"])
@pytest.mark.parametrize("route", ROUTES)
async def test_nobody_rolls_without_one_of_the_four_roles(
    route, body, required_boosters, press, db_session, customer_user, test_service,
):
    order = await _rolling_order(
        db_session, customer_user.id, test_service.id, ends_in_seconds=3600, required_boosters=required_boosters,
    )
    deadline = order.roll_ends_at

    resp = await press(route, order, body)

    assert resp.status_code == 422, resp.text
    assert await _stored(db_session, order) == []
    await db_session.refresh(order)
    assert order.roll_ends_at == deadline  # the countdown did not start


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("route", ROUTES)
async def test_the_role_is_stored_with_the_roll(route, role, press, db_session, customer_user, test_service):
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=3600)

    resp = await press(route, order, {"role": role})

    assert resp.status_code == 200, resp.text
    assert await _stored(db_session, order) == [role]


# Every answer that has rolls: how it is asked for, and the rolls and the winner in it.
ANSWERS = {
    "answer to a roll, web": ("roll-web", "current_rolls"),
    "answer to a roll, bot": ("roll-bot", "all_rolls"),
    "rolls, web": ("rolls-web", None),
    "rolls, bot": ("rolls-bot", "rolls"),
    "end of a roll, web": ("end-web", "all_rolls"),
    "end of a roll, bot": ("end-bot", "all_rolls"),
    "state for Discord": ("state", "rolls"),
}


@pytest.mark.parametrize("asked, key", ANSWERS.values(), ids=ANSWERS)
async def test_everything_that_returns_rolls_says_the_role(
    asked, key, press, db_session, admin_client, booster_client, bot_client,
    customer_user, booster2_user, test_service,
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=3600)
    # Made before there were roles: it has none, and it comes last.
    await _roll(db_session, order, booster2_user, 0)
    path, botpath = f"/orders/{order.id}", f"/bot/orders/{order.order_number}"

    rolled = await press("bot" if asked == "roll-bot" else "web", order, {"role": "rdps"})
    answer = rolled.json()
    if asked == "rolls-web":
        answer = (await booster_client.get(path + "/rolls")).json()
    elif asked == "rolls-bot":
        answer = (await bot_client.get(botpath + "/rolls")).json()
    elif asked == "end-web":
        answer = (await admin_client.post(path + "/end-roll")).json()
    elif asked == "end-bot":
        answer = (await bot_client.post(botpath + "/end-roll")).json()
    elif asked == "state":
        answer = await roll_service.roll_state(db_session, order)

    rolls = answer[key] if key else answer
    assert [roll["role"] for roll in rolls] == ["rdps", None]
    if asked == "end-bot":
        assert answer["winner"]["role"] == "rdps"


async def test_the_winner_keeps_the_role_after_the_round(
    press, db_session, bot_client, customer_user, test_service,
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=3600)
    await press("web", order, {"role": "healer"})
    botpath = f"/bot/orders/{order.order_number}"
    assert (await bot_client.post(botpath + "/end-roll")).status_code == 200

    state = (await bot_client.get(botpath + "/rolls")).json()

    assert state["closed"] and state["winner"]["role"] == "healer"


@pytest.mark.parametrize("first, second", [ROUTES, ROUTES[::-1]], ids=["web then bot", "bot then web"])
async def test_another_button_is_not_another_roll(
    first, second, press, db_session, customer_user, test_service,
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=3600)
    assert (await press(first, order, {"role": "tank"})).status_code == 200

    again = await press(second, order, {"role": "healer"})

    assert (again.status_code, again.json()["detail"]) == (400, "You have already rolled on this order")
    assert await _stored(db_session, order) == ["tank"]


@pytest.mark.parametrize("route", ROUTES)
async def test_the_order_is_locked_before_looking_at_who_rolled(
    route, press, db_engine, db_session, customer_user, test_service,
):
    """Nothing else stops two clicks at once: the table accepts two rolls of the same booster."""
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=3600)
    steps = []

    def record(conn, cursor, statement, parameters, context, executemany):
        if "FROM orders" in statement and "FOR UPDATE" in statement:
            steps.append("lock")
        elif "INSERT INTO order_rolls" in statement:
            steps.append("roll")
        elif "FROM order_rolls" in statement:
            steps.append("look")

    event.listen(db_engine.sync_engine, "before_cursor_execute", record)
    try:
        resp = await press(route, order, {"role": "tank"})
    finally:
        event.remove(db_engine.sync_engine, "before_cursor_execute", record)

    assert resp.status_code == 200, resp.text
    assert steps[:3] == ["lock", "look", "roll"]


@pytest.mark.parametrize("bought_in_discord", [False, True], ids=["no account", "account of a customer"])
async def test_whoever_never_signed_in_is_sent_to_the_website(
    bought_in_discord, bot_client, db_session, customer_user, test_service,
):
    """They have the role in the Discord server. Here they have no account, or the one that the bot opened for an order."""
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=3600)
    who = {"discord_id": "987654321098765432"}
    if bought_in_discord:
        opened = await bot_client.post(f"/bot/users/{who['discord_id']}/referral", json={"discord_username": "Newcomer"})
        assert opened.status_code == 200, opened.text

    resp = await bot_client.post(f"/bot/orders/{order.order_number}/roll", json={**who, "role": "tank"})

    there = f"with Discord at {get_settings().frontend_url}, then click your role again."
    assert (resp.status_code, resp.json()["detail"]) == (
        (403, f"Only boosters can roll on orders. If you are one, sign in {there}") if bought_in_discord
        else (404, f"Sign in once {there}")
    )
    assert await _stored(db_session, order) == []


def test_the_roles_of_a_request_are_those_of_the_database():
    """An invitation from Discord and the template of an order are checked against the second."""
    assert {*get_args(GameRole), "lead"} == {role.value for role in BoosterRole}


def _in_migration(name: str):
    """A constant of the migration, read without importing it (see test_total_completed.py)."""
    for node in ast.parse(MIGRATION.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(getattr(target, "id", None) == name for target in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{name} not found in the migration")


async def test_the_migration_leaves_the_rolls_of_before_without_a_role(
    db_session, customer_user, booster_user, booster2_user, test_service,
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=3600)
    order_id = order.id
    await _roll(db_session, order, booster_user, 50)
    await db_session.execute(text(_in_migration("DROP_ROLE")))

    await db_session.execute(text(_in_migration("ADD_ROLE")))

    assert await _stored(db_session, order) == [None]
    db_session.add(OrderRoll(order_id=order_id, booster_id=booster2_user.id, roll_value=20, role="healer"))
    await db_session.commit()
    assert sorted(await _stored(db_session, order), key=str) == [None, "healer"]


def test_the_migration_comes_after_the_last_one():
    assert _in_migration("down_revision") == "053_scheduled_payment_due_at"
    others = [f.read_text(encoding="utf-8") for f in MIGRATION.parent.glob("*.py") if f != MIGRATION]
    assert not any('down_revision = "053_scheduled_payment_due_at"' in other for other in others)
