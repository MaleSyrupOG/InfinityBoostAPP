---
phase: 02-error-handling-resilience
plan: 04
subsystem: bot-http-client
tags: [aiohttp, connection-pooling, session-management, bot, api-client]
dependency-graph:
  requires: [01-infrastructure-hardening]
  provides: [BackendAPIClient, shared-aiohttp-session, bot-api-client-lifecycle]
  affects: [02-05]
tech-stack:
  added: []
  patterns: [shared-session, thin-wrapper-api-client, connection-pooling, base-url-relative-paths]
key-files:
  created: [bot/api_client.py]
  modified: [bot/main.py, bot/cogs/admin.py, bot/cogs/advertiser.py, bot/cogs/applications.py, bot/cogs/orders.py, bot/cogs/services.py, bot/cogs/tickets.py, bot/cogs/utilities.py]
decisions:
  - id: 02-04-D1
    description: Thin wrapper pattern -- cog-local APIClient classes preserved for method-specific logic but delegate all HTTP to shared session
  - id: 02-04-D2
    description: Relative URL paths with aiohttp base_url instead of f-string absolute URLs (base_url=http://backend:8000)
  - id: 02-04-D3
    description: Per-request headers (e.g., Authorization in orders.py) merge with session default headers rather than replacing them
metrics:
  duration: ~1.5 min (continuation from previous session)
  completed: 2026-02-04
---

# Phase 02 Plan 04: Shared Bot HTTP Client Summary

Single shared aiohttp.ClientSession replacing 44 per-request session creations across 7 cog files and main.py, enabling connection pooling and proper resource cleanup.

## What Was Done

### Task 1: Create BackendAPIClient and wire into bot lifecycle
**Commit:** `fc797a3`

- Created `bot/api_client.py` with `BackendAPIClient` class holding a single `aiohttp.ClientSession`
- Session configured with `base_url=Config.API_URL`, default `X-Bot-Key` header, and 15-second timeout
- `start()` creates session, `close()` tears it down, `session` property validates liveness
- Updated `bot/main.py`:
  - `WoWBoostBot.setup_hook()` creates and starts `BackendAPIClient` before loading cogs
  - `WoWBoostBot.close()` closes API client before calling `super().close()`
  - Replaced httpx usage (latent NameError -- httpx not imported or in requirements.txt) with shared aiohttp session

### Task 2: Refactor all 7 cog files to use shared session
**Commit:** `7597656`

- Converted all 7 cog files' local `APIClient` classes to thin wrappers:
  - Constructor accepts `bot`, stores `self._bot`
  - `_session` property returns `self._bot.api_client.session`
  - All methods use relative URLs (e.g., `/bot/orders` instead of `f"{self.base_url}/bot/orders"`)
  - Removed per-request `headers=self.headers` (shared session has default headers)
  - Removed `async with aiohttp.ClientSession() as session:` wrapper from every method
- Removed `import aiohttp` from all 7 cog files
- Fixed `main.py` webhook handler: `APIClient()` -> `APIClient(bot)` to match new constructor signature

**File-by-file session removal count:**
| File | Sessions Removed |
|------|-----------------|
| cogs/orders.py | 9 (7 APIClient + 2 inline) |
| cogs/tickets.py | 11 (9 APIClient + 2 inline) |
| cogs/applications.py | 9 (5 APIClient + 4 AdvertiserAPIClient) |
| cogs/admin.py | 8 |
| cogs/advertiser.py | 3 |
| cogs/utilities.py | 2 |
| cogs/services.py | 2 |
| **Total** | **44** |

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] httpx latent NameError in main.py**
- **Found during:** Task 1
- **Issue:** `httpx.AsyncClient()` used at ~line 611 without `import httpx` and httpx not in requirements.txt -- would crash at runtime when the advertiser application webhook fires
- **Fix:** Replaced with `bot.api_client.session.patch()` using the shared aiohttp session with relative URL
- **Commit:** `fc797a3`

**2. [Rule 3 - Blocking] Webhook handler APIClient constructor mismatch**
- **Found during:** Task 2
- **Issue:** `handle_new_application` webhook in main.py instantiated `APIClient()` from cogs.applications without the now-required `bot` parameter
- **Fix:** Changed to `APIClient(bot)` since `bot` is available in module scope
- **Commit:** `7597656`

## Decisions Made

| ID | Decision | Rationale |
|----|----------|-----------|
| 02-04-D1 | Keep cog-local APIClient as thin wrappers | Preserves method-specific parsing/error handling while eliminating per-request sessions |
| 02-04-D2 | Relative URL paths with base_url | aiohttp resolves `/bot/orders` against `http://backend:8000` correctly; cleaner than f-string concatenation |
| 02-04-D3 | Per-request headers merge with defaults | aiohttp merges per-request headers with session defaults, so `Authorization` in orders.py works alongside default `X-Bot-Key` |

## Verification Results

- `grep -rn "aiohttp.ClientSession()" bot/` -- **zero matches** (was 44)
- `grep -rn "httpx" bot/main.py` -- **zero matches**
- `grep -rn "import aiohttp" bot/cogs/` -- **zero matches**
- `bot.api_client` referenced in all 7 cog files and main.py
- `api_client.py` creates single session with base_url, X-Bot-Key header, and 15s timeout

## Next Phase Readiness

No blockers. The shared session is ready for any future bot-to-backend communication patterns. All cog files follow a consistent thin-wrapper pattern that can be extended without per-request session overhead.
