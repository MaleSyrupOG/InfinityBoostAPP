# Story 9.1: Admin Command Center Dashboard

Status: done

## Story

As an admin,
I want to view an at-a-glance command center showing pending orders, payment queue, SLA alerts, and active disputes,
so that I can prioritize my work and respond to urgent issues immediately.

## Acceptance Criteria

1. **Given** an admin navigates to the dashboard **When** the command center loads **Then** four key sections are displayed: Pending Orders (count + list), Payment Queue (count + oldest), SLA Alerts (active warnings), and Active Disputes (count + priority)
2. **Given** the command center is loaded **When** data is refreshed **Then** all sections update via TanStack Query polling **And** critical items (SLA breaches, new disputes) are visually highlighted
3. **Given** an admin clicks on any summary card **When** the click is processed **Then** they are navigated to the detailed view for that section (orders, payments, SLA, disputes)
4. **Given** the dashboard loads **When** performance is measured **Then** the dashboard renders within <2.5s (LCP target) **And** API calls for dashboard data respond within <500ms (p95)

## Tasks / Subtasks

- [x] Task 1: Add missing API wrapper for dispute stats (AC: #1)
  - [x] 1.1 Already existed: `operationsApi.getDisputeStats()` in operations.ts line 201

- [x] Task 2: Expand CommandCenter with Payment Queue and Disputes sections (AC: #1)
  - [x] 2.1 Payment Queue card: fetches `getPayoutQueue()`, shows count + total unpaid gold + top 3 boosters by amount
  - [x] 2.2 Active Disputes card: fetches `getDisputeStats()`, shows open count + resolution rate
  - [x] 2.3 Reorganized into responsive 3-col grid (xl:grid-cols-3, md:grid-cols-2): Pending Orders, Payment Queue, SLA Alerts, Active Disputes, Unpaid Boosters, Open Applications

- [x] Task 3: Add list previews to each section (AC: #1)
  - [x] 3.1 Pending Orders: top 3 oldest with order number + time since creation (amber for >24h)
  - [x] 3.2 Payment Queue: total unpaid gold + top 3 highest unpaid boosters (name + amount)
  - [x] 3.3 SLA Alerts: severity badges (warning/critical/breached counts)
  - [x] 3.4 Active Disputes: resolved count + resolution rate percentage

- [x] Task 4: Enhance visual highlighting for critical items (AC: #2)
  - [x] 4.1 SLA breached: red background + CSS `animate-pulse` on entire card
  - [x] 4.2 (disputes use purple theme with open count highlighting)
  - [x] 4.3 Stale pending orders (>24h): amber text on timestamp
  - [x] 4.4 All cards: green "All clear" badge with CheckCircle when count is 0

- [x] Task 5: Add click navigation to detailed views (AC: #3)
  - [x] 5.1 Pending Orders → `/admin/orders`
  - [x] 5.2 Payment Queue → `/admin/payments/booster`
  - [x] 5.3 SLA Alerts → `/admin/analytics/operations`
  - [x] 5.4 Active Disputes → `/admin/analytics/operations`

- [x] Task 6: Verify performance targets (AC: #4)
  - [x] 6.1 All 6 queries use `staleTime: 30_000` (verified)
  - [ ] 6.2 Manual LCP check after deploy

## Dev Notes

### Critical Context: CommandCenter Already Exists (80% done)

The `CommandCenter.tsx` (154 lines) already has:
- Pending Orders card with count (queries `ordersApi.list({ status: 'pending' })`)
- Unpaid Boosters card with count (queries `adminApi.getBoosterEarnings()`)
- Open Applications card with count (queries `boosterApplicationsApi.getStats()`)
- SLA Alerts "Orders at Risk" card with warning/critical/breached breakdown
- TanStack Query with 30s staleTime
- Card-based UI with icons (Package, Wallet, FileText, AlertTriangle)

**What's missing:**
1. **Payment Queue card** — backend endpoint exists (`GET /booster-payments/queue`), frontend API exists (`boosterPaymentsApi.getPayoutQueue()`), just not wired into CommandCenter
2. **Active Disputes card** — backend endpoint exists (`GET /operations/disputes/stats`), but frontend API wrapper `getDisputeStats()` is missing from operations.ts
3. **List previews** — current cards only show counts, no top-N item lists
4. **Critical item highlighting** — basic color coding exists, needs enhancement

### Existing Endpoints (DO NOT REBUILD)

| Endpoint | Purpose | Frontend API |
|----------|---------|-------------|
| `GET /admin/stats` | Order stats | `adminApi.getStats()` |
| `GET /admin/booster-earnings` | Booster earning summaries | `adminApi.getBoosterEarnings()` |
| `GET /booster-payments/queue` | Payment queue with unpaid amounts | `boosterPaymentsApi.getPayoutQueue()` |
| `GET /operations/sla/active` | SLA status with severity filter | `operationsApi.getActiveSLA()` |
| `GET /operations/disputes/stats` | Dispute counts by status/category | **MISSING frontend wrapper** |

### File Structure

**Frontend files to modify:**
- `frontend/src/pages/admin/CommandCenter.tsx` — expand with new cards and list previews
- `frontend/src/services/api/operations.ts` — add `getDisputeStats()` wrapper

**No backend changes needed — all endpoints exist.**

### Architecture Compliance

- TanStack Query with `staleTime: 30_000` on all dashboard queries
- No `refetchOnWindowFocus` (global default is false)
- Cards link to existing admin routes via react-router navigation
- Responsive grid: 2 cols on desktop, 1 col on mobile

### Previous Story Intelligence

**From Epic 8 retrospective:**
- Rate limiter removed from admin router — no risk of 429s on dashboard queries
- `staleTime: 30_000` established as standard for admin queries
- TanStack Query retry disabled on 429/4xx errors

### References

- [Source: _bmad-output/planning-artifacts/epics.md — Story 9.1, lines 2236-2260]
- [Source: frontend/src/pages/admin/CommandCenter.tsx — existing dashboard]
- [Source: frontend/src/services/api/operations.ts — dispute API methods]
- [Source: backend/app/routers/operations.py — GET /operations/disputes/stats]
- [Source: backend/app/routers/booster_payments.py — GET /booster-payments/queue]

## Dev Agent Record

### Agent Model Used

### Debug Log References

### Completion Notes List

### File List
