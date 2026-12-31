import { formatDay, formatGold, formatPercent } from '../../../utils/format'
import { ReactNode } from 'react'
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from 'recharts'
import { CHART_COLORS, CHART_MARGINS, TOOLTIP_STYLE, ANIMATION_DURATION } from './chartTheme'

interface DailyRevenue {
  date: string
  revenue: number
}

interface RevenueDataPoint extends DailyRevenue {
  previousRevenue?: number
}

interface RevenueChartProps {
  data: DailyRevenue[]
  previousPeriodData?: DailyRevenue[]
}

function renderRevenueTooltip(props: { active?: boolean; payload?: ReadonlyArray<{ payload?: unknown }> }): ReactNode {
  const { active, payload } = props
  if (!active || !payload || payload.length === 0) return null

  const point = payload[0].payload as RevenueDataPoint
  const revenue = point.revenue
  const previousRevenue = point.previousRevenue

  let comparison: { text: string; className: string } | null = null
  if (previousRevenue !== undefined && previousRevenue > 0) {
    const change = ((revenue - previousRevenue) / previousRevenue) * 100
    comparison = {
      text: `${formatPercent(change, true)} vs prev`,
      className: change >= 0 ? 'text-green-400' : 'text-red-400',
    }
  }

  return (
    <div style={TOOLTIP_STYLE}>
      <div className="text-[11px] text-gray-400">{formatDay(point.date)}</div>
      <div className="font-bold text-wow-gold">{formatGold(revenue)}</div>
      {comparison && (
        <div className={`text-[11px] ${comparison.className}`}>{comparison.text}</div>
      )}
    </div>
  )
}

export function RevenueChart({ data, previousPeriodData }: RevenueChartProps) {
  const chartData: RevenueDataPoint[] = data.map((point, i) => ({
    ...point,
    previousRevenue: previousPeriodData?.[i]?.revenue,
  }))

  if (chartData.length === 0) {
    return (
      <div className="flex items-center justify-center h-[300px] text-gray-400">
        No revenue data
      </div>
    )
  }

  return (
    <ResponsiveContainer width="100%" height={300}>
      <AreaChart data={chartData} margin={CHART_MARGINS}>
        <defs>
          <linearGradient id="revenue-gold-fill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={CHART_COLORS.gold} stopOpacity={0.4} />
            <stop offset="100%" stopColor={CHART_COLORS.gold} stopOpacity={0.02} />
          </linearGradient>
        </defs>
        <CartesianGrid
          strokeDasharray="3 3"
          stroke={CHART_COLORS.gridLine}
          vertical={false}
        />
        <XAxis
          dataKey="date"
          tickFormatter={(day: string) => formatDay(day, true)}
          minTickGap={24}
          tick={{ fill: CHART_COLORS.axisText, fontSize: 11 }}
          tickLine={false}
          axisLine={false}
        />
        <YAxis
          tickFormatter={(value: number) =>
            value >= 1000 ? `${(value / 1000).toFixed(0)}k` : String(value)
          }
          axisLine={false}
          tickLine={false}
          tick={{ fill: CHART_COLORS.axisText, fontSize: 11 }}
        />
        <Tooltip
          content={renderRevenueTooltip}
          cursor={{ stroke: CHART_COLORS.goldMuted }}
        />
        <Area
          type="monotone"
          dataKey="revenue"
          stroke={CHART_COLORS.gold}
          fill="url(#revenue-gold-fill)"
          strokeWidth={2}
          dot={false}
          activeDot={{ r: 4, fill: CHART_COLORS.gold, stroke: CHART_COLORS.gold }}
          isAnimationActive={true}
          animationDuration={ANIMATION_DURATION}
        />
      </AreaChart>
    </ResponsiveContainer>
  )
}
