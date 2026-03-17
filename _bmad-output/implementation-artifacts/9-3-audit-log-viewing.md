# Story 9.3: Audit Log Viewing

Status: done

## Story

As an admin,
I want to view audit logs of all admin actions with timestamps and actor identification,
so that I can track who did what and maintain accountability.

## Acceptance Criteria

1. **Given** an admin navigates to the audit log section **When** the logs load **Then** all admin actions are displayed in reverse chronological order with: timestamp, admin username, action type, affected resource, and changes made
2. **Given** an admin wants to find specific actions **When** they apply filters **Then** they can filter by: admin user, action type, date range, and resource type **And** results update within <500ms
3. **Given** an admin views an audit log entry **When** they click on an entry **Then** the full detail is displayed including the JSON diff of old/new values
4. **Given** audit logs are generated **When** any admin action occurs **Then** the action is automatically logged with no opt-out mechanism

## Tasks / Subtasks

- [x] Task 1: Add date range filter to AuditLogTab (AC: #2)
  - [x] 1.1 Added start_date and end_date type="date" inputs to filter row
  - [x] 1.2 Passes start_date/end_date as ISO strings to getAuditLogs()
  - [x] 1.3 Both dates included in TanStack Query key

- [x] Task 2: Add user filter to AuditLogTab (AC: #2)
  - [x] 2.1 Extracts distinct users from current audit log data (no extra endpoint)
  - [x] 2.2 User dropdown passes user_id to API query

- [x] Task 3: Enhance detail panel with IP address (AC: #3)
  - [x] 3.1 Added IP Address field to AuditLogDetail panel
  - [x] 3.2 user_agent not in backend response schema — skipped (ip_address is sufficient)

- [x] Task 4: Verify automatic logging coverage (AC: #4)
  - [x] 4.1 AuditLogMiddleware logs all admin route requests (verified in middleware.py)
  - [x] 4.2 Key actions verified: ORDER_ASSIGNED (9.2), DISPUTE_RESOLVED (8.6), REFUND_ISSUED (8.6), SLA_ALERT_SENT (8.1)

**Additional improvements:**
- Added "Clear all filters" button when any filter is active
- Added SLA/dispute action color coding (orange/purple)
- Added staleTime: 30_000 to main audit query
- Updated admin.ts getAuditLogs type to include start_date, end_date, resource_id params

## Dev Notes

### Critical Context: 90% Built

**Backend** — fully complete:
- `GET /admin/audit-logs` with filters: action, user_id, resource_type, resource_id, start_date, end_date, limit, offset
- `GET /admin/audit-logs/actions` — lists available action types
- `GET /admin/audit-logs/resource-types` — lists resource types with entries
- `AuditLogMiddleware` automatically logs all API requests
- `log_audit_event()` creates explicit entries for key actions

**Frontend** — mostly complete:
- `AuditLogTab.tsx`: DataTable with timestamp, user, action, resource, details columns
- Action type dropdown filter, resource type dropdown filter
- Detail SlidePanel on row click: action badge, full fields, raw JSON details
- Client-side search, CSV export
- **MISSING:** date range filter, user filter, IP/user agent in detail panel

**What needs building:**
1. Date range inputs in filter section (2 HTML date inputs)
2. User dropdown filter
3. IP + user agent display in detail panel

### Existing API (DO NOT REBUILD)

```typescript
adminApi.getAuditLogs(params?: {
  action?: string;
  user_id?: string;
  resource_type?: string;
  resource_id?: string;
  start_date?: string;
  end_date?: string;
  limit?: number;
  offset?: number;
})
```

### File Structure

**Frontend files to modify:**
- `frontend/src/pages/admin/tabs/AuditLogTab.tsx` — add date range + user filter + detail enhancements

**No backend changes needed.**

### References

- [Source: _bmad-output/planning-artifacts/epics.md — Story 9.3, lines 2288-2311]
- [Source: frontend/src/pages/admin/tabs/AuditLogTab.tsx — existing audit log UI]
- [Source: backend/app/routers/audit.py — audit log API endpoints]
- [Source: backend/app/services/audit_service.py — log_audit_event(), get_audit_logs()]

## Dev Agent Record

### Agent Model Used

### Debug Log References

### Completion Notes List

### File List
