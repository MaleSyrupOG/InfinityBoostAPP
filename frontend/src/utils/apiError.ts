import { showTimes } from './format'

interface FieldReason {
  type?: string
  loc?: (string | number)[]
  msg?: unknown
}

/** One reason for each field with a wrong value, in one text. Our own rules say what they are about. The ones of the
 *  library do not ("String should have at most 100 characters"), so the name of the field goes before them. */
export function fieldReasons(fields: FieldReason[]): string {
  return fields.map(({ type, loc = [], msg }) => {
    const field = type === 'value_error' ? undefined : loc.slice(1).filter((part) => typeof part === 'string').pop()
    const reason = String(msg ?? '').replace(/^Value error, /, '')
    return field && reason ? `${field}: ${reason}` : reason
  }).filter(Boolean).join('. ')
}

interface NamedReason {
  message?: unknown
  /** The other sale that a flash sale overlaps. */
  conflicting_sale?: { name: string }
}

/** Why the API refused something: a text, a list with one reason for each field with a wrong value, or an object with
 *  the reason and what it is about. Never show `detail` as it comes: a list of objects breaks the page. An hour in it is said on the
 *  clock of who reads it. */
export function apiReason(error: unknown, fallback: string): string {
  const detail = (error as { response?: { data?: { detail?: unknown } } } | null)?.response?.data?.detail
  let reason = Array.isArray(detail) ? fieldReasons(detail) : detail
  if (reason && typeof reason === 'object') {
    const { message, conflicting_sale: sale } = reason as NamedReason
    reason = message && sale ? `${message}: ${sale.name}` : message
  }
  return typeof reason === 'string' && reason ? showTimes(reason) : fallback
}

/** Nobody knows if it was saved: its answer was lost on the way, or the server failed. */
export function cameNoAnswer(error: unknown): boolean {
  const status = (error as { response?: { status?: number } } | null)?.response?.status
  return !status || status >= 500
}

/** Why gold is not written down. Without an answer it can be, and whoever reads that it is not writes it a second time. */
export function goldReason(error: unknown, fallback = 'The gold could not be written down. Try again.'): string {
  return cameNoAnswer(error) ? 'No answer came, so this gold may be written down already. Look at what there is now before you write more.' : apiReason(error, fallback)
}

/** What was asked for does not exist, and asking again does not help: the API says so, or that its id is no id. */
export function isNotThere(error: unknown): boolean {
  return [404, 422].includes((error as { response?: { status?: number } } | null)?.response?.status ?? 0)
}
