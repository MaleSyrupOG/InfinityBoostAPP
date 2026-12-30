import { formatDateTime } from './format'

/** A moment on the clock of whoever reads it, with its year, for the page of an order and for a time they have to act on. */
export function formatLocalTime(value: string): string {
  return formatDateTime(value, 'numeric')
}
