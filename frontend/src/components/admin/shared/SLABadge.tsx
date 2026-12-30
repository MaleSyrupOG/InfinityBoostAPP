import { formatPercent } from '../../../utils/format'

interface SLABadgeProps {
  status: 'ok' | 'warning' | 'critical' | 'breached' | 'no_sla'
  percentage?: number
}

const slaStatusConfig: Record<string, { label: string; color: string; bg: string; pulse?: boolean }> = {
  warning: { label: 'SLA', color: 'text-amber-400', bg: 'bg-amber-400/20' },
  critical: { label: 'SLA', color: 'text-red-500', bg: 'bg-red-500/20', pulse: true },
  breached: { label: 'BREACHED', color: 'text-red-500', bg: 'bg-red-500/30' },
}

export function SLABadge({ status, percentage }: SLABadgeProps) {
  if (status === 'ok' || status === 'no_sla') return null

  const cfg = slaStatusConfig[status]
  if (!cfg) return null

  const displayText = status === 'breached'
    ? cfg.label
    : `${cfg.label} ${percentage != null ? formatPercent(Math.round(percentage)) : ''}`

  return (
    <span
      role="status"
      aria-label={`SLA ${status}${percentage != null ? ` at ${formatPercent(Math.round(percentage))}` : ''}`}
      className={`px-1.5 py-0.5 rounded text-[10px] font-semibold inline-block ${cfg.bg} ${cfg.color} ${cfg.pulse ? 'animate-pulse' : ''}`}
    >
      {displayText}
    </span>
  )
}

export default SLABadge
