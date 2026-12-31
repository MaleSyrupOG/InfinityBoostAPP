"""What the backend keeps until Discord has said it, a private message or a notice for the admins: once, whether the webhook brings it or
the bot asks for it.

Covers:
- What the bot did not hear while it was off is said when it is back, and marked
- The webhook and the pass at once say it once, also if the API does not hear that it was said
- Somebody with their private messages closed does not get it for ever, and an error of Discord is tried again
- The reminder of a run has the button to say that they cannot come, and the other messages are as before
"""
import asyncio
import json
from types import SimpleNamespace

import discord
import pytest
from discord.ext import tasks

import webhook_handlers
from cogs.notices import NoticesCog
from config import Config
from tests.fakes import FakeChannel, FakeMember, embed_fields, forbidden


def notice(ident="n-1", discord_id="111", **more) -> dict:
    """As GET /bot/notices and the webhook give it (backend/tests/test_raid_notices.py)."""
    return {
        "notice_id": ident, "discord_id": discord_id, "title": "Out of RUN-12", "message": "You are out of RUN-12.", "status": "run_out",
        "order_number": None, "service_name": None, "url": "/booster/raids/12", **more,
    }


@pytest.fixture
def cog(fake_bot, fake_api, monkeypatch):
    monkeypatch.setattr(tasks.Loop, "start", lambda self, *args, **kwargs: None)
    monkeypatch.setattr(Config, "BOT_API_KEY", "test-key")
    monkeypatch.setattr(webhook_handlers, "_bot", fake_bot)
    made = fake_bot.cogs["NoticesCog"] = NoticesCog(fake_bot)
    return made


@pytest.fixture
def kept(fake_api):
    """What the backend keeps. `fails`: it does not hear that something was said."""
    state = SimpleNamespace(notices=[notice()], fails=False)

    def said(ident):
        if state.fails:
            return None
        state.notices = [one for one in state.notices if one["notice_id"] != ident]
        return {"success": True}

    fake_api.responses |= {"get_unsaid_notices": lambda: [dict(one) for one in state.notices], "notice_said": said}
    return state


async def _pass(cog) -> None:
    await cog.follow_notices_task.coro(cog)


async def _webhook(**body) -> tuple[int, dict]:
    async def read():
        return body

    answer = await webhook_handlers.handle_notification(SimpleNamespace(headers={"X-Bot-Key": "test-key"}, json=read))
    return answer.status, json.loads(answer.body)


def titles(member: FakeMember) -> list[str]:
    return [message["embed"].title for message in member.dms]


async def test_what_was_not_heard_is_said_once_when_the_bot_is_back(cog, kept, booster_member):
    kept.notices.append(notice("n-2", title="Out of RUN-13"))

    for _ in range(3):
        await _pass(cog)

    assert titles(booster_member) == ["↩️ Out of RUN-12", "↩️ Out of RUN-13"] and kept.notices == []
    fields = embed_fields(booster_member.dms[0]["embed"])
    assert fields == {"On the Website": "[The page of the run](https://app.test/booster/raids/12)"}


async def test_the_webhook_says_it_and_marks_it(cog, kept, booster_member):
    assert await _webhook(**notice()) == (200, {"success": True, "delivered": True})
    await _pass(cog)

    assert len(booster_member.dms) == 1 and kept.notices == []


async def test_both_at_once_say_it_once(cog, kept, booster_member, monkeypatch):
    waits = asyncio.Event()
    send = FakeMember.send

    async def slow(self, *args, **kwargs):
        waits.set()
        for _ in range(5):
            await asyncio.sleep(0)
        return await send(self, *args, **kwargs)

    monkeypatch.setattr(FakeMember, "send", slow)
    first = asyncio.create_task(_pass(cog))
    await waits.wait()
    assert (await _webhook(**notice()))[0] == 200
    await first

    assert len(booster_member.dms) == 1


async def test_a_list_that_was_read_before_does_not_say_it_again(cog, kept, fake_api, booster_member):
    """The webhook comes while the API answers the pass."""
    listed = [notice()]

    async def bring_it():
        await _webhook(**notice())
        return listed

    cog.api.get_unsaid_notices = bring_it
    await _pass(cog)

    assert len(booster_member.dms) == 1


async def test_the_api_that_did_not_hear_it_hears_it_later(cog, kept, booster_member):
    kept.fails = True
    await _webhook(**notice())
    await _pass(cog)
    assert len(kept.notices) == 1

    kept.fails = False
    await _pass(cog)

    assert kept.notices == [] and len(booster_member.dms) == 1


@pytest.mark.parametrize("error, is_settled", [
    (forbidden(), True), (discord.HTTPException(SimpleNamespace(status=503, reason="Busy"), "Try again"), False),
])
async def test_who_cannot_be_told(error, is_settled, cog, kept, booster_member):
    booster_member.dm_error = error
    await _pass(cog)
    assert (kept.notices == []) is is_settled

    booster_member.dm_error = None
    await _pass(cog)

    assert len(booster_member.dms) == (0 if is_settled else 1) and kept.notices == []


async def test_somebody_whose_account_is_gone_is_settled(cog, kept):
    kept.notices = [notice(discord_id="999999")]

    await _pass(cog)

    assert kept.notices == []


async def test_one_that_fails_does_not_stop_the_others(cog, kept, booster_member, customer_member):
    booster_member.dm_error = RuntimeError("Something else")
    kept.notices = [notice(), notice("n-2", "222")]

    await _pass(cog)

    assert len(customer_member.dms) == 1 and [one["notice_id"] for one in kept.notices] == ["n-1"]


async def test_nothing_is_said_while_the_api_does_not_answer(cog, fake_api, booster_member):
    fake_api.responses["get_unsaid_notices"] = None

    await _pass(cog)

    assert booster_member.dms == []


async def test_the_reminder_has_its_button(cog, kept, booster_member):
    kept.notices = [notice(status="run_soon", title="RUN-12 Starts Soon")]

    await _pass(cog)

    sent, = booster_member.dms
    assert sent["embed"].title == "⏰ RUN-12 Starts Soon"
    assert [one.item.custom_id for one in sent["view"].children] == ["raid:leave:12"]


# --------------------------------------------------------------------------------------- for the admins


FOR_ADMINS = {
    "notice_id": "a-1", "title": "RUN-12 Has No Leader", "message": "Choose another one.", "url": "/admin/raids/12", "order_number": None,
    "call_admins": True, "ticket": None,
}


@pytest.fixture
def alerts(fake_guild, monkeypatch):
    """The channel of the admins."""
    monkeypatch.setattr(Config, "SLA_ALERT_CHANNEL_ID", 60)
    return fake_guild.add_channel(FakeChannel(60, "alerts"))


async def _tell_admins() -> tuple[int, dict]:
    async def read():
        return dict(FOR_ADMINS)

    answer = await webhook_handlers.handle_admin_notice(SimpleNamespace(headers={"X-Bot-Key": "test-key"}, json=read))
    return answer.status, json.loads(answer.body)


@pytest.mark.parametrize("by", ["the pass", "the webhook"])
async def test_the_channel_of_the_admins_says_it_once(by, cog, kept, alerts):
    kept.notices = [FOR_ADMINS]
    if by == "the webhook":
        assert await _tell_admins() == (200, {"success": True, "delivered": True})
    for _ in range(2):
        await _pass(cog)

    written, = alerts.sent
    assert (written.content, written.embed.title, written.embed.description) == ("<@&40>", "RUN-12 Has No Leader", "Choose another one.")
    assert embed_fields(written.embed) == {"On the Website": "[The page of the run](https://app.test/admin/raids/12)"} and kept.notices == []


@pytest.mark.parametrize("why", ["no channel", "no permission", "no server"])
async def test_what_the_channel_does_not_take_waits(why, cog, kept, alerts, fake_guild, monkeypatch):
    """An admin can solve it, and until then somebody waits for them."""
    async def refuse(*_, **__):
        raise forbidden()

    kept.notices = [FOR_ADMINS]
    with monkeypatch.context() as broken:
        if why == "no channel":
            broken.setattr(Config, "SLA_ALERT_CHANNEL_ID", 0)
        elif why == "no permission":
            broken.setattr(alerts, "send", refuse)
        else:
            broken.setattr(fake_guild, "unavailable", True)
        await _pass(cog)
        assert (await _tell_admins())[1].get("delivered") is not True
    assert kept.notices == [FOR_ADMINS] and alerts.sent == []

    await _pass(cog)

    assert len(alerts.sent) == 1 and kept.notices == []


async def test_a_notice_that_nobody_keeps_is_as_before(cog, kept, fake_api, booster_member):
    body = {name: value for name, value in notice(url=None, order_number="WOW-0001", status="confirmed").items() if name != "notice_id"}

    assert await _webhook(**body) == (200, {"success": True, "delivered": True})
    assert await _webhook(**body) == (200, {"success": True, "delivered": True})  # it can be true twice

    assert len(booster_member.dms) == 2 and "view" not in booster_member.dms[0] and fake_api.called("notice_said") == []
