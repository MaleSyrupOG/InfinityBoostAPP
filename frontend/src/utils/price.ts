import type { FlashSale } from '../services/api'

/** What a service costs in a sale, rounded as the API does (backend/app/services/order_service.py). */
export function salePrice(price: number, sale: Pick<FlashSale, 'discount_type' | 'discount_value'>): number {
  return sale.discount_type === 'percentage'
    ? Math.floor(price * (100 - sale.discount_value) / 100)
    : Math.max(0, price - sale.discount_value)
}

/** What is left after the discount of the customer's loyalty tier, which comes after the sale. */
export function afterLoyalty(price: number, percentage: number): number {
  return price - Math.floor(price * percentage / 100)
}

/** The choice of an option multiplies the price: it is not an amount of gold. */
export function modifierLabel(modifier: number | null | undefined): string {
  return modifier == null || modifier === 1 ? '' : `x${modifier}`
}
