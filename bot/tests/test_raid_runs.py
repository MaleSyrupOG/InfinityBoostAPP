"""The runs of a raid in Discord: a message for each one in its channel, /raids, and the raids in every list of services.

Covers:
- What the message of a run says, with its times on the clock of whoever reads and "Coming soon" in the place of its button
- It is posted once, edited only when something of it changes, and it says how the run ended, also after a restart, a message
  that somebody deleted or an API that fails in the middle
- The notice of the backend is the fast way, and the pass of every 15 seconds finds whatever it missed
- A raid says "from" wherever a service has its price, and /order and /schedule lead to its runs
"""
import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import pytest
from discord.ext import tasks

import looks
import webhook_handlers
from cogs.macro_export import MacroExportCog
from cogs.orders import OrdersCog
from cogs.raids import RaidsCog
from cogs.services import ServiceCategoryView, ServicesCog
from config import Config
from raid_embed import run_embed, run_view
from service_prices import embed_price, menu_price
from tests.conftest import REAL_SLEEP
from tests.fakes import CATEGORIES, FakeChannel, embed_fields, listed_service
from tests.test_schedule import backend, interact, open_form, tickets_opened  # noqa: F401  fixtures

RAIDS = 77
LINK = "[Voidheart](https://evil.test)"
SEEN = r"[Voidheart]\(https://evil.test)"
START, CANCEL = 4102603200, 4102516800  # 2 January 2100, 20:00 UTC, and the day before


def sold(name="VIP", kind="seat", price=1_200_000, left=2, **more) -> dict:
    return {
        "id": f"line-{name}", "kind": kind, "name": name, "description": "All the loot of your armor", "price": price,
        "full_price": price, "left": left, **more,
    }


def run(number=12, **more) -> dict:
    """As GET /bot/raids gives it (backend/tests/test_raid_runs.py)."""
    return {
        "number": number, "name": f"RUN-{number}", "status": "scheduled", "region": "eu", "armor": "plate",
        "service": {
            "id": "s-9", "name": "The Venomous Abyss Heroic", "description": "Eight bosses", "image_url": None, "estimated_minutes": 180,
        },
        "start_at": "2100-01-02T20:00:00", "cancel_until": "2100-01-01T20:00:00", "sales_close_at": "2100-01-02T18:00:00",
        "seats": 8, "seats_left": 8, "boosters": 20, "sales": "coming_soon", "sale": None,
        "sells": [sold(), sold("Shared loot", price=400_000, left=8), sold("Voidheart", "item", 200_000, 1)],
        "is_listed": True, "is_over": False, "message_id": None, "channel": None, **more,
    }


@pytest.fixture
def channel(fake_guild, monkeypatch) -> FakeChannel:
    monkeypatch.setattr(Config, "RAIDS_CHANNEL_ID", RAIDS)
    return fake_guild.add_channel(FakeChannel(RAIDS, "raids"))


@pytest.fixture
def api(fake_api):
    """What the API has saved: it keeps the message of each run, unless `fails` says what does not answer."""
    saved = SimpleNamespace(runs=[run()], fails=set(), kept=[])

    def give():
        return None if "read" in saved.fails else [dict(one) for one in saved.runs]

    def keep(number, message_id):
        if "save" in saved.fails:
            return None
        saved.kept.append((number, message_id))
        for one in saved.runs:
            if one["number"] == number:
                one["message_id"] = message_id
        saved.runs = [one for one in saved.runs if one["is_listed"] or one["message_id"] or one["channel"]]
        return {"success": True}

    fake_api.responses |= {"get_raid_runs": give, "save_raid_message": keep}
    return saved


@pytest.fixture
def cog(fake_bot, api, monkeypatch):
    monkeypatch.setattr(tasks.Loop, "start", lambda self, *args, **kwargs: None)
    made = RaidsCog(fake_bot)
    fake_bot.cogs["RaidsCog"] = made
    return made


async def _pass(cog) -> None:
    await cog.follow_runs_task.coro(cog)


def _buttons(view) -> list[tuple]:
    """The ones of the boosters are in test_raid_crew.py."""
    return [(button.label, button.disabled, button.url) for button in view.children if isinstance(button, discord.ui.Button)]


# -------------------------------------------------------------------------------------- what it says


async def test_the_message_of_a_run():
    embed = run_embed(run())

    assert embed.title == "RUN-12 · The Venomous Abyss Heroic" and embed.color == looks.RUN["scheduled"].color
    fields = embed_fields(embed)
    assert fields["When"] == f"<t:{START}:F> (<t:{START}:R>)"
    assert (fields["Region"], fields["Seats"], fields["Boosters"], fields["Lasts"]) == ("EU", "8 of 8 left", "20", "About 3h")
    assert fields["Armor"] == "All the plate that drops is for the customers"
    assert fields["Seats for Sale"] == (
        "**VIP** · 1,200,000g · 2 left\nAll the loot of your armor\n**Shared loot** · 400,000g · 8 left\nAll the loot of your armor"
    )
    assert fields["On Top of a Seat"] == "**Voidheart** · 200,000g · 1 left\nAll the loot of your armor"
    assert fields["Cancel for Your Gold"] == f"Until <t:{CANCEL}:f>"


async def test_nothing_says_that_all_the_loot_will_be_of_one_armour():
    """What drops does not depend on who goes: it is what is passed on."""
    assert "Armor" not in embed_fields(run_embed(run(armor=None)))
    for armor, name in (("mail", "mail"), ("leather", "leather"), ("cloth", "cloth")):
        assert embed_fields(run_embed(run(armor=armor)))["Armor"] == f"All the {name} that drops is for the customers"


async def test_coming_soon_is_in_the_place_of_the_button():
    assert _buttons(run_view(run())) == [("Coming soon", True, None), ("See the Run", False, "https://app.test/raids/12")]
    assert _buttons(run_view(run(sales="closed")))[0] == ("Sales closed", True, None)
    # What is over sells nothing
    assert _buttons(run_view(run(status="cancelled", sales="closed"))) == [("See the Run", False, "https://app.test/raids/12")]


async def test_a_run_that_is_cancelled_says_it():
    embed = run_embed(run(status="cancelled", sales="closed"))

    assert embed.description == "❌ Cancelled" and embed.color == discord.Color.red()
    assert "Seats for Sale" not in embed_fields(embed) and "When" in embed_fields(embed)


async def test_the_sale_of_the_raid_and_what_is_sold_out():
    fields = embed_fields(run_embed(run(
        sale={"name": LINK, "ends_at": "2100-01-01T20:00:00"}, seats_left=3,
        sells=[sold(price=1_080_000, full_price=1_200_000, left=0), sold("Voidheart", "item", 200_000, 0)],
    )))

    assert fields["Seats"] == "3 of 8 left"
    assert fields["Seats for Sale"].startswith("**VIP** · ~~1,200,000g~~ 1,080,000g · sold out\n")
    assert "sold out" in fields["On Top of a Seat"] and "~~" not in fields["On Top of a Seat"]
    assert fields["Sale"] == f"🔥 {SEEN}, until <t:{CANCEL}:f>"


async def test_a_limit_that_has_passed():
    fields = embed_fields(run_embed(run(cancel_until="2020-01-01T20:00:00")))

    assert fields["Cancel for Your Gold"] == "A seat can no longer be cancelled for gold"


async def test_the_longest_run_fits():
    """Discord refuses a field of more than 1,024 characters, and an embed of more than 6,000."""
    long = "x" * 100
    lines = [sold(f"{n:02}{'é' * 98}", kind, 999_999_999, 40, description="y" * 500) for kind in ("seat", "item") for n in range(50)]
    embed = run_embed(run(sells=lines, service={**run()["service"], "name": long * 2}, sale={"name": long, "ends_at": "2100-01-01T20:00:00"}))

    assert len(embed) <= 6000 and len(embed.title) <= 256
    fields = embed_fields(embed)
    assert all(len(value) <= 1024 for value in fields.values())
    assert "more on its page" in fields["Seats for Sale"] and "more on its page" in fields["On Top of a Seat"]


async def test_what_an_admin_wrote_is_shown_as_text():
    embed = run_embed(run(service={**run()["service"], "name": LINK}, sells=[sold(LINK, description=LINK)]))

    assert SEEN in embed.title and embed_fields(embed)["Seats for Sale"].count(SEEN) == 2


# --------------------------------------------------------------------------------- one message for each


async def test_each_run_has_one_message(cog, channel, api):
    api.runs = [run(12), run(13)]

    for _ in range(3):
        await _pass(cog)

    assert [message.embed.title.split(" ")[0] for message in channel.sent] == ["RUN-12", "RUN-13"]
    assert api.kept == [(12, str(channel.sent[0].id)), (13, str(channel.sent[1].id))]
    assert [message.edits for message in channel.sent] == [[], []]  # nothing changed, so nothing is sent


async def test_a_change_is_in_the_same_message(cog, channel, api):
    await _pass(cog)
    api.runs[0] |= {"seats_left": 7, "start_at": "2100-01-03T20:00:00"}

    await _pass(cog)
    await _pass(cog)

    message, = channel.sent
    assert len(message.edits) == 1 and embed_fields(message.embed)["Seats"] == "7 of 8 left"


async def test_a_bot_that_restarts_finds_its_message(fake_bot, cog, channel, api):
    await _pass(cog)
    api.runs[0]["seats_left"] = 6

    await _pass(RaidsCog(fake_bot))

    message, = channel.sent
    assert embed_fields(message.embed)["Seats"] == "6 of 8 left"


CANCELLED = {"status": "cancelled", "sales": "closed", "is_listed": False, "is_over": True}


async def test_the_end_of_a_run_is_said_and_then_forgotten(cog, channel, api):
    await _pass(cog)
    api.runs[0] |= CANCELLED

    await _pass(cog)
    await _pass(cog)

    message, = channel.sent
    assert message.embed.description == "❌ Cancelled" and len(message.edits) == 1
    assert api.kept[-1] == (12, None) and api.runs == []


@pytest.mark.parametrize("change", [
    CANCELLED, {"start_at": "2100-01-03T20:00:00"}, {"status": "in_progress"},
], ids=["cancelled", "moved", "started"])
async def test_a_run_that_is_not_in_the_list_keeps_its_message_until_it_is_over(fake_bot, cog, channel, api, change):
    """Its time came, or its raid was turned off: an admin can still move it or cancel it, and people read it here."""
    await _pass(cog)
    api.runs[0] |= {"sales": "closed", "is_listed": False}
    await _pass(cog)
    await _pass(RaidsCog(fake_bot))  # a restart does not lose it either
    message, = channel.sent
    assert _buttons(message.view)[0] == ("Sales closed", True, None) and api.runs[0]["message_id"] == str(message.id)

    api.runs[0] |= change
    await _pass(cog)

    message, = channel.sent
    assert message.embed == run_embed(run(**{"sales": "closed", **change}))


async def test_a_run_comes_back_to_the_list_after_its_message_was_deleted(cog, channel, api):
    """Its sales are closed before and after, so nothing else of it changes."""
    api.runs[0]["sales"] = "closed"
    await _pass(cog)
    await channel.sent[0].delete()
    api.runs[0] |= {"is_listed": False, "seats_left": 7}
    await _pass(cog)
    assert len(channel.sent) == 1 and api.runs == []

    api.runs = [run(sales="closed", seats_left=7)]
    await _pass(cog)

    assert len(channel.sent) == 2


async def test_a_run_that_nobody_saw_is_not_shown_when_it_is_over(cog, channel, api):
    api.runs = [run(**CANCELLED)]

    await _pass(cog)

    assert channel.sent == []


async def test_a_message_that_somebody_deleted_is_posted_again(cog, channel, api):
    await _pass(cog)
    await channel.sent[0].delete()
    await _pass(cog)
    assert len(channel.sent) == 1  # nothing says that it is gone until there is something to change
    api.runs[0]["seats_left"] = 5

    await _pass(cog)

    assert len(channel.sent) == 2 and api.runs[0]["message_id"] == str(channel.sent[1].id)
    await channel.sent[1].delete()
    api.runs[0] |= CANCELLED
    await _pass(cog)
    assert len(channel.sent) == 2 and api.kept[-1] == (12, None)  # there is nobody to tell it to


async def test_a_message_that_could_not_be_saved_is_not_posted_twice(fake_bot, cog, channel, api):
    api.fails = {"save"}
    await _pass(cog)
    await _pass(cog)
    assert len(channel.sent) == 1

    await _pass(RaidsCog(fake_bot))  # it restarts: only the channel knows
    assert len(channel.sent) == 1
    api.fails = set()
    await _pass(cog)

    assert len(channel.sent) == 1 and api.kept == [(12, str(channel.sent[0].id))]


async def test_nothing_is_done_while_the_api_or_discord_do_not_answer(cog, channel, api, fake_guild):
    api.fails = {"read"}
    await _pass(cog)
    api.fails, fake_guild.unavailable = set(), True
    await _pass(cog)
    assert channel.sent == []

    fake_guild.unavailable = False
    await _pass(cog)
    assert len(channel.sent) == 1


async def test_one_run_that_fails_does_not_stop_the_others(cog, channel, api, monkeypatch):
    api.runs = [run(12), run(13)]
    send = FakeChannel.send

    async def fail_once(self, *args, **kwargs):
        if kwargs["embed"].title.startswith("RUN-12") and not channel.sent:
            raise discord.HTTPException(SimpleNamespace(status=500, reason="Error"), "Try again")
        return await send(self, *args, **kwargs)

    monkeypatch.setattr(FakeChannel, "send", fail_once)
    await _pass(cog)
    assert [message.embed.title[:6] for message in channel.sent] == ["RUN-13"]

    await _pass(cog)
    assert [message.embed.title[:6] for message in channel.sent] == ["RUN-13", "RUN-12"]


async def test_without_a_channel_no_run_is_shown(cog, api, fake_api, fake_guild, monkeypatch):
    """They are only read for the payment tickets of their seats (test_seats.py), and without those nothing is asked."""
    monkeypatch.setattr(Config, "RAIDS_CHANNEL_ID", 0)

    await _pass(cog)
    assert [name for name, *_ in fake_api.calls] == ["get_raid_runs"] and all(channel.sent == [] for channel in fake_guild.text_channels)

    monkeypatch.setattr(Config, "WFPAYMENT_CATEGORY_ID", 0)
    await _pass(cog)
    assert len(fake_api.calls) == 1


async def test_a_message_of_somebody_else_is_not_the_one_of_the_run(cog, channel, api, fake_bot):
    other = await channel.send(embed=run_embed(run()))
    other.author = SimpleNamespace(id=5)

    await _pass(cog)

    assert len(channel.sent) == 2 and other.edits == []


# ---------------------------------------------------------------------------------- the fast way


@pytest.fixture
def knock(fake_bot, monkeypatch):
    """The backend tells the bot that a run changed."""
    monkeypatch.setattr(Config, "BOT_API_KEY", "test-key")
    monkeypatch.setattr(webhook_handlers, "_bot", fake_bot)

    async def send(body, key="test-key"):
        async def read():
            return body
        answer = await webhook_handlers.handle_raid_update(SimpleNamespace(headers={"X-Bot-Key": key}, json=read))
        return answer.status, json.loads(answer.body)
    return send


async def test_the_notice_shows_that_run_at_once(knock, cog, channel, api):
    api.runs = [run(12), run(13)]

    assert await knock({"run_number": 13}) == (200, {"success": True})

    assert [message.embed.title[:6] for message in channel.sent] == ["RUN-13"]


async def test_the_notice_and_the_pass_at_the_same_moment_are_one_message(knock, cog, channel, api, monkeypatch):
    # Both take a moment, as they do: without it each one would end before the next one starts
    read, send = cog.api.get_raid_runs, channel.send

    async def slow_read():
        await REAL_SLEEP(0)
        return await read()

    async def slow_send(*args, **kwargs):
        await REAL_SLEEP(0)
        return await send(*args, **kwargs)

    monkeypatch.setattr(cog.api, "get_raid_runs", slow_read, raising=False)
    monkeypatch.setattr(channel, "send", slow_send)

    await asyncio.gather(knock({"run_number": 12}), _pass(cog), knock({"run_number": 12}))

    assert len(channel.sent) == 1


@pytest.mark.parametrize("body, key, status", [
    ({"run_number": 12}, "wrong", 401), ({}, "test-key", 400), ([], "test-key", 400), ({"run_number": "12"}, "test-key", 400),
])
async def test_a_notice_that_says_nothing(knock, cog, channel, body, key, status):
    assert (await knock(body, key))[0] == status and channel.sent == []


async def test_a_notice_that_cannot_be_attended(knock, cog, channel, api, fake_guild, fake_bot):
    fake_guild.unavailable = True
    assert (await knock({"run_number": 12}))[0] == 503
    fake_bot.cogs.clear()
    assert (await knock({"run_number": 12}))[0] == 503


# --------------------------------------------------------------------------------------------- /raids


@pytest.fixture
def ask(cog, interact):  # noqa: F811
    async def send() -> dict:
        event = interact()
        await cog.raids.callback(cog, event)
        return event.said[0]
    return send


async def test_the_list_of_the_runs(ask, api):
    api.runs = [
        run(12, seats_left=3), run(13, armor=None, seats_left=0, sales="closed"), run(14, message_id="9", **CANCELLED),
    ]

    said = await ask()

    fields = embed_fields(said["embed"])
    assert list(fields) == ["RUN-12 · The Venomous Abyss Heroic · EU", "RUN-13 · The Venomous Abyss Heroic · EU"]
    assert fields["RUN-12 · The Venomous Abyss Heroic · EU"] == (
        f"<t:{START}:F> (<t:{START}:R>)\n3 of 8 seats left · Plate · from **400,000g**\n[See the run](https://app.test/raids/12)"
    )
    assert "\nSales closed · Full · from " in fields["RUN-13 · The Venomous Abyss Heroic · EU"]
    assert said["embed"].description == "Seats go on sale soon."  # as the list of the web
    assert said["ephemeral"] and _buttons(said["view"]) == [("See Them on the Website", False, "https://app.test/raids")]


async def test_forty_runs_say_how_many_are_left_out(ask, api):
    api.runs = [run(number, service={**run()["service"], "name": "x" * 100}) for number in range(1, 41)]

    embed = (await ask())["embed"]

    assert len(embed) <= 6000 and len(embed.fields) <= 25
    assert f"These are the first {len(embed.fields)} of 40" in embed.description


async def test_nothing_goes_on_sale_soon_when_all_of_them_are_closed(ask, api):
    api.runs = [run(sales="closed")]

    assert (await ask())["embed"].description is None


async def test_no_runs_and_no_answer(ask, api):
    api.runs = []
    assert "No run is scheduled now" in (await ask())["embed"].description
    api.fails = {"read"}
    assert await ask() == "The runs could not be read. Please try again later."


# --------------------------------------------------------------------------- the raids among the services

RAID = {
    "id": "s-9", "name": "The Venomous Abyss Heroic", "category": "RAID", "category_name": "Raids", "is_raid": True,
    "price_eu": 400_000, "full_price_eu": 400_000, "price_us": 1_100_000, "full_price_us": 1_100_000,
}
ON_SALE = {"price_eu": 360_000, "price_us": 990_000, "sale": {"name": "Weekend", "ends_at": "2099-12-28T10:00:00"}}


def test_a_raid_says_from_in_the_menu():
    assert menu_price(listed_service(**RAID)) == "From 400,000g EU / 1,100,000g US"
    assert menu_price(listed_service(**{**RAID, **ON_SALE})).startswith("From 360,000g EU / 990,000g US, was 400,000g")
    most = {f"{full}price_{region}": 999_999_999 for full in ("", "full_") for region in ("eu", "us", "kr", "tw")}
    longest = menu_price(listed_service(**{**RAID, **most, "sale": ON_SALE["sale"]}))
    assert len(longest) <= 100 and longest.endswith("999,999,999g TW")
    assert menu_price(listed_service(is_raid=True, full_price_eu=0, full_price_us=0)) == "Not sold in any region"


def test_a_raid_says_from_in_the_catalogue():
    assert embed_price(listed_service(**RAID)) == "From **400,000g** EU / **1,100,000g** US"
    assert embed_price(listed_service(**{**RAID, **ON_SALE})).startswith("From ~~400,000g~~ **360,000g** EU")
    assert not embed_price(listed_service()).startswith("From")


@pytest.fixture
def sells(backend):  # noqa: F811
    backend.answers["/bot/services"] = (200, [listed_service(), listed_service(**RAID)])


async def test_services_says_where_its_runs_are(sells, fake_bot, interact):  # noqa: F811
    event = interact(data={"values": ["RAID"]}, edit_original_response=AsyncMock())

    await ServiceCategoryView(ServicesCog(fake_bot), CATEGORIES).category_select(event)

    fields = embed_fields(event.edit_original_response.call_args.kwargs["embed"])
    assert fields["The Venomous Abyss Heroic"].startswith("From **400,000g** EU / **1,100,000g** US\nSold in its runs: `/raids`\n")
    assert "/raids" not in fields["Mythic+ 10"]


@pytest.mark.parametrize("command", [OrdersCog.create_order, OrdersCog.schedule_boost])
async def test_order_and_schedule_lead_to_its_runs(sells, fake_bot, interact, command, tickets_opened):  # noqa: F811
    event = interact(data={"values": ["s-9"]})
    await command.callback(OrdersCog(fake_bot), event)
    menu = event.said[0]["view"]
    assert menu.children[0].options[1].description == "From 400,000g EU / 1,100,000g US | Raids"
    chosen = interact(data={"values": ["s-9"]})
    chosen.response.send_message = AsyncMock()

    await menu.children[0].callback(chosen)

    chosen.response.send_message.assert_awaited_once_with(
        "**The Venomous Abyss Heroic** is sold in its runs, by the seat. See their dates and what is left with `/raids`, or on their "
        "page: https://app.test/raids?raid=s-9", ephemeral=True,
    )
    assert chosen.forms == [] and tickets_opened == []


@pytest.mark.parametrize("changes, shown", [
    ({}, "EU: from 400k | US: from 1.1M | "), (ON_SALE, "EU: from 360k | US: from 990k | "),
])
def test_both_exports_of_prices_say_from(changes, shown):
    """/macro-export and /announce-prices write the same macros."""
    raid, other = MacroExportCog(None)._build_macro_templates([listed_service(**{**RAID, **changes}), listed_service()])

    assert raid["macrotext"].startswith(f"WTS [Raid] The Venomous Abyss Heroic! {shown}")
    assert other["macrotext"].startswith("WTS [M+] Mythic+ 10! EU: 100k | US: 90k | ")
