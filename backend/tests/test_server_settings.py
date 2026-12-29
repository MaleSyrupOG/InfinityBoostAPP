"""What docker-compose.yml gives to the backend and to the bot is what they read.

A setting that is missing there does not fail: the piece uses the value written in its code, whatever the .env says.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.config import Settings

REPOSITORY = Path(__file__).resolve().parents[2]  # in the container it is `/`, with these files (checks.yaml)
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
    for name in ("FRONTEND_URL", "OWNER_DISCORD_ID", "ADMIN_ROLE_ID", "BOOSTER_ROLE_ID", "ADVERTISER_ROLE_ID", "BOT_API_KEY"):
        assert backend[name] == bot[name], name


def test_who_the_owner_is_is_written_once():
    """Without it nobody is: a value written in the repository would be the owner of every copy."""
    assert _given("backend")["OWNER_DISCORD_ID"] == "${OWNER_DISCORD_ID:-}"
    assert Settings.model_fields["owner_discord_id"].default == ""


def test_the_invitation_to_the_server_is_one_everywhere():
    """Some places led to one that does not exist. Without the setting, each piece has the good one in its code."""
    given = {_given("bot")["DISCORD_INVITE_URL"], re.search(r"- VITE_DISCORD_INVITE_URL=(.+)$", COMPOSE, re.M)[1]}
    in_the_code = {
        re.search(r"https://discord\.gg/\w+", (REPOSITORY / path).read_text(encoding="utf-8"))[0]
        for path in ("bot/config.py", "frontend/vite.config.ts")
    }

    assert given == {f"${{DISCORD_INVITE_URL:-{only}}}" for only in in_the_code} and len(in_the_code) == 1


def test_the_copy_of_a_client_has_its_own_owner():
    """The backend and the bot read env.template, where generate.sh writes what the tenant.yaml of the copy says."""
    env, script, example = [
        (REPOSITORY / "whitelabel" / name).read_text(encoding="utf-8")
        for name in ("templates/env.template", "lib/generate.sh", "tenants/example/tenant.yaml")
    ]

    assert re.findall(r"^OWNER_DISCORD_ID=(.*)$", env, re.M) == ["__OWNER_DISCORD_ID__"]
    given, = re.findall(r'-e "s\|__OWNER_DISCORD_ID__\|\$\{(\w+)\}\|g"', script)
    assert f'''  {given}="$(yq eval '.discord.owner_id // ""' "$yaml")"\n''' in script
    assert re.search(r"^discord:\n(?:  .*\n)*?  owner_id: ", example, re.M)


def test_the_copy_of_a_client_invites_to_their_own_server():
    """It was put over a link written in the code of the bot. The backend and the bot read env.template, and the web its own list."""
    env, compose, image = [
        (REPOSITORY / "whitelabel" / "templates" / name).read_text(encoding="utf-8")
        for name in ("env.template", "docker-compose.tenant.yml", "Dockerfile.frontend")
    ]

    assert "\nDISCORD_INVITE_URL=__DISCORD_INVITE__\n" in env
    given = set(re.findall(r"- (VITE_\w+)=", compose))
    assert "- VITE_DISCORD_INVITE_URL=__DISCORD_INVITE__\n" in compose
    # What the image does not name does not reach the pages
    assert given == set(re.findall(r"^ARG (\w+)$", image, re.M)) == set(re.findall(r"^ENV (\w+)=\$\1$", image, re.M))


def test_the_database_of_a_copy_is_migrated_with_its_own_backend():
    """Between building it and starting it. A plain image of Python had neither its packages nor its settings, and it failed."""
    scripts = {path.name: path.read_text(encoding="utf-8") for path in (REPOSITORY / "whitelabel" / "lib").glob("*.sh")}

    assert [name for name, script in scripts.items() if "alembic" in script or "pip install" in script] == ["common.sh"]
    migrates = re.search(r"docker compose -f \S+ run --rm (?:.*\\\n)+\s*backend alembic upgrade head$", scripts["common.sh"], re.M)[0]
    assert "/backend/alembic:/app/alembic:ro" in migrates  # its image does not have them: backend/.dockerignore
    for name in ("create.sh", "update.sh"):
        steps = [scripts[name].index(step) for step in ('.yml" build', "migrate_tenant ", '.yml" up -d')]
        assert steps == sorted(steps), name


def test_the_backend_of_a_copy_can_write_where_it_saves_its_files():
    """It makes its folders in there when it starts, and it is not root: a volume over a folder that the image does not have is of root."""
    image, compose = [
        (REPOSITORY / "whitelabel" / "templates" / name).read_text(encoding="utf-8")
        for name in ("Dockerfile.backend", "docker-compose.tenant.yml")
    ]

    ours = re.search(r"install -d -o appuser -g appuser (.+)$", image, re.M)[1].split()
    of_the_volumes = re.findall(r"^      - __TENANT_ID__\w+:(\S+)$", compose, re.M)
    assert of_the_volumes == ["/app/uploads"] and {*of_the_volumes, "/app/logs"} == {*ours}


def test_the_update_of_every_copy_leaves_out_the_example():
    """It is a tenant without assets: the update stopped there, and the ones after it stayed as they were."""
    script = (REPOSITORY / "whitelabel" / "lib" / "update.sh").read_text(encoding="utf-8")
    every = script[script.index("update_all() {"):]

    assert every.index('[[ "$tid" == "example" ]] && continue') < every.index('update_tenant "$tid"')
    assert (REPOSITORY / "whitelabel" / "tenants" / "example" / "tenant.yaml").is_file()
