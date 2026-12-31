"""What an advertiser earns is told by the API, in every command: it knows their tier and what each order saved."""
import asyncio
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from api_client import BackendAPIClient
from cogs.advertiser import Advertiser, BookOrderModal
from cogs.applications import AdvertiserApplicationsCog, _booster_guide
from cogs.utilities import UtilitiesCog
from config import Config
from shared_api import SharedAPIClient
from tests.fakes import FakeMember, FakeReply, FakeRole, embed_fields
from tests.test_who_does_what import backend  # noqa: F401  a fixture

NUMBER, ADVERTISER_ROLE = "WOW-0001", 70
COGS = Path(__file__).resolve().parents[1] / "cogs"
RATES = {"advertiser_rates": [
    {"tier": tier.lower(), "name": tier, "rate_display": rate, "how_to_reach": "x"}
    for tier, rate in (("Bronze", "15%"), ("Silver", "20%"), ("Diamond", "32%"))
]}


@pytest.fixture
def seller(fake_guild, fake_bot, monkeypatch):
    monkeypatch.setattr(Config, "ADVERTISER_ROLE_ID", ADVERTISER_ROLE)
    monkeypatch.setattr(Config, "ADMIN_ROLE_ID", 40)
    return FakeMember(111, "Ana", role_ids=(ADVERTISER_ROLE,))


@pytest.fixture
def ask(seller, fake_guild):
    """Runs a command or sends a form as the advertiser. What they read: a text or an embed."""
    async def run(call, *args):
        said = []

        async def answer(content=None, *, ephemeral=False, **kwargs):
            assert ephemeral
            said.append(content or kwargs["embed"])

        async def defer(*, ephemeral=False):
            assert ephemeral

        await call(*args, SimpleNamespace(
            user=seller, guild=fake_guild, followup=SimpleNamespace(send=answer),
            response=SimpleNamespace(defer=defer, send_message=answer),
        ))
        [only] = said
        return only
    return run


def test_no_command_has_a_rate_of_its_own():
    fixed = re.compile(r"current_rate\"?, 0\.|ad_rate|the more you sell")

    assert [path.name for path in COGS.glob("*.py") if fixed.search(path.read_text(encoding="utf-8"))] == []


@pytest.fixture
def book(ask, backend, fake_bot):  # noqa: F811
    """Send the form of /book-order. Returns what whoever books it reads."""
    async def send(**made):
        backend.answers["post", "/bot/orders"] = (200, {"order_number": NUMBER, "total_gold": 500000, **made})
        form = BookOrderModal(SimpleNamespace(api=fake_bot.shared_api, bot=fake_bot))
        for name, value in {
            "customer_discord_id": "222", "service_description": "A raid", "character_info": "Thrall - Draenor (EU/Horde)", "total_gold": "500000",
            "notes": "",
        }.items():
            getattr(form, name)._value = value
        return await ask(form.on_submit)
    return send


async def test_a_booked_order_says_the_cut_that_it_saved(book, backend):  # noqa: F811
    embed = await book(advertiser_cut=160000, commission_rate_display="32%")

    assert embed_fields(embed)["Commission"] == "160,000g (32%)"
    # Here nobody opens tickets, and the backend hears it.
    assert [path for _, path, _ in backend.asked] == ["/bot/orders", f"/bot/orders/{NUMBER}/no-ticket"]


@pytest.mark.parametrize("roles, is_advertiser", [((ADVERTISER_ROLE,), True), ((40,), False), ((40, ADVERTISER_ROLE), True)], ids=str)
async def test_the_api_hears_if_whoever_books_is_an_advertiser(roles, is_advertiser, book, backend, seller):  # noqa: F811
    """/book-order lets an admin in too, and their account on the website can say nothing of it: there may be none."""
    seller.roles = [FakeRole(role) for role in roles]

    await book(advertiser_cut=1, commission_rate_display="15%")

    (_, _, sent), *_ = backend.asked
    assert (sent["advertiser_discord_id"], sent["is_advertiser"]) == ("111", is_advertiser)


async def test_an_admin_who_books_an_order_reads_no_commission(book):
    """They book it for the platform: it is not that they get 0g of it."""
    fields = embed_fields(await book(advertiser_cut=0, commission_rate_display=None))

    assert "Commission" not in fields and fields["Order Number"] == NUMBER


async def test_my_orders_say_the_commission_of_each_one_and_if_it_was_paid(ask, backend, fake_bot):  # noqa: F811
    order = {"service_name": "A raid", "status": "pending", "total_gold": 100000}
    backend.answers["get", "/bot/advertiser/orders/111"] = (200, {"orders": [
        {**order, "order_number": "WOW-0002", "advertiser_cut": 15000, "commission_rate_display": "15%", "commission_state": "not_done", "commission_paid": 0},
        {**order, "order_number": "WOW-0001", "advertiser_cut": 38000, "commission_rate_display": "38%", "commission_state": "paid", "commission_paid": 38000},
        {**order, "order_number": "WOW-0004", "advertiser_cut": 20000, "commission_rate_display": "20%", "commission_state": "waiting", "commission_paid": 5000},
        {**order, "order_number": "WOW-0003", "status": "cancelled", "advertiser_cut": 0, "commission_rate_display": "15%", "commission_state": None, "commission_paid": 0},
    ]})

    embed = await ask(Advertiser.my_ad_orders.callback, Advertiser(fake_bot))
    assert embed.fields[-1].value == "All of them are in [My Orders](https://app.test/advertiser/orders)"

    assert [field.value.splitlines()[2] for field in embed.fields[:-1]] == [
        "Total: 100,000g | Commission: 15,000g (15%) · Not done yet", "Total: 100,000g | Commission: 38,000g (38%) · Paid",
        "Total: 100,000g | Commission: 20,000g (20%) · Waiting to be paid, and 5,000g of it is paid", "Total: 100,000g | Commission: 0g",
    ]


@pytest.mark.parametrize("above, said", [
    ({"name": "Silver", "rate_display": "20%", "how_to_reach": "10 completed orders in 30 days, with a completion rate of 80%", "what_counts": "Orders of 10,000g or more count"},
     "Silver (20%): 10 completed orders in 30 days, with a completion rate of 80%. Orders of 10,000g or more count"),
    (None, None),
], ids=["another tier", "no other"])
async def test_my_earnings_say_the_tier_and_how_to_go_up(ask, backend, fake_bot, above, said):  # noqa: F811
    backend.answers["get", "/bot/advertiser/earnings/111"] = (200, {
        "total_orders": 3, "completed_orders": 1, "commissions": {"not_done": 20000, "waiting": 15000, "paid": 3000}, "unpaid": 15000,
        "current_tier": "Bronze", "current_rate_display": "15%", "next_tier": above,
    })

    fields = embed_fields(await ask(Advertiser.ad_earnings.callback, Advertiser(fake_bot)))

    # The three states of a commission, with the names of the web
    assert [fields[name] for name in ("Not done yet", "Waiting to be paid", "Paid")] == ["20,000g", "15,000g", "3,000g"]
    assert not {"Pending", "Unpaid", "Total Earnings"} & fields.keys()
    assert fields["Your Rate"] == "15% of the gold paid (Bronze)"
    assert fields.get("Next Tier") == said


async def _apply(ask, fake_bot):
    fake_bot.applications_api = SimpleNamespace(applications_of=_nothing)
    cog = AdvertiserApplicationsCog(fake_bot)

    async def command(interaction):
        interaction.followup.send = _without_view(interaction.followup.send)
        await AdvertiserApplicationsCog.apply_advertiser.callback(cog, interaction)
    return embed_fields(await ask(command))["What You Earn"]


def _without_view(send):
    async def answer(*, view, **kwargs):
        await send(**kwargs)
    return answer


async def _nothing(discord_id):
    return {kind: {"state": "open", "applied_at": None, "answered_at": None} for kind in ("booster", "advertiser")}


async def _recruit(ask, fake_bot):
    cog = SimpleNamespace(api=fake_bot.shared_api)

    async def command(interaction):
        await UtilitiesCog.recruit.callback(cog, interaction, SimpleNamespace(value="advertiser"))
    return await ask(command)


@pytest.mark.parametrize("said_by", [_apply, _recruit], ids=["/apply-advertiser", "/recruit"])
@pytest.mark.parametrize("config, says", [
    ((200, RATES), "Bronze 15%, Silver 20%, Diamond 32%"), ((500, {}), None), (None, None),
], ids=["with rates", "error", "no connection"])
async def test_who_may_become_an_advertiser_reads_the_rates_of_now(ask, backend, fake_bot, said_by, config, says):  # noqa: F811
    backend.answers["get", "/config"] = config

    text = await said_by(ask, fake_bot)

    assert ("commission" if said_by is _recruit else "of the gold paid for each order that you book") in text and ("%" in text) == bool(says)
    assert says is None or says in text


async def test_the_application_does_not_wait_for_rates_that_take_long(ask, fake_bot):
    """Discord waits three seconds for the first answer, and this one can be given without them."""
    stop = asyncio.Event()

    async def slow(request):
        await stop.wait()
        return web.json_response(RATES)
    api = web.Application()
    api.router.add_get("/config", slow)
    async with TestServer(api) as server:
        client = BackendAPIClient(str(server.make_url("/")), "test-key")
        await client.start()
        fake_bot.api_client, fake_bot.shared_api = client, SharedAPIClient(fake_bot)
        try:
            text = await asyncio.wait_for(_apply(ask, fake_bot), 2.5)
        finally:
            stop.set()
            await client.close()

    assert "of the gold paid for each order that you book" in text and "%" not in text


async def test_the_welcome_of_a_booster_waits_for_the_rate(fake_bot):
    """It is sent once, and nothing hurries it: only the form goes on without the figure."""
    asked = []

    def get(url, **limits):
        asked.append((url, limits))
        return FakeReply(200, {"booster_earnings_rate": 0.65})
    fake_bot.api_client = SimpleNamespace(session=SimpleNamespace(get=get))

    guide = await _booster_guide(SharedAPIClient(fake_bot))

    assert "you earn 65% of the price" in embed_fields(guide)["Getting Started"] and asked == [("/config", {})]
