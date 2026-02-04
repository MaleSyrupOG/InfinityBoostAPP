# Phase 3: Backend Dependencies (Safe) - Research

**Researched:** 2026-02-04
**Domain:** Python backend dependency upgrades (SQLAlchemy, asyncpg, Alembic, discord.py, aiohttp, websockets)
**Confidence:** HIGH

## Summary

This phase upgrades 6 backend Python dependencies across two deployment units (backend FastAPI server, Discord bot) from their current pinned versions to the latest stable releases. The codebase runs on Python 3.12 in Docker containers, uses PostgreSQL 15 with SSL, and has no Alembic migration infrastructure yet (the database was created via `Base.metadata.create_all`).

Research confirms that all target versions are within the same major version line (except websockets 12->16, but the project does not import websockets directly). The upgrades are mechanical -- no API signatures the project uses have changed incompatibly. The primary risks are: (1) the SQLAlchemy asyncpg isolation level default change, (2) the aiohttp `base_url` auth-origin-matching change, and (3) the greenlet dependency now requiring explicit `sqlalchemy[asyncio]` install target.

**Primary recommendation:** Upgrade in two waves -- DB stack first (SQLAlchemy + asyncpg + Alembic bootstrap), then network stack (discord.py + aiohttp + websockets) -- with verification scripts and soak periods between waves.

## Standard Stack

### Target Versions

| Library | Current | Target | Scope | Risk Level |
|---------|---------|--------|-------|------------|
| SQLAlchemy[asyncio] | 2.0.25 | 2.0.46 | backend + bot | LOW -- same 2.0.x line, bug fixes + minor features |
| asyncpg | 0.29.0 | 0.31.0 | backend + bot | LOW -- additive features, Python version drops only |
| Alembic | 1.13.1 | 1.18.3 | backend (new) | LOW -- new install, no migration path from prior version |
| discord.py | 2.3.2 | 2.6.4 | bot | LOW -- same 2.x line, no breaking API changes |
| aiohttp | 3.9.1 | 3.11.11 | backend + bot | MEDIUM -- `base_url` auth behavior change in 3.11 |
| websockets | 12.0 | 14.2 | backend (transitive) | LOW -- not imported directly, uvicorn dependency |

### Version Targeting Rationale

**aiohttp pinned to 3.11.x, NOT 3.13.x:** The jump from 3.9.1 to 3.13.3 introduces multiple behavioral changes across 3.11, 3.12, and 3.13. Targeting 3.11.11 (latest 3.11 patch) limits the blast radius to one minor version jump. Key reasons:
- 3.12 changes default `sock_connect` timeout to 30s (could cause new timeouts)
- 3.12 had a DNSResolver leak regression (fixed in 3.13)
- 3.13 changes SSL shutdown defaults and swaps compression dependencies
- 3.11 already includes Python 3.13 support, performance improvements, and security fixes
- discord.py 2.6.4 requires `aiohttp>=3.7.4,<4` -- 3.11.x is fully compatible

**websockets pinned to 14.2, NOT 16.0:** websockets 16.0 requires Python >=3.10 (fine for our 3.12), but 15.0 introduces automatic proxy detection that could change connection behavior. Since the project does not import websockets directly (FastAPI/Starlette handles WebSocket, uvicorn uses websockets as its WS protocol handler), staying at 14.2 avoids unnecessary proxy-detection behavioral changes. uvicorn requires `websockets>=10.4`.

**SQLAlchemy uses `[asyncio]` extra:** As of 2.0.46, greenlet is no longer installed by default. The project uses async SQLAlchemy exclusively, so `sqlalchemy[asyncio]==2.0.46` is required to pull in greenlet.

### Shared Dependencies Between Containers

Both `backend/requirements.txt` and `bot/requirements.txt` share:
- `sqlalchemy[asyncio]` -- both use async sessions
- `asyncpg` -- both connect to PostgreSQL
- `aiohttp` -- backend uses it for SLA monitoring webhooks; bot uses it for HTTP client + webhook server

These MUST be upgraded in lockstep to avoid version conflicts if either container references the same database.

### Installation

**backend/requirements.txt changes:**
```
sqlalchemy[asyncio]==2.0.46    # was: sqlalchemy[asyncio]==2.0.25
asyncpg==0.31.0                # was: asyncpg==0.29.0
alembic==1.18.3                # NEW
aiohttp==3.11.11               # was: aiohttp==3.9.1
websockets==14.2               # was: websockets==12.0
```

**bot/requirements.txt changes:**
```
discord.py==2.6.4              # was: discord.py==2.3.2
aiohttp==3.11.11               # was: aiohttp==3.9.1
sqlalchemy[asyncio]==2.0.46    # was: sqlalchemy[asyncio]==2.0.25
asyncpg==0.31.0                # was: asyncpg==0.29.0
```

## Architecture Patterns

### Wave 1: DB Stack (SQLAlchemy + asyncpg + Alembic Bootstrap)

**What:** Upgrade SQLAlchemy and asyncpg in both containers, bootstrap Alembic in the backend.

**Why first:** The database layer is foundational. If SQLAlchemy or asyncpg breaks, everything breaks. Better to isolate this risk.

**Sequence:**
1. Update `sqlalchemy[asyncio]` and `asyncpg` versions in both requirements.txt files
2. Remove `future=True` from `create_async_engine()` call (no-op in 2.0, will be deprecated)
3. Initialize Alembic in the backend (`alembic init`)
4. Configure `env.py` to use async engine and import all models via `Base.metadata`
5. Generate initial migration with `alembic revision --autogenerate -m "baseline"`
6. Stamp the production database: `alembic stamp head` (marks as current, runs no DDL)
7. Rebuild Docker images and deploy
8. Verify: health endpoint, DB connectivity, spot-check API endpoints
9. Soak period (few hours of log monitoring)

### Wave 2: Network Stack (discord.py + aiohttp + websockets)

**What:** Upgrade discord.py, aiohttp, and websockets in their respective containers.

**Why second:** The network layer (HTTP, WebSocket, Discord gateway) is more observable -- failures manifest as connection errors in logs rather than subtle data corruption.

**Sequence:**
1. Update `discord.py`, `aiohttp`, and `websockets` versions in requirements.txt files
2. Verify `base_url` usage in `bot/api_client.py` is compatible with aiohttp 3.11
3. Rebuild Docker images and deploy
4. Verify: bot connects to gateway, slash commands sync, webhook server responds, WebSocket connections work
5. Soak period (few hours of log monitoring)

### Alembic Bootstrap Pattern

**Project structure to create:**
```
backend/
  alembic.ini           # Alembic configuration
  alembic/
    env.py              # Migration environment (async-configured)
    script.py.mako      # Migration template
    versions/           # Migration files
      001_baseline.py   # Initial schema capture (stamp-only)
```

**Key configuration in `alembic.ini`:**
- `sqlalchemy.url` should be empty (we load from app config in env.py)
- `script_location = alembic`

**Key configuration in `env.py`:**
- Import `Base` from `app.database` and all models from `app.models` to populate `target_metadata`
- Use `run_async_migrations()` pattern with `create_async_engine`
- Load database URL from `app.config.get_settings().database_url`

### Verification Scripts Pattern

**Location:** `scripts/verify_deploy.py` (in project root, shared between containers)

**Checks to implement:**
1. Backend health endpoint returns 200
2. Database connectivity (direct asyncpg connection test)
3. Bot webhook server reachable (HTTP GET/POST to bot:8080)
4. WebSocket connection establishes to `/ws/orders`
5. Bot gateway connection status (via bot logs)

### Anti-Patterns to Avoid

- **Upgrading all 6 libraries at once:** Deploy in waves to isolate failures
- **Running `alembic upgrade head` on the baseline migration:** The baseline migration contains CREATE TABLE statements. Running it on a populated database will fail. Use `alembic stamp head` instead.
- **Forgetting `sqlalchemy[asyncio]` extra:** Without the `[asyncio]` extra on SQLAlchemy 2.0.46, greenlet will not be installed and async sessions will fail at import time
- **Upgrading aiohttp past 3.11 without testing:** The 3.12 and 3.13 releases have multiple behavioral changes that need separate evaluation

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Migration infrastructure | Custom SQL scripts | Alembic `init` + `stamp` | Alembic handles schema versioning, rollback, autogenerate |
| Schema drift detection | Manual comparison | `alembic revision --autogenerate` after stamp | Alembic compares model metadata to DB state |
| Async Alembic env.py | Synchronous env.py | `run_async` pattern from Alembic docs | The project uses async-only engine; env.py must match |
| Health check scripts | Bash curl loops | Python script with asyncpg + aiohttp | Can test actual async connections, match production patterns |
| Version compatibility matrix | Manual dependency checking | `pip install` in Docker build | Docker build will fail if versions are incompatible |

**Key insight:** Alembic's `stamp` command exists precisely for the "existing database, no prior migration history" case. The baseline migration should capture the current schema exactly, then be stamped without executing.

## Common Pitfalls

### Pitfall 1: greenlet ImportError After SQLAlchemy Upgrade
**What goes wrong:** `ImportError: cannot import name 'greenlet'` when starting the application
**Why it happens:** SQLAlchemy 2.0.46 no longer installs greenlet by default. The `[asyncio]` extra is required.
**How to avoid:** Use `sqlalchemy[asyncio]==2.0.46` in requirements.txt, not `sqlalchemy==2.0.46`
**Warning signs:** Docker build succeeds but container crashes immediately on startup

### Pitfall 2: asyncpg Isolation Level Default Change
**What goes wrong:** Transactions may use a different isolation level than before
**Why it happens:** SQLAlchemy 2.0.42 changed the asyncpg wrapper to send `None` for `isolation_level` instead of hardcoded `read_committed`, allowing the PostgreSQL server default to take effect
**How to avoid:** PostgreSQL 15 defaults to `read_committed`, which matches the old hardcoded value. This is safe for this project because no explicit isolation_level is configured anywhere in the codebase. Verify after deploy with: `SHOW default_transaction_isolation;` (should return `read committed`)
**Warning signs:** None expected, but watch for unexpected serialization errors in logs

### Pitfall 3: aiohttp base_url Auth Origin Matching
**What goes wrong:** Default auth headers not sent with requests
**Why it happens:** aiohttp 3.11 only sends default `auth` when the request URL's origin matches `base_url`
**How to avoid:** The bot's `BackendAPIClient` uses `base_url` for the same origin it makes requests to (both are `http://backend:8000`), and uses headers (not `auth`) for authentication. This is safe because the project uses `headers={"X-Bot-Key": ...}` not `auth=BasicAuth(...)`. Headers are always sent regardless of origin matching.
**Warning signs:** 401 errors from bot-to-backend API calls (would indicate auth was stripped)

### Pitfall 4: Alembic Autogenerate Producing Duplicate CREATE TABLE
**What goes wrong:** Running `alembic upgrade head` after stamping creates tables that already exist
**Why it happens:** The baseline migration contains CREATE TABLE for all models. `stamp` only updates the `alembic_version` table, it does not prevent the migration from being "runnable"
**How to avoid:** Never run `alembic upgrade head` on the baseline migration against the production database. The stamp marks it as already applied. For fresh databases, running `upgrade head` is correct.
**Warning signs:** `psycopg2.errors.DuplicateTable` or similar errors

### Pitfall 5: Forgetting to Update Both requirements.txt Files
**What goes wrong:** Backend and bot run different versions of shared libraries
**Why it happens:** SQLAlchemy, asyncpg, and aiohttp appear in both `backend/requirements.txt` and `bot/requirements.txt`
**How to avoid:** Update both files in the same commit. Compare versions explicitly.
**Warning signs:** Containers start fine individually but exhibit different behavior when querying the same database

### Pitfall 6: discord.py Deprecation of `await pins()`
**What goes wrong:** DeprecationWarning in logs
**Why it happens:** discord.py 2.6 changed `abc.Messageable.pins()` to an async iterator; using `await` still works but is deprecated
**How to avoid:** Search codebase for `.pins()` usage and update if found. (Current codebase does not appear to use this.)
**Warning signs:** DeprecationWarning in bot logs

### Pitfall 7: websockets Version Jump Breaking uvicorn
**What goes wrong:** WebSocket connections fail to establish
**Why it happens:** If websockets version is incompatible with uvicorn's protocol handler
**How to avoid:** Target websockets 14.2 which is well within uvicorn's `>=10.4` requirement. Avoid 15.0+ which introduces automatic proxy detection. uvicorn 0.27.0 (current) tests against websockets 13.1 but supports >=10.4.
**Warning signs:** WebSocket connection errors in frontend, 502 errors on `/ws/orders`

## Code Examples

### Alembic env.py for Async SQLAlchemy (backend/alembic/env.py)
```python
# Source: Alembic official docs + project-specific configuration
import asyncio
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context

# Import the app's Base and all models so metadata is populated
from app.database import Base
from app.config import get_settings
import app.models  # noqa: F401 -- triggers model registration on Base.metadata

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

# Override sqlalchemy.url from app settings
settings = get_settings()
config.set_main_option("sqlalchemy.url", settings.database_url)


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection):
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
```

### Removing future=True from Engine Creation
```python
# Before (backend/app/database.py)
engine = create_async_engine(
    settings.database_url,
    echo=settings.debug,
    future=True,  # <-- remove this line
    pool_size=50,
    ...
)

# After
engine = create_async_engine(
    settings.database_url,
    echo=settings.debug,
    pool_size=50,
    ...
)
```

### Verification Script Pattern (scripts/verify_deploy.py)
```python
"""Post-deploy verification script for production health checks.

Usage: python scripts/verify_deploy.py [--backend-url URL] [--bot-url URL]
"""
import asyncio
import argparse
import sys

import aiohttp
import asyncpg


async def check_backend_health(url: str) -> bool:
    async with aiohttp.ClientSession() as session:
        async with session.get(f"{url}/health") as resp:
            data = await resp.json()
            return resp.status == 200 and data.get("status") == "healthy"


async def check_db_connectivity(dsn: str) -> bool:
    conn = await asyncpg.connect(dsn)
    try:
        result = await conn.fetchval("SELECT 1")
        return result == 1
    finally:
        await conn.close()


async def check_websocket(url: str) -> bool:
    ws_url = url.replace("http://", "ws://").replace("https://", "wss://")
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect(f"{ws_url}/ws/orders") as ws:
            # Connection established successfully
            await ws.close()
            return True


async def check_bot_webhook(url: str) -> bool:
    async with aiohttp.ClientSession() as session:
        # Simple reachability check -- bot webhook server at port 8080
        try:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=5)) as resp:
                return resp.status < 500
        except aiohttp.ClientError:
            return False
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| `sqlalchemy[asyncio]` installs greenlet automatically | Must use `[asyncio]` extra explicitly | SQLAlchemy 2.0.46 (Jan 2026) | Requirements.txt must specify `[asyncio]` |
| `future=True` in `create_async_engine()` | Parameter is no-op, will be deprecated | SQLAlchemy 2.0 (Jan 2023) | Remove the parameter |
| asyncpg hardcoded `read_committed` isolation | asyncpg defers to PostgreSQL server default | SQLAlchemy 2.0.42 (Jul 2025) | No change needed if PG default is `read_committed` |
| `Base.metadata.create_all` for schema management | Alembic migrations | Industry standard | Bootstrap Alembic now |
| discord.py `await channel.pins()` | `async for pin in channel.pins()` | discord.py 2.6.0 | Deprecation warning only |
| `websockets.legacy` implementation | New asyncio implementation (default since 13.0) | websockets 13.0 (2024) | Transparent to uvicorn users |

**Deprecated/outdated:**
- `future=True` on `create_async_engine`: no-op in SQLAlchemy 2.0+, remove it
- `websockets.legacy`: deprecated in 14.0, removal by 2030 -- not relevant since project does not import websockets directly
- `aiohttp` `content_transfer_encoding` in `FormData.add_field()`: deprecated, not used by project

## Open Questions

1. **Schema drift between models and production database**
   - What we know: STATE.md flags "Production database schema baseline must be verified against model definitions during Phase 1 (potential drift)". The project uses `Base.metadata.create_all` which creates tables but does not track changes.
   - What's unclear: Whether the production database has had manual SQL migrations (there is a `backend/migrations/001_add_advertiser_system.sql` file) that diverge from the model definitions.
   - Recommendation: When generating the Alembic baseline with `--autogenerate`, carefully review the generated migration. If it shows DROP/CREATE/ALTER operations beyond just CREATE TABLE, that indicates drift. The `001_add_advertiser_system.sql` migration suggests manual schema changes have been applied. The autogenerate output will reveal the full picture.

2. **aiohttp 3.11 `base_url` path behavior with relative URLs**
   - What we know: Phase 2 decision [02-04-D2] established "relative URL paths with aiohttp base_url". aiohttp 3.11 supports paths in `base_url` but with RFC 3986 joining semantics where leading `/` overrides the base path.
   - What's unclear: Whether the bot API calls use leading `/` in their request paths (e.g., `/bot/orders` vs `bot/orders`).
   - Recommendation: Inspect all `self._session.get("/bot/...")` calls. If paths start with `/`, they resolve against the origin only (ignoring any base_url path), which is the current behavior with `base_url="http://backend:8000"` (no path component). This should be safe.

3. **uvicorn version compatibility with websockets 14.2**
   - What we know: Current uvicorn is 0.27.0, websockets requirement is `>=10.4`. websockets 14.2 is within range.
   - What's unclear: Whether uvicorn 0.27.0 has been tested against websockets 14.x specifically. The dev pin is `==13.1`.
   - Recommendation: If WebSocket issues arise after deploy, consider also bumping uvicorn to a recent version (0.34+). This is not in scope for Phase 3 but worth noting.

## Sources

### Primary (HIGH confidence)
- [SQLAlchemy 2.0 Changelog](https://www.sqlalchemy.org/changelog/CHANGES_2_0_44) -- versions 2.0.25 through 2.0.46
- [SQLAlchemy PyPI](https://pypi.org/project/SQLAlchemy/) -- confirmed 2.0.46 as latest stable
- [asyncpg GitHub Releases](https://github.com/MagicStack/asyncpg/releases) -- versions 0.29.0 through 0.31.0
- [discord.py Changelog](https://discordpy.readthedocs.io/en/latest/whats_new.html) -- versions 2.3.2 through 2.6.4
- [discord.py requirements.txt (v2.6.4)](https://raw.githubusercontent.com/Rapptz/discord.py/v2.6.4/requirements.txt) -- confirmed `aiohttp>=3.7.4,<4`
- [aiohttp Changelog](https://docs.aiohttp.org/en/stable/changes.html) -- versions 3.9.1 through 3.13.3
- [aiohttp PyPI](https://pypi.org/project/aiohttp/) -- confirmed 3.13.3 as latest
- [websockets Changelog](https://websockets.readthedocs.io/en/stable/project/changelog.html) -- versions 12.0 through 16.0
- [websockets PyPI](https://pypi.org/project/websockets/) -- confirmed 16.0 as latest
- [Alembic Changelog](https://alembic.sqlalchemy.org/en/latest/changelog.html) -- versions 1.13.1 through 1.18.3
- [Alembic Tutorial](https://alembic.sqlalchemy.org/en/latest/tutorial.html) -- stamp workflow
- [uvicorn pyproject.toml](https://github.com/encode/uvicorn/blob/master/pyproject.toml) -- websockets `>=10.4` requirement

### Secondary (MEDIUM confidence)
- Codebase inspection: All grep/glob results from project files confirm usage patterns
- SQLAlchemy greenlet blog posts -- confirmed `[asyncio]` extra requirement
- Alembic cookbook and community guides -- stamp-current pattern

### Tertiary (LOW confidence)
- aiohttp 3.11 vs 3.12 behavioral differences -- synthesized from multiple changelog entries, not from a single migration guide

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH -- all versions confirmed from PyPI, changelogs read in full
- Architecture: HIGH -- upgrade patterns well-established, codebase inspected
- Pitfalls: HIGH -- each pitfall verified against actual codebase usage patterns
- Alembic bootstrap: HIGH -- official docs + well-documented community pattern
- aiohttp version selection: MEDIUM -- 3.11.11 is conservative; 3.13.3 would also work but introduces more changes

**Research date:** 2026-02-04
**Valid until:** 2026-03-04 (30 days -- stable libraries with predictable release cadence)
