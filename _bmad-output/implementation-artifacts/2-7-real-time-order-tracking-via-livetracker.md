# Story 2.7: Real-Time Order Tracking via LiveTracker

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a customer,
I want to track my order status in real-time via WebSocket-powered LiveTracker,
so that I see updates immediately without refreshing the page.

## Acceptance Criteria

1. **Given** a customer is viewing their order detail page **When** a WebSocket connection is established **Then** the connection is authenticated and scoped to the customer's orders **And** the connection is established within <200ms.

2. **Given** a booster or admin updates the order status **When** the status change is persisted **Then** a WebSocket message is delivered to all connected clients for that order within <200ms **And** the LiveTracker UI updates without page refresh.

3. **Given** a WebSocket connection is lost **When** the disconnect is detected **Then** the client automatically reconnects using exponential backoff **And** reconnection occurs within <5s **And** any missed status updates are reconciled on reconnection.

4. **Given** 200+ concurrent WebSocket connections are active **When** status updates are broadcast **Then** all connected clients receive updates within the <200ms SLA **And** the system maintains stable performance under load.

5. **Given** WebSocket is unavailable (server error or network issue) **When** the fallback is triggered **Then** the client falls back to polling with a reasonable interval **And** the user is informed that real-time updates are temporarily degraded.

## Tasks / Subtasks

- [x] Task 1: Backend — Add `notify_step_update` method to ConnectionManager + wire into state transitions (AC: #2, #4)
  - [x] 1.1: Add `notify_step_update(order_data, customer_id, booster_id)` method to `ConnectionManager` in `backend/app/websocket.py`
  - [x] 1.2: Wire `manager.notify_order_update()` into `execute_status_transition()` call sites in `backend/app/routers/orders.py` (PATCH update_order, POST complete_order) and `backend/app/routers/admin.py` (confirm_payment, assign_booster, approve_assembly, override_status)
  - [x] 1.3: Wire `manager.notify_step_update()` into `backend/app/routers/customer_experience.py` update_order_tracking endpoint (after `execute_step_transition()` succeeds and commit)
  - [x] 1.4: Ensure WebSocket calls are fire-and-forget (catch all exceptions, log, never fail the request)

- [x] Task 2: Frontend — Implement exponential backoff reconnection in useWebSocket hook (AC: #3)
  - [x] 2.1: Add reconnect attempt counter + exponential backoff calculation (1s, 2s, 4s, 8s, max 30s) to `frontend/src/hooks/useWebSocket.ts`
  - [x] 2.2: Reset attempt counter on successful connection (onopen)
  - [x] 2.3: Add max reconnect attempts (20) with permanent fallback to polling after exhaustion

- [x] Task 3: Frontend — Handle new WebSocket message types + extend invalidation (AC: #2, #3)
  - [x] 3.1: Add `step_update` message type to `WebSocketMessage` interface in `useWebSocket.ts`
  - [x] 3.2: Add `step_update` case to switch — invalidate `['tracking', order_id]`, `['eta', order_id]`, `['order-history', order_id]`; show notification toast
  - [x] 3.3: Extend `order_update` case to also invalidate `['tracking']`, `['order-history']`, `['order']` queries
  - [x] 3.4: Add `notification` case — invalidate `['notifications']`, show toast with title/message from payload

- [x] Task 4: Frontend — Integrate WebSocket hook into customer/admin layouts (AC: #1, #5)
  - [x] 4.1: Add `useOrderWebSocket()` to `frontend/src/components/Layout.tsx` (public layout — covers OrderLookup page)
  - [x] 4.2: Add `useOrderWebSocket()` to `frontend/src/components/admin/AdminLayout.tsx`
  - [x] 4.3: Verify BoosterLayout already has it (confirmed — replaced direct call with WebSocketProvider)

- [x] Task 5: Frontend — Make LiveTracker WebSocket-aware with polling fallback (AC: #2, #5)
  - [x] 5.1: Accept `isWsConnected` prop in LiveTracker component
  - [x] 5.2: When `isWsConnected=true`, disable polling (`refetchInterval: false`) — rely on WebSocket query invalidation
  - [x] 5.3: When `isWsConnected=false`, keep polling active (`refetchInterval: 15000` — reduced from 30s for degraded mode)
  - [x] 5.4: Show connection status indicator: green dot for WS connected, yellow dot with "Updates may be delayed" when polling
  - [x] 5.5: Pass `isConnected` from `useOrderWebSocket()` return value through to LiveTracker in OrderLookup

- [x] Task 6: Frontend — Reconcile missed updates on WebSocket reconnection (AC: #3)
  - [x] 6.1: On WebSocket `onopen` (reconnect), invalidate all order-related queries to force refetch: `['orders']`, `['my-orders']`, `['tracking']`, `['eta']`, `['order-history']`, `['admin-orders']`
  - [x] 6.2: This handles missed updates without requiring server-side replay

- [x] Task 7: Backend tests — WebSocket notification integration (AC: #2, #4)
  - [x] 7.1: `test_status_transition_sends_ws_notification` — Mock manager, verify `notify_order_update` called after status transition in confirm-payment endpoint
  - [x] 7.2: `test_step_update_sends_ws_step_notification` — Mock manager, verify `notify_step_update` called after step transition in update-tracking endpoint
  - [x] 7.3: `test_ws_notification_failure_does_not_fail_request` — Mock manager to raise exception, verify endpoint still returns 200
  - [x] 7.4: `test_override_status_sends_ws_notification` — Verify admin override triggers WS notification

- [x] Task 8: Frontend E2E tests (AC: #1, #2, #5)
  - [x] 8.1: `test_live_tracker_renders_with_step_progress` — Verify LiveTracker component shows step icons and progress bar when order is IN_PROGRESS
  - [x] 8.2: `test_connection_status_indicator_visible` — Verify connection status dot renders (green or yellow)
  - [x] 8.3: `test_polling_fallback_when_ws_unavailable` — Verify polling interval is active when no WS connection

## Dev Notes

### Architecture Patterns & Constraints

**Backend patterns to follow:**
- `ConnectionManager` singleton at `backend/app/websocket.py:150` — import as `from app.websocket import manager`
- WebSocket messages use format: `{"type": "message_type", "data": {...}}`
- Existing message types: `order_update`, `new_order`, `rolling_update` — add `step_update`
- `send_personal(message, user_id)` for targeted delivery, `broadcast(message)` for admin broadcast
- `notify_order_update(order_data, customer_id, booster_id)` already exists — sends to customer + booster + broadcast
- All WebSocket calls MUST be wrapped in try/except — never fail the primary request
- Import `manager` already present in `orders.py:16` and `main.py:65`; add import to `customer_experience.py`
- After state transition + commit, call WebSocket notify (NOT inside the transaction)

**Frontend patterns to follow:**
- `useOrderWebSocket()` in `frontend/src/hooks/useWebSocket.ts` — returns `{ socket, isConnected, notifications, clearNotification }`
- TanStack React Query invalidation drives UI updates — WebSocket messages trigger `invalidateQueries`, React Query refetches data
- `refetchInterval` on queries can be conditional: `refetchInterval: isWsConnected ? false : 15000`
- Import from barrel `services/api.ts`, never from subdirectories
- Props as `interface FooProps`
- Tailwind only for styling

### Critical: What Already Exists (DO NOT Reinvent)

| What | Where | Status |
|------|-------|--------|
| `ConnectionManager` | `backend/app/websocket.py` | Complete — 150 lines, singleton, limits enforced |
| `notify_order_update()` | `websocket.py:96-111` | Complete — sends to customer, booster, broadcasts to admins |
| `notify_new_order()` | `websocket.py:140-146` | Complete — broadcasts to all |
| WS endpoint `/ws/orders` | `main.py:598-618` | Complete — JWT auth, keepalive loop |
| `useOrderWebSocket()` | `hooks/useWebSocket.ts` | Complete — needs exponential backoff + new message types |
| `LiveTracker` component | `components/LiveTracker.tsx` | Complete — needs WS awareness + polling toggle |
| `notify_order_status_change()` | `services/notification_service.py:75` | Complete — multi-channel (WS + push + email + Discord) |
| `notify_admins_order_ready_for_completion()` | `notification_service.py:473` | Complete — called on `waiting_completion` step |
| State machine | `services/state_machine.py` | Complete — validates + records transitions |
| OrderProgressTracker | `components/OrderProgressTracker.tsx` | Complete — visual status flow |
| `execute_status_transition()` | `services/state_machine.py` | Complete — used in all status-change endpoints |
| `execute_step_transition()` | `services/state_machine.py` | Complete — used in update_tracking |

### New Code Required

**1. Backend — `notify_step_update` method on ConnectionManager (`websocket.py`)**

```python
async def notify_step_update(self, order_data: dict, customer_id: str, booster_id: str | None = None):
    """Notify relevant users about boost step progress update."""
    message = {
        "type": "step_update",
        "data": order_data
    }
    # Notify customer
    await self.send_personal(message, customer_id)
    # Notify booster if assigned
    if booster_id:
        await self.send_personal(message, booster_id)
    # Broadcast to admins
    await self.broadcast(message)
```

Add AFTER `notify_order_update` (around line 111). Pattern matches `notify_order_update` exactly.

**2. Backend — Wire WebSocket into status transition endpoints**

In every endpoint that calls `execute_status_transition()` + commits, add (after commit):

```python
# Fire-and-forget WebSocket notification
try:
    await manager.notify_order_update(
        {"order_id": str(order.id), "order_number": order.order_number},
        str(order.customer_id),
        str(order.booster_id) if order.booster_id else None,
    )
except Exception:
    logger.warning("WebSocket notification failed for order %s", order.id, exc_info=True)
```

**Endpoints to wire (all already import `manager`):**
- `orders.py` — `update_order` (PATCH, ~line 534), `complete_order` (POST, ~line 634)
- `admin.py` — `confirm_order_payment` (~line 920), `assign_booster` (~line 117), `approve_assembly` (~line 797), `override_order_status`

**Note:** Some of these endpoints already call `notify_order_status_change()` from notification_service which does its own `manager.send_personal()` for the `"notification"` type. The `order_update` type is a separate, simpler message that triggers React Query invalidation on the frontend. Both can coexist — they serve different purposes.

**3. Backend — Wire WebSocket into step update endpoint**

In `customer_experience.py` `update_order_tracking` (after commit, before return):

```python
from app.websocket import manager

# Fire-and-forget WebSocket step notification
try:
    customer_id = str(order.customer_id)  # Save before potential lazy-load issue
    booster_id = str(order.booster_id) if order.booster_id else None
    await manager.notify_step_update(
        {
            "order_id": str(order.id),
            "order_number": order.order_number,
            "step": data.step,
            "step_name": STEP_INFO.get(data.step, {}).get("name", data.step),
        },
        customer_id,
        booster_id,
    )
except Exception:
    logger.warning("WebSocket step notification failed for order %s", order_id, exc_info=True)
```

**Critical:** Save `customer_id` and `booster_id` to local vars BEFORE the commit/expire cycle to avoid MissingGreenlet.

**4. Frontend — Exponential backoff in `useWebSocket.ts`**

Replace the fixed 5s reconnect in `onclose`:

```typescript
const reconnectAttemptsRef = useRef(0)
const MAX_RECONNECT_ATTEMPTS = 20

// In onclose handler:
ws.onclose = () => {
  setIsConnected(false)
  if (reconnectAttemptsRef.current < MAX_RECONNECT_ATTEMPTS) {
    const delay = Math.min(1000 * Math.pow(2, reconnectAttemptsRef.current), 30000)
    reconnectAttemptsRef.current += 1
    reconnectTimeoutRef.current = setTimeout(() => {
      connect()
    }, delay)
  }
}

// In onopen handler:
ws.onopen = () => {
  setIsConnected(true)
  reconnectAttemptsRef.current = 0
  // Reconcile missed updates on reconnect
  queryClient.invalidateQueries({ queryKey: ['orders'] })
  queryClient.invalidateQueries({ queryKey: ['my-orders'] })
  queryClient.invalidateQueries({ queryKey: ['tracking'] })
  queryClient.invalidateQueries({ queryKey: ['eta'] })
  queryClient.invalidateQueries({ queryKey: ['order-history'] })
  queryClient.invalidateQueries({ queryKey: ['admin-orders'] })
  queryClient.invalidateQueries({ queryKey: ['admin-stats'] })
}
```

**5. Frontend — New message types in `useWebSocket.ts`**

Update `WebSocketMessage` interface:

```typescript
interface WebSocketMessage {
  type: 'order_update' | 'new_order' | 'progress_update' | 'booster_assigned'
    | 'order_completed' | 'rolling_update' | 'step_update' | 'notification'
  data: {
    order_id?: string
    order_number?: string
    message?: string
    progress_percent?: number
    booster_name?: string
    step?: string
    step_name?: string
    notification_type?: string
    title?: string
    id?: string
    created_at?: string
  }
}
```

Add switch cases:

```typescript
case 'step_update':
  queryClient.invalidateQueries({ queryKey: ['tracking', message.data.order_id] })
  queryClient.invalidateQueries({ queryKey: ['eta', message.data.order_id] })
  queryClient.invalidateQueries({ queryKey: ['order-history', message.data.order_id] })
  if (message.data.step_name) {
    addNotification('info', 'Progress Update',
      `Order ${message.data.order_number}: ${message.data.step_name}`)
  }
  break

case 'notification':
  queryClient.invalidateQueries({ queryKey: ['notifications'] })
  if (message.data.title && message.data.message) {
    addNotification('info', message.data.title, message.data.message)
  }
  break
```

Extend `order_update` case to also invalidate tracking queries:

```typescript
case 'order_update':
  queryClient.invalidateQueries({ queryKey: ['orders'] })
  queryClient.invalidateQueries({ queryKey: ['my-orders'] })
  queryClient.invalidateQueries({ queryKey: ['admin-orders'] })
  queryClient.invalidateQueries({ queryKey: ['admin-stats'] })
  queryClient.invalidateQueries({ queryKey: ['rolling-orders'] })
  queryClient.invalidateQueries({ queryKey: ['tracking'] })
  queryClient.invalidateQueries({ queryKey: ['order-history'] })
  break
```

**6. Frontend — LiveTracker WebSocket awareness**

Add `isWsConnected` prop:

```typescript
interface LiveTrackerProps {
  orderId: string
  orderStatus: string
  isWsConnected?: boolean
}
```

Modify query configs:

```typescript
const { data, isLoading } = useQuery({
  queryKey: ['tracking', orderId],
  queryFn: () => customerExperienceApi.getTracking(orderId),
  enabled: orderStatus === 'in_progress',
  refetchInterval: isWsConnected ? false : 15000,
})

const { data: etaData } = useQuery({
  queryKey: ['eta', orderId],
  queryFn: () => customerExperienceApi.getETA(orderId),
  enabled: orderStatus === 'in_progress',
  refetchInterval: isWsConnected ? false : 30000,
})
```

Add connection status indicator in the header:

```tsx
<div className="flex items-center gap-2">
  <span className={`w-2 h-2 rounded-full ${isWsConnected ? 'bg-green-400' : 'bg-yellow-400 animate-pulse'}`} />
  {!isWsConnected && (
    <span className="text-xs text-yellow-400">Updates may be delayed</span>
  )}
</div>
```

**7. Frontend — Pass isConnected through to LiveTracker in OrderLookup**

In `OrderLookup.tsx`, get `isConnected` from the hook return (available via Layout context or direct hook call):

```typescript
// Option: Call useOrderWebSocket() directly (it's already called in Layout, but calling again
// just returns the same singleton-like hook state)
// Better option: pass isConnected via context or as a prop from Layout

// Simplest approach: useOrderWebSocket returns global state,
// so reading isConnected in the child component is safe
const { isConnected } = useOrderWebSocket()

// Pass to LiveTracker:
<LiveTracker orderId={order.id} orderStatus={order.status} isWsConnected={isConnected} />
```

**Important:** `useOrderWebSocket()` creates a NEW WebSocket connection each time it's called. To avoid multiple connections, either:
- A) Return the hook result from a shared context provider (preferred — but requires refactoring Layout to provide WS context)
- B) Use a separate `useWsStatus()` hook that reads connection state without creating a new connection
- **Recommended approach:** Add a simple React Context wrapper `WebSocketProvider` that calls `useOrderWebSocket()` once and provides `{ isConnected, notifications, clearNotification }` to children. This avoids duplicate WS connections.

### WebSocket Context Provider Pattern

Create `frontend/src/context/WebSocketContext.tsx`:

```typescript
import { createContext, useContext, ReactNode } from 'react'
import { useOrderWebSocket } from '../hooks/useWebSocket'

interface WebSocketContextValue {
  isConnected: boolean
  notifications: Notification[]
  clearNotification: (id: string) => void
}

const WebSocketContext = createContext<WebSocketContextValue>({
  isConnected: false,
  notifications: [],
  clearNotification: () => {},
})

export function WebSocketProvider({ children }: { children: ReactNode }) {
  const ws = useOrderWebSocket()
  return (
    <WebSocketContext.Provider value={ws}>
      {children}
    </WebSocketContext.Provider>
  )
}

export function useWsStatus() {
  return useContext(WebSocketContext)
}
```

Then wrap each layout in `<WebSocketProvider>` and child components call `useWsStatus()` instead of `useOrderWebSocket()`.

### Existing Connection Behavior (DO NOT Break)

- BoosterLayout already calls `useOrderWebSocket()` at line 15 — after refactor, replace with `<WebSocketProvider>` wrapping + internal `useWsStatus()` if needed
- Unauthenticated users connect to broadcast channel (read-only admin updates)
- Authenticated users connect with `user_id` from JWT — get personal messages
- ConnectionManager enforces limits: 5/IP, 3/user, 500 total — no changes needed
- Graceful shutdown via `manager.close_all()` in lifespan — no changes needed

### Performance Considerations

- WebSocket messages are lightweight JSON (<1KB) — no concern for 200+ connections
- `send_personal` + `broadcast` handle dead connection cleanup automatically
- React Query invalidation is coarse-grained by design — stale-while-revalidate pattern means UI stays responsive
- Exponential backoff prevents reconnect storms during server outages
- `notify_step_update` and `notify_order_update` are fire-and-forget — they cannot slow down the primary request

### Migration Required: None

No database changes needed. This is a pure frontend + backend wiring story.

### Project Structure Notes

**New files:**
- `frontend/src/context/WebSocketContext.tsx` — WebSocket context provider + `useWsStatus()` hook

**Modified files:**
- `backend/app/websocket.py` — Add `notify_step_update()` method
- `backend/app/routers/orders.py` — Wire `manager.notify_order_update()` after status transitions
- `backend/app/routers/admin.py` — Wire `manager.notify_order_update()` after confirm_payment, assign_booster, approve_assembly, override_status
- `backend/app/routers/customer_experience.py` — Add `from app.websocket import manager`, wire `manager.notify_step_update()` after step transition
- `frontend/src/hooks/useWebSocket.ts` — Exponential backoff, new message types (`step_update`, `notification`), reconnect reconciliation, extended invalidation
- `frontend/src/components/LiveTracker.tsx` — Add `isWsConnected` prop, conditional polling, connection status indicator
- `frontend/src/components/Layout.tsx` — Wrap with `WebSocketProvider`
- `frontend/src/components/admin/AdminLayout.tsx` — Wrap with `WebSocketProvider`
- `frontend/src/components/booster/BoosterLayout.tsx` — Replace direct `useOrderWebSocket()` call with `WebSocketProvider`
- `frontend/src/pages/OrderLookup.tsx` — Use `useWsStatus()` to pass `isConnected` to LiveTracker
- `backend/tests/test_orders.py` — 4 new WebSocket notification tests
- `frontend/tests/live-tracker-ws.spec.ts` — 3 new E2E tests

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Story-2.7, lines 911-944 — Story definition and ACs]
- [Source: backend/app/websocket.py:1-151 — ConnectionManager full implementation]
- [Source: backend/app/main.py:598-618 — WebSocket /ws/orders endpoint]
- [Source: frontend/src/hooks/useWebSocket.ts:1-152 — useOrderWebSocket hook (full implementation)]
- [Source: frontend/src/components/LiveTracker.tsx:1-135 — LiveTracker component (full implementation)]
- [Source: frontend/src/components/booster/BoosterLayout.tsx:4,15 — useOrderWebSocket import and usage]
- [Source: backend/app/services/notification_service.py:75-156 — notify_order_status_change (multi-channel)]
- [Source: backend/app/services/notification_service.py:473-517 — notify_admins_order_ready_for_completion]
- [Source: backend/app/routers/customer_experience.py:386-466 — update_order_tracking endpoint]
- [Source: backend/app/routers/orders.py:823,885,990,1050 — Existing manager.broadcast calls for rolling_update]
- [Source: backend/app/services/state_machine.py — execute_status_transition, execute_step_transition]
- [Source: _bmad-output/project-context.md — WebSocket ConnectionManager specs, anti-patterns]
- [Source: _bmad-output/planning-artifacts/prd.md:168-172 — LiveTracker user story (Miguel scenario)]
- [Source: _bmad-output/planning-artifacts/architecture.md:166 — Limited WebSocket event types gap]
- [Source: _bmad-output/planning-artifacts/architecture.md:394-397 — WebSocket event format spec]

### Previous Story Intelligence (Story 2.6 Learnings)

**Patterns established in Story 2.6 that MUST be maintained:**
- State machine is additive — wraps transitions, doesn't replace business logic in endpoints
- `execute_status_transition()` handles ONLY: validation, history recording, status update, timestamp management
- All other side effects (gold_paid, affiliates, bot webhooks, NOW WebSocket notifications) remain in endpoint handlers
- `OrderProgressTracker` component already handles combined status+step visualization — do NOT modify it
- `current_step` field on `OrderResponse` and frontend `Order` type are already present

**Anti-patterns from Story 2.6 to AVOID:**
- MissingGreenlet: Save `customer_id`, `booster_id` to local vars BEFORE commit when these values will be used for WebSocket notification after commit
- Edit tool ambiguity: Use unique context strings for edits in large files like `admin.py` and `orders.py`
- Do NOT move WebSocket notification logic INTO the state machine service — keep it in endpoint handlers (separation of concerns)

**Key insight:** The `notify_order_status_change()` in notification_service.py already sends a `"notification"` type WebSocket message to the customer. This story adds the `"order_update"` and `"step_update"` types which serve a different purpose — they trigger React Query cache invalidation rather than showing notification toasts. Both message types can and should coexist.

### Git Intelligence

**Recent commits:**
- `130952e` fix: use postgresql.ENUM with checkfirst to avoid duplicate type error in migration 016
- `c484ee6` feat: implement story 2.6 — order state machine tracking with code review fixes
- `9730915` fix: resolve modal scroll issues caused by Lenis smooth scroll library

**Commit convention:** `feat: implement story X.Y — short description with code review fixes`

**Alembic:** Currently at revision `016_transition_history`. No new migration needed for this story.

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

None — no debug sessions required.

### Completion Notes List

- **Task 1:** Added `notify_step_update()` to ConnectionManager (websocket.py). Wired `notify_order_update()` into 6 status transition endpoints across orders.py (update_order, complete_order) and admin.py (assign_booster, approve_assembly, confirm_payment, override_status). Wired `notify_step_update()` into customer_experience.py update_order_tracking. All calls are fire-and-forget with try/except and logger.warning.
- **Task 2:** Replaced fixed 5s reconnect with exponential backoff (1s, 2s, 4s, 8s... max 30s). Added MAX_RECONNECT_ATTEMPTS=20 constant. After 20 failures, client stops reconnecting (falls back to polling permanently).
- **Task 3:** Extended WebSocketMessage interface with `step_update` and `notification` types plus new data fields. Added `step_update` case invalidating tracking/eta/order-history queries with notification toast. Added `notification` case invalidating notifications query. Extended `order_update` to also invalidate tracking/order-history/order queries.
- **Task 4:** Created WebSocketContext.tsx with WebSocketProvider and useWsStatus() hook. Wrapped Layout.tsx, AdminLayout.tsx, and BoosterLayout.tsx with WebSocketProvider. Replaced direct useOrderWebSocket() call in BoosterLayout with provider-based approach to avoid duplicate WS connections.
- **Task 5:** Added `isWsConnected` prop to LiveTracker. When connected, polling disabled (refetchInterval: false). When disconnected, polling at 15s for tracking and 30s for ETA (reduced from 30s/60s for degraded mode). Added green/yellow connection status indicator with "Updates may be delayed" text.
- **Task 6:** On WebSocket reconnect (wasReconnect flag), all order-related queries are invalidated to force refetch of any missed updates. No server-side replay needed.
- **Task 7:** 4 backend tests with mock manager: confirm_payment sends WS notification, step update sends WS step notification, WS failure doesn't fail request, admin override sends WS notification.
- **Task 8:** 3 Playwright E2E tests: LiveTracker renders with step progress, connection status indicator visible, polling fallback when WS unavailable.

### File List

**New files:**
- `frontend/src/context/WebSocketContext.tsx` — WebSocket context provider + useWsStatus() hook
- `backend/tests/test_websocket_notifications.py` — 9 WebSocket notification integration tests
- `frontend/tests/live-tracker-ws.spec.ts` — 3 E2E tests for LiveTracker WS integration

**Modified files:**
- `backend/app/websocket.py` — Added notify_step_update() method
- `backend/app/routers/orders.py` — Wired notify_order_update() into update_order, complete_order
- `backend/app/routers/admin.py` — Added manager import, wired notify_order_update() into assign_booster, approve_assembly, confirm_payment, override_status
- `backend/app/routers/customer_experience.py` — Added manager import, wired notify_step_update() into update_order_tracking
- `backend/app/routers/bot.py` — Added manager import, wired notify_step_update() into update_bot_order_tracking
- `frontend/src/hooks/useWebSocket.ts` — Exponential backoff, new message types, reconnect reconciliation, extended invalidation, notification_type severity mapping
- `frontend/src/components/LiveTracker.tsx` — Added isWsConnected prop, conditional polling, connection status indicator
- `frontend/src/components/Layout.tsx` — Wrapped with WebSocketProvider
- `frontend/src/components/admin/AdminLayout.tsx` — Wrapped with WebSocketProvider
- `frontend/src/components/booster/BoosterLayout.tsx` — Replaced direct useOrderWebSocket() with WebSocketProvider
- `frontend/src/pages/OrderLookup.tsx` — Added useWsStatus() import, pass isConnected to LiveTracker

### Change Log

- 2026-03-01: Implemented story 2.7 — Real-time order tracking via LiveTracker WebSocket integration. Added backend notify_step_update method, wired WS notifications into all status/step transition endpoints, implemented exponential backoff reconnection, added WebSocketProvider context, made LiveTracker WS-aware with polling fallback and connection status indicator. 4 backend tests + 3 E2E tests.
- 2026-03-01: Code review fixes — Exported shared Notification interface (M1), wired bot.py step WS notification (M2), added missing reconnect query keys (M3), mapped notification_type to toast severity (M4), added order query invalidation to step_update (M5), added 5 backend tests for assign_booster/update_order/complete_order/bot step (M6). Total: 9 backend tests + 3 E2E tests.
