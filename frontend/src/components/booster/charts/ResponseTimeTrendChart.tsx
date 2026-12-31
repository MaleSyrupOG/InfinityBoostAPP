import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from 'recharts'
import type { PerformanceTrendPoint } from '../../../services/api'
import { formatDuration } from '../../../utils/format'
import ChartTooltip from './ChartTooltip'

interface ResponseTimeTrendChartProps {
  data: PerformanceTrendPoint[]
}

function renderValue(point: PerformanceTrendPoint) {
  return {
    text: point.avg_response_time_minutes !== null
      ? formatDuration(point.avg_response_time_minutes)
      : 'No data',
    color: 'text-blue-400',
  }
}

function ResponseTimeTrendChart({ data }: ResponseTimeTrendChartProps) {
  if (data.length === 0) {
    return (
      <div className="flex items-center justify-center h-full text-gray-500 text-sm">
        No response time data
      </div>
    )
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <LineChart data={data} margin={{ top: 10, right: 10, bottom: 0, left: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.1)" vertical={false} />
        <XAxis
          dataKey="period"
          tick={{ fill: '#9CA3AF', fontSize: 11 }}
          tickLine={false}
          axisLine={false}
        />
        <YAxis
          tickFormatter={(minutes: number) => (minutes ? formatDuration(minutes) : '0')}
          allowDecimals={false}
          tick={{ fill: '#9CA3AF', fontSize: 11 }}
          tickLine={false}
          axisLine={false}
        />
        <Tooltip content={(props) => <ChartTooltip {...props} renderValue={renderValue} />} cursor={{ stroke: 'rgba(96,165,250,0.3)' }} />
        <Line
          type="monotone"
          dataKey="avg_response_time_minutes"
          stroke="#60a5fa"
          strokeWidth={2}
          dot={{ r: 3, fill: '#60a5fa', stroke: '#60a5fa' }}
          activeDot={{ r: 5, fill: '#60a5fa', stroke: '#60a5fa' }}
          connectNulls
        />
      </LineChart>
    </ResponsiveContainer>
  )
}

export default ResponseTimeTrendChart
