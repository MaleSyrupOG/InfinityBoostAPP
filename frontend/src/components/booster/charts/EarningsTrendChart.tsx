import { formatGold, goldColor } from '../../../utils/format'
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from 'recharts'
import type { PerformanceTrendPoint } from '../../../services/api'
import ChartTooltip from './ChartTooltip'
import { periodAxis, type Granularity } from './periods'

interface EarningsTrendChartProps {
  data: PerformanceTrendPoint[]
  granularity: Granularity
}

function renderValue(point: PerformanceTrendPoint) {
  return { text: formatGold(point.earnings), color: goldColor(point.earnings) }
}

function EarningsTrendChart({ data, granularity }: EarningsTrendChartProps) {
  if (data.length === 0) {
    return (
      <div className="flex items-center justify-center h-full text-gray-500 text-sm">
        No earnings data
      </div>
    )
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data} margin={{ top: 10, right: 10, bottom: 0, left: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.1)" vertical={false} />
        <XAxis {...periodAxis(granularity)} />
        <YAxis
          tickFormatter={(v: number) => v >= 1000 ? `${(v / 1000).toFixed(0)}k` : String(v)}
          tick={{ fill: '#9CA3AF', fontSize: 12 }}
          tickLine={false}
          axisLine={false}
        />
        <Tooltip content={(props) => <ChartTooltip {...props} granularity={granularity} renderValue={renderValue} />} cursor={{ fill: 'rgba(255,209,0,0.1)' }} />
        <Bar
          dataKey="earnings"
          fill="#FFD100"
          radius={[4, 4, 0, 0]}
        />
      </BarChart>
    </ResponsiveContainer>
  )
}

export default EarningsTrendChart
