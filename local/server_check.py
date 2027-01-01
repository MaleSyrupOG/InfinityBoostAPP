"""Start docker-compose.yml from nothing, as README.md says for a real server, look at it from outside, and lose it and bring it back.

    python3 local/server_check.py        about 8 minutes, more the first time. It ends with "SERVER: ALL PASSED" (Linux, Compose 2.24)

It has invented settings, a project of its own that is taken away at the end, and nothing published (local/server.yaml): it can run beside
the demo and beside a real installation, and it reads the .env of neither.
"""
import json
import os
from contextlib import contextmanager
from pathlib import Path
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time

WEB, API = "https://boost.test", "https://api.boost.test"
WHO, NAME = "912345678901234567", "maria.lopez"


# ------------------------------------------------------------------------------- inside its containers


def discord():
    """Stands in for Discord: it keeps what the alarms say, and gives it back."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    said = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            said.append(self.rfile.read(int(self.headers["Content-Length"])).decode())
            self.send_response(204)
            self.end_headers()

        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(said).encode())

        def log_message(self, *_):
            pass

    ThreadingHTTPServer(("", 8099), Handler).serve_forever()


async def fill():
    """Somebody who bought something, with their gold and a file that they sent, and an admin. Each of them with an open session."""
    from datetime import datetime
    from app.database import async_session
    from app.models import Order, OrderStatus, Service, ServiceCategory, Transaction, User, UserRole
    from app.models.order import Faction, Region
    from app.models.transaction import TransactionType
    from app.permissions import ALL_PERMISSIONS
    from app.services.auth import create_access_token, create_refresh_token

    long_ago = datetime(2026, 1, 2)
    async with async_session() as db:
        buyer = User(discord_id=WHO, discord_username=NAME, role=UserRole.CUSTOMER, roles=["customer"], is_guild_member=True, loyalty_balance=1234)
        admin = User(
            discord_id="912345678901234568", discord_username="boss", role=UserRole.ADMIN, roles=["customer", "admin"], is_guild_member=True,
            admin_permissions=ALL_PERMISSIONS,
        )
        service = Service(name="Checked", description="Checked", category=ServiceCategory.MYTHIC_PLUS, price_eu=50_000, price_us=50_000)
        db.add_all([buyer, admin, service])
        await db.flush()
        order = Order(
            order_number="WOW-9001", verification_code="IB-CHECKED1", customer_id=buyer.id, service_id=service.id,
            status=OrderStatus.COMPLETED, total_gold=50_000, gold_paid=50_000,
            character_name="Checked", character_realm="Silvermoon", faction=Faction.HORDE, region=Region.EU, created_at=long_ago,
            updated_at=long_ago, completed_at=long_ago,
        )
        db.add(order)
        await db.flush()
        db.add(Transaction(order_id=order.id, type=TransactionType.PAYMENT, gold_amount=50_000, character_received="Bank", realm_received="Silvermoon"))
        await db.commit()
        print(json.dumps({
            "refresh": await create_refresh_token(WHO), "stays": await create_refresh_token(admin.discord_id), "buyer": create_access_token({"sub": WHO}), "order": str(order.id), "person": str(buyer.id),
            "admin": create_access_token({"sub": admin.discord_id}),
        }))
    Path("/app/uploads/disputes/proof.png").write_bytes(b"\x89PNG of maria")


async def figures():
    """What a copy has to bring back: how many rows each table has, all the gold, and every file."""
    import hashlib
    from sqlalchemy import text
    from app.database import async_session

    async with async_session() as db:
        names = (await db.scalars(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1"))).all()
        rows = {name: await db.scalar(text(f'SELECT count(*) FROM "{name}"')) for name in names}
        gold = [int(await db.scalar(text(f"SELECT sum({column}) FROM {table}"))) for table, column in (
            ("orders", "gold_paid"), ("transactions", "gold_amount"), ("users", "loyalty_balance"),
        )]
    files = {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(Path("/app/uploads").rglob("*")) if path.is_file()}
    files.pop("/app/uploads/.last-copy", None)
    print(json.dumps({"rows": rows, "gold": gold, "files": files}))


def outside(made: dict):
    """As somebody on the Internet, through the proxy."""
    import socket
    import ssl
    import httpx
    from websockets.sync.client import connect

    trusting = ssl.create_default_context()
    trusting.check_hostname, trusting.verify_mode = False, ssl.CERT_NONE  # the certificates of the check are of nobody
    with httpx.Client(verify=trusting, timeout=30) as web:
        for name in (WEB, API):
            answer = web.get(name.replace("https", "http") + "/health")
            assert answer.is_redirect and answer.headers["location"].startswith(name), (name, answer.status_code, answer.headers)
        page = web.get(WEB + "/services")
        policy = page.headers["content-security-policy"]
        assert page.status_code == 200 and f"connect-src 'self' {API} wss://api.boost.test;" in policy and "infinityboost" not in policy, policy
        # What is no file is a page of the app. Whatever an address is, it is answered at once, and so is whoever comes after it
        for address in ("/", "/orders/12", "/lookup?order=WOW-9001", "/assets", "/assets/missing.js"):
            answer = web.get(WEB + address, timeout=5)
            assert (answer.status_code, answer.text, answer.headers["cache-control"]) == (200, page.text, page.headers["cache-control"]), address
        script = re.search(r'src="(/assets/[^"]+)"', page.text)[1]
        assert web.get(WEB + script).headers["cache-control"] == "public, max-age=31536000, immutable"
        for strange in ("/" + "a" * 4000, "/a" * 2000, *("/orders" * 30 + f"/{one}" for one in ("%00", "%0A", "%20", "%2F", "%C3%A9", "%E2%80%A8", "%zz"))):
            web.get(WEB + strange, timeout=5)
            assert web.get(WEB + "/", timeout=5).status_code == 200, strange[-20:]
        health = web.get(API + "/health")
        assert (health.status_code, health.json()) == (200, {"status": "healthy"}), health.text
        assert web.get(API + "/services", headers={"Origin": WEB}).headers["access-control-allow-origin"] == WEB

        keys = {"X-Bot-Key": os.environ["BOT_API_KEY"], "Authorization": f"Bearer {os.environ['METRICS_KEY']}"}
        for path in ("/bot/orders", "/BOT/orders", f"/booster-payments/bot/pending/{WHO}", "/metrics"):
            assert web.get(API + path, headers=keys).status_code == 404, path

        buyer, admin = ({"Authorization": f"Bearer {made[who]}"} for who in ("buyer", "admin"))
        assert web.get(f"{API}/orders/{made['order']}", headers=buyer).raise_for_status().json()["order_number"] == "WOW-9001"
        # A file of 9 MB gets to the API, which does not want this one. One of 12 does not get in
        sent = [web.post(
            f"{API}/orders/{made['order']}/screenshots", headers=admin, files={"file": ("a.png", b"x" * megabytes * 1024 * 1024, "image/png")},
        ) for megabytes in (9, 12)]
        assert sent[0].status_code in (400, 403, 409, 415, 422) and sent[0].json()["detail"] and sent[1].status_code == 413, [one.status_code for one in sent]

        with connect("wss://api.boost.test/ws/orders", ssl=trusting, open_timeout=10) as live:
            live.send(json.dumps({"type": "auth", "token": made["buyer"]}))
            assert json.loads(live.recv(timeout=10)) == {"type": "connected"}

        banned = web.post(f"{API}/admin/users/{made['person']}/ban?reason={NAME}", headers=admin)
        assert banned.status_code == 200, banned.text
        (ban, *_) = web.get(API + "/admin/audit-logs", params={"action": "user_banned"}, headers=admin).raise_for_status().json()["logs"]
    assert ban["ip_address"] == socket.gethostbyname(socket.gethostname()), ban  # who asked, and not the proxy
    print("https, both names, the live connection, the sizes and the Audit Log")


def monitoring():
    """Prometheus reads the API with its own key, and Grafana has where to send the alarms."""
    import httpx
    for _ in range(20):
        targets = {one["labels"]["job"]: one["health"] for one in httpx.get("http://prometheus:9090/api/v1/targets").json()["data"]["activeTargets"]}
        if targets == {"backend": "up", "prometheus": "up"}:
            break
        time.sleep(3)
    assert targets == {"backend": "up", "prometheus": "up"}, targets
    with_the_other = httpx.get("http://backend:8000/metrics", headers={"Authorization": f"Bearer {os.environ['BOT_API_KEY']}"})
    assert with_the_other.status_code == 401
    print(json.dumps(httpx.get("http://discord:8099").json()))


# ------------------------------------------------------------------------------- on the server


HERE = Path(__file__).resolve().parents[1]
PROJECT = os.environ.get("SERVER_CHECK_PROJECT", "infinityboost-server-check")


def settings_of(example: str) -> str:
    """The .env.example, filled in as step 2 of the README says."""
    own = {
        "DISCORD_GUILD_ID": "912345678901234500", "DISCORD_CLIENT_ID": "912345678901234501", "DISCORD_BOT_TOKEN": "invented",
        "ALERTS_DISCORD_WEBHOOK_URL": "http://discord:8099/api/webhooks/1/invented",
    }
    compose = (HERE / "docker-compose.yml").read_text(encoding="utf-8")
    for name in re.findall(r"\$\{(\w+):\?", compose):
        own.setdefault(name, secrets.token_hex(32))
    filled = re.sub(r"^([A-Z_]+)=(.*)$", lambda line: f"{line[1]}={own.get(line[1], line[2])}", example, flags=re.M)
    return filled.replace("yourdomain.com", "boost.test")


class Server:
    """A real server, in a project of its own. local/crowd_check.py starts the same one, with more in `compose`."""

    def __init__(self, files: Path, project: str = PROJECT, compose: tuple[str, ...] = ()):
        self.files, self.project = files, project
        example = (HERE / ".env.example").read_text(encoding="utf-8")
        # What is in the environment, as in the pipeline, would go before what is in the file
        others = {*re.findall(r"^([A-Z_]+)=", example, re.M)}
        self.env = {name: value for name, value in os.environ.items() if name not in others and not name.startswith("COMPOSE_")} | {
            "COMPOSE_PROJECT_NAME": project,
            "COMPOSE_FILE": ":".join(f"{HERE}/{one}" for one in ("docker-compose.yml", "local/server.yaml", *compose)),
            "COMPOSE_ENV_FILES": str(files / "settings"), "SERVER_CHECK_FILES": str(files), "BACKUP_DIR": str(files / "copies"),
        }
        (files / "settings").touch(0o600)
        (files / "settings").write_text(settings_of(example))
        for name in ("alert.rules.yml", "copies.rules.yml"):
            rules = (HERE / "monitoring" / name).read_text(encoding="utf-8")
            (files / name).write_text(re.sub(r"for: \d+[mh]", "for: 10s", rules).replace("[10m]", "[1m]").replace("> 8", "> 2"))
        proxy = (HERE / "proxy" / "Caddyfile").read_text(encoding="utf-8").replace("yourdomain.com", "boost.test")
        proxy = proxy.replace("localhost:3000", "frontend:3000").replace("localhost:8000", "backend:8000")
        (files / "Caddyfile").write_text(proxy.replace("{\n", "{\n\tlocal_certs\n", 1))
        files.chmod(0o755)
        for name in ("alert.rules.yml", "copies.rules.yml", "Caddyfile"):
            (files / name).chmod(0o644)

    def run(self, *command: str, good: bool = True, **more) -> str:
        done = subprocess.run(command, cwd=HERE, env=self.env, capture_output=True, text=True, **more)
        if (done.returncode == 0) != good:
            raise SystemExit(f"{' '.join(command)[:200]} ended with {done.returncode}\n{done.stdout[-3000:]}\n{done.stderr[-5000:]}")
        return done.stdout if good else done.stderr

    def compose(self, *command: str, **more) -> str:
        return self.run("docker", "compose", *command, **more)

    @contextmanager
    def raised(self, start=None):
        """From nothing, with step 3 of README.md, and at the end all of it is taken away. `start` does the last of its commands in another way,
        once there is a certificate."""
        readme = (HERE / "README.md").read_text(encoding="utf-8")
        steps = re.search(r"\*\*3\. Start\.\*\*.*?```bash\n(.*?)```", readme, re.S)[1]
        assert "docker compose up -d --build --wait" in steps
        made_here = not (HERE / "postgres" / "ssl").exists()
        if made_here and not shutil.which("openssl"):  # the images of Python have it
            image = re.search(r"^FROM (\S+)", (HERE / "backend" / "Dockerfile").read_text(encoding="utf-8"))[1]
            (self.files / "openssl").write_text(f'#!/bin/sh\nexec docker run --rm -v "$PWD:/here" -w /here {image} openssl "$@"\n')
            (self.files / "openssl").chmod(0o755)
            self.env["PATH"] = f"{self.files}:{self.env['PATH']}"
        where = steps.index("docker compose")
        try:
            self.run("sh", "-ec", (steps[:where] if made_here else "") + ("" if start else steps[where:]))
            if start:
                start()
            yield
        finally:
            # Whoever stops it now would leave a half of it behind. Ctrl+C reaches every program of its terminal, so these ones are in none
            for one in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
                signal.signal(one, signal.SIG_IGN)
            say("all of it is taken away now")
            alone = {"capture_output": True, "start_new_session": True}
            subprocess.run(["docker", "compose", "down", "-v", "--remove-orphans"], cwd=HERE, env=self.env, **alone)
            subprocess.run(["docker", "rmi", *(f"{self.project}-{one}" for one in ("db", "migrate", "backend", "bot", "frontend"))], **alone)
            if made_here:
                shutil.rmtree(HERE / "postgres" / "ssl", ignore_errors=True)

    def inside(self, what: str, *said: str, how: tuple[str, ...] = ("exec", "-T")) -> str:
        return self.compose(*how, "backend", "python", "server_check.py", what, *said)

    def told(self, what: str, seconds: int = 240) -> None:
        """Wait for Discord to hear it."""
        for _ in range(seconds // 5):
            if any(what in one for one in json.loads(self.inside("monitoring"))):
                return
            time.sleep(5)
        raise SystemExit(f"Nobody heard: {what}\n{self.compose('logs', '--tail', '40', 'grafana')}")


def say(what: str) -> None:
    print(f"{time.strftime('%H:%M:%S')} {what}", flush=True)


def check(files: Path) -> None:
    server = Server(files)
    readme = (HERE / "README.md").read_text(encoding="utf-8")
    update = re.search(r"### Updates.*?```bash\n(.*?)```", readme, re.S)[1]
    assert "--force-recreate prometheus grafana" in update.splitlines()[-1]
    say("from nothing, with the steps of README.md")
    with server.raised():
        say("every part answers\n" + server.compose("ps", "-a", "--format", "{{.Service}}: {{.Status}}"))
        server.compose(
            "run", "--rm", "--no-deps", "-T", "-v", f"{HERE}/monitoring:/monitoring:ro", "--entrypoint", "promtool",
            "prometheus", "test", "rules", "/monitoring/alarms.test.yml",
        )
        say("the alarm of a part waits for one that is starting, and not for one that does not come")
        made = json.loads(server.inside("fill"))
        say(f"from outside: {server.inside('outside', json.dumps(made))}")

        server.run("sh", "-ec", update.splitlines()[-1])
        server.told("There is no good copy")
        say("nobody made a copy yet, and Discord heard it, also with the monitoring made again as in an update")

        server.compose("up", "-d", "--wait", "--force-recreate", "--no-deps", "redis")
        kept = server.compose("exec", "-T", "redis", "redis-cli", "--scan", "--pattern", "refresh:*").split()
        assert len(kept) == 1, f"{len(kept)} sessions, and not the one of the admin: the buyer was suspended, which ends theirs"
        say("Redis was made again, and the session is there")

        before = json.loads(server.inside("figures"))
        say(server.run("sh", "scripts/backup.sh").strip())
        first, = (files / "copies").iterdir()
        server.told("It is over: There is no good copy")
        say("Discord heard that there is one")

        os.utime(first, (time.time() - 40 * 86400,) * 2)
        server.compose("stop", "db")
        assert "NOT made" in server.run("sh", "scripts/backup.sh", good=False)
        assert [first] == [*(files / "copies").iterdir()], "a copy that failed took a good one with it"
        server.compose("start", "db")
        say("with the database stopped there is no copy, and the good one stays")

        server.compose("stop", "redis")
        server.told("A part of the app does not work: redis")
        waits = server.compose("exec", "-T", "backend", "python", "-c", (
            "import httpx, sys; answer = httpx.get('http://backend:8000/auth/me', headers={'Authorization': 'Bearer ' + sys.argv[1]}, timeout=20); "
            "print(answer.status_code, answer.json()['detail'])"
        ), made["admin"])
        assert waits.startswith("503 We cannot check who is signed in"), waits
        server.compose("start", "redis")
        say("all that Discord heard: " + server.inside("monitoring").strip())
        say(f"without Redis: {waits.strip()}. Discord heard that too")

        log = server.compose("logs", "--no-log-prefix")
        found = [one for one in (WHO, NAME, made["refresh"], made["stays"], made["admin"]) if one in log]
        assert not found, f"the logs have {found}: " + "\n".join(line for line in log.splitlines() if any(one in line for one in found))[:2000]
        say("the logs name nobody. The memory of each part:\n" + server.run(
            "docker", "stats", "--no-stream", "--format", "{{.Name}} {{.MemUsage}}", *server.compose("ps", "-q").split(),
        ))

        say("the server is lost: its containers and its volumes")
        server.compose("down", "-v")
        assert "database already" not in server.run("sh", "scripts/restore.sh", str(first))
        after = json.loads(server.inside("figures", how=("run", "--rm", "--no-deps", "-T")))
        assert after == before, f"{before}\n{after}"
        assert "has a database already" in server.run("sh", "scripts/restore.sh", str(first), good=False)
        say(f"a copy brought back {sum(after['rows'].values())} rows, {after['gold']} gold and {len(after['files'])} file(s)")

        server.compose("up", "-d", "--wait")
        assert WHO in server.compose("exec", "-T", "db", "psql", "-U", "postgres", "-d", "wow_pos", "-Atc", "SELECT discord_id FROM users")
        say("and the app starts with it")


if __name__ == "__main__":
    if len(sys.argv) > 1:  # in one of its containers
        import asyncio
        does = {"discord": discord, "fill": fill, "figures": figures, "outside": outside, "monitoring": monitoring}[sys.argv[1]]
        answer = does(*(json.loads(one) for one in sys.argv[2:]))
        if asyncio.iscoroutine(answer):
            asyncio.run(answer)
    else:
        with tempfile.TemporaryDirectory(prefix="server-check-") as folder:
            check(Path(folder))
        print("SERVER: ALL PASSED")
