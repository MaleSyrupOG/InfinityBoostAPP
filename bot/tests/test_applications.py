"""An application to be a booster or an advertiser, sent from the web or with its command, reaches the staff."""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import aiohttp
import pytest

import webhook_handlers
from cogs.applications import (
    AdvertiserApplicationModal, AdvertiserApplicationsCog, ApplicationsCog, BoosterApplicationModal,
)
from config import Config
from shared_api import ApplicationsAPIClient
from tests.fakes import FakeChannel, FakeMember, FakeReply, FakeRole, embed_fields, forbidden
from tests.test_schedule import interact  # noqa: F401  a fixture

APPLICATION = "00000000-0000-0000-0000-0000000000a1"
MESSAGE_PATH = f"/bot/booster-applications/{APPLICATION}/message"


@pytest.fixture
def saved(fake_bot):
    """The real API client. Keeps the messages that it says the application has."""
    messages = []

    def post(url, **kwargs):
        assert url in ("/bot/booster-applications", "/bot/advertiser-applications")
        return FakeReply(200, {"id": APPLICATION})

    def patch(url, **kwargs):
        messages.append((url, kwargs["json"]))
        return FakeReply(200, {"success": True})

    fake_bot.api_client = SimpleNamespace(session=SimpleNamespace(post=post, patch=patch))
    fake_bot.applications_api = ApplicationsAPIClient(fake_bot)
    fake_bot.cogs |= {
        "ApplicationsCog": ApplicationsCog(fake_bot), "AdvertiserApplicationsCog": AdvertiserApplicationsCog(fake_bot),
    }
    return messages


@pytest.fixture
def staff_channel(fake_guild, monkeypatch):
    channel = fake_guild.add_channel(FakeChannel(id=60, name="applications"))
    monkeypatch.setattr(Config, "BOOSTER_APPLICATIONS_CHANNEL_ID", channel.id)
    monkeypatch.setattr(Config, "ADVERTISER_APPLICATIONS_CHANNEL_ID", channel.id)
    return channel


@pytest.fixture
def from_the_web(fake_bot, monkeypatch):
    """What the backend sends after saving it (submit_application). The applicant may not be in the server."""
    async def send():
        monkeypatch.setattr(webhook_handlers, "_bot", fake_bot)
        monkeypatch.setattr(Config, "BOT_API_KEY", "test-key")

        async def body():
            return {
                "application_id": APPLICATION, "discord_id": "333", "discord_username": "newbooster",
                "character_name": "Thrall", "character_realm": "Illidan", "region": "EU", "specialties": ["raid"],
                "hours_per_week": 10, "raiderio_url": None, "warcraftlogs_url": None,
            }

        response = await webhook_handlers.handle_new_application(
            SimpleNamespace(headers={"X-Bot-Key": "test-key"}, json=body)
        )
        assert (response.status, json.loads(response.body)) == (200, {"success": True})
    return send


@pytest.fixture
def from_discord(fake_bot, interact):  # noqa: F811
    async def send():
        form = BoosterApplicationModal(fake_bot.applications_api, "EU", ["raid"], "trade")
        for name, value in {
            "character_name": "Thrall", "character_realm": "Illidan", "hours_per_week": "10",
            "experience": "Ten years of keys and raids",
        }.items():
            getattr(form, name)._value = value
        event = interact()
        event.user.display_avatar = SimpleNamespace(url="https://cdn.test/avatar.png")

        await form.on_submit(event)

        assert [message["embed"].title for message in event.said] == ["Application Submitted!"]
    return send


@pytest.mark.parametrize("entrance", ["from_the_web", "from_discord"])
async def test_the_staff_gets_the_application_with_its_buttons(entrance, request, saved, staff_channel):
    await request.getfixturevalue(entrance)()

    (message,) = staff_channel.sent
    assert message.embed.title == "New Booster Application"
    assert embed_fields(message.embed)["Character"] == "Thrall-Illidan"
    assert [(button.item.label, button.custom_id) for button in message.view.children] == [
        ("Approve", f"app:review:approve:{APPLICATION}"), ("Reject", f"app:review:deny:{APPLICATION}"),
    ]
    # The API needs it to delete the message when somebody reviews the application on the web.
    assert saved == [(MESSAGE_PATH, {"discord_message_id": str(message.id)})]


@pytest.fixture
def answer(fake_bot, fake_guild):
    """Somebody of the staff presses Approve (0) or Reject (1), writes the notes and sends them. What the channel reads."""
    async def press(message, button, notes=""):
        forms, said = [], []

        async def nothing(**kwargs):
            return None

        async def send_modal(form):
            forms.append(form)

        async def send(content, **kwargs):
            said.append(content)

        click = SimpleNamespace(
            user=FakeMember(888, "Boss", role_ids=(40,)), client=fake_bot, guild=fake_guild, message=message,
            response=SimpleNamespace(send_modal=send_modal, defer=nothing), followup=SimpleNamespace(send=send),
        )
        await message.view.children[button].callback(click)
        # The staff knows who reads what they write
        assert (forms[0].admin_notes.placeholder == "The applicant reads these notes") is (button == 1)
        forms[0].admin_notes._value = notes
        await forms[0].on_submit(click)
        return said
    return press


NOTES = "Come back with more keys"


@pytest.mark.parametrize("entrance", ["from_the_web", "from_discord", "an_advertiser_from_the_web", "an_advertiser_from_discord"])
@pytest.mark.parametrize("notes", [NOTES, ""], ids=["with notes", "without"])
async def test_whoever_is_rejected_in_discord_hears_the_same_as_from_the_web(
    entrance, notes, request, fake_bot, customer_member, saved, staff_channel, answer,
):
    """The page and the command promise a private message with the result. Only the answer of the web sent it."""
    of_an_advertiser = "advertiser" in entrance
    outside = fake_bot.users[333] = FakeMember(333, "newbooster")  # they can have left the server, or never been in it
    await request.getfixturevalue(entrance)()
    (message,) = staff_channel.sent

    said = await answer(message, 1, notes)

    applicant = outside if entrance == "from_the_web" else customer_member
    (told,) = applicant.dms
    assert told["embed"].title == ("Advertiser Application Update" if of_an_advertiser else "Application Update")
    fields = embed_fields(told["embed"])
    assert fields["Status"] == "Unfortunately, your application was not approved at this time."
    assert fields.get("Feedback") == (notes or None)
    assert "**rejected**" in said[0] and message.deleted

    applicant.dms.clear()
    assert await answered_on_the_web(fake_bot, request, of_an_advertiser, applicant, notes or None) == 200
    assert [dm["embed"].to_dict() for dm in applicant.dms] == [told["embed"].to_dict()]


async def answered_on_the_web(fake_bot, request, of_an_advertiser, applicant, notes) -> int:
    monkeypatch = request.getfixturevalue("monkeypatch")
    monkeypatch.setattr(webhook_handlers, "_bot", fake_bot)
    monkeypatch.setattr(Config, "BOT_API_KEY", "test-key")

    async def body():
        return {"discord_id": str(applicant.id), "approved": False, "admin_notes": notes, "discord_message_id": None}

    result = webhook_handlers.handle_advertiser_application_result if of_an_advertiser else webhook_handlers.handle_application_result
    return (await result(SimpleNamespace(headers={"X-Bot-Key": "test-key"}, json=body))).status


@pytest.mark.parametrize("error", [forbidden(), aiohttp.ClientConnectionError("no route")], ids=["closed", "no connection"])
@pytest.mark.parametrize("entrance", ["from_discord", "an_advertiser_from_discord"])
async def test_a_rejection_ends_though_nobody_can_be_told(
    entrance, error, request, customer_member, saved, staff_channel, answer,
):
    customer_member.dm_error = error
    await request.getfixturevalue(entrance)()
    (message,) = staff_channel.sent

    assert "**rejected**" in (await answer(message, 1, NOTES))[0] and message.deleted


@pytest.mark.parametrize("error", [forbidden(), aiohttp.ClientConnectionError("no route"), TimeoutError()], ids=lambda one: type(one).__name__)
@pytest.mark.parametrize("fails", ["finding them", "the role"])
@pytest.mark.parametrize("entrance", ["from_discord", "an_advertiser_from_discord"])
async def test_an_approval_ends_though_discord_does_not_answer(
    entrance, fails, error, request, fake_bot, fake_guild, customer_member, saved, staff_channel, answer, monkeypatch,
):
    """It is saved by then: nobody can press the button again."""
    failing = AsyncMock(side_effect=error)
    fake_guild.roles[70] = FakeRole(70)
    monkeypatch.setattr(Config, "ADVERTISER_ROLE_ID", 70)
    if fails == "the role":
        customer_member.add_roles = failing
    else:
        monkeypatch.setattr(fake_guild, "get_member", lambda _: None)
        monkeypatch.setattr(fake_guild, "fetch_member", failing)
    await request.getfixturevalue(entrance)()
    (message,) = staff_channel.sent

    assert "**approved**" in (await answer(message, 0))[0] and message.deleted
    assert failing.await_count == 1 and len(customer_member.dms) == (fails == "the role")


@pytest.mark.parametrize("of_an_advertiser", [False, True], ids=["booster", "advertiser"])
async def test_long_notes_of_the_web_are_cut_and_not_lost(of_an_advertiser, fake_bot, request, customer_member):
    """The page takes 2,000 characters and a field 1,024: Discord refused the whole message."""
    assert await answered_on_the_web(fake_bot, request, of_an_advertiser, customer_member, "x" * 2000) == 200

    assert embed_fields(customer_member.dms[0]["embed"])["Feedback"] == "x" * 1023 + "…"


@pytest.mark.parametrize("button", [0, 1], ids=["approve", "reject"])
@pytest.mark.parametrize("status, detail, said", [
    (403, "Your admin account has no permission to manage recruitment", "Your admin account has no permission to manage recruitment"),
    (400, "Application has already been reviewed", "Application has already been reviewed"),
    (500, "Internal Server Error", "Failed to process review."),
], ids=["no permission", "answered", "it fails"])
@pytest.mark.parametrize("entrance", ["from_discord", "an_advertiser_from_discord"])
async def test_an_answer_that_is_refused_says_why_and_does_nothing(
    entrance, status, detail, said, button, request, fake_bot, customer_member, saved, staff_channel, answer,
):
    """The message stays for whoever can answer it, and the applicant gets neither the role nor a message."""
    given = customer_member.add_roles = AsyncMock()
    await request.getfixturevalue(entrance)()
    (message,) = staff_channel.sent
    fake_bot.api_client.session.patch = lambda url, **kwargs: FakeReply(status, {"detail": detail})

    assert await answer(message, button) == [said]
    assert not message.deleted and not customer_member.dms and not given.called


@pytest.fixture
def an_advertiser_from_the_web(fake_bot, monkeypatch):
    """What the backend sends after saving it (submit_application of the advertisers)."""
    async def send():
        monkeypatch.setattr(webhook_handlers, "_bot", fake_bot)
        monkeypatch.setattr(Config, "BOT_API_KEY", "test-key")

        async def body():
            return {
                "application_id": APPLICATION, "discord_id": "222", "discord_username": "Customer",
                "character_name": "Thrall", "character_realm": "Illidan", "region": "EU", "experience_level": "some",
                "languages": ["English"], "availability": "10-20",
            }

        response = await webhook_handlers.handle_new_advertiser_application(
            SimpleNamespace(headers={"X-Bot-Key": "test-key"}, json=body)
        )
        assert (response.status, json.loads(response.body)) == (200, {"success": True})
    return send


@pytest.fixture
def an_advertiser_from_discord(fake_bot, interact):  # noqa: F811
    async def send():
        form = AdvertiserApplicationModal(fake_bot.applications_api, "EU", "some", "10-20")
        for name, value in {
            "character_name": "Thrall", "character_realm": "Illidan", "previous_communities": "", "languages": "English",
            "why_join": "I know a lot of people who buy",
        }.items():
            getattr(form, name)._value = value
        event = interact()
        event.user.display_avatar = SimpleNamespace(url="https://cdn.test/avatar.png")

        await form.on_submit(event)

        assert [message["embed"].title for message in event.said] == ["Application Submitted!"]
    return send


ADVERTISERS = pytest.mark.parametrize("entrance", ["an_advertiser_from_the_web", "an_advertiser_from_discord"])


@pytest.fixture(autouse=True)
def faces(customer_member):
    customer_member.display_avatar = SimpleNamespace(url="https://cdn.test/avatar.png")


@ADVERTISERS
async def test_the_staff_gets_the_application_of_an_advertiser_with_its_buttons(entrance, request, saved, staff_channel):
    await request.getfixturevalue(entrance)()

    (message,) = staff_channel.sent
    assert message.embed.title == "New Advertiser Application"
    assert embed_fields(message.embed)["Character"] == "Thrall-Illidan"
    assert [(button.item.label, button.custom_id) for button in message.view.children] == [
        ("Approve", f"advapp:review:approve:{APPLICATION}"), ("Reject", f"advapp:review:deny:{APPLICATION}"),
    ]
    assert saved == [(f"/bot/advertiser-applications/{APPLICATION}/message", {"discord_message_id": str(message.id)})]


@ADVERTISERS
@pytest.mark.parametrize("button, approved", [(0, True), (1, False)], ids=["approve", "reject"])
async def test_the_staff_answers_an_advertiser_from_their_channel(
    entrance, button, approved, request, fake_guild, customer_member, saved, staff_channel, answer, monkeypatch,
):
    """Whoever is approved gets the role and the welcome, wherever they applied: the message says who they are."""
    role = fake_guild.roles[70] = FakeRole(70, "Advertiser")
    monkeypatch.setattr(Config, "ADVERTISER_ROLE_ID", role.id)
    given = []

    async def add_roles(*roles, reason):
        given.extend(roles)

    customer_member.add_roles = add_roles
    await request.getfixturevalue(entrance)()
    (message,) = staff_channel.sent

    said = await answer(message, button)

    assert saved[-1] == (f"/bot/advertiser-applications/{APPLICATION}/review", {"approved": approved})
    assert message.deleted and ("**approved**" if approved else "**rejected**") in said[0]
    assert given == ([role] if approved else [])
    assert [dm["embed"].title for dm in customer_member.dms] == (
        ["Welcome to Infinity Boost Advertisers!"] if approved else ["Advertiser Application Update"]
    )
