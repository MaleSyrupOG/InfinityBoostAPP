---
phase: 14-analytics-polish
plan: 02
subsystem: admin-dashboard
tags: [trend-indicators, stat-cards, analytics, period-comparison]
dependency-graph:
  requires: [14-01]
  provides: [trend-indicators, period-comparison-dropdown]
  affects: []
tech-stack:
  added: []
  patterns: [period-over-period-comparison, inverted-polarity-trends]
key-files:
  created: []
  modified:
    - frontend/src/components/admin/AdminStatsBar.tsx
decisions:
  - id: D32
    decision: "TrendIndicator uses double-period subtraction for previous period"
    rationale: "Query current N days and 2N days, subtract to get previous N days -- avoids additional API endpoints"
  - id: D33
    decision: "Today card compares to daily average over selected period"
    rationale: "No historical 'today' snapshot exists; daily average is the best proxy for typical daily volume"
  - id: D34
    decision: "Pending card uses total order trend with inverted polarity"
    rationale: "No historical pending snapshots available; total order volume trend with inverted polarity signals growing workload"
metrics:
  duration: "3 min"
  completed: "2026-02-06"
---

# Phase 14 Plan 02: Trend Indicators Summary

Real trend indicators replacing Minus placeholders on AdminStatsBar stat cards with directional arrows, percentage change, and user-selectable comparison period (week/month).

## What Was Done

### Task 1: Add TrendIndicator and period comparison to AdminStatsBar

Added `TrendIndicator` inline component and period selector dropdown to `AdminStatsBar.tsx`, replacing the static Minus icon placeholders (decision D3 from plan 11-01) with real period-over-period comparison data.

**TrendIndicator component:**
- Computes `changePercent = ((current - previous) / previous) * 100`
- If `previousValue === 0`: renders gray Minus (no comparison possible)
- If `|changePercent| < 1`: renders gray Minus (neutral, below significance threshold)
- Otherwise: renders ArrowUp/ArrowDown with green/red coloring based on polarity
- `invertPolarity` prop flips color semantics (up = red for metrics where increase is bad)

**Period selector:**
- Dropdown with "vs Last Week" and "vs Last Month" options
- Controls `periodDays` (7 or 30) used in trend API queries
- Styled to match dark admin theme

**Data sourcing (no new API endpoints):**
- Query 1: `analyticsApi.getRevenue(periodDays)` -- current period totals
- Query 2: `analyticsApi.getRevenue(periodDays * 2)` -- double period totals
- Previous period = double period totals minus current period totals
- Both queries use `staleTime: 60_000` to avoid excessive polling

**Per-card configuration:**
| Card | Current Value | Previous Value | Polarity |
|------|--------------|----------------|----------|
| Total Orders | current period orders | previous period orders | normal (up = green) |
| Today | orders_today from stats | daily average over period | normal (up = green) |
| Pending | current period orders | previous period orders | inverted (up = red) |
| Revenue | current period revenue | previous period revenue | normal (up = green) |

**StatCard updated:**
- Added optional `trend?: React.ReactNode` prop
- Renders `trend` content in place of the hardcoded Minus icon
- Falls back to gray Minus if no trend prop provided

## Task Commits

| Task | Commit | Description |
|------|--------|-------------|
| 1 | 761cb45 | feat(14-02): add trend indicators to admin stat cards |

## Decisions Made

| ID | Decision | Rationale |
|----|----------|-----------|
| D32 | Double-period subtraction for previous period | Avoids additional API endpoints; compute previous = 2N - N |
| D33 | Today card uses daily average as comparison | No historical daily snapshots; average is best proxy |
| D34 | Pending card uses total order trend with inverted polarity | No historical pending count available; order volume trend serves as proxy |

## Deviations from Plan

None -- plan executed exactly as written.

## Verification Results

1. `npm run build` -- production build succeeds
2. `npx tsc --noEmit` -- no TypeScript errors (pre-existing chart type errors were already fixed in 14-01 files)
3. AdminStatsBar.tsx Minus icon only appears in TrendIndicator neutral case and StatCard fallback -- not as hardcoded placeholder
4. Period selector dropdown exists with week/month options
5. TrendIndicator uses `invertPolarity` for Pending card
6. Revenue and Total Orders use real period comparison from analytics API

## Next Phase Readiness

No blockers for subsequent plans. The trend indicators are self-contained within AdminStatsBar and do not affect other components.

## Self-Check: PASSED
