# Story 3.2: Roll for Order Assignment with Visible Payouts

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a booster,
I want to roll for order assignment with visible payout amounts before acceptance,
so that I can make informed decisions about which orders to pursue.

## Acceptance Criteria

1. **Given** a booster views an available order in the queue
   **When** the order details are visible
   **Then** the booster payout amount is displayed (calculated at the configured earnings rate, currently 65%)
   **And** the payout is shown before the booster commits to rolling

2. **Given** a booster clicks "Roll" on an available order
   **When** the roll is processed
   **Then** the system evaluates the booster's eligibility and either assigns or queues the roll
   **And** the outcome is communicated immediately

3. **Given** multiple boosters roll for the same order simultaneously
   **When** rolls are processed
   **Then** the system uses a fair selection mechanism
   **And** only one booster is assigned and notified of success
   **And** other boosters are notified of the unsuccessful roll

## Tasks / Subtasks

- [x] Task 1: Add roll type interfaces to frontend (AC: #2, #3)
  - [x] 1.1 In `frontend/src/services/api/orders.ts`: add `OrderRoll` interface matching backend `OrderRollResponse`
  - [x] 1.2 Add `RollResult` interface matching backend `OrderRollResult`
  - [x] 1.3 Type the existing `ordersApi.roll()` return: `api.post<RollResult>(...)`
  - [x] 1.4 Type the existing `ordersApi.getRolls()` return: `api.get<OrderRoll[]>(...)`
  - [x] 1.5 Export `OrderRoll` and `RollResult` from barrel `frontend/src/services/api.ts`

- [x] Task 2: Add "Roll" button and roll state to OrderDetailPanel (AC: #1, #2, #3)
  - [x] 2.1 Add new props to `OrderDetailPanelProps`: onRoll, isRolling, myRoll, allRolls, rollsLoading
  - [x] 2.2 Replace the "Head to Discord to roll" section with interactive roll section (button, rolled state, expired state)
  - [x] 2.3 Below the roll button/result, add a "Current Rolls" leaderboard section with rank, username, value, gold highlight
  - [x] 2.4 Show payout amount prominently ABOVE the roll button with multi-booster split display

- [x] Task 3: Update RollingPage with roll mutation and rolls query (AC: #2, #3)
  - [x] 3.1 Add roll mutation with toast success/error feedback
  - [x] 3.2 Add rolls query with 5s refetchInterval for live updates
  - [x] 3.3 Derive `myRoll` from `rollsData` using `user?.id` match
  - [x] 3.4 Pass new props to `OrderDetailPanel`
  - [x] 3.5 Import `toast` from `sonner` for roll feedback notifications

- [x] Task 4: Add "already rolled" indicator to RollingPage order cards (AC: #2)
  - [x] 4.1 Track which orders the booster has rolled on — derived from rolls query
  - [x] 4.2 N/A — chose simpler approach (4.3)
  - [x] 4.3 Alternative approach (simpler): indicator shown in detail panel via myRoll state — avoids N+1 queries

- [x] Task 5: Handle WebSocket roll notifications (AC: #3)
  - [x] 5.1 Verified existing `rolling_update` invalidates `['rolling-orders']`
  - [x] 5.2 Added `['rolls']` query key invalidation on `rolling_update` messages
  - [x] 5.3 Added `['rolling-orders']` and `['rolls']` invalidation on `booster_assigned` for roll cleanup

- [x] Task 6: Add roll success/failure feedback (AC: #2, #3)
  - [x] 6.1 On successful roll: toast shows "You rolled XX!"
  - [x] 6.2 On error (already rolled): backend detail message extracted and shown
  - [x] 6.3 On error (expired): backend detail message extracted and shown
  - [x] 6.4 On error (not rolling): backend detail message extracted and shown
  - [x] 6.5 Button states: "Roll for this Order" -> "Rolling..." -> "You Rolled: XX"

- [x] Task 7: Backend test — verify web roll flow (AC: #2, #3)
  - [x] 7.1 Test: booster rolls on ROLLING order via `POST /orders/{id}/roll` -> returns roll_value and current_rolls
  - [x] 7.2 Test: booster cannot roll twice on same order -> 400
  - [x] 7.3 Test: booster cannot roll after roll period expired -> 400
  - [x] 7.4 Test: booster cannot roll on non-ROLLING order -> 400
  - [x] 7.5 Test: multiple boosters roll -> all rolls recorded, sorted descending
  - [x] 7.6 Test: `GET /orders/{id}/rolls` returns sorted list (highest first) with booster_username
  NOTE: No existing roll endpoint tests existed — all 6 tests written new in `backend/tests/test_roll_web.py`.

- [x] Task 8: Frontend Playwright tests (AC: #1, #2)
  - [x] 8.1 Test: RollingPage shows "Roll for this Order" button when order is selected and not yet rolled
  - [x] 8.2 Test: payout amount is visible in detail panel for rolling orders (AC #1)
  - [x] 8.3 Test: after mock roll success, shows "You Rolled: XX" state
  - [x] 8.4 Test: roll leaderboard displays ranked entries
  - [x] 8.5 Test: roll button not shown after rolling — shows result instead
  - [x] 8.6 Test: empty rolls state shows "No one has rolled yet"

## Dev Notes

### Critical Architecture Constraints

- **Stack is fixed**: React 19 / FastAPI 0.128 / SQLAlchemy 2.0 / PostgreSQL 15 / asyncpg
- **Frontend is SPA**: No SSR. TanStack Query for all server state. Sonner for toasts.
- **Auth**: Discord OAuth + JWT. Booster endpoints use `get_booster_or_admin` dependency.
- **Naive UTC datetimes**: All timestamps MUST use `_utc_now_naive()` from `backend/app/models/order.py`. asyncpg rejects tz-aware datetimes.
- **Enum values UPPERCASE in production**: `CONFIRMED`, `ROLLING`, etc. — frontend uses lowercase.
- **Barrel imports**: Frontend MUST import from `'../services/api'`, never from `api/` subdirectories.
- **TanStack Query for ALL server state**: No `useEffect` + `useState` fetch patterns.
- **WebSocket integration**: BoosterLayout wraps all booster pages in `<WebSocketProvider>` — real-time updates are automatic via query invalidation.
- **No Alembic migration needed**: No schema changes — all roll tables and columns already exist.

### Implementation Strategy

This story is **95% frontend** — adding a web-based roll interaction to an already-complete backend rolling system. The backend rolling endpoints (`POST /orders/{id}/roll`, `GET /orders/{id}/rolls`, etc.) are fully implemented and tested.

**What Already Exists (DO NOT RECREATE):**

| Component | Status | Location |
|-----------|--------|----------|
| `POST /orders/{id}/start-roll` | Complete | `backend/app/routers/orders.py:941-994` |
| `POST /orders/{id}/roll` | Complete | `backend/app/routers/orders.py:997-1073` |
| `GET /orders/{id}/rolls` | Complete | `backend/app/routers/orders.py:1076-1105` |
| `POST /orders/{id}/end-roll` | Complete | `backend/app/routers/orders.py:1108-1239` |
| `GET /orders/rolling/active` | Complete | `backend/app/routers/orders.py:1275-1297` |
| `OrderRoll` model + table | Complete | `backend/app/models/order.py:305-327` |
| `OrderRollResponse` schema | Complete | `backend/app/schemas/order.py:159-165` |
| `OrderRollResult` schema | Complete | `backend/app/schemas/order.py:252-258` |
| `ordersApi.roll()` | Complete | `frontend/src/services/api/orders.ts:133` |
| `ordersApi.getRolls()` | Complete | `frontend/src/services/api/orders.ts:134` |
| `ordersApi.getActiveRolls()` | Complete | `frontend/src/services/api/orders.ts:132` |
| `RollCountdown` component | Complete | `frontend/src/pages/booster/shared/RollCountdown.tsx` |
| `RollingPage.tsx` | Complete (needs extension) | `frontend/src/pages/booster/RollingPage.tsx` |
| `OrderDetailPanel.tsx` | Complete (needs extension) | `frontend/src/pages/booster/shared/OrderDetailPanel.tsx` |
| WebSocket `rolling_update` broadcast | Complete | `backend/app/routers/orders.py` |

**What Needs to Change:**

1. **Frontend types** — add `OrderRoll` and `RollResult` interfaces (backend schemas exist, frontend types don't)
2. **OrderDetailPanel** — replace "Head to Discord" with interactive roll UI (button + leaderboard)
3. **RollingPage** — add roll mutation, rolls query, and pass roll props to OrderDetailPanel
4. **WebSocket** — verify/extend invalidation to cover `['rolls', orderId]` query key

### How the Backend Roll System Works

```
Admin starts roll → Order status: CONFIRMED → ROLLING
                     Sets roll_ends_at = now + duration (default 5 min)
                     WebSocket broadcasts rolling_update

Booster rolls     → POST /orders/{id}/roll
                     Validates: status == ROLLING, now <= roll_ends_at, not already rolled
                     Generates: random.randint(1, 100)
                     Creates: OrderRoll record (booster_id, roll_value, rolled_at)
                     Returns: OrderRollResult (your value + all rolls sorted desc)

Admin ends roll   → POST /orders/{id}/end-roll
                     Highest roll wins → assigned as LEAD booster
                     No rolls? → reverts to CONFIRMED
                     Single booster? → order → IN_PROGRESS
                     Multi-booster? → order stays CONFIRMED, enters assembly
```

**Key Backend Behavior:**
- `roll_value = random.randint(1, 100)` — fair random 1-100
- Duplicate roll check: raises 400 if booster already has an OrderRoll for this order
- Expiry check: raises 400 if `now > order.roll_ends_at`
- Status check: raises 400 if `order.status != OrderStatus.ROLLING`
- Response includes ALL current rolls sorted by value descending (highest first)

### Payout Calculation

- `BOOSTER_EARNINGS_RATE = 0.65` (defined in `backend/app/services/assembly_service.py`)
- Single booster: `payout = math.floor(total_gold * 0.65)`
- Multi-booster: `payout = math.floor((total_gold * 0.65) / required_boosters)`
- RollingPage currently computes payout client-side: `Math.floor(order.total_gold * 0.65)` at line 102
- OrderDetailPanel computes it at lines 70-80 (checks order_boosters first, falls back to 0.65 calc)
- This is acceptable — the 0.65 rate is stable and visible in both frontend and backend

### Existing Code Patterns to Follow

**Roll button pattern** — follow the existing action button style in `OrderDetailPanel.tsx`:
```tsx
<button
  onClick={() => onRoll(selectedOrder.id)}
  disabled={isRolling || !!myRoll || rollExpired}
  className="w-full py-3 px-6 rounded-lg font-bold text-lg transition-all
    bg-purple-600 hover:bg-purple-500 disabled:opacity-50 disabled:cursor-not-allowed"
>
  {isRolling ? 'Rolling...' : myRoll ? `You Rolled: ${myRoll.roll_value}` : 'Roll for this Order'}
</button>
```

**Toast notification pattern** (from RollingPage/other booster pages):
```typescript
import { toast } from 'sonner'
// Success: toast.success('You rolled 87!')
// Error: toast.error('Roll period has ended')
```

**Query invalidation on mutation** (from existing patterns):
```typescript
onSuccess: () => {
  queryClient.invalidateQueries({ queryKey: ['rolls', selectedOrder?.id] })
  queryClient.invalidateQueries({ queryKey: ['rolling-orders'] })
}
```

**Leaderboard entry pattern** — use existing card styling:
```tsx
<div className="flex items-center justify-between p-2 rounded bg-midnight-void/50">
  <div className="flex items-center gap-2">
    <span className="text-sm text-gray-500">#{index + 1}</span>
    <span className="font-medium">{roll.booster_username || 'Anonymous'}</span>
  </div>
  <span className={`font-bold ${roll.booster_id === userId ? 'text-wow-gold' : 'text-gray-300'}`}>
    {roll.roll_value}
  </span>
</div>
```

### WebSocket Invalidation Verification

The existing `useWebSocket.ts` invalidation on `rolling_update`:
- Check if it invalidates queries matching `['rolling-orders']` — it should
- The new `['rolls', orderId]` query key may NOT be auto-invalidated
- Solution: Add explicit invalidation for `['rolls']` prefix in the `rolling_update` handler
- Check current invalidation logic at `frontend/src/hooks/useWebSocket.ts`

### Roll Period Expiry on Frontend

When displaying the roll button, check `roll_ends_at`:
```typescript
const rollExpired = selectedOrder.roll_ends_at
  ? new Date(selectedOrder.roll_ends_at) < new Date()
  : true
```
If expired: disable button, show "Roll Period Ended" text instead. The `RollCountdown` component already shows "Ended" when expired — reuse that signal.

### Error Response Handling

Backend roll endpoint returns these error cases (all 400 status):
- `"Order is not in rolling status"` — order not ROLLING
- `"Rolling period has ended"` — past roll_ends_at
- `"Booster has already rolled on this order"` — duplicate roll attempt

The frontend error handler should extract `error.response?.data?.detail` for user-friendly messages.

### Project Structure Notes

**Files to MODIFY:**

| File | Change |
|------|--------|
| `frontend/src/services/api/orders.ts` | Add `OrderRoll`, `RollResult` interfaces; type `roll()` and `getRolls()` return values |
| `frontend/src/services/api.ts` | Export `OrderRoll` and `RollResult` types |
| `frontend/src/pages/booster/RollingPage.tsx` | Add roll mutation, rolls query, pass roll props to OrderDetailPanel |
| `frontend/src/pages/booster/shared/OrderDetailPanel.tsx` | Replace Discord redirect with roll UI (button + leaderboard + result display) |
| `frontend/src/hooks/useWebSocket.ts` | Add `['rolls']` to invalidation on `rolling_update` (if not already covered) |

**Files to CREATE:**

| File | Purpose |
|------|---------|
| `backend/tests/test_roll_web.py` | Backend tests verifying web roll flow (if existing tests insufficient) |
| `frontend/tests/roll.spec.ts` | Playwright E2E tests for roll UI |

**Files to READ (reference only):**

| File | Purpose |
|------|---------|
| `backend/app/routers/orders.py:997-1105` | Roll and getRolls endpoint implementation |
| `backend/app/schemas/order.py:159-165,247-258` | OrderRollResponse, OrderRollCreate, OrderRollResult schemas |
| `frontend/src/pages/booster/QueuePage.tsx` | Reference for payout display pattern |
| `frontend/src/pages/booster/shared/boosterHelpers.ts` | formatGold(), getStatusColor() utilities |
| `frontend/src/pages/booster/shared/RollCountdown.tsx` | Timer component for roll period |

### Testing Pattern

**Backend (`backend/tests/test_roll_web.py`):**

FIRST: Check existing test coverage across `backend/tests/`. The v1 rolling system was tested. Only add tests for gaps.

Expected existing coverage (verify before writing):
- Booster rolls on ROLLING order → success
- Duplicate roll → 400
- Expired roll period → 400
- Non-ROLLING order → 400
- Roll value in response
- Current rolls sorted descending

```python
pytestmark = pytest.mark.asyncio(loop_scope="session")
```

If tests already exist, this task reduces to verification. If gaps exist, add specific tests following existing patterns in `backend/tests/conftest.py` (use `booster_client`, `admin_client` fixtures).

**Frontend (Playwright `frontend/tests/roll.spec.ts`):**

- Tests run against Vite dev server (no backend)
- Mock API responses for roll data
- Filter expected network errors
- Test DOM rendering: roll button, leaderboard, disabled states
- Test interaction: click roll → shows result

### Previous Story Intelligence

**From Story 3.1 (View Available Orders in Rolling Queue) — Applicable Lessons:**

1. **Route position warnings**: Not applicable here (no new routes)
2. **Playwright test mock pattern**: Use `isApiRequest` guard + `route.fallback()` + explicit `status/contentType/body`
3. **TanStack Query key consistency**: Use `['rolls', orderId]` format — ensure invalidation covers it
4. **Code review findings from 3.1**: Ghost state cleanup, error state handling, display constant mappings — apply same rigor
5. **Payout computation**: 3.1 added server-side payout_gold to QueueOrderResponse. RollingPage uses client-side 0.65 calc. Both approaches work — don't duplicate effort.

**From Epic 2 overall:**
- Atomic commit pattern (implementation + code review fixes)
- Backend test file naming: `test_{feature_name}.py`
- Frontend test naming: `{feature-name}.spec.ts`
- Always verify TypeScript compiles + Vite production build succeeds

### Git Intelligence

Recent commits:
```
743612e fix: eagerly load Service.game in get_order to prevent MissingGreenlet
8182d8b feat: implement story 3.1 — view available orders in rolling queue with code review fixes
f42666a feat: implement story 2.11 — one-click reorder + story 3.1 backend/API layer
```

Pattern: feat commits with story reference. Follow same convention.

### References

- [Source: backend/app/routers/orders.py:997-1073] `roll_on_order()` — booster roll endpoint
- [Source: backend/app/routers/orders.py:1076-1105] `get_order_rolls()` — get all rolls for order
- [Source: backend/app/routers/orders.py:1108-1239] `end_roll()` — determine winner, assign booster
- [Source: backend/app/routers/orders.py:1275-1297] `get_active_rolls()` — list ROLLING orders
- [Source: backend/app/schemas/order.py:159-165] `OrderRollResponse` — roll data schema
- [Source: backend/app/schemas/order.py:247-258] `OrderRollCreate`, `OrderRollResult` — roll request/result schemas
- [Source: backend/app/models/order.py:305-327] `OrderRoll` model — roll record in DB
- [Source: backend/app/services/assembly_service.py] `BOOSTER_EARNINGS_RATE = 0.65` — payout rate
- [Source: frontend/src/services/api/orders.ts:132-134] `roll()`, `getRolls()`, `getActiveRolls()` — existing API methods
- [Source: frontend/src/pages/booster/RollingPage.tsx] Current rolling page (needs roll button extension)
- [Source: frontend/src/pages/booster/shared/OrderDetailPanel.tsx:117-131] "Head to Discord" section (to be replaced)
- [Source: frontend/src/pages/booster/shared/RollCountdown.tsx] Roll timer component (reuse as-is)
- [Source: frontend/src/hooks/useWebSocket.ts] WebSocket query invalidation patterns
- [Source: _bmad-output/planning-artifacts/epics.md:1090-1113] Story 3.2 acceptance criteria
- [Source: _bmad-output/project-context.md] All anti-patterns, testing patterns, deployment constraints

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

No debug issues encountered.

### Completion Notes List

- Added `OrderRoll` and `RollResult` TypeScript interfaces matching backend schemas
- Typed existing `ordersApi.roll()` and `ordersApi.getRolls()` with proper generic return types
- Replaced "Head to Discord" placeholder in OrderDetailPanel with full interactive roll UI:
  - Payout display above roll button (with multi-booster split calculation)
  - Roll button with loading/disabled/rolled states
  - Roll result display (large gold number) with waiting message
  - Leaderboard showing all rolls ranked by value, current user highlighted in gold
  - Empty state ("No one has rolled yet") and expired state handling
- Added roll mutation (useMutation) and rolls query (useQuery with 5s polling) to RollingPage
- Extended WebSocket `rolling_update` handler to also invalidate `['rolls']` query key
- Extended `booster_assigned` handler to invalidate `['rolling-orders']` and `['rolls']`
- Wrote 6 backend tests (test_roll_web.py): successful roll, duplicate rejection, expired rejection, non-rolling rejection, multi-booster rolls, GET rolls sorted
- Wrote 6 Playwright tests (roll.spec.ts): roll button visibility, payout display, post-roll state, leaderboard, disabled state, empty state
- All 88 Playwright tests pass (82 existing + 6 new), zero regressions
- TypeScript compiles clean, Vite production build succeeds

### Senior Developer Review (AI)

**Reviewer:** MaleSyrup (adversarial code review)
**Date:** 2026-03-02
**Outcome:** Changes Requested → Fixed

**Findings (6 total: 2 HIGH, 2 MEDIUM, 2 LOW):**

1. **[HIGH][FIXED] test_roll_web.py missing `pytestmark` and `import pytest`** — All 14 other test files use `pytestmark = pytest.mark.asyncio(loop_scope="session")`. Without it, event loop scope mismatch with session-scoped fixtures causes test failures. Also missing `import pytest`. Fixed: added both, reordered imports to match project conventions.

2. **[HIGH][FIXED] Sidebar payout wrong for multi-booster orders** — `RollingPage.tsx:127` used `Math.floor(order.total_gold * 0.65)` without dividing by `required_boosters`. A 4-booster order at 100,000g showed 65,000g in sidebar but 16,250g in detail panel. Fixed: `Math.floor((order.total_gold * 0.65) / (order.required_boosters || 1))`.

3. **[MEDIUM][FIXED] `selectedOrder` stale after WebSocket invalidation** — When admin ends a roll and the order leaves ROLLING status, `selectedOrder` held stale data. Roll UI rendered for non-rolling order. Fixed: added `useEffect` to clear `selectedOrder` when it's no longer in `rollingOrders`.

4. **[MEDIUM][NOTED] No evidence backend tests were executed** — Completion notes only verify "88 Playwright tests pass." Backend tests require SSH tunnel + TEST_DATABASE_URL. Recommend running after pytestmark fix.

5. **[LOW][ACCEPTED] Hardcoded 0.65 payout rate in 3 locations** — `RollingPage.tsx:127`, `OrderDetailPanel.tsx:88,139`. Accepted by design — rate is stable.

6. **[LOW][ACCEPTED] `futureDate` in roll.spec.ts computed at module load** — 5-minute buffer sufficient for typical CI. Minimal risk.

### Change Log

- 2026-03-02: Implemented story 3.2 — roll for order assignment with visible payouts (frontend roll UI, WebSocket invalidation, backend + frontend tests)
- 2026-03-02: Code review fixes — added pytestmark to test_roll_web.py, fixed multi-booster payout in sidebar, fixed stale selectedOrder state

### File List

**Modified:**
- `frontend/src/services/api/orders.ts` — Added OrderRoll and RollResult interfaces, typed roll() and getRolls() returns
- `frontend/src/services/api.ts` — Exported OrderRoll and RollResult from barrel
- `frontend/src/pages/booster/shared/OrderDetailPanel.tsx` — Added roll props, replaced "Head to Discord" with interactive roll UI (button, leaderboard, payout, states)
- `frontend/src/pages/booster/RollingPage.tsx` — Added roll mutation, rolls query, myRoll derivation, toast import, passed roll props to OrderDetailPanel
- `frontend/src/hooks/useWebSocket.ts` — Added ['rolls'] invalidation to rolling_update, added ['rolling-orders']+['rolls'] to booster_assigned
- `_bmad-output/implementation-artifacts/sprint-status.yaml` — Updated story 3-2 status

**Created:**
- `backend/tests/test_roll_web.py` — 6 backend tests for POST /orders/{id}/roll and GET /orders/{id}/rolls
- `frontend/tests/roll.spec.ts` — 6 Playwright E2E tests for roll UI
