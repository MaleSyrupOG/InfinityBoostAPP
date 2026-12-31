import StatusBadge from '../../ui/StatusBadge'
import { formatPercent } from '../../../utils/format'

interface SLABadgeProps {
  status: 'ok' | 'warning' | 'critical' | 'breached' | 'no_sla'
  /** How much of its time has passed. */
  percentage?: number
}

/** How an order goes with its time limit, once it is late or about to be. The percentage is always under the badge, so that a column of them is
 *  straight, and in the card of a phone both are at the right, as every value of it. */
export function SLABadge({ status, percentage }: SLABadgeProps) {
  if (status === 'ok' || status === 'no_sla') return null
  return (
    <span className="inline-flex flex-col items-end md:items-start gap-0.5">
      <StatusBadge kind="sla" status={status} />
      {percentage != null && <span className="text-xs text-gray-400 whitespace-nowrap">{formatPercent(Math.round(percentage))} of its time</span>}
    </span>
  )
}

export default SLABadge
