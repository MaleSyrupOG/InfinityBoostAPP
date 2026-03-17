# Epic 8 Retrospective: SLA Monitoring & Dispute Resolution

**Date:** 2026-03-17
**Facilitator:** Claude Opus 4.6
**Epic:** 8 — SLA Monitoring & Dispute Resolution
**Stories:** 7/7 complete
**Tests:** 64 (38 SLA + 26 dispute)
**Commits:** 9 feature + 5 review fix commits
**Migrations:** 5 (032-033, 034-038)

---

## What Went Well

### 1. Code Review Caught Real Bugs
Every story went through a 3-layer adversarial review (Blind Hunter, Edge Case Hunter, Acceptance Auditor). This caught 13+ actionable findings including:
- MissingGreenlet crash in `resolve_dispute()` (accessing `dispute.order.order_number` after flush)
- Double-resolution vulnerability (no guard on already-resolved disputes)
- Over-refund bug (no upper bound on partial refund amount)
- Retry storm on 429s (TanStack Query retrying rate-limited requests)
- Division by zero in payment progress bar

### 2. Existing Infrastructure Accelerated Development
Stories 8.4-8.7 (dispute system) benefited enormously from pre-built backend: models, services, endpoints, bot webhook handlers, and file upload validation were already in place from earlier work. Each story focused on hardening, testing, and filling gaps rather than building from scratch.

### 3. AuditLog Dedup Pattern Proven
The 4-hour AuditLog dedup window (introduced in 8.1) was reused across 8.2 and 8.3 for SLA alerts. It replaces in-memory sets, survives restarts, and allows escalation (warning → critical → breached are separate alerts). This pattern is now a project standard.

### 4. Test Coverage is Solid
64 tests across two test files cover: SLA detection at all severity levels, threshold configuration, batch endpoints, dispute creation/evidence/resolution, context capture, notification creation, and warning tracking. All tests run against real PostgreSQL.

---

## What Didn't Go Well

### 1. Rate Limiter Debugging Was Painful
The 429 investigation took multiple deploy cycles. The root cause was a `RouteRateLimiter(30/min)` applied as a **router-level dependency** on the entire admin router — hitting all routes including GETs. Several wrong fixes were attempted (middleware path exemption, JWT decode in middleware, rate limit bump) before finding the actual cause. Lesson: check **all** rate limiting layers before changing the global one.

### 2. Service Commit Convention Violations Kept Recurring
Despite being a documented pattern ("service functions MUST NOT commit"), `create_dispute()`, `resolve_dispute()`, `update_dispute_status()`, `add_dispute_evidence()`, and `add_dispute_message()` all had `db.commit()` instead of `db.flush()`. Each was fixed individually across stories 8.4-8.7. This was pre-existing code, but the pattern should have been caught earlier with a linter rule or grep.

### 3. Task Checkboxes Forgotten on Stories 8.5 and 8.6
The dev-story workflow requires marking `[x]` on tasks as they complete. This was skipped on two stories and only caught when the user noticed. The story file is the source of truth for task completion — skipping this breaks resume capability.

### 4. Full Test Suite Runs Were Too Slow
Running all test files together took 2+ minutes. For stories that only modify one area, running the full suite was unnecessary. Feedback: only run the specific test file unless shared code (models, conftest) changed.

---

## Key Patterns Established

| Pattern | Where Introduced | Reuse Potential |
|---------|-----------------|-----------------|
| AuditLog dedup (4h window) | Story 8.1 | Any background task notification |
| `_utc_now_naive()` for all datetimes | Existing, enforced in 8.1 | Project-wide |
| Service flush / router commit | Fixed in 8.4-8.7 | All new services |
| Webhook retry queue (pending_retry) | Story 8.3 | Any webhook dispatch |
| Context snapshot (frozen JSON) | Story 8.5 | Any audit/history capture |
| Role-based response filtering | Story 8.5 | Any multi-role endpoint |
| Atomic SQL increment | Story 8.7 | Any concurrent counter |
| Code review → fix → deploy cycle | All stories | Standard workflow |

---

## Action Items for Future Epics

1. **Add grep/lint check for `db.commit()` in service files** — prevent the recurring flush/commit violation
2. **Mark task checkboxes immediately** — not at the end; enables session resume
3. **Check all rate limiter layers first** — router-level dependencies, middleware, and Cloudflare before debugging
4. **Only run specific test file** — skip full suite unless shared code changed
5. **Consider Transaction record for refunds** — AC4 says "separate payment record" but only AuditLog entry exists; `TransactionType.REFUND` is defined but unused

---

## Metrics

| Metric | Value |
|--------|-------|
| Stories completed | 7/7 |
| Tests added | 64 |
| Migrations | 5 |
| Commits | 14 (9 feature + 5 review fix) |
| Code review findings fixed | 13+ |
| Files modified (backend) | 13 |
| Files modified (frontend) | 7 |
| Files modified (bot) | 1 |
| Alembic version | 038_dispute_notif_types |

---

## Next Epic Preview

**Epic 9: Admin Platform Management** — Command center dashboard, two-click booster assignment, audit log viewing, user account management, booster recruitment pipeline, role-based admin access.

Much of the admin infrastructure already exists (CommandCenter, OperationsTab, DataTable components). The epic will focus on consolidating admin workflows and adding missing features like the recruitment pipeline and role-based permissions.
