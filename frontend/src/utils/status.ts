/** The names, the colours and the icons of the bot too: bot/tests/test_looks.py reads this file. */
export interface StatusStyle { label: string; className: string; icon?: string }

/** Staff read the queue names. Customers read what the status means for them. */
export type StatusAudience = 'staff' | 'customer'

export type StateOf = 'application' | 'dispute' | 'sla' | 'shift' | 'earning' | 'payout' | 'delivery' | 'place' | 'signup'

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
  nothing_to_pay: 'Pending',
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

/** It is not paid, and there is nothing to pay yet: it costs 0g, or it waits for its price. The bot has this rule too (looks.py). */
export const nothingToPay = (order: { status: string; total_gold: number }) => order.status === 'pending' && order.total_gold === 0

/** How an order is for its customer. */
export function customerStatus(order: { status: string; total_gold: number }): StatusStyle {
  const style = orderStatus(order.status, 'customer')
  return nothingToPay(order) ? { ...style, label: CUSTOMER_LABELS.nothing_to_pay } : style
}

/** The run of a raid. */
const RUN: Record<string, StatusStyle> = {
  scheduled: { label: 'Scheduled', className: 'bg-blue-500/20 text-blue-400', icon: '📅' },
  reported: { label: 'Being Reviewed', className: 'bg-purple-500/20 text-purple-400', icon: '📝' },
  in_progress: ORDER.in_progress,
  completed: ORDER.completed,
  cancelled: ORDER.cancelled,
}
export const runStatus = (status: string): StatusStyle => RUN[status] ?? fallback(status)

/** What the button of a seat says when it sells none. */
const RUN_SALES: Record<string, string> = {
  coming_soon: 'Coming soon',
  closed: 'Sales closed',
}
export const runSales = (sales: string): string => RUN_SALES[sales] ?? RUN_SALES.closed

/** Of a run where most boosters wear one armor. What drops does not depend on who goes, so it does not say what will drop. */
export const runLoot = (armor: string) => `All the ${armor} that drops is for the customers`

export const assemblyStatus = (status: string): StatusStyle => ASSEMBLY[status] ?? fallback(status)

/** What has a state and is not an order: an application, a dispute, the record of a time limit, a shift, what a booster earns, a
 *  payout, a message to a webhook and the place of somebody in a team. */
const OTHERS: Record<StateOf, Record<string, StatusStyle>> = {
  application: {
    pending: ORDER.pending,
    reviewing: { label: 'Reviewing', className: 'bg-blue-500/20 text-blue-400' },
    approved: { label: 'Approved', className: 'bg-green-500/20 text-green-400' },
    rejected: { label: 'Rejected', className: 'bg-red-500/20 text-red-400' },
  },
  dispute: {
    open: { label: 'Open', className: 'bg-yellow-500/20 text-yellow-400' },
    under_review: { label: 'Under Review', className: 'bg-blue-500/20 text-blue-400' },
    awaiting_response: { label: 'Awaiting Response', className: 'bg-purple-500/20 text-purple-400' },
    resolved: { label: 'Resolved', className: 'bg-green-500/20 text-green-400' },
    escalated: { label: 'Escalated', className: 'bg-red-500/20 text-red-400' },
    closed: { label: 'Closed', className: 'bg-gray-500/20 text-gray-400' },
  },
  sla: {
    warning: { label: 'Warning', className: 'bg-yellow-500/20 text-yellow-400' },
    breached: { label: 'Breached', className: 'bg-red-500/20 text-red-400' },
    resolved: { label: 'Resolved', className: 'bg-green-500/20 text-green-400' },
  },
  shift: {
    available: { label: 'Available', className: 'bg-green-500/20 text-green-400' },
    booked: { label: 'Booked', className: 'bg-blue-500/20 text-blue-400' },
    completed: { label: 'Completed', className: 'bg-gray-500/20 text-gray-400' },
    cancelled: ORDER.cancelled,
  },
  earning: {
    pending: ORDER.pending,
    confirmed: { label: 'Confirmed', className: 'bg-green-500/20 text-green-400' },
  },
  // As whoever is paid reads it. The admins read whom each one waits for (historyStatusBadge).
  payout: {
    pending: { label: 'Code ready', className: 'bg-blue-500/20 text-blue-400' },
    awaiting_confirmation: { label: 'Awaiting Confirmation', className: 'bg-yellow-500/20 text-yellow-400' },
    confirmed: { label: 'Confirmed', className: 'bg-green-500/20 text-green-400' },
    expired: { label: 'Expired', className: 'bg-red-500/20 text-red-400' },
    cancelled: { label: 'Cancelled attempt', className: 'bg-red-500/20 text-red-400' },
  },
  delivery: {
    pending: ORDER.pending,
    success: { label: 'Delivered', className: 'bg-green-500/20 text-green-400' },
    failed: { label: 'Failed', className: 'bg-red-500/20 text-red-400' },
    retrying: { label: 'Retrying', className: 'bg-yellow-500/20 text-yellow-400' },
  },
  // A booster in a raid run
  signup: {
    applied: { label: 'Waiting', className: 'bg-yellow-500/20 text-yellow-400' },
    accepted: { label: 'In the Run', className: 'bg-green-500/20 text-green-400' },
    declined: { label: 'Not Chosen', className: 'bg-gray-500/20 text-gray-400' },
    withdrawn: { label: 'Withdrew', className: 'bg-gray-500/20 text-gray-400' },
  },
  // With the words of GroupComposition.tsx
  place: {
    invited: { label: 'Invited', className: 'bg-yellow-500/20 text-yellow-400' },
    accepted: { label: 'Accepted', className: 'bg-green-500/20 text-green-400' },
    active: { label: 'Active', className: 'bg-green-500/20 text-green-400' },
    completed: { label: 'Completed', className: 'bg-gray-500/20 text-gray-400' },
  },
}

export const stateOf = (kind: StateOf, status: string): StatusStyle => OTHERS[kind][status] ?? fallback(status)

/** Only while the team is being built: after that, or in an order that takes nobody, the order status says it all. */
export function teamStatusToShow(order: { status: string; assembly_status?: string | null }): string | null {
  return order.status === 'confirmed' ? order.assembly_status ?? null : null
}
