"""The API decides who moves an order and what it takes, and whoever is refused in Discord reads why."""
from types import SimpleNamespace

import aiohttp
import pytest

from cogs.advertiser import BookOrderModal
from cogs.tickets import BoosterCog
from shared_api import SharedAPIClient
from tests.fakes import FakeMember, FakeReply

NUMBER = "WOW-0001"
TRACKING = f"/bot/orders/{NUMBER}/tracking"


@pytest.fixture
def backend(fake_bot):
    """The real API client over a session with one answer for each request. Keeps what was asked."""
    answers, asked = {}, []

    def verb(name):
        def request(url, json=None, **kwargs):
            asked.append((name, url, json))
            answer = answers[name, url]
            if answer is None:
                raise aiohttp.ClientConnectionError("no route")
            return FakeReply(*answer)
        return request

    session = SimpleNamespace(**{name: verb(name) for name in ("get", "post", "patch")})
    fake_bot.api_client = SimpleNamespace(session=session)
    fake_bot.shared_api = SharedAPIClient(fake_bot)
    return SimpleNamespace(answers=answers, asked=asked)


def _interaction(user, guild, said):
    async def defer(**kwargs):
        return None

    async def send(content=None, **kwargs):
        assert kwargs["ephemeral"]
        said.append(content or kwargs["embed"].title)

    return SimpleNamespace(
        user=user, guild=guild, response=SimpleNamespace(defer=defer), followup=SimpleNamespace(send=send),
    )


# ------------------------------------------------------------------------------- the stages


@pytest.fixture
def track(backend, fake_bot, fake_guild, booster_cog):
    booster_cog.api = fake_bot.shared_api

    async def run(user):
        said = []
        await BoosterCog.update_track.callback(
            booster_cog, _interaction(user, fake_guild, said), NUMBER, SimpleNamespace(value="preparing"),
        )
        return said
    return run


@pytest.fixture(autouse=True)
def order(backend, make_order):
    backend.answers["get", f"/bot/orders/{NUMBER}"] = (200, make_order(status="in_progress", booster_discord_id="111"))


@pytest.mark.parametrize("who", ["the booster", "somebody else"])
async def test_the_api_hears_who_moves_the_stage(who, track, backend, booster_member, fake_guild):
    """An admin moves them too: the bot does not say no before asking."""
    by = booster_member if who == "the booster" else fake_guild.add_member(FakeMember(333, "Bea", role_ids=(50,)))
    backend.answers["patch", TRACKING] = (200, {"success": True})

    said = await track(by)

    assert backend.asked[-1] == ("patch", TRACKING, {"step": "preparing", "discord_id": str(by.id)})
    assert said[0].startswith("✅ Order **WOW-0001** is at a new stage: ")


@pytest.mark.parametrize("answer, reason", [
    ((403, {"detail": "Your account has been suspended"}), "Your account has been suspended"),
    ((409, {"detail": "This order has been reassigned to another booster. Your update cannot be applied."}),
     "This order has been reassigned to another booster. Your update cannot be applied."),
    ((400, {"detail": "Invalid step transition: waiting → final_stage"}), "Invalid step transition: waiting → final_stage"),
    (None, "The server does not answer, so the stage of order **WOW-0001** may be saved already. See [the page of the order](https://app.test/lookup?order=WOW-0001) before you try again."),
])
async def test_whoever_cannot_move_it_reads_why(answer, reason, track, backend, booster_member):
    backend.answers["patch", TRACKING] = answer

    assert await track(booster_member) == [reason]


async def test_a_progress_update_says_the_reason_too(backend, fake_bot, fake_guild, booster_cog, booster_member):
    booster_cog.api = fake_bot.shared_api
    backend.answers["post", f"/bot/orders/{NUMBER}/progress"] = (403, {"detail": "Your account has been suspended"})
    said = []

    await BoosterCog.post_progress.callback(
        booster_cog, _interaction(booster_member, fake_guild, said), NUMBER, "Half way", 50,
    )

    assert said == ["Your account has been suspended"]


# ------------------------------------------------------------------- what an advertiser books


@pytest.fixture
def book(backend, fake_bot, fake_guild, booster_member):
    async def run(**values):
        form, said = BookOrderModal(SimpleNamespace(api=fake_bot.shared_api, bot=fake_bot)), []
        for name, value in {
            "customer_discord_id": "222", "service_description": "A raid", "character_info": "Thrall - Draenor (EU/Horde)",
            "total_gold": "500000", "notes": "", **values,
        }.items():
            getattr(form, name)._value = value
        await form.on_submit(_interaction(booster_member, fake_guild, said))
        return said
    return run


@pytest.mark.parametrize("written, read", [
    ("Élan - Chants éternels (EU/Horde)", ("Élan", "Chants éternels", "eu", "horde")),
    ("Ølaf - Azjol-Nerub (us/alliance)", ("Ølaf", "Azjol-Nerub", "us", "alliance")),
    ("Жанна - Гордунни (EU / Alliance)", ("Жанна", "Гордунни", "eu", "alliance")),
    ("전사님 - 아즈샤라 (KR/Horde)", ("전사님", "아즈샤라", "kr", "horde")),
    ("Thrall - Aggra (Português) (EU/Alliance)", ("Thrall", "Aggra (Português)", "eu", "alliance")),
    # As the bot writes one everywhere, which is how the form asks for it now
    ("Brannor-Azjol-Nerub (EU Horde)", ("Brannor", "Azjol-Nerub", "eu", "horde")), ("Ølaf-Aggra (Português) (us alliance)", ("Ølaf", "Aggra (Português)", "us", "alliance")),
])
async def test_the_character_gets_to_the_api_as_it_was_written(written, read, book, backend):
    backend.answers["post", "/bot/orders"] = (200, {
        "order_number": NUMBER, "total_gold": 500000, "advertiser_cut": 75000, "commission_rate_display": "15%",
    })

    said = await book(character_info=written)

    sent = next(body for method, path, body in backend.asked if path == "/bot/orders")
    assert tuple(sent[field] for field in ("character_name", "character_realm", "region", "faction")) == read
    assert said == ["📦 Order Booked"]


@pytest.mark.parametrize("written", [
    "Thrall-Draenor", "Thrall", "Thrall Draenor (EU/Horde)", "Thrall - Draenor (MX/Horde)", "Thrall - Draenor (EU/Hrode)",
    "Thrall - (EU/Horde)",
    # Who receives the gold and who can invite them depend on the two
    "Thrall - Draenor", "Thrall - Aggra (Português)", "Thrall - Draenor (TW)", "Thrall - Draenor (Alliance)", "Thrall - Draenor (/Horde)",
    "Thrall - Draenor (EU/)", "Thrall - Draenor ()",
])
async def test_nothing_is_guessed_about_the_character(written, book, backend):
    """The realm was booked as "Unknown", the region as EU and the faction as Horde, with a payment ticket for the customer."""
    assert await book(character_info=written) == [
        "Write the character as `Name-Realm (EU Horde)`. The region is EU, US, KR or TW, and the faction Alliance or Horde."
    ]
    assert backend.asked == []


async def test_the_advertiser_reads_what_the_api_refuses(book, backend):
    """A list with one reason for each wrong field, as the validation of the API answers."""
    backend.answers["post", "/bot/orders"] = (422, {"detail": [
        {"type": "value_error", "loc": ["body", "discord_id"], "msg": "Value error, A Discord ID has 17 to 20 digits"},
        {"type": "value_error", "loc": ["body", "character_name"], "msg": "Value error, The character name must have letters"},
    ]})

    assert await book(character_info="Thr@ll - Draenor (EU/Horde)") == [
        "A Discord ID has 17 to 20 digits\nThe character name must have letters"
    ]


async def test_a_malformed_request_is_not_shown_to_anybody(book, backend):
    backend.answers["post", "/bot/orders"] = (422, {"detail": [
        {"type": "missing", "loc": ["body", "region"], "msg": "Field required"},
    ]})

    assert await book() == [
        "The server does not answer, so the order may be booked already. Look in `/my-ad-orders` before you book it again."]


def test_a_note_of_progress_is_as_long_as_the_order_can_keep():
    """Discord stops whoever writes more. The API refused it, and the booster only read that it failed."""
    command = BoosterCog.booster_group.get_command("progress")

    assert command.get_parameter("message").max_value == 500
