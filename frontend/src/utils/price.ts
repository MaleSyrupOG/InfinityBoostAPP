import type { FlashSale, Service } from '../services/api'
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

/** The choice of an option multiplies the price: it is not an amount of gold. */
export function modifierLabel(modifier: number | null | undefined): string {
  return modifier == null || modifier === 1 ? '' : `x${modifier}`
}
