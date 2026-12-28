"""What docker-compose.yml gives to the backend and to the bot is what they read.

A setting that is missing there does not fail: the piece uses the value written in its code, whatever the .env says.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.config import Settings

REPOSITORY = Path(__file__).resolve().parents[2]  # in the container it is `/`, with these two files (checks.yaml)
COMPOSE = (REPOSITORY / "docker-compose.yml").read_text(encoding="utf-8")

# Whoever deploys does not choose these: the value of the code is the right one, or nothing reads it.
OF_THE_CODE = {
    "backend": {
        "ACCESS_TOKEN_EXPIRE_MINUTES", "ALGORITHM", "APP_NAME", "BOOSTER_EARNINGS_RATE_BP", "COMPANION_REDIRECT_URI",
        "DEBUG", "GROUP_ROLL_SECONDS", "NGROK_DOMAIN", "ORDER_CHANNEL_ID", "PAYMENT_STALE_ALERT_HOURS",
        "PREVIOUS_BOT_API_KEY", "PREVIOUS_SECRET_KEY", "REFRESH_TOKEN_EXPIRE_DAYS", "REVIEW_REMINDER_DELAY_HOURS",
        "SECRET_KEY_ROTATED_AT", "SOLO_ROLL_SECONDS", "TICKET_CATEGORY_ID",
    },
    "bot": {"PRESENCE_GRACE_MINUTES", "PRESENCE_MANUAL_OVERRIDE_MINUTES"},
}


def _given(service: str) -> dict[str, str]:
    block = re.search(rf"^  {service}:\n(.*?)(?=^  \w|^\w)", COMPOSE, re.S | re.M)[1]
    return dict(re.findall(r"^      ([A-Z_]+): (.+)$", block, re.M))


def _read(service: str) -> set[str]:
    if service == "backend":
        return {name.upper() for name in Settings.model_fields}
    return set(re.findall(r'getenv\(\s*"([A-Z_]+)"', (REPOSITORY / "bot" / "config.py").read_text(encoding="utf-8")))


@pytest.mark.parametrize("service", ["backend", "bot"])
def test_a_server_gives_each_piece_the_settings_that_it_reads(service):
    assert _read(service) - _given(service).keys() == OF_THE_CODE[service]


def test_the_two_have_the_same_address_and_the_same_roles():
    backend, bot = _given("backend"), _given("bot")
    for name in ("FRONTEND_URL", "ADMIN_ROLE_ID", "BOOSTER_ROLE_ID", "ADVERTISER_ROLE_ID", "BOT_API_KEY"):
        assert backend[name] == bot[name], name
