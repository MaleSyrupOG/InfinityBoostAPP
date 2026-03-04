# Story 5.2: Admin Initiate Payouts with Verification Codes

Status: done
Created: 2026-03-04
Epic: 5 — Payment & Payout Management
Priority: High (critical path — blocks 5.3 booster confirmation and 5.4 lifecycle tracking)

## Story

As an admin,
I want to initiate booster payouts with payment verification codes,
so that gold transfers can be securely matched and verified.

## Acceptance Criteria

1. **Given** an admin views the payout queue with pending booster payouts
   **When** they select a payout to initiate
   **Then** a unique payout verification code is generated (same PAY-XXXXXX format)
   **And** the payout status advances from PENDING to INITIATED

2. **Given** an admin initiates a payout
   **When** the initiation is processed
   **Then** the booster is notified via Discord DM with the payout amount and verification code
   **And** the admin action is recorded in the audit log

3. **Given** an admin views the payout queue
   **When** the queue loads
   **Then** payouts are displayed with booster name, gold amount, order reference, and current status
   **And** bulk initiation is supported for processing multiple payouts

## Tasks / Subtasks

- [x] Task 1: Add payout queue endpoint that aggregates unpaid OrderBoosters (AC: 1, 3)
  - [x] 1.1 Create `GET /booster-payments/queue` endpoint in `booster_payments.py` — queries `OrderBooster` records where `payment_status=UNPAID` AND `status=COMPLETED`, joins `Order` and `User`, aggregates per booster: `booster_id`, `booster_name`, `booster_discord_id`, `total_unpaid_gold`, `order_count`, list of `{order_id, order_number, payout_amount}`
  - [x] 1.2 Add `PayoutQueueItem` and `PayoutQueueResponse` Pydantic schemas in `booster_payments.py` — fields: `booster_id (UUID)`, `booster_name (str)`, `booster_discord_id (str)`, `total_unpaid_gold (int)`, `order_count (int)`, `unpaid_orders: list[UnpaidOrderInfo]` where `UnpaidOrderInfo` has `order_id`, `order_number`, `payout_amount`, `completed_at`
  - [x] 1.3 Endpoint requires `get_admin_user` dependency — admin-only access

- [x] Task 2: Add Discord DM notification on payout initiation (AC: 2)
  - [x] 2.1 Create `notify_bot_payment_initiated()` async function in `booster_payments.py` — sends webhook to `{BOT_WEBHOOK_URL}/webhook/payment-initiated` with payload: `booster_discord_id`, `amount`, `payment_code`, `order_numbers`, `admin_name`
  - [x] 2.2 Wire notification into `initiate_payment()` endpoint — add `BackgroundTasks` parameter, call `notify_bot_payment_initiated()` as background task after successful creation
  - [x] 2.3 Add webhook handler `handle_payment_initiated` in bot's webhook server (existing `WebhookServer` cog or equivalent) — sends DM embed to booster: title "Payout Initiated", fields for amount, verification code, order references, instruction to confirm via `/confirm-payout` or web UI

- [x] Task 3: Add audit logging to all payout state transitions (AC: 2)
  - [x] 3.1 Add `PAYOUT_INITIATED` to `AuditAction` enum in `backend/app/models/audit.py` (existing `PAYOUT_MADE` stays for backward compatibility)
  - [x] 3.2 Add `PAYOUT_SENT` to `AuditAction` enum for mark-sent action
  - [x] 3.3 Add `PAYOUT_CANCELLED` to `AuditAction` enum for cancel action
  - [x] 3.4 In `initiate_payment()` — call `log_audit_event()` with `action=PAYOUT_INITIATED`, `resource_type="booster_payment"`, `resource_id=payment.id`, `details={"booster_id": str(booster.id), "booster_name": booster.discord_username, "amount": payment.amount, "order_ids": data.order_ids}`
  - [x] 3.5 In `mark_payment_sent()` — call `log_audit_event()` with `action=PAYOUT_SENT`, `resource_type="booster_payment"`, `resource_id=payment.id`, `details={"booster_name": payment.booster.discord_username, "amount": payment.amount}`
  - [x] 3.6 In `cancel_payment()` — call `log_audit_event()` with `action=PAYOUT_CANCELLED`, `resource_type="booster_payment"`, `resource_id=payment.id`, `details={"booster_name": ..., "amount": payment.amount, "reason": "admin_cancelled"}`
  - [x] 3.7 Import `log_audit_event` from `app.services.audit_service` and `AuditAction` from `app.models.audit` — add `Request` parameter to endpoints that need `ip_address`

- [x] Task 4: Add bulk initiation endpoint (AC: 3)
  - [x] 4.1 Create `BulkInitiateRequest` schema — `items: list[InitiatePaymentRequest]` (max 20 items per request)
  - [x] 4.2 Create `BulkInitiateResponse` schema — `results: list[BulkInitiateResult]` where each result has `booster_id`, `success (bool)`, `payment_id (UUID | None)`, `payment_code (str | None)`, `error (str | None)`
  - [x] 4.3 Create `POST /booster-payments/initiate-bulk` endpoint — iterates each item, creates BoosterPayment, generates code, catches per-item errors, returns aggregate results
  - [x] 4.4 Bulk endpoint sends Discord DM for each successful initiation via background tasks
  - [x] 4.5 Bulk endpoint logs one audit event per successful initiation

- [x] Task 5: Link BoosterPayment confirmation to OrderBooster.payment_status (AC: 1)
  - [x] 5.1 In `confirm_payment()` endpoint — after confirming BoosterPayment and creating Transaction records, update `OrderBooster.payment_status = PaymentStatus.PAID` for all order_ids covered by this payment where `OrderBooster.booster_id == payment.booster_id`
  - [x] 5.2 In `bot_confirm_payment()` endpoint — same OrderBooster.payment_status update
  - [x] 5.3 Import `OrderBooster` and `PaymentStatus` (from `order.py`) into `booster_payments.py`

- [x] Task 6: Frontend — enhance payout queue in BoosterPaysTab (AC: 3)
  - [x] 6.1 Add `getPayoutQueue()` to `boosterPaymentsApi` in `frontend/src/services/api/payments.ts` — calls `GET /booster-payments/queue`
  - [x] 6.2 Add `initiateBulk()` to `boosterPaymentsApi` — calls `POST /booster-payments/initiate-bulk`
  - [x] 6.3 In `BoosterPaysTab.tsx` — add "Payout Queue" section above existing "Earnings" and "Payment History" sections: query `getPayoutQueue()`, show DataTable with columns: booster name, total unpaid gold, order count, action button "Initiate Payout"
  - [x] 6.4 Add bulk select checkboxes to payout queue table — "Select All" checkbox + individual row checkboxes, "Initiate Selected" button that calls `initiateBulk()`
  - [x] 6.5 After bulk initiation success — show modal/panel listing generated payment codes per booster (admin needs these to send gold in-game)

- [x] Task 7: Write integration tests (AC: 1, 2, 3)
  - [x] 7.1 Create `backend/tests/test_booster_payments.py` with test fixtures (admin, booster users, completed orders with UNPAID OrderBoosters)
  - [x] 7.2 Test payout queue: `GET /booster-payments/queue` returns correct aggregation of unpaid OrderBoosters grouped by booster
  - [x] 7.3 Test initiate payment: `POST /booster-payments/initiate` creates BoosterPayment with PENDING status, returns PAY-XXXXXX code
  - [x] 7.4 Test mark-sent: `POST /{id}/mark-sent` transitions to AWAITING_CONFIRMATION
  - [x] 7.5 Test confirm payment: `POST /confirm` with correct code transitions to CONFIRMED, creates Transaction records, updates OrderBooster.payment_status to PAID
  - [x] 7.6 Test confirm with wrong code: returns 404 with no information leakage
  - [x] 7.7 Test confirm expired payment: returns 400
  - [x] 7.8 Test cancel payment: `POST /{id}/cancel` transitions to CANCELLED, cannot cancel CONFIRMED
  - [x] 7.9 Test bulk initiate: `POST /initiate-bulk` creates multiple payments, returns individual results
  - [x] 7.10 Test audit logging: verify AuditLog entries created for initiate, mark-sent, cancel
  - [x] 7.11 Test payout queue empty: returns empty list when no UNPAID COMPLETED OrderBoosters exist
  - [x] 7.12 Test authorization: non-admin users get 403 on all admin endpoints

## Dev Notes

### Existing Infrastructure — DO NOT Rebuild

**`BoosterPayment` model — EXISTS, fully functional:**
- Location: `backend/app/models/booster_payment.py`
- State machine: PENDING → AWAITING_CONFIRMATION → CONFIRMED / EXPIRED / CANCELLED
- Auto-generates PAY-XXXXXX code via `generate_payment_code()` from `app/utils/code_generation.py`
- 24-hour expiry with `is_expired` property
- Methods: `mark_as_sent()`, `confirm()`, `cancel()`, `expire()`
- Relationships: `booster` and `admin` to User model

**`booster_payments.py` router — EXISTS, needs EXTENSION only:**
- Location: `backend/app/routers/booster_payments.py`
- Already has: `POST /initiate`, `POST /{id}/mark-sent`, `GET /{id}/code`, `POST /{id}/cancel`, `GET /` (list), `GET /my-payments`, `POST /confirm`, `POST /bot/confirm`, `GET /bot/pending/{discord_id}`
- Missing: payout queue endpoint, bulk initiation, Discord DM on initiation, audit logging, OrderBooster linkage on confirmation

**`OrderBooster.payment_status` — EXISTS, needs linkage:**
- Location: `backend/app/models/order.py:274-278`
- Enum `PaymentStatus` (in order.py): `UNPAID`, `PAID`
- Currently set by manual admin action via `PATCH /admin/order-boosters/{id}/payment-status` (admin.py)
- NOT automatically updated when BoosterPayment is confirmed — this is the gap

**`BoosterPaysTab.tsx` — EXISTS, needs queue section:**
- Location: `frontend/src/pages/admin/tabs/BoosterPaysTab.tsx`
- Already shows earnings aggregation with `booster_totals` (includes `unpaid_order_ids`)
- Already has initiate payment mutation, mark-sent, cancel
- Missing: dedicated payout queue view, bulk initiation UI

**`payments.ts` API module — EXISTS:**
- Location: `frontend/src/services/api/payments.ts`
- Already exported from barrel `services/api.ts`
- Already has `boosterPaymentsApi` with all existing endpoints

**Discord webhook infrastructure — EXISTS:**
- `notify_bot_payment_confirmed()` in `booster_payments.py:397-420` — webhook for confirmation
- Backend → Bot: `{BOT_WEBHOOK_URL}/webhook/payment-confirmed` with `X-Bot-Key` auth
- Need to add: `{BOT_WEBHOOK_URL}/webhook/payment-initiated` webhook handler in bot

**Audit service — EXISTS:**
- `log_audit_event()` at `backend/app/services/audit_service.py` — uses `db.flush()` not commit
- `AuditAction` enum at `backend/app/models/audit.py` — already has `PAYOUT_MADE`
- Need to add: `PAYOUT_INITIATED`, `PAYOUT_SENT`, `PAYOUT_CANCELLED` values

**Admin earnings endpoint — EXISTS, provides queue data:**
- `GET /admin/earnings` at `backend/app/routers/admin.py:900-1006`
- Returns `booster_totals` with `total_unpaid` and `unpaid_order_ids` per booster
- The new `/booster-payments/queue` endpoint replaces/supplements this for the payout workflow specifically

### Key Design Decisions

1. **Extend, don't recreate** — The booster_payments router and model are fully functional. This story adds payout queue, Discord DM, audit logging, bulk initiation, and OrderBooster linkage. No model changes needed.

2. **No new migration** — BoosterPayment table already exists (baseline migration 001). OrderBooster.payment_status already exists. AuditAction enum values are Python-only (not DB enum). No Alembic migration required.

3. **Payout queue is a VIEW, not a new table** — `GET /booster-payments/queue` queries existing OrderBooster + Order + User tables with aggregation. No new database objects.

4. **Discord DM on initiation, not just confirmation** — AC2 explicitly requires booster notification when admin initiates. Existing `notify_bot_payment_confirmed` only fires on confirmation. Add parallel `notify_bot_payment_initiated`.

5. **Bulk initiation is per-item atomic** — Each payment in a bulk request succeeds or fails independently. Partial success is reported per-item. One failure does not block others.

6. **OrderBooster linkage on confirmation** — When BoosterPayment is confirmed, iterate its `order_ids` and set `OrderBooster.payment_status = PAID` for matching booster+order pairs. This replaces the manual `PATCH /admin/order-boosters/{id}/payment-status` workflow.

7. **Audit logging uses flush, not commit** — `log_audit_event()` calls `db.flush()`. The router commits. This follows the established service convention.

8. **PaymentStatus naming** — The epic's "PENDING → INITIATED" maps to the existing model's "PENDING → AWAITING_CONFIRMATION". No rename needed. The existing naming is more descriptive and already used in production frontend.

### Architecture Compliance

**Backend patterns to follow:**
- `get_settings()` for `bot_webhook_url`, `bot_api_key` — already used in `booster_payments.py:24-26`
- `selectinload()` for all relationship eager loading — never lazy load
- `_utc_now_naive()` for all timestamps — already used in `booster_payment.py`
- Service functions do NOT commit — routers own the commit
- `log_audit_event()` uses `db.flush()` — compatible with router commit pattern
- Background tasks for Discord webhooks — fire-and-forget, do not block response
- Production enum values are UPPERCASE

**Import patterns:**
- `from app.services.audit_service import log_audit_event` — already used in admin.py
- `from app.models.audit import AuditAction` — already used in admin.py
- `from app.models.order import OrderBooster, PaymentStatus as OrderPaymentStatus` — alias to avoid collision with `booster_payment.PaymentStatus`
- `from app.models.order import Order` — already imported in booster_payments.py

**CRITICAL — PaymentStatus collision:**
- `backend/app/models/order.py` has `PaymentStatus` enum: `UNPAID`, `PAID`
- `backend/app/models/booster_payment.py` has `PaymentStatus` enum: `PENDING`, `AWAITING_CONFIRMATION`, `CONFIRMED`, `EXPIRED`, `CANCELLED`
- In `booster_payments.py`, import order.py's version with alias: `from app.models.order import PaymentStatus as OrderPaymentStatus`
- The booster_payment.py PaymentStatus is already imported without alias

### Library & Framework Requirements

| Technology | Version | Usage in This Story |
|---|---|---|
| FastAPI | 0.128.0 | New endpoint + extending existing endpoints with audit logging |
| SQLAlchemy | 2.0.46 | Aggregation query for payout queue (func.sum, func.count, group_by) |
| Pydantic | 2.12.5 | New schemas for queue and bulk responses |
| httpx | (current) | Discord webhook calls (already used in booster_payments.py) |
| pytest | (current) | Integration tests against real DB |

### File Structure Requirements

**Files to CREATE:**
- `backend/tests/test_booster_payments.py` — Integration tests for payout queue, initiation, confirmation, bulk, audit

**Files to MODIFY:**
- `backend/app/routers/booster_payments.py` — Add payout queue endpoint, bulk initiation, Discord DM on initiation, audit logging, OrderBooster linkage on confirmation
- `backend/app/models/audit.py` — Add `PAYOUT_INITIATED`, `PAYOUT_SENT`, `PAYOUT_CANCELLED` to AuditAction enum
- `frontend/src/services/api/payments.ts` — Add `getPayoutQueue()` and `initiateBulk()` to `boosterPaymentsApi`
- `frontend/src/pages/admin/tabs/BoosterPaysTab.tsx` — Add Payout Queue section with bulk select and initiate

**Files to READ (reference only):**
- `backend/app/models/booster_payment.py` — BoosterPayment model (do not modify)
- `backend/app/models/order.py` — OrderBooster model, PaymentStatus enum
- `backend/app/services/audit_service.py` — log_audit_event function signature
- `backend/app/services/notification_service.py` — Existing notification patterns
- `backend/app/routers/admin.py` — Existing earnings endpoint pattern (lines 900-1006)

### Testing Requirements

**New test file: `backend/tests/test_booster_payments.py`**

Requires DB fixtures: admin user, booster user, completed orders with OrderBoosters (payment_status=UNPAID, payout_amount set). Use existing conftest.py patterns.

| Test | What It Validates |
|---|---|
| `test_payout_queue_aggregation` | Queue endpoint groups unpaid completed OrderBoosters by booster with correct totals |
| `test_payout_queue_excludes_paid` | Queue excludes OrderBoosters with payment_status=PAID |
| `test_payout_queue_excludes_incomplete` | Queue excludes OrderBoosters where order is not COMPLETED |
| `test_payout_queue_empty` | Returns empty list when nothing unpaid |
| `test_initiate_creates_payment` | POST /initiate creates BoosterPayment with PENDING status and PAY-XXXXXX code |
| `test_initiate_audit_logged` | AuditLog entry created with PAYOUT_INITIATED action |
| `test_mark_sent_transitions` | POST /{id}/mark-sent moves to AWAITING_CONFIRMATION |
| `test_mark_sent_audit_logged` | AuditLog entry created with PAYOUT_SENT action |
| `test_confirm_transitions_and_links` | POST /confirm with correct code transitions to CONFIRMED AND updates OrderBooster.payment_status to PAID |
| `test_confirm_creates_transactions` | PAYOUT Transaction records created for each order_id |
| `test_confirm_wrong_code` | Returns 404 with generic error (no information leakage) |
| `test_confirm_expired` | Returns 400 for expired codes |
| `test_cancel_transitions` | POST /{id}/cancel transitions to CANCELLED |
| `test_cancel_confirmed_rejected` | Cannot cancel already confirmed payment |
| `test_cancel_audit_logged` | AuditLog entry created with PAYOUT_CANCELLED action |
| `test_bulk_initiate_multiple` | POST /initiate-bulk creates multiple payments with individual results |
| `test_bulk_initiate_partial_failure` | One invalid booster_id doesn't block other initiations |
| `test_admin_only_access` | Non-admin users get 403 on queue, initiate, bulk, mark-sent, cancel |

**Test infrastructure notes:**
- Use session-scoped DB fixtures from conftest.py (existing pattern)
- Pre-authenticated `admin_client` and `booster_client` fixtures
- Create completed orders with OrderBoosters in test setup
- Set `payout_amount` on OrderBoosters using `calculate_payout_per_booster()` with `get_settings().booster_earnings_rate_bp`
- `base_url="http://localhost"` for httpx ASGITransport
- `NullPool` for test engine

### Previous Story Intelligence

**From Story 5.1 (most recent in this epic):**
- Migrated payout calculation to integer basis-point arithmetic — `calculate_payout_per_booster(total_gold, num_boosters, rate_bp)` in `assembly_service.py`
- Added `estimate_payout_per_booster()` safe display helper (returns 0 instead of raising)
- `booster_earnings_rate_bp` setting at `config.py` with `Field(ge=1, le=10000)`
- Added `test_payout_calculation.py` with 12 pure unit tests
- Alembic unchanged at 020_assembly_timeout_notify — no new migration needed for 5.1 or 5.2

**From Story 5.1 Code Review findings:**
- H1: `calculate_payout_per_booster()` raises ValueError for small gold amounts — display endpoints must use `estimate_payout_per_booster()` instead
- M4: Inline calculations bypassed validation — replaced with function calls
- L2: Local imports moved to module-level — follow this pattern

**From Epic 4 Retrospective (patterns):**
- L2 "Extend, don't recreate" — BoosterPayment model and router exist, extend them
- L5 "Mock external dependencies" — Discord webhooks are fire-and-forget background tasks, no mocking needed in integration tests
- L3 "Service functions do NOT commit" — `log_audit_event()` uses `db.flush()`, router commits

**Cross-story context in Epic 5:**
- Story 5.3 (Booster confirm payout receipt) will USE the confirmation endpoint — the `POST /confirm` endpoint already exists, 5.3 focuses on booster-side UX (web + Discord)
- Story 5.4 (Payment lifecycle tracking) extends the state machine — may add states. Our PENDING → AWAITING_CONFIRMATION → CONFIRMED flow is the foundation
- Story 5.5 (Edge cases) handles timeout detection, disputes, double-confirmation — current code already rejects double-confirm and expired codes

### Git Intelligence Summary

Recent commits (last 5):
```
8d2a5b8 feat: story 5.1 — integer basis-point payout calculation with safe display helpers
bee50bc feat: story 4.6 — assembly edge case handling with timeout detection and partial approve
d7806da feat: story 4.5 — real-time group composition with timeout UI controls
f15d8ac feat: story 4.4 — accept/decline invitations with role capacity and enhanced DMs
2646919 feat: story 4.3 — DM invitations with role, payout, and duration details
```

**Key observations for 5.2:**
- Commit pattern: `feat: story X.Y — description`
- `booster_payments.py` router was created in v1 baseline — fully functional but lacks queue/audit/DM features
- `BoosterPaysTab.tsx` already has comprehensive earnings and payment UI — extend, don't replace
- Discord webhook pattern established in stories 4.3-4.6 — follow same `background_tasks.add_task()` pattern
- Audit logging pattern from admin.py — follow same `log_audit_event()` call pattern

### Project Context Reference

See `_bmad-output/project-context.md` for comprehensive rules. Key rules for this story:
- Integer arithmetic for all gold calculations — payout_amount is BigInteger
- `get_settings()` with `lru_cache` for bot_webhook_url, bot_api_key
- `from_attributes=True` on Pydantic response models
- `selectinload()` for relationship eager loading — never lazy load
- Background tasks for webhook calls — fire-and-forget, log failures
- `_utc_now_naive()` for all timestamps
- Production enum values are UPPERCASE
- No `TODO`, `FIXME`, stubs, or placeholder logic
- Tests run against real PostgreSQL via SSH tunnel
- `base_url="http://localhost"` for test client

### Scope Summary

This story extends the existing booster payment infrastructure with 4 new capabilities:

1. **Payout Queue** (`GET /booster-payments/queue`): Auto-populated from unpaid completed OrderBoosters, aggregated per booster — replaces manual "which boosters need paying?" workflow
2. **Discord DM on Initiation**: `notify_bot_payment_initiated()` webhook + bot handler — booster knows immediately when payout starts
3. **Audit Logging**: 3 new AuditAction values + `log_audit_event()` calls on initiate/mark-sent/cancel — full audit trail for financial operations
4. **Bulk Initiation** (`POST /booster-payments/initiate-bulk`): Process multiple payouts at once — reduces admin repetitive work
5. **OrderBooster Linkage**: On confirmation, update `OrderBooster.payment_status = PAID` — closes the loop between BoosterPayment and OrderBooster tracking

No new database tables. No Alembic migration. Extends existing router, model enum, and frontend components.

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

- `test_initiate_audit_logged` failed because `payment.id` was `None` when passed to `log_audit_event()`. SQLAlchemy `default=uuid.uuid4` is a Python-side default applied at flush time, not construction time. Fix: added `await db.flush()` after `db.add(payment)` before referencing `payment.id`.

### Completion Notes List

- All 7 tasks completed. 17/17 tests passing. No regressions in full suite (581 items).
- No Alembic migration needed — AuditAction enum values are Python-only, not DB ENUM.
- Discord DM webhook uses existing `notify_bot_payment_confirmed` pattern with new `/webhook/payment-initiated` endpoint.
- Bulk initiation supports partial failure — each item succeeds/fails independently.
- OrderBooster.payment_status automatically set to PAID on BoosterPayment confirmation.
- Critical bug fix: `await db.flush()` required after `db.add(payment)` in both `initiate_payment()` and `initiate_bulk_payments()` to populate `payment.id` before audit logging.

### File List

**Modified:**
- `backend/app/routers/booster_payments.py` — Added payout queue endpoint, bulk initiation, Discord DM on initiation, audit logging (3 actions), OrderBooster linkage on confirmation, flush-before-audit fix
- `backend/app/models/audit.py` — Added `PAYOUT_INITIATED`, `PAYOUT_SENT`, `PAYOUT_CANCELLED` to AuditAction enum
- `frontend/src/services/api/payments.ts` — Added `getPayoutQueue()`, `initiateBulk()`, types `PayoutQueueItem`, `BulkInitiateResult`
- `frontend/src/services/api.ts` — Re-exported new types from payments.ts
- `frontend/src/pages/admin/tabs/BoosterPaysTab.tsx` — Added Payout Queue section with bulk select/initiate UI, payment code results modal

**Created:**
- `backend/tests/test_booster_payments.py` — 17 integration tests covering queue, initiation, mark-sent, confirm+linkage, cancel, bulk, audit logging, authorization
