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

/** Why the API refused something: a text, or a list with one reason for each field with a wrong value.
 *  Never show `detail` as it comes: a list of objects breaks the page. */
export function apiReason(error: unknown, fallback: string): string {
  const detail = (error as { response?: { data?: { detail?: unknown } } } | null)?.response?.data?.detail
  const reasons = Array.isArray(detail) ? fieldReasons(detail) : detail
  return typeof reasons === 'string' && reasons ? reasons : fallback
}
