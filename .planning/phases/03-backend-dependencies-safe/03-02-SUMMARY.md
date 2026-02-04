---
phase: 03-backend-dependencies-safe
plan: 02
subsystem: infra
tags: [aiohttp, websockets, discord.py, network, verification]

dependency_graph:
  requires:
    - phase: "03-01"
      provides: "SQLAlchemy 2.0.46, asyncpg 0.31.0, Alembic 1.18.3, base verification script"
  provides:
    - "aiohttp 3.11.11 in backend and bot (lockstep)"
    - "websockets 14.2 in backend (uvicorn transitive)"
    - "discord.py 2.6.4 in bot"
    - "Complete verification script with skip flags and version reporting"
    - "All 6 Phase 3 target dependencies at final versions"
  affects:
    - "Production deployment (all containers need rebuild)"
    - "Phase 4 frontend dependencies (independent, no backend impact)"
    - "Phase 9 multi-booster Discord features (discord.py 2.6.4 API surface)"

tech_stack:
  added: []
  upgraded:
    - "aiohttp: 3.9.1 -> 3.11.11 (backend + bot)"
    - "websockets: 12.0 -> 14.2 (backend)"
    - "discord.py: 2.3.2 -> 2.6.4 (bot)"
  patterns:
    - "Headers dict for bot auth (not BasicAuth) -- immune to aiohttp 3.11 origin-matching"
    - "Leading-slash URL paths with base_url -- RFC 3986 safe with aiohttp 3.11"

key_files:
  created: []
  modified:
    - backend/requirements.txt
    - bot/requirements.txt
    - scripts/verify_deploy.py

decisions:
  - id: "03-02-D1"
    decision: "aiohttp 3.11.11 not 3.13.x"
    rationale: "Limits blast radius to one minor jump; 3.12 changes default timeouts, 3.13 changes SSL shutdown defaults"
  - id: "03-02-D2"
    decision: "websockets 14.2 not 16.0"
    rationale: "Avoids proxy detection behavioral change in 15.0; uvicorn 0.27.0 requires >=10.4, 14.2 compatible"
  - id: "03-02-D3"
    decision: "discord.py 2.6.4 (latest 2.x)"
    rationale: "No breaking API changes; same aiohttp constraint (>=3.7.4,<4); DynamicItem not used in codebase"
  - id: "03-02-D4"
    decision: "Zero code changes for network upgrades"
    rationale: "Existing patterns (headers dict, leading-slash URLs, no .pins(), no DynamicItem) are compatible"

metrics:
  duration: "~1 min"
  completed: "2026-02-04"
  tasks: "2/2"
---

# Phase 03 Plan 02: Network Stack Upgrade Summary

**aiohttp 3.11.11, websockets 14.2, discord.py 2.6.4 with zero code changes and complete deploy verification script**

## Performance

- **Duration:** ~1 min
- **Started:** 2026-02-04T17:18:24Z
- **Completed:** 2026-02-04T17:19:33Z
- **Tasks:** 2
- **Files modified:** 3

## Accomplishments

- Upgraded all 3 network dependencies to researched safe target versions
- Verified zero code changes needed -- existing patterns (headers dict, leading-slash URLs) are aiohttp 3.11 compatible
- Completed verification script with --skip-db, --skip-bot, --timeout, and --versions flags
- All 6 Phase 3 target dependencies now at final versions across both containers

## Task Commits

Each task was committed atomically:

1. **Task 1: Upgrade discord.py, aiohttp, and websockets** - `36c70fb` (feat)
2. **Task 2: Complete verification script and validate full dependency set** - `6035bb6` (feat)

## Files Created/Modified

- `backend/requirements.txt` - aiohttp 3.9.1 -> 3.11.11, websockets 12.0 -> 14.2
- `bot/requirements.txt` - discord.py 2.3.2 -> 2.6.4, aiohttp 3.9.1 -> 3.11.11
- `scripts/verify_deploy.py` - Added skip flags, configurable timeout, version reporting

## Compatibility Verification

All compatibility points verified without code changes:

| Pattern | Why Safe | Verified |
|---------|----------|----------|
| `headers={"X-Bot-Key": ...}` in BackendAPIClient | aiohttp 3.11 origin-matching only affects `auth` param, not `headers` | Yes |
| Leading-slash paths (`/bot/orders`) with `base_url` | RFC 3986 joining: `/` resolves against origin, same as 3.9.1 | Yes |
| No `.pins()` usage | discord.py 2.6 deprecation does not affect codebase | Yes |
| No DynamicItem usage | discord.py 2.6 new feature not adopted yet | Yes |
| websockets transitive only | uvicorn uses it; 14.2 within >=10.4 constraint | Yes |

## Decisions Made

| ID | Decision | Rationale |
|----|----------|-----------|
| 03-02-D1 | aiohttp 3.11.11 not 3.13.x | One minor jump; avoids timeout + SSL default changes |
| 03-02-D2 | websockets 14.2 not 16.0 | Avoids proxy detection change in 15.0; uvicorn compatible |
| 03-02-D3 | discord.py 2.6.4 (latest 2.x) | No breaking changes; same aiohttp constraint |
| 03-02-D4 | Zero code changes for network upgrades | All existing patterns verified compatible |

## Deviations from Plan

None -- plan executed exactly as written.

## Final Dependency Verification

All 6 Phase 3 target dependencies at final versions:

| Package | Backend | Bot | Target |
|---------|---------|-----|--------|
| sqlalchemy[asyncio] | 2.0.46 | 2.0.46 | 2.0.46 |
| asyncpg | 0.31.0 | 0.31.0 | 0.31.0 |
| alembic | 1.18.3 | -- | 1.18.3 |
| aiohttp | 3.11.11 | 3.11.11 | 3.11.11 |
| websockets | 14.2 | -- | 14.2 |
| discord.py | -- | 2.6.4 | 2.6.4 |

Shared dependencies (sqlalchemy, asyncpg, aiohttp) have matching versions in both containers.

## User Setup Required

None -- no external service configuration required. Container rebuild deploys the new versions.

## Next Phase Readiness

- Phase 3 is complete: all 6 backend dependencies upgraded to safe target versions
- Production deployment requires container rebuild and `alembic stamp 001_baseline` (from 03-01)
- Verification script ready for post-deploy validation
- No blockers for Phase 4 (frontend dependencies)

---
*Phase: 03-backend-dependencies-safe*
*Completed: 2026-02-04*
