import { formatDateTime } from '../../../utils/format'
// ---------------------------------------------------------------------------
// Badge helpers (unified: green=paid/confirmed, yellow=pending/awaiting, red=unpaid/overdue)
// ---------------------------------------------------------------------------

export function paymentStatusBadge(status: 'paid' | 'unpaid', payoutStatus?: string | null) {
  if (payoutStatus) return historyStatusBadge(payoutStatus)
  if (status === 'paid') {
    return <span className="px-2 py-1 rounded text-xs font-medium bg-green-500/20 text-green-400">Paid</span>
  }
  return <span className="px-2 py-1 rounded text-xs font-medium bg-red-500/20 text-red-400">Unpaid</span>
}

export function historyStatusBadge(status: string) {
  const map: Record<string, { label: string; cls: string }> = {
    confirmed: { label: 'Confirmed', cls: 'bg-green-500/20 text-green-400' },
    awaiting_confirmation: { label: 'Awaiting Booster', cls: 'bg-yellow-500/20 text-yellow-400' },
    pending: { label: 'Code ready', cls: 'bg-yellow-500/20 text-yellow-400' },
    expired: { label: 'Expired', cls: 'bg-red-500/20 text-red-400' },
    cancelled: { label: 'Cancelled attempt', cls: 'bg-red-500/20 text-red-400' },
  }
  const cfg = map[status] ?? { label: status, cls: 'bg-gray-500/20 text-gray-400' }
  return <span className={`px-2 py-1 rounded text-xs font-medium ${cfg.cls}`}>{cfg.label}</span>
}

/** A payout with its status, and whether the booster says that the amount is wrong. Once they confirm it, it was put right. */
export function payoutBadges({ status, wrong_amount }: { status: string; wrong_amount?: string | null }) {
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5">
      {historyStatusBadge(status)}
      {wrong_amount && status !== 'confirmed' && (
        <span title={wrong_amount} className="px-2 py-1 rounded text-xs font-medium bg-red-500/20 text-red-400 whitespace-nowrap">
          Amount is wrong
        </span>
      )}
    </span>
  )
}

export function orderStatusBadge(status: string) {
  const map: Record<string, string> = {
    completed: 'bg-wow-gold/20 text-wow-gold',
    in_progress: 'bg-blue-400/20 text-blue-400',
  }
  return (
    <span className={`px-2 py-1 rounded text-xs ${map[status] ?? 'bg-gray-600/20 text-gray-400'}`}>
      {status.replace('_', ' ')}
    </span>
  )
}

// ---------------------------------------------------------------------------
// Detail row helper
// ---------------------------------------------------------------------------

export function DetailRow({
  label,
  value,
  children,
  mono,
  gold,
  green,
  className,
}: {
  label: string
  value?: string
  children?: React.ReactNode
  mono?: boolean
  gold?: boolean
  green?: boolean
  className?: string
}) {
  const valueClass = className ?? (gold ? 'text-wow-gold' : green ? 'text-green-400' : 'text-white')
  return (
    <div className="flex justify-between items-center">
      <span className="text-gray-400 text-sm">{label}</span>
      {children ?? <span className={`text-sm ${mono ? 'font-mono' : ''} ${valueClass}`}>{value}</span>}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Lifecycle step for payment timeline
// ---------------------------------------------------------------------------

export function LifecycleStep({
  label,
  actor,
  timestamp,
  terminal = false,
  reached,
  active,
}: {
  label: string
  actor?: string
  timestamp?: string | null
  terminal?: boolean
  reached: boolean
  active: boolean
}) {
  return (
    <div className="flex items-start gap-3">
      <div className={`mt-0.5 h-3 w-3 rounded-full border-2 flex-shrink-0 ${
        active ? 'border-green-400 bg-green-400' : reached ? 'border-green-400 bg-green-400/30' : 'border-gray-600 bg-transparent'
      }`} />
      <div className="flex-1 min-w-0">
        <div className={`text-sm font-medium ${reached ? 'text-white' : 'text-gray-500'}`}>{label}</div>
        {reached && timestamp && (
          <div className="text-xs text-gray-400">
            {formatDateTime(timestamp)}{actor ? ` by ${actor}` : ''}
          </div>
        )}
        {!reached && <div className="text-xs text-gray-500">{terminal ? 'Not recorded' : 'Pending'}</div>}
      </div>
    </div>
  )
}
