"""The alarms and the panels of monitoring/ look for what the app says of itself, and only whoever has the key of the monitoring reads it.

local/server_check.py stops a part of a real server and waits for its message.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path

import pytest
import yaml
from prometheus_client import REGISTRY

from app import main, metrics
from app.config import get_settings

pytestmark = pytest.mark.asyncio(loop_scope="session")

WHO = "00000000-0000-0000-0000-000000000000"
MONITORING = Path(__file__).resolve().parents[2] / "monitoring"
RULES = [
    rule for path in sorted(MONITORING.glob("*.rules.yml"))
    for group in yaml.safe_load(path.read_text(encoding="utf-8"))["groups"] for rule in group["rules"]
]
PANELS = [panel for path in (MONITORING / "grafana").rglob("*.json") for panel in json.loads(path.read_text(encoding="utf-8"))["panels"]]
ASKED = {
    **{rule["alert"]: rule["expr"] for rule in RULES},
    **{f"{panel['title']} {target['refId']}": target["expr"] for panel in PANELS for target in panel["targets"]},
}

# What Prometheus knows without the app: whether each one answers, and its own alarms
OF_PROMETHEUS = {"up": {"job"}, "ALERTS": {"alertname", "alertstate", "severity", "says"}}
WORDS = {
    "sum", "rate", "by", "topk", "histogram_quantile", "clamp_min", "time", "max", "min", "or", "and", "unless", "on", "vector", "increase",
    "count_over_time", "sum_over_time",
}


def _said_by_the_app() -> dict[str, set[str]]:
    """Each number of /metrics, with the labels that it can have."""
    said = dict(OF_PROMETHEUS)
    for collector in {*REGISTRY._names_to_collectors.values()}:
        labels = {*getattr(collector, "_labelnames", ())}
        for family in collector.describe() if hasattr(collector, "describe") else ():
            names = {"counter": ["_total"], "histogram": ["_bucket", "_sum", "_count"]}.get(family.type, [""])
            said |= {family.name + end: labels | ({"le"} if end == "_bucket" else set()) for end in names}
    return said


@pytest.mark.parametrize("name", ASKED)
async def test_what_it_looks_for_is_what_the_app_says(name):
    """A name or a label that nothing sends is no error: it finds nothing, for ever."""
    said, asked = _said_by_the_app(), re.sub(r'"[^"]*"', '""', re.sub(r"#.*", "", ASKED[name]))
    labels = {label for group in re.findall(r"\{([^}]*)\}|\bby \(([^)]*)\)", asked) for label in re.findall(r"[a-z_]+", " ".join(group))}
    numbers = {*re.findall(r"[A-Za-z_:]{2,}", re.sub(r"\{[^}]*\}|\bby \([^)]*\)|\[[^\]]*\]", "", asked))} - WORDS

    assert numbers and numbers <= said.keys()
    assert labels <= set().union(*(said[one] for one in numbers))


async def test_each_alarm_says_what_happens():
    for rule in RULES:
        assert rule["labels"]["severity"] in ("critical", "warning"), rule["alert"]
        assert rule["labels"]["says"][0].isupper() and rule["annotations"]["description"], rule["alert"]
    assert {"BackendDown", "HighErrorRate", "PartDown", "DiskAlmostFull", "NoGoodCopy"} <= {rule["alert"] for rule in RULES}


async def test_every_alarm_goes_out():
    """Grafana sends what Prometheus finds: one rule for all of them, so a new one cannot be forgotten."""
    sent, = [
        rule for path in (MONITORING / "grafana" / "provisioning" / "alerting").glob("*.yml")
        for group in yaml.safe_load(path.read_text(encoding="utf-8")).get("groups", []) for rule in group["rules"]
    ]

    assert 'ALERTS{alertstate="firing"}' in sent["data"][0]["model"]["expr"]
    assert sent["execErrState"] == "Error"  # Prometheus itself does not answer: that is said too


# ------------------------------------------------------------------------------- who reads them


@pytest.fixture
def key(monkeypatch) -> str:
    monkeypatch.setattr(get_settings(), "metrics_key", "m" * 64)
    return "m" * 64


async def test_the_key_of_the_monitoring_only_reads_the_numbers(key, client, monkeypatch):
    monkeypatch.setattr(main, "watch", _nothing)

    with_it = await client.get("/metrics", headers={"Authorization": f"Bearer {key}"})
    others = [await client.get("/metrics", headers=headers) for headers in (
        {}, {"Authorization": "Bearer "}, {"Authorization": f"Bearer {get_settings().bot_api_key}"}, {"Authorization": "Bearer cl\xe9".encode("latin-1")},
    )]
    as_the_bot = await client.get("/bot/orders", headers={"X-Bot-Key": key})

    assert with_it.status_code == 200 and "http_requests_total" in with_it.text
    assert [one.status_code for one in others] == [401] * 4
    assert as_the_bot.status_code == 401


async def test_without_a_key_nobody_reads_them(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "metrics_key", "")

    assert [(await client.get("/metrics", headers={"Authorization": f"Bearer{what}"})).status_code for what in ("", " ", " x")] == [401] * 3


async def _nothing(*_):
    return None


# ------------------------------------------------------------------------------- how many numbers there are


def _counted() -> set[tuple[str, str]]:
    """Each pair of a method and a route that there is a number of, in both."""
    return {
        (sample.labels["method"], sample.labels["endpoint"])
        for metric in (metrics.REQUEST_COUNT, metrics.REQUEST_DURATION) for family in metric.collect() for sample in family.samples
    }


async def test_what_somebody_sends_makes_no_number_of_its_own(client):
    """Each one stays until the API starts again, and is read every 15 seconds. Whatever is asked, there are as many as routes, and a few more."""
    metrics.REQUEST_COUNT.clear(), metrics.REQUEST_DURATION.clear()

    for method in ("PROPFIND", "LOCK", "M-SEARCH", "SUBSCRIBE", "ANYTHING"):
        for path in ("/services", "/auth/me", f"/orders/{WHO}/screenshots", "/nothing", "/uploads/services/a.png"):
            assert (await client.request(method, path)).status_code in (404, 405)
    for method in ("DELETE", "PUT", "HEAD", "PATCH"):
        assert (await client.request(method, f"/orders/{WHO}/screenshots")).status_code == 405
    assert _counted() == {(method, "no route") for method in ("other", "DELETE", "PUT", "HEAD", "PATCH")}

    await client.get("/auth/me")
    assert ("GET", "/auth/me") in _counted()


# ------------------------------------------------------------------------------- what is watched besides the requests


def _now(name: str, **labels) -> float:
    return REGISTRY.get_sample_value(name, labels)


@pytest.fixture
def parts(monkeypatch, tmp_path):
    """What each part answers when it is asked."""
    answers = {"database": (True, "connected"), "redis": True, "bot": (True, "reachable")}

    async def database():
        return answers["database"]

    async def redis():
        if answers["redis"] == "silent":
            await asyncio.sleep(60)
        if answers["redis"] is not True:
            raise answers["redis"]
        return True

    async def bot():
        return answers["bot"]

    monkeypatch.setattr(main, "_check_db", database)
    monkeypatch.setattr(main, "_check_bot", bot)
    monkeypatch.setattr("app.redis.redis_client._client", type("Redis", (), {"ping": staticmethod(redis)})())
    monkeypatch.setattr(main, "UPLOAD_DIR", tmp_path)
    return answers


async def test_each_part_says_if_it_works(parts):
    await main.watch()
    assert [_now("part_up", part=part) for part in ("database", "redis", "bot")] == [1, 1, 1]

    parts.update(database=(False, "timeout"), redis=ConnectionError("no"), bot=(False, "out of Discord"))
    await main.watch()
    assert [_now("part_up", part=part) for part in ("database", "redis", "bot")] == [0, 0, 0]


async def test_a_part_that_never_answers_does_not_hide_the_others(parts):
    """Prometheus waits 10 seconds for all of them. After that it says that the API does not answer, and nobody would look at Redis."""
    await main.watch()
    parts["redis"] = "silent"

    await asyncio.wait_for(main.watch(), 5)

    assert [_now("part_up", part=part) for part in ("database", "redis", "bot")] == [1, 0, 1]


async def test_nor_does_a_database_that_does_not_even_let_go(monkeypatch):
    """With a connection that was open already, closing it waits for the database as much as asking it something."""
    class Stuck:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            await asyncio.sleep(60)

        async def execute(self, _):
            await asyncio.sleep(60)

    monkeypatch.setattr("app.database.async_session", Stuck)

    assert await asyncio.wait_for(main._check_db(), 9) == (False, "timeout")


async def test_the_disk_and_the_last_good_copy(parts, tmp_path, monkeypatch):
    """The disk is the one where Docker keeps the volumes, the database too. The script of the copies leaves the hour of the last one."""
    monkeypatch.setattr("shutil.disk_usage", lambda path: (200, 170, 30) if Path(path) == tmp_path else None)

    await main.watch()
    assert (_now("disk_free_ratio"), _now("last_copy_timestamp_seconds")) == (0.15, 0)

    now = int(time.time())
    (tmp_path / ".last-copy").write_text(f"{now}\n")
    await main.watch()
    assert _now("last_copy_timestamp_seconds") == now

    (tmp_path / ".last-copy").write_text("nothing")
    await main.watch()
    assert _now("last_copy_timestamp_seconds") == 0


@pytest.mark.parametrize("answer, said", [
    ({"status": "ok", "discord": True}, (True, "reachable")), ({"status": "ok", "discord": False}, (False, "out of Discord")), (None, (False, "unreachable")),
])
async def test_a_bot_that_is_out_of_discord_does_not_work(answer, said, monkeypatch):
    """It goes on answering, and nobody in Discord hears it."""
    asked = []

    class Bot:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        async def get(self, url, **_):
            asked.append(url)
            if answer is None:
                raise OSError("nobody there")
            return type("Answer", (), {"json": staticmethod(lambda: answer)})()

    monkeypatch.setattr("httpx.AsyncClient", Bot)
    monkeypatch.setattr(main.settings, "bot_webhook_url", "http://bot.test")

    assert await main._check_bot() == said
    assert asked == ["http://bot.test/health"]


async def test_nothing_is_counted_that_nobody_writes():
    """A number that is always 0 looks as if all was well."""
    source = "".join(path.read_text(encoding="utf-8") for path in Path(main.__file__).parent.rglob("*.py") if path.name != "metrics.py")
    names = re.findall(r"^([A-Z_]+) = (?:Counter|Histogram|Gauge)\(", Path(metrics.__file__).read_text(encoding="utf-8"), re.M)

    assert names and [name for name in names if not re.search(rf"\b{name}\b[^\n]*\.(set|inc|observe|labels)\(", source)] == []
