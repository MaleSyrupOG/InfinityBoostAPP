import { assemblyStatus, orderStatus, stateOf, teamStatusToShow, type StateOf, type StatusAudience } from '../../utils/status'

interface StatusBadgeProps {
  status: string
  kind?: 'order' | 'assembly' | StateOf
  audience?: StatusAudience
  /** `md` is for the heading of a detail view. */
  size?: 'sm' | 'md'
}

/** The team badge of an order, shown only while it adds to the order status. */
export function TeamStatusBadge({ order }: { order: { status: string; assembly_status?: string | null } }) {
  const status = teamStatusToShow(order)
  return status ? <StatusBadge kind="assembly" status={status} /> : null
}

export default function StatusBadge({ status, kind = 'order', audience = 'staff', size = 'sm' }: StatusBadgeProps) {
  const { label, className } = kind === 'order' ? orderStatus(status, audience)
    : kind === 'assembly' ? assemblyStatus(status) : stateOf(kind, status)
  const sizing = size === 'md' ? 'px-2.5 py-1 text-sm' : 'px-2 py-0.5 text-xs'
  return (
    <span className={`inline-flex w-fit items-center whitespace-nowrap rounded font-medium ${sizing} ${className}`}>
      {label}
    </span>
  )
}
