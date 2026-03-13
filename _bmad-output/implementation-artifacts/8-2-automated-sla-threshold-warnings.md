# Story 8.2: Automated SLA Threshold Warnings

Status: done

## Story

As a system,
I want to fire automated warnings at configurable SLA thresholds (75%, 90%),
so that stakeholders are alerted before SLA breaches occur.

## Acceptance Criteria

1. **Given** an order reaches 75% of its expected completion time
   **When** the threshold is crossed
   **Then** a warning-level alert is generated
   **And** the assigned booster is notified to prioritize the order

2. **Given** an order reaches 90% of its expected completion time
   **When** the threshold is crossed
   **Then** a critical-level alert is generated
   **And** the admin team is notified for potential intervention

3. **Given** SLA thresholds are configurable
   **When** an admin updates the thresholds
   **Then** the new thresholds apply to all future evaluations
   **And** currently monitored orders are re-evaluated against new thresholds

4. **Given** a warning has already been sent for a threshold
   **When** the same threshold is evaluated again on the next cycle
   **Then** the warning is not re-sent (deduplicated)

## EXISTING INFRASTRUCTURE — DO NOT REBUILD

**Story 8.1 built ~95% of this story's requirements.** The threshold warning system is operational. This story closes the remaining gaps: real-time admin dashboard WebSocket alerts and in-app notification records.

| Component | Status | Location |
|-----------|--------|----------|
| `SLAConfig.warning_threshold` (default 75%) | DONE | `backend/app/models/operations.py` L352 |
| `SLAConfig.critical_threshold` (default 90%) | DONE | `backend/app/models/operations.py` L353 |
| `check_order_sla()` uses warning/critical thresholds | DONE | `backend/app/services/operations_service.py` L797-876 |
| `sla_monitoring_task()` sends alerts for warning/critical/breached | DONE | `backend/app/main.py` L318-361, L408-412 |
| Bot `handle_sla_alert()` webhook — DMs booster + posts to admin channel | DONE | `bot/main.py` L2014-2125 |
| AuditLog-based dedup (4h window, survives restarts) | DONE | `backend/app/main.py` (SLA_ALERT_SENT action) |
| Frontend SLA config edit UI (warning/critical threshold inputs) | DONE | `frontend/src/pages/admin/tabs/OperationsTab.tsx` L578-632 |
| Backend SLA config CRUD endpoints (PUT updates thresholds) | DONE | `backend/app/routers/operations.py` L964-1024 |
| SLABadge component (ok/warning/critical/breached) | DONE | `frontend/src/components/admin/shared/SLABadge.tsx` |
| Batch SLA dashboard endpoint | DONE | `GET /operations/sla/active` |
| Re-evaluation on threshold change | DONE | Background task runs every 5 min, reads current SLAConfig |

**What's MISSING (this story delivers):**

1. **Real-time WebSocket broadcast of SLA alerts to admin dashboard**: When the background task detects a threshold crossing, it only sends a webhook to the bot. The admin web dashboard does NOT receive real-time SLA alerts — admins must check Discord or wait for the 60s TanStack Query refetch on the SLA badge.
2. **In-app notification records for admins**: SLA alerts create AuditLog entries but do NOT create Notification records. Admins have no in-app notification history for SLA warnings.
3. **Integration tests for threshold warning flow**: Story 8.1 tested detection and batch endpoint but not the full alert-generation flow (threshold crossing → alert generation → dedup verification).

## Tasks / Subtasks

- [x] Task 1: Backend — WebSocket broadcast for SLA threshold alerts (AC: #1, #2)
  - [x] 1.1 In `backend/app/main.py` → `sla_monitoring_task()`: after the Discord webhook is sent (inside `send_sla_alert()`), broadcast a WebSocket message to admin users. Use existing `manager.broadcast()` pattern. Message type: `'sla_alert'`. Payload: `{ order_id, order_number, service_name, booster_name, breach_type, alert_status, percentage, minutes_over }`.
  - [x] 1.2 In `backend/app/websocket.py`: add `'sla_alert'` to the WebSocket message type handling. The WebSocket manager already supports broadcasting — just ensure the message type is registered. Check if there's a message type whitelist or validation.
  - [x] 1.3 In `frontend/src/hooks/useWebSocket.ts`: add `'sla_alert'` to the `WebSocketMessage` type union. Currently supports: `'order_update'`, `'new_order'`, `'progress_update'`, etc. Add the new type with appropriate payload typing.
  - [x] 1.4 In the admin dashboard (CommandCenter.tsx or OrdersTab.tsx): handle incoming `'sla_alert'` WebSocket messages. When received, invalidate the `['sla-active']` TanStack Query to trigger an immediate refetch of the SLA badge data. Optionally show a Sonner toast: "SLA Warning: Order #{order_number} at {percentage}%".

- [x] Task 2: Backend — In-app notification records for SLA alerts (AC: #1, #2)
  - [x] 2.1 In `backend/app/main.py` → `sla_monitoring_task()`: after creating the AuditLog entry, also create a Notification record for admin users. Use `notification_service.create_notification()` (or equivalent). Target: all admin users. Type: `'sla_warning'` or `'sla_critical'`. Message: "Order #{order_number}: SLA at {percentage}% ({alert_status})".
  - [x] 2.2 Check how the notification service works — `backend/app/services/notification_service.py`. Determine if it supports bulk admin notifications or if individual records are needed per admin user. Follow existing patterns for admin notifications (e.g., from dispute or payment flows).
  - [x] 2.3 If the notification service requires a specific user_id, query all admin users and create one notification per admin. Use the same dedup approach (AuditLog check already prevents duplicate alerts — the notification is created alongside).

- [x] Task 3: Backend — Threshold validation on config update (AC: #3)
  - [x] 3.1 In `backend/app/routers/operations.py` → `PUT /sla/config/{config_id}`: add validation that `warning_threshold < critical_threshold`. Currently both accept 50-99 range but there's no cross-field validation. Reject with 422 if warning >= critical.
  - [x] 3.2 Same validation on `POST /sla/config` (creation endpoint).
  - [x] 3.3 Frontend: In `OperationsTab.tsx` edit panel, add client-side validation: if warning >= critical, show inline error "Warning threshold must be less than critical threshold".

- [x] Task 4: Backend tests — Threshold warning flow (AC: all)
  - [x] 4.1 In `backend/tests/test_sla.py`, add `TestThresholdWarnings` class:
    - Test: order at 76% of completion time → `check_order_sla()` returns `"warning"` status when SLAConfig has default 75% warning threshold
    - Test: order at 91% → returns `"critical"` status when SLAConfig has default 90% critical threshold
    - Test: order at 60% → returns `"ok"` status (below warning threshold)
    - Test: custom thresholds (60%, 80%) → warning fires at 61%, critical at 81%
    - Test: warning_threshold >= critical_threshold rejected on config create/update
  - [x] 4.2 Test dedup: create an SLA_ALERT_SENT AuditLog entry for an order, then verify `check_order_sla()` still returns the correct status (dedup is in the task, not in the check function — just verify the data model supports it).
  - [x] 4.3 Test batch endpoint reflects threshold status: create orders at various SLA percentages, call `GET /operations/sla/active?status_filter=warning`, verify only warning-level orders returned.

- [x] Task 5: Frontend tests — WebSocket SLA alert handling (AC: #1, #2)
  - [x] 5.1 Verify TypeScript compilation passes with new `'sla_alert'` WebSocket message type.
  - [x] 5.2 Verify production build succeeds (`npm run build`).

## Dev Notes

### Architecture: Threshold Warning Flow (Complete After This Story)

```
sla_monitoring_task() [every 5 min]
  │
  ├── Query active orders (PENDING, CONFIRMED, IN_PROGRESS)
  │   └── Eagerly load: service, booster
  │
  ├── For each order:
  │   ├── get_sla_config(service_id, category) → SLAConfig or None
  │   │
  │   ├── check_order_sla(order, sla_config):
  │   │   ├── Uses sla_config.warning_threshold (default 75)
  │   │   ├── Uses sla_config.critical_threshold (default 90)
  │   │   └── Returns status: "ok" | "warning" | "critical" | "breached"
  │   │
  │   ├── If warning/critical/breached:
  │   │   ├── AuditLog dedup check (4h window by order+breach_type+alert_status)
  │   │   ├── If not already notified:
  │   │   │   ├── record_sla_breach() [breached only]
  │   │   │   ├── Send Discord webhook → bot DMs booster + posts admin channel
  │   │   │   ├── [NEW] WebSocket broadcast → admin dashboard real-time update
  │   │   │   ├── [NEW] Create Notification records for admin users
  │   │   │   └── Create SLA_ALERT_SENT audit entry
  │   │   └── If already notified: skip (dedup)
  │   │
  │   └── Per-order try/except (error isolation)
  │
  └── Log summary: "Checked N orders, M alerts sent"
```

### Critical Patterns to Follow

**WebSocket broadcast pattern**: Use `manager.broadcast()` from `backend/app/websocket.py`. The broadcast sends to all connected clients. The frontend filters by message type. Existing pattern from order updates:
```python
await manager.broadcast(json.dumps({
    "type": "sla_alert",
    "data": {
        "order_id": order.id,
        "order_number": order.order_number,
        "alert_status": alert_status,
        "percentage": percentage,
    }
}))
```

**Notification service pattern**: Check `backend/app/services/notification_service.py` for the create method signature. Follow existing admin notification patterns. The notification is for web UI display — Discord is handled separately by the bot webhook.

**Threshold validation**: `warning_threshold` and `critical_threshold` are Integer columns (percent, 0-100). Validation: `0 < warning < critical < 100`. Reject at API level with 422 + clear error message.

**`_utc_now_naive()`**: All datetime comparisons use naive UTC. Import from `backend/app/utils.py`.

**Flush, don't commit in services**: Background task in `main.py` owns the commit. Service functions use `db.flush()`.

**Per-item error isolation**: Each order wrapped in `try/except`. Log error with `order.id`, continue to next.

### Anti-Patterns to Avoid

- **DO NOT** rebuild the threshold detection — `check_order_sla()` already compares against `warning_threshold` and `critical_threshold`
- **DO NOT** rebuild the dedup system — AuditLog-based dedup with 4h window is in place
- **DO NOT** rebuild the Discord alert flow — `send_sla_alert()` → bot webhook is working
- **DO NOT** create new router files — extend existing `operations.py` if needed
- **DO NOT** use `datetime.utcnow()` — use `_utc_now_naive()` helper
- **DO NOT** use `db.commit()` in service functions — caller owns the commit
- **DO NOT** add WebSocket message types that bypass the existing manager — use `manager.broadcast()`
- **DO NOT** create a separate SLA notification service — use the existing `notification_service`

### Existing WebSocket Infrastructure

- **Manager**: `backend/app/websocket.py` — `ConnectionManager` class with `broadcast()`, `notify_order_update()`, `send_personal_message()`
- **Frontend hook**: `frontend/src/hooks/useWebSocket.ts` — `useWebSocket()` hook with message type dispatch
- **Current message types**: `'order_update'`, `'new_order'`, `'progress_update'`, `'booster_assigned'`, `'order_completed'`, `'rolling_update'`, `'step_update'`, `'notification'`, `'milestone'`
- **Max connections**: 500 total, 5 per IP, 3 per user

### Existing Notification Infrastructure

- **Service**: `backend/app/services/notification_service.py`
- **Purpose**: Creates Notification records in DB, sends via WebSocket or Discord
- **Used by**: Order status changes, payment confirmations, review prompts, milestone achievements

### Previous Story Intelligence (8.1)

Key learnings from Story 8.1:
- `check_order_sla()` was refactored to support `completion_source` field — don't modify this, extend it
- The batch endpoint `GET /operations/sla/active` uses `selectinload` for N+1 prevention — follow this pattern
- AuditLog dedup uses JSONB `details` field filtering — proven pattern, follow exactly
- `SLABadge.tsx` uses `role="status"` ARIA — maintain accessibility patterns
- Migration used `IF NOT EXISTS` for idempotency — follow if adding new enum values
- Code review found: don't use `scalar_one_or_none()` on queries that could return multiple rows — use `.first()`
- Code review found: use `db.flush()` not `db.commit()` in `record_sla_breach()`

### Git Intelligence

Recent commits relevant to this story:
- `03537c3` feat: Story 8.1 — SLA monitoring with estimated_minutes fallback, batch endpoint, AuditLog dedup
- `4ab6558` fix: recharts v3 tooltip types — payload property is now optional (if using recharts for SLA charts)

### Project Structure Notes

**Backend (modified files):**
- `backend/app/main.py` — Add WebSocket broadcast + notification creation in `sla_monitoring_task()`
- `backend/app/websocket.py` — Verify `'sla_alert'` message type is supported (may need no changes if broadcast accepts any type)
- `backend/app/routers/operations.py` — Add cross-field threshold validation on POST/PUT

**Frontend (modified files):**
- `frontend/src/hooks/useWebSocket.ts` — Add `'sla_alert'` to WebSocketMessage type
- `frontend/src/pages/admin/CommandCenter.tsx` — Handle `'sla_alert'` messages (invalidate query + toast)
- `frontend/src/pages/admin/tabs/OperationsTab.tsx` — Add client-side threshold validation
- `frontend/src/pages/admin/tabs/OrdersTab.tsx` — Optional: handle `'sla_alert'` for immediate SLA badge refresh

**Tests (modified):**
- `backend/tests/test_sla.py` — Add ~6-8 threshold warning tests

**No new files expected** — this story extends existing infrastructure only.

### References

- [Source: backend/app/models/operations.py#L332-410] — SLAConfig and SLABreach models
- [Source: backend/app/services/operations_service.py#L765-889] — check_order_sla() with threshold logic
- [Source: backend/app/main.py#L285-412] — sla_monitoring_task() and send_sla_alert()
- [Source: backend/app/routers/operations.py#L929-1176] — SLA config CRUD endpoints
- [Source: backend/app/websocket.py] — ConnectionManager WebSocket broadcast
- [Source: backend/app/services/notification_service.py] — Notification creation service
- [Source: frontend/src/hooks/useWebSocket.ts] — WebSocket message type handling
- [Source: frontend/src/pages/admin/CommandCenter.tsx] — Admin dashboard with SLA summary
- [Source: frontend/src/pages/admin/tabs/OperationsTab.tsx] — SLA config edit UI
- [Source: frontend/src/components/admin/shared/SLABadge.tsx] — SLA status badge component
- [Source: bot/main.py#L2014-2125] — handle_sla_alert() webhook handler
- [Source: _bmad-output/implementation-artifacts/8-1-monitor-order-progress-against-expected-times.md] — Previous story with full dev notes

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

- Redis tunnel required for API-level tests (auth password needed)
- Pre-existing bug: SLAConfigCreate was missing auto_reassign_on_breach/notify_admin_on_warning/notify_admin_on_breach fields — restored them

### Completion Notes List

- Task 1: Added WebSocket broadcast in `send_sla_alert()` using `manager.broadcast()` with `sla_alert` message type. Frontend handles it in `useWebSocket.ts` with SLA-specific toast notifications (warning/error) and `['sla-active']` query invalidation.
- Task 2: Added in-app Notification records for all admin users on SLA alerts. Created `SLA_WARNING` and `SLA_BREACH` NotificationType enum values with Alembic migration 033. Follows existing `notify_admins_order_ready_for_completion()` pattern — one notification per admin with personal WebSocket delivery.
- Task 3: Added Pydantic `model_validator` on `SLAConfigCreate` enforcing `warning_threshold < critical_threshold`. Returns 422 on both POST and PUT. Frontend edit form validates client-side with `setCustomValidity()`.
- Task 4: Added 8 new tests in `TestThresholdWarnings` class — warning at 76%, critical at 91%, ok at 60%, custom thresholds 60%/80%, two rejection tests (>= and ==), update rejection, batch filter. All 33 SLA tests pass.
- Task 5: TypeScript compilation and production build both succeed.

### Change Log

- 2026-03-13: Story 8.2 implemented — WebSocket SLA alerts, admin notifications, threshold validation, 8 new tests
- 2026-03-13: Code review fixes — falsy zero-value checks, critical→SLA_BREACH mapping, WS notification pattern compliance, N+1 admin query, SLAConfigUpdate schema, notification severity alignment

### File List

- backend/app/main.py (modified) — WebSocket broadcast + admin notification creation in send_sla_alert()
- backend/app/models/notification.py (modified) — Added SLA_WARNING and SLA_BREACH enum values
- backend/app/routers/operations.py (modified) — Added model_validator for threshold cross-validation, SLAConfigUpdate schema for PUT
- backend/alembic/versions/033_sla_notif_types.py (new) — Migration adding notificationtype enum values
- backend/tests/test_sla.py (modified) — Added TestThresholdWarnings class with 8 tests
- frontend/src/hooks/useWebSocket.ts (modified) — Added sla_alert message type with toast handling, severity-aligned notifications
- frontend/src/pages/admin/tabs/OperationsTab.tsx (modified) — Client-side threshold validation
- _bmad-output/implementation-artifacts/sprint-status.yaml (modified) — Sprint tracking sync
