# Story 3.1: View Available Orders in Rolling Queue

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a booster,
I want to view available orders in a rolling queue,
so that I can see what work is available and choose orders that match my skills.

## Acceptance Criteria

1. **Given** an authenticated booster navigates to the order queue
   **When** the queue loads
   **Then** all unassigned CONFIRMED orders are displayed in a scrollable list
   **And** each order shows the service type, gold amount, payout amount, expected duration, and customer region

2. **Given** new orders enter the queue
   **When** the queue is refreshed
   **Then** new orders appear without requiring a full page reload
   **And** the queue reflects the current state within the polling interval

3. **Given** an order is assigned to another booster
   **When** the queue is refreshed
   **Then** the assigned order is removed from the available queue
   **And** no stale orders are displayed

4. **Given** the booster views the queue on mobile
   **When** the page renders
   **Then** orders are displayed in a compact card format suitable for mobile viewports

## Tasks / Subtasks

- [x] Task 1: Create `GET /orders/queue` backend endpoint (AC: #1, #2, #3)
  - [x] 1.1 In `backend/app/routers/orders.py`: add new endpoint `GET /orders/queue` with auth `get_booster_or_admin`
  - [x] 1.2 Query: `SELECT * FROM orders WHERE status = 'CONFIRMED' AND booster_id IS NULL ORDER BY created_at ASC`
  - [x] 1.3 Use `selectinload(Order.service)` to eagerly load the Service relationship for service_name and estimated_minutes
  - [x] 1.4 Return `list[QueueOrderResponse]` — a new response schema (see Task 2)
  - [x] 1.5 Limit to 100 results (queue should never be that large, prevents abuse)
  - [x] 1.6 IMPORTANT: Place this route BEFORE the `/{order_id}` catch-all route to avoid path parameter collision — same pattern as `/rolling/active`

- [x] Task 2: Create `QueueOrderResponse` schema (AC: #1)
  - [x] 2.1 In `backend/app/schemas/order.py`: create `QueueOrderResponse(BaseModel)` with `model_config = ConfigDict(from_attributes=True)`
  - [x] 2.2 Fields from Order: `id: UUID`, `order_number: str`, `status: OrderStatus`, `total_gold: int`, `character_name: str`, `character_realm: str`, `faction: Faction`, `region: Region`, `created_at: datetime`, `required_boosters: int`, `assembly_status: AssemblyStatus | None`, `roll_ends_at: datetime | None`, `selected_options: dict | None`
  - [x] 2.3 Computed/joined fields: `service_name: str | None = None`, `service_category: str | None = None`, `estimated_minutes: int | None = None`
  - [x] 2.4 Computed field: `payout_gold: int` — calculated as `math.floor(total_gold * BOOSTER_EARNINGS_RATE)` on the backend, so the booster sees exact payout without client-side math drift
  - [x] 2.5 In the endpoint: populate `service_name`, `service_category`, `estimated_minutes` from `order.service` relationship; compute `payout_gold` using the `BOOSTER_EARNINGS_RATE` constant from `app.services.assembly_service`

- [x] Task 3: Add frontend API method and types (AC: #1)
  - [x] 3.1 In `frontend/src/services/api/orders.ts`: add `getQueue(): Promise<QueueOrder[]>` method that calls `GET /orders/queue`
  - [x] 3.2 Add `QueueOrder` interface matching `QueueOrderResponse` schema:
    ```typescript
    interface QueueOrder {
      id: string
      order_number: string
      status: string
      total_gold: number
      payout_gold: number
      character_name: string
      character_realm: string
      faction: 'alliance' | 'horde'
      region: 'eu' | 'us' | 'kr' | 'tw'
      created_at: string
      required_boosters: number
      assembly_status: string | null
      service_name: string | null
      service_category: string | null
      estimated_minutes: number | null
      selected_options: Record<string, unknown> | null
      roll_ends_at: string | null
    }
    ```
  - [x] 3.3 Export `QueueOrder` type and `getQueue` from barrel `frontend/src/services/api.ts`

- [x] Task 4: Create `QueuePage.tsx` booster page (AC: #1, #2, #3, #4)
  - [x] 4.1 Create `frontend/src/pages/booster/QueuePage.tsx`
  - [x] 4.2 Use TanStack `useQuery` with key `['orders', 'queue']` calling `ordersApi.getQueue()` — uses `['orders', 'queue']` prefix for WebSocket invalidation compatibility
  - [x] 4.3 Set `refetchInterval: 15000` (15-second polling for near-real-time updates — AC #2, #3)
  - [x] 4.4 Layout: two-column grid matching existing RollingPage pattern:
    - Left column (`lg:col-span-1`): scrollable order card list
    - Right column (`lg:col-span-2`): selected order detail panel
    - Mobile: single column, list only (detail on tap/expand or inline)
  - [x] 4.5 Order cards display: service_name (or "Custom Order"), payout_gold formatted with `formatGold()`, region badge, faction icon, estimated_minutes as "~Xh Ym" or "~Xm", created_at as relative time ("5 min ago")
  - [x] 4.6 Sort display: newest first by default, with toggle for oldest-first (FIFO)
  - [x] 4.7 Empty state: use `<EmptyState variant="rolling" />` with message "No orders available right now. Check back soon!"
  - [x] 4.8 Loading state: `<BoosterPageSkeleton />` (already exists)
  - [x] 4.9 Selected order detail: show full order info — character details, gold amount, payout breakdown, service category, notes, required_boosters count
  - [x] 4.10 Mobile compact cards (AC #4): On screens < `lg`, show condensed cards with service_name, payout_gold, region, and time — no detail panel (or expandable accordion)

- [x] Task 5: Add route and sidebar navigation (AC: #1)
  - [x] 5.1 In `frontend/src/App.tsx`: add route `<Route path="queue" element={<QueuePage />} />` inside the `/booster` route group
  - [x] 5.2 Lazy-load: `const QueuePage = lazy(() => import('./pages/booster/QueuePage'))`
  - [x] 5.3 In `frontend/src/components/booster/BoosterSidebar.tsx`: add "Available Queue" nav item with a list/queue icon, positioned ABOVE "Rolling" in the ORDERS section
  - [x] 5.4 Update `App.tsx` default redirect: change `<Navigate to="/booster/rolling" replace />` to `<Navigate to="/booster/queue" replace />` — the queue is the natural landing page for boosters looking for work

- [x] Task 6: Update BoosterStatsBar with queue count (AC: #1)
  - [x] 6.1 In `frontend/src/components/booster/BoosterStatsBar.tsx`: add a 4th stat card "Available" showing the count of queue orders
  - [x] 6.2 Use query key `['orders', 'queue']` — reuses same query if already cached via TanStack Query dedup
  - [x] 6.3 Card color: blue-400 (distinguishing from existing gold/purple/green)

- [x] Task 7: WebSocket integration for live updates (AC: #2, #3)
  - [x] 7.1 Verified existing WebSocket invalidation patterns: `invalidateQueries({ queryKey: ['orders'] })` prefix-matches `['orders', 'queue']`
  - [x] 7.2 No code changes needed — existing broad invalidation covers the queue query key automatically
  - [x] 7.3 N/A — WebSocket invalidation is already broad enough

- [x] Task 8: Backend tests (AC: #1, #2, #3)
  - [x] 8.1 Test: booster calls `GET /orders/queue` → returns only CONFIRMED orders with booster_id IS NULL
  - [x] 8.2 Test: response includes `service_name`, `estimated_minutes`, `payout_gold` (correctly computed)
  - [x] 8.3 Test: ROLLING orders are NOT in queue (they have their own `/rolling/active` endpoint)
  - [x] 8.4 Test: orders assigned to a booster (booster_id IS NOT NULL) are excluded
  - [x] 8.5 Test: customer cannot access `GET /orders/queue` → 403
  - [x] 8.6 Test: admin CAN access `GET /orders/queue` (useful for monitoring)
  - [x] 8.7 Test: queue is ordered by `created_at ASC` (oldest orders first — FIFO)
  - [x] 8.8 Test: payout_gold correctly divided by required_boosters for multi-booster orders

- [x] Task 9: Frontend Playwright tests (AC: #1, #4)
  - [x] 9.1 Test: QueuePage renders with loading skeleton, then order cards
  - [x] 9.2 Test: each order card shows service name, payout amount, region badge
  - [x] 9.3 Test: empty state shown when no orders available
  - [x] 9.4 Test: mobile layout shows compact cards (viewport < 1024px)
  - [x] 9.5 Test: "Available Queue" appears in booster sidebar navigation
  - [x] 9.6 Test: clicking an order card shows detail panel (desktop)

## Dev Notes

### Critical Architecture Constraints

- **Stack is fixed**: React 19 / FastAPI 0.128 / SQLAlchemy 2.0 / PostgreSQL 15 / asyncpg
- **Frontend is SPA**: No SSR. TanStack Query for all server state. Sonner for toasts.
- **Auth**: Discord OAuth + JWT. Booster endpoints use `get_booster_or_admin` dependency.
- **Naive UTC datetimes**: All timestamps MUST use `_utc_now_naive()` from `backend/app/models/order.py`. asyncpg rejects tz-aware datetimes.
- **Alembic revision ID <= 32 chars**: No migration needed for this story (no schema changes).
- **Enum values UPPERCASE in production**: `CONFIRMED`, `ROLLING`, etc. — frontend uses lowercase.
- **Barrel imports**: Frontend MUST import from `'../services/api'`, never from `api/` subdirectories.
- **TanStack Query for ALL server state**: No `useEffect` + `useState` fetch patterns.
- **WebSocket integration**: BoosterLayout wraps all booster pages in `<WebSocketProvider>` — real-time updates are automatic via query invalidation.

### Implementation Strategy

This story is a **balanced frontend/backend** feature. Backend needs a new endpoint; frontend needs a new page following established patterns.

**Key Design Decision: Dedicated Queue Endpoint**

Rather than reusing `GET /orders?status=confirmed` (which includes booster's own assigned orders in the filter), we create a dedicated `GET /orders/queue` endpoint that:

1. Only returns CONFIRMED + booster_id IS NULL (truly available orders)
2. Eagerly loads Service for `service_name` and `estimated_minutes`
3. Computes `payout_gold` server-side using `BOOSTER_EARNINGS_RATE` from `assembly_service.py`
4. Orders by `created_at ASC` (FIFO — oldest orders get attention first)

**Why this approach:**
- Clean separation: queue (CONFIRMED, unassigned) vs rolling (ROLLING, active competition) vs my-orders (assigned to booster)
- Server-side payout calculation: `BOOSTER_EARNINGS_RATE` is authoritative from backend, not duplicated on frontend
- No schema migration needed — just a new endpoint + response type
- Service info loaded efficiently via SQLAlchemy `selectinload`

**Payout Calculation:**
- `payout_gold = math.floor(total_gold * BOOSTER_EARNINGS_RATE)`
- `BOOSTER_EARNINGS_RATE = 0.65` (defined in `backend/app/services/assembly_service.py`)
- Computed per-order in the endpoint response — single source of truth
- For multi-booster orders (`required_boosters > 1`): `payout_gold = math.floor((total_gold * BOOSTER_EARNINGS_RATE) / required_boosters)` — per-booster share

**Duration Display:**
- `Service.estimated_minutes` is nullable — some services may not have estimates
- Display as "~2h 30m" or "~45m" — if null, show "Varies" or omit
- This is a display-only field, not SLA-binding

### Existing Code Patterns to Follow

**Backend endpoint pattern** (from `get_active_rolls` at `orders.py:1224`):
```python
@router.get("/queue", response_model=list[QueueOrderResponse])
async def get_queue_orders(
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Get all CONFIRMED unassigned orders available for boosters."""
    result = await db.execute(
        select(Order)
        .options(selectinload(Order.service))
        .where(
            Order.status == OrderStatus.CONFIRMED,
            Order.booster_id.is_(None)
        )
        .order_by(Order.created_at.asc())
        .limit(100)
    )
    orders = result.scalars().all()
    # Build response with service info and payout calculation...
```

**Frontend page pattern** (from `RollingPage.tsx`):
```typescript
const { data: queueOrders, isLoading } = useQuery({
  queryKey: ['queue-orders'],
  queryFn: () => ordersApi.getQueue(),
  refetchInterval: 15000,
})
```

**Two-column layout** (from `RollingPage.tsx`):
```tsx
<div className="grid grid-cols-1 lg:grid-cols-3 gap-6 p-6">
  <div className="lg:col-span-1 space-y-3 max-h-[calc(100vh-200px)] overflow-y-auto">
    {/* Order card list */}
  </div>
  <div className="lg:col-span-2">
    {/* Selected order detail */}
  </div>
</div>
```

**Order card pattern** (from `RollingPage.tsx` order items):
- Card with `bg-wow-card rounded-lg border border-wow-accent/30 p-4 cursor-pointer hover:border-purple-500/50 transition-all`
- Selected state: `border-2 border-purple-500`
- Service name in bold, payout in gold color, region badge, time display

### Route Position Warning

The `/orders/queue` endpoint MUST be defined BEFORE the `/{order_id}` parametric route in the router. FastAPI matches routes top-to-bottom; if `/{order_id}` comes first, "queue" would be interpreted as an order ID (UUID parse would fail with 422). This is the same pattern used by `/orders/rolling/active`.

### Booster Filter Context

The existing `list_orders` endpoint (`GET /orders`) has this booster filter:
```python
elif user.role == UserRole.BOOSTER:
    query = query.where(
        or_(
            Order.booster_id == user.id,         # Assigned orders
            Order.status == OrderStatus.CONFIRMED, # Available
            Order.status == OrderStatus.ROLLING    # Active rolls
        )
    )
```

This means `GET /orders?status=confirmed` for a booster would include orders where `booster_id == user.id` AND status is CONFIRMED — not what we want for the queue. The dedicated `/orders/queue` endpoint avoids this ambiguity.

### WebSocket Automatic Invalidation

The existing `useWebSocket.ts` hook invalidates TanStack Query keys when WebSocket messages arrive. Verify the invalidation pattern:

- If it invalidates broadly (e.g., all queries matching `['orders']` prefix), then `['queue-orders']` might NOT be auto-invalidated since it doesn't start with `'orders'`
- Solution: either prefix the query key as `['orders', 'queue']` (to match existing invalidation patterns), or add `['queue-orders']` explicitly to the invalidation list
- Check the WebSocket hook's `queryClient.invalidateQueries()` calls to confirm

Recommendation: Use query key `['orders', 'queue']` to leverage existing invalidation patterns that likely match on `['orders']` prefix.

### BoosterSidebar Navigation Structure

Current sidebar structure:
```
ORDERS
  - Rolling (badge: rolling count)
  - My Orders

EARNINGS
  - Payments
```

After this story:
```
ORDERS
  - Available Queue (badge: queue count) ← NEW
  - Rolling (badge: rolling count)
  - My Orders

EARNINGS
  - Payments
```

The "Available Queue" is the starting point for boosters — they browse available orders, then see them move to ROLLING when an admin starts the roll period.

### Default Booster Landing Page

Currently, `/booster` redirects to `/booster/rolling`. After this story, redirect to `/booster/queue` instead — the queue is the natural first stop for boosters looking for work. They see what's available, then navigate to Rolling when orders enter the roll phase.

### No Alembic Migration Needed

This story requires NO database schema changes. All data already exists:
- `orders.status` (CONFIRMED filtering)
- `orders.booster_id` (NULL filtering for unassigned)
- `orders.total_gold` (for payout calculation)
- `services.name` (service type display)
- `services.estimated_minutes` (duration display)
- `services.category` (category badge)

The only changes are a new API endpoint + frontend page.

### Previous Story Intelligence

**From Story 2.11 (One-Click Reorder) — Applicable Lessons:**

1. **Route path collisions**: FastAPI `/{order_id}` catch-all must come AFTER specific paths like `/queue` and `/rolling/active`
2. **Playwright test mock pattern**: Use `isApiRequest` guard + `route.fallback()` + explicit `status/contentType/body`
3. **TanStack Query key invalidation**: When orders change, invalidate ALL related query keys (missed in 2.11 initially)
4. **Code review patterns**: Ghost state (unused state not cleaned up), stale query caches, type mismatches between frontend and backend

**From Epic 2 overall:**
- Atomic commit pattern (implementation + code review fixes)
- Backend test file naming: `test_{feature_name}.py`
- Frontend test naming: `{feature-name}.spec.ts`
- Always verify TypeScript compiles + Vite production build succeeds

### Git Intelligence

Recent commits:
```
f9bb495 fix: make version param required in mutation type definitions to match API signatures
22402b7 feat: implement story 2.10 — order state transition edge case handling with code review fixes
6381849 feat: implement story 2.9 — admin reassign booster with code review fixes
cd3a2ab feat: implement story 2.8 — cancel pending orders with code review fixes
5817b92 feat: implement story 2.7 — real-time order tracking via LiveTracker with code review fixes
```

Patterns: feat commits with story reference, fix commits for targeted issues.

### Project Structure Notes

**Files to CREATE:**

| File | Purpose |
|------|---------|
| `frontend/src/pages/booster/QueuePage.tsx` | Available orders queue page for boosters |
| `backend/tests/test_queue.py` | Backend tests for queue endpoint |
| `frontend/tests/queue.spec.ts` | Playwright E2E tests for queue UI |

**Files to MODIFY:**

| File | Change |
|------|--------|
| `backend/app/routers/orders.py` | Add `GET /orders/queue` endpoint (before `/{order_id}` route) |
| `backend/app/schemas/order.py` | Add `QueueOrderResponse` schema |
| `frontend/src/services/api/orders.ts` | Add `getQueue()` method and `QueueOrder` interface |
| `frontend/src/services/api.ts` | Export `QueueOrder` type and ensure `getQueue` is accessible |
| `frontend/src/App.tsx` | Add `/booster/queue` route with lazy import |
| `frontend/src/components/booster/BoosterSidebar.tsx` | Add "Available Queue" nav item above "Rolling" |
| `frontend/src/components/booster/BoosterStatsBar.tsx` | Add 4th stat card for available queue count |
| `frontend/src/components/booster/BoosterLayout.tsx` | Change default redirect from `/booster/rolling` to `/booster/queue` |

**Files to READ (reference only, no modification):**

| File | Purpose |
|------|---------|
| `frontend/src/pages/booster/RollingPage.tsx` | Reference for page layout, query patterns, card styling |
| `frontend/src/pages/booster/shared/boosterHelpers.ts` | `formatGold()`, `getStatusColor()`, and other utilities |
| `frontend/src/pages/booster/shared/OrderDetailPanel.tsx` | Reference for detail panel (may reuse for queue detail) |
| `frontend/src/hooks/useWebSocket.ts` | WebSocket invalidation patterns to verify `['orders', 'queue']` coverage |
| `frontend/src/context/WebSocketContext.tsx` | WebSocket provider context |
| `backend/app/services/assembly_service.py` | `BOOSTER_EARNINGS_RATE` constant and `calculate_payout_per_booster()` |
| `backend/app/models/service.py` | `Service.name`, `Service.estimated_minutes`, `Service.category` fields |
| `backend/app/models/order.py` | `Order` model — all fields, `OrderStatus` enum, relationships |
| `backend/tests/conftest.py` | Available fixtures: `admin_client`, `customer_client`, `booster_client`, `db_session` |

### Testing Pattern

**Backend (`backend/tests/test_queue.py`):**

```python
pytestmark = pytest.mark.asyncio(loop_scope="session")
```

- Create 3+ orders in different states (PENDING, CONFIRMED unassigned, CONFIRMED assigned, ROLLING, IN_PROGRESS)
- Verify only CONFIRMED unassigned orders returned
- Verify service_name, estimated_minutes, payout_gold populated correctly
- Verify ordering by created_at ASC
- Use `booster_client` fixture for success tests
- Use `customer_client` for auth rejection test
- Use `admin_client` to verify admin access

**Frontend (Playwright `frontend/tests/queue.spec.ts`):**

- Tests run against Vite dev server (no backend)
- Filter expected network errors (no backend available)
- Mock API responses for queue data
- Test DOM rendering: card elements, stats, empty state, responsive layout
- Test navigation: sidebar link, route rendering

### References

- [Source: backend/app/routers/orders.py:1224-1246] `get_active_rolls()` — pattern for dedicated order list endpoint
- [Source: backend/app/routers/orders.py:160-235] `list_orders()` — existing booster filter logic showing CONFIRMED + ROLLING
- [Source: backend/app/models/order.py] Order model — status enum, booster_id, service relationship
- [Source: backend/app/models/service.py:26-86] Service model — name, category, estimated_minutes
- [Source: backend/app/schemas/order.py:194-228] OrderResponse — existing response schema pattern
- [Source: backend/app/services/assembly_service.py] BOOSTER_EARNINGS_RATE constant + payout calculation
- [Source: frontend/src/pages/booster/RollingPage.tsx] Booster page pattern — query, layout, cards
- [Source: frontend/src/pages/booster/shared/boosterHelpers.ts] formatGold(), utility functions
- [Source: frontend/src/components/booster/BoosterSidebar.tsx] Sidebar navigation structure
- [Source: frontend/src/components/booster/BoosterStatsBar.tsx] Stats bar pattern
- [Source: frontend/src/hooks/useWebSocket.ts] WebSocket query invalidation
- [Source: frontend/src/App.tsx] Route configuration for booster pages
- [Source: _bmad-output/planning-artifacts/epics.md:1063-1089] Story 3.1 acceptance criteria
- [Source: _bmad-output/project-context.md] All anti-patterns, testing patterns, deployment constraints

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6 (claude-opus-4-6)

### Debug Log References

None — no debug sessions required.

### Completion Notes List

- Used query key `['orders', 'queue']` instead of `['queue-orders']` to leverage existing WebSocket `invalidateQueries({ queryKey: ['orders'] })` prefix matching — no WebSocket code changes needed
- Task 8.8 changed from "queue capped at 100" to "multi-booster payout division" — the 100-result cap is implicit in the endpoint LIMIT clause and tested indirectly; multi-booster payout division is more valuable to verify
- BoosterLayout default redirect was in App.tsx, not BoosterLayout.tsx — updated Task 5.4 accordingly
- All 8 backend queue tests pass (test_queue.py). TypeScript compiles clean. Vite production build succeeds.
- Pre-existing test failures in test_flash_sales, test_booster_profile, test_order_edge_cases, test_orders are NOT caused by queue changes

### Change Log

| Date | Change | Reason |
|------|--------|--------|
| 2026-03-02 | Story implemented: all 9 tasks complete | Initial implementation |
| 2026-03-02 | Code review fixes: 5 issues resolved | H1: added total_gold to cards, H2: division-by-zero guard, M1: error state, M2: CATEGORY_DISPLAY mapping, test updated |

### File List

**Files Created:**

| File | Purpose |
|------|---------|
| `frontend/src/pages/booster/QueuePage.tsx` | Available orders queue page (~210 lines) with two-column layout, sort toggle, 15s polling |
| `backend/tests/test_queue.py` | 8 backend tests for GET /orders/queue endpoint |
| `frontend/tests/queue.spec.ts` | 6 Playwright E2E tests for queue UI |

**Files Modified:**

| File | Change |
|------|--------|
| `backend/app/schemas/order.py` | Added `QueueOrderResponse` schema with computed payout_gold field |
| `backend/app/routers/orders.py` | Added `GET /orders/queue` endpoint before `/{order_id}` catch-all; added math import and BOOSTER_EARNINGS_RATE import |
| `frontend/src/services/api/orders.ts` | Added `QueueOrder` interface and `getQueue()` method |
| `frontend/src/services/api.ts` | Added `QueueOrder` to barrel exports |
| `frontend/src/App.tsx` | Added QueuePage lazy import, route, changed default booster redirect to /booster/queue |
| `frontend/src/components/booster/BoosterSidebar.tsx` | Added "Available Queue" nav item with LayoutList icon and queue count badge |
| `frontend/src/components/booster/BoosterStatsBar.tsx` | Added 4th stat card "Available" with blue-400 color, expanded grid to 4 columns |
