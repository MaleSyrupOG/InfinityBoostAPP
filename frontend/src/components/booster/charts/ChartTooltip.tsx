import type { PerformanceTrendPoint } from '../../../services/api'

interface ChartTooltipProps {
  active?: boolean
  payload?: ReadonlyArray<{ payload?: unknown }>
  renderValue: (point: PerformanceTrendPoint) => { text: string; color: string }
}

function ChartTooltip({ active, payload, renderValue }: ChartTooltipProps) {
  if (!active || !payload || payload.length === 0) return null
  const point = payload[0].payload as PerformanceTrendPoint
  const { text, color } = renderValue(point)
  return (
    <div className="bg-[#0f0a1a] border border-midnight-purple/50 rounded-lg text-white text-xs p-2">
      <div className="text-gray-400">{point.period}</div>
      <div className={`font-bold ${color}`}>{text}</div>
    </div>
  )
}

export default ChartTooltip
