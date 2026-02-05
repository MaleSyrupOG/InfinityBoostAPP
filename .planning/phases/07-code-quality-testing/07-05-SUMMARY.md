---
phase: 07-code-quality-testing
plan: 05
subsystem: backend-testing
tags: [pytest, orders, sla, breach-detection, asyncpg, naive-datetime]

dependency-graph:
  requires: ["07-03", "07-04"]
  provides:
    - "Order lifecycle tests (18 tests across 6 classes)"
    - "SLA monitoring tests (16 tests across 4 classes)"
    - "operations_service.py naive datetime fix"
  affects: []

tech-stack:
  added: []
  patterns:
    - "SLA config isolation pattern: deactivate all configs before creating test-specific config"
    - "Time simulation via backdated created_at/updated_at instead of datetime.now mocking"

key-files:
  created:
    - backend/tests/test_orders.py
    - backend/tests/test_sla.py
  modified:
    - backend/app/services/operations_service.py

decisions:
  - id: "07-05-D1"
    description: "Time simulation via backdated model fields instead of monkeypatching datetime.now"
    rationale: "Simpler, no mock dependencies, works with any async execution context"
  - id: "07-05-D2"
    description: "SLA config isolation via deactivate-all-then-create pattern"
    rationale: "get_sla_config uses scalar_one_or_none for global fallback; multiple active global configs cause MultipleResultsFound"

metrics:
  duration: "~8 min"
  completed: "2026-02-05"
---

# Phase 7 Plan 5: Order Lifecycle & SLA Monitoring Tests Summary

**One-liner:** 34 tests covering order state machine and SLA breach detection with operations_service naive datetime fix

## What Was Done

### Task 1: Order Lifecycle Tests (test_orders.py)
Created 18 tests across 6 classes covering the complete order state machine:

- **TestOrderCreation** (4 tests): pending status on create, auth required, invalid service 404, missing service/bundle 400
- **TestStatusTransitions** (5 tests): pending->confirmed, confirmed->in_progress, complete endpoint, reject non-in_progress complete, reject unassigned booster complete
- **TestBoosterAssignment** (3 tests): admin assigns booster, customer cannot update order, booster cannot set booster_id
- **TestCancellation** (2 tests): cancel pending order, cancel confirmed order
- **TestOrderListing** (2 tests): customer sees own orders only, admin sees all orders
- **TestOrderDetail** (2 tests): customer retrieves own order detail, customer denied other user's order

### Task 2: SLA Monitoring Tests (test_sla.py)
Created 16 tests across 4 classes covering SLA configuration, breach detection, recording, and statistics:

- **TestSLAConfigCRUD** (4 tests): create config via API, list configs, customer denied, booster denied
- **TestSLABreachDetection** (7 tests): order within SLA, assignment breach, assignment warning, start breach, completion breach, no SLA config fallback, completed order immunity
- **TestSLABreachRecording** (1 test): record_sla_breach persists breach record with correct fields
- **TestSLAStats** (4 tests): stats structure, stats requires admin, breaches list requires admin, breaches list returns data

### Bug Fix: operations_service.py Naive Datetime
Fixed 8 occurrences of `datetime.now(timezone.utc)` (tz-aware) that caused asyncpg 0.31 to reject queries against TIMESTAMP WITHOUT TIME ZONE columns. Added `_utc_now_naive()` helper matching the pattern established in 07-04.

Affected methods: `calculate_booster_score`, `get_booster_recommendations`, `resolve_dispute`, `check_service_capacity`, `check_order_sla`, `record_sla_breach`, `get_sla_stats`.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] operations_service.py datetime.now(timezone.utc) causing asyncpg rejection**
- **Found during:** Task 2 (SLA test failures)
- **Issue:** 8 call sites used `datetime.now(timezone.utc)` producing tz-aware datetimes. asyncpg 0.31 rejects these for TIMESTAMP WITHOUT TIME ZONE columns. Affected SLA check, stats, capacity check, shift queries, and breach recording.
- **Fix:** Added `_utc_now_naive()` helper, replaced all 8 call sites. Same pattern as the comprehensive sweep in 07-04.
- **Files modified:** `backend/app/services/operations_service.py`
- **Commit:** `e175983`

## Decisions Made

| ID | Decision | Rationale |
|----|----------|-----------|
| 07-05-D1 | Time simulation via backdated model fields | Simpler than monkeypatching datetime.now; works with any async context |
| 07-05-D2 | SLA config isolation via deactivate-all pattern | get_sla_config's global fallback uses scalar_one_or_none; accumulated configs cause MultipleResultsFound |

## Verification Results

```
Full test suite: 55/55 passed (95.02s)
- test_auth.py:     13 passed
- test_orders.py:   18 passed
- test_payments.py:  8 passed
- test_sla.py:      16 passed
```

## Next Phase Readiness

Phase 7 (Code Quality & Testing) is now complete with all 5 plans executed:
- 07-01: AdminDashboard tab extraction (14 tab components)
- 07-02: api.ts module split (7 domain modules)
- 07-03: Test infrastructure (conftest.py, NullPool, seed data)
- 07-04: Auth security & payment flow tests (13 + 8 tests)
- 07-05: Order lifecycle & SLA monitoring tests (18 + 16 tests)

Total test coverage: 55 integration tests against real PostgreSQL.

No blockers for Phase 8.
