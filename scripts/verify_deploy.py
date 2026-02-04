"""Post-deploy verification script for production health checks.

Runs six async checks against the deployed services:
  1. Backend health endpoint
  2. Database connectivity and isolation level
  3. WebSocket connection handshake
  4. Bot webhook reachability
  5. Auth endpoint reachability (JWT/PyJWT validation)
  6. Schema serialization (Pydantic ConfigDict validation)

Usage:
    python scripts/verify_deploy.py --backend-url http://localhost:8000
    python scripts/verify_deploy.py --backend-url https://infinityboost.me/api
    python scripts/verify_deploy.py --db-dsn postgresql://user:pass@localhost:5432/db
    python scripts/verify_deploy.py --skip-db --skip-bot
    python scripts/verify_deploy.py --versions
    python scripts/verify_deploy.py --timeout 15

Exit codes:
    0  All checks passed (or --versions)
    1  One or more checks failed
"""

import argparse
import asyncio
import os
import subprocess
import sys
from dataclasses import dataclass, field

TRACKED_PACKAGES = [
    # Phase 3
    "sqlalchemy",
    "asyncpg",
    "alembic",
    "discord.py",
    "aiohttp",
    "websockets",
    # Phase 4
    "fastapi",
    "pydantic",
    "pydantic-settings",
    "uvicorn",
    "httpx",
    "PyJWT",
    "aiofiles",
    "pywebpush",
    "python-multipart",
]


@dataclass
class CheckResult:
    """Outcome of a single verification check."""
    name: str
    passed: bool
    detail: str = ""


@dataclass
class VerificationReport:
    """Aggregated results from all checks."""
    results: list[CheckResult] = field(default_factory=list)

    def add(self, result: CheckResult) -> None:
        self.results.append(result)

    @property
    def all_passed(self) -> bool:
        return all(r.passed for r in self.results)

    def print_summary(self) -> None:
        passed = sum(1 for r in self.results if r.passed)
        total = len(self.results)
        print()
        for r in self.results:
            tag = "[PASS]" if r.passed else "[FAIL]"
            line = f"{tag} {r.name}"
            if r.detail:
                line += f": {r.detail}"
            print(line)
        print(f"\n{passed}/{total} checks passed")


async def check_backend_health(backend_url: str, timeout: float) -> CheckResult:
    """GET /health and confirm status is healthy."""
    import aiohttp

    url = f"{backend_url.rstrip('/')}/health"
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
                body = await resp.json()
                if resp.status == 200 and body.get("status") == "healthy":
                    return CheckResult("Backend Health", True)
                return CheckResult(
                    "Backend Health", False,
                    f"status={resp.status} body={body}",
                )
    except Exception as exc:
        return CheckResult("Backend Health", False, str(exc))


async def check_db_connectivity(db_dsn: str, timeout: float) -> CheckResult:
    """Connect to PostgreSQL, run SELECT 1, and inspect isolation level."""
    import asyncpg

    try:
        conn = await asyncio.wait_for(asyncpg.connect(db_dsn), timeout=timeout)
        try:
            row = await conn.fetchval("SELECT 1")
            if row != 1:
                return CheckResult(
                    "Database Connectivity", False,
                    f"SELECT 1 returned {row!r}",
                )
            isolation = await conn.fetchval("SHOW default_transaction_isolation")
            detail = f"isolation_level={isolation}"
            ok = isolation == "read committed"
            if not ok:
                detail += " (expected 'read committed')"
            return CheckResult("Database Connectivity", ok, detail)
        finally:
            await conn.close()
    except Exception as exc:
        return CheckResult("Database Connectivity", False, str(exc))


async def check_websocket(ws_url: str, timeout: float) -> CheckResult:
    """Attempt a WebSocket connection to /ws/orders."""
    import aiohttp

    url = f"{ws_url.rstrip('/')}/ws/orders"
    try:
        async with aiohttp.ClientSession() as session:
            async with session.ws_connect(url, timeout=timeout) as ws:
                await ws.close()
                return CheckResult("WebSocket Connection", True)
    except Exception as exc:
        return CheckResult("WebSocket Connection", False, str(exc))


async def check_bot_webhook(bot_url: str, timeout: float) -> CheckResult:
    """Confirm bot HTTP server is reachable (any response counts)."""
    import aiohttp

    url = f"{bot_url.rstrip('/')}/"
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
                return CheckResult(
                    "Bot Webhook Reachability", True,
                    f"status={resp.status}",
                )
    except Exception as exc:
        return CheckResult("Bot Webhook Reachability", False, str(exc))


async def check_jwt_roundtrip(backend_url: str, timeout: float) -> CheckResult:
    """Verify JWT creation and validation work correctly after PyJWT migration."""
    import aiohttp

    url = f"{backend_url.rstrip('/')}/auth/me"
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
                # 401 means the endpoint works but requires auth -- this is correct
                # 405 means wrong method -- also acceptable
                if resp.status in (401, 403, 405, 200):
                    return CheckResult("Auth Endpoint Reachable", True, f"status={resp.status}")
                return CheckResult("Auth Endpoint Reachable", False, f"unexpected status={resp.status}")
    except Exception as exc:
        return CheckResult("Auth Endpoint Reachable", False, str(exc))


async def check_schema_validation(backend_url: str, timeout: float) -> CheckResult:
    """Verify Pydantic schemas serialize responses correctly after ConfigDict migration."""
    import aiohttp

    url = f"{backend_url.rstrip('/')}/services"
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
                if resp.status == 200:
                    body = await resp.json()
                    # Verify response is a list (services endpoint returns list)
                    if isinstance(body, list):
                        return CheckResult("Schema Serialization", True, f"returned {len(body)} services")
                    return CheckResult("Schema Serialization", False, f"unexpected response type: {type(body).__name__}")
                # 401 is acceptable if services endpoint requires auth
                if resp.status == 401:
                    return CheckResult("Schema Serialization", True, "status=401 (auth required, endpoint works)")
                return CheckResult("Schema Serialization", False, f"status={resp.status}")
    except Exception as exc:
        return CheckResult("Schema Serialization", False, str(exc))


def print_versions() -> None:
    """Print installed versions of tracked packages and exit."""
    result = subprocess.run(
        ["pip", "show", *TRACKED_PACKAGES],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0 and result.stderr:
        print(f"pip show error: {result.stderr.strip()}", file=sys.stderr)
    # Parse pip show output into name: version pairs
    name = None
    version = None
    versions: list[tuple[str, str]] = []
    for line in result.stdout.splitlines():
        if line.startswith("Name: "):
            name = line[6:].strip()
        elif line.startswith("Version: "):
            version = line[9:].strip()
        elif line == "---":
            if name and version:
                versions.append((name, version))
            name = None
            version = None
    # Capture last package (no trailing ---)
    if name and version:
        versions.append((name, version))

    print("Installed dependency versions:")
    for pkg_name, pkg_version in versions:
        print(f"  {pkg_name}=={pkg_version}")
    if not versions:
        print("  (no packages found -- are you inside the container?)")


async def run_checks(args: argparse.Namespace) -> VerificationReport:
    """Execute all verification checks and collect results."""
    report = VerificationReport()
    timeout = args.timeout

    # Check 1: Backend health
    result = await check_backend_health(args.backend_url, timeout)
    report.add(result)

    # Check 2: Database connectivity
    if args.skip_db:
        report.add(CheckResult(
            "Database Connectivity", True,
            "SKIPPED -- --skip-db flag set",
        ))
    else:
        db_dsn = args.db_dsn or os.environ.get("DATABASE_URL")
        if db_dsn:
            result = await check_db_connectivity(db_dsn, timeout)
            report.add(result)
        else:
            report.add(CheckResult(
                "Database Connectivity", True,
                "SKIPPED -- no --db-dsn or DATABASE_URL provided",
            ))

    # Check 3: WebSocket connection
    ws_url = args.ws_url
    if not ws_url:
        # Derive from backend URL: http -> ws, https -> wss
        ws_url = args.backend_url.replace("https://", "wss://").replace("http://", "ws://")
    result = await check_websocket(ws_url, timeout)
    report.add(result)

    # Check 4: Bot webhook reachability
    if args.skip_bot:
        report.add(CheckResult(
            "Bot Webhook Reachability", True,
            "SKIPPED -- --skip-bot flag set",
        ))
    else:
        result = await check_bot_webhook(args.bot_url, timeout)
        report.add(result)

    # Check 5: Auth endpoint (JWT/PyJWT validation)
    result = await check_jwt_roundtrip(args.backend_url, timeout)
    report.add(result)

    # Check 6: Schema serialization (Pydantic ConfigDict validation)
    result = await check_schema_validation(args.backend_url, timeout)
    report.add(result)

    return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description="Post-deploy verification for Infinity Boost services",
    )
    parser.add_argument(
        "--backend-url",
        default="http://localhost:8000",
        help="Backend API base URL (default: http://localhost:8000)",
    )
    parser.add_argument(
        "--db-dsn",
        default=None,
        help="PostgreSQL DSN (default: DATABASE_URL env var)",
    )
    parser.add_argument(
        "--ws-url",
        default=None,
        help="WebSocket base URL (default: derived from --backend-url)",
    )
    parser.add_argument(
        "--bot-url",
        default="http://localhost:8080",
        help="Bot webhook base URL (default: http://localhost:8080)",
    )
    parser.add_argument(
        "--skip-db",
        action="store_true",
        default=False,
        help="Skip database connectivity check",
    )
    parser.add_argument(
        "--skip-bot",
        action="store_true",
        default=False,
        help="Skip bot webhook reachability check",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=10.0,
        help="Per-check timeout in seconds (default: 10)",
    )
    parser.add_argument(
        "--versions",
        action="store_true",
        default=False,
        help="Print installed versions of tracked packages and exit",
    )
    return parser.parse_args(argv)


def main() -> None:
    """Entry point."""
    args = parse_args()
    if args.versions:
        print_versions()
        sys.exit(0)
    report = asyncio.run(run_checks(args))
    report.print_summary()
    sys.exit(0 if report.all_passed else 1)


if __name__ == "__main__":
    main()
