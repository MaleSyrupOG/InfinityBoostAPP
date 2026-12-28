/** The names, the colours and the icons of the bot too: bot/tests/test_looks.py reads this file. */
export interface StatusStyle { label: string; className: string; icon?: string }

/** Staff read the queue names. Customers read what the status means for them. */
export type StatusAudience = 'staff' | 'customer'

const ORDER: Record<string, StatusStyle> = {
  pending: { label: 'Pending', className: 'bg-yellow-500/20 text-yellow-400', icon: '⏳' },
  confirmed: { label: 'Confirmed', className: 'bg-blue-500/20 text-blue-400', icon: '✅' },
  rolling: { label: 'Rolling', className: 'bg-purple-500/20 text-purple-400', icon: '🎲' },
  in_progress: { label: 'In Progress', className: 'bg-orange-500/20 text-orange-400', icon: '🎮' },
  completed: { label: 'Completed', className: 'bg-green-500/20 text-green-400', icon: '🏆' },
  cancelled: { label: 'Cancelled', className: 'bg-red-500/20 text-red-400', icon: '❌' },
}

const CUSTOMER_LABELS: Record<string, string> = {
  pending: 'Pending Payment',
  confirmed: 'Payment Confirmed',
  rolling: 'Finding Booster',
}

const ASSEMBLY: Record<string, StatusStyle> = {
  assembling: { label: 'Assembling', className: 'bg-yellow-500/20 text-yellow-400' },
  ready: { label: 'Ready', className: 'bg-blue-500/20 text-blue-400' },
  in_progress: ORDER.in_progress,
  completed: ORDER.completed,
}

function fallback(status: string): StatusStyle {
  const label = status.split('_').map(word => word.charAt(0).toUpperCase() + word.slice(1)).join(' ')
  return { label, className: 'bg-gray-500/20 text-gray-400' }
}

export function orderStatus(status: string, audience: StatusAudience = 'staff'): StatusStyle {
  const style = ORDER[status] ?? fallback(status)
  const label = audience === 'customer' ? CUSTOMER_LABELS[status] : undefined
  return label ? { ...style, label } : style
}

export const assemblyStatus = (status: string): StatusStyle => ASSEMBLY[status] ?? fallback(status)

/** Only while the team is being built: after that, or in an order that takes nobody, the order status says it all. */
export function teamStatusToShow(order: { status: string; assembly_status?: string | null }): string | null {
  return order.status === 'confirmed' ? order.assembly_status ?? null : null
}
