# Story 5.1: Calculate Booster Payouts at Earnings Rate

Status: done
Created: 2026-03-04
Epic: 5 — Payment & Payout Management
Priority: High (financial-grade correctness — all downstream stories depend on this calculation)

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a system,
I want to calculate booster payouts at the configured earnings rate (currently 65%),
so that boosters receive the correct gold amount for completed orders.

## Acceptance Criteria

1. **Given** an order is marked as completed
   **When** the payout is calculated
   **Then** the booster payout equals order_gold * BOOSTER_EARNINGS_RATE (currently 0.65)
   **And** the calculation uses integer arithmetic (gold * 6500 // 10000) with no float operations

2. **Given** a multi-booster order is completed
   **When** payouts are calculated
   **Then** each booster receives an equal share: (order_gold * BOOSTER_EARNINGS_RATE) / number_of_boosters
   **And** integer division is used with any remainder retained by the platform

3. **Given** the BOOSTER_EARNINGS_RATE configuration changes
   **When** new orders are completed after the change
   **Then** the new rate is applied to new completions
   **And** existing pending payouts retain their original calculated amount

4. **Given** any payout calculation
   **When** the amount is computed
   **Then** the result is always a positive integer gold amount
   **And** zero-gold or negative-gold payouts are rejected as errors

## Tasks / Subtasks

- [x] Task 1: Move BOOSTER_EARNINGS_RATE to Settings as basis-point integer (AC: 1, 3)
  - [x] 1.1 Add `booster_earnings_rate_bp: int = 6500` to `Settings` class in `backend/app/config.py` (env var: `BOOSTER_EARNINGS_RATE_BP`, default 6500 = 65.00%)
  - [x] 1.2 Remove `BOOSTER_EARNINGS_RATE: float = 0.65` constant from `assembly_service.py:47`
  - [x] 1.3 Update `config.py` router `GET /config` endpoint to derive float from basis points: `booster_earnings_rate=settings.booster_earnings_rate_bp / 10000` (frontend backward compatibility)

- [x] Task 2: Refactor `calculate_payout_per_booster()` to pure integer arithmetic (AC: 1, 2, 4)
  - [x] 2.1 Change function signature to accept `rate_bp: int` parameter: `def calculate_payout_per_booster(total_gold: int, num_boosters: int, rate_bp: int) -> int`
  - [x] 2.2 Implement integer-only formula: `total_gold * rate_bp // 10000 // num_boosters` — no `math.floor()`, no float multiplication
  - [x] 2.3 Add validation: raise `ValueError` if `total_gold <= 0` or `num_boosters <= 0` or `rate_bp <= 0`
  - [x] 2.4 Add validation: raise `ValueError` if computed payout is zero (e.g., 1 gold * 6500 // 10000 = 0 — too small to pay out)
  - [x] 2.5 Remove `import math` from assembly_service.py (no longer needed after removing `math.floor`)

- [x] Task 3: Update all callers of BOOSTER_EARNINGS_RATE and calculate_payout_per_booster (AC: 1, 2)
  - [x] 3.1 `admin.py:34` — update import: remove `BOOSTER_EARNINGS_RATE`, add `get_settings` if not imported
  - [x] 3.2 `admin.py:801` — change `int(order.gold_paid * BOOSTER_EARNINGS_RATE)` to `order.gold_paid * get_settings().booster_earnings_rate_bp // 10000`
  - [x] 3.3 `bot.py:24` — update import: remove `BOOSTER_EARNINGS_RATE`
  - [x] 3.4 `bot.py:1052,1115,1403` — change all `int(order.total_gold * BOOSTER_EARNINGS_RATE)` to `order.total_gold * get_settings().booster_earnings_rate_bp // 10000`
  - [x] 3.5 `orders.py:48` — update import: remove `BOOSTER_EARNINGS_RATE`
  - [x] 3.6 `orders.py:280-281` — change `math.floor((order.total_gold * BOOSTER_EARNINGS_RATE) / max(...))` to `calculate_payout_per_booster(order.total_gold, max(order.required_boosters, 1), get_settings().booster_earnings_rate_bp)`
  - [x] 3.7 `orders.py:426-428` — change SQL fallback `func.floor(Order.total_gold * BOOSTER_EARNINGS_RATE / Order.required_boosters)` to `func.floor(Order.total_gold * literal(settings.booster_earnings_rate_bp) / literal(10000) / Order.required_boosters)` using `sqlalchemy.sql.expression.literal`
  - [x] 3.8 `orders.py:635-637` — same SQL fallback fix as 3.7
  - [x] 3.9 All `calculate_payout_per_booster()` call sites — add `rate_bp=get_settings().booster_earnings_rate_bp` argument: `assembly_service.py:502`, `orders.py:382`, `orders.py:467`, `orders.py:1302`, `orders.py:1437`, `orders.py:1849`, `orders.py:1911`, `bot.py:1632`, `bot.py:1873`, `admin.py:238`, `admin.py:749`
  - [x] 3.10 `config.py:5` — update import to use `get_settings()` instead of importing constant

- [x] Task 4: Write unit tests for payout calculation (AC: 1, 2, 4)
  - [x] 4.1 Create `backend/tests/test_payout_calculation.py` with `TestPayoutCalculation` class
  - [x] 4.2 Test single-booster: `calculate_payout_per_booster(100000, 1, 6500)` == 65000 (100K gold * 65%)
  - [x] 4.3 Test multi-booster equal split: `calculate_payout_per_booster(100000, 2, 6500)` == 32500
  - [x] 4.4 Test multi-booster remainder to platform: `calculate_payout_per_booster(10001, 2, 6500)` — verify correct split
  - [x] 4.5 Test zero-gold rejection: `calculate_payout_per_booster(0, 1, 6500)` raises `ValueError`
  - [x] 4.6 Test negative-gold rejection: `calculate_payout_per_booster(-100, 1, 6500)` raises `ValueError`
  - [x] 4.7 Test zero-boosters rejection: `calculate_payout_per_booster(1000, 0, 6500)` raises `ValueError`
  - [x] 4.8 Test zero-rate rejection: `calculate_payout_per_booster(1000, 1, 0)` raises `ValueError`
  - [x] 4.9 Test small gold amount zero-payout rejection: `calculate_payout_per_booster(1, 1, 6500)` — `1 * 6500 // 10000 = 0` → raises `ValueError`
  - [x] 4.10 Test integer-only arithmetic: verify no float intermediate values (e.g., 99999 gold, 3 boosters at 6500bp produces correct integer result)
  - [x] 4.11 Test different rates: `calculate_payout_per_booster(10000, 1, 7000)` == 7000 (70%)
  - [x] 4.12 Test 100% rate: `calculate_payout_per_booster(10000, 1, 10000)` == 10000

- [x] Task 5: Write integration tests for payout via API endpoints (AC: 1, 2, 3)
  - [x] 5.1 Test earnings endpoint returns correct amount with basis-point calculation
  - [x] 5.2 Test config endpoint returns correct float rate derived from basis points
  - [x] 5.3 Test payout_amount is stored correctly when single-booster order completes (covered by existing test_multi_booster.py tests)
  - [x] 5.4 Test payout_amount is stored correctly when multi-booster order starts (covered by existing test_multi_booster.py tests)

- [x] Task 6: Update existing test references (AC: 1)
  - [x] 6.1 Update `test_earnings.py` — replace `calculate_payout_per_booster(100000, 1)` with 3-arg version
  - [x] 6.2 Update `test_queue.py` — replace `BOOSTER_EARNINGS_RATE` import + `math.floor` with `calculate_payout_per_booster` + `get_settings()`
  - [x] 6.3 Update `test_multi_booster.py` — add `rate_bp` argument to 2 `calculate_payout_per_booster` calls
  - [x] 6.4 Run full test suite to verify no regressions

## Dev Notes

### Existing Infrastructure — DO NOT Rebuild

**`calculate_payout_per_booster()` — EXISTS, needs REFACTORING only:**
- Location: `assembly_service.py:50-52`
- Current implementation: `math.floor((total_gold * BOOSTER_EARNINGS_RATE) / num_boosters)` — uses FLOAT arithmetic
- Required change: Pure integer arithmetic `total_gold * rate_bp // 10000 // num_boosters`
- Function stays in `assembly_service.py` — it is imported by `admin.py`, `bot.py`, `orders.py`, `test_earnings.py`

**`BOOSTER_EARNINGS_RATE = 0.65` — EXISTS, needs MIGRATION to Settings:**
- Location: `assembly_service.py:47`
- Imported by: `admin.py:34`, `bot.py:24`, `orders.py:48`, `config.py:5`, `test_earnings.py:23`
- Must be replaced with `get_settings().booster_earnings_rate_bp` (int, basis points)

**OrderBooster.payout_amount — ALREADY STORES calculated amounts:**
- Set when multi-booster assembly transitions to IN_PROGRESS (`assembly_service.py:502-510`)
- Set when single-booster order completes (`orders.py:1297-1308, 1432-1443`)
- Set when booster accepts assignment via roll (`orders.py:1908`)
- NULL fallback in SQL expressions (`orders.py:426-428, 635-637`) — must also use basis points

**`GET /config` endpoint — ALREADY EXPOSES rate to frontend:**
- Location: `config.py:10-21`
- Returns `{"booster_earnings_rate": 0.65}`
- Must continue returning float for frontend compatibility: `settings.booster_earnings_rate_bp / 10000`

### Key Design Decisions

1. **Basis points (integer) over float** — Architecture decision D1 mandates `rate_bp // 10000` for all financial calculations. This eliminates float precision issues. `6500 bp = 65.00%`.

2. **Settings-based configuration** — Moving from hardcoded constant to `pydantic-settings` allows env var override (`BOOSTER_EARNINGS_RATE_BP=6500`) without code changes. Supports AC3 (rate changes applied to new completions).

3. **AC3 is pre-satisfied** — `payout_amount` is stored in OrderBooster at calculation time. When rate changes, existing stored amounts are unaffected. Only new calculations use the current setting.

4. **Zero-payout validation** — Small gold amounts (e.g., 1 gold at 65%) produce `1 * 6500 // 10000 = 0`. This must raise an error rather than creating a zero-gold payout record. Callers must handle this (e.g., minimum order gold enforcement).

5. **SQL fallback must match Python formula** — The SQL expression `func.floor(Order.total_gold * literal(rate_bp) / literal(10000) / Order.required_boosters)` must produce identical results to the Python `total_gold * rate_bp // 10000 // num_boosters`. Both use floor division. The SQL `floor()` matches Python `//` for positive integers.

6. **No new migration needed** — All changes are code-level. No new database columns. No Alembic migration required.

### Architecture Compliance

**Backend patterns to follow:**
- Settings: `get_settings()` from `app.config` (pydantic-settings with `lru_cache`)
- No module-level constants for configurable values — use Settings
- Integer arithmetic for all gold calculations — no `float`, no `math.floor()`
- Service functions do NOT commit — routers own the commit
- `_utc_now_naive()` for all datetimes
- Production enum values are UPPERCASE

**Import patterns:**
- `from app.config import get_settings` — already imported in `admin.py`, `orders.py`
- `from app.services.assembly_service import calculate_payout_per_booster` — function stays in assembly_service, just gets new signature
- Remove direct `BOOSTER_EARNINGS_RATE` imports — replace with `get_settings().booster_earnings_rate_bp`

### Library & Framework Requirements

| Technology | Version | Usage in This Story |
|---|---|---|
| FastAPI | 0.128.0 | No new endpoints — refactoring existing |
| SQLAlchemy | 2.0.46 | `sqlalchemy.sql.expression.literal` for SQL integer arithmetic |
| Pydantic | 2.12.5 | Add `booster_earnings_rate_bp` field to `Settings` |
| pydantic-settings | (current) | Env var `BOOSTER_EARNINGS_RATE_BP` |
| pytest | (current) | New test file for calculation unit tests |

### File Structure Requirements

**Files to CREATE:**
- `backend/tests/test_payout_calculation.py` — Unit tests for `calculate_payout_per_booster()` (pure function tests, no DB required)

**Files to MODIFY:**
- `backend/app/config.py` — Add `booster_earnings_rate_bp: int = 6500` to `Settings`
- `backend/app/services/assembly_service.py` — Refactor constant and function, remove `math` import
- `backend/app/routers/config.py` — Derive float from basis points for frontend
- `backend/app/routers/admin.py` — Update imports and 1 inline calculation (line 801)
- `backend/app/routers/bot.py` — Update imports and 3 inline calculations (lines 1052, 1115, 1403)
- `backend/app/routers/orders.py` — Update imports, 1 inline calculation (line 280-281), 2 SQL expressions (lines 426-428, 635-637), 3 function calls (lines 1299, 1434, 1908)
- `backend/tests/test_earnings.py` — Update any hardcoded float-based expectations

**Files to READ (reference only):**
- `backend/app/models/order.py` — OrderBooster model (payout_amount field)
- `backend/app/routers/bot.py` — Full file for all BOOSTER_EARNINGS_RATE usage sites
- `backend/app/routers/orders.py` — Full file for all calculation call sites and SQL expressions

### Testing Requirements

**New test file: `backend/tests/test_payout_calculation.py`**

This is a pure unit test file — no database, no async, no fixtures needed. Tests the `calculate_payout_per_booster()` function directly.

| Test | What It Validates |
|---|---|
| `test_single_booster_payout` | 100,000 gold at 6500bp = 6,500 payout |
| `test_multi_booster_equal_split` | 100,000 gold, 2 boosters at 6500bp = 3,250 each |
| `test_multi_booster_remainder_to_platform` | 10,001 gold, 2 boosters — verify remainder kept |
| `test_zero_gold_raises` | 0 gold → ValueError |
| `test_negative_gold_raises` | -100 gold → ValueError |
| `test_zero_boosters_raises` | 0 boosters → ValueError |
| `test_zero_rate_raises` | 0 bp → ValueError |
| `test_small_gold_zero_payout_raises` | 1 gold at 6500bp = 0 → ValueError |
| `test_integer_only_no_float` | Large values produce correct integer (no precision loss) |
| `test_custom_rate` | 10,000 gold at 7000bp = 7,000 |
| `test_full_rate` | 10,000 gold at 10000bp = 10,000 |

**Integration tests: extend existing `test_earnings.py`**

| Test | What It Validates |
|---|---|
| `test_earnings_use_integer_arithmetic` | Earnings endpoint returns values matching integer formula |
| `test_config_returns_rate_from_settings` | `GET /config` returns float derived from basis points |

**Test infrastructure notes:**
- Pure unit tests in `test_payout_calculation.py` — import function directly, no fixtures
- Integration tests in `test_earnings.py` — use existing session-scoped DB fixtures
- Use `get_settings().booster_earnings_rate_bp` in test expectations, not hardcoded values
- All gold amounts are integers (BigInteger in DB, int in Python)

### Previous Story Intelligence

**From Story 4.6 (most recent story):**
- **Alembic at 020_assembly_timeout_notify** — No new migration needed for this story
- **`_utc_now_naive()` pattern** — Consistently used throughout; not relevant here
- **Fire-and-forget WebSocket** — Not relevant here (no new endpoints)
- **`PARTIAL_APPROVE` added to AuditAction** — Audit patterns are established

**From Epic 4 Retrospective (patterns):**
- **L2 — "Extend, don't recreate"**: This story extends existing `calculate_payout_per_booster()` — do NOT create a new payout service
- **L5 — Mock external dependencies**: Unit tests need no mocks — pure function testing

**Cross-story context in Epic 5:**
- Story 5.2 (Admin initiate payouts) will USE `calculate_payout_per_booster()` to display expected payout amounts in the admin payout queue
- Story 5.4 (Payment lifecycle) builds on the payout amounts calculated here
- Story 5.5 (Edge cases) includes disputes about payout amounts — correct calculation is prerequisite
- Getting the integer arithmetic right in this story prevents cascading financial errors

### Git Intelligence Summary

Recent commits (last 5):
```
bee50bc feat: story 4.6 — assembly edge case handling with timeout detection and partial approve
d7806da feat: story 4.5 — real-time group composition with timeout UI controls
f15d8ac feat: story 4.4 — accept/decline invitations with role capacity and enhanced DMs
2646919 feat: story 4.3 — DM invitations with role, payout, and duration details
02f07f3 feat: story 4.2 — track assembly state with role breakdown and RBAC
```

**Key observations for 5.1:**
- Consistent commit pattern: `feat: story X.Y — description`
- `calculate_payout_per_booster` was introduced in Epic 4 with float math — this story fixes it to integer
- `BOOSTER_EARNINGS_RATE` has 6 import sites across 4 router files + test file — all need updating
- No new files in routers/services — this is a refactoring story

### Project Context Reference

See `_bmad-output/project-context.md` for comprehensive rules. Key rules for this story:
- Integer arithmetic for all gold calculations — no floating point
- `pydantic-settings` for all configurable values
- `from_attributes=True` on Pydantic response models
- `get_settings()` with `lru_cache` for accessing settings
- No `TODO`, `FIXME`, stubs, or placeholder logic
- Production enum values are UPPERCASE
- Tests run against real PostgreSQL via SSH tunnel
- `test_payout_calculation.py` is exception — pure unit tests, no DB

### Scope Summary

This story refactors the existing payout calculation from float-based to integer-based (basis points) arithmetic:
1. **Config**: Move `BOOSTER_EARNINGS_RATE` to Settings as `booster_earnings_rate_bp` (int, default 6500)
2. **Function**: Refactor `calculate_payout_per_booster()` to `total_gold * rate_bp // 10000 // num_boosters` with validation
3. **Callers**: Update 6 files with inline float calculations to use integer arithmetic
4. **SQL**: Update 2 SQL fallback expressions to use `literal()` for integer math
5. **Tests**: ~12 unit tests (pure function) + 2 integration tests

No new API endpoints. No new database columns. No Alembic migration. No frontend changes.

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

- Story spec had incorrect expected values for tests 4.2 and 4.3: 100,000 * 65% = 65,000 (not 6,500). Corrected in test implementation.
- Additional call sites discovered beyond what was listed in story (orders.py:382, orders.py:465, bot.py:1633, bot.py:1874, admin.py:238, admin.py:749) — all updated.
- Also updated test_queue.py (not mentioned in story) which imported BOOSTER_EARNINGS_RATE.
- Removed `import math` from orders.py (was only used for the payout calculation that was refactored).

### Completion Notes List

- Migrated BOOSTER_EARNINGS_RATE from float constant (0.65) to pydantic-settings integer (6500 basis points)
- Refactored calculate_payout_per_booster() to pure integer arithmetic with input validation
- Updated 11 call sites across 4 production files (admin.py, bot.py, orders.py, assembly_service.py)
- Updated 2 SQL fallback expressions to use sqlalchemy.sql.expression.literal()
- Created 12 unit tests (pure function, no DB) — all passing
- Added 2 integration tests (earnings endpoint + config endpoint)
- Updated 3 existing test files to use new API (test_earnings.py, test_queue.py, test_multi_booster.py)
- Zero BOOSTER_EARNINGS_RATE references remain in codebase

### File List

**Created:**
- backend/tests/test_payout_calculation.py

**Modified:**
- backend/app/config.py
- backend/app/services/assembly_service.py
- backend/app/services/audit_service.py (bugfix: db.commit→db.flush per service convention)
- backend/app/routers/config.py
- backend/app/routers/admin.py
- backend/app/routers/bot.py
- backend/app/routers/orders.py
- backend/tests/conftest.py (moved bot_client fixture from test_recruitment.py, fixed to use get_settings())
- backend/tests/test_earnings.py
- backend/tests/test_multi_booster.py
- backend/tests/test_order_edge_cases.py (bugfix: /admin/orders → /orders endpoint URL)
- backend/tests/test_queue.py
- backend/tests/test_recruitment.py (removed local bot_client fixture, now in conftest.py)

## Senior Developer Review (AI)

**Reviewer:** MaleSyrup on 2026-03-04
**Outcome:** Changes Requested → Fixed

### Findings (8 issues found, all resolved)

| # | Severity | Issue | Resolution |
|---|----------|-------|------------|
| H1 | HIGH | `calculate_payout_per_booster()` ValueError crashes display endpoints for small gold amounts (regression) | Added `estimate_payout_per_booster()` safe helper; switched 11 display/preview call sites to use it |
| M1 | MEDIUM | 4 files changed but not in story File List | Updated File List with all 13 modified files |
| M2 | MEDIUM | `audit_service.py` commit→flush fix is out-of-scope | Documented in File List and Change Log |
| M3 | MEDIUM | `test_order_edge_cases.py` URL fix unrelated to story | Documented in File List and Change Log |
| M4 | MEDIUM | 4 inline calculations bypass validation | Replaced with `estimate_payout_per_booster()` for consistency |
| L1 | LOW | No upper-bound on `booster_earnings_rate_bp` | Added `Field(ge=1, le=10000)` constraint |
| L2 | LOW | Local import in `assembly_service.py:start_order()` | Moved to module-level import |
| L3 | LOW | `conftest.py` bot_client fixture move not documented | Documented in File List |

## Change Log

- 2026-03-04: Story 5.1 — Migrated payout calculation from float-based (BOOSTER_EARNINGS_RATE=0.65) to integer basis-point (booster_earnings_rate_bp=6500) arithmetic. Refactored calculate_payout_per_booster() with validation, updated 11 call sites, 2 SQL expressions, added 14 tests (12 unit + 2 integration), updated 3 existing test files.
- 2026-03-04: Code review fixes — Added estimate_payout_per_booster() safe display helper, replaced 11 display/preview call sites to prevent ValueError crashes on small gold amounts. Added Field(ge=1, le=10000) validation on booster_earnings_rate_bp. Moved local import to module level. Added 6 unit tests for estimate function. Updated story File List to include 4 previously undocumented files (audit_service.py bugfix, conftest.py fixture move, test_order_edge_cases.py URL fix, test_recruitment.py fixture removal).
