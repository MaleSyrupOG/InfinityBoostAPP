"""/schedule: the form says how far ahead a time can be, and a refusal says why. The backend owns the limit."""
from types import SimpleNamespace
from urllib.parse import parse_qsl

import aiohttp
import pytest

from cogs.advertiser import BookOrderModal
from cogs.orders import CustomOrderModal, OrdersCog
from shared_api import SharedAPIClient
from tests.fakes import FakeChannel, FakeReply, embed_fields, fill, listed_service, wallet

SERVICE = listed_service()
REASON = "Provide a time within the next 45 days"
MAY_EXIST = "The server does not answer, so your order may be made already. Look in `/my-orders` before you order it again."
MAY_BE_BOOKED = "The server does not answer, so the order may be booked already. Look in `/my-ad-orders` before you book it again."
# What FastAPI answers to a malformed request: a list for whoever writes the bot.
MALFORMED = (422, {"detail": [{"loc": ["body", "total_gold"], "msg": "Input should be greater than 0"}]})
BROKEN = (500, {"detail": "Internal server error (KeyError)"})
UNREACHABLE = None


@pytest.fixture
def backend(fake_bot):
    """The real API client over a session with one answer for each path. Keeps what was asked.

    An answer can depend on what the query asks. The customer has no balance.
    """
    answers = {
        "/config": (200, {"booster_earnings_rate": 0.65, "schedule_max_days": 45}),
        "/games": (200, [{"id": "g-1", "name": "World of Warcraft"}]),
        "/bot/services": (200, [SERVICE]),
        "/bot/quote": wallet(), "/bot/permission": (200, {"allowed": True}),
    }
    asked, params = [], []

    def request(url, **kwargs):
        path, _, query = url.partition("?")
        asked.append((path, kwargs.get("json")))
        params.append(kwargs.get("params"))
        answer = answers[path](dict(parse_qsl(query))) if callable(answers[path]) else answers[path]
        if answer is UNREACHABLE:
            raise aiohttp.ClientConnectionError("no route")
        return FakeReply(*answer)

    session = SimpleNamespace(get=request, post=request)
    fake_bot.shared_api = SharedAPIClient(SimpleNamespace(api_client=SimpleNamespace(session=session)))
    return SimpleNamespace(answers=answers, asked=asked, params=params)


@pytest.fixture
def interact(fake_guild):
    """What Discord gives to a command, a menu or a form. Keeps what the person sees."""
    def build(**values):
        said, forms, menus = [], [], []

        async def defer(**kwargs):
            return None

        async def send(content=None, **kwargs):
            assert kwargs["ephemeral"]  # only who asks reads it
            said.append(content if content is not None else kwargs)
            if "view" in kwargs:
                menus.append(kwargs["view"])

        async def send_modal(modal):
            forms.append(modal)

        return SimpleNamespace(
            guild=fake_guild, said=said, forms=forms, menus=menus,
            user=SimpleNamespace(id=222, name="Customer", avatar=None, display_avatar=None, roles=[]),
            response=SimpleNamespace(defer=defer, send_modal=send_modal), followup=SimpleNamespace(send=send),
            **values,
        )
    return build


@pytest.fixture
def tickets_opened(monkeypatch):
    opened = []

    async def create_payment_ticket(self, **order):
        opened.append(order["order_number"])
        return FakeChannel(77, "payment-wow-0001")

    monkeypatch.setattr(OrdersCog, "create_payment_ticket", create_payment_ticket)
    return opened


@pytest.fixture
def open_form(fake_bot, backend, interact):
    """Run the command, choose the service and get the form."""
    async def run(command=OrdersCog.schedule_boost):
        event = interact(data={"values": [SERVICE["id"]]})
        await command.callback(OrdersCog(fake_bot), event)
        await event.said[0]["view"].children[0].callback(event)
        return event.forms[0]
    return run


async def send_form(form, event, **values):
    fill(form, **values)
    await form.on_submit(event)
    return event.said


def asked_for(backend) -> dict:
    """The last order that the bot asked the API for."""
    return [order for path, order in backend.asked if path == "/bot/orders"][-1]


# -------------------------------------------------------------------- the form


@pytest.mark.parametrize("config, placeholder", [
    ((200, {"schedule_max_days": 45}), "YYYY-MM-DD HH:MM, within the next 45 days"),
    ((200, {"schedule_max_days": 1}), "YYYY-MM-DD HH:MM, within the next 1 day"),
    # It opens all the same: whoever goes over the limit reads it in the answer.
    ((200, {}), "YYYY-MM-DD HH:MM"),
    (BROKEN, "YYYY-MM-DD HH:MM"),
    (UNREACHABLE, "YYYY-MM-DD HH:MM"),
], ids=["45 days", "one day", "an older API", "error", "no connection"])
async def test_the_form_says_how_far_ahead_the_time_can_be(config, placeholder, open_form, backend):
    backend.answers["/config"] = config

    field = (await open_form()).schedule_time.to_component_dict()  # what Discord receives

    assert field["placeholder"] == placeholder
    assert field["label"] == "Preferred Date and Time (UTC)"
    assert len(field["placeholder"]) <= 100 and len(field["label"]) <= 45  # its limits


async def test_a_failure_for_somebody_else_does_not_take_the_limit_from_the_form(fake_bot, backend, interact):
    cog, first = OrdersCog(fake_bot), interact(data={"values": [SERVICE["id"]]})
    await OrdersCog.schedule_boost.callback(cog, first)
    backend.answers["/config"] = UNREACHABLE
    await OrdersCog.schedule_boost.callback(cog, interact())

    await first.said[0]["view"].children[0].callback(first)  # their menu was already open

    assert first.forms[0].schedule_time.placeholder == "YYYY-MM-DD HH:MM, within the next 45 days"


async def test_an_order_for_now_asks_for_no_time(open_form, backend):
    form = await open_form(OrdersCog.create_order)

    assert form.schedule_time is None
    assert "/config" not in [path for path, _ in backend.asked]


# ------------------------------------------------------------------ the answer


THRALL = {"character": "Thrall", "realm": "Draenor", "place": "eu:horde"}


@pytest.mark.parametrize("answer, said", [
    ((422, {"detail": REASON}), REASON),
    (BROKEN, MAY_EXIST),
    (MALFORMED, MAY_EXIST),
    (UNREACHABLE, MAY_EXIST),
], ids=["too far", "error", "malformed", "no connection"])
async def test_the_customer_reads_why_the_time_was_refused(
    answer, said, open_form, backend, interact, tickets_opened,
):
    form = await open_form()
    backend.answers["/bot/orders"] = answer

    assert await send_form(form, interact(), schedule_time="2090-01-01 20:00", **THRALL) == [said]

    (order,) = [order for path, order in backend.asked if path == "/bot/orders"]
    assert order["scheduled_for"] == "2090-01-01T20:00:00+00:00"
    assert tickets_opened == []


async def test_an_accepted_time_is_confirmed_as_before(open_form, backend, interact, tickets_opened):
    form = await open_form()
    backend.answers["/bot/orders"] = (
        200, {"order_number": "WOW-0001", "total_gold": 100000, "scheduled_for": "2090-01-01T20:00:00"},
    )

    message, _ = await send_form(form, interact(), schedule_time="2090-01-01 20:00", **THRALL)

    assert message["embed"].title == "📦 Order Created"
    assert embed_fields(message["embed"])["Requested Time"].endswith(" (Jan 1, 2090, 20:00 UTC)")
    assert tickets_opened == ["WOW-0001"]


@pytest.mark.parametrize("form, values, general", [
    (CustomOrderModal, {"service_description": "A raid", **THRALL}, MAY_EXIST),
    (BookOrderModal, {
        "customer_discord_id": "222", "service_description": "A raid", "total_gold": "50000",
        "character_info": "Thrall - Draenor (EU/Horde)",
    }, MAY_BE_BOOKED),
], ids=["custom order", "booked by an advertiser"])
@pytest.mark.parametrize("answer", [
    (400, {"detail": "Service not found"}), BROKEN, MALFORMED, UNREACHABLE,
], ids=["refused", "error", "malformed", "no connection"])
async def test_the_other_forms_still_answer_when_there_is_no_order(
    answer, form, values, general, fake_bot, backend, interact, tickets_opened,
):
    backend.answers["/bot/orders"] = answer
    said = "Service not found" if answer and answer[0] == 400 else general
    cog = SimpleNamespace(api=fake_bot.shared_api, bot=fake_bot)

    assert await send_form(form(cog), interact(), **values) == [said]

    assert tickets_opened == []
