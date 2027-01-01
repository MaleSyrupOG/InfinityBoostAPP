"""The name of a custom order is what its customer wrote, and the bot shows it in many messages: a link in it is read as text.

Covers:
- Every message with the name of a service, one by one. Each place of the code that writes one has its message here
- No text of the bot has the name as it came: a new place without as_text is found in the code
- What everybody in a channel reads does not say what a customer asked for: there it is a Custom Order
- The character that somebody linked: one from before the API looked at its name can be any text, and an admin reads it. The one of an
  order has the rules of the game (validate_wow_name), so it cannot carry a link
"""
from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

import discord
import pytest

import webhook_handlers
from cogs.admin import AdminCog
from cogs.advertiser import Advertiser, BookOrderModal
from cogs.characters import CharactersCog
from cogs.orders import CustomOrderModal, OrdersCog
from cogs.recruitment import RecruitmentCog, _build_invite_embed
from cogs.tickets import BoosterCog, build_pending_dm_embed
from cogs.utilities import UtilitiesCog
from config import Config
from roll_embed import build_roll_embed, empty_roll_state
from tests.fakes import FakeChannel, FakeMember, FakeReply, embed_fields, fill, iso_in
from tests.test_notices import ask
from tests.test_team_invitations import invited
from tests.test_team_money import NUMBER, api, export, to_open  # noqa: F401  most of them are fixtures

BOT = Path(__file__).resolve().parents[1]
# As the API names it: "[Custom] " and the first 50 characters. Cut after a parenthesis, the one of a message closes the link.
LINKS = "[a](https://a.test) [b](https://b.test)"
NAMES = [f"[Custom] {LINKS}", "[Custom] [a](https://a.test"]


def texts(*messages) -> list[str]:
    """All that can be a link in what somebody reads: an embed, the text of a message, or both."""
    found = []
    for message in messages:
        if isinstance(message, str):
            found.append(message)
        elif isinstance(message, discord.Embed):
            found += [message.description or "", *(field.value for field in message.fields)]
        elif isinstance(message, dict):
            found += texts(*(message.get(part) for part in ("content", "embed") if message.get(part) is not None))
        else:
            found += texts(*(part for part in (message.content, message.embed) if part is not None))
    return found


def assert_shown(messages, times: int = 1) -> None:
    """The name is there, and nothing of it is a link. `times`: in how many of the texts."""
    read = texts(*messages)
    assert len([text for text in read if r"[a]\(" in text]) >= times, read
    assert [text for text in read if "](https://a.test" in text or "](https://b.test" in text] == []


# --------------------------------------------------------------------------------------------- one by one

MESSAGES = {}


def written_by(*places: str):
    """The functions of the bot that write the name in this message."""
    def keep(scenario):
        MESSAGES.update(dict.fromkeys(places, scenario))
        return scenario
    return keep


class Person(FakeMember):
    display_avatar = SimpleNamespace(url="https://cdn.test/avatar.png")
    avatar = None


@pytest.fixture
def world(fake_bot, fake_api, fake_guild, booster_cog, make_order, customer_member, booster_member, monkeypatch):
    """Discord and the API, with an order whose name has the links."""
    monkeypatch.setattr(webhook_handlers, "_bot", fake_bot)
    for name, value in {"BOT_API_KEY": "test-key", "WFPAYMENT_CATEGORY_ID": 30, "SLA_ALERT_CHANNEL_ID": 60, "ORDER_STATUS_CHANNEL_ID": 61}.items():
        monkeypatch.setattr(Config, name, value)
    for number, name in ((30, "payments"), (60, "alerts"), (61, "board"), (70, "order-wow-0001")):
        fake_guild.add_channel(FakeChannel(number, name))
    person, said = fake_guild.add_member(Person(888, "Boss", role_ids=(40, 50))), []

    async def nothing(**kwargs):
        return None

    async def send(content=None, **kwargs):
        said.append({"content": content, **kwargs})

    async def use(command, cog, *args):
        """A command, as an admin who is everything else too. What they read."""
        await command.callback(cog, event, *args)
        return said
    event = SimpleNamespace(
        user=person, guild=fake_guild, channel=fake_guild.channels[70], client=fake_bot, delete_original_response=nothing,
        response=SimpleNamespace(defer=nothing, send_message=send), followup=SimpleNamespace(send=send),
    )

    def order(**changes):
        made = make_order(service_name=NAMES[0], public_name="Custom Order", customer_name="Leo", customer_discord_id="222", booster_discord_id="111", **changes)
        fake_api.responses.update(get_order=made, list_orders=[made], staff_orders={"orders": [made], "total": 1})
        return made
    fake_api.responses.update(change_order={"success": True}, get_payment={"left": 5, "pay_to": None, "code": "PAY-1", "waits": True})
    return SimpleNamespace(
        bot=fake_bot, api=fake_api, guild=fake_guild, booster_cog=booster_cog, customer=customer_member, booster=booster_member,
        event=event, said=said, use=use, order=order, channel=lambda number: fake_guild.channels[number].sent,
    )


@written_by("cogs/admin.py view_orders")
async def the_orders_of_the_admins(world):
    world.order()
    return await world.use(AdminCog.view_orders, AdminCog(world.bot))


@written_by("gold.py whose")
async def the_gold_of_an_order(world):
    """What an admin reads before and after they write it down, and to give it back."""
    from gold import ask_for_code, ask_to_return

    gold = {
        **world.order(status="cancelled"), "left": 0, "code": "PAY-ABC123", "refund": {"status": "pending", "amount": 5},
    }
    return [ask_for_code(gold, {"gold_amount": 5}), ask_to_return(gold)]


@written_by("cogs/admin.py set_price")
async def the_price_of_an_order(world):
    """For the admin, and in its ticket."""
    world.order(status="pending", discord_channel_id="70")
    assert_shown(await world.use(AdminCog.set_price, AdminCog(world.bot), NUMBER, 5000))
    return world.channel(70)


@written_by("cogs/advertiser.py my_ad_orders")
async def the_orders_of_an_advertiser(world):
    world.api.responses["get_advertiser_orders"] = [world.order(advertiser_cut=5, commission_rate_display="15%", commission_state="paid", commission_paid=5)]
    return await world.use(Advertiser.my_ad_orders, Advertiser(world.bot))


async def _book(world) -> None:
    world.api.responses["create_order"] = {"order_number": NUMBER, "total_gold": 5000, "advertiser_cut": 5, "commission_rate_display": "15%"}
    world.bot.cogs["OrdersCog"] = OrdersCog(world.bot)
    form = BookOrderModal(SimpleNamespace(api=world.api, bot=world.bot))
    fill(form, customer_discord_id="222", service_description=LINKS, character_info="Thrall - Draenor (EU/Horde)", total_gold="5000", notes="")
    await form.on_submit(world.event)


@written_by("cogs/advertiser.py on_submit")
async def an_order_that_an_advertiser_books(world):
    """It is shown as it was written in the form, without asking the API for it."""
    world.order(status="pending")
    await _book(world)
    return world.said


@written_by("cogs/orders.py _ask_to_pay")
async def the_ticket_where_it_is_paid(world):
    world.order(status="pending")
    await _book(world)
    return world.guild.created[0]["channel"].sent


async def _ask_for_a_custom_order(world) -> None:
    world.order(status="pending", needs_price=True, total_gold=0)
    world.api.responses["create_order"] = {"order_number": NUMBER, "total_gold": 0, "needs_price": True}
    form = CustomOrderModal(OrdersCog(world.bot))
    fill(form, service_description=LINKS, character="Thrall", realm="Draenor", place="eu:horde", additional_info="")
    await form.on_submit(world.event)


@written_by("cogs/orders.py on_submit")
async def a_custom_order_for_whoever_asked_for_it(world):
    await _ask_for_a_custom_order(world)
    return world.said


@written_by("cogs/orders.py create_payment_ticket")
async def the_ticket_where_its_price_is_set(world):
    await _ask_for_a_custom_order(world)
    return world.guild.created[0]["channel"].sent


@written_by("cogs/orders.py order_made")
async def an_order_of_the_catalogue(world):
    from cogs.orders import order_made

    made = []

    async def tell(embed):
        made.append(embed)
    await order_made(
        SimpleNamespace(), world.event, NAMES[0], {}, {"order_number": NUMBER, "total_gold": 0, "paid_with_balance": True}, tell,
    )
    return made


@written_by("cogs/orders.py my_orders")
async def the_orders_of_a_customer(world):
    world.order()
    return await world.use(OrdersCog.my_orders, OrdersCog(world.bot))


@written_by("cogs/orders.py create_order_embed")
async def one_order_for_its_customer(world):
    return [OrdersCog(world.bot).create_order_embed(world.order())]


@written_by("cogs/recruitment.py _build_invite_embed")
async def an_invitation(world):
    about = {**world.order(), "payout_per_booster": 5, "role_breakdown": {}}
    return [_build_invite_embed({"order_number": NUMBER, "order": about}, invited())]


@written_by("cogs/recruitment.py _tell_late")
async def a_team_that_is_late(world):
    cog = RecruitmentCog(world.bot)
    assert await cog._tell_late(world.guild, {
        **world.order(), "order_id": "o-1", "filled_slots": 1, "required_boosters": 5, "leader_discord_id": "111", "role_breakdown": {},
        "discord_channel_id": "70", "assembly_timeout_at": iso_in(-60),
    })
    return world.channel(70)


@written_by("roll_embed.py _open_embed")
async def an_order_to_roll(world):
    order = world.order()
    return [build_roll_embed(order, empty_roll_state(order))]


@written_by("roll_embed.py build_roll_embed")
async def a_roll_that_somebody_won(world):
    order = world.order()
    won = {"discord_id": "111", "username": "Ana", "roll_value": 90}
    return [build_roll_embed(order, {**empty_roll_state(order), "closed": True, "winner": won, "rolls": [won], "pending_acceptance": True})]


@written_by("cogs/tickets.py add_what_to_do")
async def what_a_booster_does(world):
    """The winner who has to answer, whose order is ready and who leads a team."""
    await world.booster_cog._dm_ready(world.booster, world.order(), "It is paid", None)
    await world.booster_cog._announce_leader(world.order(required_boosters=5), world.booster, None)
    assert len(world.booster.dms) == 2
    assert_shown(world.booster.dms)
    return [build_pending_dm_embed(world.order(invitation_expires_at=iso_in(600)))]


@written_by("cogs/tickets.py _tell_cancelled")
async def a_cancelled_order(world):
    """Its customer and its booster."""
    world.order(status="cancelled", cancellation_dm_sent=False)
    await world.booster_cog.check_cancellations_task.coro(world.booster_cog)
    assert_shown(world.customer.dms)
    return world.booster.dms


@written_by("cogs/tickets.py introduce_order_ticket")
async def the_ticket_of_an_order(world):
    ticket = await world.booster_cog.create_order_ticket(world.guild, world.order(), world.booster, 222)
    return ticket.sent


@written_by("cogs/tickets.py my_assigned_orders")
async def the_orders_of_a_booster(world):
    world.api.responses["get_booster_orders"] = [world.order(status="in_progress")]
    return await world.use(BoosterCog.my_assigned_orders, world.booster_cog)


@written_by("cogs/tickets.py view_earnings")
async def what_a_booster_has_earned(world):
    world.api.responses["get_booster_info"] = {
        "completed_orders": 1, "in_progress_orders": 0, "confirmed_earnings": 5, "pending_earnings": 0, "on_its_way": 0, "lifetime_earnings": 5,
        "recent_entries": [{"order_number": NUMBER, "service_name": NAMES[0], "gold_amount": 5, "status": "confirmed"}],
    }
    return await world.use(BoosterCog.view_earnings, world.booster_cog)


def _to_the_customer(handler, **body):
    async def told(world):
        assert (await ask(handler, order_number=NUMBER, service_name=NAMES[0], customer_discord_id="222", **body))[0] == 200
        return world.customer.dms
    return told


def _to_the_booster(handler, **body):
    async def told(world):
        assert (await ask(handler, order_number=NUMBER, service_name=NAMES[0], booster_discord_id="111", **body))[0] == 200
        return world.booster.dms
    return told


HOOKS = webhook_handlers
written_by("webhook_handlers.py handle_order_complete")(_to_the_customer(HOOKS.handle_order_complete))
written_by("webhook_handlers.py handle_review_reminder")(_to_the_customer(HOOKS.handle_review_reminder))
written_by("webhook_handlers.py handle_tracking_update")(_to_the_customer(
    HOOKS.handle_tracking_update, step_name="Preparing", step_order=1, total_steps=7,
))
written_by("webhook_handlers.py handle_booster_payout")(_to_the_booster(
    HOOKS.handle_booster_payout, gold_amount=5, character_received="Bank", realm_received="Draenor",
))
written_by("webhook_handlers.py handle_new_review")(_to_the_booster(HOOKS.handle_new_review, rating=5))


@written_by("cogs/notices.py notice_message")
async def a_notice_of_the_backend(world):
    await ask(HOOKS.handle_notification, discord_id="222", title="Price Set", message="It has a price", service_name=NAMES[0])
    return world.customer.dms


@written_by("webhook_handlers.py handle_dispute_created")
async def a_dispute(world):
    await ask(
        HOOKS.handle_dispute_created, dispute_id="d-1", customer_discord_id="222", booster_discord_ids=["111"], order_number=NUMBER,
        service_name=NAMES[0], category="timing", subject="Late", description="Never started",
    )
    return world.guild.created[0]["channel"].sent


@written_by("webhook_handlers.py handle_sla_alert")
async def an_order_that_is_late(world):
    """Its booster reads it once, and the admins in their channel."""
    for breach in ("start", "completion"):
        await ask(
            HOOKS.handle_sla_alert, order_number=NUMBER, service_name=NAMES[0], booster_discord_id="111", breach_type=breach,
            alert_status="breached", title=f"Order {NUMBER} Is Late", message="It has taken 2h", for_booster="It has taken 2h",
        )
    assert_shown(world.booster.dms, times=2)
    return world.channel(60)


@written_by("webhook_handlers.py handle_stuck_order")
async def an_order_that_does_not_move(world):
    await ask(
        HOOKS.handle_stuck_order, order_number=NUMBER, service_name=NAMES[0], booster_discord_id="111", status="in_progress", hours_stuck=9,
    )
    assert_shown(world.booster.dms)
    return world.channel(60)


@pytest.mark.parametrize("name", NAMES, ids=["two links", "a link that was cut"])
@pytest.mark.parametrize("place", MESSAGES)
async def test_a_link_in_the_name_is_read_as_text(place, name, world, monkeypatch):
    monkeypatch.setitem(globals(), "NAMES", [name])
    monkeypatch.setitem(globals(), "LINKS", name.removeprefix("[Custom] "))

    assert_shown(await MESSAGES[place](world))


async def an_order_that_an_admin_completes(world):
    world.order(status="in_progress")
    return await world.use(AdminCog.complete_order, AdminCog(world.bot), NUMBER)


async def the_board_of_the_orders(world):
    world.api.responses["newest_orders"] = [world.order()], 1
    cog = UtilitiesCog(world.bot)
    await cog.update_order_status_channel.coro(cog)
    return world.channel(61)


@pytest.mark.parametrize("message", [the_board_of_the_orders, an_order_that_an_admin_completes], ids=lambda one: one.__name__)
async def test_what_everybody_reads_does_not_say_what_somebody_asked_for(message, world):
    read = texts(*await message(world))

    assert [text for text in read if "Custom Order" in text] and "a.test" not in str(read)


def test_no_answer_that_everybody_reads_has_the_name():
    """A command that answers in its channel, and not only to who used it."""
    public = {}
    for path in SOURCES:
        for one in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(one, ast.AsyncFunctionDef) and any(
                isinstance(call, ast.Call) and ast.unparse(call.func).endswith(("followup.send", "response.send_message"))
                and not {word.arg for word in call.keywords} & {"ephemeral", None} for call in ast.walk(one)
            ):
                public[one.name] = ast.unparse(one)

    assert {"assign_booster", "cancel_order", "complete_order", "manual_report"} <= public.keys()
    assert [name for name, code in public.items() if "service_name" in code] == []


async def test_an_order_without_a_name_is_a_custom_order(world):
    """The API always gives one. Without it, it is called as it calls an order that says nothing of what it is."""
    for handler in (HOOKS.handle_order_complete, HOOKS.handle_review_reminder):
        assert (await ask(handler, order_number=NUMBER, service_name=None, customer_discord_id="222"))[0] == 200
    embed = _build_invite_embed({"order_number": NUMBER, "order": {**world.order(), "service_name": None, "payout_per_booster": 5}}, invited())

    assert [embed_fields(one)["Service"] for one in (*(dm["embed"] for dm in world.customer.dms), embed)] == ["Custom Order"] * 3


# ---------------------------------------------------------------------------------------------- in the code

SOURCES = sorted(path for path in BOT.rglob("*.py") if "tests" not in path.parts)
SAID = {"value", "description", "title", "content", "name", "label"}  # what an embed, a message or a button is given


def _is_the_name(node: ast.AST) -> bool:
    """order["service_name"], data.get("service_name"), or a variable that has it. Also what was written in the forms."""
    if isinstance(node, ast.Subscript):
        return isinstance(node.slice, ast.Constant) and node.slice.value == "service_name"
    if isinstance(node, ast.Call):
        return getattr(node.func, "attr", "") == "get" and bool(node.args) and getattr(node.args[0], "value", "") == "service_name"
    if isinstance(node, ast.Attribute):
        return node.attr == "service_description"
    return isinstance(node, ast.Name) and node.id == "service_name" and isinstance(node.ctx, ast.Load)


def _reads(source: str) -> list[tuple[str, bool]]:
    """Each function that puts the name in a text for people, and if it is as_text there."""
    tree = ast.parse(source)
    over = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    found = []
    for node in filter(_is_the_name, ast.walk(tree)):
        safe, said, place = False, False, None
        while node in over:
            inside, node = node, over[node]
            if isinstance(node, ast.keyword) and node.arg == "service_name" or isinstance(node, ast.Dict) and any(
                value is inside and getattr(key, "value", None) == "service_name" for key, value in zip(node.keys, node.values)
            ):
                break  # it goes on with its name, to the API or to whoever shows it
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "as_text":
                safe = True
            if isinstance(node, ast.FormattedValue) or isinstance(node, ast.keyword) and node.arg in SAID:
                said = True
            if isinstance(node, (ast.If, ast.IfExp)) and node.test is inside:
                break  # it asks if there is one
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                place = node.name
                break
        if place and said or safe and place:
            found.append((place, safe))
    return found


@pytest.mark.parametrize("code, found", [
    ("def f(o):\n e.add_field(name='Service', value=o['service_name'])", [("f", False)]),
    ("def f(o):\n e.add_field(name='Service', value=as_text(o.get('service_name') or 'N/A'))", [("f", True)]),
    ("def f(o):\n return f\"**{o['service_name'][:50]}**\"", [("f", False)]),
    ("async def f(service_name):\n e = Embed(description=f'({service_name})')", [("f", False)]),
    ("def f(service_name):\n make(service_name=service_name)", []),
    ("def f(self):\n e.add_field(name='Request', value=self.service_description.value)", [("f", False)]),
    ("def f(self):\n post({'service_name': f'[CUSTOM] {self.service_description.value}'})", []),
    ("def f(service_name):\n if service_name:\n  e.add_field(name='Service', value=service_name)", [("f", False)]),
    ("def f(self):\n make(service_name=f'[CUSTOM] {self.service_description.value}')", []),
    ("def f(service_name):\n said = {'start': {'booster': f'({service_name})'}}", [("f", False)]),
    ("def f(o):\n name = as_text(o['service_name'])", [("f", True)]),
])
def test_the_search_sees_each_way_of_writing_it(code, found):
    assert _reads(code) == found


NOT_FOR_DISCORD = {
    "cogs/order_export.py",  # it goes to the addon: the game knows nothing of links
}


def test_every_text_of_the_bot_with_the_name_is_here():
    """One without as_text shows only the text of a link. A new one needs its message above."""
    places = {
        f"{name} {function}": safe for path in SOURCES if (name := path.relative_to(BOT).as_posix()) not in NOT_FOR_DISCORD
        for function, safe in sorted(_reads(path.read_text(encoding="utf-8")), key=lambda one: -one[1])  # the unsafe one last
    }

    assert [place for place, safe in places.items() if not safe] == []
    assert places.keys() - MESSAGES.keys() == MESSAGES.keys() - places.keys() == set()


# ------------------------------------------------------------------------------------ the character of somebody


HIS = {"character_name": "[a](https://a.test)", "character_realm": "[b](https://b.test)"}


async def test_the_character_of_somebody_who_is_paid(export, api):  # noqa: F811
    """An admin reads it, when they are asked and in the list. The code for the addon has the name as it is, and the API makes it."""
    said = await export(to_open=[to_open(NUMBER, "b-1", 5, to="-".join(HIS.values()))])

    assert len(said) == 2
    for one in said:
        assert_shown([one["embed"]])


async def test_the_character_that_received_a_payout(world):
    await ask(
        HOOKS.handle_booster_payout, order_number=NUMBER, booster_discord_id="111", gold_amount=5,
        character_received=HIS["character_name"], realm_received=HIS["character_realm"],
    )

    assert_shown(world.booster.dms)


@pytest.mark.parametrize("command, args", [
    (CharactersCog.link_character, ("n", "r", SimpleNamespace(value="EU"), SimpleNamespace(value="Horde"))),
    (CharactersCog.verify_character, ("IBV-Thrall-Draenor-EU-Horde-68c7bd6219",)),
    (CharactersCog.my_character, ()), (CharactersCog.set_payout_alt, ("n", "r")), (CharactersCog.set_payout_alt, ()),
    (CharactersCog.admin_link, (FakeMember(5, "Somebody"), "n", "r", SimpleNamespace(value="EU"), SimpleNamespace(value="Horde"))),
], ids=["link", "verify", "mine", "another one for the gold", "the same one for the gold", "by an admin"])
async def test_the_character_that_somebody_linked(command, args, world):
    saved = {
        **HIS, "region": "eu", "faction": "horde", "verified": True, "linked_by": "self", "verified_at": None,
        "payment_character_name": HIS["character_name"], "payment_character_realm": HIS["character_realm"],
        "payout_name": HIS["character_name"], "payout_realm": HIS["character_realm"],
    }
    world.bot.api_client = SimpleNamespace(session=SimpleNamespace(**{
        verb: lambda *args, **kwargs: FakeReply(200, saved) for verb in ("get", "post")
    }))

    assert_shown(await world.use(command, CharactersCog(world.bot), *args))
    if command is CharactersCog.admin_link:
        assert_shown(args[0].dms)
