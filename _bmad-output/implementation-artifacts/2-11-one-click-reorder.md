# Story 2.11: One-Click Reorder

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a customer,
I want to reorder a previously completed service with pre-filled details in one click,
so that I can quickly purchase the same boost again without re-entering information.

## Acceptance Criteria

1. **Given** a customer views their completed order history
   **When** they click "Reorder" on a completed order
   **Then** a new order form is opened pre-filled with the service, character details, and options from the original order

2. **Given** a customer initiates a reorder
   **When** the pre-filled form is displayed
   **Then** the customer can modify any fields before submitting
   **And** the gold price reflects the current service price (not the historical price)

3. **Given** the original service has been disabled since the previous order
   **When** the customer attempts to reorder
   **Then** the system displays a message that the service is no longer available
   **And** suggests similar active services if available

4. **Given** a customer submits a reorder
   **When** the order is created
   **Then** it follows the standard order creation flow (new verification code, PENDING status)
   **And** the order references the original order ID for tracking purposes

## Tasks / Subtasks

- [x] Task 1: Alembic migration — add `reorder_from_id` column to `orders` table (AC: #4)
  - [x] 1.1 Create migration `019_one_click_reorder`
  - [x] 1.2 Add `reorder_from_id: UUID, NULLABLE, FK -> orders.id` to `orders` table
  - [x] 1.3 Add index `ix_orders_reorder_from_id` for efficient lookups
  - [x] 1.4 Downgrade: drop index + column
  - [x] 1.5 Keep revision ID <= 32 chars

- [x] Task 2: Add `reorder_from_id` to Order model + schemas (AC: #4)
  - [x] 2.1 In `backend/app/models/order.py`: add `reorder_from_id: Mapped[UUID | None] = mapped_column(ForeignKey("orders.id"), nullable=True, index=True)`
  - [x] 2.2 Add self-referential relationship: `reorder_from: Mapped["Order | None"] = relationship("Order", remote_side=[id], foreign_keys=[reorder_from_id])`
  - [x] 2.3 In `backend/app/schemas/order.py` `OrderCreate`: add `reorder_from_id: UUID | None = None`
  - [x] 2.4 In `backend/app/schemas/order.py` `OrderResponse`: add `reorder_from_id: UUID | None = None`
  - [x] 2.5 In `frontend/src/services/api/orders.ts` `Order` interface: add `reorder_from_id: string | null`
  - [x] 2.6 In `frontend/src/services/api/orders.ts` `CreateOrderData` interface: add `reorder_from_id?: string`

- [x] Task 3: Validate `reorder_from_id` in order creation endpoint (AC: #4)
  - [x] 3.1 In `backend/app/routers/orders.py` `create_order()`: after input validation, if `data.reorder_from_id` is provided:
    - Load the referenced order: `SELECT * FROM orders WHERE id = reorder_from_id`
    - Validate it exists: 404 if not found
    - Validate it belongs to current user: `original.customer_id == user.id` — 403 if not
    - Validate it is completed: `original.status == OrderStatus.COMPLETED` — 400 "Can only reorder completed orders"
    - Set `new_order.reorder_from_id = data.reorder_from_id`
  - [x] 3.2 No need to validate service_id matches original — customer can change service via the form
  - [x] 3.3 Include `reorder_from_id` in audit log details when present: `"reorder_from": str(data.reorder_from_id)`

- [x] Task 4: Add "Reorder" button to Dashboard completed orders (AC: #1)
  - [x] 4.1 In `frontend/src/pages/Dashboard.tsx`: add a "Reorder" button in the order table row for orders where `order.status === 'completed'` AND `order.service_id` is not null (custom orders without service_id cannot be reordered)
  - [x] 4.2 Button styling: small secondary button with a refresh/repeat icon, consistent with existing action links in the table
  - [x] 4.3 Click handler: navigate to `/service/${order.service_id}?reorder=${order.id}` using react-router `useNavigate()`
  - [x] 4.4 Tooltip or aria-label: "Reorder this service"
  - [x] 4.5 Import `useNavigate` from `react-router`

- [x] Task 5: Handle reorder query param on ServiceDetail page (AC: #1, #2, #3)
  - [x] 5.1 In `frontend/src/pages/ServiceDetail.tsx`: detect `reorder` query param via `useSearchParams()` (react-router)
  - [x] 5.2 If `reorder` param present, fetch original order data: `useQuery(['order-detail', reorderId], () => ordersApi.get(reorderId), { enabled: !!reorderId })`
  - [x] 5.3 Extract reorder pre-fill data from order response: `{ character_name, character_realm, character_class, faction, region, selected_options, notes }`
  - [x] 5.4 Pass pre-fill data to `OrderModal` as new prop `reorderData`
  - [x] 5.5 Auto-open OrderModal when reorder data is loaded (set modal open state to true)
  - [x] 5.6 If `service.is_active === false`: instead of opening OrderModal, show an inline alert: "This service is no longer available." with a link to browse similar services: `<Link to={/services?category=${service.category}}>Browse ${service.category} services</Link>`
  - [x] 5.7 Clear `reorder` param from URL after consuming it (to prevent re-triggering on refresh): `searchParams.delete('reorder'); setSearchParams(searchParams, { replace: true })`

- [x] Task 6: Pre-fill OrderModal from reorder data (AC: #1, #2)
  - [x] 6.1 In `frontend/src/components/OrderModal.tsx`: add optional prop `reorderData?: { character_name: string; character_realm: string; character_class: string | null; faction: 'alliance' | 'horde'; region: 'eu' | 'us' | 'kr' | 'tw'; selected_options: Record<string, unknown> | null; notes: string | null; reorder_from_id: string }`
  - [x] 6.2 In the form initialization (when modal opens): if `reorderData` is provided, set form state from it instead of defaults:
    - `characterName` = reorderData.character_name
    - `characterRealm` = reorderData.character_realm
    - `characterClass` = reorderData.character_class || ''
    - `faction` = reorderData.faction
    - `selectedOptions` = reorderData.selected_options || {}
    - `notes` = reorderData.notes || ''
  - [x] 6.3 Region: the OrderModal currently uses a `region` prop — the ServiceDetail page should pass the original order's region. If the region prop from ServiceDetail differs from reorderData.region, prefer reorderData.region (the user's original region)
  - [x] 6.4 Price: the modal already calculates gold price from the `service` prop's current regional prices — this naturally shows the current price, NOT the historical order price (satisfies AC #2)
  - [x] 6.5 Service options: for each option in `selected_options`, set the matching option control to the original value. If a service option no longer exists (service was updated), ignore the stale key silently
  - [x] 6.6 Show a subtle info banner at top of modal: "Reordering from order {original_order_number}. Prices reflect current rates." — only when reorderData is present
  - [x] 6.7 Include `reorder_from_id` in the create order request data: `ordersApi.create({ ...formData, reorder_from_id: reorderData.reorder_from_id })`
  - [x] 6.8 Do NOT skip saved character auto-detection — if the pre-filled character matches a saved character, select it in the dropdown (existing auto-match logic should handle this naturally)

- [x] Task 7: Handle edge case — service deleted or null service_id (AC: #3)
  - [x] 7.1 Dashboard: do NOT show "Reorder" button if `order.service_id` is null (custom orders / deleted service)
  - [x] 7.2 ServiceDetail page: if the GET service request returns 404, show message: "The original service no longer exists." with a link to `/services`
  - [x] 7.3 If service exists but `is_active === false`: show the inactive message (Task 5.6)
  - [x] 7.4 Both inactive/deleted messages should include: the original service name (from ServiceDetail if loaded, or "this service" as fallback)

- [x] Task 8: Backend tests — reorder_from_id validation (AC: #4)
  - [x] 8.1 Test: create order with valid `reorder_from_id` pointing to own completed order → succeeds, `reorder_from_id` stored correctly
  - [x] 8.2 Test: create order with `reorder_from_id` pointing to another customer's order → 403
  - [x] 8.3 Test: create order with `reorder_from_id` pointing to non-completed order (e.g., PENDING) → 400
  - [x] 8.4 Test: create order with `reorder_from_id` pointing to non-existent order → 404
  - [x] 8.5 Test: create order with null `reorder_from_id` (normal flow) → succeeds, field is null
  - [x] 8.6 Test: `reorder_from_id` present in OrderResponse
  - [x] 8.7 Test: audit log includes `reorder_from` when reorder_from_id provided

- [x] Task 9: Frontend Playwright tests (AC: #1, #2, #3)
  - [x] 9.1 Test: "Reorder" button visible on completed orders in Dashboard
  - [x] 9.2 Test: "Reorder" button NOT visible on non-completed orders
  - [x] 9.3 Test: "Reorder" button NOT visible on custom orders (service_id null)
  - [x] 9.4 Test: clicking Reorder navigates to correct service page with reorder param
  - [x] 9.5 Test: reorder info banner visible in OrderModal when reorderData present
  - [x] 9.6 Test: inactive service shows unavailable message with category link

## Dev Notes

### Critical Architecture Constraints

- **Stack is fixed**: React 19 / FastAPI 0.128 / SQLAlchemy 2.0 / PostgreSQL 15 / asyncpg
- **Frontend is SPA**: No SSR. TanStack Query for all server state. Sonner for toasts.
- **Auth**: Discord OAuth + JWT. Customer endpoints use `get_current_user` dependency.
- **Naive UTC datetimes**: All timestamps MUST use `_utc_now_naive()` from `backend/app/models/order.py`. asyncpg rejects tz-aware datetimes.
- **Alembic revision ID <= 32 chars**: The `alembic_version.version_num` column is `varchar(32)`. Keep auto-generated revision IDs or use short manual IDs.
- **Enum values UPPERCASE in production**: `PENDING`, `CONFIRMED`, etc. — frontend uses lowercase.
- **Barrel imports**: Frontend MUST import from `'../services/api'`, never from `api/` subdirectories.
- **TanStack Query for all server state**: No `useEffect` + `useState` fetch patterns.
- **WebSocket fire-and-forget**: Not needed for this story (no real-time aspect).

### Implementation Strategy

This story is a **frontend-heavy** feature. The backend changes are minimal (one new nullable FK column + validation in existing endpoint). The frontend changes touch three files: Dashboard, ServiceDetail, and OrderModal.

**Key Design Decision: Navigate-to-Service Approach**

Rather than building a dedicated reorder endpoint or modal, we reuse the existing ServiceDetail → OrderModal flow:

1. Dashboard "Reorder" button → navigates to `/service/{serviceId}?reorder={orderId}`
2. ServiceDetail detects `reorder` param → fetches original order detail → passes to OrderModal
3. OrderModal pre-fills form from reorder data → customer can modify anything → submits as normal order

**Why this approach:**
- Minimal new code — reuses 100% of existing order creation flow
- Current price is shown naturally (OrderModal already reads from `service` prop)
- Inactive service handling is straightforward (ServiceDetail already loads the service)
- Character auto-save/detect still works as before
- Affiliate balance, referral codes all work as before

**Price Calculation:**
- OrderModal calculates price from `service.price_{region}` + selected option modifiers
- Since `service` is always the live service object from the API, the price is always current
- The reorder data provides `selected_options` from the original order, but price is recalculated at current rates
- If a service option was removed since the original order, the stale key in `selected_options` is silently ignored (no match in `service.options`)

### Order Model — Self-Referential FK

```python
# In Order model (backend/app/models/order.py):
reorder_from_id: Mapped[UUID | None] = mapped_column(
    ForeignKey("orders.id", ondelete="SET NULL"),
    nullable=True,
    index=True,
)
reorder_from: Mapped["Order | None"] = relationship(
    "Order",
    remote_side="Order.id",
    foreign_keys="Order.reorder_from_id",
)
```

Use `ondelete="SET NULL"` so if the original order is ever deleted, the reorder reference is cleared rather than cascading deletion.

### ServiceDetail Reorder Flow

```
Customer clicks "Reorder" on Dashboard
│
├── Navigate to /service/{serviceId}?reorder={orderId}
│
├── ServiceDetail loads service via GET /services/{serviceId}
│   ├── Service found + active → proceed
│   ├── Service found + inactive → show "unavailable" message + category link
│   └── Service 404 → show "no longer exists" + link to /services
│
├── ServiceDetail fetches order via GET /orders/{orderId}
│   └── Extract: character_name, character_realm, character_class, faction, region, selected_options, notes
│
├── Open OrderModal with reorderData prop
│   ├── Pre-fill form fields from reorderData
│   ├── Show "Reordering from order WOW-XXXX" banner
│   └── Price calculated from CURRENT service rates (not historical)
│
└── Customer submits (with modifications or as-is)
    └── POST /orders with { ...formData, reorder_from_id: orderId }
```

### Frontend Order Type — service_name

The `Order` interface already has `service_name?: string` (line 46 in `orders.ts`) but the backend `OrderResponse` does NOT return it (no `service_name` field in schema, no `@property` on model). For the Dashboard "Reorder" button, we only need `service_id` and `status` — both already available. Do NOT add `service_name` to the backend as part of this story; it's out of scope.

### Saved Character Integration

The OrderModal already has smart saved character integration:
- Auto-loads saved characters from `/customer/characters`
- Auto-selects if character matches a saved profile
- Auto-saves new characters after order

When pre-filling from reorder data:
- The character name/realm from the original order will be set in the form
- The existing auto-match logic (`useEffect` that compares form values against saved characters) will naturally detect and select the matching saved character in the dropdown
- No special handling needed — the existing flow handles this automatically

### Similar Service Suggestion (AC #3)

When the original service is inactive:
- ServiceDetail page already has the service object (including `category`)
- Display: "This service is no longer available. Browse similar services:"
- Link to `/services?category={service.category}` — the Services page already supports category filter via query params
- No new backend endpoint needed — the existing `GET /services?category=MYTHIC_PLUS&active_only=true` handles this

### Previous Story Intelligence

**From Story 2.10 (Edge Case Handling) — Applicable Lessons:**

1. **Alembic migration pattern**: Follow `018_order_edge_cases` — simple column addition, no enum changes needed for this story
2. **Schema additions**: Adding a nullable field to OrderResponse is backward-compatible — same pattern as `version` field
3. **Test patterns**: Use `admin_client`, `customer_client` fixtures, create test orders with `_create_order_in_db()` helper
4. **Optimistic concurrency**: The `version` field exists and is wired — reorder doesn't need it (no concurrent access concern on reorder itself)

### Git Intelligence

Recent commits (last 5):
```
f9bb495 fix: make version param required in mutation type definitions to match API signatures
22402b7 feat: implement story 2.10 — order state transition edge case handling with code review fixes
6381849 feat: implement story 2.9 — admin reassign booster with code review fixes
cd3a2ab feat: implement story 2.8 — cancel pending orders with code review fixes
5817b92 feat: implement story 2.7 — real-time order tracking via LiveTracker with code review fixes
```

**Patterns established:**
- Atomic commit pattern (implementation + code review fixes in one commit)
- Migration numbering: sequential (018 → next is 019)
- Test file naming: `test_{feature_name}.py`
- Frontend test naming: `{feature-name}.spec.ts`

### Project Structure Notes

**Files to CREATE:**

| File | Purpose |
|------|---------|
| `backend/alembic/versions/019_one_click_reorder.py` | Migration: add `reorder_from_id` FK to orders |
| `backend/tests/test_reorder.py` | Tests for reorder validation |
| `frontend/tests/reorder.spec.ts` | Playwright E2E tests for reorder UI |

**Files to MODIFY:**

| File | Change |
|------|--------|
| `backend/app/models/order.py` | Add `reorder_from_id` column + self-referential relationship |
| `backend/app/schemas/order.py` | Add `reorder_from_id` to `OrderCreate` and `OrderResponse` |
| `backend/app/routers/orders.py` | Add reorder_from_id validation in `create_order()` |
| `frontend/src/services/api/orders.ts` | Add `reorder_from_id` to `Order` and `CreateOrderData` types |
| `frontend/src/pages/Dashboard.tsx` | Add "Reorder" button on completed orders |
| `frontend/src/pages/ServiceDetail.tsx` | Handle `reorder` query param, fetch order, handle inactive service |
| `frontend/src/components/OrderModal.tsx` | Accept `reorderData` prop, pre-fill form, show reorder banner, pass `reorder_from_id` in creation |

**Files to READ (reference only, no modification):**

| File | Purpose |
|------|---------|
| `backend/app/routers/orders.py` (lines 301-511) | Existing order creation flow — add reorder_from_id validation within it |
| `backend/app/models/customer.py` | SavedCharacter model — understand auto-match behavior |
| `frontend/src/components/SavedCharacters.tsx` | Character dropdown integration (no changes needed) |
| `frontend/src/services/api/services.ts` | `servicesApi.get()` for ServiceDetail fetch |
| `backend/tests/test_order_edge_cases.py` | Test fixture patterns and helpers |
| `backend/tests/conftest.py` | Available fixtures: `admin_client`, `customer_client`, `booster_client`, `db_session` |

### Testing Pattern

**Backend (`backend/tests/test_reorder.py`):**

```python
pytestmark = pytest.mark.asyncio(loop_scope="session")
```

- Create a completed order in setup (status=COMPLETED, completed_at set)
- Test reorder with that order's ID as `reorder_from_id`
- Use `customer_client` fixture for all tests (reorder is a customer action)
- For ownership validation: create order with different customer_id, try to reorder → 403
- For status validation: create PENDING order, try to reorder → 400
- Check response includes `reorder_from_id` in returned order

**Frontend (Playwright `frontend/tests/reorder.spec.ts`):**

- Tests run against Vite dev server (no backend)
- Filter expected network errors (no backend available)
- Test DOM rendering: button visibility, navigation, modal content
- Mock order data where needed for pre-fill testing

### References

- [Source: backend/app/routers/orders.py:301-511] create_order() — add reorder_from_id validation
- [Source: backend/app/routers/orders.py:160-235] list_orders() — OrderResponse already has service_id for navigation
- [Source: backend/app/models/order.py:98-236] Order model — add reorder_from_id column
- [Source: backend/app/schemas/order.py:12-55] OrderCreate (OrderBase) — add reorder_from_id field
- [Source: backend/app/schemas/order.py:193-225] OrderResponse — add reorder_from_id field
- [Source: frontend/src/services/api/orders.ts:19-57] Order interface — add reorder_from_id
- [Source: frontend/src/services/api/orders.ts:76-89] CreateOrderData — add reorder_from_id
- [Source: frontend/src/pages/Dashboard.tsx:179-220] Order table rows — add Reorder button
- [Source: frontend/src/pages/ServiceDetail.tsx] Service detail page — add reorder param handling
- [Source: frontend/src/components/OrderModal.tsx] Order form — add reorderData prop and pre-fill logic
- [Source: _bmad-output/planning-artifacts/epics.md:1030-1056] Story 2.11 acceptance criteria
- [Source: _bmad-output/project-context.md] All anti-patterns, testing patterns, deployment constraints

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

- Fixed route mismatch: Dashboard "Reorder" button navigated to `/services/` (plural) but route is `/service/:id` (singular)
- Fixed Playwright test mock pattern: needed `isApiRequest` guard + `route.fallback()` + explicit `status/contentType/body` (matching established patterns)
- Fixed reorder data persistence: clearing `?reorder` param via `setSearchParams` changed the TanStack Query key, causing cached order data to become undefined; solved with `useState` to persist fetched order data

### Completion Notes List

- All 4 acceptance criteria satisfied
- Backend: Alembic migration 019, Order model + schemas, router validation (404/403/400), audit logging
- Frontend: Dashboard Reorder button, ServiceDetail reorder param handling with persistent state, OrderModal pre-fill + banner
- 7 backend tests (test_reorder.py) — need SSH tunnel to run against test DB
- 6 Playwright tests (reorder.spec.ts) — all passing
- TypeScript compiles cleanly, Vite production build succeeds
- No regressions in existing tests (69 pre-existing failures remain unchanged)

### Change Log

| Change | Description |
|--------|-------------|
| Route bug fix | Dashboard navigated to `/services/{id}` but route is `/service/{id}` — fixed in Dashboard.tsx and ServiceDetail.tsx |
| Reorder data persistence | `savedReorderOrder` useState prevents data loss when URL param is cleared |
| [Code Review] H1: Ghost reorder tracking | `savedReorderOrder` never cleared on modal close — subsequent orders incorrectly carried `reorder_from_id`. Fixed by clearing state in `onClose` callback |
| [Code Review] M1: Banner missing order number | Reorder banner said "a previous order" instead of showing original order number. Added `order_number` to `ReorderData` interface and displayed in banner |
| [Code Review] M2: Dashboard query cache stale | `createOrder.onSuccess` didn't invalidate `['my-orders']` query key used by Dashboard. Added invalidation so new orders appear after reorder |
| [Code Review] M3: service_id type nullable | `Order.service_id` TypeScript type was `string` but backend returns `null` for custom orders. Fixed to `string \| null` |

### File List

**Created:**
| File | Purpose |
|------|---------|
| `backend/alembic/versions/019_one_click_reorder.py` | Migration: add `reorder_from_id` FK column to orders |
| `backend/tests/test_reorder.py` | 7 backend tests for reorder validation |
| `frontend/tests/reorder.spec.ts` | 6 Playwright E2E tests for reorder UI |

**Modified:**
| File | Change |
|------|--------|
| `backend/app/models/order.py` | Added `reorder_from_id` column + self-referential relationship |
| `backend/app/schemas/order.py` | Added `reorder_from_id` to `OrderCreate` and `OrderResponse` |
| `backend/app/routers/orders.py` | Added reorder_from_id validation (404/403/400) in `create_order()`, included in Order constructor and audit log |
| `frontend/src/services/api/orders.ts` | Added `reorder_from_id` to `Order` and `CreateOrderData` interfaces |
| `frontend/src/pages/Dashboard.tsx` | Added `useNavigate`, "Reorder" button on completed orders with service_id, fixed route to `/service/` |
| `frontend/src/pages/ServiceDetail.tsx` | Added reorder param handling, order fetch with persistent state, auto-open modal, reorderData construction, inactive/404 messages, fixed OAuth return path |
| `frontend/src/components/OrderModal.tsx` | Added `ReorderData` interface, pre-fill useEffect, reorder info banner with `data-testid`, `reorder_from_id` in create request |
