# Story 3.3: Accept or Decline Assigned Orders

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a booster,
I want to accept or decline assigned orders,
so that I only take on work I can commit to completing.

## Acceptance Criteria

1. **Given** a booster has been assigned an order (won the roll)
   **When** they receive the assignment notification
   **Then** the notification includes full order details: service type, character info, expected duration, and payout amount

2. **Given** a booster reviews an assigned order
   **When** they click "Accept"
   **Then** the order transitions to IN_PROGRESS status (first tracking step is "Preparing")
   **And** the customer is notified that a booster has been assigned and started

3. **Given** a booster reviews an assigned order
   **When** they click "Decline"
   **Then** the order returns to the available queue for other boosters (CONFIRMED, booster_id cleared)
   **And** the decline is recorded in the system for performance tracking (OrderBooster.status = DECLINED)
   **And** the booster's decline rate is queryable from OrderBooster history

4. **Given** a booster does not respond to an assignment within the configured timeout (30 minutes)
   **When** the timeout expires
   **Then** the order is automatically returned to the available queue
   **And** the booster is notified of the expired assignment

## Tasks / Subtasks

- [x] Task 1: Modify `end_roll` for single-booster orders to create acceptance step (AC: #1)
  - [x] 1.1 In `backend/app/routers/orders.py` `end_roll()` (lines ~1164-1198): for `required_boosters == 1`, change flow from ROLLING -> IN_PROGRESS to ROLLING -> CONFIRMED with OrderBooster INVITED
  - [x] 1.2 Set `order.booster_id = winning_roll.booster_id` (keep assignment visible)
  - [x] 1.3 Create OrderBooster with `status=INVITED` (not ACTIVE), set `invitation_expires_at = now + 30 min`, `invited_at = now`
  - [x] 1.4 Keep `order.roll_winner_id = winning_roll.booster_id` (for tracking)
  - [x] 1.5 Set `order.status = CONFIRMED` (not IN_PROGRESS) — reuses existing ROLLING -> CONFIRMED transition
  - [x] 1.6 Clear `roll_ends_at` as before
  - [x] 1.7 Broadcast `booster_assigned` WebSocket event with assignment details

- [x] Task 2: Add web-facing accept/decline endpoints (AC: #2, #3)
  - [x] 2.1 In `backend/app/routers/orders.py`: add `POST /orders/{order_id}/accept-assignment` with `get_booster_or_admin` auth
  - [x] 2.2 Accept logic: validate caller is the assigned booster (booster_id == user.id), validate OrderBooster.status == INVITED, validate not expired
  - [x] 2.3 On accept: call `assembly_service.accept_invitation(db, order_booster)` -> transitions to ACCEPTED, then transition order to IN_PROGRESS, set OrderBooster to ACTIVE
  - [x] 2.4 On accept: lock payout amount `calculate_payout_per_booster(order.total_gold, order.required_boosters)` into OrderBooster.payout_amount
  - [x] 2.5 On accept: notify customer via `notification_service.notify_booster_assigned()` + WebSocket `order_update`
  - [x] 2.6 In `backend/app/routers/orders.py`: add `POST /orders/{order_id}/decline-assignment` with `get_booster_or_admin` auth
  - [x] 2.7 Decline logic: validate caller is the assigned booster, validate OrderBooster.status == INVITED
  - [x] 2.8 On decline: set OrderBooster.status = DECLINED, clear `order.booster_id`, clear `order.roll_winner_id`, keep order CONFIRMED (returns to queue)
  - [x] 2.9 On decline: broadcast WebSocket `order_update` so queue refreshes
  - [x] 2.10 Return response schemas with updated order state

- [x] Task 3: Add `GET /orders/assigned` endpoint for pending assignments (AC: #1)
  - [x] 3.1 In `backend/app/routers/orders.py`: add `GET /orders/assigned` with `get_booster_or_admin` auth
  - [x] 3.2 Query: orders where `booster_id == user.id` AND there exists an OrderBooster with `booster_id == user.id` AND `status == INVITED`
  - [x] 3.3 Eagerly load `Order.service` for service_name, estimated_minutes
  - [x] 3.4 Return response including: full order details, payout amount, `invitation_expires_at` for countdown
  - [x] 3.5 Place route BEFORE `/{order_id}` catch-all (same pattern as `/queue` and `/rolling/active`)

- [x] Task 4: Add assignment timeout background task (AC: #4)
  - [x] 4.1 In `backend/app/services/assembly_service.py`: add `expire_single_booster_assignments(db)` method
  - [x] 4.2 Query: OrderBoosters where `status == INVITED` AND `invitation_expires_at < now` AND the order has `required_boosters == 1`
  - [x] 4.3 For each expired: set OrderBooster.status = DECLINED, clear order.booster_id, clear order.roll_winner_id
  - [x] 4.4 Broadcast WebSocket notification to the booster: "Your assignment for order {order_number} has expired"
  - [x] 4.5 Broadcast `order_update` so the order reappears in queue
  - [x] 4.6 In `backend/app/main.py` lifespan: add periodic check (every 60 seconds) calling `expire_single_booster_assignments`
  - [x] 4.7 Alternatively: extend the existing `expire_invitation` background task if one runs already (check assembly timeout task)

- [x] Task 5: Add frontend API methods and types (AC: #1, #2, #3)
  - [x] 5.1 In `frontend/src/services/api/orders.ts`: add `AssignedOrder` interface with order details + `invitation_expires_at: string`
  - [x] 5.2 Add `getAssigned(): Promise<AssignedOrder[]>` method calling `GET /orders/assigned`
  - [x] 5.3 Add `acceptAssignment(orderId: string): Promise<void>` calling `POST /orders/{id}/accept-assignment`
  - [x] 5.4 Add `declineAssignment(orderId: string): Promise<void>` calling `POST /orders/{id}/decline-assignment`
  - [x] 5.5 Export types and methods from barrel `frontend/src/services/api.ts`

- [x] Task 6: Create AssignedPage booster page (AC: #1, #2, #3, #4)
  - [x] 6.1 Create `frontend/src/pages/booster/AssignedPage.tsx`
  - [x] 6.2 Use TanStack `useQuery` with key `['orders', 'assigned']` calling `ordersApi.getAssigned()`, refetchInterval 10s
  - [x] 6.3 Layout: two-column grid matching RollingPage/QueuePage pattern (1/3 list, 2/3 detail)
  - [x] 6.4 Each assigned order card shows: service name, payout amount (green), countdown timer to acceptance deadline, order number
  - [x] 6.5 Detail panel shows: full order info (character, realm, region, faction, gold, payout, service, notes, estimated duration)
  - [x] 6.6 Accept button: green/purple "Accept Order" button -> calls acceptAssignment mutation -> toast success -> invalidate queries
  - [x] 6.7 Decline button: red/muted "Decline" button -> confirmation dialog ("Are you sure? This will return the order to the queue.") -> calls declineAssignment mutation -> toast info -> invalidate queries
  - [x] 6.8 Countdown timer: reuse RollCountdown pattern showing time remaining until `invitation_expires_at`
  - [x] 6.9 Expired state: if `invitation_expires_at < now`, disable buttons, show "Assignment Expired"
  - [x] 6.10 Empty state: "No pending assignments. Check the queue for available orders!"

- [x] Task 7: Add route and sidebar navigation (AC: #1)
  - [x] 7.1 In `frontend/src/App.tsx`: add route `<Route path="assigned" element={<AssignedPage />} />` inside `/booster` group
  - [x] 7.2 Lazy-load: `const AssignedPage = lazy(() => import('./pages/booster/AssignedPage'))`
  - [x] 7.3 In `frontend/src/components/booster/BoosterSidebar.tsx`: add "Assigned" nav item between "Rolling" and "My Orders" with a badge showing assigned count
  - [x] 7.4 In `frontend/src/components/booster/BoosterStatsBar.tsx`: add stat card for pending assignments (amber/yellow color)

- [x] Task 8: Update WebSocket handling for assignment events (AC: #1, #4)
  - [x] 8.1 In `frontend/src/hooks/useWebSocket.ts`: ensure `booster_assigned` event invalidates `['orders', 'assigned']` query key
  - [x] 8.2 Ensure `order_update` event invalidates `['orders', 'assigned']` (already matches `['orders']` prefix)
  - [x] 8.3 Add toast notification on `booster_assigned` when `data.booster_id === userId`: "You've been assigned order {order_number}! Review and accept within 30 minutes."

- [x] Task 9: Backend tests (AC: #1, #2, #3, #4)
  - [x] 9.1 Test: `end_roll` single-booster creates OrderBooster with INVITED status (not ACTIVE)
  - [x] 9.2 Test: `end_roll` single-booster keeps order in CONFIRMED (not IN_PROGRESS)
  - [x] 9.3 Test: `POST /orders/{id}/accept-assignment` -> order transitions to IN_PROGRESS, OrderBooster to ACTIVE, payout locked
  - [x] 9.4 Test: `POST /orders/{id}/accept-assignment` by wrong booster -> 403
  - [x] 9.5 Test: `POST /orders/{id}/accept-assignment` on expired invitation -> 400
  - [x] 9.6 Test: `POST /orders/{id}/decline-assignment` -> order returns to CONFIRMED, booster_id cleared, OrderBooster DECLINED
  - [x] 9.7 Test: `POST /orders/{id}/decline-assignment` by wrong booster -> 403
  - [x] 9.8 Test: `GET /orders/assigned` returns only orders with INVITED OrderBooster for current booster
  - [x] 9.9 Test: assignment timeout expiry sets OrderBooster to DECLINED and clears booster_id
  - [x] 9.10 Test: customer cannot access accept/decline endpoints -> 403

- [x] Task 10: Frontend Playwright tests (AC: #1, #2, #3)
  - [x] 10.1 Test: AssignedPage renders assigned orders with service name, payout, countdown
  - [x] 10.2 Test: Accept button visible and enabled for active assignments
  - [x] 10.3 Test: Decline button shows confirmation dialog before action
  - [x] 10.4 Test: Empty state shown when no pending assignments
  - [x] 10.5 Test: "Assigned" appears in booster sidebar navigation
  - [x] 10.6 Test: expired assignment shows disabled buttons with "Assignment Expired" message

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
- **FOR UPDATE + joinedload incompatible**: Use separate queries when locking rows.
- **expire_on_commit=False**: Prevents MissingGreenlet on expired attribute access in async.

### Implementation Strategy

This story is a **balanced backend + frontend** feature. Backend needs modifications to the end_roll flow, new accept/decline endpoints, a timeout background task, and a new query endpoint. Frontend needs a new AssignedPage and sidebar entry.

**Key Design Decision: Reuse Existing Assembly Infrastructure**

The multi-booster assembly system already has invitation/acceptance/decline infrastructure in `assembly_service.py`. Rather than building a parallel system for single-booster, we **extend the same pattern**:

1. `end_roll` for single-booster: creates OrderBooster with `status=INVITED` (not ACTIVE)
2. Booster accepts/declines via new web endpoints that call existing `assembly_service.accept_invitation()` / `decline_invitation()`
3. Timeout uses the same `invitation_expires_at` field on OrderBooster

**Why this approach:**
- Reuses battle-tested code (assembly_service already handles accept/decline edge cases)
- OrderBooster table already tracks invitation timing, status, and payout
- Decline history is automatically captured via DECLINED OrderBooster records
- No new database tables or migrations needed for the core accept/decline flow
- Background expiry logic can extend existing `get_expired_invitations()` / `expire_invitation()`

**What Changes from Current `end_roll` (Single-Booster):**

| Aspect | Current (3.2) | New (3.3) |
|--------|---------------|-----------|
| OrderBooster.status | ACTIVE (immediate) | INVITED (pending acceptance) |
| Order.status after roll | IN_PROGRESS | CONFIRMED (awaiting acceptance) |
| OrderBooster.accepted_at | Set to now | NULL until booster accepts |
| OrderBooster.invitation_expires_at | NULL | now + 30 min |
| OrderBooster.payout_amount | Computed immediately | Computed on acceptance |
| Booster can decline? | No | Yes |
| Timeout handling | N/A | 30 min auto-expire |

**State Machine Flow (Updated for Single-Booster):**

```
Admin starts roll → Order: CONFIRMED → ROLLING

Boosters roll     → OrderRoll records created

Admin ends roll   → Winner determined (highest roll)

                     SINGLE BOOSTER (required_boosters == 1):
                     ├── Order: ROLLING → CONFIRMED (stays in queue-visible state)
                     ├── order.booster_id = winner
                     ├── order.roll_winner_id = winner
                     ├── OrderBooster created: INVITED, expires in 30 min
                     ├── WebSocket: booster_assigned notification
                     │
                     ├── Booster ACCEPTS:
                     │   ├── OrderBooster: INVITED → ACCEPTED → ACTIVE
                     │   ├── Order: CONFIRMED → IN_PROGRESS
                     │   ├── OrderBooster.payout_amount locked
                     │   ├── Customer notified
                     │   └── WebSocket: order_update
                     │
                     ├── Booster DECLINES:
                     │   ├── OrderBooster: INVITED → DECLINED
                     │   ├── order.booster_id = NULL
                     │   ├── order.roll_winner_id = NULL
                     │   ├── Order stays CONFIRMED (back in queue)
                     │   └── WebSocket: order_update
                     │
                     └── TIMEOUT (30 min):
                         ├── Same as decline
                         ├── Booster notified of expiry
                         └── Order returns to queue

                     MULTI BOOSTER (required_boosters > 1):
                     └── (unchanged — assembly flow)
```

**No New Database Migration Needed**

All required columns already exist:
- `OrderBooster.status` — has INVITED, ACCEPTED, ACTIVE, DECLINED values
- `OrderBooster.invitation_expires_at` — datetime for timeout
- `OrderBooster.invited_at` — invitation timestamp
- `OrderBooster.accepted_at` — acceptance timestamp
- `OrderBooster.payout_amount` — locked payout
- `Order.booster_id` — assigned booster
- `Order.roll_winner_id` — roll winner tracking

The only change is behavioral: `end_roll` creates OrderBooster as INVITED (not ACTIVE) for single-booster orders.

### Existing Code to Modify

**`backend/app/routers/orders.py` — `end_roll()` (~lines 1164-1198):**

Current single-booster flow (to be changed):
```python
# Current: immediately sets ACTIVE and IN_PROGRESS
order_booster = OrderBooster(
    order_id=order.id,
    booster_id=winning_roll.booster_id,
    role=BoosterRole.LEAD,
    status=OrderBoosterStatus.ACTIVE,
    invited_at=_utc_now_naive(),
    accepted_at=_utc_now_naive(),
)
# ... later ...
order.status = OrderStatus.IN_PROGRESS
```

New flow:
```python
# New: creates INVITED, stays CONFIRMED
order_booster = OrderBooster(
    order_id=order.id,
    booster_id=winning_roll.booster_id,
    role=BoosterRole.LEAD,
    status=OrderBoosterStatus.INVITED,
    invited_at=_utc_now_naive(),
    invitation_expires_at=_utc_now_naive() + timedelta(minutes=INVITATION_TIMEOUT_MINUTES),
)
# order stays CONFIRMED (not IN_PROGRESS)
order.status = OrderStatus.CONFIRMED
```

**`backend/app/services/assembly_service.py` — `accept_invitation()`:**

Already handles: validate INVITED status, check expiry, set accepted_at, call auto_transition_to_ready.

For single-booster: after acceptance, need to also transition order to IN_PROGRESS and set OrderBooster to ACTIVE (auto_transition_to_ready handles multi-booster group completion, but single-booster needs direct IN_PROGRESS transition).

**Solution**: In the new web accept endpoint, after calling `accept_invitation()`, check if `required_boosters == 1` → directly set order status to IN_PROGRESS and OrderBooster to ACTIVE + lock payout.

### Existing Code Patterns to Follow

**New endpoint pattern** (from existing `end_roll`, `get_queue_orders`):
```python
@router.post("/{order_id}/accept-assignment")
async def accept_assignment(
    order_id: UUID,
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    # Load order with FOR UPDATE (lock)
    result = await db.execute(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(404, "Order not found")
    if order.booster_id != user.id:
        raise HTTPException(403, "You are not the assigned booster")

    # Load OrderBooster separately (FOR UPDATE incompatible with joinedload)
    ob_result = await db.execute(
        select(OrderBooster).where(
            OrderBooster.order_id == order_id,
            OrderBooster.booster_id == user.id,
            OrderBooster.status == OrderBoosterStatus.INVITED,
        ).with_for_update()
    )
    order_booster = ob_result.scalar_one_or_none()
    if not order_booster:
        raise HTTPException(400, "No pending assignment found")

    # Check expiry
    if order_booster.invitation_expires_at and order_booster.invitation_expires_at < _utc_now_naive():
        raise HTTPException(400, "Assignment has expired")

    # Accept: transition states
    order_booster.status = OrderBoosterStatus.ACTIVE
    order_booster.accepted_at = _utc_now_naive()
    order_booster.payout_amount = calculate_payout_per_booster(order.total_gold, order.required_boosters)
    order.status = OrderStatus.IN_PROGRESS

    await db.flush()
    # ... notify customer, broadcast WebSocket
```

**Decline pattern:**
```python
@router.post("/{order_id}/decline-assignment")
async def decline_assignment(
    order_id: UUID,
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    # Similar locking pattern
    # Set OrderBooster.status = DECLINED
    # Clear order.booster_id, order.roll_winner_id
    # Order stays CONFIRMED -> returns to queue
    # Broadcast order_update
```

**Frontend page pattern** (from QueuePage, RollingPage):
```typescript
const { data: assignedOrders, isLoading } = useQuery({
  queryKey: ['orders', 'assigned'],
  queryFn: () => ordersApi.getAssigned(),
  refetchInterval: 10000, // 10s for responsive timeout countdown
})

const acceptMutation = useMutation({
  mutationFn: (orderId: string) => ordersApi.acceptAssignment(orderId),
  onSuccess: () => {
    queryClient.invalidateQueries({ queryKey: ['orders'] })
    toast.success('Order accepted! You can now start working.')
  },
  onError: (err) => {
    const msg = err.response?.data?.detail || 'Failed to accept'
    toast.error(msg)
  }
})
```

**Countdown timer pattern** (reuse from RollCountdown):
```tsx
// RollCountdown already handles countdown to a target datetime
// Reuse same pattern for invitation_expires_at countdown
<RollCountdown endsAt={order.invitation_expires_at} label="Accept within" />
```

### Queue Visibility Considerations

When an order is in CONFIRMED + booster_id set (pending acceptance):
- **Queue endpoint** (`GET /orders/queue`): currently returns `CONFIRMED AND booster_id IS NULL` — these orders are correctly EXCLUDED from the queue (booster_id is set)
- **If booster declines or times out**: booster_id is cleared -> order reappears in queue automatically
- **No additional filtering needed** — the existing queue query handles this correctly

### WebSocket Event Flow

**On assignment (end_roll):**
```python
# Notify the winning booster
await manager.send_personal({
    "type": "booster_assigned",
    "data": {
        "order_id": str(order.id),
        "order_number": order.order_number,
        "booster_id": str(winning_roll.booster_id),
        "service_name": order.service.name if order.service else None,
        "total_gold": order.total_gold,
        "payout_amount": calculate_payout_per_booster(order.total_gold, order.required_boosters),
        "invitation_expires_at": order_booster.invitation_expires_at.isoformat(),
    }
}, str(winning_roll.booster_id))
```

**Frontend handling:**
- `booster_assigned` event already invalidates `['orders']`, `['my-orders']`, `['rolling-orders']`, `['rolls']`
- Add `['orders', 'assigned']` to invalidation list
- Show toast: "You've been assigned order {order_number}! Accept within 30 minutes."

### Decline Rate Calculation

Rather than adding a column to User, compute decline rate on-the-fly when needed:

```python
async def get_booster_decline_rate(db: AsyncSession, booster_id: UUID) -> float:
    """Calculate decline rate from OrderBooster history."""
    total = await db.scalar(
        select(func.count()).where(
            OrderBooster.booster_id == booster_id,
            OrderBooster.status.in_([
                OrderBoosterStatus.ACCEPTED,
                OrderBoosterStatus.ACTIVE,
                OrderBoosterStatus.COMPLETED,
                OrderBoosterStatus.DECLINED,
            ])
        )
    )
    if total == 0:
        return 0.0
    declined = await db.scalar(
        select(func.count()).where(
            OrderBooster.booster_id == booster_id,
            OrderBooster.status == OrderBoosterStatus.DECLINED,
        )
    )
    return declined / total
```

This can be exposed later in story 3.7 (View Performance Metrics). For this story, we just ensure declines are properly recorded as DECLINED OrderBooster records.

### Assignment Timeout Background Task

The existing lifespan in `backend/app/main.py` already runs background tasks (SLA monitoring every 5 minutes). Add a new task for assignment expiry:

```python
async def check_expired_assignments():
    """Check for single-booster assignments that have expired."""
    async with AsyncSession(engine) as db:
        expired = await assembly_service.get_expired_invitations(db)
        for ob in expired:
            if ob.order and ob.order.required_boosters == 1:
                await assembly_service.expire_invitation(db, ob)
                ob.order.booster_id = None
                ob.order.roll_winner_id = None
                # Notify booster of expiry
                await manager.send_personal({
                    "type": "notification",
                    "data": {
                        "notification_type": "assignment_expired",
                        "title": "Assignment Expired",
                        "message": f"Your assignment for order {ob.order.order_number} has expired.",
                        "order_id": str(ob.order_id),
                    }
                }, str(ob.booster_id))
        await db.commit()
```

Run every 60 seconds (more responsive than SLA's 5-minute interval, since 30-min timeout needs reasonable precision).

**Alternatively**: The existing `get_expired_invitations()` in assembly_service already queries expired INVITED OrderBoosters. Check if there's already a background task calling it. If so, extend it to also handle single-booster clearing of booster_id/roll_winner_id.

### Project Structure Notes

**Files to MODIFY:**

| File | Change |
|------|--------|
| `backend/app/routers/orders.py` | Modify `end_roll` single-booster flow; add `POST /accept-assignment`, `POST /decline-assignment`, `GET /assigned` endpoints |
| `backend/app/main.py` | Add expired assignment check to lifespan background tasks |
| `frontend/src/services/api/orders.ts` | Add `AssignedOrder` interface, `getAssigned()`, `acceptAssignment()`, `declineAssignment()` methods |
| `frontend/src/services/api.ts` | Export new types from barrel |
| `frontend/src/App.tsx` | Add `/booster/assigned` route with lazy import |
| `frontend/src/components/booster/BoosterSidebar.tsx` | Add "Assigned" nav item between Rolling and My Orders with badge |
| `frontend/src/components/booster/BoosterStatsBar.tsx` | Add stat card for pending assignments |
| `frontend/src/hooks/useWebSocket.ts` | Add `['orders', 'assigned']` to `booster_assigned` invalidation; add assignment toast |

**Files to CREATE:**

| File | Purpose |
|------|---------|
| `frontend/src/pages/booster/AssignedPage.tsx` | Pending assignments page with accept/decline UI |
| `backend/tests/test_assignment.py` | Backend tests for accept/decline/timeout flow |
| `frontend/tests/assigned.spec.ts` | Playwright E2E tests for assignment UI |

**Files to READ (reference only):**

| File | Purpose |
|------|---------|
| `backend/app/routers/orders.py:1108-1239` | Current `end_roll` implementation (modify for single-booster) |
| `backend/app/services/assembly_service.py` | `accept_invitation()`, `decline_invitation()`, `expire_invitation()`, `INVITATION_TIMEOUT_MINUTES`, `calculate_payout_per_booster()` |
| `backend/app/routers/bot.py:1609-1687` | Existing bot-only accept/decline endpoints (pattern reference) |
| `backend/app/models/order.py:252-303` | OrderBooster model, OrderBoosterStatus enum |
| `backend/app/services/notification_service.py` | `notify_booster_assigned()` for customer notification pattern |
| `backend/app/websocket.py` | `ConnectionManager.send_personal()`, `notify_order_update()` |
| `frontend/src/pages/booster/RollingPage.tsx` | Page layout pattern, mutation/query patterns |
| `frontend/src/pages/booster/QueuePage.tsx` | Page layout pattern, two-column grid |
| `frontend/src/pages/booster/shared/RollCountdown.tsx` | Countdown timer component (reuse for acceptance timeout) |
| `frontend/src/pages/booster/shared/OrderDetailPanel.tsx` | Detail panel component (may reuse or extend) |
| `frontend/src/pages/booster/shared/boosterHelpers.ts` | `formatGold()`, `getStatusColor()` utilities |
| `backend/tests/conftest.py` | Available fixtures: `admin_client`, `booster_client`, `customer_client` |

### Testing Pattern

**Backend (`backend/tests/test_assignment.py`):**

```python
import pytest
pytestmark = pytest.mark.asyncio(loop_scope="session")
```

Key test scenarios:
1. **end_roll creates INVITED (not ACTIVE)**: Admin ends roll on single-booster order -> verify OrderBooster.status == INVITED, Order.status == CONFIRMED
2. **Accept transitions correctly**: Booster calls accept -> Order.status == IN_PROGRESS, OrderBooster.status == ACTIVE, payout_amount locked
3. **Accept by wrong booster -> 403**: Another booster cannot accept someone else's assignment
4. **Accept expired -> 400**: Booster tries to accept after invitation_expires_at
5. **Decline returns to queue**: Booster declines -> booster_id cleared, Order stays CONFIRMED
6. **Decline by wrong booster -> 403**: Authorization check
7. **GET /assigned returns correct orders**: Only INVITED OrderBoosters for current booster
8. **Timeout expiry**: Simulate expired invitation -> verify booster_id cleared, OrderBooster DECLINED
9. **Customer cannot access -> 403**: Wrong role rejection
10. **Double accept/decline -> 400**: Idempotency check

Use existing `booster_client`, `admin_client`, `customer_client` fixtures. Create order, start roll, have booster roll, admin end roll — then test accept/decline on the resulting assigned order.

**Frontend (Playwright `frontend/tests/assigned.spec.ts`):**

- Tests run against Vite dev server (no backend)
- Mock API responses for assigned order data
- Filter expected network errors
- Test DOM rendering: order cards, accept/decline buttons, countdown, empty state
- Test interaction: accept button click, decline confirmation dialog
- Test expired state: disabled buttons, "Assignment Expired" message

### Previous Story Intelligence

**From Story 3.2 (Roll for Order Assignment) — Applicable Lessons:**

1. **Sidebar payout wrong for multi-booster**: Always divide by `required_boosters` — `Math.floor((total_gold * 0.65) / (order.required_boosters || 1))`
2. **selectedOrder stale after WebSocket**: When order state changes via WebSocket, clear stale selectedOrder state
3. **pytestmark required**: All test files MUST have `pytestmark = pytest.mark.asyncio(loop_scope="session")` + `import pytest`
4. **Toast from sonner**: `import { toast } from 'sonner'` — success, error, info variants
5. **Query invalidation on mutation**: Always invalidate all related query keys on success
6. **Code review found 6 issues in 3.2**: Pay attention to multi-booster payout math, stale state, and test file conventions

**From Story 3.1 (Queue) — Applicable Lessons:**

1. **Route position**: New endpoints MUST be before `/{order_id}` catch-all
2. **WebSocket query key matching**: Use `['orders', 'assigned']` prefix to leverage existing `['orders']` invalidation
3. **Error state handling**: Always show error UI, not just loading forever
4. **BoosterStatsBar expansion**: Task 6.1 in 3.1 expanded grid to 4 columns; this story adds a 5th stat — may need grid adjustment

**From Assembly Service (multi-booster flow):**

1. **FOR UPDATE locking pattern**: Bot accept/decline endpoints use `FOR UPDATE` on both Order and OrderBooster — follow same pattern
2. **Separate queries for locked rows**: Never `joinedload` with `with_for_update()` — use separate selects
3. **`auto_transition_to_ready()`**: For single-booster, this isn't needed (1 booster = group is "full" immediately). Instead, directly set IN_PROGRESS after acceptance.

### Git Intelligence

Recent commits:
```
43781db feat: implement story 3.2 — roll for order assignment with visible payouts
743612e fix: eagerly load Service.game in get_order to prevent MissingGreenlet
8182d8b feat: implement story 3.1 — view available orders in rolling queue with code review fixes
f42666a feat: implement story 2.11 — one-click reorder + story 3.1 backend/API layer
```

Pattern: `feat: implement story X.Y — description` for story commits. Follow same convention.

### References

- [Source: backend/app/routers/orders.py:1108-1239] `end_roll()` — current assignment logic (modify for single-booster)
- [Source: backend/app/routers/orders.py:1164-1198] Single-booster assignment section (change ACTIVE→INVITED, IN_PROGRESS→CONFIRMED)
- [Source: backend/app/services/assembly_service.py:251-285] `accept_invitation()` — existing acceptance logic
- [Source: backend/app/services/assembly_service.py:287-303] `decline_invitation()` — existing decline logic
- [Source: backend/app/services/assembly_service.py:396-431] `get_expired_invitations()`, `expire_invitation()` — timeout handling
- [Source: backend/app/services/assembly_service.py:21] `INVITATION_TIMEOUT_MINUTES = 30`
- [Source: backend/app/services/assembly_service.py:25-27] `calculate_payout_per_booster()` — payout lock logic
- [Source: backend/app/routers/bot.py:1609-1687] Bot accept/decline endpoints (reference pattern)
- [Source: backend/app/models/order.py:74-81] `OrderBoosterStatus` enum (INVITED, ACCEPTED, ACTIVE, DECLINED, etc.)
- [Source: backend/app/models/order.py:252-303] `OrderBooster` model (invitation_expires_at, status, payout_amount)
- [Source: backend/app/services/state_machine.py:20-27] `ALLOWED_STATUS_TRANSITIONS` (ROLLING→CONFIRMED allowed)
- [Source: backend/app/websocket.py:74-84] `ConnectionManager.send_personal()` — per-user WebSocket notification
- [Source: backend/app/services/notification_service.py:258-335] `notify_booster_assigned()` — customer notification pattern
- [Source: frontend/src/pages/booster/RollingPage.tsx] Booster page layout pattern
- [Source: frontend/src/pages/booster/QueuePage.tsx] Queue page pattern (two-column, query, card rendering)
- [Source: frontend/src/pages/booster/shared/RollCountdown.tsx] Countdown timer (reuse for acceptance timeout)
- [Source: frontend/src/pages/booster/shared/OrderDetailPanel.tsx] Order detail rendering pattern
- [Source: frontend/src/hooks/useWebSocket.ts] WebSocket event handling and query invalidation
- [Source: frontend/src/services/api/orders.ts] Existing order API methods
- [Source: frontend/src/components/booster/BoosterSidebar.tsx] Sidebar navigation structure
- [Source: _bmad-output/planning-artifacts/epics.md:1114-1141] Story 3.3 acceptance criteria
- [Source: _bmad-output/project-context.md] All anti-patterns, testing patterns, deployment constraints
- [Source: _bmad-output/implementation-artifacts/3-2-roll-for-order-assignment-with-visible-payouts.md] Previous story learnings

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

- Fixed pre-existing bug: `order.id` was None when `record_transition()` called during order creation. Added `await db.flush()` after `db.add(order)` in `create_order()`.
- Fixed MissingGreenlet in `end_roll()`: After `db.commit()`, session-expired roll objects triggered sync lazy load on `.booster` attribute. Solution: build roll responses before commit, save all needed fields to local vars.
- Playwright strict mode violations: Desktop + mobile responsive rendering produces duplicate elements. Used `.first()` selectors.

### Completion Notes List

- All 4 acceptance criteria met:
  - AC1: Assignment notification with full order details (service, character, duration, payout)
  - AC2: Accept -> IN_PROGRESS, customer notified
  - AC3: Decline -> CONFIRMED, booster_id cleared, OrderBooster DECLINED
  - AC4: 30-min timeout auto-expires via background task (60s interval)
- 11 backend tests passing (test_assignment.py)
- 6 frontend Playwright tests passing (assigned.spec.ts)
- No new database migration needed — reuses existing OrderBooster columns
- Bonus fix: `db.flush()` before `record_transition` in `create_order` fixes pre-existing bug affecting all order creation tests

### Code Review Fixes Applied

- **M1**: Fixed N+1 query in `get_assigned_orders` — replaced per-order OrderBooster query with `selectinload(Order.order_boosters)` eager load + in-memory filter
- **M2**: Fixed race condition in `expired_assignment_task` — added `FOR UPDATE` locking on both OrderBooster and Order rows with status re-check before expiring, preventing concurrent accept from being overwritten
- **M3**: Fixed countdown UX in `AssignedPage` — added `useExpiryTick` hook that re-renders every second, disabling Accept/Decline buttons at the exact moment the timer hits zero instead of waiting for 10s poll

### File List

**Modified:**
- `backend/app/routers/orders.py` — Modified `end_roll` single-booster flow, added `GET /assigned`, `POST /accept-assignment`, `POST /decline-assignment` endpoints, added `db.flush()` fix in `create_order`
- `backend/app/main.py` — Added `expired_assignment_task()` background task (60s interval)
- `backend/app/schemas/order.py` — Added `AssignedOrderResponse` schema
- `frontend/src/services/api/orders.ts` — Added `AssignedOrder` interface, `getAssigned()`, `acceptAssignment()`, `declineAssignment()` methods
- `frontend/src/services/api.ts` — Exported `AssignedOrder` type
- `frontend/src/App.tsx` — Added lazy import and route for AssignedPage
- `frontend/src/components/booster/BoosterSidebar.tsx` — Added "Assigned" nav item with badge
- `frontend/src/components/booster/BoosterStatsBar.tsx` — Added "Pending" stat card (5-column grid)
- `frontend/src/hooks/useWebSocket.ts` — Updated `booster_assigned` event data and notification message

**Created:**
- `frontend/src/pages/booster/AssignedPage.tsx` — Pending assignments page with accept/decline UI
- `backend/tests/test_assignment.py` — 11 backend tests for accept/decline/timeout/auth
- `frontend/tests/assigned.spec.ts` — 6 Playwright E2E tests for assignment UI
