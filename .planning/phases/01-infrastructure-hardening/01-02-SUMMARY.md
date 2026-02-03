# Phase 01 Plan 02: Health Check, Graceful Shutdown, and Access Log Filter Summary

Production health endpoint with DB+bot probes, logged graceful shutdown with WebSocket/SLA/DB teardown, startup status logging, and uvicorn access log filtering for successful health checks.

## Metadata

- **Phase:** 01-infrastructure-hardening
- **Plan:** 02
- **Started:** 2026-02-03T21:05:42Z
- **Completed:** 2026-02-03T21:07:58Z
- **Duration:** ~2 minutes
- **Tasks:** 2/2

## What Was Done

### Task 1: Add bot_webhook_url to Settings and close_all to ConnectionManager

**Commit:** `e809ff9`

- Added `bot_webhook_url: str = "http://bot:8080"` to `Settings` class, fixing a latent `AttributeError` where `main.py` line 291 referenced `settings.bot_webhook_url` but the field did not exist (silently ignored due to `extra = "ignore"`)
- Added VAPID fields (`vapid_private_key`, `vapid_public_key`, `vapid_claims_email`) referenced in `docker-compose.yml` but missing from Settings
- Added `ConnectionManager.close_all()` method that iterates all active + broadcast connections, closes each with code 1001 (Going Away), and returns total count

**Files modified:**
- `backend/app/config.py` -- 3 new fields (bot_webhook_url, VAPID trio)
- `backend/app/websocket.py` -- `close_all()` method added

### Task 2: Implement health endpoint, lifespan logging, and access log filter

**Commit:** `ac352e3`

- Replaced stub `/health` (always 200) with production endpoint:
  - Simple mode (default): Probes DB with `SELECT 1` (5s timeout), returns `{"status": "healthy"}` (200) or `{"status": "unhealthy"}` (503)
  - Detail mode (`?detail=true`): Requires admin JWT via Authorization header. Probes DB + bot (`httpx` GET to `settings.bot_webhook_url` with 3s timeout). Returns `{"status", "db", "bot", "uptime"}` with status healthy/degraded/unhealthy
  - Detail mode without auth returns 401
- Added `HealthCheckFilter` (logging.Filter subclass) that suppresses 200-status `/health` requests from `uvicorn.access` logger. Non-200 health checks still appear.
- Added startup logging in `lifespan()`: "DB connected", "SLA monitor started", "Listening on port 8000"
- Added graceful shutdown sequence in `lifespan()`: close WebSockets (logs count), cancel SLA task, dispose DB engine, log each step
- Added module-level `_start_time = time.monotonic()` for uptime calculation
- Added module-level `logger = logging.getLogger("app")` for structured logging
- Added imports: `Query`, `JSONResponse`, `httpx`, `sqlalchemy.text`

**Files modified:**
- `backend/app/main.py` -- health endpoint, lifespan, log filter, helper functions

## Key Files

### Created
None (all modifications to existing files).

### Modified
| File | Change |
|------|--------|
| `backend/app/config.py` | Added `bot_webhook_url` and VAPID fields to Settings |
| `backend/app/websocket.py` | Added `close_all()` method to ConnectionManager |
| `backend/app/main.py` | Health endpoint, lifespan logging, shutdown sequence, access log filter |

## Decisions Made

| ID | Decision | Rationale |
|----|----------|-----------|
| 01-02-D1 | Health detail auth via manual JWT extraction, not `Depends(get_admin_user)` | FastAPI conditional dependency injection is not supported; using Depends would require auth for ALL /health requests including simple probe |
| 01-02-D2 | Return 401 (not 403) for non-admin role on detail mode | Consistent with "you need to authenticate properly" rather than "you're authenticated but forbidden" -- simpler for monitoring tools |
| 01-02-D3 | Bot "reachable" if any HTTP response received (even 404) | Bot process liveness is the signal, not endpoint correctness |

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing Critical] Added VAPID fields to Settings**
- **Found during:** Task 1
- **Issue:** `docker-compose.yml` defines `VAPID_PRIVATE_KEY`, `VAPID_PUBLIC_KEY`, `VAPID_CLAIMS_EMAIL` environment variables but Settings class had no matching fields. With `extra = "ignore"`, these were silently dropped.
- **Fix:** Added three VAPID fields with safe defaults (empty strings / admin email)
- **Files modified:** `backend/app/config.py`
- **Commit:** `e809ff9`

## Verification Results

| Criterion | Status |
|-----------|--------|
| GET /health returns 200 with `{"status": "healthy"}` when DB reachable | Implemented (SELECT 1 probe) |
| GET /health returns 503 with `{"status": "unhealthy"}` when DB unreachable | Implemented (timeout/exception paths) |
| GET /health?detail=true with admin JWT returns db, bot, uptime | Implemented (manual JWT validation + both probes) |
| GET /health?detail=true without auth returns 401 | Implemented (Bearer check + role check) |
| Startup logs: DB connected, SLA monitor started, listening on port | Implemented in lifespan() |
| Shutdown logs: WebSocket close count, SLA monitor stop, DB close, complete | Implemented in lifespan() |
| Successful health check 200s suppressed from access logs | Implemented via HealthCheckFilter |
| bot_webhook_url field exists in Settings | Added with default "http://bot:8080" |
| ConnectionManager.close_all() returns count | Implemented with code 1001 |

## Commits

| Hash | Message |
|------|---------|
| `e809ff9` | feat(01-02): add bot_webhook_url to Settings and close_all to ConnectionManager |
| `ac352e3` | feat(01-02): implement health endpoint, lifespan logging, and access log filter |
