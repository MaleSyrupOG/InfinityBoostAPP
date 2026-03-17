# Story 9.2: Two-Click Booster Assignment

Status: done

## Story

As an admin,
I want to assign boosters to orders with a two-click workflow,
so that order assignment is fast and doesn't create operational bottlenecks.

## Acceptance Criteria

1. **Given** an admin views a CONFIRMED order pending assignment **When** they click "Assign Booster" (click 1) **Then** a dropdown or modal shows available boosters with: name, rating, current workload, and specialties
2. **Given** an admin selects a booster from the list **When** they confirm the assignment (click 2) **Then** the order transitions to ASSIGNED status **And** the booster is notified via Discord DM **And** the assignment is recorded in the audit log
3. **Given** the selected booster is already at maximum workload **When** the assignment is attempted **Then** a warning is displayed but the admin can override and proceed
4. **Given** an admin needs to assign orders quickly during peak times **When** they use the assignment workflow **Then** the entire flow completes in 2 clicks with no additional confirmation dialogs

## Tasks / Subtasks

- [x] Task 1: Verify existing two-click workflow matches ACs (AC: #1, #2, #4)
  - [x] 1.1 Verified: "Assign Booster" button in SlidePanel for CONFIRMED/ROLLING orders
  - [x] 1.2 Verified: recommendations show name, rating, workload (X/Y), specialty badge, top choice badge
  - [x] 1.3 Verified: single click on "Assign" immediately assigns (no confirmation)
  - [x] 1.4 Verified: CONFIRMED → IN_PROGRESS for single-booster orders

- [x] Task 2: Add Discord DM notification on assignment (AC: #2)
  - [x] 2.1 Was missing — only WebSocket existed
  - [x] 2.2 Added: webhook POST to `bot:8080/webhook/notification` with title, message, order_number after commit

- [x] Task 3: Add audit log on assignment (AC: #2)
  - [x] 3.1 `execute_status_transition()` only creates OrderTransitionHistory, not AuditLog
  - [x] 3.2 Added: `log_audit_event(AuditAction.ORDER_ASSIGNED)` with booster_id, booster_name

- [x] Task 4: Fix capacity override for admin (AC: #3)
  - [x] 4.1 Verified: capacity_warning flag shows orange text for current/max workload
  - [x] 4.2 Fixed: at-capacity boosters now have orange "Assign" button (enabled), only below_min_rating disables
  - [x] 4.3 Changed from `disabled={!rec.is_eligible}` to `disabled={rec.below_min_rating}`

- [x] Task 5: Write tests for assignment flow (AC: #1, #2, #3)
  - [x] 5.1 test_assign_booster_success + test_assign_creates_order_booster_record
  - [x] 5.2 test_assign_non_booster_returns_400
  - [x] 5.3 test_assign_nonexistent_order_returns_404
  - [x] 5.4 test_assign_creates_audit_log
  - [x] 5.5 test_customer_cannot_assign

## Dev Notes

### Critical Context: Already Fully Built

The two-click booster assignment workflow is **100% implemented**:

**Backend** (`backend/app/routers/admin.py` lines 265-356):
- `POST /admin/orders/{order_id}/assign?booster_id=<uuid>` endpoint
- Validates booster role (BOOSTER or ADMIN)
- Creates OrderBooster record with LEAD role + ACTIVE status
- Single-booster → transitions to IN_PROGRESS via `execute_status_transition()`
- Multi-booster → begins assembly (stays CONFIRMED)
- Optimistic concurrency control with version checking
- WebSocket notification to customer and booster

**Backend** (`backend/app/routers/operations.py` lines 371-400):
- `GET /operations/booster-recommendations/{order_id}` endpoint
- Returns ranked recommendations with: booster_name, rating, score, current_orders, max_concurrent, has_specialty, capacity_warning, at_capacity, is_eligible, top_choice flags

**Frontend** (`frontend/src/pages/admin/tabs/OrdersTab.tsx` lines 693-790):
- "Assign Booster" button in SlidePanel footer (click 1)
- Inline recommendations list with: avatar, name, score, rating, workload (X/Y), specialty badge, top choice badge
- "Assign" button per booster (click 2) — no confirmation dialog
- Loading skeleton while recommendations load
- Success toast + query invalidation on completion

**What may need verification/fixing:**
1. **Discord DM notification** — the endpoint sends WebSocket but may not trigger Discord DM
2. **Audit log** — `execute_status_transition()` records transition history but may not create a separate `ORDER_ASSIGNED` audit entry
3. **Capacity override** — currently `is_eligible=false` disables the button; AC#3 says admin should be able to override with a warning

### Architecture Note

The OrderStatus enum does NOT have `ASSIGNED`. The spec's "ASSIGNED status" maps to `IN_PROGRESS` for single-booster orders (the state machine goes CONFIRMED → IN_PROGRESS). For multi-booster orders, assignment begins the assembly flow (stays CONFIRMED until all slots filled).

### Testing Standards

- Tests go in `backend/tests/test_disputes.py` or a new `backend/tests/test_admin.py` if preferred
- Use `admin_client` + `booster_user` fixtures
- Redis required for auth

### References

- [Source: _bmad-output/planning-artifacts/epics.md — Story 9.2, lines 2262-2286]
- [Source: backend/app/routers/admin.py — assign_booster endpoint, lines 265-356]
- [Source: backend/app/routers/operations.py — booster-recommendations endpoint, lines 371-400]
- [Source: frontend/src/pages/admin/tabs/OrdersTab.tsx — assignment UI, lines 693-790]
- [Source: backend/app/services/state_machine.py — CONFIRMED → IN_PROGRESS transition]

## Dev Agent Record

### Agent Model Used

### Debug Log References

### Completion Notes List

### File List
