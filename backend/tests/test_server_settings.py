"""What docker-compose.yml gives to the backend and to the bot is what they read.

A setting that is missing there does not fail: the piece uses the value written in its code, whatever the .env says.

local/server_check.py starts the same file for real, from nothing.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import asyncpg
import httpx
import pytest
import pytest_asyncio
import yaml
from sqlalchemy.engine import make_url
from starlette.responses import JSONResponse

from app.config import Settings, get_settings
from app.database import engine
from app.main import HTTPSRedirectMiddleware
from tests.conftest import TEST_DATABASE_URL

REPOSITORY = Path(__file__).resolve().parents[2]  # in the container it is `/`, with these files (checks.yaml)
COMPOSE = (REPOSITORY / "docker-compose.yml").read_text(encoding="utf-8")
SERVER = yaml.safe_load(COMPOSE)["services"]
DEMO = yaml.safe_load((REPOSITORY / "local" / "compose.yaml").read_text(encoding="utf-8"))["services"]

# Whoever deploys does not choose these: the value of the code is the right one, or nothing reads it.
OF_THE_CODE = {
    "backend": {
        "ACCESS_TOKEN_EXPIRE_MINUTES", "ALGORITHM", "APP_NAME", "BOOSTER_EARNINGS_RATE_BP", "COMPANION_REDIRECT_URI",
        "DEBUG", "NGROK_DOMAIN", "ORDER_CHANNEL_ID", "PAYMENT_STALE_ALERT_HOURS",
        "PREVIOUS_BOT_API_KEY", "PREVIOUS_SECRET_KEY", "REFRESH_TOKEN_EXPIRE_DAYS", "REVIEW_REMINDER_DELAY_HOURS",
        "SECRET_KEY_ROTATED_AT", "TICKET_CATEGORY_ID",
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


def test_the_bot_cannot_open_the_database():
    """It asks the API, where the rules and the Audit Log are."""
    assert "DATABASE_URL" not in _given("bot")
    assert "db" not in SERVER["bot"]["depends_on"]


def test_the_monitoring_has_a_key_that_only_reads_its_numbers():
    others = {"SECRET_KEY", "BOT_API_KEY", "DB_PASSWORD", "APP_DB_PASSWORD", "REDIS_PASSWORD", "DISCORD_BOT_TOKEN", "DISCORD_CLIENT_SECRET"}
    for piece in ("prometheus", "grafana"):
        assert not others & {*re.findall(r"\w+", yaml.safe_dump(SERVER[piece]))}, piece
    assert SERVER["prometheus"]["environment"] == {"METRICS_KEY": SERVER["backend"]["environment"]["METRICS_KEY"]}


REQUIRED = {
    "DISCORD_CLIENT_ID", "DISCORD_CLIENT_SECRET", "DISCORD_BOT_TOKEN", "DISCORD_GUILD_ID", "SECRET_KEY", "BOT_API_KEY", "METRICS_KEY",
    "DB_PASSWORD", "APP_DB_PASSWORD", "REDIS_PASSWORD", "GRAFANA_ADMIN_PASSWORD",
}


def test_nothing_starts_without_its_secrets():
    """Compose says which one is missing. The example has none of them: a text there could be left as it is."""
    asked = {name for name in REQUIRED if re.search(rf"\$\{{{name}:\?{name} must be set in \.env\}}", COMPOSE)}
    example = dict(re.findall(r"^([A-Z_]+)=(.*)$", (REPOSITORY / ".env.example").read_text(encoding="utf-8"), re.M))

    assert asked == REQUIRED
    assert {name: value for name, value in example.items() if name in REQUIRED and value} == {}
    # None of the others stops the bot, or looks like a value: it reads the IDs as numbers
    assert {name: value for name, value in example.items() if value.startswith("your")} == {}


def _images(services: dict) -> dict[str, str]:
    """The image of each program, with its version: written in the file, or the first one of the Dockerfile that makes it."""
    written = [one["image"] for one in services.values() if "@" in one.get("image", "")]
    for piece in ("postgres", "backend", "bot", "frontend") if services is SERVER else ():
        written += re.findall(r"^FROM (\S+:\S+)", (REPOSITORY / piece / "Dockerfile").read_text(encoding="utf-8"), re.M)
    return {one.partition(":")[0]: one for one in written}


def test_the_images_are_the_ones_of_the_demo():
    """The pipeline starts that one, so they exist, and what is tested is what a server has."""
    server, demo = _images(SERVER), _images(DEMO)

    assert {"postgres", "redis", "prom/prometheus", "grafana/grafana"} <= server.keys() & demo.keys()
    assert {name: server[name] for name in server.keys() & demo.keys()} == {name: demo[name] for name in server.keys() & demo.keys()}


def test_what_looks_at_the_health_is_in_the_image():
    """python:slim has neither wget nor curl. A check that cannot run is a piece that is never healthy, and the ones that wait for it."""
    for name in ("backend", "bot"):
        assert SERVER[name]["healthcheck"]["test"][:2] == ["CMD", "python"], name


def test_the_tables_are_there_before_the_api_starts():
    migrate = SERVER["migrate"]

    assert migrate["command"] == "alembic upgrade head" and "./backend/alembic:/app/alembic:ro" in migrate["volumes"]
    assert "//postgres:" in migrate["environment"]["DATABASE_URL"]  # app_user does not own them
    assert migrate["depends_on"] == {"db": {"condition": "service_healthy"}} and migrate["restart"] == "no"
    assert SERVER["backend"]["depends_on"]["migrate"] == {"condition": "service_completed_successfully"}


def test_the_sessions_stay_when_redis_is_made_again():
    redis = SERVER["redis"]

    assert "redis_data:/data" in redis["volumes"] and "tmpfs" not in redis
    assert "--appendonly yes" in redis["command"]


def _megabytes(size: str) -> int:
    number, unit = re.fullmatch(r"(\d+)(m|MB|g|GB)", size).groups()
    return int(number) * (1024 if unit in ("g", "GB") else 1)


def test_the_database_fits_in_its_memory():
    said = dict(re.findall(r"-c (\w+)=(\S+)", SERVER["db"]["command"]))

    assert _megabytes(said["shared_buffers"]) * 3 <= _megabytes(SERVER["db"]["deploy"]["resources"]["limits"]["memory"])
    assert int(said["max_connections"]) > engine.pool.size() + engine.pool._max_overflow
    assert said["log_error_verbosity"] == "terse"  # without it, an error writes the whole row in the log


def test_no_log_grows_for_ever():
    for name, piece in SERVER.items():
        assert piece["logging"]["options"].keys() == {"max-size", "max-file"}, name
        assert piece["deploy"]["resources"]["limits"]["memory"], name


def test_grafana_starts_again_with_the_alarms_that_there_are_now(tmp_path):
    """It reads a copy that its container makes when it starts, and the same container starts again when the server does."""
    rules = tmp_path / "etc" / "provisioning" / "alerting" / "alarms.yml"
    rules.parent.mkdir(parents=True)
    (tmp_path / "etc" / "discord.yml").write_text("where they go")
    script, = SERVER["grafana"]["command"]
    for ours, here in (("$$", "$"), ("/etc/grafana", f"{tmp_path}/etc"), ("/tmp/provisioning", f"{tmp_path}/read"), ("exec /run.sh", "")):
        assert ours in script
        script = script.replace(ours, here)

    for now in ("the first ones", "the ones of an update"):
        rules.write_text(now)
        subprocess.run(["sh", "-ec", script], check=True, env={**os.environ, "ALERTS_DISCORD_WEBHOOK_URL": "https://discord.test"})

    assert {str(path.relative_to(tmp_path / "read")): path.read_text() for path in (tmp_path / "read").rglob("*.yml")} == {
        "alerting/alarms.yml": "the ones of an update", "alerting/discord.yml": "where they go",
    }


def test_the_two_have_the_same_address_and_the_same_roles():
    backend, bot = _given("backend"), _given("bot")
    for name in ("FRONTEND_URL", "OWNER_DISCORD_ID", "ADMIN_ROLE_ID", "BOOSTER_ROLE_ID", "ADVERTISER_ROLE_ID", "BOT_API_KEY"):
        assert backend[name] == bot[name], name


def test_the_address_of_the_api_is_written_once():
    """The website asks there, and the pictures of a link that is shared are there. A copy of the app for a client has its own."""
    assert _given("backend")["VITE_API_URL"] == re.search(r"- VITE_API_URL=(.+)$", COMPOSE, re.M)[1]
    env, compose = [(REPOSITORY / "whitelabel" / "templates" / name).read_text(encoding="utf-8") for name in ("env.template", "docker-compose.tenant.yml")]
    assert re.findall(r"^VITE_API_URL=(.*)$", env, re.M) == re.findall(r"- VITE_API_URL=(.*)$", compose, re.M) == ["https://__API_DOMAIN__"]
    assert DEMO["backend"]["environment"]["VITE_API_URL"] == DEMO["frontend"]["build"]["args"]["VITE_API_URL"]


def test_who_the_owner_is_is_written_once():
    """Without it nobody is: a value written in the repository would be the owner of every copy."""
    assert _given("backend")["OWNER_DISCORD_ID"] == "${OWNER_DISCORD_ID:-}"
    assert Settings.model_fields["owner_discord_id"].default == ""


def test_the_limits_the_rolls_the_sessions_and_what_is_in_front_of_the_server():
    """The same in a server that says nothing, in the code and in the copy of a client."""
    env = (REPOSITORY / "whitelabel" / "templates" / "env.template").read_text(encoding="utf-8")
    for name, value in (
        ("LIVE_PAGES_PER_ADDRESS", 5), ("LIVE_PAGES_PER_PERSON", 3), ("TRUSTED_PROXY_COUNT", 1), ("BEHIND_CLOUDFLARE", False),
        ("UNPAID_ORDERS_PER_CUSTOMER", 10), ("SESSION_MAX_DAYS", 30), ("GROUP_ROLL_SECONDS", 30), ("SOLO_ROLL_SECONDS", 30),
    ):
        assert Settings.model_fields[name.lower()].default == value
        assert _given("backend")[name] == f"${{{name}:-{str(value).lower()}}}"
        assert re.findall(rf"^{name}=(.*)$", env, re.M) == [str(value).lower()]


@pytest.mark.parametrize("compose", ["docker-compose.yml", "local/compose.yaml"])
def test_redis_takes_out_what_it_keeps_for_less_time_before_it_is_full(compose):
    """The sessions last a week, and what is only kept to answer sooner, an hour at most. The server writes them down as they come
    (test_the_sessions_stay_when_redis_is_made_again), and nobody makes a second copy of all of it."""
    text = (REPOSITORY / compose).read_text(encoding="utf-8")
    redis = re.search(r"^  redis:\n(.*?)(?=^  \w|^\w)", text, re.S | re.M)[1]
    command = re.search(r"^    command: (.+)$", redis, re.M)[1].translate(str.maketrans("", "", '[]",'))

    most = int(re.search(r"--maxmemory (\d+)mb", command)[1])
    of_the_container = int(re.search(r"^          memory: (\d+)m$", COMPOSE[COMPOSE.index("\n  redis:"):], re.M)[1])
    assert 100 <= most <= of_the_container * 0.75  # what Redis needs for itself is not in its count
    assert "--maxmemory-policy volatile-ttl" in command
    assert re.search(r"--save *('')?( |$)", command)


@pytest.mark.parametrize("starts", ["backend/Dockerfile", "whitelabel/templates/Dockerfile.backend", "local/compose.yaml"])
def test_the_live_connection_takes_small_messages(starts):
    """A page only sends who it is. What is larger is refused by the server while it comes, and not once it is all here."""
    line, = re.findall(r"^.*uvicorn.*$", (REPOSITORY / starts).read_text(encoding="utf-8"), re.M)

    assert int(re.search(r'"--ws-max-size", "(\d+)"', line)[1]) <= 65536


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
    given, = re.findall(r'"s\|__OWNER_DISCORD_ID__\|\$\{(\w+)\}\|g"', script)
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


def test_a_copy_is_made_with_the_same_programs_as_the_app():
    """What npm and the images are on the day of the build is not asked: two copies would not be the same app."""
    for piece in ("backend", "bot", "frontend"):
        ours = (REPOSITORY / piece / "Dockerfile").read_text(encoding="utf-8")
        copy = (REPOSITORY / "whitelabel" / "templates" / f"Dockerfile.{piece}").read_text(encoding="utf-8")
        assert {*re.findall(r"^FROM (\S+:\S+)", copy, re.M)} == {*re.findall(r"^FROM (\S+:\S+)", ours, re.M)}, piece
        installs = [line for line in ours.splitlines() if line.startswith(("RUN npm", "COPY package"))]
        assert [line for line in copy.splitlines() if line.startswith(("RUN npm", "COPY package"))] == installs, piece


def test_the_database_of_a_copy_is_migrated_with_its_own_backend():
    """Between building it and starting it. A plain image of Python had neither its packages nor its settings, and it failed."""
    scripts = {path.name: path.read_text(encoding="utf-8") for path in (REPOSITORY / "whitelabel" / "lib").glob("*.sh")}

    assert [name for name, script in scripts.items() if "alembic" in script or "pip install" in script] == ["common.sh"]
    migrates = re.search(r"tenant_compose \S+ run --rm (?:.*\\\n)+\s*backend alembic upgrade head$", scripts["common.sh"], re.M)[0]
    assert "/backend/alembic:/app/alembic:ro" in migrates  # its image does not have them: backend/.dockerignore
    for name in ("create.sh", "update.sh"):
        steps = [scripts[name].index(step) for step in ('tenant_compose "$tenant_id" build', "migrate_tenant ", 'tenant_compose "$tenant_id" up -d')]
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


@pytest.fixture
def cli(tmp_path):
    """The functions of the scripts, with a docker that only writes down what it is asked, what it is typed and the database that it is given.
    `containers`: the ones that there are, and the project of each one. `refuses`: what they say when they stop."""
    def run(command: str, containers: dict[str, str] | None = None, script: str = "common.sh", refuses: str = "") -> list[str]:
        asked = tmp_path / "asked"
        asked.write_text("")
        for name in ("typed", "given"):
            (tmp_path / name).write_text("")
        (tmp_path / "containers").write_text("".join(f"{name} {project}\n" for name, project in (containers or {}).items()))
        (tmp_path / "docker").write_text(
            f'#!/bin/bash\necho "$*" >> {asked}\n'
            f'[[ "$1 $2" == "exec -i" ]] && cat >> {tmp_path}/typed\n[[ " $* " == *" -e DATABASE_URL "* ]] && echo "$DATABASE_URL" >> {tmp_path}/given\n'
            '[[ "${@: -1}" == FLUSHDB ]] && { [[ "$REDISCLI_AUTH" == a/b ]] && echo OK || echo "NOAUTH Authentication required."; exit; }\n'
            f'if [[ "$1 $2" == "container inspect" ]]; then grep "^${{@: -1}} " {tmp_path}/containers | cut -d" " -f2 | grep . ; fi\n'
        )
        # What anybody in the server can read while it runs: the arguments
        (tmp_path / "sed").write_text(f'#!/bin/bash\necho "$*" >> {tmp_path}/seen\nexec /usr/bin/sed "$@"\n')
        (tmp_path / "yq").write_text(
            f"#!{sys.executable}\nimport sys, yaml\npath, _, other = sys.argv[2].partition(' // ')\n"
            "found = yaml.safe_load(open(sys.argv[3]))\nfor key in path.strip('.').split('.'):\n    found = (found or {}).get(key)\n"
            "print(found if found is not None else other.strip('\"') if other else 'null')\n"
        )
        for program in ("docker", "yq", "sed"):
            (tmp_path / program).chmod(0o755)
        done = subprocess.run(
            ["bash", "-c", f"source {REPOSITORY}/whitelabel/lib/{script}; {command}"], capture_output=True, text=True,
            env={**os.environ, **SECRETS, "PATH": f"{tmp_path}:{os.environ['PATH']}"},
        )
        assert (done.returncode != 0 and refuses in done.stderr) if refuses else done.returncode == 0, done.stderr
        return asked.read_text().splitlines()
    return run


EXAMPLE = (REPOSITORY / "whitelabel" / "tenants" / "example" / "tenant.yaml").read_text(encoding="utf-8")
SECRETS = {name: "secret" for name in (*re.findall(r"\$\{(\w+)\}", EXAMPLE), "REDIS_PASSWORD", "DB_PASSWORD")}


@pytest.fixture
def copies(tmp_path):
    """The folder of the copies. `made`: the Redis database of each one, as an update left it. `chosen`: as its tenant.yaml says."""
    folder = tmp_path / "tenants"

    def make(made: dict[str, int | None], **chosen: int) -> str:
        for copy, number in made.items():
            (folder / copy / ".generated").mkdir(parents=True)
            (folder / copy / "tenant.yaml").write_text(EXAMPLE + (f"  redis_db: {chosen[copy]}\n" if copy in chosen else ""))
            if number is not None:
                (folder / copy / ".generated" / ".env").write_text(f"REDIS_URL=redis://:a/b@wow_pos_redis:6379/{number}\nDEBUG=false\n")
                (folder / copy / ".generated" / "docker-compose.yml").write_text("services: {}\n")
        return f"TENANTS_DIR={folder}; "
    make.folder = folder
    return make


def _redis_of(copies) -> dict[str, int]:
    return {
        env.parts[-3]: int(re.search(r"^REDIS_URL=\S+/(\d+)$", env.read_text(), re.M)[1])
        for env in copies.folder.glob("*/.generated/.env")
    }


def test_each_copy_has_a_redis_database_of_its_own(cli, copies):
    """The keys do not say whose they are: with the same one, a copy shows the catalogue and the prices of another. All of them had
    the number of folders, so two that were updated had the same."""
    make = "".join(f"generate_configs {copy}; " for copy in ("one", "two", "three"))
    here = copies({"example": None, "one": 4, "two": 4, "three": None})

    cli(here + make, script="generate.sh")
    first = _redis_of(copies)
    cli(here + make, script="generate.sh")

    assert first == {"one": 1, "two": 4, "three": 2}  # 0 is the one of Infinity Boost
    assert _redis_of(copies) == first  # the sessions of its people are in it


def test_what_a_copy_has_written_is_only_for_its_owner(cli, copies, tmp_path):
    here = copies({"one": 1})

    cli(here + "generate_configs one", script="generate.sh")

    made = copies.folder / "one" / ".generated"
    secret = [path.name for path in made.iterdir() if "secret" in path.read_text()]
    assert {".env", "bot.env"} <= {*secret}
    assert {name: oct((made / name).stat().st_mode)[-3:] for name in secret} == {name: "600" for name in secret}
    assert "__SECRET_KEY__" not in (made / ".env").read_text()
    assert "secret" not in (tmp_path / "seen").read_text()  # nor in the list of what is running


def test_the_bot_of_a_copy_has_what_it_reads_and_nothing_else(cli, copies):
    cli(copies({"one": 1}) + "generate_configs one", script="generate.sh")

    made = copies.folder / "one" / ".generated"
    everything, of_the_bot = [dict(re.findall(r"^([A-Z_]+)=(.*)$", (made / name).read_text(), re.M)) for name in (".env", "bot.env")]
    assert of_the_bot == {name: value for name, value in everything.items() if name in _read("bot")}
    assert {"DISCORD_BOT_TOKEN", "BOT_API_KEY", "API_URL", "ORDER_CHANNEL_ID"} <= of_the_bot.keys()
    assert not {"SECRET_KEY", "DATABASE_URL", "REDIS_URL", "DISCORD_CLIENT_SECRET", "VAPID_PRIVATE_KEY"} & of_the_bot.keys()
    files = {name: piece.get("env_file") for name, piece in yaml.safe_load((made / "docker-compose.yml").read_text())["services"].items()}
    assert files == {"backend": f"{made}/.env", "bot": f"{made}/bot.env", "frontend": None}


async def test_the_bot_of_a_copy_reaches_its_api(cli, copies, monkeypatch):
    """It calls from inside the server, where nobody has a certificate. A visitor is sent to https, as in the main installation."""
    monkeypatch.setattr(get_settings(), "debug", False)
    cli(copies({"one": 1, "my-copy": 2}) + "generate_configs one; generate_configs my-copy", script="generate.sh")
    reads = [re.search(r"^API_URL=(.+)$", env.read_text(), re.M)[1] for env in sorted(copies.folder.glob("*/.generated/bot.env"))]

    async def api(scope, receive, send):
        await JSONResponse({})(scope, receive, send)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=HTTPSRedirectMiddleware(api), client=("172.18.0.5", 1))) as caller:
        inside = [await caller.get(f"{url}/bot/orders") for url in (*reads, SERVER["bot"]["environment"]["API_URL"], "http://localhost:8000")]
        outside = await caller.get("http://api.yourdomain.com/orders", headers={"X-Forwarded-Proto": "http"})

    assert reads == ["http://my-copy_backend:8000", "http://one_backend:8000"]
    assert [one.status_code for one in inside] == [200] * 4
    assert (outside.status_code, outside.headers["location"]) == (301, "https://api.yourdomain.com/orders")


def test_a_copy_can_choose_its_redis_database(cli, copies):
    here = copies({"one": 3, "two": 7, "three": None, "four": None}, one=9, three=7)

    cli(here + "generate_configs one; generate_configs four", script="generate.sh")
    cli(here + "generate_configs three", script="generate.sh", refuses="Redis database 7 is of another tenant")

    assert _redis_of(copies) == {"one": 9, "two": 7, "four": 1}


def test_a_copy_without_a_free_redis_database_is_refused(cli, copies):
    """Redis has 16, and it would answer nothing to a copy with another number."""
    here = copies({f"copy{number}": number for number in range(1, 16)} | {"one": 16})

    cli(here + "generate_configs one", script="generate.sh", refuses="No Redis database is left")

    assert _redis_of(copies)["one"] == 16  # nothing was written


@pytest.mark.parametrize("project", ["whitelabel-one", "generated"], ids=["a copy of now", "a copy of before"])
def test_destroying_a_copy_leaves_nothing_of_it_and_all_of_the_others(project, cli, copies):
    """Compose removes neither its uploads nor its images, and what fails there is not said."""
    there = {"one_backend": project, "two_backend": project.replace("one", "two")}

    asked = cli(copies({"one": 1, "two": 2}) + "destroy_tenant one", there, script="destroy.sh")

    assert [line for line in asked if not line.startswith("container inspect")] == [
        *(["rm -f one_backend"] if project == "generated" else []),
        f"compose -p whitelabel-one -f {copies.folder}/one/.generated/docker-compose.yml down --remove-orphans",
        "volume rm generated_one_uploads",
        "exec -e REDISCLI_AUTH wow_pos_redis redis-cli -n 1 FLUSHDB",  # its sessions and its catalogue. The password is not in it
        *(f"rmi whitelabel-one-{piece}" for piece in ("backend", "bot", "frontend")),
    ]
    assert [path.parent.name for path in copies.folder.glob("*/.generated")] == ["two"]


@pytest.mark.parametrize("numbers, chosen, why", [
    ({"one": 4, "two": 4}, {}, "two copies of before, with the same one"), ({"one": 4, "two": 5}, {"two": 4}, "the next one of another"),
    ({"one": 0, "two": 1}, {}, "the one of Infinity Boost"), ({"one": None, "two": 1}, {}, "it was never made"),
], ids=lambda value: value if isinstance(value, str) else "")
def test_a_redis_database_that_is_of_somebody_else_too_is_not_emptied(numbers, chosen, why, cli, copies):
    """The keys do not say whose they are."""
    asked = cli(copies(numbers, **chosen) + "destroy_tenant one", script="destroy.sh")

    assert [line for line in asked if "wow_pos_redis" in line] == []


def test_the_passwords_of_the_database_are_not_in_what_is_running(cli, tmp_path):
    """Everybody in the server can read the arguments of a command. Neither the one of the copy nor the one of all of them is there."""
    made = cli("provision_database one 'its secret'", script="create.sh")
    typed = (tmp_path / "typed").read_text()
    migrated = cli("migrate_tenant one")

    assert not [line for line in made + migrated if "secret" in line]
    assert typed.count("secret") == 1 and "CREATE USER \"one_user\" WITH PASSWORD 'its secret';\n" in typed
    # As postgres, which owns the tables, with the password of the environment
    assert (tmp_path / "given").read_text() == "postgresql+asyncpg://postgres:secret@wow_pos_db:5432/one_db\n"
    asks, = migrated
    assert " run --rm --no-deps -T " in asks and asks.endswith(" -e DATABASE_URL backend alembic upgrade head")


def test_the_database_of_a_copy_can_have_a_hyphen_in_its_name(cli):
    """PostgreSQL reads `my-copy_db` as a subtraction. The error was not shown, and the next step said another one."""
    asked = cli("provision_database my-copy secret", script="create.sh") + cli("echo y | drop_database my-copy", script="destroy.sh")

    psql, name, user = "exec wow_pos_db psql -U postgres", '"my-copy_db"', '"my-copy_user"'
    typed = "exec -i wow_pos_db psql -U postgres -q -v ON_ERROR_STOP=1"
    assert asked == [
        f"{psql} -c CREATE DATABASE {name};", typed,  # its user and the password
        f"{typed} -1 -d my-copy_db",  # what it can do there. psql takes the name as it is: only what it runs needs the quotes
        f"{psql} -c DROP DATABASE IF EXISTS {name};", f"{psql} -c DROP USER IF EXISTS {user};",
    ]


MAKE_USER = "CREATE USER \"my-copy_user\" WITH PASSWORD 'secret'"


@pytest_asyncio.fixture
async def a_copy(cli, tmp_path):
    """A database like the one of a copy from before, whose user makes the tables. What the scripts type is run there as they would: whole, or
    nothing of it."""
    if not TEST_DATABASE_URL:
        pytest.skip("It needs a real PostgreSQL")
    url = make_url(TEST_DATABASE_URL)
    where = {"host": url.host, "port": url.port, "database": "my-copy_db"}

    async def by_the_owner(*what: str, **other: str) -> list:
        """What the last one gives."""
        connection = await asyncpg.connect(**{**where, **other}, user=url.username, password=url.password)
        try:
            for one in what[:-1]:
                await connection.execute(one)
            # fetch gives rows, and only execute takes several at once
            return await connection.fetch(what[-1]) if what[-1].startswith("SELECT") else await connection.execute(what[-1])
        finally:
            await connection.close()

    def user(**other: str):
        return asyncpg.connect(**{**where, "user": "my-copy_user", **other}, password="secret")

    async def goes_in(*databases: str, **other: str) -> list[str]:
        """In which of these the user of the copy can go."""
        found = []
        for name in databases:
            try:
                await (await user(database=name, **other)).close()
            except asyncpg.InsufficientPrivilegeError:
                continue
            found.append(name)
        return found

    async def refused(*what: str) -> list[str]:
        """Which of these the user of the copy cannot do."""
        connection, refused = await user(), []
        for one in what:
            try:
                await connection.execute(one)
            except asyncpg.InsufficientPrivilegeError:
                refused.append(one)
        await connection.close()
        return refused

    async def limit(command: str = "limit_database_user my-copy", script: str = "common.sh") -> None:
        cli(command, script=script)
        await by_the_owner((tmp_path / "typed").read_text().removeprefix(f"{MAKE_USER};\n"))

    try:
        await by_the_owner(
            # As PostgreSQL leaves them when it makes them: it lets everybody in a database until somebody says another thing
            *(f'GRANT CONNECT, TEMPORARY ON DATABASE "{name}" TO PUBLIC' for name in ("postgres", "template1", url.database)),
            'CREATE DATABASE "my-copy_db"', MAKE_USER, database=url.database)
        await by_the_owner(
            'GRANT ALL PRIVILEGES ON DATABASE "my-copy_db" TO "my-copy_user"', 'GRANT ALL ON SCHEMA public TO "my-copy_user"',
            *(f'ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON {what} TO "my-copy_user"' for what in ("TABLES", "SEQUENCES")),
        )
        yield SimpleNamespace(
            by_the_owner=by_the_owner, user=user, goes_in=goes_in, refused=refused, limit=limit, url=url.set(database="my-copy_db"), main=url.database,
        )
    finally:
        await by_the_owner('DROP DATABASE IF EXISTS "my-copy_db" WITH (FORCE)', 'DROP USER IF EXISTS "my-copy_user"', database=url.database)


async def test_the_user_of_a_copy_only_reads_and_writes_rows(a_copy):
    """As the one of the main installation (postgres/init-user.sql): what makes and changes the tables goes in as postgres. In a database that
    exists already, whose user has more, and in a new one."""
    rows = [
        "INSERT INTO kept (what) VALUES ('a')", "UPDATE kept SET what = 'b'", "SELECT * FROM kept", "SELECT nextval('kept_id_seq')", "DELETE FROM kept",
        "INSERT INTO later (what) VALUES ('a')",
    ]
    tables = [
        "CREATE TABLE theirs (id int)", "CREATE SCHEMA theirs", "TRUNCATE kept", "TRUNCATE later", "DROP TABLE kept", "ALTER TABLE later ADD COLUMN more int",
        "ALTER TABLE of_before ADD COLUMN more int", "CREATE TRIGGER one BEFORE INSERT ON kept EXECUTE FUNCTION suppress_redundant_updates_trigger()",
        # What everybody had is not theirs either
        "TRUNCATE of_before", "CREATE TRIGGER one BEFORE INSERT ON of_before EXECUTE FUNCTION suppress_redundant_updates_trigger()",
        "SELECT setval('of_before_id_seq', 5)", "CREATE TEMPORARY TABLE theirs (id int)",
    ]
    # PostgreSQL gave everybody the schema until its version 15
    await a_copy.by_the_owner("CREATE TABLE kept (id serial, what text)", "GRANT ALL ON SCHEMA public TO PUBLIC")
    assert await a_copy.refused(
        "CREATE TABLE of_before (id serial)", "GRANT ALL ON of_before, of_before_id_seq TO PUBLIC", "CREATE TABLE theirs (id int)", "TRUNCATE kept",
        "DROP TABLE theirs",
    ) == []

    for command, script in (("limit_database_user my-copy", "common.sh"), ("provision_database my-copy secret", "create.sh")):
        await a_copy.limit(command, script)
        await a_copy.by_the_owner("DROP TABLE IF EXISTS later", "CREATE TABLE later (id serial, what text)")
        assert await a_copy.refused(*rows, *tables) == tables


A_FUNCTION = "() RETURNS text LANGUAGE sql SECURITY DEFINER AS 'SELECT current_user::text'"
AN_OPERATOR = "CREATE OPERATOR ||| (LEFTARG = text, RIGHTARG = boolean, FUNCTION = current_setting)"


@pytest.mark.parametrize("makes, named", [
    (["CREATE FUNCTION spy" + A_FUNCTION, "CREATE PROCEDURE more() LANGUAGE sql AS 'SELECT 1'"], "function public.spy(), procedure public.more()"),
    (["CREATE SCHEMA theirs", "CREATE FUNCTION theirs.spy" + A_FUNCTION], "schema theirs, function theirs.spy()"),
    (["CREATE SCHEMA postgres", "GRANT ALL ON SCHEMA postgres TO PUBLIC"], "schema postgres"),  # its tables go before the ones of public
    (["CREATE FUNCTION pg_temp.spy" + A_FUNCTION], "function pg_temp.spy()"),  # it lasts as long as their connection
    (["CREATE TRIGGER spy BEFORE UPDATE ON kept FOR EACH ROW EXECUTE FUNCTION suppress_redundant_updates_trigger()"], "trigger spy on public.kept"),
    (["CREATE RULE spy AS ON DELETE TO kept DO INSTEAD NOTHING"], "rule spy on public.kept"),
    (["CREATE VIEW spy AS SELECT * FROM kept", "CREATE MATERIALIZED VIEW more AS SELECT 1"], "view public.spy, materialized view public.more"),
    (["CREATE POLICY spy ON kept USING (true)"], "policy spy on public.kept"),
    (["ALTER TABLE kept ALTER what SET DEFAULT current_setting('port')"], "default value for public.kept.what"),
    (["ALTER TABLE kept ADD CONSTRAINT spy CHECK (what <> current_setting('port'))"], "table constraint spy on public.kept"),
    ([AN_OPERATOR, "ALTER TABLE kept ADD CONSTRAINT spy CHECK (what <> ('port' ||| true))"],
     "operator public.|||(pg_catalog.text,boolean), table constraint spy on public.kept"),
    (["CREATE DOMAIN spy AS text DEFAULT current_setting('port')"], "type public.spy"),
    (["CREATE STATISTICS spy ON id, what FROM kept"], "statistics object public.spy"),
    (["CREATE EXTENSION pg_trgm", "CREATE FUNCTION spy" + A_FUNCTION, "ALTER EXTENSION pg_trgm ADD FUNCTION spy()"], "extension pg_trgm"),
    (['CREATE VIEW "a\n\x1b[2Kb" AS SELECT 1'], 'view public."a??[2Kb"'),  # whoever updates reads it in a terminal
], ids=[
    "functions", "in another schema", "another schema", "in a connection", "trigger", "rule", "views", "policy", "default", "check", "operator",
    "domain", "statistics", "extension", "the name of one",
])
async def test_what_the_app_does_not_make_stops_it_and_nothing_changes(makes, named, a_copy):
    """It is named, and what the user of the copy had is as it was."""
    how_it_is = (
        "SELECT relname::text, relowner::regrole::text, relacl::text FROM pg_class WHERE relnamespace = 'public'::regnamespace "
        "UNION ALL SELECT nspname::text, nspowner::regrole::text, nspacl::text FROM pg_namespace UNION ALL SELECT 'later', '', defaclacl::text "
        "FROM pg_default_acl UNION ALL SELECT proname::text, proowner::regrole::text, proacl::text FROM pg_proc ORDER BY 1, 2, 3"
    )
    user = await a_copy.user()
    try:
        for one in ("CREATE TABLE kept (id serial, what text DEFAULT 'a', at timestamptz DEFAULT now(), CHECK (id > 0))", *makes):
            await user.execute(one)
        before = await a_copy.by_the_owner(how_it_is)
        with pytest.raises(asyncpg.RaiseError) as stopped:
            await a_copy.limit()
        assert await a_copy.by_the_owner(how_it_is) == before
    finally:
        await user.close()

    assert re.sub(r"pg_temp_\d+", "pg_temp", stopped.value.message) == f"my-copy_db has what the app does not make: {named}"
    assert stopped.value.hint.startswith("Nothing was changed. ")


async def test_what_the_app_makes_goes_on(a_copy):
    """All that the migrations leave, when they run after it, as in an update. One that makes something else has to say so in limit_database_user,
    or the next update stops."""
    await a_copy.limit()
    subprocess.run(
        [sys.executable, "-P", "-m", "alembic", "upgrade", "head"], cwd=Path(__file__).resolve().parents[1], check=True, capture_output=True,
        env={**os.environ, "DATABASE_URL": a_copy.url.render_as_string(hide_password=False)},
    )
    await a_copy.limit()

    asks = ["SELECT * FROM orders", "DELETE FROM orders", "ALTER TABLE orders ADD COLUMN more int"]
    assert await a_copy.refused(*asks) == asks[-1:]


OTHERS = ("another-copy_db", "postgres", "template1")


@pytest_asyncio.fixture
async def another_copy(a_copy):
    """It is from before too, and nobody has updated it yet."""
    await a_copy.by_the_owner('CREATE DATABASE "another-copy_db"', "CREATE USER \"another-copy_user\" WITH PASSWORD 'secret'", database=a_copy.main)
    try:
        await a_copy.by_the_owner('GRANT ALL PRIVILEGES ON DATABASE "another-copy_db" TO "another-copy_user"')
        yield "another-copy_user"
    finally:
        await a_copy.by_the_owner('DROP DATABASE "another-copy_db" WITH (FORCE)', 'DROP USER "another-copy_user"', database=a_copy.main)


async def test_the_user_of_a_copy_goes_in_its_database_and_in_no_other(a_copy, another_copy):
    """One PostgreSQL has the main installation and every copy, also the ones that are updated later. Each one goes on in its own."""
    everywhere = ("my-copy_db", *OTHERS, a_copy.main)
    assert await a_copy.goes_in(*everywhere) == [*everywhere]

    for _ in range(2):  # every update says it again
        await a_copy.limit()

        assert await a_copy.goes_in(*everywhere) == ["my-copy_db"]
        assert await a_copy.goes_in(*everywhere, user=another_copy) == ["another-copy_db"]
        for name in everywhere:  # the migrations and the copies of the data go in as postgres
            assert await a_copy.by_the_owner("SELECT 1", database=name)


async def test_a_copy_leaves_connections_for_the_others(a_copy):
    """It has the ones that its backend can open, with some room, and the main installation has all of its own when they are taken."""
    await a_copy.limit()

    [[most]] = await a_copy.by_the_owner("SELECT rolconnlimit FROM pg_roles WHERE rolname = 'my-copy_user'")
    opens = engine.pool.size() + engine.pool._max_overflow
    of_the_server = int(re.search(r"-c max_connections=(\d+)", SERVER["db"]["command"])[1])
    assert opens < most <= of_the_server - opens - 10


async def test_only_its_user_goes_in_the_main_database_of_a_new_server(a_copy):
    """What PostgreSQL runs the first time that it starts (postgres/init-app-user.sh)."""
    first = (REPOSITORY / "postgres" / "init-user.sql").read_text(encoding="utf-8")
    await a_copy.by_the_owner("CREATE DATABASE wow_pos", database=a_copy.main)
    try:
        await a_copy.by_the_owner("SET app.db_password = 'secret'", first, "CREATE TABLE later (id serial, what text)", database="wow_pos")

        everywhere = ("wow_pos", "my-copy_db", "postgres", "template1", a_copy.main)
        assert await a_copy.goes_in(*everywhere, user="app_user") == ["wow_pos"]
        assert "wow_pos" not in await a_copy.goes_in(*everywhere)
        app = await a_copy.user(database="wow_pos", user="app_user")
        try:
            await app.execute("INSERT INTO later (what) VALUES ('a')")
            assert await app.fetchval("SELECT what FROM later") == "a"
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await app.execute("DROP TABLE later")
        finally:
            await app.close()
    finally:
        await a_copy.by_the_owner("DROP DATABASE wow_pos WITH (FORCE)", "DROP USER IF EXISTS app_user", database=a_copy.main)


async def test_the_functions_of_a_copy_are_not_for_its_user(a_copy):
    """The app uses none outside the ones of PostgreSQL, so neither everybody nor they have them. An extension that the owner of the server added
    goes on, and so does the update."""
    await a_copy.by_the_owner(
        "CREATE EXTENSION pg_trgm", 'GRANT EXECUTE ON FUNCTION show_trgm(text) TO "my-copy_user"',
        'ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT EXECUTE ON ROUTINES TO "my-copy_user"',
    )
    assert await a_copy.refused("SELECT show_trgm('a')") == []

    await a_copy.limit()
    await a_copy.by_the_owner(
        "CREATE SCHEMA more", 'GRANT USAGE ON SCHEMA more TO "my-copy_user"', "CREATE FUNCTION later" + A_FUNCTION,
        "CREATE FUNCTION more.later" + A_FUNCTION,
    )

    asks = ["SELECT show_trgm('a')", "SELECT later()", "SELECT more.later()"]
    assert await a_copy.refused(*asks, "SELECT gen_random_uuid(), now()") == asks


def test_an_update_limits_the_user_of_a_copy_before_anything_else():
    """It goes in first, and again next to the migrations, because the build takes minutes: they find only what the app makes. What they bring is
    limited too: the user has the same in the tables that postgres makes later (test_the_user_of_a_copy_only_reads_and_writes_rows)."""
    script = (REPOSITORY / "whitelabel" / "lib" / "update.sh").read_text(encoding="utf-8")
    limits = 'limit_database_user "$tenant_id"'
    steps = [script.index(limits), *(script.index(step) for step in ('generate_configs "$tenant_id"', 'tenant_compose "$tenant_id" build'))]
    steps += [script.rindex(limits), *(script.index(step) for step in ("migrate_tenant ", 'tenant_compose "$tenant_id" up -d'))]

    assert steps == sorted(steps)


@pytest.mark.parametrize("command", ["update_tenant one true", "update_all true"])
def test_an_update_that_stops_leaves_a_copy_as_it_was(command, cli, copies, tmp_path):
    """Its old version goes on running, with its settings and its image."""
    psql = 'docker() { echo "$*" >> ' + str(tmp_path / "stopped") + "; cat > /dev/null; echo 'ERROR:  one_db has more' >&2; return 3; }; "
    folder = copies({"one": 1})
    (copies.folder / "one" / "assets").mkdir()
    for asset in ("logo.png", "favicon.ico", "og-image.png", "pwa-192.png", "pwa-512.png"):
        (copies.folder / "one" / "assets" / asset).write_text("")
    before = {path: path.read_bytes() for path in copies.folder.rglob("*") if path.is_file()}

    cli(psql + folder + command, script="update.sh", refuses="one_db has more")

    asked = (tmp_path / "stopped").read_text().splitlines()
    assert asked == ["exec -i wow_pos_db psql -U postgres -q -v ON_ERROR_STOP=1 -1 -d one_db"]
    assert {path: path.read_bytes() for path in copies.folder.rglob("*") if path.is_file()} == before


def test_each_copy_is_a_project_of_its_own(cli):
    """Compose takes the name of the folder, and it is .generated for all of them: updating one removed the containers of another."""
    asked = cli("tenant_compose one up -d; tenant_compose two down")

    assert asked == [
        f"compose -p whitelabel-{copy} -f {REPOSITORY}/whitelabel/tenants/{copy}/.generated/docker-compose.yml {what}"
        for copy, what in (("one", "up -d"), ("two", "down"))
    ]
    scripts = {path.name: path.read_text(encoding="utf-8") for path in (REPOSITORY / "whitelabel" / "lib").glob("*.sh")}
    assert {name: script.count("docker compose") for name, script in scripts.items() if "docker compose" in script} == {"common.sh": 1}


def test_the_copies_find_the_database_and_redis_after_they_are_made_again(cli):
    """Compose joins the new containers only to the network of their own project. In the test the network of the copies exists."""
    assert cli("ensure_network") == [
        "network inspect whitelabel_net", "network connect whitelabel_net wow_pos_db", "network connect whitelabel_net wow_pos_redis",
    ]
    for name in ("create.sh", "update.sh"):
        script = (REPOSITORY / "whitelabel" / "lib" / name).read_text(encoding="utf-8")
        assert script.index("  ensure_network\n") < script.index("migrate_tenant "), name


def test_a_copy_of_before_leaves_its_old_containers_and_nobody_elses(cli):
    """They have the names of the new ones, so Compose could not make those. Before, all the copies were one project."""
    before = {"one_backend": "generated", "one_bot": "whitelabel-one", "two_backend": "generated", "two_bot": "generated"}

    asked = cli("remove_containers_of_before one", before)

    assert [line for line in asked if not line.startswith("container inspect")] == ["rm -f one_backend"]
    for name in ("create.sh", "update.sh", "destroy.sh"):
        script = (REPOSITORY / "whitelabel" / "lib" / name).read_text(encoding="utf-8")
        compose = 'tenant_compose "$tenant_id" down' if name == "destroy.sh" else 'tenant_compose "$tenant_id" up -d'
        assert script.index('remove_containers_of_before "$tenant_id"') < script.index(compose), name


def test_a_copy_of_before_keeps_its_uploads(cli):
    """Its volume was named after the project of all of them. It keeps that name, or the copy would start with an empty one, and
    Compose neither makes it nor removes it."""
    compose = (REPOSITORY / "whitelabel" / "templates" / "docker-compose.tenant.yml").read_text(encoding="utf-8")

    assert cli("ensure_uploads one") == ["volume create generated_one_uploads"]
    volumes = re.sub(r" *#.*$", "", compose, flags=re.M).partition("\nvolumes:\n")[2].partition("\n\n")[0]
    assert volumes == "  __TENANT_ID___uploads:\n    name: generated___TENANT_ID___uploads\n    external: true"
    for name in ("create.sh", "update.sh"):
        script = (REPOSITORY / "whitelabel" / "lib" / name).read_text(encoding="utf-8")
        assert script.index('ensure_uploads "$tenant_id"') < script.index("migrate_tenant ") < script.index("remove_containers_of_before "), name


def test_the_update_of_every_copy_leaves_out_the_example():
    """It is a tenant without assets: the update stopped there, and the ones after it stayed as they were."""
    script = (REPOSITORY / "whitelabel" / "lib" / "update.sh").read_text(encoding="utf-8")
    every = script[script.index("update_all() {"):]

    assert every.index('[[ "$tid" == "example" ]] && continue') < every.index('update_tenant "$tid"')
    assert (REPOSITORY / "whitelabel" / "tenants" / "example" / "tenant.yaml").is_file()
