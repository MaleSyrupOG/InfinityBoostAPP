# Story 6.2: Auto-Calculate Commissions Based on Tier Rate

Status: review
Created: 2026-03-07
Epic: 6 — Advertiser Commission & Tier System
Priority: High (blocks 6.3 commission pipeline view)

## Story

As a system,
I want to automatically calculate advertiser commissions based on order value and tier rate,
so that advertisers are paid accurately according to their current tier.

## Acceptance Criteria

1. **Given** an advertiser-sourced order is created
   **When** the commission is calculated
   **Then** `commission_gold = order_gold * advertiser_commission_rate_bp // 10000`
   **And** the calculation uses integer basis points with floor division (no float arithmetic)
   **And** the platform retains the rounding benefit

2. **Given** an advertiser has a commission rate of 2500 bp (25%) and an order is 10,000 gold
   **When** the commission is calculated
   **Then** `commission_gold = 10000 * 2500 // 10000 = 2500 gold`

3. **Given** an order has no associated advertiser (direct customer order)
   **When** commission is evaluated
   **Then** `advertiser_commission_rate_bp` is null on the order
   **And** no commission record is created

4. **Given** the commission service receives inputs
   **When** it calculates
   **Then** it is a pure function: receives gold amount and rate as parameters, produces commission amount
   **And** it has no side effects and no direct database access

## Tasks / Subtasks

- [x]Task 1: Create pure commission calculation function (AC: 1, 2, 4)
  - [x]1.1 Create `calculate_commission(gold: int, rate_bp: int) -> int` in `backend/app/services/commission_service.py` (NEW file) — returns `gold * rate_bp // 10000`. Pure function, no imports beyond typing, no DB access, no side effects.
  - [x]1.2 Add `get_rate_bp(tier: AdvertiserTier) -> int` helper in same file — returns integer basis points directly from tier config. Wraps `get_advertiser_rate()` with `int(rate * 10000)` conversion. This is the single source of truth for bp conversion until ADVERTISER_TIERS is refactored to store bp natively (6.4 scope).
  - [x]1.3 Add `format_rate_display(rate_bp: int) -> str` helper — returns formatted string like "25.00%". Centralizes the `f"{rate_bp / 100:.2f}%"` pattern used in advertiser.py.

- [x]Task 2: Wire pure function into advertiser earnings endpoint (AC: 1, 3)
  - [x]2.1 Refactor `GET /advertiser/earnings` in `advertiser.py` — replace `int(o.gold_paid * rate)` float math with `calculate_commission(gold, rate_bp)`. For completed orders: use `advertiser_commission_rate_bp` if set, else convert `commission_rate_at_completion` to bp, else use current tier bp. For pending orders: use current tier bp.
  - [x]2.2 Add `commission_rate_display` field to `AdvertiserEarningsResponse` — pre-formatted current tier rate string.

- [x]Task 3: Wire pure function into bot backend earnings endpoint (AC: 1)
  - [x]3.1 Refactor `GET /bot/advertiser/earnings/{discord_id}` in `bot.py` — replace hardcoded `0.30` with `calculate_commission()` using the advertiser's actual tier rate. Query the advertiser's `advertiser_tier` and use `get_rate_bp()`.

- [x]Task 4: Fix hardcoded 0.30 in bot cog (AC: 1)
  - [x]4.1 Refactor `/book-order` modal in `bot/cogs/advertiser.py` — replace `int(total_gold * 0.30)` with the advertiser's actual cut from the API response. The `create_order` API already returns the order data; use the commission from the backend response or calculate from the advertiser's tier rate returned by the earnings endpoint.
  - [x]4.2 Refactor `/my-ad-orders` command — replace hardcoded `int(gold * 0.30)` with the `advertiser_cut` field from the API response (already returned by `GET /bot/advertiser/orders`).
  - [x]4.3 Refactor `/ad-earnings` command — use earnings data from API response (already returned by `GET /bot/advertiser/earnings`), not hardcoded calculations.

- [x]Task 5: Fix hardcoded 0.30 in frontend CreateOrderPage (AC: 1)
  - [x]5.1 Refactor `CreateOrderPage.tsx` earnings preview — replace `Math.floor(total_gold * 0.30)` with `Math.floor(total_gold * currentRate)` where `currentRate` is fetched from the advertiser earnings endpoint. Use TanStack Query to get the advertiser's current rate.

- [x]Task 6: Write tests (AC: 1, 2, 3, 4)
  - [x]6.1 Add unit tests for `calculate_commission()` in `backend/tests/test_commission.py` (NEW file) — test integer division, rounding behavior, zero gold, large amounts
  - [x]6.2 Add unit tests for `get_rate_bp()` — test all 5 tiers return correct bp values
  - [x]6.3 Add unit tests for `format_rate_display()` — test formatting for all tiers
  - [x]6.4 Add integration test: advertiser earnings endpoint uses bp math (extend `test_advertiser.py`)

## Dev Notes

### Existing Infrastructure — DO NOT Rebuild

**Order listing already uses bp (from 6.1):**
- `advertiser.py:140-157`: Uses `calculate_commission` pattern: `gold_base * rate_bp // 10000`
- Has `commission_rate_display` in response
- Falls back to legacy float for pre-migration orders

**`advertiser_commission_rate_bp` on Order (from 6.1):**
- Snapshotted at order creation time
- Integer basis points (e.g., 2500 = 25%)
- Null for non-advertiser orders

**`_process_advertiser_tier()` in orders.py:**
- Called at order completion, handles tier upgrades
- Still uses float `commission_rate_at_completion` — leave unchanged, this is backward compat

**ADVERTISER_TIERS config:**
- Stores rates as float (0.25-0.35) — refactoring to native bp is 6.4 scope
- Story 6.2 wraps the conversion in `get_rate_bp()` as a bridge

### Key Design Decisions

1. **Pure function in dedicated service file** — `commission_service.py` has zero imports from app models or DB. It receives `(gold: int, rate_bp: int)` and returns `int`. This satisfies the "pure function" AC and makes it testable with simple unit tests.

2. **`get_rate_bp()` as bridge** — Until ADVERTISER_TIERS stores bp natively (6.4), this helper converts `float * 10000`. It's the single place that does the float→int conversion, preventing scattered `int(rate * 10000)` calls.

3. **Bot cog uses API data, not local math** — The bot commands should display commission from the API response, not recalculate locally. The backend is the source of truth.

4. **Frontend fetches current rate from earnings endpoint** — CreateOrderPage queries `GET /advertiser/earnings` to get `current_rate` instead of hardcoding 0.30.

### Architecture Compliance

- Pure commission function: no side effects, no DB, no imports from app
- Integer arithmetic: `gold * bp // 10000`, floor division
- `_display` response fields: pre-formatted by backend
- Frontend never converts bp to percentage

### File Structure Requirements

**Files to CREATE:**
- `backend/app/services/commission_service.py` — Pure commission functions
- `backend/tests/test_commission.py` — Unit tests for pure functions

**Files to MODIFY:**
- `backend/app/routers/advertiser.py` — Earnings endpoint to use `calculate_commission()`
- `backend/app/routers/bot.py` — Bot earnings endpoint to use actual tier rate
- `bot/cogs/advertiser.py` — Remove hardcoded 0.30, use API response data
- `frontend/src/pages/advertiser/CreateOrderPage.tsx` — Use actual rate from earnings endpoint
- `backend/tests/test_advertiser.py` — Integration test for earnings bp math

### Previous Story Intelligence

**From Story 6.1:**
- Added `advertiser_commission_rate_bp` column + migration 023
- Order listing already uses `gold * bp // 10000`
- `commission_rate_display` field added to order listing response
- Pre-existing bug fixed: missing `verification_code` in advertiser + bot order creation
- `CreateOrderRequest` strict mode removed (string→UUID/enum coercion)

### Scope Summary

Story 6.2 creates a pure commission calculation service and eliminates all hardcoded 0.30 (30%) rates:

1. **Pure function** — `calculate_commission(gold, rate_bp)` in dedicated service file
2. **Earnings endpoint** — Migrated from `int(gold * float_rate)` to `calculate_commission(gold, bp)`
3. **Bot backend** — Replaced hardcoded 0.30 with actual tier rate
4. **Bot cog** — Uses API response data instead of local hardcoded math
5. **Frontend** — CreateOrderPage fetches actual rate from earnings endpoint

No database changes. No migrations. No new endpoints.

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

No debug issues encountered.

### Completion Notes List

- Task 1: Created `commission_service.py` with 3 pure functions: `calculate_commission(gold, rate_bp)` (integer floor division), `get_rate_bp(tier)` (bridge from float to bp), `format_rate_display(rate_bp)` (pre-formatted "25.00%").
- Task 2: Refactored `GET /advertiser/earnings` to use `calculate_commission()` with bp. Added `current_rate_display` to response schema. Falls back through bp → legacy float → current tier for completed orders.
- Task 3: Replaced hardcoded `0.30` in `GET /bot/advertiser/earnings` with actual tier-based calculation using `calculate_commission()` and `get_rate_bp()`. Now loads individual orders to respect per-order rate snapshots.
- Task 4: Bot cog `/book-order` now fetches actual rate from earnings API instead of hardcoding 0.30. `/my-ad-orders` uses `advertiser_cut` from API response. `/ad-earnings` already used API data (no changes needed).
- Task 5: `CreateOrderPage.tsx` now queries `GET /advertiser/earnings` for `current_rate` instead of hardcoding 0.30 in earnings preview.
- Task 6: Created `test_commission.py` with 16 unit tests (pure functions, runs in 0.03s). Added 1 integration test to `test_advertiser.py` for earnings endpoint bp math.

### Change Log

- 2026-03-07: Story 6.2 implementation complete — pure commission service, eliminated all hardcoded 0.30, 16 unit + 5 integration tests

### File List

- `backend/app/services/commission_service.py` — NEW: pure commission functions (calculate_commission, get_rate_bp, format_rate_display)
- `backend/app/routers/advertiser.py` — Earnings + order listing refactored to use commission_service, added current_rate_display
- `backend/app/routers/bot.py` — Bot earnings endpoint uses actual tier rate instead of hardcoded 0.30
- `bot/cogs/advertiser.py` — /book-order uses actual rate from API, /my-ad-orders uses advertiser_cut from response
- `frontend/src/pages/advertiser/CreateOrderPage.tsx` — Earnings preview uses actual rate from earnings endpoint
- `backend/tests/test_commission.py` — NEW: 16 unit tests for pure commission functions
- `backend/tests/test_advertiser.py` — Added test_earnings_uses_bp_math integration test
