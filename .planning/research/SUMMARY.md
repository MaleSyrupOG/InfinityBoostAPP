# Project Research Summary

**Project:** Milestone v2.0 - Admin Dashboard Redesign
**Domain:** React SPA admin dashboard restructure (flat tabs to sidebar navigation with shared components)
**Researched:** 2026-02-05
**Confidence:** HIGH

## Executive Summary

The current admin dashboard is a single-route shell managing 14 flat tabs through client-side state, with no URL routing, duplicated table markup across 9 tabs, CSS-only bar charts, and window.confirm() dialogs. Research confirms that modern admin dashboards use sidebar navigation with URL-routed pages, shared data table components, proper charting libraries, and styled confirmation dialogs. The recommended approach leverages react-router v7's nested routes (already in use), adds only recharts (60KB gzipped) as a new dependency, and builds custom shared components (DataTable, SlidePanel, ConfirmAction) totaling ~530 lines instead of adding third-party libraries.

The core technical risk is query cache staleness during the migration from tabs to routes. The current codebase has 37 unique query keys with 51 cross-tab invalidation dependencies. When tabs become unmounted route pages, cross-page invalidation patterns must be preserved through careful refetchOnMount configuration and strategic query placement. The recommended mitigation is incremental migration: keep the old AdminDashboard.tsx functional at /admin2 during development, migrate read-only tabs first (lowest risk), then migrate tabs with cross-page dependencies while explicitly testing data freshness.

The second major risk is scope creep through over-abstraction. The DataTable component must serve only genuinely tabular pages (Orders, Users, Transactions, Audit Log, Booster Pays, Advertiser Pays — 8 of 14 pages). ServicesTab uses a card grid, AnalyticsTab uses charts, StatsTab uses stat cards. Forcing all 14 pages into a single DataTable abstraction creates a god component. Build narrow, purpose-fit components and accept that 6 pages will continue using custom layouts.

## Key Findings

### Recommended Stack

The existing stack (React 19.2.4, react-router 7.13.0, TanStack Query 5.90.20, Tailwind CSS 3.4.0) requires no changes. Add only recharts 3.7.0 for interactive charts (replaces CSS div-based charts) and react-is 19.0.0 as its peer dependency. Total addition: ~62KB gzipped.

**Core technologies:**
- **recharts 3.7.0** — Replace CSS-only bar charts in AnalyticsTab with interactive BarChart, LineChart, AreaChart, PieChart components with tooltips and axis labels. React-native declarative API, strong TypeScript support, verified React 19 compatibility. Alternatives (Chart.js, Visx, ECharts, Victory) were evaluated and rejected for being canvas-based, too low-level, heavier bundle, or worse React integration.

**Custom components (zero dependencies):**
- **DataTable** (~200 lines) — Reusable sortable, paginated table component. Replaces duplicated table markup across 9 tabs. Avoids @tanstack/react-table (headless abstraction unnecessary for <500 row datasets).
- **SlidePanel** (~60 lines) — Right-sliding detail panel for entity views (order detail, user profile). Replaces some modals, preserves others (confirmation dialogs remain as modals).
- **ConfirmAction** (~40 lines) — Styled confirmation dialog. Replaces 4 instances of window.confirm() across UsersTab, ServicesTab, OperationsTab.
- **AdminLayout/AdminSidebar/AdminTopbar** (~250 lines total) — Layout shell with collapsible sidebar navigation, page title bar, and Outlet for routed pages.

**Rejected dependencies:**
- @tanstack/react-table — Custom DataTable simpler for <500 row tables
- react-hot-toast / sonner — Existing NotificationToast component sufficient (extend with useToast hook)
- react-csv / papaparse — Native Blob API handles CSV export in ~30 lines
- react-pro-sidebar — Custom sidebar with Tailwind matches existing theme
- shadcn/ui components — Would require extensive restyling to match midnight/wow-gold theme

### Expected Features

Research identified 8 table-stakes features (must-have for any modern admin dashboard) and 8 differentiators (competitive advantages for power-user workflows). The MVP focuses on the 8 table stakes plus 4 high-ROI differentiators.

**Must have (table stakes):**
- **TS-1: Confirmation Dialog** — Replace window.confirm() with styled ConfirmAction component (4 existing uses + unprotected destructive actions like Order Cancel)
- **TS-2: Toast Notifications** — Mutations succeed silently. Extend existing NotificationToast with useToast() hook for success/error feedback
- **TS-3: Data Table Sorting** — Zero current tables support column sorting. Client-side sort on <500 row datasets.
- **TS-4: Pagination** — Only AuditLogTab has pagination. OrdersTab/TransactionsTab hardcode page_size=100.
- **TS-5: URL-Persisted Tab State** — /admin/orders, /admin/users for bookmarking, browser back/forward, deep linking
- **TS-6: Per-Table Search** — Only UsersTab has text search. Admin cannot search OrdersTab by order number or character name.
- **TS-7: Action Items Summary** — Dashboard shows counts but not actionable items. Admin must click through tabs to discover pending work.
- **TS-8: Tab Badge Counts** — Pending application count, unpaid booster count visible on sidebar nav items

**Should have (competitive):**
- **D-1: Command Palette (Cmd+K)** — Global search across orders, users, transactions, and tab navigation. 5-10 clicks saved per lookup. (HIGH complexity)
- **D-2: Sidebar Navigation** — Group 14 tabs into logical categories (Operations, Finance, People, Intelligence, System). Standard pattern for 10+ nav items.
- **D-3: Recharts Integration** — Replace CSS div bar charts with interactive charts (tooltips, axis labels, responsive).
- **D-6: Date Range Picker** — TransactionsTab has no date filtering. AnalyticsTab uses preset dropdowns (7d, 30d, 90d).
- **D-7: CSV Export** — Export filtered table data for external analysis.
- **D-8: Trend Indicators** — Stat cards show absolute numbers only. Add "+12% vs last week" context.

**Defer (v2+ or never):**
- **D-4: Inline Editing** — Medium complexity, moderate value. Evaluate after Phase 2 reveals most-edited fields.
- **D-5: Keyboard Shortcuts** — Build after command palette exists (Cmd+K is the foundation)
- Role-based dashboard customization (single admin, no RBAC needed)
- Drag-and-drop widget layout (fixed layout better than mediocre customizable)
- Real-time WebSocket streaming (polling sufficient for <100 concurrent orders)
- Notification center (Discord handles notifications)
- Multi-tab synchronization (refetchOnWindowFocus handles stale-tab refresh)
- AI-powered insights (admin domain knowledge exceeds AI value at this scale)

### Architecture Approach

Migrate from a single-route tab shell to react-router v7 nested routes under an AdminLayout component. Each of 14 tabs becomes a lazy-loaded routed page. The AdminLayout provides sidebar navigation, top bar, and Outlet content area. Shared UI components (DataTable, SlidePanel, ConfirmAction) replace duplicated patterns. Auth guard consolidates from 40+ per-query checks to a single layout-level redirect.

**Major components:**

1. **AdminLayout** — Admin-specific layout with sidebar, topbar, and Outlet. Owns auth guard (redirect non-admin), sidebar collapse state (localStorage-persisted), and admin-stats query (lifts stats cards from old shell to persistent layout). Suspense boundary around Outlet for lazy-loaded pages.

2. **AdminSidebar** — Navigation with 5 groups (Core, Payments, Operations, System, Intelligence) covering 14 pages. Uses NavLink for active state (react-router v7 isActive prop). Collapsible on desktop (240px → 64px icon-only), slide-over on mobile (<md breakpoint). Active route derived from URL, not React state.

3. **DataTable** — Presentation component for tabular data. Receives columns, data, isLoading, pagination, onRowClick. Pages own their filtering/sorting/fetching logic. DataTable renders rows only. Does NOT handle client-side sort/filter (pages do that). Applies to 8 of 14 pages (Orders, Users, Transactions, Booster Pays, Advertiser Pays, Applications, Audit Log, Webhooks). Does NOT apply to ServicesTab (card grid), AnalyticsTab (charts), StatsTab (stat cards), OperationsTab (mixed sections).

4. **SlidePanel** — Right-sliding detail panel for comprehensive entity views (order detail with timeline, webhook delivery log). Props: open, onClose, title, subtitle, width (sm/md/lg/xl), children, footer. Overlays with z-40 (modals at z-50, sidebar at z-30). Closes on Escape, backdrop click. Use for multi-section views. Keep modals for single-action forms (Confirm Payment, Assign Booster, Ban User).

5. **CommandCenter** — Admin landing page at /admin index route. Absorbs the stats query and 4 stat cards from current AdminDashboard.tsx. Adds quick action cards linking to pending work (Pending Orders, Open Applications, Unpaid Boosters). The separate StatsPage (/admin/stats) becomes a detailed stats breakdown.

**Key architectural decisions:**

- **Declarative Route approach** — Continue using `<Routes>` + `<Route>` (existing pattern in App.tsx). Do NOT migrate to createBrowserRouter in this milestone.
- **AdminLayout inside existing Layout** — The site-wide Layout.tsx (header + footer + Outlet) remains unchanged. AdminLayout is a child layout within the main content area. Site header/footer stay visible on admin pages.
- **Auth guard at layout level** — AdminLayout checks isAuthenticated && user?.role === 'admin' once. Child pages remove redundant enabled guards from queries.
- **Query cache shared globally** — TanStack Query's QueryClient is global (provided in main.tsx). Query keys like ['admin-orders'] work identically before and after migration. Cross-page invalidation still works because both pages share the same QueryClient.
- **Lazy loading per page** — Each admin page is lazy-loaded (React.lazy + Suspense). Currently all 14 tabs are eagerly imported by AdminDashboard.tsx, defeating code splitting.

### Critical Pitfalls

Research identified 14 pitfalls (5 critical, 5 moderate, 4 minor). The top 5 critical pitfalls:

1. **Big-Bang Route Migration Breaks Live Dashboard** — Migrating all 14 tabs to routes in one deploy creates downtime. Admin cannot manage orders/payments/boosters. Prevention: Migrate incrementally. Mount new layout at /admin2 during development. Keep /admin functional. Migrate one tab at a time, verify mutations/queries still work, then proceed. Swap routes only when all 14 pages work correctly.

2. **Query Cache Staleness Across Pages** — The codebase has 37 query keys and 51 invalidateQueries calls. At least 5 cross-page dependencies exist (BoosterPaysTab invalidates admin-transactions owned by TransactionsTab). When pages unmount, invalidation marks cache stale but no observer triggers refetch until returning to page. Prevention: Audit full invalidation graph before migration. Set staleTime: 0 or refetchOnMount: 'always' on queries targeted by cross-page invalidation. Lift stats query to AdminLayout to keep observer alive across all navigations. Test cross-page freshness after each migration.

3. **Stats Overview Cards Disappear** — The current AdminDashboard.tsx renders 4 stat cards (Total Orders, Today, Pending, Server Revenue) at the top. These live in the shell that is replaced by AdminLayout. If forgotten, KPIs vanish. Prevention: AdminLayout must own the admin-stats query and render the 4 cards above the Outlet. Test that navigating between pages does not cause stats cards to unmount/remount or re-fetch.

4. **Losing Modal State During Navigation** — Admin opens modal (Confirm Payment, Assign Booster, Edit Service), then accidentally clicks sidebar link. Modal closes, form data lost, mutation never submitted. 12 modals exist across tabs. Prevention: Implement useBlocker (react-router v7) to warn before navigation when modal is open. Or migrate modals to SlidePanel with URL search params (?action=edit-service&id=xyz) for URL-persistent state. Test: open modal with form data, click sidebar link — should warn before losing data.

5. **URL Routing Exposes Admin Paths to Non-Admin Users** — Admin pages now have distinct URLs (/admin/orders, /admin/users). If auth guard is not in AdminLayout, non-admin users see empty admin interface (sidebar, page structure) before queries fail. Prevention: Place auth guard (role check + redirect) at top of AdminLayout before rendering sidebar or Outlet. Remove redundant enabled guards from page queries (defense-in-depth but layout is primary boundary). Test in incognito: navigate to /admin/orders, should redirect with no flash of admin UI.

## Implications for Roadmap

Based on research, suggested 4-phase structure:

### Phase 1: Layout Foundation & Routing Migration
**Rationale:** Nothing else works without the layout shell and routing in place. This is the atomic migration — all 14 tabs must become routed pages together, but the old system must stay functional during the build.

**Delivers:**
- AdminLayout, AdminSidebar, AdminTopbar components
- CommandCenter (/admin index page)
- All 14 tabs renamed to *Page.tsx and routed under /admin/*
- Auth guard consolidated to layout level
- Stats cards lifted to AdminLayout
- Parallel route at /admin2 for testing (swap to /admin when verified)

**Addresses:**
- TS-5 (URL-persisted tab state)
- D-2 (Sidebar navigation with tab grouping)
- Prevents Pitfall 1 (big-bang migration), Pitfall 3 (stats cards disappear), Pitfall 5 (auth exposure)

**Critical requirements:**
- Use react-router v7 declarative `<Route>` approach (existing pattern)
- Lazy-load all pages (React.lazy + Suspense)
- Lift admin-stats query to AdminLayout (persistent observer)
- Test every page renders correctly after migration
- Test all mutations still fire correctly

**Research flag:** Standard patterns (react-router nested routes, NavLink active state). No deeper research needed.

### Phase 2: Shared Components Foundation
**Rationale:** Build the reusable components that all subsequent page refactors depend on. These are pure UI components with no routing dependencies.

**Delivers:**
- ConfirmAction component (replaces window.confirm)
- DataTable component (reusable sortable table)
- SlidePanel component (slide-in detail panel)
- useToast() hook (extends existing NotificationToast)
- CSV export utility (~30 lines, native Blob API)
- Shared utility extraction (formatDate, formatGold, statusConfig constants)

**Addresses:**
- TS-1 (Confirmation Dialog)
- TS-2 (Toast Notification System)
- Prevents Pitfall 6 (DataTable god component) by building narrow API
- Prevents Pitfall 9 (SlidePanel z-index collision) by defining z-index scale
- Prevents Pitfall 5 (duplicated utilities) by extracting before page refactors

**Uses:**
- Existing Tailwind patterns (wow-card, midnight-deep, wow-gold)
- Existing NotificationToast component as foundation
- React.lazy for SlidePanel animation (CSS keyframe in index.css)

**Research flag:** Standard patterns (modal overlays, table markup, toast hooks). No deeper research needed.

### Phase 3: Page Refactoring (Incremental)
**Rationale:** Adopt shared components into pages one at a time, starting with simplest read-only pages to validate patterns, progressing to complex pages with mutations.

**Delivers (in order of complexity):**
1. TransactionsPage (simplest, read-only, single table) — validate DataTable
2. ReviewsPage (simple, read-only)
3. AuditLogPage (simple, read-only, pagination)
4. BulkImportPage (simple, no table)
5. StatsPage (make self-contained, remove prop drilling)
6. WebhooksPage (CRUD, DataTable + modal)
7. UsersPage (DataTable + ConfirmAction for delete)
8. AdvertiserPaysPage (2 tables → 2 DataTables)
9. ApplicationsPage (2 sections: booster + advertiser)
10. BoosterPaysPage (complex: 3 sections, 6 mutations, SlidePanel for payment)
11. OrdersPage (complex: DataTable + SlidePanel for detail + modals)
12. OperationsPage (complex: SLA + disputes + shifts sections)
13. AnalyticsPage (skip DataTable, keep custom layout, add recharts)
14. ServicesPage (most complex: 973 lines, card grid, not table-based)

**Addresses:**
- TS-3 (Data Table Sorting) — client-side sort in pages, rendered by DataTable
- TS-4 (Pagination) — extracted from AuditLogTab pattern, applied to all
- TS-6 (Per-Table Search) — text filter above DataTable
- D-7 (CSV Export) — button above DataTable triggers export utility
- Prevents Pitfall 2 (query cache staleness) by testing cross-page freshness after each migration
- Prevents Pitfall 4 (modal state loss) by adding useBlocker where needed

**Implements:**
- Cross-page invalidation testing (BoosterPaysPage → TransactionsPage freshness)
- Modal-to-SlidePanel migration for complex detail views
- Consistent page structure (hooks → derived data → render)

**Research flag:** No deeper research. This is incremental execution using components built in Phase 2.

### Phase 4: Analytics & Polish
**Rationale:** Once core pages work, enhance AnalyticsTab with recharts and add productivity features.

**Delivers:**
- recharts + react-is installation (npm install recharts@^3.7.0 react-is@^19.0.0)
- AnalyticsPage: Replace CSS div bar charts with BarChart, AreaChart, PieChart
- Chart theme constants (CHART_COLORS, CHART_TOOLTIP_STYLE matching wow-gold/midnight theme)
- Action Items widget (TS-7) in CommandCenter
- Tab badge counts (TS-8) on sidebar nav items
- Trend indicators (D-8) on stat cards (+12% vs last week)
- Date range picker (D-6) for TransactionsPage and AnalyticsPage

**Addresses:**
- D-3 (Proper Charting Library)
- TS-7 (Action Items Summary)
- TS-8 (Tab Badge Counts)
- D-6 (Date Range Picker)
- D-8 (Trend Indicators)
- Prevents Pitfall 8 (recharts bundle bloat) by lazy-loading AnalyticsPage

**Uses:**
- recharts: BarChart for daily revenue, AreaChart for orders by hour, PieChart for revenue by category
- ResponsiveContainer for responsive sizing
- Custom CHART_COLORS constants matching existing theme

**Research flag:** Recharts theme integration needs testing. Verify bundle size with vite-bundle-visualizer after installation.

### Phase Ordering Rationale

1. **Phase 1 must come first** — Layout and routing are the foundation. Nothing else works without URL-routed pages. Migrating all 14 tabs atomically is unavoidable but mitigated by parallel /admin2 route during development.

2. **Phase 2 before Phase 3** — Shared components must exist before pages adopt them. Building DataTable, SlidePanel, ConfirmAction first enables consistent page refactors. Extracting utilities (formatDate, formatGold) before page refactors prevents duplication.

3. **Phase 3 is incremental** — Start with simplest pages (TransactionsPage, ReviewsPage) to validate DataTable API. Progress to complex pages (OrdersPage, OperationsPage) after patterns proven. Migrate ServicesPage last (card grid, not table-based, 973 lines).

4. **Phase 4 is polish** — recharts, action items, badge counts, trend indicators are nice-to-have productivity boosters. None are blocking. Defer to end after core pages functional.

5. **Dependency satisfaction** — TS-7 (Action Items) and TS-8 (Tab Badges) depend on TS-5 (URL Tab State) from Phase 1. DataTable adoption (Phase 3) depends on DataTable component (Phase 2). Analytics charts (Phase 4) depend on pages being routed (Phase 1) for lazy loading.

### Research Flags

**Needs research during planning:**
- **Phase 4 (Analytics):** recharts theme integration with existing wow-gold/midnight colors. Test tooltip styling, axis label colors, responsive breakpoints. (LOW priority research — 1-2 examples sufficient)

**Standard patterns (skip research-phase):**
- **Phase 1 (Routing):** react-router v7 nested routes are well-documented, codebase already uses declarative Route approach
- **Phase 2 (Shared Components):** Table markup, modal overlays, toast hooks are standard React patterns
- **Phase 3 (Page Refactoring):** Copy existing tab logic to routed pages, mechanical import path fixes

**Critical validation during execution:**
- **Phase 1:** Test cross-page query invalidation after migration (Pitfall 2)
- **Phase 2:** Define z-index scale (sidebar z-30, SlidePanel z-40, modals z-50) before building SlidePanel (Pitfall 9)
- **Phase 3:** Test each page's mutations after refactor before proceeding to next page
- **Phase 4:** Run vite-bundle-visualizer after recharts install to verify lazy-loading (Pitfall 8)

## Confidence Assessment

| Area | Confidence | Notes |
|------|------------|-------|
| Stack | HIGH | Verified recharts 3.7.0 React 19 compatibility via GitHub package.json and closed issues. Custom components built from existing patterns (Layout.tsx Outlet, existing table markup). Zero breaking dependency changes. |
| Features | HIGH | Codebase analysis identified 14 tabs, 37 query keys, 51 invalidateQueries calls, 12 modals, 9 duplicated table patterns, 4 window.confirm() uses. UX research from NN/g, Pencil & Paper, PatternFly aligns with findings. |
| Architecture | HIGH | Existing codebase uses react-router v7 declarative routes and Layout/Outlet pattern. AdminLayout extends existing pattern one level deeper. Query cache behavior verified via TanStack Query docs (global QueryClient, cross-component invalidation works). |
| Pitfalls | HIGH | Cross-page invalidation map audited from codebase (5 cross-page dependencies documented). Migration risks derived from direct codebase analysis (AdminDashboard.tsx 173 lines, stats query on line 78-82, tab state on line 88). |

**Overall confidence:** HIGH

All four research dimensions (stack, features, architecture, pitfalls) are based on direct codebase analysis, verified official documentation (react-router v7, recharts, TanStack Query), and established UX patterns. The existing codebase already uses the target architectural pattern (nested routes + Outlet), reducing migration risk.

### Gaps to Address

**Minor gaps:**

1. **recharts theme integration details** — CHART_COLORS constants provided in STACK.md, but tooltip styling, axis label font sizes, and responsive breakpoints may need refinement during Phase 4 implementation. Mitigation: Start with recommended defaults, iterate based on visual review.

2. **Mobile sidebar UX regression risk** — Current horizontal tab bar is scrollable on mobile (swipe to find tab). Sidebar becomes hamburger menu (two taps instead of swipe). Confidence is HIGH that sidebar is correct for desktop, but MEDIUM for mobile. Mitigation: Design mobile slide-over drawer in Phase 1, test with actual admin user before finalizing.

3. **useBlocker API for modal navigation guards** — react-router v7 useBlocker API mentioned in Pitfall 4 prevention. Confidence is MEDIUM on exact API shape (docs reference useBlocker but examples limited). Mitigation: Implement simple version (warn on navigation when modal open), refine if API differs.

4. **DataTable column definition verbosity** — At 9 pages adopting DataTable, column definitions may become verbose (OrdersPage has 8+ columns with custom renderers). No technical gap, but developer ergonomics concern. Mitigation: Extract column definitions to separate files if needed (columns/orders.tsx).

**No blockers identified.** All gaps are refinement concerns, not unknowns that prevent execution.

## Sources

### Primary (HIGH confidence)

**Stack research:**
- [Recharts GitHub Releases](https://github.com/recharts/recharts/releases) — v3.7.0 verified as latest stable
- [Recharts package.json](https://github.com/recharts/recharts/blob/main/package.json) — React 19 peer dependency confirmed
- [Recharts React 19 Issue #4558](https://github.com/recharts/recharts/issues/4558) — closed as completed
- [TanStack Table GitHub](https://github.com/TanStack/table) — v8.21.3, headless approach
- [react-is npm](https://www.npmjs.com/package/react-is) — v19.2.3 available
- Direct codebase analysis: AdminDashboard.tsx, AnalyticsTab.tsx, OrdersTab.tsx, NotificationToast.tsx, Layout.tsx, tailwind.config.js, package.json

**Features research:**
- Codebase audit: AdminDashboard.tsx (172 lines, 14 tabs), OrdersTab.tsx (487 lines), UsersTab.tsx (255 lines, only tab with search), AnalyticsTab.tsx (340 lines, CSS div charts), ApplicationsTab.tsx (window.confirm line 172, 275), OperationsTab.tsx (window.confirm line 193), AuditLogTab.tsx (only tab with pagination)
- [NN/g: Data Tables User Tasks](https://www.nngroup.com/articles/data-tables/)
- [NN/g: Confirmation Dialogs](https://www.nngroup.com/articles/confirmation-dialog/)
- [Pencil & Paper: Dashboard UX Patterns](https://www.pencilandpaper.io/articles/ux-pattern-analysis-data-dashboards)
- [Pencil & Paper: Data Table UX Patterns](https://www.pencilandpaper.io/articles/ux-pattern-analysis-enterprise-data-tables)

**Architecture research:**
- [React Router v7 Routing Documentation](https://reactrouter.com/start/framework/routing)
- Codebase verification: App.tsx (declarative Route approach), Layout.tsx (Outlet pattern), AdminDashboard.tsx (current shell), all 14 tab files, package.json (react-router ^7.13.0)
- [React Router v7 Nested Routes Tutorial](https://www.robinwieruch.de/react-router-nested-routes/)

**Pitfalls research:**
- Direct codebase analysis: 37 query keys, 51 invalidateQueries calls, 12 modals, 5 cross-page invalidation dependencies mapped (BoosterPaysTab → admin-transactions/admin-transaction-stats, OrdersTab → admin-stats, BulkImportTab → admin-orders, ServicesTab → services/bundles)
- Query cache behavior verified via TanStack Query docs (global QueryClient, observer count, staleTime, refetchOnMount)
- [Pitfalls of React Query](https://nickb.dev/blog/pitfalls-of-react-query/)

### Secondary (MEDIUM confidence)

**Stack research:**
- [Bundlephobia recharts](https://bundlephobia.com/package/recharts) — ~60 KB gzipped estimate
- [LogRocket React Chart Libraries 2025](https://blog.logrocket.com/best-react-chart-libraries-2025/)
- [Bundlephobia @tanstack/react-table](https://bundlephobia.com/package/@tanstack/react-table) — ~15 KB gzipped
- [DEV.to: CSV Export Without Libraries](https://dev.to/graciesharma/implementing-csv-data-export-in-react-without-external-libraries-3030)

**Features research:**
- [Smashing Magazine: Dangerous Actions in UIs](https://www.smashingmagazine.com/2024/09/how-manage-dangerous-actions-user-interfaces/)
- [Data Table UX: 5 Rules of Thumb](https://mannhowie.com/data-table-ux)
- [PatternFly: Notification Badge Guidelines](https://www.patternfly.org/components/notification-badge/design-guidelines/)
- [LogRocket: React Toast Libraries Compared 2025](https://blog.logrocket.com/react-toast-libraries-compared-2025/)
- [Command Palette UX Patterns](https://medium.com/design-bootcamp/command-palette-ux-patterns-1-d6b6e68f30c1)

**Architecture research:**
- [Admin Dashboard Sidebar with React Router + useLocation](https://dev.to/cristiansifuentes/building-a-collapsible-admin-sidebar-with-react-router-uselocation-pro-patterns-7im)
- [Slide-out Panels, Modals, and Overlays UX Patterns](https://developer.adobe.com/commerce/admin-developer/pattern-library/containers/slideouts-modals-overlays)
- [React Slider Panel Example](https://sinaptia.dev/posts/react-slider-panel)

**Pitfalls research:**
- [Common Mistakes in React Admin Dashboards](https://dev.to/vaibhavg/common-mistakes-in-react-admin-dashboards-and-how-to-avoid-them-1i70)
- [Incremental vs Big Bang Migration](https://medium.com/@navidbarsalari/%EF%B8%8F-incremental-vs-big-bang-migration-choosing-the-right-path-for-your-product-498521839a4d)
- [Recharts Performance Guide](https://recharts.github.io/en-US/guide/performance/)

---
*Research completed: 2026-02-05*
*Ready for roadmap: YES*
