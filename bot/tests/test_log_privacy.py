"""What the bot writes in its log says what happened, and not to whom: neither a name, nor a Discord ID, nor the code of a payout."""
import ast
import io
import logging
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from aiohttp.test_utils import TestClient, TestServer

import main
import webhook_handlers
from config import Config
from shared_api import SharedAPIClient
from tests.fakes import FakeReply
from webhook_server import create_webhook_app

BOT = Path(__file__).resolve().parents[1]
FILES = [*BOT.glob("*.py"), *BOT.glob("cogs/*.py")]
WHO, NAME = "912345678901234567", "maria.lopez"


@pytest.fixture
def written():
    """The log as the server has it."""
    root, out = logging.getLogger(), io.StringIO()
    handler = logging.StreamHandler(out)
    handler.setFormatter(main.PrivateFormatter(main.LOG_FORMAT))
    level = root.level
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    yield out
    root.setLevel(level)
    root.removeHandler(handler)


def test_the_real_log_is_written_so():
    source = (BOT / "main.py").read_text(encoding="utf-8")
    assert "_to_the_log.setFormatter(PrivateFormatter(" in source and "handlers=[_to_the_log]" in source


def test_no_discord_id_is_written(written):
    logger = logging.getLogger("anything")
    logger.info("Notification for %s", WHO)
    logger.info(f"{WHO}: gone")
    try:
        raise ValueError(f"404: no member {WHO}")
    except ValueError as error:
        logger.error("It failed: %s", error, exc_info=True)
    # The one of a channel is of nobody, and an order, its gold and an hour are read as they are
    logger.info("In <#%s>: WOW-0021 took %sg at 2026-12-31 04:00", WHO, 1_200_000)

    assert WHO not in written.getvalue().replace(f"<#{WHO}>", "") and written.getvalue().count("[REDACTED_ID]") == 4
    assert "Traceback" in written.getvalue()
    assert f"In <#{WHO}>: WOW-0021 took 1200000g at 2026-12-31 04:00" in written.getvalue()


@pytest.mark.parametrize("path, sent", [
    ("user-ban", {"ban": True, "reason": "They said maria.lopez"}), ("user-ban", {"ban": False}), ("user-kick", {}),
    ("notification", {"title": f"{NAME} left a review", "message": "x"}),
    ("payment-flagged", {"booster_name": NAME, "payment_code": "PAY-0123456789AB", "reason": f"{NAME} says less", "admin_discord_id": WHO}),
    ("dispute-created", {"order_number": "WOW-0021", "subject": f"{NAME} did not come", "description": f"{NAME} said tomorrow"}),
])
async def test_what_happens_to_somebody_is_written_without_who(path, sent, written, fake_bot, monkeypatch):
    monkeypatch.setattr(Config, "BOT_API_KEY", "test-key")
    monkeypatch.setattr(webhook_handlers, "_bot", fake_bot)
    async with TestClient(TestServer(create_webhook_app())) as client:
        await client.post(f"/webhook/{path}", json={"discord_id": WHO, "discord_username": NAME, **sent}, headers={"X-Bot-Key": "test-key"})

    assert "[Webhook]" in written.getvalue()
    assert [one for one in (WHO, NAME, "PAY-0123456789AB") if one in written.getvalue()] == []


@pytest.mark.parametrize("ask", [
    lambda api: api.accept_booster(1, "1", int(WHO)), lambda api: api.create_order({}), lambda api: api.create_transaction({}),
], ids=["most of them", "an order", "a payment"])
async def test_why_the_api_refuses_is_only_for_who_asked(ask, written):
    """The reason can name somebody."""
    def refuse(*_, **__):
        return FakeReply(409, {"detail": f"{NAME} is in RAID-0002 already"})
    api = SharedAPIClient(SimpleNamespace(api_client=SimpleNamespace(session=SimpleNamespace(post=refuse))))

    assert await ask(api) == {"error": f"{NAME} is in RAID-0002 already"}
    assert "409" in written.getvalue() and NAME not in written.getvalue()


# What says who somebody is, or opens something of theirs, and what they wrote. A ticket for the staff has the name of who opened it
OF_SOMEBODY = re.compile(
    r"\b(discord_username|booster_name|customer_name|display_name|payment_code|reason|subject|description)\b|\bchannel\.name\b|\b(interaction\.user|member|booster|winner|leader)(?!\.id)\b|title"
)


def _lines_of_the_log():
    """Each line that the bot writes: where it is, its own words, and what it puts in them."""
    for path in FILES:
        for call in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(call, ast.Call) and re.fullmatch(r"logger\.\w+", ast.unparse(call.func)):
                words, *said = call.args
                if isinstance(words, ast.Constant):
                    yield f"{path.name}:{call.lineno}", words.value, [ast.unparse(one) for one in said]
                else:
                    yield f"{path.name}:{call.lineno}", "", [ast.unparse(one) for one in call.args]


def test_no_line_of_the_log_names_somebody():
    assert [f"{where} {one}" for where, _, said in _lines_of_the_log() for one in said if OF_SOMEBODY.search(one)] == []
    # The whole answer of the API is read as text for nothing else
    assert [path.name for path in FILES if ".text()" in path.read_text(encoding="utf-8")] == []


def test_a_channel_is_written_so_that_it_can_be_read():
    """Whoever copied a wrong one in .env sees which one it was. Any other long number is hidden."""
    channels = [
        (where, before) for where, words, said in _lines_of_the_log() if "Invalid" not in words
        for before, one in zip(re.split(r"%[sd]", words), said) if re.search(r"(CHANNEL_ID|CATEGORY_ID|channel_id|channel\.id)$", one)
    ]

    assert channels and [where for where, before in channels if not before.endswith("<#")] == []
