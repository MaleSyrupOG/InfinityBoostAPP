const LOCALE = 'en-US'
const compact = new Intl.NumberFormat(LOCALE, { notation: 'compact', maximumFractionDigits: 1 })

export function formatGold(amount: number): string {
  return `${amount.toLocaleString(LOCALE)}g`
}

/** Catalog summaries only. Orders and payments always show the exact amount. */
export function formatGoldCompact(amount: number): string {
  return `${compact.format(amount)} gold`
}

/** A zero price means that staff has not quoted the order yet. */
export function formatQuotedGold(amount: number): string {
  return amount === 0 ? 'TBD' : formatGold(amount)
}

export function formatDate(value: string): string {
  return new Date(value).toLocaleDateString(LOCALE, { month: 'short', day: 'numeric', year: 'numeric' })
}

export function formatDateTime(value: string, year?: 'numeric'): string {
  return new Date(value).toLocaleDateString(LOCALE, { year, month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}
