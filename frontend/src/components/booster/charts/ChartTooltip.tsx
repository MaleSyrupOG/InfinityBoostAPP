import type { PerformanceTrendPoint } from '../../../services/api'
import { periodName, type Granularity } from './periods'

interface ChartTooltipProps {
  active?: boolean
  payload?: ReadonlyArray<{ payload?: unknown }>
  granularity: Granularity
  renderValue: (point: PerformanceTrendPoint) => { text: string; color: string }
}

function ChartTooltip({ active, payload, granularity, renderValue }: ChartTooltipProps) {
  if (!active || !payload || payload.length === 0) return null
  const point = payload[0].payload as PerformanceTrendPoint
  const { text, color } = renderValue(point)
  return (
    <div className="bg-[#0f0a1a] border border-midnight-purple/50 rounded-lg text-white text-xs p-2">
      <div className="text-gray-400">{periodName(point.period, granularity)}</div>
      <div className={`font-bold ${color}`}>{text}</div>
    </div>
  )
}

export default ChartTooltip
