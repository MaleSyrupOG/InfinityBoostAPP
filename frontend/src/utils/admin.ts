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
    return `${prompt} ${who.name} has the ${formatGold(who.has)} of the customer. An admin with Manage Payments records it once it `
      + 'is handed over, and then gives it back to the customer.'
  }
  if (who && order.hand_over?.kept) {
    return `${prompt} ${who.name} kept ${formatGold(order.hand_over.kept)} of it. The customer gets all of the ${formatGold(order.gold_paid)} back.`
  }
  return order.gold_paid > 0
    ? `${prompt} Gold paid: ${formatGold(order.gold_paid)}. It goes back to the customer: an admin with Manage Payments gives it in the game, in `
      + 'Refund, on the page of the order, and the customer confirms it with a code.'
    : prompt
}

