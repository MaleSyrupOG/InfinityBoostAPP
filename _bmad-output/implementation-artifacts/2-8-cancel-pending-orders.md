# Story 2.8: Cancel Pending Orders

Status: done

## Story

As a customer,
I want to cancel pending orders before payment confirmation,
so that I can change my mind without financial consequence.

## Acceptance Criteria

1. **Given** a customer has an order in PENDING status
   **When** they click "Cancel Order"
   **Then** a confirmation dialog is displayed
   **And** upon confirmation, the order status changes to CANCELLED

2. **Given** a customer cancels a pending order
   **When** the cancellation is processed
   **Then** the order is marked as CANCELLED with a timestamp
   **And** the verification code is invalidated
   **And** the customer receives a cancellation confirmation

3. **Given** a customer attempts to cancel an order in CONFIRMED or later status
   **When** the cancel action is attempted
   **Then** the cancel button is not displayed or is disabled
   **And** the system rejects the cancellation with a message explaining the order has progressed beyond cancellation

## Tasks / Subtasks

- [x] Task 1: Create customer cancel endpoint (AC: #1, #2, #3)
  - [x] 1.1 Add `POST /orders/{order_id}/cancel` route in `backend/app/routers/orders.py`
  - [x] 1.2 Add import: `from app.services.notification_service import notify_order_status_change` (not currently imported in orders.py)
  - [x] 1.3 Validate caller is the order's customer (`order.customer_id == current_user.id`) -> 403
  - [x] 1.4 Validate order status is `PENDING` only (reject CONFIRMED and later with 400)
  - [x] 1.5 Save `ws_customer_id = str(order.customer_id)` and `ws_order_data` BEFORE commit (MissingGreenlet prevention)
  - [x] 1.6 Call `execute_status_transition(db, order, OrderStatus.CANCELLED, ActorType.CUSTOMER, current_user.id)`
  - [x] 1.7 Call `await notify_order_status_change(db, order, OrderStatus.PENDING, OrderStatus.CANCELLED)` -- 4 args required, BEFORE commit (creates DB notification records)
  - [x] 1.8 `await db.commit()`
  - [x] 1.9 Send WebSocket `order_update` via `manager.notify_order_update(order_data, ws_customer_id)` AFTER commit, in try/except (fire-and-forget)
  - [x] 1.10 Return updated order response

- [x] Task 2: Add cancel button to OrderLookup UI (AC: #1, #3)
  - [x] 2.1 Add `cancel` method to `ordersApi` in `frontend/src/services/api/orders.ts`
  - [x] 2.2 Add `import { toast } from 'sonner'` in `OrderLookup.tsx` (not currently imported)
  - [x] 2.3 Add cancel mutation in `OrderLookup.tsx` using `useMutation`
  - [x] 2.4 Add inline confirmation dialog using `showCancelConfirm` state (use the existing `showPaymentConfirm` pattern in the same file -- NOT the `ConfirmAction` component from `admin/shared/`, which is scoped to admin pages)
  - [x] 2.5 Show cancel button in ALL pending sub-states: awaiting payment, payment submitted, and custom order awaiting quote
  - [x] 2.6 Hide cancel button for all non-PENDING statuses (confirmed, in_progress, completed, cancelled)
  - [x] 2.7 Add `cancelled` status message block in OrderLookup (red-tinted card: "Order Cancelled -- This order has been cancelled"), similar to existing status-specific sections at lines 342-460
  - [x] 2.8 Invalidate order query cache on success, show Sonner success toast
  - [x] 2.9 Show error toast on failure (Sonner error variant)

- [x] Task 3: Backend tests (AC: #1, #2, #3)
  - [x] 3.1 Test: customer cancels PENDING order -> 200, status is CANCELLED
  - [x] 3.2 Test: customer cancels CONFIRMED order -> 400, rejected
  - [x] 3.3 Test: customer cancels IN_PROGRESS order -> 400, rejected
  - [x] 3.4 Test: customer cancels COMPLETED order -> 400, rejected
  - [x] 3.5 Test: customer cancels already-CANCELLED order -> 400, rejected
  - [x] 3.6 Test: non-owner customer tries to cancel another's order -> 403
  - [x] 3.7 Test: verification code is NOT cleared (remains on the order record)
  - [x] 3.8 Test: transition history records the cancellation with ActorType.CUSTOMER
  - [x] 3.9 Test: WebSocket notification triggered (mock manager)
  - [x] 3.10 Test: cancel allowed when `payment_submitted_at` is set (still PENDING)

- [x] Task 4: Frontend E2E test (AC: #1, #3)
  - [x] 4.1 Test: cancel button visible on PENDING order
  - [x] 4.2 Test: cancel button NOT visible on non-PENDING orders
  - [x] 4.3 Test: cancel flow with confirmation dialog

## Dev Notes

### Critical Architecture Constraints

- **Stack is fixed**: React 19 / FastAPI 0.128 / SQLAlchemy 2.0 / PostgreSQL 15
- **Frontend is SPA**: No SSR. TanStack Query for all server state.
- **Auth**: Discord OAuth + JWT. Use `get_current_user` dependency for customer auth.
- **Naive UTC datetimes**: All timestamps MUST use `_utc_now_naive()`. asyncpg rejects tz-aware datetimes.
- **WebSocket fire-and-forget**: All WebSocket calls MUST be in try/except after commit. Never fail the primary request.
- **MissingGreenlet prevention**: Save `customer_id`, `booster_id` to local vars BEFORE commit when needed for post-commit WebSocket.

### Scope Clarification: "Pending" Only

The acceptance criteria say "cancel pending orders before payment confirmation." AC #3 explicitly states the cancel button should be hidden/disabled for CONFIRMED or later. **The customer-facing cancel endpoint must ONLY allow cancellation of PENDING orders** -- not CONFIRMED, not IN_PROGRESS.

Note: The state machine (`ALLOWED_STATUS_TRANSITIONS`) currently allows CANCELLED from PENDING, CONFIRMED, and IN_PROGRESS. The customer cancel endpoint should enforce a stricter rule: PENDING only. Admin override via the existing `PATCH /orders/{order_id}` (staff-only) can still cancel from other states.

**Edge case: `payment_submitted_at` is set but order is still PENDING.** This means the customer clicked "Mark Payment Submitted" but the admin hasn't confirmed yet. Cancellation is still allowed -- the order status is PENDING regardless of the `payment_submitted_at` flag. The cancel button must be visible in ALL pending sub-states: awaiting payment, payment submitted awaiting confirmation, and custom order awaiting quote.

### Verification Code: Do NOT Clear

The `verification_code` column is `Mapped[str]` (NOT nullable) with a `unique=True` constraint. Setting to `None` will cause an `IntegrityError`. **Do not modify the verification code on cancellation.**

The code is functionally dead once the order is CANCELLED because:
1. The state machine prevents any transition out of CANCELLED (terminal state)
2. Payment confirmation (`confirm_payment`) validates `order.status == OrderStatus.PENDING`
3. The frontend already conditionally renders the code: `{order.verification_code && (...)}`

AC #2 says "verification code is invalidated" -- this is satisfied by the order being in CANCELLED status, which blocks all payment-related operations. The code remains on the record for audit trail purposes.

### Cancelled Timestamp Approach

The Order model has no `cancelled_at` column. Two options:

**Option A (Recommended)**: Use the existing `OrderTransitionHistory` table. The `execute_status_transition()` call already records a history entry with `created_at` timestamp. To retrieve "cancelled at", query `ORDER BY created_at DESC LIMIT 1` from transition history where `to_value = 'cancelled'`. No migration needed.

**Option B**: Add `cancelled_at` column to Order model via new Alembic migration. More explicit but requires a schema change for a field that's queryable from history.

**Use Option A** -- the acceptance criteria says "marked as CANCELLED with a timestamp" which is already satisfied by the transition history record. No new column needed.

### Notification Flow (Already Implemented)

`notification_service.py` already has `STATUS_MESSAGES[OrderStatus.CANCELLED]`:
```python
{
    "type": NotificationType.ORDER_CANCELLED,
    "title": "Order Cancelled",
    "message": "Your order {order_number} has been cancelled."
}
```

**CRITICAL: Function signature requires 4 positional args:**
```python
await notify_order_status_change(db, order, OrderStatus.PENDING, OrderStatus.CANCELLED)
```
Do NOT call with just `(db, order)` -- that will raise a `TypeError`.

**CRITICAL: Call BEFORE `db.commit()`**, not after. The function internally calls `db.flush()` to create notification DB records. These records must be included in the same commit transaction.

The function handles the full fan-out:
1. Database notification record (via `create_notification` + `db.flush()`)
2. WebSocket personal message (`"type": "notification"`)
3. Push notification
4. Email (if customer has email + email_order_updates)
5. Discord DM (if customer has discord_id)

**Separately**, after `db.commit()`, send `manager.notify_order_update()` for TanStack Query cache invalidation on connected clients (different from notification toast). This call is fire-and-forget in try/except.

### Bot Integration

The existing `mark_cancellation_dm_sent` endpoint (`POST /orders/{order_id}/mark-cancellation-dm-sent`) and `cancellation_dm_sent` column on Order suggest the bot already handles cancellation DMs. The `notify_order_status_change` function's Discord DM path should trigger this. No additional bot work needed for this story.

### Project Structure Notes

**Files to CREATE:**

| File | Purpose |
|------|---------|
| `backend/tests/test_cancel_order.py` | Dedicated cancel order test suite (10 tests, API-level) |

**Files to MODIFY:**

| File | Change |
|------|--------|
| `backend/app/routers/orders.py` | Add `POST /orders/{order_id}/cancel` endpoint + add import `from app.services.notification_service import notify_order_status_change` (NOT currently imported in this file) |
| `frontend/src/services/api/orders.ts` | Add `cancel(id)` method to `ordersApi` |
| `frontend/src/pages/OrderLookup.tsx` | Add cancel button, confirmation dialog, cancel mutation, `cancelled` status message block, add `import { toast } from 'sonner'` |

**Files to READ (reference only, no modification):**
| File | Purpose |
|------|---------|
| `backend/app/services/state_machine.py` | `execute_status_transition()` -- call as-is |
| `backend/app/services/notification_service.py` | `notify_order_status_change()` -- call as-is |
| `backend/app/websocket.py` | `manager.notify_order_update()` -- call as-is |
| `backend/app/models/order.py` | Order model, OrderStatus enum -- reference only |

### Backend Endpoint Implementation Pattern

Follow the existing pattern from `submit_payment` and `complete_order` endpoints:

```python
@router.post("/orders/{order_id}/cancel", response_model=OrderResponse)
async def cancel_order(
    order_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # 1. Load order with selectinload for customer/service relationships
    # 2. Validate order exists -> 404
    # 3. Validate current_user.id == order.customer_id -> 403 "You can only cancel your own orders"
    # 4. Validate order.status == OrderStatus.PENDING -> 400 "Only pending orders can be cancelled"
    # 5. Save IDs to local vars BEFORE any state changes (MissingGreenlet prevention):
    #    ws_customer_id = str(order.customer_id)
    #    ws_booster_id = str(order.booster_id) if order.booster_id else None
    #    ws_order_id = str(order.id)
    #    ws_order_number = order.order_number
    # 6. execute_status_transition(db, order, CANCELLED, CUSTOMER, current_user.id)
    # 7. await notify_order_status_change(db, order, OrderStatus.PENDING, OrderStatus.CANCELLED)
    #    ^^ BEFORE commit -- creates DB notification records via flush()
    # 8. await db.commit()
    # 9. try:
    #      order_data = {"id": ws_order_id, "order_number": ws_order_number, "status": "cancelled"}
    #      await manager.notify_order_update(order_data, ws_customer_id, ws_booster_id)
    #    except Exception: pass  # fire-and-forget
    # 10. await db.refresh(order)  -- reload for response serialization
    # 11. Return order
```

### Frontend Cancel Button Pattern

Place the cancel button in the `pending` status section of `OrderLookup.tsx` (around line 342-460 where status-specific UI is rendered). Use the existing button styling patterns:

```tsx
// Cancel mutation
const cancelOrderMutation = useMutation({
  mutationFn: () => ordersApi.cancel(order.id),
  onSuccess: () => {
    queryClient.invalidateQueries({ queryKey: ['order'] })
    // Re-lookup the order to refresh state
    lookupOrder.mutate(order.order_number)
    toast.success('Order cancelled successfully')
  },
  onError: (error) => {
    toast.error(error.response?.data?.detail || 'Failed to cancel order')
  },
})
```

For the confirmation dialog, use a simple inline state-driven confirm pattern (matching the existing `showPaymentConfirm` pattern already in OrderLookup.tsx):
```tsx
const [showCancelConfirm, setShowCancelConfirm] = useState(false)
```

**Do NOT use the `ConfirmAction` component** from `frontend/src/components/admin/shared/ConfirmAction.tsx` -- that component is architecturally scoped to admin pages and uses portal rendering/scroll locking designed for the admin layout. Customer-facing pages use inline confirmation patterns as established in OrderLookup.tsx.

### Frontend ordersApi Addition

```typescript
// Add to ordersApi in frontend/src/services/api/orders.ts
cancel: (id: string) => api.post(`/orders/${id}/cancel`),
```

### TanStack Query Invalidation

On cancel success, invalidate:
- `['order']` -- the current order query in OrderLookup
- The mutation's `onSuccess` should re-trigger the order lookup to refresh the displayed state

### Testing Pattern

Create a dedicated `backend/tests/test_cancel_order.py` file (do NOT add to `test_state_machine.py` -- these are API-level tests, not service-layer state machine tests).

Follow `test_state_machine.py` patterns:
- Copy the `_create_order_in_db()` helper into the new test file (or import from a shared fixture)
- `pytestmark = pytest.mark.asyncio(loop_scope="session")`
- Save `order.id` to local var before `db_session.commit()`
- Use `customer_client` fixture for customer-authenticated requests
- Use `assert resp.status_code == ...` for API-layer tests
- Mock `manager` and `notify_order_status_change` for side-effect verification: `from unittest.mock import patch, AsyncMock`
- Available fixtures from conftest.py: `customer_user`, `booster_user`, `admin_user`, `test_service`, `db_session`, `customer_client`, `admin_client`

### References

- [Source: backend/app/models/order.py] OrderStatus enum (line 33), CANCELLED value (line 39), verification_code column (String(20), unique, NOT nullable), cancellation_dm_sent column (line 176)
- [Source: backend/app/services/state_machine.py] ALLOWED_STATUS_TRANSITIONS (line 20): PENDING->CANCELLED allowed, execute_status_transition (line 101)
- [Source: backend/app/services/notification_service.py] STATUS_MESSAGES[CANCELLED] with ORDER_CANCELLED type, notify_order_status_change(db, order, old_status, new_status) -- 4 positional args required, call BEFORE commit
- [Source: backend/app/websocket.py] manager.notify_order_update() (line 96), message format {"type": "order_update", "data": {...}}
- [Source: backend/app/routers/orders.py] submit_payment endpoint pattern, mark_cancellation_dm_sent bot endpoint, no existing customer cancel route
- [Source: frontend/src/pages/OrderLookup.tsx] Status-specific UI sections (lines 342-460), showPaymentConfirm state pattern, statusConfig includes 'cancelled' display
- [Source: frontend/src/services/api/orders.ts] ordersApi object, no cancel method, Order type includes 'cancelled' status
- [Source: backend/tests/test_state_machine.py] _create_order_in_db helper, class-based test organization, pytest fixtures (customer_client, admin_client, db_session)
- [Source: _bmad-output/planning-artifacts/epics.md] Story 2.8 acceptance criteria, Epic 2 cross-story context
- [Source: _bmad-output/planning-artifacts/architecture.md] Hard constraints, API naming conventions, error handling patterns

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6

### Debug Log References
No debug issues encountered. All implementations succeeded on first attempt.

### Completion Notes List
- Task 1: Added `POST /orders/{order_id}/cancel` endpoint to `backend/app/routers/orders.py`. Validates ownership (403), PENDING-only status (400), uses `execute_status_transition` for state machine, `notify_order_status_change` before commit for DB notifications, fire-and-forget WebSocket after commit. Follows MissingGreenlet prevention pattern.
- Task 2: Added cancel button UI in `OrderLookup.tsx` with inline confirmation dialog (matching `showPaymentConfirm` pattern). Cancel button visible in all PENDING sub-states. Added red-tinted "Order Cancelled" status block. Uses Sonner toast for success/error feedback. Added `cancel` method to `ordersApi`.
- Task 3: Created `backend/tests/test_cancel_order.py` with 10 tests covering all acceptance criteria — cancel pending (200), reject non-pending statuses (400), non-owner rejection (403), verification code preserved, transition history with ActorType.CUSTOMER, WebSocket notification triggered, cancel with payment_submitted_at. All 10 tests pass.
- Task 4: Created `frontend/tests/cancel-order.spec.ts` with 3 Playwright E2E tests — cancel button visibility on PENDING, hidden on non-PENDING, full cancel flow with confirmation dialog.

### File List
**Created:**
- `backend/tests/test_cancel_order.py` — 10 backend API tests for cancel order endpoint
- `frontend/tests/cancel-order.spec.ts` — 3 Playwright E2E tests for cancel UI flow

**Modified:**
- `backend/app/routers/orders.py` — Added `notify_order_status_change` import, added `POST /orders/{order_id}/cancel` endpoint
- `frontend/src/services/api/orders.ts` — Added `cancel` method to `ordersApi`
- `frontend/src/pages/OrderLookup.tsx` — Added `toast` import, `showCancelConfirm` state, `cancelOrderMutation`, cancel button with confirmation dialog, cancelled status message block

## Change Log
- 2026-03-01: Implemented Story 2.8 — Cancel Pending Orders. Added backend cancel endpoint, frontend cancel button with confirmation dialog, 10 backend tests (all passing), 3 frontend E2E tests.
- 2026-03-01: Code review (AI) — Fixed 5 issues: replaced silent `except: pass` with logging (H1), added `notify_order_status_change` mock assertions for AC #2 verification (H2), added 404 test for nonexistent order (M1), replaced duplicated `_utc_now_naive` with import (M2), fixed misleading test name `test_non_owner_cannot_cancel` → `test_different_user_cannot_cancel` (M3). Test count: 11 backend tests.
