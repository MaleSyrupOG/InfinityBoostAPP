# Story 5.4: Payment Status Lifecycle Tracking

Status: done
Created: 2026-03-07
Epic: 5 — Payment & Payout Management
Priority: High (blocks 5.5 edge cases and 5.6 payout history)

## Story

As a system,
I want to track payment status through a defined lifecycle (PENDING -> AWAITING_CONFIRMATION -> CONFIRMED),
so that all payment states are auditable and transparent.

## Acceptance Criteria

1. **Given** a payout exists in the system
   **When** a status transition is triggered
   **Then** only valid transitions are allowed:
   - PENDING -> AWAITING_CONFIRMATION (admin marks sent)
   - PENDING -> CANCELLED (admin cancels)
   - PENDING -> EXPIRED (timeout)
   - AWAITING_CONFIRMATION -> CONFIRMED (booster confirms)
   - AWAITING_CONFIRMATION -> CANCELLED (admin cancels)
   - AWAITING_CONFIRMATION -> EXPIRED (timeout)
   **And** invalid transitions (e.g., PENDING -> CONFIRMED, CONFIRMED -> anything) are rejected with a clear error

2. **Given** a payout transitions between states
   **When** the transition occurs
   **Then** the transition is recorded in the audit log with actor identity and timestamp
   **And** the BoosterPayment model enforces transition rules at the model level (not just router guards)

3. **Given** an admin or booster views a payout
   **When** the payment details load
   **Then** the full lifecycle history is displayed: creation time, initiation (sent) time, confirmation time
   **And** the current status is clearly indicated with a visual lifecycle indicator

## Tasks / Subtasks

- [x] Task 1: Enforce strict transitions in BoosterPayment model (AC: 1, 2)
  - [x] 1.1 Add `_validate_transition(target_status)` private method to `BoosterPayment` — define allowed transitions map: `{PENDING: [AWAITING_CONFIRMATION, CANCELLED, EXPIRED], AWAITING_CONFIRMATION: [CONFIRMED, CANCELLED, EXPIRED]}`, terminal states `[CONFIRMED, CANCELLED, EXPIRED]` have no valid transitions. Raise `ValueError` with descriptive message on invalid transition.
  - [x] 1.2 Update `mark_as_sent()` — call `_validate_transition(AWAITING_CONFIRMATION)` before setting status; keep `sent_at` timestamp assignment
  - [x] 1.3 Update `confirm()` — call `_validate_transition(CONFIRMED)` before setting status; keep `confirmed_at` timestamp assignment. **This enforces AWAITING_CONFIRMATION -> CONFIRMED only (mark-sent becomes mandatory)**
  - [x] 1.4 Update `cancel()` — call `_validate_transition(CANCELLED)` before setting status
  - [x] 1.5 Update `expire()` — call `_validate_transition(EXPIRED)` before setting status

- [x] Task 2: Refactor router confirm endpoints to use model validation (AC: 1, 2)
  - [x] 2.1 Extract shared `_process_payment_confirmation(payment, db)` helper function in `booster_payments.py` — contains the duplicated order-processing logic from `confirm_payment()` and `bot_confirm_payment()`: parse order_ids, create PAYOUT transactions, update OrderBooster.payment_status, audit log. Returns `(order_numbers: list[str], orders_updated: int)`.
  - [x] 2.2 Refactor `confirm_payment()` — replace inline status guards with try/except around `payment.confirm()`. Catch `ValueError` → return appropriate HTTPException. Replace inline order processing with `_process_payment_confirmation()`. Keep booster DM + admin notification background tasks.
  - [x] 2.3 Refactor `bot_confirm_payment()` — same pattern: try/except around `payment.confirm()`, catch ValueError → return `{"success": false, "error": "Invalid request"}`. Replace inline order processing with `_process_payment_confirmation()`. Keep admin notification background task.
  - [x] 2.4 Refactor `mark_payment_sent()` — replace inline status guard with try/except around `payment.mark_as_sent()`. Catch ValueError → HTTPException.
  - [x] 2.5 Refactor `cancel_payment()` — replace inline status guard with try/except around `payment.cancel()`. Catch ValueError → HTTPException.
  - [x] 2.6 Remove the M2 comment from 5.3 code review — mark-sent is now mandatory per this story's AC1.

- [x] Task 3: Add lifecycle display to admin Payment Detail panel (AC: 3)
  - [x] 3.1 Create `LifecycleStep` component in `frontend/src/pages/admin/tabs/BoosterPaysTab.tsx` (inline) — vertical timeline showing 3 steps: Created, Sent, Confirmed. Each step shows timestamp (if reached) and actor name. Incomplete steps are grayed out. Current step is highlighted.
  - [x] 3.2 Wire lifecycle timeline into the existing Payment Detail slide panel in BoosterPaysTab — render above the existing payment fields. Added `sent_at` and `admin_name` to PaymentRow interface.
  - [x] 3.3 Add status-specific action guidance in the Payment Detail panel: PENDING shows "Mark as Sent to proceed", AWAITING_CONFIRMATION shows "Waiting for booster to confirm with code", CONFIRMED shows "Payment complete".

- [x] Task 4: Add lifecycle display to booster EarningsPage (AC: 3)
  - [x] 4.1 Enhance pending payment items in EarningsPage — add a mini lifecycle indicator showing which stage the payment is at (Initiated > Sent > Confirmed) with color coding for reached/pending stages.
  - [x] 4.2 Enhance Payment History items — show compact lifecycle timestamps: created > sent > confirmed dates.

- [x] Task 5: Write integration tests (AC: 1, 2, 3)
  - [x] 5.1 Add tests to existing `backend/tests/test_booster_payments.py` — do NOT create a new file
  - [x] 5.2 Test strict transition: PENDING -> CONFIRMED rejected (previously allowed, now must return 400)
  - [x] 5.3 Test strict transition: PENDING -> AWAITING_CONFIRMATION -> CONFIRMED succeeds (full lifecycle)
  - [x] 5.4 Test strict transition: CONFIRMED -> CANCELLED rejected (terminal state)
  - [x] 5.5 Test strict transition: EXPIRED -> CONFIRMED rejected (terminal state)
  - [x] 5.6 Test bot_confirm rejects PENDING status (must be AWAITING_CONFIRMATION first)
  - [x] 5.7 Test full lifecycle with OrderBooster linkage (via test_lifecycle_full_flow)
  - [x] 5.8 Test lifecycle timestamps populated correctly: created_at always set, sent_at set after mark-sent, confirmed_at set after confirm
  - [x] 5.9 Updated 4 existing tests (test_confirm_transitions_and_links, test_cancel_confirmed_rejected, test_confirm_double_rejected, test_my_payments_reflects_confirmed) to include mark-sent step

## Dev Notes

### Breaking Behavior Change

**PENDING -> CONFIRMED is no longer allowed.** In story 5.3, a booster could confirm a payment that was still in PENDING status (before admin clicked "mark sent"). Story 5.4 enforces the full lifecycle: admin MUST mark the payment as sent before the booster can confirm. This matches the epic's AC ("invalid transitions e.g. PENDING -> CONFIRMED are rejected").

**Impact:**
- Boosters who try to confirm before admin marks sent will get an error
- The admin workflow becomes: Initiate → Send gold in-game → Click "Mark Sent" → Booster enters code
- This is the intended flow per FR42 and the epic definition

### Existing Infrastructure — DO NOT Rebuild

**`BoosterPayment` model — EXISTS:**
- Location: `backend/app/models/booster_payment.py`
- Statuses: PENDING, AWAITING_CONFIRMATION, CONFIRMED, EXPIRED, CANCELLED
- Methods: `mark_as_sent()`, `confirm()`, `cancel()`, `expire()`
- Timestamps: `created_at`, `sent_at`, `confirmed_at`, `expires_at`
- Relationships: `booster` (User), `admin` (User)
- Property: `is_expired` — checks expires_at against current time

**AuditLog — EXISTS, already tracks all payment transitions:**
- `PAYOUT_INITIATED` — logged in `initiate_payment()` and `initiate_bulk_payments()`
- `PAYOUT_SENT` — logged in `mark_payment_sent()`
- `PAYOUT_CANCELLED` — logged in `cancel_payment()`
- `PAYOUT_CONFIRMED` — logged in `confirm_payment()` and `bot_confirm_payment()`
- All entries include `resource_type="booster_payment"`, `resource_id=str(payment.id)`, actor user, timestamp

**Confirm endpoints — EXISTS, have duplicated logic:**
- `confirm_payment()` (JWT, line 747): ~80 lines of status guards + order processing
- `bot_confirm_payment()` (X-Bot-Key, line 868): ~80 lines of identical logic
- Story 5.3 acknowledged this as tech debt to address in 5.4 — extract shared helper

**Response schemas — EXISTS, already return lifecycle timestamps:**
- `PaymentResponse` (admin): includes `created_at`, `sent_at`, `confirmed_at`, `admin_name`, `booster_name`, `status`
- `BoosterPaymentResponse` (booster): includes `created_at`, `sent_at`, `confirmed_at`, `status`, `admin_name`
- No new fields needed — the data is already in the response

**Admin UI — EXISTS:**
- `BoosterPaysTab.tsx` (1014 lines): Payment History table + Payment Detail slide panel
- Payment Detail panel shows payment fields but NO lifecycle timeline
- "Cancel Payment" button already present for pending/awaiting payments

**Booster UI — EXISTS:**
- `EarningsPage.tsx` (280 lines): Pending Payments list + Payment History
- Shows individual timestamps but no lifecycle view

### Key Design Decisions

1. **Model-level validation, not router-level** — Moving transition guards INTO the model methods prevents any future endpoint from bypassing lifecycle rules. Routers catch ValueError and translate to HTTP errors.

2. **Shared `_process_payment_confirmation()` helper** — Extracts ~50 lines of duplicated order-processing logic from both confirm endpoints. Both endpoints call the helper after `payment.confirm()` succeeds. This resolves the tech debt flagged in story 5.3.

3. **No new database migration** — No schema changes. Transition validation is pure Python logic in the model. Lifecycle display uses existing timestamp fields and AuditLog entries.

4. **No new API endpoint for lifecycle** — The `PaymentResponse` and `BoosterPaymentResponse` schemas already return all lifecycle timestamps. The frontend can derive the lifecycle state from `status` + timestamps without a dedicated endpoint.

5. **No new AuditLog query endpoint** — Full audit log viewing is Epic 9 (Story 9.3). This story just ensures transitions are properly audited (already done) and displays lifecycle timestamps in the UI.

6. **ValueError for invalid transitions** — Standard Python exception, caught by routers. The model doesn't know about HTTP — it raises ValueError with a human-readable message like "Cannot transition from PENDING to CONFIRMED; must be AWAITING_CONFIRMATION".

### Architecture Compliance

**Backend patterns to follow:**
- `_validate_transition()` as private method on model — follows existing pattern of model methods owning state logic
- `_process_payment_confirmation()` as module-level async function (not a class method) — follows `notify_bot_payment_initiated()` pattern
- Service functions do NOT commit — `_process_payment_confirmation()` flushes, routers commit
- `selectinload()` for all relationship access — already done in both confirm endpoints
- AuditLog calls use `await db.flush()` not `await db.commit()` — router commits

**Frontend patterns to follow:**
- Inline components for small, page-specific UI (PaymentLifecycle inside BoosterPaysTab)
- Tailwind utility classes only — no CSS modules
- Use existing data from queries — no new API calls needed
- Status-conditional rendering with ternary/logical AND

**Bot — No changes needed:**
- Bot's `/confirm-payout` slash command calls backend API — transition rejection is handled by backend returning `{"success": false}`
- Bot webhook handlers are unchanged

### Library & Framework Requirements

| Technology | Version | Usage in This Story |
|---|---|---|
| FastAPI | 0.128.0 | Refactored router endpoints with model validation |
| SQLAlchemy | 2.0.46 | Model method enhancements (no schema changes) |
| React | 19.2.4 | PaymentLifecycle component, EarningsPage enhancements |
| Tailwind CSS | 3.4.0 | Timeline styling |

### File Structure Requirements

**Files to CREATE:**
- None (all changes go into existing files)

**Files to MODIFY:**
- `backend/app/models/booster_payment.py` — Add `_validate_transition()`, update all state methods
- `backend/app/routers/booster_payments.py` — Extract `_process_payment_confirmation()`, refactor all transition endpoints to use model validation
- `frontend/src/pages/admin/tabs/BoosterPaysTab.tsx` — Add PaymentLifecycle component to Payment Detail panel
- `frontend/src/pages/booster/EarningsPage.tsx` — Enhanced lifecycle display in pending payments and history
- `backend/tests/test_booster_payments.py` — 7 new tests for strict transitions

**Files to READ (reference only):**
- `backend/app/models/audit.py` — AuditAction enum (already has PAYOUT_CONFIRMED)
- `backend/app/services/audit_service.py` — `log_audit_event()` signature

### Testing Requirements

**Extend existing file: `backend/tests/test_booster_payments.py`**

Stories 5.2 and 5.3 have 22 tests. Story 5.4 adds:

| Test | What It Validates |
|---|---|
| `test_lifecycle_pending_to_confirmed_rejected` | Direct PENDING → CONFIRMED is now 400 (was 200 in 5.3) |
| `test_lifecycle_full_flow` | PENDING → mark-sent → AWAITING_CONFIRMATION → confirm → CONFIRMED succeeds |
| `test_lifecycle_confirmed_terminal` | CONFIRMED → cancel returns 400 (terminal state) |
| `test_lifecycle_expired_terminal` | EXPIRED → confirm returns 400 (terminal state) |
| `test_bot_confirm_rejects_pending` | Bot confirm on PENDING payment returns `{"success": false}` |
| `test_process_confirmation_creates_transactions` | Shared helper creates correct PAYOUT transactions and updates OrderBooster |
| `test_lifecycle_timestamps_populated` | After full lifecycle, created_at/sent_at/confirmed_at all populated |

**IMPORTANT: `test_confirm_transitions_and_links` from 5.2 needs updating** — This test confirms a PENDING payment directly (no mark-sent step). After 5.4, it must include a mark-sent step before confirm. Modify the existing test, do NOT delete it.

**Test infrastructure notes:**
- Use existing `booster_client`, `admin_client`, `booster2_client` fixtures
- `base_url="http://localhost"` for httpx ASGITransport
- All tests in the same file — do NOT create a new test file

### Previous Story Intelligence

**From Story 5.3 (most recent, same epic):**
- Added PAYOUT_CONFIRMED audit action + audit logging in both confirm endpoints
- Fixed integer division remainder in payout split (base_amount + remainder distribution)
- Created `bot/cogs/payments.py` with PaymentsCog and `/confirm-payout` slash command
- Added `notify_bot_payment_confirmed_admin()` webhook notification
- 5 new tests: ownership guard, double confirm, my-payments reflection, pending before confirm, cancelled rejection
- **Explicit tech debt note**: "Duplicate confirm logic — consider extracting shared helper in 5.4/5.5"
- **Code review M2**: Noted that PENDING→CONFIRMED was allowed; added comment saying it was "by design". Story 5.4 reverses this — mark-sent is now mandatory.

**Key lesson from 5.3**: `selectinload(BoosterPayment.admin)` is required on `bot_confirm_payment()` to access `payment.admin.discord_id` for admin notification. The shared `_process_payment_confirmation()` helper should NOT need relationship access — pass needed values as parameters.

### Git Intelligence Summary

Recent commits (last 5):
```
21365b5 feat: story 5.3 — booster confirm payout receipt with code review fixes
32026e0 docs: update Discord guide — payout-export is admin only
a110d85 fix: restrict /payout-export to Admin role only
d758967 docs: split Discord guide into 5 messages under 4000 chars each
cc104f2 docs: add Discord-formatted user guide for team distribution
```

**Key observations for 5.4:**
- Commit pattern: `feat: story X.Y — description`
- 5.3 modified `booster_payments.py`, `audit.py`, `EarningsPage.tsx`, `test_booster_payments.py`, created `bot/cogs/payments.py`
- 5.4 touches the same backend files but NOT bot files
- `booster_payments.py` is the main file (~1060 lines) — refactoring the confirm logic will reduce it

### Cross-Story Context in Epic 5

- **Story 5.3** (done): Booster confirm payout receipt — confirm endpoints, bot slash command, admin notification, EarningsPage enhancements
- **Story 5.5** (next): Payment edge cases — timeout detection, disputes, double-confirmation monitoring. Depends on 5.4's strict lifecycle being in place.
- **Story 5.6** (final): Complete payout history — pagination, search, summary stats. Depends on 5.4's lifecycle display foundation.

### Project Context Reference

See `_bmad-output/project-context.md` for comprehensive rules. Key rules for this story:
- Integer arithmetic for all gold calculations — payout_amount is BigInteger
- `_utc_now_naive()` for all timestamps
- `selectinload()` for relationship eager loading — never lazy load
- Service functions do NOT commit — routers own the commit
- `from_attributes=True` on Pydantic response models
- Production enum values are UPPERCASE
- No `TODO`, `FIXME`, stubs, or placeholder logic
- Tests run against real PostgreSQL via SSH tunnel
- `base_url="http://localhost"` for test client

### Scope Summary

This story enforces the payment lifecycle state machine with 3 main deliverables:

1. **Model-level transition validation** — `_validate_transition()` method ensures only valid status transitions occur. Terminal states (CONFIRMED, CANCELLED, EXPIRED) reject all further transitions. Mark-sent becomes mandatory before booster can confirm.

2. **Confirm logic DRY refactor** — Extract `_process_payment_confirmation()` shared helper, eliminating ~50 lines of duplicated code between JWT and bot confirm endpoints. Resolves tech debt flagged in 5.3.

3. **Lifecycle display** — Admin Payment Detail panel gets a visual timeline (Created → Sent → Confirmed). Booster EarningsPage gets lifecycle indicators on pending/confirmed payments.

No new database tables. No Alembic migration. No new API endpoints. No bot changes. Extends existing model, router, and frontend components.

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

No debug issues encountered.

### Completion Notes List

- Task 1: Added `_TRANSITIONS` class-level dict and `_validate_transition()` private method to BoosterPayment model. All state methods (mark_as_sent, confirm, cancel, expire) now validate transitions before mutating status. Terminal states (CONFIRMED, CANCELLED, EXPIRED) have no outbound edges — any transition attempt raises ValueError.
- Task 2: Extracted `_process_payment_confirmation()` shared async helper (~60 lines) that handles order processing, transaction creation, OrderBooster payment_status update, and audit logging. Both `confirm_payment()` (JWT) and `bot_confirm_payment()` (X-Bot-Key) now use this helper, eliminating ~50 lines of duplicated code. All router endpoints use try/except around model methods instead of inline status guards. Removed the 5.3 M2 comment — mark-sent is now mandatory.
- Task 3: Added `LifecycleStep` inline component to BoosterPaysTab.tsx. Payment Detail slide panel now shows a 3-step lifecycle timeline (Created → Sent → Confirmed) with timestamps, actor names, and status-specific guidance text. Added `sent_at` and `admin_name` fields to PaymentRow interface to support the display.
- Task 4: Enhanced EarningsPage pending payments with a mini lifecycle indicator (Initiated > Sent > Confirmed) showing progress via color coding. Enhanced Payment History with compact lifecycle timestamp display showing the full date chain.
- Task 5: Added 7 new integration tests covering strict lifecycle enforcement. Updated 4 existing tests to include mandatory mark-sent step before confirmation. Total test count: 29 (22 from 5.2/5.3 + 7 new).

### Change Log

- 2026-03-07: Story 5.4 implementation complete — model-level transition validation, confirm logic DRY refactor, lifecycle UI in admin and booster views, 7 new tests + 4 updated tests
- 2026-03-07: Code review fixes — fixed is_expired property to exclude EXPIRED status (eliminates redundant router guards), updated PayBooster instructions for mandatory mark-sent step, cleaned up redundant test assertion

### File List

- `backend/app/models/booster_payment.py` — Added `_TRANSITIONS` dict, `_validate_transition()` method, updated all state methods to validate before mutating
- `backend/app/routers/booster_payments.py` — Extracted `_process_payment_confirmation()` shared helper, refactored confirm/mark-sent/cancel endpoints to use model validation via try/except
- `frontend/src/pages/admin/tabs/BoosterPaysTab.tsx` — Added `LifecycleStep` component, lifecycle timeline in Payment Detail panel, added `sent_at`/`admin_name` to PaymentRow
- `frontend/src/pages/booster/EarningsPage.tsx` — Mini lifecycle indicator on pending payments, compact lifecycle timestamps on confirmed payments
- `backend/tests/test_booster_payments.py` — 7 new lifecycle tests, 4 existing tests updated with mark-sent step
