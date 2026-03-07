# Story 5.6: Complete Payout History View

Status: done
Created: 2026-03-07
Epic: 5 — Payment & Payout Management (final story)
Priority: Medium (completes Epic 5)

## Story

As a booster,
I want to view my complete payout history with dates, amounts, and verification codes,
so that I can reconcile my earnings and track all past payments.

## Acceptance Criteria

1. **Given** a booster navigates to their payout history
   **When** the history loads
   **Then** all payouts are displayed in reverse chronological order with: date, gold amount, verification code (for confirmed), admin name, and status

2. **Given** a booster has many payouts
   **When** the history is displayed
   **Then** results are paginated with a configurable page size
   **And** the total count of payouts is shown

3. **Given** a booster wants to find a specific payout
   **When** they search by verification code or date range
   **Then** matching payouts are filtered and displayed
   **And** the search responds within <500ms

4. **Given** a booster views their payout history
   **When** summary statistics are displayed
   **Then** lifetime total confirmed gold, pending gold, and number of completed payouts are shown at the top

## Tasks / Subtasks

- [x]Task 1: Add paginated payout history endpoint (AC: 1, 2, 3, 4)
  - [x]1.1 Add `BoosterPaymentHistoryItem` schema in `booster_payments.py` — includes all `BoosterPaymentResponse` fields PLUS `payment_code: str | None` (exposed only for CONFIRMED payments, None for others to prevent code leakage before confirmation)
  - [x]1.2 Add `BoosterPaymentHistoryResponse` schema — `payments: list[BoosterPaymentHistoryItem]`, `total: int`, `summary: PaymentSummary`
  - [x]1.3 Add `PaymentSummary` schema — `total_confirmed_gold: int`, `total_pending_gold: int`, `confirmed_count: int`, `pending_count: int`
  - [x]1.4 Add `GET /booster-payments/my-history` endpoint — Auth: JWT (`get_current_user`), role check (BOOSTER or ADMIN). Parameters: `page: int = Query(1, ge=1)`, `page_size: int = Query(20, ge=1, le=100)`, `search: str | None = None` (matches payment_code prefix), `from_date: str | None = None`, `to_date: str | None = None` (ISO date strings). Query: all BoosterPayment where booster_id == user.id, ordered by created_at desc. Apply search filter (payment_code ILIKE), date range filter on created_at. Count query for total. Compute summary stats from unfiltered payments. Auto-expire stale codes on read (same as my-payments).

- [x]Task 2: Add frontend API method (AC: 1)
  - [x]2.1 Add `getMyHistory(params)` method to `boosterPaymentsApi` in `frontend/src/services/api/payments.ts` — `GET /booster-payments/my-history` with query params: `page`, `page_size`, `search`, `from_date`, `to_date`

- [x]Task 3: Enhance EarningsPage with full paginated history (AC: 1, 2, 3, 4)
  - [x]3.1 Add state for history pagination, search, and date range: `historyPage`, `historySearch`, `historyFromDate`, `historyToDate`
  - [x]3.2 Add `useQuery` for `getMyHistory()` with reactive params — refetch when page/search/dates change. Use `keepPreviousData: true` for smooth pagination.
  - [x]3.3 Add summary stats section above Payment History — 4 cards: Lifetime Confirmed Gold, Pending Gold, Completed Payouts count, Pending Payouts count. Uses `summary` from history response.
  - [x]3.4 Add search input for payment code above the payment list — debounced 300ms, placeholder "Search by code (PAY-...)".
  - [x]3.5 Add date range inputs (from/to) — simple HTML date inputs with Tailwind styling, side by side.
  - [x]3.6 Replace hardcoded `.slice(0, 10)` confirmed list with paginated history data — show each payment with: amount, status badge, admin name, payment code (if confirmed), created_at, lifecycle timestamps.
  - [x]3.7 Add pagination controls — "Previous" / "Next" buttons with current page and total pages display. Disable Previous on page 1, Next on last page.

- [x]Task 4: Write integration tests (AC: 1, 2, 3, 4)
  - [x]4.1 Add tests to existing `backend/tests/test_booster_payments.py`
  - [x]4.2 Test my-history returns paginated results with total count
  - [x]4.3 Test my-history search by payment code filters correctly
  - [x]4.4 Test my-history date range filter works
  - [x]4.5 Test my-history summary stats reflect correct totals
  - [x]4.6 Test my-history hides payment_code for non-CONFIRMED payments

## Dev Notes

### Existing Infrastructure — DO NOT Rebuild

**`GET /booster-payments/my-payments` — EXISTS, keep unchanged:**
- Location: `backend/app/routers/booster_payments.py:610-671`
- Returns `BoosterPaymentListResponse`: split pending/confirmed lists, `total_earned`
- Used by EarningsPage for dashboard quick view (Pending Payments section + quick stats)
- **Do NOT modify** — `my-history` is a separate endpoint for the full history view

**`BoosterPaymentResponse` — EXISTS, no payment_code:**
- Location: `booster_payments.py:90-102`
- Fields: id, amount, status, admin_name, created_at, sent_at, confirmed_at, expires_at, is_expired
- **Payment code intentionally hidden** from booster in this schema
- Story 5.6 adds a NEW schema (`BoosterPaymentHistoryItem`) that includes `payment_code` for CONFIRMED payments only

**Admin `GET /booster-payments` — EXISTS with pagination:**
- Location: `booster_payments.py:442-498`
- Pattern to follow: `page` + `page_size` params, count query, offset/limit
- Uses `PaymentResponse` schema (includes admin details)

**EarningsPage — EXISTS with hardcoded limit:**
- Location: `frontend/src/pages/booster/EarningsPage.tsx`
- Payment History section: `.slice(0, 10)` on confirmed payments (line ~321)
- Uses `my-payments` query for dashboard data
- Story 5.6 adds a SECOND query (`my-history`) for the paginated history section

**`boosterPaymentsApi` — EXISTS:**
- Location: `frontend/src/services/api/payments.ts`
- Methods: initiate, markSent, getCode, cancel, list, getPayoutQueue, initiateBulk, getMyPayments, confirm, flagAmount

### Key Design Decisions

1. **Separate endpoint, not extending my-payments** — `my-payments` returns split lists (pending/confirmed) for the dashboard. `my-history` returns a flat paginated list of all payments for the history view. Different use cases, different response shapes.

2. **Payment code exposed only for CONFIRMED** — `BoosterPaymentHistoryItem.payment_code` is populated only when `status == CONFIRMED`. For PENDING/AWAITING_CONFIRMATION/EXPIRED/CANCELLED, it's `None`. This prevents code exposure before confirmation while allowing reconciliation after.

3. **Summary stats from unfiltered payments** — The summary (total confirmed gold, pending gold, counts) always reflects ALL the booster's payments, regardless of search/date filters. This gives stable totals while the list can be filtered.

4. **Server-side pagination** — The history can grow large (hundreds of payments over time). Client-side pagination would require loading all data upfront. Server-side with offset/limit is appropriate.

5. **Simple date inputs, not DateRangePicker** — `DateRangePicker` is in `components/admin/shared/` and has admin-specific presets. Booster history uses simple native date inputs for consistency with the booster UI style.

6. **Search by payment code only** — The AC says "search by verification code or date range". Date range is a separate filter. Code search uses ILIKE with prefix matching (e.g., "PAY-AB" finds "PAY-AB1234").

### Architecture Compliance

**Backend patterns to follow:**
- Pagination: `page: int = Query(1, ge=1)`, `page_size: int = Query(20, ge=1, le=100)`, offset/limit
- Count query: `select(func.count()).select_from(BoosterPayment).where(...)`
- Date filtering: parse ISO date strings to datetime, filter `created_at >= from_date` / `created_at <= to_date`
- `selectinload(BoosterPayment.admin)` for admin_name access
- Auto-expire stale codes: iterate payments and call `expire()` on is_expired ones (same pattern as my-payments)
- `from_attributes=True` on response models

**Frontend patterns to follow:**
- TanStack React Query with `keepPreviousData: true` for pagination
- Debounced search input (300ms) via `setTimeout` / `clearTimeout`
- `queryClient.invalidateQueries` NOT needed — pagination queries use reactive params
- Tailwind utility classes only
- Error display: `(error as any)?.response?.data?.detail`

### Library & Framework Requirements

| Technology | Version | Usage in This Story |
|---|---|---|
| FastAPI | 0.128.0 | New paginated history endpoint |
| SQLAlchemy | 2.0.46 | Pagination queries with count |
| React | 19.2.4 | Enhanced EarningsPage with pagination/search |
| TanStack Query | 5.90.20 | Paginated query with reactive params |

### File Structure Requirements

**Files to CREATE:**
- None

**Files to MODIFY:**
- `backend/app/routers/booster_payments.py` — New schemas + `my-history` endpoint
- `frontend/src/services/api/payments.ts` — Add `getMyHistory()` method
- `frontend/src/pages/booster/EarningsPage.tsx` — Paginated history, search, date filter, summary stats
- `backend/tests/test_booster_payments.py` — 5 new tests

### Testing Requirements

| Test | What It Validates |
|---|---|
| `test_my_history_paginated` | Returns paginated results with correct total count |
| `test_my_history_search_by_code` | Code search filters correctly |
| `test_my_history_date_range` | Date range filter returns only matching payments |
| `test_my_history_summary_stats` | Summary stats reflect correct totals across all payments |
| `test_my_history_hides_code_for_pending` | payment_code is None for non-CONFIRMED payments |

### Previous Story Intelligence

**From Story 5.5 (most recent):**
- Added stale payment monitoring background task, flag-amount endpoint
- 33 tests passing
- Code review: added per-payment error isolation, min_length=1 on flag reason, double-flag prevention
- `AuditLog` import added to booster_payments.py router

**From Story 5.4:**
- Strict lifecycle transitions at model level
- `_process_payment_confirmation()` shared helper
- `is_expired` property now excludes EXPIRED status
- Lifecycle timeline UI in both admin and booster views

### Git Intelligence Summary

Recent commits:
```
b5816eb fix: story 5.5 code review — error isolation, input validation, double-flag prevention
0630f12 feat: story 5.5 — payment edge case handling with stale monitoring and amount flagging
91986ad feat: story 5.4 — payment status lifecycle tracking with strict transitions
21365b5 feat: story 5.3 — booster confirm payout receipt with code review fixes
```

### Cross-Story Context in Epic 5

- **Story 5.1** (done): Integer basis-point payout calculation
- **Story 5.2** (done): Admin initiate payouts, bulk initiation
- **Story 5.3** (done): Booster confirm via web + Discord
- **Story 5.4** (done): Strict lifecycle transitions, lifecycle UI
- **Story 5.5** (done): Stale monitoring, amount flagging
- **Story 5.6** (this): Complete payout history — **FINAL story in Epic 5**

### Scope Summary

This story adds a complete, paginated payout history view for boosters:

1. **Backend endpoint** — `GET /booster-payments/my-history` with pagination (page/page_size), code search (ILIKE), date range filter, and summary stats. New schema exposes `payment_code` for CONFIRMED payments only.

2. **Frontend history view** — Replaces hardcoded 10-item list with full paginated history including search input, date range filters, summary stats cards, and prev/next pagination controls.

No new database tables. No Alembic migration. No bot changes. Extends existing router and frontend page.

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

No debug issues encountered.

### Completion Notes List

- Task 1: Added 3 new schemas: `BoosterPaymentHistoryItem` (includes payment_code for CONFIRMED only), `PaymentSummary`, `BoosterPaymentHistoryResponse`. Added `GET /booster-payments/my-history` endpoint with server-side pagination (page/page_size), code search (ILIKE prefix), date range filter (from_date/to_date), auto-expire stale codes, and unfiltered summary stats.
- Task 2: Added `getMyHistory(params)` method to `boosterPaymentsApi` in payments.ts.
- Task 3: Enhanced EarningsPage with: debounced code search input (300ms), date range inputs, 4-card summary stats from history endpoint, full paginated payment list replacing hardcoded `.slice(0, 10)`, prev/next pagination controls with page counter, status badges, payment code display for confirmed payments.
- Task 4: Added 5 integration tests: paginated results with total, code search, date range filter, summary stats accuracy, code visibility guard for non-confirmed payments.

### Change Log

- 2026-03-07: Story 5.6 implementation complete — paginated payout history endpoint, search/filter, summary stats, enhanced EarningsPage UI, 5 new integration tests
- 2026-03-07: Code review fixes — SQL-level aggregation for summary stats (func.sum/func.count), invalidate my-history on confirm, extracted HISTORY_PAGE_SIZE constant

### File List

- `backend/app/routers/booster_payments.py` — Added BoosterPaymentHistoryItem, PaymentSummary, BoosterPaymentHistoryResponse schemas + GET /my-history endpoint
- `frontend/src/services/api/payments.ts` — Added getMyHistory() method
- `frontend/src/pages/booster/EarningsPage.tsx` — Replaced hardcoded history with paginated view, search, date filter, summary stats, pagination controls
- `backend/tests/test_booster_payments.py` — 5 new tests for history endpoint
