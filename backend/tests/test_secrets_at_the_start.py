"""The API does not start with a secret that somebody else can know: the text of an example, or one that is short enough to be found."""

from __future__ import annotations

import inspect

import pytest

from app import main
from app.config import Settings, refuse_weak_secrets

GOOD = {
    "database_url": f"postgresql+asyncpg://app_user:{'d' * 64}@db:5432/wow_pos?ssl=require", "redis_url": f"redis://:{'e' * 64}@redis:6379/0",
    "secret_key": "a" * 64, "bot_api_key": "b" * 64, "metrics_key": "c" * 64, "discord_bot_token": "MTIz.abc.def", "discord_client_secret": "x" * 32,
}


def _settings(**values) -> Settings:
    return Settings(_env_file=None, **{**GOOD, **values})


@pytest.mark.parametrize("values", [
    {}, {"metrics_key": "", "discord_bot_token": "", "discord_client_secret": ""}, {"redis_url": "redis://redis:6379/2"}, {"secret_key": "s" * 32},
], ids=["all of them", "without the monitoring nor Discord", "a Redis without a password", "the shortest one"])
def test_good_secrets_start(values):
    refuse_weak_secrets(_settings(**values))


@pytest.mark.parametrize("name, value", [
    ("secret_key", "your_secret_key_change_me"), ("bot_api_key", "your_bot_api_key_change_me"), ("bot_api_key", "Your_Bot_Api_Key_That_Is_Longer_Than_32"),
    ("secret_key", "s" * 31), ("bot_api_key", "b" * 31), ("metrics_key", "m" * 31), ("secret_key", ""), ("bot_api_key", ""), ("secret_key", " " * 40),
    ("previous_secret_key", "short"), ("previous_bot_api_key", "your_bot_api_key_change_me"),
    ("discord_bot_token", "your_discord_bot_token"), ("discord_client_secret", "your_discord_client_secret"),
])
def test_a_weak_one_says_which_one_it_is(name, value):
    with pytest.raises(RuntimeError, match=rf"^{name.upper()} ") as refused:
        refuse_weak_secrets(_settings(**{name: value}))

    assert not value.strip() or value not in str(refused.value)  # it is read in the log


@pytest.mark.parametrize("name, value", [
    ("database_url", "postgresql+asyncpg://app_user:your_secure_app_user_password@db:5432/wow_pos"), ("redis_url", "redis://:your_secure_redis_password@redis:6379/0"),
])
def test_the_passwords_inside_an_address_are_looked_at_too(name, value):
    with pytest.raises(RuntimeError, match=rf"^The password in {name.upper()} "):
        refuse_weak_secrets(_settings(**{name: value}))


def test_the_start_asks_it_before_anything_else():
    # The tests never run the lifespan: without this, nobody would miss it
    source = inspect.getsource(main.lifespan)
    assert source.count("refuse_weak_secrets(") == 1
    assert source.index("refuse_weak_secrets(") < source.index("_db_engine.connect()")
