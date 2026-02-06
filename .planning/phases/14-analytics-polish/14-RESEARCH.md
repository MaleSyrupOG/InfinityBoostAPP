# Phase 14: Analytics & Polish - Research

**Researched:** 2026-02-06
**Domain:** recharts charting library, React data visualization, notification badges
**Confidence:** HIGH

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions

#### Chart visual style
- Chart type for revenue trend: Claude's discretion (area or line based on data fit)
- Gold accents only on dark backgrounds -- subtle and professional, not gold-dominant
- Tooltips show value + comparison vs previous period (e.g. "Jan 15: 45,230g (+12% vs prev)")
- Service popularity bar chart scope: Claude's discretion (top N vs all based on typical service count)

#### Trend indicators
- Comparison period: user-selectable dropdown (week vs month)
- Display: arrow + percentage (up arrow +12% green, down arrow -5% red)
- Neutral changes (0% or below threshold): gray/muted color -- only significant changes draw attention
- Polarity semantics: Claude's discretion on whether "Pending Orders up" = red or green (context-aware vs always-directional)

#### Sidebar badges
- Badge on actionable items only: Pending Orders, Open Applications, Unpaid Boosters
- Style: numeric count (exact number in badge circle)
- Real-time count -- badge reflects current API state, disappears only when items are actually resolved (no "clear on visit")
- Share existing AdminStatsBar 10s polling -- reuse cached query data, no extra API calls

#### Heatmap design
- Color scale: gold gradient (dark = low, bright gold = high) matching wow-gold theme
- Cell hover: tooltip with count (e.g. "Monday 2PM: 14 orders")
- Time zone: server time (UTC) -- consistent for all admins
- Column headers: 24-hour format (00, 01, 02 ... 23)

### Claude's Discretion
- Revenue chart type (area vs line)
- Service popularity bar chart scope (top N vs all)
- Trend polarity semantics (context-aware vs always-directional)
- Chart animation/transition choices
- Exact spacing, typography, and responsive breakpoints for chart containers

### Deferred Ideas (OUT OF SCOPE)
None -- discussion stayed within phase scope
</user_constraints>

## Summary

This phase replaces existing CSS div-based bar charts in `AnalyticsTab.tsx` with interactive recharts visualizations, adds real trend indicators to the `AdminStatsBar` stat cards (replacing the current `<Minus>` placeholders), and surfaces actionable counts as notification badges on sidebar navigation items. The scope is entirely frontend -- no backend API changes required.

The project uses React 19.2.4 with TanStack Query 5.x and Tailwind CSS 3.4. recharts 3.7.0 is the only new dependency, and it has confirmed React 19 compatibility. The existing AnalyticsTab already has three separate API queries (`analytics-revenue`, `analytics-services`, `analytics-peak-hours`) that return well-typed data structures ready for chart consumption. The heatmap data is already served by the `getPeakHours` endpoint in a `day x hour x orders` format.

Key recommendations: Use recharts' built-in `responsive` prop (new in v3) instead of wrapping in `ResponsiveContainer`. Build the heatmap as a custom CSS grid component (not a recharts chart) since recharts has no native heatmap and the data structure is a simple 7x24 grid. For sidebar badges, create a shared hook that reads from the existing `['admin-stats']` query cache plus the CommandCenter's existing query patterns.

**Primary recommendation:** Install recharts 3.7.0, define a reusable chart theme constants file, build all three charts plus heatmap in the AnalyticsTab, then handle stat card trends and sidebar badges in separate plans.

## Standard Stack

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| recharts | ^3.7.0 | Interactive charts (AreaChart, BarChart) | Locked decision; React-native composable API, 3.x has built-in responsive, React 19 compatible |
| react | 19.2.4 | Already installed | Existing |
| @tanstack/react-query | 5.90.20 | Already installed; data fetching + cache sharing | Existing |
| tailwindcss | 3.4.0 | Already installed; styling | Existing |
| lucide-react | 0.563.0 | Already installed; icons for trend arrows | Existing (ArrowUp, ArrowDown, Minus already available) |

### Supporting
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| (none needed) | -- | Heatmap is CSS grid, not a library | Custom component with Tailwind classes |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| Custom CSS heatmap | recharts ScatterChart hack | ScatterChart approach is complex, fragile, and doesn't produce a clean grid -- CSS grid is simpler and more maintainable |
| recharts `responsive` prop | `ResponsiveContainer` wrapper | `ResponsiveContainer` still works but `responsive` prop is cleaner in v3; use `responsive` for new code |

**Installation:**
```bash
cd frontend && npm install recharts@^3.7.0
```

## Architecture Patterns

### Recommended File Structure
```
frontend/src/
├── components/admin/
│   ├── charts/
│   │   ├── chartTheme.ts           # Shared color constants, tooltip styles, axis config
│   │   ├── RevenueChart.tsx         # AreaChart for daily/weekly/monthly revenue
│   │   ├── ServicePopularityChart.tsx  # Horizontal BarChart ranked by revenue
│   │   └── PeakHoursHeatmap.tsx     # Custom CSS grid heatmap (NOT a recharts chart)
│   ├── AdminStatsBar.tsx            # Modified: add TrendIndicator to each StatCard
│   └── AdminSidebar.tsx             # Modified: add badge counts to nav items
├── hooks/
│   └── useActionableCounts.ts       # Hook reading from shared query cache for badge counts
└── pages/admin/tabs/
    └── AnalyticsTab.tsx             # Modified: replace div charts with recharts components
```

### Pattern 1: Chart Theme Constants Module
**What:** A single file defining all chart styling constants (colors, tooltip styles, axis configuration) to ensure visual consistency across all charts.
**When to use:** Every chart component imports from this file instead of hardcoding colors.
**Example:**
```typescript
// Source: Codebase tailwind.config.js color values
export const CHART_COLORS = {
  gold: '#FFD100',
  goldMuted: 'rgba(255, 209, 0, 0.3)',
  goldSubtle: 'rgba(255, 209, 0, 0.1)',
  gridLine: 'rgba(30, 26, 58, 0.5)',       // wow-accent/50
  axisText: '#9CA3AF',                       // gray-400
  tooltipBg: '#0f0a1a',                      // midnight-deep
  tooltipBorder: 'rgba(30, 26, 58, 0.5)',    // wow-accent/50
  cardBg: '#12111f',                         // wow-card
} as const

export const CHART_MARGINS = { top: 10, right: 10, bottom: 0, left: 0 }

export const TOOLTIP_STYLE = {
  backgroundColor: CHART_COLORS.tooltipBg,
  border: `1px solid ${CHART_COLORS.tooltipBorder}`,
  borderRadius: '8px',
  color: '#fff',
  fontSize: '12px',
  padding: '8px 12px',
} as const
```

### Pattern 2: Recharts v3 responsive Prop
**What:** Use the `responsive` prop on chart containers instead of wrapping with `<ResponsiveContainer>`.
**When to use:** All new charts in this phase.
**Example:**
```typescript
// Source: recharts 3.x API - responsive prop
// The chart auto-sizes to its parent container
<AreaChart
  data={data}
  responsive
  height={300}
  margin={CHART_MARGINS}
>
  <defs>
    <linearGradient id="goldGradient" x1="0" y1="0" x2="0" y2="1">
      <stop offset="5%" stopColor="#FFD100" stopOpacity={0.3} />
      <stop offset="95%" stopColor="#FFD100" stopOpacity={0} />
    </linearGradient>
  </defs>
  <CartesianGrid strokeDasharray="3 3" stroke="rgba(30,26,58,0.5)" />
  <XAxis dataKey="date" tick={{ fill: '#9CA3AF', fontSize: 12 }} />
  <YAxis tick={{ fill: '#9CA3AF', fontSize: 12 }} />
  <Tooltip content={<CustomTooltip />} />
  <Area
    type="monotone"
    dataKey="revenue"
    stroke="#FFD100"
    fill="url(#goldGradient)"
    strokeWidth={2}
  />
</AreaChart>
```

### Pattern 3: Custom Tooltip with Comparison Data
**What:** A typed custom tooltip component that shows value + comparison vs previous period.
**When to use:** Revenue chart tooltip (user requirement: "Jan 15: 45,230g (+12% vs prev)").
**Example:**
```typescript
// Source: recharts v3 custom tooltip API
import type { TooltipProps } from 'recharts'
import type { ValueType, NameType } from 'recharts/types/component/DefaultTooltipContent'

interface RevenueTooltipProps extends TooltipProps<ValueType, NameType> {
  // Additional props can be passed via Tooltip content={(props) => <RevenueTooltip {...props} />}
}

function RevenueTooltip({ active, payload, label }: RevenueTooltipProps) {
  if (!active || !payload?.length) return null
  const current = payload[0].value as number
  // previousRevenue would be embedded in the data point
  const prev = (payload[0].payload as { previousRevenue?: number }).previousRevenue
  const change = prev && prev > 0 ? ((current - prev) / prev * 100).toFixed(1) : null

  return (
    <div style={TOOLTIP_STYLE}>
      <div className="text-gray-400 text-xs mb-1">{label}</div>
      <div className="text-wow-gold font-bold">{current.toLocaleString()}g</div>
      {change !== null && (
        <div className={`text-xs ${Number(change) >= 0 ? 'text-green-400' : 'text-red-400'}`}>
          {Number(change) >= 0 ? '+' : ''}{change}% vs prev
        </div>
      )}
    </div>
  )
}
```

### Pattern 4: Horizontal BarChart for Service Popularity
**What:** Use `layout="vertical"` on BarChart to create horizontal bars ranked by revenue.
**When to use:** Service popularity chart.
**Example:**
```typescript
// Source: recharts BarChart API - layout="vertical" creates horizontal bars
<BarChart
  data={services}
  layout="vertical"
  responsive
  height={Math.max(300, services.length * 40)}
  margin={{ ...CHART_MARGINS, left: 120 }}
>
  <CartesianGrid strokeDasharray="3 3" stroke="rgba(30,26,58,0.5)" horizontal={false} />
  <XAxis type="number" tick={{ fill: '#9CA3AF', fontSize: 12 }} />
  <YAxis
    type="category"
    dataKey="name"
    tick={{ fill: '#9CA3AF', fontSize: 12 }}
    width={110}
  />
  <Tooltip content={<ServiceTooltip />} />
  <Bar dataKey="total_revenue" fill="#FFD100" radius={[0, 4, 4, 0]} />
</BarChart>
```

### Pattern 5: CSS Grid Heatmap (Not recharts)
**What:** Build the day x hour heatmap as a pure CSS grid with Tailwind. The API already returns `heatmap: Array<{ day, day_name, hour, orders }>` which is a flat array of 7x24 cells.
**When to use:** Peak hours heatmap (ANLT-03).
**Example:**
```typescript
// Custom CSS grid heatmap -- no recharts needed
function PeakHoursHeatmap({ data }: { data: HeatmapCell[] }) {
  const maxOrders = Math.max(...data.map(d => d.orders), 1)

  function getGoldIntensity(orders: number): string {
    if (orders === 0) return 'rgba(30, 26, 58, 0.3)' // wow-accent muted
    const intensity = orders / maxOrders
    // Gold gradient: dark amber to bright gold
    const r = Math.round(80 + intensity * 175)  // 80 -> 255
    const g = Math.round(50 + intensity * 159)   // 50 -> 209
    const b = Math.round(0)
    return `rgba(${r}, ${g}, ${b}, ${0.3 + intensity * 0.7})`
  }

  const days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
  const hours = Array.from({ length: 24 }, (_, i) => String(i).padStart(2, '0'))

  return (
    <div className="overflow-x-auto">
      <div className="grid" style={{ gridTemplateColumns: `60px repeat(24, minmax(28px, 1fr))` }}>
        {/* Header row */}
        <div /> {/* empty corner */}
        {hours.map(h => (
          <div key={h} className="text-center text-[10px] text-gray-500 pb-1">{h}</div>
        ))}
        {/* Data rows */}
        {days.map((dayName, dayIdx) => (
          <>
            <div key={dayName} className="text-xs text-gray-400 flex items-center pr-2">{dayName}</div>
            {hours.map((_, hourIdx) => {
              const cell = data.find(d => d.day === dayIdx && d.hour === hourIdx)
              return (
                <div
                  key={`${dayIdx}-${hourIdx}`}
                  className="aspect-square rounded-sm m-0.5 group relative cursor-default"
                  style={{ backgroundColor: getGoldIntensity(cell?.orders ?? 0) }}
                  title={`${dayName} ${hours[hourIdx]}:00 - ${cell?.orders ?? 0} orders`}
                >
                  {/* Tooltip on hover */}
                </div>
              )
            })}
          </>
        ))}
      </div>
    </div>
  )
}
```

### Pattern 6: Sidebar Badge via Shared Cache
**What:** A hook that reads actionable counts from existing query cache, avoiding new API calls.
**When to use:** Sidebar badge counts for Pending Orders, Open Applications, Unpaid Boosters.
**Example:**
```typescript
// Reads from existing TanStack Query cache -- no new fetches
import { useQuery, useQueryClient } from '@tanstack/react-query'

interface ActionableCounts {
  pendingOrders: number
  openApplications: number
  unpaidBoosters: number
}

export function useActionableCounts(): ActionableCounts {
  // These queries are already running from AdminStatsBar (10s polling)
  // and CommandCenter -- we just read their cached values
  const queryClient = useQueryClient()

  // Read from the admin-stats cache (already polled every 10s by AdminStatsBar)
  const statsCache = queryClient.getQueryData<{ data: { orders_by_status: Record<string, number> } }>(['admin-stats'])
  const pendingOrders = statsCache?.data?.orders_by_status?.pending ?? 0

  // For applications and unpaid boosters, use useQuery with long staleTime
  // so they read from cache when available but also fetch independently
  const { data: appStats } = useQuery({
    queryKey: ['admin-application-stats'],
    queryFn: () => boosterApplicationsApi.getStats(),
    staleTime: 30_000,
    refetchInterval: 10_000,
  })

  const { data: earnings } = useQuery({
    queryKey: ['admin-booster-earnings'],
    queryFn: () => adminApi.getBoosterEarnings(),
    staleTime: 30_000,
    refetchInterval: 10_000,
  })

  return {
    pendingOrders,
    openApplications: appStats?.data?.pending ?? 0,
    unpaidBoosters: (earnings?.data?.booster_totals ?? [])
      .filter((b: { total_unpaid: number }) => b.total_unpaid > 0).length,
  }
}
```

### Anti-Patterns to Avoid
- **Wrapping charts in `<ResponsiveContainer>` in v3:** Use the `responsive` prop directly on the chart component instead.
- **Using `<Cell>` for individual bar colors:** `Cell` is deprecated in recharts 3.7.0. Use the `fill` prop on `<Bar>` for uniform color, or pass color data via the data array if per-bar colors are needed.
- **Creating separate polling for badges:** The badge counts must come from existing query caches. Do not create new `refetchInterval` queries that duplicate data the CommandCenter and AdminStatsBar already fetch.
- **Building heatmap with recharts ScatterChart:** This is a hacky workaround. A CSS grid is simpler, more accessible, and directly maps to the 7x24 data structure.
- **Hardcoding hex colors in chart components:** Extract all color values to `chartTheme.ts` so they reference the Tailwind config values.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Responsive chart sizing | Custom resize observer | recharts `responsive` prop | Built-in v3 feature, handles edge cases |
| Tooltip positioning | Manual coordinate math | recharts `<Tooltip>` with `content` prop | Handles boundary detection, animation, portal |
| Chart axis formatting | Custom tick rendering | recharts `XAxis`/`YAxis` `tickFormatter` prop | Handles scale, domain, tick count automatically |
| SVG gradient fills | Inline SVG gradient definitions | recharts `<defs>` + `<linearGradient>` inside chart | Standard SVG pattern, recharts renders it properly |
| Trend percentage calc | Complex date math | Simple `(current - previous) / previous * 100` | The API already returns `revenue_change_percent`; for stat cards, compute from same-period comparison |

**Key insight:** recharts handles all the hard SVG/responsive/interaction work. The only custom component is the heatmap (CSS grid), because recharts genuinely lacks a heatmap component and the CSS approach is cleaner for a fixed 7x24 grid.

## Common Pitfalls

### Pitfall 1: ResponsiveContainer Height Gotcha
**What goes wrong:** Charts render with zero height because `ResponsiveContainer` (or `responsive` prop) needs a parent with explicit height.
**Why it happens:** A chart with `responsive` inside a flex/grid child that has no min-height collapses.
**How to avoid:** Always set an explicit `height` prop on the chart component, even when using `responsive`. The `responsive` prop handles width, but height must be specified.
**Warning signs:** Chart renders as a 0px-tall empty space.

### Pitfall 2: SVG Gradient ID Collisions
**What goes wrong:** Multiple charts on the same page share gradient IDs (e.g., `id="goldGradient"`), causing the wrong gradient to render.
**Why it happens:** SVG `<defs>` IDs are global to the DOM.
**How to avoid:** Use unique gradient IDs per chart instance (e.g., `id="revenue-gold-gradient"`, `id="popularity-gold-gradient"`), or use a single shared `<defs>` block in a parent SVG.
**Warning signs:** Second chart on the page uses first chart's gradient.

### Pitfall 3: Cell Deprecation in recharts 3.7.0
**What goes wrong:** Using `<Cell>` for per-bar/per-slice colors generates deprecation warnings and will break in recharts 4.0.
**Why it happens:** recharts team is removing Cell due to `react-is` dependency and composition issues.
**How to avoid:** For uniform bar colors, use `fill` prop on `<Bar>`. For per-item colors, include color in the data array and use a custom `shape` prop or the (still available) `<Cell>` with awareness it will need migration.
**Warning signs:** Console deprecation warnings mentioning Cell.

### Pitfall 4: Query Cache Stale Reads for Badges
**What goes wrong:** Sidebar badges show stale counts because the hook reads from cache that hasn't been populated yet.
**Why it happens:** On initial page load, AdminStatsBar starts polling but the first response hasn't arrived yet. If the sidebar reads cache synchronously, it gets `undefined`.
**How to avoid:** Use `useQuery` with the same query keys rather than raw `queryClient.getQueryData()`. This ensures the component subscribes to cache updates and re-renders when data arrives.
**Warning signs:** Badges show 0 on first load, then jump to correct value after a delay.

### Pitfall 5: Heatmap Grid Overflow on Mobile
**What goes wrong:** A 24-column grid overflows on small screens, breaking layout.
**Why it happens:** 24 columns plus labels exceed mobile viewport width.
**How to avoid:** Wrap the heatmap in `overflow-x-auto` container. Use `minmax(28px, 1fr)` for columns so cells shrink but remain tappable.
**Warning signs:** Horizontal scrollbar on the page (not just the heatmap container).

### Pitfall 6: Trend Data Requires Period Comparison
**What goes wrong:** Trend indicators show meaningless percentages because there's no previous-period data to compare against.
**Why it happens:** The `admin-stats` endpoint returns current totals but not previous-period totals for comparison.
**How to avoid:** The revenue analytics endpoint already returns `revenue_change_percent`. For stat card trends, you need period-over-period comparison. Options: (a) compute client-side from daily data, (b) use the existing `revenue_change_percent` for Revenue card, (c) for Orders/Pending, derive from daily endpoint data. Verify the backend returns enough data for the comparison the user selects (week vs month).
**Warning signs:** Trend shows 0% or undefined for all cards.

## Code Examples

### Revenue AreaChart with Gold Gradient and Custom Tooltip
```typescript
// Source: recharts 3.7.0 API docs (AreaChart, Tooltip, responsive)
import { AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip } from 'recharts'
import { CHART_COLORS, CHART_MARGINS, TOOLTIP_STYLE } from './chartTheme'

interface DailyRevenue {
  date: string
  revenue: number
  previousRevenue?: number // for tooltip comparison
}

function RevenueTooltip({ active, payload, label }: TooltipProps<number, string>) {
  if (!active || !payload?.length) return null
  const point = payload[0].payload as DailyRevenue
  const change = point.previousRevenue && point.previousRevenue > 0
    ? ((point.revenue - point.previousRevenue) / point.previousRevenue * 100).toFixed(1)
    : null
  return (
    <div style={TOOLTIP_STYLE}>
      <div className="text-gray-400 text-[11px] mb-1">{label}</div>
      <div className="font-bold" style={{ color: CHART_COLORS.gold }}>
        {point.revenue.toLocaleString()}g
      </div>
      {change !== null && (
        <div className={`text-[11px] mt-0.5 ${Number(change) >= 0 ? 'text-green-400' : 'text-red-400'}`}>
          {Number(change) >= 0 ? '+' : ''}{change}% vs prev
        </div>
      )}
    </div>
  )
}

function RevenueChart({ data }: { data: DailyRevenue[] }) {
  return (
    <AreaChart data={data} responsive height={300} margin={CHART_MARGINS}>
      <defs>
        <linearGradient id="revenue-gold-fill" x1="0" y1="0" x2="0" y2="1">
          <stop offset="5%" stopColor={CHART_COLORS.gold} stopOpacity={0.3} />
          <stop offset="95%" stopColor={CHART_COLORS.gold} stopOpacity={0} />
        </linearGradient>
      </defs>
      <CartesianGrid strokeDasharray="3 3" stroke={CHART_COLORS.gridLine} vertical={false} />
      <XAxis
        dataKey="date"
        tick={{ fill: CHART_COLORS.axisText, fontSize: 11 }}
        axisLine={{ stroke: CHART_COLORS.gridLine }}
        tickLine={false}
      />
      <YAxis
        tick={{ fill: CHART_COLORS.axisText, fontSize: 11 }}
        axisLine={false}
        tickLine={false}
        tickFormatter={(v: number) => `${(v / 1000).toFixed(0)}k`}
      />
      <Tooltip content={<RevenueTooltip />} />
      <Area
        type="monotone"
        dataKey="revenue"
        stroke={CHART_COLORS.gold}
        fill="url(#revenue-gold-fill)"
        strokeWidth={2}
        dot={false}
        activeDot={{ r: 4, fill: CHART_COLORS.gold }}
      />
    </AreaChart>
  )
}
```

### Horizontal BarChart for Service Popularity
```typescript
// Source: recharts 3.7.0 BarChart API - layout="vertical" for horizontal bars
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip } from 'recharts'

function ServicePopularityChart({ services }: { services: ServiceData[] }) {
  // Show top 10 services ranked by revenue
  const ranked = [...services]
    .sort((a, b) => b.total_revenue - a.total_revenue)
    .slice(0, 10)

  return (
    <BarChart
      data={ranked}
      layout="vertical"
      responsive
      height={Math.max(300, ranked.length * 40)}
      margin={{ top: 5, right: 20, bottom: 5, left: 120 }}
    >
      <CartesianGrid strokeDasharray="3 3" stroke={CHART_COLORS.gridLine} horizontal={false} />
      <XAxis
        type="number"
        tick={{ fill: CHART_COLORS.axisText, fontSize: 11 }}
        tickFormatter={(v: number) => `${(v / 1000).toFixed(0)}k`}
        axisLine={false}
        tickLine={false}
      />
      <YAxis
        type="category"
        dataKey="name"
        tick={{ fill: CHART_COLORS.axisText, fontSize: 11 }}
        width={110}
        axisLine={false}
        tickLine={false}
      />
      <Tooltip content={<ServiceTooltip />} />
      <Bar
        dataKey="total_revenue"
        fill={CHART_COLORS.gold}
        radius={[0, 4, 4, 0]}
        barSize={24}
      />
    </BarChart>
  )
}
```

### Stat Card Trend Indicator
```typescript
// Source: lucide-react icons (already installed), codebase AdminStatsBar.tsx
import { ArrowUp, ArrowDown, Minus } from 'lucide-react'

interface TrendIndicatorProps {
  currentValue: number
  previousValue: number
  /** When true, "up" is bad (e.g., pending orders increasing) */
  invertPolarity?: boolean
}

function TrendIndicator({ currentValue, previousValue, invertPolarity = false }: TrendIndicatorProps) {
  if (previousValue === 0) {
    return <Minus size={14} className="text-gray-500" />
  }

  const changePercent = ((currentValue - previousValue) / previousValue) * 100
  const isNeutral = Math.abs(changePercent) < 1 // threshold for "no meaningful change"

  if (isNeutral) {
    return <Minus size={14} className="text-gray-500" />
  }

  const isUp = changePercent > 0
  const isPositive = invertPolarity ? !isUp : isUp
  const Icon = isUp ? ArrowUp : ArrowDown
  const colorClass = isPositive ? 'text-green-400' : 'text-red-400'

  return (
    <div className={`flex items-center gap-0.5 ${colorClass}`}>
      <Icon size={14} />
      <span className="text-xs font-medium">
        {isUp ? '+' : ''}{changePercent.toFixed(1)}%
      </span>
    </div>
  )
}
```

### Sidebar Navigation Badge
```typescript
// Source: Codebase AdminSidebar.tsx NavItem interface
// Add optional badge to NavItem
interface NavItem {
  label: string
  to: string
  icon: LucideIcon
  end?: boolean
  badge?: number // actionable count, 0 = hidden
}

// In NavContent render:
<NavLink to={item.to} /* ... */>
  {({ isActive }) => (
    <>
      {/* ... existing icon + label ... */}
      {item.badge !== undefined && item.badge > 0 && (
        <span className="ml-auto bg-red-500 text-white text-[10px] font-bold rounded-full min-w-[18px] h-[18px] flex items-center justify-center px-1">
          {item.badge > 99 ? '99+' : item.badge}
        </span>
      )}
    </>
  )}
</NavLink>

// In collapsed mode, overlay badge on icon:
{collapsed && item.badge !== undefined && item.badge > 0 && (
  <span className="absolute -top-1 -right-1 bg-red-500 text-white text-[9px] font-bold rounded-full min-w-[14px] h-[14px] flex items-center justify-center px-0.5">
    {item.badge > 99 ? '99+' : item.badge}
  </span>
)}
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| `<ResponsiveContainer>` wrapper | `responsive` prop on chart | recharts 3.x | Simpler JSX, no wrapper div needed |
| `<Cell>` for per-item colors | `fill` prop or data-driven colors | Deprecated in 3.7.0 | Must avoid Cell for new code |
| recharts-scale + react-smooth deps | Absorbed into recharts core | recharts 3.0 | Fewer peer deps, cleaner install |
| `accessibilityLayer={false}` default | `accessibilityLayer={true}` default | recharts 3.0 | Keyboard nav works by default |

**Deprecated/outdated:**
- `Cell` component: Deprecated in 3.7.0, will be removed in 4.0. Use `fill` prop or shape customization.
- `ResponsiveContainer`: Still works but `responsive` prop is preferred for new code.
- `react-smooth` and `recharts-scale`: Absorbed into recharts core in 3.0; do not install separately.

## Discretion Recommendations

### Revenue Chart Type: AreaChart (recommended)
**Reasoning:** AreaChart with a gold gradient fill provides better visual weight for revenue data than a simple line. The filled area below the line communicates "accumulated value" which matches the mental model of revenue. The gradient (gold at top fading to transparent) adds depth without being gold-dominant, aligning with the user's "subtle and professional" requirement.

### Service Popularity Scope: Top 10
**Reasoning:** The existing code already slices to `.slice(0, 10)` in the list view. A WoW boosting service typically has 10-30 services. Showing top 10 by revenue gives a clean, readable chart. All services could make the chart too tall and dilute focus. Include a "Showing top 10 of N" label.

### Trend Polarity: Context-Aware
**Reasoning:** "Pending Orders up" should be red (bad -- orders are waiting), while "Revenue up" should be green (good). "Orders Today up" is green (more business). Use `invertPolarity` prop on TrendIndicator:
- Total Orders: always-directional (up = green)
- Today: always-directional (up = green)
- Pending: inverted (up = red, down = green)
- Revenue: always-directional (up = green)

### Chart Animations: Subtle, Fast
**Reasoning:** Use recharts default animations but with reduced duration (~300ms instead of 1500ms). Long animations on admin dashboards feel sluggish. Set `isAnimationActive={true}` with `animationDuration={300}` on Area/Bar components.

## Open Questions

1. **Previous-period data for stat card trends**
   - What we know: The `admin-stats` endpoint returns current totals only. The revenue endpoint returns `revenue_change_percent` for the selected period. There is no dedicated "previous period stats" endpoint.
   - What's unclear: Whether the backend has an endpoint that returns previous-period order counts and revenue, or whether we need to compute trends client-side from the daily revenue data.
   - Recommendation: For the Revenue stat card, use the existing `revenue_change_percent` from the analytics API. For other stat cards (Total Orders, Today, Pending), compute by fetching current and previous period from the daily analytics endpoint and summing. If this creates too many API calls, consider adding the comparison to the `admin-stats` endpoint (but that would be a backend change, which is out of scope). Alternatively, show trend arrows only on the Revenue card initially, and use a simple heuristic for other cards.

2. **Badge count for "Unpaid Boosters" sidebar mapping**
   - What we know: The sidebar has specific routes. "Unpaid Boosters" maps to "Booster Pays" at `/admin/payments/booster`. The CommandCenter already computes `unpaidBoostersCount` from `admin-booster-earnings`.
   - What's unclear: Whether the booster earnings query should be promoted to 10s polling (like admin-stats) or remain at 30s staleTime. The user said "share existing AdminStatsBar 10s polling" but the booster earnings data comes from a different endpoint.
   - Recommendation: Keep the existing query keys but add 10s `refetchInterval` to the badge hook for the booster-earnings and application-stats queries. This doesn't duplicate API calls if the CommandCenter is also mounted (TanStack Query deduplicates), and ensures badges stay fresh even on non-CommandCenter pages.

3. **`responsive` prop browser support**
   - What we know: The `responsive` prop uses ResizeObserver, which has broad browser support (96%+ as of 2024).
   - What's unclear: Whether the `responsive` prop handles all edge cases that `ResponsiveContainer` did (SSR, initial render timing).
   - Recommendation: Use `responsive` prop. If issues are discovered during implementation, fall back to `ResponsiveContainer`. The project is a SPA admin dashboard, so SSR is not a concern.

## Sources

### Primary (HIGH confidence)
- recharts GitHub releases (v3.7.0, Jan 2025) - Version, React 19 compatibility confirmed
- recharts 3.0 migration guide (GitHub wiki) - Breaking changes, responsive prop, Cell deprecation
- recharts API docs (recharts.github.io) - AreaChart, BarChart, Tooltip, ResponsiveContainer props
- Codebase investigation - AdminStatsBar.tsx, AdminSidebar.tsx, AnalyticsTab.tsx, analytics.ts API types, tailwind.config.js theme colors

### Secondary (MEDIUM confidence)
- jsDocs.io/package/recharts - Component export listing for recharts 3.7.0
- GitHub discussions #5474 - Cell deprecation details and replacement strategies
- recharts GitHub issue #237 - Heatmap not natively supported, confirmed by maintainers

### Tertiary (LOW confidence)
- WebSearch results for recharts + Tailwind dark theme - General patterns, not version-specific

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH - recharts 3.7.0 confirmed via npm/GitHub releases, React 19 compatible, API verified via official docs
- Architecture: HIGH - Based on direct codebase investigation of existing components, data structures, and query patterns
- Pitfalls: HIGH - Cell deprecation confirmed via official release notes; heatmap limitation confirmed via GitHub issue #237; responsive prop behavior verified via migration guide
- Discretion recommendations: MEDIUM - Based on UX best practices and codebase context, not user-validated

**Research date:** 2026-02-06
**Valid until:** 2026-03-06 (recharts 3.x is stable; 30-day validity)
