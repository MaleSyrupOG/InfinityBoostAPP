import { counted, formatGold, goldColor } from '../../../utils/format'
import { ReactNode } from 'react'
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from 'recharts'
import { CHART_COLORS, TOOLTIP_STYLE, ANIMATION_DURATION } from './chartTheme'

interface ServiceData {
  service_id: string
  name: string
  category: string
  completed_orders: number
  total_revenue: number
}

interface ServicePopularityChartProps {
  services: ServiceData[]
}

function renderServiceTooltip(props: { active?: boolean; payload?: ReadonlyArray<{ payload?: unknown }> }): ReactNode {
  const { active, payload } = props
  if (!active || !payload || payload.length === 0) return null

  const service = payload[0].payload as ServiceData
  return (
    <div style={TOOLTIP_STYLE} className="max-w-[180px] break-words">
      <div className="font-bold text-white mb-1">{service.name}</div>
      <div className={goldColor(service.total_revenue)}>{formatGold(service.total_revenue)}</div>
      <div className="text-xs text-gray-400">{counted(service.completed_orders, 'order')}</div>
    </div>
  )
}

export function ServicePopularityChart({ services }: ServicePopularityChartProps) {
  if (services.length === 0) {
    return (
      <div className="flex items-center justify-center h-[300px] text-gray-400">
        No services sold in these days
      </div>
    )
  }

  const ranked = [...services]
    .sort((a, b) => b.total_revenue - a.total_revenue)
    .slice(0, 10)

  const chartHeight = Math.max(300, ranked.length * 40)

  return (
    <div>
      {services.length > 10 && (
        <div className="text-xs text-gray-400 mb-2">
          Showing top 10 of {services.length}
        </div>
      )}
      <ResponsiveContainer width="100%" height={chartHeight}>
        <BarChart
          data={ranked}
          layout="vertical"
          margin={{ top: 5, right: 20, bottom: 5, left: 0 }}
        >
          <CartesianGrid
            horizontal={false}
            stroke={CHART_COLORS.gridLine}
          />
          <XAxis
            type="number"
            tickFormatter={(value: number) =>
              value >= 1000 ? `${(value / 1000).toFixed(0)}k` : String(value)
            }
            axisLine={false}
            tickLine={false}
            tick={{ fill: CHART_COLORS.axisText, fontSize: 12 }}
          />
          <YAxis
            type="category"
            dataKey="name"
            width={110}
            tick={{ fill: CHART_COLORS.axisText, fontSize: 12 }}
            axisLine={false}
            tickLine={false}
          />
          <Tooltip
            content={renderServiceTooltip}
            cursor={{ fill: CHART_COLORS.goldSubtle }}
          />
          <Bar
            dataKey="total_revenue"
            fill={CHART_COLORS.gold}
            radius={[0, 4, 4, 0]}
            barSize={24}
            animationDuration={ANIMATION_DURATION}
          />
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}
