"""/admin assign names the booster of an order and opens its ticket."""
import asyncio
from types import SimpleNamespace

import pytest

from cogs.admin import AdminCog

NUMBER = "WOW-0001"


@pytest.fixture
def assign(fake_bot, fake_guild):
    """Run the command the way Discord does. Tells what the bot answered."""
    async def run(booster):
        said = []

        async def defer(*args, **kwargs):
            return None

        async def send(content=None, **kwargs):
            # Only the admin reads a refusal.
            assert kwargs.get("ephemeral", False) is ("embed" not in kwargs)
            said.append(content or kwargs["embed"].description)

        async def delete():  # the wait that everybody sees
            return None

        interaction = SimpleNamespace(
            guild=fake_guild, user=SimpleNamespace(id=888), delete_original_response=delete,
            response=SimpleNamespace(defer=defer),
            followup=SimpleNamespace(send=send),
        )
        await AdminCog.assign_booster.callback(AdminCog(fake_bot), interaction, NUMBER, booster)
        return said

    return run


@pytest.mark.parametrize("seen", ["waiting for its winner", "ready to start"])
async def test_the_order_check_opens_no_second_ticket(
    seen, assign, booster_cog, fake_api, fake_guild, make_order, booster_member, monkeypatch,
):
    # The command opens it: the order check must not open another meanwhile.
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

    def named(*args):
        fake_api.responses["get_order"] = {**order, "status": "in_progress", "pending_acceptance": False}
        return {"success": True}

    fake_api.responses["assign_booster"] = named
    monkeypatch.setattr(fake_guild, "create_text_channel", slow_create)
    command = asyncio.create_task(assign(booster_member))
    await creating.wait()
    check = asyncio.create_task(booster_cog.check_orders_task.coro(booster_cog))
    for _ in range(20):
        await asyncio.sleep(0)
    go_on.set()
    await asyncio.gather(command, check)

    assert [created["name"] for created in fake_guild.created] == ["order-wow-0001"]


@pytest.mark.parametrize("status, sent", [("confirmed", "in_progress"), ("rolling", "rolling"), ("pending", "pending")])
async def test_the_booster_is_sent_with_the_status_of_the_order(
    status, sent, assign, booster_cog, fake_api, fake_guild, make_order, booster_member,
):
    fake_api.responses["get_order"] = make_order(status=status)

    def named(*args):  # the API starts what is paid
        fake_api.responses["get_order"] = make_order(
            status="pending" if status == "pending" else "in_progress", booster_discord_id="111",
        )
        return {"success": True}
    fake_api.responses["assign_booster"] = named

    said = await assign(booster_member)

    assert fake_api.called("assign_booster") == [((NUMBER, "111", sent, 888), {})]
    assert said == ["**Ana** has been assigned to order **WOW-0001**."]
    if status == "pending":  # its ticket waits for the payment: test_one_ticket.py
        assert fake_guild.created == [] and fake_api.called("update_order") == []
    else:
        ticket = fake_guild.created[0]["channel"]
        assert fake_api.called("update_order") == [((NUMBER, {"discord_channel_id": str(ticket.id)}), {})]


@pytest.mark.parametrize("answer, said", [
    ({"error": "Cannot assign a booster whose account is suspended"},
     "Cannot assign a booster whose account is suspended"),
    (None, "The server does not answer, so order **WOW-0001** may have its booster already. See `/admin orders` before you try again."),
], ids=["refused", "no answer"])
async def test_the_admin_reads_why_the_booster_was_refused(
    answer, said, assign, fake_api, fake_guild, make_order, booster_member, customer_member,
):
    fake_api.responses["get_order"] = make_order(status="confirmed")
    fake_api.responses["assign_booster"] = answer

    assert await assign(booster_member) == [said]

    assert fake_guild.created == [] and booster_member.dms == [] and customer_member.dms == []
