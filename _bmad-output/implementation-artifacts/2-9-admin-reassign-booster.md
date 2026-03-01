# Story 2.9: Admin Reassign Booster

Status: done

## Story

As an admin,
I want to reassign an order to a different booster at any point before completion,
so that I can handle booster unavailability or performance issues.

## Acceptance Criteria

1. **Given** an admin views an order in CONFIRMED, ROLLING, or IN_PROGRESS status (i.e., a booster is assigned and order is not terminal)
   **When** they click "Reassign Booster"
   **Then** a booster selection interface is presented showing available boosters with their Discord usernames and current workload

2. **Given** an admin selects a new booster and provides a mandatory reason
   **When** the reassignment is confirmed
   **Then** the previous booster is notified of the reassignment via all notification channels
   **And** the new booster is notified of the assignment with order details
   **And** the order status resets to CONFIRMED (booster assigned, work not yet started)
   **And** the order's progress tracking (current_step, started_at) is cleared
   **And** the reassignment is recorded in both OrderTransitionHistory and AuditLog with reason

3. **Given** an admin attempts to reassign a COMPLETED, CANCELLED, or PENDING order
   **When** the action is attempted
   **Then** the system rejects the action with a 400 error explaining the order cannot be reassigned in its current state

4. **Given** an order is reassigned
   **When** the customer views the order
   **Then** they see the updated booster assignment
   **And** the LiveTracker reflects the reassignment via WebSocket `order_update` in real-time

## AC-to-System Mapping

The epics use terms (ASSIGNED, PREPARING, FINAL_STAGE) that don't map 1:1 to actual enums:

| Epic Term | Actual System Concept |
|-----------|----------------------|
| ASSIGNED | `OrderStatus.CONFIRMED` with `order.booster_id` set |
| PREPARING | `BoostStep.PREPARING` (sub-step within IN_PROGRESS) |
| IN_PROGRESS | `OrderStatus.IN_PROGRESS` |
| FINAL_STAGE | `BoostStep.FINAL_STAGE` (sub-step within IN_PROGRESS) |
| "resets to ASSIGNED" | Reset `OrderStatus` to `CONFIRMED`, clear `current_step` to `None` |

## Tasks / Subtasks

- [x] Task 1: Alembic migration — add `REASSIGNED` to `orderboosterstatus` PG enum + `ORDER_REASSIGNED` to `auditaction` PG enum (AC: #2)
  - [x] 1.1 Create migration `017_add_reassignment_enums`
  - [x] 1.2 Use `ALTER TYPE orderboosterstatus ADD VALUE 'reassigned'` (lowercase, matching existing pattern)
  - [x] 1.3 Use `ALTER TYPE auditaction ADD VALUE 'order_reassigned'` (snake_case, matching existing pattern)
  - [x] 1.4 Downgrade: PostgreSQL cannot remove enum values — downgrade should be a no-op with comment explaining why
  - [x] 1.5 Keep revision ID <= 32 chars (varchar(32) constraint on `alembic_version.version_num`)

- [x] Task 2: Add `REASSIGNED` to Python `OrderBoosterStatus` enum + `ORDER_REASSIGNED` to `AuditAction` enum (AC: #2)
  - [x] 2.1 In `backend/app/models/order.py`: add `REASSIGNED = "reassigned"` to `OrderBoosterStatus` after DECLINED
  - [x] 2.2 In `backend/app/models/audit.py`: add `ORDER_REASSIGNED = "order_reassigned"` to `AuditAction` in the Order actions section

- [x] Task 3: Add `ReassignBoosterRequest` schema (AC: #2)
  - [x] 3.1 In `backend/app/schemas/order.py`: add `ReassignBoosterRequest` with `new_booster_id: UUID` and `reason: str = Field(..., min_length=1, max_length=500)`

- [x] Task 4: Create `POST /admin/orders/{order_id}/reassign` endpoint (AC: #1, #2, #3, #4)
  - [x] 4.1 Add route in `backend/app/routers/admin.py`
  - [x] 4.2 Add imports: `from app.schemas.order import ReassignBoosterRequest`
  - [x] 4.3 Signature: `async def reassign_booster(order_id: UUID, data: ReassignBoosterRequest, request: Request, db: AsyncSession = Depends(get_db), admin: User = Depends(get_admin_user))`
  - [x] 4.4 Load order with `selectinload(Order.customer)`, `selectinload(Order.service)`, `selectinload(Order.order_boosters)`
  - [x] 4.5 Validate order exists -> 404
  - [x] 4.6 Validate order.status in [CONFIRMED, ROLLING, IN_PROGRESS] -> 400 "Cannot reassign order in {status} status. Only CONFIRMED, ROLLING, or IN_PROGRESS orders can be reassigned."
  - [x] 4.7 Validate order.booster_id is not None -> 400 "No booster assigned to this order"
  - [x] 4.8 Load new booster by `data.new_booster_id` -> 404 "Booster not found"
  - [x] 4.9 Validate new booster role is BOOSTER or ADMIN -> 400 "User is not a booster"
  - [x] 4.10 Validate `data.new_booster_id != order.booster_id` -> 400 "Cannot reassign to the same booster"
  - [x] 4.11 Save to local vars BEFORE any mutations (MissingGreenlet prevention):
    - `old_booster_id = str(order.booster_id)`
    - `old_booster_username = None` (query old booster for username if needed for notifications)
    - `ws_customer_id = str(order.customer_id)`
    - `ws_order_id = str(order.id)`
    - `ws_order_number = order.order_number`
    - `original_status = order.status`
  - [x] 4.12 Update `order.booster_id = data.new_booster_id`
  - [x] 4.13 Find existing lead OrderBooster for this order (where booster_id == old booster AND role == LEAD) and set `status = OrderBoosterStatus.REASSIGNED`
  - [x] 4.14 Create new OrderBooster: `order_id=order.id, booster_id=data.new_booster_id, role=BoosterRole.LEAD, status=OrderBoosterStatus.ACTIVE, invited_at=_utc_now_naive(), accepted_at=_utc_now_naive()`
  - [x] 4.15 Handle status reset based on original status:
    - If `CONFIRMED`: No status change needed (already in correct state)
    - If `ROLLING`: Transition ROLLING -> CONFIRMED (valid transition, no override needed). Clear `order.roll_ends_at = None`, `order.roll_winner_id = None`, `order.roll_count = 0`
    - If `IN_PROGRESS`: Override transition IN_PROGRESS -> CONFIRMED via `execute_status_transition(db, order, OrderStatus.CONFIRMED, ActorType.ADMIN, admin.id, reason=f"Reassigned booster: {data.reason}", is_override=True)`. Clear `order.current_step = None`, `order.step_updated_at = None`, `order.started_at = None`
  - [x] 4.16 If status was CONFIRMED (no transition executed above), record a manual transition history entry via `record_transition(db, order.id, TransitionType.STATUS, "confirmed", "confirmed", ActorType.ADMIN, admin.id, reason=f"Booster reassigned: {data.reason}")` — so the reassignment appears in history even without a status change
  - [x] 4.17 Create audit log: `log_order_event(db, AuditAction.ORDER_REASSIGNED, order, admin, details={"old_booster_id": old_booster_id, "new_booster_id": str(data.new_booster_id), "reason": data.reason, "original_status": original_status.value, "admin_username": admin.discord_username}, ip_address=request.client.host if request.client else None)`
  - [x] 4.18 Call `await notify_order_status_change(db, order, original_status, OrderStatus.CONFIRMED)` BEFORE commit if status actually changed (creates DB notification records via flush). Skip if status was already CONFIRMED.
  - [x] 4.19 `await db.commit()`
  - [x] 4.20 Fire-and-forget WebSocket (try/except):
    - `order_data = {"id": ws_order_id, "order_number": ws_order_number, "status": "confirmed", "booster_id": str(data.new_booster_id)}`
    - `await manager.notify_order_update(order_data, ws_customer_id, str(data.new_booster_id))` — notifies customer + new booster + admin broadcast
    - `await manager.send_personal({"type": "order_update", "data": {**order_data, "reassigned": True}}, old_booster_id)` — separately notify old booster
  - [x] 4.21 `await db.refresh(order, attribute_names=["customer", "service", "order_boosters"])`
  - [x] 4.22 Return `OrderDetailResponse.model_validate(order)`

- [x] Task 5: Add `reassignBooster` to admin API client (AC: #1)
  - [x] 5.1 In `frontend/src/services/api/admin.ts`: add `reassignBooster(orderId: string, newBoosterId: string, reason: string)` -> POST `/admin/orders/${orderId}/reassign` with body `{ new_booster_id: newBoosterId, reason }`

- [x] Task 6: Add "Reassign Booster" UI to OrderDetail.tsx (AC: #1, #4)
  - [x] 6.1 Add `showReassignForm` state (boolean)
  - [x] 6.2 Add `reassignReason` state (string)
  - [x] 6.3 Add "Reassign Booster" button next to existing "Assign Booster" button — visible only when `order.booster_id` is set AND status is CONFIRMED, ROLLING, or IN_PROGRESS
  - [x] 6.4 Clicking opens a modal/panel with:
    - Booster selection dropdown (reuse existing booster list query `['admin-boosters']`)
    - Filter out current booster from selection list
    - Mandatory reason textarea (min 1 char, max 500)
    - "Confirm Reassignment" and "Cancel" buttons
  - [x] 6.5 Add `reassignBoosterMutation` using `useMutation`:
    - mutationFn: `adminApi.reassignBooster(orderId, selectedBoosterId, reason)`
    - onSuccess: invalidate `['admin-orders']`, `['admin-stats']`, `['order-history', orderId]`, `['admin-booster-earnings']`. Show Sonner success toast. Close modal.
    - onError: show Sonner error toast with `error.response?.data?.detail`
  - [x] 6.6 Show warning text in modal: "This will reset the order to CONFIRMED status and notify both boosters."

- [x] Task 7: Backend tests (AC: #1, #2, #3, #4)
  - [x] 7.1 Test: admin reassigns CONFIRMED order -> 200, booster_id updated, old OrderBooster status=REASSIGNED, new OrderBooster created with status=ACTIVE
  - [x] 7.2 Test: admin reassigns IN_PROGRESS order -> 200, status reset to CONFIRMED, current_step cleared, started_at cleared
  - [x] 7.3 Test: admin reassigns ROLLING order -> 200, status reset to CONFIRMED, roll_ends_at cleared
  - [x] 7.4 Test: admin reassigns COMPLETED order -> 400 rejected
  - [x] 7.5 Test: admin reassigns CANCELLED order -> 400 rejected
  - [x] 7.6 Test: admin reassigns PENDING order -> 400 rejected
  - [x] 7.7 Test: non-admin tries to reassign -> 403
  - [x] 7.8 Test: reassign to same booster -> 400 rejected
  - [x] 7.9 Test: reassign to non-existent booster -> 404
  - [x] 7.10 Test: reassign to non-booster user -> 400 rejected
  - [x] 7.11 Test: audit log records ORDER_REASSIGNED with old/new booster IDs and reason
  - [x] 7.12 Test: OrderTransitionHistory records the reassignment
  - [x] 7.13 Test: WebSocket notification sent to old booster, new booster, and customer (mock manager)
  - [x] 7.14 Test: reassign order with no booster assigned -> 400 rejected

- [x] Task 8: Frontend E2E test (AC: #1, #3)
  - [x] 8.1 Test: reassign button visible on CONFIRMED order with booster assigned
  - [x] 8.2 Test: reassign button NOT visible on COMPLETED/CANCELLED/PENDING orders
  - [x] 8.3 Test: reassign flow with booster selection and reason input

## Dev Notes

### Critical Architecture Constraints

- **Stack is fixed**: React 19 / FastAPI 0.128 / SQLAlchemy 2.0 / PostgreSQL 15 / asyncpg
- **Frontend is SPA**: No SSR. TanStack Query for all server state. Sonner for toasts.
- **Auth**: Discord OAuth + JWT. Admin endpoints use `get_admin_user` dependency.
- **Naive UTC datetimes**: All timestamps MUST use `_utc_now_naive()` from `backend/app/models/order.py`. asyncpg rejects tz-aware datetimes.
- **WebSocket fire-and-forget**: All WebSocket calls MUST be in try/except after commit. Never fail the primary request.
- **MissingGreenlet prevention**: Save `customer_id`, `booster_id`, `order_number` to local vars BEFORE commit/refresh when needed for post-commit operations.
- **Alembic revision ID <= 32 chars**: The `alembic_version.version_num` column is `varchar(32)`. Keep auto-generated revision IDs or use short manual IDs.
- **Dual-write pattern**: When changing booster assignment, update BOTH `Order.booster_id` (legacy single-booster reference) AND `OrderBooster` table (modern multi-booster junction).

### Status Reset Behavior

The AC says "order status resets to ASSIGNED." There is no `ASSIGNED` status in `OrderStatus`. The actual mapping:

| Original Status | Reset Behavior |
|----------------|----------------|
| CONFIRMED | No status change. Booster swap only. |
| ROLLING | Transition to CONFIRMED (valid in ALLOWED_STATUS_TRANSITIONS). Clear roll state (`roll_ends_at`, `roll_winner_id`, `roll_count`). |
| IN_PROGRESS | Override transition to CONFIRMED via `execute_status_transition(..., is_override=True)`. Clear progress state (`current_step`, `step_updated_at`, `started_at`). |

The `is_override=True` flag is necessary for IN_PROGRESS -> CONFIRMED because `ALLOWED_STATUS_TRANSITIONS` only permits IN_PROGRESS -> [COMPLETED, CANCELLED]. Override bypasses validation and records `is_override=True` in `OrderTransitionHistory` for audit.

### Enum Migration Strategy

Both `AuditAction` and `OrderBoosterStatus` are PostgreSQL ENUM types (not VARCHAR). Adding new values requires an Alembic migration:

```python
# In upgrade():
op.execute("ALTER TYPE orderboosterstatus ADD VALUE 'reassigned'")
op.execute("ALTER TYPE auditaction ADD VALUE 'order_reassigned'")
```

PostgreSQL cannot remove enum values, so downgrade is a no-op:
```python
# In downgrade():
# PostgreSQL does not support removing values from enum types.
# The 'reassigned' and 'order_reassigned' values will remain but are unused.
pass
```

**Existing enum value pattern**: All `OrderBoosterStatus` values are lowercase (`invited`, `accepted`, `active`, `completed`, `declined`). All `AuditAction` values are snake_case (`user_login`, `order_assigned`). Follow these patterns.

### Existing Assignment Pattern (from `POST /admin/orders/{order_id}/assign`)

The current assign endpoint (admin.py lines 119-185) does:
1. Validates order and booster exist
2. Sets `order.booster_id = booster_id`
3. Creates `OrderBooster(order_id, booster_id, role=LEAD, status=ACTIVE, invited_at=now, accepted_at=now)`
4. For single-booster: transitions to IN_PROGRESS via `execute_status_transition()`
5. Notifies via WebSocket

The reassign endpoint follows the same pattern but additionally:
- Marks the OLD OrderBooster as REASSIGNED
- Resets status (if needed) instead of advancing it
- Records a detailed audit log entry
- Notifies the OLD booster of removal

### Notification Strategy

Three parties need notification:

1. **Old booster** — notified of removal:
   - DB notification: "You have been reassigned from order {order_number}"
   - WebSocket personal message: `{"type": "order_update", "data": {..., "reassigned": true}}`
   - Discord DM (via existing `send_discord_notification` pattern)

2. **New booster** — notified of assignment:
   - Reuse existing `notify_booster_assigned(db, order, new_booster_name)` from `notification_service.py` lines 258-335
   - WebSocket via `manager.notify_order_update()`

3. **Customer** — notified of reassignment:
   - Call `notify_order_status_change(db, order, original_status, OrderStatus.CONFIRMED)` only if status actually changed
   - WebSocket via `manager.notify_order_update()` for real-time LiveTracker update

**Notification timing**: DB notifications BEFORE commit (they use `db.flush()`). WebSocket AFTER commit (fire-and-forget).

### Multi-Booster Considerations

This story focuses on **single-booster (lead) reassignment**. For multi-booster orders:
- The endpoint changes the LEAD booster (`Order.booster_id` and the OrderBooster with `role=LEAD`)
- Non-lead team members remain unchanged
- If the order has `required_boosters > 1` and assembly_status is ASSEMBLING/READY, the lead reassignment does not affect the assembly state of other slots
- Team member replacement (non-lead) is a separate feature and not in scope for this story

### OrderBooster Record Handling

On reassignment:
1. **Find old lead**: `SELECT * FROM order_boosters WHERE order_id = :oid AND booster_id = :old_bid AND role = 'lead'`
2. **Update old record**: Set `status = 'reassigned'`. Do NOT delete — preserves audit history.
3. **Create new record**: `OrderBooster(order_id, booster_id=new_bid, role=LEAD, status=ACTIVE, invited_at=now, accepted_at=now)`

The unique constraint on `(order_id, booster_id)` means if the new booster was previously assigned and reassigned from this order, we'd hit a conflict. Handle by checking for an existing REASSIGNED record for the new booster and updating it back to ACTIVE instead of creating a new one.

### Project Structure Notes

**Files to CREATE:**

| File | Purpose |
|------|---------|
| `backend/alembic/versions/017_add_reassign_enums.py` | Migration to add REASSIGNED + ORDER_REASSIGNED enum values |
| `backend/tests/test_reassign_booster.py` | Dedicated reassign booster test suite (14 tests, API-level) |
| `frontend/tests/reassign-booster.spec.ts` | Playwright E2E tests for reassign UI flow |

**Files to MODIFY:**

| File | Change |
|------|--------|
| `backend/app/models/order.py` | Add `REASSIGNED = "reassigned"` to `OrderBoosterStatus` |
| `backend/app/models/audit.py` | Add `ORDER_REASSIGNED = "order_reassigned"` to `AuditAction` |
| `backend/app/schemas/order.py` | Add `ReassignBoosterRequest` schema class |
| `backend/app/routers/admin.py` | Add `POST /admin/orders/{order_id}/reassign` endpoint + imports |
| `frontend/src/services/api/admin.ts` | Add `reassignBooster()` method |
| `frontend/src/pages/admin/OrderDetail.tsx` | Add reassign button, modal, mutation, query invalidation |

**Files to READ (reference only, no modification):**

| File | Purpose |
|------|---------|
| `backend/app/services/state_machine.py` | `execute_status_transition()`, `record_transition()` — call as-is |
| `backend/app/services/notification_service.py` | `notify_order_status_change()`, `notify_booster_assigned()` — call as-is |
| `backend/app/services/audit_service.py` | `log_order_event()` — call as-is |
| `backend/app/websocket.py` | `manager.notify_order_update()`, `manager.send_personal()` — call as-is |
| `backend/app/services/assembly_service.py` | Reference for multi-booster patterns |

### Backend Endpoint Pattern

Follow the existing `override_order_status` endpoint pattern (admin.py lines 1146-1221):

```python
@router.post("/admin/orders/{order_id}/reassign", response_model=OrderDetailResponse)
async def reassign_booster(
    order_id: UUID,
    data: ReassignBoosterRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(get_admin_user),
):
    # 1. Load order with selectinload for customer, service, order_boosters
    # 2. Validate order exists -> 404
    # 3. Validate status in [CONFIRMED, ROLLING, IN_PROGRESS] -> 400
    # 4. Validate order.booster_id is not None -> 400
    # 5. Load new booster -> 404
    # 6. Validate new booster role -> 400
    # 7. Validate not same booster -> 400
    # 8. Save old IDs to local vars (MissingGreenlet prevention)
    # 9. Update Order.booster_id
    # 10. Mark old OrderBooster as REASSIGNED (or update existing if re-assigning previous booster)
    # 11. Create/update new OrderBooster with ACTIVE status
    # 12. Handle status reset + clear progress state based on original status
    # 13. Record transition history (even for CONFIRMED->CONFIRMED swaps)
    # 14. Create audit log entry
    # 15. Notifications before commit (DB records via flush)
    # 16. db.commit()
    # 17. WebSocket fire-and-forget after commit (all 3 parties)
    # 18. db.refresh(order)
    # 19. Return OrderDetailResponse
```

### Frontend Reassign Modal Pattern

Extend the existing `showAssignForm` pattern in `OrderDetail.tsx`:

```tsx
// New state
const [showReassignForm, setShowReassignForm] = useState(false)
const [reassignBoosterId, setReassignBoosterId] = useState('')
const [reassignReason, setReassignReason] = useState('')

// Mutation
const reassignBoosterMutation = useMutation({
  mutationFn: () => adminApi.reassignBooster(orderId, reassignBoosterId, reassignReason),
  onSuccess: () => {
    queryClient.invalidateQueries({ queryKey: ['admin-orders'] })
    queryClient.invalidateQueries({ queryKey: ['admin-stats'] })
    queryClient.invalidateQueries({ queryKey: ['order-history', orderId] })
    queryClient.invalidateQueries({ queryKey: ['admin-booster-earnings'] })
    toast.success('Booster reassigned successfully')
    setShowReassignForm(false)
    setReassignReason('')
  },
  onError: (error: any) => {
    toast.error(error.response?.data?.detail || 'Failed to reassign booster')
  },
})
```

The modal should filter the booster list to exclude the currently assigned booster using the existing `boosters` query data.

### Testing Pattern

Create `backend/tests/test_reassign_booster.py` following the `test_cancel_order.py` pattern:

- `pytestmark = pytest.mark.asyncio(loop_scope="session")`
- Use `admin_client` fixture for admin-authenticated requests
- Use `customer_client` fixture for non-admin rejection tests
- Create test orders using `_create_order_in_db()` helper (copy from test_cancel_order.py or shared fixtures)
- Create test booster users for reassignment targets
- Mock `manager` for WebSocket verification: `from unittest.mock import patch, AsyncMock`
- Mock `notify_order_status_change` and `notify_booster_assigned` for notification verification
- Available fixtures from conftest.py: `customer_user`, `booster_user`, `admin_user`, `test_service`, `db_session`, `customer_client`, `admin_client`

### References

- [Source: backend/app/models/order.py] OrderStatus enum (line 33), OrderBoosterStatus enum (lines 74-80), Order.booster_id (lines 114-116), OrderBooster model (lines 237-287), OrderTransitionHistory model (lines 314-351)
- [Source: backend/app/services/state_machine.py] ALLOWED_STATUS_TRANSITIONS (line 20): IN_PROGRESS->CONFIRMED NOT allowed (needs override), ROLLING->CONFIRMED IS allowed. execute_status_transition (line 101), record_transition (line 75)
- [Source: backend/app/services/notification_service.py] notify_order_status_change(db, order, old_status, new_status) — 4 positional args, call BEFORE commit. notify_booster_assigned(db, order, booster_name) — for new booster notification
- [Source: backend/app/services/audit_service.py] log_order_event(db, action, order, user, details, ip_address) — creates AuditLog entry
- [Source: backend/app/models/audit.py] AuditAction enum (line 13), action column is Enum(AuditAction) PG type (line 83)
- [Source: backend/app/routers/admin.py] assign_booster endpoint (lines 119-185) — dual-write pattern for Order.booster_id + OrderBooster, override_order_status endpoint (lines 1146-1221) — audit + override pattern
- [Source: backend/app/websocket.py] manager.notify_order_update() (line 96), manager.send_personal() — for notifying old booster separately
- [Source: backend/app/schemas/order.py] OverrideStatusRequest (lines 91-106) — follow this pattern for ReassignBoosterRequest, OrderDetailResponse (lines 187-193)
- [Source: frontend/src/pages/admin/OrderDetail.tsx] showAssignForm pattern, assignBoosterMutation, overrideStatusMutation, booster query ['admin-boosters']
- [Source: frontend/src/services/api/admin.ts] assignBooster(), overrideOrderStatus() — follow these patterns
- [Source: backend/tests/test_cancel_order.py] Test patterns: pytestmark, _create_order_in_db helper, mock manager, admin_client/customer_client fixtures
- [Source: _bmad-output/planning-artifacts/epics.md] Story 2.9 AC (lines 969-996), Epic 2 cross-story context
- [Source: _bmad-output/planning-artifacts/architecture.md] Hard constraints (lines 76-88), API naming (lines 306-310), error handling (lines 237-240)

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

- Session 1: Initial implementation of all 8 tasks, 6/14 backend tests failing (MissingGreenlet)
- Session 2 (continuation): Fixed remaining test failures, rewrote Playwright E2E tests

### Completion Notes List

1. **MissingGreenlet on response serialization** — `db.refresh(order)` doesn't deep-load nested relationships (`service.options`, `order_boosters[].booster`). Fixed by replacing with a full re-query using chained `selectinload`.
2. **New OrderBooster missing from response** — `db.add(new_ob)` adds to session but NOT to parent's relationship collection. Fixed by using `order.order_boosters.append(new_ob)` which adds to both collection and session.
3. **Playwright blank page** — `AdminStatsBar` crashed on undefined `total_gold_earned` field. Fixed mock stats fields to match component expectations. Added catch-all API route to prevent CORS errors from unmocked endpoints hitting production API.
4. **Re-assignment of previously reassigned booster** — Handled unique constraint `(order_id, booster_id)` by checking for existing REASSIGNED record and reactivating it instead of creating a duplicate.
5. **No regressions** — Full regression suite (320 tests) confirmed all 14 reassign tests pass with no new failures.

### Code Review (AI) — 2026-03-02

**Reviewer:** Claude Opus 4.6 (adversarial code review)

**Findings (9 total):** 3 HIGH, 3 MEDIUM, 3 LOW — all HIGH/MEDIUM fixed automatically.

**Fixes Applied:**
- H1: Removed dead write `order.roll_count = 0` (not a DB column)
- H2: Moved inline `log_order_event` import to top-level (also cleaned 2nd inline import in override_status)
- H3: Added test `test_reassign_to_previously_reassigned_booster_reactivates` (15th test)
- M1: Removed redundant `current_step=None` / `started_at=None` clearing (already handled by state machine `is_override=True`)
- M2: Added `roll_ends_at is None` assertion to ROLLING reassignment test
- L3: Removed dead write `order.roll_count = 3` in test

**Not Fixed (out of scope):**
- M3: Customer gets "booster assigned" notification instead of "booster reassigned" — requires new notification type

### Change Log

| Change | Reason |
|--------|--------|
| `db.add(new_ob)` → `order.order_boosters.append(new_ob)` | SQLAlchemy collection not updated by `db.add()` alone |
| `db.refresh(order)` → full re-query with selectinload | Deep nested relationships not loaded by refresh |
| Playwright tests rewritten with catch-all route + correct mocks | CORS errors + wrong field names crashed admin page |
| Removed `order.roll_count = 0` dead write | `roll_count` not a DB column; computed in serialization |
| Moved inline `log_order_event` import to top-level | Consistency with all other imports in admin.py |
| Removed redundant `current_step`/`started_at` clearing | Already handled by `execute_status_transition(is_override=True)` |
| Added re-assignment reactivation test | Unique constraint edge case had no test coverage |
| Added `roll_ends_at` assertion to ROLLING test | Verify roll state cleanup on reassignment |

### File List

**Files Created:**

| File | Purpose |
|------|---------|
| `backend/alembic/versions/017_add_reassign_enums.py` | Migration: add 'reassigned' to orderboosterstatus, 'order_reassigned' to auditaction |
| `backend/tests/test_reassign_booster.py` | 15 API-level backend tests for reassign booster endpoint |
| `frontend/tests/reassign-booster.spec.ts` | 3 Playwright E2E tests for reassign booster UI flow |

**Files Modified:**

| File | Change |
|------|--------|
| `backend/app/models/order.py` | Added `REASSIGNED = "reassigned"` to `OrderBoosterStatus` |
| `backend/app/models/audit.py` | Added `ORDER_REASSIGNED = "order_reassigned"` to `AuditAction` |
| `backend/app/schemas/order.py` | Added `ReassignBoosterRequest` Pydantic schema |
| `backend/app/routers/admin.py` | Added `POST /admin/orders/{order_id}/reassign` endpoint (~120 lines) |
| `frontend/src/services/api/admin.ts` | Added `reassignBooster()` API method |
| `frontend/src/pages/admin/OrderDetail.tsx` | Added reassign button, modal form, mutation, query invalidation |
