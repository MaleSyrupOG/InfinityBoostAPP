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
import ChartTooltip from './ChartTooltip'

interface RatingTrendChartProps {
  data: PerformanceTrendPoint[]
}

function renderValue(point: PerformanceTrendPoint) {
  return {
    text: point.avg_rating !== null ? `${point.avg_rating.toFixed(1)} stars` : 'No reviews',
    color: 'text-yellow-400',
  }
}

function RatingTrendChart({ data }: RatingTrendChartProps) {
  if (data.length === 0) {
    return (
      <div className="flex items-center justify-center h-full text-gray-500 text-sm">
        No rating data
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
          domain={[0, 5]}
          ticks={[1, 2, 3, 4, 5]}
          tick={{ fill: '#9CA3AF', fontSize: 11 }}
          tickLine={false}
          axisLine={false}
        />
        <Tooltip content={(props) => <ChartTooltip {...props} renderValue={renderValue} />} cursor={{ stroke: 'rgba(250,204,21,0.3)' }} />
        <Line
          type="monotone"
          dataKey="avg_rating"
          stroke="#facc15"
          strokeWidth={2}
          dot={{ r: 3, fill: '#facc15', stroke: '#facc15' }}
          activeDot={{ r: 5, fill: '#facc15', stroke: '#facc15' }}
          connectNulls
        />
      </LineChart>
    </ResponsiveContainer>
  )
}

export default RatingTrendChart
