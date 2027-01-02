import type { Bundle } from '../services/api'
import { formatGold, formatPercent } from './format'

/** What a bundle saves of what its services cost one by one. Null if the API does not know that price: then nothing is said of it. */
export function bundleSaving({ price, regular_price, discount_type }: Bundle): { regular: number; gold: number; percentage: number | null } | null {
  if (!regular_price || regular_price <= price) return null
  const percentage = Math.floor((regular_price - price) * 100 / regular_price)
  return { regular: regular_price, gold: regular_price - price, percentage: discount_type === 'percentage' && percentage ? percentage : null }
}

/** "Save 10%", and "Save 20,000g". */
export const savingText = ({ gold, percentage }: { gold: number; percentage: number | null }): string => `Save ${percentage ? formatPercent(percentage) : formatGold(gold)}`
