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
import { CHART_COLORS, CHART_MARGINS, TOOLTIP_STYLE, ANIMATION_DURATION } from './chartTheme'

interface BoosterTrendsPanelProps {
  boosterId: string
  boosterName: string
}

export function BoosterTrendsPanel({ boosterId, boosterName }: BoosterTrendsPanelProps) {
  const { data, isLoading, isError } = useQuery({
    queryKey: ['booster-trends', boosterId],
    queryFn: () => analyticsApi.getBoosterTrends(boosterId, {
      granularity: 'week', time_zone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    }),
    enabled: !!boosterId,
  })

  if (isLoading) {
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

  if (isError) {
    return <div className="text-red-400 text-center py-8">Failed to load trends for {boosterName}</div>
  }

  const points = data?.data?.data ?? []

  if (points.length === 0) {
    return <div className="text-gray-400 text-center py-8">No trend data available for {boosterName}</div>
  }

  return (
    <div className="space-y-6">
      {/* Completions */}
      <div>
        <h4 className="text-sm font-semibold text-gray-300 mb-2">Completions per Week</h4>
        <ResponsiveContainer width="100%" height={180}>
          <LineChart data={points} margin={CHART_MARGINS}>
            <CartesianGrid strokeDasharray="3 3" stroke={CHART_COLORS.gridLine} vertical={false} />
            <XAxis dataKey="period" tick={{ fill: CHART_COLORS.axisText, fontSize: 10 }} tickLine={false} axisLine={false} />
            <YAxis allowDecimals={false} tick={{ fill: CHART_COLORS.axisText, fontSize: 10 }} tickLine={false} axisLine={false} />
            <Tooltip contentStyle={TOOLTIP_STYLE} />
            <Line type="monotone" dataKey="completions" stroke="#4ade80" strokeWidth={2} dot={{ r: 3 }} animationDuration={ANIMATION_DURATION} />
          </LineChart>
        </ResponsiveContainer>
      </div>

      {/* Rating Trend */}
      <div>
        <h4 className="text-sm font-semibold text-gray-300 mb-2">Average Rating</h4>
        <ResponsiveContainer width="100%" height={180}>
          <LineChart data={points} margin={CHART_MARGINS}>
            <CartesianGrid strokeDasharray="3 3" stroke={CHART_COLORS.gridLine} vertical={false} />
            <XAxis dataKey="period" tick={{ fill: CHART_COLORS.axisText, fontSize: 10 }} tickLine={false} axisLine={false} />
            <YAxis domain={[0, 5]} tick={{ fill: CHART_COLORS.axisText, fontSize: 10 }} tickLine={false} axisLine={false} />
            <Tooltip contentStyle={TOOLTIP_STYLE} />
            <Line type="monotone" dataKey="avg_rating" stroke={CHART_COLORS.gold} strokeWidth={2} dot={{ r: 3 }} animationDuration={ANIMATION_DURATION} connectNulls />
          </LineChart>
        </ResponsiveContainer>
      </div>

      {/* Response Time Trend */}
      <div>
        <h4 className="text-sm font-semibold text-gray-300 mb-2">Avg Response Time (min)</h4>
        <ResponsiveContainer width="100%" height={180}>
          <LineChart data={points} margin={CHART_MARGINS}>
            <CartesianGrid strokeDasharray="3 3" stroke={CHART_COLORS.gridLine} vertical={false} />
            <XAxis dataKey="period" tick={{ fill: CHART_COLORS.axisText, fontSize: 10 }} tickLine={false} axisLine={false} />
            <YAxis tick={{ fill: CHART_COLORS.axisText, fontSize: 10 }} tickLine={false} axisLine={false} />
            <Tooltip contentStyle={TOOLTIP_STYLE} />
            <Line type="monotone" dataKey="avg_response_minutes" stroke="#60a5fa" strokeWidth={2} dot={{ r: 3 }} animationDuration={ANIMATION_DURATION} connectNulls />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}
