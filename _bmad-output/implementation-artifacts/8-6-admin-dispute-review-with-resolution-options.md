# Story 8.6: Admin Dispute Review with Resolution Options

Status: done

## Story

As an admin,
I want to review disputes with full evidence and select structured resolution options,
so that disputes are resolved consistently and fairly.

## Acceptance Criteria

1. **Given** an admin navigates to the dispute queue **When** they open a dispute **Then** the full dispute is displayed: customer submission, auto-captured context, evidence files, and order details
2. **Given** an admin reviews a dispute **When** they select a resolution **Then** structured options are available: Full Refund, Partial Refund (with amount), Redo Service, Booster Warning, No Action Required **And** a resolution note field is required for documentation
3. **Given** an admin selects a resolution **When** they confirm the resolution **Then** the dispute status changes to RESOLVED **And** the resolution is recorded in the audit log with admin identity and timestamp
4. **Given** a resolution involves a refund **When** the refund is processed **Then** the gold amount is calculated based on the resolution type (full or partial) **And** the refund is tracked as a separate payment record

## Tasks / Subtasks

- [ ] Task 1: Fix `resolve_dispute()` and `update_dispute_status()` commit convention (AC: #3)
  - [ ] 1.1 Change `resolve_dispute()` in operations_service.py from `db.commit()` to `db.flush()` (service convention)
  - [ ] 1.2 Change `update_dispute_status()` from `db.commit()` to `db.flush()`
  - [ ] 1.3 Ensure router `resolve_dispute` endpoint commits after webhook try/except (already does from 8.4 fix pattern)

- [ ] Task 2: Add audit log entry on dispute resolution (AC: #3)
  - [ ] 2.1 In router `resolve_dispute`, add `log_audit_event()` with action=DISPUTE_RESOLVED, resource_id=dispute_id, details={resolution_type, refund_amount, admin_id}
  - [ ] 2.2 Verify `AuditAction.DISPUTE_RESOLVED` already exists in audit model

- [ ] Task 3: Add refund tracking for full/partial refunds (AC: #4)
  - [ ] 3.1 When resolution_type is FULL_REFUND, auto-set refund_amount to order.total_gold if not provided
  - [ ] 3.2 When resolution_type is PARTIAL_REFUND, require refund_amount > 0
  - [ ] 3.3 Log refund as audit event with REFUND_ISSUED action including gold amount

- [ ] Task 4: Write backend tests for resolution workflow (AC: #1, #2, #3, #4)
  - [ ] 4.1 Test resolve dispute with FULL_REFUND → status RESOLVED, refund_amount set
  - [ ] 4.2 Test resolve dispute with PARTIAL_REFUND + amount → correct amount stored
  - [ ] 4.3 Test resolve dispute with NO_ACTION → no refund_amount
  - [ ] 4.4 Test resolve dispute with BOOSTER_WARNING → status RESOLVED
  - [ ] 4.5 Test resolution requires admin role (customer cannot resolve)
  - [ ] 4.6 Test resolve nonexistent dispute → 404
  - [ ] 4.7 Test update_dispute_status (OPEN → UNDER_REVIEW)
  - [ ] 4.8 Test dispute stats endpoint returns correct counts

## Dev Notes

### Critical Context: Backend + Frontend Already Built

The entire admin dispute review system is **already implemented**:
- Backend: `resolve_dispute()` service + router, `update_dispute_status()`, `get_disputes()` admin list, `get_dispute_stats()`
- Frontend: `OperationsTab.tsx` has dispute table, detail slide panel, resolution form with all options, quick actions (Mark Under Review, Escalate)
- Bot: `handle_dispute_resolved()` webhook handler sends DMs and archives ticket channel
- API: All TypeScript methods defined in `operations.ts`

**What needs to be done:**
1. Fix commit convention in `resolve_dispute()` and `update_dispute_status()` services (use flush, not commit)
2. Add audit log entry on resolution
3. Add refund amount auto-calculation for full refunds
4. Write comprehensive tests (0 tests exist for resolution workflow)

### Existing Code Locations

**Backend service** (`backend/app/services/operations_service.py`):
- `resolve_dispute()` — lines 581-602: sets status=RESOLVED, resolution fields, resolved_at
- `update_dispute_status()` — lines 561-579: updates status + optional assignment
- `get_dispute_stats()` — lines 644-675: total, open, resolved, by_category

**Backend router** (`backend/app/routers/operations.py`):
- `POST /operations/disputes/{id}/resolve` — lines 759-833: resolves + Discord webhook
- `PATCH /operations/disputes/{id}/status` — lines 742-756: status update
- `GET /operations/disputes` — lines 405-442: admin list with filters
- `GET /operations/disputes/stats` — lines 496-503: stats endpoint

**Frontend** (`frontend/src/pages/admin/tabs/OperationsTab.tsx`):
- Dispute table with DataTable — lines 186-241
- Stats section — lines 460-511
- Detail slide panel with context, evidence, messages — lines 648-759
- Resolution form — lines 703-748

**DisputeResolution enum** (`backend/app/models/operations.py` lines 142-149):
- FULL_REFUND, PARTIAL_REFUND, REDO_SERVICE, BOOSTER_WARNING, BOOSTER_SUSPENDED, NO_ACTION, CUSTOMER_BANNED

### Architecture Compliance

- Service functions use `db.flush()`, NOT `db.commit()` — router owns commit
- Audit events via `log_audit_event()` from `audit_service.py`
- `AuditAction.DISPUTE_RESOLVED` already defined in audit model
- `AuditAction.REFUND_ISSUED` already defined for refund tracking

### Previous Story Intelligence

**From Story 8.4 & 8.5:**
- `add_dispute_evidence()` and `add_dispute_message()` already fixed to flush-only (Story 8.4 review)
- Router commits after webhook try/except block (pattern from 8.4)
- Context snapshot captured at creation time and returned via `_filter_context()` (Story 8.5)

### Testing Standards

- Add tests to existing `backend/tests/test_disputes.py`
- Use `admin_client` for resolution tests (requires Redis running)
- Create dispute first via service, then resolve via API endpoint
- Verify audit log entries created with correct action and details

### References

- [Source: _bmad-output/planning-artifacts/epics.md — Story 8.6, lines 2175-2200]
- [Source: backend/app/services/operations_service.py — resolve_dispute(), update_dispute_status()]
- [Source: backend/app/routers/operations.py — resolve and status endpoints]
- [Source: frontend/src/pages/admin/tabs/OperationsTab.tsx — resolution form UI]
- [Source: backend/app/models/operations.py — DisputeResolution enum]
- [Source: backend/app/models/audit.py — DISPUTE_RESOLVED, REFUND_ISSUED actions]

## Dev Agent Record

### Agent Model Used

### Debug Log References

### Completion Notes List

### File List
