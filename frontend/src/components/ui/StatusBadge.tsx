import {
  assemblyStatus, customerStatus, orderStatus, refundToShow, runStatus, stateOf, teamStatusToShow, type StateOf, type StatusAudience, type StatusStyle,
} from '../../utils/status'

interface StatusBadgeProps {
  status: string
  kind?: 'order' | 'assembly' | 'run' | StateOf
  audience?: StatusAudience
  /** `md` is for the heading of a detail view. */
  size?: 'sm' | 'md'
}

/** The team badge of an order, shown only while it adds to the order status. */
export function TeamStatusBadge({ order }: { order: { status: string; assembly_status?: string | null } }) {
  const status = teamStatusToShow(order)
  return status ? <StatusBadge kind="assembly" status={status} /> : null
}

/** The gold of an order that goes back to its customer, if there is something to say of it. */
export function RefundBadge({ order, audience }: { order: Parameters<typeof refundToShow>[0]; audience?: StatusAudience }) {
  const status = refundToShow(order, audience)
  return status ? <StatusBadge kind="refund" status={status} /> : null
}

/** The badge of an order for its customer. With nothing to pay yet, it does not say that a payment is pending. */
export function CustomerStatusBadge({ order, size }: { order: { status: string; total_gold: number }; size?: 'sm' | 'md' }) {
  return <Badge {...customerStatus(order)} size={size} />
}

export default function StatusBadge({ status, kind = 'order', audience = 'staff', size }: StatusBadgeProps) {
  const style = kind === 'order' ? orderStatus(status, audience)
    : kind === 'assembly' ? assemblyStatus(status) : kind === 'run' ? runStatus(status) : stateOf(kind, status)
  return <Badge {...style} size={size} />
}

function Badge({ label, className, size = 'sm' }: StatusStyle & { size?: 'sm' | 'md' }) {
  const sizing = size === 'md' ? 'px-2.5 py-1 text-sm' : 'px-2 py-0.5 text-xs'
  return (
    <span className={`inline-flex w-fit items-center whitespace-nowrap rounded font-medium ${sizing} ${className}`}>
      {label}
    </span>
  )
}
