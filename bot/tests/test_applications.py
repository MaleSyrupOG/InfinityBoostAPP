"""An application to be a booster or an advertiser, sent from the web or with its command, reaches the staff."""
import json
from types import SimpleNamespace

import pytest

import webhook_handlers
from cogs.applications import AdvertiserApplicationModal, ApplicationsCog, BoosterApplicationModal
from config import Config
from shared_api import ApplicationsAPIClient
from tests.fakes import FakeChannel, FakeReply, embed_fields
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

    session = SimpleNamespace(post=post, patch=patch)
    fake_bot.applications_api = ApplicationsAPIClient(SimpleNamespace(api_client=SimpleNamespace(session=session)))
    fake_bot.cogs["ApplicationsCog"] = ApplicationsCog(fake_bot)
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


async def test_the_staff_gets_the_application_of_an_advertiser_with_its_buttons(fake_bot, interact, saved, staff_channel):  # noqa: F811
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
    (message,) = staff_channel.sent
    assert message.embed.title == "New Advertiser Application"
    assert embed_fields(message.embed)["Character"] == "Thrall-Illidan"
    assert [(button.item.label, button.custom_id) for button in message.view.children] == [
        ("Approve", f"advapp:review:approve:{APPLICATION}"), ("Reject", f"advapp:review:deny:{APPLICATION}"),
    ]
    assert saved == [(f"/bot/advertiser-applications/{APPLICATION}/message", {"discord_message_id": str(message.id)})]
