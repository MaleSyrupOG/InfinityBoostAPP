# Roadmap: Infinity Boost

## Milestones

- v1.0 Infrastructure, Dependencies & Multi-Booster (Phases 1-10) -- SHIPPED 2026-02-05
- v2.0 Admin Dashboard Redesign (Phases 11-14) -- IN PROGRESS

## Phases

<details>
<summary>v1.0 Infrastructure, Dependencies & Multi-Booster (Phases 1-10) -- SHIPPED 2026-02-05</summary>

### Phase 1: Infrastructure Hardening
**Goal**: Production deployment is stable, observable, and safe to iterate on
**Plans**: 3 plans

Plans:
- [x] 01-01-PLAN.md -- Production Docker hardening (--reload removal, version key, Python 3.12 base image)
- [x] 01-02-PLAN.md -- Health checks and graceful shutdown with logged startup/shutdown
- [x] 01-03-PLAN.md -- File upload MIME validation via magic bytes (filetype library)

### Phase 2: Error Handling & Resilience
**Goal**: The system fails explicitly with actionable errors instead of silently swallowing failures
**Plans**: 5 plans

Plans:
- [x] 02-01-PLAN.md -- Backend error infrastructure (errors.py, logging_config.py, global exception handlers)
- [x] 02-02-PLAN.md -- Bounded rate limiter and login attempt tracker (middleware.py extraction)
- [x] 02-03-PLAN.md -- Backend exception handler audit across all routers and services
- [x] 02-04-PLAN.md -- Bot shared aiohttp session (api_client.py, cog refactoring)
- [x] 02-05-PLAN.md -- Bot exception handler audit, logging, and admin alerts

### Phase 3: Backend Dependencies (Safe)
**Goal**: Backend runs on current safe-upgrade dependencies without behavioral changes
**Plans**: 2 plans

Plans:
- [x] 03-01-PLAN.md -- DB stack upgrade (SQLAlchemy 2.0.46, asyncpg 0.31.0, Alembic 1.18.3 bootstrap) and verification script
- [x] 03-02-PLAN.md -- Network stack upgrade (discord.py 2.6.4, aiohttp 3.11.11, websockets 14.2) and full verification

### Phase 4: Backend Dependencies (Breaking)
**Goal**: Backend runs on latest FastAPI/Pydantic/uvicorn stack with python-jose replaced by PyJWT
**Plans**: 3 plans

Plans:
- [x] 04-01-PLAN.md -- FastAPI/Pydantic/pydantic-settings/uvicorn upgrade with class Config to ConfigDict conversion and strict mode
- [x] 04-02-PLAN.md -- python-jose to PyJWT migration and httpx 0.28.1 upgrade
- [x] 04-03-PLAN.md -- aiofiles/pywebpush/python-multipart upgrades and Phase 4 verification script

### Phase 5: Frontend Dependencies (Safe)
**Goal**: Frontend builds and runs on current safe-upgrade dependencies without behavioral changes
**Plans**: 1 plan

Plans:
- [x] 05-01-PLAN.md -- Full npm outdated audit, safe dependency upgrades (plugin-react v5, TanStack Query, axios, autoprefixer), build and route verification

### Phase 6: React 19 Migration
**Goal**: Frontend runs on React 19 with updated router and all pages functional
**Plans**: 2 plans

Plans:
- [x] 06-01-PLAN.md -- React 19 core migration (helmet-async removal, React 19 upgrade, react-router v7, TypeScript types)
- [x] 06-02-PLAN.md -- Playwright route verification tests and human verification

### Phase 7: Code Quality & Testing
**Goal**: Monolithic components are split into maintainable modules and critical business logic has test coverage
**Plans**: 5 plans

Plans:
- [x] 07-01-PLAN.md -- AdminDashboard.tsx tab extraction (14 tabs to pages/admin/tabs/)
- [x] 07-02-PLAN.md -- api.ts module split with barrel exports (14 domain modules to services/api/)
- [x] 07-03-PLAN.md -- Test infrastructure (pytest-asyncio, conftest.py, async DB fixtures, JWT factories)
- [x] 07-04-PLAN.md -- Auth security edge case tests and payment flow tests
- [x] 07-05-PLAN.md -- Order lifecycle tests and SLA monitoring tests

### Phase 8: Multi-Booster Data Model
**Goal**: Database schema supports multi-booster orders with backward-compatible dual-write for existing single-booster flows
**Plans**: 4 plans

Plans:
- [x] 08-01-PLAN.md -- Alembic migration and ORM models (enums, OrderBooster table, new columns on orders/services/users, backfill)
- [x] 08-02-PLAN.md -- Pydantic schemas for multi-booster fields and AssemblyService state machine
- [x] 08-03-PLAN.md -- Dual-write in bot end-roll, admin assign, orders update, and assembly API endpoints
- [x] 08-04-PLAN.md -- Multi-booster integration tests (models, assembly service, dual-write API)

### Phase 9: Multi-Booster Recruitment & Discord
**Goal**: Lead booster can recruit a full group through Discord and the order cannot start until all slots are filled
**Plans**: 5 plans

Plans:
- [x] 09-01-PLAN.md -- Migration, model/schema extensions, and AssemblyService recruitment methods
- [x] 09-02-PLAN.md -- Recruitment API endpoints (invite, accept, decline, leave, start, group, expire)
- [x] 09-03-PLAN.md -- Discord bot recruitment cog with slash commands and DynamicItem DM buttons
- [x] 09-04-PLAN.md -- Group embed, expiry background task, and roll-win integration
- [x] 09-05-PLAN.md -- Recruitment API integration tests

### Phase 10: Multi-Booster Payouts & Completion
**Goal**: Multi-booster orders complete with equal payout splits and full visibility in admin dashboard and frontend
**Plans**: 4 plans

Plans:
- [x] 10-01-PLAN.md -- Migration 004 (payment_status), PaymentStatus enum, payout calculation constant, payout locking in start_order/complete_order, OrderBoosterResponse extension
- [x] 10-02-PLAN.md -- Admin earnings refactor for multi-booster, per-booster payment endpoints, bot.py 0.7 fix
- [x] 10-03-PLAN.md -- Frontend types (Order + OrderBooster), GroupComposition component, OrderLookup + BoosterDashboard integration
- [x] 10-04-PLAN.md -- Admin BoosterPaysTab per-booster payment tracking, OrdersTab multi-booster display

</details>

### v2.0 Admin Dashboard Redesign (In Progress)

**Milestone Goal:** Replace the 14-tab horizontal scrollbar admin dashboard with a sidebar-based layout featuring a command center, shared components, proper analytics charts, and consistent UX patterns -- making daily admin operations faster and less error-prone.

**Scope:** Frontend-only. No backend changes. No Alembic migrations. Only recharts as new npm dependency.

- [x] **Phase 11: Layout Foundation & Routing** - Sidebar navigation, URL routing, auth guard, command center, lazy-loaded pages
- [x] **Phase 12: Shared Components** - DataTable, SlidePanel, ConfirmAction, useToast, CSV export, date range picker, skeleton loading
- [x] **Phase 13: Page Refactoring** - Adopt shared components across all admin pages, unified payment workflow, split-view orders
- [x] **Phase 14: Analytics & Polish** - Recharts integration, trend indicators, notification badges, tablet responsiveness

## Phase Details

### Phase 11: Layout Foundation & Routing
**Goal**: Admin navigates between pages via a persistent sidebar with URL-based routing, sees a command center landing page with action items, and stats cards persist across all pages
**Depends on**: Phase 10 (v1.0 complete)
**Requirements**: NAV-01, NAV-02, NAV-03, NAV-04, NAV-05, CMD-01, CMD-02
**Success Criteria** (what must be TRUE):
  1. Admin sees a left sidebar with grouped navigation sections (Dashboard, Orders, Payments, People, Analytics, System) and can click to navigate between pages
  2. Each admin page has a distinct URL (e.g., `/admin/orders`, `/admin/payments/booster`) that supports browser back/forward, bookmarks, and direct URL entry
  3. Non-admin users navigating to any `/admin/*` URL are redirected before any admin UI is visible (no flash of sidebar or page content)
  4. Sidebar collapses to icon-only mode on desktop and becomes a slide-over drawer on mobile viewports
  5. Admin landing page (`/admin`) shows action items with counts (pending orders, unpaid boosters, open applications, SLA breaches) and quick navigation to each
**Plans**: 4 plans

Plans:
- [x] 11-01-PLAN.md -- AdminLayout shell, AdminSidebar (collapse/drawer), AdminStatsBar (10s polling), AdminBreadcrumb, PageSkeleton, lucide-react install
- [x] 11-02-PLAN.md -- App.tsx route migration (15 nested routes under AdminLayout), StatsTab useQuery refactor, vite.config.ts manual chunks update
- [x] 11-03-PLAN.md -- CommandCenter landing page with 4 action item cards (pending orders, unpaid boosters, open applications, SLA breaches)
- [x] 11-04-PLAN.md -- Build verification, integration fixes, and human verification checkpoint for all Phase 11 success criteria

### Phase 12: Shared Components
**Goal**: Reusable UI components exist that provide consistent table display, detail panels, confirmations, feedback, and date filtering across all admin pages
**Depends on**: Phase 11
**Requirements**: COMP-01, COMP-02, COMP-03, COMP-04, COMP-05, COMP-06, COMP-07, COMP-08, COMP-09
**Success Criteria** (what must be TRUE):
  1. DataTable component renders sortable columns (click header to toggle asc/desc), paginated rows (25/50/100 page size), text search filtering, and a CSV export button -- verified with sample data
  2. Destructive actions (delete user, cancel order) show a styled inline confirmation dialog instead of the browser's native `window.confirm()`
  3. Successful mutations (confirm payment, approve application) show a toast notification with success/error feedback instead of silent completion or `alert()`
  4. SlidePanel opens from the right edge with smooth animation for complex entity detail views (order detail, user profile) and closes on Escape or backdrop click
  5. Date range picker allows selecting a start and end date for filtering time-based data (transactions, analytics)
**Plans**: 4 plans

Plans:
- [x] 12-01-PLAN.md -- DataTable generic component (sort, pagination, search, skeleton, CSV export) + shared utils extraction (formatDate, formatGold, statusConfig)
- [x] 12-02-PLAN.md -- ToastProvider + useToast hook + ConfirmAction modal + all CSS animations + AdminLayout ToastProvider wrapping
- [x] 12-03-PLAN.md -- SlidePanel component with sticky header/footer, keyboard dismiss, backdrop, shared scroll lock
- [x] 12-04-PLAN.md -- DateRangePicker component with presets + barrel index + build verification checkpoint

### Phase 13: Page Refactoring
**Goal**: All admin pages use shared components with consistent UX patterns, orders have a split-view with detail panel, and payment pages share a unified workflow
**Depends on**: Phase 12
**Requirements**: PAGE-01, PAGE-02, PAGE-03, PAGE-04, PLSH-01, PLSH-02, PLSH-03
**Success Criteria** (what must be TRUE):
  1. All 8 table-based admin pages (Orders, Users, Transactions, Booster Pays, Advertiser Pays, Applications, Audit Log, Webhooks) render their data through the shared DataTable component with sorting, pagination, and search
  2. OrdersPage shows a split-view where clicking an order row opens a SlidePanel with full order detail (timeline, group composition, payment status) without leaving the orders list
  3. BoosterPaysPage and AdvertiserPaysPage share consistent payment workflow patterns (same column layouts, status badges, action buttons)
  4. Mutations on one page correctly refresh data on another (e.g., confirming payment on BoosterPaysPage refreshes TransactionsPage data when navigated to)
  5. No `window.confirm()` or `alert()` calls remain anywhere in the admin dashboard, and all pages show skeleton loading states instead of "Loading..." text
**Plans**: 5 plans

Plans:
- [x] 13-01-PLAN.md -- TransactionsTab and AuditLogTab DataTable + SlidePanel refactoring (read-only pattern validation)
- [x] 13-02-PLAN.md -- UsersTab and ApplicationsTab DataTable + ConfirmAction + SlidePanel refactoring (CRUD pattern)
- [x] 13-03-PLAN.md -- BoosterPaysTab and AdvertiserPaysTab unified payment workflow (DataTable + DateRangePicker + useToast)
- [x] 13-04-PLAN.md -- OrdersTab split-view with SlidePanel detail, OrderDetail full page, cross-page invalidation
- [x] 13-05-PLAN.md -- Remaining pages (Webhooks, Reviews, Stats, BulkImport, Operations, Services, Analytics) + final audit + human checkpoint

### Phase 14: Analytics & Polish
**Goal**: Analytics page shows interactive charts with the platform theme, stat cards show trend context, and sidebar badges surface actionable counts at a glance
**Depends on**: Phase 13
**Requirements**: NAV-06, CMD-03, ANLT-01, ANLT-02, ANLT-03, ANLT-04
**Success Criteria** (what must be TRUE):
  1. Revenue analytics page shows an interactive line/area chart for daily/weekly/monthly revenue trends with tooltips, axis labels, and responsive sizing -- replacing the CSS div bar charts
  2. Service popularity displays as an interactive horizontal bar chart ranked by revenue, and peak hours display as a heatmap (day x hour grid)
  3. All charts use the wow-gold/midnight theme (gold accents on dark backgrounds) with consistent tooltip styling
  4. Stat cards (Total Orders, Today, Pending, Revenue) show trend indicators comparing current period vs previous period (e.g., "+12% vs last week")
  5. Sidebar navigation items show notification badge counts for actionable items (pending applications, unpaid boosters) that update via polling
**Plans**: 3 plans

Plans:
- [x] 14-01-PLAN.md -- recharts installation, chart theme constants, and AnalyticsTab charts (revenue AreaChart, service popularity horizontal BarChart, peak hours CSS grid heatmap)
- [x] 14-02-PLAN.md -- Stat card trend indicators with period comparison logic and week/month selector
- [x] 14-03-PLAN.md -- Sidebar notification badges with useActionableCounts hook and human verification checkpoint

## Progress

**Execution Order:**
Phases execute in numeric order: 11 -> 12 -> 13 -> 14

| Phase | Milestone | Plans Complete | Status | Completed |
|-------|-----------|----------------|--------|-----------|
| 1. Infrastructure Hardening | v1.0 | 3/3 | Complete | 2026-02-03 |
| 2. Error Handling & Resilience | v1.0 | 5/5 | Complete | 2026-02-04 |
| 3. Backend Dependencies (Safe) | v1.0 | 2/2 | Complete | 2026-02-04 |
| 4. Backend Dependencies (Breaking) | v1.0 | 3/3 | Complete | 2026-02-04 |
| 5. Frontend Dependencies (Safe) | v1.0 | 1/1 | Complete | 2026-02-04 |
| 6. React 19 Migration | v1.0 | 2/2 | Complete | 2026-02-04 |
| 7. Code Quality & Testing | v1.0 | 5/5 | Complete | 2026-02-05 |
| 8. Multi-Booster Data Model | v1.0 | 4/4 | Complete | 2026-02-05 |
| 9. Multi-Booster Recruitment & Discord | v1.0 | 5/5 | Complete | 2026-02-05 |
| 10. Multi-Booster Payouts & Completion | v1.0 | 4/4 | Complete | 2026-02-05 |
| 11. Layout Foundation & Routing | v2.0 | 4/4 | Complete | 2026-02-06 |
| 12. Shared Components | v2.0 | 4/4 | Complete | 2026-02-06 |
| 13. Page Refactoring | v2.0 | 5/5 | Complete | 2026-02-06 |
| 14. Analytics & Polish | v2.0 | 3/3 | Complete | 2026-02-06 |

---
*Roadmap created: 2026-02-03*
*v1.0 milestone completed: 2026-02-05*
*v2.0 milestone added: 2026-02-05*
