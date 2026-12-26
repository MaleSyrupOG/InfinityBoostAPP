import { formatDateTime } from './format'

// Order timestamps from the API are stored as UTC without an offset.
export function formatUtcTime(value: string): string {
  return value.slice(0, 16).replace('T', ' ') + ' UTC'
}

/** The same moment on the clock of whoever reads it, for a time they have to act on. It may be next year. */
export function formatLocalTime(value: string): string {
  return formatDateTime(value + 'Z', 'numeric')
}
