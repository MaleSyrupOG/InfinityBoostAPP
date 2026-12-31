/** The names, the colours and the icons of the bot too: bot/tests/test_looks.py reads this file. */
export interface StatusStyle { label: string; className: string; icon?: string }

/** Staff read the queue names. Customers read what the status means for them. */
export type StatusAudience = 'staff' | 'customer'

export type StateOf = 'booster' | 'application' | 'dispute' | 'sla' | 'earning' | 'commission' | 'payout' | 'place' | 'signup'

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
  reserved: 'Seat Reserved',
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

/** How an order is for its customer. A seat in the run of a raid is reserved once it is paid. */
export function customerStatus(order: { status: string; total_gold: number; seat?: unknown }): StatusStyle {
  const style = orderStatus(order.status, 'customer')
  if (order.seat && order.status === 'confirmed') return { ...style, label: CUSTOMER_LABELS.reserved }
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

/** What the button of a seat says. Only "open" sells one. */
const RUN_SALES: Record<string, string> = {
  open: 'Buy a seat',
  closed: 'Sales closed',
  full: 'Full',
}
/** The key of what the button says: a run that sells and has no seat left is full. */
export const salesOf = (run: { sales: string; seats_left: number }): string => (run.sales === 'open' && run.seats_left === 0 ? 'full' : run.sales)
export const runSales = (sales: string): string => RUN_SALES[sales] ?? RUN_SALES.closed

/** What a customer reads before they pay a seat, in the words of Discord. */
export const WHO_GETS_WHAT = 'An item that two customers want is for the one who paid for it. After that, for the VIPs who wear its armor, and then for the others. If they are the same, they roll dice.'
export const BEFORE_A_SEAT = [
  'What a boss drops is not guaranteed. If an item that you pay for does not drop, what you paid for it comes back.',
  'If the raid ends early, the part of the bosses that are missing comes back.',
  'You play with your own character.',
  'If your character has killed those bosses this week, it gets no loot from them.',
  'If you are late, what you miss is not given back. If you do not come, nothing is.',
]
export const CANCEL_SEAT = 'Cancel seat'
/** Under what the report of a run says of each one. */
export const NOT_RIGHT = 'This is not right'
/** What happened with an item that a customer paid for, as its report says it. */
export const ITEM_RESULTS: Record<string, string> = { given: 'They got it', not_given: 'It did not drop', their_fault: 'They could not receive it' }
export const CANNOT_COME = "I can't come (no gold back)"
export const WAIT_FOR_A_SEAT = 'Wait, do not send the gold yet: somebody else says that they paid for the last one.'
export const SALES_ARE_CLOSED = 'The sales are closed, so do not send the gold now. If you sent it already, tell an admin in your ticket.'

/** A run that takes only one faction says it, in the words of Discord. One of both says nothing. */
const RUN_FACTION: Record<string, string> = {
  alliance: 'Only Alliance',
  horde: 'Only Horde',
}
export const onlyFaction = (run: { faction?: string }): string | undefined => RUN_FACTION[run.faction ?? '']
/** Of a run where most boosters wear one armor. What drops does not depend on who goes, so it does not say what will drop. */
export const runLoot = (armor: string) => `All the ${armor} that drops is for the customers`

export const assemblyStatus = (status: string): StatusStyle => ASSEMBLY[status] ?? fallback(status)

/** What has a state and is not an order: an application, a dispute, the record of a time limit, what a booster earns, a
 *  payout and the place of somebody in a team. */
const OTHERS: Record<StateOf, Record<string, StatusStyle>> = {
  // If they take orders now. They say it with /booster available
  booster: {
    available: { label: 'Available', className: 'bg-green-500/20 text-green-400' },
    unavailable: { label: 'Unavailable', className: 'bg-gray-500/20 text-gray-400' },
  },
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
    escalated: { label: 'Escalated', className: 'bg-red-500/20 text-red-400' },
    resolved: { label: 'Resolved', className: 'bg-green-500/20 text-green-400' },
    closed: { label: 'Closed', className: 'bg-gray-500/20 text-gray-400' },
  },
  sla: {
    warning: { label: 'Warning', className: 'bg-yellow-500/20 text-yellow-400' },
    breached: { label: 'Breached', className: 'bg-red-500/20 text-red-400' },
    resolved: { label: 'Resolved', className: 'bg-green-500/20 text-green-400' },
  },
  // What a booster earned with an order that they completed
  earning: {
    pending: { label: 'Not paid yet', className: 'bg-yellow-500/20 text-yellow-400' },
    confirmed: { label: 'Paid', className: 'bg-green-500/20 text-green-400' },
  },
  // What an order gives the advertiser who booked it
  commission: {
    not_done: { label: 'Not done yet', className: 'bg-gray-500/20 text-gray-300' },
    waiting: { label: 'Waiting to be paid', className: 'bg-yellow-500/20 text-yellow-400' },
    paid: { label: 'Paid', className: 'bg-green-500/20 text-green-400' },
  },
  // A payout, for whoever gets it and for the admins
  payout: {
    pending: { label: 'Code Ready', className: 'bg-blue-500/20 text-blue-400' },
    awaiting_confirmation: { label: 'Awaiting Confirmation', className: 'bg-yellow-500/20 text-yellow-400' },
    confirmed: { label: 'Confirmed', className: 'bg-green-500/20 text-green-400' },
    expired: { label: 'Expired', className: 'bg-red-500/20 text-red-400' },
    cancelled: { label: 'Cancelled', className: 'bg-red-500/20 text-red-400' },
  },
  // A booster in a raid run
  signup: {
    applied: { label: 'Waiting', className: 'bg-yellow-500/20 text-yellow-400' },
    accepted: { label: 'In the Run', className: 'bg-green-500/20 text-green-400' },
    declined: { label: 'Not Chosen', className: 'bg-gray-500/20 text-gray-400' },
    withdrawn: { label: 'Withdrew', className: 'bg-gray-500/20 text-gray-400' },
    absent: { label: 'Did Not Come', className: 'bg-red-500/20 text-red-400' },
    left: { label: 'Left', className: 'bg-red-500/20 text-red-400' },
    finished: { label: 'Finished', className: 'bg-green-500/20 text-green-400' },
  },
  // With the words of GroupComposition.tsx
  place: {
    invited: { label: 'Invited', className: 'bg-yellow-500/20 text-yellow-400' },
    accepted: { label: 'Accepted', className: 'bg-green-500/20 text-green-400' },
    active: { label: 'Active', className: 'bg-green-500/20 text-green-400' },
    completed: { label: 'Completed', className: 'bg-gray-500/20 text-gray-400' },
  },
}

/** The state of a booster, from what the API says of them. */
export const availability = (isAvailable: boolean) => (isAvailable ? 'available' : 'unavailable')

/** What a customer says when they have paid, and what they are asked before it counts. */
export const SENT_THE_GOLD = 'I Sent the Gold'
export const ARE_YOU_SURE = (number: string) => `Have you made the trade for order ${number} in the game? Say it only if you did.`
export const YES_SENT = 'Yes, I Sent It'

/** What a customer does with an order that is done. */
export const LEAVE_A_REVIEW = 'Leave a Review'

/** An order made to measure, when nobody wrote what it is. */
export const CUSTOM_ORDER = 'Custom Order'
/** What was bought, as the API names it for everybody (Order.sold_as). */
export const soldAs = (order: { service_name?: string | null }): string => order.service_name || CUSTOM_ORDER

/** The commission of an advertiser goes from one to the next. */
export const COMMISSION_STATES = ['not_done', 'waiting', 'paid'] as const

/** All of them, for the filter of the admins: first the ones that somebody has to settle. */
export const DISPUTE_STATES = Object.keys(OTHERS.dispute)

export const stateOf = (kind: StateOf, status: string): StatusStyle => OTHERS[kind][status] ?? fallback(status)

/** Only while the team is being built: after that, or in an order that takes nobody, the order status says it all. */
export function teamStatusToShow(order: { status: string; assembly_status?: string | null }): string | null {
  return order.status === 'confirmed' ? order.assembly_status ?? null : null
}
