"""The commands of the admins: the API decides who can use each one, so all of them say who asks and show its answer.

The role of Discord only opens the command. What an admin can do is in their account on the web.
"""
from types import SimpleNamespace
from urllib.parse import parse_qsl

import discord
import pytest

from cogs.admin import AdminCog
from cogs.applications import ApplicationsCog
from cogs.characters import CharactersCog
from cogs.macro_export import MacroExportCog
from cogs.payout_export import PayoutExportCog
from cogs.recruitment import RecruitmentCog
from cogs.utilities import UtilitiesCog
from config import Config
from shared_api import ApplicationsAPIClient, SharedAPIClient
from tests.fakes import FakeChannel, FakeMember, FakeReply, embed_fields, iso_in, listed_service

NUMBER, BOSS = "WOW-0001", "888"
WHY = "Your admin account has no permission to manage orders. The owner of the website can give it to you in Users"
TEAM = {"order_number": NUMBER, "created_at": iso_in(-3600), "boosters": [], "required_boosters": 5, "filled_slots": 0}
LOOKS = ("/bot/orders/WOW-0001", "/bot/orders/WOW-0001/group", "/bot/services")  # what the bot reads for anybody


@pytest.fixture
def boss(fake_guild) -> FakeMember:
    """They have the role of admin in Discord."""
    return fake_guild.add_member(FakeMember(int(BOSS), "Boss", role_ids=(40,)))


@pytest.fixture
def api(fake_bot, make_order):
    """The real client of the API. It keeps what was asked, and refuses every question that says who asks."""
    asked, answers = [], {
        "/bot/orders/WOW-0001": (200, make_order(status="in_progress", booster_discord_id="111")),
        "/bot/orders/WOW-0001/group": (200, TEAM), "/bot/services": (200, [listed_service()]),
    }

    def verb(name):
        def request(url, json=None, params=None, **kwargs):
            path, _, query = url.partition("?")
            sent = SimpleNamespace(
                method=name, path=path, body=json, query={**dict(parse_qsl(query)), **{k: str(v) for k, v in (params or {}).items()}},
            )
            asked.append(sent)
            if (name, path) in answers or path in answers and path in LOOKS and name == "get":
                answer = answers.get((name, path), answers.get(path))
                return FakeReply(*(answer(sent) if callable(answer) else answer))
            return FakeReply(403, {"detail": WHY})
        return request

    session = SimpleNamespace(**{name: verb(name) for name in ("get", "post", "patch", "put", "delete")})
    fake_bot.api_client = SimpleNamespace(session=session)
    fake_bot.shared_api = SharedAPIClient(fake_bot)
    fake_bot.applications_api = ApplicationsAPIClient(fake_bot)
    return SimpleNamespace(asked=asked, answers=answers)


@pytest.fixture
def run(fake_bot, fake_guild, boss, monkeypatch):
    """Use a command as the admin. Tells what they read, and what was written in the channel. `use.seen` is what everybody
    could read of it: the first message after a public wait is public, whatever it says, unless the wait was deleted."""
    monkeypatch.setattr(discord.ext.tasks.Loop, "start", lambda self, *args, **kwargs: None)
    channel = fake_guild.add_channel(FakeChannel(77, "order-wow-0001"))

    async def use(command, *args):
        said, waiting = [], []
        use.seen = []

        async def defer(ephemeral=False, **kwargs):
            waiting.append(ephemeral)

        async def delete():
            waiting.clear()

        async def send(content=None, ephemeral=False, **kwargs):
            said.append(content if content is not None else kwargs["embed"])
            if not (waiting.pop() if waiting else ephemeral):
                use.seen.append(said[-1])

        cog = COGS[command.callback.__qualname__.partition(".")[0]](fake_bot)
        await command.callback(cog, SimpleNamespace(
            user=boss, guild=fake_guild, channel=channel, client=fake_bot, delete_original_response=delete,
            response=SimpleNamespace(defer=defer, send_message=send), followup=SimpleNamespace(send=send),
        ), *args)
        return said, channel.sent
    return use


COGS = {cog.__name__: cog for cog in (
    AdminCog, ApplicationsCog, CharactersCog, MacroExportCog, PayoutExportCog, RecruitmentCog, UtilitiesCog,
)}
SOMEBODY = FakeMember(111, "Ana", role_ids=(50,))
# Each command, with what the admin writes and how the API hears it.
COMMANDS = {
    AdminCog.view_orders: ((), "get", "/bot/orders"),
    AdminCog.assign_booster: ((NUMBER, SOMEBODY), "patch", "/bot/orders/WOW-0001"),
    AdminCog.confirm_payment: ((NUMBER, 5000, "Bank", "Draenor", "trade", None, "PAY-ABC123"), "get", "/bot/orders/WOW-0001/gold"),
    AdminCog.refund_order: ((NUMBER,), "get", "/bot/orders/WOW-0001/gold"),
    AdminCog.view_payments: ((NUMBER,), "get", "/bot/transactions/WOW-0001"),
    AdminCog.view_stats: ((), "get", "/bot/stats/orders"),
    AdminCog.cancel_order: ((NUMBER, "Too late"), "patch", "/bot/orders/WOW-0001"),
    AdminCog.complete_order: ((NUMBER,), "patch", "/bot/orders/WOW-0001"),
    AdminCog.set_price: ((NUMBER, 5000), "patch", "/bot/orders/WOW-0001"),
    AdminCog.record_payout: ((NUMBER, 5000, "Alt", "Draenor"), "post", "/bot/transactions"),
    AdminCog.view_summary: ((), "get", "/bot/stats/orders"),
    UtilitiesCog.manual_report: ((), "get", "/bot/stats/orders"),
    ApplicationsCog.view_applications: ((), "get", "/bot/booster-applications"),
    CharactersCog.admin_link: ((SOMEBODY, "Thrall", "Draenor"), "post", "/bot/characters/admin-link"),
    MacroExportCog.announce_prices: ((), "get", "/bot/permission"),
    AdminCog.arrived: (("[IBArrived:1]abcd",), "post", "/bot/addon/arrived"),
    PayoutExportCog.payout_export: ((NUMBER,), "get", "/booster-payments/bot/to-send"),
    RecruitmentCog.leader: ((SOMEBODY,), "post", "/bot/orders/WOW-0001/leader"),
    # Of the leader of a team too, who needs no permission.
    RecruitmentCog.invite: ((), "get", "/bot/permission"),
    RecruitmentCog.remove: ((SOMEBODY,), "get", "/bot/permission"),
}


def test_every_command_of_the_admins_is_in_the_list():
    """A new one has to say here how the API hears who uses it."""
    found = {command.callback for command in AdminCog.admin_group.commands}
    for cog in COGS.values():
        for command in vars(cog).values():
            hidden = getattr(command, "default_permissions", None)
            words = getattr(command, "description", "").lower()
            if isinstance(command, discord.app_commands.Command) and (
                hidden and hidden.administrator or "admin]" in words or "(admins)" in words
            ):
                found.add(command.callback)
    assert found <= {command.callback for command in COMMANDS} and len(found) >= 14


@pytest.mark.parametrize("command", COMMANDS, ids=lambda command: command.callback.__name__)
async def test_it_says_who_asks_and_shows_why_it_was_refused(
    command, run, api, make_order, fake_guild, booster_member, customer_member,
):
    args, method, path = COMMANDS[command]
    if command is AdminCog.set_price:
        api.answers["/bot/orders/WOW-0001"] = (200, make_order(status="pending"))

    said, channel = await run(command, *args)

    sent = [one for one in api.asked if (one.method, one.path) == (method, path) and (method != "get" or path not in LOOKS)]
    assert sent, [(one.method, one.path) for one in api.asked]
    for one in sent:
        assert BOSS in {*one.query.values(), *map(str, (one.body or {}).values())}, vars(one)
    assert len(said) == 1 and WHY in said[0]
    # Nothing was done, and nobody else hears of it: it says what their account can do.
    assert run.seen == []
    assert channel == [] and fake_guild.created == [] and booster_member.dms == customer_member.dms == SOMEBODY.dms == []


# ------------------------------------------------------------------------------------ what they send and show


async def test_a_cancellation_sends_the_reason_and_not_the_notes(run, api):
    """The notes are what the customer asked for: they were written over."""
    api.answers["patch", "/bot/orders/WOW-0001"] = (200, {"success": True})

    said, _ = await run(AdminCog.cancel_order, NUMBER, "The raid is closed")
    await run(AdminCog.cancel_order, NUMBER)

    changes = [one.body for one in api.asked if one.method == "patch"]
    assert changes == [{"status": "cancelled", "reason": "The raid is closed"}, {"status": "cancelled", "reason": None}]
    assert embed_fields(said[0]) == {"Reason": "The raid is closed"}
    assert len(run.seen) == 1  # what was done is for the channel


STATS = (200, {
    "counts": dict.fromkeys(("pending", "confirmed", "rolling", "in_progress", "completed", "cancelled"), 1),
    "completed_gold": 70000, "gold_received": 75000, "platform_earnings": 9000,
})


async def test_the_orders_and_the_figures_are_shown_to_whoever_can_read_them(run, api, make_order):
    listed = [
        make_order(status="completed", total_gold=70000, customer_name="Leo"),
        make_order(order_number="WOW-0002", status="pending", total_gold=5000, gold_paid=0, customer_name="Eva"),
    ]
    api.answers["get", "/bot/orders"] = lambda sent: (200, {"orders": listed[int(sent.query["offset"]):]})
    api.answers["get", "/bot/stats/boosters"] = (200, {"boosters": [{"discord_username": "Ana", "orders": 2, "gold": 900}]})
    api.answers["get", "/bot/stats/orders"] = STATS

    (orders,), _ = await run(AdminCog.view_orders, "completed")
    (summary,), _ = await run(AdminCog.view_summary)

    assert "Customer: Leo" in next(value for name, value in embed_fields(orders).items() if NUMBER in name)
    assert api.asked[0].query == {"status": "completed", "limit": "50", "offset": "0", "admin_discord_id": BOSS}
    assert "**Ana** - 2 orders (900g)" in embed_fields(summary)["Top Boosters"]


async def test_the_summary_is_shown_if_only_the_boosters_fail(run, api):
    api.answers["get", "/bot/stats/orders"] = STATS
    api.answers["get", "/bot/stats/boosters"] = (500, {})

    (summary,), _ = await run(AdminCog.view_summary)

    assert embed_fields(summary)["Top Boosters"] == "*Could not read it. Try again later*"


@pytest.mark.parametrize("command", [
    AdminCog.view_orders, AdminCog.view_stats, AdminCog.view_summary, UtilitiesCog.manual_report,
    ApplicationsCog.view_applications, AdminCog.view_payments, AdminCog.cancel_order, AdminCog.complete_order,
], ids=lambda command: command.callback.__name__)
async def test_an_api_that_fails_is_not_an_empty_list(command, run, api):
    """It said that there were no orders, or nothing at all."""
    _, method, path = COMMANDS[command]
    api.answers[method, path] = (500, {})

    said, _ = await run(command, *COMMANDS[command][0])

    assert len(said) == 1 and "try again" in said[0].lower(), said


async def test_the_applications_come_from_the_list_of_the_bot(run, api):
    """It asked the one of the panel, which wants a session: it always said that there were none."""
    api.answers["get", "/bot/booster-applications"] = (200, [{
        "discord_username": "Leo", "status": "pending", "specialties": ["raid"], "character_name": "Thrall",
        "character_realm": "Draenor", "region": "EU", "hours_per_week": 10,
    }])

    (shown,), _ = await run(ApplicationsCog.view_applications, "pending")

    assert api.asked[-1].query == {"status": "pending", "admin_discord_id": BOSS}
    assert list(embed_fields(shown)) == ["⏳ Leo"]


async def test_who_can_be_in_a_team_is_for_whoever_builds_it(run, api, fake_guild):
    """/invite without names only shows, and it asked nobody: the role of Discord was enough."""
    fake_guild.roles[Config.BOOSTER_ROLE_ID].members = [SimpleNamespace(
        id=333, bot=False, status=discord.Status.online, mention="<@333>", display_name="Free Booster",
    )]
    api.answers["get", "/bot/permission"] = (200, {"allowed": True})

    said, _ = await run(RecruitmentCog.invite)

    assert api.asked[-1].query == {"permission": "MANAGE_ORDERS", "admin_discord_id": BOSS}
    assert "Free Booster" in str(said[0].to_dict())

    api.answers["/bot/orders/WOW-0001/group"] = (200, {
        **TEAM, "boosters": [{"discord_id": BOSS, "role": "lead", "status": "active"}],
    })
    del api.answers["get", "/bot/permission"]
    api.asked.clear()
    said, _ = await run(RecruitmentCog.invite)
    assert "Free Booster" in str(said[0].to_dict()) and all(one.path in LOOKS for one in api.asked)


async def test_the_prices_are_posted_by_whoever_can_change_them(run, api):
    api.answers["get", "/bot/permission"] = (200, {"allowed": True})

    said, channel = await run(MacroExportCog.announce_prices)

    assert api.asked[0].query == {"permission": "MANAGE_CATALOG", "admin_discord_id": BOSS}
    assert said[0].startswith("Price announcement posted.") and len(channel) == 1
