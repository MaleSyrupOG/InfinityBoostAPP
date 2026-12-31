import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from 'recharts'
import type { PerformanceTrendPoint } from '../../../services/api'
import ChartTooltip from './ChartTooltip'
import { periodAxis, type Granularity } from './periods'
import { counted } from '../../../utils/format'

interface CompletionsTrendChartProps {
  data: PerformanceTrendPoint[]
  granularity: Granularity
}

function renderValue(point: PerformanceTrendPoint) {
  return { text: counted(point.completions, 'completed order'), color: 'text-wow-gold' }
}

function CompletionsTrendChart({ data, granularity }: CompletionsTrendChartProps) {
  if (data.length === 0) {
    return (
      <div className="flex items-center justify-center h-full text-gray-500 text-sm">
        No completed orders
      </div>
    )
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <AreaChart data={data} margin={{ top: 10, right: 10, bottom: 0, left: 0 }}>
        <defs>
          <linearGradient id="completions-fill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#ffd700" stopOpacity={0.4} />
            <stop offset="100%" stopColor="#ffd700" stopOpacity={0.02} />
          </linearGradient>
        </defs>
        <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.1)" vertical={false} />
        <XAxis {...periodAxis(granularity)} />
        <YAxis
          allowDecimals={false}
          tick={{ fill: '#9CA3AF', fontSize: 12 }}
          tickLine={false}
          axisLine={false}
        />
        <Tooltip content={(props) => <ChartTooltip {...props} granularity={granularity} renderValue={renderValue} />} cursor={{ stroke: 'rgba(255,215,0,0.3)' }} />
        <Area
          type="monotone"
          dataKey="completions"
          stroke="#ffd700"
          fill="url(#completions-fill)"
          strokeWidth={2}
          dot={false}
          activeDot={{ r: 4, fill: '#ffd700', stroke: '#ffd700' }}
        />
      </AreaChart>
    </ResponsiveContainer>
  )
}

export default CompletionsTrendChart
