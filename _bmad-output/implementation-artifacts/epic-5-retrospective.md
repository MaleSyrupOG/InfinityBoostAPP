# Epic 5 Retrospective — Payment & Payout Management

**Date:** 2026-03-07
**Epic:** 5 — Payment & Payout Management
**Stories:** 6/6 complete
**Agent:** Claude Opus 4.6
**Facilitator:** Bob (Scrum Master)

---

## Epic Summary

Epic 5 delivered a complete payment lifecycle for booster payouts: from admin initiation with verification codes through booster confirmation to full payout history. The epic spans 6 stories, 8 commits, 38 integration tests, and ~5,400 lines of code across backend, bot, and frontend.

### Stories Completed

| Story | Title | Tests | Key Deliverable |
|---|---|---|---|
| 5.1 | Integer basis-point payout calculation | (prior) | `BOOSTER_EARNINGS_RATE_BP` = 6500 (65%), safe display helpers |
| 5.2 | Admin initiate payouts | 17 | Payout queue, bulk initiation, PAY-XXXXXX codes, audit logging |
| 5.3 | Booster confirm payout receipt | +5 = 22 | Web + Discord `/confirm-payout`, admin DM notification, EarningsPage |
| 5.4 | Payment status lifecycle tracking | +7 = 28 | `_validate_transition()`, `_process_payment_confirmation()` DRY helper, lifecycle timeline UI |
| 5.5 | Payment edge case handling | +5 = 33 | Stale payment monitoring (12h), flag-amount endpoint, double-flag prevention |
| 5.6 | Complete payout history view | +5 = 38 | `GET /my-history` with pagination, code search, date range, SQL summary stats |

### Metrics

- **Total tests:** 38 (all passing)
- **Code changed:** ~5,400 insertions across 37 files
- **New endpoints:** 3 (`/my-history`, `/flag-amount`, `/bot/confirm`)
- **New bot handlers:** 5 (payment-initiated, payment-confirmed, payout-confirmed-admin, payment-stale, payment-flagged)
- **New bot commands:** 1 (`/confirm-payout` slash command in PaymentsCog)
- **Background tasks:** 1 (stale payment monitoring)
- **Database migrations:** 0 (all schema existed from prior work)
- **Code reviews:** 4 (stories 5.3-5.6, all issues fixed inline)

---

## What Went Well

### W1: Model-level transition validation (Story 5.4)
Moving status guards from router endpoints into `BoosterPayment._validate_transition()` was the highest-impact refactor. It eliminated duplicated guard logic, made invalid transitions impossible regardless of which endpoint is called, and simplified every router that touches payment status.

### W2: DRY refactor of confirm logic (Story 5.4)
Extracting `_process_payment_confirmation()` eliminated ~50 lines of copy-pasted code between `confirm_payment()` (JWT) and `bot_confirm_payment()` (X-Bot-Key). Both now call the shared helper after `payment.confirm()`, making the business logic authoritative in one place.

### W3: Code review catching real bugs every story
Every code review found actionable issues:
- **5.3:** Missing PAYOUT_CONFIRMED audit action, integer remainder loss in payout splits, timing-vulnerable key comparison
- **5.4:** `is_expired` property missing EXPIRED exclusion, admin instructions stale for mandatory mark-sent
- **5.5:** Per-payment error isolation in monitoring loop, empty reason validation, double-flag prevention
- **5.6:** Python-side aggregation violating SQL-first rule, missing history query invalidation, unused variable (TS strict)

### W4: Incremental test growth
Tests grew organically: 17 → 22 → 28 → 33 → 38. Each story added focused tests for its specific functionality while updating affected existing tests (e.g., adding mark-sent to confirm tests after 5.4 made it mandatory). No test file proliferation — all in one file.

### W5: No migrations needed
All 6 stories worked within the existing `booster_payments` schema. The `BoosterPayment` model, `PaymentStatus` enum, and timestamp fields were sufficient for the entire lifecycle. This kept deployment simple — no Alembic coordination.

---

## What Could Be Improved

### I1: Duplicate confirm logic existed across 3 stories
Stories 5.2 and 5.3 both acknowledged the duplicated confirm logic as "known tech debt for 5.4/5.5". The duplication lived in production through 2 stories before being resolved. Earlier extraction would have prevented the 5.3 code review from needing to fix identical issues in both endpoints.

### I2: Breaking behavior change (mark-sent mandatory) introduced mid-epic
Story 5.4 reversed the 5.3 design decision that PENDING→CONFIRMED was acceptable. The 5.3 code review explicitly marked this as "by design" with a comment, then 5.4 removed that comment. This required updating 4 existing tests. Better to have made mark-sent mandatory from 5.2 onward.

### I3: bot/main.py changes committed in wrong story (5.3)
The 5.3 story's bot/main.py changes (webhook handlers + routes) were committed inside an unrelated addon project commit (`92184a3 feat: story 8.2`). This made the 5.3 code review report a false discrepancy (bot/main.py "not in git diff"). Cross-project commit hygiene needs attention.

### I4: Summary stats initially used Python aggregation (5.6)
The `my-history` endpoint loaded all payments into memory for summary computation despite the project rule "SQL-level aggregation by default". Caught in code review and fixed with `func.sum()`/`func.count()`, but this is a recurring pattern — the project-context.md rule should be more prominent.

### I5: Frontend TS strict mode not checked locally before deploy
Story 5.6 deployed to VPS and frontend build failed due to unused `paymentsLoading` variable. TypeScript strict mode (`noUnusedLocals`) caught it on the Docker build but not during development. A local `npm run build` check before push would have caught this.

---

## Lessons Learned

### L1: Model methods should own all state validation
Moving validation into model methods (5.4) is strictly superior to router-level guards. The model is the single source of truth for valid state transitions. Routers simply catch ValueError and translate to HTTP errors. Apply this pattern to all future state machines.

### L2: Code reviews pay for themselves
Every review found 3-7 issues including security (timing-safe comparison), correctness (integer remainder), and architecture (SQL vs Python aggregation). The adversarial review approach ("find what's wrong, not what's right") consistently surfaced real issues.

### L3: Audit log deduplication is robust for background tasks
Using AuditLog entries for deduplication (stale payment monitoring, double-flag prevention) survives backend restarts, unlike in-memory sets. The 24h window approach re-alerts for persistent issues without spam.

### L4: `selectinload` must be added explicitly for every new relationship access
Multiple stories hit this: 5.3 needed `selectinload(BoosterPayment.admin)` for admin DM notifications, 5.4 needed it for lifecycle display. Forgetting it causes `MissingGreenlet` in async context. When adding a new code path that accesses a relationship, always check the query's eager loading.

### L5: Test assertions must match actual error messages
Story 5.4's `test_confirm_double_rejected` failed because the error message changed from "already confirmed" to "cannot be confirmed from confirmed status". When refactoring error handling, update test assertions to match. Check assertions contain substrings that are stable across refactors.

### L6: Always run `npm run build` before pushing frontend changes
TypeScript strict mode rejects unused variables, which is only enforced during the production build, not during `vite dev`. Add this to the pre-push checklist.

---

## Action Items

| # | Action | Owner | Priority |
|---|---|---|---|
| A1 | Apply `_validate_transition()` pattern to other state machines (Order, OrderBooster) | Dev | Medium |
| A2 | Add `npm run build` check to deployment workflow or pre-push hook | Dev | High |
| A3 | Ensure all new endpoints follow SQL-first aggregation — add to code review checklist | Reviewer | Medium |
| A4 | Separate addon commits from platform commits — enforce per-project commit scope | Dev | Low |
| A5 | Update MEMORY.md with Epic 5 lessons (model validation, audit dedup, TS strict) | Dev | High |

---

## Architecture Decisions Made

1. **Model-level state machine** — `_TRANSITIONS` dict + `_validate_transition()` on BoosterPayment enforces lifecycle at the lowest level
2. **Separate history endpoint** — `GET /my-history` (paginated, filterable) vs `GET /my-payments` (dashboard quick view) serve different UX needs
3. **Payment code conditional exposure** — `payment_code` shown to boosters only for CONFIRMED payments (reconciliation need), hidden for active payments (security)
4. **Lightweight flag, not full dispute** — Amount flags create audit entries + admin DMs. Resolution uses existing cancel/re-initiate flow. Full dispute integration deferred to Epic 8
5. **Audit-log deduplication** — Background tasks check AuditLog for recent entries instead of in-memory sets, surviving restarts

---

## Impact on Future Epics

- **Epic 6 (Advertiser Commission & Tier System):** Can reuse the `_validate_transition()` pattern for tier state machines. Commission payout flow should follow the same lifecycle (PENDING → SENT → CONFIRMED)
- **Epic 8 (SLA & Disputes):** Payment flags from 5.5 are a lightweight precursor. Full dispute system can link to PAYOUT_AMOUNT_FLAGGED audit entries
- **Epic 9 (Admin Platform):** Audit log viewing (9.3) will surface all PAYOUT_* audit actions. The admin dashboard already has lifecycle timeline in Payment Detail panel

---

## Epic Score

| Dimension | Score | Notes |
|---|---|---|
| **Completeness** | 10/10 | All 6 stories done, all ACs met, 38 tests passing |
| **Code Quality** | 9/10 | Model validation, DRY helper, SQL aggregation. Minor: Python aggregation initially shipped in 5.6 |
| **Test Coverage** | 9/10 | 38 tests covering lifecycle, edge cases, pagination. No frontend E2E tests |
| **Architecture** | 9/10 | Clean state machine, separation of concerns. Known tech debt: duplicated logic lived for 2 stories |
| **Process** | 8/10 | Code reviews caught all issues. Cross-project commit hygiene and TS build check gaps |
| **Overall** | **9/10** | Strong execution. Payment lifecycle is production-ready with comprehensive edge case handling |
