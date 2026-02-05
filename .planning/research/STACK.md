# Technology Stack: Admin Dashboard Redesign

**Project:** WoW POS (infinityboost.me) -- Admin Dashboard v2
**Researched:** 2026-02-05
**Scope:** Stack additions for sidebar layout, data tables, charts, notifications, CSV export
**Overall Confidence:** HIGH

---

## Existing Stack (DO NOT CHANGE)

These are already validated and deployed. No changes needed.

| Technology | Version | Role |
|------------|---------|------|
| React | 19.2.4 | UI framework |
| react-router | 7.13.0 | Routing |
| @tanstack/react-query | 5.90.20 | Data fetching, caching, polling |
| Tailwind CSS | 3.4.0 | Styling |
| TypeScript | 5.9.3 | Type safety |
| Vite | 5.0.8 | Build tool |
| Axios | 1.13.4 | HTTP client |

---

## New Dependencies to Add

### 1. Recharts (Charting Library)

| Property | Value |
|----------|-------|
| Package | `recharts` |
| Version | `^3.7.0` |
| Purpose | Replace CSS-only bar charts with proper interactive charts |
| Bundle Size | ~180 KB minified, ~60 KB gzipped |
| Peer Deps | `react ^19.0.0`, `react-dom ^19.0.0`, `react-is ^19.0.0` |
| Confidence | HIGH |

**Why recharts:**
- Declarative, composable React components (BarChart, LineChart, PieChart, AreaChart)
- Native SVG rendering -- no canvas, works with SSR if ever needed
- Strong TypeScript support in v3.x
- Large ecosystem (17k+ GitHub stars, widely used in admin dashboards)
- Composable architecture aligns with existing component patterns

**Why NOT alternatives:**
- **Chart.js / react-chartjs-2**: Canvas-based, imperative API, worse React integration
- **Visx (Airbnb)**: Too low-level; requires manual layout, axes, scales -- overkill for dashboard charts
- **ECharts**: Heavier bundle (~300 KB gzip), imperative config objects, not React-native
- **Victory**: Smaller community, less maintained, CSS-in-JS approach conflicts with Tailwind

**React 19 Compatibility:**
- Recharts 3.x peer dependencies explicitly include `react ^19.0.0` -- verified via [GitHub package.json](https://github.com/recharts/recharts/blob/main/package.json)
- The `react-is` package must be installed as a peer dependency (version 19.x to match React)
- A [GitHub issue (#6857)](https://github.com/recharts/recharts/issues/6857) reported rendering failures with React 19.2.3, but investigation confirmed the issue was specific to Preact-compat environments (Astro), NOT standard React. The recharts team's integration tests pass on React 19.
- The React 19 support issue (#4558) is closed as resolved.

**Installation:**
```bash
cd frontend
npm install recharts react-is@^19.0.0
```

**Note:** `react-is` is a peer dependency of recharts 3.x. It must be installed explicitly and must match the React version (19.x). It is a lightweight package (~2 KB).

**Integration with existing code:**
The current AnalyticsTab uses CSS-only bar charts (div heights with percentages). These will be replaced with recharts components that accept the same data shapes from TanStack Query. Example of current pattern to replace:

```tsx
// CURRENT: CSS bar chart in AnalyticsTab.tsx (lines 86-106)
<div className="flex items-end h-40 gap-1 overflow-x-auto">
  {revenueData.data.daily.slice(-30).map((day) => {
    const height = (day.revenue / maxRevenue) * 100
    return <div style={{ height: `${height}%` }} />
  })}
</div>

// TARGET: Recharts replacement
<ResponsiveContainer width="100%" height={160}>
  <BarChart data={revenueData.data.daily.slice(-30)}>
    <XAxis dataKey="date" />
    <Tooltip />
    <Bar dataKey="revenue" fill="#FFD100" />
  </BarChart>
</ResponsiveContainer>
```

**Tree shaking:** Recharts supports named imports. Import only the chart types used (BarChart, LineChart, PieChart, AreaChart, XAxis, YAxis, Tooltip, ResponsiveContainer, Legend). Vite's tree shaking eliminates unused chart types from the bundle.

---

### 2. react-is (Peer Dependency for Recharts)

| Property | Value |
|----------|-------|
| Package | `react-is` |
| Version | `^19.0.0` |
| Purpose | Required peer dependency for recharts 3.x |
| Bundle Size | ~2 KB gzipped |
| Confidence | HIGH |

This is not a choice -- it is a mandatory peer dependency of recharts. It provides React element type checking utilities. Version must match the installed React version.

---

## Libraries Evaluated and REJECTED

### TanStack Table (@tanstack/react-table) -- REJECTED

| Property | Value |
|----------|-------|
| Package | `@tanstack/react-table` |
| Version | 8.21.3 |
| Bundle Size | ~15 KB gzipped |
| Last Updated | 10 months ago (April 2025) |

**Recommendation: Build a custom DataTable component instead.**

**Why NOT TanStack Table for this project:**

1. **Existing patterns are sufficient.** The codebase already has 6+ admin tabs with working HTML tables (OrdersTab, TransactionsTab, UsersTab, BoosterPaysTab, AdvertiserPaysTab, AuditLogTab). Each uses the same pattern: `<table>` with Tailwind classes, TanStack Query for data, useState for filters. The patterns are well-established and working.

2. **Low complexity threshold.** The admin dashboard has ~100-500 rows per table at most (this is a WoW boosting service, not a Fortune 500 analytics platform). TanStack Table's power features (virtualization, 10K+ row handling, column resizing) are unnecessary.

3. **Headless means more work, not less.** TanStack Table provides no UI -- you still write all the JSX, styling, and Tailwind classes yourself. The "headless" approach means you get a state management abstraction but still build the same markup. For simple sort/filter/paginate on <500 rows, the abstraction adds complexity without proportional benefit.

4. **Custom component is simpler.** A shared `<DataTable>` component with props for columns, data, sort state, filter, and pagination is straightforward to build (~150-200 lines) and perfectly matches the existing codebase patterns. It consolidates the duplicated table markup from 6+ tabs into one reusable component.

5. **Dependency hygiene.** The project constraint is to minimize new dependencies. A custom component adds 0 KB to the bundle. TanStack Table adds ~15 KB and a new API surface to learn/maintain.

6. **React Compiler concern.** TanStack Table v8 may have issues with the upcoming React Compiler (noted in their own docs). Building custom avoids this risk entirely.

**What the custom DataTable needs:**
- Column definition via props (header, accessor, render function, sortable flag)
- Client-side sorting (click column header to toggle asc/desc/none)
- Client-side text filtering (single search input filters across all columns)
- Pagination (configurable page size, page navigation)
- CSV export button (triggers download of current filtered/sorted data)
- Loading/empty states
- Responsive: horizontal scroll on mobile (matches current pattern)
- Consistent Tailwind styling matching existing wow-card/midnight theme

**When TanStack Table WOULD be justified:**
- If tables grow to 5000+ rows requiring virtualization
- If column reordering/resizing becomes a requirement
- If server-side pagination/sorting is needed (currently all client-side)

---

### shadcn/ui Components -- SELECTIVELY USE

| Property | Value |
|----------|-------|
| Package | `shadcn` (CLI tool) |
| Version | 3.6.3 (already in root package.json as devDependency) |
| Bundle Size | 0 KB (copies component source code, not a runtime dependency) |

**Status:** The `shadcn` CLI is already installed in the root package.json but no shadcn components have been added to the frontend yet. shadcn is a code generator, not a runtime dependency -- it copies component source files into your project.

**Recommendation: Do NOT adopt shadcn for this milestone.**

**Why NOT:**
1. shadcn components are styled with its own CSS variable system and Radix UI primitives. The existing codebase uses custom Tailwind classes (wow-gold, midnight-deep, etc.) with a distinct visual identity. Mixing shadcn's design tokens with the existing theme would create inconsistency.
2. The dashboard already has well-established component patterns (cards, buttons, inputs, selects, modals). Introducing shadcn's patterns alongside existing ones creates two competing component systems.
3. shadcn components would need significant restyling to match the midnight/wow-gold theme, negating most of the time savings.

**Exception:** If a specific complex component is needed later (e.g., command palette, date range picker, combobox), copying a single shadcn component and restyling it is acceptable. But wholesale adoption is not recommended for this milestone.

---

### Toast/Notification Libraries -- REJECTED

Libraries considered: react-hot-toast, sonner, react-toastify

**Recommendation: Extend the existing NotificationToast component.**

The codebase already has:
- `NotificationToast.tsx` -- fixed position toast with auto-dismiss (5s), three types (info, success, warning), slide-in animation
- `NotificationBell.tsx` -- dropdown notification center with unread count badge, mark-as-read, delete, polling (30s refetch)

Both are well-implemented, ~80-250 lines, and styled consistently with the midnight theme. Adding a toast library would:
1. Duplicate existing functionality
2. Add 5-15 KB to the bundle
3. Introduce styling conflicts with the custom theme
4. Require restyling to match wow-gold/midnight aesthetic

**What to extend instead:**
- Add an `error` type to NotificationToast (currently only info/success/warning)
- Create a `useToast()` hook that provides `toast.success()`, `toast.error()`, `toast.info()` methods
- Wire the hook into mutation callbacks for admin actions (currently some mutations have no success/error feedback)

---

### CSV Export Libraries -- REJECTED

Libraries considered: react-csv, papaparse, export-to-csv

**Recommendation: Build a ~30-line utility function using native browser APIs.**

**Why no library is needed:**
1. CSV export is a straightforward string operation: join headers, join rows, create Blob, trigger download
2. The admin dashboard exports simple tabular data (orders, transactions, users) -- no complex nested structures
3. Browser APIs (Blob, URL.createObjectURL, anchor click) handle this natively and reliably
4. All data is already in memory (loaded via TanStack Query) -- no streaming or server-side generation needed

**Implementation (zero dependencies):**
```typescript
// utils/csv.ts (~30 lines)
export function exportToCSV(
  filename: string,
  headers: string[],
  rows: (string | number)[][]
): void {
  const escapeCSV = (val: string | number): string => {
    const str = String(val)
    if (str.includes(',') || str.includes('"') || str.includes('\n')) {
      return `"${str.replace(/"/g, '""')}"`
    }
    return str
  }

  const csvContent = [
    headers.map(escapeCSV).join(','),
    ...rows.map(row => row.map(escapeCSV).join(','))
  ].join('\n')

  // UTF-8 BOM for Excel compatibility
  const blob = new Blob(['\uFEFF' + csvContent], { type: 'text/csv;charset=utf-8;' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `${filename}_${new Date().toISOString().slice(0, 10)}.csv`
  link.click()
  URL.revokeObjectURL(url)
}
```

**Key considerations:**
- UTF-8 BOM (`\uFEFF`) ensures Excel recognizes the encoding correctly
- Proper escaping of commas, quotes, and newlines in cell values
- Date-stamped filename for download organization
- `URL.revokeObjectURL()` prevents memory leaks

---

### Sidebar Navigation Libraries -- REJECTED

Libraries considered: react-pro-sidebar, Flowbite React sidebar

**Recommendation: Build custom sidebar with Tailwind CSS.**

**Why:**
1. The sidebar is a layout component, not a complex widget. It is fundamentally a `<nav>` with links, section headers, and a collapse toggle.
2. The existing Layout.tsx already implements responsive navigation (desktop nav + mobile hamburger menu). The admin sidebar follows the same pattern but lives inside the admin route, not the global layout.
3. Tailwind provides all utilities needed: `fixed`/`sticky` positioning, `transition-all duration-300` for collapse animation, `md:block hidden` for responsive behavior, `w-64` / `w-16` for expanded/collapsed states.
4. The sidebar needs to match the wow-card/midnight-deep theme exactly. Any library would need extensive restyling.

**Implementation pattern:**
```
AdminLayout (new wrapper component)
  +-- Sidebar (fixed left, collapsible)
  |     +-- Logo/branding section
  |     +-- Navigation groups (Orders, Finance, Users, Analytics, System)
  |     +-- Collapse toggle button
  +-- Main content area (ml-64 or ml-16 based on sidebar state)
        +-- Breadcrumb bar
        +-- Active section content (current tab components)
```

**Key Tailwind patterns:**
- `transition-[width] duration-300 ease-in-out` for smooth collapse
- `overflow-hidden whitespace-nowrap` for text hiding on collapse
- `group hover:` for tooltip-on-hover in collapsed state
- `sticky top-16` to pin below the existing global header (which is `sticky top-0 z-40`)

---

## Custom Components to Build (No Dependencies)

These replace what libraries would provide, with zero bundle size cost.

| Component | Est. Lines | Purpose | Replaces |
|-----------|-----------|---------|----------|
| `AdminLayout.tsx` | ~100 | Sidebar + content area wrapper | n/a (new) |
| `AdminSidebar.tsx` | ~150 | Collapsible sidebar navigation | react-pro-sidebar |
| `DataTable.tsx` | ~200 | Shared table with sort/filter/paginate/export | @tanstack/react-table |
| `useToast.ts` | ~50 | Toast notification hook | react-hot-toast |
| `csv.ts` | ~30 | CSV export utility | react-csv |

**Total custom code: ~530 lines**
**Total avoided dependencies: ~35 KB gzipped**

---

## Final Dependency Changes

### Install (2 packages, ~62 KB gzipped total)

```bash
cd frontend
npm install recharts@^3.7.0 react-is@^19.0.0
```

### Do NOT Install

| Package | Reason |
|---------|--------|
| `@tanstack/react-table` | Custom DataTable is simpler for <500 row tables |
| `react-hot-toast` / `sonner` | Existing NotificationToast component is sufficient |
| `react-csv` / `papaparse` | Native Blob API handles CSV export in ~30 lines |
| `react-pro-sidebar` | Custom sidebar with Tailwind is more consistent |
| `@headlessui/react` | Not needed; existing patterns handle modals/dropdowns |
| `framer-motion` | CSS transitions/animations are sufficient for sidebar collapse |
| `lucide-react` / `heroicons` | Continue using inline SVGs (existing pattern); icon libraries add 20-50 KB |

### package.json After Changes

```json
{
  "dependencies": {
    "@tanstack/react-query": "^5.90.20",
    "axios": "^1.13.4",
    "react": "^19.2.4",
    "react-dom": "^19.2.4",
    "react-is": "^19.0.0",
    "react-router": "^7.13.0",
    "recharts": "^3.7.0"
  },
  "devDependencies": {
    "@playwright/test": "^1.58.1",
    "@types/react": "^19.2.11",
    "@types/react-dom": "^19.2.3",
    "@vitejs/plugin-react": "^5.1.3",
    "autoprefixer": "^10.4.24",
    "postcss": "^8.5.6",
    "tailwindcss": "^3.4.0",
    "typescript": "^5.9.3",
    "vite": "^5.0.8"
  }
}
```

---

## Recharts Integration Strategy

### Theming

Recharts accepts color props on individual chart elements. Map to existing Tailwind theme colors:

```typescript
// constants/chartTheme.ts
export const CHART_COLORS = {
  primary: '#FFD100',    // wow-gold
  secondary: '#a855f7',  // midnight-ethereal
  tertiary: '#0078FF',   // wow-alliance (blue)
  success: '#4ade80',    // green-400
  danger: '#f87171',     // red-400
  muted: '#6b7280',      // gray-500
  background: '#0f0a1a', // midnight-deep
  grid: '#1e1a3a',       // wow-accent
  text: '#9ca3af',       // gray-400
}

export const CHART_TOOLTIP_STYLE = {
  backgroundColor: '#12111f', // wow-card
  border: '1px solid rgba(107, 33, 168, 0.3)', // midnight-purple/30
  borderRadius: '8px',
  color: '#ffffff',
}
```

### Chart Types Needed

Based on current AnalyticsTab data:

| Data | Current Display | Target Chart | Recharts Component |
|------|----------------|-------------|-------------------|
| Daily Revenue | CSS div bars | Bar chart with tooltip | `<BarChart>` + `<Bar>` |
| Orders by Hour | CSS div bars | Area chart (smooth) | `<AreaChart>` + `<Area>` |
| Orders by Day | CSS div bars | Bar chart | `<BarChart>` + `<Bar>` |
| Revenue by Category | CSS progress bars | Pie/donut chart | `<PieChart>` + `<Pie>` |
| Top Services | Ranked list | Keep as list (better UX) | n/a |
| Cohort Retention | HTML table | Keep as table (better UX) | n/a |

### Responsive Behavior

Recharts `<ResponsiveContainer>` handles responsive sizing automatically:

```tsx
<ResponsiveContainer width="100%" height={200}>
  <BarChart data={data}>
    {/* chart contents */}
  </BarChart>
</ResponsiveContainer>
```

On mobile (<768px), reduce chart height and hide less important elements:

```tsx
<ResponsiveContainer width="100%" height={isMobile ? 150 : 250}>
  <BarChart data={data}>
    <XAxis dataKey="date" tick={{ fontSize: isMobile ? 10 : 12 }} />
    {!isMobile && <Legend />}
    <Tooltip />
    <Bar dataKey="revenue" fill={CHART_COLORS.primary} />
  </BarChart>
</ResponsiveContainer>
```

---

## Tailwind Configuration -- No Changes Needed

The existing `tailwind.config.js` already provides all custom colors and utilities needed for the dashboard redesign. The `wow` and `midnight` color namespaces cover:

- **Backgrounds:** `bg-wow-bg`, `bg-wow-card`, `bg-wow-accent`, `bg-midnight-deep`, `bg-midnight-void`
- **Text:** `text-wow-gold`, `text-midnight-silver`, `text-midnight-ethereal`
- **Borders:** `border-midnight-purple`, `border-midnight-void`
- **Gradients:** `bg-midnight-gradient`, `bg-midnight-radial`, `bg-void-glow`

Additional Tailwind config for the sidebar (add to `tailwind.config.js` extend section if not already supported):

```javascript
// Only if needed for sidebar collapse animation
extend: {
  transitionProperty: {
    'width': 'width',
    'spacing': 'margin, padding',
  }
}
```

The existing `index.css` already defines custom animations (`slide-in`, `fade-in`, `bounce-in`) that can be reused for sidebar transitions.

---

## Bundle Size Impact Assessment

| Item | Gzipped Size | Justification |
|------|-------------|---------------|
| recharts | ~60 KB | Replaces manual CSS charts with interactive, accessible, tooltipped charts. Major UX upgrade. |
| react-is | ~2 KB | Required peer dep for recharts. Negligible. |
| Custom components | 0 KB | Built from existing patterns and Tailwind. |
| **Total addition** | **~62 KB** | Acceptable for an admin-only dashboard (not customer-facing critical path). |

**Mitigation:** The admin dashboard is a separate route (`/admin`). With code splitting (React.lazy + Suspense, already used in the codebase), recharts is only loaded when an admin navigates to the analytics section. No impact on customer-facing page load.

---

## Sources

### Verified (HIGH confidence)
- [Recharts GitHub Releases](https://github.com/recharts/recharts/releases) -- v3.7.0 confirmed as latest stable
- [Recharts package.json (main branch)](https://github.com/recharts/recharts/blob/main/package.json) -- React 19 in peerDependencies confirmed
- [Recharts React 19 Issue #4558](https://github.com/recharts/recharts/issues/4558) -- closed as completed
- [Recharts React 19.2.3 Issue #6857](https://github.com/recharts/recharts/issues/6857) -- confirmed Preact-only, standard React works
- [TanStack Table GitHub](https://github.com/TanStack/table) -- v8.21.3, headless approach
- [react-is npm](https://www.npmjs.com/package/react-is) -- v19.2.3 available
- Existing codebase analysis (AdminDashboard.tsx, AnalyticsTab.tsx, OrdersTab.tsx, NotificationToast.tsx, NotificationBell.tsx, Layout.tsx, index.css, tailwind.config.js, package.json)

### Community (MEDIUM confidence)
- [Bundlephobia recharts](https://bundlephobia.com/package/recharts) -- ~60 KB gzipped estimate
- [LogRocket React Chart Libraries 2025](https://blog.logrocket.com/best-react-chart-libraries-2025/) -- recharts vs alternatives comparison
- [Bundlephobia @tanstack/react-table](https://bundlephobia.com/package/@tanstack/react-table) -- ~15 KB gzipped
- [React Data Grid Bundle Size Comparison 2025](https://www.simple-table.com/blog/react-data-grid-bundle-size-comparison)
- [DEV.to: CSV Export Without Libraries](https://dev.to/graciesharma/implementing-csv-data-export-in-react-without-external-libraries-3030)
