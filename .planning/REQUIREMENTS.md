# Requirements: Infinity Boost — Milestone v2.0

**Defined:** 2026-02-05
**Core Value:** Customers can place boosting orders and get matched with qualified boosters who complete the service and get paid -- reliably, with full visibility for admins.

## v2 Requirements

Requirements for admin dashboard redesign. Each maps to roadmap phases.

### Navigation & Layout

- [x] **NAV-01**: Admin dashboard uses a persistent left sidebar with grouped sections (Dashboard, Orders, Payments, People, Analytics, System)
- [x] **NAV-02**: Each admin section has its own URL route (`/admin/orders`, `/admin/payments/booster`, etc.) supporting bookmarks and browser back/forward
- [x] **NAV-03**: Auth guard at AdminLayout level redirects non-admin users before rendering any admin UI
- [x] **NAV-04**: Sidebar collapses to icon-only on desktop and becomes slide-over drawer on mobile
- [x] **NAV-05**: All 14 admin pages are lazy-loaded via React.lazy + Suspense (not eagerly imported)
- [x] **NAV-06**: Sidebar items show notification badges for actionable counts (pending applications, unpaid boosters)

### Command Center

- [x] **CMD-01**: Admin landing page (`/admin`) shows action items panel with counts and quick navigation to pending orders, unpaid boosters, open applications, SLA breaches
- [x] **CMD-02**: Stats cards (Total Orders, Today, Pending, Revenue) are persistent across all admin pages in the layout
- [x] **CMD-03**: Stat cards show trend indicators comparing current period vs previous period

### Shared Components

- [x] **COMP-01**: ConfirmAction component replaces all `window.confirm()` calls with styled inline confirmation UI
- [x] **COMP-02**: useToast hook provides success/error feedback for all mutations (replaces silent success and `alert()` calls)
- [x] **COMP-03**: DataTable component supports column sorting (click header to toggle asc/desc)
- [x] **COMP-04**: DataTable component supports pagination with configurable page size (25/50/100)
- [x] **COMP-05**: DataTable component supports per-table text search filtering
- [x] **COMP-06**: DataTable component supports CSV export of filtered data
- [x] **COMP-07**: DataTable displays loading skeleton states (not "Loading..." text)
- [x] **COMP-08**: SlidePanel component provides right-sliding detail views for complex entities (order detail, user profile)
- [x] **COMP-09**: Date range picker component for filtering transactions and analytics by time period

### Page Refactoring

- [x] **PAGE-01**: All 8 table-based admin pages (Orders, Users, Transactions, Booster Pays, Advertiser Pays, Applications, Audit Log, Operations) use the shared DataTable component
- [x] **PAGE-02**: OrdersPage has a split-view with order list (filterable, sortable) and order detail panel
- [x] **PAGE-03**: BoosterPaysPage and AdvertiserPaysPage use consistent payment workflow patterns
- [x] **PAGE-04**: Cross-page query invalidation works correctly after migration (mutations on one page refresh data on another)

### Analytics

- [x] **ANLT-01**: Revenue tab shows interactive line/area chart for daily/weekly/monthly revenue trend (replaces CSS bar charts)
- [x] **ANLT-02**: Service popularity shows interactive horizontal bar chart ranked by revenue
- [x] **ANLT-03**: Peak hours shows heatmap visualization (day x hour)
- [x] **ANLT-04**: Charts use the existing wow-gold/midnight theme with tooltips and axis labels

### Polish

- [x] **PLSH-01**: No `window.confirm()` or `alert()` calls remain in the admin dashboard
- [x] **PLSH-02**: All admin pages load with skeleton states, not "Loading..." text
- [x] **PLSH-03**: Admin dashboard is usable on tablet (1024px viewport)

## v3 Requirements

Deferred to future release. Tracked but not in current roadmap.

### Advanced Navigation

- **NAV-V3-01**: Command palette (Cmd+K / Ctrl+K) for global search across orders, users, transactions
- **NAV-V3-02**: Keyboard shortcuts for common admin actions

### Advanced Components

- **COMP-V3-01**: Inline editing for table cells (direct editing without opening modal)
- **COMP-V3-02**: Drag-and-drop column reordering in DataTable
- **COMP-V3-03**: Column visibility toggle (show/hide columns per user preference)

### Advanced Analytics

- **ANLT-V3-01**: Customer retention cohort matrix with color coding
- **ANLT-V3-02**: Conversion funnel (orders > confirmed > completed)
- **ANLT-V3-03**: Churn rate trend line

### Platform

- **PLAT-V3-01**: WebSocket real-time (evaluate after polling is in place)
- **PLAT-V3-02**: Notification center with history
- **PLAT-V3-03**: Dark/light theme toggle

## Out of Scope

| Feature | Reason |
|---------|--------|
| Admin RBAC (multiple admin levels) | Single admin user, no need for role hierarchy |
| Custom dashboard layouts (drag-and-drop widgets) | Over-engineering for one admin user |
| Mobile-native admin app | Web responsive is sufficient |
| Automated reports (scheduled email/Discord) | Manual review preferred at current scale |
| AI-powered insights | Admin domain knowledge exceeds AI value at this scale |
| Multi-tab synchronization | refetchOnWindowFocus handles stale-tab refresh |
| Vite 7 / Tailwind 4 upgrades | Current versions stable, deferred to v3 |

## Traceability

| Requirement | Phase | Status |
|-------------|-------|--------|
| NAV-01 | Phase 11 | Complete |
| NAV-02 | Phase 11 | Complete |
| NAV-03 | Phase 11 | Complete |
| NAV-04 | Phase 11 | Complete |
| NAV-05 | Phase 11 | Complete |
| NAV-06 | Phase 14 | Complete |
| CMD-01 | Phase 11 | Complete |
| CMD-02 | Phase 11 | Complete |
| CMD-03 | Phase 14 | Complete |
| COMP-01 | Phase 12 | Complete |
| COMP-02 | Phase 12 | Complete |
| COMP-03 | Phase 12 | Complete |
| COMP-04 | Phase 12 | Complete |
| COMP-05 | Phase 12 | Complete |
| COMP-06 | Phase 12 | Complete |
| COMP-07 | Phase 12 | Complete |
| COMP-08 | Phase 12 | Complete |
| COMP-09 | Phase 12 | Complete |
| PAGE-01 | Phase 13 | Complete |
| PAGE-02 | Phase 13 | Complete |
| PAGE-03 | Phase 13 | Complete |
| PAGE-04 | Phase 13 | Complete |
| PLSH-01 | Phase 13 | Complete |
| PLSH-02 | Phase 13 | Complete |
| PLSH-03 | Phase 13 | Complete |
| ANLT-01 | Phase 14 | Complete |
| ANLT-02 | Phase 14 | Complete |
| ANLT-03 | Phase 14 | Complete |
| ANLT-04 | Phase 14 | Complete |

**Coverage:**
- v2 requirements: 29 total
- Mapped to phases: 29
- Unmapped: 0

---
*Requirements defined: 2026-02-05*
*Last updated: 2026-02-06 after Phase 14 completion (all v2 requirements complete)*
