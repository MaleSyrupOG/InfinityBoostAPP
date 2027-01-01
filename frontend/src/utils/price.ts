import type { FlashSale, Order, Service } from '../services/api'
import { isBundleOrder } from './bundle'
import { formatGold, formatPercent, utcDate } from './format'

/** The sale that a service has now. `sales`: the ones of the API, the first one that is of the service counts. */
export function saleOf(service: Pick<Service, 'id' | 'category'>, sales: FlashSale[]): FlashSale | null {
  const now = new Date()
  return sales.find((sale) => sale.is_active && utcDate(sale.starts_at) <= now && utcDate(sale.ends_at) > now && (
    sale.applies_to === 'all' || (sale.applies_to === 'category' && sale.category === service.category)
    || (sale.applies_to === 'services' && !!sale.service_ids?.includes(service.id))
  )) ?? null
}

/** What a service costs in a sale, rounded as the API does (backend/app/services/order_service.py). */
export function salePrice(price: number, sale: Pick<FlashSale, 'discount_type' | 'discount_value'>): number {
  return sale.discount_type === 'percentage'
    ? Math.floor(price * (100 - sale.discount_value) / 100)
    : Math.max(0, price - sale.discount_value)
}

/** "10% off", and "5,000g off". */
export const saleText = ({ discount_type, discount_value }: Pick<FlashSale, 'discount_type' | 'discount_value'>): string =>
  `${discount_type === 'percentage' ? formatPercent(discount_value) : formatGold(discount_value)} off`

/** What is left after the discount of the customer's loyalty tier, which comes after the sale. */
export function afterLoyalty(price: number, percentage: number): number {
  return price - Math.floor(price * percentage / 100)
}

/** The discount of a tier in a sum: "Silver discount (3%)". */
export const discountName = (tier: string, percentage: number) => `${tier} discount (${formatPercent(percentage)})`

/** The line of what a seat gave back, in the sum of its price. */
export const GIVEN_BACK = 'Given back'

/** Where the Total of an order comes from, for whoever reads it once it is ordered: what it starts from and what came off it, with the names of the sum
 *  before ordering (PriceSum). Nothing if nothing came off. An order keeps its Total and what came off, and the first line is worked out from them, so
 *  it always adds up: it has the sale and the options in it, and it follows another price that an admin writes. Discord has the same (add_total in
 *  bot/service_prices.py). `isBack`: a balance that its customer has again, because the order was cancelled. */
export function sumOf(order: Order): { name: string; gold: number; isBack?: boolean }[] {
  const isBack = order.status === 'cancelled', { seat } = order
  const off = [
    { name: order.loyalty_discount_display ?? '', gold: -(order.loyalty_discount_gold ?? 0) },
    { name: 'Affiliate balance', gold: -(order.affiliate_balance_used ?? 0), isBack },
    { name: 'Milestone balance', gold: -(order.loyalty_balance_used ?? 0), isBack },
  ].filter(({ name, gold }) => name && gold)
  if (!off.length) return []
  // A seat costs less once it has given a part of it back, in gold and in balance. This is all of it: its refund says what is still on its way
  if (seat?.returned) off.push({ name: GIVEN_BACK, gold: -seat.returned })
  const price = off.reduce((left, { gold }) => left - gold, order.total_gold), rate = order.loyalty_discount_percentage
  // The discount stays as it was when an admin writes another price, and then it is not that percentage of what the sum starts from
  if (rate && Math.floor(price * rate / 100) !== order.loyalty_discount_gold) off[0].name = off[0].name.replace(/ \([\d.]+%\)$/, '')
  return [{ name: seat ? (seat.item ? 'Seat and item' : 'Seat') : isBundleOrder(order) ? 'Bundle' : 'Service', gold: price }, ...off]
}

/** The choice of an option multiplies the price: it is not an amount of gold. */
export function modifierLabel(modifier: number | null | undefined): string {
  return modifier == null || modifier === 1 ? '' : `x${modifier}`
}
