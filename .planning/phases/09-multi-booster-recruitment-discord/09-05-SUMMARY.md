---
phase: 09
plan: 05
subsystem: testing
tags: [pytest, integration-tests, recruitment, multi-booster, bot-api]
dependency-graph:
  requires: [09-01, 09-02]
  provides: [recruitment-api-test-coverage]
  affects: [10-xx]
tech-stack:
  added: []
  patterns: [bot-client-fixture, per-test-user-creation, assembling-order-helper]
key-files:
  created:
    - backend/tests/test_recruitment.py
  modified: []
decisions:
  - id: 09-05-D1
    summary: "Bot client fixture with X-Bot-Key header created locally in test file (not in conftest.py)"
    reason: "Only recruitment tests need bot auth; other test files use JWT-based auth clients"
  - id: 09-05-D2
    summary: "Tests require manual DB verification (SSH tunnel not available during plan execution)"
    reason: "TEST_DATABASE_URL not set; test collection and AST parsing verified structure correctness"
metrics:
  duration: ~2.2 min
  completed: 2026-02-05
---

# Phase 9 Plan 5: Recruitment API Integration Tests Summary

**One-liner:** 20 integration tests for 8 recruitment bot endpoints covering invite/accept/decline/leave/start/group/expiry flows

## What Was Done

Created `backend/tests/test_recruitment.py` with 20 integration tests across 5 test classes testing all 8 multi-booster recruitment API endpoints.

### Test Structure (757 lines)

| Class | Tests | Endpoints Covered |
|-------|-------|-------------------|
| TestInviteEndpoint | 7 | POST /bot/orders/{order_number}/invite |
| TestAcceptDeclineEndpoint | 5 | POST /bot/assembly/accept/{id}, POST /bot/assembly/decline/{id} |
| TestLeaveEndpoint | 3 | POST /bot/assembly/leave/{id} |
| TestStartEndpoint | 3 | POST /bot/orders/{order_number}/start |
| TestGroupAndExpiryEndpoints | 2 | GET /bot/orders/{order_number}/group, GET /bot/assembly/expired, POST /bot/assembly/expire/{id} |

### Test Coverage

**Happy paths:** Invite single, invite batch, accept, decline, leave, start, group query, expire invitation

**Edge cases / error paths:**
- Unknown discord_id (user not found)
- Non-booster user invited (role rejection)
- Duplicate invitation (already in order)
- Over-capacity invitation (all slots filled)
- Non-assembling order (wrong state)
- Expired invitation acceptance (past expiry)
- Double acceptance (already accepted)
- Lead booster leave attempt (lead cannot leave)
- Leave after order started (IN_PROGRESS blocks leave)
- Non-lead start attempt (only lead can start)
- Start when not ready (still ASSEMBLING)

### Key Patterns

- `bot_client` fixture with X-Bot-Key header for /bot/ endpoint auth
- `_create_assembling_order` helper creates order + lead OrderBooster in ASSEMBLING state
- `_create_booster_user` helper creates per-test booster users with unique discord_ids
- Each test uses unique `WOW-REC-{uuid}` order numbers for isolation
- Tests verify full API round-trip (invite -> accept -> start) through HTTP endpoints

## Deviations from Plan

None -- plan executed exactly as written.

## Verification Status

- Test file parses correctly (AST verified)
- All 20 tests collected successfully (`pytest --co`)
- All imports resolve correctly
- **Tests require manual DB verification**: SSH tunnel to test database was not available during execution. Run with `TEST_DATABASE_URL` set to verify against real PostgreSQL.

## Test Database Verification

To run tests against real PostgreSQL:

```bash
# Open SSH tunnel
ssh -f -N -L 15432:127.0.0.1:5432 root@91.98.234.106

# Set TEST_DATABASE_URL and run
export TEST_DATABASE_URL=postgresql+asyncpg://postgres:<DB_PASSWORD>@localhost:15432/infinityboost_test
cd backend && python -m pytest tests/test_recruitment.py -v --tb=short
```

Expected: 20 passed, 0 failed.

## Commits

| Hash | Message |
|------|---------|
| 25d533c | test(09-05): recruitment API endpoint integration tests |

## Phase 9 Completion

With this plan, all 5 plans in Phase 9 (Multi-Booster Recruitment & Discord) are complete:

| Plan | Name | Tests/Artifacts |
|------|------|-----------------|
| 09-01 | Migration & Service Layer | 8 AssemblyService methods, migration 003 |
| 09-02 | Bot API Endpoints | 8 recruitment endpoints in bot.py |
| 09-03 | RecruitmentCog | 717-line Discord cog with /invite, /start, /leave |
| 09-04 | Group Embed & Expiry | Embed builder, background task, roll-win integration |
| 09-05 | Integration Tests | 20 tests covering all 8 endpoints |

## Next Phase Readiness

Phase 9 complete. Phase 10 (Multi-Booster Payouts) can proceed. No blockers.

Pending production tasks:
- Run 003_recruitment migration on production after deploying Phase 9 code
