import { useQuery } from '@tanstack/react-query'
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from 'recharts'
import { analyticsApi } from '../../../services/api'
import { formatDay, formatDuration } from '../../../utils/format'
import { FailedQuery } from '../../ui/QueryError'
import { CHART_COLORS, CHART_MARGINS, TOOLTIP_STYLE, ANIMATION_DURATION } from './chartTheme'

interface BoosterTrendsPanelProps {
  boosterId: string
  boosterName: string
}

interface Trend {
  /** What the line is, over its chart and in its box. */
  title: string
  name: string
  key: 'completions' | 'avg_rating' | 'avg_response_minutes'
  color: string
  /** The numbers of its axis. */
  axis?: object
  says?: (value: number) => string
}

const TRENDS: Trend[] = [
  { title: 'Completions per Week', name: 'Completions', key: 'completions', color: '#4ade80', axis: { allowDecimals: false } },
  { title: 'Average Rating', name: 'Average Rating', key: 'avg_rating', color: CHART_COLORS.gold, axis: { domain: [0, 5] } },
  { title: 'Response Time (minutes)', name: 'Response Time', key: 'avg_response_minutes', color: '#60a5fa', says: formatDuration },
]
const TICK = { fill: CHART_COLORS.axisText, fontSize: 12 }

export function BoosterTrendsPanel({ boosterId, boosterName }: BoosterTrendsPanelProps) {
  const query = useQuery({
    queryKey: ['booster-trends', boosterId],
    queryFn: () => analyticsApi.getBoosterTrends(boosterId, {
      granularity: 'week', time_zone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    }),
    enabled: !!boosterId,
  })

  if (query.isLoading) {
    return (
      <div className="space-y-6">
        {[1, 2, 3].map((i) => (
          <div key={i} className="animate-pulse">
            <div className="h-4 w-32 bg-wow-accent/40 rounded mb-2" />
            <div className="h-[180px] bg-wow-accent/20 rounded" />
          </div>
        ))}
      </div>
    )
  }

  if (query.isLoadingError) return <FailedQuery query={query} what={`the trends of ${boosterName}`} />

  const points = query.data?.data?.data ?? []

  if (points.length === 0) return <p className="text-sm text-gray-400 text-center py-4">No trends of {boosterName} yet</p>

  return (
    <div className="space-y-6">
      {TRENDS.map(({ title, name, key, color, axis, says }) => (
        <div key={key}>
          <h3 className="text-sm font-semibold text-gray-300 mb-2">{title}</h3>
          <ResponsiveContainer width="100%" height={180}>
            <LineChart data={points} margin={CHART_MARGINS}>
              <CartesianGrid strokeDasharray="3 3" stroke={CHART_COLORS.gridLine} vertical={false} />
              <XAxis dataKey="period" tickFormatter={(day: string) => formatDay(day, true)} minTickGap={24} tick={TICK} tickLine={false} axisLine={false} />
              <YAxis {...axis} tick={TICK} tickLine={false} axisLine={false} />
              <Tooltip contentStyle={TOOLTIP_STYLE} labelFormatter={(day) => formatDay(String(day))} formatter={(value) => (says ? says(Number(value)) : value)} />
              <Line type="monotone" dataKey={key} name={name} stroke={color} strokeWidth={2} dot={{ r: 3 }} animationDuration={ANIMATION_DURATION} connectNulls />
            </LineChart>
          </ResponsiveContainer>
        </div>
      ))}
    </div>
  )
}
