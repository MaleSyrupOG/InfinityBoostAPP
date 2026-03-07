# Story 5.5: Payment Edge Case Handling

Status: done
Created: 2026-03-07
Epic: 5 — Payment & Payout Management
Priority: Medium (enhances 5.4 lifecycle with monitoring and dispute handling)

## Story

As a system,
I want to handle payment edge cases including stale payouts and disputed amounts,
so that financial records are always accurate and no gold is lost or double-counted.

## Acceptance Criteria

1. **Given** a payout has been in AWAITING_CONFIRMATION status longer than the configured timeout (default: 12 hours)
   **When** the monitoring task detects the timeout
   **Then** the admin is alerted that a payout has not been confirmed
   **And** the booster is reminded to confirm receipt via DM

2. **Given** a booster disputes the payout amount
   **When** they flag the discrepancy from their Earnings page
   **Then** the admin receives a notification with the payment details and the booster's reason
   **And** the admin can cancel and re-initiate with the correct amount using existing workflows

3. **Given** a booster attempts to confirm the same payout twice
   **When** the duplicate confirmation is submitted
   **Then** the system rejects it with a message that the payout is already confirmed
   **And** no state change occurs
   **(ALREADY IMPLEMENTED in story 5.3 — `test_confirm_double_rejected` validates this)**

4. **Given** a verification code is entered that does not match any active payout
   **When** the confirmation is attempted
   **Then** the system returns an error with no information leakage about valid codes
   **(ALREADY IMPLEMENTED in story 5.2 — `test_confirm_wrong_code` validates this)**

## Tasks / Subtasks

- [x] Task 1: Add payment stale monitoring background task (AC: 1)
  - [x]1.1 Add `payment_stale_alert_hours: int = 12` setting to `backend/app/config.py` Settings class
  - [x]1.2 Add `PAYOUT_STALE_ALERT` to `AuditAction` enum in `backend/app/models/audit.py`
  - [x]1.3 Create `_monitor_stale_payments()` async background task in `backend/app/main.py` — follows existing SLA monitoring pattern: 5-minute polling interval, initial 180s offset stagger. Query BoosterPayment where status=AWAITING_CONFIRMATION AND sent_at < (now - payment_stale_alert_hours). Deduplication: skip payments that already have a PAYOUT_STALE_ALERT audit log entry in the last 24 hours. For each stale payment: log PAYOUT_STALE_ALERT audit event, send webhook to bot.
  - [x]1.4 Register `_monitor_stale_payments` task in lifespan startup (after existing tasks), store reference for graceful shutdown in lifespan shutdown.
  - [x]1.5 Create `notify_bot_payment_stale()` async function in `backend/app/routers/booster_payments.py` — sends webhook to `{BOT_WEBHOOK_URL}/webhook/payment-stale` with payload: `booster_discord_id`, `admin_discord_id`, `amount`, `payment_code`, `hours_stale`, `booster_name`.

- [x] Task 2: Add bot webhook handler for stale payment alerts (AC: 1)
  - [x]2.1 Add `handle_payment_stale()` handler in `bot/main.py` — verify X-Bot-Key (use `secrets.compare_digest`), extract booster_discord_id, admin_discord_id, amount, payment_code, hours_stale, booster_name from JSON body.
  - [x]2.2 Send DM to booster: amber-themed embed "Payment Awaiting Confirmation", fields: Amount, Code (monospace), Hours Waiting, instruction to use `/confirm-payout` or Earnings page.
  - [x]2.3 Send DM to admin: amber-themed embed "Stale Payment Alert", fields: Booster name, Amount, Code, Hours Waiting.
  - [x]2.4 Register route `/webhook/payment-stale` in `start_webhook_server()`.
  - [x]2.5 Return `{"success": true}` on success, log warning on DM failure (non-fatal).

- [x] Task 3: Add booster flag-amount endpoint (AC: 2)
  - [x]3.1 Add `PAYOUT_AMOUNT_FLAGGED` to `AuditAction` enum in `backend/app/models/audit.py`
  - [x]3.2 Add `FlagPaymentRequest` schema in `booster_payments.py`: `reason: str` (required, max 500 chars)
  - [x]3.3 Add `POST /booster-payments/{payment_id}/flag-amount` endpoint — Auth: JWT (`get_current_user`), ownership check (`payment.booster_id == user.id`), status guard (only AWAITING_CONFIRMATION — payment must have been sent). Creates PAYOUT_AMOUNT_FLAGGED audit log with details: amount, reason, booster_name. Sends background task `notify_bot_payment_flagged()` to DM admin. Returns `{"message": "Payment flagged for review", "payment_id": str}`.
  - [x]3.4 Create `notify_bot_payment_flagged()` async function — sends webhook to `{BOT_WEBHOOK_URL}/webhook/payment-flagged` with payload: `admin_discord_id`, `booster_name`, `amount`, `payment_code`, `reason`.

- [x] Task 4: Add bot webhook handler for flagged payments (AC: 2)
  - [x]4.1 Add `handle_payment_flagged()` handler in `bot/main.py` — verify X-Bot-Key, send DM to admin: red-themed embed "Payment Amount Disputed", fields: Booster, Amount, Code, Reason. Include instruction: "Review in admin dashboard. Cancel and re-initiate if adjustment needed."
  - [x]4.2 Register route `/webhook/payment-flagged` in `start_webhook_server()`.

- [x] Task 5: Add flag button to booster EarningsPage (AC: 2)
  - [x]5.1 Add `flagAmount` mutation to `boosterPaymentsApi` in `frontend/src/services/api/payments.ts` — `POST /booster-payments/{id}/flag-amount` with `{reason: string}` body.
  - [x]5.2 Add "Flag Amount" button on AWAITING_CONFIRMATION pending payment items in `EarningsPage.tsx` — opens a small inline form with reason textarea (max 500 chars) and Submit/Cancel buttons. On success: show green toast "Payment flagged for admin review". On error: show error message.
  - [x]5.3 After successful flag, disable the Flag button for that payment (prevent double-flagging). Use local state or invalidate query.

- [x]Task 6: Write integration tests (AC: 1, 2)
  - [x]6.1 Add tests to existing `backend/tests/test_booster_payments.py`
  - [x]6.2 Test flag-amount: booster flags AWAITING_CONFIRMATION payment → 200, audit entry created
  - [x]6.3 Test flag-amount ownership guard: booster B cannot flag booster A's payment → 403
  - [x]6.4 Test flag-amount status guard: cannot flag PENDING payment (not sent yet) → 400
  - [x]6.5 Test flag-amount status guard: cannot flag CONFIRMED payment → 400
  - [x]6.6 Test stale payment detection: create AWAITING_CONFIRMATION payment with old sent_at, verify monitoring query would find it (unit test the query logic)

## Dev Notes

### AC3 and AC4 — Already Implemented

**Double confirmation (AC3):** Fully handled in story 5.3. The model's `_validate_transition()` rejects CONFIRMED → CONFIRMED. The router returns 400 with "Payment cannot be confirmed from confirmed status". Test: `test_confirm_double_rejected` (28 tests passing).

**Wrong code / no info leakage (AC4):** Fully handled in story 5.2. Returns 404 "Invalid payment code" for unknown codes. Bot endpoint returns generic `{"success": false, "error": "Invalid request"}` for all error cases. Test: `test_confirm_wrong_code`.

**DO NOT reimplement these. They are done and tested.**

### Existing Infrastructure — DO NOT Rebuild

**Background task pattern — EXISTS in `main.py`:**
- SLA monitoring: 5-min polling, deduplication via in-memory set, webhook to bot
- Stuck order monitoring: 5-min polling with 150s offset, dedup via audit log
- Expired assignment: 60s polling with race condition protection
- All use `asyncio.create_task()`, stored for graceful shutdown
- All wrapped in try/except with `asyncio.CancelledError` handling

**Webhook notification pattern — EXISTS:**
- `notify_bot_payment_initiated()`, `notify_bot_payment_confirmed()`, `notify_bot_payment_confirmed_admin()` all in `booster_payments.py`
- Pattern: `httpx.AsyncClient` with 10s timeout, log warning on failure, no retry
- All use `{BOT_WEBHOOK_URL}/webhook/<name>` URL pattern

**Bot webhook handler pattern — EXISTS:**
- 25+ handlers in `bot/main.py`, all verify X-Bot-Key via `secrets.compare_digest()`
- DM embeds use `discord.Embed` with themed colors (gold=0xFFD700, green, red, amber)
- Error handling: `discord.Forbidden` (DMs disabled), `discord.HTTPException`

**Dispute system — EXISTS but not payment-specific:**
- `DisputesPage.tsx` has 7 categories including "payment"
- Full status flow: open → under_review → resolved
- Creates Discord ticket automatically
- Story 5.5 does NOT integrate with the dispute system — a lightweight "flag" workflow is sufficient for payment amount concerns. Full dispute integration is Epic 8 scope.

**AuditAction enum — EXISTS:**
- Already has: PAYOUT_INITIATED, PAYOUT_SENT, PAYOUT_CANCELLED, PAYOUT_CONFIRMED
- Story 5.5 adds: PAYOUT_STALE_ALERT, PAYOUT_AMOUNT_FLAGGED

**`boosterPaymentsApi` — EXISTS in `frontend/src/services/api/payments.ts`:**
- Has initiate, markSent, getCode, cancel, list, getPayoutQueue, initiateBulk, getMyPayments, confirm
- Story 5.5 adds: flagAmount

### Key Design Decisions

1. **Lightweight flag, not full dispute** — AC2 says "admin can review and resolve". The simplest resolution workflow: admin cancels the flagged payment and re-initiates with correct amount. No new "adjust amount" endpoint needed — reuses existing cancel + initiate flow. Full dispute integration (Epic 8) can link payment flags later.

2. **Audit-log deduplication for stale alerts** — Instead of an in-memory set (like SLA monitoring), stale payment alerts dedup against AuditLog entries with action=PAYOUT_STALE_ALERT and resource_id=payment_id in the last 24 hours. This survives backend restarts.

3. **No new payment status for flagged** — Payment stays in AWAITING_CONFIRMATION when flagged. The flag is just an audit event + admin notification. The admin acts on it using existing cancel/re-initiate flow.

4. **Stale alert dedup window = 24h** — Re-alerts for the same payment after 24 hours if still unconfirmed. Prevents spam while ensuring persistent issues aren't forgotten.

5. **Flag only for AWAITING_CONFIRMATION** — A booster can only flag a payment that's been sent (not PENDING). This prevents flagging before the admin has even sent gold.

### Architecture Compliance

**Backend patterns to follow:**
- Background task: `asyncio.create_task()`, stored in module scope, cancelled in lifespan shutdown
- Polling interval: 5 minutes (matches SLA monitoring)
- Webhook calls: `httpx.AsyncClient` with 10s timeout, fire-and-forget background task
- Audit log: `log_audit_event()` with resource_type="booster_payment"
- Service functions do NOT commit — routers/tasks own the commit
- `selectinload()` for all relationship access
- `_utc_now_naive()` for all timestamps

**Bot patterns to follow:**
- Webhook handlers: `secrets.compare_digest()` for key verification
- DM embeds: themed colors (amber for warnings/alerts, red for disputes)
- Error handling: `discord.Forbidden` + `discord.HTTPException`, log warning
- Return `{"success": true}` on success

**Frontend patterns to follow:**
- TanStack React Query `useMutation` for flag endpoint
- `queryClient.invalidateQueries(['my-payments'])` after flag
- Error display: `(error as any)?.response?.data?.detail`
- Tailwind utility classes only

### Library & Framework Requirements

| Technology | Version | Usage in This Story |
|---|---|---|
| FastAPI | 0.128.0 | New flag-amount endpoint |
| SQLAlchemy | 2.0.46 | Stale payment query with sent_at filter |
| httpx | (current) | Webhook notifications (stale + flag) |
| discord.py | 2.6.4 | Bot webhook handlers (stale + flag DMs) |
| React | 19.2.4 | Flag button + inline form on EarningsPage |
| TanStack Query | 5.90.20 | Flag mutation |

### File Structure Requirements

**Files to CREATE:**
- None (all changes go into existing files)

**Files to MODIFY:**
- `backend/app/config.py` — Add `payment_stale_alert_hours` setting
- `backend/app/models/audit.py` — Add PAYOUT_STALE_ALERT, PAYOUT_AMOUNT_FLAGGED actions
- `backend/app/main.py` — Add `_monitor_stale_payments()` background task + lifespan registration
- `backend/app/routers/booster_payments.py` — Add flag-amount endpoint, `notify_bot_payment_stale()`, `notify_bot_payment_flagged()`, FlagPaymentRequest schema
- `bot/main.py` — Add `handle_payment_stale()`, `handle_payment_flagged()` handlers + routes
- `frontend/src/services/api/payments.ts` — Add `flagAmount()` method
- `frontend/src/pages/booster/EarningsPage.tsx` — Add flag button + inline form
- `backend/tests/test_booster_payments.py` — 5 new tests

**Files to READ (reference only):**
- `backend/app/main.py` — Existing background task patterns (SLA monitoring at line 274)
- `backend/app/services/operations_service.py` — `check_stuck_orders()` dedup pattern

### Testing Requirements

**Extend existing file: `backend/tests/test_booster_payments.py`**

| Test | What It Validates |
|---|---|
| `test_flag_amount_success` | Booster flags AWAITING_CONFIRMATION payment → 200, audit entry created |
| `test_flag_amount_ownership_guard` | Booster B cannot flag booster A's payment → 403 |
| `test_flag_amount_pending_rejected` | Cannot flag PENDING payment → 400 |
| `test_flag_amount_confirmed_rejected` | Cannot flag CONFIRMED payment → 400 |
| `test_stale_payment_query` | AWAITING_CONFIRMATION payment with old sent_at is detected by query |

**Test infrastructure notes:**
- Use existing `booster_client`, `booster2_client`, `admin_client` fixtures
- `base_url="http://localhost"` for httpx ASGITransport
- Background task monitoring test is a unit test of the query logic, not the full async task

### Previous Story Intelligence

**From Story 5.4 (most recent, same epic):**
- Enforced strict lifecycle transitions at model level with `_validate_transition()`
- Extracted `_process_payment_confirmation()` shared helper
- Added lifecycle timeline to admin Payment Detail panel + booster EarningsPage
- Fixed `is_expired` to exclude EXPIRED status
- 28 tests passing (7 new + 4 updated from prior stories)
- Mark-sent is now mandatory before booster can confirm

**Key lesson from 5.4**: Router endpoints catch `ValueError` from model transition methods and translate to HTTPException. The flag-amount endpoint should follow this pattern for status validation.

### Git Intelligence Summary

Recent commits (last 5):
```
91986ad feat: story 5.4 — payment status lifecycle tracking with strict transitions
21365b5 feat: story 5.3 — booster confirm payout receipt with code review fixes
32026e0 docs: update Discord guide — payout-export is admin only
a110d85 fix: restrict /payout-export to Admin role only
d758967 docs: split Discord guide into 5 messages under 4000 chars each
```

### Cross-Story Context in Epic 5

- **Story 5.1** (done): Integer basis-point payout calculation
- **Story 5.2** (done): Admin initiate payouts, bulk initiation, audit logging
- **Story 5.3** (done): Booster confirm via web + Discord, admin notification
- **Story 5.4** (done): Strict lifecycle transitions, confirm DRY refactor, lifecycle UI
- **Story 5.6** (next): Complete payout history with pagination, search, and summary stats

### Project Context Reference

See `_bmad-output/project-context.md` for comprehensive rules. Key rules for this story:
- `_utc_now_naive()` for all timestamps
- `selectinload()` for relationship eager loading
- Service functions do NOT commit
- `from_attributes=True` on Pydantic response models
- Background tasks for webhook calls — fire-and-forget, log failures
- `base_url="http://localhost"` for test client
- No `TODO`, `FIXME`, stubs, or placeholder logic

### Scope Summary

This story adds 2 new edge-case handlers to the payment lifecycle:

1. **Stale payment monitoring** — Background task detects AWAITING_CONFIRMATION payments older than 12 hours, sends reminder DMs to booster and alert DMs to admin via bot webhook. Deduplicates against audit log (24h window). Follows existing SLA monitoring pattern.

2. **Payment amount flag** — Booster can flag a sent payment's amount as incorrect from EarningsPage. Creates audit entry, sends admin DM with details + reason. Admin resolves via existing cancel + re-initiate workflow. No new payment status.

AC3 (double confirmation) and AC4 (wrong code) are already implemented and tested — no work needed.

No new database tables. No Alembic migration. No new payment statuses. Extends existing background task infrastructure, webhook handlers, and frontend page.

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

No debug issues encountered.

### Completion Notes List

- Task 1: Added `payment_stale_alert_hours=12` config setting. Added `PAYOUT_STALE_ALERT` and `PAYOUT_AMOUNT_FLAGGED` audit actions. Created `stale_payment_monitoring_task()` in main.py — 5-min polling, 180s initial offset, queries AWAITING_CONFIRMATION payments older than threshold, deduplicates via 24h audit log window, sends webhook to bot. Registered in lifespan with graceful shutdown.
- Task 2: Added `handle_payment_stale()` and `handle_payment_flagged()` webhook handlers in bot/main.py. Stale handler sends amber DMs to both booster (reminder) and admin (alert). Flag handler sends red DM to admin with dispute details. Both use `secrets.compare_digest()`. Registered 2 new routes.
- Task 3: Added `FlagPaymentRequest` schema (reason: str, max 500 chars). Added `POST /booster-payments/{id}/flag-amount` endpoint with JWT auth, ownership check, AWAITING_CONFIRMATION status guard, audit logging, and admin DM webhook. Added `notify_bot_payment_flagged()` webhook function.
- Task 4: Bot webhook handlers for both stale and flagged payments (completed in Task 2).
- Task 5: Added `flagAmount()` to `boosterPaymentsApi`. Added "Flag Amount" button on AWAITING_CONFIRMATION payments in EarningsPage with inline reason form, submit/cancel buttons, error/success feedback. Query invalidation on success hides the flag form.
- Task 6: Added 5 new tests: flag success with audit verification, ownership guard (403), pending status guard (400), confirmed status guard (400), stale query detection with backdated sent_at.

### Change Log

- 2026-03-07: Story 5.5 implementation complete — stale payment monitoring background task, flag-amount endpoint with admin notifications, EarningsPage flag UI, 5 new integration tests
- 2026-03-07: Code review fixes — per-payment error isolation in stale monitoring loop, min_length=1 on flag reason, double-flag prevention via audit log dedup, added AuditLog import

### File List

- `backend/app/config.py` — Added `payment_stale_alert_hours` setting
- `backend/app/models/audit.py` — Added PAYOUT_STALE_ALERT, PAYOUT_AMOUNT_FLAGGED actions
- `backend/app/main.py` — Added `stale_payment_monitoring_task()` background task, registered in lifespan with graceful shutdown, added module-level imports for timedelta/timezone/select/selectinload
- `backend/app/routers/booster_payments.py` — Added FlagPaymentRequest schema, `flag_payment_amount()` endpoint, `notify_bot_payment_flagged()` webhook function
- `bot/main.py` — Added `handle_payment_stale()`, `handle_payment_flagged()` handlers + 2 routes in start_webhook_server()
- `frontend/src/services/api/payments.ts` — Added `flagAmount()` method to boosterPaymentsApi
- `frontend/src/pages/booster/EarningsPage.tsx` — Added flag button with inline reason form, flagAmountMutation, flaggingPaymentId/flagReason state
- `backend/tests/test_booster_payments.py` — 5 new tests: flag success, ownership guard, pending rejected, confirmed rejected, stale query
