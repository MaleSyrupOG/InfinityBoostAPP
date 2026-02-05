# Phase 11: Layout Foundation & Routing - Research

**Researched:** 2026-02-05
**Domain:** React SPA layout architecture, sidebar navigation, URL routing, auth guards
**Confidence:** HIGH

## Summary

Phase 11 replaces the current monolithic `AdminDashboard.tsx` (14-tab horizontal scroll with `useState` tab switching) with a sidebar-based layout using react-router v7 nested routes. The current admin page lives at a single `/admin` URL with all 14 tabs eagerly imported and rendered via conditional logic. The new architecture introduces an `AdminLayout` component with persistent sidebar + stats cards, nested `<Outlet />` for page content, and individual URL routes per admin section.

The existing stack (React 19, react-router v7.13.0, TanStack Query v5, Tailwind CSS 3.4) fully supports this without new core dependencies. The only new dependency needed is `lucide-react` for sidebar navigation icons. The project already uses `React.lazy` + `Suspense` in `App.tsx` for top-level page code splitting, so the pattern is established.

**Primary recommendation:** Build an `AdminLayout` component that wraps `<Outlet />`, place it at the `/admin` route with nested child routes for each page, use `NavLink` for active-state sidebar items, add `lucide-react` for icons, and implement auth guard logic before any admin UI renders.

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions
- **Sidebar design:** Full dark theme -- both sidebar and content area use dark backgrounds with gold accents
- **Active state:** Gold left border accent bar + subtle background highlight on the active item
- **Sidebar behavior:** Collapses to icon-only on desktop, slide-over drawer on mobile
- **Command center content:** Action items displayed as cards in a responsive grid (2x2 or responsive)
- **Always show all cards:** Including zero-count items -- admin sees "all clear" state
- **No greeting/welcome header:** Straight to action items, business-first
- **Stats cards:** All four stats (Total Orders, Today's Orders, Pending, Revenue) persist across every admin page
- **Stats cards include:** Number + small trend arrow indicator (slot for Phase 14 to fill with period comparison)
- **Polling interval:** 10 seconds via TanStack Query refetchInterval
- **URL structure:** Nested URLs: /admin/payments/booster, /admin/payments/advertiser, etc.
- **Loading states:** Skeleton placeholders while lazy-loaded pages are loading (matching expected page layout)
- **Page header:** Page title + breadcrumb at top of content area (e.g., "Payments > Booster Pays")
- **Auth guard:** Non-admin users redirected to / (home) -- don't reveal admin exists, no flash of admin UI

### Claude's Discretion
- Sidebar section grouping style (headers vs dividers)
- Icon treatment (icons + text vs icons only with tooltips)
- Stats cards position (top bar vs sidebar footer)
- Which action items the command center surfaces (based on available API endpoints)
- Skeleton placeholder shapes per page type

### Deferred Ideas (OUT OF SCOPE)
- None explicitly listed; all scope items are covered above
</user_constraints>

## Standard Stack

### Core (Already Installed)
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| react | ^19.2.4 | UI framework | Already in use |
| react-router | ^7.13.0 | Routing with nested routes, `NavLink`, `Outlet`, `Navigate` | Already in use, supports all needed patterns |
| @tanstack/react-query | ^5.90.20 | Server state management with `refetchInterval` polling | Already in use |
| tailwindcss | ^3.4.0 | Utility-first CSS | Already in use, dark theme colors already defined |

### New Dependency
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| lucide-react | latest | SVG icon library for sidebar navigation icons | Tree-shakeable, typed React components, 1000+ icons, pairs well with Tailwind. No existing icon library in the project. |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| lucide-react | Heroicons (@heroicons/react) | Similar quality, but lucide has broader icon set and better tree-shaking. Either works. |
| lucide-react | Inline SVG (current approach) | Current codebase uses inline SVGs for a few icons. Not scalable for 15+ sidebar items + action cards. |

**Installation:**
```bash
npm install lucide-react
```

## Architecture Patterns

### Recommended Project Structure
```
src/
├── components/
│   ├── Layout.tsx                    # Existing public site layout (header + footer)
│   └── admin/
│       ├── AdminLayout.tsx           # NEW: Admin layout with sidebar + stats + Outlet
│       ├── AdminSidebar.tsx          # NEW: Sidebar navigation component
│       ├── AdminStatsBar.tsx         # NEW: Persistent stats cards (4 cards)
│       ├── AdminBreadcrumb.tsx       # NEW: Page title + breadcrumb
│       └── AdminAuthGuard.tsx        # NEW: Auth guard wrapper (or inline in AdminLayout)
├── pages/
│   ├── admin/
│   │   ├── CommandCenter.tsx         # NEW: Landing page with action items
│   │   └── tabs/                     # EXISTING: All 14 tab components (become route pages)
│   │       ├── OrdersTab.tsx
│   │       ├── ServicesTab.tsx
│   │       ├── TransactionsTab.tsx
│   │       ├── BoosterPaysTab.tsx
│   │       ├── AdvertiserPaysTab.tsx
│   │       ├── ApplicationsTab.tsx
│   │       ├── ReviewsTab.tsx
│   │       ├── AnalyticsTab.tsx
│   │       ├── OperationsTab.tsx
│   │       ├── AuditLogTab.tsx
│   │       ├── WebhooksTab.tsx
│   │       ├── BulkImportTab.tsx
│   │       ├── UsersTab.tsx
│   │       └── StatsTab.tsx
│   └── AdminDashboard.tsx            # DEPRECATED: Will be replaced by AdminLayout + routes
└── App.tsx                           # Route definitions updated
```

### Pattern 1: Nested Route Layout with AdminLayout
**What:** AdminLayout renders sidebar + stats + `<Outlet />` for child pages. Each admin page becomes a nested route.
**When to use:** Always -- this is the core architecture.
**Source:** react-router v7 Context7 docs

```typescript
// App.tsx route structure
const AdminLayout = lazy(() => import('./components/admin/AdminLayout'))
const CommandCenter = lazy(() => import('./pages/admin/CommandCenter'))
const OrdersTab = lazy(() => import('./pages/admin/tabs/OrdersTab'))
// ... etc

function App() {
  return (
    <Suspense fallback={<PageLoader />}>
      <Routes>
        <Route path="/" element={<Layout />}>
          {/* ... existing public routes ... */}
        </Route>
        <Route path="/admin" element={<AdminLayout />}>
          <Route index element={<CommandCenter />} />
          <Route path="orders" element={<OrdersTab />} />
          <Route path="services" element={<ServicesTab />} />
          <Route path="payments/booster" element={<BoosterPaysTab />} />
          <Route path="payments/advertiser" element={<AdvertiserPaysTab />} />
          <Route path="payments/transactions" element={<TransactionsTab />} />
          <Route path="people/users" element={<UsersTab />} />
          <Route path="people/applications" element={<ApplicationsTab />} />
          <Route path="people/reviews" element={<ReviewsTab />} />
          <Route path="analytics/revenue" element={<AnalyticsTab />} />
          <Route path="analytics/operations" element={<OperationsTab />} />
          <Route path="system/services" element={<ServicesTab />} />
          <Route path="system/webhooks" element={<WebhooksTab />} />
          <Route path="system/audit" element={<AuditLogTab />} />
          <Route path="import" element={<BulkImportTab />} />
          <Route path="stats" element={<StatsTab />} />
        </Route>
      </Routes>
    </Suspense>
  )
}
```

**Important note on route structure:** The admin routes MUST be a sibling of the public Layout route, NOT nested inside it. Admin pages should NOT show the public header/footer/navbar. The admin has its own layout.

### Pattern 2: Auth Guard in AdminLayout (No Flash)
**What:** AdminLayout checks auth state before rendering ANY admin UI. If not admin, redirect immediately.
**When to use:** Every admin route inherits this from the layout.
**Source:** Existing pattern in AdminDashboard.tsx (lines 84-97), improved to prevent flash

```typescript
// AdminLayout.tsx
function AdminLayout() {
  const { user, isAuthenticated, isLoading } = useAuth()

  // While checking auth, show nothing (prevents flash of admin UI)
  if (isLoading) {
    return null // or a minimal full-page spinner
  }

  // Non-admin: redirect to home silently
  if (!isAuthenticated || user?.role !== 'admin') {
    return <Navigate to="/" replace />
  }

  return (
    <div className="flex h-screen bg-wow-bg">
      <AdminSidebar />
      <main className="flex-1 overflow-y-auto">
        <AdminStatsBar />
        <AdminBreadcrumb />
        <div className="p-6">
          <Suspense fallback={<PageSkeleton />}>
            <Outlet />
          </Suspense>
        </div>
      </main>
    </div>
  )
}
```

**Critical detail:** The existing `AuthContext` has `isLoading` state that starts as `true` and resolves to `false` after token check. The auth guard MUST wait for this to resolve before rendering anything. The current `AdminDashboard.tsx` does NOT check `isLoading` -- it only checks `isAuthenticated` and `user?.role`, which means there's a brief flash on hard refresh. The new implementation must fix this.

### Pattern 3: NavLink for Active State Sidebar Items
**What:** Use react-router's `NavLink` component for sidebar items to get automatic `isActive` state.
**Source:** react-router v7 Context7 docs

```typescript
<NavLink
  to="/admin/orders"
  className={({ isActive }) =>
    `flex items-center gap-3 px-4 py-2.5 rounded-r-lg transition-colors ${
      isActive
        ? 'bg-wow-gold/10 text-wow-gold border-l-3 border-wow-gold'
        : 'text-gray-400 hover:text-white hover:bg-wow-accent/50'
    }`
  }
>
  <Package size={20} />
  <span>Orders</span>
</NavLink>
```

### Pattern 4: Stats Cards with refetchInterval Polling
**What:** TanStack Query `refetchInterval: 10_000` for stats that persist across all admin pages.
**Source:** TanStack Query v5 Context7 docs

```typescript
// AdminStatsBar.tsx
const { data: statsData } = useQuery({
  queryKey: ['admin-stats'],
  queryFn: () => adminApi.getStats(),
  refetchInterval: 10_000,
  refetchIntervalInBackground: false, // Don't poll when tab is hidden
})
```

**Important:** The stats query is already defined in `AdminDashboard.tsx` with key `['admin-stats']`. By moving it to `AdminStatsBar` (which lives in AdminLayout), it runs once and stays cached across all child routes via TanStack Query's cache. No duplicate fetching.

### Pattern 5: Lazy Loading with Suspense per Route
**What:** Each admin page is `React.lazy()` imported and wrapped in `Suspense` with skeleton fallback.
**Source:** Existing pattern in App.tsx (already uses lazy for all pages)

```typescript
// The Suspense boundary should be INSIDE AdminLayout, wrapping Outlet
// This way, the sidebar + stats stay visible while page content loads
<Suspense fallback={<PageSkeleton />}>
  <Outlet />
</Suspense>
```

### Anti-Patterns to Avoid
- **Nesting admin routes inside public Layout:** Admin must NOT show public header/footer. The admin route tree must be a sibling, not a child of the `<Route path="/" element={<Layout />}>` tree.
- **Auth guard per page:** Auth check belongs ONLY in AdminLayout. Individual page components must NOT re-check auth.
- **Eagerly importing tab components:** All 14 existing tab files are currently eagerly imported in `AdminDashboard.tsx`. The new route-based approach uses `React.lazy()` so only the active page loads.
- **Using `useNavigate` for initial redirect:** Use `<Navigate to="/" replace />` component for auth guard redirects, not `useNavigate()` in an effect. The component approach is synchronous and prevents flash.

## Tab-to-Route Mapping

Complete mapping from current tabs to new URL routes:

| Current Tab | Route URL | Sidebar Section | Sidebar Label |
|------------|-----------|-----------------|---------------|
| *(new)* | `/admin` (index) | Dashboard | Command Center |
| orders | `/admin/orders` | Orders | All Orders |
| import | `/admin/orders/import` | Orders | Bulk Import |
| booster-pays | `/admin/payments/booster` | Payments | Booster Pays |
| advertiser-pays | `/admin/payments/advertiser` | Payments | Advertiser Pays |
| transactions | `/admin/payments/transactions` | Payments | Transactions |
| users | `/admin/people/users` | People | Users |
| applications | `/admin/people/applications` | People | Applications |
| reviews | `/admin/people/reviews` | People | Reviews |
| analytics | `/admin/analytics/revenue` | Analytics | Revenue & Trends |
| operations | `/admin/analytics/operations` | Analytics | Operations & SLA |
| services | `/admin/system/services` | System | Services |
| webhooks | `/admin/system/webhooks` | System | Webhooks |
| audit | `/admin/system/audit` | System | Audit Log |
| stats | `/admin/stats` | Dashboard | Stats Overview |

**Note:** The `StatsTab` currently receives props from `AdminDashboard`. In the new architecture, `StatsTab` must fetch its own data via `useQuery` (the `['admin-stats']` query will already be cached from `AdminStatsBar`, so no extra network request).

## Command Center Action Items

Available API endpoints that provide counts for action items:

| Action Item | Data Source | API Endpoint | How to Get Count |
|------------|------------|--------------|-----------------|
| Pending Orders | `ordersApi.list('pending')` | `GET /orders?status=pending` | Count array length |
| Unpaid Booster Earnings | `adminApi.getBoosterEarnings()` | `GET /admin/booster-earnings` | Sum `booster_totals[].total_unpaid` where > 0 |
| Open Applications | `boosterApplicationsApi.getStats()` | `GET /admin/applications/stats` | Use `pending_count` from stats |
| SLA Breaches | `operationsApi.getSLABreaches({ status: 'open' })` | `GET /operations/sla/breaches?status=open` | Count array length |

All four endpoints exist and are functional. No new backend endpoints needed.

## Claude's Discretion Recommendations

### Sidebar Section Grouping: Grouped Headers
**Recommendation:** Use small uppercase section headers (e.g., "ORDERS", "PAYMENTS") with items listed below. Not dividers.
**Rationale:** With 6 sections and 15+ items, headers provide semantic grouping that's scannable. Dividers alone don't communicate what the group is. This matches the roadmap's sidebar design exactly.

### Icon Treatment: Icons + Text (collapsed = icons only with tooltips)
**Recommendation:** Full sidebar shows icon + text label side by side. Collapsed sidebar shows icon only with tooltip on hover.
**Rationale:** Icons-only mode requires memorizing 15+ icons. New users or infrequent admins need labels. Collapsed mode is for experienced users who want more content space.

### Stats Cards Position: Top Bar Above Content Area
**Recommendation:** Place stats cards in a horizontal row above the page content, below the breadcrumb. Not in the sidebar footer.
**Rationale:**
1. Sidebar footer gets cramped when sidebar is collapsed to icon-only mode -- 4 stat cards can't display in a narrow column.
2. Horizontal layout across the top of content area gives each card room for number + trend arrow.
3. Stats are "global context" for whatever page the admin is viewing -- top placement matches mental model.
4. Current placement is already at the top of AdminDashboard, so this preserves familiarity.

### Skeleton Placeholders
**Recommendation:** Use a generic skeleton with:
- For table pages (most tabs): 1 filter bar skeleton + 8 rows of shimmer bars
- For card-grid pages (command center): 4 card skeletons in 2x2 grid
- For mixed pages (analytics, operations): 2 card skeletons + 4 row skeletons

Each skeleton should use `bg-wow-accent animate-pulse` rounded bars matching expected content width.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Navigation icons | Custom SVGs per item | `lucide-react` | 15+ icons needed; maintaining custom SVGs is fragile |
| Active route detection | Manual `useLocation().pathname.startsWith(...)` | `NavLink` `isActive` callback | react-router handles matching, including partial matches |
| Sidebar collapse/expand state | Complex state machine | `useState<boolean>` + Tailwind `w-64`/`w-16` transition | Simple boolean toggle with CSS transition, not complex |
| Mobile drawer overlay | Custom portal + backdrop | `<div>` with Tailwind `fixed inset-0 z-50` + transform translate | Standard CSS pattern, no library needed |
| Breadcrumb generation | Manual route config map | Derive from `useLocation().pathname` + static route config object | Split pathname, map segments to labels |

**Key insight:** This phase is entirely frontend layout/routing work. The existing stack handles everything. The only "new" thing is the sidebar component and URL routing -- both are standard React patterns.

## Common Pitfalls

### Pitfall 1: Flash of Admin UI for Non-Admin Users
**What goes wrong:** Admin layout briefly renders (sidebar, stats) before auth check completes, then redirects.
**Why it happens:** `AuthContext.isLoading` starts `true`, resolves async. If layout renders before isLoading is `false`, the auth check (`user?.role !== 'admin'`) passes because `user` is `null` -- and `Navigate` fires. But the layout briefly flashed.
**How to avoid:** AdminLayout MUST return `null` (or a blank div) while `isLoading` is `true`. Only render sidebar/content OR redirect AFTER isLoading resolves.
**Warning signs:** Flash of sidebar on hard refresh of `/admin/orders`.

### Pitfall 2: StatsTab Prop Dependency
**What goes wrong:** `StatsTab` currently receives `statsData` and `isLoading` as props from `AdminDashboard.tsx`. When AdminDashboard is removed, StatsTab breaks.
**Why it happens:** Props were passed from parent; now there's no parent passing props.
**How to avoid:** Refactor `StatsTab` to use its own `useQuery({ queryKey: ['admin-stats'] })`. The data will already be cached by `AdminStatsBar`, so no extra fetch.
**Warning signs:** TypeScript error on `StatsTab` missing required props.

### Pitfall 3: Vite Manual Chunks Config
**What goes wrong:** The existing `vite.config.ts` has `manualChunks` that explicitly references `./src/pages/AdminDashboard.tsx`. After the refactor, this path may no longer be the entry point for admin code.
**Why it happens:** Manual chunks config hardcodes file paths.
**How to avoid:** Update `vite.config.ts` manual chunks to reflect the new admin entry points, or remove the admin manual chunk (let Vite's default code splitting handle it via the lazy imports).
**Warning signs:** Build warnings about missing modules.

### Pitfall 4: Public Layout Nav Link to /admin
**What goes wrong:** The existing `Layout.tsx` (line 105-108) has a `<Link to="/admin">` in the public nav for admin users. After refactoring, admin routes are siblings, not children of public Layout. The link still works, but clicking "Admin" navigates away from the public Layout entirely.
**Why it happens:** Admin layout is now a separate route tree.
**How to avoid:** This is actually correct behavior -- navigating to `/admin` should show the admin layout. No fix needed, but be aware the header/footer disappear (by design).
**Warning signs:** None -- this is desired.

### Pitfall 5: Sidebar Width on Mobile
**What goes wrong:** Fixed-width sidebar pushes content off screen on mobile.
**Why it happens:** Sidebar width (e.g., 256px) doesn't account for small viewports.
**How to avoid:** On mobile (< 768px), sidebar becomes a slide-over drawer that overlays content. Use `fixed` positioning with backdrop overlay. Toggle via hamburger button in a minimal top bar.
**Warning signs:** Content area only 50px wide on 320px screen.

### Pitfall 6: Route Matching for Nested Payment Routes
**What goes wrong:** NavLink for "Payments" section header doesn't highlight correctly when on `/admin/payments/booster`.
**Why it happens:** Section headers aren't links themselves -- only child items are. Need to check if any child route is active.
**How to avoid:** Use `useLocation().pathname.startsWith('/admin/payments')` to determine if the section should be expanded/highlighted. Or keep sections always expanded (simpler).
**Warning signs:** Section appears collapsed when user navigates directly to a child URL.

## Code Examples

### AdminLayout Structure
```typescript
// Source: Verified pattern from react-router v7 Context7 + existing codebase patterns
import { Outlet, Navigate } from 'react-router'
import { Suspense } from 'react'
import { useAuth } from '../../context/AuthContext'
import AdminSidebar from './AdminSidebar'
import AdminStatsBar from './AdminStatsBar'
import AdminBreadcrumb from './AdminBreadcrumb'

export default function AdminLayout() {
  const { user, isAuthenticated, isLoading } = useAuth()

  if (isLoading) return null

  if (!isAuthenticated || user?.role !== 'admin') {
    return <Navigate to="/" replace />
  }

  return (
    <div className="flex h-screen bg-wow-bg overflow-hidden">
      <AdminSidebar />
      <div className="flex-1 flex flex-col overflow-hidden">
        <AdminStatsBar />
        <AdminBreadcrumb />
        <main className="flex-1 overflow-y-auto p-6">
          <Suspense fallback={<PageSkeleton />}>
            <Outlet />
          </Suspense>
        </main>
      </div>
    </div>
  )
}
```

### NavLink Sidebar Item
```typescript
// Source: react-router v7 NavLink API (Context7)
import { NavLink } from 'react-router'
import { Package } from 'lucide-react'

<NavLink
  to="/admin/orders"
  end
  className={({ isActive }) =>
    `flex items-center gap-3 px-4 py-2.5 text-sm transition-colors relative ${
      isActive
        ? 'bg-wow-gold/10 text-wow-gold'
        : 'text-gray-400 hover:text-white hover:bg-wow-accent/50'
    }`
  }
>
  {({ isActive }) => (
    <>
      {isActive && (
        <div className="absolute left-0 top-0 bottom-0 w-0.5 bg-wow-gold" />
      )}
      <Package size={18} />
      <span className="sidebar-label">All Orders</span>
    </>
  )}
</NavLink>
```

### Stats Polling with TanStack Query
```typescript
// Source: TanStack Query v5 refetchInterval (Context7)
const { data: statsData } = useQuery({
  queryKey: ['admin-stats'],
  queryFn: () => adminApi.getStats(),
  refetchInterval: 10_000,
  refetchIntervalInBackground: false,
  staleTime: 5_000, // Consider fresh for 5s
})
```

### Sidebar Collapse with Tailwind Transition
```typescript
// Source: Standard Tailwind pattern
const [collapsed, setCollapsed] = useState(false)

<aside className={`
  bg-wow-card border-r border-midnight-void/30
  transition-all duration-300 ease-in-out
  ${collapsed ? 'w-16' : 'w-64'}
  hidden md:flex flex-col
`}>
  {/* ... */}
</aside>
```

### Mobile Drawer Overlay
```typescript
// Source: Standard Tailwind + React pattern
const [drawerOpen, setDrawerOpen] = useState(false)

{/* Mobile backdrop */}
{drawerOpen && (
  <div
    className="fixed inset-0 bg-black/50 z-40 md:hidden"
    onClick={() => setDrawerOpen(false)}
  />
)}

{/* Mobile sidebar */}
<aside className={`
  fixed inset-y-0 left-0 z-50 w-64 bg-wow-card
  transform transition-transform duration-300 ease-in-out
  md:hidden
  ${drawerOpen ? 'translate-x-0' : '-translate-x-full'}
`}>
  {/* sidebar content */}
</aside>
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| Tab state in `useState` | URL-based routing with nested routes | react-router v6+ (2022) | Deep-linkable, bookmarkable, browser history |
| Eagerly imported tabs | `React.lazy()` + `Suspense` per route | React 16.6+ (2018), standard practice | Smaller initial bundle, faster page loads |
| `window.location.href` redirects | `<Navigate>` component | react-router v6+ (2022) | Declarative, no side effects |
| Custom active link tracking | `NavLink` `isActive` | react-router v6+ (2022) | Automatic matching, less custom code |
| Manual polling with `setInterval` | TanStack Query `refetchInterval` | TanStack Query v4+ (2022) | Manages stale data, deduplication, background handling |

**Deprecated/outdated:**
- `react-router-dom` package: In react-router v7, everything is in the `react-router` package (already correct in this project)
- `<Redirect>` component: Replaced by `<Navigate>` in v6+ (already using `Navigate`)

## Open Questions

1. **Should AnalyticsTab split into two separate route pages (Revenue vs Operations)?**
   - What we know: The roadmap proposes "Revenue & Trends" and "Operations & SLA" as separate sidebar items under Analytics. Currently they're in `AnalyticsTab.tsx` and `OperationsTab.tsx` (already separate files).
   - What's unclear: Whether the sidebar should have 2 items or just 1 that combines them.
   - Recommendation: Keep them as 2 separate route pages matching 2 sidebar items. Files already exist separately. Routes: `/admin/analytics/revenue` and `/admin/analytics/operations`.

2. **What happens to StatsTab?**
   - What we know: StatsTab shows orders-by-status breakdown and revenue total. This overlaps heavily with the stats bar + command center.
   - What's unclear: Whether StatsTab is still needed as a separate page.
   - Recommendation: Keep StatsTab as `/admin/stats` for now, but it may be deprecated after Phase 14 (analytics upgrade). Don't invest in redesigning it.

## Sources

### Primary (HIGH confidence)
- `/remix-run/react-router` Context7 -- nested routes, Outlet, NavLink, Navigate, lazy routes
- `/tanstack/query` Context7 -- refetchInterval, refetchIntervalInBackground, useQuery options
- `/websites/lucide_dev_guide_packages` Context7 -- lucide-react installation, usage, props

### Secondary (HIGH confidence - local codebase)
- `frontend/src/App.tsx` -- current route structure, lazy loading pattern
- `frontend/src/pages/AdminDashboard.tsx` -- current 14-tab architecture, auth check, stats query
- `frontend/src/components/Layout.tsx` -- public layout with header/footer/Outlet
- `frontend/src/context/AuthContext.tsx` -- auth state (user, isLoading, isAuthenticated)
- `frontend/src/services/api/admin.ts` -- admin API endpoints (getStats, getBoosterEarnings, etc.)
- `frontend/src/services/api/operations.ts` -- SLA breaches endpoint
- `frontend/src/services/api/applications.ts` -- application stats endpoint
- `frontend/tailwind.config.js` -- theme colors (wow-gold, wow-bg, wow-card, wow-accent, midnight-*)
- `frontend/vite.config.ts` -- manual chunks config that needs updating

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH - All core libraries already installed and in use. Only lucide-react is new (verified via Context7).
- Architecture: HIGH - Nested routes with Outlet is the canonical react-router v7 pattern. Verified via Context7 docs.
- Auth guard: HIGH - Existing pattern in codebase, improved with isLoading check. Navigate component verified in Context7.
- Command center data: HIGH - All 4 API endpoints verified in codebase source code.
- Pitfalls: HIGH - Identified from reading actual source code and knowing the refactoring points.

**Research date:** 2026-02-05
**Valid until:** 2026-03-07 (stable libraries, patterns won't change)
