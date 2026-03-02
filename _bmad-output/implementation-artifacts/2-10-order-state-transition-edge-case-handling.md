# Story 2.10: Order State Transition Edge Case Handling

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a system,
I want to audit and handle every order state transition edge case,
so that stuck states, timeouts, concurrent modifications, and partial completions never corrupt order data.

## Acceptance Criteria

1. **Given** an order has been in ASSIGNED status (mapped: CONFIRMED with booster_id set, or IN_PROGRESS) for longer than the configured timeout
   **When** the background monitoring task runs
   **Then** the system flags the order as potentially stuck
   **And** an admin notification is sent via Discord with order details

2. **Given** two admins attempt to modify the same order simultaneously
   **When** concurrent updates are detected
   **Then** optimistic concurrency control prevents data corruption
   **And** the second operation receives a conflict error with the current state
   **And** no partial updates are persisted

3. **Given** a booster attempts to advance an order that has been reassigned
   **When** the stale update is submitted
   **Then** the system rejects the update with a clear message that the order has been reassigned

4. **Given** an order is partially completed (e.g., booster completes some but not all objectives)
   **When** the partial completion is reported
   **Then** the admin can review and decide: mark as complete, reassign, or request continuation
   **And** the decision is recorded in the audit log

5. **Given** the system is recovering from a failure
   **When** orders are evaluated on startup
   **Then** all orders in transitional states are identified and flagged for admin review
   **And** no automatic state transitions occur during recovery

## AC-to-System Mapping

The epics use terms that don't map 1:1 to actual system concepts:

| Epic Term | Actual System Concept |
|-----------|----------------------|
| ASSIGNED status | `OrderStatus.CONFIRMED` with `order.booster_id` set, OR `OrderStatus.IN_PROGRESS` |
| "configured timeout" | `SLAConfig.max_start_time` (CONFIRMED) / `SLAConfig.max_completion_time` (IN_PROGRESS) + new configurable stuck threshold |
| "concurrent modifications" | No optimistic locking exists today — need to add `version` column |
| "partially completed" | Admin review endpoint for orders where booster reports incomplete work |
| "transitional states" | Orders in ROLLING (roll expired), CONFIRMED (no booster activity), IN_PROGRESS (stale step) |

## Tasks / Subtasks

- [x] Task 1: Alembic migration — add `version` column to `orders` table + new `AuditAction` values (AC: #2, #4, #5)
  - [x]1.1 Create migration `018_order_edge_cases`
  - [x]1.2 Add `version: int NOT NULL DEFAULT 1` to `orders` table
  - [x]1.3 Add `ALTER TYPE auditaction ADD VALUE 'order_flagged_stuck'` (snake_case, matching existing pattern)
  - [x]1.4 Add `ALTER TYPE auditaction ADD VALUE 'order_partial_completion_reviewed'`
  - [x]1.5 Add `ALTER TYPE auditaction ADD VALUE 'order_recovery_flagged'`
  - [x]1.6 Downgrade: drop `version` column, no-op for enum values (PostgreSQL limitation)
  - [x]1.7 Keep revision ID <= 32 chars

- [x] Task 2: Add `version` column to Order model + new `AuditAction` enum values (AC: #2)
  - [x]2.1 In `backend/app/models/order.py`: add `version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)` to Order model
  - [x]2.2 In `backend/app/models/audit.py`: add `ORDER_FLAGGED_STUCK = "order_flagged_stuck"`, `ORDER_PARTIAL_COMPLETION_REVIEWED = "order_partial_completion_reviewed"`, `ORDER_RECOVERY_FLAGGED = "order_recovery_flagged"` to AuditAction enum

- [x] Task 3: Implement optimistic concurrency control in `execute_status_transition()` (AC: #2)
  - [x]3.1 In `backend/app/services/state_machine.py`: modify `execute_status_transition()` to accept optional `expected_version: int | None` parameter
  - [x]3.2 When `expected_version` is provided, use atomic UPDATE with WHERE clause: `UPDATE orders SET status = :new, version = version + 1 WHERE id = :id AND version = :expected_version`
  - [x]3.3 If no rows updated (version mismatch), raise `HTTPException(409, detail="Order was modified concurrently. Please refresh and retry. Current version: {current_version}")`
  - [x]3.4 Always increment `order.version` on any status transition (even without expected_version check) for future-proofing
  - [x]3.5 Update `execute_step_transition()` similarly — increment version on step changes too
  - [x]3.6 NOTE: Cannot use `SELECT ... FOR UPDATE` with `joinedload()` (known incompatibility). Use atomic UPDATE with version check instead.

- [x] Task 4: Add stale booster guard to step update endpoint (AC: #3)
  - [x]4.1 In `backend/app/routers/booster.py` (or wherever step update lives): before executing step transition, verify `order.booster_id == current_booster.id`
  - [x]4.2 If mismatch, return `HTTPException(409, "This order has been reassigned to another booster. Your update cannot be applied.")`
  - [x]4.3 Also check `order.status == OrderStatus.IN_PROGRESS` — if status reverted to CONFIRMED (post-reassign), reject with `"Order is no longer in progress. Current status: {order.status.value}"`

- [x] Task 5: Add `version` field to OrderResponse / OrderDetailResponse schemas (AC: #2)
  - [x]5.1 In `backend/app/schemas/order.py`: add `version: int` to `OrderResponse` and `OrderDetailResponse`
  - [x]5.2 Frontend will pass `version` in mutation requests for conflict detection

- [x] Task 6: Wire `expected_version` into admin endpoints that mutate order state (AC: #2)
  - [x]6.1 Add optional `version: int | None = None` field to `OverrideStatusRequest`, `ReassignBoosterRequest`, and relevant admin request schemas
  - [x]6.2 In `override_order_status()` endpoint: pass `expected_version=data.version` to `execute_status_transition()`
  - [x]6.3 In `reassign_booster()` endpoint: check version before mutation — use atomic `UPDATE orders SET booster_id = :new, version = version + 1 WHERE id = :id AND version = :expected` (409 on mismatch)
  - [x]6.4 In `confirm_order_payment()`: pass version for concurrent payment confirmation prevention
  - [x]6.5 In `assign_booster()`: pass version for concurrent assignment prevention
  - [x]6.6 NOTE: `version` parameter is optional for backward compatibility — existing clients without version still work, just without conflict detection

- [x] Task 7: Implement stuck order detection background task (AC: #1)
  - [x]7.1 Create `backend/app/services/stuck_order_service.py` with function `check_stuck_orders(db: AsyncSession) -> list[dict]`
  - [x]7.2 Define stuck criteria:
    - CONFIRMED with `booster_id IS NOT NULL` AND `updated_at < now() - 2 * SLAConfig.max_start_time` (2x SLA as "stuck" threshold)
    - IN_PROGRESS with `step_updated_at < now() - 2 * SLAConfig.max_completion_time` (no step progress for 2x SLA)
    - ROLLING with `roll_ends_at < now()` (expired roll not cleaned up)
  - [x]7.3 For each stuck order: create `AuditLog` entry with `AuditAction.ORDER_FLAGGED_STUCK`, details including status, last update time, stuck duration
  - [x]7.4 Deduplication: query existing ORDER_FLAGGED_STUCK audit entries within last 24h for same order — skip if already flagged
  - [x]7.5 Return list of flagged orders with details for notification

- [x] Task 8: Integrate stuck order task into background monitoring (AC: #1)
  - [x]8.1 In `backend/app/main.py`: add `stuck_order_monitoring_task()` coroutine following the exact SLA monitoring pattern
  - [x]8.2 Interval: 5 minutes (same as SLA), but offset by 150 seconds to avoid DB contention (`await asyncio.sleep(150)` before first check)
  - [x]8.3 Use in-memory `notified_stuck: set[str]` for dedup (key: `f"{order_id}:{status}"`)
  - [x]8.4 Clean up set entries for orders that are no longer stuck (status changed to terminal)
  - [x]8.5 Register in `lifespan()`: create task on startup, cancel on shutdown (same pattern as SLA)
  - [x]8.6 Send Discord admin notification via webhook: `POST {BOT_WEBHOOK_URL}/webhook/stuck-order`
    - Payload: `{"order_id", "order_number", "status", "booster_discord_id", "booster_name", "service_name", "hours_stuck", "last_update"}`
    - Headers: `{"X-Bot-Key": settings.bot_api_key}`
    - Timeout: 10 seconds, fire-and-forget (log warning on failure)

- [x] Task 9: Add bot webhook handler for stuck order alerts (AC: #1)
  - [x]9.1 In `bot/main.py`: add `handle_stuck_order(request)` webhook handler
  - [x]9.2 Validate `X-Bot-Key` header
  - [x]9.3 Create Discord embed: red color, order details, time stuck, booster mention
  - [x]9.4 Post to admin SLA alert channel (existing `SLA_ALERT_CHANNEL_ID`)
  - [x]9.5 DM the assigned booster (if applicable) with a warning embed
  - [x]9.6 Register route: `app.router.add_post("/webhook/stuck-order", handle_stuck_order)`

- [x] Task 10: Implement admin partial completion review endpoint (AC: #4)
  - [x]10.1 Create `POST /admin/orders/{order_id}/review-partial-completion` in `backend/app/routers/admin.py`
  - [x]10.2 Request schema `PartialCompletionReviewRequest`: `decision: Literal["complete", "reassign", "continue"]`, `reason: str = Field(..., min_length=1, max_length=500)`, `version: int | None = None`
  - [x]10.3 Decision "complete": call `execute_status_transition(db, order, OrderStatus.COMPLETED, ActorType.ADMIN, admin.id, reason=data.reason, is_override=True, expected_version=data.version)`. Set `order.completed_at = _utc_now_naive()`.
  - [x]10.4 Decision "reassign": return instructions to use the existing `/admin/orders/{order_id}/reassign` endpoint (do NOT duplicate reassignment logic)
  - [x]10.5 Decision "continue": no status change, just record audit log entry that admin reviewed and approved continuation
  - [x]10.6 All decisions: log `AuditAction.ORDER_PARTIAL_COMPLETION_REVIEWED` with details `{"decision": data.decision, "reason": data.reason, "admin_username": admin.discord_username}`
  - [x]10.7 WebSocket notification to customer + booster (fire-and-forget after commit)
  - [x]10.8 Return `OrderDetailResponse`

- [x] Task 11: Implement startup recovery scan (AC: #5)
  - [x]11.1 Create `backend/app/services/recovery_service.py` with async function `scan_transitional_orders(db: AsyncSession) -> list[dict]`
  - [x]11.2 Identify transitional orders:
    - ROLLING with `roll_ends_at IS NOT NULL AND roll_ends_at < now()` — expired rolls
    - CONFIRMED with `booster_id IS NOT NULL AND updated_at < now() - interval '24 hours'` — assigned but stale
    - IN_PROGRESS with `step_updated_at IS NOT NULL AND step_updated_at < now() - interval '24 hours'` — progress stalled
    - Any order with `updated_at < now() - interval '72 hours'` in non-terminal status — very old active orders
  - [x]11.3 For each flagged order: create `AuditLog` with `AuditAction.ORDER_RECOVERY_FLAGGED`, details include `{"status", "last_update", "reason"}`
  - [x]11.4 NEVER auto-transition orders during recovery — flag only
  - [x]11.5 Log a summary: `logger.warning(f"[RECOVERY] Flagged {len(flagged)} orders for admin review")`

- [x] Task 12: Integrate recovery scan into startup (AC: #5)
  - [x]12.1 In `backend/app/main.py` lifespan startup (after `init_db()`): call `await scan_transitional_orders(db)` in a try/except block
  - [x]12.2 If orders flagged: send Discord notification via webhook to admin channel with summary (count by status)
  - [x]12.3 Webhook: `POST {BOT_WEBHOOK_URL}/webhook/recovery-scan` with payload `{"flagged_count", "breakdown": {"rolling": N, "confirmed_stale": N, "in_progress_stale": N}, "message": "..."}`
  - [x]12.4 Add bot webhook handler: `handle_recovery_scan(request)` — post to admin channel

- [x] Task 13: Add `version` to frontend admin components (AC: #2)
  - [x]13.1 Update `OrderDetail.tsx`: read `version` from order query response
  - [x]13.2 Pass `version` in `overrideStatusMutation`, `reassignBoosterMutation`, `confirmPaymentMutation`, `assignBoosterMutation` request bodies
  - [x]13.3 Handle 409 Conflict response: show Sonner error toast "This order was modified by another admin. The page will refresh." + invalidate query to get fresh data
  - [x]13.4 Update API client methods (`overrideOrderStatus`, `reassignBooster`, `confirmPayment`, `assignBooster`) to accept optional `version` parameter

- [x] Task 14: Add admin UI for partial completion review (AC: #4)
  - [x]14.1 In `OrderDetail.tsx`: add "Review Partial Completion" button — visible only when `order.status === 'in_progress'`
  - [x]14.2 Modal with three radio options: "Mark Complete", "Reassign (opens reassign modal)", "Approve Continuation"
  - [x]14.3 Mandatory reason textarea
  - [x]14.4 "Mark Complete" and "Approve Continuation" call the new endpoint
  - [x]14.5 "Reassign" opens the existing reassign modal (no new API call)
  - [x]14.6 Add `reviewPartialCompletion(orderId, decision, reason, version?)` to admin API client
  - [x]14.7 On success: invalidate `['admin-orders']`, `['admin-stats']`, `['order-history', orderId]`. Show Sonner success toast.

- [x] Task 15: Backend tests — optimistic concurrency (AC: #2)
  - [x]15.1 Test: two concurrent status overrides on same order, second fails with 409
  - [x]15.2 Test: override with correct version succeeds, version incremented
  - [x]15.3 Test: override without version (backward compat) succeeds, version still incremented
  - [x]15.4 Test: reassign with stale version returns 409
  - [x]15.5 Test: step update by reassigned booster returns 409
  - [x]15.6 Test: version field present in order response

- [x] Task 16: Backend tests — stuck order detection (AC: #1)
  - [x]16.1 Test: order stuck in CONFIRMED with booster for 2x SLA → flagged
  - [x]16.2 Test: order stuck in IN_PROGRESS with no step update for 2x SLA → flagged
  - [x]16.3 Test: expired ROLLING order detected
  - [x]16.4 Test: healthy active order NOT flagged
  - [x]16.5 Test: already-flagged order within 24h not re-flagged (dedup)
  - [x]16.6 Test: audit log created for each flagged order

- [x] Task 17: Backend tests — partial completion review (AC: #4)
  - [x]17.1 Test: admin marks IN_PROGRESS order as complete → status COMPLETED, completed_at set
  - [x]17.2 Test: admin approves continuation → status unchanged, audit log recorded
  - [x]17.3 Test: decision "reassign" → returns redirect instruction (no status change)
  - [x]17.4 Test: non-admin cannot access endpoint → 403
  - [x]17.5 Test: cannot review order not in IN_PROGRESS → 400
  - [x]17.6 Test: audit log records decision and reason

- [x] Task 18: Backend tests — recovery scan (AC: #5)
  - [x]18.1 Test: expired rolling order flagged during scan
  - [x]18.2 Test: stale confirmed order flagged during scan
  - [x]18.3 Test: stale in_progress order flagged during scan
  - [x]18.4 Test: healthy orders not flagged
  - [x]18.5 Test: terminal orders (COMPLETED, CANCELLED) never flagged
  - [x]18.6 Test: recovery scan does NOT modify order status

- [x] Task 19: Frontend E2E tests (AC: #2, #4)
  - [x]19.1 Test: 409 conflict error shows toast and refreshes data
  - [x]19.2 Test: partial completion review modal renders with three options
  - [x]19.3 Test: partial completion "Mark Complete" flow
  - [x]19.4 Test: version field present in order detail API response

## Dev Notes

### Critical Architecture Constraints

- **Stack is fixed**: React 19 / FastAPI 0.128 / SQLAlchemy 2.0 / PostgreSQL 15 / asyncpg
- **Frontend is SPA**: No SSR. TanStack Query for all server state. Sonner for toasts.
- **Auth**: Discord OAuth + JWT. Admin endpoints use `get_admin_user` dependency.
- **Naive UTC datetimes**: All timestamps MUST use `_utc_now_naive()` from `backend/app/models/order.py`. asyncpg rejects tz-aware datetimes.
- **WebSocket fire-and-forget**: All WebSocket calls MUST be in try/except after commit. Never fail the primary request.
- **MissingGreenlet prevention**: Save `customer_id`, `booster_id`, `order_number` to local vars BEFORE commit/refresh when needed for post-commit operations.
- **Alembic revision ID <= 32 chars**: The `alembic_version.version_num` column is `varchar(32)`. Keep auto-generated revision IDs or use short manual IDs.
- **Dual-write pattern**: When changing booster assignment, update BOTH `Order.booster_id` (legacy single-booster reference) AND `OrderBooster` table (modern multi-booster junction).
- **FOR UPDATE + joinedload incompatible**: `with_for_update()` + `joinedload()` fails with "FOR UPDATE cannot be applied to the nullable side of an outer join". Use separate queries. This is why we use **optimistic concurrency (version column)** instead of pessimistic locking.

### Optimistic Concurrency Control Strategy

The order model currently has NO concurrency control. Two admins can modify the same order simultaneously, causing last-write-wins corruption. This story adds a `version` column to enable optimistic locking:

**Pattern:**
```python
# In execute_status_transition():
if expected_version is not None:
    result = await db.execute(
        update(Order)
        .where(Order.id == order.id, Order.version == expected_version)
        .values(status=new_status, version=Order.version + 1, updated_at=_utc_now_naive())
    )
    if result.rowcount == 0:
        # Version mismatch — concurrent modification detected
        current = await db.execute(select(Order.version).where(Order.id == order.id))
        current_version = current.scalar_one()
        raise HTTPException(
            status_code=409,
            detail=f"Order was modified concurrently. Expected version {expected_version}, current version is {current_version}. Please refresh and retry."
        )
else:
    # Backward compat — no version check, but still increment
    order.status = new_status
    order.version += 1
```

**Why NOT `SELECT ... FOR UPDATE`:**
- Incompatible with `joinedload()` (documented in project-context.md)
- All order-modifying endpoints use `selectinload()` to eagerly load relationships
- Would require separate query + re-fetch pattern everywhere (too invasive)
- Optimistic locking is simpler, less invasive, and works across session boundaries

### Stuck Order Detection Criteria

Based on existing SLA monitoring patterns, stuck orders are identified by comparing time since last meaningful update against multiples of SLA thresholds:

| Status | Stuck When | Threshold |
|--------|-----------|-----------|
| CONFIRMED (booster assigned) | `updated_at` older than 2x `max_start_time` | Default: 2 * 120 min = 4 hours |
| IN_PROGRESS | `step_updated_at` older than 2x `max_completion_time` | Default: 2 * 180 min = 6 hours |
| ROLLING | `roll_ends_at` has passed | Already expired — immediate flag |

The 2x multiplier provides buffer beyond SLA (SLA breach alerts fire at 1x, stuck detection at 2x).

### Recovery Scan Strategy

On startup after a crash or deploy, the system must identify orders that may be in inconsistent states:

1. **Expired rolls**: ROLLING with `roll_ends_at < now()` — roll period ended but winner not selected/cleaned up
2. **Stale assigned**: CONFIRMED with `booster_id` set but no activity for 24 hours — booster may not be working
3. **Stale progress**: IN_PROGRESS with `step_updated_at` older than 24 hours — booster may be disconnected
4. **Very old active**: Any non-terminal order with `updated_at` older than 72 hours — likely needs admin attention

Recovery scan NEVER auto-transitions. It only:
- Creates audit log entries
- Sends one-time Discord notification to admin channel with summary
- Logs warning-level messages for monitoring

### Partial Completion Review Flow

Admins currently have `override_order_status` to force any transition, but there's no structured "review partial work" flow. The new endpoint provides a clean decision tree:

```
Admin reviews IN_PROGRESS order
├── "complete" → Override to COMPLETED (is_override=True), set completed_at
├── "reassign" → Return 200 with redirect hint (use existing /reassign endpoint)
└── "continue" → No status change, audit log only (admin approved continuation)
```

This is separate from override-status because:
1. It records the specific partial-completion context
2. The "continue" decision has no status change (override-status requires different status)
3. It provides a structured workflow vs. raw override power

### Step Update Stale Booster Guard

When booster A is reassigned and booster B takes over, booster A may still have the order page open and try to update steps. The current step update endpoint does NOT validate booster ownership. Must add:

```python
# In PUT /booster/{booster_id}/orders/{order_id}/step
if order.booster_id != booster_id:
    raise HTTPException(
        status_code=409,
        detail="This order has been reassigned to another booster. Your update cannot be applied."
    )
if order.status != OrderStatus.IN_PROGRESS:
    raise HTTPException(
        status_code=400,
        detail=f"Order is no longer in progress. Current status: {order.status.value}"
    )
```

Use 409 (Conflict) for reassignment scenario to distinguish from validation errors (400).

### Background Task Integration Pattern

Follow the exact pattern from `sla_monitoring_task()` in `main.py`:

```python
async def stuck_order_monitoring_task():
    """Monitor for stuck orders (no progress beyond 2x SLA thresholds)."""
    notified_stuck: set[str] = set()
    await asyncio.sleep(150)  # Offset from SLA task to reduce DB contention

    while True:
        try:
            async with async_session() as db:
                flagged = await check_stuck_orders(db)
                for order_info in flagged:
                    alert_key = f"{order_info['order_id']}:{order_info['status']}"
                    if alert_key not in notified_stuck:
                        await _send_stuck_alert(order_info)
                        notified_stuck.add(alert_key)
                # Clean up resolved entries
                # ...
        except asyncio.CancelledError:
            raise
        except Exception as e:
            audit_logger.error(f"[STUCK] Error in monitoring: {e}", exc_info=True)
        await asyncio.sleep(300)  # 5 minutes
```

Register in lifespan:
```python
stuck_task = asyncio.create_task(stuck_order_monitoring_task())
# ... yield ...
stuck_task.cancel()
try:
    await stuck_task
except asyncio.CancelledError:
    pass
```

### Notification Patterns

**Admin Discord notification** (via bot webhook):
- `POST {BOT_WEBHOOK_URL}/webhook/stuck-order` — stuck order alert
- `POST {BOT_WEBHOOK_URL}/webhook/recovery-scan` — startup recovery results
- Both use `X-Bot-Key` header, 10s timeout, fire-and-forget
- Bot posts embed to admin SLA channel (`SLA_ALERT_CHANNEL_ID`)
- Bot DMs assigned booster (if applicable)

**WebSocket** (for partial completion review):
- `manager.notify_order_update(order_data, customer_id, booster_id)` after commit
- Fire-and-forget in try/except

### Previous Story Intelligence

**From Story 2.9 (Admin Reassign Booster) — Lessons Learned:**

1. **MissingGreenlet on response serialization** — `db.refresh(order)` doesn't deep-load nested relationships. Fix: Use full re-query with chained `selectinload`.
2. **New OrderBooster missing from response** — `db.add(new_ob)` adds to session but NOT to parent's relationship collection. Fix: Use `order.order_boosters.append(new_ob)`.
3. **Enum migration pattern** — PostgreSQL `ALTER TYPE ... ADD VALUE` for new enum values. Downgrade is no-op (PG can't remove values).
4. **Re-assignment of previously reassigned booster** — Handled unique constraint by checking for existing REASSIGNED record and reactivating.
5. **Removed dead writes** — `order.roll_count = 0` was a dead write (not a DB column). Be careful about assuming fields exist.
6. **State machine override clearing** — When `is_override=True`, `execute_status_transition` already handles clearing `current_step`, `started_at` for backward transitions. Don't duplicate.

### Git Intelligence

Recent commits (last 5):
```
6381849 feat: implement story 2.9 — admin reassign booster with code review fixes
cd3a2ab feat: implement story 2.8 — cancel pending orders with code review fixes
5817b92 feat: implement story 2.7 — real-time order tracking via LiveTracker with code review fixes
130952e fix: use postgresql.ENUM with checkfirst to avoid duplicate type error in migration 016
c484ee6 feat: implement story 2.6 — order state machine tracking with code review fixes
```

**Patterns established:**
- All recent stories follow atomic commit pattern (implementation + code review fixes in one commit)
- Migration numbering is sequential (016, 017, next is 018)
- Test file naming: `test_{feature_name}.py` (e.g., `test_reassign_booster.py`)
- ENUM additions via ALTER TYPE (migration 017 pattern)
- State machine changes via `execute_status_transition()` with proper override flags

### Project Structure Notes

**Files to CREATE:**

| File | Purpose |
|------|---------|
| `backend/alembic/versions/018_order_edge_cases.py` | Migration: add `version` column to orders + new audit action enum values |
| `backend/app/services/stuck_order_service.py` | Stuck order detection logic (query + dedup + audit) |
| `backend/app/services/recovery_service.py` | Startup recovery scan (flag transitional orders) |
| `backend/tests/test_order_edge_cases.py` | Tests for concurrency, stuck detection, partial completion, recovery |
| `frontend/tests/order-edge-cases.spec.ts` | Playwright E2E tests for 409 handling and partial completion UI |

**Files to MODIFY:**

| File | Change |
|------|--------|
| `backend/app/models/order.py` | Add `version: Mapped[int]` to Order model |
| `backend/app/models/audit.py` | Add 3 new AuditAction enum values |
| `backend/app/services/state_machine.py` | Add `expected_version` param to `execute_status_transition()` and `execute_step_transition()`, increment version on transitions |
| `backend/app/schemas/order.py` | Add `version: int` to response schemas, add `PartialCompletionReviewRequest`, add optional `version` to mutation request schemas |
| `backend/app/routers/admin.py` | Add `POST /admin/orders/{order_id}/review-partial-completion`, wire `expected_version` into existing endpoints |
| `backend/app/routers/booster.py` | Add stale booster guard to step update endpoint |
| `backend/app/main.py` | Register `stuck_order_monitoring_task()` and `scan_transitional_orders()` in lifespan |
| `frontend/src/services/api/admin.ts` | Add `reviewPartialCompletion()`, add `version` param to mutation methods |
| `frontend/src/pages/admin/OrderDetail.tsx` | Add partial completion review modal, pass version in mutations, handle 409 |
| `bot/main.py` | Add `handle_stuck_order()` and `handle_recovery_scan()` webhook handlers |

**Files to READ (reference only, no modification):**

| File | Purpose |
|------|---------|
| `backend/app/services/sla_service.py` / `operations_service.py` | SLA config thresholds for stuck detection criteria |
| `backend/app/services/notification_service.py` | Notification patterns (call as-is for partial completion) |
| `backend/app/services/audit_service.py` | `log_order_event()` — call as-is |
| `backend/app/websocket.py` | `manager.notify_order_update()` — call as-is |
| `backend/tests/test_reassign_booster.py` | Test fixture patterns, mock patterns |
| `backend/tests/conftest.py` | Available fixtures: `admin_client`, `customer_client`, `booster_client`, `db_session` |

### Testing Pattern

Create `backend/tests/test_order_edge_cases.py` following the `test_reassign_booster.py` pattern:

- `pytestmark = pytest.mark.asyncio(loop_scope="session")`
- Use `admin_client` fixture for admin endpoints
- Use `customer_client` for booster step update rejection tests
- Create test orders using `_create_order_in_db()` helper
- Mock `manager` for WebSocket verification: `from unittest.mock import patch, AsyncMock`
- Available fixtures from conftest.py: `customer_user`, `booster_user`, `admin_user`, `test_service`, `db_session`, `customer_client`, `admin_client`, `booster_client`
- For concurrency tests: create order, update version via raw SQL in one path, then try API call with old version
- For stuck order tests: create orders with `updated_at` in the distant past (e.g., `_utc_now_naive() - timedelta(hours=24)`)
- For recovery tests: call `scan_transitional_orders(db)` directly (no need to test lifespan integration)

### References

- [Source: backend/app/services/state_machine.py] ALLOWED_STATUS_TRANSITIONS (line 20), validate_status_transition (line 41), execute_status_transition (line 101), execute_step_transition (line 149), record_transition (line 75)
- [Source: backend/app/models/order.py] OrderStatus (line 33), Order model (lines 98-236), OrderTransitionHistory (lines 315-352), ActorType (line 19), TransitionType (line 27), _utc_now_naive (line 14)
- [Source: backend/app/models/audit.py] AuditAction (line 13) — new values: ORDER_FLAGGED_STUCK, ORDER_PARTIAL_COMPLETION_REVIEWED, ORDER_RECOVERY_FLAGGED
- [Source: backend/app/routers/admin.py] override_order_status (lines 1338-1413), reassign_booster (lines 190-378), assign_booster (lines 119-185), confirm_order_payment
- [Source: backend/app/routers/booster.py] Step update endpoint — add booster ownership guard
- [Source: backend/app/main.py] sla_monitoring_task (lines 272-377), lifespan (lines 379-438) — follow exact same pattern for stuck_order_monitoring_task
- [Source: backend/app/services/operations_service.py] check_order_sla (lines 765-861), SLAConfig thresholds for stuck detection
- [Source: backend/app/websocket.py] manager.notify_order_update(), manager.send_personal() — for partial completion notifications
- [Source: backend/app/services/audit_service.py] log_order_event() — for all audit logging
- [Source: backend/app/services/notification_service.py] notify_order_status_change() — for partial completion "complete" decision
- [Source: backend/app/schemas/order.py] OrderResponse, OrderDetailResponse, OverrideStatusRequest — add version field
- [Source: bot/main.py] handle_sla_alert (lines 1658-1757) — follow for stuck-order and recovery-scan handlers
- [Source: _bmad-output/planning-artifacts/epics.md] Story 2.10 AC (lines 997-1028), Epic 2 context
- [Source: _bmad-output/planning-artifacts/architecture.md] Concurrency control (lines 320-330), background tasks (lines 253-259), error handling (lines 210-216)
- [Source: _bmad-output/project-context.md] All anti-patterns, testing patterns, deployment constraints

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

- Session 1: Implementation of Tasks 1-18, context overflow mid-Task 19
- Session 2: Task 19 completion + first code review pass (6 fixes applied)
- Session 3: BMAD adversarial code review (7 HIGH, 6 MEDIUM findings, all fixed)

### Completion Notes List

- Task 6.4 (confirm_order_payment version wiring) deliberately skipped — endpoint takes no JSON body, adding one breaks API contract
- Task 4 implemented in customer_experience.py (not booster.py as story spec said) — that's where the step update endpoint lives
- Bot tracking endpoint stale-booster guard skipped — bot authenticates as itself, not as a specific booster

### File List

**Created:**
- `backend/alembic/versions/018_order_edge_cases.py`
- `backend/app/services/stuck_order_service.py`
- `backend/app/services/recovery_service.py`
- `backend/tests/test_order_edge_cases.py`
- `frontend/tests/order-edge-cases.spec.ts`

**Modified:**
- `backend/app/models/order.py`
- `backend/app/models/audit.py`
- `backend/app/services/state_machine.py`
- `backend/app/schemas/order.py`
- `backend/app/routers/admin.py`
- `backend/app/routers/customer_experience.py`
- `backend/app/main.py`
- `frontend/src/services/api/admin.ts`
- `frontend/src/services/api/orders.ts`
- `frontend/src/pages/admin/OrderDetail.tsx`
- `bot/main.py`
