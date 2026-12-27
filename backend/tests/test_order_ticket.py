"""The channel of an order in Discord. The bot saves it, and takes it off when it deletes the channel."""

import pytest

from tests.test_order_price import _order

pytestmark = pytest.mark.asyncio(loop_scope="session")

CHANNEL = "900000000000000123"


async def test_the_bot_takes_off_the_ticket_that_it_deleted(bot_client, customer_client, test_service):
    """Without it, every pass of the bot looked for a channel that is not there."""
    number = (await _order(customer_client, test_service)).json()["order_number"]
    path = f"/bot/orders/{number}"

    async def saved(change: dict) -> str | None:
        answer = await bot_client.patch(path, json=change)
        assert answer.status_code == 200, answer.text
        return (await bot_client.get(path)).json()["discord_channel_id"]

    assert await saved({"discord_channel_id": CHANNEL}) == CHANNEL
    assert await saved({"notes": "Another change says nothing of the ticket"}) == CHANNEL
    assert await saved({"discord_channel_id": None}) is None


async def test_an_order_keeps_the_ticket_it_got_while_the_bot_deleted_another(bot_client, customer_client, test_service):
    """The bot warns and waits before it deletes the ticket of a payment. An admin can assign a booster meanwhile."""
    path = f"/bot/orders/{(await _order(customer_client, test_service)).json()['order_number']}"
    of_the_payment, of_the_booster = CHANNEL, "900000000000000124"

    async def after(change: dict) -> str | None:
        answer = await bot_client.patch(path, json=change)
        assert answer.status_code == 200, answer.text
        return (await bot_client.get(path)).json()["discord_channel_id"]

    await after({"discord_channel_id": of_the_payment})
    await after({"discord_channel_id": of_the_booster})
    assert await after({"discord_channel_id": None, "deleted_channel_id": of_the_payment}) == of_the_booster
    assert await after({"discord_channel_id": None, "deleted_channel_id": of_the_booster}) is None
    assert await after({"discord_channel_id": None, "deleted_channel_id": of_the_booster}) is None
