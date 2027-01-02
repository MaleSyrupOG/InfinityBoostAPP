import { formatDateTime } from './format'

/** A moment on the clock of whoever reads it, with its year, for the page of an order and for a time they have to act on. An hour is not cut from its
 *  AM or PM where a line ends. */
export function formatLocalTime(value: string): string {
  return formatDateTime(value, 'numeric').replace(/ (?=[AP]M$)/, '\u00a0')
}
