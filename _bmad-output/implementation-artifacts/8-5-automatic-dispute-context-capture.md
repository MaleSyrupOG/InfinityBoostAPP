# Story 8.5: Automatic Dispute Context Capture

Status: done

## Story

As a system,
I want to capture dispute context automatically including order timeline, SLA records, and reassignment history,
so that admins have full information without manual investigation.

## Acceptance Criteria

1. **Given** a dispute is opened for an order **When** the dispute record is created **Then** the system automatically captures and attaches: complete order state transition history with timestamps, SLA monitoring records, booster assignment and reassignment history, and payment status
2. **Given** a dispute is viewed by an admin **When** the dispute detail loads **Then** the auto-captured context is displayed alongside the customer's submitted evidence **And** the timeline is presented chronologically
3. **Given** auto-captured context includes booster information **When** displayed to the customer **Then** sensitive booster details are appropriately filtered **And** only relevant operational data is visible

## Tasks / Subtasks

- [ ] Task 1: Add `context_snapshot` JSON column to Dispute model (AC: #1)
  - [ ] 1.1 Add `context_snapshot = Column(JSON, nullable=True)` to Dispute model in `backend/app/models/operations.py`
  - [ ] 1.2 Create Alembic migration `036_dispute_context_snapshot` adding the column

- [ ] Task 2: Build context capture logic in `create_dispute()` (AC: #1)
  - [ ] 2.1 After dispute creation (flush), query `OrderTransitionHistory` for the order (use `get_transition_history()` from `state_machine.py`) — serialize as `[{type, from_value, to_value, actor_type, reason, created_at}]`
  - [ ] 2.2 Query `AuditLog` for `ORDER_REASSIGNED` entries on this order — serialize as `[{old_booster, new_booster, reason, created_at}]`
  - [ ] 2.3 Query `SLABreach` records for this order — serialize as `[{breach_type, status, expected_by, time_over_minutes, created_at}]`
  - [ ] 2.4 Capture payment status from Order: `{total_gold, gold_paid, is_paid, payment_submitted_at}`
  - [ ] 2.5 Capture current booster info: `{booster_id, booster_name}` (or null if unassigned)
  - [ ] 2.6 If multi-booster order, capture `OrderBooster` records: `[{booster_name, status, payment_status, payout_amount}]`
  - [ ] 2.7 Store assembled dict in `dispute.context_snapshot` and flush

- [ ] Task 3: Update GET /operations/disputes/{id} to return context (AC: #2, #3)
  - [ ] 3.1 Include `context_snapshot` in the dispute detail response
  - [ ] 3.2 For non-admin users (customer/booster): filter sensitive fields from context — remove booster IDs, replace booster names with "Booster" in reassignment history
  - [ ] 3.3 Ensure timeline entries are sorted chronologically

- [ ] Task 4: Add context timeline UI in frontend view dispute modal (AC: #2)
  - [ ] 4.1 Add "Order Timeline" section in view dispute modal below description, showing chronological transitions
  - [ ] 4.2 Add "SLA Records" section if any breaches exist, showing breach type, status, time over
  - [ ] 4.3 Add "Payment Status" section showing gold paid / total gold with progress indicator
  - [ ] 4.4 Add "Reassignment History" section if any reassignments exist

- [ ] Task 5: Write backend tests (AC: #1, #2, #3)
  - [ ] 5.1 Test context snapshot is populated on dispute creation with expected keys
  - [ ] 5.2 Test context includes order transitions when transition history exists
  - [ ] 5.3 Test context includes SLA breaches when breaches exist for the order
  - [ ] 5.4 Test context includes payment status fields
  - [ ] 5.5 Test admin sees full context with booster details
  - [ ] 5.6 Test customer sees filtered context (no booster IDs in reassignment history)

## Dev Notes

### Critical Context

The Dispute model currently has NO `context_snapshot` field. All context data exists in related tables:
- `OrderTransitionHistory` — complete state machine history (STATUS + STEP transitions)
- `AuditLog` — reassignment events (`ORDER_REASSIGNED` action with old/new booster in details JSON)
- `SLABreach` — SLA breach records per order
- `Order` — payment fields (`total_gold`, `gold_paid`, `payment_submitted_at`, `is_paid` property)
- `OrderBooster` — multi-booster payment status

The context is captured at dispute creation time as a **snapshot** — a frozen copy of the order's state at that moment. This ensures the context reflects the state when the dispute was filed, even if the order state changes later.

### Existing Query Patterns (DO NOT REBUILD)

**Order transition history** (`backend/app/services/state_machine.py`):
```python
from app.services.state_machine import get_transition_history
history = await get_transition_history(db, order_id)
# Returns: list[OrderTransitionHistory] with actor eagerly loaded
```

**Reassignment history** (AuditLog query):
```python
select(AuditLog).where(
    AuditLog.resource_id == str(order_id),
    AuditLog.action == AuditAction.ORDER_REASSIGNED,
).order_by(AuditLog.created_at.asc())
# details JSON: {"old_booster_id": "...", "new_booster_id": "...", "reason": "..."}
```

**SLA breaches**:
```python
select(SLABreach).where(SLABreach.order_id == order_id).order_by(SLABreach.created_at.asc())
```

**Multi-booster status**:
```python
select(OrderBooster).where(OrderBooster.order_id == order_id).order_by(OrderBooster.invited_at.asc())
```

### Architecture Compliance

- Service functions use `db.flush()`, NOT `db.commit()` — router owns commit
- All datetimes via `_utc_now_naive()` and serialized as `.isoformat()` strings in JSON
- Use `selectinload()` for eager loading
- Context snapshot is a plain dict stored as JSON — no Pydantic schema needed for storage
- Frontend reads `context_snapshot` from the existing `getDispute()` API response

### Filtering for AC #3

When returning context to non-admin users:
- Remove `booster_id` fields from reassignment entries
- Replace booster names with generic "Booster" in reassignment history
- Keep transition actor_type but remove actor_id for non-system actors
- SLA breach data and payment status are safe to show to all participants

### Previous Story Intelligence

**From Story 8.4:**
- `create_dispute()` uses `db.flush()` then router commits after Discord webhook
- The dispute detail endpoint returns evidence and messages; context_snapshot will be added alongside
- Tests use `_create_order_in_db()` helper with configurable status and timestamps

### Testing Standards

- Real PostgreSQL via SSH tunnel, NullPool, Redis for auth
- Add tests to existing `backend/tests/test_disputes.py`
- Create orders with `OrderTransitionHistory` entries for timeline tests
- No new test file needed — extend TestDisputeCreation class

### References

- [Source: _bmad-output/planning-artifacts/epics.md — Story 8.5, lines 2153-2173]
- [Source: backend/app/models/operations.py — Dispute model, SLABreach model]
- [Source: backend/app/models/order.py — Order model, OrderTransitionHistory, OrderBooster]
- [Source: backend/app/models/audit.py — AuditLog, AuditAction.ORDER_REASSIGNED]
- [Source: backend/app/services/state_machine.py — get_transition_history()]
- [Source: backend/app/services/operations_service.py — create_dispute(), get_dispute()]
- [Source: backend/app/routers/operations.py — GET /operations/disputes/{id}]

## Dev Agent Record

### Agent Model Used

### Debug Log References

### Completion Notes List

### File List
