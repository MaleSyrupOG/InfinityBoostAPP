# Story 4.1: Admin Create Multi-Booster Orders

Status: done
Created: 2026-03-03
Epic: 4 — Multi-Booster Team Assembly
Priority: High (first story in epic, unblocks all subsequent assembly stories)

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As an admin,
I want to create multi-booster orders requiring team assembly,
So that complex group content can be fulfilled by a coordinated booster team.

## Acceptance Criteria

1. **Given** an admin creates a new order for group content
   **When** they select "Multi-Booster" order type
   **Then** a team configuration form is presented with fields for total slots needed and role requirements (tank, healer, DPS)
   **And** the total gold and per-booster payout splits are calculated and displayed

2. **Given** an admin configures a multi-booster order with N slots (e.g., 1 tank, 1 healer, 3 DPS)
   **When** they submit the order
   **Then** the order is created with assembly status tracking: 0/N slots filled
   **And** each slot records its required role via `role_template_override`

3. **Given** an admin creates a multi-booster order
   **When** the order is persisted
   **Then** per-booster payout is calculated as `(total_gold * BOOSTER_EARNINGS_RATE) / number_of_slots`
   **And** the payout calculation uses integer arithmetic (no floats)

## Tasks / Subtasks

- [x] Task 1: Create `AdminOrderCreate` Pydantic schema (AC: 1, 2, 3)
  - [x] 1.1 Add `required_boosters: int` field with validators (min=1, max=20)
  - [x] 1.2 Add `role_template_override: dict[str, int] | None` with validation (keys must be valid `BoosterRole` values, sum of values must equal `required_boosters`)
  - [x] 1.3 Add `total_gold: int` field (admin sets price directly, min=1)
  - [x] 1.4 Add `AdminOrderResponse` extending `OrderResponse` with `payout_per_booster: int` computed field

- [x] Task 2: Create `POST /admin/orders` endpoint (AC: 1, 2, 3)
  - [x] 2.1 New endpoint in `admin.py` router, admin-only dependency
  - [x] 2.2 Validate service exists and is active
  - [x] 2.3 Create Order in CONFIRMED status (admin-created = payment pre-confirmed)
  - [x] 2.4 Set `required_boosters` and `role_template_override` from request
  - [x] 2.5 If `required_boosters > 1`: set `assembly_status=ASSEMBLING`, `assembly_timeout_at` = now + 60 min
  - [x] 2.6 Calculate `payout_per_booster` using `calculate_payout_per_booster(total_gold, required_boosters)` and include in response
  - [x] 2.7 Generate `order_number` and `payment_code` using existing utility functions
  - [x] 2.8 Record audit log entry for admin order creation
  - [x] 2.9 Send WebSocket broadcast for new order

- [x] Task 3: Create admin order creation form component (AC: 1, 2)
  - [x] 3.1 New `CreateOrderModal` or `CreateOrderPanel` component in `frontend/src/components/admin/`
  - [x] 3.2 Service selector dropdown (load active services via existing API)
  - [x] 3.3 Character details form (name, realm, class, faction, region) — reuse `OrderBase` fields
  - [x] 3.4 Gold amount input field
  - [x] 3.5 Multi-booster toggle: when enabled, show role configuration UI
  - [x] 3.6 Role configuration: slot count inputs per role (tank, healer, mdps, rdps) with total validation
  - [x] 3.7 Live payout calculator display: `floor((gold * 0.65) / slots)` per booster
  - [x] 3.8 Notes textarea (optional)
  - [x] 3.9 Submit handler with TanStack Query mutation

- [x] Task 4: Wire up `adminApi.createOrder()` (AC: 1)
  - [x] 4.1 Add `createOrder` method to `frontend/src/services/api/admin.ts`
  - [x] 4.2 Add TypeScript request/response types for admin order creation
  - [x] 4.3 Add "Create Order" button to `OrdersTab.tsx` that opens the form
  - [x] 4.4 Invalidate `['orders']` query key on success

- [x] Task 5: Write backend tests (AC: 1, 2, 3)
  - [x] 5.1 Test admin can create single-booster order (required_boosters=1)
  - [x] 5.2 Test admin can create multi-booster order with role template
  - [x] 5.3 Test role_template validation (sum must match required_boosters)
  - [x] 5.4 Test payout calculation correctness (integer arithmetic)
  - [x] 5.5 Test non-admin users rejected (403)
  - [x] 5.6 Test invalid service_id (404)
  - [x] 5.7 Test assembly_status is ASSEMBLING for multi-booster, null for single
  - [x] 5.8 Test order_number and payment_code are generated

## Dev Notes

### Existing Infrastructure — DO NOT Rebuild

The multi-booster data model and assembly state machine are **fully built** from v1 Phases 8-10. The following already exists and MUST be reused:

**Models (`backend/app/models/order.py`):**
- `OrderBooster` junction table: id, order_id, booster_id, role, status, payout_amount, payment_status, invited_at, accepted_at, completed_at, invitation_expires_at
- `Order` multi-booster fields: `assembly_status`, `assembly_timeout_at`, `required_boosters`, `role_template_override`
- `Service` multi-booster fields: `default_boosters_required`, `role_template`, `invitation_timeout_minutes`
- Enums: `BoosterRole` (lead/tank/healer/mdps/rdps), `OrderBoosterStatus`, `AssemblyStatus`, `PaymentStatus`

**Assembly Service (`backend/app/services/assembly_service.py`):**
- `calculate_payout_per_booster(total_gold, num_boosters)` — `floor((total_gold * 0.65) / num_boosters)` — USE THIS, do not write a new calculator
- `ASSEMBLY_TIMEOUT_MINUTES = 60` — use this constant for `assembly_timeout_at`
- `BOOSTER_EARNINGS_RATE = 0.65` — do not redefine
- `begin_assembly(db, order)` — sets ASSEMBLING + timeout; available but the new endpoint should set fields directly since begin_assembly assumes a lead booster is already assigned

**Schemas (`backend/app/schemas/order.py`):**
- `OrderBoosterResponse`, `OrderBoosterListResponse`, `GroupStatusResponse` — all ready for reuse
- `OrderResponse` already includes `assembly_status`, `required_boosters`, `role_template_override`

**Frontend Components:**
- `GroupComposition.tsx` — renders assembly progress, slots, roles with colors. Already handles 0-slot (empty) state
- `assemblyStatusConfig` in `utils/admin.ts` — badge styles for assembling/ready/in_progress/completed
- `OrdersTab.tsx` already has `isMultiBoosterOrder()` helper and renders GroupComposition in slide panel
- `services/api/orders.ts` has `OrderBooster` TypeScript interface

**Existing Endpoints (do not recreate):**
- `POST /admin/orders/{id}/assign` — assigns lead booster + dual-write + begin_assembly for multi
- `POST /admin/orders/{id}/assembly/approve` — READY → IN_PROGRESS transition
- `GET /orders/{id}/boosters` — assembly composition view
- All 8 bot recruitment endpoints in `bot.py` router

### Key Design Decisions

1. **Admin orders start in CONFIRMED status** — Admin-created orders skip the PENDING → CONFIRMED payment flow since admin implicitly confirms them.

2. **Assembly starts at creation for multi-booster** — When `required_boosters > 1`, set `assembly_status=ASSEMBLING` and `assembly_timeout_at` directly on the Order. Do NOT call `begin_assembly()` because that function assumes a lead booster is already assigned. The admin will assign a lead booster later via the existing `POST /admin/orders/{id}/assign` endpoint.

3. **`role_template_override` format** — JSON dict mapping role strings to counts: `{"tank": 1, "healer": 1, "mdps": 2, "rdps": 1}`. Validate that:
   - All keys are valid `BoosterRole.value` strings (excluding "lead" — lead is assigned separately)
   - All values are positive integers
   - Sum of values equals `required_boosters`

4. **Payout display is preview only** — The response includes `payout_per_booster` as a computed read-only field. Actual payout amounts are locked when `start_order()` is called (Story 4.2+). The preview uses the same `calculate_payout_per_booster()` function for consistency.

5. **Single-booster orders through admin** — When `required_boosters=1` (default), the endpoint creates a standard order with `assembly_status=NULL`. No role template needed. This provides a unified admin order creation path.

### Architecture Compliance

**Backend patterns to follow:**
- Router: `@router.post("/orders", response_model=AdminOrderResponse)` in `admin.py`, requires `admin = Depends(get_admin_user)`
- Use `generate_order_number()` from `app.services.order_service` (or wherever it lives — check import)
- Use `generate_payment_code()` for the payment verification code
- Use `_utc_now_naive()` for all datetime fields
- Use `selectinload()` for any relationships in the response
- Audit log: use existing `record_audit_log()` pattern from other admin endpoints
- WebSocket: broadcast `{"type": "order_update", "data": {...}}` via `ConnectionManager`

**Frontend patterns to follow:**
- Component: `PascalCase.tsx` in `components/admin/`
- API: add to `admin.ts` in `services/api/`, export through barrel `services/api.ts`
- State: TanStack Query `useMutation` for create, `useQuery` for service list
- Styling: Tailwind only, use `wow-gold`, `wow-card`, `midnight-*` theme tokens
- Form: controlled inputs with `useState`, not `react-hook-form` (project doesn't use it)
- Modal/Panel: follow existing slide panel pattern from `OrdersTab.tsx`

**Database: NO migration needed** — All required columns (`required_boosters`, `role_template_override`, `assembly_status`, `assembly_timeout_at`) already exist on the `orders` table from migration `002_multi_booster`.

### Library & Framework Requirements

| Technology | Version | Usage in This Story |
|---|---|---|
| FastAPI | 0.128.0 | Admin router endpoint, dependency injection |
| Pydantic | 2.12.5 | `AdminOrderCreate` schema, `field_validator` |
| SQLAlchemy | 2.0.46 | Order model creation, `selectinload` |
| React | 19.2.4 | Form component |
| TanStack Query | 5.90.20 | `useMutation` for create, `useQuery` for services |
| Axios | 1.13.4 | HTTP client via `adminApi` |
| Tailwind CSS | 3.4.0 | Form styling |

### File Structure Requirements

**Files to CREATE:**
- `frontend/src/components/admin/CreateOrderModal.tsx` — Admin order creation form with multi-booster configuration

**Files to MODIFY:**
- `backend/app/schemas/order.py` — Add `AdminOrderCreate` and `AdminOrderResponse` schemas
- `backend/app/routers/admin.py` — Add `POST /admin/orders` endpoint
- `frontend/src/services/api/admin.ts` — Add `createOrder()` method and types
- `frontend/src/services/api.ts` — Barrel re-export if new types needed
- `frontend/src/pages/admin/tabs/OrdersTab.tsx` — Add "Create Order" button that opens CreateOrderModal

**Files to READ (reference only):**
- `backend/app/services/assembly_service.py` — `calculate_payout_per_booster()`, `ASSEMBLY_TIMEOUT_MINUTES`
- `backend/app/routers/orders.py` — `create_order()` function for reference on order creation flow (lines 918-1037+)
- `backend/app/models/order.py` — `Order`, `OrderBooster`, enum definitions
- `frontend/src/components/GroupComposition.tsx` — Reference for role display patterns
- `frontend/src/utils/admin.ts` — `assemblyStatusConfig`
- `frontend/src/pages/advertiser/CreateOrderPage.tsx` — Reference for existing order creation form pattern

### Testing Requirements

**Add tests to `backend/tests/test_multi_booster.py`** (extend existing `TestDualWriteAPI` class or add new `TestAdminOrderCreation` class):

| Test | What It Validates |
|---|---|
| `test_admin_create_single_booster_order` | POST /admin/orders with required_boosters=1 creates CONFIRMED order, assembly_status=NULL |
| `test_admin_create_multi_booster_order` | POST /admin/orders with required_boosters=5, role_template → CONFIRMED + ASSEMBLING |
| `test_admin_create_order_role_template_validation` | role_template sum != required_boosters → 422 |
| `test_admin_create_order_invalid_roles` | role_template with invalid role keys → 422 |
| `test_admin_create_order_payout_calculation` | Response includes correct payout_per_booster (integer math) |
| `test_admin_create_order_non_admin_rejected` | Customer/booster token → 403 |
| `test_admin_create_order_invalid_service` | Non-existent service_id → 404 |
| `test_admin_create_order_generates_codes` | order_number and payment_code are generated |

**Test infrastructure notes:**
- Use existing `admin_client` fixture from conftest.py
- Use existing seed service from session-scoped seed data
- Follow pattern: assert status code first, then JSON body
- Use `_utc_now_naive()` if asserting timestamps

### Previous Story Intelligence

**From Epic 3 Retrospective (applicable to this story):**

- **L1 — SQL aggregation mandatory**: Any endpoint computing filled/total slots must use `func.count()` at SQL level, not Python `len()`
- **L2 — "Extend, don't recreate"**: The most critical lesson. `OrderBooster`, `AssemblyService`, `GroupComposition` are all battle-tested. Build ON them, not beside them
- **L4 — Transfer learnings forward**: Capture dev notes from 4.1 code review for story 4.2
- **L9 — Validator consistency**: `AdminOrderCreate` validators must not conflict with `OrderCreate` validators for shared fields

**Pre-Epic 4 concern from retrospective:** 4 pre-existing test failures in `test_orders.py` — verify these are resolved before running the full test suite. If not, fix or skip them to avoid masking new regressions.

### Git Intelligence Summary

Recent commits (last 10):
```
6c01d0c fix: show assembling orders on booster MyOrders page and stats bar
e2776ab fix: add missing /config endpoint and register it in main.py
cf1a0aa fix: add missing useConfig hook and deploy previous session fixes
ec15d3a fix: booster MyOrders page filters by booster_id instead of customer_id
26bcac0 fix: TransitionType/ActorType enum name/value mismatch causing 500 on order creation
a0fd299 feat: implement stories 3.9 & 3.10 — smart recommendations and role-based matching
35f481a feat: implement story 3.8 — detailed performance dashboards
76c5266 feat: implement story 3.7 — view performance metrics
71a4ff7 feat: implement story 3.6 — view earnings dashboard
0ced6e2 feat: implement story 3.5 — mark orders as completed
```

**Key observations:**
- Recent fixes addressed assembly-related bugs (assembling orders visibility, enum mismatches) — verify these are solid before building on top
- Story implementation commits are clean, single-purpose (`feat: implement story X.Y`)
- The `TransitionType/ActorType` enum fix (26bcac0) is relevant — production enum values are UPPERCASE

### Project Context Reference

See `_bmad-output/project-context.md` for comprehensive rules. Key rules for this story:
- `_utc_now_naive()` for all datetimes (asyncpg rejects tz-aware)
- `expire_on_commit=False` on sessions
- `selectinload()` for relationships (never lazy-load in async)
- Production enums are UPPERCASE
- `from_attributes=True` on Pydantic response models
- Integer arithmetic for all gold calculations
- No `TODO`, `FIXME`, stubs, or placeholder logic

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6 (claude-opus-4-6)

### Debug Log References

None — no debug sessions required.

### Completion Notes List

- All 5 tasks (35 subtasks) completed in a single session
- AdminOrderCreate schema validates role_template keys against BoosterRole enum (excluding LEAD), sum against required_boosters
- Admin-created orders start in CONFIRMED status with gold_paid = total_gold (skip payment flow)
- Multi-booster orders (required_boosters > 1) auto-set assembly_status=ASSEMBLING and assembly_timeout_at
- Payout preview uses existing `calculate_payout_per_booster()` from assembly_service — no new math logic
- Verification code uniqueness retry loop (100 attempts) prevents collision
- Frontend CreateOrderModal follows existing SlidePanel pattern with live payout calculator
- 8/8 new tests pass; test_orders.py (48 tests) all pass — the 4 pre-existing failures mentioned in story notes are resolved
- Pre-existing failures in test_recruitment.py (20 failures, bot_client auth) and test_order_edge_cases.py (6 failures, MissingGreenlet) are unrelated to this story
- **Design decision: `customer_id=admin.id`** — Admin-created orders set the admin as the customer_id since Order.customer_id is NOT NULL and no customer account exists at creation time. Orders are managed via Discord; customer association is deferred to a future story if needed
- **Code review fixes applied**: Replaced hardcoded BOOSTER_EARNINGS_RATE with `useBoosterEarningsRate()` hook, added Axios error detail extraction, added inactive service test, documented out-of-scope file changes

### Change Log

| File | Change |
|---|---|
| `backend/app/schemas/order.py` | Added `AdminOrderCreate` schema with role_template validator and `AdminOrderResponse` extending `OrderResponse` |
| `backend/app/routers/admin.py` | Added `POST /admin/orders` endpoint with service validation, order creation, assembly setup, audit log, and WebSocket broadcast |
| `backend/tests/test_multi_booster.py` | Added `TestAdminOrderCreation` class with 8 integration tests |
| `frontend/src/components/admin/CreateOrderModal.tsx` | New component: admin order creation form with multi-booster config, role slots, payout calculator |
| `frontend/src/services/api/admin.ts` | Added `AdminCreateOrderData`, `AdminOrderResponse` interfaces and `createOrder()` method |
| `frontend/src/services/api.ts` | Added barrel exports for `AdminCreateOrderData` and `AdminOrderResponse` |
| `frontend/src/pages/admin/tabs/OrdersTab.tsx` | Added "Create Order" gold button in header and `CreateOrderModal` component |
| `backend/tests/test_orders.py` | Fixed 2 pre-existing test assertions (custom order creation, booster PATCH test) |
| `frontend/src/pages/booster/RollingPage.tsx` | Refactored hardcoded 0.65 payout rate to `useBoosterEarningsRate()` hook |

### File List

**Created:**
- `frontend/src/components/admin/CreateOrderModal.tsx`

**Modified:**
- `backend/app/schemas/order.py`
- `backend/app/routers/admin.py`
- `backend/tests/test_multi_booster.py`
- `backend/tests/test_orders.py`
- `frontend/src/services/api/admin.ts`
- `frontend/src/services/api.ts`
- `frontend/src/pages/admin/tabs/OrdersTab.tsx`
- `frontend/src/pages/booster/RollingPage.tsx`
