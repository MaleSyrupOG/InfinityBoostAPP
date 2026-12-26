"""/admin assign opens the order's ticket itself: the order check must not open another meanwhile."""
import asyncio
from types import SimpleNamespace

import pytest

from cogs.admin import AdminCog

NUMBER = "WOW-0001"


@pytest.fixture
def assign(fake_bot, fake_guild):
    """Run the command the way Discord does."""
    async def nothing(*args, **kwargs):
        return None

    async def run(booster):
        interaction = SimpleNamespace(
            guild=fake_guild,
            response=SimpleNamespace(defer=nothing),
            followup=SimpleNamespace(send=nothing),
        )
        await AdminCog.assign_booster.callback(AdminCog(fake_bot), interaction, NUMBER, booster)

    return run


@pytest.mark.parametrize("seen", ["waiting for its winner", "ready to start"])
async def test_the_order_check_opens_no_second_ticket(
    seen, assign, booster_cog, fake_api, fake_guild, make_order, booster_member, monkeypatch,
):
    waiting = seen == "waiting for its winner"
    order = make_order(
        status="confirmed", booster_id="b-1", booster_discord_id="111", pending_acceptance=waiting,
    )
    listed = {"confirmed": []}
    fake_api.responses["list_orders"] = lambda status=None, **kwargs: listed.get(status, [])
    fake_api.responses["get_order"] = order
    if waiting:
        listed["confirmed"] = [order]
        await booster_cog.check_orders_task.coro(booster_cog)
        listed["confirmed"] = []
    else:
        listed["confirmed"] = [order]  # read just before the command changed it
    create = fake_guild.create_text_channel
    creating, go_on = asyncio.Event(), asyncio.Event()

    async def slow_create(**kwargs):
        creating.set()
        await go_on.wait()
        return await create(**kwargs)

    monkeypatch.setattr(fake_guild, "create_text_channel", slow_create)
    command = asyncio.create_task(assign(booster_member))
    await creating.wait()
    fake_api.responses["get_order"] = {**order, "status": "in_progress", "pending_acceptance": False}
    check = asyncio.create_task(booster_cog.check_orders_task.coro(booster_cog))
    for _ in range(20):
        await asyncio.sleep(0)
    go_on.set()
    await asyncio.gather(command, check)

    assert [created["name"] for created in fake_guild.created] == ["order-wow-0001"]
