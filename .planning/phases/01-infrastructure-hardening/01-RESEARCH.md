# Phase 1: Infrastructure Hardening - Research

**Researched:** 2026-02-03
**Domain:** Docker production configuration, FastAPI health/shutdown, file upload security
**Confidence:** HIGH

## Summary

This research covers three sub-domains for Phase 1: (1) Docker production hardening (removing `--reload`, dropping the deprecated `version` key, upgrading to Python 3.12-slim), (2) health check and graceful shutdown implementation in FastAPI with uvicorn, and (3) MIME validation using magic bytes for file uploads. The codebase was analyzed to catalog all upload endpoints, the existing lifespan handler, the SLA monitoring background task, WebSocket connection manager, and the current health check stub.

The existing codebase has a FastAPI backend using uvicorn with `--reload` in the docker-compose command override, Python 3.11-slim base images, and a deprecated `version: '3.8'` key in docker-compose.yml. The health endpoint is a stub returning `{"status": "healthy"}` with no actual checks. The lifespan handler starts the SLA monitor but has minimal shutdown logic. There are four upload endpoints across three routers with inconsistent validation -- some check `content_type` header only, some check file extensions, one does both but none perform magic byte validation.

**Primary recommendation:** Use `filetype` library (pure Python, zero dependencies) for magic byte validation. Use uvicorn's `--timeout-graceful-shutdown 10` flag for drain timeout. Implement health check as a direct `SELECT 1` query with `asyncio.wait_for` timeout. Do NOT use external health check libraries -- the requirements are simple enough for a manual implementation.

## Standard Stack

The established libraries/tools for this domain:

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| `filetype` | 1.2.0 | Magic byte file type detection | Zero dependencies, pure Python, only needs first 261 bytes, supports JPEG/PNG/GIF/WebP |
| `uvicorn[standard]` | 0.27.0 (existing) | ASGI server with graceful shutdown support | Already in use; `--timeout-graceful-shutdown` flag available |
| `python:3.12-slim` | 3.12-slim-bookworm | Docker base image | Current stable Python with security patches, slim variant for smaller image |

### Supporting
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| `asyncio` | stdlib | Timeout on health check DB query | `asyncio.wait_for()` for bounded health checks |
| `logging` | stdlib | Access log filtering | Custom `logging.Filter` to suppress health check logs |
| `signal` | stdlib | SIGTERM handling | Already handled by uvicorn; no custom handler needed |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| `filetype` | `python-magic` | Requires system `libmagic` library -- adds Dockerfile complexity and alpine incompatibility |
| `filetype` | `puremagic` | Viable alternative but `filetype` has simpler API and wider adoption for image-specific checks |
| manual health check | `fastapi-health` | Adds dependency for a 20-line function; not justified |
| manual health check | `fastapi-healthcheck-sqlalchemy` | Unmaintained (no releases in 12+ months), overkill for `SELECT 1` |

**Installation:**
```bash
pip install filetype==1.2.0
```

Add `filetype==1.2.0` to `backend/requirements.txt`. No other new dependencies required.

## Architecture Patterns

### Recommended Project Structure (Changes Only)
```
backend/
  app/
    main.py              # Modified: health endpoint, lifespan, log filter
    upload_validation.py  # NEW: centralized upload validation utility
    config.py            # Modified: add bot_webhook_url field
docker-compose.yml       # Modified: remove version key, remove --reload
backend/Dockerfile       # Modified: python:3.12-slim, production CMD
bot/Dockerfile           # Modified: python:3.12-slim
```

### Pattern 1: Centralized Upload Validation
**What:** A single validation function used by all upload endpoints, replacing the 4 different ad-hoc implementations.
**When to use:** Every file upload endpoint calls this before saving.
**Example:**
```python
# backend/app/upload_validation.py
import filetype

ALLOWED_IMAGE_TYPES = {
    "image/jpeg": ["jpg", "jpeg"],
    "image/png": ["png"],
    "image/gif": ["gif"],
    "image/webp": ["webp"],
}

MAX_UPLOAD_SIZE = 5 * 1024 * 1024  # 5 MB

GENERIC_REJECTION = "Upload failed. Please try a different file."


async def validate_image_upload(content: bytes, filename: str | None) -> str:
    """
    Validate uploaded file content using magic bytes.
    Returns the safe file extension to use.
    Raises ValueError with generic message on rejection.
    """
    if len(content) > MAX_UPLOAD_SIZE:
        raise ValueError(GENERIC_REJECTION)

    kind = filetype.guess(content)
    if kind is None or kind.mime not in ALLOWED_IMAGE_TYPES:
        raise ValueError(GENERIC_REJECTION)

    # Return the canonical extension for this MIME type
    return ALLOWED_IMAGE_TYPES[kind.mime][0]
```

### Pattern 2: Health Check with Database Probe
**What:** Async health endpoint that runs `SELECT 1` with a timeout against the database.
**When to use:** The `/health` endpoint.
**Example:**
```python
import asyncio
from sqlalchemy import text
from app.database import async_session

async def check_db() -> bool:
    try:
        async with async_session() as session:
            await asyncio.wait_for(
                session.execute(text("SELECT 1")),
                timeout=5.0
            )
            return True
    except Exception:
        return False
```

### Pattern 3: Lifespan with Logged Startup/Shutdown Steps
**What:** Structured startup and shutdown in the FastAPI lifespan context manager.
**When to use:** The `lifespan()` function in `main.py`.
**Example:**
```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    logger = logging.getLogger("app")

    # Startup
    await init_db()
    logger.info("DB connected")

    sla_task = asyncio.create_task(sla_monitoring_task())
    logger.info("SLA monitor started")

    logger.info("Listening on port 8000")

    yield

    # Shutdown
    logger.info("Shutdown initiated")

    # 1. Close WebSocket connections
    ws_count = await manager.close_all()
    logger.info("Closed %d WebSocket connections", ws_count)

    # 2. Cancel SLA monitor
    sla_task.cancel()
    try:
        await sla_task
    except asyncio.CancelledError:
        pass
    logger.info("SLA monitor stopped")

    # 3. Dispose DB engine
    await engine.dispose()
    logger.info("DB connections closed")

    logger.info("Shutdown complete")
```

### Pattern 4: Uvicorn Access Log Filter
**What:** A `logging.Filter` subclass that suppresses successful health check requests from access logs.
**When to use:** Applied to the `uvicorn.access` logger at startup.
**Example:**
```python
class HealthCheckFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        # record.args for uvicorn access: (addr, method, path, http_ver, status)
        if record.args and len(record.args) >= 5:
            path = record.args[2]
            status = record.args[4]
            if "/health" in str(path) and str(status) == "200":
                return False  # Suppress successful health checks
        return True  # Log everything else including failed health checks

# Apply at startup:
logging.getLogger("uvicorn.access").addFilter(HealthCheckFilter())
```

### Anti-Patterns to Avoid
- **Checking `file.content_type` only:** The client sets this header; it can be forged. Always validate using magic bytes from the actual file content.
- **Revealing validation details in error messages:** Current code returns specific messages like "Invalid file type. Allowed: image/jpeg, image/png..." -- this reveals the validation rules. Use a single generic message.
- **Custom SIGTERM signal handlers in FastAPI:** Uvicorn already handles SIGTERM. Adding custom `signal.signal(signal.SIGTERM, ...)` handlers in the FastAPI app will conflict. Use the lifespan context manager instead.
- **Using shell form CMD in Dockerfile:** `CMD uvicorn ...` (shell form) runs uvicorn under `/bin/sh`, so SIGTERM goes to `sh`, not uvicorn. Always use exec form: `CMD ["uvicorn", ...]`.
- **Keeping `--reload` in production:** Causes file-watcher restarts and prevents graceful shutdown. The Dockerfile CMD correctly omits it, but docker-compose.yml overrides it with `command: uvicorn ... --reload`.

## Don't Hand-Roll

Problems that look simple but have existing solutions:

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| MIME type detection | Parse magic bytes manually | `filetype.guess(bytes)` | 261+ file signatures, handles edge cases like truncated headers |
| Graceful shutdown timeout | Custom signal handler with timer | `uvicorn --timeout-graceful-shutdown 10` | Built into uvicorn, handles edge cases around connection draining |
| File extension from MIME | Mapping dictionary | `filetype` kind.extension | Canonical mapping already maintained |

**Key insight:** The file validation problem is deceptively simple. Checking content_type headers or file extensions is trivially bypassable. Magic byte validation needs a maintained signature database -- the `filetype` library provides this at zero dependency cost.

## Common Pitfalls

### Pitfall 1: Docker CMD Override in docker-compose.yml
**What goes wrong:** The `Dockerfile` has the correct production CMD (`CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]`) but `docker-compose.yml` overrides it with `command: uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload`. The override takes precedence.
**Why it happens:** The override was added for development convenience and never removed for production.
**How to avoid:** Remove the `command:` line from docker-compose.yml and update the Dockerfile CMD to include `--timeout-graceful-shutdown 10`.
**Warning signs:** Backend container restarts when any file changes; `docker logs` shows "WatchFiles detected changes" messages.

### Pitfall 2: config.py Missing bot_webhook_url
**What goes wrong:** `main.py` line 291 references `settings.bot_webhook_url` but `config.py` does not define this field. Since `extra = "ignore"`, pydantic-settings ignores the `BOT_WEBHOOK_URL` env var. Accessing `settings.bot_webhook_url` raises `AttributeError`.
**Why it happens:** The field was never added to the Settings class; the env var exists in docker-compose.yml but is silently ignored.
**How to avoid:** Add `bot_webhook_url: str = "http://bot:8080"` to the Settings class in `config.py`.
**Warning signs:** SLA alerts silently fail (caught by bare except in the SLA task).

### Pitfall 3: Volume Mount Overwriting Dockerfile COPY
**What goes wrong:** docker-compose.yml mounts `./backend:/app` which overwrites everything the Dockerfile copied. This means `requirements.txt` and installed packages are from the host, not the Docker build.
**Why it happens:** This is a development pattern for live-reloading. In production, the volume mount should be removed so the container runs from its built image.
**How to avoid:** For Phase 1, note this as a known limitation. The `--reload` removal is the priority; removing the volume mount is a future consideration (it affects the workflow for deploying changes).
**Warning signs:** Changes to Dockerfile don't take effect; `pip install` in the container doesn't persist.

### Pitfall 4: Inconsistent Upload Validation Across Endpoints
**What goes wrong:** Four upload endpoints have four different validation approaches:
1. `services.py`: Checks content_type against allowlist + extension match + file size (5MB) -- most thorough
2. `customer_experience.py`: Checks `content_type.startswith("image/")` + file size (5MB) -- allows any image/* type
3. `operations.py`: Checks extension only + file size (10MB) -- no MIME check at all, allows PDFs and videos
4. `audit.py`: CSV only (separate concern, no image validation needed)
**Why it happens:** Endpoints were developed independently without a shared validation utility.
**How to avoid:** Create `upload_validation.py` with a centralized function. All image upload endpoints call it.
**Warning signs:** A `.exe` file renamed to `.jpg` passes validation in endpoints 2 and 3.

### Pitfall 5: WebSocket Connections Blocking Shutdown
**What goes wrong:** Active WebSocket connections in `while True` loops prevent the lifespan context from completing after `yield`. Uvicorn waits indefinitely for these connections.
**Why it happens:** WebSocket handlers block on `await websocket.receive_text()` which never returns unless the client disconnects or the connection is forcibly closed.
**How to avoid:** The `--timeout-graceful-shutdown 10` flag forces uvicorn to terminate connections after the timeout. Additionally, the lifespan shutdown can proactively close WebSocket connections using `websocket.close()`.
**Warning signs:** `docker stop` takes the full Docker stop timeout (default 10s) instead of completing promptly.

### Pitfall 6: Health Check Checking Discord Bot from Backend Container
**What goes wrong:** The context says health check should verify "Discord bot gateway connection status." But the backend container does not run the Discord bot -- the bot is a separate container.
**Why it happens:** Confusing the backend's responsibility with the overall system's health.
**How to avoid:** The backend health check verifies what the backend can actually check: (1) database connectivity (direct), (2) bot reachability via HTTP to `http://bot:8080` (network check). The health check does NOT verify the Discord gateway connection -- that's the bot's responsibility.
**Warning signs:** Health check makes blocking HTTP calls that slow it down or cause cascading failures.

## Discretion Recommendations

### Degraded State Handling (Claude's Discretion)
**Recommendation:** Discord bot unreachable should return **200 with `"status": "degraded"`**, not 503.

**Rationale:** With docker-compose only (no external orchestrator), a 503 would cause Docker's health check to mark the backend as unhealthy and potentially restart it -- which solves nothing since the bot is the problem, not the backend. The backend can still serve HTTP requests, process orders, and respond to API calls without the bot. Returning 200-degraded communicates the issue without triggering unnecessary restarts.

For the simple health check (no `?detail=true`), still return 200 as long as the database is up. Only return 503 when the database is unreachable (the backend genuinely cannot function). Include a top-level `"status"` field: `"healthy"`, `"degraded"`, or `"unhealthy"`.

### WebSocket Close Strategy (Claude's Discretion)
**Recommendation:** Send close frame with code 1001 (Going Away), then immediately drop after a brief wait (1 second max).

**Rationale:** The WebSocket handler in `main.py` sits in a `while True: await websocket.receive_text()` loop. When shutdown is initiated:
1. The `ConnectionManager` should iterate all connections and call `websocket.close(code=1001)` which sends a close frame
2. Well-behaved clients will respond with a close frame and the connection closes cleanly
3. After 1 second, any remaining connections are dropped by uvicorn's graceful shutdown timeout

This gives clients a chance to reconnect to the server after restart without an abrupt disconnection error.

### SLA Monitor Shutdown (Claude's Discretion)
**Recommendation:** Cancel immediately with `task.cancel()`, do not wait for the current cycle.

**Rationale:** The SLA monitor runs every 5 minutes (`asyncio.sleep(300)`). Waiting for a full cycle could mean waiting up to 5 minutes for shutdown. The task is:
- Mostly sleeping (99.7% of the time in `asyncio.sleep(300)`)
- Each check iteration takes seconds at most
- `asyncio.CancelledError` during `asyncio.sleep()` is clean -- no partial writes, no data corruption
- If cancelled during a DB query, the session is cleaned up by the async context manager

The existing code already does `sla_task.cancel()` which is correct. The enhancement is just logging the cancellation step.

### MIME Validation Strategy (Claude's Discretion)
**Recommendation:** Magic bytes only (via `filetype.guess()`), ignore declared MIME type and file extension.

**Rationale:**
1. **Client-declared MIME type (`Content-Type`):** Set by the browser/client. Trivially forged. Not trustworthy for security.
2. **File extension:** Part of the filename string. Trivially forged. Not trustworthy.
3. **Magic bytes:** Embedded in the file binary. Much harder to forge and represents the actual file format.

The validation flow:
1. Read file content (up to 5MB limit)
2. Pass content to `filetype.guess()` which reads the first 261 bytes
3. If the detected MIME is not in the allowed set (`image/jpeg`, `image/png`, `image/gif`, `image/webp`), reject
4. Use the detected type's canonical extension for the saved filename (ignore the original filename entirely)

This approach:
- Rejects a `.jpg` file that is actually a `.exe` (magic bytes don't match)
- Rejects a file with `Content-Type: image/jpeg` that is actually a PDF
- Accepts a `.png` file even if the client sends `Content-Type: application/octet-stream` (magic bytes still match)
- Does NOT break legitimate uploads from browsers that set correct MIME types

## Code Examples

### Docker Compose Production Config (version key removal, reload removal)
```yaml
# docker-compose.yml - remove version key entirely, remove command override
services:
  backend:
    build:
      context: ./backend
      dockerfile: Dockerfile
    container_name: wow_pos_backend
    # command: line REMOVED -- uses Dockerfile CMD
    # ... rest unchanged
```

### Backend Dockerfile (Python 3.12 upgrade)
```dockerfile
FROM python:3.12-slim

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# Expose port
EXPOSE 8000

# Run the application (exec form for proper SIGTERM handling)
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "10"]
```

### Health Check Endpoint (full implementation pattern)
```python
from fastapi import FastAPI, Depends, Query
from sqlalchemy import text
import asyncio
import time
import logging
import httpx

logger = logging.getLogger("app")
_start_time = time.monotonic()

async def _check_db() -> tuple[bool, str]:
    try:
        async with async_session() as session:
            await asyncio.wait_for(
                session.execute(text("SELECT 1")),
                timeout=5.0
            )
        return True, "connected"
    except asyncio.TimeoutError:
        return False, "timeout"
    except Exception as e:
        return False, str(e)

async def _check_bot() -> tuple[bool, str]:
    try:
        async with httpx.AsyncClient() as client:
            # Simple TCP check -- bot webhook server on port 8080
            resp = await client.get(
                "http://bot:8080/",
                timeout=3.0
            )
            # Any response means bot is reachable
            return True, "reachable"
    except Exception:
        return False, "unreachable"

@app.get("/health")
async def health_check(detail: bool = Query(False)):
    db_ok, db_status = await _check_db()

    if not db_ok:
        status = "unhealthy"
        code = 503
    else:
        status = "healthy"
        code = 200

    if not detail:
        return JSONResponse(
            content={"status": status},
            status_code=code
        )

    # Detailed response (requires auth -- handled by dependency)
    bot_ok, bot_status = await _check_bot()
    if db_ok and not bot_ok:
        status = "degraded"

    return JSONResponse(
        content={
            "status": status,
            "db": db_status,
            "bot": bot_status,
            "uptime": int(time.monotonic() - _start_time),
        },
        status_code=code
    )
```

### Upload Validation with filetype
```python
import filetype

ALLOWED_IMAGE_TYPES = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/gif": "gif",
    "image/webp": "webp",
}
MAX_UPLOAD_SIZE = 5 * 1024 * 1024  # 5 MB
GENERIC_ERROR = "Upload failed. Please try a different file."

async def validate_image_upload(content: bytes) -> str:
    """Validate image via magic bytes. Returns canonical extension."""
    if len(content) > MAX_UPLOAD_SIZE:
        raise ValueError(GENERIC_ERROR)

    kind = filetype.guess(content)
    if kind is None or kind.mime not in ALLOWED_IMAGE_TYPES:
        raise ValueError(GENERIC_ERROR)

    return ALLOWED_IMAGE_TYPES[kind.mime]
```

### WebSocket Manager close_all Method
```python
class ConnectionManager:
    # ... existing methods ...

    async def close_all(self) -> int:
        """Close all WebSocket connections. Returns count closed."""
        count = 0
        for user_id, connections in list(self.active_connections.items()):
            for ws in list(connections):
                try:
                    await ws.close(code=1001)  # Going Away
                    count += 1
                except Exception:
                    count += 1  # Count even if close fails
            connections.clear()
        self.active_connections.clear()

        for ws in list(self.broadcast_connections):
            try:
                await ws.close(code=1001)
                count += 1
            except Exception:
                count += 1
        self.broadcast_connections.clear()

        return count
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| `version: '3.8'` in docker-compose | No version key | Docker Compose V2 (2023) | Warning message in `docker compose config` output |
| `python:3.11-slim` | `python:3.12-slim` | Python 3.12 GA Oct 2023 | f-string improvements, `itertools.batched`, better error messages, ~5% performance |
| `imghdr` stdlib module | `filetype` or `puremagic` | Python 3.13 removes imghdr | `imghdr` deprecated in 3.11, removed in 3.13 |
| `file.content_type` for MIME check | Magic byte validation | Always the better approach | Client headers are not trustworthy |
| `uvicorn --reload` | No reload in production | Always | File watchers cause spurious restarts and prevent graceful shutdown |

**Deprecated/outdated:**
- Docker Compose `version` key: Ignored since Compose V2, produces warning. Remove entirely.
- `imghdr` standard library module: Deprecated in Python 3.11, removed in 3.13. Do not use.

## Codebase-Specific Findings

### Upload Endpoints Inventory (All Require Validation Update)

| Router | Endpoint | Current Validation | Allowed Types |
|--------|----------|-------------------|---------------|
| `services.py` | `POST /{service_id}/image` | content_type allowlist + extension match + 5MB | JPEG, PNG, WebP, GIF |
| `customer_experience.py` | `POST /orders/{id}/screenshots` | `content_type.startswith("image/")` + 5MB | Any image/* |
| `operations.py` | `POST /disputes/{id}/evidence` | Extension check only + 10MB | JPG, PNG, GIF, PDF, MP4, WebM |
| `services.py` | `POST /import/json` | `.csv`/`.json` extension only | CSV, JSON |
| `audit.py` | `POST /bulk-import/orders` | `.csv` extension only | CSV |

**Note:** The dispute evidence endpoint (`operations.py`) allows PDFs and videos which are NOT in the Phase 1 image-only scope. This endpoint should either (a) continue with extension-only validation for non-image types, or (b) have its own validation path. The planner should account for this.

### Existing Config Gap
The `Settings` class in `config.py` is missing `bot_webhook_url`. The `BOT_WEBHOOK_URL` environment variable is set in docker-compose.yml but ignored by pydantic-settings due to `extra = "ignore"`. This needs to be fixed as part of the health check work since the health check needs to know the bot's URL.

### SLA Task Uses settings.bot_webhook_url (Line 291)
This references a non-existent attribute on Settings. It falls back to the `or "http://bot:8080"` default only because the AttributeError is caught by the broad exception handler in the SLA task. This is a latent bug that should be fixed by adding the field to config.py.

### Docker Volume Mounts
The `./backend:/app` volume mount in docker-compose.yml overrides the container's `/app` directory. This means:
- In dev: Code changes reflect immediately (used with `--reload`)
- In production: The Dockerfile's `COPY . .` is effectively bypassed

For Phase 1, the volume mount should remain (removing it changes the deployment workflow). The priority is removing `--reload` from the command. The volume mount issue is acknowledged but deferred.

## Open Questions

1. **Bot health probe endpoint**
   - What we know: The bot runs an aiohttp web server on port 8080 for webhooks. The backend can attempt an HTTP request to check reachability.
   - What's unclear: The bot does not currently have a dedicated health endpoint. A simple GET to the root may return 404 or an error.
   - Recommendation: For Phase 1, the bot check can be a simple TCP connectivity test (any HTTP response means the bot process is alive). A dedicated `/health` on the bot is a nice-to-have but outside Phase 1 scope.

2. **Detailed health endpoint authentication**
   - What we know: The decision says detailed health requires authentication (internal/admin access only).
   - What's unclear: Whether to use the existing JWT auth (`get_admin_user` dependency) or a simpler mechanism (e.g., the `BOT_API_KEY` header check).
   - Recommendation: Use the existing `get_admin_user` dependency for consistency. This means only authenticated admin users can see component details.

3. **Dispute evidence endpoint (non-image files)**
   - What we know: `operations.py` allows PDFs, MP4, and WebM uploads for dispute evidence. Phase 1 scope says "images only: JPEG, PNG, GIF, WebP."
   - What's unclear: Should the dispute evidence endpoint be restricted to images only, or should it keep its broader allowlist?
   - Recommendation: Keep the dispute evidence endpoint's broader allowlist (it has a legitimate business need for non-image evidence) but add magic byte validation for the types it does allow. The "images only" rule from Phase 1 context applies to the image upload endpoints, not dispute evidence.

## Sources

### Primary (HIGH confidence)
- Codebase analysis: `docker-compose.yml`, `backend/Dockerfile`, `bot/Dockerfile`, `backend/app/main.py`, `backend/app/config.py`, `backend/app/database.py`, `backend/app/websocket.py`, `backend/app/routers/services.py`, `backend/app/routers/customer_experience.py`, `backend/app/routers/operations.py`
- [Uvicorn Settings](https://uvicorn.dev/settings/) - `--timeout-graceful-shutdown` parameter documentation
- [FastAPI Lifespan Events](https://fastapi.tiangolo.com/advanced/events/) - Startup/shutdown patterns
- [filetype on PyPI](https://pypi.org/project/filetype/) - Version 1.2.0, API overview
- [filetype on GitHub](https://github.com/h2non/filetype.py) - Magic byte detection, buffer API

### Secondary (MEDIUM confidence)
- [Docker Compose version key deprecation](https://adamj.eu/tech/2025/05/05/docker-remove-obsolete-compose-version/) - Confirmed version key is obsolete
- [Docker Compose version discussion](https://forums.docker.com/t/docker-compose-yml-version-is-obsolete/141313) - Community confirmation
- [FastAPI graceful shutdown PR](https://github.com/fastapi/fastapi/pull/11960) - Docker exec form CMD requirement for SIGTERM
- [Python 3.12 slim best practices](https://pythonspeed.com/articles/base-image-python-docker-images/) - Image selection guidance
- [Uvicorn graceful shutdown discussion](https://github.com/Kludex/uvicorn/discussions/2257) - Known limitations and workarounds
- [Filtering FastAPI access logs](https://joshdimella.com/blog/filtering-fastapi-logs) - Custom filter pattern for uvicorn.access logger
- [File upload magic bytes security](https://transloadit.com/devtips/secure-api-file-uploads-with-magic-numbers/) - Why magic bytes matter

### Tertiary (LOW confidence)
- [FastAPI WebSocket shutdown issues](https://github.com/fastapi/fastapi/issues/709) - Known limitations with WebSocket cleanup during shutdown (close code 1006 vs 1001)

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH - Direct codebase analysis + verified library documentation
- Architecture: HIGH - Patterns derived from actual codebase structure and official FastAPI/uvicorn docs
- Pitfalls: HIGH - All identified from direct code inspection and verified against known issues
- Discretion recommendations: MEDIUM - Based on sound engineering judgment for the specific deployment context (docker-compose only, no orchestrator)

**Research date:** 2026-02-03
**Valid until:** 2026-03-03 (30 days -- stable domain, no fast-moving dependencies)
