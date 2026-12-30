import { formatGold } from './format'
/**
 * Shared admin formatting and status configuration utilities.
 *
 * Extracted from duplicated implementations across admin tabs:
 * - formatDate: UsersTab, TransactionsTab, ApplicationsTab, AuditLogTab
 * - formatGold: OrdersTab, AdminStatsBar
 */

interface Cancelled {
  order_number: string
  gold_paid: number
  collected_by?: { name: string; has: number } | null
  hand_over?: { kept: number } | null
}

export function cancellationMessage(order: Cancelled | null): string {
  if (!order) return ''
  const prompt = `Cancel order ${order.order_number}? This action cannot be undone.`
  const who = order.collected_by
  if (who?.has) {
    return `${prompt} ${who.name} has the ${formatGold(who.has)} of the customer. An admin of the payments writes it down when they hand it `
      + 'over, and then gives it back.'
  }
  if (who && order.hand_over?.kept) {
    return `${prompt} ${who.name} kept ${formatGold(order.hand_over.kept)} of it. The customer gets all of the ${formatGold(order.gold_paid)} back.`
  }
  return order.gold_paid > 0
    ? `${prompt} Gold paid: ${formatGold(order.gold_paid)}. Cancelling does not refund in-game gold.`
    : prompt
}

