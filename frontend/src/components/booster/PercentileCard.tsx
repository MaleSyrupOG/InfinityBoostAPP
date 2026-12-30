import type { BoosterPercentiles } from '../../services/api'
import { counted, formatPercent } from '../../utils/format'

interface PercentileBarProps {
  label: string
  percentile: number | null
  color: string
}

function PercentileBar({ label, percentile, color }: PercentileBarProps) {
  if (percentile === null) {
    return (
      <div className="flex items-center gap-3">
        <span className="text-sm text-gray-400 w-36 shrink-0">{label}</span>
        <div className="flex-1 h-3 bg-gray-700/50 rounded-full" />
        <span className="text-xs text-gray-500 w-16 text-right">N/A</span>
      </div>
    )
  }

  const topPercent = Math.max(1, Math.round((1 - percentile) * 100))
  const widthPercent = Math.round(percentile * 100)

  return (
    <div className="flex items-center gap-3">
      <span className="text-sm text-gray-400 w-36 shrink-0">{label}</span>
      <div className="flex-1 h-3 bg-gray-700/50 rounded-full overflow-hidden">
        <div
          className={`h-full rounded-full transition-all duration-700 ${color}`}
          style={{ width: `${widthPercent}%` }}
        />
      </div>
      <span className="text-xs text-white font-semibold w-16 text-right">Top {formatPercent(topPercent)}</span>
    </div>
  )
}

interface PercentileCardProps {
  percentiles: BoosterPercentiles
}

function PercentileCard({ percentiles }: PercentileCardProps) {
  return (
    <div className="bg-wow-accent rounded-lg p-5">
      <div className="flex items-center justify-between mb-4">
        <h3 className="text-sm font-bold text-white uppercase tracking-wide">Your Rankings</h3>
        <span className="text-xs text-gray-500">
          vs. {counted(percentiles.peer_count, 'active booster')}
        </span>
      </div>
      <div className="space-y-3">
        <PercentileBar
          label="Completion Rate"
          percentile={percentiles.completions_percentile}
          color="bg-wow-gold"
        />
        <PercentileBar
          label="Average Rating"
          percentile={percentiles.rating_percentile}
          color="bg-yellow-400"
        />
        <PercentileBar
          label="Response Time"
          percentile={percentiles.response_time_percentile}
          color="bg-blue-400"
        />
        <PercentileBar
          label="Acceptance Rate"
          percentile={percentiles.acceptance_rate_percentile}
          color="bg-green-400"
        />
      </div>
    </div>
  )
}

export default PercentileCard
