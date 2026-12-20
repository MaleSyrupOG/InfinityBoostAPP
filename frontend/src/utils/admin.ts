/**
 * Shared admin formatting and status configuration utilities.
 *
 * Extracted from duplicated implementations across admin tabs:
 * - formatDate: UsersTab, TransactionsTab, ApplicationsTab, AuditLogTab
 * - formatGold: OrdersTab, AdminStatsBar
 * - statusConfig: OrdersTab (lines 7-14)
 * - assemblyStatusConfig: OrdersTab (lines 16-21)
 */

// The API stores requested times in UTC and returns an ISO timestamp without an offset.
export function formatRequestedTime(value: string): string {
  return value.slice(0, 16).replace('T', ' ') + ' UTC'
}

export function formatDate(dateString: string): string {
  return new Date(dateString).toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function formatGold(amount: number): string {
  return amount.toLocaleString()
}

export const statusConfig: Record<string, { label: string; color: string; bg: string }> = {
  pending: { label: 'Pending', color: 'text-yellow-400', bg: 'bg-yellow-400/20' },
  confirmed: { label: 'Confirmed', color: 'text-green-400', bg: 'bg-green-400/20' },
  rolling: { label: 'Rolling', color: 'text-purple-400', bg: 'bg-purple-400/20' },
  in_progress: { label: 'In Progress', color: 'text-blue-400', bg: 'bg-blue-400/20' },
  completed: { label: 'Completed', color: 'text-wow-gold', bg: 'bg-wow-gold/20' },
  cancelled: { label: 'Cancelled', color: 'text-red-400', bg: 'bg-red-400/20' },
}

export const assemblyStatusConfig: Record<string, { label: string; color: string; bg: string }> = {
  assembling: { label: 'Assembling', color: 'text-yellow-400', bg: 'bg-yellow-400/20' },
  ready: { label: 'Ready', color: 'text-blue-400', bg: 'bg-blue-400/20' },
  in_progress: { label: 'In Progress', color: 'text-green-400', bg: 'bg-green-400/20' },
  completed: { label: 'Completed', color: 'text-gray-400', bg: 'bg-gray-400/20' },
}
