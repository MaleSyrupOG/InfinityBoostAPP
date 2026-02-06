---
phase: 14-analytics-polish
plan: 01
status: complete
started: 2026-02-06T10:56:52Z
completed: 2026-02-06T11:01:51Z
duration: ~5 min
subsystem: frontend-analytics
tags: [recharts, charts, heatmap, analytics, visualization]
dependency-graph:
  requires: [phase-13]
  provides: [interactive-charts, chart-theme, revenue-chart, service-chart, peak-heatmap]
  affects: [14-02, 14-03]
tech-stack:
  added: [recharts@3.7.0]
  patterns: [custom-tooltip-render-functions, css-grid-heatmap, svg-gradient-fills]
key-files:
  created:
    - frontend/src/components/admin/charts/chartTheme.ts
    - frontend/src/components/admin/charts/RevenueChart.tsx
    - frontend/src/components/admin/charts/ServicePopularityChart.tsx
    - frontend/src/components/admin/charts/PeakHoursHeatmap.tsx
  modified:
    - frontend/src/pages/admin/tabs/AnalyticsTab.tsx
    - frontend/package.json
    - frontend/package-lock.json
decisions:
  - id: D35
    decision: "Use render functions instead of JSX element for recharts v3 custom tooltip content prop"
    rationale: "Recharts v3 changed TooltipProps to omit 'active', 'payload' etc. via Omit<>. Passing a JSX element causes type errors since required props aren't provided at the call site. Using ContentType function form (content={renderFn}) lets recharts pass TooltipContentProps correctly."
    plan: 14-01
  - id: D36
    decision: "PeakHoursHeatmap uses CSS grid instead of recharts"
    rationale: "Recharts has no native heatmap component. CSS grid is simpler and more performant for a fixed 7x24 grid layout."
    plan: 14-01
metrics:
  tasks: 3/3
  commits: 3
  files-created: 4
  files-modified: 3
---

# Phase 14 Plan 01: Analytics Charts (recharts) Summary

**One-liner:** Interactive recharts area/bar charts + CSS grid heatmap replacing CSS div bars on AnalyticsTab, all using wow-gold/midnight theme constants.

## What Was Done

### Task 1: Install recharts and create chart theme constants
- Installed recharts@3.7.0 as charting library
- Created `chartTheme.ts` with shared constants: `CHART_COLORS`, `CHART_MARGINS`, `TOOLTIP_STYLE`, `ANIMATION_DURATION`
- All color values sourced directly from tailwind.config.js (wow.gold=#FFD100, midnight.deep=#0f0a1a, wow.card=#12111f, wow.accent=#1e1a3a)
- Commit: `7481190`

### Task 2: Create RevenueChart and ServicePopularityChart
- `RevenueChart`: ResponsiveContainer + AreaChart with gold SVG gradient fill (`revenue-gold-fill` unique ID), monotone interpolation, custom tooltip showing date/revenue/comparison percentage
- `ServicePopularityChart`: ResponsiveContainer + horizontal BarChart (layout="vertical"), sorts services by revenue descending, slices to top 10 with "Showing top 10 of N" label when truncated
- Both use render function pattern for custom tooltip content (recharts v3 compatible)
- Commit: `daec5aa`

### Task 3: Create PeakHoursHeatmap and rewrite AnalyticsTab
- `PeakHoursHeatmap`: Pure CSS grid (7 days x 24 hours), gold intensity scale from dark amber to bright gold, native `title` tooltip, overflow-x-auto for mobile, legend bar
- `AnalyticsTab` rewritten:
  - Revenue section: stat cards kept, CSS div bar chart replaced with `<RevenueChart>`
  - Service section: numbered list replaced with `<ServicePopularityChart>`, category breakdown kept
  - Peak hours section: summary cards kept, two CSS div bar charts replaced with single `<PeakHoursHeatmap>`
  - Customer Retention section: completely unchanged
  - All skeleton loaders and query hooks preserved
- Commit: `4f02ea4`

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Recharts v3 TooltipProps type incompatibility**
- **Found during:** Task 2
- **Issue:** Recharts v3 `TooltipProps<TValue, TName>` uses `Omit<DefaultTooltipContentProps, 'active' | 'payload' | ...>`, making `active` and `payload` unavailable on the type. Additionally, `TooltipContentProps` with specific generic parameters (e.g., `<number, string>`) is not assignable to the broader `ContentType<ValueType, NameType>` that the `Tooltip` component expects, due to contravariance in function parameter types.
- **Fix:** Changed custom tooltip functions from React components accepting `TooltipContentProps<number, string>` to plain render functions with inline typed props `{ active?: boolean; payload?: ReadonlyArray<{ payload: unknown }> }`. Passed as `content={renderFn}` instead of `content={<Component />}`.
- **Files modified:** `RevenueChart.tsx`, `ServicePopularityChart.tsx`
- **Commits:** included in `daec5aa`

## Decisions Made

| ID | Decision | Rationale |
|----|----------|-----------|
| D35 | Use render functions for recharts v3 tooltip content | TooltipProps v3 omits active/payload; render function pattern avoids type conflicts |
| D36 | CSS grid for heatmap, not recharts | No native recharts heatmap; CSS grid is simpler for fixed 7x24 layout |

## Task Commits

| Task | Name | Commit | Key Files |
|------|------|--------|-----------|
| 1 | Install recharts + chart theme | `7481190` | package.json, chartTheme.ts |
| 2 | RevenueChart + ServicePopularityChart | `daec5aa` | RevenueChart.tsx, ServicePopularityChart.tsx |
| 3 | PeakHoursHeatmap + AnalyticsTab rewrite | `4f02ea4` | PeakHoursHeatmap.tsx, AnalyticsTab.tsx |

## Verification Results

- `npm run build` -- production build succeeds, no errors or warnings
- `npx tsc --noEmit` -- no TypeScript errors
- `npm ls recharts` -- recharts@3.7.0 installed
- AnalyticsTab imports all three chart components
- No CSS div bar chart code remains in revenue or peak hours sections
- chartTheme.ts uses exact color values from tailwind.config.js
- SVG gradient ID `revenue-gold-fill` is unique (only chart using SVG gradients)

## Next Phase Readiness

Plan 14-01 complete. Ready for plan 14-02 (if applicable) or 14-03.

No blockers introduced. The recharts library is tree-shakeable and lazy-loaded via AnalyticsTab chunk (~381KB, ~111KB gzipped including recharts).

## Self-Check: PASSED
