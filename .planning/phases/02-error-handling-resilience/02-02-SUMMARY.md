---
phase: 02-error-handling-resilience
plan: 02
subsystem: backend-middleware
tags: [rate-limiting, login-tracking, memory-bounds, monotonic-clock]
depends_on:
  requires: []
  provides:
    - BoundedRateLimiter middleware with 50K entry cap and periodic eviction
    - BoundedLoginTracker with 10K entry cap and full-reset semantics
    - Cleanup lifecycle management in app lifespan
  affects:
    - 02-03 (router error handling may interact with rate limiter responses)
tech-stack:
  added: []
  patterns:
    - Singleton middleware instance via class variable for lifecycle management
    - Periodic async cleanup tasks tied to app lifespan start/stop
    - TTL-based eviction with monotonic clock for NTP-safe timing
    - Bounded dict with safety-valve overflow (log warning, drop tracking)
key-files:
  created:
    - backend/app/middleware.py
  modified:
    - backend/app/main.py
decisions:
  - id: 02-02-D1
    description: "Use class-level _instance singleton to expose BoundedRateLimiter created by add_middleware"
    rationale: "Starlette add_middleware creates the instance lazily; singleton pattern gives lifespan access for cleanup lifecycle"
  - id: 02-02-D2
    description: "Force-build middleware stack in lifespan via app.build_middleware_stack()"
    rationale: "Middleware instances are created lazily on first request; cleanup must start during startup before any request"
  - id: 02-02-D3
    description: "Rate limiter returns structured error with both 'error.type' and 'detail' fields"
    rationale: "Backward compatible with existing 'detail' field; adds typed error for clients to key on"
metrics:
  duration: ~8.5 min
  completed: 2026-02-04
---

# Phase 02 Plan 02: Bounded Rate Limiter & Login Tracker Summary

**One-liner:** Bounded rate limiter (50K cap) and login tracker (10K cap) with monotonic clock, TTL eviction, and lifespan-managed cleanup tasks replacing unbounded defaultdict implementations.

## What Was Done

### Task 1: Create middleware.py with BoundedRateLimiter and BoundedLoginTracker
**Commit:** `f875b94` (initial) + `7f1851f` (singleton pattern addition)

Created `backend/app/middleware.py` with two classes:

**BoundedRateLimiter** (BaseHTTPMiddleware subclass):
- Plain `dict[str, list[float]]` replacing `defaultdict(list)` -- prevents unbounded growth
- `max_entries=50_000` hard cap; when reached, eager eviction runs before rejecting
- `_periodic_cleanup()` async task sweeps expired entries every 60 seconds
- `_evict_expired()` collects stale keys then deletes in separate loop (no RuntimeError)
- All timestamps use `time.monotonic()` instead of `time.time()`
- X-Forwarded-For header check for correct client IP behind reverse proxy
- Structured 429 response with both `error.type` and `detail` fields
- Class-level `_instance` singleton set in `__init__` for lifespan access

**BoundedLoginTracker** (standalone class):
- Plain dicts for `attempts` and `lockouts` -- no defaultdict
- `max_entries=10_000` cap on tracked IPs
- Full reset semantics: when lockout expires, both lockout AND attempt history are deleted
- Safety valve: at capacity with no evictable entries, logs warning and drops tracking
- `start_cleanup()` / `stop_cleanup()` for lifespan management

### Task 2: Wire bounded classes into main.py
**Commit:** `7f1851f`

- Removed old `RateLimitMiddleware` class (32 lines, unbounded defaultdict + time.time)
- Removed old `LoginAttemptTracker` class (44 lines, unbounded defaultdict + time.time)
- Removed unused `from collections import defaultdict` import
- Added `from app.middleware import BoundedRateLimiter, BoundedLoginTracker`
- Replaced `login_tracker = LoginAttemptTracker(...)` with `login_tracker = BoundedLoginTracker(..., max_entries=10_000)`
- Replaced `app.add_middleware(RateLimitMiddleware, ...)` with `app.add_middleware(BoundedRateLimiter, ..., max_entries=50_000)`
- Updated lifespan: `app.build_middleware_stack()` to force singleton instantiation, then `start_cleanup()` / `stop_cleanup()` for both rate limiter and login tracker
- Preserved `login_tracker` module-level variable name for `routers/auth.py` compatibility

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Added singleton pattern to BoundedRateLimiter for lifecycle access**
- **Found during:** Task 2
- **Issue:** `app.add_middleware(cls, **kwargs)` creates the instance lazily during middleware stack build, not at import time. The lifespan needs a reference to call `start_cleanup()` / `stop_cleanup()`.
- **Fix:** Added `_instance` class variable set in `__init__` and `get_instance()` class method. Force-build middleware stack in lifespan via `app.build_middleware_stack()`.
- **Files modified:** `backend/app/middleware.py`, `backend/app/main.py`
- **Commit:** `7f1851f`

## Verification Results

| Check | Result |
|-------|--------|
| `from app.middleware import BoundedRateLimiter, BoundedLoginTracker` | PASS |
| Both files compile without syntax errors | PASS |
| Rate limiter enforces max_entries=50K cap | PASS |
| Login tracker enforces max_entries=10K cap | PASS |
| No defaultdict usage in rate limiter or login tracker | PASS |
| No time.time() in rate limiter or login tracker | PASS |
| Login tracker full reset on lockout expiry | PASS |
| get_remaining_attempts correct behavior | PASS |
| Successful login clears all history | PASS |
| login_tracker module-level name preserved | PASS |
| Safety valve logs warning when at capacity | PASS |

## Commit Log

| Hash | Message |
|------|---------|
| `f875b94` | feat(02-02): create bounded rate limiter and login tracker middleware |
| `7f1851f` | feat(02-02): wire bounded rate limiter and login tracker into main.py |

## Next Phase Readiness

- Rate limiter and login tracker are fully bounded and clock-safe
- No blockers for subsequent plans
- AuditLogMiddleware still uses `time.time()` for duration measurement (out of scope for this plan, acceptable for relative timing within a single request)
