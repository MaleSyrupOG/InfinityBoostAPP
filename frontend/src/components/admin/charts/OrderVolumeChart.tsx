import { ReactNode } from 'react'
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Legend,
} from 'recharts'
import { CHART_COLORS, CHART_MARGINS, TOOLTIP_STYLE, ANIMATION_DURATION } from './chartTheme'
import { counted, formatDay } from '../../../utils/format'

interface DailyVolume {
  date: string
  total: number
  completed: number
  cancelled: number
}

interface OrderVolumeChartProps {
  data: DailyVolume[]
}

function renderVolumeTooltip(props: { active?: boolean; payload?: ReadonlyArray<{ payload?: unknown }> }): ReactNode {
  const { active, payload } = props
  if (!active || !payload || payload.length === 0) return null

  const point = payload[0].payload as DailyVolume
  const other = point.total - point.completed - point.cancelled

  return (
    <div style={TOOLTIP_STYLE}>
      <div className="text-[11px] text-gray-400">{formatDay(point.date)}</div>
      <div className="font-bold text-white">{counted(point.total, 'order')}</div>
      <div className="text-[11px] text-green-400">{point.completed} completed</div>
      {point.cancelled > 0 && (
        <div className="text-[11px] text-red-400">{point.cancelled} cancelled</div>
      )}
      {other > 0 && (
        <div className="text-[11px] text-blue-400">{other} in progress</div>
      )}
    </div>
  )
}

export function OrderVolumeChart({ data }: OrderVolumeChartProps) {
  if (data.length === 0) {
    return (
      <div className="flex items-center justify-center h-[300px] text-gray-400">
        No order data
      </div>
    )
  }

  // Compute "other" (in-progress) for stacked bars
  const chartData = data.map((d) => ({
    ...d,
    other: Math.max(0, d.total - d.completed - d.cancelled),
  }))

  return (
    <ResponsiveContainer width="100%" height={300}>
      <BarChart data={chartData} margin={CHART_MARGINS}>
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
          allowDecimals={false}
          axisLine={false}
          tickLine={false}
          tick={{ fill: CHART_COLORS.axisText, fontSize: 11 }}
        />
        <Tooltip content={renderVolumeTooltip} cursor={{ fill: 'rgba(255,255,255,0.03)' }} />
        <Legend
          wrapperStyle={{ fontSize: 11, color: CHART_COLORS.axisText }}
        />
        <Bar
          dataKey="completed"
          stackId="orders"
          fill="#4ade80"
          name="Completed"
          isAnimationActive={true}
          animationDuration={ANIMATION_DURATION}
        />
        <Bar
          dataKey="other"
          stackId="orders"
          fill="#60a5fa"
          name="In Progress"
          isAnimationActive={true}
          animationDuration={ANIMATION_DURATION}
        />
        <Bar
          dataKey="cancelled"
          stackId="orders"
          fill="#f87171"
          name="Cancelled"
          radius={[2, 2, 0, 0]}
          isAnimationActive={true}
          animationDuration={ANIMATION_DURATION}
        />
      </BarChart>
    </ResponsiveContainer>
  )
}
