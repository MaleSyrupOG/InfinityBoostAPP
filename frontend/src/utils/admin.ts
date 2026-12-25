import { formatGold } from './format'
/**
 * Shared admin formatting and status configuration utilities.
 *
 * Extracted from duplicated implementations across admin tabs:
 * - formatDate: UsersTab, TransactionsTab, ApplicationsTab, AuditLogTab
 * - formatGold: OrdersTab, AdminStatsBar
 */

export function cancellationMessage(order: { order_number: string; gold_paid: number } | null): string {
  if (!order) return ''
  const prompt = `Cancel order ${order.order_number}? This action cannot be undone.`
  return order.gold_paid > 0
    ? `${prompt} Gold paid: ${formatGold(order.gold_paid)}. Cancelling does not refund in-game gold.`
    : prompt
}

