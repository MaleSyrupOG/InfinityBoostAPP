import type { Order } from '../services/api'

/** Is it an order of a bundle? Without bundle_id (an older order, or a deleted bundle), only the notes say so. */
export function isBundleOrder(order: Pick<Order, 'bundle_id' | 'notes'>): boolean {
  return !!order.bundle_id || !!order.notes?.startsWith('[BUNDLE ORDER:')
}
