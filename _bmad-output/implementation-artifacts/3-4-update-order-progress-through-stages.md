# Story 3.4: Update Order Progress Through Stages

Status: done

## Story

As a booster,
I want to update order progress through defined stages,
so that customers and admins can track how the boost is progressing.

## Acceptance Criteria

1. **Given** a booster has accepted an order (step: PREPARING)
   **When** they begin working on it
   **Then** they can advance the order to IN_PROGRESS step

2. **Given** a booster is working on an order (step: IN_PROGRESS)
   **When** they are nearing completion
   **Then** they can advance the order to FINAL_STAGE step

3. **Given** a booster advances the order stage
   **When** the transition is processed
   **Then** a WebSocket update is sent to connected clients within <200ms
   **And** the stage transition timestamp is recorded
   **And** the customer's LiveTracker updates in real-time

4. **Given** a booster attempts to skip stages (e.g., PREPARING directly to FINAL_STAGE)
   **When** the invalid transition is attempted
   **Then** the system rejects it with a clear message about the required sequence

## Tasks / Subtasks

### IMPORTANT: Existing Infrastructure Assessment

Significant step-tracking infrastructure already exists from earlier stories. **DO NOT recreate any of this:**

**Already Implemented (READ-ONLY references):**
- `PATCH /orders/{order_id}/tracking` endpoint in `customer_experience.py:393-501`
- `execute_step_transition()` in `state_machine.py:206-241` with validation + history recording
- `ALLOWED_STEP_TRANSITIONS` in `state_machine.py:29-38` (linear: None->WAITING->...->COMPLETED)
- `BoostStep` enum in `order.py` (7 steps: WAITING through COMPLETED)
- `STEP_INFO` + `TOTAL_STEPS` constants in `customer_experience.py:132-141`
- `LiveTrackingUpdate` schema with `field_validator` for valid step names (`customer_experience.py:80-92`)
- `OrderDetailPanel.tsx:227-282` — step update buttons with icons, labels, CURRENT badge
- `BOOST_STEPS` constant in `boosterHelpers.ts` (7-step array with value/label/icon/description)
- `MyOrdersPage.tsx` — fetches tracking via `customerExperienceApi.getTracking()`, passes to OrderDetailPanel
- `useWebSocket.ts` — handles `step_update` events with query invalidation
- WebSocket `notify_step_update()` to customer + booster
- Discord webhook to customer on each step change
- Admin notification when step reaches `waiting_completion`

**What This Story MUST Add/Fix:**

- [x] Task 1: Auto-set initial step on order acceptance (AC: #1)
  - [x] 1.1 In `backend/app/routers/orders.py` `accept_assignment()`: after transitioning order to IN_PROGRESS, call `execute_step_transition(db, order, BoostStep.WAITING, ActorType.SYSTEM, None)` to auto-initialize tracking
  - [x] 1.2 Verify this sets `order.current_step = WAITING` and `order.step_updated_at`, records transition history
  - [x] 1.3 Verify `MyOrdersPage.tsx` tracking query immediately shows WAITING state (no manual first-step click needed)

- [x] Task 2: Improve step-advance UX to "next step only" pattern (AC: #1, #2, #4)
  - [x] 2.1 In `OrderDetailPanel.tsx`: replace current "all steps as buttons" UI with a single "Advance to Next Step" button + progress indicator
  - [x] 2.2 The progress indicator should show all 7 steps as a vertical timeline: completed steps (green check), current step (highlighted/gold), future steps (gray)
  - [x] 2.3 The advance button should show the NEXT step name: e.g., "Advance to: Preparing" and be disabled when current step is WAITING_COMPLETION (that's the final booster-controllable step)
  - [x] 2.4 On click, call `updateTrackingMutation.mutate({ orderId, step: nextStep.value })` where `nextStep` is derived from BOOST_STEPS array (current index + 1)
  - [x] 2.5 Remove the ability to click arbitrary past or future steps — the backend validates but the UX should prevent invalid clicks entirely
  - [x] 2.6 Add toast feedback: `toast.success('Stage updated: {stepName}')` on success, `toast.error(msg)` on failure

- [x] Task 3: Add step transition confirmation for critical steps (AC: #2)
  - [x] 3.1 Add confirmation dialog before advancing to `waiting_completion` step: "Mark as ready for admin completion? This signals the boost is finished."
  - [x] 3.2 Reuse the confirmation dialog pattern from `AssignedPage.tsx` decline flow (modal with cancel/confirm buttons)
  - [x] 3.3 No confirmation needed for earlier steps (WAITING -> PREPARING -> IN_PROGRESS -> FINAL_STAGE -> WRAPPING_UP)

- [x] Task 4: Add error handling for stale/invalid step transitions in frontend (AC: #4)
  - [x] 4.1 In `OrderDetailPanel.tsx`: handle `updateTrackingMutation.onError` with toast showing backend error message (e.g., "Invalid step transition: WAITING -> FINAL_STAGE")
  - [x] 4.2 On 409 (stale booster): show toast "This order has been reassigned" and invalidate queries to refresh state
  - [x] 4.3 On 400 (order not in progress): show toast with status message and invalidate queries

- [x] Task 5: Backend tests for booster step progression (AC: #1, #2, #3, #4)
  - [x] 5.1 Create `backend/tests/test_step_tracking.py`
  - [x] 5.2 Test: accept_assignment auto-sets initial step to WAITING
  - [x] 5.3 Test: PATCH /orders/{id}/tracking advances WAITING -> PREPARING -> IN_PROGRESS -> FINAL_STAGE -> WRAPPING_UP -> WAITING_COMPLETION (sequential full flow)
  - [x] 5.4 Test: skip attempt WAITING -> FINAL_STAGE returns 400 with "Invalid step transition" message
  - [x] 5.5 Test: skip attempt PREPARING -> WRAPPING_UP returns 400
  - [x] 5.6 Test: wrong booster cannot update tracking (returns 409 "reassigned")
  - [x] 5.7 Test: customer cannot update tracking (returns 403 or 409)
  - [x] 5.8 Test: tracking update on non-IN_PROGRESS order returns 400
  - [x] 5.9 Test: step_updated_at is set after each transition
  - [x] 5.10 Test: OrderTransitionHistory records created for each step change

- [x] Task 6: Frontend Playwright tests (AC: #1, #2, #3, #4)
  - [x] 6.1 Create `frontend/tests/step-tracking.spec.ts`
  - [x] 6.2 Test: MyOrdersPage shows in-progress orders with step tracking UI
  - [x] 6.3 Test: step progress timeline renders with correct step states (completed/current/future)
  - [x] 6.4 Test: "Advance to Next Step" button shows correct next step name
  - [x] 6.5 Test: advance button is disabled when at WAITING_COMPLETION
  - [x] 6.6 Test: confirmation dialog appears before advancing to waiting_completion
  - [x] 6.7 Test: step update error shows toast with error message

## Dev Notes

### Critical Architecture Constraints

- **Stack is fixed**: React 19 / FastAPI 0.128 / SQLAlchemy 2.0 / PostgreSQL 15 / asyncpg
- **Naive UTC datetimes**: All timestamps MUST use `_utc_now_naive()` from `backend/app/models/order.py`
- **Enum values UPPERCASE in production**: `WAITING`, `PREPARING`, etc. Frontend uses lowercase
- **Barrel imports**: Frontend MUST import from `'../services/api'`, never from `api/` subdirectories
- **TanStack Query for ALL server state**: No `useEffect` + `useState` fetch patterns
- **WebSocket integration**: BoosterLayout wraps all booster pages — real-time updates are automatic via query invalidation
- **FOR UPDATE + joinedload incompatible**: Use separate queries when locking rows
- **Session.refresh() skips autoflush**: Add `await db.flush()` before `db.refresh()` when reading back changes

### Implementation Strategy

This story is **primarily a frontend UX improvement** with a small backend change (auto-set initial step). The heavy lifting (endpoint, state machine, WebSocket, Discord webhook) is already done.

**Approach: Enhance existing code, don't recreate**

1. **Backend change (Task 1)**: Add ONE LINE in `accept_assignment()` to auto-set WAITING step. This uses the existing `execute_step_transition()` function.
2. **Frontend change (Tasks 2-4)**: Redesign the `OrderDetailPanel` step section from "clickable list of all steps" to a "progress timeline + single advance button" pattern. This is a pure UI refactor within the existing component.
3. **Tests (Tasks 5-6)**: Validate the complete booster step flow end-to-end.

### Existing Code to Modify

**`backend/app/routers/orders.py` — `accept_assignment()` (~line after IN_PROGRESS transition):**

```python
# EXISTING: transitions order to IN_PROGRESS
await execute_status_transition(
    db=db, order=order, new_status=OrderStatus.IN_PROGRESS,
    actor_type=ActorType.BOOSTER, actor_id=user.id,
)

# ADD: auto-set initial tracking step
await execute_step_transition(
    db=db, order=order, new_step=BoostStep.WAITING,
    actor_type=ActorType.SYSTEM, actor_id=None,
)
```

This requires importing `execute_step_transition` and `BoostStep` in `orders.py` (may already be imported — check first).

**`frontend/src/pages/booster/shared/OrderDetailPanel.tsx` — Step section (lines 227-282):**

Current: renders ALL steps as buttons, any clickable
New: vertical timeline + single "Advance" button

```tsx
{/* REPLACE the existing step buttons section */}
{selectedOrder.status === 'in_progress' && selectedOrder.booster_id === userId && (
  <div className="card p-6">
    <h3 className="text-lg font-bold mb-4 flex items-center gap-2">
      <span>{'\uD83D\uDCCD'}</span> Update Progress
    </h3>

    {/* Step Progress Timeline */}
    <div className="space-y-2 mb-6">
      {BOOST_STEPS.slice(0, -1).map((step, index) => {
        const currentStepIndex = BOOST_STEPS.findIndex(
          (s) => s.value === (tracking?.current_step || 'waiting')
        )
        const isCompleted = index < currentStepIndex
        const isCurrent = index === currentStepIndex
        const isFuture = index > currentStepIndex

        return (
          <div key={step.value} className={`flex items-center gap-3 p-3 rounded-lg ${
            isCurrent ? 'bg-wow-gold/20 border border-wow-gold' :
            isCompleted ? 'bg-green-500/10 border border-green-500/30' :
            'bg-midnight-void/30 border border-gray-700/50'
          }`}>
            <span className="text-xl">{isCompleted ? '\u2705' : isCurrent ? step.icon : '\u26AA'}</span>
            <div className="flex-1">
              <div className={`font-medium ${isCurrent ? 'text-wow-gold' : isCompleted ? 'text-green-400' : 'text-gray-500'}`}>
                {step.label}
              </div>
              <div className="text-xs text-gray-500">{step.description}</div>
            </div>
            {isCurrent && (
              <span className="text-xs bg-wow-gold text-black px-2 py-1 rounded font-bold">CURRENT</span>
            )}
          </div>
        )
      })}
    </div>

    {/* Advance Button */}
    {(() => {
      const currentStepIndex = BOOST_STEPS.findIndex(
        (s) => s.value === (tracking?.current_step || 'waiting')
      )
      const nextStep = BOOST_STEPS[currentStepIndex + 1]
      // Don't show advance button if at waiting_completion or completed
      if (!nextStep || nextStep.value === 'completed') return null

      return (
        <button
          onClick={() => updateTrackingMutation.mutate({ orderId: selectedOrder.id, step: nextStep.value })}
          disabled={updateTrackingMutation.isPending}
          className="w-full py-3 px-6 rounded-lg font-bold text-lg bg-wow-gold/90 hover:bg-wow-gold text-black transition-colors disabled:opacity-50"
        >
          {updateTrackingMutation.isPending ? 'Updating...' : `Advance to: ${nextStep.label}`}
        </button>
      )
    })()}

    {tracking?.step_updated_at && (
      <div className="text-xs text-gray-500 mt-4 text-center">
        Last updated: {formatDate(tracking.step_updated_at)}
      </div>
    )}
  </div>
)}
```

### BoostStep Progression (Full Reference)

```
None -> WAITING -> PREPARING -> IN_PROGRESS -> FINAL_STAGE -> WRAPPING_UP -> WAITING_COMPLETION -> COMPLETED
```

- `None -> WAITING`: Auto-set on order acceptance (Task 1)
- `WAITING -> ... -> WAITING_COMPLETION`: Booster advances via "Advance to Next" button (Task 2)
- `WAITING_COMPLETION -> COMPLETED`: NOT booster-controlled. This is Story 3.5 (admin marks complete). Do NOT implement this transition in Story 3.4.

### What NOT to Do (Anti-Patterns)

| Anti-Pattern | Why | Correct Approach |
|---|---|---|
| Create a new `/booster/orders/{id}/step` endpoint | Endpoint already exists at `PATCH /orders/{id}/tracking` | Use existing endpoint |
| Add step validation in frontend | Backend `execute_step_transition()` already validates | Let backend reject, show error toast |
| Make COMPLETED step clickable by booster | COMPLETED is Story 3.5's scope (admin action) | Hide button at WAITING_COMPLETION |
| Recreate WebSocket step notification logic | `notify_step_update()` already fires in the endpoint | Already works — just test it |
| Add new step enum values or change step order | BoostStep and ALLOWED_STEP_TRANSITIONS are correct | Use existing enum and transitions |
| Create a separate tracking page for boosters | MyOrdersPage + OrderDetailPanel handle this | Enhance OrderDetailPanel only |
| Set initial step in `end_roll` | Step tracking starts at acceptance, not at roll | Set in `accept_assignment` |

### Queue Visibility Note

Step updates do NOT affect order visibility in the queue. The order is already IN_PROGRESS and assigned. Step tracking is purely a progress indication within an active order.

### WebSocket Flow (Already Implemented)

```
Booster clicks "Advance" → PATCH /orders/{id}/tracking →
  execute_step_transition() validates + updates →
  db.commit() →
  manager.notify_step_update() → WebSocket to customer + booster →
  Frontend useWebSocket handles step_update → invalidates ['tracking', orderId]
  Discord webhook to customer DM
  Admin notified if step == waiting_completion
```

This entire flow already works. Story 3.4 tests should verify it, not rebuild it.

### Project Structure Notes

**Files to MODIFY:**

| File | Change |
|---|---|
| `backend/app/routers/orders.py` | Add `execute_step_transition()` call in `accept_assignment()` to auto-set WAITING step |
| `frontend/src/pages/booster/shared/OrderDetailPanel.tsx` | Replace step buttons with timeline + single advance button, add confirmation dialog for waiting_completion, add error toast handling |

**Files to CREATE:**

| File | Purpose |
|---|---|
| `backend/tests/test_step_tracking.py` | Backend tests for step progression flow |
| `frontend/tests/step-tracking.spec.ts` | Playwright E2E tests for step tracking UI |

**Files to READ (reference only):**

| File | Purpose |
|---|---|
| `backend/app/services/state_machine.py` | `execute_step_transition()`, `validate_step_transition()`, `ALLOWED_STEP_TRANSITIONS` |
| `backend/app/routers/customer_experience.py:393-501` | Existing `update_order_tracking` endpoint (DO NOT MODIFY) |
| `backend/app/routers/customer_experience.py:80-92` | `LiveTrackingUpdate` schema with step validation |
| `backend/app/routers/customer_experience.py:132-141` | `STEP_INFO`, `TOTAL_STEPS` constants |
| `backend/app/models/order.py` | `BoostStep` enum, `OrderTransitionHistory`, `_utc_now_naive()` |
| `frontend/src/pages/booster/shared/boosterHelpers.ts` | `BOOST_STEPS` constant (7 steps), `formatGold()`, `formatDate()` |
| `frontend/src/pages/booster/MyOrdersPage.tsx` | Tracking query, mutation, OrderDetailPanel usage |
| `frontend/src/services/api/customer-experience.ts` | `getTracking()`, `updateTracking()`, `LiveTracking` interface |
| `frontend/src/hooks/useWebSocket.ts` | `step_update` handler, query invalidation |
| `backend/app/websocket.py` | `ConnectionManager.notify_step_update()` |
| `frontend/src/pages/booster/AssignedPage.tsx` | Confirmation dialog pattern (decline confirmation) |

### Testing Pattern

**Backend (`backend/tests/test_step_tracking.py`):**

```python
import pytest
pytestmark = pytest.mark.asyncio(loop_scope="session")
```

Test flow: Create order -> start roll -> booster rolls -> admin ends roll -> booster accepts (verifies WAITING auto-set) -> PATCH tracking with sequential steps -> verify rejection of skip attempts.

Use existing `admin_client`, `booster_client`, `customer_client` fixtures.

**Frontend (Playwright `frontend/tests/step-tracking.spec.ts`):**

- Tests run against Vite dev server (no backend)
- Mock API responses with tracking data at different step states
- Filter expected network errors
- Test: timeline renders correctly with completed/current/future styling
- Test: advance button shows correct next step name
- Test: button disabled at waiting_completion
- Test: confirmation dialog for waiting_completion
- Test: error toast on failed mutation

### Previous Story Intelligence

**From Story 3.3:**
- `accept_assignment()` is located in `backend/app/routers/orders.py` — this is where Task 1's change goes
- MissingGreenlet risk: save IDs to local vars before `db.commit()` when accessing relationships after
- `useExpiryTick` hook pattern for real-time UI updates (not needed here but shows hook pattern)
- Playwright strict mode: use `.first()` for elements that appear in both desktop and mobile responsive layouts

**From Story 3.2:**
- `selectedOrder` stale after WebSocket: clear or refresh when state changes
- Toast pattern: `import { toast } from 'sonner'` — success, error, info variants
- Query invalidation on mutation: always invalidate all related query keys

**From State Machine Code:**
- `execute_step_transition()` already increments `order.version`, sets `step_updated_at`, records `OrderTransitionHistory`
- No need for optimistic locking (`expected_version`) for step updates — single booster writes, no concurrency

### Git Intelligence

Recent commits:
```
43781db feat: implement story 3.2 — roll for order assignment with visible payouts
743612e fix: eagerly load Service.game in get_order to prevent MissingGreenlet
8182d8b feat: implement story 3.1 — view available orders in rolling queue with code review fixes
f42666a feat: implement story 2.11 — one-click reorder + story 3.1 backend/API layer
```

Follow commit convention: `feat: implement story 3.4 — update order progress through stages`

### References

- [Source: backend/app/routers/customer_experience.py:393-501] Existing `update_order_tracking` endpoint
- [Source: backend/app/routers/customer_experience.py:80-92] `LiveTrackingUpdate` schema
- [Source: backend/app/routers/customer_experience.py:132-141] `STEP_INFO`, `TOTAL_STEPS`
- [Source: backend/app/services/state_machine.py:29-38] `ALLOWED_STEP_TRANSITIONS`
- [Source: backend/app/services/state_machine.py:61-72] `validate_step_transition()`
- [Source: backend/app/services/state_machine.py:206-241] `execute_step_transition()`
- [Source: backend/app/models/order.py] `BoostStep` enum, `OrderTransitionHistory`
- [Source: frontend/src/pages/booster/shared/OrderDetailPanel.tsx:227-282] Current step buttons UI (to replace)
- [Source: frontend/src/pages/booster/shared/boosterHelpers.ts:1-9] `BOOST_STEPS` constant
- [Source: frontend/src/pages/booster/MyOrdersPage.tsx:44-51] `updateTrackingMutation` usage
- [Source: frontend/src/services/api/customer-experience.ts] `getTracking()`, `updateTracking()`, `LiveTracking`
- [Source: frontend/src/hooks/useWebSocket.ts] `step_update` event handling
- [Source: backend/app/websocket.py] `notify_step_update()`
- [Source: backend/app/routers/orders.py] `accept_assignment()` — where to add initial step set
- [Source: frontend/src/pages/booster/AssignedPage.tsx:200-225] Confirmation dialog pattern
- [Source: _bmad-output/planning-artifacts/epics.md:1142-1167] Story 3.4 acceptance criteria
- [Source: _bmad-output/implementation-artifacts/3-3-accept-or-decline-assigned-orders.md] Previous story learnings

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

None required.

### Completion Notes List

- Task 1: Added `execute_step_transition(db, order, BoostStep.WAITING, ActorType.SYSTEM, None)` in `accept_assignment()` after status transition to IN_PROGRESS
- Task 2: Replaced clickable step buttons with read-only timeline + single "Advance to: {NextStep}" button; advance button hidden at waiting_completion
- Task 3: Added confirmation dialog (modal) before advancing to waiting_completion step
- Task 4: Added `onSuccess` toast and differentiated `onError` handler (409 reassigned, 400 detail message) to `updateTrackingMutation` in MyOrdersPage.tsx
- Task 5: 13 backend test cases in `test_step_tracking.py` covering auto-step, sequential flow, skip rejection (forward + backward), wrong booster auth, customer auth, status guard, timestamps, history
- Task 6: 7 Playwright tests in `step-tracking.spec.ts` — all passing; covers timeline rendering, advance button, confirmation dialog, error toast, 409 handling

### File List

**Modified:**
- `backend/app/routers/orders.py` — Added `BoostStep` import, `execute_step_transition` import, auto-set WAITING step in `accept_assignment()`
- `frontend/src/pages/booster/shared/OrderDetailPanel.tsx` — Replaced step buttons with timeline + advance button, added confirmation dialog for waiting_completion
- `frontend/src/pages/booster/MyOrdersPage.tsx` — Added `toast`/`BOOST_STEPS` imports, added `onSuccess`/`onError` handlers to `updateTrackingMutation`

**Created:**
- `backend/tests/test_step_tracking.py` — 13 backend integration tests for step tracking
- `frontend/tests/step-tracking.spec.ts` — 7 Playwright E2E tests for step tracking UI

## Senior Developer Review (AI)

**Reviewer:** MaleSyrup on 2026-03-02
**Model:** Claude Opus 4.6
**Outcome:** APPROVED with fixes applied

### AC Validation

| AC | Status |
|---|---|
| #1 — Booster at PREPARING can advance to IN_PROGRESS | IMPLEMENTED |
| #2 — Booster at IN_PROGRESS can advance to FINAL_STAGE | IMPLEMENTED |
| #3 — WebSocket + timestamp + LiveTracker updates | IMPLEMENTED (pre-existing infra) |
| #4 — Skip attempts rejected with clear message | IMPLEMENTED |

### Findings & Fixes Applied

1. **MEDIUM — Fixed**: `currentStepIndex` was computed 8 times (once per `.map()` iteration + once for advance button). Hoisted to a single computation wrapping both timeline and advance button in `OrderDetailPanel.tsx`.
2. **LOW — Fixed**: Added backward step regression test (`test_backward_step_in_progress_to_waiting`) to `test_step_tracking.py`.
3. **LOW — Fixed**: Added `booster2` fixture to `conftest.py` and `test_wrong_booster_cannot_update_tracking` test. Now 13 backend tests.
4. **LOW — Fixed**: Confirmation dialog now dismissible via Escape key (`onKeyDown` handler + `role="dialog"` + `aria-modal`).
5. **LOW — Fixed**: Replaced `BOOST_STEPS.slice(0, -1)` with `BOOST_STEPS.filter(s => s.value !== 'completed')` for defensive filtering.
6. **LOW — Fixed**: Playwright advance button test now asserts PATCH payload (`step: 'in_progress'` to correct URL).

### Verification

- 7/7 Playwright tests passing after all fixes
- TypeScript compiles cleanly (`tsc --noEmit` zero errors)
- No security issues found
- All barrel import patterns correct
- WebSocket, Discord webhook, and admin notification paths verified as pre-existing
