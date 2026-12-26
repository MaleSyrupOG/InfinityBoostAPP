"""Start only the local Compose project. Never load a repository .env."""
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
from urllib.request import build_opener, ProxyHandler

HERE = Path(__file__).resolve().parent
ENV = HERE / ".env.runtime"
BASE = "http://127.0.0.1:13000"
KEYS = ("OWNER", "APP", "CACHE", "JWT", "BOT", "GRAFANA")


def compose(*args, tests=False):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("COMPOSE_", "IB_LOCAL_"))}
    env.pop("DOCKER_CONTEXT", None)
    env["DOCKER_HOST"] = "unix:///var/run/docker.sock"
    project = "infinityboost-checks" if tests else "infinityboost-local"
    file = "checks.yaml" if tests else "compose.yaml"
    subprocess.run(["docker", "compose", "--env-file", str(ENV), "-p", project,
                    "-f", str(HERE / file), *args], cwd=HERE, env=env, check=True)


def ready():
    http = build_opener(ProxyHandler({}))
    for url in (BASE + "/api/health", BASE + "/local/", BASE + "/",
                "http://127.0.0.1:13001/api/health", "http://127.0.0.1:19090/-/ready"):
        for attempt in range(40):
            try:
                with http.open(url, timeout=4) as response:
                    if response.status == 200:
                        print("OK", url)
                        break
            except OSError:
                pass
            time.sleep(2)
        else:
            raise SystemExit(f"No responde {url}. Consulta el estado y los registros.")


def check_metrics():
    http = build_opener(ProxyHandler({}))
    grafana = "http://127.0.0.1:13001/api/"
    for _ in range(24):
        try:
            with http.open(grafana + "dashboards/uid/ib-overview", timeout=4) as response:
                dashboard = json.load(response)
            assert not dashboard["meta"]["canEdit"]
            query = grafana + "datasources/proxy/uid/prometheus/api/v1/query?query=up"
            with http.open(query, timeout=4) as response:
                result = json.load(response)["data"]["result"]
            targets = {row["metric"]["job"]: row["value"][1] for row in result}
            if targets.get("backend") == targets.get("prometheus") == "1":
                print("OK · Grafana y Prometheus reciben métricas del entorno local")
                return
        except OSError:
            pass
        time.sleep(2)
    raise SystemExit("Grafana no puede leer las métricas locales de Prometheus.")


def main():
    action, *rest = sys.argv[1:] or ["status"]
    if action not in ("up", "status", "logs", "check", "test", "test-bot", "down", "config"):
        raise SystemExit("Uso: python local/manage.py up|status|logs|check|test|test-bot|down|config")
    if not ENV.exists():
        if action in ("down", "status", "logs", "check"):
            raise SystemExit("Primero inicia el entorno local con up.")
        with ENV.open("x", encoding="ascii") as output:
            ENV.chmod(0o600)
            for name in KEYS:
                print(f"IB_LOCAL_{name}={secrets.token_hex(32)}", file=output)
    if action == "up":
        compose("config", "--quiet")
        compose("build", "backend", "frontend", "bot")
        compose("up", "--no-build", "-d", "--wait", "--wait-timeout", "240")
        # Refresh the gateway after WSL cold starts and bind-mounted config changes.
        compose("restart", "gateway")
        ready()
        print("Perfiles de prueba", BASE + "/api/local/profiles")
    elif action == "check":
        ready()
        compose("exec", "-T", "backend", "python", "/app/smoke.py")
        compose("exec", "-T", "bot", "python", "/app/bot_check.py")
        check_metrics()
    elif action == "config":
        compose("config", "--quiet")
    elif action == "status":
        compose("ps", "-a")
    elif action == "logs":
        compose("logs", "--tail", "60", *rest)
    elif action == "down":
        compose("down")
    elif action == "test-bot":
        try:
            compose("build", "bot-test", tests=True)
            compose("run", "--rm", "-T", "--no-deps", "bot-test", "python", "-m", "pytest",
                    "-p", "no:cacheprovider", "--tb=short", "-q", *rest, tests=True)
        finally:
            compose("down", tests=True)
    else:
        try:
            compose("build", "test", tests=True)
            compose("run", "--rm", "-T", "test", "python", "-m", "pytest",
                    "-p", "no:cacheprovider", "--tb=short", "-q", *rest, tests=True)
        finally:
            compose("down", tests=True)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode)
